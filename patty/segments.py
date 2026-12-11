"""Builds the review queue: SDSC candidate windows plus random background windows."""
import json
import random

from . import sdsc


def seg_id(case_id, start, end):
    return f"{case_id}_{start:06d}_{end:06d}"


def make_segment(case_id, start, end, source_type, phase=""):
    return {"video": seg_id(case_id, start, end), "case_id": case_id, "start": start, "end": end,
            "source_type": source_type, "phase": phase}


def merge_detections(frames, pad, total):
    """Pads each detected frame by `pad` frames, merging windows that overlap or touch."""
    windows = []
    for f in sorted(set(frames)):
        a, b = max(0, f - pad), min(total, f + pad + 1)
        if windows and a <= windows[-1][1]:
            windows[-1][1] = max(windows[-1][1], b)
        else:
            windows.append([a, b])
    return [tuple(w) for w in windows]


def free_spans(windows, total):
    spans, at = [], 0
    for a, b in windows:
        if a > at:
            spans.append((at, a))
        at = max(at, b)
    if at < total:
        spans.append((at, total))
    return spans


def _clip(spans, a, b):
    return [(max(x, a), min(y, b)) for x, y in spans if min(y, b) > max(x, a)]


def sample_background(windows, total, phases, length, target_frames, rng):
    """Draws fixed-length windows from detection-free footage, cycling through phases."""
    free = free_spans(windows, total)
    pools = {name: _clip(free, a, b) for name, a, b in phases}
    order = [name for name, _, _ in phases]
    picked, have, idle = [], 0, 0
    i = 0
    while have < target_frames and idle < len(order):
        name = order[i % len(order)]
        i += 1
        usable = [s for s in pools[name] if s[1] - s[0] >= length]
        if not usable:
            idle += 1
            continue
        idle = 0
        a, b = rng.choice(usable)
        start = rng.randint(a, b - length)
        end = start + length
        picked.append((start, end, name))
        have += length
        for key in pools:
            kept = []
            for x, y in pools[key]:
                if x < start:
                    kept.append((x, min(y, start)))
                if y > end:
                    kept.append((max(x, end), y))
            pools[key] = kept
    return sorted(picked)


def phase_at(phases, frame):
    for name, a, b in phases:
        if a <= frame < b:
            return name
    return ""


def build_case(cfg, case_id):
    timeline = sdsc.build_timeline(cfg, case_id)
    total = sdsc.total_frames(timeline)
    breakdown = cfg.breakdown_csv(case_id)
    # Without a Breakdown.csv the whole video is one unnamed phase.
    phases = sdsc.read_phases(breakdown) if breakdown else [("", 0, total)]
    hits = [b["frame"] for b in sdsc.read_boxes(cfg.boxes_csv(case_id)) if b["label"] == cfg.label]
    pad = int(cfg.pad_seconds * cfg.fps)
    windows = merge_detections(hits, pad, total)
    out = [make_segment(case_id, a, b, "sdsc_candidate", phase_at(phases, a)) for a, b in windows]
    target = int(sum(b - a for a, b in windows) * cfg.background_ratio)
    rng = random.Random(f"{cfg.seed}:{case_id}")
    length = int(cfg.background_segment_seconds * cfg.fps)
    for a, b, name in sample_background(windows, total, phases, length, target, rng):
        out.append(make_segment(case_id, a, b, "random_background", name))
    return sorted(out, key=lambda s: s["start"])


def write_all(cfg):
    """Builds the review queue from every case whose files are complete."""
    segments = []
    for c in cfg.ready_cases:
        segments.extend(build_case(cfg, c["case_id"]))
    save(cfg, segments)
    return segments


def add_new_cases(cfg):
    """Adds the segments of complete cases that are not in the review queue yet. Existing segments, including
    extended, continued or whole-case ones, are kept. Returns the case IDs that were added."""
    segments = load(cfg) if cfg.segments_path.exists() else []
    present = {s["case_id"] for s in segments}
    added = [c["case_id"] for c in cfg.ready_cases if c["case_id"] not in present]
    for case_id in added:
        segments.extend(build_case(cfg, case_id))
    if added or not cfg.segments_path.exists():
        save(cfg, segments)
    return added


