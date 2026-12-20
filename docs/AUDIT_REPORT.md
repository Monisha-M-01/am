# Technical Audit Report — Ambulance Green Corridor

**Audit Date:** 2026-12-20  
**Scope:** Full-stack verification of `c:\Users\Monisha M\Downloads\AMBU1` (Eclipse SUMO + TraCI, FastAPI, WebSockets, React + TypeScript + Vite, Leaflet + OpenStreetMap, Recharts).  
**Safety Statement:** This project is strictly a **local software simulation**. It does **not** connect to real traffic signal controllers, SMS/WhatsApp providers, or government systems.

---

## 1. Bugs Found & Fixed During Audit

| # | Severity | Component | Root Cause & Fix |
| --- | --- | --- | --- |
| 1 | **Critical** | `simulation/routes/*.rou.xml` & `.sumocfg` | `<vehicle id="AMB-01" depart="18"/>` was placed **after** `<flow begin="0" end="600"/>` elements in `baseline_demand.rou.xml` and `heavy_demand.rou.xml`, delaying departure past the scenario window so `AMB-01` remained `scheduled`. **Fix:** Extracted ambulances into dedicated `baseline_ambulances.rou.xml` and `heavy_ambulances.rou.xml` route files loaded via comma-separated `<route-files>`. Verified live preemption now fires on `city_corridor_green_wave.sumocfg`. |
| 2 | **Medium** | `backend/app/simulation/preemption.py` | In `PREEMPTION_REQUESTED`, if the requesting ambulance rerouted away or disappeared before `min_green_sec` finished, the controller still ran yellow → all-red → emergency green. **Fix:** Cancels immediately to `NORMAL` with `abort_reason = "ambulance_rerouted_or_cleared"` without disrupting cross-street traffic. |
| 3 | **Medium** | `backend/app/simulation/preemption.py` | When an ambulance approached a junction whose direction was **already green** and all conflicting links were red, the FSM forced an unnecessary `ALL_RED_CLEARANCE` flash in front of the ambulance. **Fix:** Checks that all priority links are `G/g` and all conflicting links are `r/R`, and holds `EMERGENCY_GREEN` directly in that case. |
| 4 | **Low** | `backend/app/simulation/preemption.py` | When two ambulances approached close together along the same compatible direction, clearing the first exited `EMERGENCY_GREEN` before the trailing ambulance arrived. **Fix:** Seamlessly extends `EMERGENCY_GREEN` (still strictly bounded by `max_priority_duration_sec`) for compatible trailing emergency units. |

---

## 2. Project Architecture

```text
React + TS + Vite Frontend (127.0.0.1:5173)
  ├── Leaflet + OpenStreetMap Map (network, congestion, route, halos, vehicles, alert zone)
  ├── ITMC Status Cards, Individual J1-J5 Signal Cards, Driver Alert Panel & Toast
  ├── Recharts Live Speed/Queue Charts & Paired A/B Comparison Charts
  └── REST client + WebSocket stream (/ws/simulation) with auto-reconnect
              ▲
              │ REST (JSON/CSV) + WebSocket snapshots
              ▼
FastAPI Backend (127.0.0.1:8000)
  ├── api/routes.py + api/websocket.py
  ├── services/simulation_service.py (async loop via asyncio.to_thread + WS fan-out)
  ├── routing/corridor_router.py (Dijkstra shortest-time arterial vs bypass router)
  ├── simulation/network_loader.py (SUMO .net.xml parser + WGS84 UTM inverse projection)
  ├── simulation/osm_loader.py (optional Overpass API fetcher + fallback labeling)
  ├── simulation/traffic_generator.py (deterministic seeded .rou.xml + .sumocfg builder)
  ├── simulation/preemption.py (8-state safety-verified TraCI FSM + audit log)
  ├── simulation/benchmark.py (independent paired A/B SUMO multi-seed runner + CSV/JSON)
  └── simulation/engine.py (TraCI lifecycle, convertGeo, congestion, simulated driver alerts)
              ▲
              │ Python TraCI (local subprocess only)
              ▼
Eclipse SUMO 1.29.0 (sumo.exe)
  └── 5-junction arterial corridor (W0 → J1 → J2 → J3 → J4 → J5 → E0)
```

---

## 3. Installation & Startup (Windows)

### Prerequisites
- Python 3.10+ (tested on Python 3.14.4)
- Node.js 18+ & npm (tested on Node v25.9.0 / npm 11.12.1)
- Eclipse SUMO 1.20+ (tested on SUMO 1.29.0 at `C:\Program Files\SUMO` with `SUMO_HOME` set)

