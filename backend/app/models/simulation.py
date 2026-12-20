"""Schemas for health, scenarios, network topology, congestion, telemetry, and routing."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class SimulationStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    ERROR = "error"


class PreemptionState(str, Enum):
    NORMAL = "NORMAL"
    PREEMPTION_REQUESTED = "PREEMPTION_REQUESTED"
    YELLOW_TRANSITION = "YELLOW_TRANSITION"
    ALL_RED_CLEARANCE = "ALL_RED_CLEARANCE"
    EMERGENCY_GREEN = "EMERGENCY_GREEN"
    AMBULANCE_CLEARED = "AMBULANCE_CLEARED"
    RESTORING_NORMAL = "RESTORING_NORMAL"
    NORMAL_RESTORED = "NORMAL_RESTORED"


class MissionStage(str, Enum):
    """Exact sequential two-leg emergency ambulance mission lifecycle."""

    DISPATCHED = "DISPATCHED"
    EN_ROUTE_TO_ACCIDENT = "EN_ROUTE_TO_ACCIDENT"
    ARRIVED = "ARRIVED"
    VICTIM_PICKUP = "VICTIM_PICKUP"
    EN_ROUTE_TO_HOSPITAL = "EN_ROUTE_TO_HOSPITAL"
    HOSPITAL_ARRIVAL = "HOSPITAL_ARRIVAL"
    COMPLETED = "COMPLETED"


class PreemptionLogRecord(BaseModel):
    """Audit record capturing the full safety lifecycle of one junction preemption."""

    junction_id: str
    ambulance_id: str
    approach_direction: str
    approach_edge: str
    distance_at_request_m: float
    eta_at_request_sec: Optional[float] = None
    conflicting_link_count: int = 0
    pedestrian_clearance_sec: float = 0.0
    pedestrian_clearance_completed: bool = False
    request_time_sec: float
    yellow_transition_time_sec: Optional[float] = None
    all_red_clearance_time_sec: Optional[float] = None
    green_activation_time_sec: Optional[float] = None
    ambulance_crossing_time_sec: Optional[float] = None
    restoration_transition_time_sec: Optional[float] = None
    restoration_time_sec: Optional[float] = None
    current_state: PreemptionState = PreemptionState.NORMAL
    abort_reason: Optional[str] = None


CongestionLevel = Literal["low", "moderate", "heavy"]
NetworkSourceType = Literal[
    "osm_overpass",
    "osm_overpass_cached",
    "generated_test_network",
]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    sumo_available: bool
    sumo_binary: Optional[str] = None
    sumo_home: Optional[str] = None
    traci_available: bool
    network_loaded: bool
    network_file: str
    network_source: NetworkSourceType = "generated_test_network"
    simulation_status: SimulationStatus
    active_scenario: Optional[str] = None
    websocket_clients: int = 0
    safety_mode: str = "simulation_only_no_hardware"


class ScenarioInfo(BaseModel):
    id: str
    name: str
    description: str
    config_file: str
    default_preemption: bool
    duration_sec: int
    ambulances: List[str]
    demand_level: str


class TrafficGenerationConfig(BaseModel):
    """Configurable traffic demand and ambulance dispatch parameters for SUMO."""

    density: Literal["low", "moderate", "heavy"] = "moderate"
    density_multiplier: float = Field(default=1.0, ge=0.3, le=2.5)
    begin_time_sec: float = Field(default=0.0, ge=0.0, le=300.0)
    end_time_sec: float = Field(default=300.0, ge=60.0, le=900.0)
    speed_multiplier: float = Field(default=1.0, ge=0.6, le=1.5)
    passenger_share: float = Field(default=80.0, ge=0.0, le=100.0)
    bus_share: float = Field(default=12.0, ge=0.0, le=100.0)
    truck_share: float = Field(default=8.0, ge=0.0, le=100.0)
    random_seed: int = Field(default=42, ge=0, le=999999)
    ambulance_origin: str = "W0"
    ambulance_destination: str = "E0"
    ambulance_depart_sec: float = Field(default=18.0, ge=0.0, le=600.0)


class StartSimulationRequest(BaseModel):
    scenario_id: Optional[str] = None
    preemption_enabled: Optional[bool] = None
    tick_delay_sec: Optional[float] = Field(default=None, ge=0.05, le=2.0)
    random_seed: Optional[int] = Field(default=None, ge=0, le=999999)
    traffic_config: Optional[TrafficGenerationConfig] = None


class PreemptionToggleRequest(BaseModel):
    enabled: bool


class SpeedControlRequest(BaseModel):
    tick_delay_sec: float = Field(ge=0.05, le=2.0)


class DispatchAmbulanceRequest(BaseModel):
    vehicle_id: Optional[str] = None
    route_id: str = "corridor_eb"


class LatLon(BaseModel):
    lat: float
    lon: float


class LandmarkLocation(BaseModel):
    node_id: str
    name: str
    role: str
    lat: float
    lon: float


class NetworkEdge(BaseModel):
    id: str
    from_node: str
    to_node: str
    name: Optional[str] = None
    road_type: str
    length_m: float
    speed_mps: float
    num_lanes: int
    is_corridor: bool
    geometry: List[LatLon]


class HospitalInfo(BaseModel):
    id: str
    name: str
    lat: float
    lon: float
    emergency_tag: Optional[str] = None
    address: Optional[str] = None
    source: str = "osm_overpass_cached"
    metadata_incomplete: bool = True
    snapped_edge_id: Optional[str] = None
    snapped_node_id: Optional[str] = None


class AmbulanceDepotInfo(BaseModel):
    """Simulated ambulance depot snapped to a valid connected road edge."""

    id: str
    name: str
    ambulance_id: str
    home_depot_id: str = ""
    availability: Literal[
        "available", "dispatched", "en_route", "transporting", "returning"
    ] = "available"
    is_simulated: bool = True
    lat: float
    lon: float
    current_lat: float
    current_lon: float
    current_edge_id: str = ""
    snapped_edge_id: str
    snapped_node_id: Optional[str] = None
    assigned_incident_id: Optional[str] = None
    route_edges: List[str] = Field(default_factory=list)


class DispatchCandidateETA(BaseModel):
    """Road-network response time evaluation for one available ambulance."""

    depot_id: str
    depot_name: str
    ambulance_id: str
    reachable: bool
    distance_m: Optional[float] = None
    estimated_time_sec: Optional[float] = None
    selected: bool = False


class RouteSignalStop(BaseModel):
    id: str
    name: str
    order: int
    lat: float
    lon: float
    distance_from_start_m: float
    leg: Literal["to_emergency", "to_hospital"] = "to_hospital"
    signal_source: Literal["osm_tagged", "simulated"] = "simulated"


class EmergencyIncident(BaseModel):
    incident_id: str
    seed: int
    data_source: NetworkSourceType = "osm_overpass_cached"
    # Selected closest available depot & ambulance
    dispatched_ambulance_id: str
    dispatched_depot: AmbulanceDepotInfo
    selection_reason: str = ""
    dispatch_candidates: List[DispatchCandidateETA] = Field(default_factory=list)
    # Emergency accident position snapped ON a real road
    emergency_edge_id: str
    emergency_street_name: str
    emergency_lat: float
    emergency_lon: float
    # Nearest reachable hospital by road-network travel time
    selected_hospital: HospitalInfo
    # Leg 1: Depot -> Accident location
    leg1_edges: List[str] = Field(default_factory=list)
    leg1_geometry: List[LatLon] = Field(default_factory=list)
    leg1_distance_m: float = 0.0
    leg1_estimated_time_sec: float = 0.0
    # Leg 2: Accident location -> Hospital
    leg2_edges: List[str] = Field(default_factory=list)
    leg2_geometry: List[LatLon] = Field(default_factory=list)
    leg2_distance_m: float = 0.0
    leg2_estimated_time_sec: float = 0.0
    # Leg 3: Hospital -> Home Depot (return before becoming available again)
    return_edges: List[str] = Field(default_factory=list)
    return_distance_m: float = 0.0
    return_estimated_time_sec: float = 0.0
    # Sequential two-journey tracking (separate Leg 1 and Leg 2!)
    mission_stage: MissionStage = MissionStage.DISPATCHED
    active_leg: Literal["leg1", "pickup", "leg2", "completed"] = "leg1"
    pickup_duration_sec: float = 8.0
    pickup_remaining_sec: float = 0.0
    leg1_signals: List[RouteSignalStop] = Field(default_factory=list)
    leg2_signals: List[RouteSignalStop] = Field(default_factory=list)
    leg1_actual_time_sec: Optional[float] = None
    leg2_actual_time_sec: Optional[float] = None
    leg1_junctions_cleared: int = 0
    leg2_junctions_cleared: int = 0
    # Combined continuous turn-legal SUMO route
    route_edges: List[str]
    route_junctions: List[str]
    route_geometry: List[LatLon]
    route_distance_m: float
    straight_line_distance_m: float
    estimated_time_sec: float
    route_signals: List[RouteSignalStop]
    distinct_streets_count: int = 1


class RandomEmergencyRequest(BaseModel):
    seed: Optional[int] = Field(default=None, ge=0, le=999999)
    exclude_edge_id: Optional[str] = None


class JunctionNode(BaseModel):
    id: str
    name: str
    node_type: str
    is_signalized: bool
    signal_verified: bool = False
    is_on_corridor: bool = False
    lat: float
    lon: float


class TrafficLightNode(BaseModel):
    id: str
    name: str
    cross_street: str
    order: int
    lat: float
    lon: float
    signal_verified: bool = False


class NetworkResponse(BaseModel):
    corridor_id: str
    corridor_name: str
    city: str
    origin_label: str
    destination_label: str
    city_note: str
    network_source: NetworkSourceType = "generated_test_network"
    network_source_label: str = (
        "Generated Test Network — Simulated Intersections (Not Verified Real-World Signals)"
    )
    signals_verified: bool = False
    origin: Optional[LandmarkLocation] = None
    destination: Optional[LandmarkLocation] = None
    center: LatLon
    bounds: List[List[float]]
    edges: List[NetworkEdge]
    osm_reference_edges: List[NetworkEdge] = Field(default_factory=list)
    junctions: List[JunctionNode] = Field(default_factory=list)
    traffic_lights: List[TrafficLightNode]
    hospitals: List[HospitalInfo] = Field(default_factory=list)
    depots: List[AmbulanceDepotInfo] = Field(default_factory=list)
    available_routes: List[str]


class OsmFetchResponse(BaseModel):
    ok: bool
    message: str
    network_source: NetworkSourceType
    osm_edges_loaded: int = 0


class EdgeCongestionTelemetry(BaseModel):
    edge_id: str
    vehicle_count: int
    halting_count: int
    avg_speed_kmh: float
    speed_ratio: float
    congestion_level: CongestionLevel


class VehicleTelemetry(BaseModel):
    id: str
    vehicle_type: str
    is_ambulance: bool
    lat: float
    lon: float
    angle_deg: float
    speed_mps: float
    speed_kmh: float
    edge_id: str
    waiting_time_sec: float
    distance_m: float = 0.0
    route_id: Optional[str] = None


class AlertRadiusRequest(BaseModel):
    radius_meters: float = Field(ge=30.0, le=500.0)


class DriverAlertRecord(BaseModel):
    """Strictly simulated V2X driver proximity alert (no real SMS/WhatsApp sent)."""

    id: str
    sim_time_sec: float
    ambulance_id: str
    vehicle_id: str
    vehicle_type: str
    edge_id: str
    distance_m: float
    delivered_at_sec: float
    channel: str = "SIMULATED_V2X_BROADCAST"
    delivery_status: Literal["DELIVERED_SIMULATED"] = "DELIVERED_SIMULATED"
    message: str


class TrafficLightTelemetry(BaseModel):
    id: str
    name: str
    cross_street: str
    order: int
    lat: float
    lon: float
    signal_verified: bool = False
    mode: Literal["normal", "emergency"] = "normal"
    phase_index: int
    phase_remaining_sec: Optional[float] = None
    state: str
    display_color: Literal["green", "yellow", "red"]
    preemption_state: PreemptionState
    preempted_for: Optional[str] = None
    ambulance_distance_m: Optional[float] = None
    queue_vehicles: int
    corridor_queue_vehicles: int
    cross_queue_vehicles: int
    avg_waiting_sec: float


class AmbulanceTelemetry(BaseModel):
    id: str
    status: Literal["scheduled", "active", "arrived"]
    lat: Optional[float] = None
    lon: Optional[float] = None
    speed_kmh: float = 0.0
    edge_id: Optional[str] = None
    route_id: Optional[str] = None
    route_edges: List[str] = Field(default_factory=list)
    route_junctions: List[str] = Field(default_factory=list)
    junctions_remaining: int = 0
    origin_name: Optional[str] = None
    destination_name: Optional[str] = None
    destination_lat: Optional[float] = None
    destination_lon: Optional[float] = None
    next_signal_id: Optional[str] = None
    distance_to_next_signal_m: Optional[float] = None
    travel_time_sec: float = 0.0
    stopped_time_sec: float = 0.0
    stops_count: int = 0
    eta_sec: Optional[float] = None
    distance_remaining_m: Optional[float] = None
    signals_preempted: int = 0


class SimulationMetricsPoint(BaseModel):
    sim_time_sec: float
    active_vehicles: int
    arrived_vehicles: int
    avg_speed_kmh: float
    avg_waiting_sec: float
    total_halting_vehicles: int
    preempted_signals: int
    ambulance_speed_kmh: Optional[float] = None


class SimulationEvent(BaseModel):
    sim_time_sec: float
    level: Literal["info", "priority", "warning", "success", "error"]
    category: str
    message: str


class SimulationSummary(BaseModel):
    total_vehicles_departed: int = 0
    total_vehicles_arrived: int = 0
    active_vehicles: int = 0
    avg_speed_kmh: float = 0.0
    avg_waiting_sec: float = 0.0
    total_halting_vehicles: int = 0
    preemption_activations: int = 0
    active_preemption_requests: int = 0
    cleared_junctions_count: int = 0
    nearby_alert_count: int = 0
    ambulance_avg_speed_kmh: Optional[float] = None
    ambulance_travel_time_sec: Optional[float] = None
    ambulance_stops: int = 0


class SimulationSnapshot(BaseModel):
    status: SimulationStatus
    scenario_id: Optional[str] = None
    scenario_name: Optional[str] = None
    preemption_enabled: bool
    driver_alert_radius_m: float = 150.0
    tick_delay_sec: float
    sim_time_sec: float
    max_time_sec: float
    vehicles: List[VehicleTelemetry] = Field(default_factory=list)
    traffic_lights: List[TrafficLightTelemetry] = Field(default_factory=list)
    edge_congestion: List[EdgeCongestionTelemetry] = Field(default_factory=list)
    ambulances: List[AmbulanceTelemetry] = Field(default_factory=list)
    summary: SimulationSummary = Field(default_factory=SimulationSummary)
    metrics_history: List[SimulationMetricsPoint] = Field(default_factory=list)
    events: List[SimulationEvent] = Field(default_factory=list)
    preemption_logs: List[PreemptionLogRecord] = Field(default_factory=list)
    driver_alerts: List[DriverAlertRecord] = Field(default_factory=list)
    active_emergency: Optional[EmergencyIncident] = None
    depots: List[AmbulanceDepotInfo] = Field(default_factory=list)
    error_message: Optional[str] = None


class RouteOption(BaseModel):
    id: str
    label: str
    edges: List[str]
    junctions: List[str] = Field(default_factory=list)
    distance_m: float
    estimated_time_sec: float
    signal_count: int
    geometry: List[LatLon]


class RouteComparisonResponse(BaseModel):
    origin: str
    destination: str
    routes: List[RouteOption]


class ControlResponse(BaseModel):
    ok: bool
    message: str
    snapshot: SimulationSnapshot
    metadata: Dict[str, Any] = Field(default_factory=dict)


class VehiclesResponse(BaseModel):
    sim_time_sec: float
    status: SimulationStatus
    count: int
    vehicles: List[VehicleTelemetry]


class SignalsResponse(BaseModel):
    sim_time_sec: float
    status: SimulationStatus
    count: int
    signals: List[TrafficLightTelemetry]


class CongestionResponse(BaseModel):
    sim_time_sec: float
    status: SimulationStatus
    low_edges: int
    moderate_edges: int
    heavy_edges: int
    edges: List[EdgeCongestionTelemetry]


class PreemptionLogsResponse(BaseModel):
    sim_time_sec: float
    status: SimulationStatus
    count: int
    logs: List[PreemptionLogRecord]


class DriverAlertsResponse(BaseModel):
    sim_time_sec: float
    status: SimulationStatus
    alert_radius_m: float
    count: int
    safety_note: str = "Simulated in-app alerts only. No real SMS, WhatsApp, or external notifications sent."
    alerts: List[DriverAlertRecord]


class ComparisonRequest(BaseModel):
    """Parameters for running independent paired Normal vs Green Corridor SUMO runs."""

    seeds: List[int] = Field(default_factory=lambda: [101, 202, 303], min_length=1, max_length=5)
    density: Literal["low", "moderate", "heavy"] = "moderate"
    density_multiplier: float = Field(default=1.0, ge=0.3, le=2.0)
    speed_multiplier: float = Field(default=1.0, ge=0.6, le=1.4)
    duration_sec: float = Field(default=260.0, ge=150.0, le=600.0)
    ambulance_origin: str = "W0"
    ambulance_destination: str = "E0"
    ambulance_depart_sec: float = Field(default=15.0, ge=0.0, le=120.0)
    passenger_share: float = Field(default=78.0, ge=0.0, le=100.0)
    bus_share: float = Field(default=14.0, ge=0.0, le=100.0)
    truck_share: float = Field(default=8.0, ge=0.0, le=100.0)


class JunctionPerfMetrics(BaseModel):
    junction_id: str
    junction_name: str
    waiting_time_sec: float = 0.0
    stops: int = 0
    avg_speed_kmh: float = 0.0
    preempted: bool = False


class ScenarioRunMetrics(BaseModel):
    scenario_label: Literal["NORMAL_TRAFFIC", "GREEN_CORRIDOR"]
    seed: int
    preemption_enabled: bool
    driver_alerts_enabled: bool
    ambulance_arrived: bool
    total_travel_time_sec: float
    total_waiting_time_sec: float
    complete_stops: int
    avg_junction_delay_sec: float
    avg_speed_kmh: float
    preemption_activations: int = 0
    simulated_driver_alerts: int = 0
    per_junction: List[JunctionPerfMetrics] = Field(default_factory=list)


class PairedSeedComparison(BaseModel):
    seed: int
    normal: ScenarioRunMetrics
    green_corridor: ScenarioRunMetrics
    waiting_time_saved_sec: float
    travel_time_saved_sec: float
    travel_time_reduction_pct: float
    stops_saved: int


class PerJunctionComparison(BaseModel):
    junction_id: str
    junction_name: str
    normal_avg_wait_sec: float
    green_avg_wait_sec: float
    wait_saved_sec: float
    normal_avg_stops: float
    green_avg_stops: float
    normal_avg_speed_kmh: float
    green_avg_speed_kmh: float
    preempted_runs: int


class ComparisonSummaryStats(BaseModel):
    num_seeds: int
    mean_normal_travel_time_sec: float
    std_normal_travel_time_sec: float
    mean_green_travel_time_sec: float
    std_green_travel_time_sec: float
    mean_travel_time_saved_sec: float
    std_travel_time_saved_sec: float
    mean_travel_time_reduction_pct: float
    std_travel_time_reduction_pct: float
    mean_normal_waiting_time_sec: float
    mean_green_waiting_time_sec: float
    mean_waiting_time_saved_sec: float
    std_waiting_time_saved_sec: float
    mean_normal_stops: float
    mean_green_stops: float
    mean_stops_saved: float
    mean_normal_avg_junction_delay_sec: float
    mean_green_avg_junction_delay_sec: float


class ComparisonReport(BaseModel):
    generated_at_iso: str
    disclaimer: str = (
        "Simulated Eclipse SUMO + TraCI results only — NOT measured real-world ambulance savings."
    )
    formula: str = (
        "Travel time reduction (%) = ((Normal travel time - Green corridor travel time) / Normal travel time) * 100"
    )
    parameters: ComparisonRequest
    total_vehicles_per_run: int
    replay_traffic_config: TrafficGenerationConfig
    paired_runs: List[PairedSeedComparison]
    summary: ComparisonSummaryStats
    per_junction: List[PerJunctionComparison]
