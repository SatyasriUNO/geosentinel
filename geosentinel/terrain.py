"""Terrain: Copernicus DEM (30 m) on the risk grid, plus slope, drainage and ponding.

Primary source : Copernicus GLO-30 Cloud-Optimised GeoTIFFs on AWS (no key).
Fallback       : Open-Meteo Elevation API (Copernicus 90 m, no key).
"""
from __future__ import annotations

import heapq
import math

import numpy as np
from scipy import ndimage

from .config import Grid
from .util import http_json, log

COP_URL = "https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif"
GDAL_ENV = dict(
    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
    GDAL_HTTP_TIMEOUT="60",
    GDAL_HTTP_MAX_RETRY="3",
    GDAL_HTTP_RETRY_DELAY="2",
    VSI_CACHE="TRUE",
)


def cop_tile_urls(bbox):
    w, s, e, n = bbox
    urls = []
    for lat in range(math.floor(s), math.ceil(n)):
        for lon in range(math.floor(w), math.ceil(e)):
            ns = "N" if lat >= 0 else "S"
            ew = "E" if lon >= 0 else "W"
            name = f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"
            urls.append(COP_URL.format(n=name))
    return urls


def read_cogs_to_grid(urls, grid: Grid, upsample=1, resampling="bilinear", dtype="float32", fill=np.nan):
    """Read remote COG tiles (windowed, so only the needed blocks download) onto the grid."""
    import rasterio
    from rasterio.transform import from_bounds
    from rasterio.warp import Resampling, reproject
    from rasterio.windows import Window

    ny, nx = grid.ny * upsample, grid.nx * upsample
    dst_t = from_bounds(grid.west, grid.south, grid.east, grid.north, nx, ny)
    out = np.full((ny, nx), fill, dtype=dtype)
    ok = 0
    with rasterio.Env(**GDAL_ENV):
        for url in urls:
            try:
                src = rasterio.open("/vsicurl/" + url)
            except Exception as exc:  # tile may not exist (sea) or network error
                log(f"   tile unavailable: {url.rsplit('/', 1)[-1]} ({str(exc)[:80]})")
                continue
            with src:
                inv = ~src.transform
                c_a, r_a = inv * (grid.west, grid.north)
                c_b, r_b = inv * (grid.east, grid.south)
                col0 = max(0, int(math.floor(min(c_a, c_b))) - 2)
                row0 = max(0, int(math.floor(min(r_a, r_b))) - 2)
                col1 = min(src.width, int(math.ceil(max(c_a, c_b))) + 2)
                row1 = min(src.height, int(math.ceil(max(r_a, r_b))) + 2)
                if col1 <= col0 or row1 <= row0:
                    continue
                win = Window(col0, row0, col1 - col0, row1 - row0)
                data = src.read(1, window=win)
                tmp = np.full((ny, nx), fill, dtype=dtype)
                reproject(
                    source=data, destination=tmp,
                    src_transform=src.window_transform(win), src_crs=src.crs,
                    dst_transform=dst_t, dst_crs="EPSG:4326",
                    resampling=getattr(Resampling, resampling),
                    src_nodata=src.nodata, dst_nodata=fill,
                )
                good = np.isfinite(tmp) if np.issubdtype(np.dtype(dtype), np.floating) else tmp != fill
                out[good] = tmp[good]
                ok += 1
    return out, ok


