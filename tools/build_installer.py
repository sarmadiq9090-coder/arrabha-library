r"""Build the Windows installer: ``python tools/build_installer.py`` -> ``dist\ArrabhaLibrary-Setup-<version>.exe``.

    python tools/build_installer.py [--ref REV] [--out DIR] [--iss-only]

* The version comes from ``arrabha_library/__init__.py`` (VERSION, SemVer) at the built commit.
* The app is ``git archive <ref>`` (committed files only) in ``app\``; stdlib only, so no packages are installed.
* Python is the embeddable CPython 3.12.10 zip (the last 3.12 release with Windows binaries; later 3.12.x security
  releases are source-only), pinned by sha256 (python.org's sigstore bundle and published MD5 agree). It is taken from ``ARRABHA_TOOLS_EXTRA``
  (default ``E:\arrabha-tools``) and never downloaded unless ``--fetch-python`` is given (python.org, then checked).
* Inno Setup (free) must already be installed: ``ISCC.exe`` from ``ARRABHA_ISCC``, the usual folders or
  ``E:\arrabha-tools\innosetup-*\app``. When it is missing the script writes the ``.iss`` and stops (exit 2); it
  never downloads or runs an Inno Setup installer by itself.
* Per-user install in ``%LOCALAPPDATA%\Programs\ArrabhaLibrary`` (no admin / UAC), Arabic + English wizard, Start
  menu and optional desktop shortcut «مكتبة عرّبها». The uninstaller first runs ``--restore-all`` (every installed
  translation removed with the verified removal; a running game is reported and the others continue); when a game
  could not be restored it says so and keeps the program's data (journals and backups in
  ``%LOCALAPPDATA%\ArrabhaLibrary``) so a reinstall can finish the job.
* Antivirus-friendly by construction: the official signed python.org ``pythonw.exe`` runs plain ``.py`` files; no
  PyInstaller, no UPX or other packer, no obfuscation. The installer carries full VERSIONINFO (FastKiwi,
  «مكتبة عرّبها», version) and ``SHA256SUMS.txt`` is written next to it. The python.org executables keep their own
  VERSIONINFO and are not re-stamped (that would break their Authenticode signature).
``--iss-only`` writes the stage-less ``.iss`` to the output folder (a check of the template; no Python, no Inno).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOLS = Path(os.environ.get("ARRABHA_TOOLS_EXTRA") or r"E:\arrabha-tools")
PYEMBED = {"zip": TOOLS / "python-3.12.10-embed" / "python-3.12.10-embed-amd64.zip",
           "sha256": "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
           "url": "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"}

LAUNCH = r'''import os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "app"))
os.chdir(here)
from arrabha_library.launcher import main
sys.exit(main(sys.argv[1:]))
'''

ISS = r'''#define AppVer "{ver}"
[Setup]
AppId={{{{5E0B7C21-9D43-4A6F-B2E8-ARRABHALIB01}}
AppName=مكتبة عرّبها
AppVersion={{#AppVer}}
AppVerName=مكتبة عرّبها {{#AppVer}}
AppPublisher=FastKiwi
AppPublisherURL=https://fastkiwi.app/
DefaultDirName={{localappdata}}\Programs\ArrabhaLibrary
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={out}
OutputBaseFilename=ArrabhaLibrary-Setup-{{#AppVer}}
SetupIconFile={stage}\app\arrabha_library\web\app.ico
UninstallDisplayIcon={{app}}\app\arrabha_library\web\app.ico
UninstallDisplayName=مكتبة عرّبها
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
VersionInfoVersion={numver}
VersionInfoCompany=FastKiwi
VersionInfoCopyright=FastKiwi
VersionInfoDescription=مكتبة عرّبها - مثبّت
VersionInfoProductName=مكتبة عرّبها
VersionInfoProductVersion={numver}
VersionInfoTextVersion={ver}
VersionInfoProductTextVersion={ver} ({sha10})
VersionInfoOriginalFileName=ArrabhaLibrary-Setup-{ver}.exe
CloseApplications=no
TimeStampsInUTC=yes

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{{cm:CreateDesktopIcon}}"; GroupDescription: "{{cm:AdditionalIcons}}"

[Files]
Source: "{stage}\*"; DestDir: "{{app}}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{{userprograms}}\مكتبة عرّبها"; Filename: "{{app}}\python\pythonw.exe"; Parameters: """{{app}}\launch.pyw"""; WorkingDir: "{{app}}"; IconFilename: "{{app}}\app\arrabha_library\web\app.ico"
Name: "{{userdesktop}}\مكتبة عرّبها"; Filename: "{{app}}\python\pythonw.exe"; Parameters: """{{app}}\launch.pyw"""; WorkingDir: "{{app}}"; IconFilename: "{{app}}\app\arrabha_library\web\app.ico"; Tasks: desktopicon

[Run]
Filename: "{{app}}\python\pythonw.exe"; Parameters: """{{app}}\launch.pyw"""; WorkingDir: "{{app}}"; Description: "{{cm:LaunchProgram,مكتبة عرّبها}}"; Flags: nowait postinstall skipifsilent

[Registry]
; arrabha://game/<id> (the site's «افتحه في مكتبة عرّبها»): per user, removed with the app; it only shows a game
Root: HKCU; Subkey: "Software\Classes\arrabha"; ValueType: string; ValueName: ""; ValueData: "URL:Arrabha Library"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\arrabha"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\arrabha\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{{app}}\app\arrabha_library\web\app.ico"
Root: HKCU; Subkey: "Software\Classes\arrabha\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{{app}}\python\pythonw.exe"" ""{{app}}\launch.pyw"" ""%1"""

