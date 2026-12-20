"""OpenStreetMap Overpass fetcher and SUMO network converter.

Downloads real road geometry and traffic_signals tags for the configured demo
corridor bounding box when network access is available, then compiles them
with Eclipse SUMO ``netconvert``. If Overpass cannot be reached or no cached
OSM file exists, callers fall back cleanly to the clearly labeled generated
test network — never misrepresenting generated intersections as verified
real-world signals.
"""

from __future__ import annotations

import json
import logging
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from backend.app.core.config import PROJECT_ROOT, Settings

logger = logging.getLogger(__name__)


@dataclass
class CorridorConfig:
    corridor_id: str
    corridor_name: str
    city: str
    description: str
    osm_enabled: bool
    overpass_url: str
    timeout_sec: int
    bbox: dict
    cached_osm_file: Path
    compiled_osm_net_file: Path
    fallback_net_file: Path
    origin_node_id: str
    origin_name: str
    origin_role: str
    dest_node_id: str
    dest_name: str
    dest_role: str
    moderate_speed_ratio: float
    heavy_speed_ratio: float
    moderate_halting_count: int
    heavy_halting_count: int


def _resolve_project_path(raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()


def load_corridor_config(settings: Settings) -> CorridorConfig:
    cfg_path = settings.simulation_path / "networks" / "corridor_config.json"
    if not cfg_path.exists():
        return CorridorConfig(
            corridor_id="default_demo",
            corridor_name="Central Hospital Emergency Arterial",
            city="Demo Area",
            description="Default emergency corridor configuration.",
            osm_enabled=False,
            overpass_url="https://overpass-api.de/api/interpreter",
            timeout_sec=25,
            bbox={"south": 12.9685, "west": 77.5895, "north": 12.9746, "east": 77.6105},
            cached_osm_file=settings.simulation_path / "networks" / "osm_corridor.osm",
            compiled_osm_net_file=settings.simulation_path / "networks" / "osm_corridor.net.xml",
            fallback_net_file=settings.network_file,
            origin_node_id="W0",
            origin_name="Westside Ambulance Station (W0)",
            origin_role="Emergency Dispatch Staging Bay",
            dest_node_id="E0",
            dest_name="East Trauma Center Hospital",
            dest_role="Level-1 Emergency Receiving Hospital",
            moderate_speed_ratio=0.65,
            heavy_speed_ratio=0.35,
            moderate_halting_count=2,
            heavy_halting_count=4,
        )

    with cfg_path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    osm = raw.get("osm", {})
    origin = raw.get("origin", {})
    dest = raw.get("destination", {})
    thresh = raw.get("congestion_thresholds", {})

    return CorridorConfig(
        corridor_id=raw.get("corridor_id", "default_demo"),
        corridor_name=raw.get("corridor_name", "Central Hospital Emergency Arterial"),
        city=raw.get("city", "Demo Area"),
        description=raw.get("description", ""),
        osm_enabled=bool(osm.get("enabled", True)),
        overpass_url=osm.get("overpass_url", "https://overpass-api.de/api/interpreter"),
        timeout_sec=int(osm.get("timeout_sec", 25)),
        bbox=osm.get("bbox", {"south": 12.9685, "west": 77.5895, "north": 12.9746, "east": 77.6105}),
        cached_osm_file=_resolve_project_path(
            osm.get("cached_osm_file", "simulation/networks/osm_corridor.osm")
        ),
        compiled_osm_net_file=_resolve_project_path(
            osm.get("compiled_osm_net_file", "simulation/networks/osm_corridor.net.xml")
        ),
        fallback_net_file=_resolve_project_path(
            raw.get("fallback_network_file", "simulation/networks/corridor.net.xml")
        ),
        origin_node_id=origin.get("node_id", "W0"),
        origin_name=origin.get("name", "Westside Ambulance Station (W0)"),
        origin_role=origin.get("role", "Emergency Dispatch Staging Bay"),
        dest_node_id=dest.get("node_id", "E0"),
        dest_name=dest.get("name", "East Trauma Center Hospital"),
        dest_role=dest.get("role", "Level-1 Emergency Receiving Hospital"),
        moderate_speed_ratio=float(thresh.get("moderate_speed_ratio", 0.65)),
        heavy_speed_ratio=float(thresh.get("heavy_speed_ratio", 0.35)),
        moderate_halting_count=int(thresh.get("moderate_halting_count", 2)),
        heavy_halting_count=int(thresh.get("heavy_halting_count", 4)),
    )


def build_overpass_query(bbox: dict) -> str:
    s = bbox["south"]
    w = bbox["west"]
    n = bbox["north"]
    e = bbox["east"]
    return f"""[out:xml][timeout:25];
(
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|primary_link|secondary_link)$"]({s},{w},{n},{e});
  node["highway"="traffic_signals"]({s},{w},{n},{e});
);
(._;>;);
out body;
"""


def fetch_osm_road_geometry(
    config: CorridorConfig,
    settings: Settings,
) -> tuple[bool, str, Optional[Path]]:
    """Attempt to download OSM data via Overpass and compile with netconvert.

    Returns ``(success, message, osm_net_file_or_none)``.
    """
    if not config.osm_enabled:
        return False, "OpenStreetMap download is disabled in corridor_config.json.", None

    query = build_overpass_query(config.bbox)
    encoded = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(
        config.overpass_url,
        data=encoded,
        headers={"User-Agent": "AmbulanceGreenCorridorSimulator/1.0"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=config.timeout_sec) as resp:
            osm_xml = resp.read()
    except Exception as exc:
        msg = f"Overpass API unreachable ({exc}). Using clearly labeled generated test network."
        logger.info(msg)
        return False, msg, None

    if b"<osm" not in osm_xml or b"<way" not in osm_xml:
        msg = "Overpass returned no drivable road ways for the configured bounding box."
        return False, msg, None

    config.cached_osm_file.parent.mkdir(parents=True, exist_ok=True)
    config.cached_osm_file.write_bytes(osm_xml)

    # Compile downloaded OSM XML into a SUMO reference network via netconvert
    sumo_home = settings.resolve_sumo_home()
    netconvert_exe = str((sumo_home / "bin" / "netconvert.exe")) if sumo_home else "netconvert"
    if not Path(netconvert_exe).exists():
        netconvert_exe = "netconvert"

    cmd = [
        netconvert_exe,
        "--osm-files",
        str(config.cached_osm_file),
        "--output-file",
        str(config.compiled_osm_net_file),
        "--proj.utm",
        "true",
        "--geometry.remove",
        "true",
        "--roundabouts.guess",
        "true",
        "--no-turnarounds",
        "true",
        "--keep-edges.by-vclass",
        "passenger,emergency",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45, check=False)
        if proc.returncode != 0 or not config.compiled_osm_net_file.exists():
            return (
                False,
                f"Downloaded OSM XML but netconvert failed (exit {proc.returncode}): {proc.stderr.strip()[:200]}",
                None,
            )
    except Exception as exc:
        return False, f"Downloaded OSM XML but failed to run netconvert: {exc}", None

    return (
        True,
        f"Downloaded real OpenStreetMap geometry for {config.city} and compiled {config.compiled_osm_net_file.name}.",
        config.compiled_osm_net_file,
    )