def openmeteo_elevation(grid: Grid, step=3):
    """Fallback: sample every `step` cells through the Open-Meteo Elevation API and interpolate."""
    lats, lons = grid.centers()
    rows = np.arange(0, grid.ny, step)
    cols = np.arange(0, grid.nx, step)
    if rows[-1] != grid.ny - 1:
        rows = np.append(rows, grid.ny - 1)
    if cols[-1] != grid.nx - 1:
        cols = np.append(cols, grid.nx - 1)
    pts = [(lats[r], lons[c]) for r in rows for c in cols]
    vals = []
    for i in range(0, len(pts), 100):
        chunk = pts[i:i + 100]
        js = http_json("https://api.open-meteo.com/v1/elevation", params={
            "latitude": ",".join(f"{p[0]:.5f}" for p in chunk),
            "longitude": ",".join(f"{p[1]:.5f}" for p in chunk),
        }, timeout=30)
        vals.extend(js["elevation"])
        if (i // 100) % 10 == 9:
            log(f"   elevation points {i + len(chunk)}/{len(pts)}")
    coarse = np.array(vals, dtype="float32").reshape(len(rows), len(cols))
    rr, cc = np.meshgrid(np.arange(grid.ny), np.arange(grid.nx), indexing="ij")
    ri = np.interp(rr.ravel(), rows, np.arange(len(rows)))
    ci = np.interp(cc.ravel(), cols, np.arange(len(cols)))
    return ndimage.map_coordinates(coarse, [ri, ci], order=1).reshape(grid.shape).astype("float32")


def fetch_dem(grid: Grid):
    """Return (elevation array, source label)."""
    try:
        dem, ok = read_cogs_to_grid(cop_tile_urls(grid.bounds), grid)
        if ok and np.isfinite(dem).mean() > 0.95:
            dem = fill_nans(dem)
            return dem, "Copernicus GLO-30 DEM (AWS Open Data)"
        log("   Copernicus COG read incomplete, using Open-Meteo elevation fallback")
    except ImportError:
        log("   rasterio not installed, using Open-Meteo elevation fallback")
    except Exception as exc:  # noqa: BLE001
        log(f"   Copernicus COG read failed ({str(exc)[:100]}), using Open-Meteo fallback")
    return openmeteo_elevation(grid), "Copernicus 90 m via Open-Meteo Elevation API"


def fill_nans(a):
    a = a.astype("float32")
    bad = ~np.isfinite(a)
    if bad.any():
        idx = ndimage.distance_transform_edt(bad, return_distances=False, return_indices=True)
        a = a[tuple(idx)]
    return a


# ---------------------------------------------------------------- hydrology
D8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def priority_flood(z):
    """Fill depressions (Barnes et al. priority-flood with a tiny gradient on flats)."""
    ny, nx = z.shape
    filled = z.astype("float64").copy()
    closed = np.zeros(z.shape, bool)
    heap = []
    for r in range(ny):
        for c in (0, nx - 1):
            heap.append((filled[r, c], r, c))
            closed[r, c] = True
    for c in range(1, nx - 1):
        for r in (0, ny - 1):
            heap.append((filled[r, c], r, c))
            closed[r, c] = True
    heapq.heapify(heap)
    eps = 1e-4
    while heap:
        e, r, c = heapq.heappop(heap)
        for dr, dc in D8:
            rr, cc = r + dr, c + dc
            if 0 <= rr < ny and 0 <= cc < nx and not closed[rr, cc]:
                closed[rr, cc] = True
                if filled[rr, cc] <= e:
                    filled[rr, cc] = e + eps
                heapq.heappush(heap, (filled[rr, cc], rr, cc))
    return filled


def d8_receivers(filled, cell_m):
    ny, nx = filled.shape
    idx = np.arange(ny * nx).reshape(ny, nx)
    best = np.zeros(filled.shape)
    rec = idx.copy()
    pad = np.pad(filled, 1, mode="edge")
    pidx = np.pad(idx, 1, mode="edge")
    for dr, dc in D8:
        dist = cell_m * (math.sqrt(2) if dr and dc else 1.0)
        nb = pad[1 + dr:1 + dr + ny, 1 + dc:1 + dc + nx]
        nbi = pidx[1 + dr:1 + dr + ny, 1 + dc:1 + dc + nx]
        drop = (filled - nb) / dist
        better = drop > best
        best = np.where(better, drop, best)
        rec = np.where(better, nbi, rec)
    return rec.ravel()


def flow_accumulation(filled, rec):
    order = np.argsort(-filled.ravel(), kind="stable")
    acc = np.ones(filled.size, dtype="float64")
    for i in order:
        r = rec[i]
        if r != i:
            acc[r] += acc[i]
    return acc.reshape(filled.shape)


def height_above_drainage(z, rec, stream):
    """HAND: elevation above the nearest downstream drainage cell (pointer walking)."""
    zr = z.ravel()
    s = stream.ravel()
    n = zr.size
    target = np.arange(n)
    target = np.where(s, target, rec)
    for _ in range(4000):
        nxt = np.where(s[target], target, rec[target])
        if np.array_equal(nxt, target):
            break
        target = nxt
    return np.clip(zr - zr[target], 0, None).reshape(z.shape)


def derive(dem, cell_m: float, hazard: str, water=None):
    """All static terrain layers the models need."""
    z = ndimage.gaussian_filter(dem, 1.4 if hazard == "flood" else 0.7)  # flood: tame DSM building noise
    gy, gx = np.gradient(z, cell_m)
    slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")
    lap = ndimage.laplace(ndimage.gaussian_filter(dem, 2.0))
    conv = np.clip(lap / (np.percentile(np.abs(lap), 95) + 1e-6), -1, 1).astype("float32")  # + = valley/hollow
    filled = priority_flood(z)
    pond = np.clip(filled - z, 0, None).astype("float32")
    rec = d8_receivers(filled, cell_m)
    acc = flow_accumulation(filled, rec).astype("float32")
    thr = 150 if hazard == "flood" else 300
    stream = acc >= thr
    if water is not None:
        stream |= water > 0.5
    hand = height_above_drainage(z, rec, stream).astype("float32")
    # hillshade (sun from north-west) for an offline basemap
    az, alt = math.radians(315), math.radians(40)
    aspect = np.arctan2(-gx, gy)
    sl = np.arctan(np.hypot(gx, gy) * 1.5)
    shade = np.sin(alt) * np.cos(sl) + np.cos(alt) * np.sin(sl) * np.cos(az - aspect)
    return {
        "elev": dem.astype("float32"), "slope": slope, "conv": conv, "pond": pond,
        "acc": acc, "hand": hand, "stream": stream, "shade": np.clip(shade, 0, 1).astype("float32"),
    }
