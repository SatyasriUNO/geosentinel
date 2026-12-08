"""OpenStreetMap roads, hospitals and named places through the Overpass API (no key)."""
from __future__ import annotations

import time
from collections import Counter

from .util import haversine_m, http_json, log

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

SPEED_KMH = {  # free-flow ambulance speeds by road class
    "motorway": 60, "trunk": 50, "primary": 40, "secondary": 35, "tertiary": 30,
    "unclassified": 25, "residential": 20, "living_street": 10, "road": 20, "track": 12,
}


def overpass(query: str, rounds: int = 3):
    """Try every public Overpass server; if all are busy, wait and go round again."""
    last = None
    for rnd in range(rounds):
        for url in ENDPOINTS:
            try:
                js = http_json(url, data={"data": query}, method="POST", timeout=200, retries=1)
                if "elements" not in js:
                    raise ValueError(js.get("remark", "no elements in reply"))
                return js
            except Exception as exc:  # noqa: BLE001
                log(f"   Overpass {url.split('/')[2]} busy: {str(exc)[:70]}")
                last = exc
        if rnd < rounds - 1:
            wait = 20 * (rnd + 1)
            log(f"   all OpenStreetMap servers busy, waiting {wait} s and trying again…")
            time.sleep(wait)
    raise RuntimeError(f"All Overpass servers failed: {last}")


def _bb(bbox):
    w, s, e, n = bbox
    return f"{s},{w},{n},{e}"


def fetch_roads(bbox, road_types: str):
    q = f'[out:json][timeout:180];way["highway"~"^({road_types})$"]({_bb(bbox)});out body geom;'
    js = overpass(q)
    ways = [el for el in js.get("elements", []) if el.get("type") == "way" and el.get("geometry")]
    return build_graph(ways)


def build_graph(ways):
    """Split ways at junctions -> compact graph of edges with geometry."""
    use = Counter()
    for w in ways:
        nodes = w["nodes"]
        use[nodes[0]] += 2
        use[nodes[-1]] += 2
        for nd in nodes:
            use[nd] += 1
    keep = {nd for nd, k in use.items() if k > 1}
    node_xy = {}
    edges = []
    for w in ways:
        hw = w.get("tags", {}).get("highway", "road").replace("_link", "")
        name = w.get("tags", {}).get("name", "")
        speed = SPEED_KMH.get(hw, 20)
        ids, geom = w["nodes"], w["geometry"]
        if len(ids) != len(geom):
            continue
        start = 0
        for i in range(1, len(ids)):
            if ids[i] in keep or i == len(ids) - 1:
                seg = geom[start:i + 1]
                length = sum(haversine_m(seg[k]["lat"], seg[k]["lon"], seg[k + 1]["lat"], seg[k + 1]["lon"])
                             for k in range(len(seg) - 1))
                u, v = ids[start], ids[i]
                if u != v and length > 0:
                    node_xy[u] = (seg[0]["lat"], seg[0]["lon"])
                    node_xy[v] = (seg[-1]["lat"], seg[-1]["lon"])
                    edges.append({
                        "u": u, "v": v, "len": round(length, 1), "hw": hw, "name": name,
                        "kmh": speed,
                        "geom": [[round(p["lat"], 6), round(p["lon"], 6)] for p in seg],
                    })
                start = i
    nodes = [{"id": k, "lat": v[0], "lon": v[1]} for k, v in node_xy.items()]
    return {"nodes": nodes, "edges": edges}


def fetch_pois_and_places(big_bbox, grid_bbox):
    """Hospitals/clinics (wide area) and named places (risk area) in ONE request."""
    bb = _bb(big_bbox)
    q = (f'[out:json][timeout:120];('
         f'nwr["amenity"~"^(hospital|clinic)$"]({bb});'
         f'nwr["healthcare"~"^(hospital|clinic)$"]({bb});'
         f'node["place"~"^(town|village|hamlet|suburb|neighbourhood|quarter|locality)$"]({_bb(grid_bbox)});'
         f');out tags center;')
    js = overpass(q)
    hosp_el = [el for el in js.get("elements", []) if "place" not in el.get("tags", {})]
    place_el = [el for el in js.get("elements", []) if "place" in el.get("tags", {})]
    return _hospitals(hosp_el), _places(place_el)


def _hospitals(elements):
    hosp, seen = [], set()
    for el in elements:
        lat = el.get("lat", el.get("center", {}).get("lat"))
        lon = el.get("lon", el.get("center", {}).get("lon"))
        if lat is None:
            continue
        t = el.get("tags", {})
        kind = "hospital" if "hospital" in (t.get("amenity", "") + t.get("healthcare", "")) else "clinic"
        name = t.get("name") or t.get("name:en") or ("Hospital" if kind == "hospital" else "Clinic")
        key = (round(lat, 4), round(lon, 4))
        if key in seen:
            continue
        seen.add(key)
        hosp.append({"name": name, "lat": lat, "lon": lon, "kind": kind})
    return hosp


def _places(elements):
    out = []
    for el in elements:
        t = el.get("tags", {})
        name = t.get("name:en") or t.get("name")
        if not name:
            continue
        pop = t.get("population", "")
        lat = el.get("lat", el.get("center", {}).get("lat"))
        lon = el.get("lon", el.get("center", {}).get("lon"))
        if lat is None:
            continue
        out.append({"name": name, "lat": lat, "lon": lon, "kind": t.get("place"),
                    "pop": int(pop) if str(pop).isdigit() else None})
    return out


SHELTER_KIND = {"school": "School", "college": "College", "community_centre": "Community hall",
                "townhall": "Town hall", "assembly_point": "Assembly point", "shelter": "Relief shelter"}


def fetch_shelters(bbox):
    """Buildings that serve as relief camps in India: schools, colleges, community halls, town halls."""
    bb = _bb(bbox)
    q = (f'[out:json][timeout:120];('
         f'nwr["amenity"~"^(school|college|community_centre|townhall)$"]({bb});'
         f'nwr["emergency"="assembly_point"]({bb});'
         f'nwr["social_facility"="shelter"]({bb});'
         f');out tags center;')
    js = overpass(q)
    out, seen = [], set()
    for el in js.get("elements", []):
        lat = el.get("lat", el.get("center", {}).get("lat"))
        lon = el.get("lon", el.get("center", {}).get("lon"))
        if lat is None:
            continue
        t = el.get("tags", {})
        k = t.get("amenity") or t.get("emergency") or t.get("social_facility") or "shelter"
        key = (round(lat, 4), round(lon, 4))
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": t.get("name:en") or t.get("name") or SHELTER_KIND.get(k, "Shelter"),
                    "lat": lat, "lon": lon, "kind": SHELTER_KIND.get(k, "Shelter")})
    return out
