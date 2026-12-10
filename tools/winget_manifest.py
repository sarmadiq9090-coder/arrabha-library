r"""winget manifests for a released installer (docs/distribution.md): three YAML files in the layout of
github.com/microsoft/winget-pkgs (manifests/f/FastKiwi/ArrabhaLibrary/<version>/).

    python tools/winget_manifest.py --url <https URL of ArrabhaLibrary-Setup-<v>.exe> (--installer <file> | --sha256 <hex>)
                                    [--version V] [--out DIR] [--license TEXT]

The version defaults to arrabha_library.VERSION. With ``--installer`` the sha256 is computed from the file (the same
file that is at ``--url``). Writes nothing outside ``--out`` (default ``dist/winget``) and submits nothing: the owner
checks the files with ``winget validate`` and opens the pull request on winget-pkgs (or uses ``wingetcreate``).
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from arrabha_library import VERSION  # noqa: E402

PACKAGE = "FastKiwi.ArrabhaLibrary"
PRODUCT_CODE = "{5E0B7C21-9D43-4A6F-B2E8-ARRABHALIB01}_is1"      # Inno Setup: AppId + "_is1" (tools/build_installer.py)
SCHEMA = "1.6.0"
HEADER = "# Created with tools/winget_manifest.py (Arrabha Library)\n"


def _q(s: str) -> str:
    """A YAML double-quoted scalar."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def manifests(version: str, url: str, sha256: str, license_: str) -> dict[str, str]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"bad version: {version}")
    if not re.fullmatch(r"https://\S+\.exe", url):
        raise SystemExit("the URL must be an https link to the .exe")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise SystemExit("bad sha256")
    common = f"PackageIdentifier: {PACKAGE}\nPackageVersion: {version}\n"
    return {
        f"{PACKAGE}.yaml": HEADER + f"# yaml-language-server: $schema=https://aka.ms/winget-manifest.version.{SCHEMA}.schema.json\n"
        + common + f"DefaultLocale: en-US\nManifestType: version\nManifestVersion: {SCHEMA}\n",
        f"{PACKAGE}.installer.yaml": HEADER
        + f"# yaml-language-server: $schema=https://aka.ms/winget-manifest.installer.{SCHEMA}.schema.json\n" + common
        + "InstallerType: inno\nScope: user\nInstallModes:\n- interactive\n- silent\n- silentWithProgress\n"
        + "UpgradeBehavior: install\n"
        + f"ProductCode: {_q(PRODUCT_CODE)}\n"
        + "Installers:\n- Architecture: x64\n"
        + f"  InstallerUrl: {_q(url)}\n  InstallerSha256: {sha256.upper()}\n"
        + f"ManifestType: installer\nManifestVersion: {SCHEMA}\n",
        f"{PACKAGE}.locale.en-US.yaml": HEADER
        + f"# yaml-language-server: $schema=https://aka.ms/winget-manifest.defaultLocale.{SCHEMA}.schema.json\n" + common
        + "PackageLocale: en-US\nPublisher: FastKiwi\nPublisherUrl: https://fastkiwi.app/\n"
        + "PackageName: Arrabha Library\nPackageUrl: https://fastkiwi.app/\n"
        + f"License: {_q(license_)}\n"
        + "ShortDescription: Install and remove published Arabic translations of PC games, safely and reversibly.\n"
        + "Description: |-\n  مكتبة عرّبها: تثبيت تعريبات الألعاب العربية المنشورة وإزالتها بأمان.\n"
        + "  Finds your Steam, Epic and GOG games, verifies every download, keeps a backup of the original files and"
        + " removes a translation with one press.\n"
        + "Tags:\n- arabic\n- translation\n- localization\n- games\n- steam\n"
        + f"ManifestType: defaultLocale\nManifestVersion: {SCHEMA}\n",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--installer", type=Path)
    g.add_argument("--sha256")
    ap.add_argument("--version", default=VERSION)
    ap.add_argument("--out", type=Path, default=REPO / "dist" / "winget")
    ap.add_argument("--license", default="Proprietary", help="the licence name shown by winget (owner's decision)")
    a = ap.parse_args(argv)
    sha = a.sha256 or hashlib.sha256(a.installer.read_bytes()).hexdigest()
    out = a.out / "manifests" / "f" / "FastKiwi" / "ArrabhaLibrary" / a.version
    out.mkdir(parents=True, exist_ok=True)
    for name, text in manifests(a.version, a.url, sha, a.license).items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        print(out / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
