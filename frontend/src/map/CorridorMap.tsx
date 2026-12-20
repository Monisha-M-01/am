import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import { Crosshair, Layers, Maximize2, RefreshCw } from 'lucide-react';
import type {
  AmbulanceDepotInfo,
  AmbulanceTelemetry,
  EdgeCongestionTelemetry,
  EmergencyIncident,
  MapLayerVisibility,
  NetworkResponse,
  RouteOption,
  SelectedMapFeature,
  TrafficLightTelemetry,
  VehicleTelemetry,
} from '../types/simulation';

interface CorridorMapProps {
  network: NetworkResponse | null;
  activeEmergency: EmergencyIncident | null;
  depots: AmbulanceDepotInfo[];
  vehicles: VehicleTelemetry[];
  trafficLights: TrafficLightTelemetry[];
  edgeCongestion: EdgeCongestionTelemetry[];
  ambulances: AmbulanceTelemetry[];
  selectedRoute: RouteOption | null;
  preemptionEnabled: boolean;
  driverAlertRadiusMeters: number;
  selectedFeature: SelectedMapFeature | null;
  onSelectFeature: (feature: SelectedMapFeature | null) => void;
  onFetchOsm: () => void;
  osmStatusMessage: string | null;
  isBusy: boolean;
}

// Standard OpenStreetMap tiles (no API key required). Respects OSM tile usage policy.
const DEFAULT_TILE_URL =
  import.meta.env.VITE_MAP_TILE_URL &&
  !String(import.meta.env.VITE_MAP_TILE_URL).includes('cartocdn.com')
    ? String(import.meta.env.VITE_MAP_TILE_URL)
    : 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

const DEFAULT_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';

const CONGESTION_COLORS: Record<'low' | 'moderate' | 'heavy', string> = {
  low: '#059669',
  moderate: '#d97706',
  heavy: '#dc2626',
};

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (ch) => {
    switch (ch) {
      case '&':
        return '&amp;';
      case '<':
        return '&lt;';
      case '>':
        return '&gt;';
      case '"':
        return '&quot;';
      default:
        return '&#39;';
    }
  });
}

function buildSignalIcon(tl: TrafficLightTelemetry, isSelected: boolean): L.DivIcon {
  const isGreenWave =
    tl.preemption_state === 'EMERGENCY_GREEN' || tl.preemption_state === 'AMBULANCE_CLEARED';
  const isAwaiting =
    tl.preemption_state === 'PREEMPTION_REQUESTED' ||
    tl.preemption_state === 'YELLOW_TRANSITION' ||
    tl.preemption_state === 'ALL_RED_CLEARANCE' ||
    tl.preemption_state === 'RESTORING_NORMAL';

  const ringHtml = isGreenWave
    ? '<span class="sig-pin-ring"></span>'
    : isAwaiting
      ? '<span class="sig-pin-ring sig-pin-ring--amber"></span>'
      : '';

  return L.divIcon({
    className: '',
    html: `
      <div class="sig-pin">
        ${ringHtml}
        <div class="sig-pin-body${isSelected ? ' sig-pin-body--selected' : ''}">
          <span class="lamp ${tl.display_color === 'red' ? 'lamp--red' : ''}"></span>
          <span class="lamp ${tl.display_color === 'yellow' ? 'lamp--yellow' : ''}"></span>
          <span class="lamp ${tl.display_color === 'green' ? 'lamp--green' : ''}"></span>
        </div>
      </div>
    `,
    iconSize: [26, 34],
    iconAnchor: [13, 17],
  });
}

function buildAmbulanceIcon(isSelected: boolean): L.DivIcon {
  return L.divIcon({
    className: '',
    html: `
      <div class="amb-pin ${isSelected ? 'lm-pin--selected' : ''}">
        <span class="amb-pin-halo"></span>
        <span class="amb-pin-core">+</span>
      </div>
    `,
    iconSize: [34, 34],
    iconAnchor: [17, 17],
  });
}

function vehicleDotColor(v: VehicleTelemetry): string {
  if (v.vehicle_type === 'bus') return '#d97706';
  if (v.vehicle_type === 'truck') return '#7c3aed';
  if (v.speed_mps < 0.5) return '#dc2626';
  return '#334155';
}

