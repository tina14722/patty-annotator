# PyInstaller build of the desktop app. Run: pyinstaller patty_annotator.spec
# macOS: dist/Patty Annotator.app    Windows: dist/Patty Annotator.exe
import sys

NAME = "Patty Annotator"
datas = [("review_ui/*.html", "review_ui"), ("config.example.json", ".")]

a = Analysis(["app_main.py"], datas=datas, excludes=["tkinter", "pytest"])
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=NAME, console=False)
    coll = COLLECT(exe, a.binaries, a.datas, name=NAME)
    app = BUNDLE(
        coll,
        name=f"{NAME}.app",
        bundle_identifier="io.github.tina14722.patty-annotator",
        info_plist={
            # Runs without a Dock icon; the browser page is the interface and has a Quit button.
            "LSUIElement": True,
            "CFBundleShortVersionString": "1.0.0",
        },
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name=NAME, console=False)
