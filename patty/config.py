"""Loads config.json and resolves paths relative to it."""
import json
from pathlib import Path


class Config:
    def __init__(self, path, output_dir=None):
        self.path = Path(path).resolve()
        self.raw = json.loads(self.path.read_text(encoding="utf-8"))
        base = self.path.parent
        self.data_root = (base / self.raw["data_root"]).resolve()
        self.work_dir = (base / self.raw["work_dir"]).resolve()
        self.output_dir = Path(output_dir).resolve() if output_dir else (base / self.raw["output_dir"]).resolve()
        for key in ("reviewer", "fps", "frame_height", "review_height", "label", "pad_seconds",
                    "background_ratio", "background_segment_seconds", "seed", "link_frames"):
            setattr(self, key, self.raw[key])
        self.cases = self.raw["cases"]

    def case(self, case_id):
        for c in self.cases:
            if c["case_id"] == case_id:
                return c
        raise KeyError(case_id)

    def video_dir(self, case_id):
        return self.data_root / self.case(case_id)["dir"] / "video"

    def sdsc_dir(self, case_id):
        return self.data_root / self.case(case_id)["dir"] / "sdsc"

    def frames_dir(self, case_id, kind):
        """kind is 'train' (dataset height) or 'review' (larger, for the viewer)."""
        return self.work_dir / f"frames_{kind}" / case_id

    @property
    def segments_path(self):
        return self.work_dir / "segments.json"

    @property
    def log_path(self):
        return self.output_dir / "metadata" / "review_log.jsonl"
