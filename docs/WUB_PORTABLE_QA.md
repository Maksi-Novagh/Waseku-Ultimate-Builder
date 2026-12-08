# WUB — second Windows PC portable preview QA

Status on 2026-12-08: this audit script is committed but has NOT
yet been executed on Windows. Do not equate packaging with a working
in-game mod loader.

## Purpose

Audit the WUB preview ZIP on another Windows x64 PC or a fresh user
profile, without Visual Studio, Git, CMake, or Python. The audit needs
PowerShell 7. The app itself should need only the supported Microsoft
Visual C++ x64 Redistributable and Windows App SDK Runtime compatible
with pinned WinAppSDK 2.7.0. It does not install these prerequisites.

## Make the updated preview on the development PC

From the repository root:

    git pull origin main
    pwsh -NoProfile -File .\native\Publish-WUB.ps1 -Version '0.1.0-preview.2'

The publisher rebuilds native Studio/CLI and runs CTest, packages a
clean Git revision with app-local WinUI DLLs, writes a SHA-256 manifest,
and round-trip checks the ZIP. It refuses to overwrite an existing
archive. The expected local file, if the build succeeds, is:

    native\dist\WUB-0.1.0-preview.2-win-x64.zip

No new archive exists as a verified release until the developer runs
that build successfully. The earlier preview.1 ZIP is a different build.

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

## Remaining release gates

The original 0.1.0-preview.1 ZIP was built and launched on the author's
PC in December 2026. A second-PC/fresh-user validation is still required.

B0h loader-remnant guards passed Windows tests on 2026-12-08:
Python 18/18, four PowerShell fixtures, native CTest 1/1 and both real
read-only diagnoses. This is separate from the portable QA.

The NEW portable ZIP auditor and any preview.2 package are unverified
until the Windows commands pass. R1 remains incomplete until portable
dependencies, GUI, and first-run flows work in a fresh environment.
R2/R2a in-game callbacks still require a separately authorized clean
Steam test installation. Do not rename, delete, bypass or chainload
third-party game-loader files.
