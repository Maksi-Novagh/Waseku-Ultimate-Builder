# WMR Studio ↔ Data Center — première intégration en jeu

> **7 décembre 2026 — Nouveau test prioritaire :** la [sonde MelonLoader WUB](WUB_GAME_INTEGRATION_PROBE.md) isole le premier chargement d'un MelonMod et la vérification d'un heartbeat en C++, sans confondre cela avec le Host WMR complet. Elle doit être compilée et testée sur un environnement Steam autorisé sans proxy tiers. La présence actuelle de winmm.dll continue à bloquer l'installation ; ne pas la contourner.


**6 décembre 2026 — prototype source v0.2. Non encore testé dans Data Center.**

## État réellement validé

L'utilisateur a confirmé 343 tests Python OK, build Visual Studio 2026 réussi de
`WMR-Studio.exe`, du cœur/CLI C++, CTest 1/1 PASS, Windows App SDK 2.7
initialisé et fenêtre WinUI 3 créée/activée. Le code WMR Host/.NET6 et son
SDK avaient également compilé avant ce nouveau pont.

**Ce qui reste à prouver** : le WMR Host installé sous `Mods/Wmr.Host` doit être
chargé par le MelonLoader adapté à Data Center; la nouvelle communication
Studio↔jeu doit fonctionner; l'overlay IMGUI doit pouvoir s'ouvrir; puis
un pack JSON de test peut être rechargé à chaud sans perturber le jeu.

## Comment la liaison fonctionne

```text
WMR-Studio.exe  (C++20 + WinUI 3; processus distinct)
    |
    +-- page Connexion au jeu
    +-- Wmr.Core::ReadGameBridgeStatus (lecture seule)
    |     vérifie un heartbeat < 7 secondes
    |     ET le PID dont l'exécutable est exactement Data Center.exe
    +-- Wmr.Core::RequestGameApprovedRefresh (clic + confirmation)
          | écrit une petite commande JSON atomique
          v
Data Center.exe (Unity IL2CPP + MelonLoader 0.7.3 adapté)
    |
    +-- Mods/Wmr.Host/{manifest.json,Wmr.Host.dll,Wmr.SDK.dll}
    +-- Wmr.Host.StudioBridge (C#/.NET 6 dans le jeu, OnUpdate)
          | 1 Hz, sans serveur HTTP ni injection mémoire
          |--> UserData/Wmr/Bridge/status.json
          <--  UserData/Wmr/Bridge/command.json
          |--> RefreshApprovedMods()
                lecture du verrou SHA-256 enabled.json
                refuse une DLL modifiée/non approuvée
```

Un fichier `status.json` présent ne prouve PAS la connexion : WMR Studio exige
également une empreinte temporelle récente et le PID du vrai processus
installé dans le dossier Data Center sélectionné. Les commandes acceptées
sont volontairement réduites à **refresh_approved_mods**, avec approbation
préalable. Le Trainer n'est pas pilotable depuis le pont; pas de modification
d'argent, de racks, de sauvegardes, de réseau ou de Designer Room.

Un `status.json` obsolète après un crash sera affiché comme **déconnecté**.
Le rafraîchissement est pour l'instant manuel via la page Connexion au jeu
ou la commande native, et non une synchronisation permanente de l'interface.

## Incident du 6 décembre 2026 à 17 h 04 — MelonLoader absent

Le nouvel essai du PC utilisateur confirme **352 tests Python OK**, build
natif C++/WinUI 3 entièrement réussi et **CTest 1/1 PASS**. Cependant :

- `Build-Wmr.ps1` échoue sur `REQUIRED_FILE_MISSING: MelonLoader.dll`.
- `Install-Wmr.ps1 -Mode Preview` échoue au même contrôle.
- **Conclusion limitée aux preuves** : le fichier
  `D:\SteamLibrary\steamapps\common\Data Center\MelonLoader\net6\MelonLoader.dll`
  manque à cet instant. Cela **ne prouve pas** un échec du WMR Host C# :
  il n'a pas été compilé dans cet essai.

MelonLoader était installé précédemment par l'outil expérimental
`compat/melonloader/live_loader_smoke.py prepare --live-test`. Sa commande
`restore` retire volontairement le loader temporaire et restaure les fichiers
précédents, y compris les dossiers `Mods/Plugins/UserData`. Une restauration
antérieure est **une explication possible, pas encore confirmée**.

### NE PAS installer le WMR Host à ce stade

Il faut **d'abord** connaître l'état de la sauvegarde réversible et de
l'espace de compilation. Depuis la racine du dépôt, ces commandes **ne
modifient aucun fichier du jeu** :

