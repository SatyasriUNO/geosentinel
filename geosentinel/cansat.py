"""GeoSentinel Probe: a CanSat dropped by drone where there are no rain gauges.

Descent  : BME280 pressure/temperature/humidity, GPS drift, descent rate (parachute).
On ground: soil moisture, tilt/vibration (slope creep), water depth (flood), battery.

Two ways probes get in:
  * simulate()  – the dashboard's "Deploy CanSat" button (physics-based, uses the region's real DEM,
                  live weather and model state, clearly marked source="sim").
  * ingest()    – real hardware POSTs JSON packets to /api/cansat/telemetry (source="hw").

fusion_shift() turns ground readings into a local correction of the hazard model, so a probe makes
the map sharper around it: wetter-than-forecast soil or a tilt event raises risk; dry soil lowers it.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque

import numpy as np

from .config import region_dir
from .util import load_json, save_json

DROP_AGL = 400.0      # drone release height, m above ground
V_TERMINAL = 6.5      # parachute descent rate, m/s


# Per-channel noise: measurement sigma (sensor datasheet-ish), process noise on the rate, and the
# rate (units per minute) above which a trend counts as "moving".
KF_CH = {"tilt_deg": (0.08, 0.0015, 0.15), "water_cm": (0.6, 0.01, 2.0), "soil_vwc": (0.004, 0.0001, 0.004)}


class TrendFilter:
    """Kalman filter (value + rate) with spike rejection and a CUSUM change detector.

    * Kalman: smooths sensor noise and estimates how fast the value is changing.
    * Gate  : a reading more than 6 sigma from the prediction is treated as a glitch and dropped.
    * CUSUM : adds up how much the rate exceeds the "moving" limit; crossing h raises an alarm long
              before a fixed threshold (e.g. tilt > 3 degrees) would.
    """

    def __init__(self, st=None):
        self.st = st or {}

    def update(self, ch, z, t):
        sig, qv, move = KF_CH[ch]
        s = self.st.get(ch)
        if s is None:
            self.st[ch] = {"x": z, "v": 0.0, "P": [[sig ** 2, 0.0], [0.0, (move / 60) ** 2]], "t": t, "g": 0.0,
                           "alarm": False, "alarm_t": None, "n": 1, "rej": 0}
            return self.st[ch]
        dt = max(0.2, t - s["t"])
        x, v = s["x"] + s["v"] * dt, s["v"]
        (a, b), (c, d) = s["P"]
        q = qv ** 2
        a, b, c, d = a + dt * (b + c) + dt * dt * d + q * dt ** 3 / 3, b + dt * d + q * dt * dt / 2, c + dt * d + q * dt * dt / 2, d + q * dt
        S = a + sig ** 2
        nu = z - x
        if abs(nu) / np.sqrt(S) > 6 and s["n"] > 3 and s.get("streak", 0) < 2:
            # one odd reading is a glitch; three in a row is a real jump, so the filter accepts it
            s["rej"] += 1
            s["streak"] = s.get("streak", 0) + 1
            s.update(x=x, v=v, P=[[a, b], [c, d]], t=t)
            return s
        if s.get("streak", 0) >= 2:
            a, d = a + nu * nu, d + (nu / dt) ** 2
            S = a + sig ** 2
        s["streak"] = 0
        k0, k1 = a / S, c / S
        x, v = x + k0 * nu, v + k1 * nu
        a, b, c, d = (1 - k0) * a, (1 - k0) * b, c - k1 * a, d - k1 * b
        rate_min = v * 60
        if s["n"] >= 5:                                         # let the filter settle first
            zr = (v - move / 60) / max(np.sqrt(max(d, 1e-12)), 1e-9)   # how sure we are the rate beats the limit
            s["g"] = max(0.0, s["g"] + float(np.clip(zr, -3, 3)) - 0.5)  # CUSUM, drift 0.5
        if s["g"] > 5 and not s["alarm"]:
            s["alarm"], s["alarm_t"] = True, t
        if s["g"] == 0:
            s["alarm"] = False
        s.update(x=x, v=v, P=[[a, b], [c, d]], t=t, n=s["n"] + 1)
        return s

    def public(self):
        return {ch: {"value": round(s["x"], 4), "rate_min": round(s["v"] * 60, 4), "alarm": s["alarm"],
                     "alarm_t": s["alarm_t"], "cusum": round(s["g"], 2), "rejected": s["rej"]} for ch, s in self.st.items()}


def _filter_ground(p, pkt, g):
    tf = TrendFilter(p.get("kf"))
    t = float(pkt.get("t") or time.time())
    for ch in KF_CH:
        tf.update(ch, float(g[ch]), t)
    p["kf"] = tf.st
    p["trend"] = tf.public()
    out = dict(g)
    for ch in KF_CH:
        out[ch] = round(max(0.0, tf.st[ch]["x"]), 4)
    out["creep"] = bool(tf.st["tilt_deg"]["alarm"] and tf.st["tilt_deg"]["v"] > 0)
    out["rising"] = bool(tf.st["water_cm"]["alarm"] and tf.st["water_cm"]["v"] > 0)
    return out


def pressure_hpa(alt_msl):
    return 1013.25 * (1 - 2.25577e-5 * alt_msl) ** 5.25588


class ProbeStore:
    def __init__(self, key: str):
        self.key = key
        self.path = region_dir(key) / "probes.json"
        self.lock = threading.Lock()
        saved = load_json(self.path, {}) or {}
        self.probes: dict = saved.get("probes", {})
        self.history: dict = {pid: deque(p.pop("history", []), maxlen=400) for pid, p in self.probes.items()}
        self.version = int(saved.get("version", 0))

    def _save(self):
        out = {pid: dict(p, history=list(self.history.get(pid, []))[-120:]) for pid, p in self.probes.items()}
        save_json(self.path, {"probes": out, "version": self.version})

    def snapshot(self):
        with self.lock:
            return [{k: v for k, v in p.items() if k != "kf"} for p in self.probes.values() if p.get("ground")]

    def public(self):
        with self.lock:
            return {"version": self.version,
                    "probes": [dict({k: v for k, v in p.items() if k != "kf"}, history=list(self.history.get(pid, []))[-90:])
                               for pid, p in self.probes.items()]}

    def clear(self):
        with self.lock:
            self.probes.clear()
            self.history.clear()
            self.version += 1
            self._save()

    # ------------------------------------------------------------------ hardware
    def ingest(self, pkt: dict, region):
        """One packet from real hardware. Returns True when the model should be re-run."""
        pid = str(pkt.get("id") or "CANSAT-HW")[:24]
        now = time.time()
        with self.lock:
            p = self.probes.setdefault(pid, {"id": pid, "source": pkt.get("source", "hw"), "deployed_at": now, "phase": "descent",
                                             "lat": None, "lon": None, "ground": None, "last": None})
            for k in ("lat", "lon"):
                if pkt.get(k) is not None:
                    p[k] = float(pkt[k])
            if p["lat"] is None:
                c = region.info()["center"]
                p["lat"], p["lon"] = c
            pkt = dict(pkt, t=round(now, 1))
            p["last"] = pkt
            p["seen"] = now
            p["phase"] = pkt.get("phase", p["phase"])
            self.history.setdefault(pid, deque(maxlen=400)).append(pkt)
            changed = False
            if p["phase"] == "ground":
                g = _filter_ground(p, pkt, _ground_from_packet(pkt))
                old = p.get("ground") or {}
                if (not old or abs(g["soil_vwc"] - old.get("soil_vwc", 0)) > 0.03
                        or (g["tilt_deg"] > 3) != (old.get("tilt_deg", 0) > 3)
                        or g["creep"] != old.get("creep", False) or g["rising"] != old.get("rising", False)
                        or abs(g["water_cm"] - old.get("water_cm", 0)) > 5):
                    p["ground"] = g
                    self.version += 1
                    changed = True
                else:
                    p["ground"] = g
            self._save()
            return changed

    # ------------------------------------------------------------------ simulation
    def simulate(self, region, scenario, h: int, lat: float, lon: float):
        g = region.grid
        r, c = g.cell_of(lat, lon)
        r, c = int(r), int(c)
        if r < 0:
            raise ValueError("Drop point is outside the analysis area")
        st = region.st
        ground = float(st["elev"][r, c])
        cur = (scenario.wx.get("current") or {})
        t_ground = cur.get("temp") if cur.get("temp") is not None else (24.0 if region.hazard == "flood" else 21.0)
        rh_ground = cur.get("humidity") if cur.get("humidity") is not None else 80.0
        wind = (cur.get("wind") or 8.0) / 3.6
        wdir = math.radians((cur.get("wind_dir") or 240.0) + 180.0)   # wind blows TOWARDS this bearing
        rng = np.random.default_rng(int(abs(lat * 1e5) + abs(lon * 1e5)) % 2**31)
        pid = f"PROBE-{len(self.probes) + 1:02d}"
        packets, alt, t, vz = [], DROP_AGL, 0.0, 0.0
        plat, plon = lat, lon
        while alt > 0:
            vz = min(V_TERMINAL, vz + 9.81 * 0.5) if t < 2 else V_TERMINAL + rng.normal(0, 0.25)
            drift = wind * 0.8
            plat += drift * math.cos(wdir) / 111_320
            plon += drift * math.sin(wdir) / (111_320 * math.cos(math.radians(lat)))
            msl = ground + alt
            packets.append({
                "id": pid, "t": round(t, 1), "phase": "descent", "alt_m": round(alt, 1), "alt_msl": round(msl, 1),
                "pressure_hpa": round(pressure_hpa(msl) + rng.normal(0, 0.06), 2),
                "temp_c": round(t_ground - 0.0065 * alt + rng.normal(0, 0.08), 2),
                "humidity": round(min(100, rh_ground + 0.012 * alt + rng.normal(0, 0.4)), 1),
                "vz": round(-vz, 2), "lat": round(plat, 6), "lon": round(plon, 6), "batt_v": round(4.12 - t * 0.0004, 3),
            })
            alt -= vz
            t += 1.0
        rr, cc = g.cell_of(plat, plon)
        rr, cc = (int(rr), int(cc)) if rr >= 0 else (r, c)
        k = rr * g.nx + cc
        p_cell = float(scenario.P[h][k]) / 255.0
        model_rel = scenario.rf.moisture(h)
        # "Truth" the model cannot see: hollows and drainage lines hold more water than the forecast assumes.
        anomaly = 0.10 * max(0.0, float(st["conv"][rr, cc])) + 0.05 * min(1.0, math.log10(float(st["acc"][rr, cc])) / 3)
        soil_vwc = float(np.clip(0.15 + 0.30 * model_rel + anomaly + rng.normal(0, 0.015), 0.05, 0.55))
        if region.hazard == "landslide":
            tilt = float(rng.uniform(4.0, 9.0)) if p_cell > 0.55 else float(abs(rng.normal(0.4, 0.2)))
            water = 0.0
        else:
            tilt = float(abs(rng.normal(0.3, 0.15)))
            water = float(np.clip(15 + 70 * (p_cell - 0.5) / 0.5 + rng.normal(0, 3), 0, 120)) if p_cell > 0.5 else 0.0
        vib = round(0.02 + (0.15 if tilt > 3 else 0) + abs(rng.normal(0, 0.01)), 3)
        for i in range(8):
            packets.append({"id": pid, "t": round(t + i * 5, 1), "phase": "ground", "alt_m": 0.0,
                            "alt_msl": round(ground, 1), "pressure_hpa": round(pressure_hpa(ground), 2),
                            "temp_c": round(t_ground + rng.normal(0, 0.05), 2), "humidity": round(min(100, rh_ground), 1),
                            "soil_vwc": round(soil_vwc + rng.normal(0, 0.003), 3), "tilt_deg": round(tilt + rng.normal(0, 0.1), 2),
                            "vib_g": vib, "water_cm": round(water, 1), "lat": round(plat, 6), "lon": round(plon, 6),
                            "batt_v": round(4.1 - i * 0.001, 3)})
        tmp = {}
        for pk in packets:
            if pk["phase"] == "ground":
                gr = _filter_ground(tmp, pk, _ground_from_packet(pk))
        probe = {"id": pid, "source": "sim", "kf": tmp["kf"], "trend": tmp["trend"], "deployed_at": time.time(), "phase": "ground", "lat": plat, "lon": plon,
                 "drop": [lat, lon], "elev": round(ground), "model_p": round(p_cell, 3),
                 "ground": gr, "last": packets[-1]}
        with self.lock:
            self.probes[pid] = probe
            self.history[pid] = deque(packets, maxlen=400)
            self.version += 1
            self._save()
        return probe, packets


def _ground_from_packet(pkt):
    if pkt.get("soil_vwc") is not None:
        vwc = float(pkt["soil_vwc"])
    elif pkt.get("soil_pct") is not None:       # raw capacitive sensor reading mapped to 0–100 %
        vwc = 0.05 + 0.45 * float(pkt["soil_pct"]) / 100.0
    else:
        vwc = 0.25
    return {"soil_vwc": round(float(np.clip(vwc, 0, 0.6)), 3), "tilt_deg": float(pkt.get("tilt_deg") or 0.0),
            "vib_g": float(pkt.get("vib_g") or 0.0), "water_cm": float(pkt.get("water_cm") or 0.0)}


def fusion_shift(region, probes, rf, h):
    """Logit-space correction field (grid shape) from probe ground readings at hour h."""
    if not probes:
        return None
    g = region.grid
    lats, lons = g.centers()
    yy = (lats[:, None] - 0 * lons[None, :]) * 111_320
    xx = (0 * lats[:, None] + lons[None, :]) * 111_320 * math.cos(math.radians(float(lats.mean())))
    shift = np.zeros(g.shape, dtype="float32")
    for p in probes:
        gr = p.get("ground") or {}
        if p.get("lat") is None:
            continue
        py, px = p["lat"] * 111_320, p["lon"] * 111_320 * math.cos(math.radians(float(lats.mean())))
        d2 = (yy - py) ** 2 + (xx - px) ** 2
        w_wide = np.exp(-d2 / (2 * 600.0 ** 2))
        w_near = np.exp(-d2 / (2 * 300.0 ** 2))
        rel_meas = float(np.clip((gr.get("soil_vwc", 0.25) - 0.15) / 0.30, 0, 1))
        if region.hazard == "landslide":
            shift += 2.0 * (rel_meas - rf.moisture(h)) * w_wide
            if gr.get("tilt_deg", 0) > 3:
                shift += 3.0 * w_near
            elif gr.get("creep"):        # CUSUM caught the slope starting to move before the 3-degree limit
                shift += 1.8 * w_near
        else:
            wc = gr.get("water_cm", 0)
            shift += (4.0 * min(wc / 40.0, 1.0) * w_near) if wc > 5 else (-1.5 * w_near)
            if gr.get("rising"):
                shift += 1.5 * w_near
    return shift


def apply_shift(p, shift):
    if shift is None:
        return p
    pc = np.clip(p, 1e-4, 1 - 1e-4)
    z = np.log(pc / (1 - pc)) + shift
    return (1 / (1 + np.exp(-z))).astype("float32")
