# Likely judge questions and honest answers

**Is the data real?**

Yes:

- **Terrain:** Copernicus 30 m DEM.
- **Land cover:** ESA WorldCover 10 m, derived from Sentinel-1 and Sentinel-2.
- **Roads, hospitals and place names:** OpenStreetMap.
- **Live rain and soil moisture:** the Open-Meteo forecast.
- **Replays:** ERA5 reanalysis for the actual dates.

The only synthetic data is in the offline Kallar Valley simulator at `/sim`, which is clearly labelled.

**Is the model trained? How accurate is it?**

Not yet. The weights are hand-set from published landslide and urban-flood factors. That is a deliberate choice
for the prototype: every factor is visible and explainable.

The next step is to fit XGBoost on:

- the GSI landslide inventory, for Wayanad
- BBMP flood-prone-spot records, for Bengaluru

We would test with spatial cross-validation by watershed, and back-test on the 2018, 2019 and 2024 Kerala events
and the 2022 Bengaluru floods. We are not claiming an accuracy number yet.

**How is this different from NASA LHASA or GSI's forecasting?**

- **NASA LHASA** is global, at 1 km. Its forecasts are up to three days ahead, and it also maps road and
  population exposure.
- **GSI's national forecasting centre** issues regional bulletins.

GeoSentinel adds three things together:

1. 100 m cells.
2. A road-network cascade: who actually loses hospital access, and at what hour.
3. Ranked actions with lead time.

It also covers urban floods with the same engine.

**Why is the replay's risk lower than what happened?**

ERA5 averages rain over roughly 25 km cells, so it smooths out cloudbursts. The **Rain ×** slider shows how the
cascade responds when rain matches what the local gauges measured. In deployment, we would feed IMD
station and radar data instead.

**What does "real time" mean here?**

- The forecast refreshes every 10 minutes (Open-Meteo updates hourly).
- The radar loop covers the last 2 hours.
- Risk and the cascade are recomputed for all 72 hours on each refresh. That takes seconds on a laptop.

**What happens without internet?**

Everything is cached on disk:

- `--offline` mode runs the full model on the last forecast and both replays.
- A Raspberry Pi 5 can run the same server inside a district control room.

**How does it scale?**

- A district at 100 m is about 50,000–500,000 cells. That is milliseconds of numpy per hour.
- Dijkstra on a district road graph takes tens of milliseconds.
- New regions are a bounding box in `config.py` plus one prefetch command.

**Why logistic models and not deep learning?**

District officers need to trust and explain a red cell. Click any cell and the dashboard shows each factor's
contribution. GeoVision (Siamese U-Net on Sentinel-1) is the next module, for detecting fresh landslide scars
after an event.

**Cost?**

The data and software cost nothing to run. Hosting is one small VM per state, or a Raspberry Pi per district.

**Copernicus is a surface model. Doesn't that break flood mapping in a city?**

It can. We smooth it before computing ponding and height-above-drain. With bare-earth data (for example Bhuvan
CartoDEM or a municipal LiDAR survey), results would sharpen.

**Who would use it?**

- District and state disaster management authorities
- PWD and NHAI road divisions
- Electricity boards
- BBMP storm-water drain teams
- Insurers, through an API

**What would you build next?**

1. A trained model.
2. IMD radar and gauge ingestion.
3. The GeoVision radar change detection.
4. A pilot with one district for one monsoon season.

**Is the CanSat real?**

The software is real end to end. The dashboard's "Deploy CanSat" is a physics-based simulation, marked
SIMULATED. Real hardware posts the same JSON packets to `/api/cansat/telemetry`. The ESP32 firmware and wiring
are in `firmware/`, using a BME280, MPU6050, soil sensor and ultrasonic water sensor. In the field it would talk
to the control-room Raspberry Pi over LoRa on 865–867 MHz.

**How does one probe change a district-wide model?**

The probe corrects the model in a small area around it:

- **Soil moisture:** replaces the forecast's soil-wetness estimate within about 600 m.
- **Tilt above 3°:** raises landslide risk within about 300 m.
- **Water depth:** raises flood risk within about 300 m. A dry reading lowers it, which cuts false alarms.

The rest of the map is unchanged. The probe adds ground truth exactly where the model is least sure.

**Why should a drone drop it, rather than installing permanent sensors?**

Permanent gauges are sparse and expensive to maintain on every slope. After a landslide, roads are closed. A
drone reaches the slope in minutes and leaves a probe that keeps reporting.

**Are the Malayalam / Kannada / Hindi alerts correct?**

They are template-generated. Before real use, a native speaker and the district authority would approve the
wording.
