import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import engine, new_app, spin
import app_update

DATA = b"installer" * 50000
SHA = hashlib.sha256(DATA).hexdigest()
URL = app_update.DOWNLOADS + "v9.1.0/DropFlow-Setup-9.1.0.exe"


def asset(**changes):
    return {"name": "DropFlow-Setup-9.1.0.exe", "browser_download_url": URL, "size": len(DATA), "digest": "sha256:" + SHA, **changes}


def info(**changes):
    return app_update.UpdateInfo(**{"version": "9.1.0", "url": "https://github.com/x", "installer": URL, "size": len(DATA), "sha256": SHA, **changes})


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patch = mock.patch("app_update.update_folder", return_value=Path(self.tmp.name) / "update")
        patch.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(patch.stop)

    def fetch(self, data=DATA):
        return mock.patch("app_update.urllib.request.urlopen", return_value=io.BytesIO(data))

    def test_versions(self):
        self.assertTrue(app_update.is_newer("v4.0.10", "4.0.9"))
        self.assertFalse(app_update.is_newer("v4.0.1", "4.0.1"))

    def test_only_a_verified_installer_from_this_repository_is_offered(self):
        self.assertEqual(app_update.find_installer([asset()], "9.1.0"), (URL, len(DATA), SHA))
        for bad in (asset(name="other.exe"), asset(browser_download_url="https://evil.example/DropFlow-Setup-9.1.0.exe"),
                    asset(digest=None), asset(digest="md5:1"), asset(size=0), asset(size="5"), "text"):
            self.assertEqual(app_update.find_installer([bad], "9.1.0"), ("", 0, ""))
        self.assertEqual(app_update.find_installer(None, "9.1.0"), ("", 0, ""))

    def test_download_accepts_only_the_exact_file(self):
        steps = []
        with self.fetch():
            path = app_update.download(info(), steps.append)
        self.assertEqual(path.read_bytes(), DATA)
        self.assertEqual(steps[-1], 100)
        for data in (DATA[:-1], DATA + b"x", b"X" + DATA[1:]):
            with self.fetch(data), self.assertRaises(RuntimeError):
                app_update.download(info())
            self.assertFalse(app_update.update_folder().exists())

    def test_installer_is_checked_again_before_it_runs(self):
        with self.fetch():
            path = app_update.download(info())
        with mock.patch("app_update.subprocess.Popen") as run, mock.patch.dict("os.environ", {"_PYI_ARCHIVE_FILE": "old"}):
            app_update.start_installer(path, info())
            self.assertIn("/RELAUNCH=1", run.call_args[0][0])
            self.assertNotIn("_PYI_ARCHIVE_FILE", run.call_args[1]["env"])
            path.write_bytes(b"changed")
            with self.assertRaises(RuntimeError):
                app_update.start_installer(path, info())
            self.assertEqual(run.call_count, 1)

    def test_banner_download_install_and_quit(self):
        app = new_app()
        window = app.window
        self.addCleanup(window.deleteLater)
        self.assertTrue(window.update_banner.isHidden())
        with mock.patch("app_update.check_latest", return_value=info()):
            app.check_updates(asked=True)
            spin(lambda: app.update)
        self.assertFalse(window.update_banner.isHidden())
        self.assertIn("9.1.0", window.update_text.text())
        window.update_later.click()
        self.assertTrue(window.update_banner.isHidden())
        with mock.patch("app_update.can_install", return_value=False), mock.patch.object(engine, "open_url") as page:
            app.install_update()
            page.assert_called_once()
        with mock.patch("app_update.can_install", return_value=True), mock.patch("app_update.start_installer") as start, \
                mock.patch.object(app, "quit") as quit_app:
            with self.fetch(b"damaged"):
                app.install_update()
                spin(lambda: app.update_state == "failed")
            start.assert_not_called()
            with self.fetch():
                app.install_update()
                spin(lambda: quit_app.called)
            start.assert_called_once()

    def test_failed_check_is_retried_and_does_not_count(self):
        app = new_app(last_update_check=0, check_updates=True)
        self.addCleanup(app.window.deleteLater)
        with mock.patch("app_update.check_latest", side_effect=OSError):
            app.check_updates()
            spin(lambda: not app.checking)
        self.assertEqual(app.cfg["last_update_check"], 0)
        with mock.patch("app_update.check_latest", return_value=None):
            app.check_updates()
            spin(lambda: not app.checking)
        self.assertGreater(app.cfg["last_update_check"], 0)


if __name__ == "__main__":
    unittest.main()
