"""Declarative, compilation-free WMR event packages.

A WMR event pack contains only fixed events and text messages; no scripting,
expression evaluation, network calls, file writes, game object mutations or
arbitrary functions. This is v1 of a deliberately small original format.
"""
from __future__ import annotations

import json
from pathlib import Path
import re


class EventError(ValueError):
    pass


EVENT_SCHEMA = "wmr.events.v1"
MAX_BYTES = 32768
MAX_MESSAGES = 8
MAX_LENGTH = 180
EVENT_KEYS = frozenset(("schema", "on_load", "on_scene_loaded", "on_interval", "interval_seconds"))
SAFE_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.json\Z")
PLACEHOLDER = re.compile(r"\{([^{}]+)\}")


def verify_message(text: object, *, scene_allowed: bool) -> str:
    if not isinstance(text, str) or not 1 <= len(text) <= MAX_LENGTH:
        raise EventError("INVALID_EVENT_MESSAGE_LENGTH")
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise EventError("CONTROL_CHARACTER_IN_EVENT_MESSAGE")
    if text.count("{") != text.count("}") or "{" in PLACEHOLDER.sub("", text):
        raise EventError("INVALID_EVENT_PLACEHOLDER")
    for match in PLACEHOLDER.finditer(text):
        if not (scene_allowed and match.group(1) == "scene"):
            raise EventError("UNKNOWN_EVENT_PLACEHOLDER")
    return text


def validate_events(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != EVENT_KEYS:
        raise EventError("INVALID_EVENT_FILE_SCHEMA")
    if value["schema"] != EVENT_SCHEMA:
        raise EventError("UNSUPPORTED_EVENT_FORMAT")
    for key in ("on_load", "on_scene_loaded", "on_interval"):
        messages = value[key]
        if (not isinstance(messages, list) or len(messages) > MAX_MESSAGES
                or any(not isinstance(m, str) for m in messages)):
            raise EventError("INVALID_EVENT_MESSAGES")
        for message in messages:
            verify_message(message, scene_allowed=(key == "on_scene_loaded"))
    seconds = value["interval_seconds"]
    if type(seconds) is not int or seconds < 10 or seconds > 3600:
        raise EventError("INVALID_EVENT_INTERVAL")
    return value


def read_event_file(folder: Path, filename: str) -> dict:
    if not isinstance(filename, str) or not SAFE_FILE.fullmatch(filename):
        raise EventError("UNSAFE_EVENT_FILENAME")
    file = folder / filename
    if (folder.is_symlink() or file.is_symlink()
            or not file.is_file() or file.stat().st_size > MAX_BYTES):
        raise EventError("UNSAFE_EVENT_FILE")
    try:
        value = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise EventError("INVALID_EVENT_JSON") from exc
    return validate_events(value)


def required_capabilities(events: dict) -> set[str]:
    needed = set()
    if events["on_load"] or events["on_scene_loaded"] or events["on_interval"]:
        needed.add("logging")
    if events["on_scene_loaded"]:
        needed.add("events.scene")
    if events["on_interval"]:
        needed.add("events.update")
    return needed
