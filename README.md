# GeoSentinel

Simulation Website: https://helios-five-blue.vercel.app/

**Seeing risks before they become disasters.**

GeoSentinel is a live geospatial early-warning dashboard. It combines real terrain, real land cover, real
OpenStreetMap roads and hospitals, and live rainfall forecasts. It then predicts, for every 100 m cell over the
next 72 hours:

- **Wayanad (Kerala):** where **landslides** are likely
- **KR Puram, Bengaluru:** where **urban flooding** is likely

Then it runs a **cascade engine** on the road network to answer the question a district control room actually
has: *which roads fail, which places lose their route to a hospital, and when?*

Both regions also have **replays** of real disasters: the Wayanad landslides of 30 July 2024, and two Bengaluru
floods: 4–5 September 2022 (Mahadevapura and the Outer Ring Road) and 18–19 May 2025 (Sai Layout, Horamavu).

Everything uses free, open data. **No API key is required.** Two optional keys add extras:
OpenWeatherMap for a live rain map layer, and Telegram for alerts to your phone.

---

## 1. Set up (tonight, with internet)

You need **Python 3.10 or newer**. Check with `python3 --version` (Windows: `python --version`).

### macOS / Linux

```bash
cd ~
unzip ~/Downloads/geosentinel-app.zip -d ~
cd ~/geosentinel-app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m geosentinel.prefetch
python -m geosentinel.server
```

### Windows (PowerShell)

```powershell
cd $HOME
Expand-Archive "$HOME\Downloads\geosentinel-app.zip" -DestinationPath $HOME
cd $HOME\geosentinel-app
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python -m geosentinel.prefetch
python -m geosentinel.server
```

If PowerShell refuses to run `Activate.ps1`, run this once, then try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### What the prefetch step does

`python -m geosentinel.prefetch` downloads and caches, for both regions:

- the terrain
- the land cover
- the roads, hospitals and place names
- the live forecast
- the replay rainfall

It takes about 3–8 minutes and prints each step. If a step fails (usually a busy OpenStreetMap server), run the
same command again. Finished steps are skipped.

Check what is cached at any time:

```bash
python -m geosentinel.prefetch --status
```

### Opening the dashboard

`python -m geosentinel.server` starts the app and opens **http://localhost:8000** in your browser.
Stop it with `Ctrl + C`.

A shortcut that does both steps (downloads only if data is missing):

```bash
python -m geosentinel
```

---

## 2. Make the demo impossible to break

Commit the cache folder `data/cache/` to git. Once you have run the prefetch step, the app works with **no
internet at all**: terrain, roads, replays and the last forecast all load from disk.

Three levels of fallback at the venue:

| Situation | Command | What still works |
|---|---|---|
| Wi-Fi works | `python -m geosentinel.server` | Everything, live forecast refreshed every 10 min |
| Wi-Fi is slow or blocked | `python -m geosentinel.server --offline` | Everything except live refresh, radar, satellite and map tiles. Use the **Terrain (offline)** basemap. |
| Something is badly wrong | open **http://localhost:8000/sim** | The original Kallar Valley simulator, fully offline |

Before you present, run this. It tells you which services are reachable and what is cached:

```bash
python -m geosentinel.doctor
```

Refresh only the rainfall in the morning (fast, about 20 seconds):

```bash
python -m geosentinel.prefetch --weather-only
```

---

## 3. Optional keys (both free)

Open the settings file with `nano .env`. Fill in the lines, then save with `Ctrl + O`, `Enter`, and exit with
`Ctrl + X`. Restart the server after changing `.env`.

### OpenWeatherMap: live precipitation layer and a second weather source

1. Sign up at https://home.openweathermap.org/users/sign_up
2. Open the **API keys** tab and copy the default key.
3. In `.env`, set `OWM_API_KEY=your_key_here`

**New keys can take up to 2 hours to start working.** Do this tonight. Until the key is active, the
**OWM rain** layer stays empty, and the rest of the app is unaffected.

