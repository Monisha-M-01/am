"""Parses compiled Eclipse SUMO .net.xml networks into georeferenced models."""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from backend.app.models.simulation import (
    AmbulanceDepotInfo,
    HospitalInfo,
    JunctionNode,
    LandmarkLocation,
    LatLon,
    NetworkEdge,
    NetworkResponse,
    NetworkSourceType,
    TrafficLightNode,
)

# WGS84 ellipsoid constants for exact UTM -> Lat/Lon inverse projection
_WGS84_A = 6378137.0
_WGS84_E2 = 0.0066943799901413165
_WGS84_E_PRIME2 = _WGS84_E2 / (1.0 - _WGS84_E2)
_UTM_K0 = 0.9996


def utm_to_latlon(
    easting: float,
    northing: float,
    zone: int,
    northern: bool = True,
) -> Tuple[float, float]:
    """Convert WGS84 UTM easting/northing meters to (lat, lon) degrees.

    Standard Snyder/USGS inverse Transverse Mercator equations (sub-centimeter
    accuracy without external pyproj native dependencies).
    """
    x = easting - 500000.0
    y = northing if northern else northing - 10000000.0

    m = y / _UTM_K0
    e4 = _WGS84_E2 * _WGS84_E2
    e6 = e4 * _WGS84_E2
    mu = m / (_WGS84_A * (1.0 - _WGS84_E2 / 4.0 - 3.0 * e4 / 64.0 - 5.0 * e6 / 256.0))

    e1 = (1.0 - math.sqrt(1.0 - _WGS84_E2)) / (1.0 + math.sqrt(1.0 - _WGS84_E2))
    j1 = 3.0 * e1 / 2.0 - 27.0 * (e1 ** 3) / 32.0
    j2 = 21.0 * (e1 ** 2) / 16.0 - 55.0 * (e1 ** 4) / 32.0
    j3 = 151.0 * (e1 ** 3) / 96.0
    j4 = 1097.0 * (e1 ** 4) / 512.0

    fp = (
        mu
        + j1 * math.sin(2.0 * mu)
        + j2 * math.sin(4.0 * mu)
        + j3 * math.sin(6.0 * mu)
        + j4 * math.sin(8.0 * mu)
    )

    sin_fp = math.sin(fp)
    cos_fp = math.cos(fp)
    tan_fp = math.tan(fp)

    c1 = _WGS84_E_PRIME2 * (cos_fp ** 2)
    t1 = tan_fp ** 2
    r1 = _WGS84_A * (1.0 - _WGS84_E2) / ((1.0 - _WGS84_E2 * sin_fp * sin_fp) ** 1.5)
    n1 = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_fp * sin_fp)
    d = x / (n1 * _UTM_K0)

    lat_rad = fp - (n1 * tan_fp / r1) * (
        (d ** 2) / 2.0
        - (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * c1 * c1 - 9.0 * _WGS84_E_PRIME2) * (d ** 4) / 24.0
        + (
            61.0
            + 90.0 * t1
            + 298.0 * c1
            + 45.0 * t1 * t1
            - 252.0 * _WGS84_E_PRIME2
            - 3.0 * c1 * c1
        )
        * (d ** 6)
        / 720.0
    )

    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    lon_rad = lon0 + (
        d
        - (1.0 + 2.0 * t1 + c1) * (d ** 3) / 6.0
        + (
            5.0
            - 2.0 * c1
            + 28.0 * t1
            - 3.0 * c1 * c1
            + 8.0 * _WGS84_E_PRIME2
            + 24.0 * t1 * t1
        )
        * (d ** 5)
        / 120.0
    ) / cos_fp

    return math.degrees(lat_rad), math.degrees(lon_rad)


