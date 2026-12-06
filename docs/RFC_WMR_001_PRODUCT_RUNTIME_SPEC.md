# RFC WMR-001 — Fonctionnement cible de Waseku Mod Runtime

**État : architecture Launcher + Hub validée par l'utilisateur le 6 décembre 2026 ; prototype source en cours. Aucun build ni test WMR dans le jeu n'a encore confirmé cette architecture.**

Ce document définit le comportement produit et l'architecture souhaitée de
**Waseku Mod Runtime (WMR)** pour **Data Center de Waseku (Steam AppID 4170200)**.
Il ne constitue pas une preuve d'implémentation. Les prototypes WMR créés
les 5–6 décembre sont encore à compiler et tester sous Windows. Le bootstrap
MelonLoader adapté à Unity 6000.6/IL2CPP metadata 108 et AtlasProbe sont,
eux, déjà validés en jeu.

## 1. Contrat produit

WMR doit être **un gestionnaire unique pour plusieurs formats de mods**,
avec installation du runtime une seule fois, compatibilité avec les
`MelonMod` et `MelonPlugin` existants, et nouveaux mods WMR plus faciles
à développer. Son interface doit fonctionner *dans le jeu*, avec un petit
composant de préparation avant lancement lorsqu'un mod exige un chargement
précoce.

**Objectifs vérifiables :**

- Aucun glisser-déposer manuel de DLL pour chaque abonnement Workshop.
- Installer/activer/désactiver/configurer/diagnostiquer un mod au même endroit.
- Supporter mods locaux, Workshop WMR, Workshop Melon et Melon déjà installés.
- Ne pas casser les plugins qui utilisent les callbacks précoces de MelonLoader.
- Faciliter la création de mods sans compilation *et* de mods C# avancés.
- Conserver sauvegardes et installation d'origine; proposer un mode sans mods
  et une restauration vérifiable.
- Limiter le chargement à Data Center; refuser un autre jeu/une autre version
  incompatible.

**Non-objectifs v1 :** recréer Steam Workshop, promettre 100% de compatibilité
avec n'importe quel vieux mod, exécuter des DLL tierces dans une sandbox
imaginaire, remplacer immédiatement toute la chaîne de chargement native,
permettre l'édition directe de sauvegardes ou automatiser la Designer Room.

## 2. Deux interfaces complémentaires

### WMR Launcher / Preflight (hors jeu, composant léger)

Le gestionnaire de **démarrage** prépare ce qui doit exister avant le
chargement du jeu :

- détecte installation, build, état du bootstrap et Steam si disponible;
- confronte les abonnements Steam aux dossiers réellement installés;
- vérifie signatures/hashes, dépendances, conflits et permissions demandées;
- prépare les anciens `MelonPlugin` et `MelonMod` approuvés dans
  `Plugins/` ou `Mods/` *avant* le scan initial de MelonLoader;
- vérifie le journal des fichiers WMR gérés et la possibilité de restauration;
- sait démarrer en **Safe Mode** : aucun mod Workshop exécuté;
- lance ensuite Data Center normalement via Steam.

Un lancement directement par Steam ne peut promettre ce préflight que
si l'installation unique de WMR intègre réellement son entrée de démarrage
à Steam; **cela reste à concevoir et à valider**. En attendant, une première
activation de plugin héritée peut imposer un redémarrage supplémentaire.

### WMR Hub (dans Data Center)

L'interface utilisateur du runtime comporte ces vues :

1. **Mes mods** : activé, désactivé, incompatible, erreur, redémarrage requis.
2. **Workshop** : éléments abonnés/présents, état téléchargement, mises à jour.
3. **Profils** : ensembles de mods globaux ou associés à une partie.
4. **Paramètres** : options par mod avec validation et valeurs par défaut.
5. **Développeur** : logs, événements, performances, exceptions, objets
   autorisés par l'API, outils de test et rechargement à chaud éligible.
6. **Diagnostic / Safe Mode** : dernier lancement, mod en échec, conflit,
   restauration et export d'un rapport privé.

