# WUB — Minimal Host in-game smoke path (experimental)

**Status 2026-12-07:** minimal Host + SDK compilation, eight bridge-contract cases and SHA-256 build receipt **validated on Windows** (Host SHA-256 `058d58decf61540f1f7cb230b22351b893b455c08a7a0a83a8e689900fa2468c`). The expanded headless installer fixture remains **pending a complete passing run**. Neither source compilation nor synthetic installation proves a real Data Center callback.

## Why this path exists

The full Wmr.Host build includes a Unity IMGUI overlay and requires the
actual game's generated IL2CPP/Unity interop assemblies. The minimal
headless build intentionally excludes that overlay but retains the real
MelonMod lifecycle, WMR managed/event loader and local Studio heartbeat.

The minimal Host therefore provides a smaller **first runtime-smoke target**
after the independent Wub.IntegrationProbe callback has succeeded. It has
no in-game GUI. The Studio bridge reports hub_gui_ok=false by design.

## Build artifact identity: strict loader SHA-256 matching

Running the already-established minimal build:

    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference

now bundles Wmr.SDK.dll beside Wmr.Host.dll and writes a *build-only*
JSON receipt to:

    runtime\Wmr.Host\bin\headless\Release\net6.0\wmr.headless-smoke-build.json

The receipt contains: schema (wmr.headless-smoke-build.v1), mode
(headless-smoke), net6.0 target, gui_included=false, in_game_callbacks_verified=false,
SHA-256 of the MelonLoader.dll used during compilation, SHA-256 of Wmr.Host.dll,
and SHA-256 of Wmr.SDK.dll.

**An official v0.7.3 reference is only a build reference.** The patched
Unity-6-compatible MelonLoader DLL in an authorized test game may have
DIFFERENT bytes. An official-reference build is then NOT eligible for
the game-side Host smoke, even when both share version 0.7.3.

## The authorized game-side gate (not for current game directory)

The existing game installation contains a foreign winmm.dll / Online-Fix
loader, and must not be changed, chained, patched, renamed or used as
the test environment.

Only after a separate properly licensed Steam install has passed a
reversible MelonLoader no-mod bootstrap and the independent integration
probe has genuinely run, restore that probe and rebuild the minimal Host
against the **actual** patched MelonLoader managed reference:

    $game = 'X:\SteamLibrary\steamapps\common\Data Center'
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -LoaderNet6 (Join-Path $game 'MelonLoader\net6')

This build step reads that managed DLL as a compile reference; it does not
install or launch anything in the game. It runs the 8 standalone Studio
bridge scenarios and emits a new exact SHA-256 receipt.

Then inspect the Host installer **without writing to the game**:

    pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Preview -GameDir $game -HeadlessSmoke

Read the "Headless smoke build/loader match" and "Headless smoke blocker"
diagnostics. If mismatched, STOP and rebuild against the correct managed
reference; do not edit the receipt or suppress the check.

Only after review and explicit consent on a **clean test installation**,
the installer supports:

    pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Install -GameDir $game -HeadlessSmoke -AcceptRisk

Mandatory install protections remain: no running Data Center process,
actual loader, native version.dll and reversible-loader state present;
no foreign winmm.dll/winhttp.dll; no existing WMR Host directory, staging
directory or journal; valid receipt schema and SHA-256 matching the game
MelonLoader.dll and both build outputs; all installed Host files recorded
in the rollback journal. The installer cannot silently replace user DLLs.

Use the native bridge read-only status while the authorized game is
running via Steam, and confirm the PID/image and heartbeat:

    & .\native\out\x64\Release\wmr-native.exe game-bridge --game-dir $game

"Host installed" is not "Host connected": it must show a fresh RUNNING
heartbeat from the correct Data Center.exe process. The minimal mode
reports hub_gui_ok=false. After the test, close the game and restore
only the exact WUB-owned Host files:

    pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Restore -GameDir $game

Restoration is deliberately independent of loader availability and still
refuses to delete an unexpected or modified file.

## Offline Windows checks before considering real game use

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference
    pwsh -NoProfile -File .\tests\Test-WmrHostFixture.ps1

The Host fixture uses its existing verified TEMP-only marker and fake
non-executable game DLLs. It now also exercises a fake headless build
receipt: matching preview, wrong MelonLoader SHA rejection, tampered SDK
rejection, SHA-bound Host installation and restoration.

**The receipt generation was proven on Windows.** In the first expanded fixture run, its real installer Preview correctly printed `Headless smoke build/loader match: True` and `Headless smoke blocker: NONE`; then the test itself failed with `HEADLESS_VALID_RECEIPT_NOT_RECOGNIZED` because `Write-Host` emits to PowerShell stream 6, which was not captured by `Out-String`. The fixture now redirects `6>&1` for the two Preview captures and explicitly checks that `blocker: NONE` is present. This correction still needs a Windows re-test. The existing game root's foreign proxy remains a hard stop; do not copy any Host DLL into it.
