"""Hazard models.

Both are logistic models over physically meaningful features. The weights are hand-set from the
landslide / urban-flood literature for this prototype; the training plan (GSI inventory, BBMP
flood points) replaces them with fitted XGBoost models later. Every term is reported back so
each red cell can be explained.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

LANDSLIDE_W = {"bias": -7.6, "slope": 0.105, "acc": 0.5, "conv": 0.9, "moist": 2.0,
               "rain": 0.0075, "tree": -1.6, "built": -0.6}
FLOOD_W = {"bias": -6.2, "pond": 0.9, "hand": -0.25, "built": 1.1, "water": 1.3, "acc": 0.35,
           "r24": 0.03, "r3": 0.05}


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


class RainField:
    """Bilinear interpolation of the 3x3 rain sample points onto the grid."""

    def __init__(self, wx, shape, mult=1.0):
        ny, nx = shape
        k = int(round(len(wx["points"]) ** 0.5))
        self.k = k
        rr, cc = np.meshgrid(np.linspace(0, k - 1, ny), np.linspace(0, k - 1, nx), indexing="ij")
        self.coords = [rr.ravel(), cc.ravel()]
        self.shape = shape
        self.mult = mult
        past = np.array(wx.get("past_pts") or [[v] * (k * k) for v in wx["past"]], dtype=float)
        rain = np.array(wx["rain"], dtype=float)
        self.hourly = np.vstack([past, rain[1:]]) * mult       # (48 + 72, points)
        self.n_past = past.shape[0]
        self.cum = np.vstack([np.zeros((1, k * k)), np.cumsum(rain[1:] * mult, axis=0)])  # (73, points)
        self.antecedent = np.array(wx["antecedent"], dtype=float) * mult
        soil = [s for s in wx.get("soil", []) if s is not None]
        self.soil = float(np.mean(soil)) if soil else None

    def field(self, values):
        v = np.asarray(values, dtype=float).reshape(self.k, self.k)
        return ndimage.map_coordinates(v, self.coords, order=1).reshape(self.shape)

    def window(self, h, hours):
        """Rain over the `hours` before timeline hour h, per sample point."""
        end = self.n_past + h
        return self.hourly[max(0, end - hours):end].sum(axis=0)

    def moisture(self, h):
        base = np.clip((self.soil - 0.15) / 0.30, 0, 1) if self.soil is not None \
            else np.clip(self.antecedent.mean() / 200.0, 0, 1)
        return float(np.clip(base + self.cum[h].mean() / 400.0, 0, 1))


def landslide_prob(st, rf: RainField, h):
    w = LANDSLIDE_W
    rain = rf.field(rf.antecedent + rf.cum[h])
    z = (w["bias"] + w["slope"] * st["slope"] + w["acc"] * np.log10(st["acc"]) + w["conv"] * st["conv"]
         + w["moist"] * rf.moisture(h) + w["rain"] * rain + w["tree"] * st["tree"] + w["built"] * st["built"])
    p = sigmoid(z)
    p = np.where(st["slope"] < 4, p * 0.3, p)
    p = np.where(st["water"] > 0.5, 0.0, p)
    return p.astype("float32")


def flood_prob(st, rf: RainField, h):
    w = FLOOD_W
    r24 = rf.field(rf.window(h, 24))
    r3 = rf.field(rf.window(h, 3))
    z = (w["bias"] + w["pond"] * np.minimum(st["pond"], 4) + w["hand"] * np.minimum(st["hand"], 12)
         + w["built"] * st["built"] + w["water"] * st["near_water"] + w["acc"] * np.log10(st["acc"])
         + w["r24"] * r24 * (0.4 + 0.6 * st["built"]) + w["r3"] * r3)
    p = sigmoid(z)
    p = np.where(st["water"] > 0.6, 0.0, p)   # permanent lakes are not "flooding"
    return p.astype("float32")


def explain(st, rf: RainField, h, hazard, r, c):
    """Per-term contribution for one cell (for the 'why is this red' panel)."""
    if hazard == "landslide":
        w = LANDSLIDE_W
        rain = float(rf.field(rf.antecedent + rf.cum[h])[r, c])
        terms = {
            "Slope": w["slope"] * float(st["slope"][r, c]),
            "Rain so far": w["rain"] * rain,
            "Soil wetness": w["moist"] * rf.moisture(h),
            "Drainage convergence": w["acc"] * float(np.log10(st["acc"][r, c])) + w["conv"] * float(st["conv"][r, c]),
            "Tree cover": w["tree"] * float(st["tree"][r, c]),
            "Built-up": w["built"] * float(st["built"][r, c]),
        }
        facts = {"slope_deg": round(float(st["slope"][r, c]), 1), "rain_mm": round(rain),
                 "tree_pct": round(100 * float(st["tree"][r, c]))}
    else:
        w = FLOOD_W
        r24 = float(rf.field(rf.window(h, 24))[r, c])
        r3 = float(rf.field(rf.window(h, 3))[r, c])
        terms = {
            "Rain, last 24 h": w["r24"] * r24 * (0.4 + 0.6 * float(st["built"][r, c])),
            "Rain burst, last 3 h": w["r3"] * r3,
            "Low-lying hollow": w["pond"] * min(float(st["pond"][r, c]), 4) + w["hand"] * min(float(st["hand"][r, c]), 12),
            "Paved surface": w["built"] * float(st["built"][r, c]),
            "Near lake / drain": w["water"] * float(st["near_water"][r, c]) + w["acc"] * float(np.log10(st["acc"][r, c])),
        }
        facts = {"rain24_mm": round(r24), "rain3_mm": round(r3), "built_pct": round(100 * float(st["built"][r, c])),
                 "height_above_drain_m": round(float(st["hand"][r, c]), 1)}
    return {k: round(v, 2) for k, v in terms.items()}, w["bias"], facts
