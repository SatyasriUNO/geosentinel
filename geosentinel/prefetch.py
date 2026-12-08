"""Download and cache every dataset GeoSentinel needs.

    python -m geosentinel.prefetch                 # all regions, skip what is already cached
    python -m geosentinel.prefetch --region krpuram
    python -m geosentinel.prefetch --force         # re-download everything
    python -m geosentinel.prefetch --weather-only  # just refresh live + replay rain

Run it once with internet the night before. Commit data/cache to git and the demo works offline.
"""
from __future__ import annotations

import argparse
import sys
import time

import numpy as np
from scipy import ndimage

from . import landcover, osm, terrain, weather
from .config import REGIONS, grid_for, region_dir
from .util import load_json, log, save_json


def build_static(key, force=False):
    d = region_dir(key)
    if (d / "static.npz").exists() and not force:
        log(f"{key}: terrain + land cover already cached")
        return True
    reg = REGIONS[key]
    grid = grid_for(key)
    log(f"{key}: grid {grid.nx} x {grid.ny} cells at {grid.cell_m} m")
    log(f"{key}: downloading terrain (Copernicus DEM)…")
    dem, dem_src = terrain.fetch_dem(grid)
    log(f"   elevation {np.nanmin(dem):.0f}–{np.nanmax(dem):.0f} m · {dem_src}")
    log(f"{key}: downloading land cover (ESA WorldCover)…")
    fr, lc_src = landcover.fetch_landcover(grid)
    if fr is None:
        fr = landcover.defaults(grid, reg["hazard"])
    log(f"   tree {fr['tree'].mean():.0%} · built {fr['built'].mean():.0%} · water {fr['water'].mean():.1%}")
    log(f"{key}: computing slope, drainage, ponding…")
    t = terrain.derive(dem, grid.cell_m, reg["hazard"], fr["water"])
    dist_water = ndimage.distance_transform_edt(fr["water"] < 0.3) * grid.cell_m
    near_water = np.exp(-dist_water / 250.0).astype("float32")
    np.savez_compressed(
        d / "static.npz",
        elev=t["elev"], slope=t["slope"], conv=t["conv"], pond=t["pond"], acc=t["acc"], hand=t["hand"],
        shade=t["shade"], near_water=near_water,
        tree=fr["tree"], built=fr["built"], water=fr["water"], crop=fr["crop"],
    )
    save_json(d / "static_meta.json", {"grid": grid.to_dict(), "dem_source": dem_src, "landcover_source": lc_src,
                                       "built_at": time.strftime("%Y-%m-%d %H:%M")})
    return True


def build_osm(key, force=False):
    """Each OpenStreetMap layer is saved as soon as it arrives, so a busy server never costs you it twice."""
    d = region_dir(key)
    old = load_json(d / "osm.json") or {}
    if old and old.get("pois_ok", True) and old.get("shelters_ok") and not force:
        log(f"{key}: OpenStreetMap already cached")
        return True
    reg = REGIONS[key]
    w, s, e, n = reg["bbox"]
    m = reg["osm_margin"]
    big = (w - m, s - m, e + m, n + m)
    roads = None if force else (load_json(d / "osm_roads.json") or ({"nodes": old["nodes"], "edges": old["edges"]}
                                                                    if old.get("edges") else None))
    if roads is None:
        log(f"{key}: downloading roads from OpenStreetMap (can take 1–3 min)…")
        roads = osm.fetch_roads(big, reg["road_types"])
        save_json(d / "osm_roads.json", roads)
    else:
        log(f"{key}: roads already cached")
    log(f"   {len(roads['edges'])} road links, {len(roads['nodes'])} junctions")
    graph = dict(roads)
    graph["hospitals"], graph["places"] = old.get("hospitals", []), old.get("places", [])
    graph["pois_ok"] = bool(old.get("pois_ok", bool(old))) and not force
    graph["shelters"], graph["shelters_ok"] = old.get("shelters", []), bool(old.get("shelters_ok")) and not force
    if graph["pois_ok"]:
        log(f"{key}: hospitals and place names already cached")
    else:
        log(f"{key}: downloading hospitals and place names…")
        try:
            graph["hospitals"], graph["places"] = osm.fetch_pois_and_places(big, reg["bbox"])
            graph["pois_ok"] = True
            log(f"   {len(graph['hospitals'])} hospitals/clinics, {len(graph['places'])} named places")
        except Exception as exc:  # noqa: BLE001
            log(f"   hospitals/places not downloaded yet ({str(exc)[:60]}). The map works; re-run later to add them.")
        save_json(d / "osm.json", graph)
    if not graph["shelters_ok"]:
        log(f"{key}: downloading relief shelters (schools, community halls)…")
        try:
            graph["shelters"] = osm.fetch_shelters(big)
            graph["shelters_ok"] = True
            log(f"   {len(graph['shelters'])} shelters")
        except Exception as exc:  # noqa: BLE001 - optional: hospitals are used as evacuation points instead
            log(f"   shelters not downloaded yet ({str(exc)[:60]}); hospitals are used as evacuation points")
    save_json(d / "osm.json", graph)
    return graph["pois_ok"]


