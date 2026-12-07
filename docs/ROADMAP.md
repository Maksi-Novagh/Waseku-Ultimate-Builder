# WMR - Native MelonLoader Manager roadmap

Scope effective 2026-12-07: Data Center MelonLoader **mods and plugins only**.
Remove the former Ultimate Builder, AtlasProbe, rack/energy/SAN automation,
trainer and game-economy features from release builds. The old features are
recoverable in Git history, not part of the future deliverable.

## Completed and grounded

- [x] Prove patched MelonLoader 0.7.3 can initialize with Unity 6000.6.10f1 / IL2CPP metadata108 in Data Center (Dec 4, 2026).
- [x] Compile and start WinUI 3 WMR Studio with native C++20 core (Dec 6, 2026).
- [x] Implement native mod file inventory, explicit approvals, private profiles and bridge scaffolding.
- [x] Remove Python datacenter planner, sample assets, AtlasProbe, gameplay trainer, Studio's unrelated pages and Atlas C++ inspection (Dec 7, 2026).
- [x] Preserve guarded original MelonLoader loader preflight with no third-party proxy bypass.
- [x] Keep WMR Host shutdown cleanup after trainer removal.

## Not yet completed (do not claim a finished mod loader)

- [ ] **Native-only product**: replace runtime Python launcher, mod staging, security prototypes and compatibility build/audit scripts with C++/C# equivalents. Keep the existing Python compatibility tooling *development-only* until functional parity and tests are proven.
- [ ] **Reduce runtime scope**: remove WMR-native C# mod format, JSON event packs, trainer leftovers and custom SDK **after** the legacy Melon plugin/mod loading path is validated, so working entry points and rollback are not removed blindly.
- [ ] **Clean Studio**: remove lingering nonessential profile/debug UX and retire any custom-format mod creation features; retain game status, installed Melon mods/plugins, approvals, logs, settings and recovery.
- [ ] **PE/.NET static inspection**: identify MelonMod/MelonPlugin metadata, imports and likely risky APIs without executing third-party DLLs.
- [ ] **No-game builds**: compile Wmr.Core/CLI (CTest), WMR-Studio (MSVC/WinUI), and Wmr.Host (.NET) using supported Windows tooling.
- [ ] **Actual game smoke**: complete one reversible, authorized Steam installation with no mods, then one reviewed Melon mod, then one reviewed Melon plugin; confirm log, ordering, restart, rollback.
- [ ] **Workshop**: verify subscriptions via Steamworks before offering one-click install/updates.
- [ ] **Release**: package the native Studio + required .NET runtime dependencies and document no-Python user installation.

## Guardrails

- Never overwrite, rename, delete, or automatically chain-load third-party
  `winhttp.dll`/`winmm.dll` proxies.
- Do not disable auth or license checks. Do not modify save files.
- Keep a reversible journal and hash verification before installing a DLL.
- Static metadata or string matching is not a malware-proof sandbox.
- Preserve the old working Unity 6000 metadata108 patch until replacement
  bootstrapping actually passes Windows and in-game validation.

The current Host is **not** validated in the real game after this refactor.
Tests and Windows builds must be rerun before installing anything.
