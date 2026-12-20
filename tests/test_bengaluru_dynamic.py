"""Tests for dynamic real Bengaluru OpenStreetMap emergency routes & live SUMO runs."""

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.main import create_app


def test_three_distinct_random_bengaluru_emergency_routes_and_live_sumo() -> None:
    settings = get_settings()
    bengaluru_net = settings.simulation_path / "networks" / "bengaluru.net.xml"
    if not bengaluru_net.exists():
        pytest.skip("Cached Bengaluru OSM network not present.")

    app = create_app()
    with TestClient(app) as client:
        # Hospitals endpoint returns cached real OSM Bengaluru hospitals
        r_hosp = client.get("/api/hospitals")
        assert r_hosp.status_code == 200
        hospitals = r_hosp.json()
        assert len(hospitals) >= 15

        # Generate 3 distinct random emergency routes across different seeds
        routes = []
        for seed in (1001, 2022, 3033):
            r = client.post("/api/emergency/random", json={"seed": seed})
            assert r.status_code == 200, r.text
            inc = r.json()
            assert inc["data_source"] == "osm_overpass_cached"
            assert inc["seed"] == seed
            assert len(inc["route_edges"]) >= 3
            assert len(inc["route_geometry"]) >= 4
            assert inc["route_distance_m"] >= inc["straight_line_distance_m"] * 0.9
            assert inc["selected_hospital"]["name"]
            assert len(inc["route_signals"]) >= 1
            routes.append(inc)

        # Ensure all 3 start on genuinely different road edges
        start_edges = {r["emergency_edge_id"] for r in routes}
        assert len(start_edges) == 3, f"Expected 3 distinct start edges, got {start_edges}"

        # Execute live SUMO + TraCI simulation on the 3rd random Bengaluru emergency route
        if settings.resolve_sumo_binary():
            r_start = client.post(
                "/api/simulation/start",
                json={
                    "scenario_id": "city_corridor_green_wave",
                    "preemption_enabled": True,
                    "tick_delay_sec": 0.05,
                },
            )
            assert r_start.status_code == 200, r_start.text
            assert r_start.json()["snapshot"]["status"] == "running"

            # Verify ambulance & dynamic signals appear in live state
            r_state = client.get("/api/simulation/state")
            assert r_state.status_code == 200
            snap = r_state.json()
            assert snap["active_emergency"]["incident_id"] == routes[-1]["incident_id"]
            # During Leg 1, the active signal list shows ONLY Leg 1 ordered signals
            expected_tls = routes[-1]["leg1_signals"] or routes[-1]["route_signals"]
            assert len(snap["traffic_lights"]) == len(expected_tls)
            assert (
                len(routes[-1]["leg1_signals"]) + len(routes[-1]["leg2_signals"])
                == len(routes[-1]["route_signals"])
            )

            r_reset = client.post("/api/simulation/reset")
            assert r_reset.status_code == 200
            assert r_reset.json()["snapshot"]["status"] == "idle"
