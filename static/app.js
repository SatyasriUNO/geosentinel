/* GeoSentinel live dashboard. Talks only to the local FastAPI server. */
(() => {
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LV = [['GREEN','var(--g)'],['YELLOW','var(--y)'],['ORANGE','var(--o)'],['RED','var(--r)']];
const S = {regions: [], key: null, mode: 'live', mult: 1, h: 0, st: null, roads: {}, play: null, cfg: {}, picking: false, probeVer: null, anim: false, lastHour: null};
let hourReq = 0;

/* ---------- map ---------- */
const map = L.map('map', {zoomControl: true, preferCanvas: true, attributionControl: true}).setView([12.2, 76.9], 9);
const canvas = L.canvas({padding: 0.3}), svgR = L.svg({padding: 0.3});
const BASES = {
  dark: L.layerGroup([
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', {maxNativeZoom: 16, maxZoom: 19,
      attribution: 'Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors'}),
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}', {maxNativeZoom: 16, maxZoom: 19, pane: 'shadowPane', opacity: .8}),
  ]),
  satellite: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {maxZoom: 19,
    attribution: 'Imagery © Esri, Maxar, Earthstar Geographics'}),
  streets: L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19, attribution: '© OpenStreetMap contributors'}),
  terrain: L.layerGroup(),
};
const BASE_NAMES = {dark: 'Dark', satellite: 'Satellite', streets: 'Streets', terrain: 'Terrain (offline)'};
let base = 'dark';
BASES.dark.addTo(map);
let hill = null, risk = null, roadsLayer = L.layerGroup().addTo(map), hot = L.layerGroup().addTo(map),
    hospLayer = L.layerGroup().addTo(map), placeLayer = L.layerGroup().addTo(map),
    evacLayer = L.layerGroup().addTo(map), shelterLayer = L.layerGroup().addTo(map), probeLayer = L.layerGroup().addTo(map);
const OV = {risk: true, roads: true, places: true, evac: true, radar: false, nasa: false, owm: false};
const OV_NAMES = {risk: 'Risk', roads: 'Roads', places: 'Places', evac: 'Evacuation', radar: 'Live radar', nasa: 'NASA satellite (yesterday)', owm: 'OWM rain'};

/* ---------- helpers ---------- */
async function api(path, opt) {
  const r = await fetch(path, opt);
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch (e) {} throw new Error(m); }
  return r.json();
}
function toast(msg, ms = 3200) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), ms); }
function q(extra = {}) { const p = new URLSearchParams({region: S.key, mode: S.mode, mult: S.mult, ...extra}); return p.toString(); }
function region() { return S.regions.find(r => r.key === S.key); }
function fmtNum(v, d = 0) { return v == null ? '—' : Number(v).toLocaleString('en-IN', {maximumFractionDigits: d, minimumFractionDigits: d}); }

/* ---------- clock ---------- */
function tick() { $('#clock').textContent = new Date().toLocaleString('en-IN', {weekday: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit'}); }
setInterval(tick, 1000); tick();

/* ---------- boot ---------- */
async function boot() {
  let js;
  try { js = await api('/api/regions'); } catch (e) { return fatal(`Server not reachable: ${e.message}`); }
  S.cfg = js; S.regions = js.regions;
  if (!S.regions.length) {
    return fatal(`No region data is cached yet.<br><br>Open your terminal in the project folder and run:<br><br><code>python -m geosentinel.prefetch</code><br><br>then restart the server. Meanwhile the offline simulator still works: <a href="/sim">open the simulator</a>.`
      + (js.missing || []).map(m => `<br><small>${esc(m.name)}: ${esc(m.error)}</small>`).join(''));
  }
  $('#regions').innerHTML = S.regions.map(r => `<button data-k="${esc(r.key)}">${esc(r.name)}<small>${r.hazard === 'flood' ? 'Urban flood' : 'Landslide'}</small></button>`).join('');
  $('#regions').onclick = e => { const b = e.target.closest('button'); if (b) selectRegion(b.dataset.k); };
  $('#modes').onclick = e => { const b = e.target.closest('button'); if (b && b.dataset.m !== S.mode) { S.mode = b.dataset.m; loadScenario(); } };
  buildLayerChips();
  const tg = $('#tgBtn'); tg.disabled = !js.telegram; tg.title = js.telegram ? 'Sends the current alert to your Telegram' : 'Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env to enable';
  if (!js.telegram) tg.textContent = 'Telegram: add key';
  $('#sendAlert2').disabled = !js.telegram;
  tg.onclick = sendAlert;
  await selectRegion(S.regions[0].key);
  $('#loader').classList.add('done');
  setInterval(pollLive, 60000);
}
function fatal(html) { const f = $('#fatal'); f.hidden = false; f.innerHTML = `<div><h3 style="font-size:28px;margin-bottom:10px">GeoSentinel</h3>${html}</div>`; $('#loader').classList.add('done'); }

async function selectRegion(key) {
  S.key = key; stopPlay(); S.probeVer = null; probeLayer.clearLayers(); for (const k in probeMarkers) delete probeMarkers[k]; $('#hud').hidden = true;
  const r = region();
  document.body.classList.toggle('flood', r.hazard === 'flood');
  $('#regions').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.k === key));
  if (S.mode !== 'live' && !(r.replays || []).some(x => 'replay:' + x.id === S.mode)) S.mode = 'live';
  $('#modes').innerHTML = `<button data-m="live">Live forecast<small>next 72 h</small></button>` +
    (r.replays || []).map(x => `<button data-m="replay:${esc(x.id)}">Replay<small>${esc(x.short)}</small></button>`).join('');
  map.flyToBounds(r.bounds, {padding: [20, 20], duration: 1.2});
  if (hill) map.removeLayer(hill);
  hill = L.imageOverlay(`/api/hillshade.png?region=${key}`, r.bounds, {opacity: 1, zIndex: 1});
  BASES.terrain.clearLayers(); BASES.terrain.addLayer(hill);
  await Promise.all([loadRoads(key), loadHospitals(key)]);
  await loadScenario();
  pollProbes(true);
}

async function loadRoads(key) {
  roadsLayer.clearLayers();
  if (!S.roads[key]) {
    const js = await api(`/api/roads?region=${key}`);
    S.roads[key] = {raw: js.edges, lines: {}};
  }
  const R = S.roads[key];
  const big = new Set(['motorway', 'trunk', 'primary']), mid = new Set(['secondary', 'tertiary']);
  R.lines = {};
  const minor = new Set(['residential', 'living_street', 'road', 'track', 'unclassified']);
  const thin = R.raw.length > 8000;   // dense cities: draw only main roads; all roads still count in the model
  for (const [id, hw, name, geom] of R.raw) {
    if (thin && minor.has(hw)) continue;
    const w = big.has(hw) ? 3 : mid.has(hw) ? 2 : 1.1;
    R.lines[id] = L.polyline(geom, {renderer: canvas, color: big.has(hw) ? '#e9f3ee' : '#b9cfc4', weight: w, opacity: big.has(hw) ? .75 : .45, interactive: false});
    R.lines[id].addTo(roadsLayer);
  }
}
async function loadHospitals(key) {
  hospLayer.clearLayers();
  const js = await api(`/api/hospitals?region=${key}`);
  for (const h of js.hospitals) {
    L.marker([h.lat, h.lon], {icon: L.divIcon({className: '', html: `<div class="hosp ${h.kind === 'clinic' ? 'c' : ''}"></div>`, iconSize: [22, 22], iconAnchor: [11, 11]}), zIndexOffset: 500})
      .bindTooltip(esc(h.name), {className: 'lbl', direction: 'top', offset: [0, -10]}).addTo(hospLayer);
  }
  shelterLayer.clearLayers(); S.shelters = js.shelters || [];
}

async function loadScenario() {
  stopPlay();
  $('#modes').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.m === S.mode));
  try { S.st = await api('/api/state?' + q()); }
  catch (e) { toast(e.message, 6000); return; }
  const st = S.st;
  const live = $('#liveBadge');
  live.className = 'live' + (S.mode !== 'live' ? ' replay' : (S.cfg.status && S.cfg.status.online === false ? ' off' : ''));
  $('#liveText').textContent = S.mode !== 'live' ? `REPLAY · ${st.label}` : 'LIVE';
  renderStrip(); renderChart(); renderWeather(); renderActions(); S.ens = null; loadEnsemble();
  const ev = $('#evmark'); if (ev) ev.remove();
  if (st.event_hour != null) {
    const m = document.createElement('div'); m.id = 'evmark'; m.className = 'evmark'; m.style.left = `calc(${st.event_hour / 72 * 100}% - 1px)`;
    $('.track').appendChild(m);
  }
  const start = S.mode !== 'live' ? Math.max(0, (st.event_hour ?? st.peak.hour) - 18) : 0;
  setHour(start, true);
}

