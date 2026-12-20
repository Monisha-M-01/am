# AMBULANCE GREEN CORRIDOR

**Emergency Vehicle Priority and Traffic Simulation System**

A full-stack emergency-response command centre and traffic-signal preemption simulator built with **React + TypeScript + Vite**, **FastAPI**, **Eclipse SUMO + TraCI**, **Leaflet + OpenStreetMap**, **Recharts**, and **WebSockets**.

> **Safety Notice:** This system is strictly a **local software simulation**. All ambulance depots, traffic-signal overrides, and nearby-driver alerts are simulated inside Eclipse SUMO. It does **not** connect to real traffic signal controllers, hospital dispatch systems, SMS/WhatsApp gateways, or government infrastructure.

---

## Core Capabilities

- **Dynamic Bengaluru Road Network:** Uses cached OpenStreetMap road geometry compiled into Eclipse SUMO (`bengaluru.net.xml`: 3,741 directed edges, 1,646 junctions, 101 SUMO `<tlLogic>` controllers resolved from 137 signalized junctions, and 27 cached OSM hospitals).
- **Multi-Depot Sequential Two-Journey Missions:**
  1. **Leg 1 (`Depot → Accident`):** Selects the available ambulance from 6 geographically distributed simulated depots (`DEP-N`, `DEP-S`, `DEP-W`, `DEP-E`, `DEP-C`, `DEP-SE`) with the **shortest connected road-network distance**.
  2. **Victim Pickup:** Halts the ambulance on the accident road edge in SUMO for the configured `PICKUP_DURATION_SEC` (default `8.0s`) before Leg 2 begins.
  3. **Leg 2 (`Accident → Hospital`):** Routes to the nearest reachable hospital by **road-network travel time** along actual SUMO edges and transitions the ambulance to `returning` after arrival.
- **Safety-Verified 8-State Signal Preemption:** TraCI state machine enforcing `NORMAL → PREEMPTION_REQUESTED → YELLOW_TRANSITION → ALL_RED_CLEARANCE → EMERGENCY_GREEN → AMBULANCE_CLEARED → RESTORING_NORMAL → NORMAL_RESTORED` with pedestrian clearance timing and automatic restoration.
- **Paired A/B Comparison & Exports:** Independently executes Normal vs. Green Corridor SUMO runs across shared seeds and exports CSV/JSON reports.
- **Simulated V2X Nearby-Driver Alerts:** Flags simulated vehicles within a configurable proximity radius (no real messages sent).
- **Live Command-Centre Dashboard:** Light-themed Leaflet + OpenStreetMap interface synchronized in real time via WebSockets, showing only the active route leg, moving vehicle markers, signal states, fleet availability, and a 7-stage mission-progress timeline.

---

## Prerequisites (Windows)

- **Python 3.10+** (verified with Python 3.14)
- **Node.js 18+** and **npm** (verified with Node v25 / npm 11)
- **Eclipse SUMO 1.20+** installed (default path `C:\Program Files\SUMO` with `SUMO_HOME` set)

---

## Quick Start (Windows)

1. **First-time setup** (creates `.env`, `.venv`, installs Python & frontend dependencies):
   ```powershell
   & ".\setup.bat"
   ```
2. **Launch backend and frontend together**:
   ```powershell
   & ".\start_all.bat"
   ```
   Or run them in separate terminals:
   ```powershell
   & ".\start_backend.bat"
   & ".\start_frontend.bat"
   ```
3. **Open the dashboard**:
   - Dashboard UI: http://127.0.0.1:5173
   - Interactive Docs (Swagger): http://127.0.0.1:8000/docs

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

To rebuild the demo corridor network (`simulation/networks/corridor.net.xml`):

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

Use **Generate Random Emergency** to spawn a new dynamic two-leg Bengaluru incident, and use the **Green Corridor: ON / OFF** toggle or **Compare Both Scenarios** to evaluate simulated travel times, stops, and junction delays under real SUMO output.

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
