# Designer Room — protected, separate from the datacenter

**User-confirmed on December 4, 2026.**

The single historical `OTHER` location in the 537-point private reference
atlas belongs to the **Designer Room**. It is a separate room accessible
through the **engineer's computer** in Data Center by Waseku.

## Binding policy for the Waseku Ultimate Builder

1. **Do not touch this point.** No rack placement, removal, modification,
   reuse, save editing, or interactive automation in the Designer Room.
2. **Do not equate it with an unmatched `BaseScene` RackMount** by proximity,
   identical XYZ, historical UID, or arbitrary match tolerance. The unmatched
   live BaseScene object stays `UNKNOWN` until independently classified.
3. **Do not require the Designer Room point to appear in a datacenter-floor
   scan**. The room is accessed by a separate workflow through the engineer PC.
4. Historical `OTHER` is reserved and never eligible for assignment by the
   offline atlas role planner or physical layout planner.
5. The main datacenter's **1,048** historical reference locations (512 F1,
   512 F2 projections, 24 DMZ) can be audited separately without claiming
   that every live scene object has been classified. In the actual test they
   were all geometrically matched to native `RackMount` components.
6. If requested **later**, a dedicated **read-only** mapping of the Designer
   Room can be proposed, separate from the main atlas. No Designer Room
   scans or actions should be scheduled or initiated until then.

## Implementation

- `src/waseku_builder/atlas.py`: protected `OTHER` zone; explicit
  `DESIGNER_ROOM_PROTECTED_NO_PLACEMENT` failure for roles assigned there
- `src/waseku_builder/physical_layout.py`: excludes `OTHER` from all
  rack allocation; labels it `DESIGNER_ROOM_PROTECTED`
- `src/waseku_builder/live_atlas_bridge.py`: excludes the historic
  `OTHER` point from live `BaseScene` coordinate matching and reports
  protected reference counts separately
- `inspect-atlas-discrepancy`: when the missing historic reference is
  `OTHER`, returns `DESIGNER_ROOM_REFERENCE_PROTECTED` instead of a
  misleading delta or an inferred identity with the `UNKNOWN` live point

These changes are offline and do not touch the running game or its saves.
Nothing about the protected point should be construed as a valid native
pad UID, a rack that can be installed, or a request to inspect that room.

**No Designer Room mapping task is currently active.**
