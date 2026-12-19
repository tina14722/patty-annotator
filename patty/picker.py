"""Native "choose file" dialogs, and placing the chosen files in the data folder.

The page cannot read a local file's path, and uploading a 20 GB video through the browser would copy it slowly.
So the server shows the operating system's own file dialog, then hard-links each chosen file into the data folder
(instant and no extra disk space when on the same disk) or copies it.
"""
import csv
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import discover

KINDS = {
    # kind: (dialog title, required file-name ending, Windows filter, several files)
    "video": ("Choose the surgery videos (.mp4)", ".mp4", "MP4 video (*.mp4)|*.mp4", True),
    "boxes": ("Choose the SDSC file ending in ToolBoundingBoxes.csv", "ToolBoundingBoxes.csv",
              "SDSC ToolBoundingBoxes (*ToolBoundingBoxes.csv)|*ToolBoundingBoxes.csv", True),
    "labels": ("Choose the label files you received (.jsonl)", ".jsonl", "Label file (*.jsonl)|*.jsonl", True),
}


class Cancelled(Exception):
    pass


def _run(args):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", creationflags=flags)
    return r.returncode, r.stdout, r.stderr


def _quote(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def choose(kind):
    """Shows the dialog and returns the chosen paths. Raises Cancelled if the user closed it."""
    title, _, win_filter, many = KINDS[kind]
    if sys.platform == "darwin":
        script = (f'set picked to choose file with prompt "{_quote(title)}"'
                  f'{" with multiple selections allowed" if many else ""}\n'
                  'if class of picked is not list then set picked to {picked}\n'
                  'set out to ""\n'
                  'repeat with f in picked\n'
                  '  set out to out & POSIX path of f & linefeed\n'
                  'end repeat\n'
                  'return out')
        code, out, err = _run(["osascript", "-e", "activate", "-e", script])
        if code != 0:
            if "-128" in err:
                raise Cancelled()
            raise OSError(f"The file dialog failed: {err.strip()}")
    elif sys.platform == "win32":
        script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
                  "Add-Type -AssemblyName System.Windows.Forms\n"
                  "$d = New-Object System.Windows.Forms.OpenFileDialog\n"
                  f"$d.Title = '{title}'\n"
                  f"$d.Filter = '{win_filter}|All files (*.*)|*.*'\n"
                  f"$d.Multiselect = ${str(many).lower()}\n"
                  "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}\n"
                  "if ($d.ShowDialog($owner) -eq 'OK') { $d.FileNames | ForEach-Object { Write-Output $_ } }\n")
        code, out, err = _run(["powershell", "-NoProfile", "-STA", "-Command", script])
        if code != 0:
            raise OSError(f"The file dialog failed: {err.strip()}")
    else:
        code, out, err = _run(["zenity", "--file-selection", "--multiple", "--separator=\n", f"--title={title}"])
        if code == 1:
            raise Cancelled()
        if code != 0:
            raise OSError("No file dialog available. Copy the files into the data folder instead.")
    paths = [Path(line.strip()) for line in out.splitlines() if line.strip()]
    if not paths:
        raise Cancelled()
    return paths


def target_dir(cfg, kind):
    return cfg.videos_dir if kind == "video" else cfg.sdsc_dir


def check(cfg, kind, paths):
    """Returns [(source, destination)] to place. Raises ValueError for a wrong or conflicting file."""
    ending = KINDS[kind][1]
    dest_dir = target_dir(cfg, kind)
    plan = []
    for src in paths:
        if not src.is_file():
            raise ValueError(f"{src.name} is not a file.")
        if not src.name.lower().endswith(ending.lower()):
            raise ValueError(f"{src.name} is not a file ending in {ending}. Use the button for that kind of file.")
        dest = dest_dir / src.name
        if dest.exists():
            if dest.stat().st_size == src.stat().st_size or os.path.samefile(dest, src):
                continue
            raise ValueError(f"A different file named {src.name} is already in {dest_dir}. "
                             "Remove it there first if you want to replace it.")
        plan.append((src, dest))
    return plan


def surgeries_dir(cfg):
    return cfg.data_root / "surgeries"


