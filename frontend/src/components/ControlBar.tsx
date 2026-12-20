import { Pause, Play, PlusCircle, Shield, Square, StepForward } from 'lucide-react';
import { useState } from 'react';
import type { ScenarioInfo, SimulationStatus } from '../types/simulation';

interface ControlBarProps {
  scenarios: ScenarioInfo[];
  selectedScenarioId: string;
  onSelectScenario: (id: string) => void;
  availableRoutes: string[];
  status: SimulationStatus;
  preemptionEnabled: boolean;
  tickDelaySec: number;
  simTimeSec: number;
  maxTimeSec: number;
  disabled: boolean;
  onStart: () => void;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
  onStep: () => void;
  onTogglePreemption: (enabled: boolean) => void;
  onChangeSpeed: (tickDelaySec: number) => void;
  onDispatchAmbulance: (routeId: string) => void;
}

export function ControlBar({
  scenarios,
  selectedScenarioId,
  onSelectScenario,
  availableRoutes,
  status,
  preemptionEnabled,
  tickDelaySec,
  simTimeSec,
  maxTimeSec,
  disabled,
  onStart,
  onPause,
  onResume,
  onStop,
  onStep,
  onTogglePreemption,
  onChangeSpeed,
  onDispatchAmbulance,
}: ControlBarProps) {
  const [dispatchRoute, setDispatchRoute] = useState<string>('corridor_eb');
  const isRunning = status === 'running';
  const isPaused = status === 'paused';
  const isActive = isRunning || isPaused;
  const progressPct = maxTimeSec > 0 ? Math.min(100, (simTimeSec / maxTimeSec) * 100) : 0;

  return (
    <section className="control-bar" aria-label="Simulation controls">
      <div className="control-group">
        <span className="control-label">Scenario</span>
        <select
          className="select-input"
          value={selectedScenarioId}
          onChange={(e) => onSelectScenario(e.target.value)}
          disabled={disabled || scenarios.length === 0}
        >
          {scenarios.length === 0 ? (
            <option value="">No scenarios loaded</option>
          ) : (
            scenarios.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))
          )}
        </select>

        {!isActive ? (
          <button
            type="button"
            className="btn btn--primary"
            onClick={onStart}
            disabled={disabled || !selectedScenarioId}
          >
            <Play size={14} /> Start SUMO
          </button>
        ) : isRunning ? (
          <button type="button" className="btn btn--amber" onClick={onPause} disabled={disabled}>
            <Pause size={14} /> Pause
          </button>
        ) : (
          <button type="button" className="btn btn--primary" onClick={onResume} disabled={disabled}>
            <Play size={14} /> Resume
          </button>
        )}

        <button
          type="button"
          className="btn"
          onClick={onStep}
          disabled={disabled || !isPaused}
          title="Advance 1 step while paused"
        >
          <StepForward size={14} /> Step
        </button>

        <button
          type="button"
          className="btn btn--danger"
          onClick={onStop}
          disabled={disabled || !isActive}
          title="Stop SUMO subprocess and reset all telemetry"
        >
          <Square size={14} /> Reset
        </button>
      </div>

      <div className="control-group">
        <button
          type="button"
          className={`toggle-btn ${preemptionEnabled ? 'toggle-btn--active' : ''}`}
          onClick={() => onTogglePreemption(!preemptionEnabled)}
          disabled={disabled}
        >
          <Shield size={14} />
          Green Corridor: {preemptionEnabled ? 'ON' : 'OFF'}
        </button>

        <label className="speed-control" title="Delay between SUMO steps">
          <span>Tick</span>
          <input
            type="range"
            min={0.05}
            max={1.0}
            step={0.05}
            value={tickDelaySec}
            onChange={(e) => onChangeSpeed(Number(e.target.value))}
          />
          <span className="mono">{Math.round(tickDelaySec * 1000)}ms</span>
        </label>

        <select
          className="select-input select-input--compact"
          value={dispatchRoute}
          onChange={(e) => setDispatchRoute(e.target.value)}
          disabled={disabled || !isActive}
          aria-label="Ambulance dispatch route"
        >
          {(availableRoutes.length > 0 ? availableRoutes : ['corridor_eb', 'corridor_wb']).map(
            (r) => (
              <option key={r} value={r}>
                Route: {r}
              </option>
            )
          )}
        </select>

        <button
          type="button"
          className="btn"
          onClick={() => onDispatchAmbulance(dispatchRoute)}
          disabled={disabled || !isActive}
        >
          <PlusCircle size={14} /> Dispatch AMB
        </button>
      </div>

      <div className="sim-progress-track">
        <div className="sim-progress-fill" style={{ width: `${progressPct}%` }} />
      </div>
    </section>
  );
}