~~~powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\runtime\Test-WmrBootstrap.ps1 -GameDir $game
pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Preview -GameDir $game
& .\native\out\x64\Release\wmr-native.exe preflight --game-dir $game
~~~

**Interprétation du diagnostic :**

- `REVERSIBLE_LOADER_PRESENT` : vérifier le démarrage du jeu avant
  de construire/installer WMR Host.
- `LOADER_ABSENT_COMPILED_CANDIDATE_PRESENT` : fichiers de build trouvés,
  mais **provenance non encore validée** ; exécuter le préflight Python
  historique ci-dessous, sans `--live-test`.
- `LOADER_ABSENT_BUILD_CANDIDATE_UNCONFIRMED` : workspace absent ou
  incomplet ; retrouver/reconstruire les binaires adaptés avant tout déploiement.
- `INCOMPLETE_OR_CONFLICTING_LOADER_SESSION_REVIEW_MANUALLY` : **STOP**.
  Un dossier `.waseku-live-loader-backup` peut contenir des données d'origine
  précieuses ; **ne pas** faire de `prepare` ni de `restore` automatique
  sans analyser son état exact.

Si **et seulement si** aucune session réversible n'est en cours, aucun WMR
Host n'est installé, les artefacts compilés sont présents et le jeu
est fermé, vérifier leur authenticité/pinning sans changer les fichiers :

~~~powershell
py -3 .\compat\melonloader\live_loader_smoke.py preflight --game-dir $game
~~~

Un résultat `PINNED_LOADER_CANDIDATE_VERIFIED_READ_ONLY` est le prérequis
pour envisager la préparation manuelle. **Après examen des dossiers Mods et
UserData existants et sauvegarde des données importantes**, la seule commande
de déploiement historique reste :

~~~powershell
# OPT-IN : déplace les dossiers de bootstrap/mods/configuration vers
# .waseku-live-loader-backup/original avant de copier le loader compilé.
py -3 .\compat\melonloader\live_loader_smoke.py prepare --game-dir $game --live-test
~~~

Ceci est une **installation temporaire de MelonLoader dans le jeu**,
pas une simple vérification. Il faut ensuite lancer Data Center depuis
Steam et confirmer son bon démarrage avant de construire Wmr.Host.
Le bootstrap de Unity 6000.6/metadata108 exige nos binaires adaptés :
ne pas substituer une distribution MelonLoader générique non testée.

**Restauration :** ne jamais lancer directement
`live_loader_smoke.py restore` après avoir installé WMR Host. Le runner
d'origine supprime les dossiers temporaires `Mods/UserData` ; notre nouveau
garde-fou refuse toute restauration si `Mods/Wmr.Host` ou
`UserData/Wmr/host-install.json` existe. Fermer le jeu, effectuer d'abord
`Install-Wmr.ps1 -Mode Restore -GameDir $game` (restauration vérifiée par
hash), puis seulement envisager le restore du loader réversible.

### Après un bootstrap confirmé

Relancer `Build-Wmr.ps1` et `Install-Wmr.ps1 -Mode Preview`.
Le Host ne s'installe qu'après compilation .NET6 réussie et approbation
explicite via `-Mode Install -AcceptRisk`. Aucun fichier `.save` ou objet de
Designer Room n'est modifié par ce préflight.

## Correctifs du préflight du 6 décembre 2026 à 17 h 29

Après le premier diagnostic, la suite Python a exécuté **362 tests avec
1 erreur de test**, pas un échec démontré du Host WMR. Ce test cherchait
l'ancienne boucle de validation des fichiers de l'installateur, remplacée
par une liste `$required` dépendant de `Install` ou `Restore`.

Le second problème était réel : PowerShell possède une variable automatique
`$Host`, **en lecture seule et insensible à la casse**. L'affectation
`$host = OneFile ...` du nouveau diagnostic a provoqué une exception,
masquée sous `BOOTSTRAP_PREFLIGHT_READ_ERROR`. La variable a été renommée
`$wmrHostDllPresent` ; le message d'erreur renvoie désormais une phase, un
type d'exception et un numéro de ligne, sans publier le chemin privé.

Nous avons ajouté six tests d'intégration PowerShell sur des dossiers fictifs,
dans `tests/test_wmr_bootstrap_powershell.py` ; ils vérifient que le diagnostic
ne modifie aucun fichier. Ils s'exécutent avec `pwsh` sur Windows et sont
ignorés si PowerShell n'est pas installé. **Le prochain passage Windows doit
encore valider ces correctifs.**

Relancer ces vérifications non destructives :

~~~powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\runtime\Test-WmrBootstrap.ps1 -GameDir $game
pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Preview -GameDir $game
~~~

