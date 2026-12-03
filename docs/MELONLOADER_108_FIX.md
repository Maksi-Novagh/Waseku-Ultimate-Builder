# MelonLoader 0.7.3 / Unity 6000.6.10f1 / metadata v108 compatibility research

**2026-12-03: Windows managed and NativeAOT source compilation SUCCESSFUL; real Data Center metadata v108 runtime NOT YET VERIFIED.**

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

**The complete currently selected managed source chain compiled successfully on the user's Windows PC.** This does not validate the native bootstrap, transitive runtime dependencies, Cpp2IL's analysis of the actual game, MelonLoader's initialization or Unity 6000.6.10f1. Our own execution environment lacks .NET 10; the verified compile log is from the Windows run on Dec 3.

Do **not** copy the staged output over the live MelonLoader 0.7.3 install at this point; native/managed dependency packaging and test safety still need review. Do **not** delete DS-InteropFix from the working game until a separate test environment can run the new pipeline; keeping an original backup is crucial. Do not copy mismatched published DLLs from the internet.

## Successful Windows compilation and offline stage audit (2026-12-03)

The user ran `py -3 -m unittest discover -s tests -v`: **108 of 108 Python tests passed**. `Build-Compat.ps1 -Mode Build` also returned `[OK] Candidate compilation finished` after compiling and packing all four pinned Il2CppInterop libraries (Common, Generator, Runtime, HarmonySupport), compiling `MelonLoader.dll`, `Il2CppAssemblyGenerator.dll` and the `Il2Cpp` support module, and publishing a self-contained .NET 10 Cpp2IL executable and the stripped-code-registration plugin. All outputs remained under the user's isolated `%LOCALAPPDATA%/WasekuMelonLoaderCompat` workspace. **Some upstream nullability/compiler warnings, including 183 warnings in Runtime, were non-fatal**. One `NU1701` warning about `Microsoft.Bcl 1.1.10` on net6 is still worth checking before testing runtime.

### Inspect the generated stage, without installing anything

From the Waseku repo clone:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
py -3 .\compat\melonloader\audit_stage.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
```

The audit reads the build manifest, the five required compiled binary entrypoints, and four `.nupkg` files, ensuring PE headers, expected framework DLLs, source pins and local absence of a file named `DS-InteropFix`. It produces only **relative file labels, sizes, SHA-256 digests and non-sensitive statuses**. It does NOT run the game, load assemblies into memory, modify save data, read accounts or check native ABI compatibility. Return code 0 means only that the expected **compiled-component inventory is present**, not that it is deployable or safe to inject.

**Mandatory NO-GO:** The original [MelonLoader v0.7.3 Windows x64 release](https://github.com/LavaGang/MelonLoader/releases/tag/v0.7.3) includes the Windows native bootstrap `version.dll`, produced by the upstream `MelonLoader.Bootstrap.csproj`, and a separate `MelonLoader.NativeHost` component. Our initial managed-source build did **not** build or integrate them, and we have not audited the full transitive runtime deployment layout. The audit therefore ALWAYS reports `installation_approved=false` / `go_no_go_for_game_install=NO_GO`, even when every built file is present.

Before any actual test install, we must plan an **isolated copy** of Data Center using official, verified bootstrap components, assemble a complete dependency closure, ensure no DS-InteropFix plugin is present in that copy, and explicitly validate Unity 6000.6.10f1 native runtime support. A good audit alone is never permission to copy DLLs into Steam's main game directory.

### Visual Studio 2026 : detection directe sans vswhere.exe (2026-12-03)

Le journal Windows a confirmé **130 tests sur 130**, puis le script Build-Native.ps1 -Mode Check a validé tout le stage géré, mais s'est arrêté sur le message **vswhere.exe is also missing**. Cette erreur de découverte n'établit pas à elle seule que Visual Studio ou MSVC est absent.

Notre MSVCToolchain.ps1 ne dépend plus de vswhere. Si vswhere est présent, ses installations sont interrogées en premier, sinon la recherche continue sans erreur dans des emplacements précis : Program Files / Microsoft Visual Studio / 18 / edition (Visual Studio 2026), puis 2022, 2019, 2017, sous les éditions Community, Professional, Enterprise, BuildTools et Insiders. Une installation personnalisée est supportée si VSINSTALLDIR pointe sur son dossier racine. Aucune exploration récursive du disque ni installation automatique n'est effectuée. Source : documentation Microsoft Visual Studio 2026 C++ command-line build tools https://learn.microsoft.com/en-us/cpp/build/building-on-the-command-line?view=msvc-160.

Le script vérifie ensuite réellement cl.exe, link.exe, lib.exe, le compilateur de ressources du SDK Windows rc.exe et les variables LIB/INCLUDE. Sans ces outils, il indiquera explicitement d'ouvrir Visual Studio Installer, de modifier l'installation et d'activer **Desktop development with C++**, **MSVC x64/x86 build tools** et **Windows 10/11 SDK**. Cette validation ne touche pas au jeu.

Validation à refaire sur Windows : git pull ; py -3 -m unittest discover -s tests -v ; pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Check. La suite comprend désormais **133 tests**, 3 nouveaux en attente. Seulement si Check réussit : relancer -Mode Build. Le stage géré et NativeHost sont déjà compilés, aucune reconstruction préalable n'est nécessaire.

### PowerShell preflight parser and Windows test encoding fix (2026-12-03)

Le journal Windows suivant confirme que **128 des 129 tests passaient**, avec un échec **uniquement dans le test AST du nouveau module MSVC** : Python 3.15 tentait de décoder la sortie de PowerShell en UTF-8 alors que la console émettait au moins un octet non UTF-8 (`UnicodeDecodeError 0xb7`), produisant ensuite `TypeError: NoneType + str`. Le `Build-Native.ps1 -Mode Check` et `-Mode Build` échouaient tous deux lors du chargement du module avec `Parenthèse fermante ')' manquante dans l'expression`. L'audit de l'étape managed continuait à réussir. Ces messages ne prouvent **aucune** tentative de compilation NativeAOT lors de ce run : l'échec se produit avant le contrôle MSVC.

