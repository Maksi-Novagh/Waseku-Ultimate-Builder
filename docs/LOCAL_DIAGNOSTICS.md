# Local installation diagnostic (safe, read-only)

We have **not** yet confirmed that MelonLoader can be compiled and safely injected into Data Center beta 1.1.99 on a user's machine.

The Python diagnostic below is a first step. It examines the **file layout only**; it does not execute the game, launch Steam, inject a DLL, parse saves or deserialize untrusted .NET objects.

## Windows instructions

In PowerShell, from a current clone of this repository:

```powershell
git pull origin main
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli inspect-install --game-dir "C:\Program Files (x86)\Steam\steamapps\common\Data Center"
```

Replace the example directory with the actual game folder if Steam uses a different library drive.

The output includes:
- Unity executable and data-folder **names** (not full installation paths)
- Candidate scripting backend: IL2CPP, Mono or unknown
- Candidate Unity version when embedded in globalgamemanagers
- Presence/absence of relevant files and MelonLoader folders
- Warnings if the installation layout is ambiguous

## Privacy

The JSON is suitable to share **after reviewing it**. It intentionally excludes:
- absolute folder paths and Windows usernames
- save slots, client records and Steam Cloud metadata
- Player.log and error logs
- executable bytes and third-party DLLs

The tool is only a layout probe; it does not establish whether a runtime mod would be safe or compatible.

## Next step

When the results confirm the backend and version, determine whether a matching MelonLoader/UnityExplorer build exists. Keep runtime tools isolated from the main save and run one limited read-only test before attempting game-side placement.

Never load the old 33-rack edited save that previously caused a freeze.