/* ---------- hour ---------- */
async function setHour(h, force) {
  h = Math.max(0, Math.min(72, h | 0));
  if (h === S.h && !force) return;
  S.h = h; $('#hour').value = h;
  const st = S.st, r = region();
  $('#hourLabel').textContent = h ? `+${h} h` : (S.mode === 'live' ? 'Now' : '+0 h');
  $('#timeLabel').textContent = st.times_fmt[h];
  $('#eventLabel').textContent = st.event_hour != null ? (h >= st.event_hour ? `● ${st.event_label} (${st.times_fmt[st.event_hour]})` : `Event at +${st.event_hour} h: ${st.event_label}`) : '';
  renderAlert(); renderKpis(); markChart(); renderLead(); renderChecks();
  [...$('#actions').children].forEach(li => li.classList.toggle('past', +li.dataset.h < h));
  if (OV.risk) {
    const url = `/api/risk.png?${q({h})}`;
    const img = new Image();
    img.onload = () => { if (S.h !== h) return; const nl = L.imageOverlay(url, r.bounds, {opacity: .9, zIndex: 5}).addTo(map); if (risk) map.removeLayer(risk); risk = nl; };
    img.src = url;
  }
  const my = ++hourReq;
  let js; try { js = await api('/api/hour?' + q({h})); } catch (e) { return; }
  if (my !== hourReq) return;
  paintRoads(js); paintPlaces(js.places); paintEvac(js); S.lastHour = js;
}

function paintRoads(js) {
  hot.clearLayers();
  if (!OV.roads) return;
  const R = S.roads[S.key];
  for (const [id, p] of js.risky) { const g = R.raw[id][3]; L.polyline(g, {color: '#ffb020', weight: 4, opacity: .85, interactive: false, renderer: svgR}).addTo(hot); }
  for (const [id, p] of js.blocked) {
    const e = R.raw[id];
    L.polyline(e[3], {color: '#14130f', weight: 9, opacity: .55, interactive: false, renderer: svgR}).addTo(hot);
    L.polyline(e[3], {color: region().hazard === 'flood' ? '#00e5ff' : '#ff3b1f', weight: 5, dashArray: '10 4', className: 'blk', opacity: 1, renderer: svgR})
      .bindTooltip(`${esc(e[2] || e[1] + ' road')} · ${region().hazard === 'flood' ? 'waterlogged' : 'blocked'} (${Math.round(p * 100)}%)`, {className: 'lbl', sticky: true}).addTo(hot);
  }
}
function paintPlaces(ps) {
  placeLayer.clearLayers();
  const order = {cut: 0, delayed: 1, ok: 2};
  const list = [...ps].sort((a, b) => order[a.status] - order[b.status] || (b.now_min ?? 999) - (a.now_min ?? 999));
  if (OV.places) for (const p of ps) {
    const c = p.status === 'cut' ? '#e2361f' : p.status === 'delayed' ? '#f0a21c' : '#e8f2ec';
    if (p.status !== 'ok') L.circleMarker([p.lat, p.lon], {radius: 12, color: c, fill: false, weight: 3, className: 'pulse', interactive: false, renderer: svgR}).addTo(placeLayer);
    L.circleMarker([p.lat, p.lon], {radius: p.status === 'ok' ? 4 : 7, color: '#08140f', weight: 2, fillColor: c, fillOpacity: 1, renderer: svgR})
      .bindTooltip(esc(p.name), {className: 'lbl', permanent: p.status !== 'ok', direction: 'right', offset: [8, 0]}).addTo(placeLayer);
  }
  const ul = $('#places');
  const nCut = ps.filter(p => p.status === 'cut').length, nDel = ps.filter(p => p.status === 'delayed').length;
  $('#placesNote').textContent = `${ps.length} places · ${nCut} cut · ${nDel} slowed`;
  ul.innerHTML = list.slice(0, 40).map((p, i) => {
    const s = p.status === 'cut' ? 'CUT OFF' : p.status === 'delayed' ? 'SLOWED' : 'OK';
    const t = p.status === 'cut' ? `No road route to a hospital (normally ${fmtNum(p.base_min)} min)` : `Nearest hospital: ${fmtNum(p.now_min)} min` + (p.status === 'delayed' ? ` (normally ${fmtNum(p.base_min)})` : '');
    return `<li class="${p.status}" data-i="${i}"><span>${esc(p.name)}${p.pop ? ` <span class="mut">· ${fmtNum(p.pop)}</span>` : ''}</span><span class="s">${s}</span><small>${t}</small></li>`;
  }).join('') || '<li><span class="mut">No named places in OpenStreetMap for this area.</span></li>';
  ul.onclick = e => { const li = e.target.closest('li[data-i]'); if (li) { const p = list[+li.dataset.i]; map.flyTo([p.lat, p.lon], 15, {duration: .8}); } };
}

