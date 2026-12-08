"""Cascade engine: which roads fail, and who loses their route to a hospital."""
from __future__ import annotations

import math

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from .config import Grid

THRESH = {"landslide": 0.80, "flood": 0.70}


class Network:
    def __init__(self, osm: dict, grid: Grid, hazard: str):
        self.hazard = hazard
        self.grid = grid
        nodes = osm["nodes"]
        self.node_ids = {n["id"]: i for i, n in enumerate(nodes)}
        self.lat = np.array([n["lat"] for n in nodes])
        self.lon = np.array([n["lon"] for n in nodes])
        self.edges = osm["edges"]
        self.eu = np.array([self.node_ids[e["u"]] for e in self.edges], dtype=np.int64)
        self.ev = np.array([self.node_ids[e["v"]] for e in self.edges], dtype=np.int64)
        self.elen = np.array([e["len"] for e in self.edges], dtype=float)
        self.etime = self.elen / (np.array([e["kmh"] for e in self.edges], dtype=float) / 3.6)  # seconds
        self.n = len(nodes)
        # cells under each edge, sampled every ~40 m
        self.ecells = []
        for e in self.edges:
            g = np.array(e["geom"], dtype=float)
            pts = [g[0]]
            for a, b in zip(g[:-1], g[1:]):
                d = math.hypot((b[0] - a[0]) * 111_320, (b[1] - a[1]) * 111_320 * math.cos(math.radians(a[0])))
                k = max(1, int(d // 40))
                for t in np.linspace(0, 1, k + 1)[1:]:
                    pts.append(a + (b - a) * t)
            pts = np.array(pts)
            r, c = grid.cell_of(pts[:, 0], pts[:, 1])
            ok = r >= 0
            self.ecells.append(np.unique(r[ok] * grid.nx + c[ok]))
        self.covered = np.array([len(c) > 0 for c in self.ecells], dtype=bool)
        lens = np.array([len(c) for c in self.ecells])
        self._cat = np.concatenate(self.ecells).astype(np.int64) if lens.sum() else np.zeros(0, np.int64)
        self._starts = (np.cumsum(lens) - lens)[lens > 0]
        # snapping
        lat0 = math.radians(float(np.mean(self.lat))) if self.n else 0.0
        self._kx = 111_320 * math.cos(lat0)
        self.tree = cKDTree(np.c_[self.lat * 111_320, self.lon * self._kx]) if self.n else None
        self.hospitals = [h for h in osm.get("hospitals", [])]
        major = [h for h in self.hospitals if h["kind"] == "hospital"]
        self.targets = major if len(major) >= 1 else self.hospitals
        snapped = {self.snap(h["lat"], h["lon"]) for h in self.targets} - {-1}
        if not snapped:  # hospital set back from the road network: allow a longer access walk
            snapped = {self.snap(h["lat"], h["lon"], max_m=6000) for h in self.hospitals} - {-1}
        self.hnodes = np.array(sorted(snapped), dtype=np.int64)
        grid_w, grid_s, grid_e, grid_n = grid.bounds
        self.places = [p for p in osm.get("places", [])
                       if grid_s <= p["lat"] <= grid_n and grid_w <= p["lon"] <= grid_e]
        self.pnodes = np.array([self.snap(p["lat"], p["lon"]) for p in self.places], dtype=np.int64)
        self.base = self.times(np.zeros(len(self.edges), bool))
        # relief shelters (schools, community halls…); hospitals double as shelters if none were downloaded
        sh = osm.get("shelters") or [dict(h, kind="hospital") for h in self.hospitals]
        self.shelters = []
        for x in sh:
            nd = self.snap(x["lat"], x["lon"], max_m=800)
            if nd >= 0:
                r, c = grid.cell_of(x["lat"], x["lon"])
                self.shelters.append(dict(x, node=nd, cell=int(r) * grid.nx + int(c) if r >= 0 else -1))
        self.pair = {}
        for i, (u, v) in enumerate(zip(self.eu, self.ev)):
            k = (min(u, v), max(u, v))
            if k not in self.pair or self.etime[i] < self.etime[self.pair[k]]:
                self.pair[k] = i

    def snap(self, lat, lon, max_m=1500):
        if self.tree is None:
            return -1
        d, i = self.tree.query([lat * 111_320, lon * self._kx])
        return int(i) if d <= max_m else -1

    def edge_risk(self, p_flat):
        """Highest landslide/flood probability of any cell the road passes through."""
        out = np.zeros(len(self.edges), dtype="float32")
        if len(self._cat):
            out[self.covered] = np.maximum.reduceat(p_flat[self._cat], self._starts)
        return out

    def times(self, blocked):
        """Seconds from every node to its nearest hospital, with blocked edges removed."""
        if not len(self.hnodes) or not self.n:
            return np.full(self.n, np.inf)
        keep = ~blocked
        u, v, w = self.eu[keep], self.ev[keep], self.etime[keep]
        m = csr_matrix((np.r_[w, w], (np.r_[u, v], np.r_[v, u])), shape=(self.n, self.n))
        return dijkstra(m, directed=True, indices=self.hnodes, min_only=True)

    def place_status(self, t):
        out = []
        for p, nd in zip(self.places, self.pnodes):
            if nd < 0:
                continue
            b, a = float(self.base[nd]), float(t[nd])
            if not np.isfinite(b):
                continue  # never connected in OSM data – ignore
            if not np.isfinite(a):
                st = "cut"
            elif a > b * 1.5 and a - b > 300:
                st = "delayed"
            else:
                st = "ok"
            out.append({"name": p["name"], "lat": p["lat"], "lon": p["lon"], "pop": p.get("pop"),
                        "base_min": round(b / 60, 1), "now_min": None if not np.isfinite(a) else round(a / 60, 1),
                        "status": st})
        return out

    def evacuate(self, blocked, edge_p, p_flat, statuses, limit=8):
        """Safest road route from each threatened place to the nearest shelter outside the danger zone."""
        safe = [s for s in self.shelters if s["cell"] < 0 or p_flat[s["cell"]] < 0.3]
        if not safe or not self.n:
            return [], []
        snodes = np.array(sorted({s["node"] for s in safe}), dtype=np.int64)
        by_node = {}
        for s in safe:
            by_node.setdefault(s["node"], s)
        keep = ~blocked
        w = self.etime * (1 + 4 * np.clip((edge_p - 0.35) / 0.4, 0, 1))   # avoid roads that are about to fail
        u, v, ww = self.eu[keep], self.ev[keep], w[keep]
        m = csr_matrix((np.r_[ww, ww], (np.r_[u, v], np.r_[v, u])), shape=(self.n, self.n))
        dist, pred, src = dijkstra(m, directed=True, indices=snodes, min_only=True, return_predecessors=True)
        need = []
        for st in statuses:
            r, c = self.grid.cell_of(st["lat"], st["lon"])
            pc = float(p_flat[int(r) * self.grid.nx + int(c)]) if r >= 0 else 0.0
            if pc > 0.4 or st["status"] != "ok":
                need.append((pc + (1 if st["status"] == "cut" else 0.5 if st["status"] == "delayed" else 0), st))
        need.sort(key=lambda x: -x[0])
        routes, stranded = [], []
        for _, st in need[:limit]:
            nd = self.snap(st["lat"], st["lon"])
            if nd < 0:
                continue
            if not np.isfinite(dist[nd]):
                stranded.append(st["name"])
                continue
            coords, km, node = [], 0.0, nd
            for _ in range(5000):
                prv = pred[node]
                if prv < 0:
                    break
                ei = self.pair.get((min(node, prv), max(node, prv)))
                if ei is not None:
                    g = self.edges[ei]["geom"]
                    seg = g if self.eu[ei] == node else g[::-1]
                    coords.extend(seg if not coords else seg[1:])
                    km += self.elen[ei] / 1000
                node = prv
            sh = by_node.get(int(src[nd]), {})
            if not coords:   # the place already sits at a shelter
                continue
            routes.append({"place": st["name"], "shelter": sh.get("name", "Shelter"), "kind": sh.get("kind", ""),
                           "km": round(float(km), 1), "min": int(round(float(dist[nd]) / 60)), "status": st["status"],
                           "coords": coords})
        return routes, stranded
