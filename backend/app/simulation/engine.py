"""Eclipse SUMO + TraCI live simulation engine.

Manages SUMO subprocess lifecycle, step execution, real-time coordinate
projection, ambulance telemetry tracking, Green Corridor signal preemption,
and thread-safe snapshot generation for REST and WebSocket consumers.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

from backend.app.core.config import Settings
from backend.app.models.simulation import (
    AmbulanceTelemetry,
    CongestionLevel,
    DriverAlertRecord,
    EdgeCongestionTelemetry,
    EmergencyIncident,
    MissionStage,
    PreemptionState,
    ScenarioInfo,
    SimulationEvent,
    SimulationMetricsPoint,
    SimulationSnapshot,
    SimulationStatus,
    SimulationSummary,
    TrafficLightTelemetry,
    VehicleTelemetry,
)
from backend.app.simulation.network_loader import ParsedNetwork
from backend.app.simulation.osm_loader import CorridorConfig
from backend.app.simulation.preemption import GreenCorridorPreemptionController

logger = logging.getLogger(__name__)


@dataclass
class _AmbulanceStats:
    amb_id: str
    status: str = "scheduled"  # scheduled | active | arrived
    depart_time: Optional[float] = None
    arrive_time: Optional[float] = None
    stopped_time_sec: float = 0.0
    stops_count: int = 0
    was_stopped: bool = False
    speed_samples: List[float] = field(default_factory=list)
    preempted_signals: Set[str] = field(default_factory=set)
    last_telemetry: Optional[AmbulanceTelemetry] = None


class SumoSimulationEngine:
    """Thread-safe controller wrapping a live Eclipse SUMO TraCI session."""

    def __init__(
        self,
        settings: Settings,
        network: ParsedNetwork,
        corridor_config: Optional[CorridorConfig] = None,
    ) -> None:
        self.settings = settings
        self.network = network
        self.corridor_config = corridor_config
        self._lock = threading.RLock()
        self._traci: Any = None
        self._connected: bool = False

        self.status: SimulationStatus = SimulationStatus.IDLE
        self.active_scenario: Optional[ScenarioInfo] = None
        self.active_emergency: Optional[EmergencyIncident] = None
        self.emergency_planner: Any = None
        self._stop_placed_for_amb: bool = False
        self._leg1_started_at: Optional[float] = None
        self._pickup_started_at: Optional[float] = None
        self._leg2_started_at: Optional[float] = None
        self.preemption_enabled: bool = settings.preemption_enabled
        self.driver_alert_radius_m: float = settings.driver_alert_radius_meters
        self.driver_alert_cooldown_sec: float = settings.driver_alert_cooldown_sec
        self.tick_delay_sec: float = settings.simulation_tick_delay_sec
        self.sim_time_sec: float = 0.0
        self.max_time_sec: float = 300.0
        self.error_message: Optional[str] = None

        self._preemption = GreenCorridorPreemptionController(
            lookahead_meters=settings.preemption_lookahead_meters,
            min_green_sec=settings.preemption_min_green_sec,
            yellow_interval_sec=settings.preemption_yellow_interval_sec,
            all_red_clearance_sec=settings.preemption_all_red_clearance_sec,
            pedestrian_clearance_sec=settings.preemption_pedestrian_clearance_sec,
            emergency_green_duration_sec=settings.preemption_emergency_green_duration_sec,
            max_priority_duration_sec=settings.preemption_max_priority_duration_sec,
            hold_buffer_sec=settings.preemption_hold_buffer_sec,
            clearance_distance_m=settings.preemption_clearance_distance_m,
            enabled=settings.preemption_enabled,
        )

        self._total_departed: int = 0
        self._total_arrived: int = 0
        self._amb_stats: Dict[str, _AmbulanceStats] = {}
        self._metrics_history: Deque[SimulationMetricsPoint] = deque(maxlen=400)
        self._events: Deque[SimulationEvent] = deque(maxlen=100)
        self._driver_alerts: Deque[DriverAlertRecord] = deque(maxlen=250)
        self._alert_last_sent: Dict[Tuple[str, str], float] = {}
        self._alert_counter: int = 0
        self._latest_snapshot: SimulationSnapshot = self._build_idle_snapshot()
        self._custom_dispatch_counter: int = 0

    def check_traci_available(self) -> bool:
        self.settings.ensure_sumo_tools_on_path()
        try:
            import traci  # noqa: F401

            return True
        except Exception:
            return False

    def set_active_emergency(self, incident: EmergencyIncident) -> SimulationSnapshot:
        """Store a newly generated random Bengaluru emergency incident."""
        with self._lock:
            self.active_emergency = incident.model_copy(
                update={
                    "mission_stage": MissionStage.DISPATCHED,
                    "active_leg": "leg1",
                    "pickup_duration_sec": self.settings.pickup_duration_sec,
                    "pickup_remaining_sec": self.settings.pickup_duration_sec,
                    "leg1_actual_time_sec": None,
                    "leg2_actual_time_sec": None,
                    "leg1_junctions_cleared": 0,
                    "leg2_junctions_cleared": 0,
                }
            )
            self._stop_placed_for_amb = False
            self._leg1_started_at = None
            self._pickup_started_at = None
            self._leg2_started_at = None
            self._record_event(
                "priority",
                "INCIDENT",
                f"Dispatched {incident.dispatched_ambulance_id} from {incident.dispatched_depot.id} "
                f"to {incident.emergency_street_name} (Leg 1: {incident.leg1_distance_m / 1000:.2f} km, "
                f"seed={incident.seed}).",
            )
            self._latest_snapshot = self._build_idle_snapshot()
            return self._latest_snapshot

    def _ordered_tracked_traffic_lights(self):
        """Return ONLY the active leg's ordered signals (Leg 1 vs Leg 2)."""
        if self.active_emergency:
            emg = self.active_emergency
            stop_list = (
                emg.leg2_signals
                if emg.active_leg in ("leg2", "completed") and emg.leg2_signals
                else emg.leg1_signals
                if emg.leg1_signals
                else emg.route_signals
            )
            items = []
            for idx, stop in enumerate(stop_list, start=1):
                tl = self.network.traffic_lights.get(stop.id)
                if tl is not None:
                    items.append(
                        tl.model_copy(update={"order": idx, "name": stop.name})
                    )
            if items:
                return items
        all_tls = sorted(self.network.traffic_lights.values(), key=lambda t: t.order)
        return all_tls[:12]

    def _build_idle_snapshot(self) -> SimulationSnapshot:
        tls_items = [
            TrafficLightTelemetry(
                id=tl.id,
                name=tl.name,
                cross_street=tl.cross_street,
                order=tl.order,
                lat=tl.lat,
                lon=tl.lon,
                signal_verified=tl.signal_verified,
                phase_index=0,
                state="UNKNOWN",
                display_color="green",
                preemption_state=PreemptionState.NORMAL,
                preempted_for=None,
                queue_vehicles=0,
                corridor_queue_vehicles=0,
                cross_queue_vehicles=0,
                avg_waiting_sec=0.0,
            )
            for tl in self._ordered_tracked_traffic_lights()
        ]
        return SimulationSnapshot(
            status=self.status,
            scenario_id=self.active_scenario.id if self.active_scenario else None,
            scenario_name=self.active_scenario.name if self.active_scenario else None,
            preemption_enabled=self.preemption_enabled,
            driver_alert_radius_m=self.driver_alert_radius_m,
            tick_delay_sec=self.tick_delay_sec,
            sim_time_sec=self.sim_time_sec,
            max_time_sec=self.max_time_sec,
            traffic_lights=tls_items,
            events=list(self._events),
            driver_alerts=list(self._driver_alerts),
            active_emergency=self.active_emergency,
            depots=self._build_depot_states(),
            error_message=self.error_message,
        )

    def _build_depot_states(self, active_ambs: Optional[Dict[str, Tuple[float, float, str]]] = None):
        """Return live depot/fleet availability states for all simulated depots."""
        items = []
        dispatched_id = (
            self.active_emergency.dispatched_ambulance_id if self.active_emergency else None
        )
        inc_id = self.active_emergency.incident_id if self.active_emergency else None
        leg1_set = (
            set(self.active_emergency.leg1_edges[:-1])
            if (self.active_emergency and len(self.active_emergency.leg1_edges) > 1)
            else set()
        )
        for d in self.network.depots:
            avail = "available"
            clat, clon = d.lat, d.lon
            c_edge = d.snapped_edge_id
            assigned = None
            r_edges: List[str] = []
            if d.ambulance_id == dispatched_id and self.active_emergency:
                assigned = inc_id
                r_edges = self.active_emergency.route_edges
                stats = self._amb_stats.get(d.ambulance_id)
                stage = self.active_emergency.mission_stage
                if stage in (MissionStage.HOSPITAL_ARRIVAL, MissionStage.COMPLETED) or (
                    stats and stats.status == "arrived"
                ):
                    # Ambulance reached hospital; enters return-to-home-depot phase
                    avail = "returning"
                    clat = self.active_emergency.selected_hospital.lat
                    clon = self.active_emergency.selected_hospital.lon
                    c_edge = self.active_emergency.selected_hospital.snapped_edge_id or c_edge
                    r_edges = self.active_emergency.return_edges
                elif active_ambs and d.ambulance_id in active_ambs:
                    clat, clon, c_edge = active_ambs[d.ambulance_id]
                    if self.active_emergency.active_leg == "leg2":
                        avail = "transporting"
                    elif self.active_emergency.active_leg == "pickup":
                        avail = "en_route"
                    else:
                        avail = "en_route" if c_edge in leg1_set else "en_route"
                else:
                    avail = "dispatched"
            items.append(
                d.model_copy(
                    update={
                        "availability": avail,
                        "current_lat": clat,
                        "current_lon": clon,
                        "current_edge_id": c_edge,
                        "assigned_incident_id": assigned,
                        "route_edges": r_edges,
                    }
                )
            )
        return items

    def _record_event(self, level: str, category: str, message: str) -> None:
        self._events.appendleft(
            SimulationEvent(
                sim_time_sec=round(self.sim_time_sec, 1),
                level=level,  # type: ignore[arg-type]
                category=category,
                message=message,
            )
        )

    def _is_corridor_edge(self, edge_id: str) -> bool:
        edge = self.network.edges.get(edge_id)
        return bool(edge and edge.is_corridor)

    def _close_traci_locked(self) -> None:
        if self._connected and self._traci is not None:
            try:
                self._traci.close(wait=False)
            except Exception as exc:
                logger.warning("Error closing TraCI session: %s", exc)
        self._connected = False

    def start(
        self,
        scenario: ScenarioInfo,
        preemption_enabled: Optional[bool] = None,
        tick_delay_sec: Optional[float] = None,
        custom_config_file: Optional[Path] = None,
        random_seed: Optional[int] = None,
    ) -> SimulationSnapshot:
        """Start a fresh Eclipse SUMO + TraCI simulation session."""
        with self._lock:
            self._close_traci_locked()

            sumo_binary = self.settings.resolve_sumo_binary()
            if not sumo_binary:
                self.status = SimulationStatus.ERROR
                self.error_message = (
                    "Eclipse SUMO executable not found. Install SUMO and set SUMO_HOME in .env. "
                    "No fake JavaScript animation fallback is used."
                )
                self._record_event("error", "SYSTEM", self.error_message)
                self._latest_snapshot = self._build_idle_snapshot()
                raise RuntimeError(self.error_message)

            self.settings.ensure_sumo_tools_on_path()
            import traci  # imported lazily after ensuring SUMO_HOME/tools is on sys.path

            cfg_path = (
                custom_config_file
                if custom_config_file is not None
                else self.settings.simulation_path / "scenarios" / scenario.config_file
            )
            if not cfg_path.exists():
                self.status = SimulationStatus.ERROR
                self.error_message = f"SUMO scenario config not found: {cfg_path}"
                self._record_event("error", "SYSTEM", self.error_message)
                self._latest_snapshot = self._build_idle_snapshot()
                raise FileNotFoundError(self.error_message)

            self._traci = traci
            self.active_scenario = scenario
            self.preemption_enabled = (
                scenario.default_preemption if preemption_enabled is None else preemption_enabled
            )
            self.tick_delay_sec = (
                self.settings.simulation_tick_delay_sec if tick_delay_sec is None else tick_delay_sec
            )
            self.sim_time_sec = 0.0
            self.max_time_sec = float(scenario.duration_sec)
            self.error_message = None
            self._total_departed = 0
            self._total_arrived = 0
            self._custom_dispatch_counter = 0
            self._stop_placed_for_amb = False
            self._leg1_started_at = None
            self._pickup_started_at = None
            self._leg2_started_at = None
            if self.active_emergency is not None:
                self.active_emergency = self.active_emergency.model_copy(
                    update={
                        "mission_stage": MissionStage.DISPATCHED,
                        "active_leg": "leg1",
                        "pickup_duration_sec": self.settings.pickup_duration_sec,
                        "pickup_remaining_sec": self.settings.pickup_duration_sec,
                        "leg1_actual_time_sec": None,
                        "leg2_actual_time_sec": None,
                        "leg1_junctions_cleared": 0,
                        "leg2_junctions_cleared": 0,
                    }
                )
            self._metrics_history.clear()
            self._events.clear()
            self._driver_alerts.clear()
            self._alert_last_sent.clear()
            self._alert_counter = 0
            self._amb_stats = {aid: _AmbulanceStats(amb_id=aid) for aid in scenario.ambulances}

            cmd = [
                sumo_binary,
                "-c",
                str(cfg_path),
                "--step-length",
                str(self.settings.sumo_step_length),
                "--start",
                "--quit-on-end",
                "--no-warnings",
                "true",
            ]
            if random_seed is not None:
                cmd.extend(["--seed", str(random_seed)])

            logger.info("Launching SUMO: %s", " ".join(cmd))
            # Unique label avoids collision on rapid restart
            label = f"agc_{int(time.time() * 1000)}"
            traci.start(cmd, label=label)
            self._traci = traci.getConnection(label)
            self._connected = True

            self._preemption.enabled = self.preemption_enabled
            self._preemption.initialize(self._traci, self.sim_time_sec)

            self.status = SimulationStatus.RUNNING
            mode_label = "ENABLED" if self.preemption_enabled else "DISABLED (baseline)"
            seed_txt = f" | seed={random_seed}" if random_seed is not None else ""
            self._record_event(
                "success",
                "SYSTEM",
                f"SUMO started: {scenario.name}. Green Corridor preemption {mode_label}{seed_txt}.",
            )
            self._latest_snapshot = self._collect_snapshot_locked({})
            return self._latest_snapshot

    def pause(self) -> SimulationSnapshot:
        with self._lock:
            if self.status == SimulationStatus.RUNNING:
                self.status = SimulationStatus.PAUSED
                self._record_event("info", "SYSTEM", "Simulation paused by operator.")
                self._latest_snapshot = self._latest_snapshot.model_copy(
                    update={"status": self.status, "events": list(self._events)}
                )
            return self._latest_snapshot

    def resume(self) -> SimulationSnapshot:
        with self._lock:
            if self.status == SimulationStatus.PAUSED and self._connected:
                self.status = SimulationStatus.RUNNING
                self._record_event("info", "SYSTEM", "Simulation resumed by operator.")
                self._latest_snapshot = self._latest_snapshot.model_copy(
                    update={"status": self.status, "events": list(self._events)}
                )
            return self._latest_snapshot

    def stop(self) -> SimulationSnapshot:
        with self._lock:
            self._close_traci_locked()
            self.status = SimulationStatus.IDLE
            self.sim_time_sec = 0.0
            self.error_message = None
            self._total_departed = 0
            self._total_arrived = 0
            self._metrics_history.clear()
            self._amb_stats.clear()
            self._driver_alerts.clear()
            self._alert_last_sent.clear()
            self._alert_counter = 0
            self._preemption.completed_logs.clear()
            self._preemption.total_activations = 0
            self._record_event("info", "SYSTEM", "Simulation stopped and reset.")
            self._latest_snapshot = self._build_idle_snapshot()
            return self._latest_snapshot

    def reset(self) -> SimulationSnapshot:
        """Cleanly terminate any active SUMO session and clear all telemetry."""
        return self.stop()

    def set_preemption(self, enabled: bool) -> SimulationSnapshot:
        with self._lock:
            self.preemption_enabled = enabled
            self._preemption.set_enabled(
                enabled,
                self._traci if self._connected else None,
                self.sim_time_sec,
            )
            state_txt = "ENABLED" if enabled else "DISABLED"
            self._record_event(
                "priority" if enabled else "warning",
                "PREEMPTION",
                f"Green Corridor signal preemption {state_txt} by operator.",
            )
            self._latest_snapshot = self._latest_snapshot.model_copy(
                update={"preemption_enabled": enabled, "events": list(self._events)}
            )
            return self._latest_snapshot

    def set_tick_delay(self, tick_delay_sec: float) -> SimulationSnapshot:
        with self._lock:
            self.tick_delay_sec = max(0.05, min(2.0, tick_delay_sec))
            self._latest_snapshot = self._latest_snapshot.model_copy(
                update={"tick_delay_sec": self.tick_delay_sec}
            )
            return self._latest_snapshot

    def set_alert_radius(self, radius_meters: float) -> SimulationSnapshot:
        with self._lock:
            self.driver_alert_radius_m = max(30.0, min(500.0, float(radius_meters)))
            self._record_event(
                "info",
                "ALERT",
                f"Nearby simulated driver alert radius set to {self.driver_alert_radius_m:.0f}m.",
            )
            self._latest_snapshot = self._latest_snapshot.model_copy(
                update={
                    "driver_alert_radius_m": self.driver_alert_radius_m,
                    "events": list(self._events),
                }
            )
            return self._latest_snapshot

    def dispatch_ambulance(self, route_id: str = "corridor_eb", vehicle_id: Optional[str] = None) -> Tuple[str, SimulationSnapshot]:
        """Dynamically insert a new emergency ambulance into the live SUMO run."""
        with self._lock:
            if not self._connected or self._traci is None:
                raise RuntimeError("Start the simulation before dispatching an ambulance.")

            valid_routes = set(self._traci.route.getIDList())
            if route_id not in valid_routes:
                raise ValueError(f"Unknown route '{route_id}'. Available: {sorted(valid_routes)}")

            if vehicle_id:
                amb_id = vehicle_id.strip()
            else:
                self._custom_dispatch_counter += 1
                amb_id = f"AMB-X{self._custom_dispatch_counter:02d}"

            self._traci.vehicle.add(
                vehID=amb_id,
                routeID=route_id,
                typeID=self.settings.ambulance_type_id,
                depart="now",
                departLane="best",
                departSpeed="max",
            )
            self._amb_stats[amb_id] = _AmbulanceStats(amb_id=amb_id, status="scheduled")
            self._record_event(
                "priority",
                "DISPATCH",
                f"Emergency dispatch: {amb_id} injected onto route '{route_id}'.",
            )
            self._latest_snapshot = self._latest_snapshot.model_copy(
                update={"events": list(self._events)}
            )
            return amb_id, self._latest_snapshot

    def step_once(self) -> SimulationSnapshot:
        """Advance the connected SUMO simulation by one step."""
        with self._lock:
            if self.status != SimulationStatus.RUNNING or not self._connected or self._traci is None:
                return self._latest_snapshot

            try:
                self._traci.simulationStep()
                self.sim_time_sec = float(self._traci.simulation.getTime())
                self._total_departed += int(self._traci.simulation.getDepartedNumber())
                self._total_arrived += int(self._traci.simulation.getArrivedNumber())

                # Identify active ambulances
                vehicle_ids = list(self._traci.vehicle.getIDList())
                amb_ids: List[str] = []
                for vid in vehicle_ids:
                    vtype = self._traci.vehicle.getTypeID(vid)
                    if vtype == self.settings.ambulance_type_id or vid.startswith("AMB-"):
                        amb_ids.append(vid)
                        if vid not in self._amb_stats:
                            self._amb_stats[vid] = _AmbulanceStats(amb_id=vid)

                # Advance sequential 2-leg emergency mission (Leg 1 -> VICTIM_PICKUP -> Leg 2 -> COMPLETE)
                if self.active_emergency is not None:
                    self._advance_sequential_mission_locked(amb_ids)

                preemption_events, next_sig_map = self._preemption.step(
                    self._traci,
                    self.sim_time_sec,
                    amb_ids,
                    self._is_corridor_edge,
                )
                for level, category, msg in preemption_events:
                    self._record_event(level, category, msg)

                snapshot = self._collect_snapshot_locked(next_sig_map)

                if self.sim_time_sec >= self.max_time_sec:
                    self.status = SimulationStatus.COMPLETED
                    self._record_event(
                        "success",
                        "SYSTEM",
                        f"Scenario completed at t={self.sim_time_sec:.0f}s "
                        f"({self._total_arrived} vehicles arrived).",
                    )
                    self._close_traci_locked()
                    snapshot = snapshot.model_copy(
                        update={"status": self.status, "events": list(self._events)}
                    )

                self._latest_snapshot = snapshot
                return snapshot

            except Exception as exc:
                logger.exception("SUMO simulation step failed: %s", exc)
                self._close_traci_locked()
                self.status = SimulationStatus.ERROR
                self.error_message = str(exc)
                self._record_event("error", "SYSTEM", f"SUMO error: {exc}")
                self._latest_snapshot = self._latest_snapshot.model_copy(
                    update={
                        "status": self.status,
                        "error_message": self.error_message,
                        "events": list(self._events),
                    }
                )
                return self._latest_snapshot

    def _classify_display_color(self, state_str: str, tls_id: str) -> str:
        """Determine representative corridor light color for map markers."""
        incoming = self._preemption.get_incoming_edges(tls_id)
        corridor_indices: List[int] = []
        edge_map = getattr(self._preemption, "_edge_links", {}).get(tls_id, {})
        for edge_id in incoming:
            if self._is_corridor_edge(edge_id):
                corridor_indices.extend(edge_map.get(edge_id, []))

        sample = (
            "".join(state_str[i] for i in corridor_indices if i < len(state_str))
            if corridor_indices
            else state_str
        )
        if "G" in sample or "g" in sample:
            return "green"
        if "y" in sample or "Y" in sample:
            return "yellow"
        return "red"

    def _advance_sequential_mission_locked(self, amb_ids: List[str]) -> None:
        """Enforce strict sequential stages: Depot -> Accident -> Pickup -> Hospital."""
        emg = self.active_emergency
        if emg is None or self._traci is None:
            return
        amb_id = emg.dispatched_ambulance_id
        present = amb_id in amb_ids

        # Count cleared junctions separately for Leg 1 and Leg 2
        cleared_ids = {
            r.junction_id
            for r in self._preemption.get_all_logs()
            if r.ambulance_id == amb_id and r.ambulance_crossing_time_sec is not None
        }
        leg1_sig_ids = {s.id for s in emg.leg1_signals}
        leg2_sig_ids = {s.id for s in emg.leg2_signals}
        emg.leg1_junctions_cleared = len(cleared_ids & leg1_sig_ids)
        emg.leg2_junctions_cleared = len(cleared_ids & leg2_sig_ids)

        if emg.mission_stage == MissionStage.DISPATCHED:
            if present:
                emg.mission_stage = MissionStage.EN_ROUTE_TO_ACCIDENT
                emg.active_leg = "leg1"
                self._leg1_started_at = self.sim_time_sec
                self._record_event(
                    "priority",
                    "LEG_1",
                    f"{amb_id} departed {emg.dispatched_depot.id} — EN ROUTE TO ACCIDENT ({emg.leg1_distance_m / 1000:.2f} km).",
                )
                # Place a SUMO hold stop on the accident edge so the ambulance halts for pickup
                acc_edge = self.network.edges.get(emg.emergency_edge_id)
                if acc_edge and not self._stop_placed_for_amb:
                    stop_pos = max(2.0, min(acc_edge.length_m - 2.0, acc_edge.length_m * 0.55))
                    try:
                        self._traci.vehicle.setStop(
                            amb_id,
                            emg.emergency_edge_id,
                            pos=stop_pos,
                            laneIndex=0,
                            duration=9999.0,
                        )
                        self._stop_placed_for_amb = True
                    except Exception as exc:
                        logger.warning("Could not place accident pickup stop: %s", exc)

        elif emg.mission_stage == MissionStage.EN_ROUTE_TO_ACCIDENT:
            if not present:
                return
            road_id = str(self._traci.vehicle.getRoadID(amb_id))
            speed = float(self._traci.vehicle.getSpeed(amb_id))
            is_stopped_flag = False
            try:
                is_stopped_flag = bool(self._traci.vehicle.isStopped(amb_id))
            except Exception:
                pass
            if road_id == emg.emergency_edge_id and (is_stopped_flag or speed < 0.8):
                emg.mission_stage = MissionStage.ARRIVED
                emg.active_leg = "pickup"
                emg.leg1_actual_time_sec = round(
                    self.sim_time_sec - (self._leg1_started_at or self.sim_time_sec), 1
                )
                self._pickup_started_at = self.sim_time_sec
                emg.pickup_remaining_sec = emg.pickup_duration_sec
                self._record_event(
                    "success",
                    "ARRIVED",
                    f"{amb_id} ARRIVED at accident on {emg.emergency_street_name} "
                    f"(Leg 1 time: {emg.leg1_actual_time_sec:.1f}s). Starting VICTIM PICKUP "
                    f"({emg.pickup_duration_sec:.0f}s).",
                )

        elif emg.mission_stage == MissionStage.ARRIVED:
            # Show ARRIVED briefly for 1 tick, then enter VICTIM_PICKUP countdown
            emg.mission_stage = MissionStage.VICTIM_PICKUP
            emg.active_leg = "pickup"
            emg.pickup_remaining_sec = round(
                max(0.0, emg.pickup_duration_sec - (self.sim_time_sec - (self._pickup_started_at or self.sim_time_sec))),
                1,
            )

        elif emg.mission_stage == MissionStage.VICTIM_PICKUP:
            elapsed = self.sim_time_sec - (self._pickup_started_at or self.sim_time_sec)
            rem = max(0.0, emg.pickup_duration_sec - elapsed)
            emg.pickup_remaining_sec = round(rem, 1)
            if rem <= 0.0 and present:
                # ONLY NOW (after victim pickup completes!) route Accident -> Nearest Hospital by road travel time
                leg2_edges = list(emg.leg2_edges)
                if self.emergency_planner is not None:
                    res = self.emergency_planner.shortest_edge_path_to_nearest_hospital(
                        emg.emergency_edge_id, min_distance_m=450.0
                    )
                    if res is not None:
                        hosp, computed_edges, l2_dist, l2_time = res
                        emg.selected_hospital = hosp
                        emg.leg2_edges = computed_edges
                        emg.leg2_distance_m = round(l2_dist, 1)
                        emg.leg2_estimated_time_sec = round(l2_time, 1)
                        emg.leg2_geometry = self.emergency_planner._edge_geometry(computed_edges)
                        emg.leg2_signals = self.emergency_planner.build_leg_signals(
                            computed_edges,
                            "to_hospital",
                            offset_dist_m=emg.leg1_distance_m,
                            start_order=len(emg.leg1_signals) + 1,
                        )
                        emg.route_edges = list(emg.leg1_edges) + computed_edges[1:]
                        emg.route_geometry = self.emergency_planner._edge_geometry(emg.route_edges)
                        emg.route_signals = list(emg.leg1_signals) + list(emg.leg2_signals)
                        emg.route_distance_m = round(emg.leg1_distance_m + emg.leg2_distance_m, 1)
                        emg.estimated_time_sec = round(
                            emg.leg1_estimated_time_sec + emg.leg2_estimated_time_sec, 1
                        )
                        if hosp.snapped_edge_id:
                            ret = self.emergency_planner.shortest_edge_path(
                                hosp.snapped_edge_id, emg.dispatched_depot.snapped_edge_id
                            )
                            if ret is not None:
                                r_edges, r_dist, r_time = ret
                                emg.return_edges = r_edges
                                emg.return_distance_m = round(r_dist, 1)
                                emg.return_estimated_time_sec = round(r_time, 1)
                        leg2_edges = computed_edges

                try:
                    self._traci.vehicle.setRoute(amb_id, leg2_edges)
                    self._traci.vehicle.resume(amb_id)
                except Exception as exc:
                    logger.warning("Failed switching ambulance to Leg 2 route: %s", exc)

                emg.mission_stage = MissionStage.EN_ROUTE_TO_HOSPITAL
                emg.active_leg = "leg2"
                self._leg2_started_at = self.sim_time_sec
                self._record_event(
                    "priority",
                    "LEG_2",
                    f"VICTIM PICKUP complete. {amb_id} EN ROUTE TO HOSPITAL: "
                    f"{emg.selected_hospital.name} ({emg.leg2_distance_m / 1000:.2f} km, "
                    f"{len(emg.leg2_signals)} signal(s)).",
                )

        elif emg.mission_stage == MissionStage.EN_ROUTE_TO_HOSPITAL:
            if not present:
                emg.mission_stage = MissionStage.HOSPITAL_ARRIVAL
                emg.leg2_actual_time_sec = round(
                    self.sim_time_sec - (self._leg2_started_at or self.sim_time_sec), 1
                )
                self._record_event(
                    "success",
                    "HOSPITAL",
                    f"{amb_id} reached {emg.selected_hospital.name} "
                    f"(Leg 2 time: {emg.leg2_actual_time_sec:.1f}s). Restoring all signals.",
                )
                # Restore any active signal preemption cleanly without disabling user preference
                self._preemption.set_enabled(False, self._traci, self.sim_time_sec)
                self._preemption.enabled = self.preemption_enabled

        elif emg.mission_stage == MissionStage.HOSPITAL_ARRIVAL:
            emg.mission_stage = MissionStage.COMPLETED
            emg.active_leg = "completed"
            self._record_event(
                "success",
                "COMPLETE",
                f"Mission {emg.incident_id} COMPLETED. "
                f"Leg 1: {emg.leg1_actual_time_sec or 0:.1f}s | "
                f"Leg 2: {emg.leg2_actual_time_sec or 0:.1f}s. "
                f"{amb_id} returning to {emg.dispatched_depot.id}.",
            )

    def _collect_snapshot_locked(
        self, next_sig_map: Dict[str, Tuple[Optional[str], Optional[float]]]
    ) -> SimulationSnapshot:
        vehicles: List[VehicleTelemetry] = []
        active_amb_ids: Set[str] = set()
        speed_sum = 0.0
        wait_sum = 0.0
        halting_count = 0

        # Track raw SUMO XY positions for exact metric distance calculations
        veh_xy: Dict[str, Tuple[float, float]] = {}
        veh_meta: Dict[str, Tuple[str, str]] = {}  # id -> (vtype, edge_id)
        amb_xy: Dict[str, Tuple[float, float]] = {}

        # Track remaining route distances for corridor ETA calculation
        route_edge_lengths = {eid: e.length_m for eid, e in self.network.edges.items()}

        if self._connected and self._traci is not None:
            for vid in self._traci.vehicle.getIDList():
                vtype = self._traci.vehicle.getTypeID(vid)
                is_amb = vtype == self.settings.ambulance_type_id or vid.startswith("AMB-")
                x, y = self._traci.vehicle.getPosition(vid)
                lon, lat = self._traci.simulation.convertGeo(x, y)
                speed_mps = float(self._traci.vehicle.getSpeed(vid))
                speed_kmh = speed_mps * 3.6
                angle = float(self._traci.vehicle.getAngle(vid))
                edge_id = str(self._traci.vehicle.getRoadID(vid))
                veh_xy[vid] = (float(x), float(y))
                veh_meta[vid] = (vtype, edge_id)
                if is_amb:
                    amb_xy[vid] = (float(x), float(y))
                wait_sec = float(self._traci.vehicle.getWaitingTime(vid))
                dist_m = float(self._traci.vehicle.getDistance(vid))
                try:
                    route_id = str(self._traci.vehicle.getRouteID(vid))
                except Exception:
                    route_id = None

                vehicles.append(
                    VehicleTelemetry(
                        id=vid,
                        vehicle_type=vtype,
                        is_ambulance=is_amb,
                        lat=round(float(lat), 6),
                        lon=round(float(lon), 6),
                        angle_deg=round(angle, 1),
                        speed_mps=round(speed_mps, 2),
                        speed_kmh=round(speed_kmh, 1),
                        edge_id=edge_id,
                        waiting_time_sec=round(wait_sec, 1),
                        distance_m=round(dist_m, 1),
                        route_id=route_id,
                    )
                )

                speed_sum += speed_kmh
                wait_sum += wait_sec
                if speed_mps < 0.5:
                    halting_count += 1

                if is_amb:
                    active_amb_ids.add(vid)
                    stats = self._amb_stats.setdefault(vid, _AmbulanceStats(amb_id=vid))
                    if stats.status == "scheduled":
                        stats.status = "active"
                        stats.depart_time = self.sim_time_sec
                        self._record_event(
                            "priority",
                            "DISPATCH",
                            f"Ambulance {vid} entered corridor on {edge_id}.",
                        )

                    stats.speed_samples.append(speed_kmh)
                    if speed_mps < 0.5:
                        stats.stopped_time_sec += self.settings.sumo_step_length
                        if not stats.was_stopped:
                            stats.stops_count += 1
                            stats.was_stopped = True
                    else:
                        stats.was_stopped = False

                    # Remaining distance, full route edges, and junctions remaining
                    rem_dist: Optional[float] = None
                    eta_sec: Optional[float] = None
                    route_edges_list: List[str] = []
                    route_junctions_list: List[str] = []
                    junctions_remaining = 0
                    dest_name = (
                        self.active_emergency.selected_hospital.name
                        if self.active_emergency
                        else (self.network.destination.name if self.network.destination else None)
                    )
                    dest_lat = (
                        self.active_emergency.selected_hospital.lat
                        if self.active_emergency
                        else (self.network.destination.lat if self.network.destination else None)
                    )
                    dest_lon = (
                        self.active_emergency.selected_hospital.lon
                        if self.active_emergency
                        else (self.network.destination.lon if self.network.destination else None)
                    )
                    origin_name = (
                        self.active_emergency.emergency_street_name
                        if self.active_emergency
                        else (self.network.origin.name if self.network.origin else None)
                    )
                    try:
                        route_edges_list = list(self._traci.vehicle.getRoute(vid))
                        r_idx = int(self._traci.vehicle.getRouteIndex(vid))
                        seen_nodes: List[str] = []
                        for idx_e, e_id in enumerate(route_edges_list):
                            edge_obj = self.network.edges.get(e_id)
                            if edge_obj is None:
                                continue
                            if idx_e == 0 and edge_obj.from_node:
                                seen_nodes.append(edge_obj.from_node)
                            if edge_obj.to_node and (not seen_nodes or seen_nodes[-1] != edge_obj.to_node):
                                seen_nodes.append(edge_obj.to_node)
                        route_junctions_list = seen_nodes

                        if 0 <= r_idx < len(route_edges_list):
                            cur_edge = route_edges_list[r_idx]
                            lane_pos = float(self._traci.vehicle.getLanePosition(vid))
                            cur_len = route_edge_lengths.get(cur_edge, 0.0)
                            rem = max(0.0, cur_len - lane_pos)
                            rem_junc_set: Set[str] = set()
                            cur_edge_obj = self.network.edges.get(cur_edge)
                            if cur_edge_obj and cur_edge_obj.to_node:
                                rem_junc_set.add(cur_edge_obj.to_node)
                            for e_after in route_edges_list[r_idx + 1 :]:
                                rem += route_edge_lengths.get(e_after, 0.0)
                                e_obj = self.network.edges.get(e_after)
                                if e_obj and e_obj.to_node:
                                    rem_junc_set.add(e_obj.to_node)
                            rem_dist = round(rem, 1)
                            junctions_remaining = len(rem_junc_set)
                            eff_speed_mps = max(speed_mps, 11.5 if self.preemption_enabled else 7.5)
                            eta_sec = round(rem / eff_speed_mps, 1)

                        # Keep selected real hospital name when on dynamic emergency route
                        if not self.active_emergency and route_edges_list:
                            last_edge = self.network.edges.get(route_edges_list[-1])
                            if last_edge and last_edge.to_node in self.network.nodes_latlon:
                                d_pt = self.network.nodes_latlon[last_edge.to_node]
                                dest_lat = d_pt.lat
                                dest_lon = d_pt.lon
                                if not (self.network.destination and last_edge.to_node == self.network.destination.node_id):
                                    dest_name = f"Node {last_edge.to_node}"
                    except Exception:
                        pass

                    next_tls_id, next_tls_dist = next_sig_map.get(vid, (None, None))
                    travel_elapsed = self.sim_time_sec - (stats.depart_time or self.sim_time_sec)
                    stats.last_telemetry = AmbulanceTelemetry(
                        id=vid,
                        status="active",
                        lat=round(float(lat), 6),
                        lon=round(float(lon), 6),
                        speed_kmh=round(speed_kmh, 1),
                        edge_id=edge_id,
                        route_id=route_id,
                        route_edges=route_edges_list,
                        route_junctions=route_junctions_list,
                        junctions_remaining=junctions_remaining,
                        origin_name=origin_name,
                        destination_name=dest_name,
                        destination_lat=dest_lat,
                        destination_lon=dest_lon,
                        next_signal_id=next_tls_id,
                        distance_to_next_signal_m=next_tls_dist,
                        travel_time_sec=round(travel_elapsed, 1),
                        stopped_time_sec=round(stats.stopped_time_sec, 1),
                        stops_count=stats.stops_count,
                        eta_sec=eta_sec,
                        distance_remaining_m=rem_dist,
                        signals_preempted=len(stats.preempted_signals),
                    )

        # Mark ambulances that finished their trip
        for aid, stats in self._amb_stats.items():
            if stats.status == "active" and aid not in active_amb_ids:
                stats.status = "arrived"
                stats.arrive_time = self.sim_time_sec
                elapsed = stats.arrive_time - (stats.depart_time or stats.arrive_time)
                self._record_event(
                    "success",
                    "ARRIVAL",
                    f"Ambulance {aid} arrived at destination in {elapsed:.1f}s "
                    f"(stops: {stats.stops_count}, stopped: {stats.stopped_time_sec:.1f}s).",
                )
                if stats.last_telemetry:
                    stats.last_telemetry = stats.last_telemetry.model_copy(
                        update={
                            "status": "arrived",
                            "speed_kmh": 0.0,
                            "eta_sec": 0.0,
                            "distance_remaining_m": 0.0,
                            "junctions_remaining": 0,
                            "travel_time_sec": round(elapsed, 1),
                            "signals_preempted": len(stats.preempted_signals),
                        }
                    )

        # Compute live edge congestion directly from SUMO edge metrics
        edge_congestion: List[EdgeCongestionTelemetry] = []
        mod_ratio = self.corridor_config.moderate_speed_ratio if self.corridor_config else 0.65
        heavy_ratio = self.corridor_config.heavy_speed_ratio if self.corridor_config else 0.35
        mod_halt = self.corridor_config.moderate_halting_count if self.corridor_config else 2
        heavy_halt = self.corridor_config.heavy_halting_count if self.corridor_config else 4

        if self._connected and self._traci is not None:
            # Query occupied edges + active route edges for high speed on real city networks
            target_edges: Set[str] = {
                meta[1] for meta in veh_meta.values() if meta[1] in self.network.edges
            }
            if self.active_emergency:
                target_edges.update(
                    eid for eid in self.active_emergency.route_edges if eid in self.network.edges
                )
            elif len(self.network.edges) <= 120:
                target_edges.update(self.network.edges.keys())

            for eid in target_edges:
                edge_obj = self.network.edges[eid]
                try:
                    veh_n = int(self._traci.edge.getLastStepVehicleNumber(eid))
                    halt_n = int(self._traci.edge.getLastStepHaltingNumber(eid))
                    mean_mps = float(self._traci.edge.getLastStepMeanSpeed(eid))
                except Exception:
                    continue
                free_flow = max(edge_obj.speed_mps, 1.0)
                speed_ratio = 1.0 if veh_n == 0 else min(1.0, max(0.0, mean_mps / free_flow))
                if veh_n == 0:
                    level: CongestionLevel = "low"
                elif halt_n >= heavy_halt or speed_ratio <= heavy_ratio:
                    level = "heavy"
                elif halt_n >= mod_halt or speed_ratio <= mod_ratio:
                    level = "moderate"
                else:
                    level = "low"
                edge_congestion.append(
                    EdgeCongestionTelemetry(
                        edge_id=eid,
                        vehicle_count=veh_n,
                        halting_count=halt_n,
                        avg_speed_kmh=round(mean_mps * 3.6, 1),
                        speed_ratio=round(speed_ratio, 2),
                        congestion_level=level,
                    )
                )

        # Generate strictly simulated nearby-driver proximity alerts (no real SMS/WhatsApp)
        if amb_xy and self._connected:
            for amb_id, (ax, ay) in amb_xy.items():
                for vid, (vx, vy) in veh_xy.items():
                    if vid == amb_id or vid in amb_xy:
                        continue
                    dist_m = math.hypot(vx - ax, vy - ay)
                    if dist_m > self.driver_alert_radius_m:
                        continue
                    key = (amb_id, vid)
                    last_t = self._alert_last_sent.get(key)
                    if last_t is not None and (self.sim_time_sec - last_t) < self.driver_alert_cooldown_sec:
                        continue
                    self._alert_last_sent[key] = self.sim_time_sec
                    self._alert_counter += 1
                    vtype, edge_id = veh_meta.get(vid, ("passenger", ""))
                    alert = DriverAlertRecord(
                        id=f"ALT-{self._alert_counter:04d}",
                        sim_time_sec=round(self.sim_time_sec, 1),
                        ambulance_id=amb_id,
                        vehicle_id=vid,
                        vehicle_type=vtype,
                        edge_id=edge_id,
                        distance_m=round(dist_m, 1),
                        delivered_at_sec=round(self.sim_time_sec, 1),
                        message=(
                            f"Simulated V2X alert: {amb_id} approaching ({dist_m:.0f}m away). "
                            "Yield corridor lane (simulation only)."
                        ),
                    )
                    self._driver_alerts.appendleft(alert)

        # Collect traffic light states and real queue lengths
        tls_telemetry: List[TrafficLightTelemetry] = []
        preempted_now = 0
        for tl in self._ordered_tracked_traffic_lights():
            rt = self._preemption.get_signal_state(tl.id)
            is_emergency = rt.state in (
                PreemptionState.PREEMPTION_REQUESTED,
                PreemptionState.YELLOW_TRANSITION,
                PreemptionState.ALL_RED_CLEARANCE,
                PreemptionState.EMERGENCY_GREEN,
                PreemptionState.AMBULANCE_CLEARED,
                PreemptionState.RESTORING_NORMAL,
            )
            if is_emergency:
                preempted_now += 1
                if rt.preempted_for and rt.preempted_for in self._amb_stats:
                    self._amb_stats[rt.preempted_for].preempted_signals.add(tl.id)

            # Closest active ambulance distance to this junction center (metric)
            amb_dist_m: Optional[float] = None
            tl_xy = self.network.tls_xy.get(tl.id) or self.network.nodes_xy.get(tl.id)
            if tl_xy and amb_xy:
                amb_dist_m = round(
                    min(math.hypot(ax - tl_xy[0], ay - tl_xy[1]) for ax, ay in amb_xy.values()),
                    1,
                )

            state_str = "UNKNOWN"
            phase_idx = 0
            phase_rem_sec: Optional[float] = None
            corridor_q = 0
            cross_q = 0
            wait_vals: List[float] = []

            if self._connected and self._traci is not None:
                try:
                    state_str = str(self._traci.trafficlight.getRedYellowGreenState(tl.id))
                    phase_idx = int(self._traci.trafficlight.getPhase(tl.id))
                    if rt.state == PreemptionState.NORMAL:
                        next_sw = float(self._traci.trafficlight.getNextSwitch(tl.id))
                        phase_rem_sec = round(max(0.0, next_sw - self.sim_time_sec), 1)
                    elif rt.state == PreemptionState.YELLOW_TRANSITION:
                        phase_rem_sec = round(
                            max(0.0, self._preemption.yellow_interval_sec - (self.sim_time_sec - rt.state_entered_at)),
                            1,
                        )
                    elif rt.state == PreemptionState.ALL_RED_CLEARANCE:
                        req_c = max(self._preemption.all_red_clearance_sec, self._preemption.pedestrian_clearance_sec)
                        phase_rem_sec = round(max(0.0, req_c - (self.sim_time_sec - rt.state_entered_at)), 1)
                    elif rt.state == PreemptionState.EMERGENCY_GREEN:
                        phase_rem_sec = round(
                            max(0.0, self._preemption.max_priority_duration_sec - (self.sim_time_sec - rt.priority_started_at)),
                            1,
                        )
                    elif rt.state == PreemptionState.AMBULANCE_CLEARED:
                        phase_rem_sec = round(
                            max(0.0, self._preemption.hold_buffer_sec - (self.sim_time_sec - rt.state_entered_at)),
                            1,
                        )
                    elif rt.state == PreemptionState.RESTORING_NORMAL:
                        dur = (
                            self._preemption.yellow_interval_sec
                            if rt.clearance_subphase == "yellow"
                            else self._preemption.all_red_clearance_sec
                        )
                        phase_rem_sec = round(
                            max(0.0, dur - (self.sim_time_sec - rt.clearance_subphase_entered_at)),
                            1,
                        )
                    for edge_id in self._preemption.get_incoming_edges(tl.id):
                        halt = int(self._traci.edge.getLastStepHaltingNumber(edge_id))
                        ew = float(self._traci.edge.getWaitingTime(edge_id))
                        veh_n = int(self._traci.edge.getLastStepVehicleNumber(edge_id))
                        if self._is_corridor_edge(edge_id):
                            corridor_q += halt
                        else:
                            cross_q += halt
                        if veh_n > 0:
                            wait_vals.append(ew / veh_n)
                except Exception:
                    pass

            color = (
                self._classify_display_color(state_str, tl.id)
                if state_str != "UNKNOWN"
                else "green"
            )
            tls_telemetry.append(
                TrafficLightTelemetry(
                    id=tl.id,
                    name=tl.name,
                    cross_street=tl.cross_street,
                    order=tl.order,
                    lat=tl.lat,
                    lon=tl.lon,
                    signal_verified=tl.signal_verified,
                    mode="emergency" if is_emergency else "normal",
                    phase_index=phase_idx,
                    phase_remaining_sec=phase_rem_sec,
                    state=state_str,
                    display_color=color,  # type: ignore[arg-type]
                    preemption_state=rt.state,
                    preempted_for=rt.preempted_for,
                    ambulance_distance_m=amb_dist_m,
                    queue_vehicles=corridor_q + cross_q,
                    corridor_queue_vehicles=corridor_q,
                    cross_queue_vehicles=cross_q,
                    avg_waiting_sec=round(sum(wait_vals) / len(wait_vals), 1) if wait_vals else 0.0,
                )
            )

        # Build ambulance list
        ambulances_out: List[AmbulanceTelemetry] = []
        primary_amb_speed: Optional[float] = None
        for aid, stats in self._amb_stats.items():
            if stats.last_telemetry:
                item = stats.last_telemetry.model_copy(
                    update={"signals_preempted": len(stats.preempted_signals)}
                )
            else:
                item = AmbulanceTelemetry(id=aid, status=stats.status)  # type: ignore[arg-type]
            ambulances_out.append(item)
            if primary_amb_speed is None and item.status == "active":
                primary_amb_speed = item.speed_kmh

        active_count = len(vehicles)
        avg_speed = round(speed_sum / active_count, 1) if active_count else 0.0
        avg_wait = round(wait_sum / active_count, 1) if active_count else 0.0

        # Append time-series metrics sample
        if self._connected and self.sim_time_sec > 0:
            self._metrics_history.append(
                SimulationMetricsPoint(
                    sim_time_sec=round(self.sim_time_sec, 1),
                    active_vehicles=active_count,
                    arrived_vehicles=self._total_arrived,
                    avg_speed_kmh=avg_speed,
                    avg_waiting_sec=avg_wait,
                    total_halting_vehicles=halting_count,
                    preempted_signals=preempted_now,
                    ambulance_speed_kmh=primary_amb_speed,
                )
            )

        # Ambulance KPI summary (from primary/first ambulance)
        amb_avg_spd: Optional[float] = None
        amb_travel_time: Optional[float] = None
        amb_stops = 0
        if self._amb_stats:
            first_stats = next(iter(self._amb_stats.values()))
            if first_stats.speed_samples:
                amb_avg_spd = round(sum(first_stats.speed_samples) / len(first_stats.speed_samples), 1)
            if first_stats.depart_time is not None:
                end_t = first_stats.arrive_time if first_stats.arrive_time is not None else self.sim_time_sec
                amb_travel_time = round(end_t - first_stats.depart_time, 1)
            amb_stops = first_stats.stops_count

        cleared_junctions = {
            rec.junction_id
            for rec in self._preemption.get_all_logs()
            if rec.ambulance_crossing_time_sec is not None
        }
        summary = SimulationSummary(
            total_vehicles_departed=self._total_departed,
            total_vehicles_arrived=self._total_arrived,
            active_vehicles=active_count,
            avg_speed_kmh=avg_speed,
            avg_waiting_sec=avg_wait,
            total_halting_vehicles=halting_count,
            preemption_activations=self._preemption.total_activations,
            active_preemption_requests=preempted_now,
            cleared_junctions_count=len(cleared_junctions),
            nearby_alert_count=len(self._driver_alerts),
            ambulance_avg_speed_kmh=amb_avg_spd,
            ambulance_travel_time_sec=amb_travel_time,
            ambulance_stops=amb_stops,
        )

        # Build live ambulance position map for depot availability tracking
        amb_pos_map: Dict[str, Tuple[float, float, str]] = {
            v.id: (v.lat, v.lon, v.edge_id) for v in vehicles if v.is_ambulance
        }

        return SimulationSnapshot(
            status=self.status,
            scenario_id=self.active_scenario.id if self.active_scenario else None,
            scenario_name=self.active_scenario.name if self.active_scenario else None,
            preemption_enabled=self.preemption_enabled,
            driver_alert_radius_m=self.driver_alert_radius_m,
            tick_delay_sec=self.tick_delay_sec,
            sim_time_sec=round(self.sim_time_sec, 1),
            max_time_sec=self.max_time_sec,
            vehicles=vehicles,
            traffic_lights=tls_telemetry,
            edge_congestion=edge_congestion,
            ambulances=ambulances_out,
            summary=summary,
            metrics_history=list(self._metrics_history),
            events=list(self._events),
            preemption_logs=self._preemption.get_all_logs(),
            driver_alerts=list(self._driver_alerts),
            active_emergency=self.active_emergency,
            depots=self._build_depot_states(amb_pos_map),
            error_message=self.error_message,
        )

    def get_snapshot(self) -> SimulationSnapshot:
        with self._lock:
            return self._latest_snapshot
