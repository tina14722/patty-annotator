"""Writes dataset_report.json and dataset_report.md from the log, queue and built dataset."""
import json

from . import review_log, sdsc, segments as seglib
from .build import exportable


def build_report(cfg):
    state = review_log.replay(review_log.read(cfg.log_path))
    queue = seglib.with_log(seglib.load(cfg) if cfg.segments_path.exists() else [], state)
    exported = {s["video"]: s for s in exportable(state)}
    rows = []
    for c in cfg.cases:
        case = c["case_id"]
        mine = [s for s in queue if s["case_id"] == case]
        done = [s for s in exported.values() if s["case_id"] == case]
        events = [e for s in done for e in s["events"]]
        statuses = [state.get(s["video"], {}).get("status", "pending") for s in mine]
        rows.append({
            "case_id": case,
            "segments_in_queue": len(mine),
            "segments_exported": len(done),
            "exported_minutes": round(sum(s["end"] - s["start"] for s in done) / cfg.fps / 60, 1),
            "insert": sum(e["label"] == "insert" for e in events),
            "remove": sum(e["label"] == "remove" for e in events),
            "background_segments": sum(s["source_type"] == "random_background" for s in done),
            "no_event_segments": sum(not any(e["label"] != "exclude" for e in s["events"]) for s in done),
            "excluded_seconds": round(sum(e["last"] - e["first"] + 1 for e in events if e["label"] == "exclude")
                                      / cfg.fps, 1),
            "not_finished": statuses.count("pending") + statuses.count("in_progress"),
            "whole_case_recall": _recall(cfg, case, done),
        })
    meta = cfg.output_dir / "metadata"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "dataset_report.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (meta / "dataset_report.md").write_text(_markdown(rows), encoding="utf-8")
    return rows


def _recall(cfg, case, done):
    """For a fully reviewed case: how many real events fall inside SDSC candidate windows."""
    whole = [s for s in done if s["source_type"] == "whole_case"]
    if not whole:
        return None
    tl = sdsc.build_timeline(cfg, case)
    hits = [b["frame"] for b in sdsc.read_boxes(cfg.boxes_csv(case)) if b["label"] == cfg.label]
    windows = seglib.merge_detections(hits, int(cfg.pad_seconds * cfg.fps), sdsc.total_frames(tl))
    out = {}
    for label in ("insert", "remove"):
        frames = [e["frame"] for e in whole[0]["events"] if e["label"] == label]
        out[label] = {"total": len(frames), "in_candidates": sum(any(a <= f < b for a, b in windows) for f in frames)}
    return out


def _markdown(rows):
    head = ["Case", "Queued segments", "Exported", "Minutes", "Insert", "Remove", "Background", "No events", "Excluded s", "Not finished"]
    keys = ["case_id", "segments_in_queue", "segments_exported", "exported_minutes", "insert", "remove",
            "background_segments", "no_event_segments", "excluded_seconds", "not_finished"]
    lines = ["# Dataset report", "", "| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for r in rows:
        lines.append("| " + " | ".join(str(r[k]) for k in keys) + " |")
    for r in rows:
        if r["whole_case_recall"]:
            lines += ["", f"{r['case_id']} whole-case review: " + "; ".join(
                f"{k} {v['in_candidates']}/{v['total']} inside SDSC candidate segments" for k, v in r["whole_case_recall"].items())]
    return "\n".join(lines) + "\n"
