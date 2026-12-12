r"""«جهّز تعريبك»: the translator's kit. From a folder laid out exactly like the game folder (only the translation's
files), make the zip the app installs and its catalog entry, then check both with the app's own rules.

    python tools/make_translation.py <folder> --id my-game --name-ar "..." --name-en "..." --appid 123
        --build 456 --version 1.0.0 [--game-dir "C:\...\common\My Game"] [--translator "..."]
        [--readme readme.txt] [--detect MyGame.exe] [--out-dir dist]

Writes ``<id>-ar-<version>.zip`` and ``<id>.entry.json`` in ``--out-dir``. ``--game-dir`` (the real game, read
only) tells which files replace an original of the game (``removal.restore``: the app keeps the original and puts it
back on removal) and which are new (``removal.delete``). Without it every file is taken as new: check the list.
Nothing is uploaded; the entry's ``zip_url`` is a placeholder until the zip is published. See docs/translators.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from arrabha_library import catalog  # noqa: E402
from arrabha_library.common import LibraryError, path_form  # noqa: E402
from arrabha_library.zipcheck import README, file_type_problem, loader_problem, zip_members, zip_sums  # noqa: E402

PLACEHOLDER = "https://github.com/OWNER/REPO/releases/download/TAG/FILE.zip"
DEFAULT_README = ("تعريب {name} إلى العربية.\n"
                  "الأسهل: ثبّته من «مكتبة عرّبها» (https://fastkiwi.app/ar/arrabha-library/): تحفظ نسخة من ملفات "
                  "اللعبة وتزيله بضغطة.\n"
                  "يدوياً: ١. أغلق اللعبة. ٢. انسخ محتوى هذا الملف (عدا هذا الملف) إلى مجلد اللعبة واقبل الاستبدال.\n")
SKIP = {"desktop.ini", "thumbs.db", ".ds_store"}


def files_of(folder: Path) -> list[str]:
    out = []
    for p in sorted(folder.rglob("*")):
        if p.is_symlink():
            raise SystemExit(f"a link is not allowed in a translation: {p}")
        if p.is_file() and p.name.lower() not in SKIP:
            rel = p.relative_to(folder).as_posix()
            if path_form(rel):
                raise SystemExit(f"a name Windows cannot use safely: {rel} ({path_form(rel)})")
            if rel == README:
                raise SystemExit(f"{README} is written by this tool: remove it from the folder (use --readme)")
            out.append(rel)
    if not out:
        raise SystemExit("the folder holds no file")
    return out


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def build(a) -> dict:
    folder = Path(a.folder)
    rels = files_of(folder)
    game_dir = Path(a.game_dir) if a.game_dir else None
    restore = [r for r in rels if game_dir and (game_dir / r).is_file()]
    delete = [r for r in rels if r not in restore]
    dirs = sorted({r.split("/")[0] for r in delete if "/" in r and not (game_dir and (game_dir / r.split("/")[0]).exists())})
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zpath = out_dir / f"{a.id}-ar-{a.version}.zip"
    readme = Path(a.readme).read_text(encoding="utf-8") if a.readme else DEFAULT_README.format(name=a.name_ar)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rels:
            z.write(folder / r, r)
        z.writestr(README, readme.encode("utf-8"))
    entry = {"id": a.id, "name_ar": a.name_ar, "name_en": a.name_en, "store": "steam", "appid": str(a.appid),
             "build_id": str(a.build), "version": a.version, "install": "copy", "zip_url": PLACEHOLDER,
             "sha256": sha256(zpath), "size": zpath.stat().st_size,
             "page": f"https://fastkiwi.app/ar/game-localizations/{a.id}/",
             "note_ar": "تعريب مجتمعي غير رسمي.", "detect": a.detect or [],
             "removal": {"delete": delete, "dirs": dirs, "restore": restore}}
    if a.translator:
        entry["translator"] = a.translator
    return {"zip": zpath, "entry": entry, "guessed": game_dir is None}


def check(entry: dict, zpath: Path) -> list[str]:
    """The app's own rules: the entry as the catalog reads it, the zip as the installer reads it."""
    problems = []
    g, why = catalog.validate_entry(dict(entry, zip_url=zpath.name), "file", zpath.parent)
    if g is None:
        return [f"catalog entry refused: {why}"]
    try:
        with zipfile.ZipFile(zpath) as zf:
            members = zip_members(zf, zpath.stat().st_size)
            loader = loader_problem("copy", zip_sums(zf, members, "copy"))
    except LibraryError as e:
        return [f"zip refused: {e.code}: {e.detail}"]
    declared = {x.lower() for x in g["removal"]["delete"] + g["removal"]["restore"]}
    problems += [f"not declared: {r}" for r in members if r.lower() not in declared]
    bad = file_type_problem("copy", members)
    if bad:
        problems.append(f"file type the app never installs here: {bad} (no program; code only where the game's loader "
                        "needs it, docs/catalog.md \"File types\")")
    if loader:
        problems.append(f"loader file is not the official release's (use the BepInEx / XUnity release as it is): {loader}")
    if not entry["detect"]:
        problems.append("add --detect (a file or folder only the game has, e.g. Game.exe or Game_Data/)")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    for k in ("--id", "--name-ar", "--name-en", "--appid", "--build", "--version"):
        ap.add_argument(k, required=True)
    ap.add_argument("--game-dir")
    ap.add_argument("--translator", default="")
    ap.add_argument("--readme")
    ap.add_argument("--detect", action="append")
    ap.add_argument("--out-dir", default="dist")
    a = ap.parse_args(argv)
    r = build(a)
    (Path(a.out_dir) / f"{a.id}.entry.json").write_text(json.dumps(r["entry"], ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
    problems = check(r["entry"], r["zip"])
    print(f"zip: {r['zip']} ({r['entry']['size']} bytes, sha256 {r['entry']['sha256']})")
    print(f"new files: {len(r['entry']['removal']['delete'])}, replaced game files: {len(r['entry']['removal']['restore'])}")
    if r["guessed"]:
        print("note: without --game-dir every file is taken as new; files that replace the game's own must be in "
              "removal.restore so the original comes back on removal.")
    for p in problems:
        print("problem: " + p)
    print("next: upload the zip, put its address in zip_url, add the entry to the catalog and run "
          "tools/check_catalog.py --download.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
