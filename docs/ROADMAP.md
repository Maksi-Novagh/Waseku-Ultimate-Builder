# Roadmap

## Phase 0 — Public safe foundation (started)
- [x] Initialize repository and project documentation
- [x] Standard-library atlas parser with observed UID consistency checks
- [x] Synthetic tests that do not require game installation
- [x] Keep game saves, third-party editor resources and extracted proprietary assets out of source control
- [ ] Verify first-floor reference provenance and redistribution rights

## Phase 1 — Read-only diagnostics
- [x] Document upstream Cpp2IL v108 / Il2CppInterop #266 duplicate-type fix / #297 AsmResolver 6 support, and stage reproducible local MelonLoader source patches
- [x] Compile patched MelonLoader + matching Il2CppInterop / Cpp2IL dependencies **locally** (successful Windows source build, 108 tests, Dec 3)
- [x] Audit the managed staged binary inventory (**116/116 Windows tests and all expected 5 binaries / 4 NuGet packs verified**)
- [x] Compile `MelonLoader.NativeHost.dll` locally; confirmed Windows run, Dec 3
- [x] Compile NativeAOT `version.dll` on Windows with MSVC linker / Windows SDK (verified user log Dec 3)
- [x] Audit native `version.dll` / NativeHost PE headers, hashes and manifest in isolated workspace (passed)
- [x] Confirm all 497 pinned native exports exist in `version.dll` (142/142 tests and actual Windows PE audit passed)
- [x] Identify the 1 additional native export as `get_hostfxr_path` from nethost; 144/144 tests verified on Windows, source-pinned explanatory check added
- [x] Inspect `.deps.json` and `.runtimeconfig.json`: 153/153 Windows tests; 0 missing package DLL assets, 0 split package DLLs
- [x] Verify zero-copy overlay layout: 8/8 required files, 49 identical overlaps, 0 conflicting overlaps, 313 unique files, .NET 6 present (**161/161 Windows tests**)
- [x] Inspect Windows PE import module names and pinned proxy SOURCE: 17 imports, no unknown names/self-import, **172/172 Windows tests**
- [x] Run first real game IL2CPP metadata 108 parse with pinned Cpp2IL without output generation (**user-reported PASS, Dec 3; 181/181 tests**; see [evidence](CPP2IL_108_REAL_PASS.md))
- [ ] Validate full managed/native dependency closure and actual proxy forwarding **before** any isolated game-copy test
- [x] Confirm Unity 6000.6.10f1 / metadata108 runtime support in a reversible Steam test **without DS-InteropFix** (user-provided real startup log, Dec 4: `Support Module Loaded`, scene hooks, injected classes, normal quit)
- [x] Compile and test read-only WasekuAtlasProbe 0.1 locally (**user-confirmed Windows build and in-game BaseScene scan: 6,500 visited, 400 captured, zero skipped; Dec 4**)
- [x] Verify AtlasProbe 0.2 native RackMount inventory and field metadata in game (**1,049 native RackMounts: 537 at Y=1, 512 at Y=6; 0 skipped; 60,000 cap leaves 767 scene nodes; not fully enumerated**, [user evidence](ATLAS_V2_REAL_SCENE_EVIDENCE.md))
- [x] Verify AtlasProbe 0.3 full scene traversal (63,681 objects, queue empty), 15 native RackMount method signatures and coordinate CSV **but confirm name-filter regression undercounts mounts (217 vs previous 1,049)** ([real evidence](ATLAS_V3_REAL_SCENE_EVIDENCE.md))
- [x] Verify AtlasProbe 0.3.2 in Steam Data Center (**264/264 tests, native 1,049 RackMounts: Y=1 537; Y=6 512; 832 clone names native-confirmed; 62,433 traversed; no drops**). `InteractObjectData` metadata includes `uid`, `position`, `rotation`, `rackTemplateId`; none of their values/semantics have been verified
- [x] Run read-only live-vs-historical audit on Windows (**280 tests passed, 1,048/1,049 native mounts matched, all 32 old rack anchors found; one unmatched live and one missing historical point; no UID or occupancy verified**) ([instructions](LIVE_ATLAS_GEOMETRY_AUDIT.md))
- [x] User clarified historic `OTHER` point is in the **separate Designer Room**, accessible via engineer computer. Protect/exclude from all rack placements and BaseScene matching; **do not map or alter now**. Remaining unmatched live point stays `UNKNOWN` rather than being equated with the Designer Room
- [ ] Optionally map Designer Room **read-only and separately**, only if specifically requested later
- [ ] Capture rack mount candidates on both floors and DMZ
- [ ] Compare captured scene identifiers against four observed F2 rack anchors
- [x] Add a local bounded MS-NRBF **read-only** rack snapshot comparer for manual game-created before/after saves

