"""`python -m geosentinel` – download data if missing, then start the dashboard."""
import sys

from . import prefetch, server
from .config import REGIONS, region_dir

missing = [k for k in REGIONS if not (region_dir(k) / "static.npz").exists() or not (region_dir(k) / "osm.json").exists()]
if missing:
    print(f"First run: downloading data for {', '.join(missing)} (needs internet, 3–8 minutes)…")
    prefetch.main([])
sys.exit(server.main(sys.argv[1:]))
