# WUB — implementation roadmap (Data Center companion)

**Direction confirmed 2026-12-07:** WUB is **not** a MelonLoader-only utility. WUB is the complete native Windows companion app. It embeds **WMR** as a complementary mod ecosystem, alongside support for ordinary MelonLoader Mods and Plugins. Trainer, offline 3D map, live player marker, drag-to-teleport and in-game desktop shopping belong to the long-term product.

The detailed engineering and safety contract is in [WUB_PRODUCT_SPEC.md](WUB_PRODUCT_SPEC.md). This document records **completed evidence**, **missing functionality**, and an ordered plan. It does not claim planned features are already functional.

## Verified baseline

- [x] **2026-12-07 portable packaging on author's Windows PC:** native C++20 Core/Studio built, CTest 1/1 PASS twice, `Publish-WUB.ps1` built and round-trip checksum-verified an unsigned x64 preview archive. This is packaging validation, not a loaded-mod or clean-PC release test.

- [x] Patched MelonLoader 0.7.3 support module started with Data Center / Unity 6000.6.10f1 / IL2CPP metadata108 in a real test, 2026-12-04.
- [x] Historical read-only AtlasProbe 0.3.2 observed 1,049 rack mounts and the two-floor layout, 2026-12-04. The original source was removed from main during a 2026-12-07 cleanup; Git history retains it.
- [x] C++20 native WMR Core/CLI and WinUI 3 Studio compiled and a visible responsive Studio window was confirmed on Windows, 2026-12-06.
- [x] **2026-12-07 follow-up Windows validation:** Core build PASS, WinUI 3 build PASS, CTest 1/1 PASS, Studio process responding with window title `WUB — WMR Studio — Data Center` (PID 31272 at inspection). No Data Center files modified. This validates the *pre-MAP0* native build, **not** the untested managed Host or new map source.
- [x] Repository includes early WMR-managed mod SDK, event packs, legacy inspector, read-only inventory, developer bridge and approval workflow prototypes.
- [x] Obsolete Python-only datacenter builder, rack/SAN/save planner and associated fixtures were removed, 2026-12-07.
- [x] Old Trainer/Atlas UI/Host code removed during scope simplification, 2026-12-07; **their future role is restored by WUB product specification, but the code is not yet rebuilt or tested**.
- [x] `README.md` and this roadmap corrected to distinguish WUB desktop product from its WMR runtime.

## Immediate priority — usable public mod runner

- [ ] **R0: First-run UX** — Steam multi-library discovery, invalid-game onboarding, native folder picker and legacy DLL file list committed; now compile/test on Windows and check a fresh account without Data Center.
- [ ] **R1: Portable preview, local ZIP pipeline PASS (Windows 2026-12-08):** preview.1 previously built and launched locally. New `WUB-0.1.0-preview.2-win-x64.zip` **built from `main`, C++20/WinUI 3 successful, native CTest 1/1 PASS twice during publish, publisher's ZIP round-trip SHA-256 PASS**, and standalone `Test-WubPortable.ps1` passed SHA-256/archive/CLI audits for BOTH preview.1 and preview.2 on the developer PC. **preview.2 ZIP SHA-256: `6c60f5fd01f9eedb181c42b9e8c0d43399fd3482852d72b9b836de0d8f29b442`.** This archive is on the user's Windows disk; it is NOT verified as a GitHub Release attachment. **Still pending:** preview.2 GUI launch, fresh Windows user/second-PC prerequisites and onboarding, and real mod loading. Do not mark R1/public stable complete.
- [x] **R1a: standalone portable ZIP/CLI auditor validated locally, Windows 2026-12-08:** `native/Test-WubPortable.ps1` PASS against preview.1 and the new preview.2 archive: extracted ZIP, verified manifest/version/complete SHA-256 inventory, no extra/loader DLL files, and executed packaged `wmr-native.exe version` with expected C++20/AppID metadata. **GUI was deliberately not launched** (`-LaunchSmoke` pending). See [Portable QA](WUB_PORTABLE_QA.md). This is same-PC evidence, not clean-PC compatibility.
- [ ] **R1b: second-PC/fresh-user acceptance:** run portable preview.2 on a Windows user/PC without development tools; verify WinAppSDK + VC++ prerequisites, WUB UI, Settings, game-absent onboarding, discovery, safe folder picker and **Connexion au jeu** message. The portable GUI has not been tested for preview.2 yet.
- [ ] **R1c: portable-auditor negative regression (source added; Windows run pending):** `tests/Test-WubPortableFixture.ps1 -ArtifactPath <preview.2 ZIP>` extracts the already-verified ZIP into TEMP, checks rejection of README tampering, unlisted files, a SHA-listed third-party loader artifact, missing CLI, and ZIP traversal, then confirms hashes/CLI still PASS after test-only restoration. Never changes the original ZIP or Data Center.
- [ ] **R2: Real loading** — make MelonLoader's original Mods/Plugins lifecycle work reliably with WUB, using a reversible, fail-closed installer; test no-mod boot, one mod, one plugin and clean removal.
- [ ] **R2a: first callback proof** — **Windows OFFLINE milestone validated 2026-12-07:** native Core/Studio CTest PASS; synthetic SHA-256 install/restore fixture PASS; official SHA-256-pinned MelonLoader 0.7.3 API reference used to compile `Wub.IntegrationProbe.dll` for .NET 6 **with zero warnings, TreatWarningsAsErrors enabled** (SHA-256 `0bbecc77a8df9d9b4df12406cbca6dd37ad252e6e88d61dd03e3d5dcb35032c8`). **In-game callback NOT yet tested**: current foreign `winmm.dll` and absent verified loader remain a hard stop. See [integration probe](WUB_GAME_INTEGRATION_PROBE.md).
- [ ] **R3: WMR and safety** — one approved WMR mod, native-managed diagnostics, crash recovery and clear error messages.
- [ ] **R4: Public stable release** — release docs, signing and clean-machine verification; only then label a build as stable. Do not equate packaging with a working loader.

