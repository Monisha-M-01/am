import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { SimulationMetricsPoint } from '../types/simulation';

interface TelemetryChartsProps {
  history: SimulationMetricsPoint[];
}

export function TelemetryCharts({ history }: TelemetryChartsProps) {
  if (history.length === 0) {
    return (
      <div className="empty-clean">
        Start a simulation to stream real Eclipse SUMO speed, queue, and delay metrics.
      </div>
    );
  }

  return (
    <div className="charts-two-col">
      <div className="chart-card">
        <h3 className="chart-card-title">Corridor &amp; Ambulance Speed (km/h)</h3>
        <div className="chart-area">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={history} margin={{ top: 6, right: 10, left: -14, bottom: 0 }}>
              <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
              <XAxis dataKey="sim_time_sec" stroke="#64748b" fontSize={11} tickFormatter={(v) => `${v}s`} />
              <YAxis stroke="#64748b" fontSize={11} />
              <Tooltip
                contentStyle={{ background: '#ffffff', border: '1px solid #cbd5e1', borderRadius: 8, fontSize: 12 }}
                labelFormatter={(v) => `t = ${v}s`}
              />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Line
                type="monotone"
                dataKey="avg_speed_kmh"
                name="Corridor Mean"
                stroke="#0f172a"
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="ambulance_speed_kmh"
                name="Ambulance"
                stroke="#dc2626"
                strokeWidth={2.5}
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="chart-card">
        <h3 className="chart-card-title">Halting Queue &amp; Average Delay</h3>
        <div className="chart-area">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={history} margin={{ top: 6, right: 10, left: -14, bottom: 0 }}>
              <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
              <XAxis dataKey="sim_time_sec" stroke="#64748b" fontSize={11} tickFormatter={(v) => `${v}s`} />
              <YAxis stroke="#64748b" fontSize={11} />
              <Tooltip
                contentStyle={{ background: '#ffffff', border: '1px solid #cbd5e1', borderRadius: 8, fontSize: 12 }}
                labelFormatter={(v) => `t = ${v}s`}
              />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area
                type="monotone"
                dataKey="total_halting_vehicles"
                name="Halting Vehicles"
                stroke="#d97706"
                fill="rgba(217, 119, 6, 0.14)"
                strokeWidth={2}
                isAnimationActive={false}
              />
              <Area
                type="monotone"
                dataKey="avg_waiting_sec"
                name="Avg Wait (s)"
                stroke="#059669"
                fill="rgba(5, 150, 105, 0.12)"
                strokeWidth={2}
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