Cause syntaxique : le bloc `$existingValid` dans `MSVCToolchain.ps1` commençait plusieurs lignes par `-and`, alors que la continuation implicite PowerShell attend l'opérateur **à la fin de la ligne précédente**. Le correctif remplace chaque condition par une sous-expression parenthésée suivie de `-and`. La construction du chemin de `vswhere.exe` est également simplifiée. Les deux tests de parse PowerShell capturent désormais les sorties brutes (`text=False`) et utilisent `decode('utf-8', errors='replace')` pour ne jamais masquer un problème de syntaxe par une erreur d'encodage. Une régression statique interdit les `-and` au début de ligne. Cela porte la suite à **130 tests**, à confirmer sur Windows.

Après mise à jour :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Check
# uniquement si Check confirme la présence des outils MSVC/SDK :
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build
```

Ne supprimez pas les sources, ne réinstallez pas .NET 10 et ne copiez aucune DLL dans Data Center. Le `version.dll` NativeAOT reste à compiler et la compatibilité runtime IL2CPP 108 à prouver.

### NativeAOT linker not found — Visual Studio MSVC activation (2026-12-03)

Le journal Windows a confirmé **124 tests sur 124** (2.242s), `Build-Native.ps1 -Mode Check` réussi et les cinq fichiers + quatre NuGet packs contrôlés. Le `-Mode Build` a sélectionné **SDK 10.0.404**, compilé **`MelonLoader.NativeHost.dll` avec succès**, puis a échoué pendant le build NativeAOT `MelonLoader.Bootstrap` `net9/win-x64` : `Platform linker not found` dans `Microsoft.NETCore.Native.Windows.targets` (.NET ILCompiler 9.0.23). `version.dll` **n'a pas été produit**. Avertissements `NU1701`, `IL3050` et `CA2200` non bloquants à ce stade.

La documentation Microsoft [Native AOT prerequisites](https://learn.microsoft.com/en-us/dotnet/core/deploying/native-aot/) requiert **Visual Studio 2022 ou plus récent** avec la charge de travail **Desktop development with C++** (MSVC/link.exe et Windows SDK). Avoir Visual Studio 2026 et le SDK .NET 10 n'implique pas que le MSVC C++ workload soit installé ou que `link.exe` soit accessible depuis le terminal PowerShell ordinaire.

Nous avons ajouté `MSVCToolchain.ps1`. Depuis **la copie locale** du dépôt, `Build-Native.ps1 -Mode Check` détecte maintenant `cl.exe`, `link.exe`, `lib.exe`, `rc.exe` de Windows SDK. Il utilise [vswhere](https://learn.microsoft.com/en-us/visualstudio/install/tools-for-managing-visual-studio-instances) pour identifier une installation VS avec composant `Microsoft.VisualStudio.Component.VC.Tools.x86.x64`, puis vérifie, sans changer l'environnement courant, que le batch `VC/Auxiliary/Build/vcvarsall.bat x64` peut établir les chemins de compilation. `Build` importe seulement PATH/LIB/INCLUDE et les variables SDK nécessaires dans **son propre processus PowerShell**, puis relance la compilation. Aucune installation automatique de Visual Studio ou écriture dans le jeu.

Commandes :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Check
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build
```