[Public release gates](WUB_PUBLIC_RELEASE.md) are the current release checklist. Standalone [portable second-PC QA](WUB_PORTABLE_QA.md) is the next distribution gate.

## Foundation: build, compatibility, release hygiene

- [ ] **B0** Native Core/Studio built, launched, packaged and locally smoke-tested on Windows (2026-12-07); **minimal Unity-free WMR Host compiled with zero warnings** on Windows. Full Host with generated Unity interop and real game execution remain untested.
- [x] **B0a minimal Host compilation PASS, 2026-12-07:** Wmr.SDK and Wmr.Host built successfully with `TreatWarningsAsErrors`, **0 errors and 0 warnings**. SHA-256 of tested Host DLL: `4228f2d998fc6aedccb7b9bd1f8a970708193c9965f41a80d9f73b49353c7b99`. The bridge/GUI conditional compilation is now validated; no in-game loader or callbacks have been tested. See [minimal Host build](WUB_MINIMAL_HOST_BUILD.md).
- [x] **B0b Studio bridge contract verified on Windows (2026-12-07):** 8/8 scenarios PASS against production `StudioBridge.cs` with inert fixtures, **retested on .NET 10 LTS with no NETSDK1138 warning**. `Wmr.SDK` and minimal `Wmr.Host` compile with zero warnings; latest verified Host DLL SHA-256 `b28605806258594023a7188503f6adca9cae7838635c3e928c78abb5c4739253`. Native Core CTest 1/1 PASS previously, including orphan-heartbeat rejection. **The real MelonLoader Host still targets net6.0** for API compatibility; in-game callbacks remain untested.
- [x] **B0c read-only bootstrap guard verified on Windows (2026-12-07):** `Test-WmrBootstrapFixture.ps1` PASS for clean synthetic loader, conflicting `winmm.dll`, conflicting `winhttp.dll`, missing interop and unchanged hashes of existing fake files/saves. Foreign proxy precedence remains fail-closed in the real diagnostic; no game was touched.
- [x] **B0d WMR Host installer rollback suite verified on Windows (2026-12-07):** `tests/Test-WmrHostFixture.ps1` PASS for preview-only mode, explicit consent, foreign `winmm.dll` blocking, preservation of an unowned temporary journal, three-file SHA-256 install, tamper-protected restore, restoration after loader removal and unchanged existing mods/plugins/saves. **All files were synthetic TEMP fixtures; no real mod executed.**
- [x] **B0e headless Host offline smoke PASS, Windows 2026-12-07:** minimal Host + SDK built, 8 production Bridge scenarios PASS, exact MelonLoader SHA-256 receipt generated (tested Host SHA-256 `058d58decf61540f1f7cb230b22351b893b455c08a7a0a83a8e689900fa2468c`). Expanded TEMP-only fixture now **fully passes**: preview reference match, refusal of mismatched loader SHA, refusal of modified SDK, hash-locked Host install/restore and preservation of pre-existing mods/plugins/saves. The PowerShell information-stream false negative is resolved. **Live MelonLoader callback and in-game Host remain unverified.** See [Headless Smoke](WUB_HEADLESS_SMOKE.md).
- [x] **B0f one-command read-only readiness PASS, Windows 2026-12-07:** `tests/Test-WubGameReadinessFixture.ps1` passed every synthetic case (apparently complete loader, `winmm.dll`, `winhttp.dll`, missing interop, unchanged files/saves). The real read-only report on `D:\SteamLibrary\steamapps\common\Data Center` returned `BLOCKED_FOREIGN_PROXY`, `foreign_proxy_names=["winmm.dll"]`, `bootstrap_category=ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW`, `probe_blocker=FOREIGN_PROXY_PRESENT_NO_CHAINLOAD`, `headless_build_blocker=VERIFIED_MELONLOADER_NOT_PRESENT`, and all modification/entitlement/callback flags false. **No game install or callback verified**. Do not remove/chainload the third-party DLL.
- [x] **B0g native Core/CLI and WinUI Studio build PASS (Windows 2026-12-07):** `Build-Native.ps1 -Mode Studio` successfully built the C++20 Core, CLI, regression tests and WinUI 3 `WMR-Studio.exe` using WinAppSDK 2.7.0; CTest `wmr-native-core` **1/1 PASS** (12 suites, including fail-closed integration gate). The real read-only native command `wmr-native.exe integration-gate --game-dir "D:\SteamLibrary\steamapps\common\Data Center"` returned `category=BLOCKED_FOREIGN_PROXY`, `foreign_proxy_conflict=true`, `next_gate=USE_SEPARATE_CLEAN_AUTHORIZED_STEAM_INSTALL`, `host_live=false`, `can_install_host_automatically=false`, and no game/save writes, matching the prior PowerShell diagnosis. `Start-Process` was invoked for Studio. Subsequent read-only `Diagnose-Studio.ps1 -NoLaunch` on Windows found **no currently running Studio process**, but `startup.log` recorded `StudioApp.window-created`, `StudioApp.shell-built`, `StudioApp.dashboard-rendered` and `StudioApp.window-activated` for the latest PID `19876`. Two earlier processes logged `wWinMain.exit.normal`; the latest provided log excerpt contains no exit record. **Startup initialization is evidenced; sustained window responsiveness and Connexion au jeu visual content remain unverified.** Real Host callbacks remain untested.
- [x] **B0g live WinUI startup check PASS, Windows 2026-12-08:** `native/Diagnose-Studio.ps1 -ObserveSeconds 10` confirmed PID `1556`, `RUNNING`, `Responding: True`, a nonzero main window handle (`30936632`) and title `WUB — WMR Studio — Data Center`. Startup milestones include dashboard render and activation. **The text on the Connexion au jeu page has not been visually confirmed**, and no game-side callbacks have been tested.
- [x] **B0h third-party loader footprint hard stop PASS, Windows 2026-12-08:** Python `test_live_loader_smoke.py` **18/18 PASS**; `Test-WmrBootstrapFixture.ps1`, `Test-WubProbeFixture.ps1`, `Test-WmrHostFixture.ps1` and `Test-WubGameReadinessFixture.ps1` all **PASS** including new `winmm.dllk`, `OnlineFix64.dll`, `OnlineFix.ini`, `dlllist.txt` rejection/preservation cases. `Build-Native.ps1 -Mode Studio` built native C++ Core, CLI, CTest and WinUI Studio; CTest **1/1 PASS**. On the *real* current game directory, both read-only PowerShell and native CLI reports returned `BLOCKED_THIRD_PARTY_LOADER`, listing exactly those four remnants; no `winmm.dll` under its normal name and no verified Host, while `game_files_modified=false` and `game_saves_read_or_written=false`. Remnants do **not** prove a loader is active; current installation remains an unsafe clean-test target. **No real MelonLoader callback validated.**
- [ ] **B1** Validate the existing MelonLoader compatibility bootstrap in a reversible authorized game install, with no mods, then one reviewed legacy **mod** and **plugin**, respecting the lifecycle.
- [ ] **B2** Demonstrate connected status and safe shutdown for Studio ⇄ WMR Host using a real game process; preserve disconnect/stale states.
- [ ] **B3** Keep **no Python requirement in the deliverable**. Migrate remaining `runtime/*.py` and `compat/melonloader/*.py` build and diagnostics functions to C#/.NET or C++ only after test parity; do not throw away the proven Unity-6 patch build before parity.
- [ ] **B4** Build a reversible, hash-bound installer with explicit consent and no third-party proxy DLL replacement/chainloading.

