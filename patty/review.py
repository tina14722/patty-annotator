"""Reviewing the labels of several people.

Each video is labeled by two or more people, each in their own app. A reviewer loads their label files (one per
person, kept in labels_from_others/) next to the reviewer's own log. The label page then shows one track per
person. Every event of another person needs the reviewer's decision, Keep or Reject; events of different people
that overlap form a group, and at most one event of a group may be kept. The reviewer's own events are always
kept. The final label file can only be exported once every group is resolved.

Decisions are records in the reviewer's own log: {"action": "decide", "target": "<person>#<event id>",
"decision": "keep" | "reject" | "clear"}. The last record for a target wins.
"""
import json
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import review_log

DECISIONS = {"keep", "reject", "clear"}
FINAL_NAME = "final_labels.json"


def others_dir(cfg):
    return cfg.path.parent / "labels_from_others"


def owner(entries):
    """The person a label file belongs to: who made most of its records."""
    names = Counter(e.get("reviewer") or "unnamed" for e in entries if e["action"] not in review_log.EVENT_EDITS)
    return names.most_common(1)[0][0] if names else "unnamed"


def _file_for(cfg, name):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._") or "unnamed"
    return others_dir(cfg) / f"{safe}.jsonl"


def add_file(cfg, entries, source):
    """Stores another person's label file, replacing an earlier file of the same person. Returns their name."""
    name = owner(entries)
    folder = others_dir(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    target = _file_for(cfg, name)
    shutil.copyfile(source, target)
    info = _index(cfg)
    info[name] = {"file": target.name, "source": str(Path(source).resolve()), "records": len(entries),
                  "time": datetime.now().isoformat(timespec="seconds")}
    (folder / "index.json").write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
    return name


def remove_person(cfg, name):
    info = _index(cfg)
    if name not in info:
        raise ValueError(f"No labels of {name} are loaded.")
    (others_dir(cfg) / info.pop(name)["file"]).unlink(missing_ok=True)
    (others_dir(cfg) / "index.json").write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")


def _index(cfg):
    path = others_dir(cfg) / "index.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_others(cfg):
    """{name: {"entries", "state", "source", "records"}} for every loaded label file except the reviewer's own."""
    out = {}
    for name, meta in sorted(_index(cfg).items()):
        path = others_dir(cfg) / meta["file"]
        if name == cfg.reviewer or not path.exists():
            continue
        entries = review_log.read(path)
        out[name] = {**meta, "entries": entries, "state": review_log.replay(entries)}
    return out


def decisions(my_entries):
    out = {}
    for e in my_entries:
        if e["action"] == "decide":
            if e["decision"] == "clear":
                out.pop(e["target"], None)
            else:
                out[e["target"]] = e["decision"]
    return out


def _span(e):
    return e.get("first", e["frame"]), e.get("last", e["frame"])


def segment_view(video, me, my_state, others, decided):
    """Every live event of the segment from everyone, grouped by overlap, with what still needs a decision.

    Returns {"events": [...], "groups": [...], "unresolved": n}. Each event has key, person, mine, decision
    ("keep" for your own), group. Each group has keys, kept (count), open (undecided keys), problem (text or "").
    """
    events = []
    for name, st in [(me, my_state), *((n, o["state"]) for n, o in others.items())]:
        for e in st.get(video, {}).get("events", []):
            key = f"{name}#{e['id']}"
            mine = name == me
            events.append({**e, "key": key, "person": name, "mine": mine,
                           "decision": "keep" if mine else decided.get(key)})
    events.sort(key=lambda e: (_span(e)[0], e["person"]))
    # Groups: events of different people whose first-to-last frames overlap, joined transitively.
    parent = list(range(len(events)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(events):
        for j in range(i + 1, len(events)):
            b = events[j]
            if a["person"] != b["person"] and _span(a)[0] <= _span(b)[1] and _span(b)[0] <= _span(a)[1]:
                parent[root(i)] = root(j)
    groups = {}
    for i, e in enumerate(events):
        groups.setdefault(root(i), []).append(e)
    out_groups = []
    for n, members in enumerate(sorted(groups.values(), key=lambda m: _span(m[0])[0])):
        kept = [e for e in members if e["decision"] == "keep"]
        undecided = [e["key"] for e in members if e["decision"] is None]
        if undecided and len(members) > 1:
            problem = "Overlapping labels: keep one, reject the others"
        elif undecided:
            problem = "Keep or reject"
        elif len(kept) > 1:
            problem = f"{len(kept)} kept: only one may stay"
        else:
            problem = ""
        for e in members:
            e["group"] = n
        out_groups.append({"keys": [e["key"] for e in members], "kept": len(kept), "open": undecided,
                           "problem": problem, "people": sorted({e["person"] for e in members})})
    return {"events": events, "groups": out_groups, "unresolved": sum(bool(g["problem"]) for g in out_groups)}


def decide(log, seg, view, key, decision):
    """Records a decision. Keep also rejects every other event of the group that is not your own."""
    if decision not in DECISIONS:
        raise review_log.ReviewError(f"Unknown decision: {decision}")
    target = next((e for e in view["events"] if e["key"] == key), None)
    if target is None or target["mine"]:
        raise review_log.ReviewError("Only another person's event can be kept or rejected.")
    changes = [(key, decision)]
    if decision == "keep":
        changes += [(e["key"], "reject") for e in view["events"]
                    if e["group"] == target["group"] and e["key"] != key and not e["mine"] and e["decision"] != "reject"]
    log.decide(seg, changes)


def final_labels(cfg, me, my_entries, others):
    """The final labels: for every segment, your events plus the kept events of others, and the full history."""
    my_state = review_log.replay(my_entries)
    decided = decisions(my_entries)
    videos = sorted({v for st in [my_state, *(o["state"] for o in others.values())] for v in st})
    segments, unresolved, few = [], 0, []
    for video in videos:
        base = next(st[video] for st in [my_state, *(o["state"] for o in others.values())] if video in st)
        view = segment_view(video, me, my_state, others, decided)
        unresolved += view["unresolved"]
        finished = sorted(n for n, o in others.items() if o["state"].get(video, {}).get("status") == "complete")
        if len(finished) < 2:
            few.append(video)
        final = []
        for e in view["events"]:
            if e["decision"] != "keep":
                continue
            row = {"frame": e["frame"], "label": e["label"], "note": e.get("note", ""), "by": e["person"],
                   "source": e["key"], "kept_by": me}
            if "first" in e:
                row["first"], row["last"] = e["first"], e["last"]
            final.append(row)
        segments.append({k: base[k] for k in ("video", "case_id", "start", "end", "source_type", "phase")}
                        | {"finished_by": finished, "reviewer_status": my_state.get(video, {}).get("status", "pending"),
                           "events": final})
    doc = {"format": "patty-final-labels", "version": 1,
           "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "reviewer": me, "labelers": sorted(others), "fps": cfg.fps,
           "frames": "procedure frames (15 fps from the start of the case); first and last are both included",
           "segments": segments,
           "history": {"reviewer": my_entries, "labelers": {n: o["entries"] for n, o in others.items()}}}
    return doc, unresolved, few


def export_final(cfg, folder, me, my_entries, others):
    """Writes final_labels.json into `folder`. Refused while any group is unresolved."""
    if not others:
        raise ValueError("Load the label files of the people who labeled first (step 3 on the home page).")
    doc, unresolved, few = final_labels(cfg, me, my_entries, others)
    if unresolved:
        raise ValueError(f"{unresolved} overlapping or undecided event group{'s are' if unresolved != 1 else ' is'} "
                         "not resolved yet. Open the label page and use “Next to resolve”.")
    target = Path(folder) / FINAL_NAME
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(target)
    events = sum(len(s["events"]) for s in doc["segments"])
    return {"path": str(target.resolve()), "segments": len(doc["segments"]), "events": events, "few": len(few)}
