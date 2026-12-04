/* CoinPilot v12 (full-screen chart): "what the agents see" — the SMC structure the structure / levels analysts
   trade from (BOS / CHoCH, order blocks, fair-value gaps, support / resistance, resting liquidity) — and markers
   for every past trade and scanner signal on this coin. Loaded before viewer.js, which calls these from vDraw. */
"use strict";

const VLAY = (() => { try { return Object.assign({ smc: true, hist: true }, JSON.parse(localStorage.getItem("cp_vlay") || "{}")); } catch (e) { return { smc: true, hist: true }; } })();
function vLay(k) {
  VLAY[k] = !VLAY[k]; try { localStorage.setItem("cp_vlay", JSON.stringify(VLAY)); } catch (e) {}
  document.querySelectorAll("#cvlay button[data-l]").forEach(b => b.classList.toggle("on", !!VLAY[b.dataset.l]));
  if (window.vDraw) vDraw();
}

/* ---------- structure detection (same ideas as the SMC structure + levels analysts) ---------- */
const _smcCache = new WeakMap();
function smcCalc(K) {
  const hit = _smcCache.get(K); if (hit && hit.n === K.length && hit.last === K[K.length - 1][4]) return hit;
  const n = K.length, PV = 3, O = K.map(k => k[1]), H = K.map(k => k[2]), Lo = K.map(k => k[3]), C = K.map(k => k[4]);
  const atr = new Array(n).fill(0); let a = 0;
  for (let i = 1; i < n; i++) { const tr = Math.max(H[i] - Lo[i], Math.abs(H[i] - C[i - 1]), Math.abs(Lo[i] - C[i - 1])); a = i < 15 ? (a * (i - 1) + tr) / i : a + (tr - a) / 14; atr[i] = a; }
  const sw = [];
  for (let i = PV; i < n - PV; i++) {
    let hi = true, lo = true;
    for (let j = i - PV; j <= i + PV; j++) { if (j === i) continue; if (H[j] >= H[i]) hi = false; if (Lo[j] <= Lo[i]) lo = false; }
    if (hi) sw.push({ i, p: H[i], hi: true }); if (lo) sw.push({ i, p: Lo[i], hi: false });
  }
  const ev = [], obs = [];
  let lastH = null, lastL = null, trend = 0, si = 0;
  for (let i = 0; i < n; i++) {
    while (si < sw.length && sw[si].i + PV <= i) { const s = sw[si++]; if (s.hi) lastH = Object.assign({}, s); else lastL = Object.assign({}, s); }
    if (lastH && !lastH.done && C[i] > lastH.p) {
      ev.push({ t: trend < 0 ? "CHoCH" : "BOS", d: 1, a: lastH.i, b: i, p: lastH.p }); lastH.done = true; trend = 1;
      for (let j = i - 1; j >= Math.max(0, (lastL ? lastL.i : lastH.i) - 1); j--) if (C[j] < O[j]) { obs.push({ d: 1, i: j, top: H[j], bot: Lo[j], end: null }); break; }
    }
    if (lastL && !lastL.done && C[i] < lastL.p) {
      ev.push({ t: trend > 0 ? "CHoCH" : "BOS", d: -1, a: lastL.i, b: i, p: lastL.p }); lastL.done = true; trend = -1;
      for (let j = i - 1; j >= Math.max(0, (lastH ? lastH.i : lastL.i) - 1); j--) if (C[j] > O[j]) { obs.push({ d: -1, i: j, top: H[j], bot: Lo[j], end: null }); break; }
    }
  }
  obs.forEach(o => { for (let i = o.i + 2; i < n; i++) if ((o.d > 0 && C[i] < o.bot) || (o.d < 0 && C[i] > o.top)) { o.end = i; break; } });
  const fvg = [];
  for (let i = 2; i < n; i++) {
    if (Lo[i] > H[i - 2] && Lo[i] - H[i - 2] > 0.35 * atr[i]) fvg.push({ d: 1, i: i - 1, top: Lo[i], bot: H[i - 2], end: null });
    if (H[i] < Lo[i - 2] && Lo[i - 2] - H[i] > 0.35 * atr[i]) fvg.push({ d: -1, i: i - 1, top: Lo[i - 2], bot: H[i], end: null });
  }
  fvg.forEach(g => { for (let i = g.i + 2; i < n; i++) if ((g.d > 0 && Lo[i] <= g.bot) || (g.d < 0 && H[i] >= g.top)) { g.end = i; break; } });
  const merge = arr => { const out = []; arr.forEach(z => { const o = out.find(q => q.d === z.d && z.bot <= q.top && z.top >= q.bot); if (o) { o.top = Math.max(o.top, z.top); o.bot = Math.min(o.bot, z.bot); o.i = Math.min(o.i, z.i); } else out.push(Object.assign({}, z)); }); return out; };
  // support / resistance: swing prices that the market keeps coming back to
  const A = atr[n - 1] || (C[n - 1] * 0.01), px = C[n - 1], cl = [];
  sw.forEach(s => { const c = cl.find(z => Math.abs(z.p - s.p) < 0.5 * A); if (c) { c.p = (c.p * c.n + s.p) / (c.n + 1); c.n++; c.last = Math.max(c.last, s.i); } else cl.push({ p: s.p, n: 1, last: s.i }); });
  const strong = cl.filter(c => c.n >= 2);
  const levels = strong.filter(c => c.p > px).sort((x, y) => x.p - y.p).slice(0, 2).map(c => Object.assign(c, { r: true }))
    .concat(strong.filter(c => c.p <= px).sort((x, y) => y.p - x.p).slice(0, 2).map(c => Object.assign(c, { r: false })));
  // resting liquidity: equal highs / lows nobody has taken out yet
  const liq = [];
  [true, false].forEach(hi => {
    const ss = sw.filter(s => s.hi === hi);
    for (let k = 1; k < ss.length; k++) {
      const s1 = ss[k - 1], s2 = ss[k];
      if (Math.abs(s1.p - s2.p) > 0.15 * A) continue;
      const lvl = hi ? Math.max(s1.p, s2.p) : Math.min(s1.p, s2.p); let swept = null;
      for (let i = s2.i + 1; i < n; i++) if ((hi && H[i] > lvl) || (!hi && Lo[i] < lvl)) { swept = i; break; }
      liq.push({ hi, a: s1.i, b: s2.i, p: lvl, swept });
    }
  });
  const R = { n, last: K[n - 1][4], sw, ev: ev.slice(-10), obs: merge(obs.filter(o => o.end == null && o.d > 0).slice(-2).concat(obs.filter(o => o.end == null && o.d < 0).slice(-2))),
    fvg: merge(fvg.filter(g => g.end == null)).slice(-4), levels, liq: liq.filter(l => l.swept == null).slice(-2), trend };
  _smcCache.set(K, R);
  return R;
}

