# WasekuAtlasProbe (read-only, first in-game test)

**Status (2026-12-04):** MelonLoader v0.7.3 + full IL2CPP metadata108 compatibility successfully started in the real Steam game. AtlasProbe **0.1 compiled, installed and scanned BaseScene successfully in-game** on Dec 4. AtlasProbe **0.2 confirmed 1,049 native RackMounts** in BaseScene, and five field names/types. The scene scan hit its 60,000-object limit; **0.3** expands traversal to 150,000 and adds native *method signature* metadata and coordinate-based CSV export (not game IDs). Its Windows test is pending. No save writer or rack-placing code exists.

Source: `WasekuAtlasProbe/Probe.cs`. Build/install: `WasekuAtlasProbe/Build-Probe.ps1`. Trigger, report and private export: `WasekuAtlasProbe/probe_session.py`.

The mod reads loaded scenes and candidate objects only when the user explicitly creates a one-shot request. It stores a bounded private `summary.json` and `capture.jsonl` under the temporary loader's `UserData/WasekuAtlasProbe/`. Fields include scene name, hierarchy path, position, Unity instance ID, and a small set of native component type names. **Unity instance IDs are not persistent rack-pad UIDs.** No arbitrary component properties, placement APIs or saves are read or written.

**Complete test commands:** [First AtlasProbe test](../docs/FIRST_ATLAS_PROBE.md). Close Data Center before installing this mod into the existing reversible MelonLoader test session. Leave your original `.save` files alone.
