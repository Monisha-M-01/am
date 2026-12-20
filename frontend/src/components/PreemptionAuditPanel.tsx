import { ShieldCheck } from 'lucide-react';
import type { PreemptionLogRecord } from '../types/simulation';

interface PreemptionAuditPanelProps {
  logs: PreemptionLogRecord[];
}

function fmt(val: number | null): string {
  return val == null ? '—' : `${val.toFixed(0)}s`;
}

export function PreemptionAuditPanel({ logs }: PreemptionAuditPanelProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <ShieldCheck size={15} color="#10b981" /> Safety Pre-emption Audit Log (SUMO TraCI Only)
        </h3>
        <span className="panel-meta mono">{logs.length} cycles recorded</span>
      </div>
      <div className="panel-body" style={{ padding: 0, overflowX: 'auto' }}>
        {logs.length === 0 ? (
          <div className="empty-state">
            <span>No pre-emption cycles recorded yet.</span>
            <span>
              Request, yellow, all-red + pedestrian clearance, green, crossing, and restoration
              timestamps appear here for J1–J5.
            </span>
          </div>
        ) : (
          <table className="signal-table">
            <thead>
              <tr>
                <th>Junction</th>
                <th>Unit / Approach</th>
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
              {logs.map((rec, idx) => (
                <tr key={`${rec.junction_id}-${rec.ambulance_id}-${rec.request_time_sec}-${idx}`}>
                  <td className="mono" style={{ fontWeight: 700 }}>
                    {rec.junction_id}
                  </td>
                  <td>
                    <div className="mono" style={{ fontWeight: 600 }}>
                      {rec.ambulance_id}
                    </div>
                    <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                      {rec.approach_direction} · {Math.round(rec.distance_at_request_m)}m
                      {rec.eta_at_request_sec != null ? ` (ETA ${rec.eta_at_request_sec.toFixed(1)}s)` : ''}
                    </div>
                  </td>
                  <td>
                    <span className={`signal-badge signal-badge--${rec.current_state}`}>
                      {rec.current_state.replace(/_/g, ' ')}
                    </span>
                    {rec.abort_reason && (
                      <div style={{ fontSize: '0.65rem', color: '#fbbf24', marginTop: 2 }}>
                        {rec.abort_reason}
                      </div>
                    )}
                  </td>
                  <td className="mono">{fmt(rec.request_time_sec)}</td>
                  <td className="mono">
                    {fmt(rec.yellow_transition_time_sec)} / {fmt(rec.all_red_clearance_time_sec)}
                  </td>
                  <td className="mono" style={{ color: '#34d399' }}>
                    {fmt(rec.green_activation_time_sec)}
                  </td>
                  <td className="mono">{fmt(rec.ambulance_crossing_time_sec)}</td>
                  <td className="mono">{fmt(rec.restoration_time_sec)}</td>
                  <td className="mono">
                    {rec.pedestrian_clearance_completed ? (
                      <span style={{ color: '#34d399' }}>OK ({rec.pedestrian_clearance_sec}s)</span>
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>Pending</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
