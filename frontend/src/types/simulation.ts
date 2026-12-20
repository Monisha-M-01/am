export type SimulationStatus = 'idle' | 'running' | 'paused' | 'completed' | 'error';

export type PreemptionState =
  | 'NORMAL'
  | 'PREEMPTION_REQUESTED'
  | 'YELLOW_TRANSITION'
  | 'ALL_RED_CLEARANCE'
  | 'EMERGENCY_GREEN'
  | 'AMBULANCE_CLEARED'
  | 'RESTORING_NORMAL'
  | 'NORMAL_RESTORED';

export interface PreemptionLogRecord {
  junction_id: string;
  ambulance_id: string;
  approach_direction: string;
  approach_edge: string;
  distance_at_request_m: number;
  eta_at_request_sec: number | null;
  conflicting_link_count: number;
  pedestrian_clearance_sec: number;
  pedestrian_clearance_completed: boolean;
  request_time_sec: number;
  yellow_transition_time_sec: number | null;
  all_red_clearance_time_sec: number | null;
  green_activation_time_sec: number | null;
  ambulance_crossing_time_sec: number | null;
  restoration_transition_time_sec: number | null;
  restoration_time_sec: number | null;
  current_state: PreemptionState;
  abort_reason: string | null;
}

export type CongestionLevel = 'low' | 'moderate' | 'heavy';

export type NetworkSourceType =
  | 'osm_overpass'
  | 'osm_overpass_cached'
  | 'generated_test_network';

export interface HealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  version: string;
  sumo_available: boolean;
  sumo_binary: string | null;
  sumo_home: string | null;
  traci_available: boolean;
  network_loaded: boolean;
  network_file: string;
  network_source: NetworkSourceType;
  simulation_status: SimulationStatus;
  active_scenario: string | null;
  websocket_clients: number;
  safety_mode: string;
}

export interface ScenarioInfo {
  id: string;
  name: string;
  description: string;
  config_file: string;
  default_preemption: boolean;
  duration_sec: number;
  ambulances: string[];
  demand_level: string;
}

export interface LatLon {
  lat: number;
  lon: number;
}

export interface LandmarkLocation {
  node_id: string;
  name: string;
  role: string;
  lat: number;
  lon: number;
}

export interface NetworkEdge {
  id: string;
  from_node: string;
  to_node: string;
  name?: string | null;
  road_type: string;
  length_m: number;
  speed_mps: number;
  num_lanes: number;
  is_corridor: boolean;
  geometry: LatLon[];
}

export interface HospitalInfo {
  id: string;
  name: string;
  lat: number;
  lon: number;
  emergency_tag: string | null;
  address: string | null;
  source: string;
  metadata_incomplete: boolean;
  snapped_edge_id: string | null;
  snapped_node_id: string | null;
}

export interface AmbulanceDepotInfo {
  id: string;
  name: string;
  ambulance_id: string;
  home_depot_id: string;
  availability: 'available' | 'dispatched' | 'en_route' | 'transporting' | 'returning';
  is_simulated: boolean;
  lat: number;
  lon: number;
  current_lat: number;
  current_lon: number;
  current_edge_id: string;
  snapped_edge_id: string;
  snapped_node_id: string | null;
  assigned_incident_id: string | null;
  route_edges: string[];
}

export interface DispatchCandidateETA {
  depot_id: string;
  depot_name: string;
  ambulance_id: string;
  reachable: boolean;
  distance_m: number | null;
  estimated_time_sec: number | null;
  selected: boolean;
}

export type MissionStage =
  | 'DISPATCHED'
  | 'EN_ROUTE_TO_ACCIDENT'
  | 'ARRIVED'
  | 'VICTIM_PICKUP'
  | 'EN_ROUTE_TO_HOSPITAL'
  | 'HOSPITAL_ARRIVAL'
  | 'COMPLETED';

export interface RouteSignalStop {
  id: string;
  name: string;
  order: number;
  lat: number;
  lon: number;
  distance_from_start_m: number;
  leg: 'to_emergency' | 'to_hospital';
  signal_source: 'osm_tagged' | 'simulated';
}

export interface EmergencyIncident {
  incident_id: string;
  seed: number;
  data_source: NetworkSourceType;
  dispatched_ambulance_id: string;
  dispatched_depot: AmbulanceDepotInfo;
  selection_reason: string;
  dispatch_candidates: DispatchCandidateETA[];
  emergency_edge_id: string;
  emergency_street_name: string;
  emergency_lat: number;
  emergency_lon: number;
  selected_hospital: HospitalInfo;
  leg1_edges: string[];
  leg1_geometry: LatLon[];
  leg1_distance_m: number;
  leg1_estimated_time_sec: number;
  leg2_edges: string[];
  leg2_geometry: LatLon[];
  leg2_distance_m: number;
  leg2_estimated_time_sec: number;
  return_edges: string[];
  return_distance_m: number;
  return_estimated_time_sec: number;
  route_edges: string[];
  route_junctions: string[];
  route_geometry: LatLon[];
  route_distance_m: number;
  straight_line_distance_m: number;
  estimated_time_sec: number;
  route_signals: RouteSignalStop[];
  leg1_signals: RouteSignalStop[];
  leg2_signals: RouteSignalStop[];
  distinct_streets_count: number;
  mission_stage: MissionStage;
  active_leg: 'leg1' | 'pickup' | 'leg2' | 'completed';
  pickup_duration_sec: number;
  pickup_remaining_sec: number;
  leg1_actual_time_sec: number | null;
  leg2_actual_time_sec: number | null;
  leg1_junctions_cleared: number;
  leg2_junctions_cleared: number;
}

