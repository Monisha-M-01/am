import { Siren } from 'lucide-react';
import type { AmbulanceTelemetry } from '../types/simulation';

interface AmbulancePanelProps {
  ambulances: AmbulanceTelemetry[];
}

export function AmbulancePanel({ ambulances }: AmbulancePanelProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <Siren size={15} color="#ef4444" /> Emergency Units
        </h3>
        <span className="panel-meta mono">{ambulances.length} tracked</span>
      </div>
      <div className="panel-body">
        {ambulances.length === 0 ? (
          <div className="empty-state">
            <span>No ambulances dispatched yet.</span>
            <span>Start a scenario to track real-time priority status.</span>
          </div>
        ) : (
          <div className="amb-list">
            {ambulances.map((amb) => {
              const cardClass =
                amb.status === 'active'
                  ? 'amb-card amb-card--active'
                  : amb.status === 'arrived'
                    ? 'amb-card amb-card--arrived'
                    : 'amb-card';
              const pillClass =
                amb.status === 'active'
                  ? 'pill pill--err'
                  : amb.status === 'arrived'
                    ? 'pill pill--ok'
                    : 'pill';

              return (
                <div key={amb.id} className={cardClass}>
                  <div className="amb-top">
                    <span className="amb-id">
                      <Siren size={14} color={amb.status === 'active' ? '#ef4444' : '#64748b'} />
                      {amb.id}
                    </span>
                    <span className={pillClass} style={{ padding: '2px 8px', fontSize: '0.66rem' }}>
                      {amb.status.toUpperCase()}
                    </span>
                  </div>
                  <div className="amb-grid">
                    <div>
                      <span className="amb-stat-label">Speed</span>
                      <span className="amb-stat-val">
                        {amb.status === 'active' ? `${amb.speed_kmh.toFixed(1)} km/h` : '—'}
                      </span>
                    </div>
                    <div>
                      <span className="amb-stat-label">Next Signal</span>
                      <span className="amb-stat-val">
                        {amb.next_signal_id
                          ? `${amb.next_signal_id} (${Math.round(amb.distance_to_next_signal_m ?? 0)}m)`
                          : '—'}
                      </span>
                    </div>
                    <div>
                      <span className="amb-stat-label">ETA</span>
                      <span className="amb-stat-val">
                        {amb.eta_sec != null ? `${amb.eta_sec.toFixed(1)}s` : '—'}
                      </span>
                    </div>
                    <div>
                      <span className="amb-stat-label">Travel Time</span>
                      <span className="amb-stat-val">{amb.travel_time_sec.toFixed(1)}s</span>
                    </div>
                    <div>
                      <span className="amb-stat-label">Stops / Wait</span>
                      <span className="amb-stat-val">
                        {amb.stops_count} / {amb.stopped_time_sec.toFixed(0)}s
                      </span>
                    </div>
                    <div>
                      <span className="amb-stat-label">Signals Cleared</span>
                      <span className="amb-stat-val">{amb.signals_preempted}</span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
