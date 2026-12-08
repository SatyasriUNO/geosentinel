"""Check internet access to every data service and what is cached.  python -m geosentinel.doctor"""
import requests

from . import config
from .prefetch import status

CHECKS = [
    ("Open-Meteo forecast (live rain)", "https://api.open-meteo.com/v1/forecast?latitude=13&longitude=77.7&current=temperature_2m"),
    ("Open-Meteo archive (replays)", "https://archive-api.open-meteo.com/v1/archive?latitude=13&longitude=77.7&start_date=2022-09-04&end_date=2022-09-04&hourly=precipitation"),
    ("Copernicus DEM on AWS", "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N13_00_E077_00_DEM/Copernicus_DSM_COG_10_N13_00_E077_00_DEM.tif"),
    ("ESA WorldCover on AWS", "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N12E075_Map.tif"),
    ("Overpass (OpenStreetMap)", "https://overpass-api.de/api/status"),
    ("RainViewer radar", "https://api.rainviewer.com/public/weather-maps.json"),
    ("NASA GIBS satellite", "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml"),
    ("Esri basemap", "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/10/478/730"),
]


def main():
    print("\nInternet checks")
    for name, url in CHECKS:
        try:
            r = requests.head(url, timeout=8, allow_redirects=True)
            if r.status_code >= 400:
                r = requests.get(url, timeout=8, stream=True)
            ok = r.status_code < 400
            print(f"  {'OK  ' if ok else 'FAIL'} {name}  (HTTP {r.status_code})")
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL {name}  ({type(exc).__name__})")
    print(f"\nOpenWeatherMap key: {'set' if config.OWM_API_KEY else 'not set (optional)'}")
    print(f"Telegram alerts:    {'set' if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID else 'not set (optional)'}")
    status()


if __name__ == "__main__":
    main()
