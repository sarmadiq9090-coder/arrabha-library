r"""Check a catalog (``arabic-games.json``) before it reaches users: every entry must pass the app's own validation and
the installer's file-type rule (on the files it declares), and with ``--download`` every ``copy`` zip (and each of
its ``mirrors``) must match its sha256 and size, pass the installer's zip safety rules and be fully declared in
``removal`` (docs/catalog.md).

    python tools/check_catalog.py <catalog.json> [--download] [--base-dir DIR]

``--base-dir DIR``: read the catalog as a LOCAL catalog (``catalog.parse(data, "file", DIR)``), so a ``zip_url`` may
be a plain relative path resolved inside DIR (tests, demos). Without it the catalog is read exactly like the
network copy the app downloads, and only https links on the allowed hosts are accepted.

Exit code: 0 all OK (warnings allowed), 1 any failure, 2 bad usage or an unreadable file.
Nothing from a zip is extracted to disk or executed.
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from arrabha_library import catalog, installer, net, zipcheck  # noqa: E402
from arrabha_library.common import LibraryError  # noqa: E402


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _err(e: LibraryError) -> str:
    return f"{e.code}: {e.detail}" if e.detail else e.code


def check_top(raw: bytes, data) -> list[str]:
    """Catalog-wide problems the app would silently ignore (or truncate)."""
    out = []
    if len(raw) > catalog.MAX_CATALOG:
        out.append(f"catalog is {len(raw)} bytes; the app reads at most {catalog.MAX_CATALOG}")
    if len(data["games"]) > catalog.MAX_GAMES:
        out.append(f"{len(data['games'])} games; the app reads only the first {catalog.MAX_GAMES}")
    if "library" in data and catalog.library_notice(data, "0.0.0") is None:
        out.append("library block is invalid (the app ignores it)")
    if "report_url" in data and catalog._top_report(data, None) is None:
        out.append("top-level report_url is invalid (the app ignores it)")
    lib = data.get("library")
    if catalog.PUBLISHER_PUBKEYS and isinstance(lib, dict) and \
            catalog.sig_state(lib, catalog.DOMAIN_LIBRARY, catalog.trusted_keys(data)) == "bad":
        out.append("library notice: its publisher signature does not verify (the app ignores the notice)")
    return out


def warnings_for(g: dict) -> list[str]:
    """Optional fields worth filling: never a failure."""
    w = []
    if g.get("signed") is False:
        w.append("not signed by the publisher yet (shown as «غير موقّع»; refused after the cut-off)")
    if g["name_ar"] == g["name_en"]:
        w.append("name_ar equals name_en")
    if not g.get("translator"):
        w.append("no translator")
    if not g.get("shots"):
        w.append("no shots")
    if not g.get("version"):
        w.append("no version")
    if not g.get("added"):
        w.append("no added date")
    return w


def file_type_failure(game: dict) -> str:
    """The installer's file-type rule (1.3.3) on the files the entry declares: every file of its zip must be declared,
    so this needs no download. '' when every file may be written by an entry of this kind."""
    rem = game.get("removal") or {}
    files = list(rem.get("delete", [])) + list(rem.get("restore", []))
    bad = zipcheck.file_type_problem(game["install"], [x for x in files if x != installer.README])
    if not bad:
        return ""
    return (f"file type not allowed for a {game['install']} entry: {bad} (no program ever; code only where the kind "
            "needs it, docs/catalog.md \"File types\")")


def mirrors_of(raw_entry: dict, game: dict) -> tuple[list[str], str]:
    """(mirror URLs other than zip_url, error). Validated here too, in case this app build predates ``mirrors``."""
    mir = raw_entry.get("mirrors", [])
    if not isinstance(mir, list) or any(not net.allowed_url(u) for u in mir):
        return [], "mirrors must be a list of https URLs on allowed hosts"
    return [u for u in mir if u != game.get("zip_url")], ""


def obtain(game: dict, url: str, tmp: Path, n: int) -> tuple[Path | None, str]:
    """Download (or, for a local catalog, locate) one copy of the zip and check its sha256 and size."""
    size, sha = game["size"], game["sha256"]
    if url == game.get("zip_url") and game.get("zip_local"):
        p = Path(game["zip_local"])
        if not p.is_file():
            return None, f"local zip missing: {game['zip_url']}"
    else:
        dest = tmp / f"{game['id']}-{n}.zip"
        try:
            p = net.fetch_file(url, dest, size + installer.SIZE_MARGIN, sha)
        except LibraryError as e:
            if e.code == "sha256":
                return None, f"sha256 mismatch (downloaded {e.detail})"
            return None, f"download failed ({_err(e)})"
    got = p.stat().st_size
    if got != size:
        return None, f"size mismatch (catalog {size}, file {got})"
    digest = _sha256(p)
    if digest != sha:
        return None, f"sha256 mismatch (catalog {sha}, file {digest})"
    return p, ""


def check_zip(game: dict, p: Path) -> tuple[list[str], list[str], int]:
    """(failures, notes, member count): the installer's own rules plus the removal lists of docs/catalog.md."""
    fails, notes = [], []
    try:
        with zipfile.ZipFile(p) as zf:
            members = installer.zip_members(zf, p.stat().st_size)
            names = {installer._member_name(i).lower() for i in zf.infolist() if not i.is_dir()}
            bad_loader = zipcheck.loader_problem("copy", zipcheck.zip_sums(zf, members, "copy"))
            if bad_loader:
                fails.append(f"loader file is not the official release's (pinned sha256): {bad_loader}")
            bad = zf.testzip()
            if bad:
                fails.append(f"corrupt member (CRC): {bad}")
    except LibraryError as e:
        return [f"zip refused by the installer ({_err(e)})"], notes, 0
    except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, NotImplementedError) as e:
        return [f"not a readable zip ({type(e).__name__}: {str(e)[:200]})"], notes, 0
    rem = game["removal"]
    declared = {x.lower() for x in rem["delete"] + rem["restore"]}
    undeclared = sorted(r for r in members if r.lower() not in declared)
    if undeclared:
        fails.append(f"{len(undeclared)} zip file(s) not in removal.delete/restore: " + ", ".join(undeclared[:10])
                     + (" ..." if len(undeclared) > 10 else ""))
    for k in ("delete", "restore"):
        missing = [x for x in rem[k] if x.lower() not in names]
        if missing:
            fails.append(f"removal.{k} names file(s) not in the zip: " + ", ".join(missing[:10])
                         + (" ..." if len(missing) > 10 else ""))
    if any(x == installer.README for x in rem["delete"] + rem["restore"]):
        notes.append(f"{installer.README} is never installed; listing it in removal is harmless")
    for d in rem["dirs"]:
        if not any(r.lower().startswith(d.lower().rstrip("/") + "/") for r in members):
            notes.append(f"removal.dirs '{d}' holds no file of the zip")
    shipped = [x for x in game.get("detect", []) if x.rstrip("/").lower() in names
               or any(r.lower().startswith(x.rstrip("/").lower() + "/") for r in members)]
    if shipped:
        notes.append("detect path(s) shipped by the zip itself: " + ", ".join(shipped))
    return fails, notes, len(members)


