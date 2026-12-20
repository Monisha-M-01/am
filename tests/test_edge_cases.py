"""Comprehensive edge-case audit tests for Ambulance Green Corridor."""

import json

import pytest

from backend.app.core.config import get_settings
from backend.app.models.simulation import PreemptionState, ScenarioInfo, SimulationStatus
from backend.app.simulation.engine import SumoSimulationEngine
from backend.app.simulation.network_loader import load_sumo_network
from backend.app.simulation.osm_loader import load_corridor_config
from backend.app.simulation.preemption import GreenCorridorPreemptionController


class _AuditTLS:
    def __init__(self, initial_state: str = "rrrrGGGgrrrrGGGg", phase: int = 2) -> None:
        self.state = initial_state
        self.program = "0"
        self.phase = phase
        self.history: list[str] = []

    def getIDList(self):
        return ["J1"]

    def getProgram(self, _tls_id):
        return self.program

    def getPhase(self, _tls_id):
        return self.phase

    def setProgram(self, _tls_id, prog):
        self.program = prog
        self.state = "GGGgrrrrGGGgrrrr"

    def getControlledLinks(self, _tls_id):
        links = []
        for idx in range(16):
            if idx in (0, 1, 2, 3):
                links.append([("W0_J1_0", "J1_J2_0", "")])
            elif idx in (8, 9, 10, 11):
                links.append([("J2_J1_0", "J1_W0_0", "")])
            else:
                links.append([("N1_J1_0", "J1_S1_0", "")])
        return links

    def getRedYellowGreenState(self, _tls_id):
        return self.state

    def setRedYellowGreenState(self, _tls_id, new_state):
        # Safety invariant: conflicting green must never jump directly to priority green
        conflict_idx = [4, 5, 6, 7, 12, 13, 14, 15]
        priority_idx = [0, 1, 2, 3, 8, 9, 10, 11]
        if any(self.state[i] in ("G", "g") for i in conflict_idx):
            assert not any(
                new_state[i] in ("G", "g") for i in priority_idx
            ), f"Unsafe transition: {self.state} -> {new_state}"
        self.state = new_state
        self.history.append(new_state)


class _AuditVehicles:
    def __init__(self, state_map: dict[str, tuple[list, str, float]]) -> None:
        self.state_map = state_map

    def getNextTLS(self, vid):
        return self.state_map[vid][0]

    def getRoadID(self, vid):
        return self.state_map[vid][1]

    def getSpeed(self, vid):
        return self.state_map[vid][2]

    def getRoute(self, vid):
        return [self.state_map[vid][1], "J1_J2"]

    def getRouteIndex(self, _vid):
        return 0


class _AuditTraCI:
    def __init__(self, tls: _AuditTLS, vehicles: _AuditVehicles) -> None:
        self.trafficlight = tls
        self.vehicle = vehicles


def test_edge_case_already_green_direction_holds_without_red_flash() -> None:
    tls = _AuditTLS(initial_state="GGGGrrrrGGGGrrrr", phase=0)
    vehs = _AuditVehicles({"AMB-01": ([("J1", 0, 180.0, "G")], "W0_J1", 15.0)})
    fake = _AuditTraCI(tls, vehs)
    ctrl = GreenCorridorPreemptionController(
        lookahead_meters=300.0, min_green_sec=2.0, enabled=True
    )
    ctrl.initialize(fake, sim_time=0.0)
    is_corr = lambda eid: eid in {"W0_J1", "J2_J1"}

    ctrl.step(fake, 1.0, ["AMB-01"], is_corr)
    assert ctrl.get_signal_state("J1").state == PreemptionState.PREEMPTION_REQUESTED
    ctrl.step(fake, 3.0, ["AMB-01"], is_corr)
    assert ctrl.get_signal_state("J1").state == PreemptionState.EMERGENCY_GREEN
    # Never flashed all-red in front of an already-green corridor ambulance
    assert "rrrrrrrrrrrrrrrr" not in tls.history


def test_edge_case_two_compatible_ambulances_extend_green_seamlessly() -> None:
    tls = _AuditTLS(initial_state="GGGGrrrrGGGGrrrr", phase=0)
    vehs = _AuditVehicles(
        {
            "AMB-01": ([("J1", 0, 100.0, "G")], "W0_J1", 14.0),
            "AMB-02": ([("J1", 0, 260.0, "G")], "W0_J1", 14.0),
        }
    )
    fake = _AuditTraCI(tls, vehs)
    ctrl = GreenCorridorPreemptionController(
        lookahead_meters=300.0, min_green_sec=1.0, enabled=True
    )
    ctrl.initialize(fake, sim_time=0.0)
    is_corr = lambda eid: eid in {"W0_J1", "J2_J1"}

    ctrl.step(fake, 1.0, ["AMB-01", "AMB-02"], is_corr)
    ctrl.step(fake, 2.0, ["AMB-01", "AMB-02"], is_corr)
    assert ctrl.get_signal_state("J1").state == PreemptionState.EMERGENCY_GREEN

    # AMB-01 clears, AMB-02 is still approaching on the same compatible direction
    vehs.state_map["AMB-01"] = ([], "J1_J2", 14.0)
    ctrl.step(fake, 5.0, ["AMB-01", "AMB-02"], is_corr)
    assert ctrl.get_signal_state("J1").state == PreemptionState.EMERGENCY_GREEN
    assert ctrl.get_signal_state("J1").preempted_for == "AMB-02"