Si `Check` indique que le composant MSVC n'est pas installé, ouvrir **Visual Studio Installer → Modifier (sur l'installation Visual Studio 2026) → Développement Desktop en C++** et vérifier la présence des outils **MSVC x64/x86 et Windows 10/11 SDK**. Après installation, recommencer `-Mode Check` puis `-Mode Build`. L'ancienne compilation .NET/Cpp2IL est réutilisable ; ne réinstallez pas SDK 10 et ne supprimez pas les sources. `Build-Native.ps1` ne touche pas à la partie de jeu déjà installée.

Ce fix n'est pas encore validé par un run Windows. L'audit natif continuera à afficher `NO_GO` pour toute installation dans Data Center tant que bootstrap, les exports proxy, les assemblies gérées et les tests runtime n'ont pas réussi.

## Reconnaissance des DLL Windows dbghelp et ncrypt (3 décembre 2026)

Le journal Windows après commit `1a3ce5e` a confirmé **170 tests sur 170 réussis** (3,505 s). Les inventaires managed, natif, exports et disposition virtuelle ont continué à réussir. Le dernier audit `READ_ONLY_WINDOWS_PE_IMPORT_NAMES_AND_PROXY_SOURCE` a lu **17 modules importés** depuis `version.dll`, avec `x64_import_tables_parsed=true`, `error=null`, `contains_version_dll_self_import=false`, aucun import différé et `pinned_upstream_proxy_forwarding_SOURCE_verified=true`.

Deux DLL ont été signalées par **la petite liste de noms reconnus**, sans erreur de format PE : **`dbghelp.dll`** et **`ncrypt.dll`**. Elles sont documentées par Microsoft : DbgHelp (debugging/symboles PE) https://learn.microsoft.com/en-us/windows/win32/debug/dbghelp-versions et CNG NCrypt https://learn.microsoft.com/en-us/windows/win32/api/ncrypt/nf-ncrypt-ncryptisalgsupported (Requirement: DLL Ncrypt.dll). Un fichier portant ce nom n'est **pas forcément authentique**, car la résolution Windows dépend du chemin et du contexte ; ce contrôle n'analyse ni signatures Authenticode, ni exports de système, ni chargement réel.

`audit_native_imports.py` ajoute **uniquement ces deux noms exacts** à la liste des modules Windows courants. Les noms inconnus continuent à déclencher `import_name_inventory_requires_review=true` et le code de sortie 1 ; l'import circulaire de `version.dll`, les sources proxy modifiées ou une table PE invalide restent bloquants. Deux tests de régression couvrent les DLL documentées et garantissent que la reconnaissance ne modifie **aucun** indicateur de validation du runtime. Suite attendue : **172 tests** (170 confirmés sur Windows, +2 à confirmer).