def check_patches(game: dict, zpath: Path, tmp: Path) -> list[str]:
    """Each ``patches`` entry: its sha256 and size, and a manifest that lists exactly the new zip's files and sums
    (the app rebuilds the new version from it; a wrong list only wastes a download, but say so here)."""
    from arrabha_library import patch
    fails = []
    with zipfile.ZipFile(zpath) as z:
        want = {installer._member_name(i): hashlib.sha256(z.read(i)).hexdigest() for i in z.infolist() if not i.is_dir()}
    for n, p in enumerate(game.get("patches") or []):
        label = f"patch {n + 1}"
        if p.get("local"):
            src = Path(p["local"])
            if not src.is_file():
                fails.append(f"{label}: local file missing")
                continue
        else:
            try:
                src = net.fetch_file(p["url"], tmp / f"{game['id']}-patch-{n}.zip", p["size"] + installer.SIZE_MARGIN,
                                     p["sha256"])
            except LibraryError as e:
                fails.append(f"{label}: download failed ({_err(e)})")
                continue
        if src.stat().st_size != p["size"] or _sha256(src) != p["sha256"]:
            fails.append(f"{label}: size or sha256 does not match the catalog")
            continue
        try:
            with zipfile.ZipFile(src) as pz:
                got = patch.manifest(pz)
        except (LibraryError, zipfile.BadZipFile, OSError) as e:
            fails.append(f"{label}: unreadable ({e})")
            continue
        if got != want:
            fails.append(f"{label}: its file list does not match the new zip (rebuilt from it, the update would fail)")
    return fails


