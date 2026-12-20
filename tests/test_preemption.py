"""Unit tests verifying the 8-state safety-verified Green Corridor preemption FSM."""

from backend.app.models.simulation import PreemptionState
from backend.app.simulation.preemption import GreenCorridorPreemptionController


class _FakeTrafficLight:
    def __init__(self, initial_state: str = "rrrrGGGgrrrrGGGg") -> None:
        self.state = initial_state
        self.program = "0"
        self.phase = 2
        self.history: list[tuple[str, str]] = []

    def getIDList(self):
        return ["J1"]

    def getProgram(self, _tls_id):
        return self.program

    def getPhase(self, _tls_id):
        return self.phase

    def setProgram(self, _tls_id, prog):
        self.program = prog
        self.state = "GGGgrrrrGGGgrrrr"
        self.history.append(("PROGRAM", prog))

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
        # SAFETY INVARIANT: conflicting green (indices 4..7, 12..15) must never
        # jump directly from G/g to priority green G/g without passing y and r.
        prev = self.state
        conflict_idx = [4, 5, 6, 7, 12, 13, 14, 15]
        priority_idx = [0, 1, 2, 3, 8, 9, 10, 11]
        if any(prev[i] in ("G", "g") for i in conflict_idx):
            assert not any(
                new_state[i] in ("G", "g") for i in priority_idx
            ), f"Unsafe green->green jump: {prev} -> {new_state}"
        self.state = new_state
        self.history.append(("STATE", new_state))


class _FakeVehicle:
    def __init__(self, upcoming, road_id="W0_J1", speed=14.0):
        self.upcoming = upcoming
        self.road_id = road_id
        self.speed = speed

    def getNextTLS(self, _vid):
        return self.upcoming

    def getRoadID(self, _vid):
        return self.road_id

    def getSpeed(self, _vid):
        return self.speed

    def getRoute(self, _vid):
        return ["W0_J1", "J1_J2"]

    def getRouteIndex(self, _vid):
        return 0


class _FakeTraCI:
    def __init__(self):
        self.trafficlight = _FakeTrafficLight()
        self.vehicle = _FakeVehicle([("J1", 0, 220.0, "r")])


def test_full_8_state_sequence_safety_and_audit_log() -> None:
    fake = _FakeTraCI()
    ctrl = GreenCorridorPreemptionController(
        lookahead_meters=300.0,
        min_green_sec=6.0,
        yellow_interval_sec=3.0,
        all_red_clearance_sec=2.0,
        pedestrian_clearance_sec=3.0,
        emergency_green_duration_sec=10.0,
        max_priority_duration_sec=45.0,
        hold_buffer_sec=2.0,
        enabled=True,
    )
    ctrl.initialize(fake, sim_time=0.0)
    is_corr = lambda eid: eid in {"W0_J1", "J2_J1"}

    seen_states: list[PreemptionState] = [ctrl.get_signal_state("J1").state]

    # Step 1..60 second-by-second
    for t in range(1, 61):
        if t == 20:
            # Ambulance crosses junction J1 at t=20s
            fake.vehicle.upcoming = []
        ctrl.step(fake, float(t), ["AMB-01"], is_corr)
        st = ctrl.get_signal_state("J1").state
        if st != seen_states[-1]:
            seen_states.append(st)

    expected_prefix = [
        PreemptionState.NORMAL,
        PreemptionState.PREEMPTION_REQUESTED,
        PreemptionState.YELLOW_TRANSITION,
        PreemptionState.ALL_RED_CLEARANCE,
        PreemptionState.EMERGENCY_GREEN,
        PreemptionState.AMBULANCE_CLEARED,
        PreemptionState.RESTORING_NORMAL,
        PreemptionState.NORMAL_RESTORED,
        PreemptionState.NORMAL,
    ]
    assert seen_states == expected_prefix

    # Verify complete audit log record
    logs = ctrl.get_all_logs()
    assert len(logs) == 1
    rec = logs[0]
    assert rec.junction_id == "J1"
    assert rec.ambulance_id == "AMB-01"
    assert rec.request_time_sec == 1.0
    assert rec.yellow_transition_time_sec == 6.0  # waited for min_green_sec=6.0!
    assert rec.all_red_clearance_time_sec == 9.0  # after 3s yellow!
    assert rec.pedestrian_clearance_completed is True
    assert rec.green_activation_time_sec == 12.0  # after max(2s all-red, 3s ped clearance)!
    assert rec.ambulance_crossing_time_sec == 20.0
    assert rec.restoration_transition_time_sec == 22.0  # after 2s hold buffer
    assert rec.restoration_time_sec == 27.0  # after 3s exit yellow + 2s all-red
    assert rec.current_state == PreemptionState.NORMAL_RESTORED


def test_max_priority_duration_triggers_safe_abort() -> None:
    fake = _FakeTraCI()
    ctrl = GreenCorridorPreemptionController(
        lookahead_meters=300.0,
        min_green_sec=2.0,
        yellow_interval_sec=2.0,
        all_red_clearance_sec=1.0,
        pedestrian_clearance_sec=1.0,
        max_priority_duration_sec=12.0,
        enabled=True,
    )
    ctrl.initialize(fake, sim_time=0.0)
    is_corr = lambda eid: eid in {"W0_J1", "J2_J1"}

    # Ambulance stays stuck inside approach zone forever
    for t in range(1, 30):
        ctrl.step(fake, float(t), ["AMB-01"], is_corr)

    logs = ctrl.get_all_logs()
    assert len(logs) >= 1
    aborted = [r for r in logs if r.abort_reason == "max_priority_duration_exceeded"]
    assert len(aborted) >= 1
