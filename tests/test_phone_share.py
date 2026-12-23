import io
import socket
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote

import helpers  # noqa: F401
from phone_share import PhoneShare, attachment, parse_range, safe_name

web = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class PhoneShareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.a = root / "تقرير <1>.txt" if helpers.engine.IS_LINUX else root / "تقرير 1.txt"
        self.a.write_bytes(bytes(range(256)) * 40)
        self.folder = root / "photos"
        (self.folder / "sub").mkdir(parents=True)
        (self.folder / "sub" / "b.txt").write_text("b")
        self.secret = root / "secret.txt"
        self.secret.write_text("no")
        self.events = []
        self.inbox = root / "inbox"
        self.share = PhoneShare(lambda *event: self.events.append(event), receive_dir=self.inbox)
        self.url = self.share.start([self.a, self.folder], "127.0.0.1")

    def tearDown(self):
        self.share.stop()
        self.tmp.cleanup()

    def status(self, url, **headers):
        try:
            with web.open(urllib.request.Request(url, headers=headers), timeout=5) as reply:
                return reply.status, reply.read(), reply.headers
        except urllib.error.HTTPError as error:
            return error.code, b"", error.headers

    def test_page_lists_only_chosen_files_and_escapes_names(self):
        code, body, _ = self.status(self.url)
        self.assertEqual(code, 200)
        self.assertIn("تقرير", body.decode())
        self.assertNotIn("<1>", body.decode())
        self.assertNotIn("secret", body.decode())

    def test_download_and_resume(self):
        data = self.a.read_bytes()
        self.assertEqual(self.status(self.url + "f/0/x")[1], data)
        code, body, headers = self.status(self.url + "f/0/x", Range="bytes=100-199")
        self.assertEqual((code, body), (206, data[100:200]))
        self.assertEqual(headers["Content-Range"], f"bytes 100-199/{len(data)}")
        self.assertEqual(self.status(self.url + "f/0/x", Range="bytes=999999-")[0], 416)
        self.assertIn(("sent", self.a.name), self.events)

    def test_folders_and_everything_as_zip(self):
        with zipfile.ZipFile(io.BytesIO(self.status(self.url + "f/1/photos")[1])) as archive:
            self.assertEqual(archive.namelist(), ["photos/sub/b.txt"])
        with zipfile.ZipFile(io.BytesIO(self.status(self.url + "all")[1])) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(len(archive.namelist()), 2)

    def test_wrong_token_and_paths_are_refused(self):
        base = self.url.rsplit("/", 2)[0]
        for path in ("/", "/wrong/", "/wrong/f/0/x"):
            self.assertEqual(self.status(base + path)[0], 404)
        for path in ("f/9/x", "f/-1/x", "../secret.txt", "f/..%2f..%2fsecret.txt", "secret.txt"):
            self.assertEqual(self.status(self.url + path)[0], 404, path)

    def test_stop_closes_the_address_and_tokens_change(self):
        old = self.url
        self.share.stop()
        with self.assertRaises(OSError):
            web.open(old, timeout=2)
        self.assertNotEqual(old.split("/")[3], self.share.start([self.a], "127.0.0.1").split("/")[3])

    def test_ranges_and_header_names(self):
        self.assertEqual(parse_range("bytes=-10", 100), (90, 99))
        self.assertEqual(parse_range("bytes=0-", 100), (0, 99))
        self.assertIsNone(parse_range("items=1-2", 100))
        self.assertFalse(parse_range("bytes=5-1", 100))
        self.assertNotIn("\n", attachment('a"\r\nX: y.txt'))

    def upload(self, name, data, url=None):
        request = urllib.request.Request((url or self.url) + "up", data=data, headers={"X-File-Name": quote(name)})
        try:
            with web.open(request, timeout=5) as reply:
                return reply.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_upload_never_overwrites_or_leaves_the_folder(self):
        self.assertEqual(self.upload("صورة.jpg", b"one"), 201)
        self.assertEqual(self.upload("صورة.jpg", b"two"), 201)
        self.assertEqual(self.upload("../../secret.txt", b"evil"), 201)
        self.assertEqual({p.name: p.read_bytes() for p in self.inbox.iterdir()},
                         {"صورة.jpg": b"one", "صورة (1).jpg": b"two", "secret.txt": b"evil"})
        self.assertEqual(self.secret.read_text(), "no")
        self.assertEqual(sum(kind == "received" for kind, _ in self.events), 3)

    def test_upload_needs_the_token_space_and_a_complete_file(self):
        self.assertEqual(self.upload("a.txt", b"x", self.url.rsplit("/", 2)[0] + "/wrong/"), 404)
        with mock.patch("phone_share.shutil.disk_usage", return_value=SimpleNamespace(free=1000)):
            self.assertEqual(self.upload("a.txt", b"x"), 507)
        host = self.url.split("/")[2].split(":")
        with socket.create_connection((host[0], int(host[1]))) as link:
            link.sendall(f"POST /{self.share.token}/up HTTP/1.1\r\nContent-Length: 100\r\nX-File-Name: half.txt\r\n\r\nabc".encode())
            link.shutdown(socket.SHUT_WR)
            link.recv(100)
        time.sleep(.2)
        self.assertEqual(list(self.inbox.iterdir()), [])

    def test_safe_names(self):
        for name, expected in (("CON.txt", "_CON.txt"), ("a:b?.png", "a_b_.png"), ("..", "file"), ("", "file"), ("C:\\x\\y.pdf", "y.pdf"),
                               ("x" * 300 + ".jpg", "x" * 120 + ".jpg"), ("evil\u202egpj.exe", "evil_gpj.exe")):
            self.assertEqual(safe_name(name), expected)


if __name__ == "__main__":
    unittest.main()
