# WUB — second Windows PC portable preview QA

Status on 2026-12-08: the portable auditor **passed on Windows** for both
preview.1 and the newly published-to-disk preview.2 ZIP. Native build,
CTest twice, archive re-extraction, full SHA-256 checks and packaged CLI
all PASS. **Preview.2 GUI smoke passed on the developer PC** (PID 23532, responding WinUI title). A fresh Windows account/second PC has NOT been tested yet.
Packaging is not proof of actual game mod loading.

## Purpose

Audit the WUB preview ZIP on another Windows x64 PC or a fresh user
profile, without Visual Studio, Git, CMake, or Python. The audit needs
PowerShell 7. The app itself should need only the supported Microsoft
Visual C++ x64 Redistributable and Windows App SDK Runtime compatible
with pinned WinAppSDK 2.7.0. It does not install these prerequisites.

## Preview.2 local artifact — already built

The developer ran `native/Publish-WUB.ps1 -Version '0.1.0-preview.2'`
successfully on Windows on 2026-12-08. It compiled C++20/WinUI Studio,
ran CTest 1/1 PASS twice, generated and re-extracted the following ZIP
and verified its SHA-256 manifest:

    native\dist\WUB-0.1.0-preview.2-win-x64.zip

**ZIP SHA-256:** `6c60f5fd01f9eedb181c42b9e8c0d43399fd3482852d72b9b836de0d8f29b442`

`native/Test-WubPortable.ps1` also independently audited the ZIP
and passed its packaged CLI smoke test. Preview.1 similarly passed.

Do **not** rerun the publisher with the same preview.2 version: it
intentionally refuses overwriting an existing archive. This ZIP was
created on the user's PC, **not uploaded to a verified GitHub Release**.
Future revisions should choose a distinct preview version and run the
same checks.

## Offline archive and CLI check on any Windows PC

Copy the ZIP and native/Test-WubPortable.ps1 to the other PC. The
script is standalone and does not require the Git repository:

    pwsh -NoProfile -File .\Test-WubPortable.ps1 -ArtifactPath '.\WUB-0.1.0-preview.2-win-x64.zip'

It checks ZIP paths, duplicate entries, unsafe links, file sizes,
manifest schema/version/commit, the SHA-256 hash of every listed file,
no unlisted files, app-local DLL presence and no bundled game or
third-party loader files. Then it executes only the packaged
wmr-native.exe version command. It does NOT start Data Center,
MelonLoader or Steam, and does NOT install anything.

Alternatively pass the already extracted WUB-...-win-x64 directory
as -ArtifactPath. For a ZIP input, verification uses a disposable TEMP
folder and cleans it afterward.

## New negative regression for archive safety

A new fixture checks that the verifier rejects **tampered or unexpected
files**, not only valid archives. It works on an extracted disposable
copy of the already-built ZIP, not the original:

    pwsh -NoProfile -File .\tests\Test-WubPortableFixture.ps1 -ArtifactPath '.\native\dist\WUB-0.1.0-preview.2-win-x64.zip'

It tests checksum tampering, unlisted files, a SHA-listed `winmm.dllk`,
missing CLI binary, and a malicious ZIP traversal entry. Finally,
it rechecks the restored TEMP copy. No WUB GUI or Data Center runs.

**Windows PASS, 2026-12-08:** all negative cases passed against a disposable copy: README tampering, unlisted file, SHA-listed third-party loader remnant, missing CLI, ZIP traversal and full restoration. The original ZIP was left unchanged.

## Optional WUB GUI check

First extract the ZIP normally. Make sure no other WUB or WMR Studio
instance is running, then run:

    pwsh -NoProfile -File .\Test-WubPortable.ps1 -ArtifactPath '.\WUB-0.1.0-preview.2-win-x64' -LaunchSmoke -ObserveSeconds 10

The command launches only App/WUB.exe and confirms a responding WinUI
window with a nonzero main handle and WUB title. It leaves the GUI
open for visual inspection; close it normally.

If -LaunchSmoke is run with a ZIP rather than an extracted folder, the
temporary extraction remains until the GUI has been closed. Delete
that TEMP folder manually afterward.

