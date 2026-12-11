"""Finds the cases in the data folder, however many there are and however the files are arranged.

Each SDSC box export (a file ending in ToolBoundingBoxes.csv) is one case. The case ID comes from the start of its
file name, before the first "-": "Cotton_project_01-Procedure-ToolBoundingBoxes.csv" gives
"cotton_project_01". Everyone who has the same SDSC files therefore gets the same case IDs.

The CSV's "Video File Name" column says which videos belong to the case. They are looked up by file name anywhere
under the data folder. A video inside a surgery's own folder (the folder tree it shares with exactly one SDSC file)
belongs to that surgery; videos elsewhere, e.g. all in data/videos, can be used by any case that names them.
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

BOXES = "ToolBoundingBoxes.csv"
PHASES = "Breakdown.csv"

# Box exports are large, so the video names read from them are kept while the file is unchanged.
_names_cache = {}


def _visible(path, root):
    return not any(part.startswith(".") for part in path.relative_to(root).parts)


def video_names(csv_path):
    st = csv_path.stat()
    key = (str(csv_path), st.st_size, st.st_mtime_ns)
    if key not in _names_cache:
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if "Video File Name" not in (reader.fieldnames or []):
                raise ValueError("has no 'Video File Name' column")
            _names_cache[key] = sorted({r["Video File Name"] for r in reader if r["Video File Name"]})
    return _names_cache[key]


def case_id_for(csv_name):
    stem = csv_name[: -len(BOXES)].strip(" -_")
    name = stem.split("-")[0].strip() or stem
    return re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "case"


def _closeness(a, b):
    n = 0
    for x, y in zip(a.parts, b.parts):
        if x != y:
            break
        n += 1
    return n


def _owner(video, folders, root):
    """The SDSC folder that shares the deepest folder with `video`, if that is below `root` and unique."""
    depth = {f: _closeness(video.parent, f) for f in folders}
    top = max(depth.values(), default=0)
    best = [f for f, d in depth.items() if d == top]
    return best[0] if top > len(root.parts) and len(best) == 1 else None


def scan(root):
    """Returns {"cases": [...], "unused_videos": [...]} for the data folder `root`."""
    root = Path(root)
    if not root.is_dir():
        return {"cases": [], "unused_videos": []}
    files = [p for p in root.rglob("*") if p.is_file() and _visible(p, root)]
    videos = defaultdict(list)
    for p in files:
        if p.suffix.lower() == ".mp4":
            videos[p.name].append(p)
    boxes = sorted((p for p in files if p.name.endswith(BOXES)), key=lambda p: (case_id_for(p.name), str(p)))
    folders = {p.parent for p in boxes}
    owner = {p: _owner(p, folders, root) for ps in videos.values() for p in ps}
    cases, used = [], set()
    for csv_path in boxes:
        case = {"case_id": case_id_for(csv_path.name), "boxes_csv": str(csv_path), "folder": str(csv_path.parent),
                "breakdown_csv": None, "videos": [], "problems": []}
        phases = csv_path.with_name(csv_path.name[: -len(BOXES)] + PHASES)
        # Breakdown.csv is optional: without it, background clips are drawn from the whole video, unnamed.
        if phases.is_file():
            case["breakdown_csv"] = str(phases)
        try:
            names = video_names(csv_path)
        except (OSError, ValueError, csv.Error) as err:
            case["problems"].append(f"Cannot read {csv_path.name}: {err}")
            names = []
        for name in names:
            found = videos.get(name, [])
            best = [p for p in found if owner[p] == csv_path.parent] or [p for p in found if owner[p] is None]
            entry = {"name": name, "path": str(best[0]) if len(best) == 1 else None}
            if len(best) > 1:
                case["problems"].append(f"{name} exists in several folders. Put this surgery's videos and SDSC "
                                        f"files together in a folder of its own")
            elif best:
                used.add(best[0])
            entry["found"] = bool(best)
            case["videos"].append(entry)
        missing = [v["name"] for v in case["videos"] if not v["found"]]
        if missing:
            case["problems"].append(f"Missing video{'s' if len(missing) > 1 else ''}: {', '.join(missing)}")
        if not names and not case["problems"]:
            case["problems"].append(f"{csv_path.name} names no videos")
        cases.append(case)
    ids = defaultdict(list)
    for c in cases:
        ids[c["case_id"]].append(c)
    for cid, same in ids.items():
        if len(same) > 1:
            for c in same:
                c["problems"].append(f"{len(same)} SDSC files give the same case name '{cid}'; keep only one")
    unused = sorted(p.relative_to(root).as_posix() for ps in videos.values() for p in ps if p not in used)
    return {"cases": cases, "unused_videos": unused}