/* ---------- panels ---------- */
function renderAlert() {
  const st = S.st, s = st.stats[S.h], pk = st.peak, hz = region().hazard;
  const [name, col] = LV[s.level];
  $('#alert').style.background = col; $('#alertLvl').textContent = name;
  const what = hz === 'flood' ? 'waterlogged' : 'blocked';
  let head;
  if (s.cut) head = `${s.cut} place${s.cut > 1 ? 's' : ''} cut off from hospitals`;
  else if (s.blocked_n) head = `${s.blocked_n} road link${s.blocked_n > 1 ? 's' : ''} ${what} (${fmtNum(s.blocked_km, 1)} km)`;
  else if (s.high_km2 > 0.05) head = `${fmtNum(s.high_km2, 1)} km² at high ${hz} risk`;
  else head = `No significant ${hz} risk at this hour`;
  $('#alertHead').textContent = head;
  $('#alertSub').textContent = pk.level > s.level ? `Peak ${LV[pk.level][0]} at ${st.times_fmt[pk.hour]} (+${pk.hour} h)` :
    `${st.times_fmt[S.h]} · peak this window: ${LV[pk.level][0]}`;
}
function renderKpis() {
  const s = S.st.stats[S.h], hz = region().hazard;
  const k = [
    [fmtNum(s.high_km2, 1) + ' km²', `high ${hz} risk area`, s.high_km2 > 1],
    [`${s.blocked_n}`, `road links ${hz === 'flood' ? 'waterlogged' : 'blocked'} · ${fmtNum(s.blocked_km, 1)} km`, s.blocked_n > 0],
    [`${s.cut}`, 'places cut off from hospitals', s.cut > 0],
    [hz === 'flood' ? `${s.delayed}` : `${Math.round(s.pmax * 100)}%`, hz === 'flood' ? 'places with slower ambulance access' : 'highest cell probability', hz === 'flood' ? s.delayed > 0 : s.pmax > .8],
  ];
  $('#kpis').innerHTML = k.map(([v, l, hot]) => `<div class="kpi ${hot ? 'hot' : ''}"><b>${v}</b><span>${l}</span></div>`).join('');
}
function renderStrip() {
  $('#lvlStrip').innerHTML = S.st.stats.map(s => `<i style="background:${LV[s.level][1]}"></i>`).join('');
}
function renderActions() {
  const acts = S.st.actions;
  $('#actions').innerHTML = acts.map(a => `<li class="l${a.level}" data-h="${a.h}"><b>${a.h ? '+' + a.h + ' h' : 'NOW'}</b>${esc(a.text)}</li>`).join('');
  $('#actions').onclick = e => { const li = e.target.closest('li'); if (li) setHour(+li.dataset.h); };
}
function renderWeather() {
  const w = S.st.weather, el = $('#wx'), rn = S.st.rain;
  const tot72 = rn.cum[rn.cum.length - 1];
  $('#rainTotal').textContent = `${fmtNum(rn.antecedent)} mm past 48 h · ${fmtNum(tot72)} mm next 72 h`;
  if (S.mode === 'live' && w.current) {
    const c = w.current, o = w.owm;
    el.innerHTML = `<div class="sh"><h3>Weather now · ${esc(region().name)}</h3><span class="mut">${c.time ? esc(c.time.slice(11)) : ''}</span></div>
      <div class="wxnow"><div class="t">${fmtNum(c.temp)}°</div><div class="d"><b>${esc(c.text)}</b><span>Feels ${fmtNum(c.feels)}° · cloud ${fmtNum(c.cloud)}%</span></div></div>
      <div class="wxgrid"><div><b>${fmtNum(c.rain, 1)} mm</b><span>rain this hour</span></div><div><b>${fmtNum(c.humidity)}%</b><span>humidity</span></div><div><b>${fmtNum(c.wind)} km/h</b><span>wind</span></div></div>
      ${o ? `<div class="src" style="margin-top:4px">OpenWeatherMap${o.place ? ' · ' + esc(o.place) : ''}: ${fmtNum(o.temp, 1)}°, ${esc(o.text)}, ${fmtNum(o.rain_1h, 1)} mm/h</div>` : ''}
      <div class="src">${esc(w.source)} · soil moisture ${w.soil != null ? (w.soil * 100).toFixed(0) + '%' : 'n/a'} · fetched ${esc(new Date(w.fetched_at).toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit'}))}</div>`;
  } else {
    el.innerHTML = `<div class="sh"><h3>${esc(S.st.label)}</h3></div>
      <div class="wxnow"><div class="t">${fmtNum(tot72)}</div><div class="d"><b>mm of rain in 72 h</b><span>plus ${fmtNum(rn.antecedent)} mm in the 48 h before</span></div></div>
      <div class="src">${esc(w.source)}. Reanalysis smooths local extremes; use Rain × to test heavier bursts.</div>`;
  }
}

