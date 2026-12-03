# Architecture and safeguards

## Layout

- **Offline core:** Python standard library. Converts authorized CSV inputs into a *proposed* rack atlas; does not interact with Unity or .save files.
- **Reference map:** supplied locally by the user. Historic F1 pads are physical reference coordinates. F2 copies X/Z and adds +5 to Y, pending in-game confirmation of availability.
- **Observed mount anchors:** from a game-created save, passed locally as CSV. Only a genuinely observed pad UID is promoted from unknown to known.
- **Runtime probe (planned):** future opt-in IL2CPP component inspection. A Unity instance ID is not a rack pad UID.
- **Deploy (not implemented):** only after in-game construction, save, reload, and rollback tests all succeed.

## Trust boundaries

1. **User saves are untrusted bytes**. Never invoke .NET BinaryFormatter.Deserialize on them. A non-instantiating NRBF parser may be developed later.
2. **Third-party mod binaries are untrusted**. No binaries are shipped here.
3. **Scene metadata is evidence, not an instruction**. Reject conflicting UID/coordinate pairs.
4. **No unknown UID generation**. A coordinate alone is not a persistent object identifier.
5. **Explicit opt-in for future write operations**, with backups and nonproduction game slot.

## No source data redistribution

The original 537 historic pad locations were retrieved during research from a community editor whose redistribution license has not been established. The **public** repository does not ship that data or the related generated full maps. Users may supply their own authorized local reference CSV.

## Future repo structure

- src/waseku_builder — planners, source validators, cost models
- docs/wiki — gameplay documentation, sources and screenshots with permission
- mod/WasekuAtlasProbe — MelonLoader runtime inspection once compiled and verified
- tests — self-contained synthetic fixtures

**No paid GitHub Actions**. Use local tests and optional self-hosted CI only if later requested.
