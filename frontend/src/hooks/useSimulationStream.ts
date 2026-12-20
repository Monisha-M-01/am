import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getWebSocketUrl } from '../services/api';
import type {
  HealthResponse,
  NetworkResponse,
  RouteComparisonResponse,
  ScenarioInfo,
  SimulationSnapshot,
  TrafficGenerationConfig,
} from '../types/simulation';

export type WsConnectionState = 'connecting' | 'connected' | 'disconnected';

interface UseSimulationStreamResult {
  health: HealthResponse | null;
  scenarios: ScenarioInfo[];
  network: NetworkResponse | null;
  snapshot: SimulationSnapshot | null;
  routeComparison: RouteComparisonResponse | null;
  wsState: WsConnectionState;
  backendReachable: boolean;
  actionError: string | null;
  osmStatusMessage: string | null;
  isBusy: boolean;
  refreshHealth: () => Promise<void>;
  fetchOsmNetwork: () => Promise<void>;
  generateRandomEmergency: (seed?: number) => Promise<void>;
  loadRouteComparison: (preemption: boolean) => Promise<void>;
  startSimulation: (
    scenarioId: string,
    preemptionEnabled: boolean,
    tickDelaySec: number,
    trafficConfig?: TrafficGenerationConfig
  ) => Promise<void>;
  pauseSimulation: () => Promise<void>;
  resumeSimulation: () => Promise<void>;
  stopSimulation: () => Promise<void>;
  resetSimulation: () => Promise<void>;
  stepSimulation: () => Promise<void>;
  togglePreemption: (enabled: boolean) => Promise<void>;
  changeSpeed: (tickDelaySec: number) => Promise<void>;
  changeAlertRadius: (radiusMeters: number) => Promise<void>;
  dispatchAmbulance: (routeId: string) => Promise<void>;
  clearError: () => void;
}

