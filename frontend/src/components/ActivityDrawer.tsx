import { Activity, BellRing, Route, ShieldCheck, Sliders, Terminal, Truck } from 'lucide-react';
import { TelemetryCharts } from '../charts/TelemetryCharts';
import type {
  AmbulanceDepotInfo,
  DispatchCandidateETA,
  DriverAlertRecord,
  JunctionNode,
  PreemptionLogRecord,
  RouteOption,
  SimulationEvent,
  SimulationMetricsPoint,
  TrafficGenerationConfig,
} from '../types/simulation';

export type DrawerTab =
  | 'fleet'
  | 'telemetry'
  | 'alerts'
  | 'audit'
  | 'generator'
  | 'routes'
  | 'events';

interface ActivityDrawerProps {
  activeTab: DrawerTab;
  onSelectTab: (tab: DrawerTab) => void;
  depots: AmbulanceDepotInfo[];
  dispatchCandidates: DispatchCandidateETA[];
  selectionReason: string;
  history: SimulationMetricsPoint[];
  driverAlerts: DriverAlertRecord[];
  alertRadiusMeters: number;
  onChangeAlertRadius: (radius: number) => void;
  preemptionLogs: PreemptionLogRecord[];
  events: SimulationEvent[];
  routes: RouteOption[];
  selectedRouteId: string | null;
  onSelectRoute: (id: string) => void;
  useCustomTraffic: boolean;
  onToggleCustomTraffic: (enabled: boolean) => void;
  trafficConfig: TrafficGenerationConfig;
  onChangeTrafficConfig: (next: TrafficGenerationConfig) => void;
  junctions: JunctionNode[];
  disabled: boolean;
  isActive: boolean;
}

function fmt(val: number | null): string {
  return val == null ? '—' : `${val.toFixed(0)}s`;
}

