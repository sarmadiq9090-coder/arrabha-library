"""tools/check_catalog.py: a broken catalog entry fails before it reaches users. Local zips and a mocked download
only (no network)."""
import contextlib
import io
import sys
import zipfile
from pathlib import Path
from unittest import mock

from fixtures import V1, LibCase, make_zip, sha

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import check_catalog  # noqa: E402

from arrabha_library import net  # noqa: E402
from arrabha_library.common import LibraryError  # noqa: E402

GH = "https://github.com/o/r/releases/download/v1/"


class CheckCatalog(LibCase):
    def setUp(self):
        super().setUp()
        self.cat = self.root / "cat"
        self.served = {}                   # url -> local file, for the mocked download

    def run_check(self, download=True, local=True, path=None):
        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = check_catalog.run(path or self.cat / "catalog.json", download, self.cat if local else None, out)
        return code, out.getvalue()

    def fake_fetch(self, url, dest, cap, sha256):
        """net.fetch_file's contract: the file at ``dest`` only when the whole file matches ``sha256``."""
        src = self.served.get(url)
        if src is None:
            raise LibraryError("x", "http", "404")
        data = Path(src).read_bytes()
        if len(data) > cap:
            raise LibraryError("x", "too_big", str(len(data)))
        if sha(data) != sha256:
            raise LibraryError("x", "sha256", sha(data))
        Path(dest).write_bytes(data)
        return Path(dest)

    def test_valid_local_catalog_passes(self):
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"fake-game\s+copy\s+OK\s+\d+ bytes, 3 files")
        self.assertIn("All entries OK.", out)
        with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_catalog.main([str(self.cat / "catalog.json"), "--download", "--base-dir",
                                                 str(self.cat)]), 0)
        self.assertIn("zips downloaded", o.getvalue())

    def test_without_download_the_zip_is_not_read(self):
        (self.cat / "pkg.zip").unlink()
        code, out = self.run_check(download=False)
        self.assertEqual(code, 0, out)
        self.assertIn("zip not downloaded", out)

    def test_skipped_entry_fails_with_its_reason(self):
        self.games.append(dict(self.games[0], id="bad-rem", removal={"delete": ["../x"]}))
        self.games.append({"id": "Bad Id", "name_ar": "x"})
        self.write_catalog()
        code, out = self.run_check(download=False)
        self.assertEqual(code, 1)
        self.assertRegex(out, r"bad-rem\s+\?\s+FAIL\s+skipped by the app: bad removal.delete")
        self.assertIn("skipped by the app: bad id", out)
        self.assertIn("FAILED", out)

    def test_a_network_catalog_refuses_a_local_zip_path(self):
        code, out = self.run_check(download=False, local=False)
        self.assertEqual(code, 1)
        self.assertIn("zip_url must be https", out)

    def test_duplicate_id(self):
        self.games.append(dict(self.games[0]))
        self.write_catalog()
        code, out = self.run_check(download=False)
        self.assertEqual(code, 1)
        self.assertIn("duplicate id", out)

    def test_whole_catalog_refused(self):
        self.write_catalog({"version": 2})
        code, out = self.run_check(download=False)
        self.assertEqual(code, 1)
        self.assertIn("refuses the whole catalog", out)
        (self.cat / "catalog.json").write_bytes(b"{not json")
        self.assertEqual(self.run_check(download=False)[0], 1)
        self.assertEqual(self.run_check(download=False, path=self.cat / "missing.json")[0], 2)

    def test_invalid_top_level_blocks_fail(self):
        self.write_catalog({"library": {"version": "x", "url": "https://evil.example/"}})
        code, out = self.run_check(download=False)
        self.assertEqual(code, 1)
        self.assertIn("library block is invalid", out)

    def test_wrong_sha256_or_size(self):
        self.games[0]["sha256"] = "0" * 64
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertRegex(out, r"fake-game\s+copy\s+FAIL\s+zip_url: sha256 mismatch")
        self.games[0] = self.entry("fake-game", self.games[0]["appid"], "100", "pkg.zip", V1)
        self.games[0]["size"] += 1
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("size mismatch", out)

    def test_missing_local_zip(self):
        (self.cat / "pkg.zip").unlink()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("local zip missing", out)

    def test_zip_member_missing_from_removal(self):
        self.games[0]["removal"]["delete"].remove("Data/ar/new.txt")
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("1 zip file(s) not in removal.delete/restore: Data/ar/new.txt", out)

    def test_removal_entry_missing_from_zip(self):
        self.games[0]["removal"]["restore"].append("Data/gone.txt")
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("removal.restore names file(s) not in the zip: Data/gone.txt", out)

    def test_case_differences_follow_the_installer(self):
        self.games[0]["removal"]["delete"] = [x.upper() for x in self.games[0]["removal"]["delete"]]
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_unsafe_zip_refused_by_the_installers_rules(self):
        self.games[0] = self.entry("fake-game", self.games[0]["appid"], "100", "evil.zip",
                                   dict(V1, **{"../evil.txt": b"x"}))
        self.games[0]["removal"]["delete"] = [k for k in V1 if k != "Data/strings.txt"]
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("zip refused by the installer (bad_zip: ../evil.txt)", out)

    def test_corrupt_zip(self):
        p = self.cat / "pkg.zip"
        data = bytearray(p.read_bytes())
        i = 30 + len("Data/strings.txt") + 2      # inside the first member's deflated data
        data[i] ^= 0xFF
        p.write_bytes(bytes(data))
        self.games[0].update(sha256=sha(bytes(data)), size=len(data))
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertRegex(out, r"corrupt member|not a readable zip|zip refused")

    def test_detect_entries_are_informational(self):
        self.games[0]["detect"] = ["Data/", "NotThere.exe"]
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("detect path(s) shipped by the zip itself: Data/", out)

    def test_warnings_do_not_fail(self):
        self.games[0]["name_ar"] = self.games[0]["name_en"]
        self.write_catalog()
        code, out = self.run_check(download=False)
        self.assertEqual(code, 0, out)
        self.assertIn("fake-game: name_ar equals name_en; no translator; no shots", out)
        self.games[0].update(translator="فريق", added="2026-12-01",
                             shots=[{"before": "https://fastkiwi.app/a.png", "after": "https://fastkiwi.app/b.png"}],
                             name_ar="لعبة")
        self.write_catalog()
        code, out = self.run_check(download=False)
        self.assertNotIn("Warnings", out)

    def test_downloaded_zip_and_mirrors(self):
        good = self.cat / "pkg.zip"
        other = self.root / "other.zip"
        make_zip(other, {"Data/strings.txt": b"different bytes"})
        self.games[0]["zip_url"] = GH + "pkg.zip"
        self.games[0]["mirrors"] = ["https://fastkiwi.app/mirror/pkg.zip", GH + "pkg.zip"]
        self.write_catalog()
        self.served = {GH + "pkg.zip": good, "https://fastkiwi.app/mirror/pkg.zip": good}
        with mock.patch.object(net, "fetch_file", side_effect=self.fake_fetch) as f:
            code, out = self.run_check(local=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(f.call_count, 2, "zip_url once, the mirror once (zip_url repeated in mirrors is skipped)")
        self.assertEqual({c.args[2] for c in f.call_args_list}, {self.games[0]["size"] + 64 * 1024})
        self.assertIn("1 mirror(s) identical", out)

        self.served["https://fastkiwi.app/mirror/pkg.zip"] = other
        with mock.patch.object(net, "fetch_file", side_effect=self.fake_fetch):
            code, out = self.run_check(local=False)
        self.assertEqual(code, 1)
        self.assertIn("mirror 1: sha256 mismatch", out)

        del self.served[GH + "pkg.zip"]          # zip_url down, the mirror still checked (and failing)
        with mock.patch.object(net, "fetch_file", side_effect=self.fake_fetch):
            code, out = self.run_check(local=False)
        self.assertEqual(code, 1)
        self.assertIn("zip_url: download failed (http: 404)", out)

    def test_mirror_on_a_foreign_host_fails(self):
        self.games[0]["mirrors"] = ["https://evil.example/pkg.zip"]
        self.write_catalog()
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("mirrors must be", out)

    def test_real_download_path_enforces_hosts(self):
        """No mock: a zip_url on an allowed host whose redirect leaves the list is refused by net itself."""
        self.games[0]["zip_url"] = GH + "pkg.zip"
        self.write_catalog()
        with mock.patch.object(net, "_open", side_effect=LibraryError("x", "host", "redirect to https://evil.example/")):
            code, out = self.run_check(local=False)
        self.assertEqual(code, 1)
        self.assertIn("download failed (host: redirect to https://evil.example/)", out)

    def test_the_tool_never_extracts(self):
        before = sorted(p.name for p in self.cat.iterdir())
        self.run_check()
        self.assertEqual(sorted(p.name for p in self.cat.iterdir()), before)
        self.assertTrue(zipfile.is_zipfile(self.cat / "pkg.zip"))
