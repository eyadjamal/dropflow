"""Packaged-build check: DropFlow --selftest (writes selftest.log in the data folder)."""
from pathlib import Path
import importlib
import sys
import tempfile
import urllib.request


def run():
    import engine
    lines, failed = [], False

    def check(name, work):
        nonlocal failed
        try:
            lines.append(f"PASS {name}: {work() or ''}")
        except Exception as exc:
            failed = True
            lines.append(f"FAIL {name}: {exc!r}")

    lines.append(f"DropFlow {engine.APP_VERSION} · Python {sys.version.split()[0]} · frozen={getattr(sys, 'frozen', False)}")
    for module in ("PySide6.QtWidgets", "PySide6.QtNetwork", "PySide6.QtSvg", "segno", "pymupdf", "docx", "pptx", "openpyxl",
                   "reportlab", "pytesseract", "arabic_reshaper", "bidi", "imageio_ffmpeg"):
        check("import " + module, lambda: importlib.import_module(module) and "")
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        from PIL import Image
        Image.new("RGB", (320, 240), "#46a").save(folder / "a.png")
        context = engine.JobContext(lambda _: None)

        def pdf():
            out = engine.act_images_to_pdf([folder / "a.png"], {}, context).outputs[0]
            with engine.fitz.open(out) as document:
                assert document.page_count == 1

        def phone():
            from phone_share import PhoneShare
            share = PhoneShare()
            url = share.start([folder / "a.png"], "127.0.0.1")
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                assert opener.open(url + "f/0/a.png", timeout=5).read() == (folder / "a.png").read_bytes()
            finally:
                share.stop()

        def receive():
            from phone_share import PhoneShare
            share = PhoneShare(receive_dir=folder / "in")
            url = share.start([], "127.0.0.1")
            try:
                request = urllib.request.Request(url + "up", data=b"photo", headers={"X-File-Name": "a.jpg"})
                assert urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5).status == 201
                assert (folder / "in" / "a.jpg").read_bytes() == b"photo"
            finally:
                share.stop()

        def preview():
            from compress_preview import make_sample
            action = engine.Action("Compress image", engine.act_compress_image)
            assert make_sample(action, folder / "a.png", 40, context).before

        def on_top():
            """Ask Windows itself whether the setting reached a real window."""
            import ctypes
            from PySide6.QtWidgets import QApplication, QWidget
            from dropflow_ui.theme import keep_on_top
            qt = QApplication.instance() or QApplication([])
            if qt.platformName() != "windows":
                return "skipped, no real window"
            window = QWidget()
            style = ctypes.WinDLL("user32").GetWindowLongW
            style.argtypes = [ctypes.c_void_p, ctypes.c_int]
            for wanted in (True, False):
                keep_on_top(window, wanted)
                assert bool(style(int(window.winId()), -20) & 0x8) == wanted
            window.deleteLater()

        def new_tools():
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import QFile
            QApplication.instance() or QApplication([])
            import undo
            import watermark
            document = engine.act_images_to_pdf([folder / "a.png"], {}, context).outputs[0]
            marked = watermark.watermark_files([document, folder / "a.png"], {"text": "مسودة Draft"}, context).outputs
            engine.act_scan_to_pdf([folder / "a.png"], {}, context)
            pairs = [(marked[1], marked[1].with_name("تجربة 01.png"))]
            engine.act_rename([], {"_rename": pairs}, context)
            assert undo.run(undo.record_rename(pairs), None) == (1, []) and marked[1].exists()
            record = undo.record_outputs([folder / "a.png"], [marked[0]])
            assert undo.run(record, lambda p: QFile.moveToTrash(str(p)))[0] == 1 and not marked[0].exists()

        def mini():
            from PySide6.QtWidgets import QApplication
            from types import SimpleNamespace
            from dropflow_ui.mini import MiniWindow
            QApplication.instance() or QApplication([])
            window = MiniWindow(SimpleNamespace(cfg=engine.load_config()))
            window.place()
            assert not window.grab().isNull()
            window.deleteLater()

        def ffmpeg():
            assert engine._run_hidden([engine._find_ffmpeg(), "-version"]).returncode == 0

        check("images to PDF", pdf)
        check("send to phone", phone)
        check("receive from phone", receive)
        check("compression preview", preview)
        check("watermark, scan, rename and undo", new_tools)
        check("mini mode", mini)
        if sys.platform == "win32":
            check("stay on top", on_top)
        check("FFmpeg", ffmpeg)
    text = "\n".join(lines)
    engine.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (engine.DATA_DIR / "selftest.log").write_text(text, encoding="utf-8")
    print(text)
    return int(failed)
