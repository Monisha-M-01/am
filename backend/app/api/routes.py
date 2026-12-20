"""FastAPI REST endpoints for Ambulance Green Corridor."""

from __future__ import annotations

from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from backend.app.models.simulation import (
    AlertRadiusRequest,
    AmbulanceDepotInfo,
    ComparisonReport,
    ComparisonRequest,
    CongestionResponse,
    ControlResponse,
    DispatchAmbulanceRequest,
    DriverAlertsResponse,
    EmergencyIncident,
    HealthResponse,
    HospitalInfo,
    NetworkResponse,
    OsmFetchResponse,
    PreemptionLogsResponse,
    PreemptionToggleRequest,
    RandomEmergencyRequest,
    RouteComparisonResponse,
    ScenarioInfo,
    SignalsResponse,
    SimulationMetricsPoint,
    SimulationSnapshot,
    SpeedControlRequest,
    StartSimulationRequest,
    VehiclesResponse,
)
from backend.app.services.simulation_service import SimulationService

router = APIRouter(prefix="/api", tags=["Ambulance Green Corridor"])


def get_service(request: Request) -> SimulationService:
    return request.app.state.simulation_service


@router.get("/health", response_model=HealthResponse)
async def health_check(service: SimulationService = Depends(get_service)) -> HealthResponse:
    """Report backend readiness, Eclipse SUMO/TraCI detection, and network status."""
    return service.get_health()


@router.get("/scenarios", response_model=List[ScenarioInfo])
async def list_scenarios(service: SimulationService = Depends(get_service)) -> List[ScenarioInfo]:
    """List available Eclipse SUMO simulation scenarios."""
    return service.list_scenarios()


@router.get("/network", response_model=NetworkResponse)
async def get_network(service: SimulationService = Depends(get_service)) -> NetworkResponse:
    """Return georeferenced SUMO network geometry and signalized intersections."""
    return service.get_network()


@router.post("/network/fetch-osm", response_model=OsmFetchResponse)
async def fetch_osm_network(service: SimulationService = Depends(get_service)) -> OsmFetchResponse:
    """Attempt to download real OpenStreetMap road geometry for the configured corridor."""
    return await service.fetch_osm_overlay()


@router.get("/hospitals", response_model=List[HospitalInfo])
async def list_hospitals(service: SimulationService = Depends(get_service)) -> List[HospitalInfo]:
    """List cached real OpenStreetMap hospitals mapped onto the SUMO road network."""
    return service.get_hospitals()


@router.get("/depots", response_model=List[AmbulanceDepotInfo])
async def list_depots(service: SimulationService = Depends(get_service)) -> List[AmbulanceDepotInfo]:
    """List all simulated ambulance depots and live ambulance availability states."""
    return service.get_depots()


@router.get("/emergency/current", response_model=EmergencyIncident)
async def get_current_emergency(
    service: SimulationService = Depends(get_service),
) -> EmergencyIncident:
    incident = service.get_current_emergency()
    if incident is None:
        raise HTTPException(status_code=404, detail="No active emergency incident generated yet.")
    return incident


