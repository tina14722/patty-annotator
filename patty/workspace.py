"""Creates the data folders, checks what has been put in them, and imports shared label files."""
import json
import shutil
from datetime import datetime
from pathlib import Path

from . import frames, media, review_log

VIDEO_NOTE = "PUT_VIDEOS_HERE.txt"
SDSC_NOTE = "PUT_SDSC_CSV_HERE.txt"
LABELS_NOTE = "PUT_RECEIVED_LABELS_HERE.txt"


def shared_dir(cfg):
    return cfg.path.parent / "shared_labels"


def setup(cfg):
    """Creates the videos, sdsc and shared_labels folders. Returns the created paths."""
    _folder(cfg.videos_dir, VIDEO_NOTE,
            "Put the video files (.mp4) of every surgery in this folder. Subfolders are fine.\n"
            "Keep the original file names. They must match the 'Video File Name' column of the SDSC CSV.\n"
            "If two surgeries have videos with the same file name, give each surgery its own subfolder\n"
            "and put that surgery's SDSC files in the same subfolder.\n")
    _folder(cfg.sdsc_dir, SDSC_NOTE,
            "Put the SDSC files of every surgery in this folder. Subfolders are fine.\n"
            "Each surgery needs its ToolBoundingBoxes.csv. Its Breakdown.csv is optional (it adds phase names).\n"
            "The two files have the same beginning, for example:\n"
            "  Cotton_project_01-Procedure-ToolBoundingBoxes.csv\n"
            "  Cotton_project_01-Procedure-Breakdown.csv  (optional)\n"
            "The text before the first '-' is the case name. Keep the original file names.\n")
    shared = shared_dir(cfg)
    _folder(shared, LABELS_NOTE,
            "If someone sent you their labels (review_log.jsonl), put that file in this folder,\n"
            "then click Import on the home page (or run: python3 run.py import-labels).\n")
    return [cfg.videos_dir, cfg.sdsc_dir, shared]


def _folder(path, note, text):
    path.mkdir(parents=True, exist_ok=True)
    if not (path / note).exists():
        (path / note).write_text(text, encoding="utf-8")


def status(cfg):
    """Rescans the data folder. Returns every case found, what is missing, and the next step.

    Incomplete cases do not block the others: they are skipped when preparing.
    """
    found = cfg.refresh()
    out = {"ffmpeg": media.available(), "cases": [], "unused_videos": found["unused_videos"],
           "videos_dir": str(cfg.videos_dir), "sdsc_dir": str(cfg.sdsc_dir)}
    for c in found["cases"]:
        out["cases"].append({
            "case_id": c["case_id"], "folder": c["folder"], "sdsc_file": Path(c["boxes_csv"]).name,
            "videos": [v["name"] for v in c["videos"]], "videos_found": sum(v["found"] for v in c["videos"]),
            "problems": c["problems"], "breakdown": c["breakdown_csv"] is not None,
            "extracted": (cfg.work_dir / "cases" / f"{c['case_id']}.json").exists()})
    ready = [c for c in out["cases"] if not c["problems"]]
    out["ready"] = len(ready)
    current = cfg.log_path.read_bytes() if cfg.log_path.exists() else None
    out["received"] = [p.name for p in sorted(shared_dir(cfg).glob("*.jsonl")) if p.read_bytes() != current]
    out["segments"] = cfg.segments_path.exists()
    queued = {s["case_id"] for s in json.loads(cfg.segments_path.read_text(encoding="utf-8"))} if out["segments"] else set()
    for c in out["cases"]:
        c["prepared"] = (c["extracted"] and c["case_id"] in queued
                         and not frames.missing_ranges(cfg, c["case_id"]))
    if not out["ffmpeg"] or not ready:
        out["next"] = None
    elif not all(c["prepared"] for c in ready):
        out["next"] = "extract"
    else:
        out["next"] = "review"
    return out


def check(cfg):
    """Returns (lines to print, number of incomplete cases)."""
    st = status(cfg)
    lines = [] if st["ffmpeg"] else ["MISSING  ffmpeg was not found"]
    lines += [f"Videos go in:     {st['videos_dir']}", f"SDSC files go in: {st['sdsc_dir']}", "(subfolders are fine)"]
    if not st["cases"]:
        lines += ["", "No SDSC files (*ToolBoundingBoxes.csv) found yet."]
    for c in st["cases"]:
        state = "OK     " if not c["problems"] else "MISSING"
        lines += ["", f"{state}  {c['case_id']}  ({c['sdsc_file']}, {c['videos_found']} of {len(c['videos'])} videos)"]
        lines += [f"         {p}" for p in c["problems"]]
        if not c["breakdown"]:
            lines.append("         No Breakdown.csv (optional): clips are made without phase names")
    if st["unused_videos"]:
        lines += ["", "Videos not named in any SDSC file (ignored): " + ", ".join(st["unused_videos"])]
    lines.append("")
    if st["received"]:
        lines.append(f"Received labels found: {', '.join(st['received'])}. "
                     "Run `python3 run.py import-labels` to use them.")
    bad = len(st["cases"]) - st["ready"]
    if st["ready"]:
        lines.append(f"{st['ready']} of {len(st['cases'])} case(s) ready." + (" Incomplete cases are skipped." if bad else ""))
        if st["next"]:
            lines.append(f"Next: python3 run.py {st['next']}")
    else:
        lines.append("No case is ready yet. Add the files and run `python3 run.py check` again.")
    return lines, bad if st["cases"] else 1