### Telegram: send the current alert to a phone, live in front of the judges

1. In Telegram, open **@BotFather**, send `/newbot`, and follow the prompts. Copy the token it gives you.
2. Send any message (for example "hi") to your new bot from the phone you want alerts on.
3. In a browser, open `https://api.telegram.org/bot<TOKEN>/getUpdates`, replacing `<TOKEN>` with your token.
   Find `"chat":{"id":123456789` and copy that number.
4. In `.env`, set:
   ```
   TELEGRAM_BOT_TOKEN=123456:ABC...
   TELEGRAM_CHAT_ID=123456789
   ```
5. Restart the server. The **Send alert to phone** button turns orange.

---

## 4. Push to GitHub

Create an empty repository on github.com (no README, no .gitignore), then run:

```bash
cd ~/geosentinel-app
git init
git add .
git commit -m "GeoSentinel: live landslide and urban-flood early warning with cascade engine"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/geosentinel.git
git push -u origin main
```

Your `.env` file (with your keys) is listed in `.gitignore`, so it is never uploaded.

---

## 5. Using the dashboard

| Control | What it does |
|---|---|
| Region buttons (top) | Wayanad landslides, or KR Puram urban flooding |
| **Live forecast** / **Replay** buttons | Next 72 h from the live forecast, or a real past disaster (one button per event) |
| Timeline + ▶ | Scrub or play through 72 hours. The coloured strip shows the alert level for each hour. |
| **Rain ×** slider | What-if: scale the rainfall from 0.5× to 3× and watch the cascade change |
| Click anywhere on the map | Explains that cell's risk: each factor that pushed it up or down |
| Click a place in the right panel | Flies to it |
| Click an action | Jumps to the hour it refers to |
| Map layers | Dark, satellite, streets or offline terrain basemaps. Overlays: live radar loop, NASA satellite image, OpenWeatherMap rain. |
| Keyboard | `Space` play/pause · `←` `→` step one hour · `H` hide the panels for a clean map |

---

## 6. How it works

```
 Copernicus DEM ─┐                ┌─ slope, curvature, drainage, ponding (priority-flood + D8)
 ESA WorldCover ─┼─ 100 m grid ───┤
 Open-Meteo rain ┘                └─ hazard model ──► P(landslide) or P(flood), every hour, 72 h
                                                       │
 OpenStreetMap roads + hospitals ──► road graph ───────┴─► cascade: blocked roads → Dijkstra from
                                                            every hospital → places cut off / delayed
                                                            → alert level → ranked actions → Telegram
```

### Data sources (all free, no key)

| Layer | Source |
|---|---|
| Elevation | Copernicus GLO-30 DEM, cloud-optimised GeoTIFFs on AWS Open Data. Falls back to the Open-Meteo Elevation API. |
| Land cover | ESA WorldCover 2021 v200, 10 m, derived from Sentinel-1 and Sentinel-2 |
| Roads, hospitals, places | OpenStreetMap via the Overpass API |
| Live rain, soil moisture, weather | Open-Meteo forecast API |
| Replay rain | ERA5 reanalysis via the Open-Meteo archive API (Wayanad 30 Jul 2024; Bengaluru 4–5 Sep 2022 and 18–19 May 2025) |
| Radar loop | RainViewer public API |
| Satellite image | NASA GIBS, VIIRS true colour |
| Basemaps | Esri Dark Gray Canvas and World Imagery, OpenStreetMap |

### Landslide model (Wayanad)

A logistic model. These factors push risk up:

- slope
- drainage convergence (flow accumulation, concave hollows)
- soil wetness (Open-Meteo soil moisture plus new rain)
- cumulative rain: the past 48 h plus the forecast so far

These factors pull it down:

- tree cover
- built-up land

A road is **blocked** when a cell under it passes 80%. Blocked roads stay blocked for the rest of the timeline.

### Urban-flood model (KR Puram)

