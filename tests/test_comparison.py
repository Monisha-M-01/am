"""End-to-end tests for independent paired Normal vs Green Corridor SUMO benchmarking."""

import math

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.main import create_app
from backend.app.models.simulation import ComparisonRequest
from backend.app.simulation.benchmark import report_to_csv


def test_paired_multiseed_sumo_comparison_and_exports() -> None:
    settings = get_settings()
    if not settings.resolve_sumo_binary():
        pytest.skip("Eclipse SUMO binary not installed in this environment.")

    app = create_app()
    with TestClient(app) as client:
        # Before running, latest returns 404 honestly
        assert client.get("/api/comparison/latest").status_code == 404

        req = ComparisonRequest(
            seeds=[101, 202],
            density="moderate",
            density_multiplier=1.0,
            speed_multiplier=1.0,
            duration_sec=260.0,
            ambulance_origin="W0",
            ambulance_destination="E0",
            ambulance_depart_sec=15.0,
        )
        r_run = client.post("/api/comparison/run", json=req.model_dump())
        assert r_run.status_code == 200, r_run.text
        report = r_run.json()

        assert "Simulated" in report["disclaimer"]
        assert len(report["paired_runs"]) == 2

        state = client.get("/api/simulation/state").json()
        active_emg = state.get("active_emergency")
        if active_emg and active_emg.get("route_signals"):
            expected_ids = {s["id"] for s in active_emg["route_signals"]}
            assert len(report["per_junction"]) == len(expected_ids)
            assert {j["junction_id"] for j in report["per_junction"]} == expected_ids
        else:
            assert len(report["per_junction"]) == 5
            assert {j["junction_id"] for j in report["per_junction"]} == {
                "J1", "J2", "J3", "J4", "J5"
            }

        # Verify exact math of the required formula for every paired seed
        for p in report["paired_runs"]:
            n = p["normal"]
            g = p["green_corridor"]
            assert n["preemption_enabled"] is False
            assert n["driver_alerts_enabled"] is False
            assert g["preemption_enabled"] is True
            assert g["driver_alerts_enabled"] is True
            assert n["seed"] == g["seed"] == p["seed"]
            assert n["total_travel_time_sec"] > 0
            assert g["total_travel_time_sec"] > 0

            expected_saved = round(n["total_travel_time_sec"] - g["total_travel_time_sec"], 2)
            assert math.isclose(p["travel_time_saved_sec"], expected_saved, abs_tol=0.02)

            expected_pct = round(
                ((n["total_travel_time_sec"] - g["total_travel_time_sec"])
                 / n["total_travel_time_sec"]) * 100.0,
                2,
            )
            assert math.isclose(p["travel_time_reduction_pct"], expected_pct, abs_tol=0.02)

        # Verify latest + CSV/JSON exports
        r_latest = client.get("/api/comparison/latest")
        assert r_latest.status_code == 200

        r_csv = client.get("/api/comparison/export?format=csv")
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers["content-type"]
        assert "travel_time_reduction_pct" in r_csv.text
        for j in report["per_junction"]:
            assert j["junction_id"] in r_csv.text

        r_json = client.get("/api/comparison/export?format=json")
        assert r_json.status_code == 200
        assert r_json.json()["summary"]["num_seeds"] == 2
        assert callable(report_to_csv)
