"""Ed25519 (RFC 8032 vectors, strict decoding) and the signed catalog: network, cache, local file, the key tool."""
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from arrabha_library import catalog, ed25519, net
from arrabha_library.common import LibraryError
from fixtures import LibCase

REPO = Path(__file__).resolve().parent.parent
URL = "https://fastkiwi.app/data/arabic-games.json"

# RFC 8032 section 7.1: TEST 1, 2, 3 and TEST SHA(abc) (secret key, public key, message, signature)
VECTORS = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46b"
     "d25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c"
     "387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc659"
     "4a7c15e9716ed28dc027beceea1ec40a"),
    ("833fe62409237b9d62ec77587520911e9a759cec1d19755b7da901b96dca3d42",
     "ec172b93ad5e563bf4932c70e1245034c35467ef2efd4d64ebf819683467e2bf",
     hashlib.sha512(b"abc").hexdigest(),
     "dc2a4459e7369633a52b1bf277839a00201009a3efbf3ecb69bea2186c26b58909351fc9ac90b3ecfdfbc7c66431e030"
     "3dca179c138ac17ad9bef1177331a704"),
]

SEED = bytes(range(32))
PUB = base64.b64encode(ed25519.public_key(SEED)).decode()
OTHER_SEED = bytes(range(1, 33))
OTHER_PUB = base64.b64encode(ed25519.public_key(OTHER_SEED)).decode()


def b64sig(raw: bytes, seed: bytes = SEED) -> str:
    return base64.b64encode(ed25519.sign(seed, raw)).decode() + "\n"


class Ed25519(unittest.TestCase):
    def test_rfc8032_vectors(self):
        for sk, pk, msg, sig in VECTORS:
            sk, pk, msg, sig = map(bytes.fromhex, (sk, pk, msg, sig))
            self.assertEqual(ed25519.public_key(sk), pk)
            self.assertEqual(ed25519.sign(sk, msg), sig)
            self.assertTrue(ed25519.verify(pk, msg, sig))
            self.assertFalse(ed25519.verify(pk, msg + b"\0", sig))
            bad = bytearray(sig)
            bad[5] ^= 1
            self.assertFalse(ed25519.verify(pk, msg, bytes(bad)))

    def test_strict(self):
        _, pk, msg, sig = map(bytes.fromhex, VECTORS[1])
        s = int.from_bytes(sig[32:], "little")
        # the same signature with S + L: equal modulo L, refused as non-canonical
        self.assertFalse(ed25519.verify(pk, msg, sig[:32] + (s + ed25519.L).to_bytes(32, "little")))
        P = ed25519.P
        for enc in ((P + 1).to_bytes(32, "little"),               # y >= p (non-canonical y = 1)
                    P.to_bytes(32, "little"),                     # y = p (non-canonical y = 0)
                    (1 | (1 << 255)).to_bytes(32, "little"),      # x = 0 with the sign bit set
                    (2).to_bytes(32, "little")):                  # y = 2: not on the curve
            self.assertIsNone(ed25519._decode(enc), enc.hex())
            self.assertFalse(ed25519.verify(enc, msg, sig))
            self.assertFalse(ed25519.verify(pk, msg, enc + sig[32:]))
        # a small-order public key (the identity) would accept forged signatures: refused
        ident = (1).to_bytes(32, "little")
        self.assertFalse(ed25519.verify(ident, b"anything", ident + bytes(32)))
        for args in ((pk[:31], msg, sig), (pk, msg, sig[:63]), (pk, msg, sig + b"\0"), (None, msg, sig)):
            self.assertFalse(ed25519.verify(*args))

    def test_verify_speed(self):
        msg = os.urandom(50_000)
        sig = ed25519.sign(SEED, msg)
        pub = ed25519.public_key(SEED)
        t = time.perf_counter()
        self.assertTrue(ed25519.verify(pub, msg, sig))
        self.assertLess(time.perf_counter() - t, 0.3)