export interface JunctionNode {
  id: string;
  name: string;
  node_type: string;
  is_signalized: boolean;
  signal_verified: boolean;
  is_on_corridor: boolean;
  lat: number;
  lon: number;
}

export interface TrafficLightNode {
  id: string;
  name: string;
  cross_street: string;
  order: number;
  lat: number;
  lon: number;
  signal_verified: boolean;
}

export interface NetworkResponse {
  corridor_id: string;
  corridor_name: string;
  city: string;
  origin_label: string;
  destination_label: string;
  city_note: string;
  network_source: NetworkSourceType;
  network_source_label: string;
  signals_verified: boolean;
  origin: LandmarkLocation | null;
  destination: LandmarkLocation | null;
  center: LatLon;
  bounds: [[number, number], [number, number]];
  edges: NetworkEdge[];
  osm_reference_edges: NetworkEdge[];
  junctions: JunctionNode[];
  traffic_lights: TrafficLightNode[];
  hospitals: HospitalInfo[];
  depots: AmbulanceDepotInfo[];
  available_routes: string[];
}

export interface OsmFetchResponse {
  ok: boolean;
  message: string;
  network_source: NetworkSourceType;
  osm_edges_loaded: number;
}

export interface EdgeCongestionTelemetry {
  edge_id: string;
  vehicle_count: number;
  halting_count: number;
  avg_speed_kmh: number;
  speed_ratio: number;
  congestion_level: CongestionLevel;
}

export interface VehicleTelemetry {
  id: string;
  vehicle_type: string;
  is_ambulance: boolean;
  lat: number;
  lon: number;
  angle_deg: number;
  speed_mps: number;
  speed_kmh: number;
  edge_id: string;
  waiting_time_sec: number;
  distance_m: number;
  route_id: string | null;
}

export interface DriverAlertRecord {
  id: string;
  sim_time_sec: number;
  ambulance_id: string;
  vehicle_id: string;
  vehicle_type: string;
  edge_id: string;
  distance_m: number;
  delivered_at_sec: number;
  channel: string;
  delivery_status: 'DELIVERED_SIMULATED';
  message: string;
}

export interface TrafficLightTelemetry {
  id: string;
  name: string;
  cross_street: string;
  order: number;
  lat: number;
  lon: number;
  signal_verified: boolean;
  mode: 'normal' | 'emergency';
  phase_index: number;
  phase_remaining_sec: number | null;
  state: string;
  display_color: 'green' | 'yellow' | 'red';
  preemption_state: PreemptionState;
  preempted_for: string | null;
  ambulance_distance_m: number | null;
  queue_vehicles: number;
  corridor_queue_vehicles: number;
  cross_queue_vehicles: number;
  avg_waiting_sec: number;
}

export interface AmbulanceTelemetry {
  id: string;
  status: 'scheduled' | 'active' | 'arrived';
  lat: number | null;
  lon: number | null;
  speed_kmh: number;
  edge_id: string | null;
  route_id: string | null;
  route_edges: string[];
  route_junctions: string[];
  junctions_remaining: number;
  origin_name: string | null;
  destination_name: string | null;
  destination_lat: number | null;
  destination_lon: number | null;
  next_signal_id: string | null;
  distance_to_next_signal_m: number | null;
  travel_time_sec: number;
  stopped_time_sec: number;
  stops_count: number;
  eta_sec: number | null;
  distance_remaining_m: number | null;
  signals_preempted: number;
}

export interface SimulationMetricsPoint {
  sim_time_sec: number;
  active_vehicles: number;
  arrived_vehicles: number;
  avg_speed_kmh: number;
  avg_waiting_sec: number;
  total_halting_vehicles: number;
  preempted_signals: number;
  ambulance_speed_kmh: number | null;
}

export interface SimulationEvent {
  sim_time_sec: number;
  level: 'info' | 'priority' | 'warning' | 'success' | 'error';
  category: string;
  message: string;
}

export interface SimulationSummary {
  total_vehicles_departed: number;
  total_vehicles_arrived: number;
  active_vehicles: number;
  avg_speed_kmh: number;
  avg_waiting_sec: number;
  total_halting_vehicles: number;
  preemption_activations: number;
  active_preemption_requests: number;
  cleared_junctions_count: number;
  nearby_alert_count: number;
  ambulance_avg_speed_kmh: number | null;
  ambulance_travel_time_sec: number | null;
  ambulance_stops: number;
}

