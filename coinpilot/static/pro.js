/* CoinPilot v26 — the chart, laid out like TradingView, on TradingView's open-source Lightweight Charts (lwc.js).
   Top bar: favourite timeframes + every timeframe (1m … 1M), ƒx indicators, chart type, full screen.
   Left bar: drawing tools (trend line, ray, horizontal line, box, Fibonacci, ruler, eraser). Bottom-right: go to now,
   auto / log scale. Indicators: volume, EMA 20/50/200, VWAP, Bollinger, RSI, MACD, the SMC structure, the agent's
   lines and signal arrows, and the day-trade desk (opening range, trigger, stop and target).
   Older history loads as you drag left. Loaded before pilot.js; pilot.js calls buildChart() / drawView(). */
"use strict";
const TFS = [["1m", "1 דקה", 60], ["3m", "3 דקות", 180], ["5m", "5 דקות", 300], ["15m", "15 דקות", 900], ["30m", "30 דקות", 1800],
  ["1h", "שעה", 3600], ["2h", "שעתיים", 7200], ["4h", "4 שעות", 14400], ["6h", "6 שעות", 21600], ["12h", "12 שעות", 43200],
  ["1d", "יום", 86400], ["3d", "3 ימים", 259200], ["1w", "שבוע", 604800], ["1M", "חודש", 2592000]];
const TFSEC = Object.fromEntries(TFS.map(t => [t[0], t[2]]));
const TFSHORT = { "1m": "1ד", "3m": "3ד", "5m": "5ד", "15m": "15ד", "30m": "30ד", "1h": "1ש", "2h": "2ש", "4h": "4ש", "6h": "6ש", "12h": "12ש", "1d": "D", "3d": "3D", "1w": "W", "1M": "M" };
const store = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k) || "null"); return v == null ? d : v; } catch (e) { return d; } };
const keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
const PRO = {
  on: Object.assign({ vol: true, ema: true, e200: false, vwap: false, bb: false, rsi: false, macd: false, smc: true, agent: true, desk: true }, store("cp-ind", {})),
  fav: store("cp-fav", ["1m", "5m", "15m", "1h", "4h", "1d"]), type: store("cp-type", "candles"), log: store("cp-log", false),
  K: [], key: "", tool: null, pend: null, draw: [], busy: false, older: true, loading: false, raf: 0, full: false, menu: null, desk: null,
};
const IND_LBL = { vol: ["📊", "ווליום"], ema: ["〰️", "EMA 20 / 50"], e200: ["〰️", "EMA 200"], vwap: ["⚖️", "VWAP (יומי)"], bb: ["🎯", "רצועות בולינגר"],
  rsi: ["📉", "RSI 14"], macd: ["📶", "MACD 12 26 9"], smc: ["🏛️", "מבנה SMC (OB · FVG · BOS)"], agent: ["🤖", "קווי הסוכן + איתותים"], desk: ["⏱️", "דיי-טרייד: טווח פתיחה ותוכנית"] };
const TYPES = { candles: "🕯️ נרות", ha: "🕯️ הייקין-אשי", bars: "📊 ברים", line: "📈 קו", area: "⛰️ שטח" };
const TOOLS = { cursor: ["✛", "סמן"], trend: ["╱", "קו מגמה"], ray: ["→", "קרן"], hline: ["―", "קו אופקי"], box: ["▭", "מלבן"],
  fib: ["𝔽", "פיבונאצ׳י"], ruler: ["📏", "סרגל"], erase: ["⌫", "מחק ציור"] };

