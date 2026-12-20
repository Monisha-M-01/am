import type {
  ComparisonReport,
  ComparisonRequest,
  ControlResponse,
  EmergencyIncident,
  HealthResponse,
  HospitalInfo,
  NetworkResponse,
  OsmFetchResponse,
  RouteComparisonResponse,
  ScenarioInfo,
  SimulationSnapshot,
  TrafficGenerationConfig,
} from '../types/simulation';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

function buildUrl(path: string): string {
  return API_BASE ? `${API_BASE}${path}` : path;
}

export function getWebSocketUrl(): string {
  const configured = import.meta.env.VITE_WS_BASE_URL;
  if (configured) {
    return `${configured.replace(/\/$/, '')}/ws/simulation`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/simulation`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(buildUrl(path), {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err.detail) detail = err.detail;
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  getHealth: () => requestJson<HealthResponse>('/api/health'),
  getScenarios: () => requestJson<ScenarioInfo[]>('/api/scenarios'),
  getNetwork: () => requestJson<NetworkResponse>('/api/network'),
  getHospitals: () => requestJson<HospitalInfo[]>('/api/hospitals'),
  generateRandomEmergency: (seed?: number, exclude_edge_id?: string) =>
    requestJson<EmergencyIncident>('/api/emergency/random', {
      method: 'POST',
      body: JSON.stringify({ seed, exclude_edge_id }),
    }),
  fetchOsmNetwork: () =>
    requestJson<OsmFetchResponse>('/api/network/fetch-osm', { method: 'POST' }),
  getState: () => requestJson<SimulationSnapshot>('/api/simulation/state'),
  compareRoutes: (preemption: boolean, origin = 'W0', destination = 'E0') =>
    requestJson<RouteComparisonResponse>(
      `/api/routing/compare?origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}&preemption=${preemption}`
    ),
  startSimulation: (payload: {
    scenario_id: string;
    preemption_enabled: boolean;
    tick_delay_sec: number;
    random_seed?: number;
    traffic_config?: TrafficGenerationConfig;
  }) =>
    requestJson<ControlResponse>('/api/simulation/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  pauseSimulation: () =>
    requestJson<ControlResponse>('/api/simulation/pause', { method: 'POST' }),
  resumeSimulation: () =>
    requestJson<ControlResponse>('/api/simulation/resume', { method: 'POST' }),
  stopSimulation: () =>
    requestJson<ControlResponse>('/api/simulation/stop', { method: 'POST' }),
  resetSimulation: () =>
    requestJson<ControlResponse>('/api/simulation/reset', { method: 'POST' }),
  stepSimulation: () =>
    requestJson<ControlResponse>('/api/simulation/step', { method: 'POST' }),
  setPreemption: (enabled: boolean) =>
    requestJson<ControlResponse>('/api/simulation/preemption', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),
  setSpeed: (tick_delay_sec: number) =>
    requestJson<ControlResponse>('/api/simulation/speed', {
      method: 'POST',
      body: JSON.stringify({ tick_delay_sec }),
    }),
  setAlertRadius: (radius_meters: number) =>
    requestJson<ControlResponse>('/api/simulation/alert-radius', {
      method: 'POST',
      body: JSON.stringify({ radius_meters }),
    }),
  dispatchAmbulance: (route_id: string) =>
    requestJson<ControlResponse>('/api/simulation/dispatch', {
      method: 'POST',
      body: JSON.stringify({ route_id }),
    }),
  runComparison: (payload: ComparisonRequest) =>
    requestJson<ComparisonReport>('/api/comparison/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getLatestComparison: () => requestJson<ComparisonReport>('/api/comparison/latest'),
  getComparisonExportUrl: (format: 'csv' | 'json') =>
    buildUrl(`/api/comparison/export?format=${format}`),
};