def check_download(game: dict, raw_entry: dict, tmp: Path) -> tuple[list[str], list[str], str]:
    """(failures, notes, summary) for one copy entry."""
    mirrors, why = mirrors_of(raw_entry, game)
    if why:
        return [why], [], ""
    fails, notes, summary, checked = [], [], "", False
    for n, url in enumerate([game["zip_url"], *mirrors]):
        label = "zip_url" if n == 0 else f"mirror {n}"
        p, why = obtain(game, url, tmp, n)
        if why:
            fails.append(f"{label}: {why}")
            continue
        if not checked:                          # every source has the same bytes: the content is checked once
            checked = True
            f, notes, count = check_zip(game, p)
            fails += f
            if not f and game.get("patches"):
                fails += check_patches(game, p, tmp)
            summary = f"{game['size']} bytes, {count} files"
        if p.parent == tmp:
            p.unlink(missing_ok=True)
    if mirrors and not fails:
        summary += f", {len(mirrors)} mirror(s) identical"
    return fails, notes, summary


def check_oneclick(game: dict, tmp: Path) -> tuple[list[str], str]:
    """(failures, summary) for a mod / build entry (1.3.2 "oneclick"): the zip as the installer reads it."""
    p, why = obtain(game, game["zip_url"], tmp, 0)
    if why or p is None:
        return [f"zip_url: {why}"], ""
    try:
        if game["install"] == "build":
            pt = installer._read_patch(game, p)
            return [], f"{game['size']} bytes, patch of {pt.op_count} steps over {len(pt.sources)} source(s)"
        with zipfile.ZipFile(p) as zf:
            members = installer.zip_members(zf, p.stat().st_size)
        want = set(game["removal"]["delete"])
        f = [f"zip file(s) not in oneclick.files: {', '.join(sorted(set(members) - want)[:10])}"] if set(members) - want else []
        if want - set(members):
            f.append(f"oneclick.files not in the zip: {', '.join(sorted(want - set(members))[:10])}")
        return f, f"{game['size']} bytes, {len(members)} files"
    except LibraryError as e:
        return [f"refused by the installer ({_err(e)})"], ""
    except (zipfile.BadZipFile, OSError, EOFError) as e:
        return [f"not a readable zip ({type(e).__name__})"], ""
    finally:
        if p.parent == tmp:
            p.unlink(missing_ok=True)