[UninstallDelete]
Type: filesandordirs; Name: "{{app}}\app"
Type: filesandordirs; Name: "{{app}}\python"
Type: dirifempty; Name: "{{app}}"

[Code]
function PythonInUse(): Boolean;
var F: TFileStream; P: String;
begin
  Result := False;
  P := ExpandConstant('{{app}}\python\python312.dll');
  if not FileExists(P) then exit;
  try
    F := TFileStream.Create(P, fmOpenReadWrite or fmShareExclusive);
    F.Free;
  except
    Result := True;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if PythonInUse() then
    Result := 'مكتبة عرّبها تعمل الآن. أغلق نافذتها ثم شغّل ملف التثبيت مرة أخرى.';
end;

function DataDir(): String;
begin
  Result := GetEnv('ARRABHA_LIBRARY_HOME');
  if Result = '' then Result := ExpandConstant('{{localappdata}}\ArrabhaLibrary');
end;

// Every installed translation is removed BEFORE the program's files go (its Python is still there). A game that
// could not be restored (running, a damaged backup) is named; the data folder with its journal and backup stays.
function InitializeUninstall(): Boolean;
var RC: Integer; Json: String;
begin
  Result := not PythonInUse();
  if not Result then begin
    MsgBox('مكتبة عرّبها تعمل الآن. أغلق نافذتها ثم أزِل تثبيتها مرة أخرى.', mbInformation, MB_OK);
    exit;
  end;
  ForceDirectories(DataDir());
  Json := AddBackslash(DataDir()) + 'restore-all-last.json';
  if not Exec(ExpandConstant('{{app}}\python\python.exe'), '"' + ExpandConstant('{{app}}\launch.pyw') + '" --restore-all "' + Json + '"',
              ExpandConstant('{{app}}'), SW_HIDE, ewWaitUntilTerminated, RC) then RC := -1;
  if RC <> 0 then begin
    Log('restore-all: some translations were NOT removed (exit ' + IntToStr(RC) + '), see ' + Json);
    if not UninstallSilent then
      Result := MsgBox('لم نتمكّن من إزالة تعريب لعبة أو أكثر (ربما لأن اللعبة أو Steam تعمل الآن). التفاصيل في:' + #13#10 + Json + #13#10#13#10 +
                       'أغلق الألعاب وSteam ثم أعد المحاولة. هل تريد متابعة إزالة البرنامج على أي حال؟ (بياناته ونسخه الاحتياطية تبقى في مكانها)',
                       mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES
    else
      Result := False;
  end;
end;
'''


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


def version_at(ref: str) -> tuple[str, str]:
    sha = _git("rev-parse", ref)
    text = _git("show", f"{sha}:arrabha_library/__init__.py")
    m = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', text, re.MULTILINE)
    if not m:
        raise SystemExit("VERSION (SemVer) not found in arrabha_library/__init__.py")
    return m.group(1), sha


def numeric(ver: str) -> str:
    return ".".join(ver.split(".") + ["0"])


def iscc_path() -> Path | None:
    cands = [os.environ.get("ARRABHA_ISCC", "")]
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            cands += [str(p / "ISCC.exe") for p in Path(base).glob("Inno Setup*")]
            cands += [str(p / "ISCC.exe") for p in (Path(base) / "Programs").glob("Inno Setup*")]
    cands += [str(p / "app" / "ISCC.exe") for p in TOOLS.glob("innosetup-*")]
    return next((Path(c) for c in cands if c and Path(c).is_file()), None)


def stage_python(dst: Path, fetch: bool) -> None:
    z = PYEMBED["zip"]
    if not z.is_file():
        if not fetch:
            raise SystemExit(f"missing {z}: put the pinned embeddable Python there, or pass --fetch-python")
        z.parent.mkdir(parents=True, exist_ok=True)
        import urllib.request
        urllib.request.urlretrieve(PYEMBED["url"], z)
    if sha256(z) != PYEMBED["sha256"]:
        raise SystemExit(f"sha256 mismatch: {z} (refused)")
    with zipfile.ZipFile(z) as zf:
        zf.extractall(dst)
    pth = next(dst.glob("python3*._pth"))
    pth.write_text("python312.zip\n.\n..\\app\n", encoding="utf-8")       # the app folder, nothing from the PC


def write_iss(out: Path, stage: Path, ver: str, sha: str) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    iss = out / "arrabha-library.iss"
    iss.write_text("\ufeff" + ISS.format(ver=ver, numver=numeric(ver), sha10=sha[:10], out=out, stage=stage),
                   encoding="utf-8")
    return iss


def write_sums(out: Path) -> Path:
    """SHA256SUMS.txt next to the release files (every installer in ``out``), sha256sum format."""
    lines = [f"{sha256(p)}  {p.name}" for p in sorted(out.glob("ArrabhaLibrary-Setup-*.exe"))]
    f = out / "SHA256SUMS.txt"
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f


def build(out: Path, ref: str, fetch: bool, iss_only: bool) -> int:
    ver, sha = version_at(ref)
    work = REPO / "build" / "installer"
    stage = work / "stage"
    if iss_only:
        print(write_iss(out, stage, ver, sha))
        return 0
    if work.exists():
        shutil.rmtree(work)
    (stage / "app").mkdir(parents=True)
    tmp = work / "app.zip"
    subprocess.run(["git", "-C", str(REPO), "archive", "--format=zip", "-o", str(tmp), sha, "arrabha_library"],
                   check=True)
    with zipfile.ZipFile(tmp) as z:
        z.extractall(stage / "app")
    tmp.unlink()
    (stage / "launch.pyw").write_text(LAUNCH, encoding="utf-8")
    (stage / "release.json").write_text(json.dumps({"app": "arrabha-library", "version": ver, "sha": sha}), "utf-8")
    stage_python(stage / "python", fetch)
    iss = write_iss(out, stage, ver, sha)
    iscc = iscc_path()
    if iscc is None:
        print(f"Inno Setup (ISCC.exe) not found: staged {stage} and wrote {iss}; install the free Inno Setup and "
              "run this again.")
        return 2
    subprocess.run([str(iscc), "/Q", str(iss)], check=True)
    exe = out / f"ArrabhaLibrary-Setup-{ver}.exe"
    digest = sha256(exe)
    (out / (exe.name + ".sha256")).write_text(f"{digest}  {exe.name}\n", encoding="utf-8")
    write_sums(out)
    print(json.dumps({"installer": str(exe), "sha256": digest, "version": ver, "commit": sha}))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build dist/ArrabhaLibrary-Setup-<version>.exe")
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--out", default=str(REPO / "dist"))
    ap.add_argument("--fetch-python", action="store_true", help="download the pinned embeddable Python if missing")
    ap.add_argument("--iss-only", action="store_true", help="only write the .iss (template check)")
    a = ap.parse_args(argv)
    return build(Path(a.out).resolve(), a.ref, a.fetch_python, a.iss_only)


if __name__ == "__main__":
    sys.exit(main())
