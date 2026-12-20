# Ambulance Depot & Dispatch Diagnostic Audit

> **Disclaimer:** All depots are **SIMULATED staging positions** snapped to real cached
> Bengaluru OpenStreetMap road edges. They do not represent actual ambulance stations.

**Loaded Network:** `bengaluru.net.xml` (3741 edges, 101 SUMO traffic lights, 27 OSM hospitals, 6 simulated depots)

## 1. Simulated Depot Registry

| Depot ID | Ambulance ID | Name | Latitude | Longitude | Snapped SUMO Edge ID |
| --- | --- | --- | --- | --- | --- |
| `DEP-N` | `AMB-N` | Simulated Depot · North (Shivajinagar / Queens Rd) | `12.989340` | `77.608957` | `-36913445#1` |
| `DEP-S` | `AMB-S` | Simulated Depot · South (Shantinagar / Langford) | `12.959234` | `77.604011` | `781182578` |
| `DEP-W` | `AMB-W` | Simulated Depot · West (Vasanth / Kasturba Rd) | `12.974765` | `77.591794` | `1422250269` |
| `DEP-E` | `AMB-E` | Simulated Depot · East (Indiranagar / Old Airport Rd) | `12.976466` | `77.626671` | `638541497#12` |
| `DEP-C` | `AMB-C` | Simulated Depot · Central (MG Road / Residency) | `12.974589` | `77.610085` | `544759837#1` |
| `DEP-SE` | `AMB-SE` | Simulated Depot · Southeast (Domlur / EGL) | `12.957964` | `77.621117` | `27946101` |

## 2. Pairwise Distance Matrix Between Depots (km)

| | `DEP-N` | `DEP-S` | `DEP-W` | `DEP-E` | `DEP-C` | `DEP-SE` |
| --- | --- | --- | --- | --- | --- | --- |
| **`DEP-N`** | — | 3.39 km | 2.47 km | 2.39 km | 1.64 km | 3.73 km |
| **`DEP-S`** | 3.39 km | — | 2.18 km | 3.11 km | 1.83 km | 1.86 km |
| **`DEP-W`** | 2.47 km | 2.18 km | — | 3.78 km | 1.98 km | 3.69 km |
| **`DEP-E`** | 2.39 km | 3.11 km | 3.78 km | — | 1.81 km | 2.14 km |
| **`DEP-C`** | 1.64 km | 1.83 km | 1.98 km | 1.81 km | — | 2.20 km |
| **`DEP-SE`** | 3.73 km | 1.86 km | 3.69 km | 2.14 km | 2.20 km | — |

## 3. Ten Generated Emergency Scenarios (Actual Dijkstra Output)

**Dispatch distribution across 10 scenarios:** `AMB-C`: 5, `AMB-S`: 4, `AMB-W`: 1

