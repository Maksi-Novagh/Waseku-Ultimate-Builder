# WUB — Waseku Ultimate Builder

**The unofficial Windows companion app for Data Center.** WUB combines MelonLoader compatibility, its own WMR mod ecosystem, a trainer, an offline-capable 3D datacenter map, live player tracking, and a desktop front end for the game's equipment shop.

**Status (2026-12-07): experimental alpha / research, not a feature-complete game companion.** This project is not affiliated with Waseku, Valve, or MelonLoader. All game-facing write actions remain disabled until a safe and verified game API exists.

## Product vision

| WUB feature | Intended experience | Current status |
| --- | --- | --- |
| MelonLoader compatibility | Use existing MelonLoader mods **and** plugins without recreating their loading lifecycle | Patched MelonLoader startup previously verified; WUB Host end-to-end integration pending |
| WMR native mods | Easier declarative event packs and opt-in C# mods with manifest, lifecycle and supported hot reload | SDK, host and event/runtime prototypes exist; live validation pending |
| Mod security & management | Approvals, SHA-256, dependency checks, per-mod diagnostics and Workshop updates | Native inventory/approval core exists; complete risk analyzer and Steamworks pending |
| Trainer | Local diagnostics and eventually consent-gated, game-validated actions | Old trainer removed during scope cleanup; requires new implementation |
| Offline 3D map | Explore datacenter layout without the running game | Historical read-only geometry discovered; 3D renderer and snapshot format not yet implemented |
| Live player marker | Show where the player is on the map in a connected session | Proposed; no verified live position API |
| Drag-to-teleport | Drag player to a valid floor location, confirm, teleport in authorized offline play | Proposed; no verified action API, disabled |
| Buy game products from WUB | Browse the in-game PC catalog and make ordinary in-game purchases from the desktop app | Proposed; no catalog or purchase API verified, disabled |

**Offline means the 3D geometry is viewable with Data Center closed**. Live player location, teleport and purchases require Data Center running, an authenticated local bridge and proven game methods. No save edits or bypass of the game's in-game currency/stock checks.

## Technology direction

- **Desktop app:** C++20 with WinUI 3 and Windows App SDK, CMake/MSVC/CTest.
- **Map renderer:** proposed Direct3D 11 + WinUI 3 `SwapChainPanel`, starting from synthetic low-poly geometry. Real game-derived snapshots will stay local and versioned.
- **Game runtime:** .NET/C# WMR Host layered onto pinned, locally patched MelonLoader for Data Center's Unity 6000.6 / IL2CPP metadata108 environment.
- **Mod compatibility:** MelonLoader remains responsible for legacy plugin/mod load phases; WMR handles WMR-native mods separately without loading the same assembly twice.
- **Bridge:** versioned, local-only, bounded read-only telemetry by default; sensitive game actions require per-request consent and game-side revalidation.
- **Delivery:** **no Python runtime requirement** in the final Windows product. Existing Python scripts are build/test migration debt, not a chosen runtime architecture.

WUB aims to make modding **simpler and more reliable**, not to claim that WMR mods automatically run faster or are inherently safe. Untrusted .NET mods execute with full user privileges; a metadata risk report is not an OS sandbox.

## What has been verified

- On **4 December 2026**, Data Center ran a patched MelonLoader support module, and a historic read-only AtlasProbe 0.3.2 scan found **1,049 rack mounts** across the game scene.
- On **6 December 2026**, WMR Studio compiled and started as a WinUI 3 desktop application; native CLI/core tests were exercised on Windows.
- On **7 December 2026**, obsolete Python datacenter planner modules, AtlasProbe code, trainer code and unrelated UI pages were removed from `main` to simplify dependencies. **The requested trainer/map features remain in WUB's product vision and must be rebuilt cleanly.** Historical versions remain in Git.
- The **WMR Host in-game integration after cleanup has not been validated**. The map renderer, live player tracking, teleport and shop are not implemented.
- An existing third-party proxy DLL currently blocks automatic loader preparation; never overwrite it or assume it can safely chainload the MelonLoader bootstrap.

## Repository layout

| Directory | Role |
| --- | --- |
| `native/` | Current C++20 native core, CLI, WinUI desktop app and CTest |
| `runtime/Wmr.Host/` | Experimental .NET MelonLoader Host, events, hot reload and local Studio bridge |
| `runtime/Wmr.SDK/` | WMR author API (still required for the native mod vision) |
| `runtime/Wmr.LegacyInspector/` | Read-only managed assembly metadata inspector |
| `compat/melonloader/` | Pinned Unity 6/IL2CPP compatibility build tooling; Python migration pending |
| `docs/WUB_PRODUCT_SPEC.md` | Product contract, map/teleport/shop safety constraints and milestones |
| `docs/ROADMAP.md` | Implementation progress and gates |

## Native Windows builds (do not install into the game)

```powershell
git pull origin main
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Core
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
```

These are build-only commands. They do not prove an in-game WMR runtime session.

## Offline map foundation — MAP0 (new source, Windows build pending)

WUB now includes a strict, read-only JSON geometry snapshot validator in native C++ and a 5-box synthetic two-floor example. This is **not yet a 3D viewer**, and it does not read player coordinates or game files. See [offline map snapshot v1](docs/WUB_OFFLINE_MAP_V1.md). Run the latest Core build/CTest and `wmr-native.exe map-summary` before describing MAP0 as Windows-validated.

## Next milestone

Build and confirm the no-mod MelonLoader/WMR Host connection to WUB Studio on an authorized installation **without interfering with third-party proxy DLLs**. Then validate one legacy mod, one plugin and one WMR-native sample. In parallel, prototype the offline map with synthetic data before capturing real local scene geometry.

See **[WUB Product Specification](docs/WUB_PRODUCT_SPEC.md)** and **[Roadmap](docs/ROADMAP.md)**.

No proprietary binaries, private saves, purchased assets or unlicensed editor materials are distributed in this repository.
