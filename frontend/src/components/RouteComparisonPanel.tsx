import { Route } from 'lucide-react';
import type { RouteOption } from '../types/simulation';

interface RouteComparisonPanelProps {
  routes: RouteOption[];
  selectedRouteId: string | null;
  onSelectRoute: (id: string) => void;
}

export function RouteComparisonPanel({
  routes,
  selectedRouteId,
  onSelectRoute,
}: RouteComparisonPanelProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <h3 className="panel-title">
          <Route size={15} color="#38bdf8" /> Dijkstra Route Comparison
        </h3>
        <span className="panel-meta mono">W0 → E0</span>
      </div>
      <div className="panel-body">
        {routes.length === 0 ? (
          <div className="empty-state">No route comparison data loaded yet.</div>
        ) : (
          <div className="route-list">
            {routes.map((route, idx) => {
              const selected = selectedRouteId === route.id;
              return (
                <button
                  key={route.id}
                  type="button"
                  className={`route-item ${selected ? 'route-item--selected' : ''}`}
                  onClick={() => onSelectRoute(route.id)}
                >
                  <div className="route-item-top">
                    <span>
                      {idx === 0 ? '★ ' : ''}
                      {route.label}
                    </span>
                    <span className="mono" style={{ color: idx === 0 ? '#34d399' : '#94a3b8' }}>
                      ~{route.estimated_time_sec.toFixed(0)}s
                    </span>
                  </div>
                  <div className="route-item-meta mono">
                    <span>{(route.distance_m / 1000).toFixed(2)} km</span>
                    <span>{route.signal_count} signals</span>
                    <span>{route.edges.length} edges</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
