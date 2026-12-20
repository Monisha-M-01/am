"""Manages scenario catalog, SUMO simulation loop, and WebSocket broadcast."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Dict, List, Optional, Set

from fastapi import WebSocket

from backend.app.core.config import Settings
from backend.app.models.simulation import (
    AmbulanceDepotInfo,
    ComparisonReport,
    ComparisonRequest,
    CongestionResponse,
    DriverAlertsResponse,
    EmergencyIncident,
    HealthResponse,
    HospitalInfo,
    NetworkResponse,
    OsmFetchResponse,
    PreemptionLogsResponse,
    RouteComparisonResponse,
    ScenarioInfo,
    SignalsResponse,
    SimulationSnapshot,
    SimulationStatus,
    TrafficGenerationConfig,
    VehiclesResponse,
)
from backend.app.routing.corridor_router import CorridorRouter
from backend.app.simulation.benchmark import report_to_csv, run_paired_comparison
from backend.app.simulation.emergency_planner import (
    DynamicEmergencyPlanner,
    write_dynamic_bengaluru_scenario,
)
from backend.app.simulation.engine import SumoSimulationEngine
from backend.app.simulation.network_loader import (
    ParsedNetwork,
    attach_depots_to_network,
    attach_hospitals_to_network,
    load_sumo_network,
)
from backend.app.simulation.osm_loader import fetch_osm_road_geometry, load_corridor_config
from backend.app.simulation.traffic_generator import generate_runtime_scenario

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Tracks live WebSocket subscribers and broadcasts telemetry snapshots."""

    def __init__(self) -> None:
        self._connections: Set[WebSocket] = set()

    @property
    def client_count(self) -> int:
        return len(self._connections)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    async def broadcast_json(self, payload: dict) -> None:
        dead: List[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)


