import { CheckCircle2, Compass, Gauge, ShieldAlert, Siren, Timer } from 'lucide-react';
import type { SimulationSnapshot } from '../types/simulation';

interface KpiStripProps {
  snapshot: SimulationSnapshot | null;
}

function formatDistance(m: number | null | undefined): string {
  if (m == null) return '—';
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
}

function formatEta(sec: number | null | undefined): string {
  if (sec == null) return '—';
  const total = Math.max(0, Math.round(sec));
  const min = Math.floor(total / 60);
  const rem = total % 60;
  return min > 0 ? `${min}m ${rem.toString().padStart(2, '0')}s` : `${rem}s`;
}

export function KpiStrip({ snapshot }: KpiStripProps) {
  const s = snapshot?.summary;
  const totalSignals = snapshot?.traffic_lights.length ?? 5;
  const primaryAmb =
    snapshot?.ambulances.find((a) => a.status === 'active') ??
    snapshot?.ambulances[0] ??
    null;

  const ambStatusLabel =
    primaryAmb?.status === 'active'
      ? 'EN ROUTE'
      : primaryAmb?.status === 'arrived'
        ? 'ARRIVED'
        : snapshot?.status === 'running'
          ? 'SCHEDULED'
          : 'STANDBY';

  const statusTone =
    primaryAmb?.status === 'active'
      ? 'kpi-card--red'
      : primaryAmb?.status === 'arrived'
        ? 'kpi-card--green'
        : '';

  const activeReqs = s?.active_preemption_requests ?? 0;
  const clearedCount = s?.cleared_junctions_count ?? 0;

  return (
    <section className="kpi-strip" aria-label="Primary ambulance corridor telemetry">
      <div className={`kpi-card ${statusTone}`}>
        <div className="kpi-header">
          <span>Ambulance Status</span>
          <Siren size={14} color={primaryAmb?.status === 'active' ? '#ef4444' : '#38bdf8'} />
        </div>
        <div className="kpi-value kpi-value--status">{ambStatusLabel}</div>
        <div className="kpi-sub mono">
          {primaryAmb ? `${primaryAmb.id} · ${primaryAmb.edge_id ?? 'Staging'}` : 'No unit active'}
        </div>
      </div>

      <div className="kpi-card">
        <div className="kpi-header">
          <span>Current Speed</span>
          <Gauge size={14} color="#38bdf8" />
        </div>
        <div className="kpi-value">
          {primaryAmb?.status === 'active' ? `${primaryAmb.speed_kmh.toFixed(1)}` : '—'}
          <span className="kpi-unit"> km/h</span>
        </div>
        <div className="kpi-sub">
          {s?.ambulance_avg_speed_kmh != null
            ? `Trip avg ${s.ambulance_avg_speed_kmh.toFixed(1)} km/h`
            : 'Corridor mean ' + (s?.avg_speed_kmh ?? 0).toFixed(1) + ' km/h'}
        </div>
      </div>

      <div className="kpi-card">
        <div className="kpi-header">
          <span>Distance to Hospital</span>
          <Compass size={14} color="#22d3ee" />
        </div>
        <div className="kpi-value">
          {primaryAmb ? formatDistance(primaryAmb.distance_remaining_m) : '—'}
        </div>
        <div className="kpi-sub">
          {primaryAmb?.destination_name ?? 'East Trauma Center Hospital'}
        </div>
      </div>

      <div className="kpi-card">
        <div className="kpi-header">
          <span>Est. Arrival Time</span>
          <Timer size={14} color="#f59e0b" />
        </div>
        <div className="kpi-value">
          {primaryAmb ? formatEta(primaryAmb.eta_sec) : '—'}
        </div>
        <div className="kpi-sub">
          {primaryAmb?.status === 'active'
            ? `${primaryAmb.stops_count} stop(s) · ${primaryAmb.stopped_time_sec.toFixed(0)}s wait`
            : 'Live TraCI projection'}
        </div>
      </div>

      <div className={`kpi-card ${activeReqs > 0 ? 'kpi-card--amber' : ''}`}>
        <div className="kpi-header">
          <span>Active Pre-emptions</span>
          <ShieldAlert size={14} color={activeReqs > 0 ? '#f59e0b' : '#64748b'} />
        </div>
        <div className="kpi-value">{activeReqs}</div>
        <div className="kpi-sub">
          {s?.preemption_activations ?? 0} total fired ·{' '}
          {snapshot?.preemption_enabled ? 'ARMED' : 'OFF'}
        </div>
      </div>

      <div className={`kpi-card ${clearedCount > 0 ? 'kpi-card--green' : ''}`}>
        <div className="kpi-header">
          <span>Cleared Junctions</span>
          <CheckCircle2 size={14} color="#10b981" />
        </div>
        <div className="kpi-value">
          {clearedCount}
          <span className="kpi-unit"> / {totalSignals}</span>
        </div>
        <div className="kpi-sub">
          {s?.nearby_alert_count ?? 0} simulated driver alert(s)
        </div>
      </div>
    </section>
  );
}