def build_weather(key, force=True):
    d = region_dir(key)
    reg = REGIONS[key]
    ok = True
    try:
        log(f"{key}: live forecast (Open-Meteo)…")
        live = weather.fetch_live(reg["bbox"])
        save_json(d / "weather_live.json", live)
        log(f"   next 72 h rain (area mean): {np.mean(np.sum(live['rain'], axis=0)):.0f} mm")
    except Exception as exc:  # noqa: BLE001
        ok = False
        log(f"   live forecast failed: {exc}")
    for rp_cfg in reg.get("replays", []):
        f = d / f"weather_replay_{rp_cfg['id']}.json"
        if f.exists() and not force:
            continue
        try:
            log(f"{key}: replay rainfall for {rp_cfg['label']} (ERA5)…")
            rp = weather.fetch_replay(reg["bbox"], rp_cfg["start"])
            save_json(f, rp)
            log(f"   replay 72 h rain (area mean): {np.mean(np.sum(rp['rain'], axis=0)):.0f} mm")
        except Exception as exc:  # noqa: BLE001
            ok = False
            log(f"   replay download failed: {exc}")
    return ok


def status():
    rows = []
    for key in REGIONS:
        d = region_dir(key)
        live = load_json(d / "weather_live.json", {})
        o = load_json(d / "osm.json") or {}
        reps = REGIONS[key].get("replays", [])
        have = sum((d / f"weather_replay_{r['id']}.json").exists() for r in reps)
        rows.append((key, (d / "static.npz").exists(), bool(o.get("edges")), len(o.get("hospitals", [])),
                     live.get("fetched_at", "—"), f"{have}/{len(reps)}"))
    print("\nregion     terrain  roads  hospitals  replay  live-forecast fetched")
    for k, a, b, hc, lf, rp in rows:
        print(f"{k:10} {'yes' if a else 'NO ':7}  {'yes' if b else 'NO ':5}  {hc:<9}  {rp:6}  {lf}")
    print()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Download and cache GeoSentinel data")
    ap.add_argument("--region", choices=list(REGIONS), help="only this region")
    ap.add_argument("--force", action="store_true", help="re-download even if cached")
    ap.add_argument("--weather-only", action="store_true", help="only refresh rainfall")
    ap.add_argument("--status", action="store_true", help="show what is cached and exit")
    a = ap.parse_args(argv)
    if a.status:
        status()
        return 0
    keys = [a.region] if a.region else list(REGIONS)
    failed = []
    for key in keys:
        steps = [] if a.weather_only else [("terrain", build_static), ("OpenStreetMap", build_osm)]
        for name, fn in steps:
            try:
                if not fn(key, a.force):
                    failed.append(f"{key} {name}")
            except Exception as exc:  # noqa: BLE001 - keep going: other steps don't depend on this one
                failed.append(f"{key} {name}")
                log(f"{key}: {name} FAILED – {exc}")
        try:
            if not build_weather(key, force=a.force or a.weather_only):
                failed.append(f"{key} weather")
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{key} weather")
            log(f"{key}: weather FAILED – {exc}")
    status()
    if failed:
        log("Some steps failed: " + ", ".join(failed) + ". Re-run the same command; finished steps are skipped.")
        return 1
    log("All data cached. Start the app with:  python -m geosentinel.server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
