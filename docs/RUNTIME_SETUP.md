# Runtime compatibility check: Data Center beta 1.1.99

## Verified from a player's installation on 2026-12-03

- Game directory (local to the player): Steam library on drive D. The repository does not store individual install paths.
- Unity version candidate: **6000.6.10f1**
- Scripting backend: **IL2CPP**
- GameAssembly.dll: present
- global-metadata.dat: present
- MelonLoader: not installed when baseline inspection was recorded
- Baseline offline test suite: **14/14 passed on Windows**; this does not establish any runtime mod compatibility.

A third-party Data Center UnityExplorer fork lists testing on Unity **6000.4.12f1** with MelonLoader **0.7.3**. The official MelonLoader v0.7.3 release includes fixes for Unity 6000+; **compatibility with 6000.6.10f1 has not been demonstrated**.

Sources:
- https://github.com/LavaGang/MelonLoader/releases/tag/v0.7.3
- https://github.com/LavaGang/MelonLoader
- https://github.com/BloddyMichi/Unity-Explorer-

## Stage 1 — Establish a pristine game baseline

1. Close the game.
2. Keep copies of your existing .save/.meta files **outside** the Steam-synced save folder. Never use the earlier edited 33-rack save that caused a load hang.
3. Verify that the original game starts, can load a normal game-created save, and closes cleanly.
4. Don't install UnityExplorer or our own experimental mod yet.

## Stage 2 — MelonLoader loader-only experiment (optional)

This changes your game installation, so only proceed with a backup and at your own risk.

1. Download MelonLoader **v0.7.3** from the official LavaGang GitHub release, not an unknown mirror.
2. Use the official installer and select your Data Center.exe in the actual game folder.
3. On first modded run, leave the game's \`Mods\` folder **empty**.
4. Attempt only startup/menu and clean exit on a test environment. If startup succeeds, **do not** load a modified .save.
5. The loader may generate files/logs and IL2CPP interop assemblies. This is expected, but does not indicate that our game-specific runtime mod works.

Official installation/uninstallation details: https://github.com/LavaGang/MelonLoader#how-to-use-the-installer

## Stage 3 — Diagnose logs WITHOUT sharing raw log content

From an up-to-date clone of this repository, in PowerShell:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli loader-status --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

The command prints only aggregate indicators, candidate versions and generic warnings. It does **not** export usernames, paths from logs, Steam IDs, save content or actual error lines. It also **does not claim the game has loaded successfully**: please report that separately.

If the loader is absent, \`log_found\` will be false, which is not an error by itself.

If the game crashes or freezes, do not install additional mods or edit a save. Use the official uninstall guide to restore the previous game startup behavior.

## Stage 4 — Only after loader startup works

Investigate the read-only UnityExplorer fork and/or compile a minimal, bounded scan module against the **player's local** interop DLLs. Never commit generated DLLs, game assemblies, private saves, or raw logs. Do not copy GPL-licensed fork code into this repository without complying with its license.

The next goal is to **inspect only** rack mount IDs in live scenes. No automatic placement, game-method invocation, or direct save modifications are approved by this stage.
