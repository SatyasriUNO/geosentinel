# Demo script: final build round (about 5 minutes)

## Before you walk in

Run these in the project folder, with the virtual environment active.

1. Check what is reachable and cached:
   ```bash
   python -m geosentinel.doctor
   ```
2. Refresh the rainfall (about 20 seconds):
   ```bash
   python -m geosentinel.prefetch --weather-only
   ```
3. Start the app:
   ```bash
   python -m geosentinel.server
   ```
4. In the browser, press `F11` for full screen.
5. Open the region you start with, so the map is already warm.
6. Keep your phone on the table with Telegram open, if you set it up.

**If the Wi-Fi is bad:** stop the server and start it with `python -m geosentinel.server --offline`. Then click
**Terrain (offline)** under Map layers.

---

## Running order

### 0:00 · Hook

**On screen:** Wayanad · Replay (30 Jul 2024). The map is at the start of the replay.

**Say:** "On 30 July 2024, debris flows hit Mundakkai and Chooralmala. The slope was the first failure. The
roads and the bridge were the next, and that decided who could be reached. GeoSentinel predicts that whole
chain, hour by hour."

### 0:30 · Live, right now, KR Puram

**Do:**

- Click **Bengaluru · KR Puram**, then **Live forecast**.
- Point at the **LIVE** badge and the clock.
- Point at the weather card: real conditions at KR Puram this hour.
- Turn on **Live radar**, and switch the basemap to **Satellite**.

**Say:** "This is the live forecast for the next 72 hours, refreshed every 10 minutes. It uses real roads,
real hospitals and real terrain."

### 1:15 · Explainable AI

**Do:** Click a low-lying blue patch near the lakes.

**Say:** "Every cell explains itself. Here the score is driven by the last 24 hours of rain, a low-lying hollow,
and paved surface."

### 1:45 · Bengaluru replay, 19 May 2025 (Sai Layout, Horamavu)

**Do:**

- Click **Replay · 19 May 2025**, then press **▶**.
- Stop at the yellow event marker: Sai Layout in Horamavu, a few kilometres from KR Puram.
- If asked, the **5 Sep 2022** button replays the Outer Ring Road / Mahadevapura floods.

**Say:**

- "Roads turn cyan as they become waterlogged."
- "On the right, places switch to **SLOWED** or **CUT OFF**, and the hospital trip grows from X to Y minutes."
- "On the left are the actions, ranked by when they are needed."

### 2:45 · Wayanad replay

**Do:**

- Click **Wayanad**, then **Replay · 30 Jul 2024**, then **▶**.
- Watch red roads block. Click the first action: the map jumps to that hour.
- Drag **Rain ×** to 2.0.

**Say:** "Reanalysis smooths cloudbursts. Push the rain to the levels the gauges recorded and the cascade arrives
hours earlier. That is the lead time we are selling."

### 3:15 · CanSat: our own eyes on the ground

**Do:**

1. Stay on the replay and click **Deploy CanSat**.
2. Click an orange or red slope near a village.
3. Let the descent play out: altitude, pressure and temperature change live.
4. After landing, point at the tilt reading. **SLOPE MOVEMENT** fires and the map tightens around the probe.

**Say:** "Where there is no rain gauge, a drone drops a CanSat. It reads the air on the way down, then the soil,
tilt and water on the ground. The model corrects itself around it within seconds."

**Optional, real hardware:** tilt the ESP32 probe in your hand. The same alert fires from live data.

### 3:45 · Evacuation and lead time

**Do:**

1. Point at the yellow **⏱ lead time** box.
2. Point at the green dashed **evacuation routes** to schools and community halls.

**Say:** "This isn't just a warning. It says how many hours we have, and where each village should go."

### 4:05 · Alert to a phone, in the local language

**Do:**

1. Click **Alert preview**.
2. Switch between English, Malayalam or Kannada, and Hindi.
3. Click **Send all languages to Telegram**.

**Do:** Click **Send alert to phone**. Hold up the phone.

**Say:** "The alert names the level, the roads, the places cut off and the actions. It goes to a Telegram group,
and SMS is the same call."

### 4:30 · Close

**Do:** Press `H` to hide the panels, leaving the clean map.

**Say:** "All of it is free, open data. It runs offline in a control room. It works at 100 m, 10× finer than
global models. And it doesn't stop at hazard: it shows consequences. That is GeoSentinel."

---

## If something fails mid-demo

- **The map goes grey:** click **Terrain (offline)**.
- **A region shows an error:** use the other region. Both are cached separately.
- **The whole app is down:** open `http://localhost:8000/sim`. It is the original simulator and fully offline.
- **Telegram fails:** say "the alert goes to Telegram; venue Wi-Fi is blocking it". The message text is in the
  actions panel.
