"""Creates the data folders, checks what has been put in them, and imports shared label files."""
import csv
import json
import shutil
from datetime import datetime
from pathlib import Path

from . import media, review_log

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


def status(cfg):
    """What is in place for every case, what is missing, and the next step."""
    out = {"ffmpeg": media.available(), "cases": [], "problems": 0}
    if not out["ffmpeg"]:
        out["problems"] += 1
    for c in cfg.cases:
        video, sdsc = cfg.video_dir(c["case_id"]), cfg.sdsc_dir(c["case_id"])
        videos = sorted(p.name for p in video.iterdir() if p.suffix.lower() == ".mp4") if video.is_dir() else []
        csvs = {}
        for suffix in SDSC_FILES:
            hits = sorted(sdsc.glob(f"*{suffix}")) if sdsc.is_dir() else []
            csvs[suffix] = {"found": [h.name for h in hits], "ok": len(hits) == 1}
        not_on_disk = not_in_csv = []
        if videos and csvs["ToolBoundingBoxes.csv"]["ok"]:
            with open(sdsc / csvs["ToolBoundingBoxes.csv"]["found"][0], encoding="utf-8-sig", newline="") as f:
                named = {r["Video File Name"] for r in csv.DictReader(f)}
            not_on_disk, not_in_csv = sorted(named - set(videos)), sorted(set(videos) - named)
        case = {"case_id": c["case_id"], "folder": str(cfg.data_root / c["dir"]), "video_dir": str(video),
                "sdsc_dir": str(sdsc), "videos": videos, "csvs": csvs,
                "not_on_disk": not_on_disk, "not_in_csv": not_in_csv,
                "extracted": (cfg.work_dir / "cases" / f"{c['case_id']}.json").exists()}
        case["problems"] = (not videos) + sum(not v["ok"] for v in csvs.values()) + bool(not_on_disk or not_in_csv)
        out["problems"] += case["problems"]
        out["cases"].append(case)
    current = cfg.log_path.read_bytes() if cfg.log_path.exists() else None
    out["received"] = [p.name for p in sorted(shared_dir(cfg).glob("*.jsonl")) if p.read_bytes() != current]
    out["segments"] = cfg.segments_path.exists()
    if out["problems"]:
        out["next"] = None
    elif not all(c["extracted"] for c in out["cases"]):
        out["next"] = "extract"
    elif not out["segments"]:
        out["next"] = "segments"
    else:
        out["next"] = "review"
    return out


def check(cfg):
    """Returns (lines to print, number of problems)."""
    st = status(cfg)
    lines = [] if st["ffmpeg"] else ["MISSING  ffmpeg was not found"]
    for c in st["cases"]:
        lines += ["", f"{c['case_id']}  ({c['folder']})"]
        if c["videos"]:
            lines.append(f"  video  OK       {len(c['videos'])} file(s): {', '.join(c['videos'])}")
        else:
            lines.append(f"  video  MISSING  no .mp4 files in {c['video_dir']}")
        for suffix, v in c["csvs"].items():
            if v["ok"]:
                lines.append(f"  sdsc   OK       {v['found'][0]}")
            else:
                lines.append(f"  sdsc   MISSING  need exactly one *{suffix} in {c['sdsc_dir']}, found {len(v['found'])}")
        if c["not_on_disk"]:
            lines.append(f"  names  PROBLEM  named in the CSV but not in video/: {', '.join(c['not_on_disk'])}")
        if c["not_in_csv"]:
            lines.append(f"  names  PROBLEM  in video/ but not named in the CSV: {', '.join(c['not_in_csv'])}")
        if c["videos"] and c["csvs"]["ToolBoundingBoxes.csv"]["ok"] and not (c["not_on_disk"] or c["not_in_csv"]):
            lines.append("  names  OK       video file names match the SDSC CSV")
    lines.append("")
    if st["received"]:
        lines.append(f"Received labels found: {', '.join(st['received'])}. "
                     "Run `python3 run.py import-labels` to use them.")
    if st["problems"]:
        lines.append(f"{st['problems']} problem(s). Fix them and run `python3 run.py check` again.")
    else:
        lines.append(f"All files are in place. Next: python3 run.py {st['next']}")
    return lines, st["problems"]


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