## Product 1: mods and security

- [ ] **M0** Show installed MelonLoader Mods **and** Plugins in WUB, detect managed metadata and dependencies without executing untrusted code.
- [ ] **M1** Validate existing WMR event-pack format and managed C# SDK inside the real game; maintain separate lifecycles, no double-load.
- [ ] **M2** Implement mod enable/disable, profiles and rollback with honest restart/hot-reload requirements.
- [ ] **M3** Integrate Steamworks subscription metadata rather than treating downloaded folders as verified subscriptions.
- [ ] **M4** Improve static .NET/PE method/import inspection with evidence/confidence and explicit `UNKNOWN` classification. The scanner can never guarantee a mod is harmless.

## Product 2: 3D map

- [x] **MAP0 C++ build:** the user compiled the new MapSnapshot.cpp and passed CTest 1/1 on Windows (2026-12-07). The manual map-summary invocation used a .jsonm typo and still needs re-running with .json. The renderer is deferred until the public mod runner is reliable.
- [ ] **MAP1** Implement offline map viewer in native WUB (prefer D3D11 and WinUI SwapChainPanel for compatibility); game closed, map visible, multiple floors navigable.
- [ ] **MAP2** Recover only necessary read-only game scene geometry capture functionality in the **C# game adapter**, not the removed Python planner. Store derived snapshots locally; no proprietary game assets bundled.
- [ ] **MAP3** Surface player's real-time position, heading and freshness via a versioned local bridge. Disconnected state must not look live.
- [ ] **MAP4** Add select/drag destination preview with collision/ground checks; no teleport action yet.

