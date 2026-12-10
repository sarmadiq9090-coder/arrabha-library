# Distribution: winget and the Microsoft Store

Both need the owner (accounts, a public release, a decision on the licence). What is ready in the repo is listed
first in each part; nothing here is submitted automatically.

## winget

Ready: `tools/winget_manifest.py` writes the three manifests (version, installer, default locale; schema 1.6.0,
checked against Microsoft's JSON schemas) for an installer published at a public https URL.

1. Build the installer (`python tools/build_installer.py`) and publish it as a GitHub release asset (the URL must stay
   the same forever: winget re-downloads it to check the sha256).
2. `python tools/winget_manifest.py --url <release asset URL> --installer dist\ArrabhaLibrary-Setup-<v>.exe --license "<licence>"`
   writes `dist\winget\manifests\f\FastKiwi\ArrabhaLibrary\<v>\`.
3. On Windows: `winget validate dist\winget\manifests\f\FastKiwi\ArrabhaLibrary\<v>` and
   `winget install --manifest dist\winget\manifests\f\FastKiwi\ArrabhaLibrary\<v>` in a clean user account.
4. Fork https://github.com/microsoft/winget-pkgs, add the folder, open a pull request (or `wingetcreate submit`).
   Their bots scan the installer; an unsigned installer is accepted, but antivirus flags hold the review.

Owner decisions: the licence text (`--license`, default "Proprietary"), and whether the package id stays
`FastKiwi.ArrabhaLibrary`. Each new version: steps 1–4 again (`wingetcreate update` can do 2 and 4 in one go).

## Microsoft Store

Two ways in; both start with a Partner Center developer account.

* **MSIX (the Store signs it: no certificate to buy, SmartScreen warning gone, Store updates).** Not ready yet;
  what it needs in this app:
  * an MSIX package of the same files (the embedded Python + `app\`), entry point `pythonw.exe launch.pyw`,
    capability `runFullTrust` (the app writes into game folders outside the package, which full trust allows);
  * «التشغيل مع ويندوز» through the package's `windows.startupTask` extension instead of the HKCU Run key
    (`settings.run_key_set` / `run_key_delete`), which a packaged app cannot use for itself;
  * `%LOCALAPPDATA%\ArrabhaLibrary` is redirected into the package's own folder by Windows: fine for the app, but
    the uninstaller step (`--restore-all`) must run before the package is removed, which MSIX does not offer: the
    Store listing must tell users to press «أزل كل التعريبات» first;
  * the in-app update (`selfupdate.py`) must be turned off in the Store build (the Store updates it).
* **EXE/MSI listing (the current Inno Setup installer).** Microsoft's policy for this route requires the installer to
  be signed with a certificate from a CA in the Microsoft Trusted Root Program, i.e. the paid certificate that was
  ruled out. Check the current Partner Center requirements before choosing it.