Relancer le contrôle, sans build ni copie du jeu :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit
```

Le dernier audit devrait désormais afficher `non_allowlisted_import_module_count=0`, `contains_version_dll_self_import=false` et `import_name_inventory_requires_review=false`. **Ce résultat est seulement un inventaire de noms**, pas un test de résolution de DLL, de forwarding par saut natif, de support Unity 6000.6/metadata 108, ni une autorisation d'installer `version.dll` dans le dossier du jeu. Rester en NO_GO pour le jeu live et ses sauvegardes.

## Validation de l'assemblage virtuel et imports natifs (3 décembre 2026)

Le journal Windows a confirmé **161/161 tests en 3,257 s**, les audits précédents tous réussis, **8/8 fichiers essentiels présents**, **49 chemins en double mais fichiers identiques**, **0 collision avec des contenus différents**, **313 fichiers uniques** dans l'union virtuelle, ainsi que `Microsoft.NETCore.App` **6.x installé** (`net6_available=true`). `virtual_file_layout_consistent=true` confirme uniquement la cohérence statique des chemins de sortie ; ce n'est pas une installation ou un démarrage validé. Aucun téléchargement, build, fusion de dossiers ou modification des sauvegardes n'est nécessaire.

### Dernière vérification statique avant d'étudier un test contrôlé

Les sources épinglées MelonLoader v0.7.3 montrent que le bootstrap Windows exécute `ProxyResolver.Init(hModule)` lorsqu'il est chargé. Si la DLL s'appelle `version.dll`, `ProxyMap` sélectionne `VersionExports`. `ProxyResolver.cs` essaie d'abord une éventuelle **`version_original.dll`** adjacente, sinon la **`version.dll` du répertoire système Windows**, obtient les pointeurs des exports d'origine, puis écrit un saut natif dans ses propres points d'entrée via `VirtualProtect`. Ce mécanisme de *patch des fonctions exportées au runtime* ne peut pas être validé par le simple examen de la table d'exports. Les fichiers sources sont contrôlés par leur Git blob épinglé : `ProxyResolver.cs` `d8a4010dcf879270188e6d8b2f440473e008706d`, `ProxyMap.cs` `c5de75d38a6c72d92954d309f23eb3086cf2bb5c`, `Exports.cs` `bdbbf6877ff6a37a47a2b3c87934ce13ccc808e5`.

Un nouvel outil `audit_native_imports.py` lit **sans charger/exécuter** le bootstrap `native-candidate/version.dll` (PE32+ x64), récupère les modules des répertoires `IMAGE_IMPORT_DESCRIPTOR` et d'imports différés, et affiche uniquement les noms de bibliothèques + un décompte des modules qui ne correspondent pas à une courte liste de noms Windows courants. Une présence dans cette liste **ne valide pas** la signature, la résolution d'un symbole, l'ordre de recherche des DLL ou la sécurité d'un hook. `version.dll` dans sa propre table d'imports sera signalé comme nécessitant une analyse. Les imports par RVA invalides, noms de modules inattendus, descripteurs non terminés ou fichiers sources non épinglés échouent sans autorisation de déploiement. Le contrôle n'ouvre aucune DLL système et n'interroge aucun processus de jeu.

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit
# Ou uniquement l'inventaire des imports natifs :
py -3 .\compat\melonloader\audit_native_imports.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
```

La suite passe à **170 tests attendus** : 161 réussis sur Windows, +9 nouveaux tests synthétiques du lecteur PE et de son intégration. Le contrôle `READ_ONLY_WINDOWS_PE_IMPORT_NAMES_AND_PROXY_SOURCE` indique `x64_import_tables_parsed`, `pinned_upstream_proxy_forwarding_SOURCE_verified`, `non_allowlisted_import_module_candidates` et `import_name_inventory_requires_review`. **Un code de sortie 1 n'indique pas forcément une DLL cassée** : il peut signaler une dépendance dont le nom doit simplement être étudié. Si le rapport est propre, le fonctionnement de `ProxyResolver`, les dépendances résolues dans un vrai processus, la compatibilité native Unity 6000.6 et les métadonnées 108 devront encore être démontrés dans un environnement isolé. Le statut restera `installation_approved=false` / `NO_GO`.

