"""Run the hazard model + cascade over the 72-hour timeline and package results for the UI."""
from __future__ import annotations

import datetime as dt
import io
import threading

import numpy as np
from PIL import Image

from . import cansat, models, physics
from .cascade import THRESH, Network
from .config import HOURS, REGIONS, Grid, get_replay, region_dir
from .util import load_json

LEVELS = ["GREEN", "YELLOW", "ORANGE", "RED"]


def _fmt(t: str) -> str:
    try:
        return dt.datetime.fromisoformat(t).strftime("%a %d %b, %H:%M")
    except ValueError:
        return t


class Scenario:
    def __init__(self, region: "Region", wx: dict, mult: float, mode: str, probes=None):
        self.region, self.wx, self.mult, self.mode = region, wx, mult, mode
        self.probes = probes or []
        st, net, hz = region.st, region.net, region.hazard
        rf = models.RainField(wx, region.grid.shape, mult)
        self.rf = rf
        fn = models.landslide_prob if hz == "landslide" else models.flood_prob
        n_e = len(net.edges)
        self.P = np.zeros((HOURS + 1, region.grid.ny * region.grid.nx), dtype=np.uint8)
        self.edge_p = np.zeros((HOURS + 1, n_e), dtype=np.float16)
        self.blocked = np.zeros((HOURS + 1, n_e), dtype=bool)
        self.stats, self.place_hist = [], []
        thr = THRESH[hz]
        cell_km2 = (region.grid.cell_m / 1000.0) ** 2
        for h in range(HOURS + 1):
            p = fn(st, rf, h)
            if self.probes:   # CanSat ground truth sharpens the map around each probe
                p = cansat.apply_shift(p, cansat.fusion_shift(region, self.probes, rf, h))
            p = p.ravel()
            self.P[h] = np.round(p * 255).astype(np.uint8)
            ep = net.edge_risk(p)
            if hz == "landslide" and h:
                ep = np.maximum(ep, self.edge_p[h - 1].astype("float32"))   # a slide stays a slide
            bl = (ep > thr) & net.covered
            self.edge_p[h], self.blocked[h] = ep, bl
            t = net.times(bl)
            ps = net.place_status(t)
            self.place_hist.append(ps)
            high = float((p > 0.55).sum() * cell_km2)
            bkm = float(net.elen[bl].sum() / 1000.0)
            cut = sum(1 for x in ps if x["status"] == "cut")
            dly = sum(1 for x in ps if x["status"] == "delayed")
            self.stats.append({"high_km2": round(high, 2), "blocked_n": int(bl.sum()), "blocked_km": round(bkm, 2),
                               "cut": cut, "delayed": dly, "level": self._level(high, int(bl.sum()), bkm, cut, dly),
                               "pmax": round(float(p.max()), 3)})
        self.first_fail = np.where(self.blocked.any(axis=0), self.blocked.argmax(axis=0), -1)
        self.phys = physics.hourly(self)
        self.ens = None
        self.ens_lock = threading.Lock()

    def event_hour(self):
        rp = get_replay(self.region.key, self.mode) if self.mode.startswith("replay") else {}
        try:
            return self.wx["times"].index(rp["event"]) if rp.get("event") else None
        except ValueError:
            return None

    def ensemble(self):
        with self.ens_lock:
            if self.ens is None:
                self.ens = physics.ensemble(self, event_hour=self.event_hour())
            return self.ens

    def _level(self, high, nb, bkm, cut, dly):
        if self.region.hazard == "landslide":
            if cut:
                return 3
            if nb >= 2 or high > 1.5:
                return 2
            if nb or high > 0.3:
                return 1
            return 0
        if cut or bkm > 5:
            return 3
        if bkm > 1.5 or dly >= 3:
            return 2
        if bkm > 0.3 or high > 0.5 or dly:
            return 1
        return 0

    # ---------------------------------------------------------------- packaging
    def places_summary(self):
        out = {}
        for h, ps in enumerate(self.place_hist):
            for x in ps:
                o = out.setdefault(x["name"], {"name": x["name"], "lat": x["lat"], "lon": x["lon"],
                                               "pop": x["pop"], "base_min": x["base_min"], "cut_at": None,
                                               "delayed_at": None, "worst_min": x["now_min"]})
                if x["status"] == "cut" and o["cut_at"] is None:
                    o["cut_at"] = h
                if x["status"] == "delayed" and o["delayed_at"] is None:
                    o["delayed_at"] = h
                if x["now_min"] is not None and (o["worst_min"] is None or x["now_min"] > o["worst_min"]):
                    o["worst_min"] = x["now_min"]
        return list(out.values())

    def actions(self):
        times = self.wx["times"]
        hz = self.region.hazard
        acts = []
        ps = sorted(self.places_summary(), key=lambda o: (o["cut_at"] if o["cut_at"] is not None else 999))
        for o in ps:
            if o["cut_at"] is not None:
                lead = max(0, o["cut_at"] - 6)
                who = f"{o['name']}" + (f" ({o['pop']:,} people)" if o.get("pop") else "")
                verb = "Evacuate vulnerable residents of" if hz == "landslide" else "Pre-position a rescue boat and ambulance in"
                acts.append({"h": o["cut_at"], "level": 3,
                             "text": f"{verb} {who} before {_fmt(times[lead])}. Its last road to a hospital is "
                                     f"predicted to close at {_fmt(times[o['cut_at']])} (+{o['cut_at']} h)."})
        dl = sorted([o for o in ps if o["delayed_at"] is not None and o["cut_at"] is None],
                    key=lambda o: -(o["worst_min"] or 0) + (o["base_min"] or 0))
        for o in dl[:3]:
            acts.append({"h": o["delayed_at"], "level": 2,
                         "text": f"Re-route ambulances for {o['name']}: hospital trip grows from "
                                 f"{o['base_min']:.0f} to {o['worst_min']:.0f} min from {_fmt(times[o['delayed_at']])}."})
        net = self.region.net
        order = np.argsort(np.where(self.first_fail >= 0, self.first_fail, 10_000))
        named, seen = 0, set()
        for i in order:
            h = int(self.first_fail[i])
            if h < 0 or named >= 3:
                break
            nm = net.edges[i]["name"] or f"{net.edges[i]['hw']} road"
            if nm in seen:
                continue
            seen.add(nm)
            named += 1
            if hz == "landslide":
                txt = f"Station an earthmover near {nm}: predicted blocked from {_fmt(times[h])} (+{h} h)."
            else:
                txt = f"Barricade and pump {nm}: predicted waterlogged from {_fmt(times[h])} (+{h} h)."
            acts.append({"h": h, "level": 2, "text": txt})
        if not acts:
            peak = max(self.stats, key=lambda s: s["pmax"])
            acts.append({"h": 0, "level": 0, "text": "No road or hospital-access failures predicted in the next 72 h. "
                                                     f"Highest cell risk {peak['pmax']:.0%}. Monitoring hourly."})
        return sorted(acts, key=lambda a: (a["h"], -a["level"]))[:7]

    def lead(self, event_hour):
        def first(lv):
            return next((h for h, s in enumerate(self.stats) if s["level"] >= lv), None)
        y, o, r = first(1), first(2), first(3)
        out = {"event_hour": event_hour, "yellow": y, "orange": o, "red": r, "lead_h": None, "lead_level": None,
               "from_start": False}
        if event_hour is not None:
            for lv, h in ((2, o), (1, y)):
                if h is not None and h <= event_hour:
                    out.update(lead_h=event_hour - h, lead_level=LEVELS[lv], from_start=h == 0)
                    break
        return out

    def alert_texts(self, h):
        reg = self.region
        h = int(np.clip(h, 0, HOURS))
        s = self.stats[h]
        name = reg.cfg["name"]
        hz = reg.hazard
        lv = s["level"]
        when = _fmt(self.wx["times"][h])
        acts = self.actions()
        first = acts[0]["text"] if acts else ""
        en = (f"GeoSentinel {LEVELS[lv]} ALERT · {name}\n{'Landslide' if hz == 'landslide' else 'Flood'} risk at {when}. "
              f"{s['blocked_n']} road links may be {'blocked' if hz == 'landslide' else 'waterlogged'} "
              f"({s['blocked_km']} km); {s['cut']} places may lose road access to hospitals.\nAction: {first}")
        ml_lv = ["പച്ച", "മഞ്ഞ", "ഓറഞ്ച്", "ചുവപ്പ്"][lv]
        kn_lv = ["ಹಸಿರು", "ಹಳದಿ", "ಕಿತ್ತಳೆ", "ಕೆಂಪು"][lv]
        hi_lv = ["हरा", "पीला", "नारंगी", "लाल"][lv]
        out = {"en": {"label": "English", "text": en}}
        if hz == "landslide":
            out["ml"] = {"label": "മലയാളം", "text":
                         f"ജിയോസെന്റിനൽ {ml_lv} അലർട്ട് · {name}\n{when}: ഉരുൾപൊട്ടൽ സാധ്യത. {s['blocked_n']} റോഡുകൾ "
                         f"തടസ്സപ്പെടാം, {s['cut']} സ്ഥലങ്ങൾ ആശുപത്രിയിൽ നിന്ന് ഒറ്റപ്പെടാം. ദയവായി സുരക്ഷിത സ്ഥലത്തേക്ക് മാറുക."}
            hi_hz = "भूस्खलन"
        else:
            out["kn"] = {"label": "ಕನ್ನಡ", "text":
                         f"ಜಿಯೋಸೆಂಟಿನೆಲ್ {kn_lv} ಎಚ್ಚರಿಕೆ · {name}\n{when}: ಪ್ರವಾಹದ ಅಪಾಯ. {s['blocked_n']} ರಸ್ತೆಗಳು "
                         f"ಜಲಾವೃತವಾಗಬಹುದು, {s['cut']} ಪ್ರದೇಶಗಳು ಆಸ್ಪತ್ರೆ ಸಂಪರ್ಕ ಕಳೆದುಕೊಳ್ಳಬಹುದು. ದಯವಿಟ್ಟು ಸುರಕ್ಷಿತ ಸ್ಥಳಕ್ಕೆ ತೆರಳಿ."}
            hi_hz = "बाढ़"
        out["hi"] = {"label": "हिन्दी", "text":
                     f"जियोसेंटिनल {hi_lv} चेतावनी · {name}\n{when}: {hi_hz} का खतरा। {s['blocked_n']} सड़कें बंद हो सकती हैं, "
                     f"{s['cut']} इलाकों का अस्पताल से संपर्क कट सकता है। कृपया सुरक्षित स्थान पर जाएँ।"}
        return out

    def state(self):
        reg = self.region
        peak_h = int(np.argmax([s["level"] * 1000 + s["high_km2"] for s in self.stats]))
        rf = self.rf
        cum = rf.cum.mean(axis=1)
        rp = get_replay(reg.key, self.mode) if self.mode.startswith("replay") else {}
        event_hour = None
        if rp.get("event"):
            try:
                event_hour = self.wx["times"].index(rp["event"])
            except ValueError:
                event_hour = None
        return {
            "mode": self.mode, "mult": self.mult,
            "label": rp.get("label", "Live forecast"),
            "event_hour": event_hour, "event_label": rp.get("event_label"),
            "times": self.wx["times"], "times_fmt": [_fmt(t) for t in self.wx["times"]],
            "past": {"times": self.wx.get("past_times", []), "rain": [round(v * self.mult, 2) for v in self.wx.get("past", [])]},
            "rain": {"hourly": [round(v * self.mult, 2) for v in np.mean(self.wx["rain"], axis=1).tolist()],
                     "cum": [round(float(v), 1) for v in cum], "antecedent": round(float(rf.antecedent.mean()), 1)},
            "stats": self.stats, "peak": {"hour": peak_h, **self.stats[peak_h]}, "lead": self.lead(event_hour),
            "probes_used": len(self.probes), "phys": self.phys,
            "actions": self.actions(), "places": self.places_summary(),
            "weather": {"source": self.wx.get("source"), "fetched_at": self.wx.get("fetched_at"),
                        "current": self.wx.get("current"), "owm": self.wx.get("owm"), "soil": rf.soil},
        }

    def hour(self, h):
        h = int(np.clip(h, 0, HOURS))
        ep = self.edge_p[h].astype("float32")
        bl = np.nonzero(self.blocked[h])[0]
        risky = np.nonzero((ep > 0.45) & ~self.blocked[h] & self.region.net.covered)[0]
        net = self.region.net
        routes, stranded = net.evacuate(self.blocked[h], ep, self.P[h].astype("float32") / 255.0, self.place_hist[h])
        return {"h": h, "stats": self.stats[h], "phys": self.phys[h],
                "blocked": [[int(i), round(float(ep[i]), 2)] for i in bl],
                "risky": [[int(i), round(float(ep[i]), 2)] for i in risky],
                "places": self.place_hist[h], "evac": routes, "stranded": stranded}

    def png(self, h):
        reg = self.region
        p = self.P[int(np.clip(h, 0, HOURS))].reshape(reg.grid.shape).astype("float32") / 255.0
        a = np.clip((p - 0.18) / 0.6, 0, 1)
        if reg.hazard == "landslide":
            stops = np.array([[255, 214, 102], [255, 138, 61], [224, 48, 30], [150, 20, 40]], dtype="float32")
        else:
            stops = np.array([[140, 220, 255], [56, 160, 255], [30, 90, 230], [90, 40, 200]], dtype="float32")
        x = np.clip((p - 0.2) / 0.75, 0, 1) * (len(stops) - 1)
        i = np.clip(x.astype(int), 0, len(stops) - 2)
        f = (x - i)[..., None]
        rgb = stops[i] * (1 - f) + stops[i + 1] * f
        rgba = np.dstack([rgb, (a * 225)[..., None]]).astype(np.uint8)
        img = Image.fromarray(rgba, "RGBA").resize((reg.grid.nx * 4, reg.grid.ny * 4), Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "PNG", optimize=False)
        return buf.getvalue()


