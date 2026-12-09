"""The production download path (net.fetch_file) with a fake HTTP response: .part handling, sha256, cap, cancel."""
import hashlib
import io
from unittest import mock

from fixtures import LibCase

from arrabha_library import jobs, net
from arrabha_library.common import LibraryError

URL = "https://github.com/o/r/releases/download/v1/a.zip"


class FakeResp(io.BytesIO):
    def __init__(self, data: bytes, length: int | None = None):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data) if length is None else length)}

    def geturl(self):
        return URL


class FetchFile(LibCase):
    data = b"zip bytes " * 50000

    def fetch(self, sha=None, cap=None, data=None):
        data = self.data if data is None else data
        dest = self.root / "dl" / "a.zip"
        dest.parent.mkdir(exist_ok=True)
        with mock.patch.object(net, "_open", return_value=FakeResp(data)):
            return net.fetch_file(URL, dest, cap or len(data) + 10, sha or hashlib.sha256(data).hexdigest()), dest

    def test_good(self):
        p, dest = self.fetch()
        self.assertEqual(p.read_bytes(), self.data)
        self.assertFalse(dest.with_name("a.zip.part").exists())

    def test_bad_sha(self):
        with self.assertRaises(LibraryError) as c:
            self.fetch(sha="0" * 64)
        self.assertEqual(c.exception.code, "sha256")
        d = self.root / "dl"
        self.assertEqual(list(d.iterdir()), [])

    def test_over_cap(self):
        with self.assertRaises(LibraryError) as c:
            self.fetch(cap=1000)
        self.assertEqual(c.exception.code, "too_big")
        self.assertEqual(list((self.root / "dl").iterdir()), [])

    def test_lying_content_length_still_capped(self):
        dest = self.root / "dl" / "a.zip"
        dest.parent.mkdir(exist_ok=True)
        with mock.patch.object(net, "_open", return_value=FakeResp(self.data, length=10)):
            with self.assertRaises(LibraryError) as c:
                net.fetch_file(URL, dest, 2000, "0" * 64)
        self.assertEqual(c.exception.code, "too_big")
        self.assertEqual(list((self.root / "dl").iterdir()), [])

    def test_cancel(self):
        job = jobs.Job("download", "x")
        job.cancel.set()
        jobs._local.job = job
        try:
            with self.assertRaises(LibraryError) as c:
                self.fetch()
        finally:
            jobs._local.job = None
        self.assertEqual(c.exception.code, "cancelled")
        # a cancel keeps the part and its sidecar: the next try resumes (weak internet)
        self.assertEqual(sorted(p.name for p in (self.root / "dl").iterdir() if not p.name.endswith(".part")
                                and not p.name.endswith(".part.json")), [])

    def test_host_checked_before_any_request(self):
        with mock.patch("urllib.request.OpenerDirector.open") as op:
            with self.assertRaises(LibraryError):
                net.fetch_file("https://evil.example/a.zip", self.root / "a.zip", 10, "0" * 64)
            op.assert_not_called()