### Setup & Launch
```bat
setup.bat          :: Creates .env, .venv, installs requirements.txt & frontend npm deps
start_all.bat      :: Launches FastAPI backend (8000) and Vite frontend (5173)
```
Individual launchers: `start_backend.bat`, `start_frontend.bat`.

---

## 4. SUMO Scenario Setup

- **Network (`simulation/networks/corridor.net.xml`):** Compiled via `netconvert --proj.utm true` (UTM Zone 43N, `origBoundary="77.590000,12.969000,77.610400,12.974000"`). Contains **64 directed non-internal edges**, **21 junctions**, and **5 signalized intersections** (`J1`–`J5`):
  - `J1` Civic Plaza, `J2` Central Market, `J3` Metro Hub, `J4` University Gate, `J5` Hospital Avenue.
- **Scenarios (`simulation/scenarios/`):**
  - `city_corridor_green_wave.sumocfg` (moderate demand, `AMB-01` at `t=18s`, preemption ON)
  - `city_corridor_baseline.sumocfg` (identical moderate demand, `AMB-01` at `t=18s`, preemption OFF)
  - `city_corridor_heavy_congestion.sumocfg` (rush-hour demand, `AMB-01` at `t=20s` + `AMB-02` at `t=85s`, preemption ON)
- **Corridor Config (`simulation/networks/corridor_config.json`):** Demo area bounding box, origin/hospital landmarks, Overpass API settings, and congestion thresholds.

---

## 5. Signal-Control Algorithm (8-State FSM)

```text
NORMAL
  └─► PREEMPTION_REQUESTED  (ambulance within 300 m; respects min_green_sec = 6s)
        ├─► [already green & conflicts red] ─► EMERGENCY_GREEN
        ├─► [rerouted/absent before transition] ─► NORMAL (cancelled cleanly)
        └─► YELLOW_TRANSITION  (3s yellow on conflicting greens)
              └─► ALL_RED_CLEARANCE  (max(all_red=2s, ped_clearance=3s) all-red)
                    └─► EMERGENCY_GREEN  (holds priority green; extends for compatible trailing unit)
                          └─► AMBULANCE_CLEARED  (crossing detected; 3s safety buffer)
                                └─► RESTORING_NORMAL  (3s exit yellow → 2s all-red → setProgram("0"))
                                      └─► NORMAL_RESTORED  (audit record finalized, 1 tick)
                                            └─► NORMAL
```

Safety cap: `max_priority_duration_sec = 45s` forces safe restoration if an ambulance stalls or stops inside the approach zone.

---

## 6. API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health`, `/health` | Backend, SUMO binary, TraCI, network, and WS status |
| `GET` | `/api/scenarios` | Scenario catalog |
| `GET` | `/api/network` | Georeferenced edges, junctions, landmarks, source flags |
| `POST` | `/api/network/fetch-osm` | Attempt Overpass API OSM geometry download (honest fallback) |
| `GET` | `/api/routing/compare` | Dijkstra arterial vs north/south bypass comparison |
| `GET` | `/api/simulation/state` | Full live `SimulationSnapshot` |
| `GET` | `/api/simulation/vehicles` | Live simulated vehicle coordinates & speeds |
| `GET` | `/api/simulation/signals` | Live J1–J5 phases, modes, remaining times, queues |
| `GET` | `/api/simulation/congestion` | Edge-level low/moderate/heavy congestion |
| `GET` | `/api/simulation/preemption-logs` | Structured audit records for every preemption cycle |
| `GET` | `/api/simulation/driver-alerts` | Simulated V2X nearby-driver alert history |
| `POST` | `/api/simulation/start` | Start preset or custom-generated SUMO run |
| `POST` | `/api/simulation/pause` / `/resume` / `/step` | Lifecycle & single-step controls |
| `POST` | `/api/simulation/stop` / `/reset` | Stop SUMO subprocess & clear telemetry |
| `POST` | `/api/simulation/preemption` | Live preemption toggle |
| `POST` | `/api/simulation/speed` | Simulation tick delay (`0.05–2.0s`) |
| `POST` | `/api/simulation/alert-radius` | Nearby simulated driver alert radius (`30–500m`) |
| `POST` | `/api/simulation/dispatch` | Inject additional ambulance onto a route |
| `POST` | `/api/comparison/run` | Run independent paired Normal vs Green Corridor SUMO seeds |
| `GET` | `/api/comparison/latest` | Retrieve latest comparison report (`404` if none run) |
| `GET` | `/api/comparison/export?format=csv\|json` | Export paired comparison report |
| `GET` | `/api/metrics/history` | Time-series metrics history |
| `WS` | `/ws/simulation` | Real-time snapshot streaming |

