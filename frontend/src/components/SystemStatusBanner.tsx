import { AlertTriangle, X } from 'lucide-react';
import type { HealthResponse } from '../types/simulation';

interface SystemStatusBannerProps {
  backendReachable: boolean;
  health: HealthResponse | null;
  actionError: string | null;
  onDismissError: () => void;
}

export function SystemStatusBanner({
  backendReachable,
  health,
  actionError,
  onDismissError,
}: SystemStatusBannerProps) {
  if (!backendReachable) {
    return (
      <div className="notice-banner" role="alert">
        <span className="notice-banner-text">
          <AlertTriangle size={16} />
          <span>
            <strong>Backend offline.</strong> Launch the FastAPI server with{' '}
            <code className="mono">start_backend.bat</code> on <code className="mono">127.0.0.1:8000</code>.
            No placeholder simulation data is displayed.
          </span>
        </span>
      </div>
    );
  }

  if (health && (!health.sumo_available || !health.traci_available)) {
    return (
      <div className="notice-banner notice-banner--amber" role="status">
        <span className="notice-banner-text">
          <AlertTriangle size={16} />
          <span>
            <strong>SUMO setup required:</strong> Eclipse SUMO or TraCI is unavailable. Set{' '}
            <code className="mono">SUMO_HOME</code> in <code className="mono">.env</code> and restart the backend.
          </span>
        </span>
      </div>
    );
  }

  if (actionError) {
    return (
      <div className="notice-banner" role="alert">
        <span className="notice-banner-text">
          <AlertTriangle size={16} />
          <span>{actionError}</span>
        </span>
        <button type="button" className="btn btn--sm" onClick={onDismissError}>
          <X size={13} /> Dismiss
        </button>
      </div>
    );
  }

  return null;
}