@dataclass
class ParsedNetwork:
    """In-memory representation of a compiled SUMO road network."""

    net_file: Path
    net_offset: Tuple[float, float]
    utm_zone: int
    utm_northern: bool
    edges: Dict[str, NetworkEdge] = field(default_factory=dict)
    edge_connections: Dict[str, List[str]] = field(default_factory=dict)
    incoming_edge_connections: Dict[str, List[str]] = field(default_factory=dict)
    osm_reference_edges: List[NetworkEdge] = field(default_factory=list)
    nodes_xy: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    nodes_latlon: Dict[str, LatLon] = field(default_factory=dict)
    junctions: Dict[str, JunctionNode] = field(default_factory=dict)
    traffic_lights: Dict[str, TrafficLightNode] = field(default_factory=dict)
    junction_to_tls: Dict[str, str] = field(default_factory=dict)
    tls_xy: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    hospitals: List[HospitalInfo] = field(default_factory=list)
    depots: List[AmbulanceDepotInfo] = field(default_factory=list)
    edge_vclasses: Dict[str, str] = field(default_factory=dict)
    corridor_id: str = "central_hospital_demo"
    corridor_name: str = "Central Hospital Emergency Arterial"
    city: str = "Bengaluru, India"
    origin_label: str = "Westside Ambulance Station (W0)"
    destination_label: str = "East Trauma Center Hospital (E0)"
    city_note: str = "Generated test network for local SUMO simulation (no live traffic hardware)."
    network_source: NetworkSourceType = "generated_test_network"
    network_source_label: str = (
        "Generated Test Network — Simulated Intersections (Not Verified Real-World Signals)"
    )
    signals_verified: bool = False
    origin: Optional[LandmarkLocation] = None
    destination: Optional[LandmarkLocation] = None
    available_routes: List[str] = field(
        default_factory=lambda: ["corridor_eb", "corridor_wb", "north_eb", "south_wb"]
    )

    def xy_to_latlon(self, x: float, y: float) -> LatLon:
        """Convert SUMO internal XY coordinate into WGS84 LatLon."""
        easting = x - self.net_offset[0]
        northing = y - self.net_offset[1]
        lat, lon = utm_to_latlon(easting, northing, self.utm_zone, self.utm_northern)
        return LatLon(lat=round(lat, 6), lon=round(lon, 6))

    def to_response(self) -> NetworkResponse:
        lats = [pt.lat for pt in self.nodes_latlon.values()]
        lons = [pt.lon for pt in self.nodes_latlon.values()]

        if not lats:
            center = LatLon(lat=12.9715, lon=77.6000)
            bounds = [[12.9685, 77.5890], [12.9745, 77.6110]]
        else:
            pad_lat = 0.0010
            pad_lon = 0.0015
            min_lat, max_lat = min(lats) - pad_lat, max(lats) + pad_lat
            min_lon, max_lon = min(lons) - pad_lon, max(lons) + pad_lon
            center = LatLon(
                lat=round((min_lat + max_lat) / 2.0, 6),
                lon=round((min_lon + max_lon) / 2.0, 6),
            )
            bounds = [[round(min_lat, 6), round(min_lon, 6)], [round(max_lat, 6), round(max_lon, 6)]]

        ordered_tls = sorted(self.traffic_lights.values(), key=lambda t: t.order)
        return NetworkResponse(
            corridor_id=self.corridor_id,
            corridor_name=self.corridor_name,
            city=self.city,
            origin_label=self.origin_label,
            destination_label=self.destination_label,
            city_note=self.city_note,
            network_source=self.network_source,
            network_source_label=self.network_source_label,
            signals_verified=self.signals_verified,
            origin=self.origin,
            destination=self.destination,
            center=center,
            bounds=bounds,
            edges=list(self.edges.values()),
            osm_reference_edges=self.osm_reference_edges,
            junctions=list(self.junctions.values()),
            traffic_lights=ordered_tls,
            hospitals=self.hospitals,
            depots=self.depots,
            available_routes=self.available_routes,
        )


def _parse_shape(shape_str: str) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for token in shape_str.strip().split():
        parts = token.split(",")
        if len(parts) >= 2:
            pts.append((float(parts[0]), float(parts[1])))
    return pts


def _parse_utm_params(proj_param: str) -> Tuple[int, bool]:
    zone_match = re.search(r"\+zone=(\d+)", proj_param)
    zone = int(zone_match.group(1)) if zone_match else 43
    northern = "+south" not in proj_param
    return zone, northern


