"""Regions, paths and settings for GeoSentinel."""
from __future__ import annotations

import math
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
DATA = Path(os.environ.get("GEOSENTINEL_DATA", ROOT / "data" / "cache"))
TZ = "Asia/Kolkata"
HOURS = 72          # forecast / replay window shown on the timeline
ANTECEDENT_H = 48   # rain before hour 0 that still counts (soil memory)


def load_env() -> None:
    """Read KEY=VALUE lines from .env into os.environ (no extra package needed)."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()

OWM_API_KEY = os.environ.get("OWM_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
REFRESH_MINUTES = int(os.environ.get("REFRESH_MINUTES", "10") or 10)

# bbox = (west, south, east, north) in degrees.
REGIONS: dict[str, dict] = {
    "wayanad": {
        "name": "Wayanad",
        "subtitle": "Mundakkai – Chooralmala – Meppadi, Kerala",
        "hazard": "landslide",
        "bbox": (76.08, 11.43, 76.22, 11.58),
        "osm_margin": 0.06,          # reach Kalpetta hospitals outside the risk grid
        "cell_m": 100,
        "zoom": 13,
        "road_types": "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|road|track|"
                      "motorway_link|trunk_link|primary_link|secondary_link|tertiary_link",
        "replays": [{
            "id": "jul2024", "short": "30 Jul 2024",
            "label": "Wayanad landslides · 30 Jul 2024",
            "start": "2024-07-28T00:00",          # hour 0 of the replay timeline
            "event": "2024-07-30T01:00",          # approximate time of the debris flows
            "event_label": "Mundakkai–Chooralmala debris flows",
        }],
    },
    "krpuram": {
        "name": "Bengaluru · KR Puram",
        "subtitle": "KR Puram – Mahadevapura – Outer Ring Road",
        "hazard": "flood",
        "bbox": (77.64, 12.93, 77.76, 13.04),
        "osm_margin": 0.02,
        "cell_m": 100,
        "zoom": 13,
        "road_types": "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|road|"
                      "motorway_link|trunk_link|primary_link|secondary_link|tertiary_link",
        "replays": [{
            "id": "sep2022", "short": "5 Sep 2022",
            "label": "Bengaluru floods · 4–5 Sep 2022",
            "start": "2022-09-03T00:00",
            "event": "2022-09-05T03:00",          # overnight downpour, ~131 mm (IMD)
            "event_label": "Mahadevapura / ORR flooding",
        }, {
            "id": "may2025", "short": "19 May 2025",
            "label": "Bengaluru floods · 18–19 May 2025",
            "start": "2025-05-17T00:00",
            "event": "2025-05-19T03:00",          # overnight downpour, ~105 mm (IMD)
            "event_label": "Sai Layout, Horamavu flooded",
        }],
    },
}


class Grid:
    """A north-up lat/lon grid of roughly square cells."""

    def __init__(self, bbox, cell_m: float):
        w, s, e, n = bbox
        lat0 = (s + n) / 2
        self.dlat = cell_m / 111_320.0
        self.dlon = cell_m / (111_320.0 * math.cos(math.radians(lat0)))
        self.nx = int(round((e - w) / self.dlon))
        self.ny = int(round((n - s) / self.dlat))
        self.west, self.north = w, n
        self.east = w + self.nx * self.dlon
        self.south = n - self.ny * self.dlat
        self.cell_m = cell_m

    @property
    def shape(self):
        return (self.ny, self.nx)

    @property
    def bounds(self):
        return (self.west, self.south, self.east, self.north)

    def cell_of(self, lat, lon):
        """Row/col of a point (numpy arrays welcome). Returns -1 when outside."""
        import numpy as np
        lat = np.asarray(lat, dtype=float)
        lon = np.asarray(lon, dtype=float)
        r = np.floor((self.north - lat) / self.dlat).astype(int)
        c = np.floor((lon - self.west) / self.dlon).astype(int)
        out = (r < 0) | (r >= self.ny) | (c < 0) | (c >= self.nx)
        r = np.where(out, -1, r)
        c = np.where(out, -1, c)
        return r, c

    def centers(self):
        import numpy as np
        lats = self.north - (np.arange(self.ny) + 0.5) * self.dlat
        lons = self.west + (np.arange(self.nx) + 0.5) * self.dlon
        return lats, lons

    def to_dict(self):
        return {"west": self.west, "south": self.south, "east": self.east, "north": self.north,
                "nx": self.nx, "ny": self.ny, "dlat": self.dlat, "dlon": self.dlon, "cell_m": self.cell_m}


def region_dir(key: str) -> Path:
    d = DATA / key
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_replay(key: str, mode: str) -> dict:
    """mode is 'replay:<id>' (or plain 'replay' for the first event)."""
    reps = REGIONS[key].get("replays", [])
    rid = mode.split(":", 1)[1] if ":" in mode else (reps[0]["id"] if reps else "")
    for r in reps:
        if r["id"] == rid:
            return r
    raise KeyError(f"{key}: unknown replay '{rid}'")


def grid_for(key: str) -> Grid:
    r = REGIONS[key]
    return Grid(r["bbox"], r["cell_m"])
