"""Physics and statistics that check the AI risk score.

1. Landslides : infinite-slope Factor of Safety with a steady-state groundwater model
                (SHALSTAB / TOPMODEL style). FS < 1 means the soil on that slope should fail.
2. Floods     : SCS Curve Number runoff (USDA TR-55) with antecedent-moisture adjustment, and a
                ponding estimate of standing water in low-lying hollows.
3. Rainfall   : published intensity-duration thresholds (Caine 1980; Guzzetti et al. 2008) for
                landslides, IMD 24-hour categories for floods.
4. Ensemble   : 24 perturbed rain forecasts (amount and timing) run through the same model, giving
                a confidence band and the chance of reaching each alert level.

These are independent of the logistic model in models.py, so when both agree the warning is
more trustworthy, and when they disagree the operator sees it.
"""
from __future__ import annotations

import numpy as np

from . import models

GAMMA_W = 9.81          # kN/m3, water
GAMMA_S = 18.5          # kN/m3, saturated lateritic soil
PHI_DEG = 30.0          # internal friction angle, residual-soil on gneiss
C_SOIL = 2.0            # kPa, soil cohesion
C_ROOT = 4.0            # kPa, extra root cohesion under full tree cover
TRANSMISSIVITY = 600.0  # m2/day, effective, at 100 m grid cells

CAINE = (14.82, -0.39)      # I = a * D^b, mm/h, D in hours  (Caine 1980, global)
GUZZETTI = (2.20, -0.44)    # global minimum threshold (Guzzetti et al. 2008)
DURATIONS = (1, 3, 6, 12, 24, 48, 72)
IMD = [(0, "No/light rain"), (15.6, "Moderate"), (64.5, "Heavy"), (115.6, "Very heavy"), (204.5, "Extremely heavy")]


# ------------------------------------------------------------------ landslide physics
def soil_depth(slope_deg):
    """Thin soil on steep slopes, thicker on gentle ones (m)."""
    return np.clip(2.4 - 0.035 * slope_deg, 0.6, 2.4)


def wetness(st, q_m_day, cell_m, T=TRANSMISSIVITY):
    """Fraction of the soil column that is saturated (0–1), steady-state TOPMODEL."""
    theta = np.radians(np.maximum(st["slope"], 0.5))
    a = st["acc"] * cell_m                        # upslope area per unit contour width, m
    return np.clip(q_m_day * a / (T * np.sin(theta)), 0, 1)


def factor_of_safety(st, m, phi=PHI_DEG, c_soil=C_SOIL, z_scale=1.0):
    theta = np.radians(np.maximum(st["slope"], 0.5))
    z = soil_depth(st["slope"]) * z_scale
    c = c_soil + C_ROOT * st["tree"]
    cohesion = c / (GAMMA_S * z * np.cos(theta) ** 2 * np.tan(theta))
    friction = (1 - m * GAMMA_W / GAMMA_S) * np.tan(np.radians(phi)) / np.tan(theta)
    return cohesion + friction


def recharge(rf: "models.RainField", h):
    """Effective groundwater recharge, m/day: last 24 h of rain plus a share of the antecedent rain."""
    r24 = rf.field(rf.window(h, 24))
    ant = rf.field(rf.window(h, 120) - rf.window(h, 24)) / 4.0
    return 0.001 * (r24 + 0.35 * ant)


def landslide_fs(st, rf, h, cell_m):
    return factor_of_safety(st, wetness(st, recharge(rf, h), cell_m))


def pfail_cell(st, rf, h, cell_m, r, c, n=600, seed=7):
    """Monte Carlo probability that FS < 1 at one cell, sampling uncertain soil properties."""
    rng = np.random.default_rng(seed)
    one = {k: np.full(n, float(st[k][r, c])) for k in ("slope", "acc", "tree")}
    q = float(recharge(rf, h)[r, c])
    T = TRANSMISSIVITY * rng.lognormal(0, 0.5, n)
    m = wetness(one, q, cell_m, T)
    fs = factor_of_safety(one, m, phi=rng.normal(PHI_DEG, 3.0, n), c_soil=rng.uniform(0.5, 5.0, n),
                          z_scale=rng.uniform(0.7, 1.3, n))
    return float((fs < 1).mean()), float(np.median(fs)), float(np.median(m))


