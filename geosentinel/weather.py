"""Rainfall and weather.

Live   : Open-Meteo forecast API (no key) – past 48 h + next 72 h hourly rain, soil moisture, current weather.
Replay : Open-Meteo historical archive (ERA5 reanalysis, no key) for the real disaster dates.
Extra  : OpenWeatherMap current conditions if OWM_API_KEY is set in .env.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

from .config import ANTECEDENT_H, HOURS, OWM_API_KEY, TZ
from .util import http_json, log

FORECAST = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
CURRENT_VARS = ("temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,rain,"
                "weather_code,cloud_cover,wind_speed_10m,wind_direction_10m")

WMO = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
       51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain",
       65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain", 71: "Snow", 73: "Snow", 75: "Snow",
       80: "Rain showers", 81: "Heavy showers", 82: "Violent showers", 95: "Thunderstorm",
       96: "Thunderstorm, hail", 99: "Thunderstorm, hail"}


def sample_points(bbox, n=3):
    w, s, e, nn = bbox
    lats = np.linspace(nn, s, n)
    lons = np.linspace(w, e, n)
    return [(float(la), float(lo)) for la in lats for lo in lons]


def _as_list(js):
    return js if isinstance(js, list) else [js]


def _series(item, *names):
    h = item.get("hourly", {})
    for name in names:
        if name in h and h[name] is not None:
            return [np.nan if v is None else float(v) for v in h[name]]
    return None


def _assemble(items, i0, kind, source, points):
    times = items[0]["hourly"]["time"]
    n = len(times)
    if i0 + HOURS >= n:
        i0 = max(ANTECEDENT_H, n - HOURS - 1)
    rain = np.array([_series(it, "precipitation") for it in items], dtype=float).T  # (time, point)
    rain = np.nan_to_num(rain, nan=0.0)
    soil = [_series(it, "soil_moisture_9_to_27cm", "soil_moisture_7_to_28cm") for it in items]
    soil0 = [None if s is None or np.isnan(s[i0]) else round(s[i0], 3) for s in soil]
    a0 = max(0, i0 - ANTECEDENT_H)
    window = rain[i0:i0 + HOURS + 1].copy()
    window[0] = 0.0
    return {
        "kind": kind, "source": source,
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "points": points,
        "times": times[i0:i0 + HOURS + 1],
        "antecedent": rain[a0:i0].sum(axis=0).round(2).tolist(),
        "past": rain[a0:i0].mean(axis=1).round(2).tolist(),
        "past_pts": rain[a0:i0].round(2).tolist(),
        "past_times": times[a0:i0],
        "rain": window.round(2).tolist(),
        "soil": soil0,
    }


def fetch_live(bbox):
    pts = sample_points(bbox)
    js = http_json(FORECAST, params={
        "latitude": ",".join(f"{p[0]:.4f}" for p in pts),
        "longitude": ",".join(f"{p[1]:.4f}" for p in pts),
        "hourly": "precipitation,soil_moisture_9_to_27cm",
        "current": CURRENT_VARS,
        "past_days": 2, "forecast_days": 4, "timezone": TZ,
    }, timeout=40)
    items = _as_list(js)
    times = items[0]["hourly"]["time"]
    centre = items[len(items) // 2]
    cur = centre.get("current", {})
    now_hour = (cur.get("time") or times[0])[:13] + ":00"
    i0 = times.index(now_hour) if now_hour in times else ANTECEDENT_H
    out = _assemble(items, i0, "live", "Open-Meteo forecast (ECMWF/GFS/ICON blend)", pts)
    out["current"] = {
        "time": cur.get("time"), "temp": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
        "humidity": cur.get("relative_humidity_2m"), "rain": cur.get("rain", cur.get("precipitation")),
        "cloud": cur.get("cloud_cover"), "wind": cur.get("wind_speed_10m"), "wind_dir": cur.get("wind_direction_10m"),
        "code": cur.get("weather_code"), "text": WMO.get(cur.get("weather_code"), "—"), "source": "Open-Meteo",
    }
    if OWM_API_KEY:
        try:
            lat, lon = pts[len(pts) // 2]
            o = http_json("https://api.openweathermap.org/data/2.5/weather", params={
                "lat": lat, "lon": lon, "appid": OWM_API_KEY, "units": "metric"}, timeout=15, retries=1)
            out["owm"] = {"temp": o["main"]["temp"], "humidity": o["main"]["humidity"],
                          "text": o["weather"][0]["description"].capitalize(),
                          "rain_1h": o.get("rain", {}).get("1h", 0), "wind": round(o["wind"]["speed"] * 3.6, 1),
                          "place": o.get("name", "")}
        except Exception as exc:  # noqa: BLE001
            log(f"   OpenWeatherMap failed (key may still be activating): {str(exc)[:80]}")
    return out


def fetch_replay(bbox, start_iso: str):
    pts = sample_points(bbox)
    start = dt.datetime.fromisoformat(start_iso)
    d0 = (start - dt.timedelta(hours=ANTECEDENT_H)).date()
    d1 = (start + dt.timedelta(hours=HOURS + 1)).date()
    js = http_json(ARCHIVE, params={
        "latitude": ",".join(f"{p[0]:.4f}" for p in pts),
        "longitude": ",".join(f"{p[1]:.4f}" for p in pts),
        "hourly": "precipitation,soil_moisture_7_to_28cm",
        "start_date": d0.isoformat(), "end_date": d1.isoformat(), "timezone": TZ,
    }, timeout=60)
    items = _as_list(js)
    times = items[0]["hourly"]["time"]
    i0 = times.index(start.strftime("%Y-%m-%dT%H:%M"))
    return _assemble(items, i0, "replay", "ERA5 reanalysis via Open-Meteo archive", pts)
