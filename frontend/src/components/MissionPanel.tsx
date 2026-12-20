import {
  Pause,
  Play,
  RotateCcw,
  Shield,
  Shuffle,
  StepForward,
  X,
} from 'lucide-react';
import type {
  AmbulanceTelemetry,
  EmergencyIncident,
  LandmarkLocation,
  MissionStage,
  RouteOption,
  ScenarioInfo,
  SelectedMapFeature,
  SimulationStatus,
  TrafficLightTelemetry,
} from '../types/simulation';

interface MissionPanelProps {
  activeEmergency: EmergencyIncident | null;
  ambulances: AmbulanceTelemetry[];
  trafficLights: TrafficLightTelemetry[];
  origin: LandmarkLocation | null;
  destination: LandmarkLocation | null;
  selectedRoute: RouteOption | null;
  selectedFeature: SelectedMapFeature | null;
  onClearSelection: () => void;
  scenarios: ScenarioInfo[];
  selectedScenarioId: string;
  onSelectScenario: (id: string) => void;
  status: SimulationStatus;
  preemptionEnabled: boolean;
  tickDelaySec: number;
  simTimeSec: number;
  maxTimeSec: number;
  disabled: boolean;
  onGenerateRandomEmergency: () => void;
  onStart: () => void;
  onPause: () => void;
  onResume: () => void;
  onReset: () => void;
  onStep: () => void;
  onTogglePreemption: (enabled: boolean) => void;
  onChangeSpeed: (tickDelaySec: number) => void;
  onDispatchAmbulance: (routeId: string) => void;
}

const MISSION_STAGES: { key: MissionStage; label: string }[] = [
  { key: 'DISPATCHED', label: 'Dispatched' },
  { key: 'EN_ROUTE_TO_ACCIDENT', label: 'To Accident' },
  { key: 'ARRIVED', label: 'Arrived' },
  { key: 'VICTIM_PICKUP', label: 'Victim Pickup' },
  { key: 'EN_ROUTE_TO_HOSPITAL', label: 'To Hospital' },
  { key: 'HOSPITAL_ARRIVAL', label: 'Hospital Arrival' },
  { key: 'COMPLETED', label: 'Completed' },
];

function fmtDist(m: number | null | undefined): string {
  if (m == null) return '—';
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
}

function fmtSec(s: number | null | undefined): string {
  if (s == null) return '—';
  const total = Math.max(0, Math.round(s));
  const min = Math.floor(total / 60);
  const rem = total % 60;
  return min > 0 ? `${min}m ${rem.toString().padStart(2, '0')}s` : `${rem}s`;
}

