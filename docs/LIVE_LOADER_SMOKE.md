# First in-game MelonLoader runtime test

**2026-12-03. Experimental, manually initiated, reversible. No game save patching.**

Cpp2IL successfully parsed actual Data Center IL2CPP metadata 108 without output.
The next unknown is **runtime startup**, not another offline parse. The
new `live_loader_smoke.py` temporarily deploys the locally compiled MelonLoader
v0.7.3 stack into the actual game folder for a single Steam-launched test.

## Run on Windows PowerShell, from the repository root

Close Data Center first. The game must still be a Unity 6000.6.10f1 /
metadata 108 install. Do **not** copy any third-party DLLs manually.

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
py -3 .\compat\melonloader\live_loader_smoke.py prepare --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --live-test
```

If `prepare` returns `PASS`:

1. Launch **Data Center through Steam normally**. Do not delete the save.
2. Let it load or fail. Close it completely (including a stuck background process).
3. From the same PowerShell window:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
py -3 .\compat\melonloader\live_loader_smoke.py restore --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Send the sanitized JSON from `report` and describe what happened on screen.
The report reads only the last 256 KiB of `MelonLoader/Latest.log`,
retains the last 25 lines and up to 35 error lines, and redacts common
personal paths, emails and Steam IDs. Review the report before sharing.

### What changes in the game folder?

`prepare` moves any *preexisting* `version.dll`, `MelonLoader/`,
`Mods/`, `Plugins/`, `UserData/` and `UserLibs/` to
`<game>/.waseku-live-loader-backup/original/` using same-volume renames.
It then copies the pinned compiled managed/native distributions to
`MelonLoader/`, creates empty mod folders to avoid loading DS-InteropFix,
and copies the freshly built `version.dll` **last**. It does not patch
`GameAssembly.dll`, delete saves or access Steam Cloud.

`restore` deletes the test loader and test-created mod files and restores
the **preexisting** loader/mod folders from the rollback directory. Therefore,
do not add valuable new mods or user configuration while in the temporary
test environment. The game itself can still change its own save when played;
use a disposable game save if you want to avoid that.

The runner requires pinned Cpp2IL/build manifests, matching overlay paths
and an installed .NET 6 runtime. It rejects alternate `winhttp.dll` /
`winmm.dll` proxies rather than silently mixing several bootstraps.
The rollback directory is intentionally left in place after an interrupted
run; use `restore` before any second `prepare`. If restore reports a
failure, do **not** delete the backup directory manually.

A `PASS` from `prepare` means **copied for testing**, *not* that Unity
launched or the mod loader works. Success needs a real Steam launch and a
MelonLoader log. A missing log may indicate proxy/bootstrap failure; an
IL2CPP/Cpp2IL exception means startup got further and we can target that
component. In some Unity 6 games MelonLoader 0.7.3 has a documented
UnityPlayer/bootstrap load-order race; do not assume that is the cause
unless the real log indicates it.

No automatic racks or save writes are implemented by this test harness.


## Second runtime test: generic helper collision fix (2026-12-04)

First genuine Steam launch **reached MelonLoader 0.7.3 + Cpp2IL v108 + interop generation**. The first generated assembly integrity audit then refused a duplicated private nested type:
`Unity.Collections.HashSetExtensions+MethodInfoStoreGeneric_ExceptWith_...`.
The earlier "Game Not Found on RemoteAPI Host" message is informational; generation proceeds locally. Failed unstripping method counts are not the fatal error.

Root cause in the pinned `Il2CppInterop.Generator/Contexts/MethodRewriteContext.cs`: distinct overloads may receive the same sanitized `UnmangledNameWithSignature`. The current source creates the generated `NativeMethodInfoPtr_...` fields and `MethodInfoStoreGeneric_...` nested types using that name. Our local-only source patch now disambiguates these **generated helper names** when a collision is detected, preserving every real method. Package version increases to `1.6.0-waseku.2` so NuGet cannot reuse the previous compiled generator from its cache.

**Close the game and restore the old temporary test installation BEFORE rebuilding:**

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py restore --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\compat\melonloader\Build-Compat.ps1 -Mode Build
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build
py -3 .\compat\melonloader\live_loader_smoke.py prepare --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --live-test
```

