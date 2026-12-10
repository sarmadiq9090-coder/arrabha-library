"""Smaller translation updates: a patch zip holds only the files that changed between two versions, plus
``arrabha-patch.json`` = the sha256 of EVERY file of the new version. The app rebuilds the new zip from the version
it already keeps (versions/<id>) and the patch, checking each file against that list: the patch's own sha256 is in
the (signed) catalog, so every file stays checked end to end. Any failure falls back to the full download.

Made by ``tools/make_patch.py old.zip new.zip``."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from .common import LibraryError, path_form
from .zipcheck import MAX_FILES, MAX_TOTAL, _member_name, zip_members

MANIFEST = "arrabha-patch.json"
FORMAT = 1
MAX_MANIFEST = 8 << 20
_HEX = set("0123456789abcdef")
EPOCH = (1980, 1, 1, 0, 0, 0)


def _bad(detail: str) -> LibraryError:
    return LibraryError("ملف التغييرات غير صالح، فننزّل التعريب كاملاً.", "bad_patch", detail)


def _files(zf: zipfile.ZipFile, size: int, skip: str = "") -> dict[str, zipfile.ZipInfo]:
    """Every file of a zip by name, after the same safety check as an install (the readme included)."""
    zip_members(zf, size)                           # raises on anything unsafe
    return {_member_name(i): i for i in zf.infolist() if not i.is_dir() and _member_name(i) != skip}


def manifest(pz: zipfile.ZipFile) -> dict[str, str]:
    info = pz.getinfo(MANIFEST) if MANIFEST in pz.namelist() else None
    if info is None or info.file_size > MAX_MANIFEST:
        raise _bad("manifest")
    try:
        m = json.loads(pz.read(info))
    except ValueError:
        raise _bad("manifest json") from None
    files = m.get("files") if isinstance(m, dict) and m.get("format") == FORMAT else None
    if not isinstance(files, dict) or not 0 < len(files) <= MAX_FILES:
        raise _bad("manifest files")
    for rel, h in files.items():
        if not isinstance(rel, str) or path_form(rel) or not (isinstance(h, str) and len(h) == 64 and set(h) <= _HEX):
            raise _bad(f"manifest entry {rel!r}")
    return files


def build(kept: Path, patch: Path, out: Path) -> Path:
    """The new version's zip in ``out``, from the kept old zip + the patch; each file checked against the manifest."""
    tmp = out.with_name(out.name + ".tmp")
    total = 0
    try:
        with zipfile.ZipFile(patch) as pz, zipfile.ZipFile(kept) as kz:
            files = manifest(pz)
            new = _files(pz, patch.stat().st_size, skip=MANIFEST)
            old = _files(kz, kept.stat().st_size)
            if set(new) - set(files):
                raise _bad("patch file not in the manifest")
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as oz:
                for rel, want in files.items():
                    src, info = (pz, new[rel]) if rel in new else (kz, old.get(rel))
                    if info is None:
                        raise _bad(f"missing {rel}")
                    total += info.file_size
                    if total > MAX_TOTAL:
                        raise _bad("too big")
                    zi = zipfile.ZipInfo(rel, EPOCH)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    h = hashlib.sha256()
                    with src.open(info) as a, oz.open(zi, "w", force_zip64=info.file_size > (1 << 31)) as b:
                        while chunk := a.read(1 << 20):
                            h.update(chunk)
                            b.write(chunk)
                    if h.hexdigest() != want:
                        raise _bad(f"sha256 of {rel}")
        tmp.replace(out)
        return out
    except (zipfile.BadZipFile, EOFError, OSError, ValueError) as e:
        raise _bad(f"{type(e).__name__}: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)


def make(old: Path, new: Path, out: Path) -> dict:
    """tools/make_patch.py: the patch from ``old`` to ``new`` (both zips as published). {changed, removed, size}."""
    def digests(z: zipfile.ZipFile) -> dict[str, tuple[str, zipfile.ZipInfo]]:
        res = {}
        for i in z.infolist():
            if not i.is_dir():
                res[_member_name(i)] = (hashlib.sha256(z.read(i)).hexdigest(), i)
        return res
    with zipfile.ZipFile(old) as oz, zipfile.ZipFile(new) as nz:
        a, b = digests(oz), digests(nz)
        changed = sorted(r for r in b if r not in a or a[r][0] != b[r][0])
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pz:
            pz.writestr(zipfile.ZipInfo(MANIFEST, EPOCH),
                        json.dumps({"format": FORMAT, "files": {r: b[r][0] for r in sorted(b)}}, ensure_ascii=False, indent=0))
            for r in changed:
                zi = zipfile.ZipInfo(r, EPOCH)
                zi.compress_type = zipfile.ZIP_DEFLATED
                pz.writestr(zi, nz.read(b[r][1]))
    return {"changed": changed, "removed": sorted(set(a) - set(b)), "size": out.stat().st_size}