export function useSimulationStream(): UseSimulationStreamResult {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([]);
  const [network, setNetwork] = useState<NetworkResponse | null>(null);
  const [snapshot, setSnapshot] = useState<SimulationSnapshot | null>(null);
  const [routeComparison, setRouteComparison] = useState<RouteComparisonResponse | null>(null);
  const [wsState, setWsState] = useState<WsConnectionState>('connecting');
  const [backendReachable, setBackendReachable] = useState<boolean>(true);
  const [actionError, setActionError] = useState<string | null>(null);
  const [osmStatusMessage, setOsmStatusMessage] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState<boolean>(false);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const unmountedRef = useRef(false);

  const refreshHealth = useCallback(async () => {
    try {
      const h = await api.getHealth();
      if (!unmountedRef.current) {
        setHealth(h);
        setBackendReachable(true);
      }
    } catch {
      if (!unmountedRef.current) {
        setHealth(null);
        setBackendReachable(false);
      }
    }
  }, []);

  const loadRouteComparison = useCallback(async (preemption: boolean) => {
    try {
      const res = await api.compareRoutes(preemption);
      if (!unmountedRef.current) {
        setRouteComparison(res);
      }
    } catch {
      // handled silently if backend is temporarily unreachable
    }
  }, []);

  // Initial REST hydration
  useEffect(() => {
    unmountedRef.current = false;
    let active = true;

    async function hydrate() {
      try {
        const [h, sc, net, st, routes] = await Promise.all([
          api.getHealth(),
          api.getScenarios(),
          api.getNetwork(),
          api.getState(),
          api.compareRoutes(true),
        ]);
        if (!active) return;
        setHealth(h);
        setScenarios(sc);
        setNetwork(net);
        setSnapshot(st);
        setRouteComparison(routes);
        setBackendReachable(true);
      } catch (err) {
        if (!active) return;
        setBackendReachable(false);
        setActionError(
          err instanceof Error
            ? `Backend API unreachable: ${err.message}`
            : 'Unable to reach FastAPI backend.'
        );
      }
    }

    void hydrate();
    const healthInterval = window.setInterval(() => {
      void refreshHealth();
    }, 10000);

    return () => {
      active = false;
      unmountedRef.current = true;
      window.clearInterval(healthInterval);
    };
  }, [refreshHealth]);

  // WebSocket live stream with automatic reconnection
  useEffect(() => {
    let pingTimer: number | null = null;

    function connect() {
      if (unmountedRef.current) return;
      setWsState('connecting');
      const ws = new WebSocket(getWebSocketUrl());
      wsRef.current = ws;

      ws.onopen = () => {
        if (unmountedRef.current) return;
        setWsState('connected');
        setBackendReachable(true);
        pingTimer = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ action: 'ping' }));
          }
        }, 20000);
      };

      ws.onmessage = (event) => {
        if (unmountedRef.current) return;
        try {
          const payload = JSON.parse(event.data) as {
            type: string;
            data?: SimulationSnapshot;
          };
          if (payload.type === 'snapshot' && payload.data) {
            setSnapshot(payload.data);
          }
        } catch {
          // ignore malformed frame
        }
      };

      ws.onerror = () => {
        if (!unmountedRef.current) {
          setWsState('disconnected');
        }
      };

      ws.onclose = () => {
        if (pingTimer !== null) {
          window.clearInterval(pingTimer);
          pingTimer = null;
        }
        if (unmountedRef.current) return;
        setWsState('disconnected');
        reconnectTimerRef.current = window.setTimeout(connect, 2500);
      };
    }

    connect();

    return () => {
      if (pingTimer !== null) window.clearInterval(pingTimer);
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, []);

  const runAction = useCallback(
    async (fn: () => Promise<{ snapshot: SimulationSnapshot }>) => {
      setIsBusy(true);
      setActionError(null);
      try {
        const res = await fn();
        setSnapshot(res.snapshot);
        void refreshHealth();
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Simulation command failed.');
      } finally {
        setIsBusy(false);
      }
    },
    [refreshHealth]
  );

  const startSimulation = useCallback(
    async (
      scenarioId: string,
      preemptionEnabled: boolean,
      tickDelaySec: number,
      trafficConfig?: TrafficGenerationConfig
    ) => {
      await runAction(() =>
        api.startSimulation({
          scenario_id: scenarioId,
          preemption_enabled: preemptionEnabled,
          tick_delay_sec: tickDelaySec,
          random_seed: trafficConfig?.random_seed,
          traffic_config: trafficConfig,
        })
      );
      void loadRouteComparison(preemptionEnabled);
    },
    [loadRouteComparison, runAction]
  );

  const pauseSimulation = useCallback(() => runAction(() => api.pauseSimulation()), [runAction]);
  const resumeSimulation = useCallback(() => runAction(() => api.resumeSimulation()), [runAction]);
  const stopSimulation = useCallback(() => runAction(() => api.stopSimulation()), [runAction]);
  const resetSimulation = useCallback(() => runAction(() => api.resetSimulation()), [runAction]);
  const stepSimulation = useCallback(() => runAction(() => api.stepSimulation()), [runAction]);

  const togglePreemption = useCallback(
    async (enabled: boolean) => {
      await runAction(() => api.setPreemption(enabled));
      void loadRouteComparison(enabled);
    },
    [loadRouteComparison, runAction]
  );

  const changeSpeed = useCallback(
    async (tickDelaySec: number) => {
      try {
        const res = await api.setSpeed(tickDelaySec);
        setSnapshot(res.snapshot);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Failed to update speed.');
      }
    },
    []
  );

  const changeAlertRadius = useCallback(
    async (radiusMeters: number) => {
      try {
        const res = await api.setAlertRadius(radiusMeters);
        setSnapshot(res.snapshot);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Failed to update alert radius.');
      }
    },
    []
  );

  const dispatchAmbulance = useCallback(
    (routeId: string) => runAction(() => api.dispatchAmbulance(routeId)),
    [runAction]
  );

  const fetchOsmNetwork = useCallback(async () => {
    setIsBusy(true);
    setActionError(null);
    setOsmStatusMessage('Querying OpenStreetMap Overpass API...');
    try {
      const res = await api.fetchOsmNetwork();
      setOsmStatusMessage(res.message);
      const net = await api.getNetwork();
      if (!unmountedRef.current) {
        setNetwork(net);
      }
    } catch (err) {
      setOsmStatusMessage(
        err instanceof Error ? `OSM fetch failed: ${err.message}` : 'OSM fetch failed.'
      );
    } finally {
      setIsBusy(false);
    }
  }, []);

  const generateRandomEmergency = useCallback(
    async (seed?: number) => {
      setIsBusy(true);
      setActionError(null);
      try {
        await api.generateRandomEmergency(seed, snapshot?.active_emergency?.emergency_edge_id);
        const st = await api.getState();
        if (!unmountedRef.current) {
          setSnapshot(st);
        }
      } catch (err) {
        setActionError(
          err instanceof Error ? err.message : 'Failed to generate random emergency route.'
        );
      } finally {
        setIsBusy(false);
      }
    },
    [snapshot?.active_emergency?.emergency_edge_id]
  );

  return {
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
    refreshHealth,
    fetchOsmNetwork,
    generateRandomEmergency,
    loadRouteComparison,
    startSimulation,
    pauseSimulation,
    resumeSimulation,
    stopSimulation,
    resetSimulation,
    stepSimulation,
    togglePreemption,
    changeSpeed,
    changeAlertRadius,
    dispatchAmbulance,
    clearError: () => setActionError(null),
  };
}