/* ---------- indicators ---------- */
function indCalc(K) {
  const cl = K.map(k => k[4]), n = cl.length;
  const ema = (v, p) => { const k = 2 / (p + 1); let e = v[0]; return v.map(z => (e = z * k + e * (1 - k))); };
  const d = { e20: ema(cl, 20), e50: ema(cl, 50), e200: ema(cl, 200), bbU: [], bbM: [], bbL: [], rsi: [], macd: [], sig: [], hist: [], vwap: [] };
  for (let i = 0; i < n; i++) {
    if (i < 19) { d.bbU.push(null); d.bbM.push(null); d.bbL.push(null); continue; }
    let s = 0, q = 0; for (let j = i - 19; j <= i; j++) { s += cl[j]; q += cl[j] * cl[j]; }
    const m = s / 20, sd = Math.sqrt(Math.max(0, q / 20 - m * m)); d.bbM.push(m); d.bbU.push(m + 2 * sd); d.bbL.push(m - 2 * sd);
  }
  for (let i = 0; i < Math.min(n, 199); i++) d.e200[i] = null;
  let ag = 0, al = 0;
  for (let i = 0; i < n; i++) {
    if (!i) { d.rsi.push(null); continue; }
    const ch = cl[i] - cl[i - 1], g = Math.max(0, ch), l = Math.max(0, -ch);
    if (i <= 14) { ag += g / 14; al += l / 14; d.rsi.push(i === 14 ? (al ? 100 - 100 / (1 + ag / al) : 100) : null); continue; }
    ag = (ag * 13 + g) / 14; al = (al * 13 + l) / 14; d.rsi.push(al ? 100 - 100 / (1 + ag / al) : 100);
  }
  const a = ema(cl, 12), b = ema(cl, 26); d.macd = a.map((v, i) => v - b[i]); d.sig = ema(d.macd, 9); d.hist = d.macd.map((v, i) => v - d.sig[i]);
  let day = -1, pv = 0, vv = 0;                       // VWAP, anchored to each UTC day
  for (let i = 0; i < n; i++) {
    const dd = Math.floor(K[i][0] / 86400); if (dd !== day) { day = dd; pv = 0; vv = 0; }
    const tp = (K[i][2] + K[i][3] + K[i][4]) / 3, v = K[i][5] || 0; pv += tp * v; vv += v; d.vwap.push(vv ? pv / vv : tp);
  }
  return d;
}
function heikin(K) {
  const out = []; let po = 0, pc = 0;
  K.forEach((k, i) => { const c = (k[1] + k[2] + k[3] + k[4]) / 4, o = i ? (po + pc) / 2 : (k[1] + k[4]) / 2;
    out.push([k[0], o, Math.max(k[2], o, c), Math.min(k[3], o, c), c, k[5]]); po = o; pc = c; });
  return out;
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
  return { ev: ev.slice(-8), obs: obs.filter(o => o.end == null && o.i > n - 250).slice(-4),
    fvg: fvg.filter(g => g.end == null && g.i > n - 150 && (g.top - g.bot) < 3 * A).slice(-4), levels, trend };
}

