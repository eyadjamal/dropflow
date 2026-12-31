"""Runs the menu's real conversions once, through the same batch code as the app."""
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from helpers import engine, make_image, make_pdf
from batch_jobs import ItemResult, execute

OPTIONS = {"video_options": {"quality": 28, "resolution": "480p", "target_mb": "", "gpu": False},
           "media_options": {"format": "mp3"}, "office_options": {"target": "txt"}}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_menu(self, paths):
        before = {p: p.read_bytes() for p in paths if p.is_file()}
        for action in engine.build_actions(paths)[1]:
            name = action.func.__name__
            if "ocr" in name and not engine._find_tesseract():
                continue
            if name == "act_rename":  # changes the originals; see test_new_tools.py
                continue
            options = {"text": "Draft"} if name == "act_watermark" else {"_pdf_plan": [{"source": str(paths[0]), "number": 0, "rotation": 0}]} if name == "act_organize_pdf" else {}
            if action.ask:
                options[action.ask[0]] = action.ask[4]
            if action.ask_text:
                options[action.ask_text[0]] = "1-2"
            for flag, values in OPTIONS.items():
                if getattr(action, flag):
                    options.update(values)
            if action.office_options and paths[0].suffix in (".csv", ".json"):
                options["target"] = "xlsx"
            with self.subTest(action=action.label, file=paths[0].suffix):
                items = [ItemResult(p, index=n) for n, p in enumerate(paths, 1)]
                execute(action, items, options, engine.JobContext(lambda _: None, {"ocr_langs": "eng"}), lambda _: None, engine.Cancelled)
                for item in items:
                    self.assertIn(item.status, ("Done", "Unchanged"), f"{action.label}: {item.error}")
                    for output in item.outputs:
                        self.assertTrue(Path(output).exists())
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data, "original changed")

    def test_pdfs(self):
        self.run_menu([make_pdf(self.root / "a.pdf"), make_pdf(self.root / "b.pdf")])

    def test_images_and_mixed(self):
        images = [make_image(self.root / "a.png"), make_image(self.root / "b.jpg", None)]
        self.run_menu(images)
        self.run_menu([make_pdf(self.root / "c.pdf"), images[0]])

    def test_documents_and_data(self):
        from docx import Document
        document = Document()
        document.add_paragraph("Hello مرحبا")
        document.save(self.root / "a.docx")
        self.run_menu([self.root / "a.docx"])
        (self.root / "a.csv").write_text("a,b\n1,2\n")
        (self.root / "a.json").write_text(json.dumps([{"a": 1}]))
        self.run_menu([self.root / "a.csv"])
        self.run_menu([self.root / "a.json"])

    def test_archives_and_folders(self):
        with zipfile.ZipFile(self.root / "a.zip", "w") as archive:
            archive.writestr("x/y.txt", "y")
        self.run_menu([self.root / "a.zip"])
        folder = self.root / "folder"
        folder.mkdir()
        shutil.copy(self.root / "a.zip", folder)
        self.run_menu([folder])

    def test_video(self):
        video = self.root / "a.mp4"
        subprocess.run([engine._find_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x480:rate=15:duration=2", "-f", "lavfi",
                        "-i", "sine=duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
        self.run_menu([video])


if __name__ == "__main__":
    unittest.main()
