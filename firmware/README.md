# GeoSentinel CanSat probe (ESP32)

## Parts

| Part | Job | Need |
|---|---|---|
| ESP32 dev board | Brain + Wi-Fi | Must |
| BME280 | Pressure → altitude, temperature, humidity | Must |
| MPU6050 | Tilt and vibration after landing (slope creep) | Must |
| Capacitive soil-moisture sensor v2.0 | Soil wetness | Must (landslide) |
| JSN-SR04T waterproof ultrasonic | Flood water depth | Must (flood) |
| GPS NEO-6M / NEO-M8N | Landing position | Good to have |
| LoRa SX1276 / RFM95, 865–867 MHz | Long range to control room (field version) | Later |
| 3.7 V LiPo + TP4056, microSD, parachute, buzzer | Power, logging, recovery | Field version |

## Flash it (Arduino IDE 2, or arduino-cli in the terminal)

1. Boards Manager: install **esp32 by Espressif**. Board: **ESP32 Dev Module**.
2. Library Manager: install **Adafruit BME280**, **Adafruit MPU6050**, **Adafruit Unified Sensor**, **ArduinoJson**.
3. Open `geosentinel_cansat/geosentinel_cansat.ino` and edit the block marked `EDIT THESE`:
   - `WIFI_SSID`, `WIFI_PASS`: the same Wi-Fi as your laptop (a phone hotspot works best at venues).
   - `SERVER`: your laptop's IP. Windows: run `ipconfig` and use the **IPv4 Address**.
   - `FIXED_LAT`, `FIXED_LON`: where the probe should appear on the map if you have no GPS.
4. Start GeoSentinel so other devices can reach it:
   `python -m geosentinel.server --host 0.0.0.0`
   If Windows Firewall asks, click **Allow**.
5. Upload, open Serial Monitor at 115200. You should see `200 {...}` lines.

## Demo

Lift the probe above your head (about 2 m) and lower it: the dashboard shows **DESCENT** with live
pressure-altitude. Put it on the table and wait 5 s: it switches to **ON GROUND**. Tilt it by more than 3°:
**SLOPE MOVEMENT** fires and the landslide risk around it rises. Hold the soil sensor in a wet tissue: soil
moisture climbs.

No hardware? `python tools/fake_cansat.py --region krpuram --lat 13.0255 --lon 77.6610 --alarm`
sends identical packets.

This firmware was written for the GeoSentinel API but has not been compiled on real hardware yet. Test it once
before the demo.
