"""Validation suite verifying 6 spaced simulated Bengaluru depots & 10 valid 2-leg emergencies."""

import math

import pytest

from backend.app.core.config import get_settings
from backend.app.simulation.emergency_planner import DynamicEmergencyPlanner
from backend.app.simulation.network_loader import (
    attach_depots_to_network,
    attach_hospitals_to_network,
    load_sumo_network,
)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def test_six_separated_depots_and_ten_valid_two_leg_emergencies() -> None:
    settings = get_settings()
    bengaluru_net = settings.simulation_path / "networks" / "bengaluru.net.xml"
    if not bengaluru_net.exists():
        pytest.skip("Cached Bengaluru OSM network not present.")

    net = load_sumo_network(bengaluru_net, network_source="osm_overpass_cached")
    hospitals = attach_hospitals_to_network(
        net, settings.simulation_path / "networks" / "bengaluru_hospitals.json"
    )
    depots = attach_depots_to_network(
        net, settings.simulation_path / "networks" / "bengaluru_depots.json"
    )

    assert len(depots) == 6
    assert len({d.snapped_edge_id for d in depots}) == 6
    assert len({d.ambulance_id for d in depots}) == 6
    assert all(d.is_simulated for d in depots)
    assert all(d.home_depot_id == d.id for d in depots)
    # Must never snap to SUMO-synthesized ramp stubs
    assert all("AddedOnRamp" not in d.snapped_edge_id for d in depots)
    assert all("AddedOffRamp" not in d.snapped_edge_id for d in depots)

    # Confirm genuine geographical separation across Bengaluru bbox (>= 1.2 km min)
    for i in range(len(depots)):
        for j in range(i + 1, len(depots)):
            dist = _haversine_m(depots[i].lat, depots[i].lon, depots[j].lat, depots[j].lon)
            assert dist >= 1200.0, f"Depots {depots[i].id} and {depots[j].id} too close: {dist:.0f}m"

    hosp_ids = {h.id for h in hospitals}
    planner = DynamicEmergencyPlanner(net)

    seeds = [1101, 2202, 3303, 4404, 5505, 6606, 7707, 8808, 9909, 10101]
    incidents = []
    prev_edge = None
    for s in seeds:
        inc = planner.generate_random_emergency(seed=s, exclude_edge_id=prev_edge)
        prev_edge = inc.emergency_edge_id

        assert inc.emergency_edge_id in net.edges
        assert inc.selected_hospital.id in hosp_ids
        assert inc.leg1_edges[-1] == inc.emergency_edge_id
        assert inc.leg2_edges[0] == inc.emergency_edge_id
        assert inc.route_edges == inc.leg1_edges + inc.leg2_edges[1:]
        assert inc.selection_reason
        assert len(inc.dispatch_candidates) == 6
        assert sum(1 for c in inc.dispatch_candidates if c.selected) == 1

        # Turn-legal SUMO route transitions
        for a, b in zip(inc.route_edges, inc.route_edges[1:]):
            assert b in net.edge_connections.get(a, []), f"Illegal turn {a} -> {b}"

        # Winner truly has minimum connected road-network DISTANCE among reachable depots
        winner = next(c for c in inc.dispatch_candidates if c.selected)
        for c in inc.dispatch_candidates:
            if c.reachable and c.distance_m is not None and c.distance_m >= 120.0:
                assert winner.distance_m <= c.distance_m + 1e-3

        assert all(st.leg in ("to_emergency", "to_hospital") for st in inc.route_signals)
        incidents.append(inc)

    assert len({i.emergency_edge_id for i in incidents}) == 10
    # Verify natural Dijkstra winners span multiple depots without forcing artificial picks
    assert len({i.dispatched_depot.id for i in incidents}) >= 2
