/*
  GeoSentinel CanSat probe – ESP32 firmware
  ------------------------------------------
  Sensors : BME280 (I2C 0x76), MPU6050 (I2C 0x68), capacitive soil sensor (GPIO 34),
            optional JSN-SR04T ultrasonic water depth (TRIG 25, ECHO 26), optional GPS (UART2 RX 16 / TX 17)
  Sends   : JSON over Wi-Fi to  http://<LAPTOP_IP>:8000/api/cansat/telemetry
  Arduino libraries (Library Manager): Adafruit BME280, Adafruit MPU6050, Adafruit Unified Sensor,
            ArduinoJson (v7), TinyGPSPlus (only if USE_GPS = 1)
  Board   : "ESP32 Dev Module" (Boards Manager: esp32 by Espressif)

  Wiring (3.3 V logic):
    BME280  VCC->3V3  GND->GND  SDA->21  SCL->22
    MPU6050 VCC->3V3  GND->GND  SDA->21  SCL->22
    Soil    VCC->3V3  GND->GND  AOUT->34
    JSN-SR04T VCC->5V GND->GND  TRIG->25  ECHO->26 (through a 1k/2k divider to 3.3 V)
    GPS     VCC->3V3  GND->GND  TX->16    RX->17
*/
#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_BME280.h>
#include <Adafruit_MPU6050.h>
#include <ArduinoJson.h>

// ---------- EDIT THESE ----------
const char* WIFI_SSID = "YOUR_WIFI";
const char* WIFI_PASS = "YOUR_PASSWORD";
const char* SERVER    = "http://192.168.1.10:8000/api/cansat/telemetry?region=krpuram";  // laptop IP
const char* PROBE_ID  = "CANSAT-HW1";
const float FIXED_LAT = 13.0255;   // used when GPS is off: where you "deployed" it on the map
const float FIXED_LON = 77.6610;
const int   SOIL_DRY  = 3200;      // raw ADC in dry air   (calibrate: hold in air)
const int   SOIL_WET  = 1300;      // raw ADC in water     (calibrate: dip in a glass of water)
const float SENSOR_HEIGHT_CM = 100; // ultrasonic mount height above dry ground
#define USE_GPS 0
#define USE_WATER 0
// --------------------------------

#if USE_GPS
#include <TinyGPSPlus.h>
TinyGPSPlus gps;
#endif

Adafruit_BME280 bme;
Adafruit_MPU6050 mpu;
float groundAlt = 0, lastAlt = 0, baseAx = 0, baseAy = 0, baseAz = 1;
bool onGround = false, baselineSet = false;
unsigned long stillSince = 0;

float tiltFromBaseline(float ax, float ay, float az) {
  float dot = ax * baseAx + ay * baseAy + az * baseAz;
  float n1 = sqrt(ax * ax + ay * ay + az * az), n2 = sqrt(baseAx * baseAx + baseAy * baseAy + baseAz * baseAz);
  float c = constrain(dot / (n1 * n2), -1.0, 1.0);
  return acos(c) * 180.0 / PI;
}

float waterDepthCm() {
#if USE_WATER
  digitalWrite(25, LOW); delayMicroseconds(2);
  digitalWrite(25, HIGH); delayMicroseconds(10); digitalWrite(25, LOW);
  long us = pulseIn(26, HIGH, 30000);
  if (us == 0) return 0;
  float dist = us * 0.0343 / 2.0;
  return max(0.0f, SENSOR_HEIGHT_CM - dist);
#else
  return 0;
#endif
}

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22);
  if (!bme.begin(0x76) && !bme.begin(0x77)) Serial.println("BME280 not found – check wiring");
  if (!mpu.begin()) Serial.println("MPU6050 not found – check wiring");
  mpu.setAccelerometerRange(MPU6050_RANGE_4_G);
#if USE_WATER
  pinMode(25, OUTPUT); pinMode(26, INPUT);
#endif
#if USE_GPS
  Serial2.begin(9600, SERIAL_8N1, 16, 17);
#endif
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { delay(400); Serial.print("."); }
  Serial.println(" connected: " + WiFi.localIP().toString());
  delay(500);
  groundAlt = bme.readAltitude(1013.25);   // altitude where it was switched on = "ground"
  lastAlt = groundAlt;
}

void loop() {
#if USE_GPS
  while (Serial2.available()) gps.encode(Serial2.read());
#endif
  sensors_event_t a, g, tmp;
  mpu.getEvent(&a, &g, &tmp);
  float alt = bme.readAltitude(1013.25);
  float agl = alt - groundAlt;
  float vz = (alt - lastAlt);          // m per loop (~1 s)
  lastAlt = alt;
  float accMag = sqrt(a.acceleration.x * a.acceleration.x + a.acceleration.y * a.acceleration.y + a.acceleration.z * a.acceleration.z) / 9.81;

  // phase: descent while clearly above ground; ground after 5 s of stillness near ground level
  if (agl > 2.0) { onGround = false; baselineSet = false; stillSince = 0; }
  else if (!onGround) {
    if (fabs(accMag - 1.0) < 0.08) { if (!stillSince) stillSince = millis(); }
    else stillSince = 0;
    if (stillSince && millis() - stillSince > 5000) onGround = true;
  }
  if (onGround && !baselineSet) { baseAx = a.acceleration.x; baseAy = a.acceleration.y; baseAz = a.acceleration.z; baselineSet = true; }

  JsonDocument doc;
  doc["id"] = PROBE_ID;
  doc["phase"] = onGround ? "ground" : "descent";
  doc["alt_m"] = max(0.0f, agl);
  doc["alt_msl"] = alt;
  doc["pressure_hpa"] = bme.readPressure() / 100.0;
  doc["temp_c"] = bme.readTemperature();
  doc["humidity"] = bme.readHumidity();
  doc["vz"] = vz;
#if USE_GPS
  doc["lat"] = gps.location.isValid() ? gps.location.lat() : FIXED_LAT;
  doc["lon"] = gps.location.isValid() ? gps.location.lng() : FIXED_LON;
#else
  doc["lat"] = FIXED_LAT;
  doc["lon"] = FIXED_LON;
#endif
  int raw = analogRead(34);
  doc["soil_pct"] = constrain(map(raw, SOIL_DRY, SOIL_WET, 0, 100), 0, 100);
  doc["tilt_deg"] = baselineSet ? tiltFromBaseline(a.acceleration.x, a.acceleration.y, a.acceleration.z) : 0;
  doc["vib_g"] = fabs(accMag - 1.0);
  doc["water_cm"] = waterDepthCm();
  doc["batt_v"] = 4.0;   // wire a divider to GPIO 35 to measure the real LiPo voltage

  String body;
  serializeJson(doc, body);
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(SERVER);
    http.addHeader("Content-Type", "application/json");
    int code = http.POST(body);
    Serial.printf("%d %s\n", code, body.c_str());
    http.end();
  }
  delay(onGround ? 2000 : 1000);
}
