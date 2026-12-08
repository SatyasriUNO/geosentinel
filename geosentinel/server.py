"""GeoSentinel web server.

    python -m geosentinel.server            # http://localhost:8000
    python -m geosentinel.server --port 8080 --host 0.0.0.0 --no-browser
"""
from __future__ import annotations

import argparse
import threading
import time
import webbrowser
from collections import OrderedDict

import numpy as np
import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config, models, weather, physics
from .config import REGIONS, STATIC, region_dir
from .engine import LEVELS, Region
from .util import UA, log, save_json

app = FastAPI(title="GeoSentinel", version="1.0")
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

REG: dict[str, Region] = {}
ERR: dict[str, str] = {}
STATUS = {"last_refresh": None, "last_error": None, "online": None}
_tiles: "OrderedDict[str, bytes]" = OrderedDict()
_radar = {"t": 0.0, "js": None}


def load_regions():
    for key in REGIONS:
        try:
            t = time.time()
            REG[key] = Region(key)
            ERR.pop(key, None)
            log(f"{key}: loaded ({REG[key].grid.nx}x{REG[key].grid.ny} cells, {len(REG[key].net.edges)} road links) "
                f"in {time.time() - t:.1f}s")
        except Exception as exc:  # noqa: BLE001
            ERR[key] = str(exc)
            log(f"{key}: NOT available – {exc}")


def refresh_loop():
    while True:
        for key, reg in list(REG.items()):
            try:
                live = weather.fetch_live(reg.cfg["bbox"])
                save_json(region_dir(key) / "weather_live.json", live)
                STATUS.update(online=True, last_error=None)
            except Exception as exc:  # noqa: BLE001 - offline is fine, we keep the cache
                STATUS.update(online=False, last_error=str(exc)[:160])
                log(f"{key}: live refresh failed, using cached forecast ({str(exc)[:80]})")
            warm(reg)
        STATUS["last_refresh"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        time.sleep(max(1, config.REFRESH_MINUTES) * 60)


def warm(reg):
    done = []
    for mode in ["live"] + [f"replay:{r['id']}" for r in reg.cfg.get("replays", [])]:
        try:
            done.append(reg.scenario(mode, 1.0))
        except Exception as exc:  # noqa: BLE001
            log(f"{reg.key}: {mode} not ready – {exc}")

    def ens():
        for sc in done:
            try:
                sc.ensemble()
            except Exception as exc:  # noqa: BLE001
                log(f"{reg.key}: ensemble failed – {exc}")
    threading.Thread(target=ens, daemon=True).start()


def get(key: str) -> Region:
    if key not in REG:
        raise HTTPException(404, ERR.get(key, f"Unknown region {key}"))
    return REG[key]


def scen(region, mode, mult):
    try:
        return get(region).scenario(mode, mult)
    except (FileNotFoundError, KeyError) as exc:
        raise HTTPException(409, exc.args[0] if exc.args else str(exc)) from exc


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/sim")
def sim():
    return FileResponse(STATIC / "sim.html")


@app.get("/cansat")
def cansat_cad():
    return FileResponse(STATIC / "cansat.html")


@app.get("/api/regions")
def regions():
    out = [REG[k].info() for k in REGIONS if k in REG]
    missing = [{"key": k, "name": REGIONS[k]["name"], "error": ERR[k]} for k in REGIONS if k in ERR]
    return {"regions": out, "missing": missing, "owm": bool(config.OWM_API_KEY),
            "telegram": bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID), "status": STATUS}


@app.get("/api/roads")
def roads(region: str):
    return JSONResponse({"edges": get(region).roads()}, headers={"Cache-Control": "max-age=3600"})


@app.get("/api/hospitals")
def hospitals(region: str):
    net = get(region).net
    return {"hospitals": net.hospitals,
            "shelters": [{k: v for k, v in x.items() if k not in ("node", "cell")} for x in net.shelters]}


# ----------------------------------------------------------------------------- CanSat probes
@app.get("/api/cansat")
def cansat_list(region: str):
    return get(region).probes.public()


@app.post("/api/cansat/deploy")
def cansat_deploy(region: str, lat: float, lon: float, h: int = 0, mode: str = "live", mult: float = 1.0):
    reg = get(region)
    sc = scen(region, mode, mult)
    try:
        probe, packets = reg.probes.simulate(reg, sc, int(np.clip(h, 0, len(sc.P) - 1)), lat, lon)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    threading.Thread(target=reg.scenario, args=(mode, mult), daemon=True).start()   # fuse in the background
    return {"probe": probe, "packets": packets}


