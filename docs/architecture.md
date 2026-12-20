# Architecture Overview — Ambulance Green Corridor

## Data Flow

1. **Network Layer (`simulation/`)**:
   - `corridor.nod.xml`, `corridor.edg.xml`, and `corridor.typ.xml` define a georeferenced 4-intersection urban arterial corridor (`W0 -> J1 -> J2 -> J3 -> J4 -> E0`) with north and south parallel bypass streets (`N0..N5`, `S0..S5`) and signalized cross streets.
   - `netconvert --proj.utm true` compiles them into `simulation/networks/corridor.net.xml` (UTM Zone 43N, ~2.18 km × 576 m).

2. **Simulation Engine (`backend/app/simulation/`)**:
   - `network_loader.py` parses `corridor.net.xml` and projects UTM coordinates to WGS84 latitude/longitude using exact Snyder inverse Transverse Mercator equations so the Leaflet map displays the real compiled topology immediately upon backend startup.
   - `preemption.py` implements a per-signal state machine driven by `traci.vehicle.getNextTLS()` and `traci.trafficlight.getControlledLinks()`:
     - `NORMAL`: baseline static SUMO program (`programID="0"`).
     - `TRANSITION`: conflicting green movements switch to yellow clearance (`all_red_clearance_sec`).
     - `PREEMPTED`: ambulance approach direction holds green (`G`) while conflicting cross-streets hold red (`r`).
     - `RECOVERY`: after ambulance clearance + `hold_buffer_sec`, baseline timing is safely restored.
   - `engine.py` manages the SUMO subprocess via TraCI, computes real vehicle positions via `traci.simulation.convertGeo`, tracks ambulance ETA/stops/stopped-time, aggregates per-intersection queue lengths, and emits control-room events.

3. **Routing (`backend/app/routing/corridor_router.py`)**:
   - Builds a directed weighted graph directly from the parsed SUMO road network.
   - Runs Dijkstra shortest-time search to compare the primary arterial against north and south bypass routes.

4. **Backend Transport (`backend/app/api/`, `backend/app/services/`)**:
   - FastAPI serves REST control endpoints and broadcasts each step's `SimulationSnapshot` over `/ws/simulation`.
   - Stepping executes off the event loop via `asyncio.to_thread` so API requests stay responsive.

5. **Frontend Dashboard (`frontend/src/`)**:
   - Connects via Vite dev proxy (or explicit `VITE_API_BASE_URL` / `VITE_WS_BASE_URL`).
   - Renders zero synthetic mock telemetry: KPIs, charts, and vehicle markers update solely from live FastAPI/SUMO snapshots.
   - Displays honest offline/degraded banners when the backend or SUMO is unavailable.