class SignedCatalog(LibCase):
    def setUp(self):
        super().setUp()
        g = dict(self.games[0], zip_url="https://github.com/o/r/releases/download/v1/a.zip")
        self.raw = json.dumps({"version": 1, "games": [g]}, ensure_ascii=False, indent=1).encode("utf-8")
        self.sig = b64sig(self.raw)
        self.keys = mock.patch.object(catalog, "CATALOG_PUBKEYS", (PUB,))
        self.keys.start()

    def tearDown(self):
        self.keys.stop()
        super().tearDown()

    def serve(self, raw=None, sig=None, down=False):
        """net.fetch_bytes for the catalog URL and its .sig (``sig`` None: 404)."""
        raw = self.raw if raw is None else raw
        seen = []

        def fetch(url, cap, hosts=net.ALLOWED_HOSTS, timeout=net.TIMEOUT, accept="*/*", headers=None):
            url = url.split("?", 1)[0]                 # the cache-busting query (catalog.fresh_url)
            seen.append(url)
            self.assertTrue(net.allowed_url(url, hosts))
            if down:
                raise LibraryError("لا اتصال", "network")
            if url == URL:
                return raw
            if url == URL + ".sig":
                self.assertLessEqual(cap, 4096)
                self.assertLessEqual(timeout, 10)
                if sig is None:
                    raise LibraryError("HTTP 404", "http", "404")
                return sig.encode() if isinstance(sig, str) else sig
            raise AssertionError(url)
        return mock.patch.object(net, "fetch_bytes", side_effect=fetch), seen

    def load(self, **kw):
        p, seen = self.serve(**kw)
        with p:
            return catalog.load(URL), seen

    def good_cache(self):
        cat, seen = self.load(sig=self.sig)
        self.assertEqual((cat["origin"], len(cat["games"]), cat["error_ar"]), ("url", 1, ""), cat)
        self.assertEqual(seen, [URL, URL + ".sig"])

    def test_signed_catalog_accepted_and_cached_raw(self):
        self.good_cache()
        c = json.loads(catalog.cache_path().read_text(encoding="utf-8"))
        self.assertEqual(base64.b64decode(c["raw"]), self.raw)      # the exact bytes, not a re-serialisation
        self.assertEqual(c["sig"], self.sig)
        self.assertEqual(catalog.load_cached(URL)["origin"], "cache")
        self.assertEqual(len(catalog.load_cached(URL)["games"]), 1)

    def test_rotation_second_key_and_line(self):
        with mock.patch.object(catalog, "CATALOG_PUBKEYS", (OTHER_PUB, PUB)):
            cat, _ = self.load(sig=self.sig)
        self.assertEqual(cat["origin"], "url")
        # one line per key while both are in use; a garbage line does not spoil a good one
        two = b64sig(self.raw, OTHER_SEED) + "!!not base64!!\n" + self.sig
        with mock.patch.object(catalog, "CATALOG_PUBKEYS", (PUB,)):
            cat, _ = self.load(sig=two)
        self.assertEqual(cat["origin"], "url")

    def assert_refused(self, cat, cached: bool):
        if cached:
            self.assertEqual((cat["origin"], len(cat["games"])), ("cache", 1), cat)
            self.assertIn("توقيع الفهرس", cat["warning_ar"])
            self.assertIn("آخر نسخة محفوظة", cat["warning_ar"])
        else:
            self.assertEqual((cat["origin"], cat["games"]), ("", []), cat)
            self.assertIn("توقيع الفهرس", cat["error_ar"])

    def test_bad_signatures_fall_back_to_cache(self):
        self.good_cache()
        before = catalog.cache_path().read_bytes()
        evil = self.raw.replace(b"fake-game", b"evil-game")
        cases = {
            "tampered bytes": dict(raw=evil, sig=self.sig),
            "one byte appended": dict(raw=self.raw + b" ", sig=self.sig),
            "wrong key": dict(raw=evil, sig=b64sig(evil, OTHER_SEED)),
            "missing sig": dict(raw=evil, sig=None),
            "empty sig": dict(raw=evil, sig=""),
            "garbage sig": dict(raw=evil, sig="this is not base64 at all"),
            "short sig": dict(raw=evil, sig=base64.b64encode(b"x" * 63).decode()),
            "binary sig": dict(raw=evil, sig=b"\xff" * 64),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                cat, _ = self.load(**kw)
                self.assert_refused(cat, cached=True)
                self.assertEqual([g["id"] for g in cat["games"]], ["fake-game"])
                self.assertEqual(catalog.cache_path().read_bytes(), before)      # nothing new was saved

    def test_bad_signature_without_cache(self):
        cat, _ = self.load(sig=b64sig(self.raw, OTHER_SEED))
        self.assert_refused(cat, cached=False)
        self.assertFalse(catalog.cache_path().exists())
        self.assertIsNone(catalog.load_cached(URL))

    def test_network_down_uses_verified_cache(self):
        self.good_cache()
        cat, _ = self.load(down=True)
        self.assertEqual((cat["origin"], len(cat["games"])), ("cache", 1))
        self.assertNotIn("توقيع", cat["warning_ar"])

    def test_tampered_cache_refused(self):
        self.good_cache()
        c = json.loads(catalog.cache_path().read_text(encoding="utf-8"))
        evil = base64.b64decode(c["raw"]).replace(b"fake-game", b"evil-game")
        c["raw"] = base64.b64encode(evil).decode()
        catalog.cache_path().write_text(json.dumps(c), encoding="utf-8")
        self.assertIsNone(catalog.load_cached(URL))
        cat, _ = self.load(down=True)
        self.assertEqual((cat["origin"], cat["games"]), ("", []))
        self.assertEqual(cat["error_ar"], catalog.UNAVAILABLE_AR)
        cat, _ = self.load(raw=evil, sig=self.sig)
        self.assert_refused(cat, cached=False)
        # an old-style cache ("data", no bytes, no signature) is not trusted once a key is set
        catalog.cache_path().write_text(json.dumps({"fetched_at": "x", "url": URL, "data": json.loads(self.raw)}),
                                        encoding="utf-8")
        self.assertIsNone(catalog.load_cached(URL))
        # a cache saved while no key was set (empty "sig") is not trusted either
        with mock.patch.object(catalog, "CATALOG_PUBKEYS", ()):
            cat, _ = self.load()
            self.assertEqual(cat["origin"], "url")
        self.assertIsNone(catalog.load_cached(URL))

    def test_malformed_key_fails_closed(self):
        with mock.patch.object(catalog, "CATALOG_PUBKEYS", ("not a key",)):
            cat, _ = self.load(sig=self.sig)
        self.assert_refused(cat, cached=False)

    def test_no_key_is_the_old_behaviour(self):
        with mock.patch.object(catalog, "CATALOG_PUBKEYS", ()):
            cat, seen = self.load(sig=None)
            self.assertEqual((cat["origin"], len(cat["games"])), ("url", 1))
            self.assertEqual(seen, [URL])                                  # no .sig is even asked for
            cat, _ = self.load(down=True)
            self.assertEqual((cat["origin"], len(cat["games"])), ("cache", 1))
            self.assertIsNotNone(catalog.load_cached(URL))
            # an old-style cache still works without a key
            catalog.cache_path().write_text(
                json.dumps({"fetched_at": "x", "url": URL, "data": json.loads(self.raw)}), encoding="utf-8")
            self.assertEqual(len(catalog.load_cached(URL)["games"]), 1)
            self.assertEqual(len(self.load(down=True)[0]["games"]), 1)

    def test_local_file_exempt_unless_signed(self):
        path = self.root / "cat" / "catalog.json"
        self.assertEqual(catalog.load()["origin"], "file")                 # no .sig beside it: exempt
        sigp = path.with_name("catalog.json.sig")
        sigp.write_text(b64sig(path.read_bytes()), encoding="ascii")
        cat = catalog.load()
        self.assertEqual((cat["origin"], cat["error_ar"], len(cat["games"])), ("file", "", 1))
        sigp.write_text(b64sig(path.read_bytes(), OTHER_SEED), encoding="ascii")
        cat = catalog.load()
        self.assertEqual(cat["games"], [])
        self.assertIn("توقيع الفهرس", cat["error_ar"])

    def test_sig_url(self):
        self.assertEqual(catalog.sig_url(URL), URL + ".sig")
        self.assertEqual(catalog.sig_url("https://fastkiwi.app/a.json?v=2"), "https://fastkiwi.app/a.json.sig?v=2")


class KeyTool(unittest.TestCase):
    def run_tool(self, *args, env=None):
        e = {k: v for k, v in os.environ.items() if k != "CATALOG_SIGNING_KEY"}
        e.update(env or {})
        return subprocess.run([sys.executable, str(REPO / "tools" / "catalog_key.py"), *args], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=e, timeout=60, cwd=str(self.tmp))

    def setUp(self):
        import tempfile
        self._t = tempfile.TemporaryDirectory(prefix="arrabha-sig-")
        self.tmp = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def test_new_sign_verify(self):
        r = self.run_tool("new")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("PRIVATE", r.stdout)
        self.assertIn("CATALOG_SIGNING_KEY", r.stdout)
        keys = [ln.strip() for ln in r.stdout.splitlines() if ln.startswith("  ")]
        self.assertEqual(len(keys), 2)
        seed, pub = keys
        self.assertEqual(len(base64.b64decode(seed, validate=True)), 32)
        self.assertEqual(base64.b64decode(pub, validate=True), ed25519.public_key(base64.b64decode(seed)))

        cat = self.tmp / "arabic-games.json"
        cat.write_bytes(b'{"version": 1, "games": []}\r\n')
        r = self.run_tool("sign", str(cat))
        self.assertNotEqual(r.returncode, 0)                              # no key in the env
        r = self.run_tool("sign", str(cat), env={"CATALOG_SIGNING_KEY": seed})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(seed, r.stdout + r.stderr)
        sigp = self.tmp / "arabic-games.json.sig"
        self.assertTrue(sigp.is_file())
        self.assertTrue(ed25519.verify(base64.b64decode(pub), cat.read_bytes(), base64.b64decode(sigp.read_text())))

        self.assertEqual(self.run_tool("verify", str(cat), pub).returncode, 0)
        other = self.tmp / "other.sig"
        r = self.run_tool("sign", str(cat), str(other), env={"CATALOG_SIGNING_KEY": seed})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.run_tool("verify", str(cat), pub, str(other)).returncode, 0)
        self.assertEqual(self.run_tool("verify", str(cat), OTHER_PUB).returncode, 1)
        cat.write_bytes(cat.read_bytes() + b" ")
        self.assertEqual(self.run_tool("verify", str(cat), pub).returncode, 1)
        self.assertEqual(self.run_tool("verify", str(cat), pub, str(self.tmp / "missing.sig")).returncode, 1)

        # the app accepts what the tool signed
        cat.write_bytes(b'{"version": 1, "games": []}\r\n')
        self.run_tool("sign", str(cat), env={"CATALOG_SIGNING_KEY": seed})
        with mock.patch.object(catalog, "CATALOG_PUBKEYS", (pub,)):
            self.assertTrue(catalog.check_signature(cat.read_bytes(), sigp.read_text()))


if __name__ == "__main__":
    unittest.main()