def save(cfg, segments):
    cfg.segments_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.segments_path.write_text(json.dumps(segments, indent=1, ensure_ascii=False), encoding="utf-8")


def load(cfg):
    return json.loads(cfg.segments_path.read_text(encoding="utf-8"))


def with_log(queue, state):
    """Adds every segment that has review records and drops unlabelled queue segments that overlap one.

    Segments in the log may have been extended or continued, so a queue rebuilt from SDSC
    can still hold their original, shorter versions.
    """
    logged = [{k: s[k] for k in ("video", "case_id", "start", "end", "source_type", "phase")} for s in state.values()]
    names = {s["video"] for s in logged}

    def covered(q):
        return any(l["case_id"] == q["case_id"] and l["start"] < q["end"] and q["start"] < l["end"]
                   and l["source_type"] != "whole_case" for l in logged)

    kept = [q for q in queue if q["video"] not in names and not covered(q)]
    return sorted(kept + logged, key=lambda s: (s["case_id"], s["start"], s["end"]))


def add_whole_case(cfg, case_id):
    """Adds a start-to-end review segment that does not depend on SDSC."""
    total = sdsc.total_frames(sdsc.build_timeline(cfg, case_id))
    segments = load(cfg)
    seg = make_segment(case_id, 0, total, "whole_case")
    if not any(s["video"] == seg["video"] for s in segments):
        segments.append(seg)
        save(cfg, segments)
    return seg


def _find(segments, video):
    for s in segments:
        if s["video"] == video:
            return s
    raise ValueError(f"Segment not found in the review queue: {video}")


def extend(cfg, video, left_seconds, entries):
    """Moves a not-yet-labelled segment's start earlier. Labelled segments keep their range."""
    if any(e["video"] == video for e in entries):
        raise ValueError(f"{video} already has review records; its range cannot be changed directly")
    segments = load(cfg)
    seg = _find(segments, video)
    start = max(0, seg["start"] - int(left_seconds * cfg.fps))
    for other in segments:
        if (other is not seg and other["case_id"] == seg["case_id"] and other["source_type"] != "whole_case"
                and other["end"] > start and other["start"] < seg["end"]):
            raise ValueError(f"Would overlap {other['video']}")
    seg["start"] = start
    seg["video"] = seg_id(seg["case_id"], start, seg["end"])
    save(cfg, segments)
    return seg


def continue_after(cfg, video, right_seconds, entries, total=None):
    """Adds a segment starting where `video` ends, so a labelled segment can be watched further.

    Later segments it overlaps are absorbed when they have no review records; a labelled one stops it.
    """
    labelled = {e["video"] for e in entries}
    segments = load(cfg)
    seg = _find(segments, video)
    if total is None:
        total = sdsc.total_frames(sdsc.build_timeline(cfg, seg["case_id"]))
    start, end = seg["end"], min(total, seg["end"] + int(right_seconds * cfg.fps))
    if start >= end:
        raise ValueError(f"{video} already reaches the end of the case")
    absorbed = []
    for other in sorted(segments, key=lambda s: s["start"]):
        if (other is seg or other["case_id"] != seg["case_id"] or other["source_type"] == "whole_case"
                or other["end"] <= start or other["start"] >= end):
            continue
        if other["video"] in labelled:
            end = other["start"]
            break
        absorbed.append(other)
        end = max(end, other["end"])
    if start >= end:
        raise ValueError(f"{video} is directly followed by a labelled segment")
    absorbed = [a for a in absorbed if a["start"] < end]
    new = make_segment(seg["case_id"], start, end, seg["source_type"], seg.get("phase", ""))
    gone = {a["video"] for a in absorbed}
    segments = [s for s in segments if s["video"] not in gone] + [new]
    save(cfg, segments)
    return new, sorted(gone)