## Product 3: trainer

- [ ] **T0** Show offline-safe diagnostics and live read-only player/session information; no game modification.
- [ ] **T1** Verify a native game teleport method and supported play mode.
- [ ] **T2** Enable explicitly confirmed drag-to-teleport for authorized offline/singleplayer scenarios, using one-time bounded local commands on the Unity main thread.
- [ ] **T3** Add optional additional trainer actions individually, each with a tested game-side API, permissions, rollback and accurate multiplayer gating.

## Product 4: shop from desktop

- [ ] **SHOP0** Identify read-only in-game PC catalog, cost, unlock, inventory and player balance methods.
- [ ] **SHOP1** Display verified live products and prices from Data Center in WUB; offline mode displays `not connected`, not fake stock/balance.
- [ ] **SHOP2** Locate the game's authoritative purchase method; show confirmation, invoke game checks, report result and prevent duplicate commands.
- [ ] **SHOP3** Test stock, cash, state changes, errors, scene transitions, disconnects and safe restart without editing save files.

## Final quality gates

- One native WinUI app with a clear setup flow and fully working, honest connection status.
- CMake / CTest and .NET builds validated locally; no paid GitHub Actions required.
- Local logs, versioned bridge, cancellation, timeouts, hash-locked installs and rollback.
- Integrated GPU-friendly rendering with bounded memory and scene/asset integrity checks.
- No direct save modifications, license/authentication bypass, covert telemetry, multiplayer cheating, or undocumented game memory writes.
- Clear feature status labels in release builds. Never claim built when only documented.

**Immediate next work:** preview.1 and preview.2 already passed the standalone archive/CLI audit, and preview.2 ZIP has been built and verified. Do **not** republish preview.2 (the publisher refuses overwrites). Windows-test the new TEMP-only negative fixture against the existing ZIP, extract the existing preview.2 and run `-LaunchSmoke` to validate its WinUI window; then check first-run on a separate clean Windows account/PC. **This is portable distribution QA, not an in-game loader test.** B0h Python, PowerShell and native tests already passed on 2026-12-08; no repeated game preflights are needed.  The outstanding UI-only check is a visual glance at WUB Studio **Connexion au jeu** to confirm the new `BLOCKED_THIRD_PARTY_LOADER` guidance. With real-game loading blocked on the current folder, prioritize **R1 portable-preview onboarding and a clean-user/second-PC smoke test**, while an independently licensed, separate clean Steam installation is arranged for R2/R2a. Native Core/CLI/Studio compilation, CTest and the foreign-proxy classification are already verified on Windows; avoid repeating those successful tests unless source changes. Then proceed only with a **separate clean, licensed Steam installation** for the first actual callback-probe, minimal Host heartbeat and full-Host verification. Follow the [authorized real-game smoke gates](WUB_REAL_GAME_SMOKE.md) rather than modifying the existing third-party proxy. The current game root's Online-Fix-related and nonstandard proxy files remain unreviewed and must not be renamed, deleted, reused or chainloaded. Resolve the real Host's EOL .NET 6 compatibility/security gate before stable public release. Map, trainer and shop remain deferred.