L'overlay doit pouvoir être fermé rapidement et ne doit pas obliger les
joueurs à afficher une console durant une partie. Raccourci configurable
(proposition : Ctrl+F10, sous réserve d'absence de conflit).

## 3. Moteurs de compatibilité

| Famille | Mode d'exécution cible | Redémarrage |
| --- | --- | --- |
| MelonPlugin existant | MelonLoader en **phase Plugins** (préparé par preflight) | Oui |
| MelonMod existant | MelonLoader en **phase Mods** (préparé par preflight) | Oui par défaut |
| DLL déjà installée dans Plugins/Mods | Ne pas relancer/doubler; référencer dans le Hub | Géré par MelonLoader |
| WMR Managed C# | IWmrMod et API WMR; assembly approuvé, lu dans le dossier Workshop | Oui par défaut pour mises à jour DLL |
| WMR Events / Data | JSON déclaratif, interprété et validé par WMR | Hot reload pour contenu sans code, si cohérent |
| WMR Assets | Packs de ressources contrôlés et versionnés | Selon ressources, phase ultérieure |

Le *Legacy Bridge* doit détecter MelonInfo, version, dépendances, type
plugin/mod, compatibilité et doublons. Il doit préserver l'ordre de
chargement original, ne pas redéfinir naïvement les callbacks Melon, et ne
jamais exécuter une DLL dans son processus d'inspection.

**Important :** un MelonPlugin chargé après la phase Plugins est trop tardif.
Une solution fondée seulement sur `Wmr.Host.OnInitializeMelon` n'offre pas
la compatibilité complète. La bonne solution exige un preflight ou un
bootstrap suffisamment précoce; aucune affirmation « 100% compatible »
avant test concret sur mods réels.

## 4. Format des nouveaux mods

### Manifeste commun `wmr.mod.json`

Métadonnées proposées :

- `id` unique, `name`, `author`, `version` (SemVer);
- `format` / `runtime_api` et `game_build_range`;
- `entry_data` ou `entry_assembly` (ou entrée de pack de ressources);
- `dependencies`, `optional_dependencies`, `conflicts`;
- `load_phase`, `capabilities`, `settings_schema`;
- `workshop_id` attribué par Steam, si disponible.

Pour le moment, `wmr.mod.v1` et `wmr.events.v1` ont deux schémas stricts
dans le code source. Le manifeste riche ci-dessus est une **cible v2**,
pas une compatibilité déjà implémentée.

### WMR Data / Event (sans compilation)

Premier niveau : deux JSON, événements `on_load`, `on_scene_loaded`,
`on_interval`, et logs limités — **déjà présent en prototype**.

Niveau suivant (proposition) : règles typées `quand → conditions → action`
avec une liste explicite d'événements et d'actions autorisées. Pas d'`eval`,
de code arbitraire ou de méthode IL2CPP appelée par son nom. Des actions
telles que notifications, panneaux UI, changements de paramètres,
catalogues ou éléments décoratifs pourront être ajoutées **une par une**
après tests. Les actions modifiant le monde exigeront un adaptateur de
jeu vérifié et des contrôles supplémentaires.

### WMR Managed (C#)

Le créateur référence seulement `Wmr.SDK` et implémente `IWmrMod`.
Il reçoit `IWmrContext`, les événements typés, l'accès à des services
WMR sous contrôle et au `Debug(...)`, sans devoir manipuler
`GameAssembly.dll` ou l'IL2CPP brut pour les fonctions couvertes.

Les DLL C# / Melon restent du **code natif de confiance du point de vue du
système** : les `capabilities` déclarées n'empêchent pas ce code d'accéder
à l'OS. Une vraie séparation de privilèges nécessite un processus isolé ou
un moteur de script réellement sandboxé, et n'est pas revendiquée en v1.

## 5. SDK Data Center

Le SDK expose des services **stables et versionnés**, pas directement les
classes internes du jeu :

- `Game.State` : jeu, scènes, disponibilité, build;
- `Game.Racks` : lecture des racks/emplacements observables;
- `Game.Inventory` : lecture du matériel et des inventaires;
- `Game.Network` : réseau, interfaces, câblage;
- `Game.SAN` : HBA, switches SAN, stockage;
- `Game.UI` : notifications, panneaux, contrôles;
- `Game.Events` : abonnements aux événements documentés.

Les écritures/actions de jeu (poser, retirer, connecter) restent
**désactivées tant que les API natives, les préconditions, le rôle de
l'hôte multijoueur et la persistance ne sont pas prouvés**. Les identifiants
historiques de pads ne sont pas des UID vérifiés. La **Designer Room**
reste protégée et hors périmètre de l'automatisation WMR.

Un adaptateur séparé par famille de builds du jeu doit détecter les
changements de signatures et désactiver proprement les fonctionnalités
non compatibles au lieu de planter.

## 6. Workshop, mises à jour et gestion des mods

**Source de vérité : Steamworks**, lorsque l'accès est vérifié :

- `GetSubscribedItems` : abonnements réels;
- `GetItemState` : installé, téléchargement, mise à jour nécessaire;
- `GetItemInstallInfo` : emplacement du contenu sur disque;
- callbacks d'installation/téléchargement : rafraîchir le catalogue.

Une simple présence dans `steamapps/workshop/content` n'est **pas**
une preuve d'abonnement. Mode hors ligne : état cache explicitement indiqué,
sans convertir un élément obsolète en abonnement actif.

Workflow : `subscribed → downloaded → inspected → compatible →
approved → staged/loaded`. Un abonnement **n'est pas automatiquement**
une approbation d'exécution de code complet.

- Packs déclaratifs validés : mise à jour automatique possible si
  l'interface et les actions demandées restent autorisées.
- DLLs et anciens Melon : validation explicite initiale. En cas de
  changement de binaire ou de permissions, avis préalable et nouvelle
  approbation par défaut; une option de confiance étendue pourrait être
  ajoutée, mais seulement avec avertissement clair.
- Dépendances : résolution versionnée, graphe acyclique, ordre reproductible.
- Conflits : nom d'assembly identique, version incompatible, hooks connus,
  ressources concurrentes; refuser l'ambiguïté au lieu de doubler le chargement.
- Désabonnement : retirer/désactiver uniquement les fichiers gérés par WMR,
  jamais supprimer les fichiers utilisateur sans consentement.

## 7. Cycle de vie

1. **PRECHECK** : installer / launcher vérifie le jeu, profil et contenus.
2. **LEGACY_PLUGIN_PHASE** : MelonLoader charge les plugins approuvés en
   conservant leur phase précoce.
3. **LEGACY_MOD_PHASE** : MelonLoader charge les mods, ainsi que l'hôte WMR
   installé une fois.
4. **WMR_READY** : registre WMR, services, extensions managées et packs
   déclaratifs initialisés.
5. **SCENE_READY / WORLD_READY** : événements envoyés aux mods compatibles.
6. **RUNNING** : distribution événementielle, tâches limitées, diagnostics.
7. **SHUTDOWN** : sauvegarde des seuls paramètres WMR et nettoyage contrôlé.

**Modèle d'exécution :** callbacks Unity sur thread principal par défaut;
travail coûteux en tâches de fond uniquement lorsque les API le permettent,
retour sur main thread pour tout objet Unity. Mesure des durées des callbacks,
file d'événements bornée, pas de réentrance non contrôlée.

## 8. Débogage pour créateurs

Le WMR Developer Center cible :

- console avec niveaux et filtres par mod, fichier, catégorie et session;
- exceptions avec stack trace, identifiant du callback et version du mod;
- `Debug(label,value)`, inspection des paramètres et événements typés;
- compteur d'événements, temps CPU par callback, avertissement de spam;
- recharge du JSON/config/ressources **sans exécuter de nouveau code**;
- C# et Melon : mod signalé « redémarrage requis » sauf recharge prouvée;
- bouton « copier le rapport » avec masquage de chemins privés/identifiants;
- mode développeur séparé du mode joueur;
- affichage clair des erreurs de chargement, de compatibilité, de manifeste
  et de dépendances.

Les exceptions d'un callback peuvent être capturées et désactiver le mod;
un code malveillant qui bloque le thread ou un crash natif ne peut pas être
magiquement isolé par un gestionnaire in-process.

## 9. Profil, sécurité, pannes

- Un profil global + profils par partie; avertir si une sauvegarde a été
  créée avec un ensemble de mods différent. Les sauvegardes du jeu ne
  sont pas éditées par le noyau WMR.
- Fichiers WMR versionnés, écritures transactionnelles et journal pour
  staging/restauration; données de configuration utilisateur séparées.
- Marqueur de démarrage incomplet, Safe Mode au démarrage suivant et
  désactivation du dernier mod suspect après examen.
- Aucun upload automatique de logs, de sauvegardes ou de chemins personnels.
- En coop : signaler incompatibilités d'ensembles de mods et réserver les
  actions qui affectent le monde à l'autorité effective du jeu; impossible
  de garantir la synchronisation sans hooks multijoueurs vérifiés.
- La désactivation d'un mod peut nécessiter un redémarrage : l'interface
  doit le dire explicitement.

## 10. Séquence de livraison (critères de réussite)

**M0 — Définition** : valider cette RFC; figer phases, formats et UX cible.

**M1 — Compilation propre** : tous tests Python; compiler Wmr.SDK,
Wmr.Host avec IMGUI, Wmr.LegacyInspector, exemples; zéro installation du
jeu pendant ces tests.

**M2 — Hôte seul** : démarrer Data Center avec WMR installé réversiblement,
zéro mod approuvé; overlay ouvre et se ferme, aucune altération de sauvegarde,
fermeture normale, suppression propre.

**M3 — Premier vrai mod facile** : EventPack no-code s'abonne/est activé
sur une fixture locale contrôlée, affiche logs, supporte hot reload
seulement des données validées.

**M4 — Héritage** : un vrai MelonMod et un vrai MelonPlugin approuvés;
confirmer chacun dans la bonne phase, absence de doublons et restauration
des dossiers gérés par WMR.

**M5 — Distribution** : intégration Steamworks réelle, compatibilité,
profils, activation, dépendances, UI, installateur unique.

**M6 — SDK gameplay** : adapter services read-only vérifiés (racks, réseau,
SAN), tests de changement de version et de coop; actions d'écriture
uniquement après tests de sûreté dédiés.

**M7 — Bootstrap indépendant** : décision séparée fondée sur résultats
réels et coût de maintenance. L'indépendance native ne doit pas faire
régresser les anciens Melon.

## 11. Addendum validé : Trainer et chargement à chaud

L'utilisateur demande également un Trainer **intégré** à WMR et la possibilité de
charger nos mods WMR sans redémarrer. Le code source comprend désormais un
Launcher Tkinter, un Hub en jeu avec onglets Mes mods/Trainer/Developer,
des mod assemblies dans des AssemblyLoadContext *collectible*, un
callback optionnel IWmrHotReloadable.OnUnload, et un hot reload atomique
des packs événementiels JSON approuvés. Les mods locaux peuvent être
synchronisés dans UserData/Wmr/DevMods sans publication Steam.

Le Trainer initial ne lit que les performances (FPS/frame time) et expose,
après confirmation manuelle d'une session solo, les vitesses Unity 0,5x/1x/2x
avec restauration sur scène/fermeture. **Aucune détection automatique
fiable du multijoueur n'est encore intégrée.** L'argent, les racks,
l'inventaire, la téléportation et la Designer Room ne sont pas modifiés.
Aucun hot reload des anciens MelonPlugins n'est promis : leur phase
d'initialisation nécessite un redémarrage.

La désinstallation et le Safe Mode sont limités aux fichiers et
mods gérés par WMR. Ces fonctionnalités restent à valider sous Windows
et dans le jeu avant toute diffusion. Documentation :
[WMR Trainer et Hot Reload](WMR_TRAINER_HOT_RELOAD.md).

## 12. Décisions encore ouvertes

1. UX d'entrée : **launcher léger + hub en jeu** (proposition) ou
   uniquement hook dans le jeu, au prix d'un second démarrage parfois
   nécessaire pour les plugins Melon.
2. Mods exécutables : consentement par nouvelle version binaire (défaut)
   ou politique optionnelle de confiance par éditeur avec fortes garanties.
3. Priorité créateur après EventPack : développer d'abord un éditeur
   visuel de règles ou étoffer le SDK C# Data Center.

**Proposition par défaut :** launcher léger + Hub intégré; consentement
pour tout nouveau code/risque; puis SDK Data Center read-only et éditeur
de règles typées. Ne pas implémenter un second loader natif tant que ces
flux n'ont pas passé leurs tests.