# ------------------------------------------------------------------ flood physics (SCS-CN)
def curve_number(st):
    """CN for hydrologic soil group C (red loams of the Bengaluru plateau)."""
    built, tree, crop, water = st["built"], st["tree"], st.get("crop", 0 * st["built"]), st["water"]
    other = np.clip(1 - built - tree - crop - water, 0, 1)
    cn = 94 * built + 70 * tree + 85 * crop + 98 * water + 79 * other
    return np.clip(cn / np.maximum(built + tree + crop + water + other, 1e-6), 30, 98)


def amc_adjust(cn, ant5_mm):
    """Antecedent moisture: dry (<36 mm in 5 days) lowers CN, wet (>53 mm) raises it."""
    dry = 4.2 * cn / (10 - 0.058 * cn)
    wet = 23 * cn / (10 + 0.13 * cn)
    return np.where(ant5_mm < 36, dry, np.where(ant5_mm > 53, wet, cn))


def scs_runoff(p_mm, cn):
    s = 25400.0 / cn - 254.0
    ia = 0.2 * s
    return np.where(p_mm > ia, (p_mm - ia) ** 2 / (p_mm + 0.8 * s), 0.0)


def flood_depth(st, rf, h, cell_m, drain_mm_day=40.0):
    """Runoff (mm, last 24 h) and estimated standing water (cm) in hollows."""
    p24 = rf.field(rf.window(h, 24))
    ant5 = rf.field(rf.window(h, 120) - rf.window(h, 24))
    cn = amc_adjust(curve_number(st), ant5)
    q = scs_runoff(p24, cn)
    excess = np.maximum(q - drain_mm_day, 0) / 1000.0                    # m of water the drains could not take
    inflow = excess * np.minimum(st["acc"], 400) * 0.08                   # part of the upslope excess reaching the cell
    depth = np.minimum(inflow, np.minimum(st["pond"], 3.0) + 0.05 * (st["hand"] < 1.5))
    depth = np.where(st["water"] > 0.6, 0.0, depth)
    return q, depth * 100.0


# ------------------------------------------------------------------ rainfall thresholds
def thresholds(rf, h, hazard):
    pts = rf.window
    if hazard == "landslide":
        best = None
        for d in DURATIONS:
            i = float(pts(h, d).max()) / d
            c = CAINE[0] * d ** CAINE[1]
            g = GUZZETTI[0] * d ** GUZZETTI[1]
            row = {"d": d, "i": round(i, 2), "caine": round(c, 2), "guzzetti": round(g, 2), "ratio": round(i / c, 2)}
            if best is None or row["ratio"] > best["ratio"]:
                best = row
        state = "above" if best["ratio"] >= 1 else "near" if best["i"] >= best["guzzetti"] * 3 else "below"
        return {"kind": "ID", "worst": best, "state": state}
    r24 = float(pts(h, 24).max())
    r3 = float(pts(h, 3).max())
    cat = [name for lim, name in IMD if r24 >= lim][-1]
    state = "above" if r24 >= 64.5 or r3 >= 45 else "near" if r24 >= 35 or r3 >= 25 else "below"
    return {"kind": "IMD", "r24": round(r24, 1), "r3": round(r3, 1), "category": cat, "state": state}