/* ---------- rain chart ---------- */
function renderChart() {
  const svg = $('#chart'), W = svg.clientWidth || 320, H = svg.clientHeight || 118;
  const past = S.st.past.rain, fut = S.st.rain.hourly.slice(1), cum = S.st.rain.cum;
  const all = [...past, ...fut], n = all.length || 1, mx = Math.max(1, ...all), cmx = Math.max(1, cum[cum.length - 1]);
  const pl = 30, pr = 30, pt = 8, pb = 18, w = W - pl - pr, h = H - pt - pb, bw = w / n;
  const x0 = pl + past.length * bw;
  let s = `<line x1="${x0}" x2="${x0}" y1="${pt}" y2="${pt + h}" stroke="#9db3a8" stroke-dasharray="3 3" stroke-width="1"/>`;
  s += `<text x="${x0}" y="${H - 4}" fill="#9db3a8" font-size="10.5" text-anchor="middle">${S.mode === 'live' ? 'now' : 'hour 0'}</text>`;
  s += `<text x="${pl}" y="${H - 4}" fill="#9db3a8" font-size="10.5">−48 h</text><text x="${W - pr}" y="${H - 4}" fill="#9db3a8" font-size="10.5" text-anchor="end">+72 h</text>`;
  s += `<text x="${pl - 4}" y="${pt + 9}" fill="#9db3a8" font-size="10.5" text-anchor="end">${mx.toFixed(0)}</text><text x="${pl - 4}" y="${pt + 21}" fill="#9db3a8" font-size="10.5" text-anchor="end">mm/h</text>`;
  all.forEach((v, i) => { const bh = v / mx * h; s += `<rect x="${pl + i * bw}" y="${pt + h - bh}" width="${Math.max(.6, bw - .4)}" height="${bh}" fill="${i < past.length ? '#58677a' : 'var(--hz)'}"/>`; });
  s += `<polyline fill="none" stroke="#ff8a3d" stroke-width="2" points="${cum.map((v, i) => `${x0 + i * bw},${pt + h - v / cmx * h}`).join(' ')}"/>`;
  s += `<text x="${W - pr + 3}" y="${pt + 9}" fill="#ff8a3d" font-size="10.5">${cmx.toFixed(0)}</text><text x="${W - pr + 3}" y="${pt + 21}" fill="#ff8a3d" font-size="10.5">mm</text>`;
  if (S.st.event_hour != null) { const ex = x0 + S.st.event_hour * bw; s += `<path d="M${ex - 5} ${pt} h10 l-5 7z" fill="#ffd166"/>`; }
  s += `<line id="cur" x1="${x0}" x2="${x0}" y1="${pt}" y2="${pt + h}" stroke="#e8f2ec" stroke-width="2"/>`;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.innerHTML = s; svg.dataset.x0 = x0; svg.dataset.bw = bw;
}
function markChart() { const c = $('#cur'), svg = $('#chart'); if (!c) return; const x = +svg.dataset.x0 + S.h * +svg.dataset.bw; c.setAttribute('x1', x); c.setAttribute('x2', x); }
new ResizeObserver(() => S.st && (renderChart(), markChart())).observe($('#chart'));

/* ---------- layers ---------- */
let radarLayers = [], radarIdx = 0, radarTimer = null, nasa = null, owm = null;
function buildLayerChips() {
  $('#bases').innerHTML = Object.keys(BASES).map(k => `<button data-b="${k}" class="${k === base ? 'on' : ''}">${BASE_NAMES[k]}</button>`).join('');
  $('#bases').onclick = e => { const b = e.target.closest('button'); if (!b) return; map.removeLayer(BASES[base]); base = b.dataset.b; BASES[base].addTo(map); if (BASES[base].bringToBack) BASES[base].bringToBack(); buildLayerChips(); };
  $('#overlays').innerHTML = Object.keys(OV).map(k => `<button data-o="${k}" class="${OV[k] ? 'on' : ''}" ${k === 'owm' && !S.cfg.owm ? 'disabled title="Add OWM_API_KEY to .env"' : ''}>${OV_NAMES[k]}</button>`).join('');
  $('#overlays').onclick = e => { const b = e.target.closest('button'); if (!b || b.disabled) return; toggle(b.dataset.o); };
}
async function toggle(k) {
  OV[k] = !OV[k]; buildLayerChips();
  if (k === 'risk') { if (!OV.risk && risk) { map.removeLayer(risk); risk = null; } else setHour(S.h, true); }
  if (k === 'roads') { OV.roads ? roadsLayer.addTo(map) : map.removeLayer(roadsLayer); setHour(S.h, true); }
  if (k === 'places' || k === 'evac') setHour(S.h, true);
  if (k === 'radar') OV.radar ? startRadar() : stopRadar();
  if (k === 'nasa') {
    if (OV.nasa) {
      const d = new Date(Date.now() - 86400000).toISOString().slice(0, 10);
      nasa = L.tileLayer(`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_SNPP_CorrectedReflectance_TrueColor/default/${d}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`,
        {maxNativeZoom: 9, maxZoom: 19, opacity: .85, zIndex: 3, attribution: 'NASA GIBS · VIIRS ' + d}).addTo(map);
      toast(`NASA VIIRS true-colour image of ${d}`);
    } else if (nasa) { map.removeLayer(nasa); nasa = null; }
  }
  if (k === 'owm') {
    if (OV.owm) owm = L.tileLayer('/tiles/owm/precipitation_new/{z}/{x}/{y}.png', {maxNativeZoom: 12, maxZoom: 19, opacity: .9, zIndex: 6, attribution: 'Weather © OpenWeatherMap'}).addTo(map);
    else if (owm) { map.removeLayer(owm); owm = null; }
  }
}
async function startRadar() {
  try {
    const js = await api('/api/radar');
    const frames = [...(js.radar?.past || []), ...(js.radar?.nowcast || [])];
    if (!frames.length) throw new Error('no frames');
    radarLayers = frames.map(f => L.tileLayer(`${js.host}${f.path}/256/{z}/{x}/{y}/2/1_1.png`, {opacity: 0, zIndex: 7, maxNativeZoom: 7, maxZoom: 19,
      attribution: 'Radar: <a href="https://www.rainviewer.com">Weather data by RainViewer</a>'}).addTo(map));
    radarIdx = 0; toast('Live rain radar: last 2 hours, looping');
    radarTimer = setInterval(() => {
      radarLayers.forEach(l => l.setOpacity(0));
      radarLayers[radarIdx].setOpacity(.75);
      const f = frames[radarIdx];
      $('#radarTime').textContent = `· radar ${new Date(f.time * 1000).toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit'})}`;
      radarIdx = (radarIdx + 1) % radarLayers.length;
    }, 800);
  } catch (e) { OV.radar = false; buildLayerChips(); toast('Live radar not available right now (needs internet).'); }
}
function stopRadar() { $('#radarTime').textContent = ''; clearInterval(radarTimer); radarLayers.forEach(l => map.removeLayer(l)); radarLayers = []; }

