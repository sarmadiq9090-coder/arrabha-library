"""The release page text for the current VERSION: «ما الجديد» from arrabha_library/changes.py, the installer's sha256
and how to check it. ``python tools/release_notes.py <out.md> <SHA256SUMS.txt> [last released version]`` (used by
.github/workflows/release.yml): with the last released version, every version since it is listed."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from arrabha_library import VERSION, changes  # noqa: E402


def notes(sums: str, last: str = "") -> str:
    groups = changes.since(last, VERSION) if last else changes.current(VERSION)
    out = [f"## مكتبة عرّبها {VERSION}", "", "### ما الجديد" + (f" منذ {last}" if last else ""), ""]
    for g in groups:
        if len(groups) > 1:
            out += [f"**{g['version']}**", ""]
        out += [f"- {x}" for x in g["items"]] + [""]
    if not groups:
        out += ["- إصلاحات وتحسينات.", ""]
    out += ["### التثبيت", "",
            f"نزّل `ArrabhaLibrary-Setup-{VERSION}.exe` وشغّله. يُثبَّت لحسابك فقط ولا يطلب صلاحيات المدير.",
            "إن كانت عندك نسخة سابقة فالمثبّت يحدّثها ويحتفظ بتعريباتك.", "",
            "### البصمة (SHA-256)", "", "```", sums.strip(), "```", "",
            "للتحقق في PowerShell: `Get-FileHash .\\ArrabhaLibrary-Setup-" + VERSION + ".exe`", "",
            "---", "", f"Arrabha Library {VERSION}: see the Arabic notes above. Per-user installer (no admin); "
            "SHA-256 above and in SHA256SUMS.txt."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    a = sys.argv[1:] if argv is None else argv
    sums = Path(a[1]).read_text(encoding="utf-8") if len(a) > 1 else ""
    last = a[2].lstrip("v") if len(a) > 2 else ""
    Path(a[0]).write_text(notes(sums, last), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
