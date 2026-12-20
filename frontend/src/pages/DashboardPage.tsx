import { useEffect, useMemo, useRef, useState } from 'react';
import { ActivityDrawer, type DrawerTab } from '../components/ActivityDrawer';
import { ComparisonPanel } from '../components/ComparisonPanel';
import { DriverAlertToast } from '../components/DriverAlertToast';
import { MissionPanel } from '../components/MissionPanel';
import { SignalTimeline } from '../components/SignalTimeline';
import { SystemStatusBanner } from '../components/SystemStatusBanner';
import { TopHeader } from '../components/TopHeader';
import { useSimulationStream } from '../hooks/useSimulationStream';
import { CorridorMap } from '../map/CorridorMap';
import type {
  DriverAlertRecord,
  SelectedMapFeature,
  TrafficGenerationConfig,
} from '../types/simulation';

export function DashboardPage() {
  const {
    health,
    scenarios,
    network,
    snapshot,
    routeComparison,
    wsState,
    backendReachable,
    actionError,
    osmStatusMessage,
    isBusy,
    startSimulation,
    pauseSimulation,
    resumeSimulation,
    resetSimulation,
    stepSimulation,
    togglePreemption,
    changeSpeed,
    changeAlertRadius,
    dispatchAmbulance,
    fetchOsmNetwork,
    generateRandomEmergency,
    loadRouteComparison,
    clearError,
  } = useSimulationStream();

  const [selectedScenarioId, setSelectedScenarioId] = useState<string>('');
  const [pendingPreemption, setPendingPreemption] = useState<boolean>(true);
  const [tickDelaySec, setTickDelaySec] = useState<number>(0.25);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>('primary_arterial');
  const [selectedFeature, setSelectedFeature] = useState<SelectedMapFeature | null>(null);
  const [activeTab, setActiveTab] = useState<DrawerTab>('fleet');
  const [lastSeenAlertId, setLastSeenAlertId] = useState<string | null>(null);
  const [toastAlert, setToastAlert] = useState<DriverAlertRecord | null>(null);
  const [useCustomTraffic, setUseCustomTraffic] = useState<boolean>(false);
  const [trafficConfig, setTrafficConfig] = useState<TrafficGenerationConfig>({
    density: 'moderate',
    density_multiplier: 1.0,
    begin_time_sec: 0,
    end_time_sec: 300,
    speed_multiplier: 1.0,
    passenger_share: 78,
    bus_share: 14,
    truck_share: 8,
    random_seed: 42,
    ambulance_origin: 'W0',
    ambulance_destination: 'E0',
    ambulance_depart_sec: 18,
  });

  const drawerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const newest = snapshot?.driver_alerts?.[0];
    if (!newest) return;
    if (newest.id !== lastSeenAlertId) {
      setLastSeenAlertId(newest.id);
      if (snapshot?.status === 'running') {
        setToastAlert(newest);
      }
    }
  }, [snapshot?.driver_alerts, snapshot?.status, lastSeenAlertId]);

  useEffect(() => {
    if (!toastAlert) return;
    const t = window.setTimeout(() => setToastAlert(null), 4500);
    return () => window.clearTimeout(t);
  }, [toastAlert]);

  useEffect(() => {
    if (!selectedScenarioId && scenarios.length > 0) {
      const def = scenarios[0];
      setSelectedScenarioId(def.id);
      setPendingPreemption(def.default_preemption);
    }
  }, [scenarios, selectedScenarioId]);

  const handleSelectScenario = (id: string) => {
    setSelectedScenarioId(id);
    const meta = scenarios.find((s) => s.id === id);
    if (meta) {
      setPendingPreemption(meta.default_preemption);
      void loadRouteComparison(meta.default_preemption);
    }
  };

  const simStatus = snapshot?.status ?? 'idle';
  const isActive = simStatus === 'running' || simStatus === 'paused';
  const effectivePreemption = isActive
    ? snapshot?.preemption_enabled ?? pendingPreemption
    : pendingPreemption;

  const handleTogglePreemption = (enabled: boolean) => {
    setPendingPreemption(enabled);
    if (isActive) {
      void togglePreemption(enabled);
    } else {
      void loadRouteComparison(enabled);
    }
  };

  const handleSpeedChange = (nextDelay: number) => {
    setTickDelaySec(nextDelay);
    if (isActive) {
      void changeSpeed(nextDelay);
    }
  };

  const handleOpenSettings = () => {
    setActiveTab('generator');
    drawerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const selectedRoute = useMemo(() => {
    if (!routeComparison || !selectedRouteId) return null;
    return routeComparison.routes.find((r) => r.id === selectedRouteId) ?? null;
  }, [routeComparison, selectedRouteId]);

  return (
    <div className="command-shell">
      {/* A. Clean Top Navigation */}
      <TopHeader
        health={health}
        wsState={wsState}
        simStatus={simStatus}
        simTimeSec={snapshot?.sim_time_sec ?? 0}
        maxTimeSec={snapshot?.max_time_sec ?? 300}
        onOpenSettings={handleOpenSettings}
      />

      <SystemStatusBanner
        backendReachable={backendReachable}
        health={health}
        actionError={actionError}
        onDismissError={clearError}
      />

      {/* B. Hero Workspace: ~65% Map + ~35% Ambulance Mission Panel & Controls */}
      <main className="hero-workspace">
        <CorridorMap
          network={network}
          activeEmergency={snapshot?.active_emergency ?? null}
          depots={snapshot?.depots ?? network?.depots ?? []}
          vehicles={snapshot?.vehicles ?? []}
          trafficLights={snapshot?.traffic_lights ?? []}
          edgeCongestion={snapshot?.edge_congestion ?? []}
          ambulances={snapshot?.ambulances ?? []}
          selectedRoute={selectedRoute}
          preemptionEnabled={effectivePreemption}
          driverAlertRadiusMeters={snapshot?.driver_alert_radius_m ?? 150}
          selectedFeature={selectedFeature}
          onSelectFeature={setSelectedFeature}
          onFetchOsm={() => void fetchOsmNetwork()}
          osmStatusMessage={osmStatusMessage}
          isBusy={isBusy}
        />

        <MissionPanel
          activeEmergency={snapshot?.active_emergency ?? null}
          ambulances={snapshot?.ambulances ?? []}
          trafficLights={snapshot?.traffic_lights ?? []}
          origin={network?.origin ?? null}
          destination={network?.destination ?? null}
          selectedRoute={selectedRoute}
          selectedFeature={selectedFeature}
          onClearSelection={() => setSelectedFeature(null)}
          scenarios={scenarios}
          selectedScenarioId={selectedScenarioId}
          onSelectScenario={handleSelectScenario}
          status={simStatus}
          preemptionEnabled={effectivePreemption}
          tickDelaySec={snapshot?.tick_delay_sec ?? tickDelaySec}
          simTimeSec={snapshot?.sim_time_sec ?? 0}
          maxTimeSec={snapshot?.max_time_sec ?? 300}
          disabled={isBusy || !backendReachable}
          onGenerateRandomEmergency={() => void generateRandomEmergency()}
          onStart={() =>
            void startSimulation(
              selectedScenarioId,
              pendingPreemption,
              tickDelaySec,
              useCustomTraffic ? trafficConfig : undefined
            )
          }
          onPause={() => void pauseSimulation()}
          onResume={() => void resumeSimulation()}
          onReset={() => void resetSimulation()}
          onStep={() => void stepSimulation()}
          onTogglePreemption={handleTogglePreemption}
          onChangeSpeed={handleSpeedChange}
          onDispatchAmbulance={(routeId) => void dispatchAmbulance(routeId)}
        />
      </main>

      {/* C. Horizontal 5-Junction Signal Control Timeline */}
      <SignalTimeline
        activeEmergency={snapshot?.active_emergency ?? null}
        signals={snapshot?.traffic_lights ?? []}
        preemptionLogs={snapshot?.preemption_logs ?? []}
      />

      {/* D. Performance Comparison (Normal vs Green Corridor) */}
      <ComparisonPanel
        baseTrafficConfig={trafficConfig}
        disabled={!backendReachable || isBusy}
        onReplayGreenCorridor={(replayCfg) => {
          setTrafficConfig(replayCfg);
          setUseCustomTraffic(true);
          setPendingPreemption(true);
          void startSimulation(selectedScenarioId, true, tickDelaySec, replayCfg);
          window.scrollTo({ top: 0, behavior: 'smooth' });
        }}
      />

      {/* E. Clean Tabbed Secondary Details (Charts, Driver Alerts, Audit Log, Routes, Generator, Events) */}
      <div ref={drawerRef}>
        <ActivityDrawer
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          depots={snapshot?.depots ?? network?.depots ?? []}
          dispatchCandidates={snapshot?.active_emergency?.dispatch_candidates ?? []}
          selectionReason={snapshot?.active_emergency?.selection_reason ?? ''}
          history={snapshot?.metrics_history ?? []}
          driverAlerts={snapshot?.driver_alerts ?? []}
          alertRadiusMeters={snapshot?.driver_alert_radius_m ?? 150}
          onChangeAlertRadius={(r) => void changeAlertRadius(r)}
          preemptionLogs={snapshot?.preemption_logs ?? []}
          events={snapshot?.events ?? []}
          routes={routeComparison?.routes ?? []}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
          useCustomTraffic={useCustomTraffic}
          onToggleCustomTraffic={setUseCustomTraffic}
          trafficConfig={trafficConfig}
          onChangeTrafficConfig={setTrafficConfig}
          junctions={network?.junctions ?? []}
          disabled={!backendReachable}
          isActive={isActive}
        />
      </div>

      <DriverAlertToast alert={toastAlert} onDismiss={() => setToastAlert(null)} />
    </div>
  );
}
