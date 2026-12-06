# WMR Launcher, integrated Trainer and hot-loading

**Status: source prototype (December 6, 2026), not yet Windows-built or game-tested.**

## Implemented source components

- `runtime/wmr_launcher.py`: Tkinter GUI + preflight, Steam launch link, approved Workshop or DevMods package selection, WMR-only safe mode.
- `runtime/Install-Wmr.ps1`: reversible one-time host installer; Preview is read-only, Install requires explicit `-AcceptRisk`, Restore checks SHA256 ownership. Do not install before reviewing a successful Windows build.
- `runtime/Wmr.Host/DebugOverlay.cs`: three in-game tabs: My mods, Trainer and Developer; approved hot-reload button.
- `runtime/Wmr.Host/ManagedHotReload.cs`: collectible .NET AssemblyLoadContext for WMR C# DLLs; existing DLL must implement `IWmrHotReloadable.OnUnload` for replacement.
- `runtime/Wmr.Host/EventRuntime.cs`: validated JSON event packs replaced atomically when an explicitly approved file hash changes.
- `runtime/wmr_dev.py`: local DevMods package sync, no Steam upload or manual copying into MelonLoader Mods.
- `runtime/Wmr.Host/Trainer.cs`: FPS and frame-time diagnostics, manually acknowledged solo/offline-only reversible time scale (0.5x, 1x, 2x).

**No code is executed merely because a Workshop item was downloaded.** C# package changes require explicit reapproval of the new SHA256. Legacy MelonMods/Plugins still use their original early load phases and require a restart. ALC unloading is cooperative and may fail if a mod retains external references/threads.

## Trainer boundaries

The prototype currently has **no verified Data Center multiplayer-state detector**. The solo/offline confirmation is manual, not enforcement. Do not use time controls in cooperative gameplay. There are no money cheats, rack spawning, unlimited inventory, save edits, network/SAN exploits or Designer Room actions. Do not claim these features exist until their native API behavior is verified.

WMR Safe Mode blocks WMR managed/event packages and WMR trainer speed changes on the next launch. **It does not disable previously installed legacy MelonLoader mods and plugins**; that needs a separate preflight procedure.

## Validate without installing any DLL

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\runtime\Build-Wmr.ps1 -GameDir "D:\SteamLibrary\steamapps\common\Data Center"
pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Preview -GameDir "D:\SteamLibrary\steamapps\common\Data Center"
py -3 .\runtime\wmr_launcher.py preflight --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Close Data Center before Build-Wmr. The build, installer Preview and launcher Preflight are non-installing. Send build errors before any opt-in installation.

## Local developer hot-load sequence (AFTER zero-mod host runtime validation)

```powershell
$game = "D:\SteamLibrary\steamapps\common\Data Center"
py -3 .\runtime\wmr_dev.py --game-dir "$game" --manifest ".\runtime\examples\HelloWorld\wmr.mod.json" --payload ".\runtime\examples\HelloWorld\bin\Release\net6.0\HelloMod.dll" --item-id 1001
py -3 .\runtime\wmr_launcher.py approve --game-dir "$game" --workshop-root "$game\UserData\Wmr\DevMods" --items 1001 --accept-code-risk
```

Then open WMR Hub -> My mods -> Load/Hot reload approved WMR mods while Data Center is running. Update/compile again, re-sync and reapprove when the binary hash changes, then reload. The synced dev directory is managed/verified and can replace its own previous version without overwriting an unowned folder. Approval locks currently select **one source root** at a time (Workshop OR DevMods), not both.

To launch the standalone GUI: `py -3 .\runtime\wmr_launcher.py --game-dir "$game"`.

## Next steps

1. Validate Python regressions and fix Windows compiler issues (C# host/IMGUI/ALC).
2. Test reversible host install with zero mods, then the JSON event mod, then local HelloMod hot reload.
3. Implement Steamworks subscription truth, multi-source profiles, native offline-state verification and safe per-mod diagnostics.
4. Add Data Center trainer commands only after their side effects, save persistence and coop authority are tested.

The repository remains unofficial, and the WMR prototype has not been installed or executed in the user's game in this turn.