def _read_valid(source):
    try:
        entries = review_log.read(source)
        review_log.replay(entries)
    except (json.JSONDecodeError, KeyError, TypeError) as err:
        raise ValueError(f"{source.name} is not a valid label file: {err}")
    if not entries:
        raise ValueError(f"{source.name} has no labels.")
    return entries


def import_labels(cfg, source=None):
    """Makes a received label file the current one. The current file is kept as a backup first.

    The file holds everyone's records, each with the name of the person who made it, so labeling can be passed
    from one person to the next. Returns a message.
    """
    if source is None:
        received = sorted(shared_dir(cfg).glob("*.jsonl"))
        if len(received) != 1:
            raise ValueError(f"Put exactly one .jsonl file in {shared_dir(cfg)} (found {len(received)}).")
        source = received[0]
    source = Path(source).resolve()
    entries = _read_valid(source)
    target = cfg.log_path
    people = sorted({e.get("reviewer") or "unnamed" for e in entries})
    known = {c["case_id"] for c in cfg.refresh()["cases"]}
    unknown = sorted({e["case_id"] for e in entries} - known)
    later = (f" Labels for {', '.join(unknown)} will appear once you add the SDSC files and videos of "
             f"{'that case' if len(unknown) == 1 else 'those cases'}.") if unknown else ""
    if target.exists() and target.read_bytes() == source.read_bytes():
        _record_import(cfg, source, entries, None)
        return f"These labels ({source.name}) are already in use. Nothing changed."
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if target.exists():
        backup = target.with_name(f"review_log.backup-{datetime.now():%Y%m%d-%H%M%S}.jsonl")
        target.replace(backup)
    shutil.copyfile(source, target)
    _record_import(cfg, source, entries, backup)
    note = f" Your previous labels were kept as {backup.name}." if backup else ""
    return f"Loaded {len(entries)} records by {', '.join(people)} from {source.name}.{note}{later}"


def _record_import(cfg, source, entries, backup):
    info = {"source": str(source), "records": len(entries), "time": datetime.now().isoformat(timespec="seconds"),
            "people": sorted({e.get("reviewer") or "unnamed" for e in entries})}
    if backup:
        info["backup"] = str(backup)
    (cfg.log_path.parent / "imported_from.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")


def last_import(cfg):
    path = cfg.log_path.parent / "imported_from.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


EXPORT_NAME = "review_log_export.jsonl"


def export_name():
    return EXPORT_NAME


def export_folder(cfg):
    """The folder of the last export, if it still exists."""
    info = last_export(cfg)
    folder = Path(info["path"]).parent if info else None
    return folder if folder and folder.is_dir() else None


def export_labels(cfg, folder):
    """Copies the whole label file, with every person's records and all changes, into `folder`.

    The file name is always the same, so exporting again replaces the previous export with the latest labels.

    Returns {"path", "time", "records", "people"}.
    """
    if not cfg.log_path.exists():
        raise ValueError("There are no labels yet.")
    entries = review_log.read(cfg.log_path)
    target = Path(folder) / export_name()
    shutil.copyfile(cfg.log_path, target)
    info = {"path": str(target.resolve()), "time": datetime.now().isoformat(timespec="seconds"),
            "records": len(entries), "people": sorted({e.get("reviewer") or "unnamed" for e in entries})}
    (cfg.log_path.parent / "exported_to.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def last_export(cfg):
    path = cfg.log_path.parent / "exported_to.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def removed_dir(cfg):
    return cfg.path.parent / "removed"


def remove_case(cfg, case_id):
    """Takes a surgery out of the app: moves its videos and SDSC files from the data folder to
    removed/<case>-<time>/, deletes its clips and drops its unlabelled segments from the review queue.
    The label log is not touched. Returns the folder the files were moved to."""
    case = cfg.case(case_id)
    others = {v["path"] for c in cfg.cases if c["case_id"] != case_id for v in c["videos"] if v["path"]}
    files = [case["boxes_csv"], case["breakdown_csv"]] + [v["path"] for v in case["videos"] if v["path"]]
    files = [Path(p) for p in dict.fromkeys(files) if p and p not in others]
    dest = removed_dir(cfg) / f"{case_id}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    dest.mkdir(parents=True, exist_ok=True)
    for src in files:
        rel = src.relative_to(cfg.data_root) if src.is_relative_to(cfg.data_root) else Path(src.name)
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest / rel))
    for kind in ("train", "review"):
        shutil.rmtree(cfg.frames_dir(case_id, kind), ignore_errors=True)
    frames.case_info_path(cfg, case_id).unlink(missing_ok=True)
    if cfg.segments_path.exists():
        queue = json.loads(cfg.segments_path.read_text(encoding="utf-8"))
        cfg.segments_path.write_text(json.dumps([s for s in queue if s["case_id"] != case_id], indent=1,
                                                ensure_ascii=False), encoding="utf-8")
    cfg.refresh()
    return dest
