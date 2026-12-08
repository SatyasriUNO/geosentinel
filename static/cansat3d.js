/* GeoSentinel Probe – CanSat CAD review viewer (three.js). Units: millimetres. */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const CSS = `
.cs3d{position:relative;width:100%;height:100%;min-height:520px;overflow:hidden;border-radius:16px;background:radial-gradient(ellipse at 50% 40%,#16302a,#08130f 75%);font:14px/1.4 Barlow,system-ui,sans-serif;color:#e7f2ea;user-select:none}
.cs3d canvas{display:block;width:100%;height:100%;outline:none}
.cs3d svg.lead{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.cs3d .lbl3{position:absolute;transform:translateY(-50%);white-space:nowrap;font:600 12.5px Barlow,sans-serif;padding:3px 8px;border-radius:6px;background:rgba(8,19,15,.82);border:1px solid rgba(127,209,155,.35);cursor:pointer;transition:opacity .25s}
.cs3d .lbl3.sel{border-color:#ff5a36;background:rgba(255,90,54,.25)}
.cs3d .tb{position:absolute;left:14px;top:14px;background:rgba(8,19,15,.78);border:1px solid rgba(127,209,155,.3);border-radius:10px;padding:10px 12px;font-size:12px;line-height:1.5;min-width:230px;backdrop-filter:blur(6px)}
.cs3d .tb b{display:block;font:700 18px "Barlow Condensed",Barlow,sans-serif;letter-spacing:.02em;color:#fff}
.cs3d .tb .row{display:flex;justify-content:space-between;gap:14px;color:#a9c4b5}.cs3d .tb .row span:last-child{color:#e7f2ea;font-variant-numeric:tabular-nums}
.cs3d .bar{position:absolute;left:50%;bottom:14px;transform:translateX(-50%);display:flex;gap:6px;align-items:center;flex-wrap:wrap;justify-content:center;background:rgba(8,19,15,.82);border:1px solid rgba(127,209,155,.3);border-radius:12px;padding:6px;backdrop-filter:blur(6px);max-width:calc(100% - 28px)}
.cs3d .bar button{border:0;background:transparent;color:#a9c4b5;font:600 13px Barlow,sans-serif;padding:8px 12px;border-radius:8px;cursor:pointer;min-height:36px}
.cs3d .bar button.on{background:#e7f2ea;color:#08130f}
.cs3d .bar input{width:110px;accent-color:#ff5a36}
.cs3d .bar .sep{width:1px;height:24px;background:rgba(127,209,155,.3);margin:0 4px}
.cs3d .bom{position:absolute;right:14px;top:14px;bottom:76px;width:250px;background:rgba(8,19,15,.78);border:1px solid rgba(127,209,155,.3);border-radius:10px;padding:10px;overflow-y:auto;backdrop-filter:blur(6px)}
.cs3d .bom h4{margin:0 0 6px;font:700 15px "Barlow Condensed",sans-serif;letter-spacing:.04em;color:#7fd19b}
.cs3d .bom li{list-style:none;display:grid;grid-template-columns:18px 1fr auto;gap:6px;padding:5px 6px;border-radius:6px;cursor:pointer;font-size:12.5px}
.cs3d .bom ul{margin:0;padding:0}.cs3d .bom li:hover{background:rgba(255,255,255,.06)}.cs3d .bom li.sel{background:rgba(255,90,54,.22)}
.cs3d .bom li i{font-style:normal;color:#7fd19b;font-variant-numeric:tabular-nums}.cs3d .bom li em{font-style:normal;color:#a9c4b5;font-variant-numeric:tabular-nums}
.cs3d .bom .tot{display:flex;justify-content:space-between;border-top:1px solid rgba(127,209,155,.3);margin-top:6px;padding:6px 6px 0;font-weight:600}
.cs3d .info{position:absolute;left:14px;bottom:76px;width:300px;background:rgba(8,19,15,.88);border:1px solid #ff5a36;border-radius:10px;padding:12px;backdrop-filter:blur(6px)}
.cs3d .info[hidden]{display:none}.cs3d .info b{font:700 18px "Barlow Condensed",sans-serif;display:block}
.cs3d .info p{margin:4px 0;color:#cfe3d7;font-size:13px}.cs3d .info .k{color:#7fd19b;font-weight:600}
.cs3d .tele{position:absolute;left:14px;bottom:76px;width:260px;background:rgba(8,19,15,.88);border:1px solid #3aa6ff;border-radius:10px;padding:12px;font-variant-numeric:tabular-nums}
.cs3d .tele[hidden]{display:none}.cs3d .tele b{font:700 34px/1 "Barlow Condensed",sans-serif;display:block}.cs3d .tele .ph{font:700 12px "Barlow Condensed";letter-spacing:.06em;color:#3aa6ff}
.cs3d .tele .g{display:grid;grid-template-columns:1fr 1fr;gap:4px 10px;margin-top:6px;font-size:12.5px;color:#a9c4b5}.cs3d .tele .g span:nth-child(even){color:#e7f2ea;text-align:right}
.cs3d .hint{position:absolute;right:14px;bottom:76px;font-size:11.5px;color:#7d968b}
.cs3d .load{position:absolute;inset:0;display:grid;place-items:center;color:#a9c4b5;font-size:14px}
@media (max-width:820px){.cs3d .bom{display:none}.cs3d .tb{min-width:0}.cs3d .hint{display:none}}
`;