### Scenario 1: `EMG-1101` (Seed `1101`)
- **Emergency Location:** `603115724#0` (12.976588, 77.616722)
- **Selected Ambulance:** `AMB-C` from `DEP-C`
- **Selection Reason:** Selected AMB-C (DEP-C): shortest connected road-network distance of 1.44 km (ETA ~68.2s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Nikad Ortho Centre (Leg 2: 493 m, Return to `DEP-C`: 2165 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-C` | `AMB-C` | True | 1444 m | 68.2 s | **YES** |
| `DEP-E` | `AMB-E` | True | 1699 m | 107.1 s | no |
| `DEP-SE` | `AMB-SE` | True | 2535 m | 129.1 s | no |
| `DEP-N` | `AMB-N` | True | 2542 m | 86.7 s | no |
| `DEP-S` | `AMB-S` | True | 2914 m | 223.9 s | no |
| `DEP-W` | `AMB-W` | True | 3561 m | 189.7 s | no |

### Scenario 2: `EMG-2202` (Seed `2202`)
- **Emergency Location:** `72099280#2` (12.980286, 77.612079)
- **Selected Ambulance:** `AMB-C` from `DEP-C`
- **Selection Reason:** Selected AMB-C (DEP-C): shortest connected road-network distance of 1.53 km (ETA ~69.6s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Manjushree Speciality Hospital (Leg 2: 481 m, Return to `DEP-C`: 1564 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-C` | `AMB-C` | True | 1532 m | 69.6 s | **YES** |
| `DEP-N` | `AMB-N` | True | 1842 m | 60.0 s | no |
| `DEP-E` | `AMB-E` | True | 1957 m | 95.2 s | no |
| `DEP-SE` | `AMB-SE` | True | 3242 m | 153.5 s | no |
| `DEP-S` | `AMB-S` | True | 3350 m | 231.1 s | no |
| `DEP-W` | `AMB-W` | True | 3649 m | 191.1 s | no |

### Scenario 3: `EMG-3303` (Seed `3303`)
- **Emergency Location:** `-1222161152` (12.963355, 77.593611)
- **Selected Ambulance:** `AMB-W` from `DEP-W`
- **Selection Reason:** Selected AMB-W (DEP-W): shortest connected road-network distance of 1.79 km (ETA ~216.8s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** HCG Cancer Hospital (Leg 2: 563 m, Return to `DEP-W`: 3197 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-W` | `AMB-W` | True | 1786 m | 216.8 s | **YES** |
| `DEP-S` | `AMB-S` | True | 2156 m | 165.4 s | no |
| `DEP-C` | `AMB-C` | True | 2706 m | 209.0 s | no |
| `DEP-SE` | `AMB-SE` | True | 3666 m | 222.5 s | no |
| `DEP-N` | `AMB-N` | True | 4520 m | 269.4 s | no |
| `DEP-E` | `AMB-E` | True | 5155 m | 318.5 s | no |

### Scenario 4: `EMG-4404` (Seed `4404`)
- **Emergency Location:** `-23030050` (12.962160, 77.598184)
- **Selected Ambulance:** `AMB-S` from `DEP-S`
- **Selection Reason:** Selected AMB-S (DEP-S): shortest connected road-network distance of 0.92 km (ETA ~79.2s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** HCG Cancer Hospital (Leg 2: 739 m, Return to `DEP-S`: 1688 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-S` | `AMB-S` | True | 915 m | 79.2 s | **YES** |
| `DEP-W` | `AMB-W` | True | 2191 m | 256.4 s | no |
| `DEP-C` | `AMB-C` | True | 2328 m | 186.0 s | no |
| `DEP-SE` | `AMB-SE` | True | 3287 m | 199.4 s | no |
| `DEP-N` | `AMB-N` | True | 4141 m | 246.3 s | no |
| `DEP-E` | `AMB-E` | True | 4777 m | 295.5 s | no |

### Scenario 5: `EMG-5505` (Seed `5505`)
- **Emergency Location:** `-175392012#3` (12.958897, 77.592653)
- **Selected Ambulance:** `AMB-S` from `DEP-S`
- **Selection Reason:** Selected AMB-S (DEP-S): shortest connected road-network distance of 1.75 km (ETA ~162.3s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Phoenix Hospital, Bengaluru Urban (Leg 2: 460 m, Return to `DEP-S`: 1854 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-S` | `AMB-S` | True | 1749 m | 162.3 s | **YES** |
| `DEP-W` | `AMB-W` | True | 2501 m | 268.2 s | no |
| `DEP-C` | `AMB-C` | True | 3420 m | 260.4 s | no |
| `DEP-SE` | `AMB-SE` | True | 4380 m | 273.9 s | no |
| `DEP-N` | `AMB-N` | True | 5234 m | 320.8 s | no |
| `DEP-E` | `AMB-E` | True | 5870 m | 369.9 s | no |

### Scenario 6: `EMG-6606` (Seed `6606`)
- **Emergency Location:** `-1379232589#1` (12.962212, 77.596501)
- **Selected Ambulance:** `AMB-S` from `DEP-S`
- **Selection Reason:** Selected AMB-S (DEP-S): shortest connected road-network distance of 1.00 km (ETA ~97.8s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** HCG Cancer Hospital (Leg 2: 501 m, Return to `DEP-S`: 1688 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-S` | `AMB-S` | True | 1000 m | 97.8 s | **YES** |
| `DEP-W` | `AMB-W` | True | 2275 m | 275.0 s | no |
| `DEP-C` | `AMB-C` | True | 2412 m | 204.6 s | no |
| `DEP-SE` | `AMB-SE` | True | 3372 m | 218.0 s | no |
| `DEP-N` | `AMB-N` | True | 4226 m | 264.9 s | no |
| `DEP-E` | `AMB-E` | True | 4861 m | 314.1 s | no |

### Scenario 7: `EMG-7707` (Seed `7707`)
- **Emergency Location:** `36967442#0` (12.974552, 77.614168)
- **Selected Ambulance:** `AMB-C` from `DEP-C`
- **Selection Reason:** Selected AMB-C (DEP-C): shortest connected road-network distance of 1.30 km (ETA ~63.8s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Nikad Ortho Centre (Leg 2: 879 m, Return to `DEP-C`: 2165 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-C` | `AMB-C` | True | 1303 m | 63.8 s | **YES** |
| `DEP-E` | `AMB-E` | True | 2473 m | 124.0 s | no |
| `DEP-N` | `AMB-N` | True | 2575 m | 92.6 s | no |
| `DEP-S` | `AMB-S` | True | 2773 m | 219.6 s | no |
| `DEP-SE` | `AMB-SE` | True | 2839 m | 152.2 s | no |
| `DEP-W` | `AMB-W` | True | 3420 m | 185.4 s | no |

### Scenario 8: `EMG-8808` (Seed `8808`)
- **Emergency Location:** `1066895467#1` (12.973538, 77.597441)
- **Selected Ambulance:** `AMB-C` from `DEP-C`
- **Selection Reason:** Selected AMB-C (DEP-C): shortest connected road-network distance of 2.23 km (ETA ~134.9s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Vydehi Superspeciality Hospital (Leg 2: 1054 m, Return to `DEP-C`: 2729 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-C` | `AMB-C` | True | 2233 m | 134.9 s | **YES** |
| `DEP-W` | `AMB-W` | True | 2498 m | 182.3 s | no |
| `DEP-S` | `AMB-S` | True | 2793 m | 226.9 s | no |
| `DEP-N` | `AMB-N` | True | 3137 m | 161.5 s | no |
| `DEP-SE` | `AMB-SE` | True | 3688 m | 219.2 s | no |
| `DEP-E` | `AMB-E` | True | 4250 m | 226.4 s | no |

### Scenario 9: `EMG-9909` (Seed `9909`)
- **Emergency Location:** `1158621923#4` (12.982899, 77.610627)
- **Selected Ambulance:** `AMB-C` from `DEP-C`
- **Selection Reason:** Selected AMB-C (DEP-C): shortest connected road-network distance of 1.11 km (ETA ~51.7s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Hsis Gosha Hospital (Leg 2: 662 m, Return to `DEP-C`: 2156 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-C` | `AMB-C` | True | 1106 m | 51.7 s | **YES** |
| `DEP-N` | `AMB-N` | True | 1450 m | 47.7 s | no |
| `DEP-E` | `AMB-E` | True | 2318 m | 113.6 s | no |
| `DEP-S` | `AMB-S` | True | 3026 m | 217.2 s | no |
| `DEP-W` | `AMB-W` | True | 3222 m | 173.2 s | no |
| `DEP-SE` | `AMB-SE` | True | 3604 m | 171.9 s | no |

### Scenario 10: `EMG-0101` (Seed `10101`)
- **Emergency Location:** `1168178848#0` (12.967599, 77.602465)
- **Selected Ambulance:** `AMB-S` from `DEP-S`
- **Selection Reason:** Selected AMB-S (DEP-S): shortest connected road-network distance of 1.98 km (ETA ~164.7s) among 6 reachable available ambulance(s).
- **Nearest Reachable Hospital:** Gleneagles Global Hospitals (Leg 2: 790 m, Return to `DEP-S`: 1246 m)

| Depot | Ambulance | Reachable | Road Distance | Road-Network ETA | Selected |
| --- | --- | --- | --- | --- | --- |
| `DEP-S` | `AMB-S` | True | 1981 m | 164.7 s | **YES** |
| `DEP-W` | `AMB-W` | True | 2391 m | 270.5 s | no |
| `DEP-C` | `AMB-C` | True | 2437 m | 201.0 s | no |
| `DEP-SE` | `AMB-SE` | True | 3397 m | 214.5 s | no |
| `DEP-N` | `AMB-N` | True | 4251 m | 261.4 s | no |
| `DEP-E` | `AMB-E` | True | 4886 m | 310.5 s | no |
