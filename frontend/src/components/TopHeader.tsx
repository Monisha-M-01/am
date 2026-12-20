import { Ambulance, Settings } from 'lucide-react';
import type { WsConnectionState } from '../hooks/useSimulationStream';
import type { HealthResponse, SimulationStatus } from '../types/simulation';

interface TopHeaderProps {
  health: HealthResponse | null;
  wsState: WsConnectionState;
  simStatus: SimulationStatus;
  simTimeSec: number;
  maxTimeSec: number;
  onOpenSettings: () => void;
}

export function TopHeader({
  health,
  wsState,
  simStatus,
  simTimeSec,
  maxTimeSec,
  onOpenSettings,
}: TopHeaderProps) {
  const sumoReady = Boolean(health?.sumo_available && health?.traci_available);
  const wsDot =
    wsState === 'connected' ? 'dot dot--green dot--pulse' : wsState === 'connecting' ? 'dot dot--amber' : 'dot dot--red';
  const sumoDot = sumoReady ? 'dot dot--green' : health ? 'dot dot--amber' : 'dot dot--red';

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <div className="brand-mark" aria-hidden="true">
          <Ambulance size={20} />
        </div>
        <div>
          <h1 className="brand-name">
            GreenCorridor
            <span className="mode-chip">SIMULATION ONLY</span>
          </h1>
          <p className="brand-sub">Emergency Vehicle Priority · Eclipse SUMO &amp; TraCI</p>
        </div>
      </div>

      <div className="topbar-right">
        <div className="status-indicators">
          <span className="status-item" title="Eclipse SUMO + TraCI backend engine status">
            <span className={sumoDot} />
            SUMO {sumoReady ? 'Ready' : health ? 'Degraded' : 'Offline'}
          </span>
          <span className="status-item" title="Live WebSocket telemetry connection">
            <span className={wsDot} />
            {wsState === 'connected' ? 'Live Sync' : wsState === 'connecting' ? 'Connecting' : 'Disconnected'}
          </span>
          <span className="status-item">
            <span
              className={`dot ${simStatus === 'running' ? 'dot--green dot--pulse' : simStatus === 'paused' ? 'dot--amber' : ''}`}
            />
            {simStatus.charAt(0).toUpperCase() + simStatus.slice(1)}
          </span>
        </div>

        <span className="clock-pill mono" aria-label="Simulation clock">
          {simTimeSec.toFixed(0)}s / {maxTimeSec.toFixed(0)}s
        </span>

        <button
          type="button"
          className="icon-btn"
          onClick={onOpenSettings}
          title="Open traffic generator settings"
        >
          <Settings size={15} />
          <span>Settings</span>
        </button>
      </div>
    </header>
  );
}
