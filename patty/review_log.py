"""Append-only review log. It is the only source of labels; all JSON is derived from it."""
import json
import os
import threading
from datetime import datetime, timezone

LABELS = {"insert", "remove", "exclude"}
# "exclude" marks a stretch of video (first to last frame) that must not be used for training at all, e.g. a
# messy stretch where patties are moved back and forth. It has no key frame of its own; its frame is its first.
EXCLUDE = "exclude"
ACTIONS = {"event", "complete", "reopen", "undo"}
# Refining a saved event. These work on finished segments and never change their status.
EVENT_EDITS = {"span", "drop", "restore", "note"}
# A reviewer's Keep / Reject of another person's event (see review.py). It does not change any segment's state.
REVIEW_ACTIONS = {"decide"}
MAX_NOTE = 500


class ReviewError(ValueError):
    pass


def _check_span(seg, first, last):
    if not isinstance(first, int) or not isinstance(last, int):
        raise ReviewError("Mark both the start and the end.")
    if first > last:
        raise ReviewError("The start must not be after the end.")
    if first < seg["start"] or last >= seg["end"]:
        raise ReviewError("The start and end must be inside this segment.")


def read(path):
    if not path.exists():
        return []
    entries = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries


def replay(entries):
    """Folds the log into per-segment state: status and events."""
    undone = {e["target"] for e in entries if e["action"] == "undo"}
    spans, dropped, notes, edited = {}, set(), {}, {}
    for e in entries:
        if e["action"] in EVENT_EDITS:
            edited[e["target"]] = e.get("reviewer", "")
        if e["action"] == "note":
            notes[e["target"]] = e.get("note", "")
        elif e["action"] == "span":
            spans[e["target"]] = (e["first"], e["last"])
        elif e["action"] == "drop":
            dropped.add(e["target"])
        elif e["action"] == "restore":
            dropped.discard(e["target"])
    state = {}
    for e in entries:
        if e["id"] in undone or e["action"] == "undo" or e["action"] in EVENT_EDITS or e["action"] in REVIEW_ACTIONS:
            continue
        s = state.setdefault(e["video"], {
            "video": e["video"], "case_id": e["case_id"], "start": e["start"], "end": e["end"],
            "source_type": e["source_type"], "phase": e.get("phase", ""), "status": "pending",
            "events": [], "dropped": []})
        action = e["action"]
        if action == "event":
            event = {"id": e["id"], "frame": e["frame"], "label": e["label"], "note": notes.get(e["id"], e.get("note", "")),
                     "by": e.get("reviewer", ""), "edited_by": edited.get(e["id"], "")}
            if e["id"] in spans:
                event["first"], event["last"] = spans[e["id"]]
                if e["label"] == EXCLUDE:
                    event["frame"] = event["first"]
            s["dropped" if e["id"] in dropped else "events"].append(event)
        if action == "complete":
            s["status"] = "complete"
        elif action == "reopen":
            s["status"] = "in_progress"
        elif s["status"] == "pending":
            s["status"] = "in_progress"
    for s in state.values():
        s["events"].sort(key=lambda x: (x["frame"], x["id"]))
    return state


class Log:
    def __init__(self, path, reviewer):
        self.path = path
        self.reviewer = reviewer
        self.lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.entries = read(path)

    def state(self):
        return replay(self.entries)

    def _append(self, entry):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.entries.append(entry)

    def apply(self, seg, action, key="", label="", frame=None, note="", first=None, last=None):
        """Validates one reviewer action against the segment and appends it.

        An event given with `first` and `last` is saved together with its span.
        """
        if action not in ACTIONS:
            raise ReviewError(f"Unknown action: {action}")
        with self.lock:
            current = self.state().get(seg["video"], {"status": "pending", "events": []})
            locked = current["status"] == "complete"
            entry = {"id": (self.entries[-1]["id"] + 1) if self.entries else 1,
                     "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "reviewer": self.reviewer, "video": seg["video"], "case_id": seg["case_id"],
                     "start": seg["start"], "end": seg["end"], "source_type": seg["source_type"],
                     "phase": seg.get("phase", ""), "action": action, "key": key, "note": note}
            if action == "event":
                if locked:
                    raise ReviewError("This segment is finished. Press O to reopen it first.")
                if label == EXCLUDE:
                    if first is None or last is None:
                        raise ReviewError("Mark the first and the last frame of the part to exclude.")
                    frame = first
                if frame is None or not seg["start"] <= frame < seg["end"]:
                    raise ReviewError(f"Frame {frame} is outside this segment.")
                entry["frame"] = frame
                if label not in LABELS:
                    raise ReviewError(f"Label must be insert, remove or exclude: {label}")
                entry["label"] = label
                if first is not None or last is not None:
                    _check_span(seg, first, last)
                    if not first <= frame <= last:
                        raise ReviewError("The key frame must be between the first and the last frame.")
            elif action == "complete" and locked:
                raise ReviewError("This segment is already finished.")
            elif action == "reopen" and not locked:
                raise ReviewError("This segment is not finished, so it does not need reopening.")
            elif action == "undo":
                if locked:
                    raise ReviewError("This segment is finished. Press O to reopen it before undoing.")
                live = [x["id"] for x in current["events"]]
                if not live:
                    raise ReviewError("There is nothing to undo.")
                entry["target"] = max(live)
            self._append(entry)
            if action == "event" and first is not None:
                self._append({**{k: entry[k] for k in ("reviewer", "video", "case_id", "start", "end", "source_type", "phase")},
                              "id": entry["id"] + 1, "ts": entry["ts"], "action": "span", "target": entry["id"],
                              "first": first, "last": last})
            return entry

    def decide(self, seg, changes):
        """Appends a reviewer's decisions [(event key, "keep" | "reject" | "clear")] on other people's events."""
        with self.lock:
            ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for key, decision in changes:
                self._append({"id": (self.entries[-1]["id"] + 1) if self.entries else 1, "ts": ts,
                              "reviewer": self.reviewer, "video": seg["video"], "case_id": seg["case_id"],
                              "start": seg["start"], "end": seg["end"], "source_type": seg["source_type"],
                              "phase": seg.get("phase", ""), "action": "decide", "target": key, "decision": decision})

    def edit_event(self, seg, action, target, first=None, last=None, note=None):
        """Sets the first and last frame (both included) of a saved event, replaces its note, or drops or
        restores it."""
        if action not in EVENT_EDITS:
            raise ReviewError(f"Unknown action: {action}")
        with self.lock:
            current = self.state().get(seg["video"], {"events": [], "dropped": []})
            pool = current["dropped"] if action == "restore" else current["events"]
            event = next((e for e in pool if e["id"] == target), None)
            if event is None:
                raise ReviewError(f"Event {target} is not available.")
            entry = {"id": self.entries[-1]["id"] + 1,
                     "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "reviewer": self.reviewer, "video": seg["video"], "case_id": seg["case_id"],
                     "start": seg["start"], "end": seg["end"], "source_type": seg["source_type"],
                     "phase": seg.get("phase", ""), "action": action, "target": target}
            if action == "span":
                _check_span(seg, first, last)
                if event["label"] != EXCLUDE and not first <= event["frame"] <= last:
                    raise ReviewError("The key frame must be between the first and the last frame.")
                entry["first"], entry["last"] = first, last
            if action == "note":
                note = " ".join(str(note or "").split())
                if len(note) > MAX_NOTE:
                    raise ReviewError(f"Keep the note under {MAX_NOTE} characters.")
                entry["note"] = note
            self._append(entry)
            return entry