const BOM = [
  {k: 'shell', n: 'Outer shell (2 halves)', f: 'Anodised aluminium tube with vent slots so the air sensor reads outside air.', s: 'Ø66 × 103 mm, 1.5 mm wall', m: 46},
  {k: 'caps', n: 'End caps + landing ring', f: 'Close the can; rubber ring absorbs the landing.', s: 'PETG, TPU bumper', m: 16},
  {k: 'chute', n: 'Parachute pack', f: 'Slows the fall to about 6.5 m/s so the probe lands intact.', s: 'Ø450 mm ripstop canopy, 8 lines', m: 18},
  {k: 'ant', n: 'LoRa antenna', f: 'Quarter-wave whip for 865–867 MHz, reaching the control room without cell towers.', s: '82 mm whip, SMA', m: 4},
  {k: 'gps', n: 'GPS NEO-M8N', f: 'Fixes where the probe lands so the reading goes on the right 100 m cell.', s: '25 × 25 mm ceramic patch, 10 Hz', m: 14},
  {k: 'lora', n: 'LoRa RFM95W', f: 'Long-range radio link, several km line-of-sight.', s: 'SX1276, +20 dBm', m: 3},
  {k: 'esp', n: 'ESP32 DevKit', f: 'Flight computer: reads every sensor, decides descent or ground, sends packets.', s: 'Dual-core 240 MHz, Wi-Fi/BLE', m: 9},
  {k: 'bme', n: 'BME280', f: 'Pressure (altitude), temperature, humidity on the way down.', s: '±1 hPa, ±1 °C, ±3 % RH', m: 1},
  {k: 'mpu', n: 'MPU6050 IMU', f: 'Tilt and vibration after landing: the first sign a slope is creeping.', s: '6-axis, ±4 g', m: 2},
  {k: 'sd', n: 'microSD logger', f: 'Keeps every packet even if the radio drops.', s: 'SPI, 8 GB', m: 4},
  {k: 'pwr', n: 'LiPo + TP4056', f: 'Power for about 30 h of ground reporting; USB-C charging.', s: '3.7 V 1000 mAh', m: 25},
  {k: 'us', n: 'JSN-SR04T ultrasonic', f: 'Measures water depth under the probe for floods.', s: 'Waterproof, 25–450 cm', m: 26},
  {k: 'soil', n: 'Soil-moisture spike', f: 'Capacitive probe that goes into the ground on landing.', s: 'v2.0 capacitive, 60 mm', m: 6},
  {k: 'frame', n: 'Deck stack + wiring', f: '4 PCB decks on M3 brass rods, colour-coded harness.', s: '4 × FR4 decks, 4 × M3', m: 37},
];

function tex(draw, w = 512, h = 128) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); draw(g, w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}