def check_folder(cfg, folder):
    """Plans adding whole surgery folders, for example as downloaded from Box.

    `folder` is one surgery folder (its SDSC ToolBoundingBoxes.csv and its videos) or a folder holding several.
    Each surgery is placed in data/surgeries/<case>/, so videos with the same name in different surgeries stay
    apart. Only the videos the CSV names are taken; other files (thumbnails, PDFs, videos the CSV leaves out
    because they cannot be read) are skipped.

    Returns ([(source, destination)], [case IDs]). Raises ValueError if there is nothing usable.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f"{folder} is not a folder.")
    files = [p for p in folder.rglob("*") if p.is_file() and discover._visible(p, folder)]
    boxes = sorted(p for p in files if p.name.endswith(discover.BOXES))
    if not boxes:
        raise ValueError(f"There is no SDSC file ending in {discover.BOXES} in {folder.name} or its subfolders. "
                         "Choose the surgery folder that holds the videos and that file.")
    homes = {p.parent for p in boxes}

    def home(path):  # the SDSC folder a video belongs to: the closest one, as on the home page's list
        return discover._owner(path, homes, folder) or (next(iter(homes)) if len(homes) == 1 else None)

    plan, cases, seen = [], [], set()
    for csv_path in boxes:
        case = discover.case_id_for(csv_path.name)
        cases.append(case)
        try:
            names = set(discover.video_names(csv_path))
        except (OSError, ValueError, csv.Error) as err:
            raise ValueError(f"Cannot read {csv_path.name}: {err}")
        wanted = [csv_path]
        phases = csv_path.with_name(csv_path.name[: -len(discover.BOXES)] + discover.PHASES)
        if phases.is_file():
            wanted.append(phases)
        videos = {}
        for p in files:
            if p.suffix.lower() == ".mp4" and p.name in names and home(p) == csv_path.parent:
                videos.setdefault(p.name, []).append(p)
        for name, found in sorted(videos.items()):
            if len(found) > 1:
                raise ValueError(f"{name} is in more than one folder inside {csv_path.parent.name}. Keep only one.")
            wanted.append(found[0])
        for src in wanted:
            dest = surgeries_dir(cfg) / case / src.name
            if dest in seen:
                continue
            seen.add(dest)
            if dest.exists():
                if dest.stat().st_size == src.stat().st_size or os.path.samefile(dest, src):
                    continue
                raise ValueError(f"A different file named {src.name} is already in {dest.parent}. "
                                 "Delete that surgery on the home page first if you want to replace it.")
            plan.append((src, dest))
    return plan, cases


def place(src, dest, progress=None):
    """Hard-links `src` to `dest`, or copies it when that is not possible (e.g. another disk)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
        return "linked"
    except OSError:
        pass
    tmp = dest.with_name(dest.name + ".part")
    total, done = src.stat().st_size or 1, 0
    with open(src, "rb") as a, open(tmp, "wb") as b:
        while True:
            chunk = a.read(16 << 20)
            if not chunk:
                break
            b.write(chunk)
            done += len(chunk)
            if progress:
                progress(done / total)
    shutil.copystat(src, tmp)
    tmp.replace(dest)
    return "copied"


def choose_folder(title):
    """Shows a folder dialog and returns the chosen folder. Raises Cancelled if the user closed it."""
    if sys.platform == "darwin":
        code, out, err = _run(["osascript", "-e", "activate", "-e",
                               f'return POSIX path of (choose folder with prompt "{_quote(title)}")'])
        if code != 0:
            if "-128" in err:
                raise Cancelled()
            raise OSError(f"The folder dialog failed: {err.strip()}")
    elif sys.platform == "win32":
        script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
                  "Add-Type -AssemblyName System.Windows.Forms\n"
                  "$d = New-Object System.Windows.Forms.FolderBrowserDialog\n"
                  f"$d.Description = '{title}'\n"
                  "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}\n"
                  "if ($d.ShowDialog($owner) -eq 'OK') { Write-Output $d.SelectedPath }\n")
        code, out, err = _run(["powershell", "-NoProfile", "-STA", "-Command", script])
        if code != 0:
            raise OSError(f"The folder dialog failed: {err.strip()}")
    else:
        code, out, err = _run(["zenity", "--file-selection", "--directory", f"--title={title}"])
        if code == 1:
            raise Cancelled()
        if code != 0:
            raise OSError("No folder dialog available.")
    path = out.strip()
    if not path:
        raise Cancelled()
    return Path(path)
