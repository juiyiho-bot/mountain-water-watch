{
const $ = id => document.getElementById(id), H = window.MW, DAY = 864e5;
const el = (t, txt, attr = {}) => { const e = document.createElement(t); if (txt != null) e.textContent = txt; for (const k in attr) k.startsWith('on') ? e.addEventListener(k.slice(2), attr[k]) : e.setAttribute(k, attr[k]); return e; };
const T = d => Date.parse(d + 'T00:00Z'), ha = m => m == null ? '–' : (m / 1e4).toFixed(1) + ' 公頃', iso = t => new Date(t).toISOString().slice(0, 10);
const say = t => { $('msg').textContent = t; }, probe = document.body.appendChild(document.createElement('i')), css = k => { probe.style.color = `var(${k})`; return getComputedStyle(probe).color; }; probe.hidden = true;
const safe = u => /^https:\/\//.test(u || '') ? u : null;
const KIND = { new: '新生水體', expand: '既有水體擴張', channel: '河床水面變動' };
const LAYERS = { cls: ['水體判釋', '湖面與遮蔽'], rgb: ['自然色', 'RGB'], mndwi: ['水體指標', 'MNDWI'], nir: ['近紅外', '反射率'] };
const RAMP = { mndwi: [[-.6, [120, 84, 48]], [0, [238, 232, 214]], [.3, [92, 180, 208]], [.8, [8, 62, 120]]], nir: [[0, [10, 20, 40]], [.2, [120, 130, 120]], [.45, [246, 240, 210]]] };
const rampAt = (k, v) => { const r = RAMP[k]; let i = 1; while (i < r.length - 1 && v > r[i][0]) i++; const t = Math.min(1, Math.max(0, (v - r[i - 1][0]) / (r[i][0] - r[i - 1][0]))); return r[i - 1][1].map((c, j) => c + (r[i][1][j] - c) * t); };
const S = { root: 'data', index: null, scan: null, coast: [], mode: 'map', site: null, a: null, b: null, layer: 'cls', th: null, split: 50, op: 1, view: null, zone: null, series: [], radar: [], cache: new Map(), tiles: new Map(), week: 0, weeks: [], dots: [], log: [], pick: null, timer: 0, custom: false };
const cv = $('cv'), cx = cv.getContext('2d');

// ---- 讀檔 ----
async function bits(url) {
  const r = await fetch(url); if (!r.ok) throw Error(url);
  const bm = await createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  const x = new OffscreenCanvas(bm.width, bm.height).getContext('2d', { willReadFrequently: true }); x.drawImage(bm, 0, 0); return x.getImageData(0, 0, bm.width, bm.height);
}
async function idx(d) { const k = S.site.id + d; if (!S.cache.has(k)) S.cache.set(k, bits(`${S.root}/${S.site.id}/${d}_idx.png`).then(q => q.data)); try { return await S.cache.get(k); } catch (e) { S.cache.delete(k); throw e; } }
const lakeOf = px => H.lakes(H.classify(px, S.th), S.zone, S.site.grid.w, S.site.grid.h, Math.max(1, S.minLake / 100), S.wide);
const isR = d => d?.[0] === 'r', dayOf = d => isR(d) ? d.slice(1, 11) : d, show = d => isR(d) ? dayOf(d) + ' 雷達' : d;
async function radarPicture(d, layer) {
  const g = S.site.grid, c = new OffscreenCanvas(g.w, g.h), x = c.getContext('2d'), base = `${S.root}/${S.site.id}/${d}`;
  const r = await fetch(base + '_vh.jpg'); if (!r.ok) throw Error(d); x.drawImage(await createImageBitmap(await r.blob()), 0, 0, g.w, g.h);
  if (layer === 'cls') { const im = x.getImageData(0, 0, g.w, g.h), w = await bits(base + '_w.png'), q = S.radar.find(z => z.key === d), sure = q.area_m2 != null; for (let i = 0; i < w.data.length; i += 4) if (w.data[i] > 127) im.data.set(sure && S.near[i / 4] ? [0, 168, 224] : [226, 150, 60], i); x.putImageData(im, 0, 0); }
  return c;
}
async function picture(d, layer) {
  if (isR(d)) return radarPicture(d, layer);
  const g = S.site.grid, c = new OffscreenCanvas(g.w, g.h), x = c.getContext('2d');
  const base = layer === 'rgb' || layer === 'cls' ? await bits(`${S.root}/${S.site.id}/${d}_rgb.jpg`) : x.createImageData(g.w, g.h), o = base.data;
  if (layer !== 'rgb') {
    const px = await idx(d);
    if (layer === 'cls') { const k = H.classify(px, S.th), lk = lakeOf(px); for (let i = 0; i < k.length; i++) if (lk[i]) o.set([0, 168, 224], i * 4); else if ((k[i] === 1 || k[i] === 2) && ((i % g.w + (i / g.w | 0)) % 4 < 2)) o.set(k[i] === 2 ? [74, 60, 110] : [200, 205, 210], i * 4); }
    else { const ch = layer === 'mndwi' ? 0 : 2, lut = Array.from({ length: 256 }, (_, v) => rampAt(layer, H.LUT[layer][v])); for (let i = 0; i < px.length; i += 4) if (px[i]) { o.set(lut[px[i + ch]], i); o[i + 3] = 255; } }
  }
  x.putImageData(base, 0, 0); return c;
}
// ---- 湖區 ----
let tick = 0;
async function refresh() {
  if (!S.a) return; const n = ++tick;
  try { const [pa, pb] = await Promise.all([picture(S.a, S.layer), picture(S.b, S.layer)]); if (n !== tick) return; S.pa = pa; S.pb = pb; } catch { say('影像載入失敗，請重新整理再試。'); }
  $('tagA').textContent = show(S.a); $('tagB').textContent = show(S.b); siteKpi(); legend(); siteChart(); paint();
}
const row = d => isR(d) ? S.radar.find(s => s.key === d) : S.series.find(s => s.date === d);
function kpi(rows) { $('kpi').replaceChildren(...rows.map(([t, v]) => { const s = el('span', t); s.prepend(el('b', v)); return s; })); }
function siteKpi() {
  const a = row(S.a), b = row(S.b); if (!a || !b) return; const d = b.area_m2 == null || a.area_m2 == null ? null : b.area_m2 - a.area_m2;
  kpi([['B 期湖面', ha(b.area_m2)], ['較 A 期', d == null ? '–' : (d > 0 ? '+' : '') + ha(d)], ...(isR(S.b) ? [['B 期影像', '雷達'], ['衛星', b.sat]] : [['B 期遮住的湖面', ha(b.hidden_m2)], ['B 期谷底可見', Math.round(b.visible * 100) + '%']])]);
}
const labels = () => { $('o1').textContent = S.th.mndwi_min.toFixed(2); $('o2').textContent = S.th.ndvi_max.toFixed(2); $('o3').textContent = S.th.nir_max.toFixed(2); };
const defaults = () => { const { mndwi_min, ndvi_max, nir_max } = S.index.settings; S.th = { mndwi_min, ndvi_max, nir_max }; $('t1').value = mndwi_min; $('t2').value = ndvi_max; $('t3').value = nir_max; labels(); };
async function recalc() {
  const id = S.site.id, out = []; $('recalc').disabled = true;
  try { for (const [i, s] of S.site.scenes.entries()) { say(`重算中 ${i + 1}／${S.site.scenes.length}`); const lk = lakeOf(await idx(s.date)); if (S.site?.id !== id) return; let n = 0; for (const v of lk) n += v; out.push({ ...s, area_m2: n * 100 }); } S.series = out; S.custom = true; say(''); siteKpi(); siteChart(); }
  catch { say('有影像載入失敗，曲線未更新。'); } finally { $('recalc').disabled = false; }
}
async function openSite(id) {
  stop(); tick++; Object.assign(S, { mode: 'site', a: null, b: null, pa: null, pb: null, edge: null, site: null, series: [], custom: false }); S.cache.clear(); $('pop').hidden = true; $('site').value = id;
  const r = S.index.sites.find(s => s.id === id); mode();
  const f = $('facts'); f.replaceChildren(el('b', r.name), el('br'), document.createTextNode(`${r.area}。${r.note}`)); if (safe(r.source)) f.append(' ', el('a', '資料來源', { href: r.source, target: '_blank', rel: 'noopener' }));
  $('controls').hidden = !r.count; $('tagA').textContent = $('tagB').textContent = '';
  if (!r.count) {
    const [x0, y1] = H.toMerc(r.bbox[0], r.bbox[3]), [x1, y0] = H.toMerc(r.bbox[2], r.bbox[1]); S.site = { ...r, grid: { x0, y0: y1, res: (x1 - x0) / 100, w: 100, h: Math.round((y1 - y0) / (x1 - x0) * 100) }, scenes: [], weeks: [] };
    kpi([['影像', '尚無'], ['位置', r.exact ? '已確認' : '待確認']]); $('legend').hidden = $('swipe').hidden = true; $('attr').textContent = '湖區範圍與座標：公開資料'; bar(); home(); siteChart(); return;
  }
  try { const m = await (await fetch(`${S.root}/${id}/site.json`)).json(), z = await bits(`${S.root}/${id}/zone.png`); if ($('site').value !== id) return;
    S.site = m; S.series = m.scenes; S.radar = m.radar || []; S.minLake = S.index.settings.min_lake_m2; if (r.min_lake_m2) S.minLake = r.min_lake_m2; S.wide = r.min_width_px || 3; S.zone = new Uint8Array(m.grid.w * m.grid.h); for (let i = 0; i < S.zone.length; i++) S.zone[i] = z.data[i * 4] > 127 ? 1 : 0; }
  catch { return say('資料載入失敗，請重新整理再試。'); }
  const g = S.site.grid, c = new OffscreenCanvas(g.w, g.h), x = c.getContext('2d'), im = x.createImageData(g.w, g.h), m = S.zone;
  for (let i = 0; i < m.length; i++) if (m[i] && !(m[i - 1] && m[i + 1] && m[i - g.w] && m[i + g.w])) im.data.set([255, 210, 63, 255], i * 4); x.putImageData(im, 0, 0); S.edge = c;
  const sc = S.site.scenes; for (const k of ['dateA', 'dateB']) { const o = el('optgroup', null, { label: '光學' }), r = el('optgroup', null, { label: '雷達' }); o.append(...sc.map(s => el('option', `${s.date}${s.solid ? '' : '（部分遮蔽）'}`, { value: s.date }))); r.append(...S.radar.map(s => el('option', `${s.date}（${s.orbit.endsWith('a') ? '升軌' : '降軌'}）`, { value: s.key }))); $(k).replaceChildren(o, ...(S.radar.length ? [r] : [])); }
  const good = sc.filter(s => s.solid), pool = good.length ? good : sc, top = pool.reduce((p, q) => q.area_m2 > p.area_m2 ? q : p), i = pool.indexOf(top);
  S.b = top.date; const born = S.site.period?.[0] || '9'; S.a = (pool.filter(s => s.date < born && s.date < top.date).pop() || pool.slice(0, i).reverse().find(s => s.area_m2 < top.area_m2 * .1) || pool[0]).date; $('dateA').value = S.a; $('dateB').value = S.b;
  // 光學確認過的湖面範圍（外擴 80 公尺），與 radar.py 相同，只用來上色
  S.near = new Uint8Array(g.w * g.h); if (S.radar.length) try { const f = await bits(`${S.root}/${id}/foot.png`); for (let i = 0; i < S.near.length; i++) S.near[i] = f.data[i * 4] > 127 ? 1 : 0; } catch {}
  bar(); home();
  let x0 = g.w, x1 = 0, y0 = g.h, y1 = 0, n = 0; for (let i = 0; i < S.near.length; i++) if (S.near[i]) { const X = i % g.w, Y = (i - X) / g.w; n++; x0 = Math.min(x0, X); x1 = Math.max(x1, X); y0 = Math.min(y0, Y); y1 = Math.max(y1, Y); }
  if (n) { const [w, h] = size(); S.view = { x: g.x0 + (x0 + x1) / 2 * g.res, y: g.y0 - (y0 + y1) / 2 * g.res, r: Math.min(S.view.r, Math.max((x1 - x0 + 60) * g.res / w, (y1 - y0 + 60) * g.res / h) * 1.15) }; }   // 先放大到湖區
  await refresh();
}
// ---- 全臺 ----
function sizeAt(o, t) {               // 某一週的狀態：{area, known}；沒有水體回傳 null
  if (o.hist) { const q = o.hist.filter(s => T(s.date) < t + 7 * DAY && T(s.date) > t - 53 * DAY).pop(); return q && q.area_m2 >= o.min_lake_m2 ? { area: q.area_m2 } : null; }
  if (o.period) return T(o.period[0]) < t + 7 * DAY && (!o.period[1] || T(o.period[1]) >= t) ? { area: null } : null;
  if (T(o.first) >= t + 7 * DAY || (!o.active && T(o.last) < t)) return null; const q = o.series.filter(s => T(s[0]) < t + 7 * DAY).pop(); return q ? { area: q[1] } : null;
}
const events = () => S.scan ? S.scan.cells.flatMap(c => c.events).filter(e => ($('fChannel').checked || e.known || !(e.kind === 'channel' || e.brief || e.review)) && (!$('fActive').checked || e.active) && e.peak[1] >= $('fMin').value * 1e4) : [];
const ends = p => p[1] ? `${p[0]} 至 ${p[1]}` : `${p[0]} 起`;
function lists() {
  $('known').replaceChildren(...S.index.sites.map(s => { if (s.id === 'demo') return el('button', '看示範湖區的操作介面（模擬資料）', { class: 'plain', onclick: () => openSite('demo') }); const st = s.status, b = el('button', null, { class: 'lake' + (st && !st.stale && ['new', 'grow'].includes(st.code) ? ' hot' : ''), onclick: () => openSite(s.id) }), t = el('b', s.name); t.append(el('span', st ? st.text : '尚無影像')); b.append(t, el('small', st?.date ? `${st.date}，${ha(st.area_m2)}，${st.by || '光學'}${st.stale ? '（影像已超過 30 天）' : ''}` : s.period ? ends(s.period) : s.area)); return b; }));
  const ev = events().sort((p, q) => (q.active - p.active) || (q.first < p.first ? -1 : 1)); $('oMin').textContent = $('fMin').value + ' 公頃';
  const box = $('events'); box.replaceChildren(); if (!S.scan || !S.scan.cells.length) box.append(el('p', '全臺掃描還沒執行。第一次更新完成後，新出現的水體會列在這裡。', { class: 'hint' })); else if (!ev.length) box.append(el('p', '沒有符合條件的水體。', { class: 'hint' }));
  for (const e of ev.slice(0, 80)) { const b = el('button', null, { class: 'lake' + (e.active && !e.known ? ' hot' : ''), onclick: () => { S.week = Math.max(0, S.weeks.findIndex(w => w + 7 * DAY > T(e.peak[0]))); $('week').value = S.week; const [x, y] = H.toMerc(e.lon, e.lat); S.view = { x, y, r: Math.min(S.view.r, 120) }; island(); card(e, 20, 60); } }), t = el('b', nameOf(e)); t.append(el('span', !e.sure ? '待複驗' : e.active ? '仍有水' : '已消失')); b.append(t, el('small', `${e.first} 首見，最大 ${ha(e.peak[1])}，${e.lat.toFixed(3)}, ${e.lon.toFixed(3)}`)); box.append(b); }
}
const nameOf = e => (S.index.demo ? '模擬：' : '') + (S.index.sites.find(s => s.id === e.known)?.name || (e.review ? '初判：' + e.review : e.brief && e.kind === 'new' ? '短暫水面' : KIND[e.kind]));
function island() {
  const t = S.weeks[S.week]; S.dots = [];
  for (const s of S.index.sites) if (s.id !== 'demo') { const q = sizeAt(s, t); S.dots.push({ o: s, known: true, on: !!q, area: q?.area, p: H.toMerc(...s.point) }); }
  for (const e of events()) if (!e.known) { const q = sizeAt(e, t); if (q) S.dots.push({ o: e, on: true, area: q.area, p: H.toMerc(e.lon, e.lat) }); }
  const w = $('weekTag'); w.replaceChildren(document.createTextNode(iso(t).replace(/-/g, '/')), el('small', '起這一週'));
  const on = S.dots.filter(d => d.on), k = on.filter(d => d.known);
  kpi([[S.index.sites.some(s => s.hist) ? '已知堰塞湖有水' : '公開資料記載中', k.length + ' 處'], ['掃描發現的水體', S.scan?.cells.length ? on.length - k.length + ' 處' : '未掃描']]);
  legend(); islandChart(); paint();
}
function legend() {
  const L = $('legend'); L.hidden = false; L.replaceChildren(); const add = (c, t, o) => { const d = el('div', t), i = el('i', null, o ? { class: 'o' } : {}); i.style.background = c; d.prepend(i); L.append(d); };
  if (S.mode === 'map') { if (S.scan?.cells.some(c => c.pools?.length)) add('#8a9a9e', '水庫與天然湖，已排除', 1); add('#0a7ea8', '已知堰塞湖', 1); add('#d1431a', '掃描發現的水體', 1); L.append(el('div', '圓圈大小為湖面積；空心為當週不存在', { class: 'more' })); $('attr').textContent = '海岸線：Natural Earth' + (S.index.demo ? '' : ' · 底圖：內政部國土測繪中心 · Copernicus Sentinel-2'); return; }
  $('attr').textContent = S.site.id === 'demo' ? '模擬資料，非實際觀測' : 'Copernicus Sentinel-2 · Copernicus GLO-30 · Element 84 Earth Search · 內政部國土測繪中心';
  L.append(el('b', LAYERS[S.layer].join(' ')));
  if (S.layer === 'cls') { add('#00a8e0', '湖面'); if (isR(S.a) || isR(S.b)) add('#e2963c', '雷達疑似水面，光學未確認'); add('#4a3c6e', '地形陰影，看不到'); add('#c8cdd2', '雲，看不到'); }
  else if (S.layer !== 'rgb') { const r = RAMP[S.layer], lo = r[0][0], hi = r[r.length - 1][0], b = el('div', null, { class: 'bar' }), e = el('div', null, { class: 'ends' }); b.style.background = `linear-gradient(90deg,${r.map(s => `rgb(${s[1]}) ${(s[0] - lo) / (hi - lo) * 100}%`)})`; e.append(el('span', '低 ' + lo), el('span', hi + ' 高')); L.append(b, e); }
}
function card(o, sx, sy) {
  const p = $('pop'), x = el('button', '關閉', { onclick: () => { p.hidden = true; } }); p.replaceChildren();
  if (o.series) { p.append(el('b', nameOf(o)), el('div', `${o.lat.toFixed(5)}, ${o.lon.toFixed(5)}`), el('div', `首見 ${o.first}，最近觀測 ${o.seen}`), el('div', `最大 ${ha(o.peak[1])}（${o.peak[0]}），最寬約 ${o.width_m} 公尺`)); if (!o.sure) p.append(el('div', '只看到一次，待下一張清楚影像複驗。'));
    if (o.chips && Object.keys(o.chips).length) { const t = el('div', null, { class: 'two' }); for (const [k, n] of [['before', '之前'], ['after', '之後']]) if (o.chips[k]) { const d = el('div', `${n} ${o[k]}`); d.prepend(el('img', null, { src: `${S.root}/chips/${encodeURIComponent(o.chips[k])}`, alt: `${n}的自然色影像` })); t.append(d); } p.append(t); }
    p.append(el('button', '加入查證紀錄', { onclick: () => { S.log.push({ id: o.id, name: nameOf(o), simulated: !!S.index.demo, lat: o.lat, lon: o.lon, first: o.first, peak_date: o.peak[0], peak_m2: o.peak[1], result: '待查證', note: '' }); save(); showLog(); p.hidden = true; say('已加入查證紀錄。'); } }), x); }
  else p.append(el('b', o.name), el('div', o.area), el('div', o.note), el('button', '開啟湖區', { onclick: () => openSite(o.id) }), x);
  place(p, sx, sy);
}
function place(p, sx, sy) { const [w, h] = size(); p.hidden = false; p.style.left = Math.max(6, Math.min(w - 280, sx + 12)) + 'px'; p.style.top = Math.max(6, Math.min(h - p.offsetHeight - 28, sy + 12)) + 'px'; }
// ---- 地圖 ----
const size = () => [cv.clientWidth, cv.clientHeight], HALF = Math.PI * 6378137;
const toS = (x, y) => { const [w, h] = size(), v = S.view; return [w / 2 + (x - v.x) / v.r, h / 2 - (y - v.y) / v.r]; }, toW = (x, y) => { const [w, h] = size(), v = S.view; return [v.x + (x - w / 2) * v.r, v.y - (y - h / 2) * v.r]; };
function home() {
  const [w, h] = size(); if (S.mode === 'site') { const g = S.site?.grid; if (!g) return; S.view = { x: g.x0 + g.w * g.res / 2, y: g.y0 - g.h * g.res / 2, r: Math.max(g.w * g.res / w, g.h * g.res / h) * 1.02 }; }
  else { const [a, b] = H.toMerc(119.95, 21.85), [c, d] = H.toMerc(122.1, 25.35); S.view = { x: (a + c) / 2, y: (b + d) / 2, r: Math.max((c - a) / w, (d - b) / (h - 40)) }; } paint();
}
function zoom(f, sx, sy) { if (!S.view) return; const [w, h] = size(); sx ??= w / 2; sy ??= h / 2; const p = toW(sx, sy); S.view.r = Math.min(1600, Math.max(.8, S.view.r * f)); const q = toW(sx, sy); S.view.x += p[0] - q[0]; S.view.y += p[1] - q[1]; paint(); }
function tiles(w, h) {
  const z = Math.max(7, Math.min(18, Math.round(Math.log2(2 * HALF / 256 / S.view.r)))), t = 2 * HALF / 2 ** z, [x0, y0] = toW(0, 0), [x1, y1] = toW(w, h);
  for (let X = Math.floor((x0 + HALF) / t); X <= (x1 + HALF) / t; X++) for (let Y = Math.floor((HALF - y0) / t); Y <= (HALF - y1) / t; Y++) { const k = `${z}/${Y}/${X}`; let im = S.tiles.get(k); if (!im) { im = new Image(); im.onload = paint; im.src = `https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/${k}`; S.tiles.set(k, im); if (S.tiles.size > 400) S.tiles.delete(S.tiles.keys().next().value); } if (im.complete && im.naturalWidth) { const [a, b] = toS(X * t - HALF, HALF - Y * t); cx.drawImage(im, a, b, t / S.view.r + .5, t / S.view.r + .5); } }
}
let queued = false; const paint = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; draw(); }); } };
const rad = a => a == null ? 7 : Math.max(5, Math.min(30, 4 + Math.sqrt(a / 1e4) * 2.4));
function draw() {
  const [w, h] = size(), k = devicePixelRatio || 1; if (cv.width !== Math.round(w * k) || cv.height !== Math.round(h * k)) { cv.width = Math.round(w * k); cv.height = Math.round(h * k); }
  cx.setTransform(k, 0, 0, k, 0, 0); cx.clearRect(0, 0, w, h); if (!S.view) return; const real = !S.index.demo;
  if (S.mode === 'map' || !S.a) { cx.fillStyle = css('--land'); for (const r of S.coast) { cx.beginPath(); r.forEach((p, i) => { const [a, b] = toS(...p); i ? cx.lineTo(a, b) : cx.moveTo(a, b); }); cx.closePath(); cx.fill(); } }
  if (real) tiles(w, h);
  if (S.mode === 'map') dots(w, h);
  else if (S.site) {
    const g = S.site.grid, [x, y] = toS(g.x0, g.y0), W = g.w * g.res / S.view.r, Hh = g.h * g.res / S.view.r, sx = w * S.split / 100; cx.imageSmoothingEnabled = false;
    for (const [im, l, r] of [[S.pa, 0, sx], [S.pb, sx, w]]) if (im) { cx.save(); cx.beginPath(); cx.rect(l, 0, r - l, h); cx.clip(); cx.globalAlpha = S.op; cx.drawImage(im, x, y, W, Hh); cx.restore(); }
    if (S.edge && $('showZone').checked) cx.drawImage(S.edge, x, y, W, Hh);
    if (S.a) { cx.fillStyle = '#fff'; cx.fillRect(sx - 1.5, 0, 3, h); }
    else { const [a, b] = toS(...H.toMerc(...S.site.point)); cx.strokeStyle = css('--new'); cx.lineWidth = 2; cx.strokeRect(x, y, W, Hh); cx.beginPath(); cx.arc(a, b, 9, 0, 7); cx.stroke(); cx.fillStyle = css('--ink'); cx.font = '15px sans-serif'; cx.textAlign = 'center'; cx.fillText(S.site.exact ? '官方公布座標' : '搜尋中心（位置待確認）', a, b + 28); cx.fillText('這個湖區還沒有衛星影像', a, b + 50); }
  }
  const lat = H.toLL(S.view.x, S.view.y)[1], gm = S.view.r * Math.cos(lat * Math.PI / 180), len = [100, 200, 500, 1e3, 2e3, 5e3, 1e4, 2e4, 5e4].find(m => m / gm > 60) || 1e5;
  cx.fillStyle = '#fff'; cx.fillRect(12, h - 52, len / gm + 12, 26); cx.fillStyle = '#10292f'; cx.fillRect(18, h - 32, len / gm, 2); cx.font = '13px sans-serif'; cx.textAlign = 'left'; cx.fillText(len < 1000 ? len + ' m' : len / 1000 + ' km', 18, h - 37);
}
function dots(w, h) {
  const lk = css('--lake'), nw = css('--new'), ink = css('--ink'), wide = S.view.r > 180; cx.lineWidth = 2;
  cx.fillStyle = '#8a9a9e'; cx.globalAlpha = .75; for (const c of S.scan?.cells || []) for (const p of c.pools || []) { const [x, y] = toS(...H.toMerc(p.lon, p.lat)); cx.beginPath(); cx.arc(x, y, Math.max(2.5, Math.sqrt(p.area_m2 / Math.PI) / S.view.r * 1.09), 0, 7); cx.fill(); } cx.globalAlpha = 1;
  for (const d of S.dots) { const [x, y] = toS(...d.p), r = rad(d.area); d.x = x; d.y = y; d.r = d.on ? r : 5; const c = d.known ? lk : nw; cx.beginPath(); cx.arc(x, y, d.r, 0, 7); cx.strokeStyle = c; if (d.on) { cx.globalAlpha = .55; cx.fillStyle = c; cx.fill(); cx.globalAlpha = 1; } cx.stroke(); }
  cx.font = '600 14px "Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif'; cx.textBaseline = 'middle';
  for (const side of [-1, 1]) {        // 名稱排到島的兩側，用引線連回，避免互相蓋住
    const col = S.dots.filter(d => d.known && (d.o.point[0] < 120.9 ? -1 : 1) === side).sort((a, b) => a.y - b.y); let last = -99;
    for (const d of col) { const t = d.o.name.replace('堰塞湖', ''), tw = cx.measureText(t).width, ex = toS(...H.toMerc(side > 0 ? 121.72 : 120.1, 23.5))[0], tx = !wide ? d.x + side * (d.r + 8) : side > 0 ? Math.min(ex, w - tw - 60) : Math.max(ex - tw, 10); const ty = Math.max(d.y, last + 24); last = ty; d.lx = side > 0 || wide ? tx : tx - tw; d.ly = ty; d.lw = tw;
      if (wide) { cx.strokeStyle = ink; cx.globalAlpha = .45; cx.lineWidth = 1; cx.beginPath(); cx.moveTo(d.x + side * d.r, d.y); cx.lineTo(side > 0 ? d.lx - 5 : d.lx + tw + 5, ty); cx.stroke(); cx.globalAlpha = 1; }
      cx.textAlign = 'left'; cx.globalAlpha = d.on ? 1 : .62; cx.lineWidth = 4; cx.strokeStyle = css('--sea'); if (wide) cx.strokeText(t, d.lx, ty); cx.fillStyle = ink; cx.fillText(t, d.lx, ty); cx.globalAlpha = 1; } }
  for (const d of S.dots) if (!d.known && S.index.demo) { cx.fillStyle = nw; cx.textAlign = 'right'; cx.fillText('模擬', d.x - d.r - 5, d.y); }
  cx.textBaseline = 'alphabetic';
}
const ptr = new Map(); let moved = 0;
cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); ptr.set(e.pointerId, [e.offsetX, e.offsetY]); if (ptr.size === 1) moved = 0; });
cv.addEventListener('pointermove', e => { const p = ptr.get(e.pointerId); if (!p || !S.view) return; const n = [e.offsetX, e.offsetY], d = [n[0] - p[0], n[1] - p[1]];
  if (ptr.size === 1) { moved += Math.abs(d[0]) + Math.abs(d[1]); S.view.x -= d[0] * S.view.r; S.view.y += d[1] * S.view.r; } else { moved = 99; const o = [...ptr].find(([i]) => i !== e.pointerId)[1], l0 = Math.hypot(p[0] - o[0], p[1] - o[1]), l1 = Math.hypot(n[0] - o[0], n[1] - o[1]); if (l1 > 5) zoom(l0 / l1, o[0], o[1]); }
  ptr.set(e.pointerId, n); if (moved > 5) $('pop').hidden = true; paint(); });
