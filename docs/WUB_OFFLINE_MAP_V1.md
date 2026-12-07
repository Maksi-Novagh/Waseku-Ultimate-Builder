# WUB — Offline map snapshot v1 (MAP0)

Implemented on `main` as a **C++20 read-only schema validator and CLI summary**.
This is the foundation for a future 3D viewer, **not yet a renderer**.
It does not load Unity, access a game installation or move the player.

## File format

`wub.map.snapshot.v1` is bounded local JSON containing:

- `origin`: `synthetic` or `observed-local`;
- `game_build_fingerprint`: `synthetic` for fixtures or a 64-digit hexadecimal fingerprint for observed-local snapshots (syntax only; authenticity not established);
- `scene_id`, `captured_utc` (UTC ISO timestamp), `coordinate_system` fixed to `unity-local-y-up`;
- explicit `bounds.min` / `bounds.max` XYZ arrays;
- up to 16 floors (`id`, `label`, `y`);
- up to 20,000 axis-aligned `boxes` (`id`, `floor_id`, `kind`, `center`, `size`), with kinds `floor`, `wall`, `rack`, `equipment`, `other`.

A local snapshot is capped at 8 MiB. Coordinates must be finite and bounded.
IDs must be unique; floor references and box extents must fit the declared
bounds; unexpected fields are rejected, including player-state or teleport
commands. No proprietary game model or asset is bundled here: the fixture is
invented synthetic geometry only.

Only a geometry summary is emitted; there is no mutable player position
or live-game API in this schema. A snapshot is **not** evidence that the game
scene, collision surfaces, rack occupancy or teleport destination is valid.

## Windows validation

From the repository root:

```powershell
git pull origin main
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Core
& .\native\out\x64\Release\wmr-native.exe map-summary --file .\native\examples\wub-synthetic-map.json
```

Look for `"schema": "wub.map.summary.v1"`, `"box_count": 5`,
`"offline_geometry_only": true`. The usual CTest suite also tests
duplicates, invalid geometry and out-of-bounds structures.

## Next implementation steps

1. **MAP1**: Direct3D 11 + WinUI 3 viewer capable of orbit, pan, zoom and floor filters, first using this synthetic fixture with the game closed.
2. **MAP2**: audited, read-only local game adapter to create bounded snapshots for the actual installed build, without redistributing assets.
3. **MAP3**: separate versioned live position state with freshness indicator.
4. **MAP4**: drag destination preview; teleport action must remain disabled
   until validated game method, mode detection and consent flow exist.

Generated snapshot files should reside in local user app data, with no executable
code or private saves in published example data.