/* ---------- build / draw ---------- */
const lwFmt = p => px(p);
function buildChart() {
  const el = $("chart"); if (!el || !window.LightweightCharts) return;
  if (S.chart) { try { S.chart.remove(); } catch (e) {} }
  el.innerHTML = `<div class="ohlc" id="ohlc"></div><canvas class="ov" id="ov"></canvas>
    <div class="corner"><button id="gonow" onclick="goNow()" title="לנר האחרון">⏩</button><button class="${PRO.log ? "on" : ""}" onclick="toggleLog()" title="סקאלה לוגריתמית">log</button><button onclick="autoScale()" title="התאמה אוטומטית">A</button></div>`;
  const L = LightweightCharts;
  S.chart = L.createChart(el, {
    autoSize: true,
    layout: { background: { color: css("--card") }, textColor: css("--mut"), fontSize: 11.5, attributionLogo: false,
      panes: { separatorColor: css("--line"), enableResize: true } },
    grid: { vertLines: { color: css("--line") + "55" }, horzLines: { color: css("--line") + "55" } },
    rightPriceScale: { borderColor: css("--line"), mode: PRO.log ? 1 : 0, scaleMargins: { top: 0.08, bottom: PRO.on.vol ? 0.2 : 0.06 } },
    timeScale: { borderColor: css("--line"), timeVisible: true, secondsVisible: false, rightOffset: 6, barSpacing: 7, minBarSpacing: 0.4 },
    crosshair: { mode: L.CrosshairMode.Normal }, localization: { locale: "he-IL", priceFormatter: lwFmt },
    handleScale: { axisPressedMouseMove: { time: true, price: true }, mouseWheel: true, pinch: true },
    handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
  });
  const pf = { type: "custom", minMove: 1e-8, formatter: lwFmt };
  S.series = {};
  const up = "#089981", dn = "#f23645";
  if (PRO.type === "line") S.series.c = S.chart.addSeries(L.LineSeries, { color: "#2962ff", lineWidth: 2, priceFormat: pf });
  else if (PRO.type === "area") S.series.c = S.chart.addSeries(L.AreaSeries, { lineColor: "#2962ff", topColor: "#2962ff44", bottomColor: "#2962ff05", lineWidth: 2, priceFormat: pf });
  else if (PRO.type === "bars") S.series.c = S.chart.addSeries(L.BarSeries, { upColor: up, downColor: dn, thinBars: false, priceFormat: pf });
  else S.series.c = S.chart.addSeries(L.CandlestickSeries, { upColor: up, downColor: dn, borderVisible: false, wickUpColor: up, wickDownColor: dn, priceFormat: pf });
  const line = (color, pane, o) => S.chart.addSeries(L.LineSeries, Object.assign({ color, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: pf }, o || {}), pane || 0);
  if (PRO.on.vol) {
    S.series.vol = S.chart.addSeries(L.HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    S.chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  }
  if (PRO.on.ema) { S.series.e20 = line("#2962ff", 0, { title: "EMA20" }); S.series.e50 = line("#ff9800", 0, { title: "EMA50" }); }
  if (PRO.on.e200) S.series.e200 = line("#e91e63", 0, { lineWidth: 2, title: "EMA200" });
  if (PRO.on.vwap) S.series.vwap = line("#9c27b0", 0, { lineWidth: 2, title: "VWAP" });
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
  gestures(); paintBars();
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
  const K = PRO.K = mergeK(), KD = PRO.type === "ha" ? heikin(K) : K;
  PRO.busy = true;
  try {
    if (PRO.type === "line" || PRO.type === "area") S.series.c.setData(K.map(k => ({ time: k[0], value: k[4] })));
    else S.series.c.setData(KD.map(k => ({ time: k[0], open: k[1], high: k[2], low: k[3], close: k[4] })));
    if (S.series.vol) S.series.vol.setData(K.map(k => ({ time: k[0], value: k[5] || 0, color: k[4] >= k[1] ? "#08998155" : "#f2364555" })));
    const d = indCalc(K), arr = a => { const o = []; for (let i = 0; i < K.length; i++) if (a[i] != null && isFinite(a[i])) o.push({ time: K[i][0], value: a[i] }); return o; };
    if (sec >= 86400) d.vwap = [];
    ["e20", "e50", "e200", "vwap", "bbU", "bbL", "bbM", "rsi", "macd", "sig"].forEach(k => S.series[k] && S.series[k].setData(arr(d[k])));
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
  const pl = (price, color, title, style = 2, w = 1) => price > 0 && S.plines.push(S.series.c.createPriceLine({ price, color, lineWidth: w, lineStyle: style, axisLabelVisible: true, title }));
  if (PRO.on.agent) for (const z of v.zones.slice(0, 2)) pl(z.price, z.color, z.label, 1);
  for (const p of v.positions) {
    pl(p.entry, "#2962ff", `${p.side > 0 ? "BUY" : "SELL"} · ${ADV[p.advisor] || ""}`, 0, 2);
    pl(p.sl, "#f23645", "סטופ", 0, 2);
    if (Math.abs(p.tp - p.entry) < Math.abs(p.entry - p.sl) * 20) pl(p.tp, "#089981", "יעד", 0, 2);
  }
  const dk = deskFor(v.coin);
  if (PRO.on.desk && dk && dk.or_hi && sec <= 3600) {
    pl(dk.or_hi, "#00897b", "טווח פתיחה ▲", 2, 1); pl(dk.or_lo, "#00897b", "טווח פתיחה ▼", 2, 1);
    const p = dk.plan; if (p && !v.positions.length) { pl(p.sl, "#f23645", "⏱️ סטופ", 1, 1); pl(p.tp, "#089981", `⏱️ יעד ${dk.cfg.target_r}R`, 1, 1); }
    leg.push(`<span><i style="background:#00897b"></i>טווח הפתיחה ${esc(dk.open_hm)}–${esc(dk.or_end_hm)}</span>`);
  }
  for (const h of PRO.draw) if (h.type === "hline") pl(h.p, "#ff9800", "✏️", 0, 1);
  const t0 = K.length ? K[0][0] : 0, tCap = K.length ? K[K.length - 1][0] : 0, narrow = innerWidth < 700;
  const mk = (PRO.on.agent ? v.marks : v.marks.filter(m => m.kind !== "sig")).filter(m => m.t >= t0).map(m => {
    const time = Math.min(m.t - (m.t % sec), tCap), below = m.side > 0;
    if (m.kind === "sig") return { time, position: below ? "belowBar" : "aboveBar", color: below ? "#089981" : "#f23645", shape: below ? "arrowUp" : "arrowDown", text: narrow ? "" : m.text, size: 1.3 };
    if (m.kind === "in") return { time, position: below ? "belowBar" : "aboveBar", color: "#2962ff", shape: "circle", text: "🤖 נכנס" };
    return { time, position: below ? "aboveBar" : "belowBar", color: "#787b86", shape: "square", text: "יצא " + m.text };
  });
  if (PRO.on.desk && dk && dk.plan && sec <= 3600 && dk.plan.t - BARSEC >= t0) {
    const p = dk.plan, tt = Math.min(p.t - 300 - ((p.t - 300) % sec), tCap);
    mk.push({ time: tt, position: p.side > 0 ? "belowBar" : "aboveBar", color: "#00897b", shape: p.side > 0 ? "arrowUp" : "arrowDown", text: "⏱️ טריגר", size: 1.5 });
  }
  mk.sort((a, b) => a.time - b.time);
  S.markers.setMarkers(mk);
  if (PRO.on.agent) leg.push(`<span><b style="color:#089981">▲</b> איתות קנייה</span><span><b style="color:#f23645">▼</b> איתות מכירה</span>`);
  if (PRO.smc) leg.push(`<span>${PRO.smc.trend > 0 ? "▲ מבנה עולה" : PRO.smc.trend < 0 ? "▼ מבנה יורד" : "מבנה: דשדוש"} · ${PRO.smc.obs.length} OB · ${PRO.smc.fvg.length} FVG</span>`);
  $("legend").innerHTML = leg.join("");
  ohlc(-1); paintOv(); paintBars();
}
const BARSEC = 300;
function deskFor(coin) { return PRO.desk && PRO.desk.board ? PRO.desk.board.find(b => b.coin === coin) : null; }

/* ---------- OHLC readout (top-left, like TradingView) ---------- */
function ohlc(i) {
  const K = PRO.K, el = $("ohlc"); if (!el || !K.length) return;
  const j = i >= 0 && i < K.length ? i : K.length - 1, k = K[j], ch = k[1] ? (k[4] - k[1]) / k[1] * 100 : 0, c = ch >= 0 ? "up" : "dn";
  const vol = k[5] >= 1e6 ? (k[5] / 1e6).toFixed(2) + "M" : k[5] >= 1e3 ? (k[5] / 1e3).toFixed(1) + "K" : (k[5] || 0).toFixed(0);
  el.innerHTML = `<b>${esc((S.view && S.view.coin) || "")}USDT</b><span class="tfc">${esc(TFSHORT[S.tf] || S.tf)}</span><span>O<b class="${c}">${px(k[1])}</b></span><span>H<b class="${c}">${px(k[2])}</b></span><span>L<b class="${c}">${px(k[3])}</b></span><span>C<b class="${c}">${px(k[4])}</b></span><b class="${c}">${ch >= 0 ? "+" : ""}${ch.toFixed(2)}%</b><span>Vol<b>${vol}</b></span>`;
}

/* ---------- older history as you drag left ---------- */
function onRange(r) {
  paintOv();
  const g = $("gonow"); if (g && r) g.classList.toggle("show", r.to < PRO.K.length - 2);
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
function autoScale() { S.chart && S.chart.priceScale("right").applyOptions({ autoScale: true }); }
function toggleLog() { PRO.log = !PRO.log; keep("cp-log", PRO.log); S.chart.priceScale("right").applyOptions({ mode: PRO.log ? 1 : 0 });
  document.querySelectorAll(".corner button").forEach(b => b.textContent === "log" && b.classList.toggle("on", PRO.log)); }

/* ---------- overlay canvas: SMC, opening range, your drawings ---------- */
function idxOf(t) { const K = PRO.K; let lo = 0, hi = K.length - 1; if (!K.length) return 0;
  const sec = TFSEC[S.tf] || 3600; if (t > K[hi][0]) return hi + (t - K[hi][0]) / sec; if (t < K[0][0]) return (t - K[0][0]) / sec;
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
const FIB = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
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
  const dk = S.view && deskFor(S.view.coin), sec = TFSEC[S.tf] || 3600;
  if (PRO.on.desk && dk && dk.or_hi && sec <= 3600) {          // the opening-range box, then the session window
    const xa = g.X(idxOf(dk.open)), xb = g.X(idxOf(dk.or_end)), xf = g.X(idxOf(dk.flat)), y1 = g.Y(dk.or_hi), y2 = g.Y(dk.or_lo);
    x.fillStyle = "#00897b22"; x.fillRect(xa, y1, xb - xa, y2 - y1); x.strokeStyle = "#00897b"; x.lineWidth = 1.2; x.strokeRect(xa, y1, xb - xa, y2 - y1);
    x.setLineDash([2, 4]); x.beginPath(); x.moveTo(xb, y1); x.lineTo(xf, y1); x.moveTo(xb, y2); x.lineTo(xf, y2);
    if (dk.or_mid) { const ym = g.Y(dk.or_mid); x.moveTo(xa, ym); x.lineTo(xf, ym); } x.stroke(); x.setLineDash([]);
    x.fillStyle = "#00897b"; x.textAlign = "left"; x.fillText("טווח פתיחה", xa + 3, y1 - 8);
    x.strokeStyle = "#78909c"; x.setLineDash([6, 4]); x.beginPath(); x.moveTo(xf, 0); x.lineTo(xf, g.h); x.stroke(); x.setLineDash([]);
    x.fillStyle = "#78909c"; x.textAlign = "right"; x.fillText(`יוצאים ${dk.flat_hm}`, xf - 4, 12);
  }
  const shapes = PRO.draw.concat(PRO.pend && PRO.hover ? [Object.assign({}, PRO.pend, { b: PRO.hover })] : []);
  shapes.forEach(s => {
    if (s.type === "hline" || !s.b) return;
    const xa = g.X(idxOf(s.a.t)), ya = g.Y(s.a.p), xb = g.X(idxOf(s.b.t)), yb = g.Y(s.b.p);
    x.strokeStyle = "#ff9800"; x.lineWidth = 2; x.fillStyle = "#ff98001c";
    if (s.type === "trend") { x.beginPath(); x.moveTo(xa, ya); x.lineTo(xb, yb); x.stroke(); }
    if (s.type === "ray") { const dx = xb - xa, dy = yb - ya, k = dx ? (g.w * 3) / Math.abs(dx) : 0; x.beginPath(); x.moveTo(xa, ya); x.lineTo(xa + dx * Math.max(1, k), ya + dy * Math.max(1, k)); x.stroke(); }
    if (s.type === "box") { x.fillRect(xa, ya, xb - xa, yb - ya); x.strokeRect(xa, ya, xb - xa, yb - ya); }
    if (s.type === "fib") {
      const cols = ["#787b86", "#f23645", "#ff9800", "#4caf50", "#089981", "#2962ff", "#787b86"];
      FIB.forEach((f, j) => { const p = s.b.p + (s.a.p - s.b.p) * f, yy = g.Y(p);
        if (j < FIB.length - 1) { const p2 = s.b.p + (s.a.p - s.b.p) * FIB[j + 1]; x.fillStyle = cols[j + 1] + "14"; x.fillRect(Math.min(xa, xb), yy, g.w, g.Y(p2) - yy); }
        x.strokeStyle = cols[j]; x.lineWidth = 1; x.beginPath(); x.moveTo(Math.min(xa, xb), yy); x.lineTo(g.w, yy); x.stroke();
        x.fillStyle = cols[j]; x.textAlign = "left"; x.fillText(`${f} (${px(p)})`, Math.min(xa, xb) + 4, yy - 7); });
    }
    if (s.type === "ruler") {
      const ch = (s.b.p - s.a.p) / s.a.p * 100, bars = Math.round(idxOf(s.b.t) - idxOf(s.a.t)), upw = ch >= 0;
      x.fillStyle = upw ? "#2962ff22" : "#f2364522"; x.fillRect(xa, ya, xb - xa, yb - ya);
      x.strokeStyle = upw ? "#2962ff" : "#f23645"; x.lineWidth = 1; x.strokeRect(xa, ya, xb - xa, yb - ya);
      const lab = `${upw ? "+" : ""}${ch.toFixed(2)}% · ${px(s.b.p - s.a.p)} · ${bars} נרות`; x.font = "bold 11.5px -apple-system,sans-serif"; const tw = x.measureText(lab).width + 12;
      x.fillStyle = upw ? "#2962ff" : "#f23645"; x.fillRect((xa + xb) / 2 - tw / 2, Math.min(ya, yb) - 24, tw, 19);
      x.fillStyle = "#fff"; x.textAlign = "center"; x.fillText(lab, (xa + xb) / 2, Math.min(ya, yb) - 14); x.font = "bold 10px -apple-system,sans-serif";
    }
    [[xa, ya], [xb, yb]].forEach(([px_, py]) => { x.fillStyle = "#ff9800"; x.beginPath(); x.arc(px_, py, 3, 0, 7); x.fill(); });
  });
  x.restore();
}

/* ---------- drawing tools ---------- */
function dKey() { return "cp-draw-" + ((S.view && S.view.coin) || ""); }
function loadDrawings() { PRO.draw = store(dKey(), []); }
function saveDrawings() { keep(dKey(), PRO.draw); }
function setTool(t) {
  PRO.tool = t === "cursor" || PRO.tool === t ? null : t; PRO.pend = null; PRO.hover = null;
  $("ov").classList.toggle("on", !!PRO.tool); paintBars(); paintOv();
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
    if (s.type === "trend" || s.type === "ray") { const L2 = (xb - xa) ** 2 + (yb - ya) ** 2 || 1, u = Math.max(0, Math.min(s.type === "ray" ? 50 : 1, ((pt.cx - xa) * (xb - xa) + (pt.cy - ya) * (yb - ya)) / L2));
      if (Math.hypot(pt.cx - (xa + u * (xb - xa)), pt.cy - (ya + u * (yb - ya))) < 14) return k; }
    else if (s.type === "fib") { if (pt.cx >= Math.min(xa, xb) - 8 && FIB.some(f => Math.abs(g.Y(s.b.p + (s.a.p - s.b.p) * f) - pt.cy) < 10)) return k; }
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
    if (!PRO.pend) { PRO.pend = { type: PRO.tool, a: { t: pt.t, p: pt.p } }; PRO.hover = { t: pt.t, p: pt.p }; paintBars(); paintOv(); return; }
    PRO.draw.push(Object.assign(PRO.pend, { b: { t: pt.t, p: pt.p } })); PRO.pend = null; saveDrawings(); setTool(null); drawView();
  });
  if (window.ResizeObserver) new ResizeObserver(paintOv).observe($("chart"));
}

/* ---------- the bars around the chart ---------- */
function paintBars() {
  const top = $("tvbar"), side = $("dtools"); if (!top || !side) return;
  const tfb = t => `<button class="${S.tf === t ? "on" : ""}" onclick="setTF('${t}')">${TFSHORT[t]}</button>`;
  const favs = PRO.fav.includes(S.tf) ? PRO.fav : PRO.fav.concat([S.tf]);
  top.innerHTML = `<div class="tfrow">${favs.map(tfb).join("")}<button class="dd" onclick="openMenu('tf',event)" title="כל טווחי הזמן">⌄</button></div>
    <span class="vsep"></span><button class="tb" onclick="openMenu('ind',event)">ƒx <span>אינדיקטורים</span></button>
    <button class="tb" onclick="openMenu('type',event)">${TYPES[PRO.type].split(" ")[0]} <span>${TYPES[PRO.type].split(" ").slice(1).join(" ")}</span></button>
    <span class="grow"></span><button class="tb" onclick="fitAll()" title="כל הגרף">↔︎</button><button class="tb" onclick="toggleFull()" title="מסך מלא">${PRO.full ? "✕" : "⛶"}</button>`;
  side.innerHTML = Object.entries(TOOLS).map(([k, [ic, n]]) => `<button class="${(PRO.tool || "cursor") === k ? "on" : ""}" onclick="setTool('${k}')" title="${n}">${ic}</button>`).join("")
    + `<button onclick="clearDrawings()" title="מחק את כל הציורים">🗑️</button>`;
  const hint = $("dhint");
  if (hint) { const t = PRO.tool; hint.textContent = !t ? "" : t === "erase" ? "הקש על ציור כדי למחוק אותו" : t === "hline" ? "הקש על הגרף במחיר שתרצה"
    : PRO.pend ? "הקש על הנקודה השנייה" : `${TOOLS[t][1]}: הקש על הנקודה הראשונה`; hint.hidden = !t; }
  if (PRO.menu) renderMenu();
}
function setTF(t) { S.tf = t; closeMenu(); paintBars(); loadView(true); }
function openMenu(kind, ev) { ev && ev.stopPropagation(); PRO.menu = PRO.menu === kind ? null : kind; PRO.menuAt = ev && ev.currentTarget.getBoundingClientRect(); renderMenu(); }
function closeMenu() { PRO.menu = null; const m = $("pmenu"); if (m) m.remove(); }
function renderMenu() {
  let m = $("pmenu"); if (!PRO.menu) { if (m) m.remove(); return; }
  if (!m) { m = document.createElement("div"); m.id = "pmenu"; m.className = "pmenu"; document.body.appendChild(m); m.addEventListener("click", e => e.stopPropagation()); }
  if (PRO.menu === "tf") m.innerHTML = `<div class="mh">טווח זמן <small>☆ = מועדף בסרגל</small></div>` + TFS.map(([t, n]) =>
    `<div class="mi ${S.tf === t ? "on" : ""}"><button class="lbl" onclick="setTF('${t}')">${n}</button><button class="star" onclick="toggleFav('${t}')">${PRO.fav.includes(t) ? "★" : "☆"}</button></div>`).join("");
  if (PRO.menu === "ind") m.innerHTML = `<div class="mh">אינדיקטורים ושכבות</div>` + Object.entries(IND_LBL).map(([k, [ic, n]]) =>
    `<label class="mi"><input type="checkbox" ${PRO.on[k] ? "checked" : ""} onchange="toggleInd('${k}')"><span>${ic} ${n}</span></label>`).join("");
  if (PRO.menu === "type") m.innerHTML = `<div class="mh">סוג גרף</div>` + Object.entries(TYPES).map(([k, n]) =>
    `<button class="mi ${PRO.type === k ? "on" : ""}" onclick="setType('${k}')">${n}</button>`).join("");
  const a = PRO.menuAt, W = Math.min(280, innerWidth - 16);
  m.style.width = W + "px";
  if (a) { m.style.top = Math.min(a.bottom + 6 + scrollY, scrollY + innerHeight - 60) + "px"; m.style.left = Math.max(8, Math.min(innerWidth - W - 8, a.left + a.width / 2 - W / 2)) + "px"; }
  if (PRO.full) { m.style.position = "fixed"; if (a) m.style.top = (a.bottom + 6) + "px"; } else m.style.position = "absolute";
}
document.addEventListener("click", () => PRO.menu && closeMenu());
function toggleFav(t) { PRO.fav = PRO.fav.includes(t) ? PRO.fav.filter(x => x !== t) : TFS.map(x => x[0]).filter(x => PRO.fav.includes(x) || x === t); keep("cp-fav", PRO.fav); paintBars(); }
function setType(k) { PRO.type = k; keep("cp-type", k); closeMenu(); rebuild(); }
function toggleInd(k) { PRO.on[k] = !PRO.on[k]; keep("cp-ind", PRO.on); rebuild(); }
function rebuild() { const r = S.chart && S.chart.timeScale().getVisibleLogicalRange(); buildChart(); drawView(); if (r) S.chart.timeScale().setVisibleLogicalRange(r); }
function toggleFull() {
  PRO.full = !PRO.full; document.querySelector(".chartcard").classList.toggle("full", PRO.full); document.body.classList.toggle("noscroll", PRO.full);
  closeMenu(); paintBars(); setTimeout(paintOv, 50);
}
document.addEventListener("keydown", e => {
  if (e.target && /input|textarea|select/i.test(e.target.tagName)) return;
  if (e.key === "Escape") { if (PRO.menu) closeMenu(); else if (PRO.tool) setTool(null); else if (PRO.full) toggleFull(); }
  const hot = { "1": "1m", "5": "5m", "h": "1h", "4": "4h", "d": "1d", "w": "1w" }[e.key];
  if (hot && !e.ctrlKey && !e.metaKey && !e.altKey) setTF(hot);
});
