# WMR Studio — migration C++20 + WinUI 3

**6 décembre 2026 · première implémentation native, pas encore validée sous Windows.**

## État de départ vérifié

Le 6 décembre, l'utilisateur a confirmé **325 tests Python OK**, ainsi que des builds Windows
réussis de Wmr.SDK, Wmr.Host, Wmr.LegacyInspector et HelloMod (.NET 6, avec avertissements
normaux de fin de support de net6.0). L'installation MelonLoader réversible fonctionne;
le préflight a montré **wmr_host_installed=false**, aucun mod approuvé et aucune sauvegarde
modifiée. Ces succès concernent l'ancien code, **pas encore le nouvel exécutable C++**.

## Architecture native adoptée

```text
WMR-Studio.exe                   C++/WinRT, WinUI 3, Windows App SDK 2.7
  |
  +-- wmr_core.lib              C++20, validation, manifests, approbation
  |     +-- Win32 BCrypt SHA-256
  |     +-- nlohmann/json 3.12.0 (archive et hash épinglés)
  |     +-- Workshop et DevMods, Safe Mode, lecture atlas
  |
  +-- wmr-native.exe            CLI C++20, sans Python
  |
  +-- Wmr.Host.dll              C#/.NET 6 existant, Unity IL2CPP
        +-- MelonLoader 0.7.3 adapté (bootstrap vérifié)
        +-- Mods Melon hérités / WMR Managed / WMR Events
```

Le runtime dans le jeu reste en C# : il communique avec notre bootstrap MelonLoader
et les objets Unity IL2CPP. Nous **ne remplaçons pas un hôte C# fonctionnel par du C++
simplement pour changer de langage**. En revanche, la nouvelle application Windows et le
cœur de gestion des packages ne dépendent plus de Python.

### Compléments de la première itération

La version précédente comportait **neuf pages** (nouvelle page `Profils & Coop`). Le moteur C++ implémente aussi `ExportProfile`, `CompareProfiles` et `DiagnoseStartup` : export local avec `workshop_root` masqué, comparaison versions/empreintes et compteurs prudents d'erreurs WMR. Ces fonctionnalités ne vérifient ni les vieux mods Melon ni l'état réel du multijoueur.

CLI supplémentaire (après compilation) :

```powershell
$cli = '.\\native\\out\\x64\\Release\\wmr-native.exe'
$game = 'D:\\SteamLibrary\\steamapps\\common\\Data Center'
& $cli profile-export --game-dir $game --out '.\\output\\mon-profil-wmr.json'
& $cli profile-compare --left '.\\output\\mon-profil-wmr.json' --right '.\\output\\profil-ami.json'
& $cli crash-check --game-dir $game
```

L'export de profil **ne se réimporte pas comme verrou d'approbation**. Il sert aux comparaisons uniquement. La comparaison de profils ne garantit pas la compatibilité coop.

## UI WinUI 3

L'interface native est construite en C++/WinRT avec des contrôles WinUI 3, une
palette sombre inspirée de Fluent, des cartes d'état, une barre latérale et dix pages.

| Page | État actuel |
| --- | --- |
| Vue générale | Préflight Data Center / MelonLoader / WMR Host / Safe Mode |
| Mes mods | Scan local, affichage WMR, sélection et approbation des empreintes |
| Workshop | Découverte hors ligne, sans preuve d'abonnement Steamworks |
| Profils & Coop | Export masquant le chemin privé, comparaison hors ligne versions/hashes |
| Developer Center | Inventaire DLL dans Mods/Plugins et lecture locale de Latest.log |
| Trainer | Accès et explications du Trainer situé dans le Hub en jeu |
| Ultimate Builder | Résumé natif de l'atlas (1049 positions) en lecture seule |
| Paramètres | Chemins du jeu, Workshop ou DevMods, Atlas et Safe Mode explicite |
| À propos | Version, sécurité et limitations |
| Connexion au jeu | État du Host dans Data Center, heartbeat et demande de rechargement approuvé |

**Pas encore implémentés dans cette première fenêtre :** navigateur ISteamUGC connecté,
éditeur visuel Blueprint, éditeur complet de mods, profiler temps CPU par mod, publishers
Workshop, crash recovery, profils multi-sauvegardes, coop compatibility checker, API
Explorer dynamique, graph 3D de câblage, explorateur Unity live, véritables actions
Trainer game-state. Ces éléments resteront dans la roadmap, pas présentés comme terminés.