cv.addEventListener('pointerup', e => { ptr.delete(e.pointerId); if (moved < 6 && S.view) tap(e.offsetX, e.offsetY); }); cv.addEventListener('pointercancel', e => ptr.delete(e.pointerId));
cv.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(e.deltaY * .0015), e.offsetX, e.offsetY); $('pop').hidden = true; }, { passive: false });
cv.addEventListener('keydown', e => { const m = { ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key]; if (m && S.view) { S.view.x += m[0] * S.view.r; S.view.y += m[1] * S.view.r; paint(); e.preventDefault(); } if (e.key === '+') zoom(.7); if (e.key === '-') zoom(1.4); });
async function tap(sx, sy) {
  if (S.mode === 'map') { const hit = S.dots.map(d => [d, Math.min(Math.hypot(d.x - sx, d.y - sy) - d.r, d.lx != null && sx > d.lx - 4 && sx < d.lx + d.lw + 4 && Math.abs(sy - d.ly) < 12 ? 0 : 99)]).filter(q => q[1] < 10).sort((a, b) => a[1] - b[1])[0]; hit ? card(hit[0].o, sx, sy) : $('pop').hidden = true; return; }
  const g = S.site?.grid; if (!g || !S.a) return; const [X, Y] = toW(sx, sy), px = Math.floor((X - g.x0) / g.res), py = Math.floor((g.y0 - Y) / g.res), p = $('pop'); if (px < 0 || py < 0 || px >= g.w || py >= g.h) { p.hidden = true; return; }
  if (isR(S.a) || isR(S.b)) { const ll = H.toLL(X, Y); p.replaceChildren(el('b', `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`), el('div', '兩期都選光學影像時，可點選查看指標值。')); return place(p, sx, sy); }
  const i = (py * g.w + px) * 4, v = (await Promise.all([idx(S.a), idx(S.b)])).map(q => q.subarray(i, i + 4)), ll = H.toLL(X, Y), t = el('table'), add = (...c) => { const r = el('tr'); c.forEach((q, j) => r.append(el(j ? 'td' : 'th', q))); t.append(r); };
  add('', S.a, S.b); for (const [n, k, c] of [['MNDWI', 'mndwi', 0], ['NDVI', 'ndvi', 1], ['近紅外', 'nir', 2]]) add(n, ...v.map(q => q[0] ? H.LUT[k][q[c]].toFixed(2) : '–')); add('判釋', ...v.map(q => ['未涵蓋', '雲', '陰影', '非水體', '水體'][H.classify(q, S.th)[0]]));
  p.replaceChildren(el('b', `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`), t); if (!S.zone[i / 4]) p.append(el('div', '在分析範圍外，不計入湖面積')); place(p, sx, sy);
}
// ---- 曲線 ----
const svg = (t, a, x) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in a) e.setAttribute(k, a[k]); if (x != null) e.textContent = x; $('chart').append(e); return e; };
function axisX(t0, t1, w) {
  const X = t => 46 + (t - t0) / (t1 - t0) * (w - 66), m = new Date(t0); m.setUTCDate(1); const step = [1, 2, 3, 6, 12].find(s => (t1 - t0) / 2.63e9 / s * 62 < w) || 12; let px = -99;
  while (m.getUTCMonth() % step) m.setUTCMonth(m.getUTCMonth() + 1);
  for (let i = 0; i < 200 && +m <= t1; i++, m.setUTCMonth(m.getUTCMonth() + step)) { if (+m < t0) continue; const x = X(+m); if (x - px < 56 || x > w - 26) continue; px = x; svg('text', { x, y: 152, 'text-anchor': 'middle' }, (m.getUTCMonth() ? '' : m.getUTCFullYear() + '/') + (m.getUTCMonth() + 1) + '月'); } return X;
}
function siteChart() {
  const s = $('chart'), w = s.clientWidth; s.replaceChildren(); $('chartTitle').textContent = '湖面積（每週一期）'; if (!w || !S.site) return;
  const wk = S.site.weeks, d = S.series; if (!d.length) { $('chartNote').textContent = '尚無影像'; const p = S.site.period; if (!p) return; const X = axisX(S.weeks[0], S.weeks.at(-1) + 7 * DAY, w), a = X(Math.max(S.weeks[0], T(p[0]))), b = p[1] ? X(T(p[1])) : w - 20; svg('rect', { x: a, y: 70, width: Math.max(4, b - a), height: 24, fill: 'var(--lake)', opacity: .5 }); svg('text', { x: Math.min(a, w - 260), y: 60 }, '公開資料記載：' + ends(p)); return; }
  const t0 = T(wk[0].start), t1 = T(wk.at(-1).start) + 7 * DAY, rd = S.radar.filter(q => q.area_m2 != null && T(q.date) >= t0), raw = Math.max(1e4, ...d.map(q => q.area_m2), ...rd.map(q => q.area_m2)) / 1e4, unit = 10 ** Math.floor(Math.log10(raw)), top = [1, 2, 4, 5, 8, 10].map(m => m * unit).find(v => v >= raw * 1.02) || 10 * unit, X = axisX(t0, t1, w), Y = v => 122 - v / 1e4 / top * 96;
  for (const v of [0, top / 2, top]) { svg('line', { class: 'g', x1: 46, x2: w - 14, y1: Y(v * 1e4), y2: Y(v * 1e4) }); svg('text', { x: 40, y: Y(v * 1e4) + 4, 'text-anchor': 'end' }, +v.toFixed(1)); }
  for (const q of wk) if (!q.date) svg('line', { class: 'no', x1: X(T(q.start)), x2: X(T(q.start) + 6 * DAY), y1: 131, y2: 131 });
  let lx = -99; for (const [day, t] of S.site.marks || []) if (T(day) >= t0) { const x = X(T(day)); svg('line', { class: 'mk', x1: x, x2: x, y1: 16, y2: 122 }); if (x - lx > 60) { svg('text', { class: 'mt', x: Math.min(x, w - 60), y: 12, 'text-anchor': 'middle' }, t); lx = x; } }
  for (const [k, c] of [[S.a, 'var(--a)'], [S.b, 'var(--b)']]) if (k) svg('line', { x1: X(T(dayOf(k))), x2: X(T(dayOf(k))), y1: 20, y2: 122, stroke: c, 'stroke-width': 3 });
  svg('path', { class: 'rl', d: rd.map((q, i) => (i && T(q.date) - T(rd[i - 1].date) <= 45 * DAY ? 'L' : 'M') + X(T(q.date)).toFixed(1) + ' ' + Y(q.area_m2).toFixed(1)).join('') });
  for (const q of rd) { const x = X(T(q.date)), y = Y(q.area_m2), p = svg('path', { class: 'rd', d: `M${x - 4} ${y + 3.5}h8l-4-7z` }), t = document.createElementNS('http://www.w3.org/2000/svg', 'title'); t.textContent = `${q.date} 雷達 ${ha(q.area_m2)}`; p.append(t); p.addEventListener('click', () => setDate('b', q.key)); }
  const good = d.filter(q => q.solid); svg('path', { class: 'l', d: good.map((q, i) => (i && T(q.date) - T(good[i - 1].date) <= 45 * DAY ? 'L' : 'M') + X(T(q.date)).toFixed(1) + ' ' + Y(q.area_m2).toFixed(1)).join('') });
  for (const q of d) { svg('circle', { class: 'd' + (q.solid ? '' : ' weak'), cx: X(T(q.date)), cy: Y(q.area_m2), r: 4.5 }); const c = svg('circle', { class: 'hit', cx: X(T(q.date)), cy: Y(q.area_m2), r: 12 }), t = document.createElementNS('http://www.w3.org/2000/svg', 'title'); t.textContent = `${q.date} 湖面 ${ha(q.area_m2)}${q.hidden_m2 ? '，另有約 ' + ha(q.hidden_m2) + ' 可能被遮住' : ''}${q.bad ? '，' + q.bad : ''}${q.conflict ? '；雷達同期約 ' + ha(q.conflict) + '，光學可能漏判' : ''}`; c.append(t); c.addEventListener('click', () => setDate('b', q.date)); }
  $('chartNote').textContent = S.custom ? '依目前門檻重算（公頃）' : '公頃。藍點：光學（空心為部分遮蔽）；橘三角：雷達；底部灰線：沒有光學影像的週';
}
function islandChart() {
  const s = $('chart'), w = s.clientWidth; s.replaceChildren(); $('chartTitle').textContent = '每週存在的水體數'; if (!w) return; const W = S.weeks, t0 = W[0], t1 = W.at(-1) + 7 * DAY, X = axisX(t0, t1, w), ev = events().filter(e => !e.known), si = S.index.sites.filter(q => q.id !== 'demo');
  const n = W.map(t => [si.filter(o => sizeAt(o, t)).length, ev.filter(o => sizeAt(o, t)).length]), raw = Math.max(4, ...n.map(q => q[0] + q[1])), top = Math.ceil(raw / 2) * 2, Y = v => 128 - v / top * 112, bw = Math.max(1, X(W[1]) - X(W[0]) - 1);
  for (const v of [0, top / 2, top]) { svg('line', { class: 'g', x1: 46, x2: w - 14, y1: Y(v), y2: Y(v) }); svg('text', { x: 40, y: Y(v) + 4, 'text-anchor': 'end' }, v); }
  W.forEach((t, i) => { const [a, b] = n[i], op = i === S.week ? 1 : .5; if (a) svg('rect', { x: X(t), y: Y(a), width: bw, height: Y(0) - Y(a), fill: 'var(--lake)', opacity: op }); if (b) svg('rect', { x: X(t), y: Y(a + b), width: bw, height: Y(0) - Y(b), fill: 'var(--new)', opacity: op }); const c = svg('rect', { class: 'hit', x: X(t), y: 10, width: bw + 1, height: 118 }); c.addEventListener('click', () => { stop(); S.week = i; $('week').value = i; island(); }); });
  const x = X(W[S.week]) + bw / 2; svg('line', { x1: x, x2: x, y1: 8, y2: 128, stroke: 'var(--ink)', 'stroke-width': 1.5 }); $('chartNote').textContent = si.some(q => q.hist) ? '藍：已知堰塞湖；橘：掃描發現' : '藍：已知堰塞湖，依公開資料的起訖日';
}
// ---- 查證紀錄 ----
const KEY = 'mountain-water-log', save = () => { try { localStorage.setItem(KEY, JSON.stringify(S.log)); } catch {} };
function showLog() {
  $('nLog').textContent = S.log.length; $('expGeo').disabled = $('expCsv').disabled = !S.log.length; const box = $('logBox'); box.replaceChildren(); if (!S.log.length) box.append(el('p', '還沒有紀錄。點選地圖上掃描發現的水體即可加入。'));
  for (const q of S.log) { const d = el('div', null, { class: 'item' }), s = el('select', null, { 'aria-label': '查證結果' }); for (const o of ['待查證', '堰塞湖', '河道深潭或擺動', '水庫或人工水池', '陰影誤判', '雲或雪誤判', '其他']) s.append(el('option', o)); s.value = q.result; s.onchange = () => { q.result = s.value; save(); }; const n = el('input', null, { placeholder: '備註', 'aria-label': '備註', maxlength: 300 }); n.value = q.note; n.oninput = () => { q.note = n.value; save(); };
    d.append(el('b', q.name), el('div', `${q.first} 首見，最大 ${ha(q.peak_m2)}`), el('div', `${q.lat}, ${q.lon}`), s, n, el('button', '移除', { class: 'plain', onclick: () => { S.log = S.log.filter(z => z !== q); save(); showLog(); } })); box.append(d); }
}
async function give(name, text, type) { try { if (window.claude?.use) { const d = await window.claude.use('downloads'); if (!d) return say('這個檢視環境不能存檔。'); await d.save({ filename: name, data: new Blob([text], { type }) }); return; } const a = el('a', null, { href: URL.createObjectURL(new Blob([text], { type })), download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); } catch { say('沒有存檔。'); } }
$('expGeo').onclick = () => give('mountain-water.geojson', JSON.stringify({ type: 'FeatureCollection', features: S.log.map(({ lat, lon, ...p }) => ({ type: 'Feature', properties: p, geometry: { type: 'Point', coordinates: [lon, lat] } })) }, null, 1), 'application/geo+json');
$('expCsv').onclick = () => { const k = Object.keys(S.log[0]), f = v => { v = String(v ?? ''); if (/^[=+@\t\r-]/.test(v) && isNaN(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"'; }; give('mountain-water.csv', '\ufeff' + [k.join(), ...S.log.map(q => k.map(c => f(q[c])).join())].join('\r\n'), 'text/csv'); };
// ---- 綁定 ----
function mode() { const m = S.mode === 'map'; $('sideMap').hidden = !m; $('sideSite').hidden = m; $('play').hidden = !m; $('swipe').hidden = m; if (!m) $('weekTag').replaceChildren(); else $('tagA').textContent = $('tagB').textContent = ''; }
function bar() { const b = $('bar'), d = S.index.demo; b.hidden = !d; if (d) b.textContent = S.mode === 'site' && S.site?.id === 'demo' ? '模擬示範資料：這個湖區的影像與數值都是電腦產生的，不是實際觀測。' : S.mode === 'site' ? '這個湖區還沒有衛星影像，部署並完成首次更新後才會出現。' : '預覽版：已知堰塞湖的位置與日期來自公開資料；標「模擬」的水體是電腦產生的，衛星掃描尚未執行。'; }
function openMap() { stop(); tick++; S.mode = 'map'; S.site = S.a = S.b = null; $('site').value = ''; $('pop').hidden = true; mode(); bar(); lists(); home(); island(); }
const stop = () => { clearInterval(S.timer); S.timer = 0; $('run').textContent = '播放'; };
$('run').onclick = () => { if (S.timer) return stop(); if (S.week >= S.weeks.length - 1) S.week = 0; $('run').textContent = '暫停'; S.timer = setInterval(() => { if (S.week >= S.weeks.length - 1) return stop(); S.week++; $('week').value = S.week; island(); }, 130); };
$('week').oninput = e => { stop(); S.week = +e.target.value; $('pop').hidden = true; island(); };
function setDate(k, d) { S[k] = d; $(k === 'a' ? 'dateA' : 'dateB').value = d; $('pop').hidden = true; refresh(); }
for (const b of document.querySelectorAll('[data-tab]')) b.onclick = () => { for (const q of document.querySelectorAll('[data-tab]')) { q.setAttribute('aria-selected', q === b); $('tab-' + q.dataset.tab).hidden = q !== b; } };
for (const [k, [t, s]] of Object.entries(LAYERS)) { const b = el('button', t, { 'aria-pressed': k === S.layer, onclick: () => { S.layer = k; for (const q of $('layers').children) q.setAttribute('aria-pressed', q === b); refresh(); } }); b.append(el('small', s)); $('layers').append(b); }
$('site').onchange = e => e.target.value ? openSite(e.target.value) : openMap(); $('back').onclick = openMap;
$('dateA').onchange = e => setDate('a', e.target.value); $('dateB').onchange = e => setDate('b', e.target.value); $('swap').onclick = () => { const t = S.a; S.a = S.b; $('dateA').value = S.a; setDate('b', t); };
$('swipe').oninput = e => { S.split = +e.target.value; paint(); }; $('opacity').oninput = e => { S.op = e.target.value / 100; $('oOp').textContent = e.target.value + '%'; paint(); }; $('showZone').onchange = paint;
for (const [i, k] of [['t1', 'mndwi_min'], ['t2', 'ndvi_max'], ['t3', 'nir_max']]) { $(i).oninput = e => { S.th[k] = +e.target.value; labels(); }; $(i).onchange = () => refresh(); }
$('recalc').onclick = recalc; $('reset').onclick = () => { defaults(); S.series = S.site.scenes; S.custom = false; refresh(); };
for (const i of ['fActive', 'fChannel', 'fMin']) $(i).oninput = () => { lists(); island(); };
$('zin').onclick = () => zoom(.6); $('zout').onclick = () => zoom(1.6); $('home').onclick = home; $('openInfo').onclick = () => $('info').showModal(); $('closeInfo').onclick = () => $('info').close();
let wasW = 0; const ro = new ResizeObserver(() => { const w = cv.clientWidth; if (!S.index) return; if (w !== wasW) { wasW = w; if (S.view) home(); } S.mode === 'map' ? islandChart() : siteChart(); paint(); }); ro.observe($('map')); new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
(async () => {
  const get = async u => { const r = await fetch(u, { cache: 'no-cache' }); if (!r.ok) throw Error(u); return r.json(); };
  try { S.index = await get('data/index.json'); if (!S.index.sites.some(s => s.count) || location.search === '?demo') throw 0; } catch { S.root = 'demo-data'; try { S.index = await get('demo-data/index.json'); } catch { return say('資料載入失敗，請重新整理再試。'); } }
  [S.coast, S.scan] = await Promise.all([get('taiwan.json').then(c => c.map(r => r.map(p => H.toMerc(...p)))).catch(() => []), get(S.root + '/scan.json').catch(() => null)]);
  await Promise.all(S.index.sites.filter(s => s.count && s.id !== 'demo').map(async s => { try { const m = await get(`${S.root}/${s.id}/site.json`), r = (m.radar || []).filter(q => q.area_m2 != null && !(s.period?.[1] && q.date > s.period[1])); s.hist = [...m.scenes.filter(q => q.solid), ...r].sort((a, b) => a.date < b.date ? -1 : 1); } catch {} }));
  const end = Date.parse(S.index.generated), first = new Date(end - 1096 * DAY); first.setUTCHours(0, 0, 0, 0); first.setUTCDate(first.getUTCDate() - (first.getUTCDay() + 6) % 7); for (let t = +first; t <= end; t += 7 * DAY) S.weeks.push(t); $('week').max = S.weeks.length - 1; S.week = S.weeks.length - 1; $('week').value = S.week;
  $('site').append(el('option', '全臺地圖', { value: '' }), ...S.index.sites.map(s => el('option', s.name, { value: s.id })));
  for (const s of S.index.sites) if (s.id !== 'demo') { const d = el('div'); d.append(el('b', s.name), ` ${s.exact ? '官方通報座標' : '大致位置，待影像確認'}　`); if (safe(s.source)) d.append(el('a', '來源', { href: s.source, target: '_blank', rel: 'noopener' })); $('siteTable').append(d); }
  try { S.log = JSON.parse(localStorage.getItem(KEY)) || []; } catch {} defaults(); showLog(); openMap();
})();
}
