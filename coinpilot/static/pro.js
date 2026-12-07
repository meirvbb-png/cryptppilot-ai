/* CoinPilot v25 — the Pro chart, TradingView-style, on TradingView's open-source Lightweight Charts (lwc.js).
   Candles + volume, EMA / Bollinger on the price, RSI / MACD in their own panes, the agent's lines and signal arrows,
   the SMC structure (order blocks, FVG, BOS / CHoCH, support / resistance — the smart-money-concepts repo's ideas),
   drawing tools (trend line, horizontal line, box, ruler), full screen, and older history loaded as you drag left.
   Loaded before pilot.js; pilot.js calls buildChart() / drawView(). */
"use strict";
const TFSEC = { "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800 };
const PRO = {
  on: (() => { const d = { vol: true, ema: true, bb: false, rsi: false, macd: false, smc: true, agent: true };
    try { return Object.assign(d, JSON.parse(localStorage.getItem("cp-ind") || "{}")); } catch (e) { return d; } })(),
  K: [], key: "", ser: {}, tool: null, pend: null, draw: [], busy: false, older: true, loading: false, raf: 0, full: false,
};
const IND_LBL = { vol: "ווליום", ema: "EMA 20/50", bb: "בולינגר", rsi: "RSI", macd: "MACD", smc: "מבנה SMC", agent: "קווי הסוכן" };
const TOOLS = { trend: ["📈", "קו מגמה"], hline: ["➖", "קו אופקי"], box: ["▭", "מלבן"], ruler: ["📏", "סרגל"], erase: ["🧽", "מחק"] };

/* ---------- indicators ---------- */
function indCalc(K) {
  const cl = K.map(k => k[4]), n = cl.length;
  const ema = (v, p) => { const k = 2 / (p + 1); let e = v[0]; return v.map(z => (e = z * k + e * (1 - k))); };
  const d = { e20: ema(cl, 20), e50: ema(cl, 50), bbU: [], bbM: [], bbL: [], rsi: [], macd: [], sig: [], hist: [] };
  for (let i = 0; i < n; i++) {
    if (i < 19) { d.bbU.push(null); d.bbM.push(null); d.bbL.push(null); continue; }
    let s = 0, q = 0; for (let j = i - 19; j <= i; j++) { s += cl[j]; q += cl[j] * cl[j]; }
    const m = s / 20, sd = Math.sqrt(Math.max(0, q / 20 - m * m)); d.bbM.push(m); d.bbU.push(m + 2 * sd); d.bbL.push(m - 2 * sd);
  }
  let ag = 0, al = 0;
  for (let i = 0; i < n; i++) {
    if (!i) { d.rsi.push(null); continue; }
    const ch = cl[i] - cl[i - 1], g = Math.max(0, ch), l = Math.max(0, -ch);
    if (i <= 14) { ag += g / 14; al += l / 14; d.rsi.push(i === 14 ? (al ? 100 - 100 / (1 + ag / al) : 100) : null); continue; }
    ag = (ag * 13 + g) / 14; al = (al * 13 + l) / 14; d.rsi.push(al ? 100 - 100 / (1 + ag / al) : 100);
  }
  const a = ema(cl, 12), b = ema(cl, 26); d.macd = a.map((v, i) => v - b[i]); d.sig = ema(d.macd, 9); d.hist = d.macd.map((v, i) => v - d.sig[i]);
  return d;
}

/* ---------- SMC structure: swings → BOS / CHoCH, order blocks, fair-value gaps, support / resistance ---------- */
function smcCalc(K) {
  const n = K.length, PV = 3, O = K.map(k => k[1]), H = K.map(k => k[2]), Lo = K.map(k => k[3]), C = K.map(k => k[4]);
  const atr = new Array(n).fill(0); let a = 0;
  for (let i = 1; i < n; i++) { const tr = Math.max(H[i] - Lo[i], Math.abs(H[i] - C[i - 1]), Math.abs(Lo[i] - C[i - 1])); a = i < 15 ? (a * (i - 1) + tr) / i : a + (tr - a) / 14; atr[i] = a; }
  const sw = [];
  for (let i = PV; i < n - PV; i++) {
    let hi = true, lo = true;
    for (let j = i - PV; j <= i + PV; j++) { if (j === i) continue; if (H[j] >= H[i]) hi = false; if (Lo[j] <= Lo[i]) lo = false; }
    if (hi) sw.push({ i, p: H[i], hi: true }); if (lo) sw.push({ i, p: Lo[i], hi: false });
  }
  const ev = [], obs = []; let lastH = null, lastL = null, trend = 0, si = 0;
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
  const A = atr[n - 1] || C[n - 1] * 0.01, px0 = C[n - 1], cl = [];
  sw.forEach(s => { const c = cl.find(z => Math.abs(z.p - s.p) < 0.5 * A); if (c) { c.p = (c.p * c.n + s.p) / (c.n + 1); c.n++; } else cl.push({ p: s.p, n: 1 }); });
  const strong = cl.filter(c => c.n >= 2);
  const levels = strong.filter(c => c.p > px0).sort((x, y) => x.p - y.p).slice(0, 2).map(c => Object.assign(c, { r: true }))
    .concat(strong.filter(c => c.p <= px0).sort((x, y) => y.p - x.p).slice(0, 2).map(c => Object.assign(c, { r: false })));
  return { ev: ev.slice(-8), obs: obs.filter(o => o.end == null && o.i > n - 250).slice(-4), fvg: fvg.filter(g => g.end == null && g.i > n - 150 && (g.top - g.bot) < 3 * A).slice(-4), levels, trend };
}

/* ---------- build / draw ---------- */
const lwFmt = p => px(p);
function buildChart() {
  const el = $("chart"); if (!el || !window.LightweightCharts) return;
  if (S.chart) { try { S.chart.remove(); } catch (e) {} }
  el.innerHTML = `<div class="ohlc" id="ohlc"></div><canvas class="ov" id="ov"></canvas>`;
  const L = LightweightCharts;
  S.chart = L.createChart(el, {
    autoSize: true,
    layout: { background: { color: css("--card") }, textColor: css("--mut"), fontSize: 11.5, attributionLogo: false,
      panes: { separatorColor: css("--line"), enableResize: true } },
    grid: { vertLines: { color: css("--line") + "55" }, horzLines: { color: css("--line") + "55" } },
    rightPriceScale: { borderColor: css("--line"), scaleMargins: { top: 0.08, bottom: PRO.on.vol ? 0.2 : 0.06 } },
    timeScale: { borderColor: css("--line"), timeVisible: true, secondsVisible: false, rightOffset: 6, barSpacing: 7, minBarSpacing: 0.5 },
    crosshair: { mode: L.CrosshairMode.Normal }, localization: { locale: "he-IL", priceFormatter: lwFmt },
    handleScale: { axisPressedMouseMove: { time: true, price: true }, mouseWheel: true, pinch: true },
    handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
  });
  const pf = { type: "custom", minMove: 1e-8, formatter: lwFmt };
  S.series = {};
  S.series.c = S.chart.addSeries(L.CandlestickSeries, { upColor: "#089981", downColor: "#f23645", borderVisible: false, wickUpColor: "#089981", wickDownColor: "#f23645", priceFormat: pf });
  const line = (color, pane, o) => S.chart.addSeries(L.LineSeries, Object.assign({ color, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: pf }, o || {}), pane || 0);
  if (PRO.on.vol) {
    S.series.vol = S.chart.addSeries(L.HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    S.chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  }
  if (PRO.on.ema) { S.series.e20 = line("#2962ff", 0, { title: "EMA20" }); S.series.e50 = line("#ff9800", 0, { title: "EMA50" }); }
  if (PRO.on.bb) { S.series.bbU = line("#2196f3", 0, { lineWidth: 1 }); S.series.bbL = line("#2196f3", 0, { lineWidth: 1 }); S.series.bbM = line("#ff5252", 0, { lineWidth: 1, lineStyle: 2 }); }
  let pane = 1;
  if (PRO.on.rsi) {
    S.series.rsi = line("#7e57c2", pane++, { lastValueVisible: true, title: "RSI", priceFormat: { type: "price", precision: 1, minMove: 0.1 } });
    [70, 30].forEach(v => S.series.rsi.createPriceLine({ price: v, color: "#b2b5be", lineWidth: 1, lineStyle: 2, axisLabelVisible: false }));
  }
  if (PRO.on.macd) {
    const p = pane++;
    S.series.hist = S.chart.addSeries(L.HistogramSeries, { priceLineVisible: false, lastValueVisible: false, priceFormat: pf }, p);
    S.series.macd = line("#2962ff", p, { title: "MACD" }); S.series.sig = line("#ff6d00", p, { title: "Signal" });
  }
  S.chart.panes().forEach((p, i) => p.setStretchFactor(i ? 1 : 4));
  S.markers = L.createSeriesMarkers(S.series.c, []);
  S.lines = []; S.plines = []; PRO.key = "";
  S.chart.timeScale().subscribeVisibleLogicalRangeChange(onRange);
  S.chart.subscribeCrosshairMove(p => { ohlc(p && p.logical != null ? Math.round(p.logical) : -1); paintOv(); });
  gestures();
}

function mergeK() {
  const v = S.view; if (!v) return [];
  const key = v.coin + "|" + v.tf;
  if (PRO.key !== key) { PRO.key = key; PRO.older = true; PRO.old = []; loadDrawings(); }
  const first = v.candles.length ? v.candles[0][0] : Infinity;
  return (PRO.old || []).filter(k => k[0] < first).concat(v.candles);
}

function drawView() {
  const v = S.view; if (!v || !S.chart) return;
  const L = LightweightCharts, sec = TFSEC[v.tf] || 3600;
  const K = PRO.K = mergeK();
  PRO.busy = true;
  try {
    S.series.c.setData(K.map(k => ({ time: k[0], open: k[1], high: k[2], low: k[3], close: k[4] })));
    if (S.series.vol) S.series.vol.setData(K.map(k => ({ time: k[0], value: k[5] || 0, color: k[4] >= k[1] ? "#08998155" : "#f2364555" })));
    const d = indCalc(K), arr = a => { const o = []; for (let i = 0; i < K.length; i++) if (a[i] != null && isFinite(a[i])) o.push({ time: K[i][0], value: a[i] }); return o; };
    ["e20", "e50", "bbU", "bbL", "bbM", "rsi", "macd", "sig"].forEach(k => S.series[k] && S.series[k].setData(arr(d[k])));
    if (S.series.hist) S.series.hist.setData(K.map((k, i) => ({ time: k[0], value: d.hist[i], color: d.hist[i] >= 0 ? "#26a69a" : "#ef5350" })));
    PRO.smc = PRO.on.smc && K.length > 40 ? smcCalc(K) : null;
  } finally { PRO.busy = false; }
  S.lines.forEach(s => S.chart.removeSeries(s)); S.lines = [];
  S.plines.forEach(p => S.series.c.removePriceLine(p)); S.plines = [];
  const leg = [];
  if (PRO.on.agent) for (const ln of v.lines) {
    const s = S.chart.addSeries(L.LineSeries, { color: ln.color, lineWidth: 2, lineStyle: ln.dashed ? 2 : 0, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    s.setData(ln.pts.map(p => ({ time: p[0], value: p[1] }))); S.lines.push(s);
    leg.push(`<span><i class="${ln.dashed ? "dash" : ""}" style="background:${ln.color};color:${ln.color}"></i>${esc(ln.name)}</span>`);
  }
  const pl = (price, color, title, style = 2, w = 1) => S.plines.push(S.series.c.createPriceLine({ price, color, lineWidth: w, lineStyle: style, axisLabelVisible: true, title }));
  if (PRO.on.agent) for (const z of v.zones.slice(0, 2)) pl(z.price, z.color, z.label, 1);
  for (const p of v.positions) {
    pl(p.entry, "#2962ff", `${p.side > 0 ? "BUY" : "SELL"} · ${ADV[p.advisor] || ""}`, 0, 2);
    pl(p.sl, "#f23645", "סטופ", 0, 2);
    if (Math.abs(p.tp - p.entry) < Math.abs(p.entry - p.sl) * 20) pl(p.tp, "#089981", "יעד", 0, 2);
  }
  for (const h of PRO.draw) if (h.type === "hline") pl(h.p, "#ff9800", "✏️", 0, 1);
  const t0 = K.length ? K[0][0] : 0, tCap = K.length ? K[K.length - 1][0] : 0;
  const mk = v.marks.filter(m => m.t >= t0).map(m => {
    const time = Math.min(m.t - (m.t % sec), tCap), below = m.side > 0;
    if (m.kind === "sig") return { time, position: below ? "belowBar" : "aboveBar", color: below ? "#089981" : "#f23645", shape: below ? "arrowUp" : "arrowDown", text: innerWidth < 700 ? "" : m.text, size: 1.3 };
    if (m.kind === "in") return { time, position: below ? "belowBar" : "aboveBar", color: "#2962ff", shape: "circle", text: "🤖 נכנס" };
    return { time, position: below ? "aboveBar" : "belowBar", color: "#787b86", shape: "square", text: "יצא " + m.text };
  }).sort((a, b) => a.time - b.time);
  S.markers.setMarkers(mk);
  leg.push(`<span><b style="color:#089981">▲</b> איתות קנייה</span><span><b style="color:#f23645">▼</b> איתות מכירה</span>`);
  if (PRO.smc) leg.push(`<span>${PRO.smc.trend > 0 ? "▲ מבנה עולה" : PRO.smc.trend < 0 ? "▼ מבנה יורד" : "מבנה: דשדוש"} · ${PRO.smc.obs.length} OB · ${PRO.smc.fvg.length} FVG</span>`);
  $("legend").innerHTML = leg.join("");
  ohlc(-1); paintOv(); paintTools();
}

/* ---------- OHLC readout (top-left, like TradingView) ---------- */
function ohlc(i) {
  const K = PRO.K, el = $("ohlc"); if (!el || !K.length) return;
  const k = K[i >= 0 && i < K.length ? i : K.length - 1], ch = k[1] ? (k[4] - k[1]) / k[1] * 100 : 0, c = ch >= 0 ? "up" : "dn";
  el.innerHTML = `<b>${esc((S.view && S.view.coin) || "")}</b> · ${esc(S.tf)} <span>O <b class="${c}">${px(k[1])}</b></span><span>H <b class="${c}">${px(k[2])}</b></span><span>L <b class="${c}">${px(k[3])}</b></span><span>C <b class="${c}">${px(k[4])}</b></span><b class="${c}">${ch >= 0 ? "+" : ""}${ch.toFixed(2)}%</b>`;
}

/* ---------- older history as you drag left ---------- */
function onRange(r) {
  paintOv();
  if (!r || PRO.busy || PRO.loading || !PRO.older || !S.view) return;
  if (r.from < 10) loadOlder();
}
async function loadOlder() {
  const K = PRO.K; if (!K.length) return;
  PRO.loading = true;
  try {
    const d = await api(`/api/candles/${S.view.coin}?tf=${S.tf}&end=${K[0][0]}&bars=500`);
    const add = (d.candles || []).filter(k => k[0] < K[0][0]);
    if (add.length < 5) { PRO.older = false; return; }
    const ts = S.chart.timeScale(), r = ts.getVisibleLogicalRange();
    PRO.old = add.concat(PRO.old || []);
    drawView();
    if (r) ts.setVisibleLogicalRange({ from: r.from + add.length, to: r.to + add.length });
  } catch (e) { PRO.older = false; } finally { PRO.loading = false; }
}
function goNow() { S.chart && S.chart.timeScale().scrollToRealTime(); }
function fitAll() { S.chart && S.chart.timeScale().fitContent(); }

/* ---------- overlay canvas: SMC boxes + your drawings ---------- */
function idxOf(t) { const K = PRO.K; let lo = 0, hi = K.length - 1; if (!K.length) return 0;
  const sec = TFSEC[S.tf] || 3600; if (t > K[hi][0]) return hi + (t - K[hi][0]) / sec;
  while (lo < hi) { const m = (lo + hi) >> 1; if (K[m][0] < t) lo = m + 1; else hi = m; } return lo; }
function tOf(i) { const K = PRO.K, L = K.length - 1, sec = TFSEC[S.tf] || 3600; i = Math.round(i); return i <= L ? K[Math.max(0, i)][0] : K[L][0] + (i - L) * sec; }
function geo() {
  if (!S.chart || !PRO.K.length) return null;
  const ts = S.chart.timeScale();
  return { X: i => { const c = ts.logicalToCoordinate(i); return c == null ? -1e4 : c; }, Y: p => { const c = S.series.c.priceToCoordinate(p); return c == null ? -1e4 : c; },
    I: x => { const l = ts.coordinateToLogical(x); return l == null ? 0 : l; }, P: y => S.series.c.coordinateToPrice(y), w: ts.width(), h: S.chart.paneSize(0).height,
    cw: Math.abs((ts.logicalToCoordinate(1) || 0) - (ts.logicalToCoordinate(0) || 0)) || 6 };
}
function paintOv() { if (!PRO.raf) PRO.raf = requestAnimationFrame(() => { PRO.raf = 0; ovPaint(); }); }
function ovPaint() {
  const cv = $("ov"), g = geo(); if (!cv) return;
  const dpr = Math.min(2, devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  if (!g) return;
  x.save(); x.beginPath(); x.rect(0, 0, g.w, g.h); x.clip();
  x.font = "bold 10px -apple-system,Segoe UI,sans-serif"; x.textBaseline = "middle";
  const R = PRO.smc;
  if (R) {
    const box = (i, top, bot, fill, stroke, label) => {
      const l = Math.max(0, g.X(i) - g.cw / 2), r = g.w, y1 = g.Y(top), y2 = g.Y(bot); if (r < l) return;
      x.fillStyle = fill; x.fillRect(l, y1, r - l, y2 - y1); x.strokeStyle = stroke; x.lineWidth = 1; x.strokeRect(l, y1, r - l, y2 - y1);
      x.fillStyle = stroke; x.textAlign = "right"; x.fillText(label, r - 6, (y1 + y2) / 2);
    };
    R.fvg.forEach(z => box(z.i, z.top, z.bot, z.d > 0 ? "#08998114" : "#f2364514", z.d > 0 ? "#089981aa" : "#f23645aa", "FVG"));
    R.obs.forEach(o => box(o.i, o.top, o.bot, o.d > 0 ? "#2962ff1f" : "#ff98001f", o.d > 0 ? "#2962ff" : "#ff9800", o.d > 0 ? "OB קונים" : "OB מוכרים"));
    R.levels.forEach(c => { const yy = g.Y(c.p); x.strokeStyle = c.r ? "#f2364599" : "#08998199"; x.lineWidth = 1.5; x.beginPath(); x.moveTo(0, yy); x.lineTo(g.w, yy); x.stroke();
      x.fillStyle = c.r ? "#f23645" : "#089981"; x.textAlign = "left"; x.fillText(`${c.r ? "התנגדות" : "תמיכה"} ×${c.n}`, 6, yy - 8); });
    R.ev.forEach(e => { const col = e.d > 0 ? "#089981" : "#f23645", yy = g.Y(e.p), xa = g.X(e.a), xb = g.X(e.b);
      x.strokeStyle = col; x.lineWidth = 1; x.setLineDash([4, 3]); x.beginPath(); x.moveTo(xa, yy); x.lineTo(xb, yy); x.stroke(); x.setLineDash([]);
      x.fillStyle = col; x.textAlign = "center"; x.fillText(e.t, (xa + xb) / 2, yy + (e.d > 0 ? -8 : 8)); });
  }
  const shapes = PRO.draw.concat(PRO.pend && PRO.hover ? [Object.assign({}, PRO.pend, { b: PRO.hover })] : []);
  shapes.forEach(s => {
    if (s.type === "hline" || !s.b) return;
    const xa = g.X(idxOf(s.a.t)), ya = g.Y(s.a.p), xb = g.X(idxOf(s.b.t)), yb = g.Y(s.b.p);
    x.strokeStyle = "#ff9800"; x.lineWidth = 2; x.fillStyle = "#ff98001c";
    if (s.type === "trend") { x.beginPath(); x.moveTo(xa, ya); x.lineTo(xb, yb); x.stroke(); }
    if (s.type === "box") { x.fillRect(xa, ya, xb - xa, yb - ya); x.strokeRect(xa, ya, xb - xa, yb - ya); }
    if (s.type === "ruler") {
      const ch = (s.b.p - s.a.p) / s.a.p * 100, bars = Math.round(idxOf(s.b.t) - idxOf(s.a.t)), up = ch >= 0;
      x.fillStyle = up ? "#2962ff22" : "#f2364522"; x.fillRect(xa, ya, xb - xa, yb - ya);
      x.strokeStyle = up ? "#2962ff" : "#f23645"; x.lineWidth = 1; x.strokeRect(xa, ya, xb - xa, yb - ya);
      const lab = `${up ? "+" : ""}${ch.toFixed(2)}% · ${bars} נרות`; x.font = "bold 11.5px -apple-system,sans-serif"; const tw = x.measureText(lab).width + 12;
      x.fillStyle = up ? "#2962ff" : "#f23645"; x.fillRect((xa + xb) / 2 - tw / 2, Math.min(ya, yb) - 24, tw, 19);
      x.fillStyle = "#fff"; x.textAlign = "center"; x.fillText(lab, (xa + xb) / 2, Math.min(ya, yb) - 14);
    }
    [[xa, ya], [xb, yb]].forEach(([px_, py]) => { x.fillStyle = "#ff9800"; x.beginPath(); x.arc(px_, py, 3, 0, 7); x.fill(); });
  });
  x.restore();
}

/* ---------- drawing tools ---------- */
function dKey() { return "cp-draw-" + ((S.view && S.view.coin) || ""); }
function loadDrawings() { try { PRO.draw = JSON.parse(localStorage.getItem(dKey()) || "[]"); } catch (e) { PRO.draw = []; } }
function saveDrawings() { try { localStorage.setItem(dKey(), JSON.stringify(PRO.draw)); } catch (e) {} }
function setTool(t) {
  PRO.tool = PRO.tool === t ? null : t; PRO.pend = null; PRO.hover = null;
  $("ov").classList.toggle("on", !!PRO.tool); paintTools(); paintOv();
}
function clearDrawings() { if (!PRO.draw.length || !confirm("למחוק את כל הציורים על המטבע הזה?")) return; PRO.draw = []; saveDrawings(); drawView(); }
function ptAt(e) { const g = geo(), r = $("ov").getBoundingClientRect(), cx = e.clientX - r.left, cy = e.clientY - r.top; if (!g || cx > g.w || cy > g.h) return null;
  const p = g.P(cy); return p == null ? null : { t: tOf(g.I(cx)), p, cx, cy }; }
function hitShape(pt) {
  const g = geo(); if (!g) return -1;
  for (let k = PRO.draw.length - 1; k >= 0; k--) {
    const s = PRO.draw[k];
    if (s.type === "hline") { if (Math.abs(g.Y(s.p) - pt.cy) < 14) return k; continue; }
    const xa = g.X(idxOf(s.a.t)), ya = g.Y(s.a.p), xb = g.X(idxOf(s.b.t)), yb = g.Y(s.b.p);
    if (s.type === "trend") { const L2 = (xb - xa) ** 2 + (yb - ya) ** 2 || 1, u = Math.max(0, Math.min(1, ((pt.cx - xa) * (xb - xa) + (pt.cy - ya) * (yb - ya)) / L2));
      if (Math.hypot(pt.cx - (xa + u * (xb - xa)), pt.cy - (ya + u * (yb - ya))) < 14) return k; }
    else if (pt.cx >= Math.min(xa, xb) - 8 && pt.cx <= Math.max(xa, xb) + 8 && pt.cy >= Math.min(ya, yb) - 8 && pt.cy <= Math.max(ya, yb) + 8) return k;
  }
  return -1;
}
function gestures() {
  const ov = $("ov"); let d0 = null;
  ov.addEventListener("pointerdown", e => { d0 = [e.clientX, e.clientY]; });
  ov.addEventListener("pointermove", e => { if (PRO.pend) { const p = ptAt(e); if (p) { PRO.hover = { t: p.t, p: p.p }; paintOv(); } } });
  ov.addEventListener("pointerup", e => {
    if (!PRO.tool || !d0) return; const moved = Math.hypot(e.clientX - d0[0], e.clientY - d0[1]); d0 = null; if (moved > 10) return;
    const pt = ptAt(e); if (!pt) return;
    if (PRO.tool === "erase") { const k = hitShape(pt); if (k >= 0) { PRO.draw.splice(k, 1); saveDrawings(); drawView(); } return; }
    if (PRO.tool === "hline") { PRO.draw.push({ type: "hline", p: pt.p }); saveDrawings(); setTool(null); drawView(); return; }
    if (!PRO.pend) { PRO.pend = { type: PRO.tool, a: { t: pt.t, p: pt.p } }; PRO.hover = { t: pt.t, p: pt.p }; paintOv(); return; }
    PRO.draw.push(Object.assign(PRO.pend, { b: { t: pt.t, p: pt.p } })); PRO.pend = null; saveDrawings();
    const keep = PRO.tool === "ruler"; setTool(null); if (keep) { /* ruler stays drawn until erased */ } drawView();
  });
  if (window.ResizeObserver) new ResizeObserver(paintOv).observe($("chart"));
}

/* ---------- toolbar ---------- */
function paintTools() {
  const el = $("ptools"); if (!el) return;
  el.innerHTML = `<div class="grp">${Object.entries(IND_LBL).map(([k, n]) => `<button class="${PRO.on[k] ? "on" : ""}" onclick="toggleInd('${k}')">${n}</button>`).join("")}</div>
    <div class="grp tools">${Object.entries(TOOLS).map(([k, [ic, n]]) => `<button class="${PRO.tool === k ? "on" : ""}" onclick="setTool('${k}')" title="${n}">${ic}<span>${n}</span></button>`).join("")}
      <button onclick="clearDrawings()" title="מחק הכל">🗑️</button><i class="sep"></i><button onclick="fitAll()" title="הכל">↔︎ הכל</button><button onclick="goNow()" title="עכשיו">⏩ עכשיו</button><button onclick="toggleFull()" title="מסך מלא">${PRO.full ? "✕ סגור" : "⛶ מסך מלא"}</button></div>
    ${PRO.tool && PRO.tool !== "erase" ? `<div class="hint">${PRO.tool === "hline" ? "הקש על הגרף במחיר שתרצה" : PRO.pend ? "הקש על הנקודה השנייה" : "הקש על הנקודה הראשונה"}</div>` : PRO.tool === "erase" ? `<div class="hint">הקש על ציור כדי למחוק אותו</div>` : ""}`;
}
function toggleInd(k) {
  PRO.on[k] = !PRO.on[k]; try { localStorage.setItem("cp-ind", JSON.stringify(PRO.on)); } catch (e) {}
  const r = S.chart && S.chart.timeScale().getVisibleLogicalRange();
  buildChart(); drawView(); if (r) S.chart.timeScale().setVisibleLogicalRange(r);
}
function toggleFull() {
  PRO.full = !PRO.full; document.querySelector(".chartcard").classList.toggle("full", PRO.full); document.body.classList.toggle("noscroll", PRO.full);
  paintTools(); setTimeout(paintOv, 50);
}
document.addEventListener("keydown", e => { if (e.key === "Escape") { if (PRO.tool) setTool(null); else if (PRO.full) toggleFull(); } });
