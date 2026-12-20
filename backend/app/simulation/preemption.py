"""Safety-verified 8-state Emergency Green Corridor signal pre-emption FSM.

Strictly restricted to local Eclipse SUMO via Python TraCI. Never connects to
real traffic signal controllers or external hardware.

State sequence per signal-controlled intersection:
  NORMAL
    -> PREEMPTION_REQUESTED  (ambulance entered approach zone; honors min green)
    -> YELLOW_TRANSITION     (conflicting vehicle greens -> yellow interval)
    -> ALL_RED_CLEARANCE     (all conflicting + pedestrian movements held red)
    -> EMERGENCY_GREEN       (ambulance direction green; conflicts held red)
    -> AMBULANCE_CLEARED     (crossing detected; brief safety clearance buffer)
    -> RESTORING_NORMAL      (emergency yellow -> all-red -> restore program)
    -> NORMAL_RESTORED       (audit record finalized; visible for 1 tick -> NORMAL)

Safety invariant:
  A conflicting green link is NEVER switched directly to another green phase
  without completing YELLOW_TRANSITION and ALL_RED_CLEARANCE (including
  pedestrian clearance timing).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

from backend.app.models.simulation import PreemptionLogRecord, PreemptionState


def _infer_direction_label(edge_id: str) -> str:
    """Derive human-readable approach direction from corridor/cross edge naming."""
    if "_" in edge_id:
        src, dst = edge_id.split("_", 1)
        if src.startswith("W") and dst.startswith("J"):
            return f"Eastbound ({edge_id})"
        if src.startswith("E") and dst.startswith("J"):
            return f"Westbound ({edge_id})"
        if src.startswith("J") and dst.startswith("J"):
            try:
                s_num = int(src[1:])
                d_num = int(dst[1:])
                return f"{'Eastbound' if d_num > s_num else 'Westbound'} ({edge_id})"
            except ValueError:
                pass
        if src.startswith("N"):
            return f"Southbound ({edge_id})"
        if src.startswith("S"):
            return f"Northbound ({edge_id})"
    return f"Approach ({edge_id})"


@dataclass
class SignalRuntimeState:
    tls_id: str
    default_program: str = "0"
    state: PreemptionState = PreemptionState.NORMAL
    state_entered_at: float = 0.0
    # Track normal signal phase duration to enforce minimum green time
    last_normal_phase: int = -1
    normal_phase_started_at: float = 0.0
    # Active preemption metadata
    preempted_for: Optional[str] = None
    target_edge: Optional[str] = None
    approach_direction: str = ""
    priority_started_at: float = 0.0
    emergency_green_started_at: float = 0.0
    clearance_subphase: str = "yellow"  # yellow | all_red (inside RESTORING_NORMAL)
    clearance_subphase_entered_at: float = 0.0
    # Precomputed signal strings
    yellow_state: str = ""
    all_red_state: str = ""
    emergency_green_state: str = ""
    exit_yellow_state: str = ""
    # Links and stats
    priority_indices: Set[int] = field(default_factory=set)
    conflicting_indices: Set[int] = field(default_factory=set)
    activations: int = 0
    active_record: Optional[PreemptionLogRecord] = None
    seen_ambulances: Set[str] = field(default_factory=set)


class GreenCorridorPreemptionController:
    """Automatic dynamic Green Corridor preemption controller using SUMO TraCI."""

    def __init__(
        self,
        lookahead_meters: float = 300.0,
        min_green_sec: float = 6.0,
        yellow_interval_sec: float = 3.0,
        all_red_clearance_sec: float = 2.0,
        pedestrian_clearance_sec: float = 3.0,
        emergency_green_duration_sec: float = 18.0,
        max_priority_duration_sec: float = 45.0,
        hold_buffer_sec: float = 3.0,
        clearance_distance_m: float = 25.0,
        enabled: bool = True,
    ) -> None:
        self.lookahead_meters = lookahead_meters
        self.min_green_sec = min_green_sec
        self.yellow_interval_sec = yellow_interval_sec
        self.all_red_clearance_sec = all_red_clearance_sec
        self.pedestrian_clearance_sec = pedestrian_clearance_sec
        self.emergency_green_duration_sec = emergency_green_duration_sec
        self.max_priority_duration_sec = max_priority_duration_sec
        self.hold_buffer_sec = hold_buffer_sec
        self.clearance_distance_m = clearance_distance_m
        self.enabled = enabled

        self._signals: Dict[str, SignalRuntimeState] = {}
        # tls_id -> {incoming_edge_id -> [link indices]}
        self._edge_links: Dict[str, Dict[str, List[int]]] = {}
        # tls_id -> set of pedestrian crossing link indices
        self._pedestrian_links: Dict[str, Set[int]] = {}
        self._link_counts: Dict[str, int] = {}
        self.total_activations: int = 0
        self.completed_logs: Deque[PreemptionLogRecord] = deque(maxlen=200)

    def initialize(self, traci_mod: Any, sim_time: float = 0.0) -> None:
        """Discover all SUMO traffic lights and map edges/pedestrian links."""
        self._signals.clear()
        self._edge_links.clear()
        self._pedestrian_links.clear()
        self._link_counts.clear()
        self.completed_logs.clear()
        self.total_activations = 0

        for tls_id in traci_mod.trafficlight.getIDList():
            program_id = traci_mod.trafficlight.getProgram(tls_id)
            try:
                cur_phase = int(traci_mod.trafficlight.getPhase(tls_id))
            except Exception:
                cur_phase = 0

            self._signals[tls_id] = SignalRuntimeState(
                tls_id=tls_id,
                default_program=program_id or "0",
                state=PreemptionState.NORMAL,
                state_entered_at=sim_time,
                last_normal_phase=cur_phase,
                normal_phase_started_at=sim_time,
            )

            controlled_links = traci_mod.trafficlight.getControlledLinks(tls_id)
            self._link_counts[tls_id] = len(controlled_links)
            edge_map: Dict[str, List[int]] = {}
            ped_links: Set[int] = set()

            for link_idx, link_group in enumerate(controlled_links):
                for entry in link_group:
                    in_lane = entry[0]
                    out_lane = entry[1] if len(entry) > 1 else ""
                    if "_w" in in_lane or "_c" in in_lane or "_c" in out_lane:
                        ped_links.add(link_idx)
                    in_edge = in_lane.rsplit("_", 1)[0]
                    edge_map.setdefault(in_edge, []).append(link_idx)

            self._edge_links[tls_id] = edge_map
            self._pedestrian_links[tls_id] = ped_links

    def set_enabled(self, enabled: bool, traci_mod: Any | None, sim_time: float) -> None:
        """Toggle preemption live; safely transition active overrides to normal."""
        self.enabled = enabled
        if not enabled and traci_mod is not None:
            for sig in self._signals.values():
                if sig.state in (
                    PreemptionState.PREEMPTION_REQUESTED,
                    PreemptionState.NORMAL_RESTORED,
                ):
                    self._restore_normal_immediate(traci_mod, sig, sim_time, "disabled_by_operator")
                elif sig.state in (
                    PreemptionState.YELLOW_TRANSITION,
                    PreemptionState.ALL_RED_CLEARANCE,
                    PreemptionState.EMERGENCY_GREEN,
                    PreemptionState.AMBULANCE_CLEARED,
                ):
                    if sig.active_record:
                        sig.active_record.abort_reason = "disabled_by_operator"
                    self._begin_safe_restoration(traci_mod, sig, sim_time)

    def get_signal_state(self, tls_id: str) -> SignalRuntimeState:
        return self._signals.get(tls_id, SignalRuntimeState(tls_id=tls_id))

    def get_incoming_edges(self, tls_id: str) -> List[str]:
        return list(self._edge_links.get(tls_id, {}).keys())

    def get_all_logs(self) -> List[PreemptionLogRecord]:
        """Return newest-first list combining active and completed preemption logs."""
        active = [
            sig.active_record.model_copy(update={"current_state": sig.state})
            for sig in self._signals.values()
            if sig.active_record is not None
        ]
        combined = active + list(self.completed_logs)
        combined.sort(key=lambda r: r.request_time_sec, reverse=True)
        return combined

    def _compute_movement_sets(
        self,
        tls_id: str,
        approach_edge: str,
        is_corridor_edge: Callable[[str], bool],
    ) -> Tuple[Set[int], Set[int]]:
        """Identify priority (ambulance direction) vs conflicting signal link indices."""
        edge_map = self._edge_links.get(tls_id, {})
        ped_links = self._pedestrian_links.get(tls_id, set())
        total = self._link_counts.get(tls_id, 0)

        priority: Set[int] = set(edge_map.get(approach_edge, []))
        # When traveling along the main arterial, grant symmetric opposing arterial
        # flow only if non-pedestrian; all cross-streets and pedestrian links conflict.
        if is_corridor_edge(approach_edge):
            for other_edge, indices in edge_map.items():
                if is_corridor_edge(other_edge):
                    priority.update(indices)

        priority -= ped_links
        conflicting = set(range(total)) - priority
        return priority, conflicting

    def _build_phase_strings(
        self,
        tls_id: str,
        current_state: str,
        priority: Set[int],
        conflicting: Set[int],
    ) -> Tuple[str, str, str, str]:
        """Return ``(yellow_state, all_red_state, emergency_green_state, exit_yellow_state)``."""
        total = self._link_counts.get(tls_id, len(current_state))

        yellow_chars: List[str] = []
        all_red_chars: List[str] = []
        green_chars: List[str] = []
        exit_yellow_chars: List[str] = []

        for idx in range(total):
            cur = current_state[idx] if idx < len(current_state) else "r"
            if idx in priority:
                # Hold priority links steady during yellow only if already green;
                # otherwise keep them red until ALL_RED_CLEARANCE finishes.
                yellow_chars.append("G" if cur in ("G", "g") else "r")
                all_red_chars.append("r")
                green_chars.append("G")
                exit_yellow_chars.append("y")
            elif idx in conflicting:
                yellow_chars.append("y" if cur in ("G", "g") else "r")
                all_red_chars.append("r")
                green_chars.append("r")
                exit_yellow_chars.append("r")
            else:
                yellow_chars.append("r")
                all_red_chars.append("r")
                green_chars.append("r")
                exit_yellow_chars.append("r")

        return (
            "".join(yellow_chars),
            "".join(all_red_chars),
            "".join(green_chars),
            "".join(exit_yellow_chars),
        )

    def _begin_safe_restoration(self, traci_mod: Any, sig: SignalRuntimeState, sim_time: float) -> None:
        sig.state = PreemptionState.RESTORING_NORMAL
        sig.state_entered_at = sim_time
        sig.clearance_subphase = "yellow"
        sig.clearance_subphase_entered_at = sim_time
        if sig.active_record:
            sig.active_record.restoration_transition_time_sec = round(sim_time, 1)
            sig.active_record.current_state = PreemptionState.RESTORING_NORMAL
        traci_mod.trafficlight.setRedYellowGreenState(sig.tls_id, sig.exit_yellow_state)

    def _finalize_restoration(self, traci_mod: Any, sig: SignalRuntimeState, sim_time: float) -> None:
        traci_mod.trafficlight.setProgram(sig.tls_id, sig.default_program)
        sig.state = PreemptionState.NORMAL_RESTORED
        sig.state_entered_at = sim_time
        if sig.active_record:
            sig.active_record.restoration_time_sec = round(sim_time, 1)
            sig.active_record.current_state = PreemptionState.NORMAL_RESTORED
            self.completed_logs.appendleft(sig.active_record.model_copy())
            sig.active_record = None
        try:
            sig.last_normal_phase = int(traci_mod.trafficlight.getPhase(sig.tls_id))
            sig.normal_phase_started_at = sim_time
        except Exception:
            pass

    def _restore_normal_immediate(
        self, traci_mod: Any, sig: SignalRuntimeState, sim_time: float, reason: str
    ) -> None:
        traci_mod.trafficlight.setProgram(sig.tls_id, sig.default_program)
        if sig.active_record:
            sig.active_record.abort_reason = reason
            sig.active_record.restoration_time_sec = round(sim_time, 1)
            sig.active_record.current_state = PreemptionState.NORMAL_RESTORED
            self.completed_logs.appendleft(sig.active_record.model_copy())
            sig.active_record = None
        sig.state = PreemptionState.NORMAL
        sig.preempted_for = None
        sig.target_edge = None
        sig.state_entered_at = sim_time

    def step(
        self,
        traci_mod: Any,
        sim_time: float,
        ambulance_ids: List[str],
        is_corridor_edge: Callable[[str], bool],
    ) -> Tuple[List[Tuple[str, str, str]], Dict[str, Tuple[Optional[str], Optional[float]]]]:
        """Execute one step of the 8-state safety-verified preemption controller."""
        events: List[Tuple[str, str, str]] = []
        next_signal_by_amb: Dict[str, Tuple[Optional[str], Optional[float]]] = {}

        # Track closest approaching ambulance per junction:
        # tls_id -> (dist_m, eta_sec, amb_id, approach_edge)
        requests: Dict[str, Tuple[float, float, str, str]] = {}
        # Also track which ambulances still have each tls_id ahead, and on which approach edge
        still_approaching: Dict[str, Set[str]] = {tid: set() for tid in self._signals}
        approaching_edge_map: Dict[Tuple[str, str], str] = {}

        for amb_id in ambulance_ids:
            try:
                upcoming = traci_mod.vehicle.getNextTLS(amb_id)
                amb_speed = float(traci_mod.vehicle.getSpeed(amb_id))
                road_id = str(traci_mod.vehicle.getRoadID(amb_id))
            except Exception:
                continue

            if not upcoming:
                next_signal_by_amb[amb_id] = (None, None)
                continue

            nearest_tls, _idx, nearest_dist, _link_state = upcoming[0]
            nearest_dist_f = float(nearest_dist)
            next_signal_by_amb[amb_id] = (nearest_tls, round(nearest_dist_f, 1))

            for u_tls, _u_idx, u_dist, _u_state in upcoming:
                if u_tls in still_approaching and float(u_dist) <= self.lookahead_meters + self.clearance_distance_m:
                    still_approaching[u_tls].add(amb_id)

            if not self.enabled:
                continue

            # Evaluate the nearest junction (plus any immediately following junction within lookahead)
            for u_tls, _u_idx, u_dist, _u_state in upcoming:
                u_dist_f = float(u_dist)
                if u_dist_f > self.lookahead_meters:
                    continue

                if road_id.startswith(":"):
                    existing = self._signals.get(u_tls)
                    if existing and existing.target_edge:
                        approach_edge = existing.target_edge
                    else:
                        continue
                else:
                    # Only use road_id if it actually enters u_tls; otherwise fall back to next corridor edge
                    edge_map = self._edge_links.get(u_tls, {})
                    if road_id in edge_map:
                        approach_edge = road_id
                    else:
                        try:
                            route_edges = traci_mod.vehicle.getRoute(amb_id)
                            r_idx = int(traci_mod.vehicle.getRouteIndex(amb_id))
                            matched = next(
                                (e for e in route_edges[r_idx:] if e in edge_map),
                                None,
                            )
                            if matched is None:
                                continue
                            approach_edge = matched
                        except Exception:
                            continue

                eta_sec = u_dist_f / max(amb_speed, 5.0)
                approaching_edge_map[(u_tls, amb_id)] = approach_edge
                prev = requests.get(u_tls)
                if prev is None or u_dist_f < prev[0]:
                    requests[u_tls] = (u_dist_f, eta_sec, amb_id, approach_edge)

        # Advance FSM for every signal-controlled junction
        for tls_id, sig in self._signals.items():
            req = requests.get(tls_id)
            cur_state = str(traci_mod.trafficlight.getRedYellowGreenState(tls_id))

            # Track normal phase elapsed time for min-green enforcement
            if sig.state == PreemptionState.NORMAL:
                try:
                    cur_phase = int(traci_mod.trafficlight.getPhase(tls_id))
                    if cur_phase != sig.last_normal_phase:
                        sig.last_normal_phase = cur_phase
                        sig.normal_phase_started_at = sim_time
                except Exception:
                    pass

            # Safety guard: enforce max_priority_duration_sec across active states
            if (
                sig.state
                in (
                    PreemptionState.PREEMPTION_REQUESTED,
                    PreemptionState.YELLOW_TRANSITION,
                    PreemptionState.ALL_RED_CLEARANCE,
                    PreemptionState.EMERGENCY_GREEN,
                )
                and (sim_time - sig.priority_started_at) >= self.max_priority_duration_sec
            ):
                events.append(
                    (
                        "warning",
                        "SAFETY",
                        f"{tls_id}: max priority duration ({self.max_priority_duration_sec:.0f}s) reached; safely restoring normal cycle.",
                    )
                )
                if sig.active_record:
                    sig.active_record.abort_reason = "max_priority_duration_exceeded"
                if sig.state == PreemptionState.PREEMPTION_REQUESTED:
                    self._restore_normal_immediate(traci_mod, sig, sim_time, "max_priority_duration_exceeded")
                else:
                    self._begin_safe_restoration(traci_mod, sig, sim_time)
                continue

            # --- STATE 1: NORMAL ---
            if sig.state == PreemptionState.NORMAL:
                if self.enabled and req is not None:
                    dist_m, eta_sec, amb_id, approach_edge = req
                    priority, conflicting = self._compute_movement_sets(
                        tls_id, approach_edge, is_corridor_edge
                    )
                    yellow_s, all_red_s, green_s, exit_yellow_s = self._build_phase_strings(
                        tls_id, cur_state, priority, conflicting
                    )

                    sig.preempted_for = amb_id
                    sig.target_edge = approach_edge
                    sig.approach_direction = _infer_direction_label(approach_edge)
                    sig.priority_indices = priority
                    sig.conflicting_indices = conflicting
                    sig.yellow_state = yellow_s
                    sig.all_red_state = all_red_s
                    sig.emergency_green_state = green_s
                    sig.exit_yellow_state = exit_yellow_s
                    sig.priority_started_at = sim_time
                    sig.state_entered_at = sim_time
                    sig.state = PreemptionState.PREEMPTION_REQUESTED
                    sig.activations += 1
                    self.total_activations += 1
                    sig.seen_ambulances.add(amb_id)

                    sig.active_record = PreemptionLogRecord(
                        junction_id=tls_id,
                        ambulance_id=amb_id,
                        approach_direction=sig.approach_direction,
                        approach_edge=approach_edge,
                        distance_at_request_m=round(dist_m, 1),
                        eta_at_request_sec=round(eta_sec, 1),
                        conflicting_link_count=len(conflicting),
                        pedestrian_clearance_sec=self.pedestrian_clearance_sec,
                        request_time_sec=round(sim_time, 1),
                        current_state=PreemptionState.PREEMPTION_REQUESTED,
                    )
                    events.append(
                        (
                            "priority",
                            "PREEMPTION",
                            f"{tls_id}: PREEMPTION_REQUESTED for {amb_id} ({sig.approach_direction}, {dist_m:.0f}m, ETA {eta_sec:.1f}s).",
                        )
                    )

            # --- STATE 2: PREEMPTION_REQUESTED ---
            elif sig.state == PreemptionState.PREEMPTION_REQUESTED:
                # Edge case: ambulance rerouted away or abandoned route before transition began
                if (
                    sig.preempted_for not in still_approaching.get(tls_id, set())
                    and req is None
                ):
                    self._restore_normal_immediate(
                        traci_mod, sig, sim_time, "ambulance_rerouted_or_cleared"
                    )
                    events.append(
                        (
                            "info",
                            "CANCELLED",
                            f"{tls_id}: request cancelled (ambulance rerouted or exited approach).",
                        )
                    )
                    continue

                phase_elapsed = sim_time - sig.normal_phase_started_at
                if phase_elapsed < self.min_green_sec:
                    # Honor minimum green before truncating active phase
                    continue

                yellow_s, all_red_s, green_s, exit_yellow_s = self._build_phase_strings(
                    tls_id, cur_state, sig.priority_indices, sig.conflicting_indices
                )
                sig.yellow_state = yellow_s
                sig.all_red_state = all_red_s
                sig.emergency_green_state = green_s
                sig.exit_yellow_state = exit_yellow_s

                # Edge case: ambulance direction is ALREADY green and all conflicting links are RED.
                # Hold green smoothly instead of flashing red in front of the ambulance.
                priority_already_green = bool(sig.priority_indices) and all(
                    i < len(cur_state) and cur_state[i] in ("G", "g")
                    for i in sig.priority_indices
                )
                conflicts_all_red = all(
                    i >= len(cur_state) or cur_state[i] in ("r", "R")
                    for i in sig.conflicting_indices
                )
                if priority_already_green and conflicts_all_red:
                    sig.state = PreemptionState.EMERGENCY_GREEN
                    sig.state_entered_at = sim_time
                    sig.emergency_green_started_at = sim_time
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.emergency_green_state)
                    if sig.active_record:
                        sig.active_record.pedestrian_clearance_completed = True
                        sig.active_record.green_activation_time_sec = round(sim_time, 1)
                        sig.active_record.current_state = PreemptionState.EMERGENCY_GREEN
                    events.append(
                        (
                            "priority",
                            "GREEN_CORRIDOR",
                            f"{tls_id}: EMERGENCY_GREEN held directly (approach already green, conflicts red).",
                        )
                    )
                    continue

                # Always transition through YELLOW_TRANSITION before ALL_RED_CLEARANCE
                # whenever any conflicting link is green; never jump green -> green.
                has_conflicting_green = "y" in yellow_s
                if has_conflicting_green:
                    sig.state = PreemptionState.YELLOW_TRANSITION
                    sig.state_entered_at = sim_time
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.yellow_state)
                    if sig.active_record:
                        sig.active_record.yellow_transition_time_sec = round(sim_time, 1)
                        sig.active_record.current_state = PreemptionState.YELLOW_TRANSITION
                    events.append(
                        (
                            "warning",
                            "YELLOW",
                            f"{tls_id}: YELLOW_TRANSITION ({self.yellow_interval_sec:.0f}s) clearing conflicting greens for {sig.preempted_for}.",
                        )
                    )
                else:
                    # Conflicting links are already red; still enforce ALL_RED_CLEARANCE
                    # (including pedestrian clearance) before activating EMERGENCY_GREEN.
                    sig.state = PreemptionState.ALL_RED_CLEARANCE
                    sig.state_entered_at = sim_time
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.all_red_state)
                    if sig.active_record:
                        sig.active_record.yellow_transition_time_sec = round(sim_time, 1)
                        sig.active_record.all_red_clearance_time_sec = round(sim_time, 1)
                        sig.active_record.current_state = PreemptionState.ALL_RED_CLEARANCE
                    events.append(
                        (
                            "warning",
                            "ALL_RED",
                            f"{tls_id}: ALL_RED_CLEARANCE (vehicles + pedestrian clearance) for {sig.preempted_for}.",
                        )
                    )

            # --- STATE 3: YELLOW_TRANSITION ---
            elif sig.state == PreemptionState.YELLOW_TRANSITION:
                if (sim_time - sig.state_entered_at) >= self.yellow_interval_sec:
                    sig.state = PreemptionState.ALL_RED_CLEARANCE
                    sig.state_entered_at = sim_time
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.all_red_state)
                    if sig.active_record:
                        sig.active_record.all_red_clearance_time_sec = round(sim_time, 1)
                        sig.active_record.current_state = PreemptionState.ALL_RED_CLEARANCE
                    events.append(
                        (
                            "warning",
                            "ALL_RED",
                            f"{tls_id}: ALL_RED_CLEARANCE ({max(self.all_red_clearance_sec, self.pedestrian_clearance_sec):.0f}s incl. pedestrian clearance).",
                        )
                    )
                else:
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.yellow_state)

            # --- STATE 4: ALL_RED_CLEARANCE ---
            elif sig.state == PreemptionState.ALL_RED_CLEARANCE:
                required_clearance = max(self.all_red_clearance_sec, self.pedestrian_clearance_sec)
                if (sim_time - sig.state_entered_at) >= required_clearance:
                    sig.state = PreemptionState.EMERGENCY_GREEN
                    sig.state_entered_at = sim_time
                    sig.emergency_green_started_at = sim_time
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.emergency_green_state)
                    if sig.active_record:
                        sig.active_record.pedestrian_clearance_completed = True
                        sig.active_record.green_activation_time_sec = round(sim_time, 1)
                        sig.active_record.current_state = PreemptionState.EMERGENCY_GREEN
                    events.append(
                        (
                            "priority",
                            "GREEN_CORRIDOR",
                            f"{tls_id}: EMERGENCY_GREEN active for {sig.preempted_for} ({sig.approach_direction}); conflicts held RED.",
                        )
                    )
                else:
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.all_red_state)

            # --- STATE 5: EMERGENCY_GREEN ---
            elif sig.state == PreemptionState.EMERGENCY_GREEN:
                traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.emergency_green_state)
                amb_id = sig.preempted_for
                amb_still_ahead = bool(amb_id and amb_id in still_approaching.get(tls_id, set()))

                # Edge case: a second ambulance is approaching along the SAME compatible direction.
                # Extend EMERGENCY_GREEN seamlessly (still capped by max_priority_duration_sec).
                compatible_trailing_amb: Optional[str] = None
                if not amb_still_ahead:
                    edge_map = self._edge_links.get(tls_id, {})
                    for other_id in still_approaching.get(tls_id, set()):
                        other_edge = approaching_edge_map.get((tls_id, other_id))
                        if not other_edge:
                            continue
                        other_links = set(edge_map.get(other_edge, []))
                        if other_links and other_links.issubset(sig.priority_indices):
                            compatible_trailing_amb = other_id
                            break

                elapsed_green = sim_time - sig.emergency_green_started_at

                if compatible_trailing_amb:
                    sig.preempted_for = compatible_trailing_amb
                    events.append(
                        (
                            "priority",
                            "GREEN_CORRIDOR",
                            f"{tls_id}: extending EMERGENCY_GREEN for trailing unit {compatible_trailing_amb}.",
                        )
                    )
                elif not amb_still_ahead and elapsed_green >= 1.0:
                    sig.state = PreemptionState.AMBULANCE_CLEARED
                    sig.state_entered_at = sim_time
                    if sig.active_record:
                        sig.active_record.ambulance_crossing_time_sec = round(sim_time, 1)
                        sig.active_record.current_state = PreemptionState.AMBULANCE_CLEARED
                    events.append(
                        (
                            "success",
                            "CLEARED",
                            f"{tls_id}: AMBULANCE_CLEARED ({amb_id} crossed junction at t={sim_time:.0f}s).",
                        )
                    )

            # --- STATE 6: AMBULANCE_CLEARED ---
            elif sig.state == PreemptionState.AMBULANCE_CLEARED:
                # Hold emergency green briefly for safety buffer before exit yellow
                if (sim_time - sig.state_entered_at) >= self.hold_buffer_sec:
                    self._begin_safe_restoration(traci_mod, sig, sim_time)
                    events.append(
                        (
                            "info",
                            "RESTORE",
                            f"{tls_id}: RESTORING_NORMAL (emergency yellow -> all-red clearance).",
                        )
                    )
                else:
                    traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.emergency_green_state)

            # --- STATE 7: RESTORING_NORMAL ---
            elif sig.state == PreemptionState.RESTORING_NORMAL:
                sub_elapsed = sim_time - sig.clearance_subphase_entered_at
                if sig.clearance_subphase == "yellow":
                    if sub_elapsed >= self.yellow_interval_sec:
                        sig.clearance_subphase = "all_red"
                        sig.clearance_subphase_entered_at = sim_time
                        traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.all_red_state)
                    else:
                        traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.exit_yellow_state)
                else:
                    if sub_elapsed >= self.all_red_clearance_sec:
                        self._finalize_restoration(traci_mod, sig, sim_time)
                        events.append(
                            (
                                "success",
                                "RESTORED",
                                f"{tls_id}: NORMAL_RESTORED; baseline signal cycle resumed.",
                            )
                        )
                    else:
                        traci_mod.trafficlight.setRedYellowGreenState(tls_id, sig.all_red_state)

            # --- STATE 8: NORMAL_RESTORED ---
            elif sig.state == PreemptionState.NORMAL_RESTORED:
                # Keep NORMAL_RESTORED visible for one step, then resume NORMAL monitoring
                sig.state = PreemptionState.NORMAL
                sig.preempted_for = None
                sig.target_edge = None
                sig.state_entered_at = sim_time

        return events, next_signal_by_amb
