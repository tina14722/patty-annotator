"""Extracts every case once at 15 fps so a JPG's number equals its SDSC procedure frame."""
import json
import subprocess

from . import media, sdsc


def _name(n):
    return f"{n:06d}.jpg"


def extract_case(cfg, case_id, progress=None):
    """`progress(file_name, fraction)` is called while each video file is decoded."""
    timeline = sdsc.build_timeline(cfg, case_id)
    train = cfg.frames_dir(case_id, "train")
    review = cfg.frames_dir(case_id, "review")
    train.mkdir(parents=True, exist_ok=True)
    review.mkdir(parents=True, exist_ok=True)
    marks = cfg.work_dir / "extract_done"
    marks.mkdir(parents=True, exist_ok=True)
    for t in timeline:
        mark = marks / f"{case_id}__{t['offset']:06d}.done"
        if mark.exists():
            continue
        graph = (f"[0:v]fps={cfg.fps},split=2[a][b];"
                 f"[a]scale=-2:{cfg.frame_height}[t];[b]scale=-2:{cfg.review_height}[r]")
        args = ["-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", t["path"], "-filter_complex", graph,
                "-map", "[t]", "-q:v", "3", "-start_number", str(t["offset"]), str(train / "%06d.jpg"),
                "-map", "[r]", "-q:v", "4", "-start_number", str(t["offset"]), str(review / "%06d.jpg")]
        print(f"{case_id}: {t['file']} -> frame {t['offset']}", flush=True)
        _run_with_progress(args, t, progress)
        mark.write_text("done\n")
    return verify_case(cfg, case_id, timeline)


def _run_with_progress(args, entry, progress):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen([media.ffmpeg(), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, creationflags=flags)
    for line in proc.stdout:
        if progress and line.startswith("out_time_us=") and line.strip()[12:].isdigit():
            progress(entry["file"], min(1.0, int(line.strip()[12:]) / 1e6 / entry["duration"]))
    err = proc.stderr.read()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed on {entry['file']}: {err.strip()[-500:]}")
    if progress:
        progress(entry["file"], 1.0)


def verify_case(cfg, case_id, timeline=None):
    """Confirms frames are contiguous from 0 and writes the case's frame count."""
    timeline = timeline or sdsc.build_timeline(cfg, case_id)
    result = {}
    for kind in ("train", "review"):
        d = cfg.frames_dir(case_id, kind)
        nums = sorted(int(p.stem) for p in d.glob("*.jpg"))
        gaps = sorted(set(range(nums[-1] + 1)) - set(nums)) if nums else []
        result[kind] = {"count": len(nums), "last": nums[-1] if nums else None, "gaps": gaps[:20], "gap_count": len(gaps)}
    info = {"case_id": case_id, "timeline": timeline, "frames": result}
    path = cfg.work_dir / "cases" / f"{case_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return result