/* ---------- explain ---------- */
map.on('click', async e => {
  if (!S.key) return;
  if (S.picking === 'sim') return deployAt(e.latlng);
  if (S.picking === 'demo') return demoAt(e.latlng);
  let js; try { js = await api('/api/explain?' + q({h: S.h, lat: e.latlng.lat, lon: e.latlng.lng})); } catch (err) { return; }
  const max = Math.max(...Object.values(js.terms).map(Math.abs), .1);
  const f = js.facts;
  const facts = js.hazard === 'flood'
    ? `${f.rain24_mm} mm in 24 h · ${f.rain3_mm} mm in 3 h · ${f.built_pct}% paved · ${f.height_above_drain_m} m above drain`
    : `${f.slope_deg}° slope · ${f.rain_mm} mm rain · ${f.tree_pct}% tree cover`;
  const bars = Object.entries(js.terms).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).map(([k, v]) =>
    `<div class="bar"><span>${esc(k)}</span><span><i style="width:${Math.abs(v) / max * 100}%;background:${v > 0 ? '#ff8a6b' : '#7fd19b'};${v < 0 ? 'margin-left:auto' : ''}"></i></span><em>${v > 0 ? '+' : ''}${v.toFixed(2)}</em></div>`).join('');
  const P = js.phys || {};
  const phys = js.hazard === 'flood'
    ? `<b>Physics check (SCS-CN):</b> curve number ${P.cn}, runoff ${fmtNum(P.runoff_mm, 0)} mm, standing water ≈ ${fmtNum(P.depth_cm)} cm.`
    : `<b>Physics check (slope stability):</b> Factor of Safety ${fmtNum(P.fs, 2)} (${P.fs < 1 ? 'unstable' : P.fs < 1.3 ? 'marginal' : 'stable'}), soil ${Math.round((P.saturation || 0) * 100)}% saturated, ${Math.round((P.p_fail || 0) * 100)}% chance of failure across 600 soil-property samples.`;
  L.popup({maxWidth: 320}).setLatLng(e.latlng).setContent(`<div class="why"><h4>${Math.round(js.p * 100)}% ${js.hazard} risk</h4><p>${facts} · ${js.elev} m elevation · ${esc(S.st.times_fmt[S.h])}</p>${bars}<p style="margin-top:8px">Orange pushes risk up, green pulls it down.</p><p style="margin-top:6px">${phys}</p></div>`).openOn(map);
});

/* ---------- controls ---------- */
$('#hour').addEventListener('input', e => { stopPlay(); setHour(+e.target.value); });
let multT; $('#mult').addEventListener('input', e => { $('#multOut').textContent = (+e.target.value).toFixed(1); clearTimeout(multT); multT = setTimeout(() => { S.mult = +e.target.value; loadScenario(); }, 350); });
$('#play').onclick = () => S.play ? stopPlay() : startPlay();
function startPlay() { if (S.h >= 72) setHour(0); $('#play').textContent = '❚❚'; S.play = setInterval(() => { if (S.h >= 72) return stopPlay(); setHour(S.h + 1); }, 420); }
function stopPlay() { clearInterval(S.play); S.play = null; $('#play').textContent = '▶'; }
document.addEventListener('keydown', e => {
  if (e.target.tagName === 'INPUT') return;
  if (e.key === ' ') { e.preventDefault(); S.play ? stopPlay() : startPlay(); }
  if (e.key === 'ArrowRight') setHour(S.h + 1);
  if (e.key === 'ArrowLeft') setHour(S.h - 1);
  if (e.key === 'h' || e.key === 'H') document.body.classList.toggle('clean');
});
async function sendAlert() {
  const b = $('#tgBtn'); b.disabled = true; b.textContent = 'Sending…';
  try { await api('/api/alert?' + q({h: S.h}), {method: 'POST'}); toast('Alert sent to Telegram ✓'); }
  catch (e) { toast(e.message, 6000); }
  b.disabled = false; b.textContent = 'Send alert to phone';
}
async function pollLive() {
  if (S.mode !== 'live') return;
  try {
    const js = await api('/api/regions'); S.cfg.status = js.status;
    const st = await api('/api/state?' + q());
    if (st.weather.fetched_at !== S.st.weather.fetched_at) { toast('New forecast received, risk updated'); const h = S.h; S.st = st; renderStrip(); renderChart(); renderWeather(); renderActions(); setHour(h, true); }
    $('#liveBadge').className = 'live' + (js.status.online === false ? ' off' : '');
  } catch (e) {}
}

/* ---------- evacuation ---------- */
function paintEvac(js) {
  evacLayer.clearLayers(); shelterLayer.clearLayers();
  if (!OV.evac) return;
  const used = new Set((js.evac || []).map(r => r.shelter));
  for (const sh of (S.shelters || [])) {
    if (!used.has(sh.name)) continue;
    L.marker([sh.lat, sh.lon], {icon: L.divIcon({className: '', html: '<div class="shel">⌂</div>', iconSize: [18, 18], iconAnchor: [9, 9]}), zIndexOffset: 400})
      .bindTooltip(`${esc(sh.name)} · ${esc(sh.kind)} (relief shelter)`, {className: 'lbl', direction: 'top', offset: [0, -8]}).addTo(shelterLayer);
  }
  for (const r of (js.evac || [])) {
    L.polyline(r.coords, {color: '#08140f', weight: 8, opacity: .5, interactive: false, renderer: svgR}).addTo(evacLayer);
    L.polyline(r.coords, {color: '#36e28a', weight: 4, dashArray: '2 9', lineCap: 'round', className: 'evac', renderer: svgR})
      .bindTooltip(`Evacuate ${esc(r.place)} → ${esc(r.shelter)} · ${r.km} km · ~${r.min} min`, {className: 'lbl', sticky: true}).addTo(evacLayer);
  }
}

