"""Creates the data folders, checks what has been put in them, and imports shared label files."""
import csv
import json
import shutil
from datetime import datetime
from pathlib import Path

from . import review_log

VIDEO_NOTE = "PUT_VIDEOS_HERE.txt"
SDSC_NOTE = "PUT_SDSC_CSV_HERE.txt"
LABELS_NOTE = "PUT_RECEIVED_LABELS_HERE.txt"
SDSC_FILES = ("ToolBoundingBoxes.csv", "Breakdown.csv")


def shared_dir(cfg):
    return cfg.path.parent / "shared_labels"


def setup(cfg):
    """Creates every case's video and sdsc folder and the shared_labels folder. Returns the created paths."""
    made = []
    for c in cfg.cases:
        video, sdsc = cfg.video_dir(c["case_id"]), cfg.sdsc_dir(c["case_id"])
        _folder(video, VIDEO_NOTE,
                f"Put every video file (.mp4) of case {c['case_id']} in this folder.\n"
                "Use the original file names. They must match the 'Video File Name' column of the SDSC CSV.\n")
        _folder(sdsc, SDSC_NOTE,
                f"Put the SDSC export of case {c['case_id']} in this folder:\n"
                "  one file ending in ToolBoundingBoxes.csv\n"
                "  one file ending in Breakdown.csv\n")
        made += [video, sdsc]
    shared = shared_dir(cfg)
    _folder(shared, LABELS_NOTE,
            "If someone sent you their labels (review_log.jsonl), put that file in this folder,\n"
            "then run: python3 run.py import-labels\n")
    made.append(shared)
    return made


def _folder(path, note, text):
    path.mkdir(parents=True, exist_ok=True)
    if not (path / note).exists():
        (path / note).write_text(text, encoding="utf-8")


def check(cfg):
    """Returns (lines to print, number of problems)."""
    lines, problems = [], 0
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            lines.append(f"MISSING  {tool} is not installed or not on PATH")
            problems += 1
    for c in cfg.cases:
        lines.append("")
        lines.append(f"{c['case_id']}  ({cfg.data_root / c['dir']})")
        video, sdsc = cfg.video_dir(c["case_id"]), cfg.sdsc_dir(c["case_id"])
        videos = sorted(p.name for p in video.iterdir() if p.suffix.lower() == ".mp4") if video.is_dir() else []
        if videos:
            lines.append(f"  video  OK       {len(videos)} file(s): {', '.join(videos)}")
        else:
            lines.append(f"  video  MISSING  no .mp4 files in {video}")
            problems += 1
        found = {}
        for suffix in SDSC_FILES:
            hits = sorted(sdsc.glob(f"*{suffix}")) if sdsc.is_dir() else []
            if len(hits) == 1:
                found[suffix] = hits[0]
                lines.append(f"  sdsc   OK       {hits[0].name}")
            else:
                lines.append(f"  sdsc   MISSING  need exactly one *{suffix} in {sdsc}, found {len(hits)}")
                problems += 1
        if videos and "ToolBoundingBoxes.csv" in found:
            with open(found["ToolBoundingBoxes.csv"], encoding="utf-8-sig", newline="") as f:
                named = {r["Video File Name"] for r in csv.DictReader(f)}
            not_on_disk, not_in_csv = sorted(named - set(videos)), sorted(set(videos) - named)
            if not_on_disk or not_in_csv:
                if not_on_disk:
                    lines.append(f"  names  PROBLEM  named in the CSV but not in video/: {', '.join(not_on_disk)}")
                if not_in_csv:
                    lines.append(f"  names  PROBLEM  in video/ but not named in the CSV: {', '.join(not_in_csv)}")
                problems += 1
            else:
                lines.append("  names  OK       video file names match the SDSC CSV")
    lines.append("")
    current = cfg.log_path.read_bytes() if cfg.log_path.exists() else None
    received = [p for p in sorted(shared_dir(cfg).glob("*.jsonl")) if p.read_bytes() != current]
    if received:
        lines.append(f"Received labels found: {', '.join(p.name for p in received)}. "
                     "Run `python3 run.py import-labels` to use them.")
    if problems:
        lines.append(f"{problems} problem(s). Fix them and run `python3 run.py check` again.")
    elif not all(any(cfg.frames_dir(c["case_id"], "review").glob("*.jpg")) for c in cfg.cases):
        lines.append("All files are in place. Next: python3 run.py extract")
    elif not cfg.segments_path.exists():
        lines.append("All files are in place. Next: python3 run.py segments")
    else:
        lines.append("All files are in place. Next: python3 run.py review")
    return lines, problems


def import_labels(cfg, source=None):
    """Copies a received review_log.jsonl into place, backing up an existing one. Returns a message."""
    if source is None:
        received = sorted(shared_dir(cfg).glob("*.jsonl"))
        if len(received) != 1:
            raise ValueError(f"Put exactly one .jsonl file in {shared_dir(cfg)} (found {len(received)}).")
        source = received[0]
    source = Path(source)
    try:
        entries = review_log.read(source)
        review_log.replay(entries)
    except (json.JSONDecodeError, KeyError, TypeError) as err:
        raise ValueError(f"{source.name} is not a valid label file: {err}")
    known = {c["case_id"] for c in cfg.cases}
    unknown = sorted({e["case_id"] for e in entries} - known)
    if unknown:
        raise ValueError(f"{source.name} has labels for cases that are not in config.json: {', '.join(unknown)}")
    target = cfg.log_path
    if target.exists() and target.read_bytes() == source.read_bytes():
        return f"{target} already holds these labels. Nothing changed."
    target.parent.mkdir(parents=True, exist_ok=True)
    note = ""
    if target.exists():
        backup = target.with_name(f"review_log.backup-{datetime.now():%Y%m%d-%H%M%S}.jsonl")
        target.replace(backup)
        note = f" Your previous labels were moved to {backup}."
    shutil.copyfile(source, target)
    return f"Imported {len(entries)} records from {source.name} into {target}.{note}"