def run(path: Path, download: bool = False, base_dir: Path | None = None, out=None) -> int:
    out = out or sys.stdout
    say = lambda s="": print(s, file=out)  # noqa: E731
    try:
        raw = path.read_bytes()
        data = catalog._decode(raw)
    except OSError as e:
        say(f"FAIL cannot read {path}: {e}")
        return 2
    except LibraryError as e:
        say(f"FAIL {path} is not valid JSON ({e.detail})")
        return 1
    origin = "file" if base_dir is not None else "url"
    try:
        games, skipped = catalog.parse(data, origin, base_dir, remember=False)   # never this PC's signed-seen memory
    except LibraryError as e:
        say(f"FAIL the app refuses the whole catalog ({_err(e)})")
        return 1
    raws = data["games"]
    top = check_top(raw, data)
    rows: list[tuple[str, str, str, str]] = []      # id, install, OK/FAIL, details
    warns: list[str] = []
    fails = len(top)

    ids = [g.get("id") for g in raws if isinstance(g, dict)]
    dups = sorted({i for i in ids if isinstance(i, str) and ids.count(i) > 1})
    for s in skipped:
        rows.append((s["id"] or f"#{s['index']}", "?", "FAIL", f"skipped by the app: {s['reason']}"))
        fails += 1
    for d in dups:
        if not any(r[0] == d and "duplicate id" in r[3] for r in rows):
            rows.append((d, "?", "FAIL", "duplicate id"))
            fails += 1
    upcoming, up_skipped = catalog.parse_upcoming(data, [g["id"] for g in games])
    for s in up_skipped:                             # «قريباً»: the app would drop these announcements
        rows.append((s["id"] or f"upcoming#{s['index']}", "soon", "FAIL", f"upcoming skipped by the app: {s['reason']}"))
        fails += 1
    raw_up = data.get("upcoming") if isinstance(data.get("upcoming"), list) else []
    for u in raw_up:
        if isinstance(u, dict) and u.get("id") in {g["id"] for g in games}:
            warns.append(f"{u['id']}: in upcoming and already a real entry (the app shows the entry only)")

    by_index = {}
    valid_i = [i for i in range(min(len(raws), catalog.MAX_GAMES)) if i not in {s["index"] for s in skipped}]
    for i, g in zip(valid_i, games, strict=False):   # entries past MAX_GAMES are not paired
        by_index[g["id"]] = raws[i]

    with tempfile.TemporaryDirectory(prefix="check-catalog-") as t:
        tmp = Path(t)
        for g in games:
            w = warnings_for(g)
            if w:
                warns.append(f"{g['id']}: " + "; ".join(w))
            if g["install"] in catalog.WRITE_KINDS and (bad := file_type_failure(g)):
                rows.append((g["id"], g["install"], "FAIL", bad))  # refused by the installer before any write
                fails += 1
                continue
            if g["install"] in catalog.ONECLICK_KINDS:
                if not download:
                    rows.append((g["id"], g["install"], "OK", "one-click entry valid (zip not downloaded)"))
                    continue
                print(f"... {g['id']}: downloading and checking", file=sys.stderr, flush=True)
                f, summary = check_oneclick(g, tmp)
                fails += bool(f)
                rows.append((g["id"], g["install"], "FAIL" if f else "OK", f[0] if f else summary))
                rows += [("", "", "", x) for x in f[1:]]
                continue
            if g["install"] != "copy":
                rows.append((g["id"], g["install"], "OK", "page only"))
                continue
            if not download:
                rows.append((g["id"], "copy", "OK", "entry valid (zip not downloaded)"))
                continue
            print(f"... {g['id']}: downloading and checking", file=sys.stderr, flush=True)
            f, notes, summary = check_download(g, by_index.get(g["id"], {}), tmp)
            warns += [f"{g['id']}: {x}" for x in notes]
            if f:
                fails += 1
                rows.append((g["id"], "copy", "FAIL", f[0]))
                rows += [("", "", "", x) for x in f[1:]]
            else:
                rows.append((g["id"], "copy", "OK", summary))

    say(f"Catalog {path}: {len(raws)} entries, {len(games)} valid, {len(upcoming)} upcoming, origin '{origin}'"
        + (", zips downloaded" if download else ", zips NOT downloaded (use --download)"))
    for x in top:
        say(f"FAIL {x}")
    w0 = max([len("ID")] + [len(r[0]) for r in rows])
    say(f"{'ID'.ljust(w0)}  INSTALL  RESULT  DETAILS")
    for r in rows:
        say(f"{r[0].ljust(w0)}  {r[1].ljust(7)}  {r[2].ljust(6)}  {r[3]}")
    if warns:
        say("Warnings (not failures):")
        for x in warns:
            say(f"  {x}")
    say(f"FAILED: {fails} problem(s)." if fails else "All entries OK.")
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check an Arrabha Library catalog (arabic-games.json).")
    ap.add_argument("catalog", type=Path)
    ap.add_argument("--download", action="store_true", help="download every copy zip (and mirror) and check it")
    ap.add_argument("--base-dir", type=Path, help="read as a local catalog: relative zip_url paths resolve here")
    a = ap.parse_args(argv)
    logging.getLogger("arrabha_library").addHandler(logging.NullHandler())   # every problem is printed below
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    return run(a.catalog, a.download, a.base_dir)


if __name__ == "__main__":
    sys.exit(main())
