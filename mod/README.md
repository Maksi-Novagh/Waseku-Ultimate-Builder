# Runtime probe — experimental

The earlier local Alpha 0.1 prototype contains **uncompiled** MelonLoader source for an opt-in, read-only RackMount scene inspection. That prototype has **not** been ported or validated on this public branch yet; this directory documents the intended interface and safety contract.

Planned reports:
- \`rack_mount_objects.jsonl\`: object names, XYZ and Unity instance IDs (never confuse instance IDs with persistent pad UIDs).
- \`component_candidates.jsonl\`: candidate primitive UID fields (not arbitrary property execution).
- \`summary.json\`: Unity/game version and scan counters.

Safety: inspection must be manually requested, bounded, and must never mutate saves, create Unity objects or call placement methods. Even a read-only mod can affect game stability, so test against a separate installation and back up your saves.

See \`docs/ROADMAP.md\` before attempting MelonLoader integration.
