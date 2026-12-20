import type {
  EmergencyIncident,
  PreemptionLogRecord,
  PreemptionState,
  TrafficLightTelemetry,
} from '../types/simulation';

interface SignalTimelineProps {
  activeEmergency: EmergencyIncident | null;
  signals: TrafficLightTelemetry[];
  preemptionLogs: PreemptionLogRecord[];
}

type StageLabel = 'NORMAL' | 'REQUESTED' | 'CLEARANCE' | 'EMERGENCY GREEN' | 'RESTORED';

function mapToStage(
  state: PreemptionState,
  wasCleared: boolean
): { label: StageLabel; tone: 'neutral' | 'amber' | 'green' | 'blue' } {
  switch (state) {
    case 'PREEMPTION_REQUESTED':
      return { label: 'REQUESTED', tone: 'amber' };
    case 'YELLOW_TRANSITION':
    case 'ALL_RED_CLEARANCE':
    case 'RESTORING_NORMAL':
      return { label: 'CLEARANCE', tone: 'amber' };
    case 'EMERGENCY_GREEN':
    case 'AMBULANCE_CLEARED':
      return { label: 'EMERGENCY GREEN', tone: 'green' };
    case 'NORMAL_RESTORED':
      return { label: 'RESTORED', tone: 'blue' };
    default:
      return wasCleared
        ? { label: 'RESTORED', tone: 'blue' }
        : { label: 'NORMAL', tone: 'neutral' };
  }
}

export function SignalTimeline({
  activeEmergency,
  signals,
  preemptionLogs,
}: SignalTimelineProps) {
  const clearedIds = new Set(
    preemptionLogs
      .filter((r) => r.ambulance_crossing_time_sec != null)
      .map((r) => r.junction_id)
  );

  return (
    <section className="surface-section" aria-label="Dynamic Signal Control Timeline">
      <div className="section-header">
        <div>
          <h2 className="section-title">Dynamic Signal Control Timeline</h2>
          <p className="section-sub">
            {signals.length} signal(s) on{' '}
            {activeEmergency?.active_leg === 'leg2' || activeEmergency?.active_leg === 'completed'
              ? 'Leg 2 (Accident → Hospital)'
              : 'Leg 1 (Depot → Accident)'}
            {activeEmergency ? ` · ${activeEmergency.incident_id}` : ''}
          </p>
        </div>
        <span className="status-item mono" style={{ fontSize: '0.76rem' }}>
          {clearedIds.size} / {signals.length} cleared
        </span>
      </div>

      <div className="section-body">
        {signals.length === 0 ? (
          <div className="empty-clean">
            No signalized junctions detected along the selected route.
          </div>
        ) : (
          <div className="timeline-scroll">
            <div className="timeline-endpoint timeline-endpoint--start">
              <div className="timeline-endpoint-code">!</div>
              <div className="timeline-endpoint-lbl">Emergency</div>
            </div>

            {signals.map((tl, idx) => {
              const { label, tone } = mapToStage(tl.preemption_state, clearedIds.has(tl.id));
              const dotColor =
                tl.display_color === 'green'
                  ? '#059669'
                  : tl.display_color === 'yellow'
                    ? '#d97706'
                    : '#dc2626';
              const cardCls =
                tone === 'green'
                  ? 'timeline-node--active-green'
                  : tone === 'amber'
                    ? 'timeline-node--active-amber'
                    : tone === 'blue'
                      ? 'timeline-node--restored'
                      : '';
              const badgeCls =
                tone === 'green'
                  ? 'timeline-stage-label--green'
                  : tone === 'amber'
                    ? 'timeline-stage-label--amber'
                    : tone === 'blue'
                      ? 'timeline-stage-label--blue'
                      : '';
              const remMax = tl.mode === 'emergency' ? 45 : 42;
              const pct =
                tl.phase_remaining_sec != null
                  ? Math.min(100, Math.max(4, (tl.phase_remaining_sec / remMax) * 100))
                  : 0;

              return (
                <div
                  key={tl.id}
                  className={`timeline-node timeline-node--dyn ${cardCls}`}
                  title={`${tl.name} (${tl.id}) — ${tl.signal_verified ? 'OSM signal (simulated phase)' : 'Simulated signal'}`}
                >
                  <div className="timeline-node-head">
                    <span className="timeline-node-id">S{idx + 1}</span>
                    <span className="timeline-signal-dot" style={{ background: dotColor }} />
                  </div>
                  <div className="timeline-node-name">{tl.name}</div>
                  <span className={`timeline-stage-label ${badgeCls}`}>{label}</span>
                  <div className="timeline-node-meta mono">
                    <span>
                      {tl.ambulance_distance_m != null
                        ? `${Math.round(tl.ambulance_distance_m)}m`
                        : '—'}
                    </span>
                    <span>
                      {tl.phase_remaining_sec != null
                        ? `${tl.phase_remaining_sec.toFixed(0)}s left`
                        : '—'}
                    </span>
                  </div>
                  <div className="timeline-bar">
                    <div
                      className="timeline-bar-fill"
                      style={{ width: `${pct}%`, background: dotColor }}
                    />
                  </div>
                </div>
              );
            })}

            <div className="timeline-endpoint timeline-endpoint--hospital">
              <div className="timeline-endpoint-code" style={{ color: '#059669' }}>
                H
              </div>
              <div className="timeline-endpoint-lbl">Hospital</div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
