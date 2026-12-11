"""Extracts the frames that the review segments need, at 15 fps, so a JPG's number equals its SDSC procedure frame.

Only frames inside segments are written. Each video is decoded once; ffmpeg's select filter drops every other
frame before it is scaled or saved, so disk use follows the length of the segments, not of the surgery. Frames
for segments added later (new cases, extended or continued segments, a whole-case review) are extracted when
this runs again; frames already on disk are kept.

Numbering: after the fps filter, frame n of a video file is case frame offset + n. select keeps frames in order,
so the k-th written image is the k-th kept frame number.
"""
import json
import shutil
import subprocess

from . import media, review, review_log, sdsc


def merge(spans):
    """Merges [start, end) ranges."""
    out = []
    for a, b in sorted(spans):
        if a >= b:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def subtract(spans, minus):
    """Parts of `spans` not covered by `minus`; both merged."""
    out = []
    for a, b in spans:
        for c, d in minus:
            if d <= a or c >= b:
                continue
            if c > a:
                out.append([a, c])
            a = max(a, d)
            if a >= b:
                break
        if a < b:
            out.append([a, b])
    return out


def needed_ranges(cfg, case_id):
    """Every segment of the case: the review queue plus segments in the label log."""
    spans = []
    if cfg.segments_path.exists():
        spans += [(s["start"], s["end"]) for s in json.loads(cfg.segments_path.read_text(encoding="utf-8"))
                  if s["case_id"] == case_id]
    if cfg.log_path.exists():
        spans += [(s["start"], s["end"]) for s in review_log.replay(review_log.read(cfg.log_path)).values()
                  if s["case_id"] == case_id]
    # Segments in other people's label files, loaded for review.
    for other in review.load_others(cfg).values():
        spans += [(s["start"], s["end"]) for s in other["state"].values() if s["case_id"] == case_id]
    return merge(spans)


def case_info_path(cfg, case_id):
    return cfg.work_dir / "cases" / f"{case_id}.json"


def extracted_ranges(cfg, case_id):
    path = case_info_path(cfg, case_id)
    if not path.exists():
        return []
    info = json.loads(path.read_text(encoding="utf-8"))
    if "ranges" in info:
        return info["ranges"]
    # Written by an older version that extracted every frame of the case.
    review = info.get("frames", {}).get("review", {})
    return [[0, review["last"] + 1]] if review.get("last") is not None and not review.get("gap_count") else []


def missing_ranges(cfg, case_id):
    return subtract(needed_ranges(cfg, case_id), extracted_ranges(cfg, case_id))


def extract_case(cfg, case_id, progress=None):
    """Extracts the frames the case's segments still need. `progress(file_name, fraction)` reports decoding."""
    timeline = sdsc.build_timeline(cfg, case_id)
    have = extracted_ranges(cfg, case_id)
    missing = missing_ranges(cfg, case_id)
    dirs = {kind: cfg.frames_dir(case_id, kind) for kind in ("train", "review")}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    written = 0
    for i, t in enumerate(timeline):
        # Frames up to the next file's offset belong to this file; the last file may run past its estimate.
        upper = timeline[i + 1]["offset"] if i + 1 < len(timeline) else t["offset"] + t["frames"] + 10 * cfg.fps
        local = [[max(a, t["offset"]) - t["offset"], min(b, upper) - t["offset"]]
                 for a, b in missing if a < upper and b > t["offset"]]
        if not local:
            continue
        print(f"{case_id}: {t['file']} -> {sum(b - a for a, b in local)} frames", flush=True)
        written += _extract_file(cfg, t, local, dirs, progress)
    have = merge(have + needed_ranges(cfg, case_id))
    return write_info(cfg, case_id, timeline, have, written)


def _extract_file(cfg, entry, local, dirs, progress):
    tmp = cfg.work_dir / "tmp_extract"
    shutil.rmtree(tmp, ignore_errors=True)
    outs = {kind: tmp / kind for kind in dirs}
    for d in outs.values():
        d.mkdir(parents=True)
    keep = "+".join(f"between(n,{a},{b - 1})" for a, b in local)
    graph = (f"[0:v]fps={cfg.fps},select='{keep}',split=2[a][b];"
             f"[a]scale=-2:{cfg.frame_height}[t];[b]scale=-2:{cfg.review_height}[r]")
    args = ["-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", entry["path"], "-filter_complex", graph,
            "-map", "[t]", "-fps_mode", "passthrough", "-q:v", "3", "-start_number", "0", str(outs["train"] / "%06d.jpg"),
            "-map", "[r]", "-fps_mode", "passthrough", "-q:v", "4", "-start_number", "0", str(outs["review"] / "%06d.jpg")]
    _run_with_progress(args, entry, progress)
    wanted = [entry["offset"] + n for a, b in local for n in range(a, b)]
    count = 0
    # Moving tens of thousands of images takes a while; report it so the page does not look stuck at 100%.
    label = f"{entry['file']} · saving images"
    for k, (kind, d) in enumerate(outs.items()):
        made = sorted(d.glob("*.jpg"))
        # Only the tail can come up short, when the video has fewer frames than its duration suggests.
        if len(made) > len(wanted):
            raise RuntimeError(f"{entry['file']}: ffmpeg wrote {len(made)} frames, expected at most {len(wanted)}")
        for i, (src, frame) in enumerate(zip(made, wanted)):
            src.replace(dirs[kind] / f"{frame:06d}.jpg")
            if progress and i % 500 == 0:
                progress(label, (k + i / len(made)) / len(outs))
        count = len(made)
    if progress:
        progress(label, 1.0)
    shutil.rmtree(tmp, ignore_errors=True)
    return count


def _run_with_progress(args, entry, progress):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen([media.ffmpeg(), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, creationflags=flags)
    for line in proc.stdout:
        if progress and line.startswith("out_time_us=") and line.strip()[12:].isdigit():
            progress(f"{entry['file']} · reading video", min(1.0, int(line.strip()[12:]) / 1e6 / entry["duration"]))
    err = proc.stderr.read()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed on {entry['file']}: {err.strip()[-500:]}")


def write_info(cfg, case_id, timeline, ranges, written=0):
    """Records the case's timeline and which frame ranges are on disk; marks the case as prepared."""
    present = {}
    for kind in ("train", "review"):
        d = cfg.frames_dir(case_id, kind)
        present[kind] = sum(1 for _ in d.glob("*.jpg")) if d.is_dir() else 0
    info = {"case_id": case_id, "timeline": timeline, "ranges": ranges, "frames": present, "written_now": written}
    path = case_info_path(cfg, case_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ranges": len(ranges), "frames_on_disk": present["review"], "written_now": written}
