import { useState } from 'react';
import { BarChart3, Download, PlayCircle } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';
import type { ComparisonReport, TrafficGenerationConfig } from '../types/simulation';

interface ComparisonPanelProps {
  baseTrafficConfig: TrafficGenerationConfig;
  disabled: boolean;
  onReplayGreenCorridor: (cfg: TrafficGenerationConfig) => void;
}

export function ComparisonPanel({
  baseTrafficConfig,
  disabled,
  onReplayGreenCorridor,
}: ComparisonPanelProps) {
  const [seedCount, setSeedCount] = useState<number>(3);
  const [startSeed, setStartSeed] = useState<number>(101);
  const [density, setDensity] = useState<'low' | 'moderate' | 'heavy'>('moderate');
  const [report, setReport] = useState<ComparisonReport | null>(null);
  const [running, setRunning] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const handleCompare = async () => {
    setRunning(true);
    setError(null);
    const seeds = Array.from({ length: seedCount }, (_, i) => startSeed + i * 101);
    try {
      const res = await api.runComparison({
        seeds,
        density,
        density_multiplier: baseTrafficConfig.density_multiplier,
        speed_multiplier: baseTrafficConfig.speed_multiplier,
        duration_sec: Math.max(240, baseTrafficConfig.end_time_sec),
        ambulance_origin: baseTrafficConfig.ambulance_origin,
        ambulance_destination: baseTrafficConfig.ambulance_destination,
        ambulance_depart_sec: baseTrafficConfig.ambulance_depart_sec,
        passenger_share: baseTrafficConfig.passenger_share,
        bus_share: baseTrafficConfig.bus_share,
        truck_share: baseTrafficConfig.truck_share,
      });
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Comparison run failed.');
    } finally {
      setRunning(false);
    }
  };

  const journeyData = report
    ? [
        ...report.paired_runs.map((p) => ({
          label: `Seed ${p.seed}`,
          normal: p.normal.total_travel_time_sec,
          green: p.green_corridor.total_travel_time_sec,
        })),
        {
          label: 'Mean',
          normal: report.summary.mean_normal_travel_time_sec,
          green: report.summary.mean_green_travel_time_sec,
        },
      ]
    : [];

  const junctionData = report
    ? report.per_junction.map((j) => ({
        junction: j.junction_id,
        normalWait: j.normal_avg_wait_sec,
        greenWait: j.green_avg_wait_sec,
      }))
    : [];

  const s = report?.summary;

  return (
    <section className="surface-section" aria-label="Performance Comparison">
      <div className="section-header">
        <div>
          <h2 className="section-title">Performance Comparison</h2>
          <p className="section-sub">
            Independent paired Normal Traffic vs Green Corridor SUMO runs with identical demand &amp; random seed
          </p>
        </div>

        <div className="ctrl-row">
          <select
            className="field-select"
            style={{ width: 'auto', minWidth: 120 }}
            value={density}
            onChange={(e) => setDensity(e.target.value as 'low' | 'moderate' | 'heavy')}
            disabled={running || disabled}
            aria-label="Comparison traffic density"
          >
            <option value="low">Low Demand</option>
            <option value="moderate">Moderate</option>
            <option value="heavy">Heavy</option>
          </select>

          <select
            className="field-select"
            style={{ width: 'auto', minWidth: 112 }}
            value={seedCount}
            onChange={(e) => setSeedCount(Number(e.target.value))}
            disabled={running || disabled}
            aria-label="Number of paired seeds"
          >
            <option value={1}>1 Seed</option>
            <option value={3}>3 Seeds</option>
            <option value={5}>5 Seeds</option>
          </select>

          <input
            type="number"
            className="field-input mono"
            style={{ width: 78 }}
            value={startSeed}
            min={0}
            max={999000}
            onChange={(e) => setStartSeed(Number(e.target.value) || 101)}
            disabled={running || disabled}
            aria-label="Starting random seed"
            title="Starting random seed"
          />

          <button
            type="button"
            className="btn btn--navy"
            onClick={() => void handleCompare()}
            disabled={running || disabled}
          >
            <BarChart3 size={14} />
            {running ? 'Running SUMO...' : 'Compare Both Scenarios'}
          </button>

          <button
            type="button"
            className="btn"
            onClick={() => {
              if (report) onReplayGreenCorridor(report.replay_traffic_config);
            }}
            disabled={!report || running || disabled}
          >
            <PlayCircle size={14} /> Replay Green Corridor
          </button>

          {report && (
            <>
              <a
                className="btn btn--sm"
                href={api.getComparisonExportUrl('csv')}
                download="green_corridor_comparison.csv"
              >
                <Download size={13} /> CSV
              </a>
              <a
                className="btn btn--sm"
                href={api.getComparisonExportUrl('json')}
                download="green_corridor_comparison.json"
              >
                <Download size={13} /> JSON
              </a>
            </>
          )}
        </div>
      </div>

      <div className="section-body">
        <div className="disclaimer-inline">
          Simulated Eclipse SUMO output only — not measured real-world ambulance travel-time savings.
        </div>

        {error && (
          <div className="notice-banner" style={{ marginBottom: 14 }}>
            {error}
          </div>
        )}

        {!report ? (
          <div className="empty-clean">
            {running
              ? 'Running independent headless SUMO simulations for Scenario A (Normal) and Scenario B (Green Corridor)...'
              : 'Click "Compare Both Scenarios" to run paired SUMO simulations and compute real savings.'}
          </div>
        ) : (
          <>
            <div className="cmp-params-bar mono">
              <span>
                Route: {report.parameters.ambulance_origin} → {report.parameters.ambulance_destination}
              </span>
              <span>Signalized junctions: {report.per_junction.length} (J1–J5)</span>
              <span>Vehicles/run: {report.total_vehicles_per_run}</span>
              <span>Seeds: [{report.parameters.seeds.join(', ')}]</span>
            </div>

            <div className="cmp-grid">
              <div className="cmp-box">
                <div className="cmp-box-label">Normal Traffic</div>
                <div className="cmp-metric-row">
                  <span>Travel Time</span>
                  <strong className="mono">
                    {s!.mean_normal_travel_time_sec.toFixed(1)}s ± {s!.std_normal_travel_time_sec.toFixed(1)}s
                  </strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Junction Waiting Time</span>
                  <strong className="mono">{s!.mean_normal_waiting_time_sec.toFixed(1)}s</strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Complete Stops</span>
                  <strong className="mono">{s!.mean_normal_stops.toFixed(2)}</strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Avg Junction Delay</span>
                  <strong className="mono">{s!.mean_normal_avg_junction_delay_sec.toFixed(1)}s</strong>
                </div>
              </div>

              <div className="cmp-box">
                <div className="cmp-box-label">Green Corridor</div>
                <div className="cmp-metric-row">
                  <span>Travel Time</span>
                  <strong className="mono">
                    {s!.mean_green_travel_time_sec.toFixed(1)}s ± {s!.std_green_travel_time_sec.toFixed(1)}s
                  </strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Junction Waiting Time</span>
                  <strong className="mono">{s!.mean_green_waiting_time_sec.toFixed(1)}s</strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Complete Stops</span>
                  <strong className="mono">{s!.mean_green_stops.toFixed(2)}</strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Avg Junction Delay</span>
                  <strong className="mono">{s!.mean_green_avg_junction_delay_sec.toFixed(1)}s</strong>
                </div>
              </div>

              <div className="cmp-box cmp-box--highlight">
                <div className="cmp-box-label">Simulated Improvement</div>
                <div className="cmp-hero-num">
                  {s!.mean_travel_time_reduction_pct >= 0 ? '−' : '+'}
                  {Math.abs(s!.mean_travel_time_reduction_pct).toFixed(1)}%
                </div>
                <div className="cmp-metric-row">
                  <span>Time Saved</span>
                  <strong className="mono">{s!.mean_travel_time_saved_sec.toFixed(1)}s</strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Waiting Time Saved</span>
                  <strong className="mono">{s!.mean_waiting_time_saved_sec.toFixed(1)}s</strong>
                </div>
                <div className="cmp-metric-row">
                  <span>Stops Avoided</span>
                  <strong className="mono">{s!.mean_stops_saved.toFixed(2)}</strong>
                </div>
              </div>
            </div>

            <div className="charts-two-col">
              <div className="chart-card">
                <h3 className="chart-card-title">Travel Time Comparison (seconds)</h3>
                <div className="chart-area">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={journeyData} margin={{ top: 6, right: 10, left: -12, bottom: 0 }}>
                      <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                      <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
                      <YAxis stroke="#64748b" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          background: '#ffffff',
                          border: '1px solid #cbd5e1',
                          borderRadius: 8,
                          fontSize: 12,
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="normal" name="Normal Traffic" fill="#64748b" radius={[5, 5, 0, 0]} />
                      <Bar dataKey="green" name="Green Corridor" fill="#059669" radius={[5, 5, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="chart-card">
                <h3 className="chart-card-title">Average Waiting Time by Junction (seconds)</h3>
                <div className="chart-area">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={junctionData} margin={{ top: 6, right: 10, left: -12, bottom: 0 }}>
                      <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                      <XAxis dataKey="junction" stroke="#64748b" fontSize={11} />
                      <YAxis stroke="#64748b" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          background: '#ffffff',
                          border: '1px solid #cbd5e1',
                          borderRadius: 8,
                          fontSize: 12,
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="normalWait" name="Normal Wait" fill="#d97706" radius={[5, 5, 0, 0]} />
                      <Bar dataKey="greenWait" name="Green Corridor Wait" fill="#059669" radius={[5, 5, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
