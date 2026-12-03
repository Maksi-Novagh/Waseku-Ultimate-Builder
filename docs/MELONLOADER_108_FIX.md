# MelonLoader 0.7.3 / Unity 6000.6.10f1 / metadata v108 compatibility research

**2026-12-03: experimental SOURCE BUILD ONLY; NOT YET GAME-VERIFIED.**

## Exact Data Center problem

User's real log: `MelonLoader v0.7.3 Open-Beta`, Unity `6000.6.10f1`, metadata 108, GameAssembly x64. Bootstrap and `DS-InteropFix_v1.0.0` plugin load, but the bundled Cpp2IL `2022.1.0-pre-release.21` errors before generator work:

```text
System.FormatException: Unsupported metadata version found! We support 23-106, got 108
```

Separately, older MelonLoader/Il2CppInterop generated invalid `UnityEngine.CoreModule.dll` with duplicate compiler-generated `<>O` types. `DS-InteropFix` repairs this *after generation*, not the v108 Cpp2IL error. Its public source repository contains the README and licence but does not publish the DLL source code.

## Upstream fixes that are NOW available

| Component / concern | Upstream fix | Status as checked on 2026-12-03 |
| --- | --- | --- |
| Cpp2IL metadata 107/108 | [Cpp2IL commit 01c1748](https://github.com/SamboyCoding/Cpp2IL/commit/01c1748) | Merged July 19, 2026; pinned CLI source at `b5ad444b82267cb1e4b88b8b373c008105bdea52` targets net10.0 |
| Corrupt duplicate `<>O` types | [Il2CppInterop PR #266](https://github.com/BepInEx/Il2CppInterop/pull/266) | **Merged July 8, 2026** into `Pass79UnstripTypes` |
| AsmResolver 6.0.1 API | [Il2CppInterop PR #297](https://github.com/BepInEx/Il2CppInterop/pull/297) | **Merged Dec 2, 2026**; tested generating interop assemblies for Unity 6000.6.0f1 |
| Full IL2CPP native runtime on Unity 6000.6 | [Il2CppInterop PR #298](https://github.com/BepInEx/Il2CppInterop/pull/298) and [PR #292](https://github.com/BepInEx/Il2CppInterop/pull/292) | **Unmerged / unverified for this exact game** as of research; native struct layouts and Class::Init may still fail |
| Official MelonLoader release | [MelonLoader releases](https://github.com/LavaGang/MelonLoader/releases) | Latest published 0.7.3; its source pins AsmResolver beta.5 and Il2CppInterop 1.5.1-ci.845 |

### Why DS-InteropFix becomes unnecessary *in the proposed toolchain*

The source patch intentionally builds Il2CppInterop **from a pinned revision containing upstream PR #266**, which changes generation itself so orphan nested/compiler types are not emitted. A separate `AssemblyIntegrityChecker.cs` validates generated managed DLL metadata **before MelonLoader activates them**; it rejects duplicates and orphaned nested TypeDef rows without changing the DLL. We do not vendor DS-InteropFix or install a substitute DLL plugin.

**Caveat:** the checker is defensive; the absence of the type problem is still to be confirmed on the real game's v108 output. A clean generator run, working support module, successful mod load and stable game are four separate milestones.

## Pinned upstream sources (downloaded by the script only)

| Project | Commit / tag |
| --- | --- |
| LavaGang/MelonLoader v0.7.3 (peeled commit) | `982ed9981ac5b0619648a2e79bcc02fd8861db33` |
| BepInEx/Il2CppInterop master (2026-12-02) | `d4535df0840963916a6bd2df2d935453e035b9eb` |
| SamboyCoding/Cpp2IL development (2026-09-12) | `b5ad444b82267cb1e4b88b8b373c008105bdea52` |

The script changes a **local clone** of MelonLoader v0.7.3 to use AsmResolver 6.0.1 and the locally built `Il2CppInterop` version `1.6.0-waseku.1`. It replaces the now-obsolete `INetModuleResolver` generated-assembly reader with AsmResolver 6's `AssemblyDefinition.FromFile(... createRuntimeContext: false)`, preserves all official game files, and forces a complete interop regeneration on a changed generator version. It pins Cpp2IL locally instead of allowing an automatic downgrade to pre-release.21.

### Annotated-tag source pin clarification (2026-12-03)

The `v0.7.3` Git tag is annotated. Its **tag-object SHA** is `5a3c483896bceffc474b053f760b1ae6bb2102fb`, which points to the **actual source commit** `982ed9981ac5b0619648a2e79bcc02fd8861db33`. An earlier script incorrectly pinned the tag-object SHA and failed after the correct source was downloaded: local `git rev-parse HEAD` returned `982ed998...`. The pinned commit is now the peeled SHA, and rerunning `Prepare` resumes an existing correct checkout **without deleting or cloning MelonLoader again**.

## Preparation — absolutely no game changes

Requirements: Windows 11 x64, PowerShell 7, Git, Python 3, internet access to upstream GitHub and NuGet. For compilation, **.NET SDK 10** is needed because the pinned Cpp2IL project targets net10.0. A .NET 9 runtime alone does not meet that requirement. Visual Studio 2026 may provide the needed build tools, but confirm with `dotnet --list-sdks`.

From `Waseku-Ultimate-Builder` checkout:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Compat.ps1 -Mode Prepare
```

`Prepare` checks out three pinned repositories under `%LOCALAPPDATA%\WasekuMelonLoaderCompat`, patches **local source only**, verifies that no upstream fragment drifted and outputs a source patch marker. It does NOT touch Steam, `Data Center.exe`, `GameAssembly.dll`, `MelonLoader` installed inside the game, `Mods/Plugins` or any `.save`/`.meta` file. No runner or paid GitHub Actions required.

Inspect the local modifications:

```powershell
$w = Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat'
git -C "$w\MelonLoader" diff
```

### Modern Cpp2IL runtime gate correction

MelonLoader 0.7.3 compares Cpp2IL versions via `SemVersion`, with a cutoff at `2022.1.0-pre-release.18`. Our pinned modern Cpp2IL uses the suffix `development.1743`, which sorts **below** `pre-release.18`; without a correction, MelonLoader would incorrectly select the legacy `.NET Framework` executable. An **idempotent second-stage patch** now updates only the locally cloned MelonLoader source to recognize `2022.1.0-development.0` as its minimum modern Cpp2IL version. This runs for previously prepared workspaces when `Prepare` is repeated; no source re-clone or game installation change is needed.

### Isolated .NET SDK selection and NuGet pack correction

Windows validation on 2026-12-03: 98/98 tests passed, re-running Prepare succeeded, and the user's SDK list includes .NET `8.0.428`, `10.0.404` and `11.0.100`. The first Build attempt failed **before any C# compilation** with `MSB1001 Unknown switch: -f` from `dotnet pack`; `-f` is a `dotnet build` option, not a `dotnet pack` option.

The build script now uses `-p:TargetFramework=...` when packing Il2CppInterop.Common, Generator, Runtime and HarmonySupport. The multi-targeted Generator is built for `netstandard2.1` using the singular `TargetFramework` property. A later Windows test found that passing global plural `TargetFrameworks` broke `Common`'s target restore; that override has been removed.

To avoid .NET SDK 11 being selected by default, Build creates or validates SDK-10 `global.json` files inside the private workspace and its Il2CppInterop/Cpp2IL local checkouts. `version=10.0.100` and `rollForward=latestFeature` select the user's installed SDK 10.0.404; upstream Cpp2IL's `test.runner` entry is preserved. These changes do not affect system-wide SDKs or the original Data Center installation. Running Prepare does not change SDK pins; Build selects them on demand.

These are build-script corrections only; MelonLoader's full compile and runtime behavior are not yet established.

### NuGet `NU5026` — correctif de compilation avant empaquetage (2026-12-03)

Le 3 décembre, le test Windows a confirmé **101 tests sur 101**, la bonne sélection du SDK `10.0.404` et l'arrivée à l'empaquetage de `Il2CppInterop.Common`. `dotnet pack` échouait avec `NU5026` car `Il2CppInterop.Common.dll` n'existait pas encore dans `bin/Il2CppInterop.Common/netstandard2.0/`.

Cause vérifiée dans le dépôt Il2CppInterop : `Directory.Build.props` définit `GeneratePackageOnBuild=true`. Microsoft précise que cela peut désactiver la compilation implicite de `dotnet pack` afin d'éviter une boucle de tâches. Voir [documentation `dotnet pack`](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-pack) et [NU5026](https://learn.microsoft.com/en-us/nuget/reference/errors-and-warnings/nu5026).

**Nouvelle séquence, pour chaque bibliothèque :** `dotnet build` en Release avec `GeneratePackageOnBuild=false`, puis `dotnet pack --no-build` avec **les mêmes propriétés de version et framework**, et vérification de la présence du `.nupkg`. Generator est construit pour `netstandard2.1` grâce à `TargetFramework` (singulier) ; les références conservent leurs propres cibles. La préparation des sources n'est pas à refaire ; aucun fichier Data Center n'est écrit.

Il est encore possible que le compilateur révèle des incompatibilités d'API ou des dépendances manquantes : le correctif n'est pas une validation du fonctionnement en jeu.
### NETSDK1005 — ne pas transmettre TargetFrameworks aux dépendances

Le 3 décembre, le test Windows a confirmé **103 tests sur 103**, la compilation et l'empaquetage réussis d'`Il2CppInterop.Common` (3 avertissements C# sans erreur), puis `NETSDK1005` au démarrage de `Il2CppInterop.Generator`. La restauration de la référence `Common` ne comportait plus sa cible propre `netstandard2.0`.

Notre script transmettait `-p:TargetFrameworks=netstandard2.1` (pluriel), une propriété globale qui peut contaminer les références MSBuild : la bibliothèque `Common` cible `netstandard2.0`. Le correctif conserve **uniquement `-p:TargetFramework=netstandard2.1`** (singulier) pour le projet Generator, laissant MSBuild négocier son `ProjectReference` et régénérer automatiquement les fichiers `project.assets.json` correspondants. La documentation Microsoft indique qu'une propriété `TargetFramework` singulière sélectionne un framework sans nécessiter `TargetFrameworks` : https://learn.microsoft.com/en-us/dotnet/core/project-sdk/msbuild-props et https://learn.microsoft.com/en-us/dotnet/core/tools/sdk-errors/netsdk1005.

Pas de nouvelle installation ni suppression du répertoire des sources. `Build` reste une compilation isolée sans modification du jeu ; ce correctif n'est pas encore validé par un run Windows.

### NuGet `NU5026` lors du packaging de Generator (2026-12-03)

Le test Windows du 3 décembre a confirmé **104 tests sur 104** et la compilation réussie de `Il2CppInterop.Common` **et** de `Il2CppInterop.Generator` en `netstandard2.1`. L'empaquetage de Generator échouait toutefois en `NU5026`, car NuGet cherchait également `Il2CppInterop.Generator.dll` dans le dossier **`net472`**, qui n'avait pas été compilé.

Le projet upstream `Il2CppInterop.Generator.csproj` déclare `<TargetFrameworks>netstandard2.1;net472</TargetFrameworks>`. Passer la propriété plurielle `TargetFrameworks` globalement à `dotnet build` avait causé un autre bogue (`NETSDK1005`), parce qu'elle se propage à la dépendance `Common` dont la cible est `netstandard2.0`.

Le correctif ajoute `compat/melonloader/fix_generator_target.py` : **uniquement dans la copie locale épinglée** d'Il2CppInterop, ce script remplace la propriété du projet Generator par `<TargetFramework>netstandard2.1</TargetFramework>` (singulier). La modification est idempotente et refuse les sources inattendues. La compilation et le packaging utilisent alors la même cible, tandis que Common garde sa cible d'origine. Aucune source upstream n'est renvoyée sur GitHub et aucun fichier Data Center n'est touché.

Il est inutile de relancer Prepare : `Build` applique ce correctif automatiquement sur les sources déjà téléchargées, puis reprend la compilation. Le fonctionnement dans le jeu reste à tester.

## Optional experimental build (still no game changes)

```powershell
dotnet --list-sdks
pwsh -NoProfile -File .\compat\melonloader\Build-Compat.ps1 -Mode Build
```

`Build` tries to pack local, mutually versioned Il2CppInterop libraries, compile the pinned MelonLoader v0.7.3 **managed** module, `Il2CppAssemblyGenerator` and IL2CPP support module, then publish Cpp2IL as a separate Windows x64 executable with its stripped-registration plugin. Outputs remain under `%LOCALAPPDATA%\WasekuMelonLoaderCompat\stage`.

**This is an experimental compile prototype, NOT a known working build.** The current repository cannot compile the C# sources in this execution environment (no .NET SDK, no network to NuGet). Source API changes beyond `INetModuleResolver` may generate errors and will need to be patched based on the real Windows build output. In addition, `Il2CppInterop.Runtime` does not yet have proven native struct and hook support on Data Center 6000.6.10f1.

Do **not** copy the staged output over the live MelonLoader 0.7.3 install at this point; native/managed dependency packaging and test safety still need review. Do **not** delete DS-InteropFix from the working game until a separate test environment can run the new pipeline; keeping an original backup is crucial. Do not copy mismatched published DLLs from the internet.

## Explicit acceptance gates for a future isolated test

1. Source patches apply cleanly to the **pinned** commits and the .NET build passes.
2. Candidate deployment staged to a **separate backup-able test copy** of Data Center, never the main Steam installation or save.
3. Cpp2IL reads metadata **108** without error, and generates valid assemblies.
4. `AssemblyIntegrityChecker` passes: no orphan/duplicate types and no need for `DS-InteropFix`.
5. MelonLoader's IL2CPP support module loads, then a minimal read-only MelonMod loads.
6. The game reaches its menu, exits normally, reloads a test-slot save, and its original installation remains intact.

Until all gates pass, do not claim MelonLoader is **repaired** or that mods are functional on the exact build.

## Remaining unresolved native risk

Even when metadata 108 parsing and interop generation work, Unity 6000.5+ changed native IL2CPP layouts and `Class::Init` discovery. Some community PRs for the runtime are still open; a successful *compiler* or *generator* log is not enough. If the test crashes after assembly generation, collect only redacted error/class-init/support-module lines and stop before loading a real save.
