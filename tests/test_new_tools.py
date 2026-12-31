"""Watermark, combine, rename, scan and undo, including the ways they can go wrong."""
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from helpers import engine, make_image, make_pdf, new_app, pymupdf, spin
from PIL import Image, ImageChops, ImageDraw
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QMessageBox

import paper_scan
import rename_files
import undo
import watermark
from dropflow_ui import window as window_module
from dropflow_ui.rename_page import RenamePage
from dropflow_ui.scan_page import ScanPage

web = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def context():
    return engine.JobContext(lambda _: None, {"ocr_langs": "eng"})


def ink(before, after):
    """Where two renderings differ, as a box in fractions."""
    a, b = (Image.frombytes("RGB", (p.width, p.height), p.samples) for p in (before, after))
    box = ImageChops.difference(a, b).convert("L").point(lambda v: 255 * (v > 8)).getbbox()
    return box and (box[0] / a.width, box[1] / a.height, box[2] / a.width, box[3] / a.height)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()


class ToolTests(Files):
    def test_watermark_fits_every_page_shape(self):
        source = self.root / "mixed.pdf"
        with pymupdf.open() as document:
            for width, height, turn in ((595, 842, 0), (842, 595, 0), (595, 842, 90), (595, 842, 180), (842, 595, 270), (1684, 2384, 0)):
                document.new_page(width=width, height=height).set_rotation(turn)
            document.new_page(width=700, height=900).set_cropbox(pymupdf.Rect(100, 100, 600, 700))
            document.save(source)
        before = source.read_bytes()
        for position, text in (("diagonal", "مسودة"), ("center", "DRAFT"), ("tile", "Draft مسودة"), ("corner", "DRAFT")):
            out = watermark.watermark_files([source], {"text": text, "position": position, "opacity": 60}, context()).outputs[0]
            with pymupdf.open(source) as a, pymupdf.open(out) as b:
                self.assertEqual(len(a), len(b))
                for x, y in zip(a, b):
                    self.assertEqual((x.rect, x.rotation), (y.rect, y.rotation))
                    left, top, right, bottom = ink(x.get_pixmap(dpi=36), y.get_pixmap(dpi=36))
                    if position == "corner":
                        self.assertTrue(left > .45 and top > .8 and right < 1 and bottom < 1, (left, top, right, bottom))
                    elif position != "tile":
                        self.assertAlmostEqual((left + right) / 2, .5, delta=.03)
                        self.assertAlmostEqual((top + bottom) / 2, .5, delta=.03)
                        self.assertTrue(left > 0 and right < 1 and top > 0 and bottom < 1)
        self.assertEqual(source.read_bytes(), before)

    def test_watermark_on_a_thousand_pages_stays_small(self):
        source = make_pdf(self.root / "long.pdf", 1000)
        out = watermark.watermark_files([source], {"text": "Draft", "skip_first": True}, context()).outputs[0]
        self.assertLess(out.stat().st_size - source.stat().st_size, 1_000_000)
        with pymupdf.open(source) as a, pymupdf.open(out) as b:
            self.assertIsNone(ink(a[0].get_pixmap(dpi=36), b[0].get_pixmap(dpi=36)))
            self.assertTrue(ink(a[999].get_pixmap(dpi=36), b[999].get_pixmap(dpi=36)))
            self.assertEqual(a[500].get_text(), b[500].get_text())

    def test_watermark_images_and_errors(self):
        for name in ("a.jpg", "a.png", "a.webp", "a.bmp"):
            out = watermark.watermark_files([make_image(self.root / name)], {"text": "x", "opacity": 90}, context()).outputs[0]
            with Image.open(out) as result:
                self.assertEqual(result.size, (900, 600))
                self.assertGreater(len(result.convert("RGB").getcolors(900 * 600)), 1)
        with self.assertRaises(ValueError):
            watermark.watermark_files([self.root / "a.jpg"], {"text": "   "}, context())
        stopped = context()
        stopped.cancel()
        with self.assertRaises(engine.Cancelled):
            watermark.watermark_files([make_pdf(self.root / "c.pdf", 40)], {"text": "x"}, stopped)
        self.assertFalse((self.root / "c_watermark.pdf").exists())

    def test_combine_everything_in_order(self):
        from docx import Document
        document = Document()
        document.add_paragraph("From Word")
        document.save(self.root / "b.docx")
        files = [make_pdf(self.root / "a.pdf", 2), self.root / "b.docx", make_image(self.root / "c.png"), self.root / "d.txt"]
        files[3].write_text("From text")
        action = engine.build_actions(files)[1][0]
        self.assertEqual(action.func.__name__, "act_everything_to_pdf")
        out = action.func(files, {}, context()).outputs[0]
        with pymupdf.open(out) as result:
            self.assertEqual(len(result), 5)
            self.assertIn("From Word", result[2].get_text())
            self.assertIn("From text", result[4].get_text())
        (self.root / "bad.pdf").write_bytes(b"no")
        with self.assertRaisesRegex(RuntimeError, "bad.pdf"):
            action.func([files[0], self.root / "bad.pdf"], {}, context())
        self.assertEqual(len(list(self.root.glob("*_combined*"))), 1)  # no half-finished file

    def test_rename_swaps_and_refuses_conflicts(self):
        paths = []
        for name in ("1.txt", "2.txt", "3.txt"):
            (self.root / name).write_text(name)
            paths.append(self.root / name)
        swap = [(paths[0], paths[1]), (paths[1], paths[0])]
        rename_files.rename_all(swap)
        self.assertEqual(paths[0].read_text(), "2.txt")
        rename_files.rename_all([(b, a) for a, b in swap])
        self.assertEqual(paths[0].read_text(), "1.txt")
        plan = rename_files.make_plan(paths[:2], "replace", find="1", replace="3")
        self.assertIn("already exists", plan[0][2])
        plan = rename_files.make_plan([self.root / "a1.txt", self.root / "a2.txt"], "replace", find="1", replace="2")
        self.assertIn("same name", plan[0][2])
        self.assertTrue(rename_files.make_plan(paths[:1], "number", "CON")[0][2])
        self.assertTrue(rename_files.make_plan(paths[:1], "number", "a/b")[0][2])

    def test_rename_failure_puts_everything_back(self):
        paths = [self.root / f"{n}.txt" for n in range(4)]
        for path in paths:
            path.write_text(path.name)
        real, calls = os.rename, []

        def flaky(a, b):
            calls.append(a)
            if len(calls) == 6:
                raise PermissionError("in use")
            real(a, b)
        with mock.patch("rename_files.os.rename", flaky), self.assertRaises(PermissionError):
            rename_files.rename_all([(p, p.with_name("new " + p.name)) for p in paths])
        self.assertEqual({p.name: p.read_text() for p in self.root.iterdir()}, {p.name: p.name for p in paths})

    def test_scan_finds_paper_and_makes_a4(self):
        photo = Image.new("RGB", (1200, 1600), "#5a4030")
        corners = [(200, 260), (980, 200), (1070, 1340), (130, 1400)]
        ImageDraw.Draw(photo).polygon(corners, fill="#efece4")
        ImageDraw.Draw(photo).rectangle((400, 600, 800, 640), fill="#222222")
        photo.save(self.root / "sheet.jpg", quality=92)
        found = paper_scan.find_corners(paper_scan.open_photo(self.root / "sheet.jpg", 900))
        for (x, y), (u, v) in zip(found, corners):
            self.assertLess(abs(x * 1200 - u) + abs(y * 1600 - v), 40)
        out = engine.act_scan_to_pdf([self.root / "sheet.jpg"], {}, context()).outputs[0]
        with pymupdf.open(out) as result:
            self.assertAlmostEqual(result[0].rect.height, 841.9, delta=1)
            pix = result[0].get_pixmap(dpi=50)
            self.assertGreater(min(pix.pixel(5, 5)), 235)  # paper is white, no table left
        Image.new("RGB", (800, 600), "#ffffff").save(self.root / "blank.png")
        self.assertEqual(paper_scan.find_corners(paper_scan.open_photo(self.root / "blank.png")), paper_scan.FULL)

    def test_undo_never_touches_sources(self):
        source, made = make_image(self.root / "a.png"), make_image(self.root / "b.png")
        record = undo.record_outputs([source], [source, made, self.root])
        self.assertEqual(list(record["files"]), [str(made)])
        self.assertEqual(undo.edited_since(record), [])
        made.write_bytes(b"edited by the user")
        self.assertEqual(undo.edited_since(record), ["b.png"])
        store = undo.Store(self.root / "undo")
        store.save("abc", record)
        self.assertEqual(store.load("abc"), record)
        store.keep_only([])
        self.assertIsNone(store.load("abc"))
        self.assertIsNone(store.load("../evil"))


