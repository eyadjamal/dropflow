import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from helpers import engine, make_image, make_pdf, new_app, pymupdf, qt, spin
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QKeySequence
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QLineEdit, QPushButton

from dropflow_ui import settings_page, theme
from dropflow_ui.organizer import OrganizerPage
from dropflow_ui.strings import description, title


def texts(widget):
    return [getattr(w, "full", "") or w.text() for w in widget.findChildren(QLabel)]


class UiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        self.app = new_app()

    def tearDown(self):
        self.app.window.phone.share.stop()
        if hasattr(self.app.window.flow, "dispose"):
            self.app.window.flow.dispose()
        self.app.window.hide()
        self.app.window.deleteLater()
        spin()
        self.tmp.cleanup()

    @property
    def win(self):
        return self.app.window

    def action(self, name):
        return next(a for a in engine.build_actions(self.win.paths)[1] if a.func.__name__ == name or a.label == name)

    def finish(self):
        spin(lambda: self.win.job is None)

    def test_drop_choose_convert_and_result(self):
        pdf = make_pdf(self.root / "report.pdf")
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(pdf))])
        self.win.dropEvent(QDropEvent(QPointF(400, 300), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))
        spin(lambda: self.win.paths)
        self.win.choose(self.action("Export pages as PNG"))
        self.win.flow.run()
        self.finish()
        self.assertEqual(self.win.items[0].status, "Done")
        self.assertEqual(len(list(Path(self.win.outputs()[0]).glob("*.png"))), 3)
        self.assertIn("All done", texts(self.win.flow))
        self.assertEqual(len(self.app.cfg["recent_activity"]), 1)
        self.assertTrue(pdf.exists())

    def test_every_action_has_plain_text(self):
        samples = [["a.pdf"], ["a.pdf", "b.pdf"], ["a.png"], ["a.png", "b.jpg"], ["a.mp4"], ["a.docx"], ["a.csv"], ["a.zip"], ["a.rar"],
                   ["a.zip", "a.rar"], ["a.pdf", "a.png"]]
        for names in samples:
            paths = [self.root / n for n in names]
            for p in paths:
                p.touch()
            for action in engine.build_actions(paths)[1]:
                self.assertTrue(description(action))
                self.assertNotIn("Universal", title(action))

    def test_search_understands_intent(self):
        self.win.open_paths([make_pdf(self.root / "a.pdf"), make_pdf(self.root / "b.pdf")])
        self.win.flow.search.setText("shrink")
        with mock.patch.object(self.win, "choose") as choose:
            self.win.flow.search.returnPressed.emit()
        self.assertEqual(choose.call_args[0][0].func.__name__, "act_compress_pdfs")

    def test_failed_file_can_be_retried(self):
        broken = self.root / "broken.pdf"
        broken.write_bytes(b"not a pdf")
        self.win.open_paths([make_pdf(self.root / "ok.pdf"), broken])
        self.win.start(self.action("Export pages as JPG"), {"quality": 80})
        self.finish()
        self.assertEqual([i.status for i in self.win.items], ["Done", "Failed"])
        make_pdf(broken)
        self.win.start(self.win.action, self.win.options, retry=True)
        self.finish()
        self.assertEqual([i.status for i in self.win.items], ["Done", "Done"])

    def test_cancel_and_busy_drop(self):
        self.win.open_paths([make_pdf(self.root / "a.pdf")])
        gate = threading.Event()

        def slow(paths, opts, ctx):
            while not gate.wait(.01):
                ctx.check()
        action = engine.Action("Compress PDF", slow)
        self.win.start(action, {})
        with mock.patch.object(self.win, "tell") as tell:
            self.win.open_paths([make_pdf(self.root / "b.pdf")])
        tell.assert_called_once()
        self.assertEqual(len(self.win.paths), 1)
        self.win.cancel()
        self.finish()
        self.assertEqual(self.win.items[0].status, "Cancelled")

    def test_options_presets_and_destination(self):
        self.win.open_paths([make_image(self.root / "a.jpg", None)])
        action = self.action("act_compress_image")
        out = self.root / "out"
        self.app.cfg["output_defaults"] = {"act_compress_image": {"folder": str(out), "pattern": "{name}-small"}}
        self.win.choose(action)
        self.assertEqual(self.win.flow.getters["quality"](), 70)
        self.win.flow.run()
        self.finish()
        self.assertEqual([p.name for p in out.iterdir()], ["a-small.jpg"])

    def test_organizer_reorders_rotates_and_saves(self):
        self.win.open_paths([make_pdf(self.root / "a.pdf")])
        self.win.choose(self.action("act_organize_pdf"))
        page = self.win.flow
        self.assertIsInstance(page, OrganizerPage)
        spin(lambda: len(page.images) == 3)
        page.move(0, 2)
        page.rotate(90)
        page.list.setCurrentRow(0)
        page.remove()
        page.undo()
        page.finish()
        self.win.flow.run()
        self.finish()
        with pymupdf.open(self.win.outputs()[0]) as result:
            self.assertEqual([p.get_text().split("\n")[0] for p in result], ["Page 2", "Page 3", "Page 1"])
            self.assertEqual(result[2].rotation, 90)

    def test_password_dialog_round_trip(self):
        archive = self.root / "a.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("x.txt", "x")
        self.win.open_paths([archive])
        answers = []

        def ask(paths, opts, ctx):
            answers.append(ctx.ask_password(str(archive), "ZIP"))
            return engine.Result("ok", [archive])

        def reply(dialog):
            next(e for e in dialog.findChildren(QLineEdit)).setText("pass")
            return True
        with mock.patch.object(QDialog, "exec", reply):
            self.win.start(engine.Action("Extract", ask), {})
            self.finish()
        self.assertEqual(answers, ["pass"])

    def test_send_results_to_phone(self):
        image = make_image(self.root / "a.png")
        with mock.patch("dropflow_ui.phone_page.local_addresses", return_value=[("127.0.0.1", "Ethernet")]):
            self.win.send_to_phone([image])
            url = self.win.phone.share.url
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            self.assertTrue(self.win.phone.qr.matrix)
            self.win.phone.open([make_image(self.root / "b.png")])
            self.assertEqual(len(self.win.phone.paths), 2)
        self.win.phone.stop()
        self.assertFalse(self.win.phone.share.running)
        with mock.patch("dropflow_ui.phone_page.local_addresses", return_value=[]):
            self.win.phone.open([image])
        self.assertTrue(any("No network" in t for t in texts(self.win.phone)))

    def test_received_files_go_to_conversion(self):
        inbox = self.root / "inbox"
        with mock.patch("dropflow_ui.phone_page.local_addresses", return_value=[("127.0.0.1", "Ethernet")]), \
                mock.patch("dropflow_ui.phone_page.receive_folder", return_value=inbox):
            self.win.go("phone")
            page = self.win.phone
            page.open([])
            self.assertTrue(page.convert.isHidden())
            inbox.mkdir()
            photo = make_image(inbox / "photo.jpg")
            page.share.on_event("received", str(photo))
            spin()
            self.assertFalse(page.convert.isHidden())
            self.assertIn("photo.jpg", texts(page))
            page.convert.click()
        self.assertEqual(self.win.paths, [photo])
        self.assertEqual(page.received, [])

    def test_compression_preview_matches_the_real_result(self):
        image = make_image(self.root / "a.jpg", None)
        self.win.open_paths([image])
        self.win.choose(self.action("act_compress_image"))
        panel = self.win.flow.compare
        spin(lambda: panel.sample)
        first = panel.sample.after
        panel.sample = None
        next(b for b in self.win.flow.findChildren(QPushButton) if b.text() == "Small file").click()
        spin(lambda: panel.sample)
        self.assertLess(panel.sample.after, first)
        expected = panel.sample.after
        self.win.flow.run()
        self.finish()
        self.assertEqual(self.win.outputs()[0].stat().st_size, expected)
        self.assertEqual({p.name for p in self.root.iterdir()}, {"a.jpg", "a_dropflow.jpg"})

    def test_long_pdf_preview_is_an_estimate(self):
        from compress_preview import make_sample
        path = self.root / "long.pdf"
        noise = make_image(self.root / "n.jpg", None, (1800, 1200))
        with pymupdf.open() as document:
            for _ in range(14):
                document.new_page(width=420, height=300).insert_image((0, 0, 420, 300), filename=noise)
            document.save(path)
        action = engine.Action("Compress PDF", engine.act_compress_pdfs)
        sample = make_sample(action, path, 40, engine.JobContext(lambda _: None))
        self.assertTrue(sample.estimated)
        self.assertLess(sample.after, sample.before)
        self.assertEqual(sample.left.size, sample.right.size)
        short = make_sample(action, make_pdf(self.root / "s.pdf"), 40, engine.JobContext(lambda _: None))
        self.assertFalse(short.estimated)

    def test_themes_and_arabic_rebuild_keep_files(self):
        self.win.open_paths([make_pdf(self.root / "a.pdf")])
        for key, _ in theme.CHOICES:
            self.app.cfg["theme"] = key
            self.app._rebuild()
            spin()
            self.assertEqual(len(self.win.paths), 1)
        self.win.settings.set_language("ar")
        spin()
        self.assertEqual(self.win.layoutDirection(), Qt.RightToLeft)
        self.assertIn("ماذا تريد أن تفعل؟", texts(self.win.flow))

    def test_app_icon_is_the_square_logo(self):
        sizes = {(s.width(), s.height()) for s in self.app.picture.availableSizes()}
        self.assertEqual(sizes, {(64, 64), (256, 256)})

    def test_stay_on_top_applies_at_once_and_is_remembered(self):
        text = "Keep DropFlow on top of other windows"
        box = next(b for b in self.win.settings.findChildren(QCheckBox) if b.text() == text)
        self.assertFalse(box.isChecked())
        with mock.patch("dropflow_ui.theme.keep_on_top") as keep:
            box.click()
            keep.assert_called_once_with(self.win, True)
            self.assertTrue(engine.load_config()["stay_on_top"])
            self.app._rebuild()  # a new theme or language must keep it
            self.assertEqual(keep.call_args[0], (self.win, True))
        theme.keep_on_top(self.win, True)
        self.assertTrue(self.win.isVisible())
        theme.keep_on_top(self.win, False)
        self.assertTrue(self.win.isVisible())

    def test_shortcut_text(self):
        for text, expected in (("Ctrl+Shift+D", "ctrl+shift+d"), ("Ctrl+Alt+Space", "ctrl+alt+space"), ("Meta+PgUp", "win+pageup"), ("Ctrl+,", "ctrl+comma")):
            value = settings_page.to_hotkey(QKeySequence(text))
            self.assertEqual(value, expected)
            self.assertEqual(engine.parse_hotkey(value)[2], "")
            self.assertEqual(settings_page.from_hotkey(value), QKeySequence(text))


if __name__ == "__main__":
    unittest.main()
