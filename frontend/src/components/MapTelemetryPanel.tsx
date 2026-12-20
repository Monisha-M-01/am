import {
  Building2,
  Compass,
  Gauge,
  MapPin,
  Navigation,
  Timer,
  TrafficCone,
  X,
} from 'lucide-react';
import type {
  AmbulanceTelemetry,
  LandmarkLocation,
  RouteOption,
  SelectedMapFeature,
} from '../types/simulation';

interface MapTelemetryPanelProps {
  ambulances: AmbulanceTelemetry[];
  origin: LandmarkLocation | null;
  destination: LandmarkLocation | null;
  selectedRoute: RouteOption | null;
  selectedFeature: SelectedMapFeature | null;
  onClearSelection: () => void;
}

function formatDistance(meters: number | null | undefined): string {
  if (meters == null) return '—';
  if (meters >= 1000) return `${(meters / 1000).toFixed(2)} km`;
  return `${Math.round(meters)} m`;
}

function formatEta(sec: number | null | undefined): string {
  if (sec == null) return '—';
  const total = Math.max(0, Math.round(sec));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return m > 0 ? `${m}m ${s.toString().padStart(2, '0')}s` : `${s}s`;
}

export function MapTelemetryPanel({
  ambulances,
  origin,
  destination,
  selectedRoute,
  selectedFeature,
  onClearSelection,
}: MapTelemetryPanelProps) {
  const activeAmb =
    (selectedFeature?.kind === 'ambulance' ? selectedFeature.data : null) ??
    ambulances.find((a) => a.status === 'active') ??
    ambulances[0] ??
    null;

  const locLabel =
    activeAmb?.status === 'active'
      ? `${activeAmb.edge_id ?? 'In corridor'} (${activeAmb.lat?.toFixed(5) ?? '—'}, ${activeAmb.lon?.toFixed(5) ?? '—'})`
      : activeAmb?.status === 'arrived'
        ? `Arrived at ${activeAmb.destination_name ?? destination?.name ?? 'Hospital'}`
        : origin
          ? `Staged: ${origin.name}`
          : 'Awaiting dispatch';

  const destLabel =
    activeAmb?.destination_name ?? destination?.name ?? 'East Trauma Center Hospital';

  const destCoords =
    activeAmb?.destination_lat != null && activeAmb?.destination_lon != null
      ? `${activeAmb.destination_lat.toFixed(5)}, ${activeAmb.destination_lon.toFixed(5)}`
      : destination
        ? `${destination.lat.toFixed(5)}, ${destination.lon.toFixed(5)}`
        : '—';

  const remainingDist =
    activeAmb?.status === 'active' || activeAmb?.status === 'arrived'
      ? activeAmb.distance_remaining_m
      : selectedRoute?.distance_m ?? null;

  const etaSec =
    activeAmb?.status === 'active' || activeAmb?.status === 'arrived'
      ? activeAmb.eta_sec
      : selectedRoute?.estimated_time_sec ?? null;

  const junctionsRemaining =
    activeAmb?.status === 'active'
      ? activeAmb.junctions_remaining
      : activeAmb?.status === 'arrived'
        ? 0
        : selectedRoute
          ? Math.max(0, selectedRoute.junctions.length - 1)
          : null;

  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <Navigation size={15} color="#22d3ee" /> Live Route Telemetry
        </h3>
        <span className="pill pill--cyan" style={{ padding: '2px 8px', fontSize: '0.66rem' }}>
          {activeAmb ? `${activeAmb.id} · ${activeAmb.status.toUpperCase()}` : 'STANDBY'}
        </span>
      </div>

      <div className="panel-body">
        <div className="telemetry-list">
          <div className="telemetry-row">
            <span className="telemetry-label">
              <MapPin size={13} color="#ef4444" /> Ambulance Location
            </span>
            <span className="telemetry-val mono">{locLabel}</span>
          </div>

          <div className="telemetry-row">
            <span className="telemetry-label">
              <Building2 size={13} color="#10b981" /> Destination
            </span>
            <span className="telemetry-val">
              {destLabel}
              <span className="telemetry-sub mono">{destCoords}</span>
            </span>
          </div>

          <div className="telemetry-kpis">
            <div className="telemetry-kpi">
              <span className="telemetry-label">
                <Gauge size={12} color="#38bdf8" /> Speed
              </span>
              <span className="telemetry-kpi-val mono">
                {activeAmb?.status === 'active' ? `${activeAmb.speed_kmh.toFixed(1)}` : '—'}
                <small> km/h</small>
              </span>
            </div>

            <div className="telemetry-kpi">
              <span className="telemetry-label">
                <Compass size={12} color="#22d3ee" /> Remaining
              </span>
              <span className="telemetry-kpi-val mono">{formatDistance(remainingDist)}</span>
            </div>

            <div className="telemetry-kpi">
              <span className="telemetry-label">
                <Timer size={12} color="#f59e0b" /> ETA
              </span>
              <span className="telemetry-kpi-val mono">{formatEta(etaSec)}</span>
            </div>

            <div className="telemetry-kpi">
              <span className="telemetry-label">
                <TrafficCone size={12} color="#10b981" /> Junctions Left
              </span>
              <span className="telemetry-kpi-val mono">
                {junctionsRemaining != null ? junctionsRemaining : '—'}
              </span>
            </div>
          </div>
        </div>

        {/* Selected Map Marker Inspector */}
        {selectedFeature && (
          <div className="inspector-card">
            <div className="inspector-head">
              <strong>Selected: {selectedFeature.kind.toUpperCase()}</strong>
              <button
                type="button"
                className="btn"
                style={{ padding: '2px 6px', fontSize: '0.68rem' }}
                onClick={onClearSelection}
              >
                <X size={12} /> Clear
              </button>
            </div>
            {selectedFeature.kind === 'origin' && (
              <div className="inspector-body">
                <div>{selectedFeature.data.name}</div>
                <div className="telemetry-sub">{selectedFeature.data.role}</div>
                <div className="telemetry-sub mono">
                  {selectedFeature.data.lat.toFixed(5)}, {selectedFeature.data.lon.toFixed(5)}
                </div>
              </div>
            )}
            {selectedFeature.kind === 'hospital' && (
              <div className="inspector-body">
                <div>{selectedFeature.data.name}</div>
                <div className="telemetry-sub">{selectedFeature.data.role}</div>
                <div className="telemetry-sub mono">
                  {selectedFeature.data.lat.toFixed(5)}, {selectedFeature.data.lon.toFixed(5)}
                </div>
              </div>
            )}
            {selectedFeature.kind === 'junction' && (
              <div className="inspector-body">
                <div>
                  <span className="mono">{selectedFeature.data.id}</span> — {selectedFeature.data.name}
                </div>
                <div className="telemetry-sub">
                  Type: {selectedFeature.data.is_signalized ? 'Signalized' : 'Unsignalized'} (
                  {selectedFeature.data.signal_verified ? 'OSM verified' : 'Simulated test node'})
                </div>
                <div className="telemetry-sub mono">
                  {selectedFeature.data.lat.toFixed(5)}, {selectedFeature.data.lon.toFixed(5)}
                </div>
              </div>
            )}
            {selectedFeature.kind === 'signal' && (
              <div className="inspector-body">
                <div>
                  <span className="mono">{selectedFeature.data.id}</span> — {selectedFeature.data.name}
                </div>
                <div className="telemetry-sub">
                  {selectedFeature.data.signal_verified
                    ? 'OSM-tagged traffic signal'
                    : 'Simulated intersection (not verified real-world signal)'}
                </div>
                <div className="telemetry-sub mono">
                  Phase {selectedFeature.data.phase_index}: {selectedFeature.data.state} · Queue{' '}
                  {selectedFeature.data.queue_vehicles}
                </div>
              </div>
            )}
            {selectedFeature.kind === 'vehicle' && (
              <div className="inspector-body">
                <div className="mono">
                  {selectedFeature.data.id} ({selectedFeature.data.vehicle_type})
                </div>
                <div className="telemetry-sub mono">
                  Edge {selectedFeature.data.edge_id} · {selectedFeature.data.speed_kmh.toFixed(1)}{' '}
                  km/h · Wait {selectedFeature.data.waiting_time_sec.toFixed(1)}s
                </div>
              </div>
            )}
            {selectedFeature.kind === 'ambulance' && (
              <div className="inspector-body">
                <div className="mono">
                  {selectedFeature.data.id} · {selectedFeature.data.status.toUpperCase()}
                </div>
                <div className="telemetry-sub mono">
                  Route: {selectedFeature.data.route_junctions.join(' → ') || '—'}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
