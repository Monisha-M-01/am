"""API smoke tests for FastAPI REST endpoints and WebSocket initial sync."""

from fastapi.testclient import TestClient

from backend.app.main import create_app


def test_health_and_metadata_endpoints() -> None:
    app = create_app()
    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        health = r_health.json()
        assert health["network_loaded"] is True
        assert health["safety_mode"] == "simulation_only_no_hardware"

        r_root_health = client.get("/health")
        assert r_root_health.status_code == 200

        r_scenarios = client.get("/api/scenarios")
        assert r_scenarios.status_code == 200
        assert len(r_scenarios.json()) >= 3

        r_net = client.get("/api/network")
        assert r_net.status_code == 200
        assert len(r_net.json()["traffic_lights"]) >= 5

        r_routes = client.get("/api/routing/compare?origin=W0&destination=E0&preemption=true")
        assert r_routes.status_code == 200

        r_state = client.get("/api/simulation/state")
        assert r_state.status_code == 200
        assert r_state.json()["status"] == "idle"

        r_veh = client.get("/api/simulation/vehicles")
        assert r_veh.status_code == 200
        assert r_veh.json()["count"] == 0

        r_sig = client.get("/api/simulation/signals")
        assert r_sig.status_code == 200
        assert r_sig.json()["count"] >= 1

        r_cong = client.get("/api/simulation/congestion")
        assert r_cong.status_code == 200
        assert "low_edges" in r_cong.json()

        r_plogs = client.get("/api/simulation/preemption-logs")
        assert r_plogs.status_code == 200
        assert r_plogs.json()["count"] == 0

        r_alerts = client.get("/api/simulation/driver-alerts")
        assert r_alerts.status_code == 200
        assert r_alerts.json()["count"] == 0
        assert "No real SMS" in r_alerts.json()["safety_note"]

        r_rad = client.post("/api/simulation/alert-radius", json={"radius_meters": 220})
        assert r_rad.status_code == 200
        assert r_rad.json()["snapshot"]["driver_alert_radius_m"] == 220.0

        r_reset = client.post("/api/simulation/reset")
        assert r_reset.status_code == 200
        assert r_reset.json()["ok"] is True


def test_websocket_sends_initial_snapshot_and_handles_ping() -> None:
    app = create_app()
    with TestClient(app) as client:
        with client.websocket_connect("/ws/simulation") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "snapshot"
            assert msg["data"]["status"] == "idle"
            ws.send_json({"action": "ping"})
            pong = ws.receive_json()
            assert pong["type"] == "pong"
