import { ChevronDown, ChevronUp, Sliders } from 'lucide-react';
import { useState } from 'react';
import type { JunctionNode, TrafficGenerationConfig } from '../types/simulation';

interface TrafficConfigPanelProps {
  enabled: boolean;
  onToggleEnabled: (enabled: boolean) => void;
  config: TrafficGenerationConfig;
  onChange: (next: TrafficGenerationConfig) => void;
  junctions: JunctionNode[];
  disabled: boolean;
}

export function TrafficConfigPanel({
  enabled,
  onToggleEnabled,
  config,
  onChange,
  junctions,
  disabled,
}: TrafficConfigPanelProps) {
  const [open, setOpen] = useState(false);

  const update = <K extends keyof TrafficGenerationConfig>(
    key: K,
    val: TrafficGenerationConfig[K]
  ) => {
    onChange({ ...config, [key]: val });
  };

  const nodeOptions = junctions.length > 0 ? junctions : [];

  return (
    <section className="panel" aria-label="SUMO traffic generation configuration">
      <div
        className="panel-header"
        style={{ cursor: 'pointer' }}
        onClick={() => setOpen((v) => !v)}
      >
        <div className="panel-title">
          <Sliders size={14} color="#38bdf8" />
          SUMO Traffic Generator &amp; Ambulance Dispatch Config
          <span
            className={`pill ${enabled ? 'pill--ok' : ''}`}
            style={{ padding: '2px 8px', fontSize: '0.64rem' }}
          >
            {enabled ? 'CUSTOM DEMAND ACTIVE' : 'USING SCENARIO PRESET'}
          </span>
        </div>
        <div className="control-group" onClick={(e) => e.stopPropagation()}>
          <label className="map-layer-row" style={{ fontSize: '0.74rem' }}>
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => onToggleEnabled(e.target.checked)}
              disabled={disabled}
            />
            <span>Use custom generator on Start</span>
          </label>
          <button
            type="button"
            className="btn"
            style={{ padding: '4px 8px', fontSize: '0.72rem' }}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
            {open ? 'Hide' : 'Configure'}
          </button>
        </div>
      </div>

      {open && (
        <div className="panel-body">
          <div className="config-grid">
            <label className="config-field">
              <span>Traffic Density</span>
              <select
                className="select-input select-input--compact"
                value={config.density}
                onChange={(e) =>
                  update('density', e.target.value as TrafficGenerationConfig['density'])
                }
                disabled={disabled}
              >
                <option value="low">Low (~14 veh/min)</option>
                <option value="moderate">Moderate (~26 veh/min)</option>
                <option value="heavy">Heavy (~42 veh/min)</option>
              </select>
            </label>

            <label className="config-field">
              <span>Density Multiplier ({config.density_multiplier.toFixed(1)}×)</span>
              <input
                type="range"
                min={0.3}
                max={2.0}
                step={0.1}
                value={config.density_multiplier}
                onChange={(e) => update('density_multiplier', Number(e.target.value))}
                disabled={disabled}
              />
            </label>

            <label className="config-field">
              <span>Speed Multiplier ({config.speed_multiplier.toFixed(2)}×)</span>
              <input
                type="range"
                min={0.6}
                max={1.4}
                step={0.05}
                value={config.speed_multiplier}
                onChange={(e) => update('speed_multiplier', Number(e.target.value))}
                disabled={disabled}
              />
            </label>

            <label className="config-field">
              <span>Random Seed</span>
              <input
                type="number"
                className="num-input mono"
                min={0}
                max={999999}
                value={config.random_seed}
                onChange={(e) => update('random_seed', Number(e.target.value) || 0)}
                disabled={disabled}
              />
            </label>

            <label className="config-field">
              <span>Departure Begin (s)</span>
              <input
                type="number"
                className="num-input mono"
                min={0}
                max={300}
                value={config.begin_time_sec}
                onChange={(e) => update('begin_time_sec', Number(e.target.value) || 0)}
                disabled={disabled}
              />
            </label>

            <label className="config-field">
              <span>Departure End / Duration (s)</span>
              <input
                type="number"
                className="num-input mono"
                min={60}
                max={900}
                value={config.end_time_sec}
                onChange={(e) => update('end_time_sec', Number(e.target.value) || 300)}
                disabled={disabled}
              />
            </label>

            <label className="config-field">
              <span>Passenger % / Bus % / Truck %</span>
              <div style={{ display: 'flex', gap: 4 }}>
                <input
                  type="number"
                  className="num-input mono"
                  min={0}
                  max={100}
                  value={config.passenger_share}
                  onChange={(e) => update('passenger_share', Number(e.target.value) || 0)}
                  disabled={disabled}
                  title="Passenger vehicle share (%)"
                />
                <input
                  type="number"
                  className="num-input mono"
                  min={0}
                  max={100}
                  value={config.bus_share}
                  onChange={(e) => update('bus_share', Number(e.target.value) || 0)}
                  disabled={disabled}
                  title="Bus share (%)"
                />
                <input
                  type="number"
                  className="num-input mono"
                  min={0}
                  max={100}
                  value={config.truck_share}
                  onChange={(e) => update('truck_share', Number(e.target.value) || 0)}
                  disabled={disabled}
                  title="Truck share (%)"
                />
              </div>
            </label>

            <label className="config-field">
              <span>Ambulance Start Node</span>
              <select
                className="select-input select-input--compact"
                value={config.ambulance_origin}
                onChange={(e) => update('ambulance_origin', e.target.value)}
                disabled={disabled || nodeOptions.length === 0}
              >
                {nodeOptions.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id} ({n.name})
                  </option>
                ))}
              </select>
            </label>

            <label className="config-field">
              <span>Hospital Destination Node</span>
              <select
                className="select-input select-input--compact"
                value={config.ambulance_destination}
                onChange={(e) => update('ambulance_destination', e.target.value)}
                disabled={disabled || nodeOptions.length === 0}
              >
                {nodeOptions.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id} ({n.name})
                  </option>
                ))}
              </select>
            </label>

            <label className="config-field">
              <span>Ambulance Depart (s)</span>
              <input
                type="number"
                className="num-input mono"
                min={0}
                max={600}
                value={config.ambulance_depart_sec}
                onChange={(e) => update('ambulance_depart_sec', Number(e.target.value) || 0)}
                disabled={disabled}
              />
            </label>
          </div>
        </div>
      )}
    </section>
  );
}