A logistic model built from:

- **Terrain:** ponding depth (depressions found by a priority-flood fill) and height above the nearest drain (HAND)
- **Surface:** the paved fraction, and how close the cell is to a lake or drain
- **Rain:** the last 24 h of rain, and the last 3 h for short bursts

A road is **waterlogged** when a cell under it passes 70%. Unlike landslides, it reopens as the water drains.

### Cascade engine

The OpenStreetMap roads are split at junctions into a graph. Each hour:

1. Every road that crosses a failed cell is removed.
2. A multi-source Dijkstra from every hospital gives each place its ambulance travel time.

From that, each place is:

- **cut off** if no route is left
- **slowed** if the trip takes more than 1.5× as long and at least 5 minutes longer

### Honest limits (say these before the judges ask)

- **The model weights are hand-set** from the landslide and flood literature. They are not trained yet. The next
  step is to fit XGBoost on the GSI landslide inventory and on BBMP flood-point records.
- **ERA5 replay rainfall is smoothed** over roughly 25 km, so real cloudbursts were more intense than the replay.
  The **Rain ×** slider shows sensitivity to that.
- **Copernicus is a surface model (DSM).** In Bengaluru it includes buildings. GeoSentinel smooths it before the
  hydrology, but a bare-earth model would be better.
- **OpenStreetMap coverage varies.** Places without a road connection in OSM are left out of the hospital-access
  list.

---

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `pip install` fails on **rasterio** | Run `pip install fastapi uvicorn numpy scipy requests pillow`. The app then uses the Open-Meteo elevation fallback and default land cover. |
| Prefetch says Overpass failed | OpenStreetMap servers get busy. Wait a minute and run the same command again. |
| `Address already in use` | Run `python -m geosentinel.server --port 8080` and open http://localhost:8080 |
| Map tiles are grey | No internet. Click **Terrain (offline)** under Map layers. |
| OWM rain layer is empty | The key is not active yet (this takes up to 2 h), or it is not set in `.env` |
| Show it on another laptop on the same Wi-Fi | Run `python -m geosentinel.server --host 0.0.0.0`, then open `http://YOUR_LAPTOP_IP:8000` |
| Self-test without internet | macOS/Linux: `GEOSENTINEL_DATA=/tmp/gs-test python -m tests.mock_prefetch` then `GEOSENTINEL_DATA=/tmp/gs-test python -m geosentinel.server --offline`. This uses synthetic data in a temporary folder. |

---

## 8. Project layout

```
geosentinel-app/
├── geosentinel/
│   ├── config.py      regions, grid, .env loading
│   ├── terrain.py     Copernicus DEM, slope, priority-flood, D8 drainage, HAND
│   ├── landcover.py   ESA WorldCover fractions per cell
│   ├── osm.py         Overpass roads / hospitals / places, road graph
│   ├── weather.py     Open-Meteo live + ERA5 replay, OpenWeatherMap
│   ├── models.py      landslide + urban-flood models, per-cell explanations
│   ├── cascade.py     blocked roads, Dijkstra hospital access
│   ├── engine.py      72-hour scenarios, alerts, actions, map images
│   ├── server.py      FastAPI app, Telegram, tile and radar proxies
│   ├── prefetch.py    download + cache everything
│   └── doctor.py      connectivity and cache check
├── static/            dashboard (index.html, app.js, style.css), offline simulator (sim.html), vendored Leaflet + fonts
├── data/cache/        cached data per region (commit this)
├── tests/             offline synthetic self-test
└── docs/              demo script and judge Q&A
```

---

## 9. New: CanSat probes, evacuation routes, lead time, local-language alerts

### CanSat probes (GeoSentinel Probe)

A drone-dropped CanSat profiles the air on the way down (pressure, temperature, humidity, GPS). After landing it
stays as a ground sensor (soil moisture, tilt, water depth). Each probe corrects the model around it:

