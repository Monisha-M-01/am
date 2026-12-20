import { BellRing, X } from 'lucide-react';
import type { DriverAlertRecord } from '../types/simulation';

interface DriverAlertToastProps {
  alert: DriverAlertRecord | null;
  onDismiss: () => void;
}

export function DriverAlertToast({ alert, onDismiss }: DriverAlertToastProps) {
  if (!alert) return null;

  return (
    <div className="toast-light" role="status" aria-live="polite">
      <div className="toast-icon">
        <BellRing size={16} />
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="toast-title">
          Alert · {alert.vehicle_id} ({alert.distance_m.toFixed(0)} m)
        </div>
        <div className="toast-msg">{alert.message}</div>
        <div className="toast-meta mono">
          t={alert.delivered_at_sec.toFixed(0)}s · Simulated V2X (No SMS/WhatsApp)
        </div>
      </div>
      <button
        type="button"
        className="btn btn--sm"
        style={{ height: 24, padding: '0 6px', border: 'none' }}
        onClick={onDismiss}
        aria-label="Dismiss notification"
      >
        <X size={14} />
      </button>
    </div>
  );
}
