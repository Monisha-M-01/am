"""End-to-end integration tests driving a real Eclipse SUMO + TraCI session across all 5 junctions."""

import json

import pytest

from backend.app.core.config import get_settings
from backend.app.models.simulation import ScenarioInfo, SimulationStatus, TrafficGenerationConfig
from backend.app.routing.corridor_router import CorridorRouter
from backend.app.simulation.engine import SumoSimulationEngine
from backend.app.simulation.network_loader import load_sumo_network
from backend.app.simulation.osm_loader import load_corridor_config
from backend.app.simulation.traffic_generator import generate_runtime_scenario


def test_live_sumo_traci_preemption_across_all_five_junctions() -> None:
    settings = get_settings()
    if not settings.resolve_sumo_binary():
        pytest.skip("Eclipse SUMO binary not installed in this environment.")

    cfg = load_corridor_config(settings)
    net = load_sumo_network(
        settings.network_file,
        settings.signal_config_file,
        origin_meta={"node_id": cfg.origin_node_id, "name": cfg.origin_name, "role": cfg.origin_role},
        dest_meta={"node_id": cfg.dest_node_id, "name": cfg.dest_name, "role": cfg.dest_role},
        corridor_meta={"corridor_id": cfg.corridor_id, "corridor_name": cfg.corridor_name, "city": cfg.city},
    )
    router = CorridorRouter(net)

    tcfg = TrafficGenerationConfig(
        density="moderate",
        density_multiplier=1.0,
        begin_time_sec=0,
        end_time_sec=260,
        speed_multiplier=1.0,
        passenger_share=75,
        bus_share=15,
        truck_share=10,
        random_seed=12345,
        ambulance_origin="W0",
        ambulance_destination="E0",
        ambulance_depart_sec=12,
    )
    gen = generate_runtime_scenario(
        network=net,
        router=router,
        simulation_dir=settings.simulation_path,
        cfg=tcfg,
        ambulance_id="AMB-01",
    )
    assert gen.ambulance_route_edges == ["W0_J1", "J1_J2", "J2_J3", "J3_J4", "J4_J5", "J5_E0"]

    with settings.scenarios_catalog_file.open("r", encoding="utf-8") as fh:
        catalog = json.load(fh)["scenarios"]
    gw_raw = next(s for s in catalog if s["id"] == "city_corridor_green_wave")
    scenario = ScenarioInfo(**gw_raw).model_copy(update={"duration_sec": 260})

    engine = SumoSimulationEngine(settings, net, cfg)
    try:
        snap = engine.start(
            scenario,
            preemption_enabled=True,
            tick_delay_sec=0.1,
            custom_config_file=gen.config_file,
            random_seed=tcfg.random_seed,
        )
        assert snap.status == SimulationStatus.RUNNING

        # Step up to 240s so AMB-01 traverses all 5 junctions (J1..J5) and every signal restores
        for _ in range(240):
            snap = engine.step_once()
            if snap.status == SimulationStatus.COMPLETED:
                break

        amb = next(a for a in snap.ambulances if a.id == "AMB-01")
        assert amb.status == "arrived", f"Expected AMB-01 to arrive, got {amb.status} at t={snap.sim_time_sec}"
        assert amb.route_junctions == ["W0", "J1", "J2", "J3", "J4", "J5", "E0"]

        # Assert ALL 5 signalized junctions were preempted, logged, and safely restored
        logged_junctions = {rec.junction_id for rec in snap.preemption_logs}
        assert logged_junctions == {"J1", "J2", "J3", "J4", "J5"}, (
            f"Expected all 5 junctions preempted, got {sorted(logged_junctions)}"
        )
        for rec in snap.preemption_logs:
            assert rec.request_time_sec >= 0
            assert rec.green_activation_time_sec is not None
            assert rec.pedestrian_clearance_completed is True
            assert rec.ambulance_crossing_time_sec is not None
            assert rec.restoration_time_sec is not None

        # Verify edge congestion telemetry is live and valid
        assert len(snap.edge_congestion) > 0
        assert all(c.congestion_level in {"low", "moderate", "heavy"} for c in snap.edge_congestion)

        # Verify simulated nearby-driver V2X alerts fired and signal telemetry is populated
        assert len(snap.driver_alerts) > 0
        assert all(a.delivery_status == "DELIVERED_SIMULATED" for a in snap.driver_alerts)
        assert all(a.channel == "SIMULATED_V2X_BROADCAST" for a in snap.driver_alerts)
        assert snap.summary.cleared_junctions_count == 5
        assert snap.summary.nearby_alert_count == len(snap.driver_alerts)
        assert all(tl.mode in {"normal", "emergency"} for tl in snap.traffic_lights)
        assert any(tl.phase_remaining_sec is not None for tl in snap.traffic_lights)

        # Verify reset clears logs and telemetry
        reset_snap = engine.reset()
        assert reset_snap.status == SimulationStatus.IDLE
        assert reset_snap.preemption_logs == []
        assert reset_snap.driver_alerts == []
    finally:
        engine.stop()
