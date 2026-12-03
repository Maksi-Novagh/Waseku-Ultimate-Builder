# Read-only comparison of Data Center game-created saves

**Status: offline diagnostic, not a save editor.** The command uses a bounded parser for the MS-NRBF subset observed in Data Center 1.1.99. It **does not execute .NET BinaryFormatter**, instantiate Unity objects, inject DLLs or write a .save/.meta file.

## Why this matters

The old handcrafted 33-rack save froze the game. A safer experiment is to let **Data Center itself** place one rack in an isolated test slot, then compare two untouched game-created save snapshots.

### Baseline checks (private files; already tested offline)

| Game-created sample comparison | Added racks | Removed | Moved |
| --- | ---: | ---: | ---: |
| Initial save -> game-created 32-rack save | 32 | 0 | 0 |
| 32 empty racks -> same 32 racks plus network/SAN equipment | 0 | 0 | 0 |

The second transition changes counts of servers, switches, routers, firewalls, patch panels, cables, SFP modules, storage boxes and SAN switches without adding another rack. This verifies that rack additions are distinguished from equipment additions on those **existing** saves. It does **not** show that our code can construct a rack.

## First genuine one-rack pilot procedure

1. If your game still fails to start because of MelonLoader 0.7.3's unsupported metadata 108, **restore a working vanilla installation using the official MelonLoader uninstall procedure first**. Do not mix Cpp2IL DLLs, modify `global-metadata.dat`, or use the known-broken 33-rack edited save.
2. Back up your game-created `.save` **and matching `.meta`** files outside the Steam-synced directory. Keep the primary save untouched.
3. Create or duplicate a **test-only slot using the game's own UI**. Save it, exit the game, and copy its `.save` to a private `before.save` file.
4. Reload the test slot normally. Place **one rack manually through the game UI** at a visible free **first-floor** mount. Save the game, exit it, and copy its `.save` to `after.save`. Take a screenshot of the location. Do not try second-floor guessed UIDs yet.
5. In your GitHub clone, compare the two file copies:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli compare-saves --before "D:\WasekuPrivate\snapshots\before.save" --after "D:\WasekuPrivate\snapshots\after.save" --out-dir ".\output\save-diff-private" --expect-added 1
Get-Content ".\output\save-diff-private\added_racks.csv"
```

6. The expected safe result is exactly one new rack UID with first-floor XYZ, no removals, no moves, and `single_added_rack_candidate=true`. If that isn't the result, stop and inspect before attempting any additional constructions. Then load the same test slot again and verify the rack persists: **this final reload check must be observed manually inside the game**.

## Outputs and privacy

- `save_rack_comparison.json`: SHA-256, file sizes, rack counts by zone, hardware counts, and explicit verification flags.
- `added_racks.csv`, `removed_racks.csv`: rack UID and XYZ only.
- `moved_racks.csv`: old/new XYZ for UID-stable rack objects.
- The tool intentionally omits player names, Steam IDs, client records, IPs, cables' endpoints and raw serialized objects.

The parser refuses files larger than 32 MiB, invalid MS-NRBF records, unexpected saves, inconsistent UID data, duplicate rack positions and non-finite coordinates. It only supports the known serializer subset. Failure may indicate a new game save format, not a corrupt save.

**Important distinction:** The UID in a game-created installed rack record does **not** reveal the IDs of unoccupied floor mount points. The existing unknown 224 F2 placements remain blocked; this utility does not solve MelonLoader compatibility.

Use only game-created test saves from your own game installation. Never commit private saves, `.meta`, third-party editor resources or generated personal data to this public repository.

## Test coverage

Ten synthetic NRBF tests cover one added rack, equipment-only changes, F2/DMZ classification, removed/moved racks, duplicate UIDs, invalid header, non-finite coordinates, a file-size limit, output privacy and no input writes. Baseline: **72 previously confirmed Windows tests**; this change adds 10 more (82 total, pending a new Windows run).