Si le diagnostic rapporte un candidat compilé et aucun conflit, la
**prochaine action est uniquement** la vérification de provenance (lecture
seule) : `py -3 .\compat\melonloader\live_loader_smoke.py preflight
--game-dir $game`. Ne pas lancer `prepare --live-test` ni
`Install-Wmr.ps1 -Mode Install` avant la vérification complète du bootstrap.

## Incident du 6 décembre 2026 à 17 h 50 — autre proxy chargé

Le préflight de provenance MelonLoader renvoie :

~~~json
{"result":"FAIL","reason":"OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW"}
~~~

Le contrôle historique `compat/melonloader/live_loader_smoke.py` bloque
**exactement** la présence d'un `winhttp.dll` ou `winmm.dll` à la racine
de Data Center. Le journal de l'utilisateur ne révèle pas lequel. Ces DLL
peuvent provenir d'un autre chargeur ou d'une installation antérieure ;
leur nom ne permet pas de confirmer leur origine ni leur dangerosité.

**Ne renommer, déplacer, écraser ou supprimer aucune de ces DLL pour forcer
le passage du préflight.** Ne pas lancer `prepare --live-test` ni
`Install-Wmr.ps1 -Mode Install` avant une analyse de compatibilité.

### Diagnostic en lecture seule

Le script `runtime/Test-WmrBootstrap.ps1` indique maintenant
`alternate_proxy_conflict=true`, `conflicting_proxy_names` et, pour chacun
des fichiers reconnus, taille, empreinte SHA-256, statut de signature
Authenticode et noms d'entreprise/produit **déclarés par le fichier**.
Une signature valide ne prouve pas automatiquement une compatibilité
avec notre MelonLoader ; un champ `CompanyName` peut être falsifié.

~~~powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\runtime\Test-WmrBootstrap.ps1 -GameDir $game
py -3 .\compat\melonloader\live_loader_smoke.py preflight --game-dir $game
& .\native\out\x64\Release\wmr-native.exe preflight --game-dir $game
~~~

Les deux préflights doivent refuser le chargement tant que le conflit
persiste ; celui de Python affiche le ou les noms exacts. Le CLI natif
n'utilise ses nouveaux champs qu'après une recompilation C++.

L'installateur Host en mode `Preview` signale également le conflit, mais
n'altère aucun fichier. Les vérifications sur les sauvegardes restent
inchangées. Les tests ajoutés utilisent exclusivement des fichiers
synthétiques ; **une compilation et des tests Windows de cette correction
sont encore nécessaires.**

### Prochain choix après identification

Comparer l'empreinte, la signature et l'éventuel historique d'installation
du proxy à la documentation du composant concerné. Si le propriétaire
n'est pas déterminé ou si le composant est nécessaire, préserver l'état
actuel et ne pas installer notre bootstrap concurrent. Une solution
d'intégration compatible devra être étudiée séparément ; **aucun contournement
automatique n'est activé**.

## Phase A — validation hors jeu (aucune installation)

Fermer Data Center, puis depuis la racine du dépôt :

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q

$game = 'D:\SteamLibrary\steamapps\common\Data Center'

pwsh -NoProfile -File .\runtime\Build-Wmr.ps1 -GameDir $game
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio

# Toutes ces commandes inspectent les fichiers : aucune installation du Host.
& .\native\out\x64\Release\wmr-native.exe preflight --game-dir $game
& .\native\out\x64\Release\wmr-native.exe game-bridge --game-dir $game
```

Avant l'installation du Host, la commande `game-bridge` doit indiquer
`connected=false`, `host_installed=false` et `status_reason=NO_HEARTBEAT`
(sauf si une installation WMR existe déjà).

## Phase B — Installer WMR Host une seule fois

**Cette phase est facultative et modifie uniquement le dossier Mods du jeu**.
Elle nécessite une installation MelonLoader déjà opérationnelle et restaurable
ainsi qu'un jeu complètement fermé. Préserver une sauvegarde de test et
vérifier le mécanisme de retour arrière avant de continuer.

```powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'

# 1. Préflight de l'installateur, sans écrire quoi que ce soit.
pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Preview -GameDir $game

