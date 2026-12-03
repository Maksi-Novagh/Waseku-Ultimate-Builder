"""Conservative, standard-library *planning only* compute-rack optimizer.

Evaluates server SKU combinations for each independent application and packs the
result into racks using best-fit-decreasing. This is a heuristic, NOT a proof of
minimum overall cost or a validation against Data Center's runtime simulation.
Nothing in this module touches game saves, DLLs, or Unity.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import csv
import json
from pathlib import Path
from typing import Iterable, Mapping


class PlanError(ValueError):
    """Invalid hardware spec, demand, or impossible requested configuration."""


@dataclass(frozen=True)
class ServerModel:
    family: str
    model: str
    height_u: int
    iops: int
    price: int


@dataclass(frozen=True)
class Application:
    application_id: str
    family: str
    target_iops: int
    max_servers: int | None = None
    min_servers: int = 0


@dataclass(frozen=True)
class RackModel:
    height_u: int = 47
    reserve_u: int = 2
    max_servers: int = 15
    rack_price: int = 0
    leaf_pair_price: int = 0
    segregate_families: bool = True

    @property
    def usable_u(self) -> int:
        return self.height_u - self.reserve_u


@dataclass(frozen=True)
class Plan:
    summary: dict
    applications: list[dict]
    racks: list[dict]
    servers: list[dict]


def _positive(value: object, key: str, *, allow_zero: bool = False) -> int:
    if isinstance(value, bool) or str(value).strip() == "":
        raise PlanError(f"{key} must be an integer")
    try:
        answer = int(value)
    except (TypeError, ValueError) as exc:
        raise PlanError(f"{key} must be an integer: {value!r}") from exc
    if str(value).strip() != str(answer):
        raise PlanError(f"{key} must be an integer: {value!r}")
    if answer < (0 if allow_zero else 1):
        raise PlanError(f"{key} must be {'nonnegative' if allow_zero else 'positive'}")
    return answer


def from_config(config: Mapping) -> tuple[RackModel, list[ServerModel], list[Application]]:
    if not isinstance(config, Mapping):
        raise PlanError("Configuration must be a JSON object")
    rack = config.get("rack", {})
    if not isinstance(rack, Mapping):
        raise PlanError("rack must be an object")
    height = _positive(rack.get("height_u", 47), "rack.height_u")
    reserve = _positive(rack.get("reserve_u", 2), "rack.reserve_u", allow_zero=True)
    max_servers = _positive(rack.get("max_servers", 15), "rack.max_servers")
    if reserve >= height:
        raise PlanError("Rack reserved U must be smaller than total height")
    segregate = rack.get("segregate_families", True)
    if not isinstance(segregate, bool):
        raise PlanError("segregate_families must be a boolean")
    rack_model = RackModel(
        height, reserve, max_servers,
        _positive(rack.get("rack_price", 0), "rack.rack_price", allow_zero=True),
        _positive(rack.get("leaf_pair_price", 0), "rack.leaf_pair_price", allow_zero=True),
        segregate,
    )
    raw_models = config.get("models", [])
    raw_apps = config.get("applications", [])
    if not isinstance(raw_models, list) or not raw_models:
        raise PlanError("models must be a nonempty array")
    if not isinstance(raw_apps, list) or not raw_apps:
        raise PlanError("applications must be a nonempty array")
    models = []
    model_names = set()
    for i, row in enumerate(raw_models):
        if not isinstance(row, Mapping):
            raise PlanError(f"models[{i}] must be an object")
        family = str(row.get("family", "")).strip()
        model = str(row.get("model", "")).strip()
        if not family or not model:
            raise PlanError(f"models[{i}] requires family and model")
        if model in model_names:
            raise PlanError(f"Duplicate model name: {model}")
        model_names.add(model)
        models.append(ServerModel(
            family, model,
            _positive(row.get("height_u"), f"models[{i}].height_u"),
            _positive(row.get("iops"), f"models[{i}].iops"),
            _positive(row.get("price"), f"models[{i}].price"),
        ))
        if models[-1].height_u > rack_model.usable_u:
            raise PlanError(f"Server {model} cannot fit in a rack")
    apps = []
    ids = set()
    for i, row in enumerate(raw_apps):
        if not isinstance(row, Mapping):
            raise PlanError(f"applications[{i}] must be an object")
        aid = str(row.get("id", "")).strip()
        family = str(row.get("family", "")).strip()
        if not aid or aid in ids:
            raise PlanError(f"Missing or duplicate application ID {aid!r}")
        ids.add(aid)
        if not any(model.family == family for model in models):
            raise PlanError(f"No servers for application family {family!r}")
        limit = row.get("max_servers")
        max_server_count = None if limit in (None, "") else _positive(limit, f"applications[{i}].max_servers")
        min_server_count = _positive(row.get("min_servers", 0), f"applications[{i}].min_servers", allow_zero=True)
        if max_server_count is not None and min_server_count > max_server_count:
            raise PlanError(f"Impossible server bounds for {aid}")
        apps.append(Application(
            aid, family, _positive(row.get("target_iops"), f"applications[{i}].target_iops"),
            max_server_count, min_server_count,
        ))
    counts = Counter(model.family for model in models)
    if any(n > 2 for n in counts.values()):
        raise PlanError("Current optimizer supports a maximum of 2 server SKUs per family")
    return rack_model, models, apps


def _ceildiv(a: int, b: int) -> int:
    return (a + b - 1) // b


def _choose(app: Application, models: list[ServerModel], u_shadow: float, port_shadow: float) -> tuple[int, ...]:
    """Exhaustive search over two-SKU combinations for one application."""
    if len(models) == 1:
        amount = max(_ceildiv(app.target_iops, models[0].iops), app.min_servers)
        if app.max_servers is not None and amount > app.max_servers:
            raise PlanError(f"Application {app.application_id}: IOPS/IP constraints cannot be met")
        return (amount,)
    first, second = models
    top = max(_ceildiv(app.target_iops, first.iops), app.min_servers)
    if app.max_servers is not None:
        top = min(top, app.max_servers)
    best = None
    for a in range(top + 1):
        b = max(0, _ceildiv(app.target_iops - a * first.iops, second.iops), app.min_servers - a)
        count = a + b
        if app.max_servers is not None and count > app.max_servers:
            continue
        actual = a * first.price + b * second.price
        units = a * first.height_u + b * second.height_u
        score = actual + u_shadow * units + port_shadow * count
        key = (round(score, 9), actual, units, count, a, b)
        if best is None or key < best[0]:
            best = (key, (a, b))
    if best is None:
        raise PlanError(f"Application {app.application_id}: IOPS/IP constraints cannot be met")
    return best[1]


def _pack(items: list[dict], rack: RackModel) -> tuple[list[dict], list[dict]]:
    """Best fit decreasing per family (or mixed when explicitly permitted)."""
    bins: list[dict] = []
    servers: list[dict] = []
    for item in sorted(items, key=lambda x: (-x["height_u"], x["family"], x["application_id"], x["model"])):
        candidates = [b for b in bins
            if b["used_u"] + item["height_u"] <= rack.usable_u
            and b["server_count"] < rack.max_servers
            and (not rack.segregate_families or b["family"] == item["family"])]
        if candidates:
            dest = min(candidates, key=lambda b: (rack.usable_u - b["used_u"] - item["height_u"], b["server_count"], b["id"]))
        else:
            dest = {
                "id": f"CALC-{len(bins) + 1:04d}",
                "family": item["family"] if rack.segregate_families else "MIXED",
                "server_count": 0, "used_u": 0,
            }
            bins.append(dest)
        start = dest["used_u"] + 1
        end = start + item["height_u"] - 1
        servers.append({
            "rack_id": dest["id"], "application_id": item["application_id"],
            "family": item["family"], "model": item["model"],
            "start_u": start, "end_u": end,
            "height_u": item["height_u"], "iops": item["iops"], "price": item["price"],
        })
        dest["used_u"] += item["height_u"]
        dest["server_count"] += 1
    for dest in bins:
        dest["free_u_for_servers"] = rack.usable_u - dest["used_u"]
        dest["reserved_u_for_switches"] = rack.reserve_u
        dest["rack_price"] = rack.rack_price
        dest["leaf_pair_price"] = rack.leaf_pair_price
    return bins, servers


def optimize(config: Mapping) -> Plan:
    """Compare several packing heuristics and return the cheapest measured plan.

    This is not a globally optimal MILP/CP-SAT solution; real networking and SAN
    constraints must be verified separately.
    """
    rack, models, apps = from_config(config)
    by_family: dict[str, list[ServerModel]] = defaultdict(list)
    for model in models:
        by_family[model.family].append(model)
    shadow_per_u = (rack.rack_price + rack.leaf_pair_price) / rack.usable_u
    shadow_per_server = (rack.rack_price + rack.leaf_pair_price) / rack.max_servers
    trials = []
    # Different shadow prices trade per-server prices against rack density.
    for u_multiplier, port_multiplier in [(0, 0), (0.25, 0), (0.5, 0), (1, 0), (2, 0), (0, 0.5), (1, 0.5), (2, 1)]:
        items = []
        app_rows = []
        for app in apps:
            choices = _choose(app, by_family[app.family], u_multiplier * shadow_per_u, port_multiplier * shadow_per_server)
            capacity = 0
            server_count = 0
            hardware_cost = 0
            model_counts = {}
            for model, quantity in zip(by_family[app.family], choices):
                model_counts[model.model] = quantity
                capacity += quantity * model.iops
                server_count += quantity
                hardware_cost += quantity * model.price
                items.extend({
                    "application_id": app.application_id, "family": app.family,
                    "model": model.model, "height_u": model.height_u,
                    "iops": model.iops, "price": model.price,
                } for _ in range(quantity))
            if capacity < app.target_iops or server_count < app.min_servers or (app.max_servers is not None and server_count > app.max_servers):
                raise AssertionError("Solver violated application constraint")
            app_rows.append({
                "application_id": app.application_id, "family": app.family,
                "required_iops": app.target_iops, "capacity_iops": capacity,
                "reserve_iops": capacity - app.target_iops,
                "server_count": server_count, "max_servers": app.max_servers or "",
                "min_servers": app.min_servers, "server_cost": hardware_cost,
                "models_json": json.dumps(model_counts, sort_keys=True),
            })
        bins, placed = _pack(items, rack)
        price = sum(p["price"] for p in placed) + len(bins) * (rack.rack_price + rack.leaf_pair_price)
        trials.append({
            "choice": (u_multiplier, port_multiplier),
            "cost": price, "racks": bins, "servers": placed, "applications": app_rows,
        })
    winner = min(trials, key=lambda p: (p["cost"], len(p["racks"]), len(p["servers"])))
    servers = winner["servers"]
    summary = {
        "status": "heuristic / offline only / NOT verified in game",
        "guarantees": ["application IOPS", "per-application server limits", "rack height", "per-rack port/quantity limits"],
        "not_checked": ["wiring", "VLANs and routes", "SFP / cable costs", "SAN", "power", "real game performance", "game save compatibility"],
        "applications": len(apps), "servers": len(servers), "compute_racks": len(winner["racks"]),
        "iops_required": sum(app.target_iops for app in apps),
        "iops_installed": sum(item["iops"] for item in servers),
        "server_cost": sum(item["price"] for item in servers),
        "rack_and_leaf_cost": len(winner["racks"]) * (rack.rack_price + rack.leaf_pair_price),
        "compute_total_cost": winner["cost"],
        "pricing_shadow_search": list(winner["choice"]),
        "tested_heuristic_combinations": len(trials),
        "game_saves_written": False,
    }
    return Plan(summary, winner["applications"], winner["racks"], servers)


def export_plan(plan: Plan, outdir: str | Path) -> None:
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(plan.summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, rows in (("applications.csv", plan.applications), ("compute_racks.csv", plan.racks), ("servers.csv", plan.servers)):
        if not rows:
            continue
        with (out / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]), extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
