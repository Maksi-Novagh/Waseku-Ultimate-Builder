# WUB — Data Center Companion: product specification

**Decision: 2026-12-07.** WUB (Waseku Ultimate Builder) is the user-facing Windows companion application for the game **Data Center**. The earlier "MelonLoader manager only" scope was too restrictive. **WMR is an embedded runtime subsystem, not the complete product.**

This is a product contract and implementation plan, **not an announcement that these features already work**. No third-party game assets, saves, license bypass or unsupported Steam integration should be committed to this repository.

## Delivery priority override (2026-12-07)

Before map rendering, trainer actions or shop integration, ship a **reliable,
usable and properly tested Windows mod runner**: onboarding, portable
preview/install prerequisites, MelonLoader Mods/Plugins support, WMR
compatibility, explicit approvals, safe recovery, clean-device testing and
stable signed release. A compiled GUI is only the first milestone. See
[WUB public release plan](WUB_PUBLIC_RELEASE.md).

## 1. User experience

Players install **one Windows app, WUB**, configure their authorized Data Center game directory, and use a unified UI to:

1. Discover, inspect, enable, disable, update, and troubleshoot existing MelonLoader **mods** and **plugins**, respecting MelonLoader's separate load phases.
2. Install and run **WMR-native mods** designed for WUB: first simple declarative event packs, then an explicitly approved managed C# SDK with versioned manifest, dependency/conflict checks and hot reload where technically supported.
3. Use an optional **trainer**, starting with read-only diagnostics and later carefully validated game actions.
4. Open an **offline-capable 3D map** of the datacenter in WUB, even when the game is not running.
5. See their **current player position** on that map when the game is running and the host is connected.
6. **Drag a player marker to a supported destination to request teleportation** in an authorized offline/singleplayer test session, with an explicit confirm/preview step. Do not equate map rendering with proven teleport support.
7. Browse the in-game product catalog and **buy in-game equipment through the desktop app**, using the real game's validated purchase logic, currency, availability and checks. No fictitious balance, save edit, direct inventory insertion, Steam purchases or external payments.

No feature should pretend to work when the runtime is offline: the 3D *map* can be opened offline, but player tracking, teleport and purchases require a real live game connection.

## 2. Product boundaries and layers

```text
WUB Studio / Windows App (C++20 + WinUI 3)
  - Home, My Mods, Workshop, Trainer, 3D Map, Shop, Developer, Settings
  - Native C++ core / security reports / profiles / rollback
  - Direct3D map renderer (native WinUI integration; test D3D11 first)
             |
     localhost-only, versioned bridge, validated commands
             |
WMR Host / Game adapter (.NET C# inside pinned MelonLoader bootstrap)
  - Live player state, scene/layout export, game-defined actions
  - WMR mod loader and SDK, JSON event packs
  - Legacy MelonLoader mods and plugins remain under MelonLoader's own loader
             |
Data Center (Unity IL2CPP, game-dependent integration)
```

**One process boundary is not a security sandbox.** A full-trust in-process C# mod can access OS resources. Permissions declared in a manifest only inform the user until real OS-level isolation exists.

## 3. Legacy MelonLoader compatibility

- Preserve original **Plugins before Mods** lifecycle, MelonLoader callbacks, Harmony hooks and expected dependencies; avoid duplicate loading.
- Catalog DLLs without executing them, validate compatibility and detect missing dependencies.
- Consent and SHA-256-bound approvals for WUB-managed installs; preserve existing manually installed mods.
- A per-mod restart requirement is normal for legacy Melon DLLs; never promise hot reload for a DLL that lacks an unload path.
- Game-specific Unity 6000.6 / IL2CPP metadata108 patched bootstrap remains a dependency until independently replaced and tested.
- Third-party proxies must not be overwritten, chained or used to bypass license/authentication checks.

## 4. WMR-native mod format (kept, not removed)

A higher-level format can improve the creator experience but cannot guarantee faster code or universal compatibility.

- **WMR Events**: declarative JSON, no DLL or local compiler needed, bounded events and safe subset of actions.
- **WMR Managed**: C# SDK with explicit capabilities, strong validation, managed lifecycle and opt-in hot reload for supported mods.
- **Future**: stable game-specific API for map markers, equipment previews, read-only catalogs and trusted events.
- Keep feature flags, ABI/API versioning and dependency resolution separate from untrusted mod execution.
- Explain the trust model in UI; scan PE/.NET metadata without running mods and mark unknown behavior as unknown.

## 5. Offline 3D map

Separate a **game-independent snapshot** from **live telemetry**:

```text
MapSnapshotV1 (persistent; can be opened without game)
  game_build_fingerprint, scene_id, coordinate_frame, floors
  bounded collision/structure geometry, named zones, optional annotations
  source/provenance, capture_time, schema_version

LivePlayerStateV1 (ephemeral; game required)
  session_id, scene_id, player_position_xyz, facing_yaw
  observed_utc_ms, state: connected|stale|disconnected
```

