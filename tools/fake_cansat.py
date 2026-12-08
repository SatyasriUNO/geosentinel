"""Pretend to be CanSat hardware: sends the same JSON packets the ESP32 firmware sends.

    python tools/fake_cansat.py --region krpuram --lat 13.0255 --lon 77.6610 --alarm
    python tools/fake_cansat.py --region wayanad --lat 11.4700 --lon 76.1500 --alarm

Use it to test the dashboard, or as a backup if the real probe misbehaves on stage.
"""
import argparse
import math
import random
import time

import requests


def pressure(alt_msl):
    return 1013.25 * (1 - 2.25577e-5 * alt_msl) ** 5.25588


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--region", default="krpuram", choices=["krpuram", "wayanad"])
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--id", default="CANSAT-HW1")
    ap.add_argument("--drop", type=float, default=120.0, help="drop height above ground, m")
    ap.add_argument("--ground-elev", type=float, default=900.0)
    ap.add_argument("--alarm", action="store_true", help="simulate slope tilt (Wayanad) or rising water (KR Puram)")
    ap.add_argument("--speed", type=float, default=2.0, help="packets per second")
    a = ap.parse_args()
    url = f"{a.server}/api/cansat/telemetry?region={a.region}"
    alt, lat, lon, t = a.drop, a.lat, a.lon, 0.0
    print(f"Sending to {url}  (Ctrl+C to stop)")
    while alt > 0:
        pkt = {"id": a.id, "phase": "descent", "alt_m": round(alt, 1), "alt_msl": round(a.ground_elev + alt, 1),
               "pressure_hpa": round(pressure(a.ground_elev + alt) + random.gauss(0, 0.05), 2),
               "temp_c": round(26 - 0.0065 * alt + random.gauss(0, 0.05), 2), "humidity": round(70 + alt * 0.01, 1),
               "vz": -6.4, "lat": round(lat, 6), "lon": round(lon, 6), "batt_v": 4.1}
        requests.post(url, json=pkt, timeout=5)
        print(f"descent  {alt:6.1f} m")
        alt -= 6.4
        lat += 0.00001
        t += 1
        time.sleep(1 / a.speed)
    tilt, water, soil = 0.3, 0.0, 38.0
    for i in range(400):
        if a.alarm and i > 5:
            tilt = min(9.0, tilt + 0.6) if a.region == "wayanad" else tilt
            water = min(70.0, water + 6) if a.region == "krpuram" else water
            soil = min(95.0, soil + 2)
        pkt = {"id": a.id, "phase": "ground", "alt_m": 0, "lat": round(lat, 6), "lon": round(lon, 6),
               "soil_pct": round(soil, 1), "tilt_deg": round(tilt + random.gauss(0, 0.05), 2),
               "vib_g": round(0.02 + (0.2 if tilt > 3 else 0) + abs(random.gauss(0, 0.01)), 3),
               "water_cm": round(water, 1), "temp_c": 25.0, "humidity": 85, "batt_v": round(4.08 - i * 0.0005, 3)}
        r = requests.post(url, json=pkt, timeout=5).json()
        print(f"ground   soil {soil:4.0f}%  tilt {tilt:4.1f}°  water {water:4.0f} cm  {('model updated' if r.get('model_update') else '')}")
        time.sleep(2)


if __name__ == "__main__":
    main()
