"""Offline self-test: builds a cache from SYNTHETIC inputs into a temp folder so the engine,
server and dashboard can be exercised without internet. Never writes to data/cache.

    GEOSENTINEL_DATA=/tmp/gs-test python -m tests.mock_prefetch
"""
import math
import os
import sys

import numpy as np

assert "GEOSENTINEL_DATA" in os.environ, "set GEOSENTINEL_DATA to a temp folder first"
from geosentinel import landcover, osm, prefetch, terrain, weather  # noqa: E402
from geosentinel.config import ANTECEDENT_H, HOURS  # noqa: E402


def noise(shape, seed, scale):
    rng = np.random.default_rng(seed)
    from scipy import ndimage
    out = np.zeros(shape)
    for k, s in enumerate([scale, scale / 2, scale / 4]):
        out += ndimage.gaussian_filter(rng.standard_normal(shape), s) * (0.5 ** k)
    out -= out.min()
    return out / out.max()


def fake_dem(grid):
    lat0 = (grid.south + grid.north) / 2
    if lat0 > 12.5:   # Bengaluru: gentle plateau with lake hollows
        z = 880 + 45 * noise(grid.shape, 3, 14)
        yy, xx = np.mgrid[0:grid.ny, 0:grid.nx]
        for cy, cx in [(30, 40), (80, 90), (60, 20), (100, 50)]:
            z -= 14 * np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / 90)
    else:             # Wayanad: steep hills
        z = 700 + 1400 * noise(grid.shape, 1, 10) ** 1.3
    return z.astype("float32"), "SYNTHETIC test DEM"


def fake_lc(grid, up=5):
    lat0 = (grid.south + grid.north) / 2
    n = noise(grid.shape, 7, 6)
    fr = {k: np.zeros(grid.shape, "float32") for k in landcover.CLASSES}
    if lat0 > 12.5:
        fr["built"] = np.clip(0.4 + 0.6 * n, 0, 1).astype("float32")
        fr["water"] = (noise(grid.shape, 9, 4) > 0.86).astype("float32")
    else:
        fr["tree"] = np.clip(0.3 + 0.7 * n, 0, 1).astype("float32")
        fr["built"] = (n < 0.12).astype("float32") * 0.6
    return fr, "SYNTHETIC landcover"


def fake_roads(bbox, types):
    w, s, e, n = bbox
    ways, nid = [], 1
    rng = np.random.default_rng(5)
    lines = []
    for lat in np.linspace(s + 0.01, n - 0.01, 7):
        lines.append([(lat + 0.003 * math.sin(i), lo) for i, lo in enumerate(np.linspace(w, e, 25))])
    for lon in np.linspace(w + 0.01, e - 0.01, 7):
        lines.append([(la, lon + 0.003 * math.cos(i)) for i, la in enumerate(np.linspace(s, n, 25))])
    # snap crossings by rounding so lines share nodes rarely; add explicit junction ids per coordinate
    ids = {}
    for k, ln in enumerate(lines):
        nodes, geom = [], []
        for la, lo in ln:
            key = (round(la, 4), round(lo, 4))
            if key not in ids:
                ids[key] = nid
                nid += 1
            nodes.append(ids[key])
            geom.append({"lat": la, "lon": lo})
        ways.append({"type": "way", "nodes": nodes, "geometry": geom,
                     "tags": {"highway": ["primary", "secondary", "residential"][k % 3], "name": f"Test Road {k}"}})
    # connect crossings: add short connector ways between nearest nodes of H and V lines
    hs, vs = lines[:7], lines[7:]
    for a, ha in enumerate(hs):
        for b, vb in enumerate(vs):
            pa = min(ha, key=lambda p: abs(p[1] - vb[0][1]))
            pb = min(vb, key=lambda p: abs(p[0] - ha[0][0]))
            ways.append({"type": "way", "nodes": [ids[(round(pa[0], 4), round(pa[1], 4))], ids[(round(pb[0], 4), round(pb[1], 4))]],
                         "geometry": [{"lat": pa[0], "lon": pa[1]}, {"lat": pb[0], "lon": pb[1]}],
                         "tags": {"highway": "tertiary"}})
    return osm.build_graph(ways)


def fake_pois(bbox):
    w, s, e, n = bbox
    return [{"name": "Test General Hospital", "lat": (s + n) / 2 + 0.02, "lon": w + 0.05, "kind": "hospital"},
            {"name": "Test Clinic", "lat": (s + n) / 2 - 0.03, "lon": e - 0.06, "kind": "clinic"}]


def fake_places(bbox):
    w, s, e, n = bbox
    rng = np.random.default_rng(2)
    return [{"name": f"Place {i}", "lat": float(rng.uniform(s, n)), "lon": float(rng.uniform(w, e)),
             "kind": "village", "pop": int(rng.integers(300, 5000)) if i % 2 else None} for i in range(12)]


def fake_items(total, start="2026-12-06T00:00"):
    import datetime as dt
    t0 = dt.datetime.fromisoformat(start)
    n = ANTECEDENT_H + HOURS + 30
    times = [(t0 + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(n)]
    items = []
    for k in range(9):
        base = np.exp(-((np.arange(n) - (ANTECEDENT_H + 40)) ** 2) / 200.0)
        r = total * (0.8 + 0.05 * k) * base / base[ANTECEDENT_H:ANTECEDENT_H + HOURS].sum()
        items.append({"hourly": {"time": times, "precipitation": r.round(2).tolist(),
                                 "soil_moisture_9_to_27cm": [0.32] * n}})
    return items


def fake_live(bbox):
    pts = weather.sample_points(bbox)
    tot = 160 if (bbox[1] + bbox[3]) / 2 < 12.5 else 70
    out = weather._assemble(fake_items(tot), ANTECEDENT_H, "live", "SYNTHETIC forecast", pts)
    out["current"] = {"time": out["times"][0], "temp": 24.3, "feels": 25.1, "humidity": 82, "rain": 1.2,
                      "cloud": 90, "wind": 11, "wind_dir": 240, "code": 61, "text": "Light rain", "source": "test"}
    return out


def fake_replay(bbox, start):
    pts = weather.sample_points(bbox)
    tot = 420 if (bbox[1] + bbox[3]) / 2 < 12.5 else 150
    return weather._assemble(fake_items(tot, start[:10] + "T00:00"), ANTECEDENT_H, "replay", "SYNTHETIC replay", pts)


terrain.fetch_dem = fake_dem
landcover.fetch_landcover = fake_lc
osm.fetch_roads = fake_roads
osm.fetch_pois_and_places = lambda big, grid: (fake_pois(big), fake_places(grid))
osm.fetch_shelters = lambda big: [{"name": f"Test School {i}", "lat": big[1] + (big[3] - big[1]) * f, "lon": big[0] + (big[2] - big[0]) * g,
                                   "kind": "School"} for i, (f, g) in enumerate([(.2, .3), (.7, .2), (.5, .8), (.85, .6), (.3, .65)])]
weather.fetch_live = fake_live
weather.fetch_replay = fake_replay

if __name__ == "__main__":
    sys.exit(prefetch.main(sys.argv[1:]))