class Region:
    def __init__(self, key: str):
        self.key, self.cfg = key, REGIONS[key]
        self.hazard = self.cfg["hazard"]
        d = region_dir(key)
        meta = load_json(d / "static_meta.json")
        osm = load_json(d / "osm.json")
        if meta is None or osm is None or not (d / "static.npz").exists():
            raise FileNotFoundError(f"{key}: data not cached yet. Run: python -m geosentinel.prefetch --region {key}")
        g = meta["grid"]
        self.grid = Grid(self.cfg["bbox"], g["cell_m"])
        z = np.load(d / "static.npz")
        self.st = {k: z[k] for k in z.files}
        self.st["acc"] = np.maximum(self.st["acc"], 1.0)
        self.meta = meta
        self.osm = osm
        self.net = Network(osm, self.grid, self.hazard)
        self.lock = threading.Lock()
        self.cache: dict = {}
        self.probes = cansat.ProbeStore(key)

    def weather(self, mode):
        d = region_dir(self.key)
        if not mode.startswith("replay"):
            return load_json(d / "weather_live.json")
        rp = get_replay(self.key, mode)
        wx = load_json(d / f"weather_replay_{rp['id']}.json")
        if wx is None and rp is self.cfg["replays"][0]:
            wx = load_json(d / "weather_replay.json")   # file name used by the first version
        return wx

    def scenario(self, mode="live", mult=1.0) -> Scenario:
        mult = round(float(np.clip(mult, 0.25, 4.0)), 2)
        key = (mode, mult, self.probes.version)
        with self.lock:
            sc = self.cache.get(key)
            wx = self.weather(mode)
            if wx is None:
                raise FileNotFoundError(f"{self.key}: rainfall for this replay is not downloaded yet. "
                                        f"Run: python -m geosentinel.prefetch --weather-only")
            if sc is None or sc.wx.get("fetched_at") != wx.get("fetched_at"):
                sc = Scenario(self, wx, mult, mode, self.probes.snapshot())
                if len(self.cache) > 12:
                    self.cache.clear()
                self.cache[key] = sc
            return sc

    def info(self):
        g = self.grid
        live = self.weather("live") or {}
        return {"key": self.key, "name": self.cfg["name"], "subtitle": self.cfg["subtitle"], "hazard": self.hazard,
                "bounds": [[g.south, g.west], [g.north, g.east]], "zoom": self.cfg["zoom"],
                "center": [(g.south + g.north) / 2, (g.west + g.east) / 2],
                "replays": [{"id": r["id"], "short": r["short"], "label": r["label"]} for r in self.cfg.get("replays", [])],
                "sources": {"dem": self.meta.get("dem_source"), "landcover": self.meta.get("landcover_source"),
                            "roads": f"OpenStreetMap · {len(self.net.edges):,} road links · "
                                     f"{len(self.net.hospitals)} hospitals/clinics",
                            "weather": live.get("source")},
                "counts": {"cells": g.nx * g.ny, "roads": len(self.net.edges), "hospitals": len(self.net.hospitals),
                           "places": len(self.net.places)}}

    def roads(self):
        net = self.net
        return [[i, e["hw"], e["name"], e["geom"]] for i, e in enumerate(net.edges)]

    def hillshade_png(self):
        s = self.st["shade"]
        e = self.st["elev"]
        en = (e - e.min()) / max(1e-6, e.max() - e.min())
        lo, hi = np.array([10, 30, 24], "float32"), np.array([196, 226, 208], "float32")
        tint = lo + (hi - lo) * (0.25 + 0.75 * s[..., None]) * (0.75 + 0.25 * en[..., None])
        water = self.st["water"][..., None]
        tint = tint * (1 - water) + np.array([40, 110, 170], "float32") * water
        img = Image.fromarray(np.clip(tint, 0, 255).astype(np.uint8), "RGB").resize(
            (self.grid.nx * 3, self.grid.ny * 3), Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()
