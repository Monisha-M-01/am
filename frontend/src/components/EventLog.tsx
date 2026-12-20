import { Terminal } from 'lucide-react';
import type { SimulationEvent } from '../types/simulation';

interface EventLogProps {
  events: SimulationEvent[];
}

export function EventLog({ events }: EventLogProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <Terminal size={15} color="#94a3b8" /> Preemption &amp; System Event Log
        </h3>
        <span className="panel-meta mono">{events.length} events</span>
      </div>
      <div className="panel-body">
        {events.length === 0 ? (
          <div className="empty-state">
            <span>Event log is empty.</span>
            <span>TraCI signal transitions and dispatches appear here live.</span>
          </div>
        ) : (
          <div className="event-log">
            {events.map((ev, idx) => (
              <div key={`${ev.sim_time_sec}-${ev.category}-${idx}`} className={`event-row event-row--${ev.level}`}>
                <span className="event-time">{ev.sim_time_sec.toFixed(0)}s</span>
                <span className="event-cat">{ev.category}</span>
                <span className="event-msg">{ev.message}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