## Layout des sorties natives et diagnostic .NET 6 (3 décembre 2026)

Le journal Windows a confirmé **153 tests sur 153 en 3,069 s** et les quatre audits `Build-Native.ps1 -Mode Audit` achevés : stage géré OK, binaires NativeAOT / NativeHost OK, 497 exports MelonLoader présents avec le seul `get_hostfxr_path` de `nethost` reconnu, et inventaire `.deps.json` des 3 composants sans DLL de paquet manquante. Comptes observés : **Cpp2IL 11 DLL de paquets, MelonLoader 44, NativeHost 0** (uniquement les paquets explicitement listés dans les manifestes, pas la fermeture complète des dépendances). Les dossiers `stage` et `native-candidate` sont toujours distincts.

Le diagnostic affiche `native_host.runtimeconfig.json` absent. **Ce n'est pas forcément un problème** : dans la révision MelonLoader v0.7.3 épinglée, `MelonLoader.Bootstrap/RuntimeHandlers/Dotnet/DotnetHandler.cs` (Git blob `e7cb023c4341da1e33d20b3d8bbd4e8783f43d63`) recherche précisément, dans `MelonLoader/net6`, **`MelonLoader.runtimeconfig.json`** et **`MelonLoader.NativeHost.dll`**. Le bootstrap utilise le premier pour `hostfxr_initialize_for_runtime_config`, puis charge le second. Le projet `NativeHost` est une bibliothèque DLL, pas une application avec son propre fichier de configuration requis.

Attention à l'espace disque : le même bootstrap peut déclencher une **tentative d'installation/téléchargement de .NET 6** si aucun `hostfxr` approprié n'est trouvé. Une installation de .NET SDK 10 ne garantit **pas** la présence du runtime partagé .NET 6. Il faut donc effectuer une pré-vérification du runtime et des chemins avant d'envisager de lancer un jeu.

### Prévisualiser l'assemblage SANS copier les fichiers

Un nouvel outil `audit_overlay_plan.py` examine les **deux dossiers de sortie en lecture seule** et simule leur union par chemins relatifs Windows. Il vérifie les huit points critiques, le source `DotnetHandler.cs` épinglé, le fichier `MelonLoader.runtimeconfig.json` ciblé en `net6.0`, les chemins identiques dans les deux sorties (SHA-256 uniquement en cas de doublon), et les collisions avec contenu différent. Un chemin similaire dont les fichiers diffèrent **bloque** la prévisualisation : aucun choix implicite de version. Le script ne crée aucun répertoire de fusion et n'exécute pas la DLL.

