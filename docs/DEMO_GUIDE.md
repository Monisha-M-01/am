# Competition Demonstration Guide — 5-Minute Sequence

> **Important Framing:** Open by stating clearly that **Ambulance Green Corridor** is a **local microscopic traffic simulation** built on **Eclipse SUMO + TraCI**. It does **not** connect to real traffic signal controllers, SMS/WhatsApp networks, or government infrastructure.

---

## Pre-Demo Checklist (2 minutes before judges arrive)

1. Run `start_all.bat` from the project root (`c:\Users\Monisha M\Downloads\AMBU1`).
2. Confirm in the top-right header pills:
   - `WS CONNECTED` (green)
   - `SUMO READY` (green)
   - `SIM ONLY` safety badge visible
3. Keep the dashboard open at `http://127.0.0.1:5173`.
4. (Optional) Pre-run one **3 Paired Seeds** benchmark in the Comparison panel *only if* you want results already visible, or run a **1 Paired Seed** live (~10 seconds) in front of the judges for maximum transparency.

---

## 5-Minute Presentation Sequence

### 0:00 – 0:45 | Problem & Safety-First Positioning
- State the problem: urban intersection delay slows emergency ambulances, while naive signal overrides create collision risk.
- Highlight the **explicit honesty badges** on the UI:
  - `SIM ONLY` — zero live traffic controller connection.
  - `Generated Test Network — Simulated Intersections (Not Verified Real-World Signals)` on the Leaflet map.
- Point out the architecture: **Eclipse SUMO + TraCI** drives every vehicle position, queue, congestion color, and signal phase — streamed via **WebSockets** from **FastAPI** to **React + Leaflet + Recharts**.

### 0:45 – 1:45 | Start the 5-Junction Live Simulation (`J1`–`J5`)
- Select **5-Junction Green Corridor Priority (Moderate)** and click **Start SUMO**.
- Point out:
  - The **6 Top Status Cards**: Ambulance Status, Current Speed, Distance to Hospital, ETA, Active Pre-emptions, Cleared Junctions (`X / 5`).
  - The **prominent cyan route line** from **Start (`S` / `W0`)** to **Hospital (`H` / `E0`)** passing through **J1–J5**.
  - **Live congestion colors** (green = low, orange = moderate, red = heavy) computed directly from SUMO edge speed ratios and halting queues.
  - Toggle **Map Layers** (Vehicles, Signals, Traffic Congestion, Route Junctions, Alert Radius Zone) and show **Follow Ambulance** + **OSM Light / Dark Map** toggle.

### 1:45 – 2:45 | Safety-Verified 8-State Pre-emption & Driver Alerts
- Watch the **Junction Signal Control Panel** (`J1`–`J5` individual cards) as `AMB-01` enters the **300 m** approach zone:
  - Amber halo (**awaiting pre-emption**) → `PREEMPTION_REQUESTED` → `YELLOW_TRANSITION` → `ALL_RED_CLEARANCE` (with pedestrian clearance) → emerald halo (**active green corridor**, `EMERGENCY_GREEN`) → `AMBULANCE_CLEARED` → `RESTORING_NORMAL` → `NORMAL_RESTORED`.
  - Emphasize the safety invariant: **conflicting greens never jump directly to green**; minimum green, yellow, all-red + pedestrian clearance, and max-priority timeout are strictly enforced.
- Point out the floating **Simulated V2X Driver Alert toast** and **Nearby Driver Alert History** panel as vehicles enter the configurable radius ring around the ambulance (explicitly noting: *no real SMS or WhatsApp sent*).
- Scroll briefly to the **Safety Pre-emption Audit Log** showing exact timestamps (`Request`, `Yellow / All-Red`, `Green On`, `Cleared`, `Restored`, `Ped Clear`) for each junction `J1`–`J5`.

### 2:45 – 4:15 | Live Paired A/B Comparative Simulation
- Scroll to **Scenario A vs B Comparative Simulation**.
- Explain the experimental rigor:
  - Same road network, same `W0 → E0` ambulance route, same demand, same random seed(s).
  - **Scenario A (`NORMAL TRAFFIC`)** and **Scenario B (`GREEN CORRIDOR`)** run as **independent headless SUMO simulations**.
- Click **COMPARE BOTH SCENARIOS** (use `1` or `3` paired seeds).
- Walk through the **real computed output**:
  - Side-by-side cards: Travel Time, Junction Wait, Complete Stops, Avg Junction Delay.
  - Exact reduction formula shown directly beneath the cards.
  - **Journey-Time Comparison** chart & **Per-Junction Waiting Time & Stops** chart (`J1`–`J5`).
  - Point out **Export CSV** and **Export JSON** buttons for reproducible reporting.
  - Click **REPLAY GREEN CORRIDOR** to prove the live map replays the exact same seed and configuration.

### 4:15 – 5:00 | Verification, Limitations & Q&A
- Mention automated verification (`pytest` suite covering API, WebSocket, 8-state safety invariants, edge cases like rerouting / stopped ambulance / pause-reset / unexpected SUMO disconnect, live 5-junction run, and paired multi-seed benchmark).
- State honest limitations:
  - Built-in corridor is a georeferenced **generated test network** until real OSM road geometry is fetched and calibrated.
  - Pedestrian clearance timing is modeled in the signal plan, but the demo network does not currently include explicit sidewalk/crosswalk pedestrian demand streams.
  - Real-world deployment would require municipal traffic engineering certification, hardware-in-the-loop testing, and vetted V2X communications infrastructure.

---

## Quick Contingency Notes

- **SUMO not detected:** Confirm `SUMO_HOME=C:\Program Files\SUMO` is set in `.env` and restart `start_backend.bat`. The dashboard intentionally displays an explicit setup error instead of faking movement in JavaScript.
- **No internet for map tiles:** The SUMO road geometry, vehicles, signals, congestion overlay, and charts still render accurately over the dark navy canvas even when external OpenStreetMap tile servers are unreachable.
