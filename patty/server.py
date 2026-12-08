"""Local review server. Binds to 127.0.0.1 only; nothing leaves the machine."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import review_log, sdsc, segments as seglib

UI_DIR = Path(__file__).parent.parent / "review_ui"
PAGES = {"/": "index.html", "/refine": "refine.html"}


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.log = review_log.Log(cfg.log_path, cfg.reviewer)
        self.queue = seglib.with_log(seglib.load(cfg), self.log.state())
        self.by_id = {s["video"]: s for s in self.queue}
        self.boxes = {}
        self.progress_path = cfg.output_dir / "metadata" / "review_progress.json"

    def case_boxes(self, case_id):
        if case_id not in self.boxes:
            table = {}
            for b in sdsc.read_boxes(self.cfg.sdsc_dir(case_id)):
                if b["label"] == self.cfg.label:
                    table.setdefault(b["frame"], []).append([b["x"], b["y"], b["w"], b["h"], round(b["conf"], 2)])
            self.boxes[case_id] = table
        return self.boxes[case_id]

    def progress(self):
        if self.progress_path.exists():
            return json.loads(self.progress_path.read_text(encoding="utf-8"))
        return None

    def state(self):
        st = self.log.state()
        rows = []
        for s in self.queue:
            live = st.get(s["video"], {})
            rows.append({**s, "status": live.get("status", "pending"), "n_events": len(live.get("events", []))})
        return {"segments": rows, "progress": self.progress(), "fps": self.cfg.fps, "reviewer": self.cfg.reviewer}

    def segment(self, video):
        seg = self.by_id[video]
        live = self.log.state().get(video, {})
        table = self.case_boxes(seg["case_id"])
        boxes = {f: table[f] for f in range(seg["start"], seg["end"]) if f in table}
        return {**seg, "status": live.get("status", "pending"), "events": live.get("events", []),
                "not_events": live.get("not_events", []), "unclear": live.get("unclear", []), "boxes": boxes}

    def events(self):
        """Every saved event of every segment, in case order, for the refine page."""
        rows = []
        for s in self.log.state().values():
            for e in s["events"] + s["dropped"]:
                rows.append({**e, "video": s["video"], "case_id": s["case_id"], "seg_start": s["start"],
                             "seg_end": s["end"], "dropped": e in s["dropped"]})
        rows.sort(key=lambda r: (r["case_id"], r["frame"], r["id"]))
        return {"events": rows, "fps": self.cfg.fps}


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
            elif url.path == "/api/edit_event":
                try:
                    app.log.edit_event(app.by_id[body["video"]], body.get("action"), body.get("target"),
                                       body.get("first"), body.get("last"))
                except review_log.ReviewError as err:
                    self._json({"error": str(err)}, 400)
                    return
                self._json(app.events())
            else:
                self._json({"error": "not found"}, 404)

    return Handler


class Server(ThreadingHTTPServer):
    # The viewer prefetches frames in bursts; the default backlog of 5 resets connections.
    request_queue_size = 256


def serve(cfg, port):
    app = App(cfg)
    httpd = Server(("127.0.0.1", port), make_handler(app))
    print(f"Open http://127.0.0.1:{port} to start reviewing, or http://127.0.0.1:{port}/refine to review saved events. Press Ctrl+C to quit; records are saved as you go.", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