If `prepare` says PASS, launch Data Center from Steam, close it, and collect
`live_loader_smoke.py report` as above; then run `restore`. Send the
report plus any compilation error. Stop at the first failing command rather
than mixing partially rebuilt components. Cpp2IL's previously tested pinned
executable is reused when its hash and plugin are unchanged.

**Not yet runtime-validated:** whether the rewritten helper names clear all
Unity 6 duplicate-type conflicts and allow MelonLoader to load mods.

## Follow-up diagnostic (2026-12-04): support module initialization

Real game evidence after the `1.6.0-waseku.2` generator fix:
- `Assembly Generation Successful!`
- `Loading Mods...`, `0 Mods loaded` (expected with the clean smoke)
- `[WARNING] [Il2CppInterop] Class::Init signatures have been exhausted, using a substitute!`
- `[ERROR] No Support Module Loaded!`

The `Class::Init` warning does **not** prove failure: Il2CppInterop can fall
back to a substitute and the same warning appears in working integrations.
The pinned MelonLoader v0.7.3 `SupportModule.Setup()` catches an exception
from loading or invoking `MelonLoader.Support.Main.Initialize` and emits
the exception with `MelonDebug.Error`, which is hidden when debug mode is off.
We must inspect the real exception before changing Unity native hooks or
removing support-module code.

The game is **already prepared** at this point. From a shell at the repo root,
with Data Center closed:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
py -3 .\compat\melonloader\live_loader_smoke.py debug --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Launch Data Center again **normally through Steam**, close it, then:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

The report includes `support_module_exception_detected` and up to 65
sanitized `support_module_exception_context` lines. Send the JSON result
after reviewing any private details. No rebuild or repeated interop generation
is needed for this diagnostic. Once the report is collected, restore the
existing loader backup using the `restore` command documented above. If you
already restored, run `prepare --live-test` again first.


## Native System.Object compatibility fix (2026-12-04)

The real Data Center debug log showed the precise failure:

```text
System.ArgumentException: Base class Il2CppSystem.Object is value type and can't be inherited from
at Il2CppInterop.Runtime.Injection.ClassInjector.RegisterTypeInIl2Cpp
at MelonLoader.Support.MonoEnumeratorWrapper.Register()
at MelonLoader.Support.Main.Initialize()
```

The pinned Il2CppInterop runtime's Unity-2023-era `Class_29_2.ValueType` access
reads `Il2CppClass.byval_arg/this_arg` bitfields. A false positive is
possible if Unity 6000.6 changed that layout. For Unity 6000+, the new
source patch asks the game's own `il2cpp_class_is_valuetype` export
instead of trusting stale bitfields; prior Unity versions preserve their
previous behavior. Before registering coroutine support, the patched
MelonLoader support module logs and checks the **native** class name,
namespace and value-type classification for `Il2CppSystem.Object`.
It refuses injection if native System.Object is missing or appears invalid.
This is not a blanket bypass of value-type or native ABI checks.

The change is packaged as `1.6.0-waseku.3` so rebuilds cannot reuse
the previous runtime DLL via the local NuGet feed. It needs a new Windows
build; it has **not** yet been validated against the running game.

**Testing, from repo root with Data Center closed:**

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py restore --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\compat\melonloader\Build-Compat.ps1 -Mode Build
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build
py -3 .\compat\melonloader\live_loader_smoke.py prepare --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --live-test
py -3 .\compat\melonloader\live_loader_smoke.py debug --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

On `PASS`, launch Data Center **from Steam**, then close it and run:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

The report exposes `native_corlib_probe`, `markers.support_module_loaded`
and any `support_module_exception_context`. Collect it **before**
restoring, then run `restore` after closing the game.

If native `System.Object` itself reports `valueType=True`, this indicates
an incorrect native class pointer or a deeper Unity runtime incompatibility,
not merely the outdated bitfield getter. Do not remove the identity guard
or attempt to inject into an invalid base.


## Unity 6000 enum-bitfield follow-up (2026-12-04)

The actual Windows rebuild using interop 1.6.0-waseku.3 completed and passed
219 local Python tests. Steam startup still reported:

- Native probe: `System.Object; valueType=False` (confirmed valid native class).
- `MonoEnumeratorWrapper.Register()` -> `Base class Il2CppSystem.Object is value type`.
- Support module never loaded.

