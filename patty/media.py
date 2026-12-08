"""Locates ffmpeg and reads basic video properties without ffprobe."""
import re
import shutil
import subprocess

import cv2


def ffmpeg():
    """The ffmpeg shipped with the imageio-ffmpeg package, or one on PATH."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        path = shutil.which("ffmpeg")
        if path is None:
            raise FileNotFoundError("ffmpeg not found. Install the imageio-ffmpeg package or ffmpeg.")
        return path


def available():
    try:
        ffmpeg()
        return True
    except FileNotFoundError:
        return False


def run(args, **kwargs):
    """Runs ffmpeg with `args`. On Windows no console window is opened."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run([ffmpeg(), *args], creationflags=flags, **kwargs)


def duration(path):
    """Container duration in seconds, as reported by ffmpeg."""
    err = run(["-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if not m:
        raise ValueError(f"Cannot read the duration of {path}")
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s)


def probe(path):
    cap = cv2.VideoCapture(str(path))
    try:
        info = {"width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                "fps": float(cap.get(cv2.CAP_PROP_FPS)), "nb_frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT))}
    finally:
        cap.release()
    info["duration"] = duration(path)
    return info
