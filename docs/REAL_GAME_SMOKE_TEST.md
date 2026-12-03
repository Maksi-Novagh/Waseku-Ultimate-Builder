# First genuine Data Center IL2CPP metadata 108 compatibility smoke test

**2026-12-03. Opt-in Windows test, NO-GO for installing the loader into Steam.**

The player's last test had **172/172 Python tests passing**, and every
read-only managed/native/export/dependency/virtual layout/import audit passed.
This makes a first check against real game files appropriate.

## Real game data, no game launch

The test runs our **already compiled, pinned Cpp2IL** on the game's existing
GameAssembly.dll and global-metadata.dat. The checked-in pinned Cpp2IL
Program.cs supports the three --force-* file/version arguments and
--low-memory-mode. Crucially, if no --output-as format is specified,
Cpp2IL initializes its IL2CPP data without generating DLL output.
A separate --output-to scratch folder is set as a precaution.

This is not a loader, Steam or game executable launch.

### Run in PowerShell, from the repo

Close Data Center. Leave the existing DS-InteropFix installed in the original
game, leave Steam save data alone, and do not install version.dll.

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
py -3 .\compat\melonloader\smoke_cpp2il108.py --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Change the --game-dir argument only if the Steam folder is in a different
location. The game folder must contain GameAssembly.dll and the game's
Data Center.exe and Data Center_Data directories.

The script:
- Verifies the pinned compiled Cpp2IL SHA256 and all three source pins.
- Reads only the metadata header and Unity version from game files before the
  test, and compares game file timestamps/sizes after the run.
- Rejects the attempt if Data Center is already running, the output scratch
  folder is nonempty, or the system disk has less than 512 MiB free.
- Runs Cpp2IL in low-memory mode with no output format, with stdin closed
  to avoid the upstream Press Enter prompt and a bounded timeout.
- Creates only a small empty work directory under LOCALAPPDATA, avoiding
  large game copies, NuGet restores, builds or new DLL dumps.
- Does not output raw Cpp2IL logs: they can contain private Windows paths.
  Only predefined non-sensitive result categories are printed.

## Reading the result

- PASS / cpp2il_initialized_real_metadata_108=true means **the modern
  Cpp2IL has actually parsed the game's IL2CPP metadata 108** in no-output
  mode. It is not proof MelonLoader's bootstrap or Unity hooks work.
- FAIL / UNSUPPORTED_METADATA_VERSION means Cpp2IL still rejected 108.
- FAIL / LIBCPP2IL_INITIALIZATION_EXCEPTION means the modern parser failed
  during initialization; full logs remain private.
- NOT_RUN means a precondition refused to execute (the report states why).

Even on PASS, runtime_loader_game_startup_verified=false,
melonloader_mods_without_DS_InteropFix_verified=false,
installation_approved=false and go_no_go_for_game_install=NO_GO.

## Next step

Only after a genuine metadata parse passes do we plan a controlled real
loader startup with a genuinely isolated Windows game/save profile. NTFS
hardlinks or junctions to the live Steam folder are **not copy-on-write**
and are not a safe way to isolate writable game files. No live Steam
installation or user saves should be changed for the initial test.