class WindowTests(Files):
    def setUp(self):
        super().setUp()
        self.app = new_app(mini=False, watermark={})
        self.bin = self.root / "bin"
        self.bin.mkdir()
        patch = mock.patch.object(window_module, "move_to_bin", lambda p: bool(p.rename(self.bin / p.name)))
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        self.win.phone.share.stop()
        if hasattr(self.win.flow, "dispose"):
            self.win.flow.dispose()
        if self.app.mini:
            self.app.mini.hide()
            self.app.mini.deleteLater()
        self.win.hide()
        self.win.deleteLater()
        spin()
        super().tearDown()

    @property
    def win(self):
        return self.app.window

    def action(self, name):
        return next(a for a in engine.build_actions(self.win.paths)[1] if a.func.__name__ == name)

    def finish(self):
        spin(lambda: self.win.job is None)
        spin()

    def test_thumbnails_reorder_and_remove(self):
        files = [make_pdf(self.root / "a.pdf"), make_pdf(self.root / "b.pdf", 1), make_image(self.root / "c.png")]
        self.win.open_paths(files)
        strip = self.win.flow.strip
        spin(lambda: len(strip.pictures) == 3)
        self.assertIn("3 pages", strip.detail(files[0]))
        self.assertIn("1 page", strip.detail(files[1]))
        strip.move(2, 0)
        self.assertEqual([p.name for p in self.win.paths], ["c.png", "a.pdf", "b.pdf"])
        strip.remove(0)
        spin()
        self.assertEqual([p.name for p in self.win.paths], ["a.pdf", "b.pdf"])
        self.win.start(self.action("act_merge_pdfs"), {})
        self.finish()
        self.assertEqual(self.win.items[0].status, "Done")

    def test_watermark_page_remembers_text(self):
        self.win.open_paths([make_pdf(self.root / "a.pdf")])
        self.win.choose(self.action("act_watermark"))
        page = self.win.flow
        page.run()  # nothing typed yet
        self.assertIsNone(self.win.job)
        page.focus.setText("مكتب إياد")
        spin(lambda: page.preview.picture)
        page.preview.grab()
        page.run()
        self.finish()
        self.assertEqual(self.win.outputs()[0].name, "a_watermark.pdf")
        self.assertEqual(engine.load_config()["watermark"]["text"], "مكتب إياد")

    def test_continue_then_undo(self):
        source = make_pdf(self.root / "a.pdf")
        self.win.open_paths([source])
        self.win.choose(next(a for a in engine.build_actions([source])[1] if "PNG" in a.label))
        self.win.flow.run()
        self.finish()
        folder = self.win.outputs()[0]
        self.win.flow.undo.click()
        spin()
        self.assertFalse(folder.exists())
        self.assertTrue((self.bin / folder.name).exists())
        self.assertEqual(self.win.paths, [source])
        self.assertEqual(self.app.cfg["recent_activity"][0]["status"], "undone")
        self.win.choose(next(a for a in engine.build_actions([source])[1] if "PNG" in a.label))
        self.win.flow.run()
        self.finish()
        self.win.continue_with_result()
        self.assertEqual([p.suffix for p in self.win.paths], [".png"] * 3)

    def test_undo_asks_before_removing_edited_files(self):
        self.win.open_paths([make_image(self.root / "a.png")])
        self.win.start(self.action("act_images_to_pdf"), {})
        self.finish()
        out = self.win.outputs()[0]
        out.write_bytes(b"changed")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask:
            self.win.undo_last()
        ask.assert_called_once()
        self.assertTrue(out.exists())

    def test_rename_and_undo_after_restart(self):
        files = [make_image(self.root / f"IMG_{n}.png") for n in range(12)]
        self.win.open_paths(files)
        self.win.choose(self.action("act_rename"))
        page = self.win.flow
        self.assertIsInstance(page, RenamePage)
        self.assertEqual(page.plan[0][1].name, "001.png")
        page.name.setText("موقع عبدون")
        page.date.setChecked(True)
        spin(lambda: page.go.isEnabled())
        page.date.setChecked(False)
        page.finish()
        self.finish()
        self.assertEqual(self.win.items[0].status, "Done", self.win.items[0].error)
        self.assertTrue((self.root / "موقع عبدون 012.png").exists())
        self.assertFalse(files[0].exists())
        self.app.cfg = engine.load_config()  # as after closing and opening again
        self.app._rebuild()
        spin()
        self.win.go("recent")
        self.win._undo_recent(self.app.cfg["recent_activity"][0])
        spin()
        self.assertTrue(all(f.exists() for f in files))
        self.assertEqual(len(list(self.root.glob("*.png"))), 12)

    def test_phone_scan_becomes_one_pdf(self):
        inbox = self.root / "inbox"
        with mock.patch("dropflow_ui.phone_page.local_addresses", return_value=[("127.0.0.1", "Ethernet")]), \
                mock.patch("dropflow_ui.phone_page.receive_folder", return_value=inbox):
            self.win.phone.open([])
            url = self.win.phone.share.url
            data = make_image(self.root / "p.jpg", "#dddddd", (600, 800)).read_bytes()
            for _ in range(2):
                self.assertEqual(web.open(urllib.request.Request(url + "scan", data=data), timeout=5).status, 201)
            self.assertEqual(web.open(urllib.request.Request(url + "scan-done", data=b""), timeout=5).status, 200)
            spin(lambda: isinstance(self.win.flow, ScanPage))
        page = self.win.flow
        spin(lambda: page.go.isEnabled())
        page._preview()
        page.rotate()
        page.move(1)
        page.editor._put(0, .1, .1)
        page.finish()
        self.finish()
        self.assertEqual(self.win.items[0].status, "Done", self.win.items[0].error)
        out = self.win.outputs()[0]
        self.assertEqual(out.parent, inbox)
        with pymupdf.open(out) as result:
            self.assertEqual(len(result), 2)
        self.assertEqual(len(list((inbox / "Scan photos").glob("*.jpg"))), 2)

    def test_mini_mode(self):
        self.app.enter_mini()
        mini = self.app.mini
        self.assertTrue(mini.isVisible() and not self.win.isVisible())
        self.assertTrue(mini.windowFlags() & Qt.WindowStaysOnTopHint)
        mini.offer([make_image(self.root / "a.png"), make_image(self.root / "b.png")])
        self.assertGreater(len(mini.menu.actions()), 3)
        mini.menu.close()
        mini.pick(self.action("act_images_to_pdf"), True)
        self.finish()
        self.assertEqual(mini.state, "done")
        self.assertFalse(self.win.isVisible())
        mini.grab()
        mini.pick(self.action("act_watermark"), False)  # needs text: the full window opens
        self.assertTrue(self.win.isVisible() and not mini.isVisible())
        self.win.close()
        spin()
        self.assertTrue(mini.isVisible())
        self.app.leave_mini()
        self.assertFalse(mini.isVisible())
        self.assertFalse(engine.load_config()["mini"])

    def test_window_place_is_remembered(self):
        area = self.win.screen().availableGeometry()
        wanted = QRect(area.x() + 20, area.y() + 40, 770, 570)
        self.win.setGeometry(wanted)
        spin(lambda: self.app.cfg.get("window_width") == 770)
        self.app.cfg = engine.load_config()
        fresh = self.app.make_window()
        fresh.restore_place()
        self.assertEqual(fresh.geometry(), wanted)
        self.app.cfg.update(window_x=99999)  # that monitor is gone
        fresh.move(0, 0)
        fresh.restore_place()
        self.assertLess(fresh.x(), 5000)


if __name__ == "__main__":
    unittest.main()
