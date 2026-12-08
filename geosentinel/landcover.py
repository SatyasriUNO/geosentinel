"""Land cover fractions per cell from ESA WorldCover 2021 (10 m, Sentinel-1/2 based, no key)."""
from __future__ import annotations

import math

import numpy as np

from .config import Grid
from .terrain import read_cogs_to_grid
from .util import log

BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
CLASSES = {"tree": [10, 95], "shrub": [20], "grass": [30], "crop": [40], "built": [50],
           "bare": [60], "water": [80, 90]}


def tile_names(bbox):
    w, s, e, n = bbox
    names = set()
    for lat in range(math.floor(s), math.ceil(n)):
        for lon in range(math.floor(w), math.ceil(e)):
            la, lo = math.floor(lat / 3) * 3, math.floor(lon / 3) * 3
            names.add(f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}")
    return sorted(names)


def fetch_landcover(grid: Grid, up=5):
    """Return (dict of class fractions, source label). Falls back to neutral defaults."""
    try:
        for ver in ("v200", "V200"):
            urls = [f"{BASE}ESA_WorldCover_10m_2021_{ver}_{t}_Map.tif" for t in tile_names(grid.bounds)]
            lc, ok = read_cogs_to_grid(urls, grid, upsample=up, resampling="nearest", dtype="uint8", fill=0)
            if ok and (lc > 0).mean() > 0.9:
                fr = {}
                for name, codes in CLASSES.items():
                    m = np.isin(lc, codes).astype("float32")
                    fr[name] = m.reshape(grid.ny, up, grid.nx, up).mean(axis=(1, 3))
                return fr, "ESA WorldCover 2021 v200 (10 m)"
        log("   WorldCover read incomplete, using neutral land-cover defaults")
    except ImportError:
        log("   rasterio not installed, using neutral land-cover defaults")
    except Exception as exc:  # noqa: BLE001
        log(f"   WorldCover failed ({str(exc)[:100]}), using neutral land-cover defaults")
    return None, "unavailable (defaults used)"


def defaults(grid: Grid, hazard: str):
    z = np.zeros(grid.shape, "float32")
    fr = {k: z.copy() for k in CLASSES}
    if hazard == "flood":
        fr["built"][:] = 0.7
        fr["grass"][:] = 0.3
    else:
        fr["tree"][:] = 0.6
        fr["crop"][:] = 0.4
    return fr
