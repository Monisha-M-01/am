"""Generate verbatim backend diagnostic report for simulated Bengaluru depots & 10 emergencies."""

from __future__ import annotations

import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.core.config import PROJECT_ROOT, get_settings
from backend.app.simulation.emergency_planner import DynamicEmergencyPlanner
from backend.app.simulation.network_loader import (
    attach_depots_to_network,
    attach_hospitals_to_network,
    load_sumo_network,
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def main() -> None:
    settings = get_settings()
    net = load_sumo_network(
        settings.simulation_path / "networks" / "bengaluru.net.xml",
        network_source="osm_overpass_cached",
    )
    hospitals = attach_hospitals_to_network(
        net, settings.simulation_path / "networks" / "bengaluru_hospitals.json"
    )
    depots = attach_depots_to_network(
        net, settings.simulation_path / "networks" / "bengaluru_depots.json"
    )
    planner = DynamicEmergencyPlanner(net)

    seeds = [1101, 2202, 3303, 4404, 5505, 6606, 7707, 8808, 9909, 10101]
    incidents = []
    prev_edge = None
    for sd in seeds:
        inc = planner.generate_random_emergency(seed=sd, exclude_edge_id=prev_edge)
        prev_edge = inc.emergency_edge_id
        incidents.append(inc)

    counts = Counter(i.dispatched_ambulance_id for i in incidents)

    lines: list[str] = [
        "# Ambulance Depot & Dispatch Diagnostic Audit",
        "",
        "> **Disclaimer:** All depots are **SIMULATED staging positions** snapped to real cached",
        "> Bengaluru OpenStreetMap road edges. They do not represent actual ambulance stations.",
        "",
        f"**Loaded Network:** `{net.net_file.name}` ({len(net.edges)} edges, {len(net.traffic_lights)} SUMO traffic lights, {len(hospitals)} OSM hospitals, {len(depots)} simulated depots)",
        "",
        "## 1. Simulated Depot Registry",
        "",
        "| Depot ID | Ambulance ID | Name | Latitude | Longitude | Snapped SUMO Edge ID |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for d in depots:
        lines.append(
            f"| `{d.id}` | `{d.ambulance_id}` | {d.name} | `{d.lat:.6f}` | `{d.lon:.6f}` | `{d.snapped_edge_id}` |"
        )

    lines.extend(["", "## 2. Pairwise Distance Matrix Between Depots (km)", ""])
    header = "| | " + " | ".join(f"`{d.id}`" for d in depots) + " |"
    sep = "| --- | " + " | ".join("---" for _ in depots) + " |"
    lines.extend([header, sep])
    for di in depots:
        row = [f"**`{di.id}`**"]
        for dj in depots:
            if di.id == dj.id:
                row.append("—")
            else:
                row.append(f"{haversine_km(di.lat, di.lon, dj.lat, dj.lon):.2f} km")
        lines.append("| " + " | ".join(row) + " |")

    lines.extend(["", "## 3. Ten Generated Emergency Scenarios (Actual Dijkstra Output)", ""])
    lines.append(
        "**Dispatch distribution across 10 scenarios:** "
        + ", ".join(f"`{k}`: {v}" for k, v in sorted(counts.items()))
    )
    lines.append("")

    for idx, inc in enumerate(incidents, start=1):
        lines.append(f"### Scenario {idx}: `{inc.incident_id}` (Seed `{inc.seed}`)")
        lines.append(
            f"- **Emergency Location:** `{inc.emergency_edge_id}` ({inc.emergency_lat:.6f}, {inc.emergency_lon:.6f})"
        )
        lines.append(f"- **Selected Ambulance:** `{inc.dispatched_ambulance_id}` from `{inc.dispatched_depot.id}`")
        lines.append(f"- **Selection Reason:** {inc.selection_reason}")
        lines.append(
            f"- **Nearest Reachable Hospital:** {inc.selected_hospital.name} (Leg 2: {inc.leg2_distance_m:.0f} m, Return to `{inc.dispatched_depot.id}`: {inc.return_distance_m:.0f} m)"
        )
        lines.append("")
        lines.append("| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for c in inc.dispatch_candidates:
            dist_s = f"{c.distance_m:.0f} m" if c.distance_m is not None else "—"
            eta_s = f"{c.estimated_time_sec:.1f} s" if c.estimated_time_sec is not None else "—"
            lines.append(
                f"| `{c.depot_id}` | `{c.ambulance_id}` | {c.reachable} | {dist_s} | {eta_s} | {'**YES**' if c.selected else 'no'} |"
            )
        lines.append("")

    out_path = PROJECT_ROOT / "docs" / "DEPOT_DISPATCH_AUDIT.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote diagnostic report -> {out_path}")
    print("DISPATCH_COUNTS:", dict(sorted(counts.items())))
    for d in depots:
        print(f"  {d.id} ({d.ambulance_id}): {d.lat:.6f}, {d.lon:.6f} -> {d.snapped_edge_id}")


if __name__ == "__main__":
    main()