## Phase 2 — Planning
- [x] Add an opt-in **local-only CSV importer** for historical application demands (source data excluded from public Git)
- [ ] Rebuild service requests as versioned, permitted data and validate against the current game build
- [x] Add an offline compute-only price/IOPS/47U heuristic with synthetic regression tests
- [ ] Verify real SKU prices/IOPS and measure proposed cost/throughput against the in-game simulation
- [x] Add an offline port-budget and A/B leaf/aggregation/spine topology model (not game-verified)
- [ ] Validate LACP, VLAN routing, cabling and the actual in-game link behavior
- [x] Add a local SAN request/HBA/FC port and per-box A/B coverage audit (not game-verified)
- [x] Generate a **read-only preview** of the 3 missing A/B SAN links with post-repair aggregate port checks
- [ ] Physically verify and correct these links in a backed-up game test; validate FC switch ports, cabling and ISL topology
- [x] Add conservative two-floor + DMZ coordinate preview (reserving all existing racks, leaving unknown F2 UIDs blank)
- [x] Add an offline manual rack-inventory checklist and **conditional** role-matching preview; defaults to no reuse or removal
- [ ] Inspect each of the 32 racks in the actual game and reconcile verified existing racks before claiming 450 total
- [x] Add a **read-only, all-gates-pending** staged construction order for the 450 projected racks
- [ ] Compare economical and performance-friendly rack layouts

## Phase 3 — Controlled in-game construction
- [ ] Identify **game-native** placement API, permissions and dependencies
- [ ] Add visualization-only dry run; no object creation
- [ ] Place a **single** test rack by the native game API, reload save and confirm persistence
- [ ] Test rollback and compatibility checks
- [ ] Expand only after safe one-object and one-connection tests pass

## Phase 4 — Community wiki
- [ ] Equipment catalog with price, EOL and capabilities
- [ ] Network and SAN tutorial pages separating game simplifications from real engineering
- [ ] Client catalog and complete SR index (permission/sourcing check before publishing)
- [ ] Versioned screenshots and citation conventions

## Phase 6 — WMR Studio C++20 / WinUI 3 (6 décembre 2026)

- [x] Architecture de migration native : [WMR Studio et matrice de parité Python](WMR_NATIVE_STUDIO.md)
- [x] Code C++20 initial pour scan Workshop/DevMods, manifests stricts, validation JSON, hashes SHA-256, approbation explicite, Safe Mode et synchronisation des mods de développement
- [x] CLI `wmr-native.exe` et huit suites C++ hors ligne : **CMake/MSVC 2026 compilés, CTest 1/1 PASS sur Windows** (6 décembre)
- [x] WinUI 3 C++/WinRT : interface sombre à **10 pages** (Dashboard, Mods, Workshop, Profils & Coop, Developer, Trainer, Builder, Paramètres, À propos)
- [x] Source de comparateur de profils WMR hors ligne avec chemins privés masqués et diagnostic prudent des erreurs WMR dans les logs
- [x] Lecteur natif **en lecture seule** du résumé d'atlas réel 1049 RackMounts, sans valider ni UID ni occupation ni placement
- [x] Préparer le build Visual Studio 2026, WinApp CLI, Windows App SDK 2.7 et CTest ; aucune exécution/installation dans le jeu
- [x] **Build Windows confirmé** : 352 tests Python, CMake cœur + `wmr-native.exe` + WinUI 3 `WMR-Studio.exe` PASS, CTest 1/1 PASS ; SDK Windows App Runtime 2.7 et création/activation de fenêtre vérifiés (6 décembre)
- [x] Amélioration du code : instance unique par exécutable et restauration de fenêtre sur relancement (**non encore validée sous Windows**)
- [x] Intégration source WMR Studio↔Data Center : heartbeat JSON local 1 Hz, vérification du PID et chemin de Data Center.exe, onglet `Connexion au jeu`, demande explicite de hot reload des mods déjà approuvés
- [x] Tests source/synthétiques du pont et d'absence de confiance dans un heartbeat expiré ; [procédure réversible de premier démarrage](WMR_DATA_CENTER_INTEGRATION.md)
- [x] Diagnostic source : MelonLoader absent du jeu lors du build WMR Host (6 décembre) ; nouveau préflight PowerShell en lecture seule, check de provenance historique sans installation et Preview non destructif
- [x] Protection de restauration : l'ancien outil MelonLoader refuse d'effacer un Host WMR installé ; Restore du Host possible indépendamment de la présence du loader, avec journal et SHA-256 vérifiés
- [ ] **Déterminer pourquoi MelonLoader a disparu** (restauration temporaire ou état interrompu), vérifier les binaires compilés, redéployer uniquement après préflight et consentement
- [ ] **Construire puis valider le pont en jeu avec zéro mod approuvé**, vérifier le Hub IMGUI, l'état en ligne et la fermeture normale ; compiler aussi l'UI WinUI à dix onglets
- [ ] Vérifier l'apparence réelle, les dix pages WinUI, le scan Workshop et l'atlas read-only ; comparer les résultats aux outils Python
- [ ] Migrer l'inspection PE MelonMod/MelonPlugin et le staging hérité avec journaux de restauration vérifiés
- [ ] Migrer le protocole AtlasProbe, la lecture NRBF, les planificateurs SAN/réseau/racks et les scripts de compatibilité metadata108, en vérifiant la parité de données et de sécurité
- [ ] Connecter la vraie API ISteamUGC ; ne jamais déduire un abonnement de la présence d'un dossier
- [ ] Implémenter l'éditeur visuel, le profiler détaillé par mod, l'explorateur Unity live, un publisher Workshop et les visualisations avancées de topologie
- [ ] Faire valider chaque action de Trainer avec vraie détection hors ligne et contrôles d'autorité multijoueur
- [ ] Déployer et tester le WMR Host uniquement après build, sauvegarde et restauration réversibles ; ne pas toucher à la Designer Room