function smcDraw(x, K, S0, S1, X, Y, x1, cw) {
  if (!VLAY.smc || K.length < 30) return;
  const R = smcCalc(K), XR = i => Math.min(x1, X(i) + cw / 2);
  x.save(); x.font = "bold 9.5px -apple-system,sans-serif"; x.textBaseline = "middle";
  const box = (i, end, top, bot, fill, stroke, label) => {
    if (end != null && end < S0) return;
    const l = Math.max(0, X(i) - cw / 2), r = end == null ? x1 : XR(end); if (r < 0) return;
    x.fillStyle = fill; x.fillRect(l, Y(top), r - l, Y(bot) - Y(top));
    x.strokeStyle = stroke; x.lineWidth = 1; x.strokeRect(l, Y(top), r - l, Y(bot) - Y(top));
    x.fillStyle = stroke; x.textAlign = "right"; x.fillText(label, r - 4, (Y(top) + Y(bot)) / 2);
  };
  R.fvg.forEach(g => box(g.i, g.end, g.top, g.bot, g.d > 0 ? "#08998112" : "#f2364512", g.d > 0 ? "#08998188" : "#f2364588", "FVG"));
  R.obs.forEach(o => box(o.i, o.end, o.top, o.bot, o.d > 0 ? "#2962ff1c" : "#ff98001f", o.d > 0 ? "#2962ff" : "#ff9800", o.d > 0 ? "Bull OB" : "Bear OB"));
  R.levels.forEach(c => {
    const yy = Y(c.p); x.strokeStyle = c.r ? "#f2364599" : "#08998199"; x.lineWidth = Math.min(3, 0.8 + c.n * 0.35); x.setLineDash([]);
    x.beginPath(); x.moveTo(0, yy); x.lineTo(x1, yy); x.stroke();
    x.fillStyle = c.r ? "#f23645" : "#089981"; x.textAlign = "left"; x.fillText(`${c.r ? "R" : "S"} ×${c.n}`, 4, yy - 7);
  });
  R.liq.forEach(l => {
    if (l.b < S0 - 400) return;
    const yy = Y(l.p); x.strokeStyle = "#9c27b0"; x.lineWidth = 1; x.setLineDash([2, 3]);
    x.beginPath(); x.moveTo(Math.max(0, X(l.a)), yy); x.lineTo(x1, yy); x.stroke(); x.setLineDash([]);
    x.fillStyle = "#9c27b0"; x.textAlign = "right"; x.fillText(`$$$ ${l.hi ? "EQH" : "EQL"} liquidity`, x1 - 4, yy + (l.hi ? -7 : 7));
  });
  R.ev.forEach(e => {
    if (e.b < S0 || e.a > S1) return;
    const col = e.d > 0 ? "#089981" : "#f23645", yy = Y(e.p), xa = X(e.a), xb = X(e.b);
    x.strokeStyle = col; x.lineWidth = 1; x.setLineDash([4, 3]); x.beginPath(); x.moveTo(xa, yy); x.lineTo(xb, yy); x.stroke(); x.setLineDash([]);
    x.fillStyle = col; x.textAlign = "center"; x.fillText(e.t, (xa + xb) / 2, yy + (e.d > 0 ? -7 : 7));
  });
  x.restore();
}
function smcLegend() {
  if (!VLAY.smc || typeof V === "undefined" || V.K.length < 30) return "";
  const R = smcCalc(V.K), last = R.ev[R.ev.length - 1];
  return `${R.trend > 0 ? "▲ Bullish structure" : R.trend < 0 ? "▼ Bearish structure" : "Structure: range"}${last ? ` · last ${last.t} ${last.d > 0 ? "up" : "down"}` : ""} · ${R.obs.length} OB · ${R.fvg.length} FVG · ${R.liq.length} liquidity pools`;
}

