// 與 pipeline/core.py 相同的解碼、水體規則與座標公式；修改時兩邊要一起改。
(function (g) {
  const R = 6378137, D = Math.PI / 180, RANGES = { mndwi: [-1, 1], ndvi: [-1, 1], nir: [0, .5] }, LUT = {};
  for (const k in RANGES) LUT[k] = Float32Array.from({ length: 256 }, (_, v) => (v - 1) / 254 * (RANGES[k][1] - RANGES[k][0]) + RANGES[k][0]);
  // 0 未涵蓋 1 雲 2 地形陰影 3 其他 4 水體像元（未去除細窄溪流）
  function classify(px, th) {
    const n = px.length / 4, out = new Uint8Array(n);
    for (let i = 0, j = 0; i < n; i++, j += 4) out[i] = !px[j] ? px[j + 1] : LUT.mndwi[px[j]] >= th.mndwi_min && LUT.ndvi[px[j + 1]] <= th.ndvi_max && LUT.nir[px[j + 2]] <= th.nir_max ? 4 : 3;
    return out;
  }
  // 湖面：zone 內容得下 3×3 像元的水面，面積達 minPx。與 core.py 的 lakes() 相同
  function lakes(cls, zone, w, h, minPx, wide = 3) {
    const m = new Uint8Array(w * h), core = new Uint8Array(w * h); let body = new Uint8Array(w * h);
    for (let i = 0; i < m.length; i++) m[i] = cls[i] === 4 && zone[i] ? 1 : 0;
    const each = (i, f) => { const x = i % w, y = (i - x) / w; for (let b = -1; b < 2; b++) for (let a = -1; a < 2; a++) { const X = x + a, Y = y + b; f(X >= 0 && Y >= 0 && X < w && Y < h ? Y * w + X : -1); } };
    for (let i = 0; i < m.length; i++) if (m[i]) { let ok = 1; each(i, j => { if (j < 0 || !m[j]) ok = 0; }); core[i] = ok; }
    const deep = new Uint8Array(w * h); if (wide === 5) for (let i = 0; i < m.length; i++) if (core[i]) { let ok = 1; each(i, j => { if (j < 0 || !core[j]) ok = 0; }); deep[i] = ok; }
    body = core;
    for (let t = 0; t < 2; t++) { const n = body.slice(); for (let i = 0; i < m.length; i++) if (body[i]) each(i, j => { if (j >= 0 && m[j]) n[j] = 1; }); body = n; }
    const lab = new Uint8Array(w * h), out = new Uint8Array(w * h);
    for (let s = 0; s < m.length; s++) if (body[s] && !lab[s]) { const q = [s]; lab[s] = 1; for (let k = 0; k < q.length; k++) each(q[k], j => { if (j >= 0 && body[j] && !lab[j]) { lab[j] = 1; q.push(j); } }); if (q.length >= minPx && (wide !== 5 || q.some(i => deep[i]))) for (const i of q) out[i] = 1; }
    return out;
  }
  const toMerc = (lon, lat) => [R * lon * D, R * Math.log(Math.tan(Math.PI / 4 + lat * D / 2))];
  const toLL = (x, y) => [x / R / D, (2 * Math.atan(Math.exp(y / R)) - Math.PI / 2) / D];
  g.MW = { LUT, classify, lakes, toMerc, toLL };
})(typeof window === 'undefined' ? globalThis : window);
