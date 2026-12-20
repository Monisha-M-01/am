"""Deterministic configurable SUMO route & traffic demand generator.

Generates reproducible Eclipse SUMO ``.rou.xml`` and ``.sumocfg`` files with
configurable departure windows, vehicle types, speeds, routes, traffic density,
random seeds, and emergency ambulance origin/hospital-destination routing.
"""

from __future__ import annotations

import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from backend.app.models.simulation import TrafficGenerationConfig
from backend.app.routing.corridor_router import CorridorRouter
from backend.app.simulation.network_loader import ParsedNetwork

_DENSITY_RATES_VEH_PER_MIN: Dict[str, float] = {
    "low": 14.0,
    "moderate": 26.0,
    "heavy": 42.0,
}

# Representative corridor and cross-street O/D pairs matching corridor.net.xml
_BASE_OD_ROUTES: List[Tuple[str, str, float]] = [
    ("W0", "E0", 0.24),  # Main arterial eastbound
    ("E0", "W0", 0.20),  # Main arterial westbound
    ("N1", "S1", 0.05),
    ("S1", "N1", 0.05),
    ("N2", "S2", 0.05),
    ("S2", "N2", 0.05),
    ("N3", "S3", 0.05),
    ("S3", "N3", 0.05),
    ("N4", "S4", 0.05),
    ("S4", "N4", 0.05),
    ("N5", "S5", 0.04),
    ("S5", "N5", 0.04),
    ("N0", "N6", 0.04),  # North bypass
    ("S6", "S0", 0.04),  # South bypass
]


@dataclass
class GeneratedScenarioFiles:
    route_file: Path
    config_file: Path
    total_vehicles: int
    ambulance_route_edges: List[str]
    ambulance_id: str
    random_seed: int


def _pick_vehicle_type(rng: random.Random, cfg: TrafficGenerationConfig) -> str:
    total = cfg.passenger_share + cfg.bus_share + cfg.truck_share
    if total <= 0:
        return "passenger"
    roll = rng.random() * total
    if roll < cfg.passenger_share:
        return "passenger" if rng.random() < 0.65 else "suv"
    if roll < cfg.passenger_share + cfg.bus_share:
        return "bus"
    return "truck"


