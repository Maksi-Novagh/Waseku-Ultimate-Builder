# Blocking compatibility issue: Unity 6000.6 / IL2CPP metadata 108

**2026-12-03, actual Data Center beta 1.1.99 on Windows x64.**

## Reproduced by the user

MelonLoader **v0.7.3 Open-Beta** successfully starts its .NET bootstrap and loads the user's DS-InteropFix v1.0.0 plugin, but then runs Cpp2IL **2022.1.0-pre-release.21** with:

```text
Cpp2IL.Core.Exceptions.LibCpp2ILInitializationException
System.FormatException: Unsupported metadata version found! We support 23-106, got 108
```

**This is not a damaged game save.** The current bundled Cpp2IL version predates support for metadata 108.

## Independent upstream evidence

- https://github.com/BepInEx/BepInEx/issues/1428 — the identical `23-106, got 108` error on Unity 6000.6; modern Cpp2IL can parse 108, **but** upgrading it by itself can break AsmResolver / Il2CppInterop binary compatibility.
- https://github.com/BepInEx/Il2CppInterop/pull/297 — the AsmResolver 6.0.1 migration effort (opened 2026-11-27; not known to be merged).
- https://github.com/LavaGang/MelonLoader/issues/1203 — even once the v107 metadata generation succeeds, other Unity 6000.5 compatibility failures can remain.
- https://github.com/LavaGang/MelonLoader/issues/1159 — upstream Unity 6000.x compatibility tracking.
- https://github.com/LavaGang/MelonLoader/releases — official latest release found during research is 0.7.3; a 0.7.4 changelog entry in the source tree is *not proof of a release*.

## Current decision

**No supported, tested fix established for this exact Data Center build yet.**

Do not:
- change version 108 to 106 in `global-metadata.dat`;
- overwrite MelonLoader's Cpp2IL with a development executable without compatibility checks;
- mix unrelated Il2CppInterop, AsmResolver, Cpp2IL builds;
- load the previous experimental 33-rack save (known loading freeze);
- upload raw logs that reveal Windows paths or account information.

## Safe diagnosis / rollback

Keep backups of game-created saves. Stop the blocked Cpp2IL console. Use the official MelonLoader uninstaller if the game no longer launches without injection. The presence of DS-InteropFix is **not the source of the shown metadata parsing exception**; however, keep the first successful loader-only test free of optional plugins.

For a new local read-only preflight report, update the repo and run:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli inspect-install --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

The report reads only the first **eight bytes** of global-metadata.dat to identify the header version, with no executable loading or file modification. The command should indicate metadata 108 and a Cpp2IL compatibility warning for this particular game installation.

## Next development priorities

1. Monitor official loader/Cpp2IL/Il2CppInterop updates for a mutually compatible stack (not just one updated DLL).
2. Keep the offline atlas, rack optimizer and community wiki moving independently of runtime injection.
3. Once a compatible loader exists, start a clean, opt-in read-only scene inspection on a test environment, without DS-InteropFix/UnityExplorer initially.
