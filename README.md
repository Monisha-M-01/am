# AMBULANCE GREEN CORRIDOR

**Emergency Vehicle Priority and Traffic Simulation System**

A full-stack traffic-control dashboard and emergency vehicle signal preemption simulator built with **React + TypeScript + Vite**, **FastAPI**, **Eclipse SUMO + TraCI**, **Leaflet + OpenStreetMap**, **Recharts**, and **WebSockets**.

> **Safety Notice:** This system is strictly a **local software simulation**. It does **not** connect to real traffic signal controllers, emergency dispatch systems, or government infrastructure.

---

## Project Structure

```text
AMBU1/
├── frontend/
│   └── src/
│       ├── components/     # Header, ControlBar, KPI strip, AmbulancePanel, SignalMatrix, RouteComparison, EventLog
│       ├── pages/          # DashboardPage
│       ├── map/            # Leaflet + OpenStreetMap corridor map (real SUMO geometry & live vehicles)
│       ├── charts/         # Recharts live speed, queue, and delay charts
│       ├── services/       # Typed REST API client & WebSocket URL helper
│       ├── hooks/          # useSimulationStream (REST hydration + WS auto-reconnect)
│       ├── types/          # TypeScript models matching FastAPI schemas
│       └── styles/         # Dark traffic-control design tokens & layout CSS
├── backend/
│   └── app/
│       ├── api/            # FastAPI REST endpoints & /ws/simulation WebSocket stream
│       ├── models/         # Pydantic telemetry, health, scenario, and routing schemas
│       ├── services/       # SimulationService & WebSocketManager
│       ├── simulation/     # SUMO network loader, TraCI preemption controller, live engine
│       ├── routing/        # Dijkstra emergency corridor & bypass router
│       └── core/           # Typed .env settings, SUMO_HOME resolver, logging
├── simulation/
│   ├── networks/           # corridor.nod.xml, corridor.edg.xml, corridor.typ.xml, compiled corridor.net.xml
│   ├── routes/             # baseline_demand.rou.xml, heavy_demand.rou.xml
│   ├── signals/            # corridor.tll.xml, signal_config.json
│   └── scenarios/          # .sumocfg scenarios & scenarios.json catalog
├── tests/                  # Pytest unit & API integration tests
├── docs/                   # Architecture documentation
├── requirements.txt
├── pyproject.toml
├── .env.example
├── .gitignore
├── setup.bat
├── start_backend.bat
├── start_frontend.bat
└── start_all.bat
```

---

## Prerequisites (Windows)

- **Python 3.10+** (verified with Python 3.14)
- **Node.js 18+** and **npm** (verified with Node v25 / npm 11)
- **Eclipse SUMO 1.20+** installed (default path `C:\Program Files\SUMO` with `SUMO_HOME` set)

---

## Quick Start (Windows)

1. **First-time setup** (creates `.env`, `.venv`, installs Python & frontend dependencies):
   ```bat
   setup.bat
   ```
2. **Launch backend and frontend together**:
   ```bat
   start_all.bat
   ```
   Or run them in separate terminals:
   ```bat
   start_backend.bat
   start_frontend.bat
   ```
3. **Open the dashboard**:
   - Dashboard UI: http://127.0.0.1:5173
   - Backend API docs (Swagger): http://127.0.0.1:8000/docs
   - Health check: http://127.0.0.1:8000/api/health

---

## Manual Setup

```powershell
copy .env.example .env
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

cd frontend
npm install
npm run build
```

To rebuild the compiled Eclipse SUMO network (`simulation/networks/corridor.net.xml`):

```powershell
netconvert `
  --node-files="simulation\networks\corridor.nod.xml" `
  --edge-files="simulation\networks\corridor.edg.xml" `
  --type-files="simulation\networks\corridor.typ.xml" `
  --output-file="simulation\networks\corridor.net.xml" `
  --proj.utm true --tls.guess.joining true --tls.default-type static `
  --no-turnarounds true --junctions.join true
```

---

## Included Scenarios

| Scenario ID | Demand | Ambulances | Default Preemption |
| --- | --- | --- | --- |
| `city_corridor_green_wave` | Moderate | `AMB-01` | ON |
| `city_corridor_baseline` | Moderate | `AMB-01` | OFF |
| `city_corridor_heavy_congestion` | Heavy rush hour | `AMB-01`, `AMB-02` | ON |

Use the **Green Corridor: ON / OFF** toggle before or during a run to compare ambulance travel times, stops, and cross-street queues under real TraCI signal preemption.

---

## Key API Endpoints

- `GET /api/health` — Backend, SUMO binary, TraCI, network, and WebSocket readiness.
- `GET /api/scenarios` — Scenario catalog from `simulation/scenarios/scenarios.json`.
- `GET /api/network` — Georeferenced road edges and signalized intersections (`J1`–`J4`).
- `GET /api/routing/compare` — Dijkstra shortest-time comparison (arterial vs north/south bypass).
- `GET /api/simulation/state` — Current `SimulationSnapshot`.
- `POST /api/simulation/start` / `pause` / `resume` / `step` / `stop`
- `POST /api/simulation/preemption` — Live preemption toggle.
- `POST /api/simulation/speed` — Simulation tick delay (`0.05`–`2.0` s).
- `POST /api/simulation/dispatch` — Inject an extra emergency ambulance into the active run.
- `WS /ws/simulation` — Real-time telemetry stream pushed on every SUMO step.

---

## Running Tests

```powershell
.venv\Scripts\pytest
```

For frontend typechecking and production build:

```powershell
cd frontend
npm run typecheck
npm run build
```