@router.post("/emergency/random", response_model=EmergencyIncident)
async def generate_random_emergency(
    payload: RandomEmergencyRequest | None = None,
    service: SimulationService = Depends(get_service),
) -> EmergencyIncident:
    """Pick a random valid road edge, select nearest reachable hospital, compute route."""
    req = payload or RandomEmergencyRequest()
    try:
        return await service.generate_random_emergency(
            seed=req.seed,
            exclude_edge_id=req.exclude_edge_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/routing/compare", response_model=RouteComparisonResponse)
async def compare_routes(
    origin: str = Query(default="W0"),
    destination: str = Query(default="E0"),
    preemption: bool = Query(default=True),
    service: SimulationService = Depends(get_service),
) -> RouteComparisonResponse:
    """Compute and compare shortest-time arterial vs bypass emergency routes."""
    return service.compare_routes(origin=origin, destination=destination, preemption_enabled=preemption)


@router.get("/simulation/state", response_model=SimulationSnapshot)
async def get_simulation_state(
    service: SimulationService = Depends(get_service),
) -> SimulationSnapshot:
    """Return the latest real-time simulation snapshot."""
    return service.get_snapshot()


@router.get("/simulation/vehicles", response_model=VehiclesResponse)
async def get_simulation_vehicles(
    service: SimulationService = Depends(get_service),
) -> VehiclesResponse:
    """Return live simulated vehicle locations and speeds directly from SUMO/TraCI."""
    return service.get_vehicles()


@router.get("/simulation/signals", response_model=SignalsResponse)
async def get_simulation_signals(
    service: SimulationService = Depends(get_service),
) -> SignalsResponse:
    """Return live traffic signal phases, queues, and preemption states from SUMO/TraCI."""
    return service.get_signals()


@router.get("/simulation/congestion", response_model=CongestionResponse)
async def get_simulation_congestion(
    service: SimulationService = Depends(get_service),
) -> CongestionResponse:
    """Return edge-level congestion metrics computed from live SUMO/TraCI step data."""
    return service.get_congestion()


@router.get("/simulation/preemption-logs", response_model=PreemptionLogsResponse)
async def get_preemption_logs(
    service: SimulationService = Depends(get_service),
) -> PreemptionLogsResponse:
    """Return structured audit records for every junction preemption cycle."""
    return service.get_preemption_logs()


@router.get("/simulation/driver-alerts", response_model=DriverAlertsResponse)
async def get_driver_alerts(
    service: SimulationService = Depends(get_service),
) -> DriverAlertsResponse:
    """Return strictly simulated nearby-driver V2X alerts (no real SMS/WhatsApp)."""
    return service.get_driver_alerts()


@router.post("/simulation/alert-radius", response_model=ControlResponse)
async def set_alert_radius(
    payload: AlertRadiusRequest,
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.set_alert_radius(payload.radius_meters)
    return ControlResponse(
        ok=True,
        message=f"Simulated driver alert radius set to {payload.radius_meters:.0f}m.",
        snapshot=snapshot,
    )


@router.get("/metrics/history", response_model=List[SimulationMetricsPoint])
async def get_metrics_history(
    service: SimulationService = Depends(get_service),
) -> List[SimulationMetricsPoint]:
    """Return recorded time-series metrics for the active or completed run."""
    return service.get_snapshot().metrics_history


@router.post("/simulation/start", response_model=ControlResponse)
async def start_simulation(
    payload: StartSimulationRequest,
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    """Launch a new Eclipse SUMO + TraCI simulation scenario."""
    try:
        snapshot = await service.start_simulation(
            scenario_id=payload.scenario_id,
            preemption_enabled=payload.preemption_enabled,
            tick_delay_sec=payload.tick_delay_sec,
            random_seed=payload.random_seed,
            traffic_config=payload.traffic_config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return ControlResponse(ok=True, message="Simulation started.", snapshot=snapshot)


@router.post("/simulation/pause", response_model=ControlResponse)
async def pause_simulation(
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.pause_simulation()
    return ControlResponse(ok=True, message="Simulation paused.", snapshot=snapshot)


@router.post("/simulation/resume", response_model=ControlResponse)
async def resume_simulation(
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.resume_simulation()
    return ControlResponse(ok=True, message="Simulation resumed.", snapshot=snapshot)


@router.post("/simulation/stop", response_model=ControlResponse)
async def stop_simulation(
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.stop_simulation()
    return ControlResponse(ok=True, message="Simulation stopped.", snapshot=snapshot)


@router.post("/simulation/reset", response_model=ControlResponse)
async def reset_simulation(
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    """Stop active SUMO subprocess and reset telemetry to initial idle state."""
    snapshot = await service.reset_simulation()
    return ControlResponse(ok=True, message="Simulation reset.", snapshot=snapshot)


@router.post("/simulation/step", response_model=ControlResponse)
async def step_simulation(
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.step_simulation()
    return ControlResponse(ok=True, message="Advanced one simulation step.", snapshot=snapshot)


@router.post("/simulation/preemption", response_model=ControlResponse)
async def toggle_preemption(
    payload: PreemptionToggleRequest,
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.set_preemption(payload.enabled)
    state_label = "enabled" if payload.enabled else "disabled"
    return ControlResponse(
        ok=True,
        message=f"Green Corridor preemption {state_label}.",
        snapshot=snapshot,
    )


@router.post("/simulation/speed", response_model=ControlResponse)
async def set_simulation_speed(
    payload: SpeedControlRequest,
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    snapshot = await service.set_speed(payload.tick_delay_sec)
    return ControlResponse(ok=True, message="Simulation step interval updated.", snapshot=snapshot)


@router.post("/simulation/dispatch", response_model=ControlResponse)
async def dispatch_ambulance(
    payload: DispatchAmbulanceRequest,
    service: SimulationService = Depends(get_service),
) -> ControlResponse:
    try:
        amb_id, snapshot = await service.dispatch_ambulance(
            route_id=payload.route_id,
            vehicle_id=payload.vehicle_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return ControlResponse(
        ok=True,
        message=f"Dispatched ambulance {amb_id} onto route {payload.route_id}.",
        snapshot=snapshot,
        metadata={"ambulance_id": amb_id, "route_id": payload.route_id},
    )


@router.post("/comparison/run", response_model=ComparisonReport)
async def run_scenario_comparison(
    payload: ComparisonRequest,
    service: SimulationService = Depends(get_service),
) -> ComparisonReport:
    """Execute independent paired Normal vs Green Corridor SUMO runs across seeds."""
    try:
        return await service.run_comparison(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/comparison/latest", response_model=ComparisonReport)
async def get_latest_comparison(
    service: SimulationService = Depends(get_service),
) -> ComparisonReport:
    report = service.get_latest_comparison()
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="No comparison run completed yet. Click 'Compare Both Scenarios' to run SUMO.",
        )
    return report


@router.get("/comparison/export")
async def export_comparison(
    format: Literal["csv", "json"] = Query(default="json"),
    service: SimulationService = Depends(get_service),
):
    report = service.get_latest_comparison()
    if report is None:
        raise HTTPException(status_code=404, detail="No comparison report available to export.")

    if format == "csv":
        csv_text = service.export_comparison_csv() or ""
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="green_corridor_comparison.csv"'
            },
        )
    return JSONResponse(
        content=report.model_dump(mode="json"),
        headers={
            "Content-Disposition": 'attachment; filename="green_corridor_comparison.json"'
        },
    )