def generate_runtime_scenario(
    network: ParsedNetwork,
    router: CorridorRouter,
    simulation_dir: Path,
    cfg: TrafficGenerationConfig,
    ambulance_id: str = "AMB-01",
    step_length: float = 1.0,
) -> GeneratedScenarioFiles:
    """Build a valid, reproducible SUMO .rou.xml + .sumocfg from user settings."""
    if cfg.ambulance_origin == cfg.ambulance_destination:
        raise ValueError("Ambulance origin and hospital destination must be different nodes.")

    amb_edges = router.shortest_path(cfg.ambulance_origin, cfg.ambulance_destination)
    if not amb_edges:
        raise ValueError(
            f"No connected road path found from '{cfg.ambulance_origin}' to '{cfg.ambulance_destination}'."
        )

    rng = random.Random(cfg.random_seed)

    # Pre-resolve valid background routes from actual graph connectivity
    resolved_routes: List[Tuple[str, List[str], float]] = []
    for idx, (orig, dest, weight) in enumerate(_BASE_OD_ROUTES):
        if orig not in network.nodes_latlon or dest not in network.nodes_latlon:
            continue
        edges = router.shortest_path(orig, dest)
        if edges:
            resolved_routes.append((f"gen_r_{idx}", edges, weight))

    if not resolved_routes:
        raise RuntimeError("Network has no connected routes for traffic generation.")

    route_weights = [w for _, _, w in resolved_routes]
    route_ids = [rid for rid, _, _ in resolved_routes]

    # Build XML <routes>
    root = ET.Element(
        "routes",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "http://sumo.dlr.de/xsd/routes_file.xsd",
        },
    )

    sm = cfg.speed_multiplier
    vtypes = [
        {
            "id": "passenger",
            "vClass": "passenger",
            "length": "4.5",
            "maxSpeed": f"{13.89 * sm:.2f}",
            "accel": "2.6",
            "decel": "4.5",
            "sigma": "0.5",
            "speedFactor": f"{1.0 * sm:.2f}",
            "speedDev": "0.12",
            "color": "56,189,248",
        },
        {
            "id": "suv",
            "vClass": "passenger",
            "length": "5.0",
            "maxSpeed": f"{12.80 * sm:.2f}",
            "accel": "2.3",
            "decel": "4.2",
            "sigma": "0.5",
            "speedFactor": f"{0.93 * sm:.2f}",
            "speedDev": "0.12",
            "color": "148,163,184",
        },
        {
            "id": "bus",
            "vClass": "bus",
            "length": "11.5",
            "maxSpeed": f"{10.20 * sm:.2f}",
            "accel": "1.4",
            "decel": "3.4",
            "sigma": "0.45",
            "speedFactor": f"{0.80 * sm:.2f}",
            "speedDev": "0.08",
            "color": "251,191,36",
        },
        {
            "id": "truck",
            "vClass": "truck",
            "length": "9.0",
            "maxSpeed": f"{9.40 * sm:.2f}",
            "accel": "1.2",
            "decel": "3.1",
            "sigma": "0.45",
            "speedFactor": f"{0.76 * sm:.2f}",
            "speedDev": "0.08",
            "color": "168,85,247",
        },
        {
            "id": "ambulance",
            "vClass": "emergency",
            "guiShape": "emergency",
            "length": "6.2",
            "maxSpeed": "18.50",
            "accel": "3.6",
            "decel": "5.5",
            "sigma": "0.1",
            "speedFactor": "1.28",
            "color": "239,68,68",
        },
    ]
    for vt in vtypes:
        ET.SubElement(root, "vType", vt)

    # Emit route definitions
    for rid, edges, _ in resolved_routes:
        ET.SubElement(root, "route", {"id": rid, "edges": " ".join(edges)})
    ET.SubElement(root, "route", {"id": "amb_route", "edges": " ".join(amb_edges)})

    # Generate individual vehicles sorted by departure time (SUMO requirement)
    duration_min = max(1.0, (cfg.end_time_sec - cfg.begin_time_sec) / 60.0)
    base_rate = _DENSITY_RATES_VEH_PER_MIN.get(cfg.density, 26.0)
    target_count = max(10, int(round(base_rate * duration_min * cfg.density_multiplier)))

    events: List[Tuple[float, str, str, str]] = []
    for i in range(target_count):
        depart = round(rng.uniform(cfg.begin_time_sec, cfg.end_time_sec), 1)
        vtype = _pick_vehicle_type(rng, cfg)
        rid = rng.choices(route_ids, weights=route_weights, k=1)[0]
        events.append((depart, f"veh_{i:04d}", vtype, rid))

    # Add dedicated emergency ambulance
    amb_depart = round(max(cfg.begin_time_sec, min(cfg.end_time_sec - 5.0, cfg.ambulance_depart_sec)), 1)
    events.append((amb_depart, ambulance_id, "ambulance", "amb_route"))
    events.sort(key=lambda item: (item[0], 0 if item[1] == ambulance_id else 1, item[1]))

    for depart, vid, vtype, rid in events:
        depart_lane = "1" if vtype == "ambulance" else ("0" if vtype in ("bus", "truck") else "best")
        ET.SubElement(
            root,
            "vehicle",
            {
                "id": vid,
                "type": vtype,
                "route": rid,
                "depart": f"{depart:.1f}",
                "departLane": depart_lane,
                "departSpeed": "max",
            },
        )

    routes_dir = simulation_dir / "routes"
    scenarios_dir = simulation_dir / "scenarios"
    routes_dir.mkdir(parents=True, exist_ok=True)
    scenarios_dir.mkdir(parents=True, exist_ok=True)

    route_file = routes_dir / "generated_runtime.rou.xml"
    cfg_file = scenarios_dir / "generated_runtime.sumocfg"

    ET.indent(root, space="    ")
    ET.ElementTree(root).write(route_file, encoding="utf-8", xml_declaration=True)

    # Write matching .sumocfg
    cfg_root = ET.Element(
        "configuration",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "http://sumo.dlr.de/xsd/sumoConfiguration.xsd",
        },
    )
    inp = ET.SubElement(cfg_root, "input")
    ET.SubElement(inp, "net-file", {"value": "../networks/corridor.net.xml"})
    ET.SubElement(inp, "route-files", {"value": "../routes/generated_runtime.rou.xml"})

    t_el = ET.SubElement(cfg_root, "time")
    ET.SubElement(t_el, "begin", {"value": str(int(cfg.begin_time_sec))})
    ET.SubElement(t_el, "end", {"value": str(int(cfg.end_time_sec))})
    ET.SubElement(t_el, "step-length", {"value": str(step_length)})

    p_el = ET.SubElement(cfg_root, "processing")
    ET.SubElement(p_el, "time-to-teleport", {"value": "120"})
    ET.SubElement(p_el, "ignore-route-errors", {"value": "false"})

    r_el = ET.SubElement(cfg_root, "report")
    ET.SubElement(r_el, "verbose", {"value": "false"})
    ET.SubElement(r_el, "no-step-log", {"value": "true"})
    ET.SubElement(r_el, "duration-log.disable", {"value": "true"})

    ET.indent(cfg_root, space="    ")
    ET.ElementTree(cfg_root).write(cfg_file, encoding="utf-8", xml_declaration=True)

    return GeneratedScenarioFiles(
        route_file=route_file,
        config_file=cfg_file,
        total_vehicles=len(events),
        ambulance_route_edges=amb_edges,
        ambulance_id=ambulance_id,
        random_seed=cfg.random_seed,
    )