- Wetter soil than the forecast assumed, or a tilt above 3°, **raises** the risk.
- Dry soil **lowers** it, which cuts false alarms.

**Simulated probe:** click **Deploy CanSat** (right panel), then click the map. You see the descent with live
readings, then the landing. The map updates with the probe's ground truth.

**Fake hardware probe:** this sends exactly what the real ESP32 sends. In a second terminal, with the virtual
environment active, run:

```bash
python tools/fake_cansat.py --region krpuram --lat 13.0255 --lon 77.6610 --alarm
python tools/fake_cansat.py --region wayanad --lat 11.4700 --lon 76.1500 --alarm
```

**Real hardware:** see `firmware/README.md` for the parts list, wiring and flashing steps. Then start the server
so the ESP32 can reach it:

```bash
python -m geosentinel.server --host 0.0.0.0
```

The probe sends JSON to `POST /api/cansat/telemetry`.

### Evacuation routes

The green dashed lines show the safest road from each threatened place to the nearest relief shelter (a school,
college, community hall or town hall from OpenStreetMap). The route avoids roads that are predicted to fail. Turn
it on and off with the **Evacuation** chip.

If the shelters did not download, hospitals are used as evacuation points. To add the shelters, run
`python -m geosentinel.prefetch` once more.

### Lead time

Each replay works out when GeoSentinel would first have raised YELLOW or ORANGE, compared with the real event
time. The result is shown in the yellow box under the alert, for example
"⏱ 19 h of warning … before the Mundakkai debris flows".

### Alerts in local languages

**Alert preview** shows the current alert in three languages:

- English
- Malayalam (Wayanad) or Kannada (KR Puram)
- Hindi

**Send alert to phone** sends all three to Telegram.

## Credits and licences

Contains modified Copernicus DEM data (© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018,
provided under COPERNICUS by the European Union and ESA). ESA WorldCover © ESA WorldCover project, CC BY 4.0.
Map data © OpenStreetMap contributors, ODbL. Weather data by Open-Meteo.com, CC BY 4.0. ERA5 © ECMWF / Copernicus
Climate Change Service. Radar: weather data by RainViewer. Imagery: NASA GIBS, Esri. Basemaps © Esri and OpenStreetMap contributors.
Leaflet (BSD-2). Barlow fonts (SIL OFL).

Code: MIT licence.

## 10. Reliability algorithms and the CanSat CAD viewer (fix5 + fix6)

| Algorithm | File | What it does |
|---|---|---|
| Infinite-slope Factor of Safety + Monte Carlo | `geosentinel/physics.py` | Physics check on the landslide map. FS < 1 = slope should fail. Click a cell to see FS and the chance of failure over 600 soil samples. |
| SCS Curve Number runoff + ponding | `geosentinel/physics.py` | Physics check on the flood map: runoff (mm) and estimated standing water (cm). |
| Rainfall thresholds | `geosentinel/physics.py` | Caine 1980 / Guzzetti 2008 intensity–duration limits (landslides), IMD 24 h categories (floods). |
| 24-run ensemble | `geosentinel/physics.py`, `GET /api/ensemble` | Rain ±35 %, timing ±4 h. Confidence band and chance of ORANGE each hour. |
| Kalman filter + CUSUM | `geosentinel/cansat.py` | Smooths probe readings, rejects glitches, detects steady tilt creep (~1°) before the fixed 3° limit. |

The dashboard's left panel has a **Reliability checks** card showing how many of the three methods flag danger.

**3D CAD review:** open http://localhost:8765/cansat (or "View 3D model" in the CanSat panel). Modes: Assembled, Exploded, Section, X-ray, Mission. three.js is vendored in `static/vendor/three/`, so it works offline.

**Sensor demo:** "Sensor demo" in the CanSat panel, then click the map. A simulated probe streams real-format packets (1 Hz descent, every 2 s on the ground) through the same path real hardware uses: `POST /api/cansat/demo?region=..&lat=..&lon=..`.