def load_sumo_network(
    net_file: Path,
    signal_config_file: Path | None = None,
    origin_meta: dict | None = None,
    dest_meta: dict | None = None,
    corridor_meta: dict | None = None,
    network_source: NetworkSourceType = "generated_test_network",
) -> ParsedNetwork:
    """Parse a compiled SUMO .net.xml file into a ParsedNetwork instance."""
    if not net_file.exists():
        raise FileNotFoundError(f"SUMO network file not found: {net_file}")

    tree = ET.parse(net_file)
    root = tree.getroot()

    location_el = root.find("location")
    if location_el is None:
        raise ValueError("SUMO network is missing <location> metadata.")

    offset_tokens = location_el.attrib.get("netOffset", "0,0").split(",")
    net_offset = (float(offset_tokens[0]), float(offset_tokens[1]))
    proj_param = location_el.attrib.get("projParameter", "")
    utm_zone, utm_northern = _parse_utm_params(proj_param)

    is_osm = network_source in ("osm_overpass", "osm_overpass_cached")
    source_label = (
        "Cached OpenStreetMap (Bengaluru, India) · Real Roads & Hospitals · Simulated Traffic"
        if network_source == "osm_overpass_cached"
        else "Live OpenStreetMap Roads (Simulated Traffic & Phases)"
        if network_source == "osm_overpass"
        else "Generated Test Network — Simulated Intersections (Not Verified Real-World Signals)"
    )
    parsed = ParsedNetwork(
        net_file=net_file,
        net_offset=net_offset,
        utm_zone=utm_zone,
        utm_northern=utm_northern,
        network_source=network_source,
        network_source_label=source_label,
        signals_verified=is_osm,
    )

    if corridor_meta:
        parsed.corridor_id = corridor_meta.get("corridor_id", parsed.corridor_id)
        parsed.corridor_name = corridor_meta.get("corridor_name", parsed.corridor_name)
        parsed.city = corridor_meta.get("city", parsed.city)

    signal_meta: Dict[str, dict] = {}
    if signal_config_file and signal_config_file.exists():
        with signal_config_file.open("r", encoding="utf-8") as fh:
            raw_sig = json.load(fh)
        if not corridor_meta:
            parsed.corridor_name = raw_sig.get("corridor_name", parsed.corridor_name)
        parsed.origin_label = raw_sig.get("origin_label", parsed.origin_label)
        parsed.destination_label = raw_sig.get("destination_label", parsed.destination_label)
        parsed.city_note = raw_sig.get("city_note", parsed.city_note)
        for idx, item in enumerate(raw_sig.get("intersections", []), start=1):
            signal_meta[item["id"]] = {
                "name": item.get("name", item["id"]),
                "cross_street": item.get("cross_street", "Cross Street"),
                "order": int(item.get("order", idx)),
            }

    # Pre-scan real SUMO <tlLogic> IDs and incoming-edge -> tl attribute mappings
    # so joined junctions (e.g. 'cluster_...' -> 'joinedS_...') resolve to valid TraCI IDs.
    valid_tl_ids: set[str] = {
        el.attrib["id"] for el in root.findall("tlLogic") if el.attrib.get("id")
    }
    edge_to_tls_id: Dict[str, str] = {}
    for c_el in root.findall("connection"):
        tl_attr = c_el.attrib.get("tl")
        frm = c_el.attrib.get("from", "")
        if tl_attr and frm and not frm.startswith(":") and tl_attr in valid_tl_ids:
            edge_to_tls_id.setdefault(frm, tl_attr)

    tl_order_fallback = 1
    tls_member_xy: Dict[str, List[Tuple[float, float]]] = {}
    for j_el in root.findall("junction"):
        j_id = j_el.attrib["id"]
        j_type = j_el.attrib.get("type", "priority")
        if j_type == "internal" or j_id.startswith(":"):
            continue
        x = float(j_el.attrib["x"])
        y = float(j_el.attrib["y"])
        parsed.nodes_xy[j_id] = (x, y)
        latlon = parsed.xy_to_latlon(x, y)
        parsed.nodes_latlon[j_id] = latlon

        is_sig = j_type == "traffic_light"
        meta = signal_meta.get(j_id, {})
        j_name = meta.get("name", f"Junction {j_id}")
        is_corridor_node = j_id in {"W0", "J1", "J2", "J3", "J4", "J5", "E0"}

        parsed.junctions[j_id] = JunctionNode(
            id=j_id,
            name=j_name,
            node_type=j_type,
            is_signalized=is_sig,
            signal_verified=is_sig and is_osm,
            is_on_corridor=is_corridor_node,
            lat=latlon.lat,
            lon=latlon.lon,
        )

        if is_sig:
            resolved_tls_id = j_id
            if resolved_tls_id not in valid_tl_ids:
                for inc_lane in j_el.attrib.get("incLanes", "").split():
                    inc_edge = inc_lane.rsplit("_", 1)[0]
                    if inc_edge in edge_to_tls_id:
                        resolved_tls_id = edge_to_tls_id[inc_edge]
                        break
            if resolved_tls_id not in valid_tl_ids and valid_tl_ids:
                continue

            parsed.junction_to_tls[j_id] = resolved_tls_id
            tls_member_xy.setdefault(resolved_tls_id, []).append((x, y))

            if resolved_tls_id not in parsed.traffic_lights:
                short_name = (
                    meta.get("name")
                    or (
                        f"Signal {j_id}"
                        if resolved_tls_id == j_id
                        else f"Joined Signal {resolved_tls_id[:16]}"
                    )
                )
                parsed.traffic_lights[resolved_tls_id] = TrafficLightNode(
                    id=resolved_tls_id,
                    name=short_name,
                    cross_street=meta.get("cross_street", "Arterial Intersection"),
                    order=meta.get("order", tl_order_fallback),
                    lat=latlon.lat,
                    lon=latlon.lon,
                    signal_verified=is_osm,
                )
                tl_order_fallback += 1

    # Store centroid XY and LatLon for joined traffic light controllers
    for tls_id, pts in tls_member_xy.items():
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        parsed.tls_xy[tls_id] = (cx, cy)
        if len(pts) > 1 and tls_id in parsed.traffic_lights:
            c_ll = parsed.xy_to_latlon(cx, cy)
            parsed.traffic_lights[tls_id] = parsed.traffic_lights[tls_id].model_copy(
                update={"lat": c_ll.lat, "lon": c_ll.lon}
            )

    o_id = (origin_meta or {}).get("node_id", "W0")
    if o_id in parsed.nodes_latlon:
        pt = parsed.nodes_latlon[o_id]
        parsed.origin = LandmarkLocation(
            node_id=o_id,
            name=(origin_meta or {}).get("name", parsed.origin_label),
            role=(origin_meta or {}).get("role", "Ambulance Starting Location"),
            lat=pt.lat,
            lon=pt.lon,
        )
        parsed.origin_label = parsed.origin.name

    d_id = (dest_meta or {}).get("node_id", "E0")
    if d_id in parsed.nodes_latlon:
        pt = parsed.nodes_latlon[d_id]
        parsed.destination = LandmarkLocation(
            node_id=d_id,
            name=(dest_meta or {}).get("name", parsed.destination_label),
            role=(dest_meta or {}).get("role", "Destination Hospital"),
            lat=pt.lat,
            lon=pt.lon,
        )
        parsed.destination_label = parsed.destination.name

    for e_el in root.findall("edge"):
        if e_el.attrib.get("function") == "internal":
            continue
        edge_id = e_el.attrib["id"]
        from_node = e_el.attrib.get("from", "")
        to_node = e_el.attrib.get("to", "")
        road_type = e_el.attrib.get("type", "local")
        street_name = e_el.attrib.get("name")
        lanes = e_el.findall("lane")
        if not lanes:
            continue

        ref_lane = lanes[0]
        length_m = float(ref_lane.attrib.get("length", "0.0"))
        speed_mps = float(ref_lane.attrib.get("speed", "11.11"))
        allow_str = ref_lane.attrib.get("allow", "all")
        shape_xy = _parse_shape(ref_lane.attrib.get("shape", ""))
        if not shape_xy and from_node in parsed.nodes_xy and to_node in parsed.nodes_xy:
            shape_xy = [parsed.nodes_xy[from_node], parsed.nodes_xy[to_node]]

        geometry = [parsed.xy_to_latlon(px, py) for px, py in shape_xy]
        is_arterial = road_type == "arterial" or any(
            k in road_type for k in ("trunk", "primary", "secondary")
        )
        parsed.edges[edge_id] = NetworkEdge(
            id=edge_id,
            from_node=from_node,
            to_node=to_node,
            name=street_name,
            road_type=road_type,
            length_m=round(length_m, 2),
            speed_mps=round(speed_mps, 2),
            num_lanes=len(lanes),
            is_corridor=is_arterial,
            geometry=geometry,
        )
        parsed.edge_vclasses[edge_id] = allow_str

    # Parse actual legal SUMO turn connections (edge -> outgoing edges)
    for c_el in root.findall("connection"):
        f_edge = c_el.attrib.get("from", "")
        t_edge = c_el.attrib.get("to", "")
        if not f_edge or not t_edge or f_edge.startswith(":") or t_edge.startswith(":"):
            continue
        if f_edge in parsed.edges and t_edge in parsed.edges:
            out_list = parsed.edge_connections.setdefault(f_edge, [])
            if t_edge not in out_list:
                out_list.append(t_edge)
            in_list = parsed.incoming_edge_connections.setdefault(t_edge, [])
            if f_edge not in in_list:
                in_list.append(f_edge)

    return parsed


