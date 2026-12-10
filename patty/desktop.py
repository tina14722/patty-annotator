"""Desktop entry point: prepares the work folder, starts the local server and opens the browser.

If the app is already running for the same work folder, it only opens the browser again. The packaged macOS
app runs inside a Cocoa event loop (see macapp.py) so that it has a Dock icon and reopens the page.
"""
import argparse
import json
import os
import shutil
import sys
import threading
import traceback
import urllib.request
import webbrowser
from pathlib import Path

from . import server, workspace
from .config import Config

PORTS = range(8765, 8786)


def default_workspace():
    return Path(os.environ.get("PATTY_WORKSPACE") or Path.home() / "Patty Annotator")


def prepare_workspace(folder):
    folder.mkdir(parents=True, exist_ok=True)
    config = folder / "config.json"
    if not config.exists():
        shutil.copyfile(server.ROOT / "config.example.json", config)
    cfg = Config(config)
    workspace.setup(cfg)
    return cfg


def running_instance(port, folder):
    """True when this port already serves Patty Annotator for `folder`."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hello", timeout=0.5) as r:
            info = json.loads(r.read())
    except (OSError, ValueError):
        return False
    return info.get("app") == "patty-annotator" and Path(info.get("workspace", "")) == folder


def start(cfg):
    """Binds the first free port. Returns (httpd, app, url), or (None, None, url) if already running."""
    folder = cfg.path.parent
    for port in PORTS:
        if running_instance(port, folder):
            return None, None, f"http://127.0.0.1:{port}/"
        try:
            app = server.App(cfg)
            httpd = server.Server(("127.0.0.1", port), server.make_handler(app))
        except OSError:
            continue
        app.on_quit = httpd.shutdown
        return httpd, app, f"http://127.0.0.1:{port}/"
    raise OSError(f"No free port between {PORTS.start} and {PORTS.stop - 1}.")


def smoke_test(cfg):
    """Starts the server, requests the main pages and stops. Used to check a packaged build."""
    httpd, app, url = start(cfg)
    if httpd is None:
        raise SystemExit("An instance is already running for this work folder.")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        for path in ("", "label", "refine", "api/home", "api/state"):
            with urllib.request.urlopen(url + path, timeout=10) as r:
                assert r.status == 200, path
        home = app.home()
        assert home["ffmpeg"], "ffmpeg is missing from the build"
        print("smoke test passed:", url, "cases:", [c["case_id"] for c in home["cases"]], flush=True)
    finally:
        httpd.shutdown()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Patty Annotator")
    ap.add_argument("--workspace", default=None, help="work folder (default: ~/Patty Annotator)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--smoke-test", action="store_true")
    args = ap.parse_args(argv)
    folder = Path(args.workspace).resolve() if args.workspace else default_workspace()
    folder.mkdir(parents=True, exist_ok=True)
    if not args.smoke_test and (sys.stdout is None or getattr(sys, "frozen", False)):
        log = open(folder / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    cfg = prepare_workspace(folder)
    if args.smoke_test:
        try:
            smoke_test(cfg)
        except BaseException:
            # A windowed build has no console, so keep the error in a file and exit without a dialog.
            (folder / "smoke-test-error.log").write_text(traceback.format_exc(), encoding="utf-8")
            raise SystemExit(1)
        return
    httpd, app, url = start(cfg)
    if httpd is None:
        if not args.no_browser:
            webbrowser.open(url)
        return
    print(f"Serving {folder} at {url}", flush=True)
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        from . import macapp
        macapp.run(httpd, app, url, open_browser=not args.no_browser)
        return
    if not args.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