export function mountCanSat(root, opt = {}) {
  if (!document.getElementById('cs3d-css')) { const st = document.createElement('style'); st.id = 'cs3d-css'; st.textContent = CSS; document.head.appendChild(st); }
  root.classList.add('cs3d');
  root.innerHTML = `<div class="load">Loading CAD model…</div>`;
  const W = () => root.clientWidth, H = () => root.clientHeight;

  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true, logarithmicDepthBuffer: true, preserveDrawingBuffer: !!opt.preserve});
  renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
  renderer.setSize(W(), H());
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.localClippingEnabled = true;
  root.innerHTML = '';
  root.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  const camera = new THREE.PerspectiveCamera(32, W() / H(), 20, 6000);
  camera.position.set(330, 230, 380);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 45, 0); controls.enableDamping = true; controls.dampingFactor = 0.08;
  controls.minDistance = 120; controls.maxDistance = 1400; controls.autoRotateSpeed = 0.8;

  scene.add(new THREE.HemisphereLight(0xdfffee, 0x0b1a14, 0.55));
  const sun = new THREE.DirectionalLight(0xffffff, 2.2);
  sun.position.set(220, 420, 160); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, {left: -260, right: 260, top: 260, bottom: -260, near: 50, far: 1600}); sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.6;
  scene.add(sun);
  const rim = new THREE.DirectionalLight(0x7fd19b, 0.8); rim.position.set(-300, 120, -260); scene.add(rim);

  const floorY = -78;
  const grid = new THREE.GridHelper(700, 70, 0x2b5446, 0x16302a); grid.position.y = floorY; scene.add(grid);
  const shadowCatcher = new THREE.Mesh(new THREE.PlaneGeometry(1400, 1400), new THREE.ShadowMaterial({opacity: 0.35}));
  shadowCatcher.rotation.x = -Math.PI / 2; shadowCatcher.position.y = floorY + 0.1; shadowCatcher.receiveShadow = true; scene.add(shadowCatcher);

  // ---------------------------------------------------------------- materials
  const M = {
    shell: new THREE.MeshPhysicalMaterial({color: 0x2b5446, metalness: 0.85, roughness: 0.38, clearcoat: 0.4, clearcoatRoughness: 0.3, side: THREE.DoubleSide}),
    cap: new THREE.MeshPhysicalMaterial({color: 0x1b2a25, metalness: 0.1, roughness: 0.55, clearcoat: 0.2}),
    rubber: new THREE.MeshStandardMaterial({color: 0x0d0f0e, roughness: 0.9}),
    alu: new THREE.MeshPhysicalMaterial({color: 0xd0d4d9, metalness: 1, roughness: 0.28}),
    brass: new THREE.MeshPhysicalMaterial({color: 0xc59a5a, metalness: 1, roughness: 0.3}),
    gold: new THREE.MeshPhysicalMaterial({color: 0xe0b25a, metalness: 1, roughness: 0.22}),
    pcbG: new THREE.MeshPhysicalMaterial({color: 0x1d6b40, roughness: 0.45, clearcoat: 0.6, clearcoatRoughness: 0.25}),
    pcbK: new THREE.MeshPhysicalMaterial({color: 0x17191b, roughness: 0.45, clearcoat: 0.6}),
    pcbB: new THREE.MeshPhysicalMaterial({color: 0x1c4ea6, roughness: 0.45, clearcoat: 0.6}),
    pcbP: new THREE.MeshPhysicalMaterial({color: 0x5a2a88, roughness: 0.45, clearcoat: 0.6}),
    pcbDeck: new THREE.MeshPhysicalMaterial({color: 0x0f3a2a, roughness: 0.5, clearcoat: 0.5}),
    chip: new THREE.MeshStandardMaterial({color: 0x101112, roughness: 0.35}),
    ceramic: new THREE.MeshStandardMaterial({color: 0xc9a46a, roughness: 0.6}),
    white: new THREE.MeshStandardMaterial({color: 0xe8e8e2, roughness: 0.6}),
    fabric: new THREE.MeshStandardMaterial({color: 0xff5a36, roughness: 0.95, side: THREE.DoubleSide}),
    strap: new THREE.MeshStandardMaterial({color: 0x1a1a1a, roughness: 0.8}),
    lipo: new THREE.MeshPhysicalMaterial({color: 0x9aa3ad, metalness: 0.7, roughness: 0.35}),
    mesh: new THREE.MeshStandardMaterial({color: 0x9aa0a6, metalness: 0.8, roughness: 0.5}),
    wireR: new THREE.MeshStandardMaterial({color: 0xd02a1e, roughness: 0.5}), wireK: new THREE.MeshStandardMaterial({color: 0x161616, roughness: 0.5}),
    wireY: new THREE.MeshStandardMaterial({color: 0xe3b81e, roughness: 0.5}), wireB: new THREE.MeshStandardMaterial({color: 0x2a6fe0, roughness: 0.5}),
  };
  const shellClip = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);

  const parts = {};     // k -> {group, base:Vector3, off:Vector3, center}
  const model = new THREE.Group(); scene.add(model);
  function part(k, off) { const g = new THREE.Group(); g.userData.k = k; model.add(g); parts[k] = {group: g, off: new THREE.Vector3(...off), base: new THREE.Vector3()}; return g; }
  function mesh(geo, mat, g, pos = [0, 0, 0], rot = [0, 0, 0]) {
    const m = new THREE.Mesh(geo, mat.clone()); m.position.set(...pos); m.rotation.set(...rot);
    m.castShadow = true; m.receiveShadow = true; g.add(m); return m;
  }
  const box = (w, h, d) => new THREE.BoxGeometry(w, h, d);
  function pins(g, list, mat = M.gold) {        // list of [x,y,z]
    const im = new THREE.InstancedMesh(new THREE.BoxGeometry(0.64, 6, 0.64), mat.clone(), list.length);
    const o = new THREE.Object3D();
    list.forEach((p, i) => { o.position.set(...p); o.updateMatrix(); im.setMatrixAt(i, o.matrix); });
    im.castShadow = true; g.add(im); return im;
  }
  function silk(g, text, w, d, pos, color = '#e8e8e2', bg = null) {
    const t = tex((c, W_, H_) => { if (bg) { c.fillStyle = bg; c.fillRect(0, 0, W_, H_); } c.fillStyle = color; c.font = `600 ${H_ * 0.42}px Barlow, Arial, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(text, W_ / 2, H_ / 2); }, 512, Math.round(512 * d / w));
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({map: t, transparent: !bg, depthWrite: false}));
    m.material.polygonOffset = true; m.material.polygonOffsetFactor = -4; m.material.polygonOffsetUnits = -4;
    m.rotation.x = -Math.PI / 2; m.position.set(...pos); m.renderOrder = 2; g.add(m); return m;
  }

  // ---------------------------------------------------------------- deck geometry (round PCB with rod holes and a cable notch)
  const R_IN = 31, ROD = 22.5;
  const rodXY = [[ROD * 0.7071, ROD * 0.7071], [-ROD * 0.7071, ROD * 0.7071], [-ROD * 0.7071, -ROD * 0.7071], [ROD * 0.7071, -ROD * 0.7071]];
  function deckGeo() {
    const s = new THREE.Shape(); s.absarc(0, 0, R_IN - 0.6, 0.12, Math.PI * 2 - 0.12, false); s.lineTo((R_IN - 6) * Math.cos(-0.12), (R_IN - 6) * Math.sin(-0.12)); s.absarc(0, 0, R_IN - 6, -0.12, 0.12, false); s.closePath();
    rodXY.forEach(([x, y]) => { const h = new THREE.Path(); h.absarc(x, y, 1.7, 0, Math.PI * 2, true); s.holes.push(h); });
    const g = new THREE.ExtrudeGeometry(s, {depth: 1.6, bevelEnabled: false, curveSegments: 48}); g.rotateX(-Math.PI / 2); return g;
  }
  const DECK = deckGeo();
  function deck(g, y) {
    mesh(DECK, M.pcbDeck, g, [0, y, 0]);
    rodXY.forEach(([x, z]) => { mesh(new THREE.CylinderGeometry(3, 3, 3, 6), M.brass, g, [x, y + 3.1, -z]); mesh(new THREE.CylinderGeometry(3, 3, 3, 6), M.brass, g, [x, y - 1.5, -z]); });
  }

  // ---------------------------------------------------------------- SHELL (two halves so the exploded view can open it)
  const shellG = part('shell', [0, 0, 0]);
  const sh1 = new THREE.Group(), sh2 = new THREE.Group(); shellG.add(sh1, sh2); shellG.userData.halves = [sh1, sh2];
  const SH = 103, SY = 4 + SH / 2;
  const logo = tex((c, w, h) => { c.clearRect(0, 0, w, h); c.fillStyle = 'rgba(231,242,234,.92)'; c.font = '700 64px "Barlow Condensed", Arial Narrow, sans-serif'; c.textAlign = 'center'; c.fillText('GEOSENTINEL PROBE', w / 2, 92); c.font = '500 34px Barlow, Arial, sans-serif'; c.fillStyle = 'rgba(127,209,155,.9)'; c.fillText('REV A · CANSAT · LORA 866 MHz', w / 2, 140); c.fillStyle = '#ff5a36'; c.fillRect(w / 2 - 120, 160, 240, 6); }, 1024, 200);
  [[sh1, 0], [sh2, Math.PI]].forEach(([g, a0]) => {
    const outer = new THREE.CylinderGeometry(33, 33, SH, 96, 1, true, a0, Math.PI);
    const inner = new THREE.CylinderGeometry(31.5, 31.5, SH, 96, 1, true, a0, Math.PI);
    const mo = mesh(outer, M.shell, g, [0, SY, 0]); const mi = mesh(inner, M.shell, g, [0, SY, 0]);
    mo.userData.shell = mi.userData.shell = true;
    // seam flanges
    for (const a of [a0, a0 + Math.PI]) mesh(box(1.5, SH, 1.4), M.shell, g, [32.2 * Math.sin(a), SY, 32.2 * Math.cos(a)], [0, a, 0]).userData.shell = true;
    // vent slots
    for (let row = 0; row < 3; row++) for (let i = 0; i < 7; i++) {
      const a = a0 + 0.22 + i * (Math.PI - 0.44) / 6;
      const sl = mesh(box(2.2, 11, 1.2), M.rubber, g, [33.05 * Math.sin(a), 58 + row * 14, 33.05 * Math.cos(a)], [0, a, 0]); sl.userData.shell = true;
    }
  });
  const label = new THREE.Mesh(new THREE.CylinderGeometry(33.08, 33.08, 22, 96, 1, true, -0.55, 1.1), new THREE.MeshBasicMaterial({map: logo, transparent: true, depthWrite: false}));
  label.material.polygonOffset = true; label.material.polygonOffsetFactor = -4; label.material.polygonOffsetUnits = -4; label.renderOrder = 2;
  label.position.set(0, 28, 0); label.userData.shell = true; sh1.add(label);
  // ---------------------------------------------------------------- CAPS
  const capsG = part('caps', [0, 0, 0]);
  const topCap = new THREE.Group(), botCap = new THREE.Group(); capsG.add(topCap, botCap); capsG.userData.split = [topCap, botCap];
  mesh(new THREE.CylinderGeometry(33.4, 33.4, 4, 96), M.cap, botCap, [0, 2, 0]);
  mesh(new THREE.TorusGeometry(31.5, 2.4, 16, 96), M.rubber, botCap, [0, -0.6, 0], [Math.PI / 2, 0, 0]);
  mesh(new THREE.CylinderGeometry(33.4, 33.4, 4, 96), M.cap, topCap, [0, 109, 0]);
  mesh(new THREE.CylinderGeometry(34, 34, 1.2, 96), M.alu, topCap, [0, 111.6, 0]);
  mesh(new THREE.TorusGeometry(5, 1.4, 12, 32), M.alu, topCap, [-14, 117, 0], [0, Math.PI / 2, 0]);
  mesh(new THREE.CylinderGeometry(3, 3, 4, 16), M.alu, topCap, [-14, 113.5, 0]);
  // ---------------------------------------------------------------- RODS + DECKS (frame)
  const frameG = part('frame', [0, 0, 0]);
  rodXY.forEach(([x, z]) => mesh(new THREE.CylinderGeometry(1.5, 1.5, 104, 16), M.brass, frameG, [x, 56, -z]));
  const wire = (pts, mat, r = 0.7) => { const c = new THREE.CatmullRomCurve3(pts.map(p => new THREE.Vector3(...p))); mesh(new THREE.TubeGeometry(c, 64, r, 8), mat, frameG); };
  const wx = R_IN - 3;
  wire([[wx, 16, 0.5], [wx + 0.6, 40, 0.8], [wx, 64, 0.5], [wx + 0.6, 88, 1]], M.wireR);
  wire([[wx, 16, -1.2], [wx + 0.6, 40, -1.4], [wx, 64, -1.2], [wx + 0.6, 88, -1.5]], M.wireK);
  wire([[wx - 0.5, 40, 2.4], [wx, 52, 2.8], [wx - 0.5, 64, 2.4]], M.wireY);
  wire([[wx - 0.5, 64, -3], [wx, 76, -3.4], [wx - 0.5, 88, -3]], M.wireB);
  // ---------------------------------------------------------------- POWER deck (y 14)
  const pwr = part('pwr', [0, -46, 0]);
  deck(pwr, 12);
  const lp = mesh(box(52, 7, 32), M.lipo, pwr, [-1, 17.4, -4]);
  mesh(new THREE.PlaneGeometry(40, 22), new THREE.MeshBasicMaterial({map: tex((c, w, h) => { c.fillStyle = '#1f4fa0'; c.fillRect(0, 0, w, h); c.fillStyle = '#fff'; c.font = '700 54px Barlow, Arial'; c.fillText('LiPo 3.7V', 30, 80); c.font = '500 40px Barlow, Arial'; c.fillText('1000 mAh · 1S · 3.7 Wh', 30, 140); c.fillStyle = '#ff5a36'; c.fillRect(30, 170, 200, 10); }, 512, 280)}), pwr, [-1, 21, -4], [-Math.PI / 2, 0, 0]);
  mesh(box(26, 1.2, 17), M.pcbB, pwr, [8, 14.2, 19]);
  mesh(box(9, 3.2, 7.5), M.alu, pwr, [-4, 16.4, 19]);       // USB-C
  mesh(box(4, 1.2, 4), M.chip, pwr, [10, 15.4, 19]);
  mesh(box(8, 4, 4), M.white, pwr, [18, 16, 6]);             // slide switch
  mesh(box(3, 2.6, 1.2), M.chip, pwr, [18, 19, 6]);
  mesh(new THREE.CylinderGeometry(1.6, 1.6, 1, 12), new THREE.MeshStandardMaterial({color: 0xff3b1f, emissive: 0xff3b1f, emissiveIntensity: 1.5}), pwr, [14, 15.3, 22]);
  // ---------------------------------------------------------------- SENSOR deck (y 38)
  const bme = part('bme', [-30, -18, 22]); const mpu = part('mpu', [30, -18, 22]); const sd = part('sd', [0, -18, -34]);
  deck(frameG, 38);
  mesh(box(13, 1.2, 10.5), M.pcbP, bme, [-12, 39.8, 9]); mesh(box(2.5, 1, 2.5), M.alu, bme, [-12, 40.9, 9]);
  pins(bme, [0, 1, 2, 3, 4, 5].map(i => [-17.5 + i * 2.54 * 0.85, 37.5, 4.4]));
  silk(bme, 'BME280', 10, 3, [-12, 40.45, 12.5]);
  mesh(box(21, 1.2, 15.6), M.pcbB, mpu, [11, 39.8, 8]); mesh(box(4, 0.9, 4), M.chip, mpu, [11, 40.8, 8]);
  pins(mpu, [0, 1, 2, 3, 4, 5, 6, 7].map(i => [2 + i * 2.54, 37.5, 1]));
  silk(mpu, 'GY-521 MPU6050', 18, 3, [11, 40.45, 13.5]);
  mesh(box(18, 1.2, 20), M.pcbB, sd, [-2, 39.8, -14]); mesh(box(12, 1.6, 12), M.alu, sd, [-2, 41, -16]);
  mesh(box(11, 0.8, 9), new THREE.MeshStandardMaterial({color: 0x222831, roughness: .4}), sd, [-2, 42, -19]);
  silk(sd, 'microSD', 12, 3, [-2, 40.45, -5.5]);
  // ---------------------------------------------------------------- ESP32 deck (y 62)
  const esp = part('esp', [0, 14, -40]);
  deck(frameG, 62);
  mesh(box(51, 1.6, 28), M.pcbK, esp, [0, 64.2, 0]);
  mesh(box(18, 0.8, 25.5), M.pcbB, esp, [-14, 65.4, 0]);
  mesh(box(16, 2.4, 17.6), M.alu, esp, [-12, 66.8, 0]);
  silk(esp, 'ESP32-WROOM-32', 15, 3, [-12, 68.05, -3], '#2a2d31');
  for (let i = 0; i < 6; i++) mesh(box(0.6, 0.3, 6 - (i % 2) * 2), M.gold, esp, [-23 + i * 1.2, 65.9, 0]);
  mesh(box(7.5, 3, 6), M.alu, esp, [24, 66.4, 0]);           // micro-USB
  mesh(box(6, 1.4, 4), M.chip, esp, [10, 65.7, 0]);          // USB-UART
  [[18, 9], [18, -9]].forEach(([x, z]) => { mesh(box(5, 1.6, 5), M.alu, esp, [x, 65.6, z]); mesh(new THREE.CylinderGeometry(1.2, 1.2, 0.8, 12), M.chip, esp, [x, 66.7, z]); });
  pins(esp, Array.from({length: 30}, (_, i) => [-21.6 + (i % 15) * 2.54 * 1.2, 61.5, i < 15 ? 12.7 : -12.7]));
  silk(esp, 'ESP32 DEVKIT V1', 20, 3.4, [6, 65.05, 9], '#e8e8e2');
  // ---------------------------------------------------------------- COMMS deck (y 86): GPS + LoRa
  const gps = part('gps', [-26, 40, 0]); const lora = part('lora', [26, 40, 0]);
  deck(frameG, 86);
  mesh(box(25, 1.2, 35), M.pcbB, gps, [-10, 88.4, 0]); mesh(box(25, 4, 25), M.ceramic, gps, [-10, 91, 3]);
  mesh(box(7, 0.6, 7), M.alu, gps, [-10, 93.3, 3]); mesh(new THREE.CylinderGeometry(0.9, 0.9, 0.8, 12), M.gold, gps, [-10, 93.8, 3]);
  mesh(box(10, 2, 10), M.alu, gps, [-10, 89.4, -13]); silk(gps, 'NEO-M8N', 9, 2.6, [-10, 90.45, -13], '#2a2d31');
  mesh(box(16, 1.2, 16), M.pcbG, lora, [13, 88.4, -2]); mesh(box(14, 1.6, 14), M.alu, lora, [13, 89.8, -2]);
  silk(lora, 'RFM95W 868', 12, 3, [13, 90.65, -2], '#2a2d31');
  mesh(new THREE.CylinderGeometry(3, 3, 8, 6), M.gold, lora, [13, 93, 9]);  // SMA
  const coax = new THREE.CatmullRomCurve3([[13, 96, 9], [10, 102, 6], [4, 106, 2], [2, 110, 0]].map(p => new THREE.Vector3(...p)));
  mesh(new THREE.TubeGeometry(coax, 32, 0.9, 8), M.wireK, lora);
  // ---------------------------------------------------------------- ANTENNA + PARACHUTE (on top)
  const ant = part('ant', [0, 90, 0]);
  mesh(new THREE.CylinderGeometry(3.2, 3.2, 6, 16), M.chip, ant, [2, 115, 0]);
  mesh(new THREE.CylinderGeometry(1.1, 0.8, 82, 12), M.chip, ant, [2, 159, 0]);
  mesh(new THREE.SphereGeometry(1.4, 12, 12), M.chip, ant, [2, 200, 0]);
  const chute = part('chute', [-30, 130, 0]);
  const pack = new THREE.Group(); chute.add(pack);
  mesh(new THREE.CylinderGeometry(13, 14, 20, 32), M.fabric, pack, [-14, 124, 10]);
  mesh(new THREE.SphereGeometry(13, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2), M.fabric, pack, [-14, 134, 10]);
  [-5, 5].forEach(o => mesh(new THREE.TorusGeometry(14.2, 0.8, 8, 40), M.strap, pack, [-14, 124 + o, 10], [Math.PI / 2, 0, 0]));
  // deployed canopy (mission mode)
  const canopy = new THREE.Group(); chute.add(canopy); canopy.visible = false;
  const capG = new THREE.SphereGeometry(110, 48, 16, 0, Math.PI * 2, 0, Math.PI * 0.42);
  const capM = mesh(capG, M.fabric, canopy, [0, 330, 0]);
  const gores = new THREE.Mesh(new THREE.SphereGeometry(110.4, 16, 16, 0, Math.PI * 2, 0, Math.PI * 0.42), new THREE.MeshBasicMaterial({color: 0xffffff, wireframe: true, transparent: true, opacity: .25}));
  gores.position.y = 330; canopy.add(gores);
  const lineGeo = new THREE.BufferGeometry(); const lp_ = [];
  const rimY = 330 + 110 * Math.cos(Math.PI * 0.42), rimR = 110 * Math.sin(Math.PI * 0.42);
  for (let i = 0; i < 8; i++) { const a = i / 8 * Math.PI * 2; lp_.push(-14, 117, 0, rimR * Math.cos(a), rimY, rimR * Math.sin(a)); }
  lineGeo.setAttribute('position', new THREE.Float32BufferAttribute(lp_, 3));
  canopy.add(new THREE.LineSegments(lineGeo, new THREE.LineBasicMaterial({color: 0xe7f2ea, transparent: true, opacity: .7})));
  // ---------------------------------------------------------------- BOTTOM sensors: ultrasonic + soil spike
  const us = part('us', [-28, -40, 0]); const soil = part('soil', [30, -40, 0]);
  mesh(new THREE.CylinderGeometry(9.5, 9.5, 14, 40), M.chip, us, [-12, -3, 0]);
  mesh(new THREE.CylinderGeometry(8.2, 8.2, 0.6, 40), M.mesh, us, [-12, -10.2, 0]);
  mesh(box(20, 1.2, 14), M.pcbG, us, [-12, 7, -14]);
  const soilBlade = new THREE.Group(); soil.add(soilBlade);
  mesh(box(20, 62, 1.6), M.pcbK, soilBlade, [14, -27, 0]);
  const tip = new THREE.Shape(); tip.moveTo(-10, 0); tip.lineTo(10, 0); tip.lineTo(0, -10); tip.closePath();
  const tg = new THREE.ExtrudeGeometry(tip, {depth: 1.6, bevelEnabled: false}); tg.translate(0, 0, -0.8);
  mesh(tg, M.pcbK, soilBlade, [14, -58, 0]);
  for (let i = 0; i < 4; i++) mesh(box(i % 2 ? 2 : 13, 0.4, 0.2), M.gold, soilBlade, [14, -46 + i * 8, 0.9]);
  const soilTex = tex((c, w, h) => { c.fillStyle = 'rgba(0,0,0,0)'; c.fillRect(0, 0, w, h); c.fillStyle = '#e8e8e2'; c.font = '600 46px Barlow, Arial'; c.save(); c.translate(w / 2, h / 2); c.rotate(-Math.PI / 2); c.textAlign = 'center'; c.fillText('Capacitive Soil Moisture v2.0', 0, 16); c.restore(); }, 128, 1024);
  const st_ = new THREE.Mesh(new THREE.PlaneGeometry(10, 46), new THREE.MeshBasicMaterial({map: soilTex, transparent: true, depthWrite: false})); st_.position.set(14, -22, 0.85); soilBlade.add(st_);

  // part centres and base positions
  for (const k in parts) {
    const b = new THREE.Box3().setFromObject(parts[k].group); parts[k].center = b.getCenter(new THREE.Vector3());
    parts[k].group.traverse(o => { if (o.isMesh || o.isInstancedMesh) o.userData.k = k; });
  }

  // ---------------------------------------------------------------- UI
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.classList.add('lead'); root.appendChild(svg);
  const labels = {};
  BOM.forEach(b => { const d = document.createElement('div'); d.className = 'lbl3'; d.textContent = b.n; d.onclick = () => select(b.k); root.appendChild(d); labels[b.k] = d; });
  const total = BOM.reduce((a, b) => a + b.m, 0);
  root.insertAdjacentHTML('beforeend', `
   <div class="tb"><b>GeoSentinel Probe · Rev A</b>
    <div class="row"><span>Drawing</span><span>CanSat assembly · CAD review</span></div>
    <div class="row"><span>Envelope</span><span>Ø66 × 115 mm (soda can)</span></div>
    <div class="row"><span>Mass (est.)</span><span>${total} g</span></div>
    <div class="row"><span>Descent</span><span>≈6.5 m/s under canopy</span></div>
    <div class="row"><span>Link</span><span>LoRa 865–867 MHz + Wi-Fi</span></div></div>
   <div class="bom"><h4>BILL OF MATERIALS</h4><ul>${BOM.map((b, i) => `<li data-k="${b.k}"><i>${i + 1}</i><span>${b.n}</span><em>${b.m} g</em></li>`).join('')}</ul><div class="tot"><span>Total (estimated)</span><span>${total} g</span></div></div>
   <div class="info" hidden></div>
   <div class="tele" hidden><div class="ph">DESCENT</div><b>0 m</b><div class="g"></div></div>
   <div class="hint">Drag to orbit · scroll to zoom · click a part</div>
   <div class="bar">
    <button data-m="assembled">Assembled</button><button data-m="exploded" class="on">Exploded</button><button data-m="section">Section</button><button data-m="xray">X-ray</button><button data-m="mission">Mission</button>
    <span class="sep"></span><input type="range" min="0" max="100" value="100" aria-label="Explode amount">
    <span class="sep"></span><button data-v="iso">ISO</button><button data-v="front">Front</button><button data-v="top">Top</button><button data-r="1" class="on">Spin</button>
   </div>`);
  const $ = s => root.querySelector(s);
  $('.bom ul').onclick = e => { const li = e.target.closest('li'); if (li) select(li.dataset.k); };
  let mode = 'exploded', explodeT = 1, explode = 2.2, sel = null, spin = true, missionT0 = 0;
  const slider = $('.bar input');
  slider.oninput = () => { explodeT = slider.value / 100; if (mode === 'assembled' && explodeT > 0) setMode('exploded', true); };
  $('.bar').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.m) setMode(b.dataset.m);
    if (b.dataset.v) view(b.dataset.v);
    if (b.dataset.r) { spin = !spin; b.classList.toggle('on', spin); }
  };
  function setMode(m, keep) {
    mode = m; root.querySelectorAll('.bar [data-m]').forEach(b => b.classList.toggle('on', b.dataset.m === m));
    if (!keep) explodeT = m === 'exploded' ? 1 : m === 'section' ? 0.25 : 0;
    slider.value = explodeT * 100;
    const x = m === 'xray', sec = m === 'section';
    parts.shell.group.traverse(o => { if (o.isMesh && o.userData.shell) { o.material.transparent = x; o.material.opacity = x ? 0.13 : 1; o.material.depthWrite = !x; o.material.clippingPlanes = sec ? [shellClip] : []; o.material.needsUpdate = true; } });
    parts.caps.group.traverse(o => { if (o.isMesh) { o.material.clippingPlanes = sec ? [shellClip] : []; o.material.needsUpdate = true; } });
    const mis = m === 'mission';
    canopy.visible = false; pack.visible = true; grid.visible = !mis; ground.visible = mis;
    $('.tele').hidden = !mis; $('.info').hidden = mis || !sel;
    if (mis) { missionT0 = performance.now(); select(null); controls.autoRotate = false; }
    else { model.position.set(0, 0, 0); model.rotation.set(0, 0, 0); controls.target.set(0, 45, 0); }
  }
  function view(v) {
    const d = camera.position.distanceTo(controls.target);
    const to = v === 'top' ? [0.01, d, 0.01] : v === 'front' ? [0, 30, d] : [d * 0.6, d * 0.42, d * 0.68];
    tween(camera.position, new THREE.Vector3(...to).add(new THREE.Vector3(controls.target.x, v === 'top' ? 0 : controls.target.y * 0.5, controls.target.z)), 700);
  }
  const tweens = [];
  function tween(vec, to, ms) { tweens.push({vec, from: vec.clone(), to, t0: performance.now(), ms}); }
  function select(k) {
    sel = k;
    root.querySelectorAll('.bom li').forEach(li => li.classList.toggle('sel', li.dataset.k === k));
    for (const kk in labels) labels[kk].classList.toggle('sel', kk === k);
    model.traverse(o => { if ((o.isMesh || o.isInstancedMesh) && o.material.emissive) { const on = k && o.userData.k === k; o.material.emissive.setHex(on ? 0xff5a36 : 0x000000); o.material.emissiveIntensity = on ? 0.45 : 0; } });
    const info = $('.info');
    if (!k) { info.hidden = true; return; }
    const b = BOM.find(x => x.k === k);
    info.innerHTML = `<b>${b.n}</b><p>${b.f}</p><p><span class="k">Spec</span> ${b.s}</p><p><span class="k">Mass</span> ${b.m} g (estimated)</p>`;
    info.hidden = mode === 'mission';
    const c = parts[k].group.localToWorld(parts[k].center.clone());
    tween(controls.target, c, 600);
  }
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
  let downAt = null;
  renderer.domElement.addEventListener('pointerdown', e => { downAt = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5 || mode === 'mission') return;
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
    ray.setFromCamera(mouse, camera);
    const hit = ray.intersectObjects(model.children, true).find(h => h.object.visible && h.object.userData.k && !(mode === 'xray' && h.object.userData.shell));
    select(hit ? hit.object.userData.k : null);
  });

  // ---------------------------------------------------------------- mission ground
  const groundTex = tex((c, w, h) => {
    c.fillStyle = '#28462f'; c.fillRect(0, 0, w, h);
    for (let i = 0; i < 9000; i++) { c.fillStyle = `hsla(${90 + Math.random() * 40},${30 + Math.random() * 30}%,${15 + Math.random() * 18}%,.6)`; c.fillRect(Math.random() * w, Math.random() * h, 3, 3); }
  }, 1024, 1024);
  groundTex.wrapS = groundTex.wrapT = THREE.RepeatWrapping; groundTex.repeat.set(6, 6);
  const ground = new THREE.Mesh(new THREE.CircleGeometry(1400, 64), new THREE.MeshStandardMaterial({map: groundTex, roughness: 1}));
  ground.rotation.x = -Math.PI / 2; ground.position.y = -12; ground.receiveShadow = true; ground.visible = false; scene.add(ground);
  const rings = []; for (let i = 0; i < 3; i++) { const r = new THREE.Mesh(new THREE.TorusGeometry(10, 0.8, 8, 48), new THREE.MeshBasicMaterial({color: 0x3aa6ff, transparent: true, opacity: 0})); r.rotation.x = Math.PI / 2; scene.add(r); rings.push(r); }

  // ---------------------------------------------------------------- loop
  const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  const v3 = new THREE.Vector3(), p2 = new THREE.Vector3();
  let t0 = performance.now(), introDone = false;
  function frame(now) {
    const dt = Math.min(0.05, (now - (frame.last || now)) / 1000); frame.last = now;
    // intro: parts fly in from far, then settle into the exploded view
    const it = Math.min(1, (now - t0) / 2600);
    if (!introDone) { explode = 2.2 - 1.2 * ease(it); if (it >= 1) introDone = true; }
    else explode += (explodeT - explode) * Math.min(1, dt * 6);
    for (const k in parts) {
      const P = parts[k];
      if (k === 'shell') { const [a, b] = P.group.userData.halves; a.position.set(-0 - 70 * explode, 0, 0); b.position.set(70 * explode, 0, 0); continue; }
      if (k === 'caps') { const [tc, bc] = P.group.userData.split; tc.position.set(0, 110 * explode, 0); bc.position.set(0, -55 * explode, 0); continue; }
      P.group.position.copy(P.off).multiplyScalar(explode);
    }
    // tweens
    for (let i = tweens.length - 1; i >= 0; i--) { const tw = tweens[i], k = Math.min(1, (now - tw.t0) / tw.ms); tw.vec.lerpVectors(tw.from, tw.to, ease(k)); if (k >= 1) tweens.splice(i, 1); }
    controls.autoRotate = spin && mode !== 'mission';
    if (mode === 'mission') mission(now);
    controls.update(); renderer.render(scene, camera);
    leaders();
    requestAnimationFrame(frame);
  }
  function mission(now) {
    const T = 16, t = ((now - missionT0) / 1000) % T;
    const startY = 900, landT = 9.5;
    let y, phase;
    if (t < 1) { y = startY - 80 * t * t; phase = 'RELEASED'; }
    else if (t < landT) { const k = (t - 1) / (landT - 1); y = (startY - 80) * (1 - k); phase = 'DESCENT'; }
    else { y = 0; phase = t < landT + 0.6 ? 'TOUCHDOWN' : 'ON GROUND · STREAMING'; }
    const sway = t > 1.4 && t < landT ? Math.sin(t * 1.7) * 0.07 : 0;
    model.position.set(Math.sin(t * 0.6) * 12 * (t < landT ? 1 : 0), y + 12, 0); model.rotation.z = sway;
    const open = t < 1.2 ? 0 : Math.min(1, (t - 1.2) / 0.9);
    canopy.visible = open > 0 && t < landT + 1.6; pack.visible = open === 0;
    canopy.scale.setScalar(0.25 + 0.75 * open);
    if (t > landT) { canopy.position.set(60 * (t - landT), -40 * (t - landT), 0); canopy.rotation.z = -0.8 * Math.min(1, t - landT); }
    else { canopy.position.set(0, 0, 0); canopy.rotation.z = 0; }
    // soil spike goes into the ground at touchdown: model sits lower once landed
    if (t > landT) model.position.y = Math.max(-44, 12 - 140 * (t - landT));
    // LoRa rings from the antenna once on the ground
    rings.forEach((r, i) => { const k = ((t - landT - 0.8 - i * 0.6) % 1.8) / 1.8; const on = t > landT + 0.8 && k >= 0; r.visible = on; if (on) { r.scale.setScalar(1 + k * 14); r.material.opacity = (1 - k) * 0.8; r.position.set(model.position.x + 2, model.position.y + 200, 0); } });
    // camera follows
    const target = new THREE.Vector3(model.position.x, model.position.y + 90, 0);
    controls.target.lerp(target, 0.08);
    camera.position.lerp(p2.set(target.x + 380, target.y + 80, target.z + 420), 0.04);
    const altM = Math.max(0, y / (startY - 80) * 120);
    const msl = 905 + altM, pres = 1013.25 * Math.pow(1 - 2.25577e-5 * msl, 5.25588);
    const tele = $('.tele'); tele.querySelector('.ph').textContent = phase;
    tele.querySelector('b').textContent = t >= landT ? 'Ground' : `${altM.toFixed(0)} m`;
    tele.querySelector('.g').innerHTML = (t < landT
      ? [['Pressure', pres.toFixed(1) + ' hPa'], ['Temp', (24 - 0.0065 * altM).toFixed(1) + ' °C'], ['Humidity', (78 + altM * 0.02).toFixed(0) + ' %'], ['Descent', t < 1.4 ? '9.8 m/s²' : '6.5 m/s']]
      : [['Soil', '41 %'], ['Tilt', (t > 13 ? 4.2 : 0.3).toFixed(1) + '°'], ['Water', '0 cm'], ['Link', 'LoRa TX ✓']]).map(([a, b]) => `<span>${a}</span><span>${b}</span>`).join('');
  }
  const LEFT = new Set(['chute', 'gps', 'caps', 'frame', 'shell', 'bme', 'mpu', 'pwr']);
  const lblCache = {};
  function leaders() {
    const show = mode === 'exploded' || mode === 'section' || mode === 'xray';
    const w = W(), h = H(); let out = '';
    const items = [];
    for (const b of BOM) {
      const d = labels[b.k];
      if (!show || !parts[b.k].group.visible) { d.style.opacity = 0; d.style.pointerEvents = 'none'; continue; }
      v3.copy(parts[b.k].center); parts[b.k].group.localToWorld(v3); v3.project(camera);
      const x = Math.round((v3.x + 1) / 2 * w), y = Math.round((1 - v3.y) / 2 * h);
      const wy = parts[b.k].group.localToWorld(p2.copy(parts[b.k].center)).y;
      items.push({b, d, x, y, wy, left: LEFT.has(b.k)});
    }
    const colL = 250, colR = w - (w > 820 ? 280 : 20);
    for (const side of [true, false]) {
      const list = items.filter(i => i.left === side).sort((a, c) => c.wy - a.wy);
      let last = side ? root.querySelector('.tb').offsetHeight + 30 : 60;
      for (const it of list) { it.ly = Math.max(it.y, last + 24); last = it.ly; }
      let over = last - (h - 90); if (over > 0) for (const it of list) it.ly -= over * ((it.ly - 60) / Math.max(1, last - 60));
      for (const it of list) {
        const lx = side ? Math.min(colL, it.x - 60) : Math.max(colR - 160, it.x + 60);
        it.ly = Math.round(it.ly);
        if (it.d.style.opacity !== '1') { it.d.style.opacity = 1; it.d.style.pointerEvents = 'auto'; }
        const dw = lblCache[it.b.k] || (lblCache[it.b.k] = it.d.offsetWidth);
        const left = side ? lx - dw : lx; it.d.style.left = left + 'px'; it.d.style.top = it.ly + 'px';
        const ex = side ? lx : lx;
        out += `<polyline points="${it.x},${it.y} ${(it.x + ex) / 2},${it.ly} ${ex},${it.ly}" fill="none" stroke="${sel === it.b.k ? '#ff5a36' : 'rgba(127,209,155,.55)'}" stroke-width="1.2"/><circle cx="${it.x}" cy="${it.y}" r="2.6" fill="${sel === it.b.k ? '#ff5a36' : '#7fd19b'}"/>`;
      }
    }
    if (out !== leaders.last) { svg.innerHTML = out; leaders.last = out; }
  }
  new ResizeObserver(() => { renderer.setSize(W(), H()); camera.aspect = W() / H(); camera.updateProjectionMatrix(); }).observe(root);
  requestAnimationFrame(frame);
  setMode('exploded', true); explodeT = 1;
  return {setMode, select};
}
