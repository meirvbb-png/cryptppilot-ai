"use strict";
// Monte Carlo "playbook": 10,000 possible futures from a strategy's real out-of-sample trades.
// returns = per-trade P&L as a fraction of equity (1% risk per trade), already net of Bybit fees.
const MC = {
  simulate(returns, nTrades, mode = "bootstrap", nPaths = 10000, seed = 7) {
    let s = seed >>> 0; const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
    const R = Float64Array.from(returns), m = R.length;
    const N = mode === "shuffle" ? m : nTrades;
    const paths = new Float32Array(nPaths * (N + 1));
    const final = new Float64Array(nPaths), mdd = new Float64Array(nPaths), streak = new Int32Array(nPaths);
    const idx = new Int32Array(m);
    for (let p = 0; p < nPaths; p++) {
      if (mode === "shuffle") { for (let i = 0; i < m; i++) idx[i] = i; for (let i = m - 1; i > 0; i--) { const j = (rnd() * (i + 1)) | 0; const t = idx[i]; idx[i] = idx[j]; idx[j] = t; } }
      let eq = 1, peak = 1, dd = 0, run = 0, worst = 0; const o = p * (N + 1); paths[o] = 1;
      for (let t = 0; t < N; t++) {
        let r = mode === "shuffle" ? R[idx[t]] : R[(rnd() * m) | 0];
        if (mode === "noise") r -= rnd() * 0.002;                 // extra 0-0.2% execution cost per trade
        eq *= 1 + r; if (eq > peak) peak = eq; const d = 1 - eq / peak; if (d > dd) dd = d;
        if (r < 0) { run++; if (run > worst) worst = run; } else run = 0;
        paths[o + t + 1] = eq;
      }
      final[p] = eq - 1; mdd[p] = dd; streak[p] = worst;
    }
    const pct = (arr, q) => { const a = Float64Array.from(arr).sort(); return a[Math.min(a.length - 1, Math.floor(q * a.length))]; };
    const bands = { p5: [], p25: [], p50: [], p75: [], p95: [] }, col = new Float64Array(nPaths);
    const step = Math.max(1, Math.floor(N / 120));
    for (let t = 0; t <= N; t += step) {
      for (let p = 0; p < nPaths; p++) col[p] = paths[p * (N + 1) + t];
      col.sort(); const q = f => col[Math.min(nPaths - 1, Math.floor(f * nPaths))];
      bands.p5.push([t, q(.05)]); bands.p25.push([t, q(.25)]); bands.p50.push([t, q(.5)]); bands.p75.push([t, q(.75)]); bands.p95.push([t, q(.95)]);
    }
    const sample = []; for (let k = 0; k < 40; k++) { const p = (k * 251) % nPaths, a = []; for (let t = 0; t <= N; t += step) a.push([t, paths[p * (N + 1) + t]]); sample.push(a); }
    return { N, nPaths, bands, sample, final, mdd, streak,
      positive: final.filter(x => x > 0).length / nPaths, ruin25: mdd.filter(x => x >= 0.25).length / nPaths,
      f5: pct(final, .05), f50: pct(final, .5), f95: pct(final, .95), dd50: pct(mdd, .5), dd95: pct(mdd, .95), st95: pct(streak, .95) };
  },

  canvas(el) {
    const dpr = window.devicePixelRatio || 1, w = el.clientWidth, h = el.clientHeight;
    el.width = w * dpr; el.height = h * dpr; el.dir = "ltr"; const c = el.getContext("2d"); c.scale(dpr, dpr); c.direction = "ltr"; return [c, w, h];
  },

  fan(el, sim, actual) {
    const [c, w, h] = MC.canvas(el), pad = 26;
    let lo = Infinity, hi = -Infinity;
    for (const k of ["p5", "p95"]) for (const [, v] of sim.bands[k]) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    if (actual) for (const v of actual) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    lo = Math.min(lo, 0.98); hi = Math.max(hi, 1.02);
    const X = t => pad + (w - pad - 6) * t / sim.N, Y = v => 8 + (h - 30) * (1 - (v - lo) / (hi - lo));
    MC.grid(c, w, h, pad);
    c.strokeStyle = "rgba(148,163,184,.25)"; c.setLineDash([4, 4]); c.beginPath(); c.moveTo(pad, Y(1)); c.lineTo(w - 6, Y(1)); c.stroke(); c.setLineDash([]);
    for (const p of sim.sample) { c.strokeStyle = p[p.length - 1][1] >= 1 ? "rgba(34,197,94,.10)" : "rgba(239,68,68,.10)"; c.beginPath(); p.forEach(([t, v], i) => i ? c.lineTo(X(t), Y(v)) : c.moveTo(X(t), Y(v))); c.stroke(); }
    const band = (a, b, col) => { c.fillStyle = col; c.beginPath(); a.forEach(([t, v], i) => i ? c.lineTo(X(t), Y(v)) : c.moveTo(X(t), Y(v))); [...b].reverse().forEach(([t, v]) => c.lineTo(X(t), Y(v))); c.fill(); };
    band(sim.bands.p95, sim.bands.p5, "rgba(59,130,246,.13)"); band(sim.bands.p75, sim.bands.p25, "rgba(59,130,246,.25)");
    const line = (a, col, wd) => { c.strokeStyle = col; c.lineWidth = wd; c.shadowColor = col; c.shadowBlur = 8; c.beginPath(); a.forEach(([t, v], i) => i ? c.lineTo(X(t), Y(v)) : c.moveTo(X(t), Y(v))); c.stroke(); c.shadowBlur = 0; c.lineWidth = 1; };
    line(sim.bands.p50, "#60a5fa", 2); line(sim.bands.p95, "rgba(34,197,94,.8)", 1); line(sim.bands.p5, "rgba(239,68,68,.8)", 1);
    if (actual) line(actual.map((v, i) => [i * sim.N / (actual.length - 1), v]), "#ff8a1f", 2);
    c.fillStyle = "#8a98ad"; c.font = "10px ui-monospace,monospace";
    c.fillText(((hi - 1) * 100).toFixed(0) + "%", 2, 14); c.fillText(((lo - 1) * 100).toFixed(0) + "%", 2, h - 22); c.fillText(sim.N + " עסקאות", w - 64, h - 6);
  },

  hist(el, vals, color, bins = 28, fmt = v => v, marks = []) {
    const [c, w, h] = MC.canvas(el), pad = 6; let lo = Infinity, hi = -Infinity;
    for (const v of vals) { if (v < lo) lo = v; if (v > hi) hi = v; } if (hi === lo) hi = lo + 1;
    const cnt = new Array(bins).fill(0); for (const v of vals) cnt[Math.min(bins - 1, Math.floor((v - lo) / (hi - lo) * bins))]++;
    const mx = Math.max(...cnt), bw = (w - 2 * pad) / bins; MC.grid(c, w, h, pad);
    cnt.forEach((n, i) => { const bh = (h - 22) * n / mx; c.fillStyle = color; c.shadowColor = color; c.shadowBlur = 6; c.fillRect(pad + i * bw + 1, h - 16 - bh, bw - 2, bh); });
    c.shadowBlur = 0;
    for (const [v, lab, col] of marks) { const x = pad + (w - 2 * pad) * (v - lo) / (hi - lo); c.strokeStyle = col; c.setLineDash([3, 3]); c.beginPath(); c.moveTo(x, 4); c.lineTo(x, h - 16); c.stroke(); c.setLineDash([]); c.fillStyle = col; c.font = "10px ui-monospace,monospace"; c.fillText(lab, Math.min(w - 60, x + 3), 12); }
    c.fillStyle = "#8a98ad"; c.font = "10px ui-monospace,monospace"; c.fillText(fmt(lo), pad, h - 3); const t = fmt(hi); c.fillText(t, w - pad - c.measureText(t).width, h - 3);
  },

  gauge(el, frac, color) {
    const [c, w, h] = MC.canvas(el), cx = w / 2, cy = h - 10, r = Math.min(w / 2 - 8, h - 18);
    c.lineWidth = 10; c.lineCap = "round"; c.strokeStyle = "#1e293b"; c.beginPath(); c.arc(cx, cy, r, Math.PI, 2 * Math.PI); c.stroke();
    c.strokeStyle = color; c.shadowColor = color; c.shadowBlur = 12; c.beginPath(); c.arc(cx, cy, r, Math.PI, Math.PI + Math.PI * Math.max(0.005, Math.min(1, frac))); c.stroke(); c.shadowBlur = 0;
    c.fillStyle = "#e6edf6"; c.font = "bold 18px ui-monospace,monospace"; const t = (frac * 100).toFixed(1) + "%"; c.fillText(t, cx - c.measureText(t).width / 2, cy - 6);
  },

  grid(c, w, h, pad) {
    c.strokeStyle = "rgba(59,130,246,.07)"; c.lineWidth = 1;
    for (let x = pad; x < w; x += 24) { c.beginPath(); c.moveTo(x, 0); c.lineTo(x, h); c.stroke(); }
    for (let y = 0; y < h; y += 24) { c.beginPath(); c.moveTo(0, y); c.lineTo(w, y); c.stroke(); }
  },
};
