r"""A smaller update for a translation: only the files that changed (docs/translators.md, «تحديث أصغر»).

    python tools/make_patch.py <old.zip> <new.zip> --out <patch.zip> [--url https://...]

Prints the object to add to the NEW version's catalog entry under ``"patches"`` (its ``from_sha256`` is the old zip's
sha256: users who have that version installed download the patch; everyone else the whole zip). Upload the patch
next to the new zip and put its address in ``url``. The patch is checked by rebuilding the new zip from it before
anything is printed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from arrabha_library import patch  # noqa: E402
from arrabha_library.common import LibraryError  # noqa: E402
from arrabha_library.zipcheck import _member_name  # noqa: E402


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(old: Path, new: Path, out: Path, url: str = "") -> dict:
    info = patch.make(old, new, out)
    with tempfile.TemporaryDirectory() as t:                      # the proof: rebuilt file by file, as the app does
        rebuilt = patch.build(old, out, Path(t) / "rebuilt.zip")
        with zipfile.ZipFile(rebuilt) as a, zipfile.ZipFile(new) as b:
            def names(z):
                return sorted(_member_name(i) for i in z.infolist() if not i.is_dir())
            if names(a) != names(b):
                raise SystemExit("the rebuilt zip does not hold the same files: not published")
    entry = {"from_sha256": sha256(old), "url": url or "<upload the patch and put its https address here>",
             "sha256": sha256(out), "size": out.stat().st_size}
    return {"entry": entry, "changed": info["changed"], "removed": info["removed"], "new_size": new.stat().st_size}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--url", default="")
    a = ap.parse_args(argv)
    try:
        r = run(a.old, a.new, a.out, a.url)
    except LibraryError as e:
        print(f"patch refused: {e.code}: {e.detail}", file=sys.stderr)
        return 1
    print(f"{len(r['changed'])} file(s) changed, {len(r['removed'])} removed; patch {r['entry']['size']} bytes "
          f"instead of {r['new_size']}.", file=sys.stderr)
    if r["entry"]["size"] >= r["new_size"] * 0.8:
        print("note: the patch saves little; it may not be worth publishing.", file=sys.stderr)
    print(json.dumps(r["entry"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
