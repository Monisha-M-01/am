"""End-to-end live Eclipse SUMO + TraCI test for sequential two-journey missions.

Verifies:
  1. Stage 1 selects the available ambulance with shortest connected road distance.
  2. Runtime SUMO route starts ONLY on Leg 1 (Depot -> Accident), not combined.
  3. Ambulance physically halts at the accident edge and enters ARRIVED -> VICTIM_PICKUP.
  4. Hospital journey (Leg 2) does NOT start before pickup_duration_sec finishes.
  5. After pickup, ambulance switches via TraCI setRoute + resume onto Leg 2 (Accident -> Hospital).
  6. Pre-emption activates and restores signals on BOTH legs (when signals exist on each).
  7. Upon hospital arrival, mission marks COMPLETED, signals restore, and depot enters 'returning'.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from backend.app.core.config import get_settings
from backend.app.models.simulation import (
    MissionStage,
    ScenarioInfo,
    TrafficGenerationConfig,
)
from backend.app.simulation.emergency_planner import (
    DynamicEmergencyPlanner,
    write_dynamic_bengaluru_scenario,
)
from backend.app.simulation.engine import SumoSimulationEngine
from backend.app.simulation.network_loader import (
    attach_depots_to_network,
    attach_hospitals_to_network,
    load_sumo_network,
)


def _find_two_leg_signalized_incident(planner: DynamicEmergencyPlanner):
    """Find a real Bengaluru incident that has >=1 signal on BOTH Leg 1 and Leg 2."""
    for seed in [2026, 3001, 4012, 5123, 6234, 7345, 8456, 9567, 1234, 5678, 9012, 2468, 1357]:
        inc = planner.generate_random_emergency(seed=seed)
        if len(inc.leg1_signals) >= 1 and len(inc.leg2_signals) >= 1:
            if inc.leg1_distance_m <= 2500 and inc.leg2_distance_m <= 2500:
                return inc
    # Fallback: accept any incident with >=1 signal on both legs
    for seed in range(100, 140):
        inc = planner.generate_random_emergency(seed=seed)
        if len(inc.leg1_signals) >= 1 and len(inc.leg2_signals) >= 1:
            return inc
    raise RuntimeError("Could not find a Bengaluru incident with signals on both legs.")


def test_sequential_two_journey_live_sumo_mission() -> None:
    settings = get_settings()
    if not settings.resolve_sumo_binary():
        pytest.skip("Eclipse SUMO binary not available.")

    bengaluru_net = settings.simulation_path / "networks" / "bengaluru.net.xml"
    if not bengaluru_net.exists():
        pytest.skip("Cached Bengaluru OSM network not present.")

    # Use a short 5s pickup duration so the live SUMO integration test completes quickly
    test_settings = settings.model_copy(
        update={
            "pickup_duration_sec": 5.0,
            "preemption_enabled": True,
        }
    )

    net = load_sumo_network(bengaluru_net, network_source="osm_overpass_cached")
    attach_hospitals_to_network(
        net, test_settings.simulation_path / "networks" / "bengaluru_hospitals.json"
    )
    attach_depots_to_network(
        net, test_settings.simulation_path / "networks" / "bengaluru_depots.json"
    )
    planner = DynamicEmergencyPlanner(net)
    incident = _find_two_leg_signalized_incident(planner)

    # Verify Stage 1 selected shortest connected road-network DISTANCE (not straight-line)
    winner = next(c for c in incident.dispatch_candidates if c.selected)
    for c in incident.dispatch_candidates:
        if c.reachable and c.distance_m is not None and c.distance_m >= 120.0:
            assert winner.distance_m <= c.distance_m + 1e-3

    # Write sequential runtime scenario (Leg 1 only at departure!)
    traffic_cfg = TrafficGenerationConfig(
        density="low",
        random_seed=4242,
        begin_time_sec=0,
        end_time_sec=900,
        ambulance_depart_sec=2.0,
    )
    files = write_dynamic_bengaluru_scenario(
        network=net,
        planner=planner,
        incident=incident,
        simulation_dir=test_settings.simulation_path,
        traffic_cfg=traffic_cfg,
        ambulance_id=incident.dispatched_ambulance_id,
        step_length=test_settings.sumo_step_length,
        sequential_legs=True,
    )

    # Verify SUMO route file starts ONLY on Leg 1 edges (NOT combined Leg 1 + Leg 2)
    tree = ET.parse(files.route_file)
    amb_route_el = next(
        el for el in tree.getroot().findall("route") if el.attrib.get("id") == "amb_route"
    )
    written_edges = amb_route_el.attrib["edges"].split()
    assert written_edges == incident.leg1_edges
    assert written_edges != incident.route_edges

    scenario = ScenarioInfo(
        id="seq_test_bengaluru",
        name="Sequential Two-Journey Test",
        description="Live SUMO sequential 2-leg mission verification.",
        config_file="bengaluru_runtime.sumocfg",
        duration_sec=900,
        default_preemption=True,
        ambulances=[incident.dispatched_ambulance_id],
        demand_level="low",
    )

    engine = SumoSimulationEngine(test_settings, net)
    engine.emergency_planner = planner
    engine.set_active_emergency(incident)

    seen_stages: list[MissionStage] = []
    pickup_ticks = 0
    saw_pickup_blocking_leg2 = False
    leg2_route_verified = False
    leg1_tls_ids = {s.id for s in incident.leg1_signals}
    leg2_tls_ids = {s.id for s in incident.leg2_signals}

    snap = engine.start(
        scenario=scenario,
        preemption_enabled=True,
        tick_delay_sec=0.05,
        custom_config_file=files.config_file,
        random_seed=4242,
    )
    assert snap.active_emergency is not None
    assert snap.active_emergency.mission_stage == MissionStage.DISPATCHED
    assert snap.active_emergency.active_leg == "leg1"
    seen_stages.append(snap.active_emergency.mission_stage)

    try:
        for _ in range(900):
            snap = engine.step_once()
            emg = snap.active_emergency
            assert emg is not None
            if not seen_stages or seen_stages[-1] != emg.mission_stage:
                seen_stages.append(emg.mission_stage)

            if emg.mission_stage == MissionStage.VICTIM_PICKUP:
                pickup_ticks += 1
                if emg.pickup_remaining_sec > 0.0:
                    assert emg.active_leg == "pickup"
                    assert emg.active_leg != "leg2"
                    saw_pickup_blocking_leg2 = True

            if emg.mission_stage == MissionStage.EN_ROUTE_TO_HOSPITAL and not leg2_route_verified:
                assert emg.active_leg == "leg2"
                assert emg.leg1_actual_time_sec is not None and emg.leg1_actual_time_sec > 0.0
                # Confirm SUMO's live route for the ambulance matches Leg 2 edges
                with engine._lock:
                    if engine._connected and engine._traci is not None:
                        live_ids = engine._traci.vehicle.getIDList()
                        if incident.dispatched_ambulance_id in live_ids:
                            live_route = list(
                                engine._traci.vehicle.getRoute(incident.dispatched_ambulance_id)
                            )
                            live_idx = int(
                                engine._traci.vehicle.getRouteIndex(incident.dispatched_ambulance_id)
                            )
                            remaining_route = live_route[max(0, live_idx):]
                            assert remaining_route[0] == incident.emergency_edge_id
                            assert remaining_route == emg.leg2_edges
                            leg2_route_verified = True

            if emg.mission_stage == MissionStage.COMPLETED:
                break

        final_emg = snap.active_emergency
        assert final_emg is not None
        assert MissionStage.EN_ROUTE_TO_ACCIDENT in seen_stages, f"Stages: {seen_stages}"
        assert MissionStage.ARRIVED in seen_stages, f"Stages: {seen_stages}"
        assert MissionStage.VICTIM_PICKUP in seen_stages, f"Stages: {seen_stages}"
        assert MissionStage.EN_ROUTE_TO_HOSPITAL in seen_stages, f"Stages: {seen_stages}"
        assert MissionStage.HOSPITAL_ARRIVAL in seen_stages, f"Stages: {seen_stages}"
        assert final_emg.mission_stage == MissionStage.COMPLETED, f"Stages: {seen_stages}"
        assert final_emg.active_leg == "completed"
        assert saw_pickup_blocking_leg2
        assert pickup_ticks >= 4
        assert leg2_route_verified
        assert final_emg.leg1_actual_time_sec is not None and final_emg.leg1_actual_time_sec > 0.0
        assert final_emg.leg2_actual_time_sec is not None and final_emg.leg2_actual_time_sec > 0.0

        # Confirm depot entered 'returning' status before becoming available again
        dispatched_depot = next(
            d for d in snap.depots if d.ambulance_id == incident.dispatched_ambulance_id
        )
        assert dispatched_depot.availability == "returning"
        assert all(
            d.availability == "available"
            for d in snap.depots
            if d.ambulance_id != incident.dispatched_ambulance_id
        )

        # Confirm preemption fired on BOTH legs and signals restored
        logs = engine._preemption.get_all_logs()
        preempted_ids = {r.junction_id for r in logs if r.ambulance_id == incident.dispatched_ambulance_id}
        assert preempted_ids & leg1_tls_ids, (
            f"Expected preemption on Leg 1 signals {leg1_tls_ids}, got {preempted_ids}"
        )
        assert preempted_ids & leg2_tls_ids, (
            f"Expected preemption on Leg 2 signals {leg2_tls_ids}, got {preempted_ids}"
        )
        restored_logs = [
            r for r in logs if r.ambulance_id == incident.dispatched_ambulance_id and r.restoration_time_sec is not None
        ]
        assert len(restored_logs) >= 2, f"Expected restored signals on both legs, logs={logs}"

        # Stage 1 road distance matches sum of Leg 1 edges (not straight-line)
        assert abs(final_emg.leg1_distance_m - sum(net.edges[e].length_m for e in final_emg.leg1_edges)) < 2.0
        assert abs(final_emg.leg2_distance_m - sum(net.edges[e].length_m for e in final_emg.leg2_edges)) < 2.0
    finally:
        engine.stop()