/* ---------- reliability checks ---------- */
async function loadEnsemble() {
  const my = S.st; let js;
  try { js = await api('/api/ensemble?' + q()); } catch (e) { return; }
  if (my !== S.st) return;
  S.ens = js; renderChecks();
}
function renderChecks() {
  const st = S.st, ph = st.phys && st.phys[S.h], hz = region().hazard, E = S.ens;
  if (!ph) return;
  const rows = [], t = ph.thr;
  if (hz === 'landslide') {
    rows.push([ph.phys_km2 > 0.5 ? 'above' : ph.phys_km2 > 0.05 ? 'near' : 'below', `Slope physics: ${fmtNum(ph.phys_km2, 1)} km² with Factor of Safety < 1`,
      `Infinite-slope model with groundwater from rain. ${ph.agree != null ? `Agrees with the AI map on ${Math.round(ph.agree * 100)}% of risky cells.` : ''}`]);
    const w = t.worst;
    rows.push([t.state, `Rain threshold: ${w.ratio >= 1 ? fmtNum(w.ratio, 1) + '× above' : Math.round(w.ratio * 100) + '% of'} the Caine limit`,
      `${fmtNum(w.i, 1)} mm/h over ${w.d} h vs limit ${fmtNum(w.caine, 1)} mm/h (Caine 1980, global intensity–duration).`]);
  } else {
    rows.push([ph.phys_km2 > 1 ? 'above' : ph.phys_km2 > 0.1 ? 'near' : 'below', `Runoff physics: ${fmtNum(ph.phys_km2, 1)} km² with > 15 cm standing water`,
      `SCS Curve Number runoff ${fmtNum(ph.runoff_mm, 0)} mm, deepest ${fmtNum(ph.depth_max_cm)} cm. ${ph.agree != null ? `Agrees with the AI map on ${Math.round(ph.agree * 100)}% of risky cells.` : ''}`]);
    rows.push([t.state, `IMD rain category: ${t.category}`, `${fmtNum(t.r24, 0)} mm in 24 h · burst ${fmtNum(t.r3, 0)} mm in 3 h (IMD: heavy ≥ 64.5 mm/day).`]);
  }
  if (E) {
    const po = E.p_orange[S.h], cls = po >= .6 ? 'above' : po >= .25 ? 'near' : 'below';
    let sub = `${E.n} runs with rain ±35% and timing ±4 h. Shaded band: 10–90% range of high-risk area.`;
    if (E.warned != null) sub = `ORANGE before the event in ${Math.round(E.warned * E.n)} of ${E.n} runs${E.lead_range ? ` (lead ${E.lead_range[0]}–${E.lead_range[2]} h, median ${E.lead_range[1]} h)` : ''}. ` + sub;
    rows.push([cls, `Ensemble: ${Math.round(po * 100)}% chance of ORANGE at this hour`, sub]);
  } else rows.push(['below', 'Ensemble: running 24 rain scenarios…', 'Takes about 2 seconds.']);
  $('#checks').innerHTML = rows.map(([c, b, s]) => `<div class="row ${c}"><i></i><b>${esc(b)}</b><span>${esc(s)}</span></div>`).join('');
  const agree = rows.filter(r => r[0] === 'above').length;
  $('#chkNote').textContent = agree >= 2 ? `${agree} of 3 methods flag danger` : agree ? '1 of 3 methods flags danger' : 'all 3 methods: no danger';
  drawEns();
}
function drawEns() {
  const svg = $('#ensChart'), E = S.ens; if (!E) { svg.innerHTML = ''; return; }
  const W = svg.clientWidth || 320, H = 70, pl = 30, pr = 30, pt = 6, pb = 14, w = W - pl - pr, h = H - pt - pb;
  const n = E.high.p50.length, mx = Math.max(0.5, ...E.high.p90), X = i => pl + i / (n - 1) * w, Y = v => pt + h - v / mx * h;
  let s = `<path d="M${E.high.p90.map((v, i) => `${X(i)} ${Y(v)}`).join(' L')} L${E.high.p10.map((v, i) => `${X(i)} ${Y(v)}`).reverse().join(' L')}Z" fill="var(--hz)" opacity=".28"/>`;
  s += `<polyline fill="none" stroke="var(--hz)" stroke-width="2" points="${E.high.p50.map((v, i) => `${X(i)},${Y(v)}`).join(' ')}"/>`;
  s += `<polyline fill="none" stroke="#ffd166" stroke-width="1.4" stroke-dasharray="3 2" points="${E.p_orange.map((v, i) => `${X(i)},${pt + h - v * h}`).join(' ')}"/>`;
  s += `<line x1="${X(S.h)}" x2="${X(S.h)}" y1="${pt}" y2="${pt + h}" stroke="#e8f2ec" stroke-width="1.5"/>`;
  s += `<text x="${pl - 4}" y="${pt + 9}" fill="#9db3a8" font-size="10" text-anchor="end">${mx.toFixed(1)}</text><text x="${pl - 4}" y="${pt + 20}" fill="#9db3a8" font-size="10" text-anchor="end">km²</text>`;
  s += `<text x="${W - pr + 3}" y="${pt + 9}" fill="#ffd166" font-size="10">100%</text><text x="${pl}" y="${H - 2}" fill="#9db3a8" font-size="10">band = high-risk area · dashed = P(ORANGE)</text>`;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.innerHTML = s;
}

/* ---------- lead time ---------- */
function renderLead() {
  const el = $('#lead'), st = S.st, L_ = st.lead;
  if (!L_) { el.hidden = true; return; }
  el.hidden = false; el.className = 'lead';
  if (L_.event_hour != null) {
    if (L_.lead_h != null) {
      el.innerHTML = `<b>⏱ ${L_.lead_h} h of warning</b>GeoSentinel reaches <b style="display:inline;font-size:inherit">${L_.lead_level}</b> at +${st.lead.lead_level === 'ORANGE' ? L_.orange : L_.yellow} h, ${L_.lead_h} h before ${esc(st.event_label)}${L_.from_start ? ' (already at the start of the replay window)' : ''}.`;
    } else {
      el.className = 'lead none';
      el.innerHTML = `<b>No warning before the event at Rain × ${S.mult.toFixed(1)}</b>Reanalysis rain is smoother than the real cloudburst. Raise Rain × to see when the warning would fire.`;
    }
  } else {
    if (L_.orange != null) el.innerHTML = `<b>⏱ ORANGE in +${L_.orange} h</b>${esc(st.times_fmt[L_.orange])}. That is the time available to act.`;
    else if (L_.yellow != null) el.innerHTML = `<b>⏱ YELLOW in +${L_.yellow} h</b>${esc(st.times_fmt[L_.yellow])}. Watch and prepare.`;
    else { el.className = 'lead none'; el.innerHTML = `<b>No alert in the next 72 h</b>Monitoring the live forecast every 10 minutes.`; }
  }
}

