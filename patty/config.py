"""Loads config.json and resolves paths relative to it.

Cases are not listed in config.json. Every SDSC export (a file ending in ToolBoundingBoxes.csv) found anywhere
under the data folder is one case; see discover.py.
"""
import json
from pathlib import Path

from . import discover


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
        self._found = None

    def refresh(self):
        """Scans the data folder again. Call after files were added or removed."""
        self._found = discover.scan(self.data_root)
        return self._found

    @property
    def found(self):
        return self._found if self._found is not None else self.refresh()

    @property
    def cases(self):
        """Every case found, including incomplete ones (see each case's "problems")."""
        return self.found["cases"]

    @property
    def ready_cases(self):
        return [c for c in self.cases if not c["problems"]]

    def case(self, case_id):
        for c in self.cases:
            if c["case_id"] == case_id:
                return c
        raise KeyError(case_id)

    def boxes_csv(self, case_id):
        return Path(self.case(case_id)["boxes_csv"])

    def breakdown_csv(self, case_id):
        path = self.case(case_id)["breakdown_csv"]
        if path is None:
            raise FileNotFoundError(f"{case_id}: no Breakdown.csv next to {self.boxes_csv(case_id).name}")
        return Path(path)

    def video_files(self, case_id):
        """The case's video files that were found on disk."""
        return [Path(v["path"]) for v in self.case(case_id)["videos"] if v["path"]]

    @property
    def videos_dir(self):
        return self.data_root / "videos"

    @property
    def sdsc_dir(self):
        return self.data_root / "sdsc"

    def frames_dir(self, case_id, kind):
        """kind is 'train' (dataset height) or 'review' (larger, for the viewer)."""
        return self.work_dir / f"frames_{kind}" / case_id

    @property
    def segments_path(self):
        return self.work_dir / "segments.json"

    @property
    def log_path(self):
        return self.output_dir / "metadata" / "review_log.jsonl"