@app.post("/api/cansat/telemetry")
async def cansat_telemetry(request: Request, region: str | None = None):
    """Real hardware sends one JSON packet (or a list) here. See firmware/ and tools/fake_cansat.py."""
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Body must be JSON: {exc}") from exc
    pkts = body if isinstance(body, list) else [body]
    refit = set()
    for pkt in pkts:
        if not isinstance(pkt, dict):
            continue
        key = region or pkt.get("region")
        if key not in REG and pkt.get("lat") is not None:
            for k, r in REG.items():
                w, s_, e, n = r.cfg["bbox"]
                if s_ <= float(pkt["lat"]) <= n and w <= float(pkt["lon"]) <= e:
                    key = k
        if key not in REG:
            key = next(iter(REG), None)
        if key is None:
            raise HTTPException(503, "No region loaded")
        if REG[key].probes.ingest(pkt, REG[key]):
            refit.add(key)
    for key in refit:
        threading.Thread(target=warm, args=(REG[key],), daemon=True).start()
    return {"ok": True, "received": len(pkts), "model_update": sorted(refit)}


_demos: dict = {}


def _demo_stream(key, lat, lon, alarm, stop):
    """Simulated hardware: the same packets the ESP32 firmware sends, fed through the real ingest path."""
    import math
    import random
    reg = REG[key]
    r, c = reg.grid.cell_of(lat, lon)
    elev = float(reg.st["elev"][int(r), int(c)]) if r >= 0 else 900.0
    pid = "CANSAT-DEMO"
    alt, t = 120.0, 0
    flood = reg.hazard == "flood"
    while alt > 0 and not stop.is_set():
        msl = elev + alt
        reg.probes.ingest({"id": pid, "source": "demo", "phase": "descent", "alt_m": round(alt, 1), "alt_msl": round(msl, 1),
                           "pressure_hpa": round(1013.25 * (1 - 2.25577e-5 * msl) ** 5.25588 + random.gauss(0, .05), 2),
                           "temp_c": round(26 - 0.0065 * msl + random.gauss(0, .05), 2),
                           "humidity": round(72 + alt * 0.02 + random.gauss(0, .3), 1), "vz": round(-6.4 + random.gauss(0, .2), 2),
                           "lat": round(lat + t * 0.000004, 6), "lon": round(lon + t * 0.000003, 6), "batt_v": 4.11}, reg)
        alt -= 6.4
        t += 1
        stop.wait(1.0)
    tilt, water, soil = 0.3, 0.0, 34.0
    for i in range(150):
        if stop.is_set():
            break
        if alarm and i >= 4:
            if flood:
                water = min(65.0, water + 7 + random.gauss(0, 1))
            else:
                tilt = min(8.5, tilt + 0.12 + random.gauss(0, .02))
            soil = min(92.0, soil + 0.6)
        if reg.probes.ingest({"id": pid, "source": "demo", "phase": "ground", "alt_m": 0,
                              "lat": round(lat + t * 0.000004, 6), "lon": round(lon + t * 0.000003, 6),
                              "soil_pct": round(soil + random.gauss(0, .5), 1), "tilt_deg": round(tilt + random.gauss(0, .05), 2),
                              "vib_g": round(0.02 + (0.18 if tilt > 3 else 0) + abs(random.gauss(0, .01)), 3),
                              "water_cm": round(max(0.0, water + random.gauss(0, .4)), 1), "temp_c": 25.2, "humidity": 88,
                              "batt_v": round(4.08 - i * 0.0004, 3)}, reg):
            threading.Thread(target=warm, args=(reg,), daemon=True).start()
        stop.wait(2.0)


@app.post("/api/cansat/demo")
def cansat_demo(region: str, lat: float, lon: float, alarm: bool = True):
    """Start a simulated hardware probe at (lat, lon). It streams in real time like the ESP32 would."""
    get(region)
    old = _demos.pop(region, None)
    if old:
        old.set()
    stop = threading.Event()
    _demos[region] = stop
    threading.Thread(target=_demo_stream, args=(region, lat, lon, alarm, stop), daemon=True).start()
    return {"ok": True, "id": "CANSAT-DEMO"}


@app.post("/api/cansat/clear")
def cansat_clear(region: str):
    stop = _demos.pop(region, None)
    if stop:
        stop.set()
    get(region).probes.clear()
    return {"ok": True}


@app.get("/api/alert_text")
def alert_text(region: str, h: int = 0, mode: str = "live", mult: float = 1.0):
    return scen(region, mode, mult).alert_texts(h)


@app.get("/api/state")
def state(region: str, mode: str = "live", mult: float = 1.0):
    return scen(region, mode, mult).state()


@app.get("/api/hour")
def hour(region: str, h: int, mode: str = "live", mult: float = 1.0):
    return scen(region, mode, mult).hour(h)


@app.get("/api/risk.png")
def risk_png(region: str, h: int, mode: str = "live", mult: float = 1.0):
    return Response(scen(region, mode, mult).png(h), media_type="image/png",
                    headers={"Cache-Control": "max-age=300"})


