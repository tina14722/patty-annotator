"""Local review server. Binds to 127.0.0.1 only; nothing leaves the machine."""
import json
import os
import subprocess
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import frames, picker, review, review_log, sdsc, segments as seglib, workspace

# PyInstaller unpacks bundled files under sys._MEIPASS.
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
UI_DIR = ROOT / "review_ui"
PAGES = {"/": "home.html", "/label": "index.html", "/refine": "refine.html"}
DEFAULT_REVIEWER = "your-name"


def reveal(path):
    """Opens a folder, or shows a file in its folder, in Finder / Explorer."""
    path = Path(path)
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
    elif sys.platform == "win32":
        if path.is_file():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.boxes = {}
        self.progress_path = cfg.output_dir / "metadata" / "review_progress.json"
        self.prepare_state = {"running": False, "done": False, "error": None, "case": None, "file": None,
                              "fraction": 0.0}
        self.add_state = {"running": False, "file": None, "fraction": 0.0, "error": None, "message": None}
        self.dialog = threading.Lock()
        self.on_quit = None
        self.reload()

    def reload(self):
        """Rereads the label log and the review queue, e.g. after labels were imported or segments rebuilt."""
        self.log = review_log.Log(self.cfg.log_path, self.cfg.reviewer)
        # Label files of other people, loaded by a reviewer. Empty for someone who only labels.
        self.others = review.load_others(self.cfg)
        queue = seglib.load(self.cfg) if self.cfg.segments_path.exists() else []
        # Labels can name cases whose files are not here (yet); those cannot be shown.
        here = {c["case_id"] for c in self.cfg.refresh()["cases"]
                if (self.cfg.work_dir / "cases" / f"{c['case_id']}.json").exists()}
        everyone = {}
        for o in self.others.values():
            everyone.update(o["state"])
        everyone.update(self.log.state())
        self.queue = [s for s in seglib.with_log(queue, everyone) if s["case_id"] in here]
        self.by_id = {s["video"]: s for s in self.queue}

    def case_boxes(self, case_id):
        if case_id not in self.boxes:
            table = {}
            for b in sdsc.read_boxes(self.cfg.boxes_csv(case_id)):
                if b["label"] == self.cfg.label:
                    table.setdefault(b["frame"], []).append([b["x"], b["y"], b["w"], b["h"], round(b["conf"], 2)])
            self.boxes[case_id] = table
        return self.boxes[case_id]

    def progress(self):
        if self.progress_path.exists():
            return json.loads(self.progress_path.read_text(encoding="utf-8"))
        return None

    def people(self):
        """Everyone who made or changed a record, you first; the pages give each person one color in this order."""
        names = {e.get("reviewer") or "unnamed" for e in self.log.entries} | set(self.others)
        names.discard(self.cfg.reviewer)
        return [self.cfg.reviewer, *sorted(names)]

    def view(self, video, st=None, decided=None):
        """Everyone's events of a segment, grouped, with what the reviewer still has to decide."""
        return review.segment_view(video, self.cfg.reviewer, self.log.state() if st is None else st, self.others,
                                   review.decisions(self.log.entries) if decided is None else decided)

    def state(self):
        st = self.log.state()
        decided = review.decisions(self.log.entries)
        rows, open_total = [], 0
        for s in self.queue:
            live = st.get(s["video"], {})
            row = {**s, "status": live.get("status", "pending"), "n_events": len(live.get("events", []))}
            if self.others:
                v = self.view(s["video"], st, decided)
                row["unresolved"] = v["unresolved"]
                row["n_events"] = len(v["events"])
                row["finished_by"] = [n for n, o in self.others.items()
                                      if o["state"].get(s["video"], {}).get("status") == "complete"]
                open_total += v["unresolved"]
            rows.append(row)
        return {"segments": rows, "progress": self.progress(), "fps": self.cfg.fps, "reviewer": self.cfg.reviewer,
                "people": self.people(), "reviewing": bool(self.others), "others": sorted(self.others),
                "unresolved": open_total}

    def segment(self, video):
        seg = self.by_id[video]
        live = self.log.state().get(video, {})
        table = self.case_boxes(seg["case_id"])
        boxes = {f: table[f] for f in range(seg["start"], seg["end"]) if f in table}
        out = {**seg, "status": live.get("status", "pending"), "events": live.get("events", []),
               "dropped": live.get("dropped", []), "boxes": boxes}
        if self.others:
            out["review"] = self.view(video)
            out["others_status"] = {n: o["state"].get(video, {}).get("status", "pending") for n, o in self.others.items()}
        return out

    def decide(self, video, key, decision):
        seg = self.by_id[video]
        review.decide(self.log, seg, self.view(video), key, decision)
        return self.segment(video)

    def events(self):
        """Every saved event of every segment, in case order, for the refine page."""
        rows = []
        for s in self.log.state().values():
            if s["video"] not in self.by_id:
                continue
            for e in s["events"] + s["dropped"]:
                rows.append({**e, "video": s["video"], "case_id": s["case_id"], "seg_start": s["start"],
                             "seg_end": s["end"], "dropped": e in s["dropped"]})
        rows.sort(key=lambda r: (r["case_id"], r["frame"], r["id"]))
        return {"events": rows, "fps": self.cfg.fps, "reviewer": self.cfg.reviewer, "people": self.people()}

    def home(self):
        st = workspace.status(self.cfg)
        labelled = sum(s["status"] == "complete" for s in self.log.state().values())
        return {**st, "workspace": str(self.cfg.path.parent), "data_dir": str(self.cfg.data_root), "reviewer": self.cfg.reviewer,
                "reviewer_set": self.cfg.reviewer not in ("", DEFAULT_REVIEWER),
                "labels_file": str(self.cfg.log_path), "has_labels": self.cfg.log_path.exists(),
                "finished_segments": labelled, "queued_segments": len(self.queue),
                "prepare": dict(self.prepare_state), "adding": dict(self.add_state),
                "people": self.people() if self.cfg.log_path.exists() else [],
                "imported": workspace.last_import(self.cfg), "exported": workspace.last_export(self.cfg),
                "others": [{"name": n, "source": o["source"], "records": o["records"], "time": o["time"]}
                           for n, o in self.others.items()],
                "unresolved": self.state()["unresolved"] if self.others else 0,
                "final_exported": self._final_info(),
                "export_name": workspace.export_name(), "can_quit": self.on_quit is not None}

    def set_reviewer(self, name):
        name = " ".join(str(name).split())
        if not name or name == DEFAULT_REVIEWER or len(name) > 60:
            raise ValueError("Enter your name (up to 60 characters).")
        raw = json.loads(self.cfg.path.read_text(encoding="utf-8"))
        raw["reviewer"] = name
        tmp = self.cfg.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.cfg.path)
        self.cfg.reviewer = self.log.reviewer = name
        self.others = review.load_others(self.cfg)

    def folder(self, kind, case_id=None):
        if kind == "videos":
            path = self.cfg.videos_dir
        elif kind == "sdsc":
            path = self.cfg.sdsc_dir
        elif kind == "data":
            path = self.cfg.data_root
        elif kind == "case":
            path = Path(self.cfg.case(case_id)["folder"])
        elif kind == "shared":
            path = workspace.shared_dir(self.cfg)
        elif kind == "labels":
            path = self.cfg.log_path if self.cfg.log_path.exists() else self.cfg.log_path.parent
        elif kind == "workspace":
            path = self.cfg.path.parent
        else:
            raise ValueError(f"Unknown folder: {kind}")
        if path.suffix == "":
            path.mkdir(parents=True, exist_ok=True)
        return path

    def add_files(self, kind, paths=None):
        """Shows a file dialog (unless `paths` is given) and places the chosen files in the data folder.

        Returns a message, or None if the user cancelled. Copies that take a while continue in the background.
        """
        if kind not in ("video", "boxes"):
            raise ValueError(f"Unknown file kind: {kind}")
        if self.add_state["running"]:
            raise ValueError("Still adding the previous files. Wait until that finishes.")
        if paths is None:
            if not self.dialog.acquire(blocking=False):
                raise ValueError("A file dialog is already open. Look for it behind the browser window.")
            try:
                paths = picker.choose(kind)
            except picker.Cancelled:
                return None
            finally:
                self.dialog.release()
        plan = picker.check(self.cfg, kind, paths)
        if not plan:
            return "These files are already there."
        self.add_state.update(running=True, file=None, fraction=0.0, error=None, message=None)
        threading.Thread(target=self._add, args=(plan,), daemon=True).start()
        return None

    def add_folder(self, folder=None):
        """Shows a folder dialog (unless `folder` is given) and places the surgeries found in it, each with its
        SDSC files and videos, in the data folder. Returns a message, or None (cancelled, or still copying)."""
        if self.add_state["running"]:
            raise ValueError("Still adding the previous files. Wait until that finishes.")
        if folder is None:
            if not self.dialog.acquire(blocking=False):
                raise ValueError("A file dialog is already open. Look for it behind the browser window.")
            try:
                folder = picker.choose_folder("Choose a surgery folder (or a folder holding several)")
            except picker.Cancelled:
                return None
            finally:
                self.dialog.release()
        plan, cases = picker.check_folder(self.cfg, folder)
        what = f"{len(cases)} surger{'y' if len(cases) == 1 else 'ies'} ({', '.join(cases)})"
        if not plan:
            return f"{what}: these files are already there."
        self.add_state.update(running=True, file=None, fraction=0.0, error=None, message=None)
        threading.Thread(target=self._add, args=(plan, f"Added {what}."), daemon=True).start()
        return None

    def import_chosen(self):
        """Shows a file dialog for a received label file and imports it. Returns a message, or "" if cancelled."""
        if not self.dialog.acquire(blocking=False):
            raise ValueError("A file dialog is already open. Look for it behind the browser window.")
        try:
            paths = picker.choose("labels")
        except picker.Cancelled:
            return ""
        finally:
            self.dialog.release()
        return self.import_files(paths)

    def import_files(self, paths):
        """Loads label files. A file with your own name continues your labels (it replaces them, with a backup);
        a file of anyone else is added next to yours for review, replacing that person's earlier file."""
        if self.cfg.reviewer in ("", DEFAULT_REVIEWER):
            raise ValueError("Enter your name in step 1 first, so your own labels can be told apart from the others.")
        for path in paths:
            if not path.name.lower().endswith(".jsonl"):
                raise ValueError(f"{path.name} is not a label file. Choose the .jsonl files you received.")
        checked = [(path, workspace._read_valid(path)) for path in paths]
        names = [review.owner(entries) for _, entries in checked]
        dup = {n for n in names if names.count(n) > 1}
        if dup:
            raise ValueError(f"Several of these files are labels of {', '.join(sorted(dup))}. Choose one file per person.")
        messages, added = [], []
        for (path, entries), name in zip(checked, names):
            if name == self.cfg.reviewer:
                messages.append(workspace.import_labels(self.cfg, path))
            else:
                added.append(review.add_file(self.cfg, entries, path))
        self.reload()
        if added:
            messages.append(f"Loaded the labels of {', '.join(added)} for review.")
        return " ".join(messages)

    def remove_person(self, name):
        review.remove_person(self.cfg, name)
        self.reload()
        return f"Removed the labels of {name} from this app. Your decisions are kept."

    def _final_info(self):
        path = self.cfg.log_path.parent / "final_exported_to.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def export_final(self, choose=False):
        """Writes final_labels.json, the reviewed labels of everyone, to the export folder."""
        folder = None if choose else workspace.export_folder(self.cfg)
        if folder is None:
            if not self.dialog.acquire(blocking=False):
                raise ValueError("A dialog is already open. Look for it behind the browser window.")
            try:
                folder = picker.choose_folder("Choose the folder to save the final labels in")
            except picker.Cancelled:
                return ""
            finally:
                self.dialog.release()
        info = review.export_final(self.cfg, folder, self.cfg.reviewer, self.log.entries, self.others)
        info["time"] = review.datetime.now().isoformat(timespec="seconds")
        (self.cfg.log_path.parent / "final_exported_to.json").write_text(json.dumps(info), encoding="utf-8")
        few = (f" Note: {info['few']} segment{'s were' if info['few'] != 1 else ' was'} finished by fewer than two "
               "labelers.") if info["few"] else ""
        return f"Exported the final labels ({info['events']} events in {info['segments']} segments) to {info['path']}.{few}"

    def export_chosen(self, choose=False):
        """Copies the label file to the export folder, replacing the previous export.

        The first time, or with `choose`, a folder dialog is shown. Returns a message, or "" if cancelled.
        """
        if not self.cfg.log_path.exists():
            raise ValueError("There are no labels yet.")
        folder = None if choose else workspace.export_folder(self.cfg)
        if folder is not None:
            info = workspace.export_labels(self.cfg, folder)
            return f"Exported {info['records']} records to {info['path']}"
        if not self.dialog.acquire(blocking=False):
            raise ValueError("A dialog is already open. Look for it behind the browser window.")
        try:
            folder = picker.choose_folder("Choose the folder to save your labels in")
        except picker.Cancelled:
            return ""
        finally:
            self.dialog.release()
        info = workspace.export_labels(self.cfg, folder)
        return f"Exported {info['records']} records to {info['path']}"

    def remove_case(self, case_id):
        if self.prepare_state["running"] or self.add_state["running"]:
            raise ValueError("Wait until the files are added or the clips are made, then delete.")
        dest = workspace.remove_case(self.cfg, case_id)
        self.reload()
        return (f"Deleted {case_id} from the app. Its files were moved to {dest} "
                "(delete that folder to free the space). Its labels are kept.")

    def _add(self, plan, done=None):
        st = self.add_state
        try:
            for i, (src, dest) in enumerate(plan):
                st.update(file=src.name, fraction=i / len(plan))
                picker.place(src, dest, lambda x: st.update(fraction=(i + x) / len(plan)))
            st["message"] = done or f"Added {', '.join(src.name for src, _ in plan)}."
        except Exception as err:
            traceback.print_exc()
            st["error"] = f"Could not add {st['file']}: {err}"
        finally:
            st.update(running=False, fraction=1.0)

    def start_prepare(self):
        if self.prepare_state["running"]:
            return
        st = workspace.status(self.cfg)
        if not st["ffmpeg"]:
            raise ValueError("The video tool (ffmpeg) is missing. Please reinstall the app.")
        if not st["ready"]:
            raise ValueError("No case has all its files yet. Add the videos and SDSC files first.")
        self.prepare_state.update(running=True, done=False, error=None, case=None, file=None, fraction=0.0)
        threading.Thread(target=self._prepare, daemon=True).start()

    def _prepare(self):
        st = self.prepare_state
        try:
            st.update(case=None, file="Finding the clips from SDSC", fraction=0.0)
            seglib.add_new_cases(self.cfg)
            for c in self.cfg.ready_cases:
                st.update(case=c["case_id"], file=None, fraction=0.0)
                frames.extract_case(self.cfg, c["case_id"], lambda f, x: st.update(file=f, fraction=x))
            self.reload()
            st.update(done=True, file=None)
        except Exception as err:
            traceback.print_exc()
            st["error"] = str(err) or err.__class__.__name__
        finally:
            st["running"] = False


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, code, body, kind="application/json; charset=utf-8", cache=False):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _local(self):
            host = self.headers.get("Host", "").split(":")[0]
            if host in ("127.0.0.1", "localhost"):
                return True
            self._json({"error": "Local access only"}, 403)
            return False

        def do_GET(self):
            if not self._local():
                return
            url = urlparse(self.path)
            parts = url.path.strip("/").split("/")
            if url.path in PAGES:
                self._send(200, (UI_DIR / PAGES[url.path]).read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/hello":
                self._json({"app": "patty-annotator", "workspace": str(app.cfg.path.parent)})
            elif url.path == "/api/home":
                self._json(app.home())
            elif url.path == "/api/prepare":
                self._json(app.prepare_state)
            elif url.path == "/api/add":
                self._json(app.add_state)
            elif url.path == "/api/events":
                self._json(app.events())
            elif url.path == "/api/state":
                self._json(app.state())
            elif url.path == "/api/segment":
                video = parse_qs(url.query).get("video", [""])[0]
                if video not in app.by_id:
                    self._json({"error": "Segment not found"}, 404)
                else:
                    self._json(app.segment(video))
            elif len(parts) == 3 and parts[0] == "frame" and parts[2].endswith(".jpg") and parts[2][:-4].isdigit():
                try:
                    root = app.cfg.frames_dir(parts[1], "review")
                    app.cfg.case(parts[1])
                    data = (root / f"{int(parts[2][:-4]):06d}.jpg").read_bytes()
                except (KeyError, OSError):
                    self._json({"error": "Frame not found"}, 404)
                    return
                self._send(200, data, "image/jpeg", cache=True)
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            if not self._local():
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            url = urlparse(self.path)
            if url.path in ("/api/reviewer", "/api/open", "/api/add", "/api/add_folder", "/api/import", "/api/export",
                            "/api/prepare", "/api/quit", "/api/remove_case",
                            "/api/remove_person", "/api/export_final"):
                self._home_action(url.path, body)
                return
            if body.get("video") not in app.by_id:
                self._json({"error": "Segment not found"}, 404)
                return
            if url.path == "/api/progress":
                app.progress_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = app.progress_path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"video": body["video"], "frame": body.get("frame")}), encoding="utf-8")
                tmp.replace(app.progress_path)
                self._json({"ok": True})
            elif url.path == "/api/action":
                try:
                    app.log.apply(app.by_id[body["video"]], body.get("action"), body.get("key", ""),
                                  body.get("label", ""), body.get("frame"), body.get("note", ""),
                                  body.get("first"), body.get("last"))
                except review_log.ReviewError as err:
                    self._json({"error": str(err)}, 400)
                    return
                self._json({"segment": app.segment(body["video"]), "state": app.state()})
            elif url.path == "/api/decide":
                try:
                    seg = app.decide(body["video"], body.get("key", ""), body.get("decision", ""))
                except review_log.ReviewError as err:
                    self._json({"error": str(err)}, 400)
                    return
                self._json({"segment": seg, "state": app.state()})
            elif url.path == "/api/edit_event":
                try:
                    app.log.edit_event(app.by_id[body["video"]], body.get("action"), body.get("target"),
                                       body.get("first"), body.get("last"), body.get("note"))
                except review_log.ReviewError as err:
                    self._json({"error": str(err)}, 400)
                    return
                self._json(app.events())
            else:
                self._json({"error": "not found"}, 404)

        def _home_action(self, path, body):
            message = ""
            try:
                if path == "/api/reviewer":
                    app.set_reviewer(body.get("name", ""))
                elif path == "/api/open":
                    reveal(app.folder(body.get("kind"), body.get("case")))
                elif path == "/api/add":
                    message = app.add_files(body.get("kind")) or ""
                elif path == "/api/add_folder":
                    message = app.add_folder() or ""
                elif path == "/api/export":
                    message = app.export_chosen(bool(body.get("choose")))
                elif path == "/api/import":
                    if body.get("choose"):
                        message = app.import_chosen()
                    else:
                        message = workspace.import_labels(app.cfg)
                        app.reload()
                elif path == "/api/prepare":
                    app.start_prepare()
                elif path == "/api/remove_case":
                    message = app.remove_case(body.get("case", ""))
                elif path == "/api/remove_person":
                    message = app.remove_person(body.get("name", ""))
                elif path == "/api/export_final":
                    message = app.export_final(bool(body.get("choose")))
                elif path == "/api/quit":
                    if app.on_quit is None:
                        raise ValueError("Stop the server with Ctrl+C in the terminal.")
                    self._json({"ok": True})
                    threading.Thread(target=app.on_quit, daemon=True).start()
                    return
            except (ValueError, KeyError, OSError) as err:
                self._json({"error": str(err)}, 400)
                return
            self._json({**app.home(), "message": message})

    return Handler


class Server(ThreadingHTTPServer):
    # The viewer prefetches frames in bursts; the default backlog of 5 resets connections.
    request_queue_size = 256


def serve(cfg, port):
    app = App(cfg)
    httpd = Server(("127.0.0.1", port), make_handler(app))
    print(f"Open http://127.0.0.1:{port} in your browser. Press Ctrl+C to quit; records are saved as you go.", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