A person must still check Settings, the missing-game first-run
experience, Steam library discovery, folder picker, and the Connexion
au jeu warning. The smoke does not verify each screen automatically.
A launch may read the Steam libraries for discovery but does not modify
game files or saves.

## Fresh-settings / first-run smoke (new; Windows test pending)

A standalone `native/Test-WubFirstRun.ps1` runs an additional smoke of
an **already-extracted** preview.2 without changing your normal WUB
settings. It audits the portable package first, then checks that the
native CLI correctly reports no game for an EMPTY synthetic Steam
library under TEMP. It launches only `App/WUB.exe` with TEMP
`LOCALAPPDATA` and `APPDATA`, verifies a responsive WinUI window and
checks the WUB startup trace in that isolated settings folder.

Run after closing the previous WUB window:

    pwsh -NoProfile -File .\native\Test-WubFirstRun.ps1 -ArtifactPath '.\native\dist\extracted-preview-2\WUB-0.1.0-preview.2-win-x64'

**Important:** this does not change Windows Steam registry discovery.
On a PC where Steam already has Data Center, WUB may still detect the
game. That is not proof of missing-game onboarding. On a genuinely
clean user account or second Windows PC with no Data Center, use
`-RequireGameAbsent` and visually check the Welcome/Configure
Data Center card. Do not use that flag on a PC with the game installed.

When the smoke succeeds it leaves its WUB GUI open for inspection and
retains a TEMP first-run folder while it may be in use. Close the GUI
normally, then remove only that displayed TEMP folder.

**Windows run PASS, 2026-12-08:** SHA/CLI baseline, empty synthetic Steam discovery, responding WinUI PID `8448` and sandboxed startup log. Current user Steam discovery returned `found=true`; no-game Welcome/Configure card still needs a truly clean profile. The helper retained this Windows TEMP folder while the GUI could be active: `WUB-FirstRun-8c9125e1d2a44b29841fbb3b62470dd5`. **Close the window before removing that folder**, and never delete another user's settings. The fresh-account/second-PC release gate stays open.

## Transfer-ready second-PC kit (new source; Windows run pending)

Instead of rebuilding preview.2, use the existing SHA-256-verified local
ZIP to assemble a private transfer folder from the repository root:

    pwsh -NoProfile -File .\native\Prepare-WubPortableTrial.ps1 -ArtifactPath '.\native\dist\WUB-0.1.0-preview.2-win-x64.zip'

This creates (when successful) a new, non-overwriting
`native/dist/WUB-0.1.0-preview.2-win-x64-SecondPC-Trial` directory with
the existing ZIP, standalone portable auditor and first-run script,
`README-SECOND-PC.txt`, and `SHA256-TRANSFER.txt`. The script first
revalidates the original archive/CLI; it does not compile, install or
launch Data Center. **Kit creation has not yet been executed on Windows.**

Copy the ENTIRE directory onto another Windows PC or fresh account.
The readme explains the CLI audit, ZIP extraction, and first-run
`-RequireGameAbsent -WaitForClose` check. The `-WaitForClose` option
waits until you close WUB yourself, then cleans only its disposable
first-run TEMP settings folder. It was added after the initial
settings-isolation smoke and is not yet independently Windows-tested.

**The earlier 2026-12-08 first-run run retained** a
`WUB-FirstRun-<random-id>` folder under Windows TEMP. After closing
the GUI from that run, the tester may delete only the exact temporary
folder printed by their own console output. It is not the normal WUB
settings. Never delete another user's folders or remove this folder
while its GUI runs.

## Remaining release gates

The original 0.1.0-preview.1 ZIP was built and launched on the author's
PC in December 2026. A second-PC/fresh-user validation is still required.

B0h loader-remnant guards passed Windows tests on 2026-12-08:
Python 18/18, four PowerShell fixtures, native CTest 1/1 and both real
read-only diagnoses. This is separate from the portable QA.

The standalone auditor and preview.2 archive passed positive and negative
Windows tests, and the extracted preview.2 GUI responded correctly for
the developer. R1 remains incomplete until portable dependencies, the
first-run UI, and settings work in a genuinely fresh account or PC.
R2/R2a in-game callbacks still require a separately authorized clean
Steam test installation. Do not rename, delete, bypass or chainload
third-party game-loader files.