@app.get("/api/hillshade.png")
def hillshade(region: str):
    return Response(get(region).hillshade_png(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/explain")
def explain(region: str, lat: float, lon: float, h: int = 0, mode: str = "live", mult: float = 1.0):
    reg = get(region)
    sc = scen(region, mode, mult)
    r, c = reg.grid.cell_of(lat, lon)
    r, c = int(r), int(c)
    if r < 0:
        raise HTTPException(400, "Point is outside the analysis area")
    h = int(np.clip(h, 0, len(sc.P) - 1))
    terms, bias, facts = models.explain(reg.st, sc.rf, h, reg.hazard, r, c)
    p = float(sc.P[h][r * reg.grid.nx + c]) / 255
    cm = reg.grid.cell_m
    if reg.hazard == "landslide":
        pf, fs, m = physics.pfail_cell(reg.st, sc.rf, h, cm, r, c)
        phys = {"method": "Infinite-slope Factor of Safety (Monte Carlo, 600 samples)", "fs": round(fs, 2),
                "p_fail": round(pf, 2), "saturation": round(m, 2)}
    else:
        q, depth = physics.flood_depth(reg.st, sc.rf, h, cm)
        cn = physics.curve_number(reg.st)
        phys = {"method": "SCS Curve Number runoff + ponding", "cn": round(float(cn[r, c])),
                "runoff_mm": round(float(q[r, c]), 1), "depth_cm": round(float(depth[r, c]))}
    phys["threshold"] = sc.phys[h]["thr"]
    return {"p": round(p, 3), "terms": terms, "bias": bias, "facts": facts, "phys": phys,
            "elev": round(float(reg.st["elev"][r, c])), "hazard": reg.hazard}


@app.get("/api/ensemble")
def ensemble(region: str, mode: str = "live", mult: float = 1.0):
    """24-member rain ensemble: confidence band and chance of each alert level (about 2 s the first time)."""
    return scen(region, mode, mult).ensemble()


@app.get("/api/radar")
def radar():
    if time.time() - _radar["t"] > 300 or _radar["js"] is None:
        try:
            r = requests.get("https://api.rainviewer.com/public/weather-maps.json", timeout=10, headers=UA)
            r.raise_for_status()
            _radar.update(t=time.time(), js=r.json())
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(503, f"Radar unavailable: {exc}") from exc
    return _radar["js"]


@app.get("/tiles/owm/{layer}/{z}/{x}/{y}.png")
def owm_tile(layer: str, z: int, x: int, y: int):
    if not config.OWM_API_KEY or layer not in {"precipitation_new", "clouds_new", "wind_new", "temp_new"}:
        raise HTTPException(404, "OpenWeatherMap key not set")
    k = f"{layer}/{z}/{x}/{y}"
    if k not in _tiles:
        try:
            r = requests.get(f"https://tile.openweathermap.org/map/{layer}/{z}/{x}/{y}.png",
                             params={"appid": config.OWM_API_KEY}, timeout=10, headers=UA)
            r.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, str(exc)) from exc
        _tiles[k] = r.content
        if len(_tiles) > 800:
            _tiles.popitem(last=False)
    return Response(_tiles[k], media_type="image/png", headers={"Cache-Control": "max-age=600"})


@app.post("/api/alert")
def send_alert(region: str, h: int = 0, mode: str = "live", mult: float = 1.0):
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        raise HTTPException(400, "Telegram is not set up. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env")
    texts = scen(region, mode, mult).alert_texts(int(h))
    lines = ["\n\n".join(t["text"] for t in texts.values())]
    try:
        r = requests.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
                          json={"chat_id": config.TELEGRAM_CHAT_ID, "text": "\n".join(lines)}, timeout=15)
        js = r.json()
        if not js.get("ok"):
            raise HTTPException(502, f"Telegram said: {js.get('description')}")
    except requests.RequestException as exc:
        raise HTTPException(502, f"Telegram unreachable: {exc}") from exc
    return {"ok": True}


@app.get("/api/health")
def health():
    return {"ok": True, "regions": list(REG), "errors": ERR, "status": STATUS}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--offline", action="store_true", help="never call weather APIs; use the cache only")
    a = ap.parse_args(argv)
    import uvicorn

    load_regions()
    if not REG:
        log("No region data found. Run first:  python -m geosentinel.prefetch")
    if not a.offline:
        threading.Thread(target=refresh_loop, daemon=True).start()
    else:
        for reg in REG.values():
            threading.Thread(target=warm, args=(reg,), daemon=True).start()
    url = f"http://{'localhost' if a.host in ('127.0.0.1', '0.0.0.0') else a.host}:{a.port}"
    log(f"GeoSentinel running at {url}   (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
