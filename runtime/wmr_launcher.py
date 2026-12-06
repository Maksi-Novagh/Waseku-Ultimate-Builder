"""WMR Launcher v0.1: Tkinter frontend and preflight for Data Center.

Works without third-party Python packages. Does not install a native hook,
copy DLLs, modify saves, or verify Steam Workshop subscriptions. It writes
only explicit WMR approval and safe-mode files under UserData/Wmr.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
import uuid

from wmr_manager import APP_ID, WmrError, build_lock, discover


class LauncherError(ValueError):
    pass


def validate_game_dir(game: Path) -> Path:
    if game.is_symlink() or not game.is_dir():
        raise LauncherError("DATA_CENTER_GAME_DIR_MISSING_OR_UNSAFE")
    root = game.resolve(strict=True)
    exe = root / "Data Center.exe"
    if exe.is_symlink() or not exe.is_file():
        raise LauncherError("NOT_DATA_CENTER_GAME")
    return root


def get_wmr_dir(game: Path) -> Path:
    root = validate_game_dir(game)
    userdata = root / "UserData"
    if userdata.is_symlink() or not userdata.is_dir():
        raise LauncherError("USERDATA_MISSING_INSTALL_LOADER_FIRST")
    folder = userdata / "Wmr"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise LauncherError("UNSAFE_WMR_USERDATA")
    return folder


def _write_atomic(path: Path, text: str) -> None:
    if path.exists() and path.is_symlink():
        raise LauncherError("SYMLINK_DESTINATION_REFUSED")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + "-" + uuid.uuid4().hex + ".tmp")
    try:
        with temp.open("x", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def preflight(game: Path, workshop: Path | None = None) -> dict:
    root = validate_game_dir(game)
    state = {
        "category": "WMR_DATA_CENTER_PREFLIGHT",
        "game_executable_found": True,
        "melonloader_bootstrap_present": (root / "MelonLoader/net6/MelonLoader.dll").is_file(),
        "wmr_host_installed": (root / "Mods/Wmr.Host/Wmr.Host.dll").is_file(),
        "safe_mode": (root / "UserData/Wmr/safe-mode.flag").is_file(),
        "approved_lock_present": (root / "UserData/Wmr/enabled.json").is_file(),
        "steam_subscription_verified": False,
        "workshop_scanned": False,
        "workshop_wmr_candidates": 0,
        "legacy_plugins_may_remain_active": True,
        "game_save_changed": False,
    }
    if workshop is not None and workshop.is_dir():
        scanned = discover(workshop)
        state["workshop_scanned"] = True
        state["workshop_wmr_candidates"] = len(scanned["wmr_packages"])
        state["rejected_wmr_packages"] = len(scanned["rejected_wmr_packages"])
    state["can_boot_wmr"] = (
        state["melonloader_bootstrap_present"] and
        state["wmr_host_installed"] and not state["safe_mode"]
    )
    return state


def apply_approval(game: Path, workshop: Path,
                   items: list[str], consent: bool) -> dict:
    """Explicit local approval, not DLL installation or code execution."""
    if not consent:
        raise LauncherError("EXPLICIT_USER_APPROVAL_REQUIRED")
    root = validate_game_dir(game)
    inventory = discover(workshop)
    lock = build_lock(inventory, items, consent=True)
    folder = get_wmr_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "enabled.json"
    if target.is_symlink():
        raise LauncherError("APPROVAL_LOCK_SYMLINK_REFUSED")
    if target.exists():
        if target.stat().st_size > 65536:
            raise LauncherError("EXISTING_APPROVAL_LOCK_TOO_LARGE")
        # Preserve a history of user-approved prior lock files; never
        # overwrite one of the original backups.
        backup = folder / ("enabled-before-" + uuid.uuid4().hex + ".json")
        backup.write_bytes(target.read_bytes())
    _write_atomic(target, json.dumps(lock, indent=2, ensure_ascii=False) + "\n")
    return {
        "category": "WMR_APPROVAL_LOCK_UPDATED",
        "mod_count": len(lock["enabled"]),
        "full_trust_dll_approvals": sum(x["kind"] == "managed" for x in lock["enabled"]),
        "no_code_pack_approvals": sum(x["kind"] == "events" for x in lock["enabled"]),
        "action_in_running_game": "Click WMR Hub -> My mods -> Load/Hot reload approved WMR mods",
        "no_dlls_copied": True, "game_saves_changed": False,
        "note": "The lock update is an explicit consent to execute selected C# packages. Steam subscription still not verified."
    }


def set_safe_mode(game: Path, on: bool) -> dict:
    folder = get_wmr_dir(game)
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / "safe-mode.flag"
    if marker.is_symlink():
        raise LauncherError("SAFE_MODE_MARKER_SYMLINK_REFUSED")
    if on:
        _write_atomic(marker, "wmr.safe.v1\n")
    elif marker.exists():
        if marker.read_text(encoding="utf-8") != "wmr.safe.v1\n":
            raise LauncherError("UNKNOWN_SAFE_MODE_MARKER_REFUSE_DELETE")
        marker.unlink()
    return {
        "category": "WMR_SAFE_MODE_CHANGED", "safe_mode": on,
        "no_game_saves_changed": True,
        "scope": "WMR managed/event packages only; legacy Melon DLLs are NOT disabled",
        "requires_game_restart": True,
    }


def start_steam() -> None:
    if os.name != "nt":
        raise LauncherError("STEAM_URI_LAUNCH_WINDOWS_ONLY")
    os.startfile(f"steam://rungameid/{APP_ID}")  # type: ignore[attr-defined]


def show_gui(game: Path, workshop: Path) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    win = tk.Tk()
    win.title("WMR Launcher — Data Center")
    win.geometry("920x680")
    win.minsize(700, 500)
    game_var = tk.StringVar(value=str(game))
    workshop_var = tk.StringVar(value=str(workshop))
    status = tk.StringVar(value="WMR prototype | preflight + Workshop approval + Steam launch")
    inventory = {"packages": []}

    form = ttk.Frame(win, padding=16)
    form.pack(fill="both", expand=True)
    ttk.Label(form, text="Waseku Mod Runtime", font=("Segoe UI", 18, "bold")).pack(anchor="w")
    ttk.Label(form, text="Launcher / Preflight — Data Center (AppID 4170200)").pack(anchor="w")

    def choose_path(var):
        selected = filedialog.askdirectory(title="Choose folder")
        if selected:
            var.set(selected)

    for label, variable in (("Data Center installation", game_var),
                             ("Workshop 4170200 OR Data Center/UserData/Wmr/DevMods", workshop_var)):
        ttk.Label(form, text=label).pack(anchor="w", pady=(12, 0))
        group = ttk.Frame(form)
        group.pack(fill="x")
        ttk.Entry(group, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(group, text="Browse", command=lambda v=variable: choose_path(v)).pack(side="right", padx=(8, 0))

    ttk.Label(form, text="Downloaded WMR-compatible Workshop packages (not proof of subscription)").pack(
        anchor="w", pady=(14, 3))
    listbox = tk.Listbox(form, selectmode=tk.EXTENDED, height=10)
    listbox.pack(fill="both", expand=True)
    message = tk.Text(form, height=10, state="disabled", wrap="word")
    message.pack(fill="x", pady=(8, 3))

    def display(value):
        message.configure(state="normal")
        message.delete("1.0", "end")
        message.insert("1.0", json.dumps(value, indent=2, ensure_ascii=False))
        message.configure(state="disabled")

    def scan():
        try:
            result = discover(Path(workshop_var.get()))
            inventory["packages"] = result["wmr_packages"]
            listbox.delete(0, "end")
            for item in inventory["packages"]:
                listbox.insert("end", f"{item['workshop_item_id']}  |  {item['name']}  |  {item['kind']}  |  {item['version']}")
            status.set(f"{len(inventory['packages'])} WMR-compatible packages detected (offline scan)")
            display({"package_count": len(inventory["packages"]),
                     "rejected": result["rejected_wmr_packages"],
                     "steam_subscription_verified": False})
        except (WmrError, OSError) as exc:
            messagebox.showerror("Workshop", str(exc))

    def check():
        try:
            display(preflight(Path(game_var.get()), Path(workshop_var.get())))
            status.set("Preflight completed; source-only host still requires Windows validation.")
        except (LauncherError, WmrError, OSError) as exc:
            messagebox.showerror("Preflight", str(exc))

    def approve():
        items = [inventory["packages"][int(i)]["workshop_item_id"]
                 for i in listbox.curselection()]
        if not items:
            messagebox.showinfo("Select mods", "Select one or more Workshop packages first.")
            return
        text = ("Approve these WMR packages?\n" + "\n".join(items) +
                "\n\nC# DLL mods can execute with all your Windows user privileges."
                "\nUpdates require another approval. This does not install DLLs.")
        if not messagebox.askyesno("Explicit mod approval", text):
            return
        try:
            display(apply_approval(Path(game_var.get()), Path(workshop_var.get()),
                                   items, consent=True))
            status.set("Approvals saved. Reload packages from WMR Hub while playing.")
        except (LauncherError, WmrError, OSError) as exc:
            messagebox.showerror("Approval", str(exc))

    def safe(on):
        try:
            display(set_safe_mode(Path(game_var.get()), on))
            status.set("Safe mode changed (requires game restart; legacy Melon not disabled).")
        except (LauncherError, OSError) as exc:
            messagebox.showerror("Safe Mode", str(exc))

    controls = ttk.Frame(form)
    controls.pack(fill="x", pady=(8, 6))
    for label, callback in (
        ("Preflight", check),
        ("Scan Workshop", scan),
        ("Approve selected", approve),
        ("Safe Mode ON", lambda: safe(True)),
        ("Safe Mode OFF", lambda: safe(False)),
        ("Launch via Steam", lambda: start_steam()),
    ):
        ttk.Button(controls, text=label, command=callback).pack(side="left", padx=3)
    ttk.Label(form, textvariable=status).pack(anchor="w")
    win.mainloop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WMR Data Center launcher")
    parser.add_argument("command", nargs="?", choices=("gui", "preflight", "approve", "safe-on", "safe-off"),
                        default="gui")
    parser.add_argument("--game-dir", type=Path,
                        default=Path(r"D:\SteamLibrary\steamapps\common\Data Center"))
    parser.add_argument("--workshop-root", type=Path,
                        default=Path(r"D:\SteamLibrary\steamapps\workshop\content\4170200"))
    parser.add_argument("--items", nargs="*", default=[])
    parser.add_argument("--accept-code-risk", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "gui":
            show_gui(args.game_dir, args.workshop_root)
            return 0
        if args.command == "preflight":
            result = preflight(args.game_dir, args.workshop_root)
        elif args.command == "approve":
            result = apply_approval(args.game_dir, args.workshop_root,
                                    args.items, args.accept_code_risk)
        else:
            result = set_safe_mode(args.game_dir, args.command == "safe-on")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (WmrError, LauncherError, OSError) as exc:
        print(json.dumps({"result": "FAIL", "reason": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
