# WMR Studio ↔ Data Center — première intégration en jeu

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