Dans `Build-Native.ps1 -Mode Audit`, il exécute aussi `dotnet --list-runtimes` (lecture seule) et ne rapporte que `Microsoft.NETCore.App 6.x` présent/absent, **sans diffuser le chemin privé d'installation**. Cela ne détecte pas automatiquement les runtimes portables fournis par un jeu, ni ne prouve que le bootstrap y accède réellement. Si le runtime 6 manque, ne pas lancer le jeu : inspecter les options de runtime supportées avant toute installation supplémentaire.

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit
# Prévisualisation seule, sans les autres audits :
py -3 .\compat\melonloader\audit_overlay_plan.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat" --check-system-runtime
```

La suite comporte désormais **161 tests attendus** (153 réussis sur Windows, +8 synthétiques sur l'union virtuelle et le runtime), à valider sur Windows. Le statut restera `installation_approved=false` / `go_no_go_for_game_install=NO_GO`, même si tous les chemins sont cohérents. Les imports natifs, exports réellement forwardés, hooks Unity 6000.6 et l'analyse IL2CPP metadata 108 restent non testés. Ne copier aucune DLL dans Data Center et ne toucher à aucune sauvegarde.

## Extra export explained: .NET nethost; read-only dependency inventory (2026-12-03)

Le journal Windows du 3 décembre a validé **144/144 tests**. Le contrôle strict a révélé le nom de l'unique export supplémentaire dans notre `version.dll` NativeAOT : **`get_hostfxr_path`**. Les **497 exports de `Exports.def` sont présents**, aucun n'est manquant. `bootstrap_public_export_names_match_pinned_source=false` est donc *correct* : 498 ne signifie pas une égalité stricte avec 497.

Microsoft documente `get_hostfxr_path` comme l'API native de **nethost** qui permet de localiser la bibliothèque d'hébergement **hostfxr**. Références officielles : https://github.com/dotnet/runtime/blob/main/src/native/corehost/nethost/nethost.h et https://learn.microsoft.com/en-us/dotnet/core/tutorials/netcore-hosting . Le projet **pinned** MelonLoader v0.7.3 `MelonLoader.Bootstrap/MelonLoader.Bootstrap.csproj`, Git blob `779890cae5f0791fb7b47b7eab10843a0a463e3b`, lie effectivement `libnethost` via la propriété `AppHostPath` et `<NativeLibrary Include="$(AppHostPath)" />`. La provenance explique donc cet export. Le code ne prouve pas l'implémentation réelle ni le fonctionnement du proxy après chargement du jeu.

`audit_bootstrap_exports.py` conserve la correspondance **stricte** à `false` s'il existe un export supplémentaire, mais ajoute un second verdict `bootstrap_export_inventory_explained`. Celui-ci accepte **uniquement** l'extra `get_hostfxr_path` et uniquement si le projet source local est identique au Git blob officiel, fait référence à `libnethost` et que les 497 exports officiels sont tous présents. Un deuxième extra, une définition inattendue, un fichier projet modifié ou un export manquant est refusé. `installation_approved=false` et `go_no_go_for_game_install=NO_GO` demeurent inchangés.

### Diagnostic des dépendances sans duplication de fichiers

Le nouveau `audit_runtime_layout.py` est une analyse **en lecture seule** des dossiers `stage/MelonLoader/net6`, `native-candidate/MelonLoader/net6` et du publish self-contained `Cpp2IL`. Il recherche les `MelonLoader.deps.json`, `MelonLoader.NativeHost.deps.json`, `Cpp2IL.deps.json` et les `.runtimeconfig.json` pertinents ; lit leurs entrées de DLL de paquets et compte les bibliothèques présentes, manquantes ou dispersées entre les deux sorties gérées. Il n'exécute pas de programme, ne touche pas aux fichiers de Data Center, ne crée aucune seconde distribution, et n'expose pas les chemins privés dans son rapport.

Ce diagnostic **ne valide pas** les imports Windows natifs, la résolution réelle des assemblies, les bibliothèques du runtime partagé, les branchements proxy, les appels `Class::Init` Unity 6000.6 ni les métadonnées 108. Même si toutes les dépendances nommées dans les manifestes sont présentes, `full_dependency_closure_verified` reste à `false`. L'absence de manifeste est signalée comme information manquante plutôt que supposée correcte.

Après mise à jour, les commandes sont :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit
# ou uniquement le diagnostic des dépendances :
py -3 .\compat\melonloader\audit_runtime_layout.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
```

Le mode `Audit` exécute maintenant successivement les inventaires géré et natif, le contrôle d'exports documentés, puis le diagnostic de dépendances. **153 tests Python sont attendus** (144 confirmés sur Windows, +2 pour nethost et +7 pour le diagnostic/layout). Aucune recompilation ni téléchargement n'est nécessaire. L'objectif suivant est de comprendre les bibliothèques manquantes avant un premier lancement contrôlé ; ne pas modifier l'installation Steam, supprimer `DS-InteropFix`, ni utiliser les sauvegardes réelles.

## Native bootstrap export discrepancy — one additional name (2026-12-03)

Le journal Windows a confirmé **142 tests sur 142** et `Build-Native.ps1 -Mode Audit` avec les audits du stage géré, des binaires natifs et de la table d'exports réussis. Son rapport indique **497 noms attendus, 498 noms présents, aucun nom manquant, mais un nom supplémentaire**. L'ancienne sortie `bootstrap_public_export_names_match_pinned_source=true` signifiait seulement « les 497 noms attendus sont présents », car notre condition omettait de vérifier `extra_count == 0`. Cette appellation était donc trompeuse.

