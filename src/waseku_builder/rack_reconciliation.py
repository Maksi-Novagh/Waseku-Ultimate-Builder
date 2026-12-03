"""Manual rack inventory review and conditional physical-count reconciliation.

The tool never marks any observed rack reusable solely because it has
numServers=0. Existing network, SAN, cabling and other hardware may be present.
A human must explicitly inspect a rack in-game and approve a specific target
role for reuse. Every result remains a PREVIEW, not an actual change to a save.
"""
from __future__ import annotations

from collections import Counter
import csv
import json
import math
from pathlib import Path
from typing import Iterable, Mapping

from .atlas import ROLE_ZONES

REVIEW_COLUMNS = [
    "rack_uid", "zone", "x", "y", "z", "snapshot_servers",
    "review_status", "reviewed_in_game", "target_rack_id",
    "current_equipment_notes", "evidence_note",
]
REUSE_COLUMNS = [
    "existing_rack_uid", "zone", "x", "y", "z",
    "planned_rack_id", "planned_rack_class", "planned_family",
    "proposal_status", "physical_changes_applied",
]
REMOVAL_COLUMNS = [
    "existing_rack_uid", "zone", "x", "y", "z",
    "proposal_status", "physical_changes_applied",
]


class ReconciliationError(ValueError):
    """Reject ambiguous, unapproved or contradictory rack reviews."""


def _zone(value: object) -> str:
    raw = str(value or "").strip().lower()
    result = ROLE_ZONES.get(raw)
    if result not in ("F1", "F2", "DMZ"):
        raise ReconciliationError(f"Unknown zone {raw!r}")
    return result


def _coord(value: object) -> float:
    try:
        n = float(value)
    except (ValueError, TypeError) as exc:
        raise ReconciliationError(f"Invalid coordinate {value!r}") from exc
    if not math.isfinite(n):
        raise ReconciliationError("Non-finite coordinate")
    return round(n, 2)