---

## 7. Simulation Assumptions

- Generated test corridor is modeled with uniform ~369 m spacing between `J1`–`J5` and symmetric 16-link, 4-phase static baseline signal programs (42s green, 3s yellow).
- Congestion classification uses speed ratio (`mean_speed / posted_speed`) and halting vehicle count thresholds from `corridor_config.json`.
- Ambulance ETA during live stepping uses remaining route distance divided by `max(current_speed, fallback_speed)`.
- Nearby-driver alerts model ideal local Euclidean proximity within `driver_alert_radius_meters` with a 30s cooldown per `(ambulance_id, vehicle_id)` pair; wireless packet loss, human reaction time, and lane-yielding compliance are not modeled.

---

## 8. Executed Verification Results

### A. Automated Backend & Live SUMO/TraCI Suite (`.venv\Scripts\pytest.exe`)
- **Result:** `14 passed, 2 warnings in 19.81s` (exit code `0`)
- Verified tests:
  - `test_api.py`: health, metadata, 5 signals, routing, vehicles, signals, congestion, preemption-logs, driver-alerts, alert-radius, reset, WebSocket initial snapshot & ping.
  - `test_network_and_routing.py`: compiled 5-junction network parsing, UTM→WGS84 bounds, honest `generated_test_network` / `signals_verified=False` flags, Dijkstra arterial vs bypasses.
  - `test_preemption.py`: exact 8-state sequence, zero green→green jump invariant, min-green hold, yellow, all-red + pedestrian clearance, full audit log timestamps, max-priority timeout abort.
  - `test_edge_cases.py`: already-green direct hold, two compatible ambulances extending green, ambulance stopped before junction safety timeout, reroute/abandon cancellation, unexpected SUMO disconnect error handling, pause/resume/reset during active live SUMO emergency phase.
  - `test_sumo_integration.py`: live 5-junction run where `AMB-01` traversed, preempted, logged, cleared, and restored all 5 junctions (`J1`–`J5`), generated simulated driver alerts, and arrived at destination.
  - `test_comparison.py`: 4 independent paired SUMO runs across seeds `101` and `202`, verified identical seeds/inputs, exact percentage reduction formula math, per-junction `J1`–`J5` metrics, `404` before run, CSV & JSON exports.

### B. Live FastAPI Server HTTP Probe (`uvicorn` on `127.0.0.1:8011`)
- `GET /api/health` → `200 OK` (`status=ok`, `sumo_available=True`, `traci_available=True`, `network_loaded=True`)
- `GET /api/network` → `200 OK` (`64 edges, 5 signals, verified=False`)
- `POST /api/simulation/start` (`city_corridor_green_wave`) → `200 OK` (`running`)
- `GET /api/simulation/vehicles` → `200 OK` (`17.0s, 3 vehicles`)
- `GET /api/simulation/signals` → `200 OK` (all 5 signals `J1`–`J5` reporting live `mode`, `display_color`, `phase_remaining_sec=25.0`)
- `POST /api/simulation/reset` → `200 OK` (`idle`)

### C. Frontend Typecheck & Production Build (`frontend/`)
- `npm run typecheck` (`tsc --noEmit`) → **0 errors**
- `npm run build` (`vite build`) → **0 errors** (`dist/assets/index-DhtoxcJ0.js` 804.62 kB, `dist/assets/index-U_OdeyDH.css` 39.58 kB)

*(Warnings noted: npm deprecation notice for Recharts 2.x; Starlette `httpx2` and pytest-asyncio Python 3.16 deprecation warnings.)*

---

## 9. Known Limitations (Honest Disclosure)

1. **No Live Visual Browser Inspection Performed:** While TypeScript compilation, Vite bundling, FastAPI HTTP/WS endpoints, and live SUMO/TraCI runs were executed directly, interactive rendering of external CARTO/OpenStreetMap map tiles inside a live browser was not executed inside the offline sandbox.
2. **Generated Test Network Active by Default:** External Overpass API requests cannot run inside the offline sandbox; real OSM geometry can be fetched outside the sandbox via the **Fetch OSM** button (`POST /api/network/fetch-osm`), though traffic demand and signal timing remain simulated.
3. **Pedestrian Demand Not Explicitly Spawned:** Pedestrian clearance duration is enforced in the 8-state FSM, but the demo corridor does not include explicit sidewalk/crosswalk pedestrian flows.
4. **No Real-World Hardware/V2X Integration:** All vehicle alerts, signal overrides, and benchmark results are strictly simulated software outputs.
