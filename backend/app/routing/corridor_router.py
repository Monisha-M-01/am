"""Dijkstra-based emergency route computation and comparison over SUMO edges."""

from __future__ import annotations

import heapq
from collections import defaultdict
from typing import Dict, List, Set, Tuple

from backend.app.models.simulation import LatLon, RouteComparisonResponse, RouteOption
from backend.app.simulation.network_loader import ParsedNetwork


class CorridorRouter:
    """Computes shortest-time emergency routes and bypass alternatives."""

    def __init__(self, network: ParsedNetwork) -> None:
        self.network = network
        self._adjacency: Dict[str, List[Tuple[str, str, float]]] = defaultdict(list)
        for edge_id, edge in network.edges.items():
            travel_time = edge.length_m / max(edge.speed_mps, 1.0)
            self._adjacency[edge.from_node].append((edge.to_node, edge_id, travel_time))

    def shortest_path(
        self,
        origin: str,
        destination: str,
        excluded_edges: Set[str] | None = None,
        penalty_edges: Set[str] | None = None,
        penalty_factor: float = 1.0,
    ) -> List[str]:
        """Run Dijkstra shortest travel-time search over the directed SUMO graph."""
        excluded = excluded_edges or set()
        penalized = penalty_edges or set()

        pq: List[Tuple[float, str, List[str]]] = [(0.0, origin, [])]
        best_cost: Dict[str, float] = {origin: 0.0}

        while pq:
            cost, node, path = heapq.heappop(pq)
            if node == destination:
                return path
            if cost > best_cost.get(node, float("inf")):
                continue

            for nxt, edge_id, base_time in self._adjacency.get(node, []):
                if edge_id in excluded:
                    continue
                edge_cost = base_time * (penalty_factor if edge_id in penalized else 1.0)
                new_cost = cost + edge_cost
                if new_cost < best_cost.get(nxt, float("inf")):
                    best_cost[nxt] = new_cost
                    heapq.heappush(pq, (new_cost, nxt, path + [edge_id]))

        return []

    def _build_option(self, option_id: str, label: str, edge_ids: List[str], signal_penalty_sec: float) -> RouteOption:
        distance_m = 0.0
        travel_time = 0.0
        signals_seen: Set[str] = set()
        junctions: List[str] = []
        geometry: List[LatLon] = []

        for idx, edge_id in enumerate(edge_ids):
            edge = self.network.edges[edge_id]
            distance_m += edge.length_m
            if idx == 0 and edge.from_node:
                junctions.append(edge.from_node)
            if edge.to_node and (not junctions or junctions[-1] != edge.to_node):
                junctions.append(edge.to_node)
            # Ambulances travel up to ~20% above arterial posted limit when clear
            eff_speed = edge.speed_mps * (1.2 if edge.is_corridor else 1.05)
            travel_time += edge.length_m / max(eff_speed, 1.0)
            tls_id = self.network.junction_to_tls.get(edge.to_node, edge.to_node)
            if tls_id in self.network.traffic_lights:
                signals_seen.add(tls_id)
            if idx == 0:
                geometry.extend(edge.geometry)
            else:
                geometry.extend(edge.geometry[1:] if len(edge.geometry) > 1 else edge.geometry)

        travel_time += len(signals_seen) * signal_penalty_sec
        return RouteOption(
            id=option_id,
            label=label,
            edges=edge_ids,
            junctions=junctions,
            distance_m=round(distance_m, 1),
            estimated_time_sec=round(travel_time, 1),
            signal_count=len(signals_seen),
            geometry=geometry,
        )

    def compare_corridor_routes(
        self,
        origin: str = "W0",
        destination: str = "E0",
        preemption_enabled: bool = True,
    ) -> RouteComparisonResponse:
        """Compare primary emergency arterial against north and south bypass routes."""
        options: List[RouteOption] = []
        sig_delay = 2.0 if preemption_enabled else 16.0

        primary = self.shortest_path(origin, destination)
        if primary:
            options.append(
                self._build_option(
                    "primary_arterial",
                    "Main Arterial Green Corridor" if preemption_enabled else "Main Arterial (Unpreempted)",
                    primary,
                    signal_penalty_sec=sig_delay,
                )
            )

        # Penalize arterial edges to expose bypass routes
        arterial_edges = {eid for eid, e in self.network.edges.items() if e.is_corridor}
        north_excluded = arterial_edges | {eid for eid in self.network.edges if eid.startswith("S") or "_S" in eid}
        north = self.shortest_path(origin, destination, excluded_edges=north_excluded)
        if north:
            options.append(
                self._build_option(
                    "north_bypass",
                    "North Bypass Collector",
                    north,
                    signal_penalty_sec=6.0,
                )
            )

        south_excluded = arterial_edges | {eid for eid in self.network.edges if eid.startswith("N") or "_N" in eid}
        south = self.shortest_path(origin, destination, excluded_edges=south_excluded)
        if south:
            options.append(
                self._build_option(
                    "south_bypass",
                    "South Bypass Collector",
                    south,
                    signal_penalty_sec=6.0,
                )
            )

        options.sort(key=lambda o: o.estimated_time_sec)
        return RouteComparisonResponse(origin=origin, destination=destination, routes=options)