The pinned injector's original test is **`baseClassPointer.ValueType || baseClassPointer.EnumType`** with a single error message for either condition. `ValueType` had already been corrected to native IL2CPP, but `EnumType` still read the old pre-Unity-6 `Il2CppClass` bitfield. **This is the next suspected cause, not yet proven.**

The next fix (`1.6.0-waseku.4`) uses the real
`il2cpp_class_is_enum` native export for Unity 6000+, retains the previous
behavior for older Unity releases, and adds `enumType` to the System.Object
identity probe. It does **not** disable `ClassInjector` validation.

With the game **closed** and the earlier temporary loader still installed:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py restore --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\compat\melonloader\Build-Compat.ps1 -Mode Build
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build
py -3 .\compat\melonloader\live_loader_smoke.py prepare --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --live-test
py -3 .\compat\melonloader\live_loader_smoke.py debug --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

On two PASS results, start normally from Steam, close and run:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Check whether the native corlib probe reports `enumType=False` and
`markers.support_module_loaded=true`. If it fails, send
`support_module_exception_context` and `native_corlib_probe` without
changing the next component blindly. Restore after copying the report.


## Complete Unity 6000.6 metadata108 native layout (2026-12-04)

Last **real Data Center** run of `1.6.0-waseku.4`:
`System.Object; valueType=False; enumType=False`, followed by
`Base class Il2CppSystem.Object is generic and can't be inherited from`.
This shows the old `Il2CppClass` bitfields/layout are not safe to use
for class injection. Changing a single bool at a time is not sufficient.

We found a separately tested Unity 6000.6 / IL2CPP-v108 compatibility patch
used by the Moon Sweeper Mahjong project. It defines exact Unity 6000.6
native class/assembly layouts and updates `ClassInjector` for Unity's
merged interface table. The other project reports a functioning class
injection and plugin in its own game; **this has not yet been verified in
Data Center 6000.6.10f1**.

Upstream source and attribution:
- [Moon Sweeper Mahjong compatibility documentation](https://github.com/itsRevela/Moon-Sweeper-Mahjong/blob/9693fee5b8c58880b312c48882c21469580a3ea2/docs/loader.md)
- [Pinned Il2CppInterop 6000.6 patch](https://github.com/itsRevela/Moon-Sweeper-Mahjong/blob/9693fee5b8c58880b312c48882c21469580a3ea2/patches/il2cppinterop-unity-6000.6.patch)
- Derived from Il2CppInterop (LGPL-3.0). The hosting project is GPLv3;
  preserve their licensing and credits if distributing modified binaries.

Our build script downloads that patch from a pinned commit, verifies its
Git blob checksum and an exact list of 5 permitted paths, then applies it
**only to the isolated local Il2CppInterop checkout**. No third-party game
files or patch content are added to the Waseku GitHub repo. A runtime
guard aborts `MonoEnumeratorWrapper` class injection unless the new
`NativeClassStructHandler_108_0` and
`NativeAssemblyStructHandler_108_0` were selected.

**Test** (PowerShell from the Waseku repo root; close Data Center first).
Capture build logs in TEMP to avoid scrolling through C# warnings:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py restore --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\compat\melonloader\Build-Compat.ps1 -Mode Build *> "$env:TEMP\waseku-compat-v5.log"
Get-Content "$env:TEMP\waseku-compat-v5.log" -Tail 18
pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Build *> "$env:TEMP\waseku-native-v5.log"
Get-Content "$env:TEMP\waseku-native-v5.log" -Tail 18
py -3 .\compat\melonloader\live_loader_smoke.py prepare --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --live-test
py -3 .\compat\melonloader\live_loader_smoke.py debug --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

**Stop at the first failure.** If the pinned external GitHub patch cannot
be downloaded or does not apply to the pinned source, send the fixed
`FAIL` reason from `Build-Compat`; do not install a partial build.

After two `PASS` values, launch Data Center from Steam, close it, then:

```powershell
py -3 .\compat\melonloader\live_loader_smoke.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Look for `markers.metadata108_layout_handler_selected=true` and
`markers.support_module_loaded=true`. Send the sanitized JSON and
describe game behavior. Restore the loader after collecting the report.
The game saves themselves are not touched by the deployment harness.
