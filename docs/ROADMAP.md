# WUB — implementation roadmap (Data Center companion)

**Direction confirmed 2026-12-07:** WUB is **not** a MelonLoader-only utility. WUB is the complete native Windows companion app. It embeds **WMR** as a complementary mod ecosystem, alongside support for ordinary MelonLoader Mods and Plugins. Trainer, offline 3D map, live player marker, drag-to-teleport and in-game desktop shopping belong to the long-term product.

The detailed engineering and safety contract is in [WUB_PRODUCT_SPEC.md](WUB_PRODUCT_SPEC.md). This document records **completed evidence**, **missing functionality**, and an ordered plan. It does not claim planned features are already functional.

## Verified baseline

- [x] Patched MelonLoader 0.7.3 support module started with Data Center / Unity 6000.6.10f1 / IL2CPP metadata108 in a real test, 2026-12-04.
- [x] Historical read-only AtlasProbe 0.3.2 observed 1,049 rack mounts and the two-floor layout, 2026-12-04. The original source was removed from main during a 2026-12-07 cleanup; Git history retains it.
- [x] C++20 native WMR Core/CLI and WinUI 3 Studio compiled and a visible responsive Studio window was confirmed on Windows, 2026-12-06.
- [x] **2026-12-07 follow-up Windows validation:** Core build PASS, WinUI 3 build PASS, CTest 1/1 PASS, Studio process responding with window title `WUB — WMR Studio — Data Center` (PID 31272 at inspection). No Data Center files modified. This validates the *pre-MAP0* native build, **not** the untested managed Host or new map source.
- [x] Repository includes early WMR-managed mod SDK, event packs, legacy inspector, read-only inventory, developer bridge and approval workflow prototypes.
- [x] Obsolete Python-only datacenter builder, rack/SAN/save planner and associated fixtures were removed, 2026-12-07.
- [x] Old Trainer/Atlas UI/Host code removed during scope simplification, 2026-12-07; **their future role is restored by WUB product specification, but the code is not yet rebuilt or tested**.
- [x] `README.md` and this roadmap corrected to distinguish WUB desktop product from its WMR runtime.

## Foundation: build, compatibility, release hygiene

- [ ] **B0** **Native Core/Studio built and launched on Windows after cleanup (2026-12-07).** Still validate WMR managed Host and rerun native build/CTest after each new commit. These new MAP0 changes have **not** been built on the user's Windows machine yet.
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

- [ ] **MAP0** Snapshot schema, provenance requirements and synthetic fixture implemented in C++20 (`MapSnapshot.cpp`, `map-summary` CLI, CTest cases, 2026-12-07). **Pending Windows build/CTest validation**. Camera controls will be implemented in MAP1, with the actual renderer.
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

**Immediate next work:** validate the current cleaned Core/Studio/Host builds, then the legacy MelonLoader mod/plugin launch path. In parallel start `MAP0` with a synthetic offline map snapshot so the 3D feature can be developed safely without the game.
