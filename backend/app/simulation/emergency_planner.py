"""Dynamic Bengaluru 2-leg emergency planner & legal SUMO route generator.

Deployment model (strictly simulated depots snapped to real OSM road edges):
  1. Select a valid random emergency position ON a connected drivable road.
  2. Evaluate turn-legal edge-level Dijkstra travel time from EVERY available
     simulated ambulance depot to the emergency edge.
  3. Dispatch the closest available ambulance from its actual depot (Leg 1).
  4. From the emergency edge, evaluate turn-legal Dijkstra travel time to EVERY
     cached real OSM hospital and pick the nearest reachable hospital (Leg 2).
  5. Combine Leg 1 + Leg 2 into one continuous turn-legal SUMO route and
     extract ordered dynamic traffic signals tagged with their leg.
"""

from __future__ import annotations

import heapq
import math
import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from backend.app.models.simulation import (
    AmbulanceDepotInfo,
    DispatchCandidateETA,
    EmergencyIncident,
    HospitalInfo,
    LatLon,
    RouteSignalStop,
    TrafficGenerationConfig,
)
from backend.app.simulation.network_loader import ParsedNetwork


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


class DynamicEmergencyPlanner:
    """Turn-legal edge-level Dijkstra router for multi-depot 2-leg dispatch."""

    def __init__(self, network: ParsedNetwork) -> None:
        self.network = network
        self._hospital_edges: Dict[str, List[HospitalInfo]] = {}
        for h in network.hospitals:
            if h.snapped_edge_id:
                self._hospital_edges.setdefault(h.snapped_edge_id, []).append(h)

        depot_edges = {d.snapped_edge_id for d in network.depots}

        # Eligible accident edges: connected, realistic urban roads (not depot stubs)
        self._candidate_edges: List[str] = [
            eid
            for eid, edge in network.edges.items()
            if eid in network.edge_connections
            and eid in network.incoming_edge_connections
            and eid not in self._hospital_edges
            and eid not in depot_edges
            and edge.length_m >= 30.0
            and edge.speed_mps >= 8.0
            and edge.geometry
            and any(
                k in edge.road_type
                for k in ("primary", "secondary", "tertiary", "trunk", "arterial", "residential")
            )
            and "_link" not in edge.road_type
        ]
        if not self._candidate_edges:
            self._candidate_edges = [
                eid
                for eid in network.edges
                if eid in network.edge_connections and eid not in depot_edges
            ]

    def build_leg_signals(
        self, edge_ids: List[str], leg_label: str, offset_dist_m: float = 0.0, start_order: int = 1
    ) -> List[RouteSignalStop]:
        """Extract ordered signal-controlled junctions along a single leg's SUMO edges."""
        stops: List[RouteSignalStop] = []
        seen_tls: Set[str] = set()
        cum_dist = offset_dist_m
        for eid in edge_ids:
            e = self.network.edges.get(eid)
            if e is None:
                continue
            cum_dist += e.length_m
            tls_id = self.network.junction_to_tls.get(e.to_node, e.to_node)
            if tls_id in self.network.traffic_lights and tls_id not in seen_tls:
                seen_tls.add(tls_id)
                tl = self.network.traffic_lights[tls_id]
                stops.append(
                    RouteSignalStop(
                        id=tl.id,
                        name=e.name or tl.name,
                        order=start_order + len(stops),
                        lat=tl.lat,
                        lon=tl.lon,
                        distance_from_start_m=round(cum_dist, 1),
                        leg=leg_label,  # type: ignore[arg-type]
                        signal_source="osm_tagged" if tl.signal_verified else "simulated",
                    )
                )
        return stops

    def _edge_geometry(self, edge_ids: List[str]) -> List[LatLon]:
        geom: List[LatLon] = []
        for idx, eid in enumerate(edge_ids):
            e = self.network.edges[eid]
            if idx == 0:
                geom.extend(e.geometry)
            else:
                geom.extend(e.geometry[1:] if len(e.geometry) > 1 else e.geometry)
        return geom

    def shortest_edge_path(
        self, start_edge_id: str, target_edge_id: str
    ) -> Optional[Tuple[List[str], float, float]]:
        """Turn-legal edge-level Dijkstra from start_edge_id to target_edge_id."""
        start_edge = self.network.edges.get(start_edge_id)
        if start_edge is None or target_edge_id not in self.network.edges:
            return None
        if start_edge_id == target_edge_id:
            return ([start_edge_id], start_edge.length_m, start_edge.length_m / max(start_edge.speed_mps, 5.0))

        pq: List[Tuple[float, float, str, List[str]]] = [
            (0.0, start_edge.length_m, start_edge_id, [start_edge_id])
        ]
        best_cost: Dict[str, float] = {start_edge_id: 0.0}

        while pq:
            cost, dist_m, cur_eid, path = heapq.heappop(pq)
            if cost > best_cost.get(cur_eid, float("inf")) + 1e-6:
                continue
            if cur_eid == target_edge_id:
                return (path, dist_m, cost)

            for nxt_eid in self.network.edge_connections.get(cur_eid, []):
                nxt = self.network.edges.get(nxt_eid)
                if nxt is None:
                    continue
                eff_spd = max(nxt.speed_mps, 5.0) * (1.2 if nxt.is_corridor else 1.0)
                turn_penalty = (
                    2.5
                    if nxt.to_node in self.network.junction_to_tls
                    or nxt.to_node in self.network.traffic_lights
                    else 0.5
                )
                new_cost = cost + (nxt.length_m / eff_spd) + turn_penalty
                if new_cost < best_cost.get(nxt_eid, float("inf")):
                    best_cost[nxt_eid] = new_cost
                    heapq.heappush(
                        pq,
                        (new_cost, dist_m + nxt.length_m, nxt_eid, path + [nxt_eid]),
                    )
        return None

    def shortest_edge_path_to_nearest_hospital(
        self, start_edge_id: str, min_distance_m: float = 350.0
    ) -> Optional[Tuple[HospitalInfo, List[str], float, float]]:
        """Turn-legal edge-level Dijkstra from emergency edge to ALL hospitals."""
        start_edge = self.network.edges.get(start_edge_id)
        if start_edge is None or not self._hospital_edges:
            return None

        pq: List[Tuple[float, float, str, List[str]]] = [
            (0.0, start_edge.length_m, start_edge_id, [start_edge_id])
        ]
        best_cost: Dict[str, float] = {start_edge_id: 0.0}
        first_any: Optional[Tuple[HospitalInfo, List[str], float, float]] = None

        while pq:
            cost, dist_m, cur_eid, path = heapq.heappop(pq)
            if cost > best_cost.get(cur_eid, float("inf")) + 1e-6:
                continue

            if cur_eid in self._hospital_edges and len(path) >= 2:
                hosp = self._hospital_edges[cur_eid][0]
                if first_any is None:
                    first_any = (hosp, path, dist_m, cost)
                if dist_m >= min_distance_m:
                    return (hosp, path, dist_m, cost)

            for nxt_eid in self.network.edge_connections.get(cur_eid, []):
                nxt = self.network.edges.get(nxt_eid)
                if nxt is None:
                    continue
                eff_spd = max(nxt.speed_mps, 5.0) * (1.2 if nxt.is_corridor else 1.0)
                turn_penalty = (
                    2.5
                    if nxt.to_node in self.network.junction_to_tls
                    or nxt.to_node in self.network.traffic_lights
                    else 0.5
                )
                new_cost = cost + (nxt.length_m / eff_spd) + turn_penalty
                if new_cost < best_cost.get(nxt_eid, float("inf")):
                    best_cost[nxt_eid] = new_cost
                    heapq.heappush(
                        pq,
                        (new_cost, dist_m + nxt.length_m, nxt_eid, path + [nxt_eid]),
                    )

        return first_any

    def _evaluate_all_available_depots(
        self, emergency_edge_id: str, depots: List[AmbulanceDepotInfo]
    ) -> Tuple[
        Optional[Tuple[AmbulanceDepotInfo, List[str], float, float]],
        List[DispatchCandidateETA],
    ]:
        """Evaluate connected road-network DISTANCE & ETA from EVERY available depot."""
        available = [d for d in depots if d.availability == "available"]
        if not available:
            available = list(depots)

        best: Optional[Tuple[AmbulanceDepotInfo, List[str], float, float]] = None
        candidates: List[DispatchCandidateETA] = []

        for depot in available:
            if depot.snapped_edge_id == emergency_edge_id:
                candidates.append(
                    DispatchCandidateETA(
                        depot_id=depot.id,
                        depot_name=depot.name,
                        ambulance_id=depot.ambulance_id,
                        reachable=False,
                    )
                )
                continue
            res = self.shortest_edge_path(depot.snapped_edge_id, emergency_edge_id)
            if res is None:
                candidates.append(
                    DispatchCandidateETA(
                        depot_id=depot.id,
                        depot_name=depot.name,
                        ambulance_id=depot.ambulance_id,
                        reachable=False,
                    )
                )
                continue
            path, dist_m, est_time = res
            candidates.append(
                DispatchCandidateETA(
                    depot_id=depot.id,
                    depot_name=depot.name,
                    ambulance_id=depot.ambulance_id,
                    reachable=True,
                    distance_m=round(dist_m, 1),
                    estimated_time_sec=round(est_time, 1),
                )
            )
            # Stage 1 explicitly selects the ambulance with the SHORTEST CONNECTED ROAD DISTANCE
            if dist_m >= 120.0 and (best is None or dist_m < best[2]):
                best = (depot, path, dist_m, est_time)

        # Sort reachable candidates by shortest connected road distance first
        candidates.sort(
            key=lambda c: (0 if c.reachable else 1, c.distance_m or float("inf"))
        )
        if best is not None:
            winner_id = best[0].id
            for c in candidates:
                c.selected = c.depot_id == winner_id

        return best, candidates

    def generate_random_emergency(
        self,
        seed: Optional[int] = None,
        exclude_edge_id: Optional[str] = None,
        depots: Optional[List[AmbulanceDepotInfo]] = None,
    ) -> EmergencyIncident:
        """Select random valid road emergency, dispatch closest depot, route to hospital."""
        actual_seed = seed if seed is not None else random.SystemRandom().randint(1000, 999999)
        rng = random.Random(actual_seed)

        depot_pool = depots if depots is not None else self.network.depots
        if not depot_pool:
            raise RuntimeError("No simulated ambulance depots are configured on the network.")

        pool = [e for e in self._candidate_edges if e != exclude_edge_id]
        if not pool:
            pool = list(self._candidate_edges)
        rng.shuffle(pool)

        chosen_edge_id: Optional[str] = None
        chosen_leg1: Optional[Tuple[AmbulanceDepotInfo, List[str], float, float]] = None
        chosen_candidates: List[DispatchCandidateETA] = []
        chosen_leg2: Optional[Tuple[HospitalInfo, List[str], float, float]] = None

        for cand_eid in pool[:200]:
            leg2 = self.shortest_edge_path_to_nearest_hospital(cand_eid, min_distance_m=450.0)
            if leg2 is None:
                continue
            hosp, leg2_edges, leg2_dist, leg2_time = leg2
            if leg2_dist > 3400.0:
                continue

            leg1, all_cands = self._evaluate_all_available_depots(cand_eid, depot_pool)
            if leg1 is None:
                continue
            depot, leg1_edges, leg1_dist, leg1_time = leg1
            if leg1_dist > 4500.0:
                continue

            combined = leg1_edges + leg2_edges[1:]
            sig_count = self._count_route_signals(combined)
            if sig_count >= 2:
                chosen_edge_id = cand_eid
                chosen_leg1 = leg1
                chosen_candidates = all_cands
                chosen_leg2 = leg2
                break
            if chosen_leg1 is None:
                chosen_edge_id = cand_eid
                chosen_leg1 = leg1
                chosen_candidates = all_cands
                chosen_leg2 = leg2

        if chosen_edge_id is None or chosen_leg1 is None or chosen_leg2 is None:
            raise RuntimeError(
                "Could not find a connected 2-leg Depot -> Emergency -> Hospital route."
            )

        depot, leg1_edges, leg1_dist, leg1_time = chosen_leg1
        hosp, leg2_edges, leg2_dist, leg2_time = chosen_leg2

        # Continuous turn-legal SUMO route
        full_edges = leg1_edges + leg2_edges[1:]
        leg1_geom = self._edge_geometry(leg1_edges)
        leg2_geom = self._edge_geometry(leg2_edges)
        full_geom = self._edge_geometry(full_edges)

        start_edge = self.network.edges[chosen_edge_id]
        emg_pt = start_edge.geometry[len(start_edge.geometry) // 2]

        # Extract dynamic ordered signalized junctions across both legs
        junctions: List[str] = []
        route_signals: List[RouteSignalStop] = []
        distinct_streets: Set[str] = set()
        seen_tls: Set[str] = set()
        cum_dist = 0.0
        leg1_len_idx = len(leg1_edges)

        for idx, eid in enumerate(full_edges):
            e = self.network.edges[eid]
            if e.name:
                distinct_streets.add(e.name)
            if idx == 0 and e.from_node:
                junctions.append(e.from_node)
            if e.to_node and (not junctions or junctions[-1] != e.to_node):
                junctions.append(e.to_node)
            cum_dist += e.length_m
            tls_id = self.network.junction_to_tls.get(e.to_node, e.to_node)
            if tls_id in self.network.traffic_lights and tls_id not in seen_tls:
                seen_tls.add(tls_id)
                tl = self.network.traffic_lights[tls_id]
                route_signals.append(
                    RouteSignalStop(
                        id=tl.id,
                        name=e.name or tl.name,
                        order=len(route_signals) + 1,
                        lat=tl.lat,
                        lon=tl.lon,
                        distance_from_start_m=round(cum_dist, 1),
                        leg="to_emergency" if idx < leg1_len_idx - 1 else "to_hospital",
                        signal_source="osm_tagged" if tl.signal_verified else "simulated",
                    )
                )

        straight_m = _haversine_m(depot.lat, depot.lon, emg_pt.lat, emg_pt.lon) + _haversine_m(
            emg_pt.lat, emg_pt.lon, hosp.lat, hosp.lon
        )

        dispatched_depot_copy = depot.model_copy(
            update={
                "availability": "dispatched",
                "assigned_incident_id": f"EMG-{actual_seed % 10000:04d}",
                "route_edges": full_edges,
            }
        )

        # Compute Leg 3 return route: Selected Hospital -> Assigned Home Depot
        return_edges: List[str] = []
        return_dist_m = 0.0
        return_time_sec = 0.0
        if hosp.snapped_edge_id:
            ret = self.shortest_edge_path(hosp.snapped_edge_id, depot.snapped_edge_id)
            if ret is not None:
                return_edges, return_dist_m, return_time_sec = ret

        leg1_signals = [s for s in route_signals if s.leg == "to_emergency"]
        leg2_signals = [s for s in route_signals if s.leg == "to_hospital"]

        reachable_count = sum(1 for c in chosen_candidates if c.reachable)
        selection_reason = (
            f"Selected {depot.ambulance_id} ({depot.id}): shortest connected road-network "
            f"distance of {leg1_dist / 1000:.2f} km (ETA ~{leg1_time:.1f}s) among "
            f"{reachable_count} reachable available ambulance(s)."
        )

        return EmergencyIncident(
            incident_id=f"EMG-{actual_seed % 10000:04d}",
            seed=actual_seed,
            data_source=self.network.network_source,
            dispatched_ambulance_id=depot.ambulance_id,
            dispatched_depot=dispatched_depot_copy,
            selection_reason=selection_reason,
            dispatch_candidates=chosen_candidates,
            emergency_edge_id=chosen_edge_id,
            emergency_street_name=start_edge.name or f"Road segment {chosen_edge_id}",
            emergency_lat=emg_pt.lat,
            emergency_lon=emg_pt.lon,
            selected_hospital=hosp,
            leg1_edges=leg1_edges,
            leg1_geometry=leg1_geom,
            leg1_distance_m=round(leg1_dist, 1),
            leg1_estimated_time_sec=round(leg1_time, 1),
            leg2_edges=leg2_edges,
            leg2_geometry=leg2_geom,
            leg2_distance_m=round(leg2_dist, 1),
            leg2_estimated_time_sec=round(leg2_time, 1),
            return_edges=return_edges,
            return_distance_m=round(return_dist_m, 1),
            return_estimated_time_sec=round(return_time_sec, 1),
            route_edges=full_edges,
            route_junctions=junctions,
            route_geometry=full_geom,
            route_distance_m=round(leg1_dist + leg2_dist, 1),
            straight_line_distance_m=round(straight_m, 1),
            estimated_time_sec=round(leg1_time + leg2_time, 1),
            route_signals=route_signals,
            leg1_signals=leg1_signals,
            leg2_signals=leg2_signals,
            distinct_streets_count=max(1, len(distinct_streets)),
        )

    def _count_route_signals(self, route_edges: List[str]) -> int:
        return len(
            {
                self.network.junction_to_tls.get(
                    self.network.edges[eid].to_node, self.network.edges[eid].to_node
                )
                for eid in route_edges
                if self.network.edges[eid].to_node in self.network.junction_to_tls
                or self.network.edges[eid].to_node in self.network.traffic_lights
            }
        )

    def build_background_route(
        self, rng: random.Random, seed_edges: List[str], max_hops: int = 8
    ) -> List[str]:
        """Walk legal SUMO connections near the route to create crisp, focused traffic."""
        cur = rng.choice(seed_edges)
        path = [cur]
        visited = {cur}
        for _ in range(max_hops):
            nxts = [e for e in self.network.edge_connections.get(cur, []) if e not in visited]
            if not nxts:
                break
            cur = rng.choice(nxts)
            path.append(cur)
            visited.add(cur)
        return path


@dataclass
class DynamicScenarioFiles:
    route_file: Path
    config_file: Path
    total_vehicles: int


def write_dynamic_bengaluru_scenario(
    network: ParsedNetwork,
    planner: DynamicEmergencyPlanner,
    incident: EmergencyIncident,
    simulation_dir: Path,
    traffic_cfg: TrafficGenerationConfig,
    ambulance_id: Optional[str] = None,
    step_length: float = 1.0,
    sequential_legs: bool = True,
) -> DynamicScenarioFiles:
    """Write reproducible SUMO .rou.xml + .sumocfg for a 2-leg Bengaluru emergency."""
    rng = random.Random(traffic_cfg.random_seed)
    net_rel = f"../networks/{network.net_file.name}"
    amb_id = ambulance_id or incident.dispatched_ambulance_id

    root = ET.Element(
        "routes",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "http://sumo.dlr.de/xsd/routes_file.xsd",
        },
    )

    sm = traffic_cfg.speed_multiplier
    vtypes = [
        {
            "id": "passenger",
            "vClass": "passenger",
            "length": "4.4",
            "maxSpeed": f"{13.89 * sm:.2f}",
            "accel": "2.6",
            "decel": "4.5",
            "sigma": "0.5",
            "speedFactor": f"{1.0 * sm:.2f}",
            "speedDev": "0.12",
            "color": "56,189,248",
        },
        {
            "id": "suv",
            "vClass": "passenger",
            "length": "4.9",
            "maxSpeed": f"{12.50 * sm:.2f}",
            "accel": "2.3",
            "decel": "4.2",
            "sigma": "0.5",
            "speedFactor": f"{0.92 * sm:.2f}",
            "speedDev": "0.12",
            "color": "100,116,139",
        },
        {
            "id": "bus",
            "vClass": "bus",
            "length": "11.2",
            "maxSpeed": f"{10.0 * sm:.2f}",
            "accel": "1.3",
            "decel": "3.2",
            "sigma": "0.45",
            "speedFactor": f"{0.78 * sm:.2f}",
            "speedDev": "0.08",
            "color": "217,119,6",
        },
        {
            "id": "truck",
            "vClass": "truck",
            "length": "8.8",
            "maxSpeed": f"{9.2 * sm:.2f}",
            "accel": "1.1",
            "decel": "3.0",
            "sigma": "0.45",
            "speedFactor": f"{0.74 * sm:.2f}",
            "speedDev": "0.08",
            "color": "124,58,237",
        },
        {
            "id": "ambulance",
            "vClass": "emergency",
            "guiShape": "emergency",
            "length": "6.0",
            "maxSpeed": "18.50",
            "accel": "3.6",
            "decel": "5.5",
            "sigma": "0.1",
            "speedFactor": "1.28",
            "color": "220,38,38",
        },
    ]
    for vt in vtypes:
        ET.SubElement(root, "vType", vt)

    # In sequential mode, SUMO starts ONLY on Leg 1 (Depot -> Accident).
    # Leg 2 (Accident -> Hospital) is dynamically assigned AFTER victim pickup finishes!
    initial_amb_edges = (
        incident.leg1_edges if (sequential_legs and incident.leg1_edges) else incident.route_edges
    )
    ET.SubElement(root, "route", {"id": "amb_route", "edges": " ".join(initial_amb_edges)})

    # Keep background traffic focused on the active route & immediate cross-streets
    corridor_pool: Set[str] = set(incident.route_edges)
    for eid in incident.route_edges:
        for inc in network.incoming_edge_connections.get(eid, [])[:2]:
            corridor_pool.add(inc)
    pool_list = [e for e in corridor_pool if e in network.edge_connections] or list(
        incident.route_edges[:1]
    )

    bg_routes: List[str] = []
    for idx in range(min(28, max(10, len(pool_list)))):
        r_edges = planner.build_background_route(rng, pool_list, max_hops=6)
        if r_edges:
            rid = f"bg_r_{idx}"
            ET.SubElement(root, "route", {"id": rid, "edges": " ".join(r_edges)})
            bg_routes.append(rid)

    density_map = {"low": 10.0, "moderate": 18.0, "heavy": 30.0}
    duration_min = max(1.0, (traffic_cfg.end_time_sec - traffic_cfg.begin_time_sec) / 60.0)
    veh_count = max(
        16,
        int(round(density_map.get(traffic_cfg.density, 18.0) * duration_min * traffic_cfg.density_multiplier)),
    )

    total_share = max(1.0, traffic_cfg.passenger_share + traffic_cfg.bus_share + traffic_cfg.truck_share)
    events: List[Tuple[float, str, str, str]] = []
    for i in range(veh_count):
        depart = round(
            rng.uniform(
                traffic_cfg.begin_time_sec,
                max(traffic_cfg.begin_time_sec + 30.0, traffic_cfg.end_time_sec - 40.0),
            ),
            1,
        )
        roll = rng.random() * total_share
        if roll < traffic_cfg.passenger_share:
            vt = "passenger" if rng.random() < 0.65 else "suv"
        elif roll < traffic_cfg.passenger_share + traffic_cfg.bus_share:
            vt = "bus"
        else:
            vt = "truck"
        rid = rng.choice(bg_routes)
        events.append((depart, f"veh_{i:04d}", vt, rid))

    amb_depart = round(
        max(traffic_cfg.begin_time_sec, min(traffic_cfg.end_time_sec - 15.0, traffic_cfg.ambulance_depart_sec)),
        1,
    )
    events.append((amb_depart, amb_id, "ambulance", "amb_route"))
    events.sort(key=lambda item: (item[0], 0 if item[1] == amb_id else 1, item[1]))

    for depart, vid, vtype, rid in events:
        ET.SubElement(
            root,
            "vehicle",
            {
                "id": vid,
                "type": vtype,
                "route": rid,
                "depart": f"{depart:.1f}",
                "departLane": "best",
                "departSpeed": "max",
            },
        )

    route_file = simulation_dir / "routes" / "bengaluru_runtime.rou.xml"
    cfg_file = simulation_dir / "scenarios" / "bengaluru_runtime.sumocfg"
    route_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)

    ET.indent(root, space="    ")
    ET.ElementTree(root).write(route_file, encoding="utf-8", xml_declaration=True)

    cfg_root = ET.Element(
        "configuration",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "http://sumo.dlr.de/xsd/sumoConfiguration.xsd",
        },
    )
    inp = ET.SubElement(cfg_root, "input")
    ET.SubElement(inp, "net-file", {"value": net_rel})
    ET.SubElement(inp, "route-files", {"value": "../routes/bengaluru_runtime.rou.xml"})

    t_el = ET.SubElement(cfg_root, "time")
    ET.SubElement(t_el, "begin", {"value": str(int(traffic_cfg.begin_time_sec))})
    ET.SubElement(t_el, "end", {"value": str(int(traffic_cfg.end_time_sec))})
    ET.SubElement(t_el, "step-length", {"value": str(step_length)})

    p_el = ET.SubElement(cfg_root, "processing")
    ET.SubElement(p_el, "time-to-teleport", {"value": "120"})
    ET.SubElement(p_el, "ignore-route-errors", {"value": "false"})

    r_el = ET.SubElement(cfg_root, "report")
    ET.SubElement(r_el, "verbose", {"value": "false"})
    ET.SubElement(r_el, "no-step-log", {"value": "true"})
    ET.SubElement(r_el, "duration-log.disable", {"value": "true"})

    ET.indent(cfg_root, space="    ")
    ET.ElementTree(cfg_root).write(cfg_file, encoding="utf-8", xml_declaration=True)

    return DynamicScenarioFiles(
        route_file=route_file,
        config_file=cfg_file,
        total_vehicles=len(events),
    )