- Capture a local coarse geometric atlas through supported, read-only Unity/IL2CPP observations when the game is running, then cache it for offline use. Do not copy game textures, models, private saves, purchased content or proprietary map bundles into the public repo.
- Use scene/build fingerprints and invalidation on game updates; never invent unidentified rack pad UIDs from coordinates.
- Include level/floor filtering, camera orbit/pan/zoom, search and user annotations. Prefer a simple low-poly debug mesh first.
- Native renderer proposal: Direct3D 11 + WinUI 3 `SwapChainPanel` for broad Windows hardware compatibility; measure Vega 7 and integrated GPUs before selecting an alternative.
- **Offline map != live position**: show the last-known marker only when explicitly opted in and clearly labeled as historical, not as live telemetry.

## 6. Trainer: teleport workflow

**Read-only first.** A drag on the map prepares a request but does nothing to the game until all checks pass.

1. Player drags their marker to a target; UI presents coordinates, selected floor, estimated destination and `Confirm` / `Cancel`.
2. Game adapter verifies an active connection and fresh player state, requested game scene, allowed play mode (offline/singleplayer or explicitly authorized local host), valid native destination, collision/navmesh/ground fit, and absence of an unsupported modal/interacting state.
3. A short-lived, scoped, one-time command is sent over the versioned bridge. Host checks session ID, nonce, action type and bounds again on the Unity main thread.
4. Host invokes a **verified native game method**, never blind pointer writes, save modifications or direct multiplayer authority bypass. Confirm observed movement; report `UNSUPPORTED_GAME_API` if not proven.
5. Log action result locally. No auto-teleport when disconnected, loading a new scene, or in unauthorized multiplayer.

At the current milestone **no verified teleport API or runtime mode detector exists**. Teleport is disabled pending game research and in-game pilot.

## 7. Desktop equipment shop

- Live host enumerates the real game's catalog/PC shop state, player funds, stock and authoritative purchase methods where available.
- UI reads the catalog without modifying the game and shows product name, price, requirements, location/delivery and balance.
- A purchase is a confirmed, single-use, session-scoped command to the verified game-side purchase API on the Unity thread; the game performs its normal affordability, unlock, stock and transaction checks.
- No offline purchase; no silently queued orders; no bypass of in-game costs; no real-world transactions. Disabled if native game behavior is unknown.

## 8. Suggested UI navigation

Home | Mods & Plugins | Workshop | WMR Mods | Trainer | 3D Map | Shop | Developer & Safety | Settings

Ship only the pages that have working data and honest disabled states. Avoid placeholder buttons that falsely claim to act on the game.

## 9. Implementation milestones and evidence

**Already observed/verified:** patched MelonLoader support module loads in Data Center (2026-12-04); WinUI 3 native Studio starts on Windows (2026-12-06); native inventory and bridge scaffolding exist. An offline geometry scan by historical AtlasProbe found 1,049 rack mounts (2026-12-04). Old AtlasProbe and planner sources were removed from main during cleanup on 2026-12-07, but can be recovered from Git history.

**Not yet demonstrated:** complete WMR Host installation after the cleanup, native WMR mod hot reload in Data Center, live Studio-to-game telemetry, offline D3D map viewer, player position, teleport and catalog/purchases.

### M0 — Stable baseline

- Build native C++ core/Studio, managed Host; run CTest and relevant tests.
- Validate a reversible zero-mod bootstrap and one approved legacy Melon **mod**, then a **plugin**, without bypassing foreign proxies.

### M1 — WMR mod ecosystem

- Build/validate declarative and managed mods; restore safe authoring and a per-mod approval workflow.
- Retire Python from shipped product; migrate old build-time Python tools only after proven C++/C# parity.

### M2 — Offline map MVP

- Export synthetic test geometry into a versioned snapshot and load it in a native D3D map viewer; verify it opens with Data Center closed.
- Add an optional local capture pipeline and game-build invalidation.
- Validate floors, camera, scale and resource/performance limits on integrated GPUs.

### M3 — Read-only live connection

- Show live position and heading, with explicit stale/disconnected states; prove observation does not alter game state.

### M4 — Trainer + shop write actions

- Investigate and verify official game methods. Add separate consent-gated teleport and purchase operations, protected against unsupported modes, stale sessions and duplicate requests.
- Verify rollback/recovery and end-to-end effects on a disposable, backed-up test state.

### M5 — Steam Workshop and security

- Integrate real Steamworks subscription verification; improve PE/.NET analyzer and local mod risk reports, maintain consent and rollback.

## Non-goals and release safety

- No licensed content redistribution, custom game save manipulation, automatic rack placement, economy bypass or multiplayer cheating tools.
- No online authentication or license-check bypass, and no integration with third-party proxy DLLs for that purpose.
- No background telemetry or remote control without explicit user action.
- No claim that a static analyzer knows `exactly` what every mod will do.
- This remains an **unofficial** community tool, not endorsed by Waseku, Valve or MelonLoader.