## Prérequis Windows

- Windows 11 / VS 2026 avec les charges de travail **Desktop development with C++**
  et **WinUI application development**.
- CMake récent avec générateur **Visual Studio 18 2026** (MSVC C++20).
- [Windows App SDK 2.7 stable](https://learn.microsoft.com/en-us/windows/apps/windows-app-sdk/downloads)
  en tant que runtime Windows pour l'application unpackaged.
- Microsoft WinApp CLI, le restaurateur officiel des headers/bibliothèques WinUI.
- Accès réseau la première fois, pour les paquets WinApp SDK et
  **nlohmann/json v3.12.0** téléchargé avec SHA-256 vérifié.
- Aucun GitHub Actions runner payant : tout est construit sur ton PC.

Installation de WinApp CLI si nécessaire :

```powershell
winget install --id Microsoft.WinAppCLI --exact --source winget
```

## Premier build — aucune installation dans Data Center

Depuis la racine du dépôt, après avoir fermé Data Center :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q

# 1. Construire et tester le cœur C++ sans WinUI
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Core

# 2. Restaurer les composants Microsoft et compiler WinUI 3
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
```

Si le build fonctionne, les deux programmes sont produits par CMake sous :

```text
native/out/x64/Release/wmr-native.exe
native/out/x64/Wmr.Studio/Release/WMR-Studio.exe
```

Commande de lancement prévue :

```powershell
& .\native\out\x64\Wmr.Studio\Release\WMR-Studio.exe
```

Le build et les tests **ne copient rien dans le jeu**. Le nouveau code C++/WinUI n'a pas encore été compilé sur le PC : si un problème apparaît, envoyer la première erreur du build. N'utilise pas
`Install-Wmr.ps1 -Mode Install` uniquement pour tester WinUI.

## Commandes C++ équivalentes aux anciens outils WMR Python

```powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
$workshop = 'D:\SteamLibrary\steamapps\workshop\content\4170200'
$cli = '.\native\out\x64\Release\wmr-native.exe'

& $cli version
& $cli preflight --game-dir $game --root $workshop
& $cli scan --root $workshop
& $cli legacy --game-dir $game

# Ne fait que lire le résultat géométrique hors du jeu
& $cli atlas --summary '.\output\atlas-v032\atlas_summary.json'
```

Pour approuver explicitement un mod WMR existant sans copier de DLL :

```powershell
& $cli approve --game-dir $game --root $workshop --items '1234567890' --accept-code-risk
```

Remplace l'ID d'exemple par celui d'un vrai package WMR. L'approbation modifie
**uniquement** `UserData/Wmr/enabled.json` (avec sauvegarde du verrou précédent)
et le WMR Host vérifie ensuite l'empreinte avant de charger le mod.

Pour synchroniser un mod local construit par tes soins, sans Steam :

```powershell
& $cli dev-sync --game-dir $game --item-id 1001 --manifest '.\runtime\examples\HelloWorld\wmr.mod.json' --payload '.\runtime\examples\HelloWorld\bin\Release\net6.0\HelloMod.dll'
& $cli scan --root "$game\UserData\Wmr\DevMods"
```

Le chargement à chaud reste effectué **dans le Hub WMR du jeu**, avec notre
mécanisme de hash et les limites de `IWmrHotReloadable.OnUnload()`.

Safe Mode WMR (pas un blocage de tous les anciens mods Melon) :

```powershell
& $cli safe-on --game-dir $game --confirm
& $cli safe-off --game-dir $game --confirm
```

## Stratégie de migration Python vers C++

| Ancien Python | Remplacement natif | Décision |
| --- | --- | --- |
| runtime/wmr_launcher.py | WMR-Studio.exe, Core::Preflight | Première version écrite |
| runtime/wmr_manager.py | Core::Scan, PreviewApproval, ApplyApproval | Première version écrite |
| runtime/wmr_events.py | Core::ValidateEvents | Première version écrite |
| runtime/wmr_dev.py | Core::SyncDeveloperPackage | Première version écrite |
| runtime/wmr_legacy.py | InspectExistingLegacy (fichiers seulement) | **Partiel** : classification PE et staging à migrer |
| mod/WasekuAtlasProbe/probe_session.py | CLI d'inspection native | **À migrer** : préserver le protocole et les captures |
| src/waseku_builder/*.py | Wmr.Builder C++ (NRBF, atlas, réseau, SAN, optimisation) | **À migrer** avec tests d'équivalence |
| compat/melonloader/*.py | Outils de bootstrap C++/PowerShell | **À migrer en dernier** : sources patchées et sécurité critiques |
| tests/test_*.py | CTest C++ natif | Nouveau socle natif ajouté ; garder la suite historique |

**Ne supprime pas les programmes Python avant équivalence fonctionnelle et tests de non-régression.**
La lecture NRBF est délicate et les patches metadata108 Unity sont liés à des versions
précises. Supprimer ces outils maintenant risquerait de détruire une fonctionnalité validée.

## Sécurité

- Aucun binaire Workshop non approuvé n'est exécuté par le scanner ou WinUI Studio.
- Le consentement d'exécuter des DLL est lié à leur SHA256 exact; toute mise à jour
  de binaire nécessite une nouvelle approbation.
- Aucune action sur le fichier GameAssembly.dll, les `.save`, la Designer Room,
  l'économie du jeu ou les racks.
- Les dossiers Workshop présents localement **ne prouvent pas** une souscription.
- L'inventaire Melon natif de cette version recense des noms de DLL, **pas encore**
  les types PE MelonMod/MelonPlugin. Le classificateur C# existant reste disponible.
- Les modules de gestion n'ont pas besoin de droits administrateur.

## Correctif du premier build Windows — MSVC C7692 (6 décembre 2026)

Le premier essai utilisateur a confirmé `winapp restore` (Windows App SDK 2.7.0)
et la configuration CMake sous VS 2026. La compilation a ensuite échoué dans
`Wmr.Core/src/DevSync.cpp` aux lignes 43/44, avec l'erreur `C7692`.
Le code comparait une empreinte de type `std::string` et directement
un objet `nlohmann::json`. Les deux comparaisons extraient désormais
explicitement la chaîne avec `get<std::string>()` et contrôlent son type.
Le test C++ de journal de possession corrompu et le test source Python ont
été ajoutés. **La compilation après ce correctif n'est pas encore confirmée**.

Commande de validation ciblée depuis la racine du dépôt :

```powershell
git pull origin main
pwsh -NoProfile -File .\\native\\Build-Native.ps1 -Mode Core
pwsh -NoProfile -File .\\native\\Build-Native.ps1 -Mode Studio
```

Si le compilateur révèle une erreur WinUI supplémentaire (masquée jusque-là
par l'échec du cœur natif), transmettre la **première erreur** et le
dernier récapitulatif du journal. Ne pas lancer l'installateur du Host pour
corriger une erreur du Studio : il s'agit de composants différents.

## Second essai Windows — le moteur natif est validé, WinUI seul restait bloqué

Journal utilisateur du 6 décembre 2026 à 16 h 15 : **338 tests Python PASS**,
`wmr_core.lib`, `wmr-native.exe` et `wmr-native-tests.exe` compilés,
`ctest` **1/1 PASS**, `winapp restore` et CMake WinUI 3 configurés.
Le build `-Mode Studio` a révélé des erreurs **C3779** lors des abonnements
`Button::Click` et `CheckBox::IsChecked/Checked/Unchecked`, ainsi que
**C2664** pour `std::wstring SafeError()` utilisé dans des API qui prennent
`winrt::hstring` et deux avertissements **C4002** (`GetCurrentTime`).

Corrections appliquées directement sur `main` :
- ajout de `winrt/Microsoft.UI.Xaml.Controls.Primitives.h`, où sont définis les membres consommés des contrôles WinUI ;
- retour `winrt::hstring` dans `SafeError()`, éliminant les conversions implicites ambiguës ;
- retrait de la macro Win32 `GetCurrentTime` avant d'inclure les en-têtes C++/WinRT ;
- test de non-régression source dans `tests/test_wmr_native_studio.py`.

**Le second build WinUI après ces changements n'est pas encore confirmé.**
Le cœur C++, lui, a bien été validé sur le PC Windows de l'utilisateur.

Pour réessayer uniquement le Studio (le Core a déjà réussi) :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\\native\\Build-Native.ps1 -Mode Studio
```

Si le script renvoie `[OK] WMR Studio WinUI 3`, ouvrir
`native/out/x64/Wmr.Studio/Release/WMR-Studio.exe` et vérifier la navigation.
Ne pas installer de nouveau Host dans Data Center à cette étape.

## Troisième essai Windows — C2338 sur l'Application C++/WinRT

Journal utilisateur du 6 décembre 2026 à 16 h 18 : **339 tests Python OK**.
Les projets `wmr_core`, `wmr-native` et `wmr-native-tests` compilent encore.
La compilation WinUI 3 ne signale plus C3779/C2664, mais échoue sur :

```text
error C2338: static assertion failed:
'C++/WinRT implementation types must not be final'
```

Cause : `StudioApp` héritait de `x::ApplicationT<StudioApp, ...>` tout
en étant déclaré `struct StudioApp final`. Le modèle d'implémentation
C++/WinRT interdit `final` sur ce type. Suppression de `final`,
ajout d'un test de non-régression dans `test_wmr_native_studio.py`.
**La compilation du Studio après ce correctif n'est pas encore confirmée.**

Reprendre sans réinstaller WinAppSDK, MelonLoader ou Data Center :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\\native\\Build-Native.ps1 -Mode Studio
```

En cas de succès, tester directement l'exécutable WinUI créé,
sans installer le WMR Host dans Data Center.

## Quatrième essai Windows — compilation WinUI réussie, visibilité à diagnostiquer

Journal utilisateur du 6 décembre 2026 à 16 h 26 : **340 tests Python réussis**,
build `-Mode Studio` entièrement réussi (`wmr_core.lib`, `wmr-native.exe`,
`wmr-native-tests.exe`, `WMR-Studio.exe`), et **CTest 1/1 PASS**.
`winapp restore` confirme le Runtime Windows App SDK 2.7 installé.
Les deux lancements de `WMR-Studio.exe` sont suivis immédiatement d'un
nouveau prompt PowerShell, sans erreur affichée.

**Attention : PowerShell ne patiente généralement pas lors du lancement d'un
exécutable graphique Windows.** L'apparition immédiate du prompt ne suffit
donc pas à affirmer que le programme a planté, ni qu'une fenêtre a été ouverte.
Il faut inspecter le processus et sa fenêtre (voir Microsoft PowerShell
`Start-Process` et le billet *Managing Processes in PowerShell*).

Changements en source :
- trace de démarrage locale `%LOCALAPPDATA%\\WMR\\Studio\\startup.log`
  avec PID, heure, initialisation COM, résultat de bootstrap SDK sous forme
  HRESULT, construction et activation de la fenêtre ;
- erreur WinRT explicite à l'initialisation, avec le code HRESULT ;
- `AppWindow.Resize` devient une étape esthétique non bloquante ;
- nouveau diagnostic Windows PowerShell, `native/Diagnose-Studio.ps1`,
  qui vérifie les instances WMR existantes, `MainWindowHandle`, le code
  de sortie du processus et quelques événements Application correspondant
  à WMR (pas de suppression automatique de processus).

**Nouveau build de diagnostic (non validé sous MSVC au moment du commit) :**

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\\native\\Build-Native.ps1 -Mode Studio
pwsh -NoProfile -File .\\native\\Diagnose-Studio.ps1
```

Le script ne lance pas une nouvelle instance si WMR Studio fonctionne
déjà. Il laisse une instance fonctionnelle ouverte. Pour inspecter les
instances actuelles sans en lancer :

```powershell
pwsh -NoProfile -File .\\native\\Diagnose-Studio.ps1 -NoLaunch
```

Interprétation :
- **RUNNING** et `MainWindowHandle` non nul : la fenêtre existe ;
  vérifier Alt+Tab, la barre des tâches et les autres écrans.
- **RUNNING** avec fenêtre nulle : consulter la dernière étape dans
  `startup.log` ; WinUI peut être initialisé sans avoir encore activé
  de fenêtre.
- **EXITED** : le code `0x...` et le dernier jalon du log permettent de
  rechercher un démarrage interrompu.
- **Aucun `startup.log`** : un problème peut survenir avant l'entrée de
  `wWinMain` (par exemple une dépendance native), ou une ancienne version
  du binaire peut encore être utilisée.

Les journaux contiennent des données de diagnostic local seulement ; si tu
transmets un événement Windows, contrôle les chemins éventuels qu'il contient.
Ne pas installer le WMR Host dans Data Center uniquement pour tester WinUI.

## Cinquième essai Windows — démarrage et fenêtre WinUI 3 réellement confirmés

**Résultats utilisateur du 6 décembre 2026 à 16 h 43 :**
- **342 tests Python réussis**, suite de non-régression stable ;
- `Build-Native.ps1 -Mode Studio` a compilé le cœur, le CLI et
  `WMR-Studio.exe` sans erreur ;
- CTest `wmr-native-core` **1/1 PASS** ;
- au moins deux sessions de diagnostic Windows ont confirmé
  `RUNNING`, `Responding=True`, et un `MainWindowHandle` valide ;
- traces : `wWinMain.bootstrap.0x00000000`,
  `StudioApp.window-created`, `StudioApp.shell-built`,
  `StudioApp.dashboard-rendered`, puis **`StudioApp.window-activated`**.

**Conclusion vérifiée :** le programme WinUI 3 a démarré, est resté
réactif et a créé/activé sa fenêtre. Le retour immédiat au prompt
PowerShell était normal pour cet exécutable graphique ; il ne signifie
pas un crash. **L'apparence et l'interaction dans les neuf pages restent
à contrôler visuellement.** Le Host WMR en jeu reste non installé et
aucune sauvegarde Data Center n'a été modifiée.

### Amélioration suivante : instance unique et retour au premier plan

Dans le code C++ désormais publié, une deuxième exécution depuis le
**même chemin d'exécutable** réutilise la fenêtre WMR Studio existante :
mutex Win32 local à la session + nom lié au chemin de l'exécutable,
vérification de l'exécutable du processus cible, restauration de
fenêtre minimisée et tentative de mise au premier plan. Windows peut
refuser le focus ; dans ce cas, WMR clignote dans la barre des tâches.

**Cette modification n'a pas encore été recompilée/testée sur Windows.**
Les builds validés dans les logs concernent la version immédiatement
précédente. Validation sans installation dans le jeu :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\\native\\Build-Native.ps1 -Mode Studio
& .\\native\\out\\x64\\Wmr.Studio\\Release\\WMR-Studio.exe
```

Ouvrir ensuite **une deuxième fois** exactement le même exécutable :
la fenêtre existante doit être restaurée/mise en évidence sans créer
une deuxième instance persistante. L'interface de mods, le Developer
Center et l'atlas peuvent ensuite être essayés en **lecture seule**.

## Intégration Data Center — nouveau pont WMR v0.2 (source)

Le projet vient d'ajouter un **dixième onglet** WinUI 3 « Connexion au jeu »
avec affichage du PID du jeu, état vivant du WMR Host, nombre de mods C#
et de packs JSON, Safe Mode, état de l'overlay et dernier acquittement.

La nouvelle API C++ vérifie le processus Data Center.exe réel et la
fraîcheur de l'état JSON avant de considérer le Host connecté. Un clic
explicite peut demander au Host un hot reload des mods **déjà approuvés**.
Le Host consomme cette demande sur son thread Unity, sans accéder au
Trainer ni aux sauvegardes. Le SDK/Host C# et la compilation WinUI
**après l'ajout du pont** restent à valider sur Windows.

Suivre la [procédure d'installation, test zéro mod, hot reload EventPack
et restauration](WMR_DATA_CENTER_INTEGRATION.md). Le Host ne peut pas
être installé depuis cet environnement : la phase d'installation doit être
réalisée localement après lecture du Preview.

## Prochaine validation

1. Tests CTest `wmr-native-tests` et compilation CMake MSVC.
2. Exécution de `wmr-native preflight` et `scan`, comparée à l'ancien Python.
3. Démarrage de WMR-Studio.exe, navigation, lecture Atlas et inventaire sans installation.
4. Test des approbations sur fixture locale, puis intégration progressive du Host C#.
5. Priorité suivante : WinUI 3 mod browser connecté Steamworks, PE inspector C++,
   migration de l'AtlasProbe CLI et de l'Ultimate Builder Python.

Sources de référence : [WinApp CLI sample C++ WinUI 3](https://github.com/microsoft/WinAppCli/tree/main/samples/cpp-app-winui), [Windows App SDK 2.7](https://learn.microsoft.com/en-us/windows/apps/windows-app-sdk/downloads), [C++/WinRT](https://learn.microsoft.com/en-us/windows/uwp/cpp-and-winrt-apis/).