## Phase 5 — WMR, a Data Center-only Workshop mod runtime

**Pending design approval:** [RFC WMR-001 — target WMR product and runtime behavior](RFC_WMR_001_PRODUCT_RUNTIME_SPEC.md) (French). It proposes an optional early-launch preflight, a unified in-game manager, legacy Melon adapters, managed/data-only WMR SDK, Workshop sync, profiling and recovery. No new runtime behavior is claimed until Windows and game validation.


- [x] Verify Data Center has an existing Steam Workshop (AppID 4170200), with existing MelonLoader-based mods and WorkshopModSync
- [x] Add an original WMR v1 .NET 6 SDK with mod lifecycle methods and no required Unity types
- [x] Add **source-only** WMR managed host for explicit SHA256-approved mods; direct reads from Workshop folder, no per-mod DLL copy
- [x] Add a strict, **offline** Workshop candidate scanner and explicit approval preview (does not verify Steam subscriptions or run code)
- [x] Add an original hello-world author template, build-only script, synthetic tests and [architecture](WMR_ARCHITECTURE.md)
- [x] Implement static `MelonMod` / `MelonPlugin` PE inspection without executing third-party DLLs
- [x] Implement reversible, opt-in **prelaunch** staging for legacy Workshop plugins/mods with managed subfolder manifests and hash-bound restoration; currently no Steam subscription verification
- [x] Implement `wmr.events.v1` two-JSON-file event format that requires no C# compiler, and WMR host callbacks for load/scene/throttled interval
- [x] Add source-only clickable in-game IMGUI debugger with event/error ring buffer and `IWmrContext.Debug(label,value)`
- [x] Add source-only WMR Launcher with Tkinter GUI, preflight, local package approvals, safe-mode marker and Steam URI launch
- [x] Add one-time preview-first WMR Host installer and hash-protected restore, with explicit risk consent; **not yet installed in game**
- [x] Add Hub My Mods / Trainer / Developer prototype, manual hot reload of approved JSON and collectible managed C# DLL contexts with optional OnUnload
- [x] Add local WMR DevMods sync (no Workshop upload) and explicit hash-bound reapproval workflow
- [x] Add trainer v0.1: FPS and local reversible Time.timeScale for manually confirmed solo/offline sessions only (**not verified multiplayer-safe**)
- [x] WMR SDK, Host, LegacyInspector et HelloMod compilés sous Windows, **325 tests Python passés** (journal fourni par utilisateur le 6 décembre ; code WMR natif C++ distinct non vérifié)
- [ ] Verify Data Center WMR loader, trainer and hot reload in a backed-up single-player test; game API multiplayer detection pending
- [ ] Provide mix of Workshop plus DevMods profiles, developer auto-reapproval policies and Steamworks subscription verification
- [ ] Add further trainer game actions only when native APIs and co-op authority are verified ([source and instructions](WMR_TRAINER_HOT_RELOAD.md))
- [ ] Load one approved WMR sample mod in a rollback-safe Data Center test
- [ ] Integrate Steamworks ISteamUGC subscriber/installed state, callbacks and hash-bound update workflow
- [ ] Add one-time WMR installer, in-game mod browser and enable/disable UI
- [ ] Build stable game service wrappers only for verified Data Center methods, with version diagnostics
- [ ] If justified, replace the native MelonLoader bootstrap with our own version-pinned Data Center-specific bootstrap while retaining compatibility

**No unsolicited Workshop DLL execution.** In-process C# mods are full-trust;
manifest capability declarations are not OS permissions.

No estimated completion dates: game integration cannot be validated in this environment.