def attach_hospitals_to_network(network: ParsedNetwork, hospitals_file: Path) -> List[HospitalInfo]:
    """Load cached OSM hospitals and snap each to its nearest connected SUMO road edge."""
    if not hospitals_file.exists():
        return []
    with hospitals_file.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    # Candidate destination edges must have incoming connections so vehicles can reach them
    reachable_edges = [
        (eid, edge)
        for eid, edge in network.edges.items()
        if eid in network.incoming_edge_connections
        and edge.geometry
        and edge.length_m >= 10.0
    ]
    if not reachable_edges:
        return []

    def _edge_mid(edge: NetworkEdge) -> Tuple[float, float]:
        mid = edge.geometry[len(edge.geometry) // 2]
        return mid.lat, mid.lon

    mid_cache = {eid: _edge_mid(edge) for eid, edge in reachable_edges}
    result: List[HospitalInfo] = []

    for item in raw.get("hospitals", []):
        h_lat = float(item["lat"])
        h_lon = float(item["lon"])
        best_eid = None
        best_d2 = float("inf")
        for eid, (mlat, mlon) in mid_cache.items():
            d2 = (h_lat - mlat) ** 2 + (h_lon - mlon) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_eid = eid
        snapped_node = network.edges[best_eid].to_node if best_eid else None
        result.append(
            HospitalInfo(
                id=item["id"],
                name=item["name"],
                lat=h_lat,
                lon=h_lon,
                emergency_tag=item.get("emergency_tag"),
                address=item.get("address"),
                source=item.get("source", "osm_overpass_cached"),
                metadata_incomplete=bool(item.get("metadata_incomplete", True)),
                snapped_edge_id=best_eid,
                snapped_node_id=snapped_node,
            )
        )

    network.hospitals = result
    return result


def attach_depots_to_network(
    network: ParsedNetwork, depots_file: Path
) -> List[AmbulanceDepotInfo]:
    """Load simulated ambulance depots and snap each to a UNIQUE connected road edge."""
    if not depots_file.exists():
        return []
    with depots_file.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    # Require real bidirectional-friendly connected OSM edges (no SUMO ramp stubs or link edges)
    candidates = [
        (eid, edge)
        for eid, edge in network.edges.items()
        if eid in network.edge_connections
        and eid in network.incoming_edge_connections
        and "AddedOnRamp" not in eid
        and "AddedOffRamp" not in eid
        and "_link" not in edge.road_type
        and edge.geometry
        and edge.length_m >= 35.0
        and edge.speed_mps >= 8.0
    ]
    if not candidates:
        candidates = [
            (eid, edge)
            for eid, edge in network.edges.items()
            if eid in network.edge_connections and edge.geometry
        ]

    used_edges: set[str] = set()
    result: List[AmbulanceDepotInfo] = []

    for item in raw.get("depots", []):
        t_lat = float(item["target_lat"])
        t_lon = float(item["target_lon"])
        best_eid = None
        best_d2 = float("inf")
        for eid, edge in candidates:
            if eid in used_edges:
                continue
            mid = edge.geometry[len(edge.geometry) // 2]
            d2 = (t_lat - mid.lat) ** 2 + (t_lon - mid.lon) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_eid = eid
        if best_eid is None:
            continue
        used_edges.add(best_eid)
        edge = network.edges[best_eid]
        mid = edge.geometry[len(edge.geometry) // 2]
        result.append(
            AmbulanceDepotInfo(
                id=item["id"],
                name=item["name"],
                ambulance_id=item["ambulance_id"],
                home_depot_id=item["id"],
                availability="available",
                is_simulated=True,
                lat=mid.lat,
                lon=mid.lon,
                current_lat=mid.lat,
                current_lon=mid.lon,
                current_edge_id=best_eid,
                snapped_edge_id=best_eid,
                snapped_node_id=edge.from_node,
            )
        )

    network.depots = result
    return result
