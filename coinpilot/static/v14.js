/* CoinPilot v14: the "Pro" full chart on TradingView's open-source Lightweight Charts (Apache-2.0, lwc.js).
   It runs in our own page, so the agents draw straight onto it: trade lines (draggable SL / TP), the structure they
   trade from (order blocks, FVG, BOS / CHoCH, levels), past trades, scanner signals and your drawing tools.
   Candles, volume, EMA / BB and RSI / MACD panes are native chart series; our drawings sit on a canvas above it. */
"use strict";
const LW = { ch: null, cs: null, vol: null, ser: {}, pl: [], key: "", K: null, r: null, raf: 0, busy: false };

function lwTheme() {
  const d = document.documentElement.classList.contains("dark");
  return d ? { d, bg: "#131722", tx: "#d1d4dc", gr: "#1e222d", bd: "#2a2e39" } : { d, bg: "#ffffff", tx: "#131722", gr: "#f0f3fa", bd: "#e0e3eb" };
}
const LW_PF = { type: "custom", minMove: 1e-8, formatter: p => fmt(p) };

/* (re)build the chart when the coin, timeframe, theme or the indicator set changes */
function lwEnsure() {
  const box = document.getElementById("cvlw"); if (!box || !window.LightweightCharts) return false;
  const th = lwTheme(), osc = IND.oscs();
  const key = [V.coin, V.tf, th.d, !!IND.on.ema, !!IND.on.bb, osc.join("+")].join("|");
  if (LW.ch && LW.key === key) return true;
  if (LW.ch) { LW.ch.remove(); LW.ch = null; }
  const LC = LightweightCharts;
  LW.key = key; LW.K = null; LW.ser = {}; LW.pl = [];
  LW.ch = LC.createChart(box, {
    autoSize: true,
    layout: { background: { type: "solid", color: th.bg }, textColor: th.tx, fontSize: 11, fontFamily: "-apple-system,Segoe UI,Roboto,sans-serif",
      panes: { separatorColor: th.bd, separatorHoverColor: "#2962ff33", enableResize: true } },
    grid: { vertLines: { color: th.gr }, horzLines: { color: th.gr } },
    rightPriceScale: { borderColor: th.bd, scaleMargins: { top: 0.08, bottom: 0.18 } },
    timeScale: { borderColor: th.bd, timeVisible: V_TFSEC[V.tf] < 86400, secondsVisible: false, rightOffset: V_MARGIN, barSpacing: 7,
      minBarSpacing: 0.4, tickMarkFormatter: t => vTimeLabel(t) },
    crosshair: { mode: LC.CrosshairMode.Normal },
    localization: { timeFormatter: t => vTimeLabel(t, true), priceFormatter: p => fmt(p) },
  });
  LW.cs = LW.ch.addSeries(LC.CandlestickSeries, { upColor: "#089981", downColor: "#f23645", borderVisible: false,
    wickUpColor: "#089981", wickDownColor: "#f23645", priceFormat: LW_PF });
  LW.vol = LW.ch.addSeries(LC.HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
  LW.ch.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  const line = (color, pane, o) => LW.ch.addSeries(LC.LineSeries, Object.assign({ color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
    crosshairMarkerVisible: false, priceFormat: LW_PF }, o || {}), pane || 0);
  if (IND.on.ema) { LW.ser.ema9 = line("#2962ff", 0, { title: "EMA 9" }); LW.ser.ema21 = line("#ff9800", 0, { title: "EMA 21" }); }
  if (IND.on.bb) { LW.ser.bbU = line("#2196f3"); LW.ser.bbL = line("#2196f3"); LW.ser.bbM = line("#ff5252", 0, { lineStyle: 2 }); }
  osc.forEach((k, j) => {
    const pane = j + 1;
    if (k === "rsi") {
      LW.ser.rsi = line("#7e57c2", pane, { lineWidth: 1.5, lastValueVisible: true, title: "RSI 14", priceFormat: { type: "price", precision: 1, minMove: 0.1 } });
      [70, 30].forEach(v => LW.ser.rsi.createPriceLine({ price: v, color: "#b2b5be", lineWidth: 1, lineStyle: 2, axisLabelVisible: false }));
    } else {
      LW.ser.hist = LW.ch.addSeries(LC.HistogramSeries, { priceLineVisible: false, lastValueVisible: false, priceFormat: LW_PF }, pane);
      LW.ser.macd = line("#2962ff", pane, { title: "MACD" }); LW.ser.sig = line("#ff6d00", pane, { title: "Signal" });
    }
  });
  LW.ch.panes().forEach((p, i) => p.setStretchFactor(i ? 1 : 4));
  LW.ch.timeScale().subscribeVisibleLogicalRangeChange(lwRange);
  LW.ch.subscribeCrosshairMove(p => {
    V.hover = p && p.point && p.logical != null ? Math.round(p.logical) : -1;
    vQuote(); lwOverlay();
  });
  return true;
}

/* candles + volume + indicators from V.K (the same arrays the rest of the app uses) */
function lwSet() {
  const K = V.K; LW.K = K;
  LW.cs.setData(K.map(k => ({ time: k[0], open: k[1], high: k[2], low: k[3], close: k[4] })));
  LW.vol.setData(K.map(k => ({ time: k[0], value: k[5] || 0, color: k[4] >= k[1] ? "#08998150" : "#f2364550" })));
  const d = IND.calc(K), arr = (a, f) => { const o = []; for (let i = 0; i < K.length; i++) if (a[i] != null && isFinite(a[i])) o.push(f ? f(i, a[i]) : { time: K[i][0], value: a[i] }); return o; };
  ["ema9", "ema21", "bbU", "bbL", "bbM", "rsi", "macd", "sig"].forEach(k => LW.ser[k] && LW.ser[k].setData(arr(d[k])));
  if (LW.ser.hist) LW.ser.hist.setData(arr(d.hist, (i, v) => ({ time: K[i][0], value: v,
    color: v >= 0 ? (v >= (d.hist[i - 1] || 0) ? "#26a69a" : "#b2dfdb") : (v <= (d.hist[i - 1] || 0) ? "#ef5350" : "#ffcdd2") })));
}

/* your and the agents' trade lines + alerts, as native price lines with labels on the price axis */
function lwLines() {
  LW.pl.forEach(l => { try { LW.cs.removePriceLine(l); } catch (e) {} }); LW.pl = [];
  const add = (price, color, title, style, w) => { if (price > 0) LW.pl.push(LW.cs.createPriceLine({ price, color, title, lineWidth: w || 1, lineStyle: style == null ? 2 : style, axisLabelVisible: true })); };
  (V.pos || []).forEach(p => {
    const who = p.opened_by === "you" ? "YOU" : (p.opened_by || "agent"), mine = p.opened_by === "you" ? " ⇅" : "";
    const q = V.drag && V.drag.p.id === p.id ? Object.assign({}, p, { [V.drag.k]: V.drag.v }) : p;
    const hot = k => V.drag && V.drag.p.id === p.id && V.drag.k === k;
    add(q.tp, "#089981", `${who} TP${mine}`, hot("tp") ? 0 : 2, hot("tp") ? 2 : 1);
    add(q.sl, "#f23645", `${who} SL${mine}`, hot("sl") ? 0 : 2, hot("sl") ? 2 : 1);
    if (p.status === "pending") add(p.entry, "#7c4dff", `LIMIT ${p.side > 0 ? "BUY" : "SELL"}`, 0);
    else add(p.entry, p.side > 0 ? "#2962ff" : "#f23645", `${who} ${p.side > 0 ? "LONG" : "SHORT"}${p.trail ? " · trail" : ""}`, 0, 2);
  });
  (V.al || []).forEach(a => add(a.price, "#ff9800", "🔔 alert", 1));
}

/* keep V.i0 / V.i1 (bar indexes, used by the rest of the viewer) and the chart's visible range in step */
function lwApplyRange() {
  const ts = LW.ch.timeScale(), fr = LW.r ? LW.r.from - LW.r.i0 : 0, want = { from: V.i0 + fr, to: V.i1 + fr }, cur = ts.getVisibleLogicalRange();
  if (!cur || Math.abs(cur.from - want.from) > 0.5 || Math.abs(cur.to - want.to) > 0.5) ts.setVisibleLogicalRange(want);
}
function lwRange(r) {
  if (!r || V.mode !== "lw" || !V.K.length) return;
  V.i0 = Math.max(0, Math.round(r.from)); V.i1 = Math.max(V.i0 + 1, Math.round(r.to)); LW.r = { from: r.from, to: r.to, i0: V.i0 };
  const L = V.K.length - 1, go = document.getElementById("cvgo");
  if (go) go.classList.toggle("on", r.to < L - 1 || !!V.end || r.to - L > Math.max(V_MARGIN * 2, (r.to - r.from) * 0.3));
  if (!LW.busy && !V.loading) {
    if (r.from < 15 && V.older) setTimeout(vLoadOlder, 0);                  // reached the left edge: load older history
    else if (V.end && V.newer && r.to >= L - 2) setTimeout(vLoadNewer, 0);  // history mode: keep loading towards "now"
  }
  lwOverlay();
}

/* called by vDraw() whenever the viewer is in "Pro" mode */
function lwDraw() {
  if (!V.open) return;
  vQuote();
  if (V.K.length < 2 || !lwEnsure()) { lwOverlay(); return; }
  LW.busy = true;
  try {
    if (V.K !== LW.K) lwSet();
    lwLines(); lwApplyRange();
    if (V.lwAuto) { V.lwAuto = false; LW.ch.priceScale("right").applyOptions({ autoScale: true }); }
  } finally { LW.busy = false; }
  lwOverlay();
}

/* ---------- the agents' layer: a canvas over the price pane ---------- */
function lwOverlay() { if (!LW.raf) LW.raf = requestAnimationFrame(() => { LW.raf = 0; lwPaint(); }); }
function lwPaint() {
  const cv = document.getElementById("cvlwo"); if (!cv || V.mode !== "lw" || !V.open) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  const K = V.K; if (!LW.ch || K.length < 2 || LW.K !== K) return;
  const ts = LW.ch.timeScale(), r = ts.getVisibleLogicalRange(); if (!r) return;
  const pw = ts.width(), ph = LW.ch.paneSize(0).height, sec = V_TFSEC[V.tf], L = K.length - 1;
  const X = i => { const c = ts.logicalToCoordinate(i); return c == null ? -1e4 : c; };
  const Y = p => { const c = LW.cs.priceToCoordinate(p); return c == null ? -1e4 : c; };
  const S0 = Math.max(0, Math.floor(r.from)), S1 = Math.max(S0 + 1, Math.ceil(r.to)), E = Math.min(L, S1);
  const cw = Math.abs(X(S0 + 1) - X(S0)) || 6, tsAt = i => i <= L ? K[i][0] : K[L][0] + (i - L) * sec;
  // the drawing tools (vToolAt / shapeHit) read the geometry from here, same as on the classic chart
  document.getElementById("cvc")._v = { X, Y, cw, S0, S1, w, h, AXW: w - pw, AXH: 0, top: 0, bot: ph, mn: 0, mx: 0,
    P: yy => { const p = LW.cs.coordinateToPrice(yy); return p == null ? 0 : p; },
    I: cx => { const l = ts.coordinateToLogical(cx); return l == null ? 0 : Math.max(0, Math.round(l)); } };
  if (E < S0) return;
  x.save(); x.beginPath(); x.rect(0, 0, pw, ph); x.clip();
  smcDraw(x, K, S0, E, X, Y, pw, cw);
  drawShapes(x, V.draw || [], t => tsIndex(K, t, sec), X, Y, 0, pw, V.dpend);
  histDraw(x, K, sec, S0, S1, X, Y, pw);
  vRulerDraw(x, X, Y, tsAt);
  x.restore();
  const lg = document.getElementById("cvleg");
  if (lg) { const t = [smcLegend(), histLegend()].filter(Boolean); lg.innerHTML = t.map(z => `<div>${esc(z)}</div>`).join(""); lg.style.display = t.length ? "" : "none"; }
}

/* ---------- gestures on top of the library: drag your SL / TP, drawing tools ---------- */
function lwGestures() {
  const box = document.getElementById("cvlw"), ov = document.getElementById("cvlwo"); if (!box || box._g) return; box._g = 1;
  const rel = (el, e) => { const r = el.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const Y = p => { const c = LW.cs && LW.cs.priceToCoordinate(p); return c == null ? -1e9 : c; };
  const mine = () => (V.pos || []).filter(p => p.opened_by === "you");
  let grab = false;
  const block = e => { if (grab) { e.stopPropagation(); if (e.cancelable) e.preventDefault(); } };
  box.addEventListener("pointerdown", e => {
    if (V.mode !== "lw" || !LW.ch || V.tool) return;
    const [cx, cy] = rel(box, e); if (cx > LW.ch.timeScale().width() || cy > LW.ch.paneSize(0).height) return;
    const hit = lineHit(mine(), Y, cy, e.pointerType === "mouse" ? 7 : 16); if (!hit) return;
    grab = true; V.drag = { p: hit.p, k: hit.k, v: hit.p[hit.k] };
    LW.ch.applyOptions({ handleScroll: false, handleScale: false });
    block(e); lwLines();
  }, true);
  ["mousedown", "touchstart", "mousemove", "touchmove"].forEach(t => box.addEventListener(t, block, { capture: true, passive: false }));
  window.addEventListener("pointermove", e => {
    if (!grab || !V.drag || !LW.cs) {
      if (V.mode === "lw" && LW.ch && e.pointerType === "mouse" && !V.tool && e.target && box.contains(e.target)) {
        const [, cy] = rel(box, e); box.style.cursor = lineHit(mine(), Y, cy, 7) ? "ns-resize" : "";
      }
      return;
    }
    const p = LW.cs.coordinateToPrice(rel(box, e)[1]); if (p != null && p > 0) { V.drag.v = p; lwLines(); }
  });
  const drop = () => {
    if (!grab) return; grab = false;
    const d = V.drag; V.drag = null;
    if (LW.ch) LW.ch.applyOptions({ handleScroll: true, handleScale: true });
    if (d && d.v !== d.p[d.k]) { d.p[d.k] = d.v; commitLine(Object.assign({ coin: V.coin }, d.p), d.k, +d.v.toPrecision(8)); }
    lwLines();
  };
  window.addEventListener("pointerup", drop); window.addEventListener("pointercancel", drop);
  // drawing tools: while a tool is on, the overlay takes the taps (like TradingView's drawing mode)
  let t0 = null;
  ov.addEventListener("pointerdown", e => { t0 = [e.clientX, e.clientY]; });
  ov.addEventListener("pointerup", e => {
    if (!t0 || !V.tool) return; const moved = Math.hypot(e.clientX - t0[0], e.clientY - t0[1]); t0 = null;
    if (moved < 8) { const [cx, cy] = rel(ov, e); vToolAt(cx, cy); }
  });
  ov.addEventListener("wheel", e => { if (V.tool) e.preventDefault(); }, { passive: false });
  ["pointermove", "wheel", "touchmove"].forEach(t => box.addEventListener(t, lwOverlay, { passive: true }));
  if (window.ResizeObserver) new ResizeObserver(lwOverlay).observe(box);
}
/* the drawing overlay only catches taps while a tool is selected */
function lwToolMode() { const ov = document.getElementById("cvlwo"); if (ov) ov.classList.toggle("on", !!V.tool && V.mode === "lw"); }

Object.assign(window, { lwDraw, lwOverlay, lwGestures, lwToolMode, LW });
