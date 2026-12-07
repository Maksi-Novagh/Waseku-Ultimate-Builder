"""WMR Mod Security Analyzer v0: offline, bounded byte-pattern triage.

This is NOT a disassembler or sandbox. A byte hit is only an indicator,
not proof a method is invoked. Never label a mod safe based on absence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import stat

MAX_SIZE = 64 * 1024 * 1024
SAMPLE_LIMIT = 12

# Distinct indicators, not verified executable call-sites.
INDICATORS = (
    ("process_execution", "high", ("Process.Start", "CreateProcess", "ShellExecute", "WinExec")),
    ("network_access", "medium", ("HttpClient", "WebClient", "Socket", "InternetOpen", "WinHttpSendRequest")),
    ("file_access", "medium", ("File.Delete", "File.WriteAllBytes", "FileStream", "CreateFileW")),
    ("registry_access", "medium", ("RegistryKey", "RegSetValue", "RegCreateKey")),
    ("native_interop", "medium", ("DllImportAttribute", "LoadLibrary", "GetProcAddress", "Marshal.GetDelegateForFunctionPointer")),
    ("dynamic_code", "high", ("Assembly.Load", "Reflection.Emit", "DynamicMethod", "Assembly.LoadFrom")),
    ("patching_hooks", "medium", ("HarmonyPatch", "HarmonyLib", "NativeDetour", "ILHook")),
    ("unity_melonloader", "info", ("MelonMod", "MelonPlugin", "UnityEngine", "Il2CppInterop")),
)


def regular(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.lstat().st_mode) and not path.is_symlink()
    except FileNotFoundError:
        return False


def inspect(path: Path) -> dict:
    if not regular(path) or path.suffix.casefold() != ".dll":
        raise ValueError("NOT_A_REGULAR_DLL_FILE")
    size = path.stat().st_size
    if not 0 < size <= MAX_SIZE:
        raise ValueError("DLL_EMPTY_OR_TOO_LARGE")
    digest = hashlib.sha256()
    data = bytearray()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            data.extend(chunk)
            if len(data) > MAX_SIZE:
                raise ValueError("DLL_TOO_LARGE_DURING_READ")
    raw = bytes(data)
    if not raw.startswith(b"MZ"):
        raise ValueError("NOT_PE_MZ_FILE")
    # We look for both ASCII and UTF-16LE spellings. We do not infer call sites.
    findings = []
    for category, severity, tokens in INDICATORS:
        matches = []
        for token in tokens:
            if token.encode("ascii") in raw or token.encode("utf-16le") in raw:
                matches.append(token)
        if matches:
            findings.append({
                "category": category,
                "severity": severity,
                "confidence": "low",
                "evidence_kind": "byte_string_indicator_not_verified_call",
                "matches": matches[:SAMPLE_LIMIT],
                "interpretation": "Possible capability or embedded string; execution not established",
            })
    return {
        "schema": "wmr.mod-security.static.v0",
        "file_name": path.name,
        "size_bytes": size,
        "sha256": digest.hexdigest(),
        "valid_pe_structure_verified": False,
        "managed_assembly_verified": False,
        "code_executed": False,
        "findings": findings,
        "detected_indicator_categories": len(findings),
        "risk_verdict": "UNKNOWN_REQUIRES_REVIEW",
        "safe_to_run": None,
        "limitations": [
            "Byte strings are not proof of API calls or execution",
            "Absence of indicators does not establish safety",
            "No control-flow, native import, IL, behavior or sandbox analysis",
            "Strings may be obfuscated, encrypted, dynamically generated or false positives",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect"])
    parser.add_argument("--dll", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = inspect(args.dll)
    except (OSError, ValueError):
        print(json.dumps({"result": "FAIL", "reason": "INVALID_OR_UNREADABLE_DLL", "code_executed": False}))
        return 2
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