def test_edge_case_ambulance_stops_before_junction_safe_timeout() -> None:
    tls = _AuditTLS(initial_state="rrrrGGGgrrrrGGGg", phase=2)
    vehs = _AuditVehicles({"AMB-01": ([("J1", 0, 80.0, "r")], "W0_J1", 0.0)})
    fake = _AuditTraCI(tls, vehs)
    ctrl = GreenCorridorPreemptionController(
        lookahead_meters=300.0,
        min_green_sec=2.0,
        yellow_interval_sec=2.0,
        all_red_clearance_sec=1.0,
        pedestrian_clearance_sec=1.0,
        max_priority_duration_sec=10.0,
        enabled=True,
    )
    ctrl.initialize(fake, sim_time=0.0)
    is_corr = lambda eid: eid in {"W0_J1", "J2_J1"}

    for t in range(1, 25):
        ctrl.step(fake, float(t), ["AMB-01"], is_corr)

    aborted = [r for r in ctrl.get_all_logs() if r.abort_reason == "max_priority_duration_exceeded"]
    assert len(aborted) >= 1


def test_edge_case_ambulance_reroutes_before_transition_cancels_cleanly() -> None:
    tls = _AuditTLS(initial_state="rrrrGGGgrrrrGGGg", phase=2)
    vehs = _AuditVehicles({"AMB-01": ([("J1", 0, 200.0, "r")], "W0_J1", 12.0)})
    fake = _AuditTraCI(tls, vehs)
    ctrl = GreenCorridorPreemptionController(
        lookahead_meters=300.0, min_green_sec=6.0, enabled=True
    )
    ctrl.initialize(fake, sim_time=0.0)
    is_corr = lambda eid: eid in {"W0_J1", "J2_J1"}

    ctrl.step(fake, 1.0, ["AMB-01"], is_corr)
    assert ctrl.get_signal_state("J1").state == PreemptionState.PREEMPTION_REQUESTED

    # Ambulance abandons route before min_green finishes
    vehs.state_map["AMB-01"] = ([], "N0_N1", 12.0)
    ctrl.step(fake, 2.0, ["AMB-01"], is_corr)
    assert ctrl.get_signal_state("J1").state == PreemptionState.NORMAL
    assert ctrl.get_all_logs()[0].abort_reason == "ambulance_rerouted_or_cleared"
    assert tls.history == []


def test_edge_case_unexpected_sumo_disconnect_sets_error_state() -> None:
    settings = get_settings()
    cfg = load_corridor_config(settings)
    net = load_sumo_network(settings.network_file, settings.signal_config_file)
    engine = SumoSimulationEngine(settings, net, cfg)

    class _BrokenTraCI:
        def simulationStep(self):
            raise RuntimeError("FatalTraCIError: Connection closed by SUMO.")

        def close(self, wait=False):
            pass

    engine._traci = _BrokenTraCI()
    engine._connected = True
    engine.status = SimulationStatus.RUNNING

    snap = engine.step_once()
    assert snap.status == SimulationStatus.ERROR
    assert "Connection closed by SUMO" in (snap.error_message or "")
    assert engine._connected is False


def test_edge_case_pause_and_reset_during_live_sumo_preemption() -> None:
    settings = get_settings()
    if not settings.resolve_sumo_binary():
        pytest.skip("Eclipse SUMO binary not installed.")

    cfg = load_corridor_config(settings)
    net = load_sumo_network(
        settings.network_file,
        settings.signal_config_file,
        origin_meta={"node_id": cfg.origin_node_id, "name": cfg.origin_name, "role": cfg.origin_role},
        dest_meta={"node_id": cfg.dest_node_id, "name": cfg.dest_name, "role": cfg.dest_role},
        corridor_meta={"corridor_id": cfg.corridor_id, "corridor_name": cfg.corridor_name, "city": cfg.city},
    )
    with settings.scenarios_catalog_file.open("r", encoding="utf-8") as fh:
        gw_raw = next(s for s in json.load(fh)["scenarios"] if s["id"] == "city_corridor_green_wave")
    scenario = ScenarioInfo(**gw_raw)

    engine = SumoSimulationEngine(settings, net, cfg)
    try:
        engine.start(scenario, preemption_enabled=True, tick_delay_sec=0.1)
        # Step until at least one junction enters active preemption
        active_found = False
        snap = engine.get_snapshot()
        for _ in range(90):
            snap = engine.step_once()
            if any(tl.mode == "emergency" for tl in snap.traffic_lights):
                active_found = True
                break
        assert active_found, "Expected at least one junction to enter emergency mode"

        # Pause during active preemption
        paused = engine.pause()
        t_paused = paused.sim_time_sec
        assert paused.status == SimulationStatus.PAUSED
        # Stepping while paused must not advance time
        no_advance = engine.step_once()
        assert no_advance.sim_time_sec == t_paused

        # Resume and step once
        resumed = engine.resume()
        assert resumed.status == SimulationStatus.RUNNING
        after = engine.step_once()
        assert after.sim_time_sec == t_paused + 1.0

        # Reset while emergency phase may still be active
        reset_snap = engine.reset()
        assert reset_snap.status == SimulationStatus.IDLE
        assert reset_snap.sim_time_sec == 0.0
        assert reset_snap.vehicles == []
        assert reset_snap.preemption_logs == []
        assert reset_snap.driver_alerts == []
    finally:
        engine.stop()