# ------------------------------------------------------------------ per-scenario summary
def hourly(sc):
    """Physics cross-check for every hour: area that physics says fails, and agreement with the AI map."""
    reg = sc.region
    st, cell_m = reg.st, reg.grid.cell_m
    cell_km2 = (cell_m / 1000.0) ** 2
    out = []
    for h in range(len(sc.P)):
        p = sc.P[h].reshape(reg.grid.shape).astype("float32") / 255.0
        ai = p > 0.55
        if reg.hazard == "landslide":
            fs = landslide_fs(st, sc.rf, h, cell_m)
            phys = (fs < 1.0) & (st["slope"] > 10) & (st["water"] < 0.5)
            extra = {"fs_min": round(float(np.percentile(fs[st["slope"] > 10], 1)) if (st["slope"] > 10).any() else 9.9, 2)}
        else:
            q, depth = flood_depth(st, sc.rf, h, cell_m)
            phys = depth > 15
            extra = {"runoff_mm": round(float(q.mean()), 1), "depth_max_cm": round(float(depth.max()))}
        both = int((ai & phys).sum())
        union = int((ai | phys).sum())
        out.append({"phys_km2": round(float(phys.sum() * cell_km2), 2),
                    "agree": round(both / union, 2) if union else None,
                    "thr": thresholds(sc.rf, h, reg.hazard), **extra})
    return out


def ensemble(sc, n=24, seed=11, event_hour=None):
    """Perturb the rain forecast (amount ×lognormal, timing ±4 h) and re-run the AI model."""
    reg = sc.region
    rng = np.random.default_rng(seed)
    fn = models.landslide_prob if reg.hazard == "landslide" else models.flood_prob
    net = reg.net
    thr = 0.80 if reg.hazard == "landslide" else 0.70
    cell_km2 = (reg.grid.cell_m / 1000.0) ** 2
    H = len(sc.P)
    high = np.zeros((n, H))
    blocked = np.zeros((n, H))
    for k in range(n):
        wx = dict(sc.wx)
        rain = np.array(sc.wx["rain"], dtype=float)
        shift = int(rng.integers(-4, 5))
        rain = np.roll(rain, shift, axis=0)
        if shift > 0:
            rain[:shift] = 0
        elif shift < 0:
            rain[shift:] = 0
        rain *= rng.lognormal(0, 0.35) * rng.lognormal(0, 0.15, rain.shape[1])[None, :]
        rain[0] = 0
        wx["rain"] = rain.tolist()
        rf = models.RainField(wx, reg.grid.shape, sc.mult)
        prev = None
        for h in range(H):
            p = fn(reg.st, rf, h).ravel()
            ep = net.edge_risk(p)
            if reg.hazard == "landslide" and prev is not None:
                ep = np.maximum(ep, prev)
            prev = ep
            high[k, h] = (p > 0.55).sum() * cell_km2
            blocked[k, h] = ((ep > thr) & net.covered).sum()
    # simple level from area and blocked roads (no routing, so it is a slight under-estimate)
    if reg.hazard == "landslide":
        lvl = np.where((blocked >= 2) | (high > 1.5), 2, np.where((blocked >= 1) | (high > 0.3), 1, 0))
    else:
        lvl = np.where((blocked >= 6) | (high > 2.0), 2, np.where((blocked >= 1) | (high > 0.5), 1, 0))
    first = np.where((lvl >= 2).any(axis=1), (lvl >= 2).argmax(axis=1), -1)
    warned = None
    if event_hour is not None:
        warned = round(float(((first >= 0) & (first <= event_hour)).mean()), 2)
    lead = [int(event_hour - f) for f in first if event_hour is not None and 0 <= f <= event_hour]
    q = lambda a, x: np.round(np.percentile(a, x, axis=0), 2).tolist()   # noqa: E731
    return {"n": n, "high": {"p10": q(high, 10), "p50": q(high, 50), "p90": q(high, 90)},
            "blocked": {"p10": q(blocked, 10), "p50": q(blocked, 50), "p90": q(blocked, 90)},
            "p_orange": np.round((lvl >= 2).mean(axis=0), 2).tolist(),
            "p_yellow": np.round((lvl >= 1).mean(axis=0), 2).tolist(),
            "first_orange": first.tolist(), "warned": warned,
            "lead_range": [min(lead), int(np.median(lead)), max(lead)] if lead else None}