# 2. SEULEMENT après avoir vérifié le Preview et les DLL compilées :
pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Install -GameDir $game -AcceptRisk
```

Le dossier `Mods/Wmr.Host/` comporte uniquement `Wmr.Host.dll`,
`Wmr.SDK.dll` et `manifest.json`. L'installateur refuse les réinstallations
ambiguës et journalise les empreintes des trois fichiers dans
`UserData/Wmr/host-install.json`. Il ne modifie ni les données Unity ni
la sauvegarde. Ce dossier est découvert par le MelonLoader compatible
si le chargement des sous-dossiers avec `manifest.json` reste activé.

**Ne pas installer de nouveaux mods Workshop à cette étape**. Commencer
avec aucun `UserData/Wmr/enabled.json` (ou avec un verrou approuvé vide).
Ne pas supprimer manuellement un verrou existant : l'inspecter d'abord
pour préserver toute approbation antérieure.

## Phase C — Premier démarrage avec zéro mod WMR

1. Lancer Data Center normalement depuis Steam, dans un environnement
   sans nouvelle DLL tierce approuvée.
2. Vérifier `MelonLoader/Latest.log` : la ligne attendue est
   `[WMR] Host ready; no approved mods. No Workshop DLL was executed.`
3. Ouvrir WMR Studio, puis la nouvelle page **Connexion au jeu**.
   Choisir **Actualiser l'état**. L'indicateur doit devenir « connecté »
   avec le PID réel du jeu, zéro mod C# et zéro pack JSON.
4. Le bouton `WMR: open Hub` doit apparaître dans l'interface du jeu.
   L'ouvrir et le refermer, puis quitter normalement.
5. Vérifier que le jeu se ferme, que les sauvegardes n'ont pas changé
   de façon imprévue et qu'aucune régression MelonLoader n'a été observée.

Équivalent CLI en lecture seule :

```powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
& .\native\out\x64\Release\wmr-native.exe game-bridge --game-dir $game
Get-Content -LiteralPath "$game\UserData\Wmr\Bridge\status.json"
```

Attendre un `connected=true` dans le CLI. Une simple présence de
`status.json` ne suffit pas. Si non connecté : vérifier le Host dans
`Latest.log`, les dossiers `Mods/Wmr.Host`, la date du heartbeat, et le
PID du processus Data Center.

## Phase D — Le premier hot reload (après validation de C)

Commencer avec le pack JSON **EventPack**, pas avec un DLL tiers :

```powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
$cli = '.\native\out\x64\Release\wmr-native.exe'

# 1. Développement local, sans publication Steam.
& $cli dev-sync --game-dir $game --item-id 1001 `
  --manifest '.\runtime\examples\EventPack\wmr.mod.json' `
  --payload '.\runtime\examples\EventPack\events.json'

# 2. Appropriation explicite du contenu, après l'avoir inspecté.
& $cli scan --root "$game\UserData\Wmr\DevMods"
& $cli approve --game-dir $game --root "$game\UserData\Wmr\DevMods" `
  --items 1001 --accept-code-risk

# 3. Pendant que Data Center fonctionne avec le Host connecté,
#    cliquer dans Studio : Connexion au jeu → Charger / recharger
#    les mods approuvés. Ou envoyer explicitement via CLI :
& $cli game-reload --game-dir $game --confirm

# 4. Vérifier l'acquittement :
& $cli game-bridge --game-dir $game
```

Un `request_id` ne signifie pas que le chargement a réussi : attendre
l'acquittement du Host et confirmer le nombre de packs JSON dans la
réponse et le journal MelonLoader. Les DLL C# exigent toujours un
hash approuvé exact. Les MelonPlugins hérités nécessitent un redémarrage.

## Revenir en arrière

Quitter Data Center, puis :

```powershell
$game = 'D:\SteamLibrary\steamapps\common\Data Center'
pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Restore -GameDir $game
```

La restauration refuse d'effacer des fichiers WMR modifiés ou inconnus.
Les packs DevMods et les approbations sont séparés : ne pas les supprimer
automatiquement. Les anciens Mods/Plugins Melon sont conservés.

## Limitations restantes

- Le pont ne couvre **que les nouveaux mods WMR**, pas les anciens plugins
  qui requièrent un démarrage précoce; ceux-ci utilisent toujours le
  préflight et le mécanisme natif MelonLoader.
- Pas encore de véritable ISteamUGC pour vérifier les abonnements.
- Pas d'installation automatique « un clic » depuis le Studio natif :
  le premier pilote utilise volontairement l'installateur restaurable.
- Le rechargement Managed C# utilise un `AssemblyLoadContext` coopératif;
  il ne peut pas forcer l'arrêt des threads ou des références d'un mod.
- Le Hub IMGUI, l'affichage WinUI et le nouveau pont demandent encore
  une validation fonctionnelle en jeu.
- **Les deux processus WMR-Studio visibles** dans le journal du
  6 décembre montrent que le contrôle d'instance unique n'est pas
  encore considéré comme fiable; fermer les anciennes fenêtres de Studio
  avant les pilotes afin d'éviter les commandes concurrentes.

Les résultats de compilation source et les tests hors ligne ne remplacent
pas cette première validation dans Data Center.