export interface SimulationSnapshot {
  status: SimulationStatus;
  scenario_id: string | null;
  scenario_name: string | null;
  preemption_enabled: boolean;
  driver_alert_radius_m: number;
  tick_delay_sec: number;
  sim_time_sec: number;
  max_time_sec: number;
  vehicles: VehicleTelemetry[];
  traffic_lights: TrafficLightTelemetry[];
  edge_congestion: EdgeCongestionTelemetry[];
  ambulances: AmbulanceTelemetry[];
  summary: SimulationSummary;
  metrics_history: SimulationMetricsPoint[];
  events: SimulationEvent[];
  preemption_logs: PreemptionLogRecord[];
  driver_alerts: DriverAlertRecord[];
  active_emergency: EmergencyIncident | null;
  depots: AmbulanceDepotInfo[];
  error_message: string | null;
}

export interface RouteOption {
  id: string;
  label: string;
  edges: string[];
  junctions: string[];
  distance_m: number;
  estimated_time_sec: number;
  signal_count: number;
  geometry: LatLon[];
}

export interface RouteComparisonResponse {
  origin: string;
  destination: string;
  routes: RouteOption[];
}

export interface ControlResponse {
  ok: boolean;
  message: string;
  snapshot: SimulationSnapshot;
  metadata: Record<string, unknown>;
}

export interface TrafficGenerationConfig {
  density: 'low' | 'moderate' | 'heavy';
  density_multiplier: number;
  begin_time_sec: number;
  end_time_sec: number;
  speed_multiplier: number;
  passenger_share: number;
  bus_share: number;
  truck_share: number;
  random_seed: number;
  ambulance_origin: string;
  ambulance_destination: string;
  ambulance_depart_sec: number;
}

export interface ComparisonRequest {
  seeds: number[];
  density: 'low' | 'moderate' | 'heavy';
  density_multiplier: number;
  speed_multiplier: number;
  duration_sec: number;
  ambulance_origin: string;
  ambulance_destination: string;
  ambulance_depart_sec: number;
  passenger_share: number;
  bus_share: number;
  truck_share: number;
}

export interface JunctionPerfMetrics {
  junction_id: string;
  junction_name: string;
  waiting_time_sec: number;
  stops: number;
  avg_speed_kmh: number;
  preempted: boolean;
}

export interface ScenarioRunMetrics {
  scenario_label: 'NORMAL_TRAFFIC' | 'GREEN_CORRIDOR';
  seed: number;
  preemption_enabled: boolean;
  driver_alerts_enabled: boolean;
  ambulance_arrived: boolean;
  total_travel_time_sec: number;
  total_waiting_time_sec: number;
  complete_stops: number;
  avg_junction_delay_sec: number;
  avg_speed_kmh: number;
  preemption_activations: number;
  simulated_driver_alerts: number;
  per_junction: JunctionPerfMetrics[];
}

export interface PairedSeedComparison {
  seed: number;
  normal: ScenarioRunMetrics;
  green_corridor: ScenarioRunMetrics;
  waiting_time_saved_sec: number;
  travel_time_saved_sec: number;
  travel_time_reduction_pct: number;
  stops_saved: number;
}

export interface PerJunctionComparison {
  junction_id: string;
  junction_name: string;
  normal_avg_wait_sec: number;
  green_avg_wait_sec: number;
  wait_saved_sec: number;
  normal_avg_stops: number;
  green_avg_stops: number;
  normal_avg_speed_kmh: number;
  green_avg_speed_kmh: number;
  preempted_runs: number;
}

export interface ComparisonSummaryStats {
  num_seeds: number;
  mean_normal_travel_time_sec: number;
  std_normal_travel_time_sec: number;
  mean_green_travel_time_sec: number;
  std_green_travel_time_sec: number;
  mean_travel_time_saved_sec: number;
  std_travel_time_saved_sec: number;
  mean_travel_time_reduction_pct: number;
  std_travel_time_reduction_pct: number;
  mean_normal_waiting_time_sec: number;
  mean_green_waiting_time_sec: number;
  mean_waiting_time_saved_sec: number;
  std_waiting_time_saved_sec: number;
  mean_normal_stops: number;
  mean_green_stops: number;
  mean_stops_saved: number;
  mean_normal_avg_junction_delay_sec: number;
  mean_green_avg_junction_delay_sec: number;
}

export interface ComparisonReport {
  generated_at_iso: string;
  disclaimer: string;
  formula: string;
  parameters: ComparisonRequest;
  total_vehicles_per_run: number;
  replay_traffic_config: TrafficGenerationConfig;
  paired_runs: PairedSeedComparison[];
  summary: ComparisonSummaryStats;
  per_junction: PerJunctionComparison[];
}

export interface MapLayerVisibility {
  vehicles: boolean;
  signals: boolean;
  congestion: boolean;
  depots: boolean;
  routeLine: boolean;
  alertRadius: boolean;
}

export type SelectedMapFeature =
  | { kind: 'origin'; data: LandmarkLocation }
  | { kind: 'hospital'; data: LandmarkLocation }
  | { kind: 'junction'; data: JunctionNode }
  | { kind: 'signal'; data: TrafficLightTelemetry }
  | { kind: 'ambulance'; data: AmbulanceTelemetry }
  | { kind: 'vehicle'; data: VehicleTelemetry };