class SimulationService:
    """Singleton orchestrator used by FastAPI REST and WebSocket endpoints."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ws_manager = WebSocketManager()
        self.corridor_config = load_corridor_config(settings)
        self._scenarios: Dict[str, ScenarioInfo] = self._load_scenarios()

        # Prefer real cached Bengaluru OpenStreetMap SUMO network when present
        bengaluru_net = settings.simulation_path / "networks" / "bengaluru.net.xml"
        bengaluru_hospitals = settings.simulation_path / "networks" / "bengaluru_hospitals.json"
        bengaluru_depots = settings.simulation_path / "networks" / "bengaluru_depots.json"
        if bengaluru_net.exists():
            self._network: ParsedNetwork = load_sumo_network(
                bengaluru_net,
                corridor_meta={
                    "corridor_id": "bengaluru_city_dynamic",
                    "corridor_name": "Bengaluru Dynamic Emergency Response Network",
                    "city": "Bengaluru, India",
                },
                network_source="osm_overpass_cached",
            )
            attach_hospitals_to_network(self._network, bengaluru_hospitals)
            attach_depots_to_network(self._network, bengaluru_depots)
            self._network.available_routes = ["dynamic_nearest_hospital"]
            logger.info(
                "Loaded cached Bengaluru OSM network: %d edges, %d signals, %d hospitals, %d simulated depots",
                len(self._network.edges),
                len(self._network.traffic_lights),
                len(self._network.hospitals),
                len(self._network.depots),
            )
        else:
            self._network = load_sumo_network(
                settings.network_file,
                settings.signal_config_file,
                origin_meta={
                    "node_id": self.corridor_config.origin_node_id,
                    "name": self.corridor_config.origin_name,
                    "role": self.corridor_config.origin_role,
                },
                dest_meta={
                    "node_id": self.corridor_config.dest_node_id,
                    "name": self.corridor_config.dest_name,
                    "role": self.corridor_config.dest_role,
                },
                corridor_meta={
                    "corridor_id": self.corridor_config.corridor_id,
                    "corridor_name": self.corridor_config.corridor_name,
                    "city": self.corridor_config.city,
                },
                network_source="generated_test_network",
            )

        self.emergency_planner: Optional[DynamicEmergencyPlanner] = (
            DynamicEmergencyPlanner(self._network) if self._network.hospitals else None
        )
        self.router = CorridorRouter(self._network)
        self.engine = SumoSimulationEngine(settings, self._network, self.corridor_config)
        self.engine.emergency_planner = self.emergency_planner
        self._runner_task: Optional[asyncio.Task[None]] = None
        self._latest_comparison: Optional[ComparisonReport] = None
        self._stopping = False

        # Pre-seed an initial valid Bengaluru random emergency so map is ready on load
        if self.emergency_planner is not None:
            try:
                initial_emg = self.emergency_planner.generate_random_emergency(seed=2026)
                self.engine.set_active_emergency(initial_emg)
            except Exception as exc:
                logger.warning("Failed to seed initial random emergency: %s", exc)

    def _load_cached_osm_overlay_if_present(self) -> None:
        """Attach real OSM road geometry overlay if previously downloaded & compiled."""
        osm_net = self.corridor_config.compiled_osm_net_file
        if not osm_net.exists():
            return
        try:
            osm_parsed = load_sumo_network(osm_net, network_source="osm_overpass")
            self._network.osm_reference_edges = list(osm_parsed.edges.values())
            logger.info("Loaded %d OSM reference road edges from %s", len(osm_parsed.edges), osm_net.name)
        except Exception as exc:
            logger.warning("Failed to parse cached OSM network overlay: %s", exc)

    async def fetch_osm_overlay(self) -> OsmFetchResponse:
        ok, msg, osm_net = await asyncio.to_thread(
            fetch_osm_road_geometry, self.corridor_config, self.settings
        )
        if ok and osm_net is not None:
            self._load_cached_osm_overlay_if_present()
            return OsmFetchResponse(
                ok=True,
                message=msg,
                network_source="osm_overpass" if self._network.osm_reference_edges else "generated_test_network",
                osm_edges_loaded=len(self._network.osm_reference_edges),
            )
        return OsmFetchResponse(
            ok=False,
            message=msg,
            network_source="generated_test_network",
            osm_edges_loaded=len(self._network.osm_reference_edges),
        )

    def _load_scenarios(self) -> Dict[str, ScenarioInfo]:
        catalog_path = self.settings.scenarios_catalog_file
        if not catalog_path.exists():
            logger.warning("Scenario catalog not found at %s", catalog_path)
            return {}
        with catalog_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        result: Dict[str, ScenarioInfo] = {}
        for item in data.get("scenarios", []):
            info = ScenarioInfo(**item)
            result[info.id] = info
        return result

    def list_scenarios(self) -> List[ScenarioInfo]:
        return list(self._scenarios.values())

    def get_scenario(self, scenario_id: Optional[str]) -> ScenarioInfo:
        target_id = scenario_id or self.settings.sumo_default_scenario
        if target_id not in self._scenarios:
            if not self._scenarios:
                raise ValueError("No scenarios are configured in simulation/scenarios/scenarios.json.")
            raise ValueError(
                f"Unknown scenario '{target_id}'. Available: {list(self._scenarios.keys())}"
            )
        return self._scenarios[target_id]

    def get_network(self) -> NetworkResponse:
        return self._network.to_response()

    def get_hospitals(self) -> List[HospitalInfo]:
        return list(self._network.hospitals)

    def get_depots(self) -> List[AmbulanceDepotInfo]:
        return self.engine.get_snapshot().depots or list(self._network.depots)

    def get_current_emergency(self) -> Optional[EmergencyIncident]:
        return self.engine.active_emergency

    async def generate_random_emergency(
        self,
        seed: Optional[int] = None,
        exclude_edge_id: Optional[str] = None,
    ) -> EmergencyIncident:
        if self.emergency_planner is None:
            raise RuntimeError(
                "Dynamic hospital routing requires cached Bengaluru OSM hospitals."
            )
        prev_edge = exclude_edge_id or (
            self.engine.active_emergency.emergency_edge_id
            if self.engine.active_emergency
            else None
        )
        incident = await asyncio.to_thread(
            self.emergency_planner.generate_random_emergency, seed, prev_edge
        )
        # Stop any active simulation cleanly before switching to the new incident route
        await self._stop_loop_only()
        await asyncio.to_thread(self.engine.stop)
        snap = await asyncio.to_thread(self.engine.set_active_emergency, incident)
        await self.broadcast_snapshot(snap)
        return incident

    def compare_routes(
        self,
        origin: str = "W0",
        destination: str = "E0",
        preemption_enabled: bool = True,
    ) -> RouteComparisonResponse:
        return self.router.compare_corridor_routes(origin, destination, preemption_enabled)

    def get_health(self) -> HealthResponse:
        sumo_home = self.settings.resolve_sumo_home()
        sumo_binary = self.settings.resolve_sumo_binary()
        traci_ok = self.engine.check_traci_available()
        network_ok = self.settings.network_file.exists() and bool(self._network.edges)
        healthy = bool(sumo_binary and traci_ok and network_ok)
        snap = self.engine.get_snapshot()

        return HealthResponse(
            status="ok" if healthy else "degraded",
            service=self.settings.app_name,
            version=self.settings.app_version,
            sumo_available=bool(sumo_binary),
            sumo_binary=sumo_binary,
            sumo_home=str(sumo_home) if sumo_home else None,
            traci_available=traci_ok,
            network_loaded=network_ok,
            network_file=str(self.settings.network_file.name),
            network_source=self._network.network_source,
            simulation_status=snap.status,
            active_scenario=snap.scenario_id,
            websocket_clients=self.ws_manager.client_count,
        )

    def get_snapshot(self) -> SimulationSnapshot:
        return self.engine.get_snapshot()

    def get_vehicles(self) -> VehiclesResponse:
        snap = self.engine.get_snapshot()
        return VehiclesResponse(
            sim_time_sec=snap.sim_time_sec,
            status=snap.status,
            count=len(snap.vehicles),
            vehicles=snap.vehicles,
        )

    def get_signals(self) -> SignalsResponse:
        snap = self.engine.get_snapshot()
        return SignalsResponse(
            sim_time_sec=snap.sim_time_sec,
            status=snap.status,
            count=len(snap.traffic_lights),
            signals=snap.traffic_lights,
        )

    def get_congestion(self) -> CongestionResponse:
        snap = self.engine.get_snapshot()
        low = sum(1 for e in snap.edge_congestion if e.congestion_level == "low")
        mod = sum(1 for e in snap.edge_congestion if e.congestion_level == "moderate")
        heavy = sum(1 for e in snap.edge_congestion if e.congestion_level == "heavy")
        return CongestionResponse(
            sim_time_sec=snap.sim_time_sec,
            status=snap.status,
            low_edges=low,
            moderate_edges=mod,
            heavy_edges=heavy,
            edges=snap.edge_congestion,
        )

    def get_preemption_logs(self) -> PreemptionLogsResponse:
        snap = self.engine.get_snapshot()
        return PreemptionLogsResponse(
            sim_time_sec=snap.sim_time_sec,
            status=snap.status,
            count=len(snap.preemption_logs),
            logs=snap.preemption_logs,
        )

    def get_driver_alerts(self) -> DriverAlertsResponse:
        snap = self.engine.get_snapshot()
        return DriverAlertsResponse(
            sim_time_sec=snap.sim_time_sec,
            status=snap.status,
            alert_radius_m=snap.driver_alert_radius_m,
            count=len(snap.driver_alerts),
            alerts=snap.driver_alerts,
        )

    async def broadcast_snapshot(self, snapshot: SimulationSnapshot | None = None) -> None:
        snap = snapshot or self.engine.get_snapshot()
        await self.ws_manager.broadcast_json(
            {"type": "snapshot", "data": snap.model_dump(mode="json")}
        )

    def _ensure_loop_running(self) -> None:
        if self._runner_task is None or self._runner_task.done():
            self._stopping = False
            self._runner_task = asyncio.create_task(self._simulation_loop())

    async def _simulation_loop(self) -> None:
        logger.info("Simulation background loop started.")
        try:
            while not self._stopping:
                snap = self.engine.get_snapshot()
                if snap.status == SimulationStatus.RUNNING:
                    new_snap = await asyncio.to_thread(self.engine.step_once)
                    await self.broadcast_snapshot(new_snap)
                    if new_snap.status in (SimulationStatus.COMPLETED, SimulationStatus.ERROR):
                        break
                    await asyncio.sleep(new_snap.tick_delay_sec)
                elif snap.status == SimulationStatus.PAUSED:
                    await asyncio.sleep(0.2)
                else:
                    break
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.exception("Simulation loop error: %s", exc)
        finally:
            logger.info("Simulation background loop exited.")

    async def start_simulation(
        self,
        scenario_id: Optional[str] = None,
        preemption_enabled: Optional[bool] = None,
        tick_delay_sec: Optional[float] = None,
        random_seed: Optional[int] = None,
        traffic_config: Optional[TrafficGenerationConfig] = None,
    ) -> SimulationSnapshot:
        scenario = self.get_scenario(scenario_id)
        await self._stop_loop_only()

        custom_cfg_file = None
        effective_seed = random_seed

        # When running on real Bengaluru OSM network, always generate dynamic 2-leg route
        if self.emergency_planner is not None and self.engine.active_emergency is not None:
            incident = self.engine.active_emergency
            # Keep performance-comparison seed separate from emergency randomization seed
            run_seed = random_seed if random_seed is not None else incident.seed
            tcfg = traffic_config or TrafficGenerationConfig(
                density="heavy" if scenario.demand_level == "heavy" else "moderate",
                end_time_sec=float(scenario.duration_sec),
                random_seed=run_seed,
                ambulance_depart_sec=5.0,
            )
            amb_id = incident.dispatched_ambulance_id
            gen_dyn = await asyncio.to_thread(
                write_dynamic_bengaluru_scenario,
                self._network,
                self.emergency_planner,
                incident,
                self.settings.simulation_path,
                tcfg,
                amb_id,
                self.settings.sumo_step_length,
                True,  # strict sequential Leg 1 -> Pickup -> Leg 2!
            )
            custom_cfg_file = gen_dyn.config_file
            effective_seed = run_seed
            scenario = scenario.model_copy(
                update={
                    "name": f"{incident.incident_id}: {incident.dispatched_depot.id} → Accident → {incident.selected_hospital.name}",
                    "duration_sec": int(max(360, tcfg.end_time_sec)),
                    "ambulances": [amb_id],
                }
            )
        elif traffic_config is not None:
            gen = await asyncio.to_thread(
                generate_runtime_scenario,
                self._network,
                self.router,
                self.settings.simulation_path,
                traffic_config,
                "AMB-01",
                self.settings.sumo_step_length,
            )
            custom_cfg_file = gen.config_file
            effective_seed = gen.random_seed
            scenario = scenario.model_copy(
                update={
                    "name": f"Custom Traffic ({traffic_config.density}, seed {gen.random_seed})",
                    "duration_sec": int(traffic_config.end_time_sec),
                    "ambulances": [gen.ambulance_id],
                }
            )

        snap = await asyncio.to_thread(
            self.engine.start,
            scenario,
            preemption_enabled,
            tick_delay_sec,
            custom_cfg_file,
            effective_seed,
        )
        await self.broadcast_snapshot(snap)
        self._ensure_loop_running()
        return snap

    async def reset_simulation(self) -> SimulationSnapshot:
        await self._stop_loop_only()
        snap = await asyncio.to_thread(self.engine.reset)
        await self.broadcast_snapshot(snap)
        return snap

    async def pause_simulation(self) -> SimulationSnapshot:
        snap = await asyncio.to_thread(self.engine.pause)
        await self.broadcast_snapshot(snap)
        return snap

    async def resume_simulation(self) -> SimulationSnapshot:
        snap = await asyncio.to_thread(self.engine.resume)
        await self.broadcast_snapshot(snap)
        if snap.status == SimulationStatus.RUNNING:
            self._ensure_loop_running()
        return snap

    async def stop_simulation(self) -> SimulationSnapshot:
        await self._stop_loop_only()
        snap = await asyncio.to_thread(self.engine.stop)
        await self.broadcast_snapshot(snap)
        return snap

    async def step_simulation(self) -> SimulationSnapshot:
        snap = self.engine.get_snapshot()
        if snap.status == SimulationStatus.PAUSED:
            # Temporarily step one tick while remaining paused
            self.engine.status = SimulationStatus.RUNNING
            stepped = await asyncio.to_thread(self.engine.step_once)
            if stepped.status == SimulationStatus.RUNNING:
                self.engine.status = SimulationStatus.PAUSED
                stepped = stepped.model_copy(update={"status": SimulationStatus.PAUSED})
                self.engine._latest_snapshot = stepped  # noqa: SLF001
            await self.broadcast_snapshot(stepped)
            return stepped
        return snap

    async def set_preemption(self, enabled: bool) -> SimulationSnapshot:
        snap = await asyncio.to_thread(self.engine.set_preemption, enabled)
        await self.broadcast_snapshot(snap)
        return snap

    async def set_speed(self, tick_delay_sec: float) -> SimulationSnapshot:
        snap = await asyncio.to_thread(self.engine.set_tick_delay, tick_delay_sec)
        await self.broadcast_snapshot(snap)
        return snap

    async def set_alert_radius(self, radius_meters: float) -> SimulationSnapshot:
        snap = await asyncio.to_thread(self.engine.set_alert_radius, radius_meters)
        await self.broadcast_snapshot(snap)
        return snap

    async def dispatch_ambulance(
        self, route_id: str, vehicle_id: Optional[str] = None
    ) -> tuple[str, SimulationSnapshot]:
        amb_id, snap = await asyncio.to_thread(
            self.engine.dispatch_ambulance, route_id, vehicle_id
        )
        await self.broadcast_snapshot(snap)
        return amb_id, snap

    async def run_comparison(self, req: ComparisonRequest) -> ComparisonReport:
        report = await asyncio.to_thread(
            run_paired_comparison,
            self.settings,
            self._network,
            self.router,
            req,
            self.emergency_planner,
            self.engine.active_emergency,
        )
        self._latest_comparison = report
        return report

    def get_latest_comparison(self) -> Optional[ComparisonReport]:
        return self._latest_comparison

    def export_comparison_csv(self) -> Optional[str]:
        if self._latest_comparison is None:
            return None
        return report_to_csv(self._latest_comparison)

    async def _stop_loop_only(self) -> None:
        self._stopping = True
        if self._runner_task and not self._runner_task.done():
            self._runner_task.cancel()
            try:
                await self._runner_task
            except asyncio.CancelledError:
                pass
        self._runner_task = None

    async def shutdown(self) -> None:
        await self._stop_loop_only()
        await asyncio.to_thread(self.engine.stop)