def _uid(value: object) -> int:
    try:
        n = int(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise ReconciliationError(f"Invalid rack UID {value!r}") from exc
    if str(n) != str(value).strip():
        raise ReconciliationError(f"Invalid rack UID {value!r}")
    return n


def _identity(row: Mapping[str, object], id_field: str) -> tuple:
    return (
        _zone(row.get("zone")),
        _uid(row.get(id_field)),
        _coord(row.get("x")), _coord(row.get("y")), _coord(row.get("z")),
    )


def prepare_rack_review(observed: Iterable[Mapping[str, object]]) -> list[dict]:
    """Create an intentionally UNREVIEWED CSV template from a save snapshot."""
    rows: list[dict] = []
    identities: set[tuple] = set()
    for raw in observed:
        key = _identity(raw, "uid")
        if key in identities:
            raise ReconciliationError(f"Duplicate observed rack identity {key}")
        identities.add(key)
        value = raw.get("numServers", "")
        count = "" if value is None else str(value).strip()
        if count:
            try:
                n = int(count)
            except ValueError as exc:
                raise ReconciliationError("Invalid snapshot server count") from exc
            if str(n) != count or n < 0:
                raise ReconciliationError("Invalid snapshot server count")
        rows.append({
            "rack_uid": key[1], "zone": key[0],
            "x": key[2], "y": key[3], "z": key[4],
            "snapshot_servers": count,
            "review_status": "UNREVIEWED",
            "reviewed_in_game": "NO",
            "target_rack_id": "",
            "current_equipment_notes": "",
            "evidence_note": "",
        })
    if not rows:
        raise ReconciliationError("No observed racks supplied")
    return sorted(rows, key=lambda x: (x["zone"], x["x"], x["z"], x["rack_uid"]))


def _validate_snapshot(
    observed: Iterable[Mapping[str, object]],
    reviews: Iterable[Mapping[str, object]],
) -> list[tuple[tuple, dict]]:
    original = list(observed)
    review = list(reviews)
    ids = {_identity(r, "uid") for r in original}
    if not ids or len(ids) != len(original):
        raise ReconciliationError("Missing or repeated source rack identities")
    seen: set[tuple] = set()
    normalized = []
    for row in review:
        key = _identity(row, "rack_uid")
        if key in seen:
            raise ReconciliationError(f"Duplicate review entry {key}")
        seen.add(key)
        if key not in ids:
            raise ReconciliationError(f"Review changes an observed rack UID/position: {key}")
        normalized.append((key, dict(row)))
    if ids != seen:
        raise ReconciliationError("Review sheet does not cover exactly the observed racks")
    return normalized


def preview_rack_reconciliation(
    observed: Iterable[Mapping[str, object]],
    review: Iterable[Mapping[str, object]],
    proposed_placements: Iterable[Mapping[str, object]],
) -> dict:
    """Preview substitutions and potential surplus-rack removal.

    A REUSE_CONFIRMED row MUST have an exact planned target rack ID in the
    same zone, manual YES check, and a non-empty evidence note. This only
    indicates that the user reviewed compatibility; the actual move is not
    performed by this software.

    A REMOVAL_CANDIDATE is never counted as *already* removed.
    """
    snapshots = _validate_snapshot(observed, review)
    source_ids = {key for key, _ in snapshots}
    installed_locations = {(key[0], key[2], key[3], key[4]) for key in source_ids}
    roles = list(proposed_placements)
    if not roles:
        raise ReconciliationError("No new planned placements")
    by_role: dict[str, dict] = {}
    coords: set[tuple] = set()
    roles_by_zone = Counter()
    for row in roles:
        rid = str(row.get("rack_id", "")).strip()
        zone = _zone(row.get("zone"))
        if not rid or rid in by_role:
            raise ReconciliationError(f"Missing/duplicate planned role ID {rid!r}")
        loc = (zone, _coord(row.get("x")), _coord(row.get("y")), _coord(row.get("z")))
        if loc in coords:
            raise ReconciliationError(f"Duplicate planned placement {loc}")
        coords.add(loc)
        if loc in installed_locations:
            raise ReconciliationError("Planned placement overlaps an installed rack")
        if str(row.get("placement_state", "PROPOSED_ONLY")).strip() != "PROPOSED_ONLY":
            raise ReconciliationError("Only a proposed-only placement CSV is accepted")
        by_role[rid] = dict(row)
        roles_by_zone[zone] += 1

    statuses = Counter()
    existing_by_zone = Counter()
    used_targets: set[str] = set()
    matches: list[dict] = []
    candidates: list[dict] = []
    for key, item in snapshots:
        zone, uid, x, y, z = key
        existing_by_zone[zone] += 1
        status = str(item.get("review_status", "")).strip().upper()
        if status not in {"UNREVIEWED", "PRESERVE", "REUSE_CONFIRMED", "REMOVAL_CANDIDATE"}:
            raise ReconciliationError(f"Invalid review status for UID {uid}: {status}")
        statuses[status] += 1
        reviewed = str(item.get("reviewed_in_game", "")).strip().upper()
        target = str(item.get("target_rack_id", "")).strip()
        evidence = str(item.get("evidence_note", "")).strip()
        equipment = str(item.get("current_equipment_notes", "")).strip()
        if status in {"REUSE_CONFIRMED", "REMOVAL_CANDIDATE"}:
            if reviewed != "YES" or not evidence or not equipment:
                raise ReconciliationError(
                    f"UID {uid}: manual in-game YES verification, equipment inventory and evidence note required"
                )
        if status == "REUSE_CONFIRMED":
            if target not in by_role:
                raise ReconciliationError(f"UID {uid}: target rack role not found: {target!r}")
            if target in used_targets:
                raise ReconciliationError(f"Planned rack role {target} already matched")
            role = by_role[target]
            if _zone(role["zone"]) != zone:
                raise ReconciliationError(f"UID {uid}: cannot match {zone} to {role['zone']}")
            used_targets.add(target)
            matches.append({
                "existing_rack_uid": uid, "zone": zone, "x": x, "y": y, "z": z,
                "planned_rack_id": target,
                "planned_rack_class": role.get("rack_class", ""),
                "planned_family": role.get("family", ""),
                "proposal_status": "REUSE_MATCH_PREVIEW",
                "physical_changes_applied": "NO",
            })
        else:
            if target:
                raise ReconciliationError(
                    f"UID {uid}: target_rack_id must be empty unless REUSE_CONFIRMED"
                )
            if status == "REMOVAL_CANDIDATE":
                candidates.append({
                    "existing_rack_uid": uid, "zone": zone, "x": x, "y": y, "z": z,
                    "proposal_status": "OPTIONAL_REMOVAL_ONLY",
                    "physical_changes_applied": "NO",
                })
    remaining = [dict(role) for role in roles if role["rack_id"] not in used_targets]
    reuse_count = len(matches)
    removal_count = len(candidates)
    current_total_if_new_built = len(snapshots) + len(remaining)
    after_optional_removal = current_total_if_new_built - removal_count
    max_matching = sum(
        min(existing_by_zone[zone], roles_by_zone[zone]) for zone in ("F1", "F2", "DMZ")
    )
    unmatched_existing_floor = len(snapshots) - max_matching
    result = {
        "summary": {
            "status": "CONDITIONAL REVIEW; nothing has changed inside the game",
            "planned_functional_role_count": len(roles),
            "observed_existing_rack_count": len(snapshots),
            "review_status_counts": dict(sorted(statuses.items())),
            "roles_by_zone": dict(sorted(roles_by_zone.items())),
            "existing_by_zone": dict(sorted(existing_by_zone.items())),
            "reuse_matched_pending_action": reuse_count,
            "new_racks_still_proposed": len(remaining),
            "removal_candidates_pending_action": removal_count,
            "physical_count_if_proposed_reuse_built_without_removal": current_total_if_new_built,
            "physical_count_if_optional_removals_also_completed": after_optional_removal,
            "zone_preserving_maximum_reuse": max_matching,
            "surplus_existing_if_all_possible_roles_matched": unmatched_existing_floor,
            "theoretical_min_physical_count_without_removals": len(snapshots) + len(roles) - max_matching,
            "new_racks_needing_f2_uid": sum(
                _zone(r["zone"]) == "F2" and
                str(r.get("requires_runtime_uid", "")).strip().upper() == "YES"
                for r in remaining
            ),
            "all_review_items_completed": statuses["UNREVIEWED"] == 0,
            "manual_equipment_inventory_mandatory": True,
            "in_game_changes_applied": False,
            "game_saves_written": False,
            "limitations": [
                "Snapshot server count 0 does NOT prove that the rack is empty: switches, SAN equipment, cables may still be installed",
                "Only manual verification can approve reuse or removal proposals",
                "Physical count estimates are CONDITIONAL on future game changes and successful deployment",
                "Never decommission, overwrite or repurpose actual game racks automatically",
                "Existing save snapshot may be stale; verify current positions before relying on this review",
            ],
        },
        "reuse_matches": matches,
        "remaining_new_placements": remaining,
        "removal_candidates": candidates,
    }
    return result


def write_rack_review(rows: list[dict], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ReconciliationError(
            "Review CSV already exists; refusing to overwrite manual work"
        )
    with target.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=REVIEW_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def export_reconciliation_preview(result: dict, directory: str | Path) -> None:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reconciliation_summary.json").write_text(
        json.dumps(result["summary"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for name, rows, columns in (
        ("reuse_matches.csv", result["reuse_matches"], REUSE_COLUMNS),
        ("removal_candidates.csv", result["removal_candidates"], REMOVAL_COLUMNS),
        ("new_racks_still_to_build.csv", result["remaining_new_placements"], [
            "rack_id", "rack_class", "family", "zone", "x", "y", "z",
            "pad_uid", "pad_uid_status", "requires_runtime_uid",
            "server_count", "used_u", "placement_state",
            "existing_rack_at_position", "verification",
        ]),
    ):
        with (out / name).open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
