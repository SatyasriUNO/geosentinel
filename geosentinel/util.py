"""Small helpers: HTTP with retries, JSON cache files, logging."""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import requests

UA = {"User-Agent": "GeoSentinel/1.0 (hackathon prototype; contact via GitHub)"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def http_json(url: str, params=None, data=None, timeout=60, retries=3, method="GET"):
    """GET/POST returning parsed JSON. Retries with backoff; raises the last error."""
    last = None
    for attempt in range(retries):
        try:
            if method == "POST":
                r = requests.post(url, data=data, params=params, timeout=timeout, headers=UA)
            else:
                r = requests.get(url, params=params, timeout=timeout, headers=UA)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code} from {url}")
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001 - we want every failure retried
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise last  # type: ignore[misc]


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
