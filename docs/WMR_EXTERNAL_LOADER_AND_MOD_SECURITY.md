# WMR external-loader inventory and mod safety analyzer roadmap

Status: 2026-12-07. The `external-loader` path is **inventory only**.
No new loader adapter has been built or game-tested. Existing
`live_loader_smoke.py` / `Test-WmrBootstrap.ps1` fail-closed checks remain.

## Why this exists

Some installations contain third-party DLL proxies such as `winmm.dll` with
a `dlllist.txt` listing additional binaries. The presence of a list does not
demonstrate when or how DLL entrypoints run. In particular, the repository's
pinned MelonLoader NativeAOT `version.dll` is a bootstrap, not a generic
managed mod. **Do not add it to dlllist.txt on speculation.** The diagnostics
must never alter a third-party loader, its authentication checks, or game files.

## Read-only inventory

From the repository root in PowerShell, with Data Center closed:

```powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
py -3 .\runtime\external_loader.py inspect --game-dir $game --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
py -3 -m unittest tests.test_external_loader -v
```

The inventory records proxy DLL names, sizes and SHA-256, list entries,
existing loader rollback state, and whether a locally compiled candidate
exists. It does **not** execute, load, install, verify signatures, interpret
third-party configuration semantics, or establish that a DLL is safe.
Reports can contain filenames and hashes; review before sharing.

`integration_status=NOT_IMPLEMENTED`, `can_install=false` and
`can_chainload=false` are intentional. The tool does not relax the existing
preflight. A future adapter requires *independent* testing on an authorized
Steam installation, explicit entrypoint/load-order compatibility, an
isolated rollback journal, detection of duplicate bootstrap instances,
dependency review, and fail-closed integration tests.

## Future mod behavior and risk analyzer (planned, not implemented)

Goal: give players an understandable, evidence-linked report of what a mod
**may be able to do** and what behavior was **actually observed**.

1. **Static inventory (offline, no execution):** inspect PE/.NET metadata,
   managed references, P/Invoke and native imports, IL call sites, Unity /
   MelonLoader hooks, Harmony patches, embedded payloads, requested
   capabilities, file/network/process/registry APIs, opaque code, packers,
   dynamically loaded libraries, and hashes. Use existing
   `Wmr.LegacyInspector` as a starting point, without loading assemblies.
2. **Evidence and uncertainty:** every finding includes assembly/method/
   API, severity, confidence, rationale, and whether behavior is directly
   observed in code or merely possible. Missing findings are *not* safety.
3. **Runtime behavior (isolated test environment):** correlate filesystem,
   registry, network, process starts and Unity hooks through OS-level tracing
   in a disposable VM with no secrets; distinguish game behavior from mod
   behavior and ask consent before running untrusted code.
4. **Permissions and approvals:** show an understandable summary to the
   player, hash-pin approved binaries, re-review every update, warn on
   modified dependencies, and default to deny unknown executable mods.
5. **Architecture:** a real sandbox needs separate processes and OS access
   restrictions. In-process full-trust .NET/IL2CPP mods cannot be confined
   by a WMR manifest or simple API allowlist. Prefer data-only declarative
   mods for genuinely restricted capabilities.

The analyzer cannot guarantee **exactly everything a mod will do**:
reflection, dynamic code generation, encrypted payloads, native calls,
remote responses, nondeterminism, and environment-dependent behavior
defeat complete static interpretation. Never label an executable mod
`100% safe` or promise hacking is impossible. The proposed output separates
`detected`, `potential`, `not_observed`, and `unknown`.

## Safety boundary

This project does not bypass third-party license checks or authentication.
Keep the Designer Room policy, existing game saves, native binaries and
current loader rollback untouched.