export function MissionPanel({
  activeEmergency,
  ambulances,
  trafficLights,
  selectedFeature,
  onClearSelection,
  scenarios,
  selectedScenarioId,
  onSelectScenario,
  status,
  preemptionEnabled,
  tickDelaySec,
  simTimeSec,
  maxTimeSec,
  disabled,
  onGenerateRandomEmergency,
  onStart,
  onPause,
  onResume,
  onReset,
  onStep,
  onTogglePreemption,
  onChangeSpeed,
}: MissionPanelProps) {
  const isRunning = status === 'running';
  const isPaused = status === 'paused';
  const isActive = isRunning || isPaused;

  const activeAmb =
    (selectedFeature?.kind === 'ambulance' ? selectedFeature.data : null) ??
    ambulances.find((a) => a.status === 'active') ??
    ambulances[0] ??
    null;

  const stage: MissionStage = activeEmergency?.mission_stage ?? 'DISPATCHED';
  const stageIdx = MISSION_STAGES.findIndex((s) => s.key === stage);
  const leg = activeEmergency?.active_leg ?? 'leg1';

  const progressPct = maxTimeSec > 0 ? Math.min(100, (simTimeSec / maxTimeSec) * 100) : 0;
  const speedMultiplier = Math.round((0.25 / Math.max(tickDelaySec, 0.05)) * 10) / 10;

  const badgeText =
    stage === 'VICTIM_PICKUP'
      ? `PICKUP ${Math.ceil(activeEmergency?.pickup_remaining_sec ?? 0)}s`
      : stage.replace(/_/g, ' ');

  const badgeCls =
    stage === 'COMPLETED' || stage === 'HOSPITAL_ARRIVAL'
      ? 'status-pill status-pill--green'
      : stage === 'VICTIM_PICKUP' || stage === 'ARRIVED'
        ? 'status-pill status-pill--amber'
        : isActive
          ? 'status-pill status-pill--red'
          : 'status-pill';

  const leg1SigTotal = activeEmergency?.leg1_signals?.length ?? 0;
  const leg2SigTotal = activeEmergency?.leg2_signals?.length ?? 0;

  return (
    <aside className="mission-panel" aria-label="Ambulance Mission Panel">
      <div className="mission-header">
        <div>
          <div className="mission-kicker">
            {activeEmergency
              ? `${activeEmergency.incident_id} · Seed ${activeEmergency.seed}`
              : 'Ambulance Mission'}
          </div>
          <h2 className="mission-title">Sequential Priority Dispatch</h2>
        </div>
        <span className={badgeCls}>
          <span
            className={`dot ${isRunning ? 'dot--pulse' : ''} ${
              stage === 'COMPLETED' || stage === 'HOSPITAL_ARRIVAL'
                ? 'dot--green'
                : stage === 'VICTIM_PICKUP' || stage === 'ARRIVED'
                  ? 'dot--amber'
                  : isActive
                    ? 'dot--red'
                    : ''
            }`}
          />
          {badgeText}
        </span>
      </div>

      {/* Prominent Random Emergency Generator */}
      <button
        type="button"
        className="btn btn--navy"
        style={{ width: '100%' }}
        onClick={onGenerateRandomEmergency}
        disabled={disabled}
      >
        <Shuffle size={15} /> Generate Random Emergency
      </button>

      {/* Visible 7-Stage Mission-Progress Timeline */}
      <div className="mission-stepper" aria-label="Mission progress">
        {MISSION_STAGES.map((item, idx) => {
          const done = idx < stageIdx || stage === 'COMPLETED';
          const current = idx === stageIdx && stage !== 'COMPLETED';
          return (
            <div
              key={item.key}
              className={`mstep ${done ? 'mstep--done' : ''} ${current ? 'mstep--current' : ''}`}
            >
              <span className="mstep-dot" />
              <span className="mstep-label">{item.label}</span>
            </div>
          );
        })}
      </div>

      {/* Live Speed & Active Signals Mini-Row */}
      <div className="mission-stats-grid">
        <div className="mission-stat">
          <div className="mission-stat-label">Ambulance Speed</div>
          <div className="mission-stat-value">
            {activeAmb?.status === 'active' ? activeAmb.speed_kmh.toFixed(1) : '—'}
            <small> km/h</small>
          </div>
        </div>
        <div className="mission-stat">
          <div className="mission-stat-label">
            {stage === 'VICTIM_PICKUP' ? 'Pickup Remaining' : 'Active Leg Signals'}
          </div>
          <div className="mission-stat-value">
            {stage === 'VICTIM_PICKUP'
              ? `${Math.ceil(activeEmergency?.pickup_remaining_sec ?? 0)}s`
              : trafficLights.length}
            {stage !== 'VICTIM_PICKUP' && <small> on leg</small>}
          </div>
        </div>
      </div>

      {/* Separate LEG 1 Section: DEPOT -> ACCIDENT */}
      <div className={`leg-card ${leg === 'leg1' || leg === 'pickup' ? 'leg-card--active-blue' : ''}`}>
        <div className="leg-card-head">
          <span className="leg-tag leg-tag--blue">LEG 1 · DEPOT → ACCIDENT</span>
          <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
            {activeEmergency?.leg1_actual_time_sec != null
              ? `Actual ${activeEmergency.leg1_actual_time_sec.toFixed(0)}s`
              : `Est ${fmtSec(activeEmergency?.leg1_estimated_time_sec)}`}
          </span>
        </div>
        <div className="leg-card-main">
          {activeEmergency
            ? `${activeEmergency.dispatched_ambulance_id} · ${activeEmergency.dispatched_depot.name}`
            : 'Awaiting dispatch'}
        </div>
        <div className="leg-card-meta mono">
          <span>{fmtDist(activeEmergency?.leg1_distance_m)}</span>
          <span>
            Cleared: {activeEmergency?.leg1_junctions_cleared ?? 0} / {leg1SigTotal}
          </span>
        </div>
        {activeEmergency?.selection_reason && (
          <div className="leg-reason">{activeEmergency.selection_reason}</div>
        )}
      </div>

      {/* Separate LEG 2 Section: ACCIDENT -> HOSPITAL */}
      <div className={`leg-card ${leg === 'leg2' ? 'leg-card--active-green' : ''}`}>
        <div className="leg-card-head">
          <span className="leg-tag leg-tag--green">LEG 2 · ACCIDENT → HOSPITAL</span>
          <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
            {activeEmergency?.leg2_actual_time_sec != null
              ? `Actual ${activeEmergency.leg2_actual_time_sec.toFixed(0)}s`
              : leg === 'leg1' || leg === 'pickup'
                ? 'Starts after pickup'
                : `Est ${fmtSec(activeEmergency?.leg2_estimated_time_sec)}`}
          </span>
        </div>
        <div className="leg-card-main">
          {activeEmergency?.selected_hospital.name ?? 'Selected after pickup'}
        </div>
        <div className="leg-card-meta mono">
          <span>{fmtDist(activeEmergency?.leg2_distance_m)}</span>
          <span>
            Cleared: {activeEmergency?.leg2_junctions_cleared ?? 0} / {leg2SigTotal}
          </span>
        </div>
        {activeEmergency?.selected_hospital.metadata_incomplete && (
          <div className="leg-reason" style={{ color: '#b45309' }}>
            OSM hospital metadata incomplete (capabilities unverified)
          </div>
        )}
      </div>

      {/* Optional Marker Inspector */}
      {selectedFeature && (
        <div className="inspector-mini">
          <div className="inspector-mini-head">
            <span>Selected {selectedFeature.kind.toUpperCase()}</span>
            <button
              type="button"
              className="btn btn--sm"
              style={{ height: 22, padding: '0 6px' }}
              onClick={onClearSelection}
            >
              <X size={12} />
            </button>
          </div>
          {selectedFeature.kind === 'signal' && (
            <div className="mono">
              {selectedFeature.data.name} · {selectedFeature.data.preemption_state.replace(/_/g, ' ')}
            </div>
          )}
          {selectedFeature.kind === 'vehicle' && (
            <div className="mono">
              {selectedFeature.data.id} ({selectedFeature.data.vehicle_type}) ·{' '}
              {selectedFeature.data.speed_kmh.toFixed(1)} km/h
            </div>
          )}
          {(selectedFeature.kind === 'origin' ||
            selectedFeature.kind === 'hospital' ||
            selectedFeature.kind === 'junction') && <div>{selectedFeature.data.name}</div>}
          {selectedFeature.kind === 'ambulance' && (
            <div className="mono">
              {selectedFeature.data.id} · {selectedFeature.data.speed_kmh.toFixed(1)} km/h
            </div>
          )}
        </div>
      )}

      {/* Simulation Controls */}
      <div className="mission-controls">
        <div className="ctrl-row">
          <select
            className="field-select"
            value={selectedScenarioId}
            onChange={(e) => onSelectScenario(e.target.value)}
            disabled={disabled || scenarios.length === 0}
          >
            {scenarios.map((s) => (
              <option key={s.id} value={s.id}>
                Demand: {s.demand_level.toUpperCase()} ({s.default_preemption ? 'Priority' : 'Baseline'})
              </option>
            ))}
          </select>
        </div>

        <div className="ctrl-row">
          {!isActive ? (
            <button
              type="button"
              className="btn btn--emerald"
              style={{ flex: 1 }}
              onClick={onStart}
              disabled={disabled || !selectedScenarioId}
            >
              <Play size={14} /> Start Mission
            </button>
          ) : isRunning ? (
            <button type="button" className="btn btn--amber" style={{ flex: 1 }} onClick={onPause} disabled={disabled}>
              <Pause size={14} /> Pause
            </button>
          ) : (
            <button type="button" className="btn btn--emerald" style={{ flex: 1 }} onClick={onResume} disabled={disabled}>
              <Play size={14} /> Resume
            </button>
          )}

          <button type="button" className="btn" onClick={onStep} disabled={disabled || !isPaused}>
            <StepForward size={14} />
          </button>

          <button type="button" className="btn btn--red-outline" onClick={onReset} disabled={disabled || !isActive}>
            <RotateCcw size={14} /> Reset
          </button>
        </div>

        <div className="ctrl-meta-row">
          <button
            type="button"
            className={`preempt-toggle ${preemptionEnabled ? 'preempt-toggle--on' : ''}`}
            onClick={() => onTogglePreemption(!preemptionEnabled)}
            disabled={disabled}
          >
            <Shield size={13} />
            Pre-emption {preemptionEnabled ? 'ON' : 'OFF'}
          </button>

          <label className="speed-inline">
            <span>Speed</span>
            <input
              type="range"
              min={0.05}
              max={0.8}
              step={0.05}
              value={tickDelaySec}
              onChange={(e) => onChangeSpeed(Number(e.target.value))}
            />
            <span className="mono">{speedMultiplier.toFixed(1)}×</span>
          </label>
        </div>

        <div className="progress-track">
          <div className="progress-fill" style={{ width: `${progressPct}%` }} />
        </div>
      </div>
    </aside>
  );
}