Nous corrigeons l'audit en séparant **`all_pinned_export_names_present`** (vrai si tous les 497 noms officiels sont présents) de **`bootstrap_public_export_names_match_pinned_source`** (vrai uniquement si aucun nom supplémentaire ni manquant). Le résultat inclut désormais `details.extra_names`, liste tronquée à 15 noms pour éviter les sorties gigantesques. Deux nouveaux tests synthétiques vérifient le refus des exports supplémentaires non examinés et la réussite des listes identiques. **144 tests attendus** sur Windows.

Pour identifier l'export inattendu **sans reconstruire `version.dll` et sans copie du jeu** :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
py -3 .\compat\melonloader\audit_bootstrap_exports.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
```

Le script peut maintenant retourner le code 1 : ce n'est pas une erreur de compilation ni de fichier, mais la **correspondance stricte non satisfaite**. Examiner la valeur `details.extra_names`, qui doit permettre de reconnaître un éventuel export NativeAOT implicite ou de détecter une divergence inattendue. N'ajouter aucune exception automatique avant d'avoir identifié et compris le nom. Le chargement du jeu et la compatibilité des dépendances restent `NO_GO`.

## NativeAOT bootstrap compiled; next: read-only export table verification (2026-12-03)

Le journal Windows a confirmé `Build-Native.ps1 -Mode Check` **réussi** avec le compilateur/éditeur de liens MSVC x64 et le SDK Windows activés par `vcvarsall.bat`. Ensuite, `-Mode Build` a compilé `MelonLoader.NativeHost.dll` (`net6/win-x64`) et **`version.dll` en NativeAOT** (`net9/win-x64`) avec le SDK .NET 10.0.404. Les deux binaires natifs ont passé `audit_native.py`, y compris l'en-tête PE32+ x64, un répertoire d'exports non vide, le manifeste d'origine et l'absence de fichier `DS-InteropFix`. Le bootstrap `version.dll` pèse **11 059 200 octets**. Aucun fichier du jeu ni aucune sauvegarde n'ont été modifiés. Le journal ne comprend pas de nouveau décompte de tests Python : le dernier était **133/133 réussis**.

Deux avertissements AOT restent ouverts : `IL3050` (`TomletMain.TomlStringFrom` marqué `RequiresDynamicCode`) et `IL3053` (analyse AOT de `Tomlet`). Ils peuvent perturber la sérialisation des paramètres au démarrage ; ne pas assimiler compilation réussie à runtime stable.

### Contrôler les 497 noms d'exports sans recopier de fichiers

La source **épinglée** MelonLoader v0.7.3 contient `MelonLoader.Bootstrap/Exports.def` à l'objet Git **`d4ca03b78e870523fdf1bc6b036bd639adedd80c`**, qui définit **497 exports publics**. L'ancien audit prouvait seulement qu'un *répertoire* d'exports existe ; il ne parcourait pas la table des noms. Le script `audit_bootstrap_exports.py` vérifie maintenant, de façon sûre, la définition Git épinglée, le décompte de 497, les RVA de sections PE32+ x64, les tables des noms et ordinaux, puis compare les noms réellement présents dans `native-candidate/version.dll` aux noms attendus. Il ne fait aucun `LoadLibrary`, ne lance aucun exécutable et ne crée aucun fichier. Les valeurs sont résumées, pas les chemins privés.

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit
# equivalent sans refaire le build :
py -3 .\compat\melonloader\audit_bootstrap_exports.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
```

**142 tests Python attendus** (133 validés sur le PC plus 9 nouveaux tests synthétiques du lecteur PE et de son intégration). Ils ont été validés localement pour les huit scénarios synthétiques ; l'intégration PowerShell et la vraie DLL attendent le test utilisateur. L'audit `-Mode Audit` exécute d'abord l'inventaire managed, puis l'inventaire natif, puis le contrôle des exports, sans recompiler. Le nouveau rapport devrait indiquer `bootstrap_public_export_names_match_pinned_source=true` si tous les noms concordent. Toute différence arrête l'audit et publie le nombre et au plus quinze noms manquants.