/* ---------- CanSat ---------- */
const probeMarkers = {};
function pick(kind) {
  S.picking = S.picking === kind ? false : kind; document.body.classList.toggle('picking', !!S.picking);
  $('#deployBtn').textContent = S.picking === 'sim' ? 'Click the map…' : 'Deploy CanSat';
  $('#demoBtn').textContent = S.picking === 'demo' ? 'Click the map…' : 'Sensor demo';
  if (S.picking) toast(S.picking === 'sim' ? 'Click where the drone should drop the CanSat (inside the risk area)' : 'Click where the probe is: it will stream live sensor packets like real hardware', 4000);
}
$('#deployBtn').onclick = () => pick('sim');
$('#demoBtn').onclick = () => pick('demo');
async function demoAt(ll) {
  pick(false);
  try { await api('/api/cansat/demo?' + new URLSearchParams({region: S.key, lat: ll.lat, lon: ll.lng, alarm: true}), {method: 'POST'}); }
  catch (e) { return toast(e.message, 5000); }
  map.flyTo([ll.lat, ll.lng], Math.max(map.getZoom(), 14), {duration: .8});
  toast('CANSAT-DEMO is streaming: descent, landing, then ground readings every 2 s', 4500);
}
$('#clearProbes').onclick = async () => { await api('/api/cansat/clear?region=' + S.key, {method: 'POST'}); $('#hud').hidden = true; await pollProbes(true); };
async function deployAt(ll) {
  pick(false);
  let js;
  try { js = await api('/api/cansat/deploy?' + q({h: S.h, lat: ll.lat, lon: ll.lng}), {method: 'POST'}); }
  catch (e) { return toast(e.message, 5000); }
  S.anim = true;
  const pk = js.packets, desc = pk.filter(p => p.phase === 'descent');
  const icon = L.divIcon({className: '', iconSize: [44, 54], iconAnchor: [22, 50],
    html: `<svg class="chute" viewBox="0 0 44 54" width="44" height="54"><path d="M2 18 Q22 -6 42 18 Z" fill="#ff5a36" stroke="#fff" stroke-width="1.5"/><path d="M4 18 L19 40 M40 18 L25 40 M22 18 L22 40" stroke="#e8f2ec" stroke-width="1"/><rect x="17" y="40" width="10" height="13" rx="2" fill="#3aa6ff" stroke="#fff" stroke-width="1.2"/></svg>`});
  const m = L.marker([pk[0].lat, pk[0].lon], {icon, zIndexOffset: 2000}).addTo(map);
  map.flyTo([pk[0].lat, pk[0].lon], Math.max(map.getZoom(), 14), {duration: .8});
  for (let i = 0; i < pk.length; i++) {
    const p = pk[i];
    m.setLatLng([p.lat, p.lon]);
    const el = m.getElement()?.querySelector('.chute');
    if (el && p.phase === 'descent') el.style.transform = `scale(${0.7 + 0.9 * p.alt_m / 400})`;
    showHud(js.probe, p, pk.slice(0, i + 1));
    await new Promise(r => setTimeout(r, p.phase === 'descent' ? 110 : 260));
  }
  map.removeLayer(m); S.anim = false;
  toast('CanSat landed. Ground readings are being fused into the model…', 3500);
  setTimeout(async () => { await pollProbes(true); }, 600);
}
function showHud(probe, p, hist) {
  const hud = $('#hud'); hud.hidden = false;
  const g = p.phase === 'ground', hz = region().hazard;
  const G = probe.ground || {};
  const alarm = g && ((hz === 'landslide' && (p.tilt_deg > 3 || G.creep)) || (hz === 'flood' && (p.water_cm > 5 || G.rising)));
  const T = probe.trend || {}, fmtT = (ch, u, k, d) => { const x = T[ch]; if (!x) return ''; return `<div class="${x.alarm ? 'al' : ''}"><span>${k}</span><b>${fmtNum(Math.max(0, x.value) * (ch === 'soil_vwc' ? 100 : 1), d)}${u} · ${x.rate_min >= 0 ? '+' : ''}${fmtNum(x.rate_min * (ch === 'soil_vwc' ? 100 : 1), 2)}${u}/min${x.alarm ? ' · CUSUM ALARM' : ''}</b></div>`; };
  $('#hudKf').innerHTML = g && probe.trend ? `<div><span>Kalman-filtered (spikes rejected: ${Object.values(T).reduce((a, x) => a + (x.rejected || 0), 0)})</span></div>` + fmtT('tilt_deg', '°', 'Tilt', 2) + fmtT('water_cm', ' cm', 'Water', 1) + fmtT('soil_vwc', '%', 'Soil', 1) : '';
  $('#hudTitle').textContent = `${probe.id} · ${probe.source === 'hw' ? 'HARDWARE' : probe.source === 'demo' ? 'SENSOR DEMO' : 'SIMULATED'}`;
  const ph = $('#hudPhase'); ph.textContent = alarm ? (hz === 'flood' ? 'WATER DETECTED' : 'SLOPE MOVEMENT') : g ? 'ON GROUND' : 'DESCENT'; ph.className = 'phase' + (alarm ? ' alarm' : g ? ' ground' : '');
  const vwc = p.soil_vwc ?? (p.soil_pct != null ? 0.05 + 0.45 * p.soil_pct / 100 : G.soil_vwc ?? 0);
  $('#hudAlt').textContent = g ? (hz === 'flood' ? `${fmtNum(p.water_cm ?? 0)} cm` : `${fmtNum(vwc * 100)}%`) : `${fmtNum(p.alt_m)} m`;
  $('#hudAltU').textContent = g ? (hz === 'flood' ? 'water depth at probe' : 'soil moisture (volumetric)') : `above ground · ${fmtNum(Math.abs(p.vz ?? 0), 1)} m/s down`;
  const d = hist.filter(x => x.phase === 'descent'); const n = Math.max(1, d.length - 1), top = Math.max(1, ...d.map(x => x.alt_m));
  $('#hudChart').innerHTML = d.length ? `<polyline fill="none" stroke="#3aa6ff" stroke-width="2" points="${d.map((x, i) => `${i / Math.max(n, 60) * 300},${54 - x.alt_m / top * 50}`).join(' ')}"/>` : '';
  const cells = g ? [
    [`${fmtNum(p.tilt_deg, 1)}°`, 'tilt'], [`${fmtNum(p.vib_g, 2)} g`, 'vibration'], [`${fmtNum(vwc * 100)}%`, 'soil moisture'],
    [`${fmtNum(p.water_cm ?? 0)} cm`, 'water depth'], [`${fmtNum(p.temp_c, 1)}°C`, 'temperature'], [`${fmtNum(p.batt_v, 2)} V`, 'battery']]
    : [[`${fmtNum(p.pressure_hpa, 1)}`, 'pressure hPa'], [`${fmtNum(p.temp_c, 1)}°C`, 'temperature'], [`${fmtNum(p.humidity)}%`, 'humidity'],
       [`${fmtNum(p.alt_msl)} m`, 'altitude MSL'], [`${(p.lat ?? 0).toFixed(4)}`, 'GPS lat'], [`${(p.lon ?? 0).toFixed(4)}`, 'GPS lon']];
  $('#hudGrid').innerHTML = cells.map(([b, s]) => `<div><b>${b}</b><span>${s}</span></div>`).join('');
  const v = $('#hudVerdict');
  if (!g) { v.className = 'verdict'; v.textContent = 'Pressure, temperature and humidity profile recorded on the way down; GPS tracks wind drift.'; }
  else if (alarm && hz === 'landslide' && G.creep && !(p.tilt_deg > 3)) { v.className = 'verdict al'; v.textContent = 'CUSUM detected steady tilt growth before the 3° limit: early slope-creep warning. Risk raised within ~300 m.'; }
  else if (alarm) { v.className = 'verdict al'; v.textContent = hz === 'flood' ? 'Standing water confirmed. Flood risk raised within ~300 m and nearby roads re-checked.' : 'Tilt above 3°: possible slope creep. Landslide risk raised within ~300 m.'; }
  else { v.className = 'verdict'; v.textContent = hz === 'flood' ? 'Dry at the probe. Model risk lowered nearby.' : `Soil reads ${fmtNum(vwc * 100)}% water by volume; the model now uses it instead of the forecast within ~600 m.`; }
}
async function pollProbes(force) {
  if (!S.key) return;
  let js; try { js = await api('/api/cansat?region=' + S.key); } catch (e) { return; }
  const ids = new Set();
  const hz = region().hazard;
  for (const p of js.probes) {
    if (p.lat == null) continue;
    ids.add(p.id);
    const g = p.ground || {}, alarm = (hz === 'landslide' && g.tilt_deg > 3) || (hz === 'flood' && g.water_cm > 5);
    const html = `<div class="probe-ic ${alarm ? 'al' : ''}"></div>`;
    if (!probeMarkers[p.id]) probeMarkers[p.id] = L.marker([p.lat, p.lon], {zIndexOffset: 1500}).addTo(probeLayer);
    probeMarkers[p.id].setLatLng([p.lat, p.lon]).setIcon(L.divIcon({className: '', html, iconSize: [26, 26], iconAnchor: [13, 13]}))
      .bindTooltip(`${esc(p.id)} · ${p.source === 'hw' ? 'hardware' : 'simulated'} · soil ${fmtNum((g.soil_vwc ?? 0) * 100)}% · tilt ${fmtNum(g.tilt_deg ?? 0, 1)}°${hz === 'flood' ? ` · water ${fmtNum(g.water_cm ?? 0)} cm` : ''}`, {className: 'lbl', direction: 'top', offset: [0, -12]});
    probeMarkers[p.id].off('click').on('click', () => { if (p.last) showHud(p, p.last, p.history || []); });
    // live hardware packets drive the HUD
    if (!S.anim && (p.source === 'hw' || p.source === 'demo') && p.seen && Date.now() / 1000 - p.seen < 15 && p.last) showHud(p, p.last, p.history || []);
  }
  for (const id of Object.keys(probeMarkers)) if (!ids.has(id)) { probeLayer.removeLayer(probeMarkers[id]); delete probeMarkers[id]; }
  $('#probes').innerHTML = js.probes.map(p => {
    const g = p.ground || {}, alarm = (hz === 'landslide' && g.tilt_deg > 3) || (hz === 'flood' && g.water_cm > 5);
    return `<li data-id="${esc(p.id)}"><b>${esc(p.id)}</b><span>${p.phase === 'ground' ? (hz === 'flood' ? `water ${fmtNum(g.water_cm ?? 0)} cm` : `soil ${fmtNum((g.soil_vwc ?? 0) * 100)}% · tilt ${fmtNum(g.tilt_deg ?? 0, 1)}°`) : 'descending…'}</span><span class="flag ${alarm ? 'al' : ''}">${alarm ? 'ALERT' : p.source === 'hw' ? 'HW' : p.source === 'demo' ? 'DEMO' : 'SIM'}</span></li>`;
  }).join('') || '<li style="background:none;cursor:default"><span class="mut" style="grid-column:1/-1">No probes yet. Deploy one where there is no rain gauge.</span></li>';
  $('#probes').onclick = e => { const li = e.target.closest('li[data-id]'); const p = js.probes.find(x => x.id === li?.dataset.id); if (p) { map.flyTo([p.lat, p.lon], 15, {duration: .7}); if (p.last) showHud(p, p.last, p.history || []); } };
  $('#probeNote').textContent = js.probes.length ? `${js.probes.length} active · fused into model` : 'drone-dropped ground sensors';
  if (S.probeVer !== null && js.version !== S.probeVer) {
    const h = S.h;
    try { S.st = await api('/api/state?' + q()); renderStrip(); renderActions(); setHour(h, true); toast('Model updated with CanSat ground truth'); } catch (e) {}
  }
  S.probeVer = js.version;
}
setInterval(() => pollProbes(false), 1200);

/* ---------- alert preview ---------- */
let alertTexts = {}, alertLang = 'en';
$('#previewBtn').onclick = async () => {
  try { alertTexts = await api('/api/alert_text?' + q({h: S.h})); } catch (e) { return toast(e.message); }
  alertLang = Object.keys(alertTexts)[1] || 'en';
  $('#langs').innerHTML = Object.entries(alertTexts).map(([k, v]) => `<button data-l="${k}">${esc(v.label)}</button>`).join('');
  showLang(); $('#modal').hidden = false;
};
$('#langs').onclick = e => { const b = e.target.closest('button'); if (b) { alertLang = b.dataset.l; showLang(); } };
function showLang() { $('#alertTxt').textContent = alertTexts[alertLang].text; $('#langs').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.l === alertLang)); }
$('#modalClose').onclick = () => { $('#modal').hidden = true; };
$('#modal').onclick = e => { if (e.target.id === 'modal') $('#modal').hidden = true; };
$('#copyAlert').onclick = async () => { try { await navigator.clipboard.writeText(alertTexts[alertLang].text); toast('Copied'); } catch (e) { toast('Copy blocked by the browser'); } };
$('#sendAlert2').onclick = sendAlert;
boot();
})();
