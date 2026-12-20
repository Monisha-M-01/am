"""Tests for compiled 5-junction SUMO network parsing, UTM projection, corridor config, and routing."""

from backend.app.core.config import get_settings
from backend.app.routing.corridor_router import CorridorRouter
from backend.app.simulation.network_loader import load_sumo_network
from backend.app.simulation.osm_loader import load_corridor_config


def test_load_compiled_sumo_network_and_honest_source_metadata() -> None:
    settings = get_settings()
    cfg = load_corridor_config(settings)
    net = load_sumo_network(
        settings.network_file,
        settings.signal_config_file,
        origin_meta={"node_id": cfg.origin_node_id, "name": cfg.origin_name, "role": cfg.origin_role},
        dest_meta={"node_id": cfg.dest_node_id, "name": cfg.dest_name, "role": cfg.dest_role},
        corridor_meta={"corridor_id": cfg.corridor_id, "corridor_name": cfg.corridor_name, "city": cfg.city},
        network_source="generated_test_network",
    )

    assert len(net.edges) > 30
    assert set(net.traffic_lights.keys()) == {"J1", "J2", "J3", "J4", "J5"}
    assert len(net.junctions) >= 21

    resp = net.to_response()
    assert 12.96 < resp.center.lat < 12.98
    assert 77.58 < resp.center.lon < 77.62
    assert resp.network_source == "generated_test_network"
    assert resp.signals_verified is False
    assert all(not tl.signal_verified for tl in resp.traffic_lights)
    assert resp.origin is not None and resp.origin.node_id == "W0"
    assert resp.destination is not None and resp.destination.node_id == "E0"


def test_route_comparison_returns_arterial_and_bypasses_with_junctions() -> None:
    settings = get_settings()
    net = load_sumo_network(settings.network_file, settings.signal_config_file)
    router = CorridorRouter(net)

    with_preempt = router.compare_corridor_routes("W0", "E0", preemption_enabled=True)
    without_preempt = router.compare_corridor_routes("W0", "E0", preemption_enabled=False)

    ids = {r.id for r in with_preempt.routes}
    assert "primary_arterial" in ids
    assert "north_bypass" in ids
    assert "south_bypass" in ids

    p_on = next(r for r in with_preempt.routes if r.id == "primary_arterial")
    p_off = next(r for r in without_preempt.routes if r.id == "primary_arterial")
    assert p_on.estimated_time_sec < p_off.estimated_time_sec
    assert p_on.signal_count == 5
    assert p_on.junctions == ["W0", "J1", "J2", "J3", "J4", "J5", "E0"]
    assert len(p_on.geometry) >= 2
