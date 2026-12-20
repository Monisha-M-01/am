import { BellRing, ShieldCheck } from 'lucide-react';
import type { DriverAlertRecord } from '../types/simulation';

interface DriverAlertsPanelProps {
  alerts: DriverAlertRecord[];
  alertRadiusMeters: number;
  onChangeRadius: (radiusMeters: number) => void;
  disabled: boolean;
}

export function DriverAlertsPanel({
  alerts,
  alertRadiusMeters,
  onChangeRadius,
  disabled,
}: DriverAlertsPanelProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <BellRing size={15} color="#f59e0b" /> Nearby Driver Alert History
          <span className="pill pill--warn" style={{ padding: '2px 7px', fontSize: '0.62rem' }}>
            <ShieldCheck size={11} /> SIMULATED ONLY
          </span>
        </h3>
        <div className="control-group">
          <label className="speed-control" title="Simulated V2X proximity alert radius">
            <span>Radius</span>
            <input
              type="range"
              min={50}
              max={350}
              step={10}
              value={alertRadiusMeters}
              onChange={(e) => onChangeRadius(Number(e.target.value))}
              disabled={disabled}
            />
            <span className="mono">{Math.round(alertRadiusMeters)}m</span>
          </label>
          <span className="panel-meta mono">{alerts.length} alerts</span>
        </div>
      </div>

      <div className="panel-body" style={{ padding: 0 }}>
        <div className="sim-alert-disclaimer">
          In-app simulated V2X proximity alerts only — no SMS, WhatsApp, or real driver
          notifications are ever sent.
        </div>

        {alerts.length === 0 ? (
          <div className="empty-state">
            <span>No proximity alerts generated yet.</span>
            <span>
              Simulated vehicles entering within {Math.round(alertRadiusMeters)}m of an active
              ambulance will appear here.
            </span>
          </div>
        ) : (
          <div style={{ maxHeight: 240, overflowY: 'auto' }}>
            <table className="signal-table">
              <thead>
                <tr>
                  <th>Alert ID</th>
                  <th>Vehicle</th>
                  <th>Ambulance</th>
                  <th>Distance</th>
                  <th>Delivered</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {alerts.slice(0, 60).map((a) => (
                  <tr key={a.id}>
                    <td className="mono" style={{ color: 'var(--text-secondary)' }}>
                      {a.id}
                    </td>
                    <td>
                      <span className="mono" style={{ fontWeight: 600 }}>
                        {a.vehicle_id}
                      </span>{' '}
                      <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                        ({a.vehicle_type})
                      </span>
                    </td>
                    <td className="mono" style={{ color: '#f87171', fontWeight: 600 }}>
                      {a.ambulance_id}
                    </td>
                    <td className="mono">{a.distance_m.toFixed(1)} m</td>
                    <td className="mono">t = {a.delivered_at_sec.toFixed(0)}s</td>
                    <td>
                      <span className="signal-badge signal-badge--EMERGENCY_GREEN">
                        DELIVERED (SIM)
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