export function ActivityDrawer({
  activeTab,
  onSelectTab,
  depots,
  dispatchCandidates,
  selectionReason,
  history,
  driverAlerts,
  alertRadiusMeters,
  onChangeAlertRadius,
  preemptionLogs,
  events,
  routes,
  selectedRouteId,
  onSelectRoute,
  useCustomTraffic,
  onToggleCustomTraffic,
  trafficConfig,
  onChangeTrafficConfig,
  junctions,
  disabled,
  isActive,
}: ActivityDrawerProps) {
  const updateCfg = <K extends keyof TrafficGenerationConfig>(
    key: K,
    val: TrafficGenerationConfig[K]
  ) => {
    onChangeTrafficConfig({ ...trafficConfig, [key]: val });
  };

  return (
    <section className="surface-section" aria-label="Simulation Details and Settings">
      <div className="tab-bar" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'fleet'}
          className={`tab-btn ${activeTab === 'fleet' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('fleet')}
        >
          <Truck size={14} /> Fleet &amp; Depots
          <span className="tab-count">{depots.length}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'telemetry'}
          className={`tab-btn ${activeTab === 'telemetry' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('telemetry')}
        >
          <Activity size={14} /> Telemetry Charts
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'alerts'}
          className={`tab-btn ${activeTab === 'alerts' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('alerts')}
        >
          <BellRing size={14} /> Driver Alerts
          <span className="tab-count">{driverAlerts.length}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'audit'}
          className={`tab-btn ${activeTab === 'audit' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('audit')}
        >
          <ShieldCheck size={14} /> Pre-emption Log
          <span className="tab-count">{preemptionLogs.length}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'routes'}
          className={`tab-btn ${activeTab === 'routes' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('routes')}
        >
          <Route size={14} /> Routes
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'generator'}
          className={`tab-btn ${activeTab === 'generator' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('generator')}
        >
          <Sliders size={14} /> Traffic Generator
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'events'}
          className={`tab-btn ${activeTab === 'events' ? 'tab-btn--active' : ''}`}
          onClick={() => onSelectTab('events')}
        >
          <Terminal size={14} /> Events
          <span className="tab-count">{events.length}</span>
        </button>
      </div>

      <div className="section-body">
        {activeTab === 'fleet' && (
          <div>
            <div className="disclaimer-inline">
              All depots below are <strong>SIMULATED staging positions</strong> snapped to real
              OpenStreetMap road edges—not actual ambulance stations. Ambulances return to their
              home depot before becoming available again.
            </div>
            {selectionReason && (
              <div style={{ fontSize: '0.82rem', fontWeight: 600, marginBottom: 12, color: 'var(--text-navy)' }}>
                Last dispatch decision: <span style={{ color: '#1d4ed8' }}>{selectionReason}</span>
              </div>
            )}
            <div style={{ overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ambulance</th>
                    <th>Home Depot</th>
                    <th>Current Location</th>
                    <th>Status</th>
                    <th>Assigned Incident</th>
                    <th>ETA to Emergency</th>
                  </tr>
                </thead>
                <tbody>
                  {depots.map((d) => {
                    const cand = dispatchCandidates.find((c) => c.depot_id === d.id);
                    const tone =
                      d.availability === 'available'
                        ? 'tag--green'
                        : d.availability === 'returning'
                          ? 'tag--slate'
                          : 'tag--amber';
                    return (
                      <tr key={d.id}>
                        <td className="mono" style={{ fontWeight: 700 }}>
                          {d.ambulance_id}
                        </td>
                        <td>
                          <div style={{ fontWeight: 600 }}>{d.id}</div>
                          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            {d.name}
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: '0.75rem' }}>
                          {d.current_lat.toFixed(5)}, {d.current_lon.toFixed(5)}
                          <div style={{ color: 'var(--text-muted)' }}>{d.current_edge_id || d.snapped_edge_id}</div>
                        </td>
                        <td>
                          <span className={`tag ${tone}`}>{d.availability.toUpperCase()}</span>
                        </td>
                        <td className="mono">{d.assigned_incident_id ?? '—'}</td>
                        <td className="mono">
                          {cand ? (
                            cand.reachable ? (
                              <span style={{ fontWeight: cand.selected ? 700 : 400, color: cand.selected ? 'var(--emerald)' : undefined }}>
                                {cand.estimated_time_sec?.toFixed(1)}s ({((cand.distance_m ?? 0) / 1000).toFixed(2)} km)
                                {cand.selected ? ' ★' : ''}
                              </span>
                            ) : (
                              'Unreachable'
                            )
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {activeTab === 'telemetry' && <TelemetryCharts history={history} />}

        {activeTab === 'alerts' && (
          <div>
            <div
              className="ctrl-meta-row"
              style={{ marginBottom: 14, justifyContent: 'space-between' }}
            >
              <div className="disclaimer-inline" style={{ marginBottom: 0 }}>
                Simulated in-app V2X proximity alerts only — no SMS, WhatsApp, or real notifications are sent.
              </div>
              <label className="speed-inline">
                <span>Alert Radius</span>
                <input
                  type="range"
                  min={50}
                  max={350}
                  step={10}
                  value={alertRadiusMeters}
                  onChange={(e) => onChangeAlertRadius(Number(e.target.value))}
                  disabled={disabled}
                />
                <strong className="mono">{Math.round(alertRadiusMeters)} m</strong>
              </label>
            </div>

            {driverAlerts.length === 0 ? (
              <div className="empty-clean">
                No simulated proximity alerts recorded yet. Vehicles within {Math.round(alertRadiusMeters)} m
                of an active ambulance will appear here.
              </div>
            ) : (
              <div style={{ maxHeight: 260, overflowY: 'auto' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Alert</th>
                      <th>Vehicle</th>
                      <th>Ambulance</th>
                      <th>Distance</th>
                      <th>Delivered</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {driverAlerts.slice(0, 60).map((a) => (
                      <tr key={a.id}>
                        <td className="mono">{a.id}</td>
                        <td>
                          <span className="mono" style={{ fontWeight: 600 }}>
                            {a.vehicle_id}
                          </span>{' '}
                          <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem' }}>
                            ({a.vehicle_type})
                          </span>
                        </td>
                        <td className="mono">{a.ambulance_id}</td>
                        <td className="mono">{a.distance_m.toFixed(1)} m</td>
                        <td className="mono">t = {a.delivered_at_sec.toFixed(0)}s</td>
                        <td>
                          <span className="tag tag--green">Delivered (Sim)</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {activeTab === 'audit' && (
          <div>
            {preemptionLogs.length === 0 ? (
              <div className="empty-clean">
                Request, yellow, all-red + pedestrian clearance, emergency green, crossing, and
                restoration timestamps appear here once the ambulance reaches J1–J5.
              </div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Junction</th>
                      <th>Approach</th>
                      <th>State</th>
                      <th>Request</th>
                      <th>Yellow / All-Red</th>
                      <th>Green On</th>
                      <th>Cleared</th>
                      <th>Restored</th>
                      <th>Ped Clear</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preemptionLogs.map((rec, idx) => (
                      <tr key={`${rec.junction_id}-${rec.request_time_sec}-${idx}`}>
                        <td className="mono" style={{ fontWeight: 700 }}>
                          {rec.junction_id}
                        </td>
                        <td>
                          {rec.approach_direction}
                          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            {Math.round(rec.distance_at_request_m)} m
                            {rec.eta_at_request_sec != null
                              ? ` · ETA ${rec.eta_at_request_sec.toFixed(1)}s`
                              : ''}
                          </div>
                        </td>
                        <td>
                          <span
                            className={`tag ${
                              rec.current_state === 'EMERGENCY_GREEN' ||
                              rec.current_state === 'NORMAL_RESTORED'
                                ? 'tag--green'
                                : rec.current_state === 'ALL_RED_CLEARANCE'
                                  ? 'tag--red'
                                  : 'tag--amber'
                            }`}
                          >
                            {rec.current_state.replace(/_/g, ' ')}
                          </span>
                        </td>
                        <td className="mono">{fmt(rec.request_time_sec)}</td>
                        <td className="mono">
                          {fmt(rec.yellow_transition_time_sec)} / {fmt(rec.all_red_clearance_time_sec)}
                        </td>
                        <td className="mono" style={{ fontWeight: 600, color: 'var(--emerald)' }}>
                          {fmt(rec.green_activation_time_sec)}
                        </td>
                        <td className="mono">{fmt(rec.ambulance_crossing_time_sec)}</td>
                        <td className="mono">{fmt(rec.restoration_time_sec)}</td>
                        <td className="mono">
                          {rec.pedestrian_clearance_completed ? 'OK' : 'Pending'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {activeTab === 'routes' && (
          <div className="route-cards-grid">
            {routes.map((route, idx) => (
              <button
                key={route.id}
                type="button"
                className={`route-choice ${selectedRouteId === route.id ? 'route-choice--active' : ''}`}
                onClick={() => onSelectRoute(route.id)}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 700 }}>
                  <span>
                    {idx === 0 ? 'Recommended · ' : ''}
                    {route.label}
                  </span>
                  <span className="mono" style={{ color: idx === 0 ? 'var(--emerald)' : 'var(--text-secondary)' }}>
                    ~{route.estimated_time_sec.toFixed(0)}s
                  </span>
                </div>
                <div
                  className="mono"
                  style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 6 }}
                >
                  {(route.distance_m / 1000).toFixed(2)} km · {route.signal_count} signalized
                  junctions · {route.edges.length} road segments
                </div>
              </button>
            ))}
          </div>
        )}

        {activeTab === 'generator' && (
          <div>
            <label
              className="map-layer-toggle"
              style={{ marginBottom: 14, fontWeight: 600 }}
            >
              <input
                type="checkbox"
                checked={useCustomTraffic}
                onChange={(e) => onToggleCustomTraffic(e.target.checked)}
                disabled={isActive}
              />
              <span>Use custom traffic generator parameters on next simulation start</span>
            </label>

            <div className="config-grid-light">
              <label className="config-label-light">
                <span>Traffic Density</span>
                <select
                  className="field-select"
                  value={trafficConfig.density}
                  onChange={(e) =>
                    updateCfg('density', e.target.value as TrafficGenerationConfig['density'])
                  }
                  disabled={isActive}
                >
                  <option value="low">Low (~14 veh/min)</option>
                  <option value="moderate">Moderate (~26 veh/min)</option>
                  <option value="heavy">Heavy (~42 veh/min)</option>
                </select>
              </label>

              <label className="config-label-light">
                <span>Random Seed</span>
                <input
                  type="number"
                  className="field-input mono"
                  value={trafficConfig.random_seed}
                  onChange={(e) => updateCfg('random_seed', Number(e.target.value) || 0)}
                  disabled={isActive}
                />
              </label>

              <label className="config-label-light">
                <span>Speed Multiplier ({trafficConfig.speed_multiplier.toFixed(2)}×)</span>
                <input
                  type="range"
                  min={0.6}
                  max={1.4}
                  step={0.05}
                  value={trafficConfig.speed_multiplier}
                  onChange={(e) => updateCfg('speed_multiplier', Number(e.target.value))}
                  disabled={isActive}
                />
              </label>

              <label className="config-label-light">
                <span>Duration (seconds)</span>
                <input
                  type="number"
                  className="field-input mono"
                  min={60}
                  max={900}
                  value={trafficConfig.end_time_sec}
                  onChange={(e) => updateCfg('end_time_sec', Number(e.target.value) || 300)}
                  disabled={isActive}
                />
              </label>

              <label className="config-label-light">
                <span>Ambulance Origin Node</span>
                <select
                  className="field-select"
                  value={trafficConfig.ambulance_origin}
                  onChange={(e) => updateCfg('ambulance_origin', e.target.value)}
                  disabled={isActive}
                >
                  {junctions.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.id} ({j.name})
                    </option>
                  ))}
                </select>
              </label>

              <label className="config-label-light">
                <span>Hospital Destination Node</span>
                <select
                  className="field-select"
                  value={trafficConfig.ambulance_destination}
                  onChange={(e) => updateCfg('ambulance_destination', e.target.value)}
                  disabled={isActive}
                >
                  {junctions.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.id} ({j.name})
                    </option>
                  ))}
                </select>
              </label>

              <label className="config-label-light">
                <span>Ambulance Depart (s)</span>
                <input
                  type="number"
                  className="field-input mono"
                  min={0}
                  max={600}
                  value={trafficConfig.ambulance_depart_sec}
                  onChange={(e) => updateCfg('ambulance_depart_sec', Number(e.target.value) || 0)}
                  disabled={isActive}
                />
              </label>

              <label className="config-label-light">
                <span>Mix: Car / Bus / Truck (%)</span>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input
                    type="number"
                    className="field-input mono"
                    style={{ width: '33%' }}
                    value={trafficConfig.passenger_share}
                    onChange={(e) => updateCfg('passenger_share', Number(e.target.value) || 0)}
                    disabled={isActive}
                  />
                  <input
                    type="number"
                    className="field-input mono"
                    style={{ width: '33%' }}
                    value={trafficConfig.bus_share}
                    onChange={(e) => updateCfg('bus_share', Number(e.target.value) || 0)}
                    disabled={isActive}
                  />
                  <input
                    type="number"
                    className="field-input mono"
                    style={{ width: '33%' }}
                    value={trafficConfig.truck_share}
                    onChange={(e) => updateCfg('truck_share', Number(e.target.value) || 0)}
                    disabled={isActive}
                  />
                </div>
              </label>
            </div>
          </div>
        )}

        {activeTab === 'events' && (
          <div>
            {events.length === 0 ? (
              <div className="empty-clean">No simulation events logged yet.</div>
            ) : (
              <div className="event-list-light">
                {events.map((ev, idx) => (
                  <div
                    key={`${ev.sim_time_sec}-${ev.category}-${idx}`}
                    className={`event-item-light event-item-light--${ev.level}`}
                  >
                    <span className="mono" style={{ color: 'var(--text-muted)' }}>
                      {ev.sim_time_sec.toFixed(0)}s
                    </span>
                    <span className="mono" style={{ fontWeight: 700, fontSize: '0.73rem' }}>
                      {ev.category}
                    </span>
                    <span>{ev.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