export function CorridorMap({
  network,
  activeEmergency,
  depots,
  vehicles,
  trafficLights,
  edgeCongestion,
  ambulances,
  selectedRoute,
  preemptionEnabled,
  driverAlertRadiusMeters,
  selectedFeature,
  onSelectFeature,
  onFetchOsm,
  osmStatusMessage,
  isBusy,
}: CorridorMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);

  const congestionLayerRef = useRef<L.LayerGroup | null>(null);
  const routeLayerRef = useRef<L.LayerGroup | null>(null);
  const hospitalLayerRef = useRef<L.LayerGroup | null>(null);
  const depotLayerRef = useRef<L.LayerGroup | null>(null);
  const alertZoneLayerRef = useRef<L.LayerGroup | null>(null);
  const landmarkLayerRef = useRef<L.LayerGroup | null>(null);
  const signalLayerRef = useRef<L.LayerGroup | null>(null);
  const vehicleLayerRef = useRef<L.LayerGroup | null>(null);

  // Persistent marker caches so WebSocket ticks UPDATE existing markers instead of duplicating/recreating them
  const vehicleMarkersRef = useRef<Map<string, L.CircleMarker | L.Marker>>(new Map());
  const signalMarkersRef = useRef<Map<string, L.Marker>>(new Map());
  const lastFitIncidentRef = useRef<string | null>(null);

  const [layersOpen, setLayersOpen] = useState(false);
  const [followAmbulance, setFollowAmbulance] = useState(false);
  const [layers, setLayers] = useState<MapLayerVisibility>({
    vehicles: true,
    signals: true,
    congestion: false, // Clean default: toggle on when inspecting traffic queues
    depots: true,
    routeLine: true,
    alertRadius: true,
  });

  const edgeMap = useMemo(() => {
    const map = new Map<string, { lat: number; lon: number }[]>();
    if (!network) return map;
    for (const e of network.edges) {
      if (e.geometry.length >= 2) {
        map.set(e.id, e.geometry);
      }
    }
    return map;
  }, [network]);

  const primaryActiveAmbulance = useMemo(
    () => ambulances.find((a) => a.status === 'active') ?? null,
    [ambulances]
  );

  // Initialize Leaflet map once with standard OpenStreetMap tiles (no debug rectangles!)
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [12.9716, 77.606],
      zoom: 14,
      zoomControl: true,
      preferCanvas: true,
    });

    L.tileLayer(DEFAULT_TILE_URL, {
      attribution: DEFAULT_ATTRIBUTION,
      maxZoom: 19,
      crossOrigin: true,
    }).addTo(map);

    L.control.scale({ position: 'bottomright', imperial: false }).addTo(map);

    congestionLayerRef.current = L.layerGroup().addTo(map);
    routeLayerRef.current = L.layerGroup().addTo(map);
    hospitalLayerRef.current = L.layerGroup().addTo(map);
    depotLayerRef.current = L.layerGroup().addTo(map);
    alertZoneLayerRef.current = L.layerGroup().addTo(map);
    landmarkLayerRef.current = L.layerGroup().addTo(map);
    signalLayerRef.current = L.layerGroup().addTo(map);
    vehicleLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    const vehCache = vehicleMarkersRef.current;
    const sigCache = signalMarkersRef.current;

    return () => {
      vehCache.clear();
      sigCache.clear();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Auto-fit bounds smoothly to each new 2-leg emergency journey
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !activeEmergency) return;
    // Re-fit bounds whenever incident changes OR when mission transitions to Leg 2
    const activeLeg = activeEmergency.active_leg ?? 'leg1';
    const fitKey = `${activeEmergency.incident_id}:${activeLeg === 'leg2' ? 'leg2' : 'leg1'}`;
    if (fitKey === lastFitIncidentRef.current) return;

    const geom =
      activeLeg === 'leg2' && activeEmergency.leg2_geometry?.length >= 2
        ? activeEmergency.leg2_geometry
        : activeEmergency.leg1_geometry?.length >= 2
          ? activeEmergency.leg1_geometry
          : activeEmergency.route_geometry;
    if (geom.length < 2) return;

    const latlngs = geom.map((pt) => [pt.lat, pt.lon] as [number, number]);
    map.fitBounds(L.latLngBounds(latlngs), { padding: [56, 56], maxZoom: 16 });
    lastFitIncidentRef.current = fitKey;
  }, [activeEmergency]);

  // Subtle, thin congestion overlay ONLY when enabled by user AND only on moderate/heavy edges
  useEffect(() => {
    const layer = congestionLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!layers.congestion || edgeCongestion.length === 0) return;

    for (const metric of edgeCongestion) {
      if (metric.vehicle_count === 0 || metric.congestion_level === 'low') continue;
      const geom = edgeMap.get(metric.edge_id);
      if (!geom || geom.length < 2) continue;

      const latlngs = geom.map((pt) => [pt.lat, pt.lon] as [number, number]);
      L.polyline(latlngs, {
        color: CONGESTION_COLORS[metric.congestion_level],
        weight: 3,
        opacity: 0.45,
        lineCap: 'round',
      })
        .bindTooltip(
          `${metric.congestion_level.toUpperCase()} congestion · ${metric.vehicle_count} veh · ${metric.avg_speed_kmh.toFixed(1)} km/h`,
          { sticky: true }
        )
        .addTo(layer);
    }
  }, [edgeMap, edgeCongestion, layers.congestion]);

  // ONLY the single currently active leg is displayed prominently (removes stale prior leg!)
  useEffect(() => {
    const layer = routeLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!layers.routeLine) return;

    if (activeEmergency) {
      const activeLeg = activeEmergency.active_leg ?? 'leg1';

      if ((activeLeg === 'leg1' || activeLeg === 'pickup') && activeEmergency.leg1_geometry?.length >= 2) {
        const leg1 = activeEmergency.leg1_geometry.map(
          (pt) => [pt.lat, pt.lon] as [number, number]
        );
        L.polyline(leg1, {
          color: '#ffffff',
          weight: 9,
          opacity: 0.88,
          lineCap: 'round',
          lineJoin: 'round',
        }).addTo(layer);
        L.polyline(leg1, {
          color: '#2563eb',
          weight: 5,
          opacity: 0.96,
          lineCap: 'round',
          lineJoin: 'round',
        })
          .bindTooltip(
            `LEG 1: ${activeEmergency.dispatched_depot.id} → Emergency (${(
              activeEmergency.leg1_distance_m / 1000
            ).toFixed(2)} km)`,
            { sticky: true }
          )
          .addTo(layer);
      } else if (activeLeg === 'leg2' && activeEmergency.leg2_geometry?.length >= 2) {
        // Stale Leg 1 is completely cleared! Only Leg 2 (Accident -> Hospital) is shown.
        const leg2 = activeEmergency.leg2_geometry.map(
          (pt) => [pt.lat, pt.lon] as [number, number]
        );
        L.polyline(leg2, {
          color: '#ffffff',
          weight: 9,
          opacity: 0.88,
          lineCap: 'round',
          lineJoin: 'round',
        }).addTo(layer);
        L.polyline(leg2, {
          color: preemptionEnabled ? '#059669' : '#0f172a',
          weight: 5,
          opacity: 0.96,
          dashArray: preemptionEnabled ? undefined : '9 7',
          lineCap: 'round',
          lineJoin: 'round',
        })
          .bindTooltip(
            `LEG 2: Emergency → ${activeEmergency.selected_hospital.name} (${(
              activeEmergency.leg2_distance_m / 1000
            ).toFixed(2)} km)`,
            { sticky: true }
          )
          .addTo(layer);
      }
    } else if (selectedRoute?.geometry?.length && selectedRoute.geometry.length >= 2) {
      const coords = selectedRoute.geometry.map((pt) => [pt.lat, pt.lon] as [number, number]);
      L.polyline(coords, {
        color: '#ffffff',
        weight: 8,
        opacity: 0.8,
        lineCap: 'round',
      }).addTo(layer);
      L.polyline(coords, {
        color: '#059669',
        weight: 4.5,
        opacity: 0.95,
        lineCap: 'round',
      }).addTo(layer);
    }
  }, [activeEmergency, selectedRoute, preemptionEnabled, layers.routeLine]);

  // All 27 cached real Bengaluru hospitals (selected nearest hospital rendered larger)
  useEffect(() => {
    const layer = hospitalLayerRef.current;
    if (!layer || !network) return;
    layer.clearLayers();

    const selectedId = activeEmergency?.selected_hospital.id;
    for (const h of network.hospitals) {
      if (h.id === selectedId) continue;
      L.marker([h.lat, h.lon], {
        icon: L.divIcon({
          className: '',
          html: `<div class="hosp-dot">H</div>`,
          iconSize: [18, 18],
          iconAnchor: [9, 9],
        }),
        zIndexOffset: 380,
      })
        .bindTooltip(
          `<strong>${escapeHtml(h.name)}</strong>${
            h.metadata_incomplete ? '<br/><em>OSM metadata incomplete</em>' : ''
          }`,
          { direction: 'top', offset: [0, -8] }
        )
        .on('click', () =>
          onSelectFeature({
            kind: 'hospital',
            data: {
              node_id: h.snapped_node_id ?? h.id,
              name: h.name,
              role: h.metadata_incomplete ? 'OSM Hospital (metadata incomplete)' : 'OSM Hospital',
              lat: h.lat,
              lon: h.lon,
            },
          })
        )
        .addTo(layer);
    }
  }, [network, activeEmergency, onSelectFeature]);

  // 7 Simulated Ambulance Depots (clearly labeled as SIMULATED)
  useEffect(() => {
    const layer = depotLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!layers.depots) return;

    const list = depots.length > 0 ? depots : network?.depots ?? [];
    for (const d of list) {
      const isDispatched = d.availability !== 'available';
      L.marker([d.lat, d.lon], {
        icon: L.divIcon({
          className: '',
          html: `<div class="depot-pin ${isDispatched ? 'depot-pin--dispatched' : ''}">D</div>`,
          iconSize: [22, 22],
          iconAnchor: [11, 11],
        }),
        zIndexOffset: isDispatched ? 640 : 420,
      })
        .bindTooltip(
          `<strong>${escapeHtml(d.id)} · ${escapeHtml(d.ambulance_id)}</strong><br/>${escapeHtml(
            d.name
          )}<br/>Status: ${d.availability.toUpperCase()} (Simulated depot)`,
          { direction: 'top', offset: [0, -11] }
        )
        .on('click', () =>
          onSelectFeature({
            kind: 'origin',
            data: {
              node_id: d.id,
              name: `${d.name} (${d.ambulance_id})`,
              role: `Simulated Depot · ${d.availability.toUpperCase()}`,
              lat: d.lat,
              lon: d.lon,
            },
          })
        )
        .addTo(layer);
    }
  }, [depots, network, layers.depots, onSelectFeature]);

  // Simulated V2X driver alert radius ring around active ambulance
  useEffect(() => {
    const layer = alertZoneLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!layers.alertRadius) return;

    for (const amb of ambulances) {
      if (amb.status !== 'active' || amb.lat == null || amb.lon == null) continue;
      L.circle([amb.lat, amb.lon], {
        radius: driverAlertRadiusMeters,
        color: '#d97706',
        weight: 1.5,
        dashArray: '5 5',
        fillColor: '#d97706',
        fillOpacity: 0.06,
        interactive: false,
      }).addTo(layer);
    }
  }, [ambulances, driverAlertRadiusMeters, layers.alertRadius]);

  // Accident / Emergency pin + Selected Nearest Hospital pin
  useEffect(() => {
    const layer = landmarkLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!activeEmergency) return;

    L.marker([activeEmergency.emergency_lat, activeEmergency.emergency_lon], {
      icon: L.divIcon({
        className: '',
        html: `<div class="acc-pin"><span class="acc-pin-halo"></span><span class="acc-pin-core">!</span></div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      }),
      zIndexOffset: 720,
    })
      .bindTooltip(
        `Emergency (${escapeHtml(activeEmergency.incident_id)}): ${escapeHtml(
          activeEmergency.emergency_street_name
        )}`,
        { direction: 'top', offset: [0, -15], permanent: true }
      )
      .on('click', () =>
        onSelectFeature({
          kind: 'origin',
          data: {
            node_id: activeEmergency.emergency_edge_id,
            name: activeEmergency.emergency_street_name,
            role: `Emergency · Dispatched ${activeEmergency.dispatched_ambulance_id} from ${activeEmergency.dispatched_depot.id}`,
            lat: activeEmergency.emergency_lat,
            lon: activeEmergency.emergency_lon,
          },
        })
      )
      .addTo(layer);

    const sh = activeEmergency.selected_hospital;
    L.marker([sh.lat, sh.lon], {
      icon: L.divIcon({
        className: '',
        html: `<div class="lm-pin lm-pin--hospital">H</div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      }),
      zIndexOffset: 750,
    })
      .bindTooltip(`Selected Hospital: ${escapeHtml(sh.name)}`, {
        direction: 'top',
        offset: [0, -15],
        permanent: true,
      })
      .on('click', () =>
        onSelectFeature({
          kind: 'hospital',
          data: {
            node_id: sh.snapped_node_id ?? sh.id,
            name: sh.name,
            role: sh.metadata_incomplete
              ? 'Nearest Reachable OSM Hospital (metadata incomplete)'
              : 'Nearest Reachable OSM Hospital',
            lat: sh.lat,
            lon: sh.lon,
          },
        })
      )
      .addTo(layer);
  }, [activeEmergency, onSelectFeature]);

  // In-place reconciliation of dynamic traffic signal markers (no duplication!)
  useEffect(() => {
    const layer = signalLayerRef.current;
    const cache = signalMarkersRef.current;
    if (!layer) return;

    if (!layers.signals) {
      layer.clearLayers();
      cache.clear();
      return;
    }

    const activeIds = new Set(trafficLights.map((t) => t.id));
    for (const [id, marker] of cache.entries()) {
      if (!activeIds.has(id)) {
        layer.removeLayer(marker);
        cache.delete(id);
      }
    }

    for (const tl of trafficLights) {
      const isSel = selectedFeature?.kind === 'signal' && selectedFeature.data.id === tl.id;
      const icon = buildSignalIcon(tl, isSel);
      const tooltipHtml = `<strong>${escapeHtml(tl.name)}</strong><br/>${escapeHtml(
        tl.preemption_state.replace(/_/g, ' ')
      )} · ${tl.display_color.toUpperCase()}`;

      const existing = cache.get(tl.id);
      if (existing) {
        existing.setLatLng([tl.lat, tl.lon]);
        existing.setIcon(icon);
        existing.setTooltipContent(tooltipHtml);
      } else {
        const marker = L.marker([tl.lat, tl.lon], { icon, zIndexOffset: 520 })
          .bindTooltip(tooltipHtml, { direction: 'top', offset: [0, -18] })
          .on('click', () => onSelectFeature({ kind: 'signal', data: tl }));
        marker.addTo(layer);
        cache.set(tl.id, marker);
      }
    }
  }, [trafficLights, layers.signals, selectedFeature, onSelectFeature]);

  // In-place reconciliation of moving vehicles as CLEAN small dots (NO directional arrow clutter!)
  useEffect(() => {
    const layer = vehicleLayerRef.current;
    const cache = vehicleMarkersRef.current;
    if (!layer) return;

    if (!layers.vehicles || vehicles.length === 0) {
      layer.clearLayers();
      cache.clear();
      return;
    }

    const liveIds = new Set(vehicles.map((v) => v.id));
    for (const [id, marker] of cache.entries()) {
      if (!liveIds.has(id)) {
        layer.removeLayer(marker);
        cache.delete(id);
      }
    }

    for (const v of vehicles) {
      const existing = cache.get(v.id);
      if (v.is_ambulance) {
        const isSel =
          (selectedFeature?.kind === 'vehicle' && selectedFeature.data.id === v.id) ||
          (selectedFeature?.kind === 'ambulance' && selectedFeature.data.id === v.id);
        const tooltipTxt = `${v.id} · ${v.speed_kmh.toFixed(0)} km/h`;

        if (existing && existing instanceof L.Marker) {
          existing.setLatLng([v.lat, v.lon]);
          existing.setIcon(buildAmbulanceIcon(isSel));
          existing.setTooltipContent(tooltipTxt);
        } else {
          if (existing) {
            layer.removeLayer(existing);
            cache.delete(v.id);
          }
          const m = L.marker([v.lat, v.lon], {
            icon: buildAmbulanceIcon(isSel),
            zIndexOffset: 1000,
          })
            .bindTooltip(tooltipTxt, {
              direction: 'top',
              offset: [0, -18],
              permanent: true,
            })
            .on('click', () => {
              const amb = ambulances.find((a) => a.id === v.id);
              onSelectFeature(
                amb ? { kind: 'ambulance', data: amb } : { kind: 'vehicle', data: v }
              );
            });
          m.addTo(layer);
          cache.set(v.id, m);
        }
      } else {
        const color = vehicleDotColor(v);
        const radius = v.vehicle_type === 'bus' || v.vehicle_type === 'truck' ? 4.8 : 3.4;
        const tooltipTxt = `${v.id} (${v.vehicle_type}) · ${v.speed_kmh.toFixed(0)} km/h`;

        if (existing && existing instanceof L.CircleMarker) {
          existing.setLatLng([v.lat, v.lon]);
          existing.setStyle({ fillColor: color, radius });
          existing.setTooltipContent(tooltipTxt);
        } else {
          if (existing) {
            layer.removeLayer(existing);
            cache.delete(v.id);
          }
          const cm = L.circleMarker([v.lat, v.lon], {
            radius,
            fillColor: color,
            fillOpacity: 0.9,
            color: '#ffffff',
            weight: 1.2,
          })
            .bindTooltip(tooltipTxt, { direction: 'top' })
            .on('click', () => onSelectFeature({ kind: 'vehicle', data: v }));
          cm.addTo(layer);
          cache.set(v.id, cm);
        }
      }
    }
  }, [vehicles, ambulances, layers.vehicles, selectedFeature, onSelectFeature]);

  // Smooth follow active ambulance
  useEffect(() => {
    if (!followAmbulance || !mapRef.current || !primaryActiveAmbulance) return;
    if (primaryActiveAmbulance.lat != null && primaryActiveAmbulance.lon != null) {
      mapRef.current.panTo([primaryActiveAmbulance.lat, primaryActiveAmbulance.lon], {
        animate: true,
        duration: 0.35,
      });
    }
  }, [followAmbulance, primaryActiveAmbulance]);

  const handleFitRoute = () => {
    const map = mapRef.current;
    if (!map) return;
    setFollowAmbulance(false);
    if (activeEmergency?.route_geometry?.length) {
      map.fitBounds(
        L.latLngBounds(
          activeEmergency.route_geometry.map((pt) => [pt.lat, pt.lon] as [number, number])
        ),
        { padding: [56, 56], maxZoom: 16 }
      );
    } else if (network?.bounds.length === 2) {
      map.fitBounds(network.bounds, { padding: [44, 44] });
    }
  };

  const toggleLayer = (key: keyof MapLayerVisibility) => {
    setLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  return (
    <div className="map-shell">
      <div className="map-canvas-wrap">
        <div ref={containerRef} className="map-canvas" />

        <div className="map-source-pill">
          <span
            className={`dot ${
              network?.network_source?.startsWith('osm') ? 'dot--green' : 'dot--amber'
            }`}
          />
          <span>
            {network?.network_source === 'osm_overpass_cached'
              ? 'Cached OpenStreetMap · Simulated Depots & Signals'
              : 'Generated Test Network · Simulated Signals'}
          </span>
        </div>

        <div className="map-controls-bar">
          <button type="button" className="map-ctrl-btn" onClick={handleFitRoute}>
            <Maximize2 size={13} /> Fit Route
          </button>
          <button
            type="button"
            className={`map-ctrl-btn ${followAmbulance ? 'map-ctrl-btn--active' : ''}`}
            onClick={() => setFollowAmbulance((v) => !v)}
            disabled={!primaryActiveAmbulance}
          >
            <Crosshair size={13} /> Follow
          </button>
          <button type="button" className="map-ctrl-btn" onClick={onFetchOsm} disabled={isBusy}>
            <RefreshCw size={13} /> OSM
          </button>
          <button
            type="button"
            className={`map-ctrl-btn ${layersOpen ? 'map-ctrl-btn--active' : ''}`}
            onClick={() => setLayersOpen((o) => !o)}
          >
            <Layers size={13} /> Layers
          </button>
        </div>

        {layersOpen && (
          <div className="map-layers-popover">
            <div className="map-layers-heading">Map Layers</div>
            {(
              [
                ['routeLine', 'Active route'],
                ['depots', 'Ambulance depots'],
                ['signals', 'Traffic signals'],
                ['vehicles', 'Moving vehicles'],
                ['congestion', 'Traffic congestion'],
                ['alertRadius', 'Driver alert zone'],
              ] as [keyof MapLayerVisibility, string][]
            ).map(([key, label]) => (
              <label key={key} className="map-layer-toggle">
                <input
                  type="checkbox"
                  checked={layers[key]}
                  onChange={() => toggleLayer(key)}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>
        )}

        {osmStatusMessage && <div className="map-osm-notice">{osmStatusMessage}</div>}

        <div className="map-legend-strip">
          <span className="legend-dot-item">
            <span className="legend-bar" style={{ background: '#2563eb' }} /> Leg 1: Depot → Emergency
          </span>
          <span className="legend-dot-item">
            <span className="legend-bar" style={{ background: '#059669' }} /> Leg 2: Emergency → Hospital
          </span>
          <span className="legend-dot-item">
            <span className="legend-dot" style={{ background: '#0f172a' }} /> Depot (Sim)
          </span>
          <span className="legend-dot-item">
            <span className="legend-dot" style={{ background: '#dc2626' }} /> Emergency
          </span>
          <span className="legend-dot-item">
            <span className="legend-dot" style={{ background: '#059669' }} /> Hospital
          </span>
        </div>
      </div>
    </div>
  );
}
