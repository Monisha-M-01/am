import { TrafficCone } from 'lucide-react';
import type { TrafficLightTelemetry } from '../types/simulation';

interface SignalMatrixProps {
  signals: TrafficLightTelemetry[];
}

export function SignalMatrix({ signals }: SignalMatrixProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <TrafficCone size={15} color="#10b981" /> Junction Signal Control Panel
        </h3>
        <span className="panel-meta mono">{signals.length} junctions live</span>
      </div>
      <div className="panel-body">
        {signals.length === 0 ? (
          <div className="empty-state">No signalized intersections loaded.</div>
        ) : (
          <div className="junction-card-grid">
            {signals.map((tl) => {
              const isEmergency = tl.mode === 'emergency';
              const isGreenWave =
                tl.preemption_state === 'EMERGENCY_GREEN' ||
                tl.preemption_state === 'AMBULANCE_CLEARED';
              const isAwaiting =
                tl.preemption_state === 'PREEMPTION_REQUESTED' ||
                tl.preemption_state === 'YELLOW_TRANSITION' ||
                tl.preemption_state === 'ALL_RED_CLEARANCE' ||
                tl.preemption_state === 'RESTORING_NORMAL';

              const cardTone = isGreenWave
                ? 'junc-card--green'
                : isAwaiting
                  ? 'junc-card--amber'
                  : '';

              const remMax = isEmergency ? 45 : 42;
              const remPct =
                tl.phase_remaining_sec != null
                  ? Math.min(100, Math.max(4, (tl.phase_remaining_sec / remMax) * 100))
                  : 0;

              return (
                <article key={tl.id} className={`junc-card ${cardTone}`}>
                  <div className="junc-card-top">
                    <div className="junc-title-group">
                      <span className="junc-id mono">{tl.id}</span>
                      <div>
                        <div className="junc-name">{tl.name}</div>
                        <div className="junc-cross">{tl.cross_street}</div>
                      </div>
                    </div>
                    <span
                      className={`pill ${isEmergency ? 'pill--err' : 'pill--cyan'}`}
                      style={{ padding: '2px 7px', fontSize: '0.62rem' }}
                    >
                      {tl.mode.toUpperCase()}
                    </span>
                  </div>

                  <div className="junc-mid">
                    <div className="junc-lamps" aria-label={`Signal phase ${tl.display_color}`}>
                      <span
                        className={`sig-lamp ${tl.display_color === 'red' ? 'sig-lamp--red-on' : ''}`}
                      />
                      <span
                        className={`sig-lamp ${tl.display_color === 'yellow' ? 'sig-lamp--yellow-on' : ''}`}
                      />
                      <span
                        className={`sig-lamp ${tl.display_color === 'green' ? 'sig-lamp--green-on' : ''}`}
                      />
                    </div>

                    <div className="junc-metrics">
                      <div>
                        <span className="amb-stat-label">Phase</span>
                        <span className="amb-stat-val">
                          P{tl.phase_index} ({tl.display_color.toUpperCase()})
                        </span>
                      </div>
                      <div>
                        <span className="amb-stat-label">AMB Dist</span>
                        <span className="amb-stat-val">
                          {tl.ambulance_distance_m != null
                            ? `${Math.round(tl.ambulance_distance_m)}m`
                            : '—'}
                        </span>
                      </div>
                      <div>
                        <span className="amb-stat-label">Phase Left</span>
                        <span className="amb-stat-val">
                          {tl.phase_remaining_sec != null
                            ? `${tl.phase_remaining_sec.toFixed(0)}s`
                            : '—'}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="junc-progress">
                    <div
                      className={`junc-progress-fill junc-progress-fill--${tl.display_color}`}
                      style={{ width: `${remPct}%` }}
                    />
                  </div>

                  <div className="junc-footer">
                    <span className={`signal-badge signal-badge--${tl.preemption_state}`}>
                      {tl.preemption_state.replace(/_/g, ' ')}
                    </span>
                    <span className="mono junc-q">
                      Q: {tl.queue_vehicles} ({tl.corridor_queue_vehicles}C/{tl.cross_queue_vehicles}X)
                    </span>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