/* ---------- past trades + scanner signals ---------- */
function histDraw(x, K, sec, S0, S1, X, Y, x1) {
  if (!VLAY.hist || typeof V === "undefined") return;
  const at = ts => Math.floor(tsIndex(K, ts, sec) + 1e-6);
  x.save(); x.font = "bold 9.5px -apple-system,sans-serif"; x.textBaseline = "middle"; x.textAlign = "center";
  (V.hist || []).forEach(t => {
    const i = at(t.ts), j = at(t.exit_ts); if (j < S0 || i > S1 || !t.exit_px) return;
    const mine = t.opened_by === "you", win = t.pnl >= 0, col = win ? "#089981" : "#f23645";
    const xa = X(i), xb = X(j), ya = Y(t.entry), yb = Y(t.exit_px);
    x.strokeStyle = col + (mine ? "" : "99"); x.lineWidth = mine ? 1.6 : 1; x.setLineDash([3, 3]);
    x.beginPath(); x.moveTo(xa, ya); x.lineTo(xb, yb); x.stroke(); x.setLineDash([]);
    // entry arrow: ▲ long (blue) / ▼ short (red); hollow for the agents
    const up = t.side > 0, ac = up ? "#2962ff" : "#f23645", s = mine ? 6 : 5;
    x.beginPath();
    if (up) { x.moveTo(xa, ya - 1); x.lineTo(xa - s, ya + s * 1.6); x.lineTo(xa + s, ya + s * 1.6); }
    else { x.moveTo(xa, ya + 1); x.lineTo(xa - s, ya - s * 1.6); x.lineTo(xa + s, ya - s * 1.6); }
    x.closePath(); if (mine) { x.fillStyle = ac; x.fill(); } else { x.strokeStyle = ac; x.lineWidth = 1.4; x.stroke(); }
    // exit: dot + P&L
    x.fillStyle = col; x.beginPath(); x.arc(xb, yb, mine ? 3.5 : 2.8, 0, 7); x.fill();
    const lab = `${mine ? "YOU " : ""}${win ? "+" : "-"}$${Math.abs(t.pnl).toFixed(2)}`, tw = x.measureText(lab).width + 8, ly = yb + (up === win ? -12 : 12);
    x.fillStyle = mine ? col : "#ffffffdd"; x.fillRect(Math.min(x1 - tw, xb - tw / 2), ly - 7, tw, 14);
    x.fillStyle = mine ? "#fff" : col; x.fillText(lab, Math.min(x1 - tw / 2, xb), ly);
  });
  (V.sigs || []).forEach(sg => {
    const i = at(sg.ts); if (i < S0 || i > S1) return;
    const xx = X(i), yy = Y(sg.entry), c = "#e91e63";
    x.fillStyle = c; x.beginPath(); x.moveTo(xx, yy - 6); x.lineTo(xx + 6, yy); x.lineTo(xx, yy + 6); x.lineTo(xx - 6, yy); x.closePath(); x.fill();
    x.fillStyle = "#fff"; x.font = "bold 8px sans-serif"; x.fillText(sg.side > 0 ? "L" : "S", xx, yy + 0.5); x.font = "bold 9.5px -apple-system,sans-serif";
    x.fillStyle = c; x.fillText("🔭 " + (sg.status === "open" ? "signal" : sg.status), xx, yy + (sg.side > 0 ? 14 : -14));
  });
  x.restore();
}
function histLegend() {
  if (!VLAY.hist || typeof V === "undefined") return "";
  const H = V.hist || [], mine = H.filter(t => t.opened_by === "you"), pnl = H.reduce((a, t) => a + (t.pnl || 0), 0);
  return H.length || (V.sigs || []).length ? `${H.length} past trades on ${V.coin} (${mine.length} yours) · ${pnl >= 0 ? "+" : "-"}$${Math.abs(pnl).toFixed(2)} · ${(V.sigs || []).length} scanner signals` : "";
}

Object.assign(window, { VLAY, vLay, smcCalc, smcDraw, smcLegend, histDraw, histLegend });