**NO-GO maintenu :** vérifier des noms d'exports ne prouve **ni leur comportement ni les sauts de proxy** vers la DLL système, et ne valide pas les dépendances managées, le chargement .NET 6, les types Unity 6000.6, les métadonnées 108 ni les mods sans `DS-InteropFix`. Les deux audits signalent `installation_approved=false` et `go_no_go_for_game_install=NO_GO`. Avant tout essai en jeu : contrôle de fermeture des dépendances, environnement de test contrôlé sans remplacement de l'installation Steam ni utilisation des sauvegardes réelles.

## Native bootstrap and NativeHost: source-only Windows build candidate (2026-12-03)

After the user's **116/116 tests** and successful read-only managed stage audit (`compiled_component_artifacts_verified=true`, all 5 binary PE signatures and all 4 local NuGet packs passed, no DS-InteropFix file, manifest pins verified), the next step is to compile the native bootstrap components without touching Data Center.

The [official MelonLoader v0.7.3 Windows workflow](https://github.com/LavaGang/MelonLoader/blob/v0.7.3/.github/workflows/compile_windows.yml) builds `MelonLoader.NativeHost` and `MelonLoader.Bootstrap` from the same source revision, using Windows native build tooling. The upstream `MelonLoader.Bootstrap.csproj` uses `PublishAot`, Windows `Exports.def`, `dobby.lib`, `plthook.lib`, a `net9` bootstrap target and a `RenameBinary` MSBuild target to produce the PE32+ native `version.dll`. Our earlier managed build omitted both the bootstrap and NativeHost.

### Preflight only (no compilation)

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Check
```

This checks the pinned `v0.7.3` source commit, the expected Win-x64 native source and `.lib` inputs, and re-runs the **read-only managed stage audit**. It will refuse workspaces outside `%LOCALAPPDATA%/WasekuMelonLoaderCompat`. The suite adds 8 synthetic native-source and PE tests, so **124 total Python tests are expected**, subject to Windows validation.

### Compile native candidate into the isolated workspace

```powershell
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build
```

The script compiles `MelonLoader.NativeHost.csproj` for `net6/win-x64`, then attempts to build the **upstream NativeAOT bootstrap** (`net9/win-x64`) using locally installed .NET SDK 10 and the upstream v0.7.3 Windows library inputs. NativeAOT may additionally require **Visual Studio C++ Build Tools, MSVC and the Windows SDK**, and NuGet may need to restore the .NET 9 targeting/AOT packs. The first run may reveal missing local tooling or SDK-version incompatibilities; no claim is made that this native source build is already tested.

The expected outputs are under `%LOCALAPPDATA%/WasekuMelonLoaderCompat/native-candidate/`: `version.dll` (from the upstream bootstrap rename target), `MelonLoader/net6/MelonLoader.NativeHost.dll` and `waseku-native-manifest.json`. Nothing is copied into the Steam or game directory. The script will stop with an error if either expected output is absent.

### Audit native candidate separately

```powershell
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit
# or equivalently, without re-running any compile:
py -3 .\compat\melonloader\audit_native.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"
```

The native auditor inspects PE headers for both outputs, verifies the bootstrap is an **x64 PE32+ DLL with a nonempty export directory**, and checks SHA-256/provenance and safety flags. It does **NOT** inspect actual forwarded exports, the IL2CPP ABI, final dependency closure, the game process or saves. The report always states `go_no_go_for_game_install: NO_GO` and `installation_approved=false`, even if native files are present. Audit success means *inventory success only*.

### Remaining steps after native compilation

The `native-candidate` and previously built `stage` are deliberately **not combined or installed automatically**. Before any real isolated test, inspect native `version.dll` forwarded exports against the official release, verify managed dependencies and .NET 6 host configuration, assemble a complete copy of the game in a user-controlled test folder with original game files and clean mod folders, and use only a disposable test save. We will not deploy into the live Steam folder or remove an existing working `DS-InteropFix` plugin prematurely. The end goal is still to make the new source chain load mods **without** DS-InteropFix.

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
