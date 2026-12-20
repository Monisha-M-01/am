"""Download and cache real OpenStreetMap roads, signals, and hospitals for Bengaluru.

Usage:
    python scripts/fetch_bengaluru_osm.py
"""

from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NET_DIR = ROOT / "simulation" / "networks"
OSM_OUT = NET_DIR / "bengaluru_osm.osm"
HOSP_OUT = NET_DIR / "bengaluru_hospitals.json"

# Central Bengaluru: MG Road / Shivajinagar / Richmond Town / Halasuru / Indiranagar edge
# Compact enough for crisp, fast SUMO simulation (~2.2 km x 2.6 km) yet rich with real
# curved arterials, turns, intersections, traffic signals, and major hospitals.
BBOX = {
    "south": 12.9580,
    "west": 77.5900,
    "north": 12.9860,
    "east": 77.6240,
}

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

ROAD_QUERY = """[out:xml][timeout:60];
(
  way["highway"~"^(trunk|primary|secondary|tertiary|trunk_link|primary_link|secondary_link|tertiary_link|unclassified|residential)$"]({south},{west},{north},{east});
  node["highway"="traffic_signals"]({south},{west},{north},{east});
);
(._;>;);
out body;
""".format(**BBOX)

HOSPITAL_QUERY = """[out:json][timeout:45];
(
  node["amenity"="hospital"]({south},{west},{north},{east});
  way["amenity"="hospital"]({south},{west},{north},{east});
  relation["amenity"="hospital"]({south},{west},{north},{east});
);
out center tags;
""".format(**BBOX)


def post_overpass(query: str, timeout: int = 60) -> bytes:
    encoded = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Exception | None = None
    for url in OVERPASS_URLS:
        try:
            print(f"Querying {url} ...")
            req = urllib.request.Request(
                url,
                data=encoded,
                headers={"User-Agent": "AmbulanceGreenCorridor-BengaluruDemo/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if data:
                    return data
        except Exception as exc:
            last_err = exc
            print(f"  Failed on {url}: {exc}")
    raise RuntimeError(f"All Overpass endpoints failed: {last_err}")


def main() -> int:
    NET_DIR.mkdir(parents=True, exist_ok=True)

    print("1) Fetching Bengaluru road network & traffic signals from OpenStreetMap...")
    osm_bytes = post_overpass(ROAD_QUERY, timeout=75)
    if b"<way" not in osm_bytes:
        print("ERROR: No road ways returned.")
        return 1
    OSM_OUT.write_bytes(osm_bytes)
    print(f"   Saved {len(osm_bytes):,} bytes -> {OSM_OUT}")

    print("2) Fetching Bengaluru hospitals from OpenStreetMap...")
    hosp_bytes = post_overpass(HOSPITAL_QUERY, timeout=60)
    raw = json.loads(hosp_bytes.decode("utf-8"))
    hospitals = []
    seen_names: set[str] = set()
    for el in raw.get("elements", []):
        tags = el.get("tags", {})
        name = tags.get("name") or tags.get("name:en")
        lat = el.get("lat") if "lat" in el else (el.get("center") or {}).get("lat")
        lon = el.get("lon") if "lon" in el else (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        incomplete = not bool(name)
        display_name = name.strip() if name else f"Unnamed Hospital (OSM {el.get('type')}/{el.get('id')})"
        dedupe_key = display_name.lower()
        if dedupe_key in seen_names:
            continue
        seen_names.add(dedupe_key)
        hospitals.append(
            {
                "id": f"osm_{el.get('type')}_{el.get('id')}",
                "name": display_name,
                "lat": round(float(lat), 6),
                "lon": round(float(lon), 6),
                "emergency_tag": tags.get("emergency"),
                "address": tags.get("addr:full") or tags.get("addr:street") or None,
                "source": "osm_overpass_cached",
                "metadata_incomplete": incomplete or (tags.get("emergency") is None and tags.get("addr:street") is None),
            }
        )

    payload = {
        "city": "Bengaluru, India",
        "bbox": BBOX,
        "source": "osm_overpass_cached",
        "count": len(hospitals),
        "hospitals": hospitals,
    }
    HOSP_OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"   Saved {len(hospitals)} hospitals -> {HOSP_OUT}")
    for h in hospitals[:10]:
        print(f"   - {h['name']} ({h['lat']}, {h['lon']}) emergency={h['emergency_tag']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
