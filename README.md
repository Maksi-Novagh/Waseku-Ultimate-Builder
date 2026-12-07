# WMR - Waseku Mod Runtime

Unofficial community tooling for loading and managing **MelonLoader mods and plugins** for Data Center.

**Scope reset: 7 December 2026.** The original Waseku Ultimate Builder / datacenter planning product has been retired from this repository's active scope. Its Python atlas, rack, SAN and save-planning modules and sample fixtures have been removed from main. Earlier work remains recoverable through Git history.

## Product target

- **Native Windows Studio**: C++20 / WinUI 3 user interface and C++ core (CMake, MSVC, CTest).
- **Game runtime**: C#/.NET WMR Host layered over the already-tested, pinned MelonLoader 0.7.3 compatibility bootstrap.
- **Legacy support**: preserve normal MelonLoader `Plugins`-before-`Mods` lifecycle and detect existing installed mods.
- **Mod management**: explicit approval, SHA-256 integrity, staging/rollback, developer diagnostics and eventually Workshop integration.
- **Safety**: static inspections are warnings, not a sandbox or proof of harmless behavior. Untrusted .NET mods execute with user-level privileges.
- **No Python in the delivered Windows product**: migration of the remaining Python development/compatibility tooling to C#/C++ and PowerShell is pending.

## Verified / not verified

- Patched MelonLoader successfully loaded a support module in a real Data Center Steam smoke test on Dec 4, 2026.
- WMR Studio C++/WinUI 3 compiled, launched and displayed an active window on Dec 6, 2026.
- Native C++ CLI and CTest were exercised on Windows in earlier sessions.
- **WMR Host in-game integration is not yet demonstrated**; a complete zero-mod boot, one legacy mod, one plugin, and rollback remain required.
- Existing third-party DLL proxies are **not** authorized for automatic chain-loading. Do not edit their DLL lists or bypass the safe loader preflight.
- Historical Python scripts under `compat/melonloader` and `runtime` remain **development-only** pending feature-equivalent replacement. Their presence does not mean the final product is Python-based.

## Current code

| Folder | Purpose |
| --- | --- |
| `native/` | C++20 WMR Core, CLI, WinUI Studio, CMake project and CTest |
| `runtime/Wmr.Host/` | Experimental managed MelonLoader Host |
| `runtime/Wmr.SDK/` | C# SDK supporting the existing WMR Host |
| `runtime/Wmr.LegacyInspector/` | Metadata-only .NET legacy mod inspector |
| `compat/melonloader/` | Pinned, reproducible Unity 6000.6 / IL2CPP metadata 108 compatibility experiments |
| `docs/` | Historical evidence plus migration notes |

Legacy builder, geometry and trainer functionality is **not part of the target product** and must not be reintroduced into the release pipeline.

## Build the native Windows code (PowerShell)

```powershell
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Core
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
```

These builds do **not** install a mod loader into Data Center.

## Remaining migration milestones

1. Trim Studio navigation and C++ core of obsolete Atlas/Builder/Trainer screens, without removing shared mod-management code.
2. Replace the Python-only launcher, legacy staging and diagnostics with C++/C# implementations and tests, maintaining reversible rollback.
3. Replace pinned MelonLoader build and audit Python tools with supported native/.NET build-time checks; do not throw away the proven Unity-6 compatibility patches until their replacement passes.
4. Validate the WMR Host in an authorized Steam installation with no mods, then one controlled MelonLoader mod and plugin.
5. Add evidence-based PE/.NET mod security inspections and hash-bound approvals; do not promise perfect malware detection.

No game saves, third-party binaries, proprietary assets or license-check changes are distributed. This project is not affiliated with Waseku, Valve or MelonLoader.
