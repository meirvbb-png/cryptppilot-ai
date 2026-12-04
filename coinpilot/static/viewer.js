/* CoinPilot — full-screen chart for any coin: timeframe, range, year / date jump, zoom + pan,
   crosshair, your and the agents' trade lines, BUY / SELL. Pure canvas, no libraries. */
"use strict";
const V = { open: false, coin: "BTC", tf: "1h", end: 0, bars: 400, K: [], src: "", pos: [], i0: 0, i1: 0,
  loading: false, older: true, hover: -1, timer: null, err: "" };
const V_TFS = ["1m", "5m", "15m", "30m", "1h", "4h", "1D", "1W", "1M"];
const V_TFSEC = { "1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1D": 86400, "1W": 604800, "1M": 2592000 };
const V_RANGES = [["1D", "5m", 288], ["5D", "15m", 480], ["1M", "1h", 720], ["3M", "4h", 540], ["6M", "1D", 183],
  ["1Y", "1D", 365], ["5Y", "1W", 260], ["All", "1M", 200]];
const V_FIRST_YEAR = 2017;

function vEl() {
  let el = document.getElementById("cview");
  if (el) return el;
  const yNow = new Date().getUTCFullYear(), years = [];
  for (let y = yNow; y >= V_FIRST_YEAR; y--) years.push(y);
  el = document.createElement("div");
  el.id = "cview";
  el.innerHTML = `
    <div class="cvh">
      <button class="cvx" onclick="closeChart()" title="Back">‹</button>
      <select id="cvcoin" onchange="openChart(this.value)"></select>
      <input id="cvany" placeholder="any coin…" onkeydown="if(event.key==='Enter'&&this.value.trim()){openChart(this.value.trim());this.value=''}">
      <div class="cvq num" id="cvq"></div>
      <span class="sp"></span>
      <button class="cvx" onclick="closeChart()" title="Close">✕</button>
    </div>
    <div class="cvbar">
      <div class="seg" id="cvtf">${V_TFS.map(t => `<button data-tf="${t}" onclick="vSetTf('${t}')">${t}</button>`).join("")}</div>
      <div class="seg" id="cvrg">${V_RANGES.map(r => `<button data-rg="${r[0]}" onclick="vRange('${r[0]}')">${r[0]}</button>`).join("")}</div>
      <label class="cvlab">Year <select id="cvyear" onchange="vYear(this.value)"><option value="">—</option>${years.map(y => `<option>${y}</option>`).join("")}</select></label>
      <label class="cvlab">Date <input type="date" id="cvdate" onchange="vDate(this.value)"></label>
      <button class="cvnow" onclick="vNow()">● Live</button>
      <button class="cvind" onclick="indMenu(event)">ƒx Indicators</button>
      <div class="seg" id="cvdraw" title="Drawing tools — saved per coin">
        <button data-t="trend" onclick="vTool('trend')">╱ Trend</button><button data-t="hline" onclick="vTool('hline')">― Level</button>
        <button data-t="erase" onclick="vTool('erase')">⌫ Erase</button><button onclick="vClearDraw()">🗑</button></div>
    </div>
    <div class="cvbody"><canvas id="cvc"></canvas><div class="cvmsg" id="cvmsg"></div>
      <div class="cvzoom"><button title="Zoom out" onclick="vZoom(1.25,1)">−</button><button title="Zoom in" onclick="vZoom(0.8,1)">+</button>
        <button title="Reset view" onclick="vFit()">⟲</button><button class="au" id="cvauto" title="Auto-scale prices" onclick="vAuto()">A</button></div></div>
    <div class="cvf">
      <span class="cvsrc" id="cvsrc"></span><span class="sp"></span>
      <button class="cval" onclick="addAlert(V.coin, V.K.length ? V.K[V.K.length - 1][4] : null)">🔔 Alert</button>
      <span class="cvamt" id="cvamt"></span>
      <button class="s" onclick="vTrade('short')">SELL</button><button class="bu" onclick="vTrade('long')">BUY</button>
    </div>`;
  document.body.appendChild(el);
  const cv = document.getElementById("cvc");
  vGestures(cv);
  window.addEventListener("resize", () => V.open && vDraw());
  window.addEventListener("keydown", e => { if (V.open && e.key === "Escape") closeChart(); });
  window.addEventListener("popstate", () => { if (V.open) closeChart(true); });
  return el;
}

/* ---------- open / close / load ---------- */
function openChart(coin) {
  coin = String(coin || "").toUpperCase().replace(/[^A-Z0-9]/g, "").replace(/USDT$/, "");
  if (!coin) return;
  const el = vEl();
  const was = V.open;
  V.open = true; V.coin = coin; V.err = "";
  el.classList.add("on"); document.body.classList.add("cvopen");
  if (!was) { try { history.pushState({ cv: 1 }, ""); } catch (e) {} }
  if (window.S) S.pin = coin;
  if (!was || V.dcoin !== coin) { V.dcoin = coin; V.draw = DRAW[coin] || []; V.dpend = null; vLoadDraw(coin); }
  vLoad(true);
  clearInterval(V.timer);
  V.timer = setInterval(() => { if (V.open && !V.end && !V.loading) vLoad(false, true); }, 15000);
}
function closeChart(fromPop) {
  V.open = false; clearInterval(V.timer);
  const el = document.getElementById("cview"); if (el) el.classList.remove("on");
  document.body.classList.remove("cvopen");
  if (!fromPop) { try { if (history.state && history.state.cv) history.back(); } catch (e) {} }
  if (window.paint && window.S && S.snap) paint();
}
async function vFetch(end, bars) {
  const r = await fetch(`/api/chart/${encodeURIComponent(V.coin)}?tf=${V.tf}&bars=${bars}&end=${end || 0}&pf=${(window.S && S.pf) || 1}`);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "no data");
  return d;
}
async function vLoad(reset, quiet) {
  if (V.loading) return;
  V.loading = true; if (!quiet) vMsg("loading " + V.coin + " · " + V.tf + "…");
  vChrome();
  try {
    const d = await vFetch(V.end, V.bars);
    const keepView = !reset && V.K.length && V.i1 >= V.K.length - 1;
    const span = V.i1 - V.i0;
    V.K = d.candles; V.src = d.source; V.pos = d.positions || []; V.al = d.alerts || []; V.older = true; V.err = "";
    if (reset) V.yr = null;
    if (reset || !keepView) { V.i1 = V.K.length - 1; V.i0 = Math.max(0, V.i1 - Math.min(V.K.length - 1, vDefaultSpan())); }
    else { V.i1 = V.K.length - 1; V.i0 = Math.max(0, V.i1 - span); }
    vMsg("");
  } catch (e) { V.err = e.message; if (!quiet) { V.K = []; vMsg(e.message); } }
  V.loading = false; vChrome(); vDraw();
}
async function vLoadOlder() {
  if (V.loading || !V.older || !V.K.length) return;
  V.loading = true;
  try {
    const d = await vFetch(V.K[0][0] - 1, 400);
    const old = d.candles.filter(k => k[0] < V.K[0][0]);
    if (!old.length) V.older = false;
    else { V.K = old.concat(V.K); V.i0 += old.length; V.i1 += old.length; }
  } catch (e) { V.older = false; }
  V.loading = false; vDraw();
}
function vDefaultSpan() { const w = (document.getElementById("cvc") || {}).clientWidth || 800; return Math.max(40, Math.min(V.K.length, Math.round(w / 7))); }

/* ---------- controls ---------- */
function vSetTf(tf) { V.tf = tf; V.bars = tf === "1M" ? 200 : 500; vLoad(true); }
function vRange(k) { const r = V_RANGES.find(z => z[0] === k); if (!r) return; V.tf = r[1]; V.bars = r[2]; V.end = 0; V.rg = k; vLoad(true).then(() => { V.i0 = 0; vDraw(); }); }
function vYear(y) {
  if (!y) return;
  const endTs = Math.floor(Date.UTC(+y + 1, 0, 1) / 1000) - 1;
  V.end = endTs >= Date.now() / 1000 ? 0 : endTs; V.tf = "1D"; V.bars = 366; V.rg = "";
  vLoad(true).then(() => { V.i0 = Math.max(0, V.K.findIndex(k => k[0] >= Date.UTC(+y, 0, 1) / 1000)); vDraw(); });
}
function vDate(v) {
  if (!v) return;
  const t = Math.floor(Date.parse(v + "T23:59:59Z") / 1000);
  V.end = t >= Date.now() / 1000 ? 0 : t; V.rg = "";
  if (V.tf === "1M" || V.tf === "1W") V.tf = "1D";
  V.bars = 400; vLoad(true);
}
function vNow() { V.end = 0; V.rg = ""; document.getElementById("cvyear").value = ""; document.getElementById("cvdate").value = ""; vLoad(true); }
async function vTrade(side) {
  if (window.openTrade) { await openTrade(V.coin, side); }
  vLoad(false, true);
}

function vChrome() {
  const sel = document.getElementById("cvcoin"); if (!sel) return;
  const coins = (window.S && S.snap ? S.snap.coins.map(c => c.coin) : []);
  if (!coins.includes(V.coin)) coins.push(V.coin);
  const key = coins.join(",");
  if (sel.dataset.k !== key) { sel.innerHTML = coins.map(c => `<option value="${c}">${c}USDT</option>`).join(""); sel.dataset.k = key; }
  sel.value = V.coin;
  document.querySelectorAll("#cvtf button").forEach(b => b.classList.toggle("on", b.dataset.tf === V.tf));
  document.querySelectorAll("#cvrg button").forEach(b => b.classList.toggle("on", b.dataset.rg === V.rg));
  const live = !V.end;
  const nb = document.querySelector(".cvnow"); nb.classList.toggle("on", live); nb.textContent = live ? "● Live" : "↦ Back to live";
  document.getElementById("cvsrc").textContent = V.src ? `${V.coin}USDT · ${V.tf} · ${V.src}${live ? " · live" : " · history to " + new Date(V.end * 1000).toISOString().slice(0, 10)}` : "";
  const amt = window.S ? `$${S.amount} ×${S.lev}` : "";
  document.getElementById("cvamt").textContent = amt;
}
function vMsg(t) { const m = document.getElementById("cvmsg"); if (m) { m.textContent = t; m.style.display = t ? "flex" : "none"; } }

/* ---------- drawing ---------- */
function vTimeLabel(ts, full) {
  const d = new Date(ts * 1000), p = n => String(n).padStart(2, "0");
  const mon = d.toLocaleString("en-US", { month: "short" });
  if (full) {
    const date = `${p(d.getDate())} ${mon} ${d.getFullYear()}`;
    return V_TFSEC[V.tf] >= 86400 ? date : `${date} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  const sec = V_TFSEC[V.tf];
  if (sec >= 2592000) return String(d.getFullYear());
  if (sec >= 86400) return d.getMonth() === 0 && d.getDate() <= 7 ? String(d.getFullYear()) : `${d.getDate()} ${mon}`;
  if (d.getHours() === 0 && d.getMinutes() === 0) return `${d.getDate()} ${mon}`;
  return `${p(d.getHours())}:${p(d.getMinutes())}`;
}
function vDraw() {
  const cv = document.getElementById("cvc"); if (!cv || !V.open) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  cv.width = w * dpr; cv.height = h * dpr;
  const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  const K = V.K; cv._v = null;
  vQuote();
  if (K.length < 2) return;
  V.i0 = Math.max(0, Math.min(V.i0, K.length - 2)); V.i1 = Math.max(V.i0 + 1, Math.min(V.i1, K.length - 1));
  const S0 = V.i0, S1 = V.i1, n = S1 - S0 + 1, vis = K.slice(S0, S1 + 1);
  const OS = IND.oscs(), oscH = Math.max(60, h * 0.16);
  const AXW = 64, AXH = 22, top = 10, volH = OS.length ? Math.max(24, h * 0.07) : Math.max(30, h * 0.13), bot = h - AXH - volH - 6 - OS.length * oscH;
  let mn = Math.min(...vis.map(k => k[3])), mx = Math.max(...vis.map(k => k[2]));
  const pad = (mx - mn) * 0.07 || mx * 0.01; mn -= pad; mx += pad;
  if (V.drag && !V.yr) { V.yr = { mn, mx }; V.drag.froze = true; }            // freeze the scale while a line is dragged
  if (V.yr) { mn = V.yr.mn; mx = V.yr.mx; }
  const ab = document.getElementById("cvauto"); if (ab) ab.classList.toggle("on", !V.yr);
  const Y = p => top + (mx - p) / (mx - mn || 1) * (bot - top);
  const cw = (w - AXW) / n, bw = Math.max(1, cw * 0.7);
  const X = i => (i - S0) * cw + cw / 2;
  cv._v = { X, Y, cw, S0, S1, w, h, AXW, AXH, top, bot, mn, mx, P: yy => mx - (yy - top) / (bot - top) * (mx - mn) };
  // grid + price axis
  x.font = "11px -apple-system,Segoe UI,sans-serif"; x.textBaseline = "middle";
  const steps = 6;
  for (let i = 0; i <= steps; i++) {
    const p = mn + (mx - mn) * i / steps, yy = Y(p);
    x.strokeStyle = "#f0f3fa"; x.beginPath(); x.moveTo(0, yy); x.lineTo(w - AXW, yy); x.stroke();
    x.fillStyle = "#787b86"; x.textAlign = "left"; x.fillText(fmt(p), w - AXW + 6, yy);
  }
  // time axis
  const every = Math.max(1, Math.round(90 / cw));
  x.textAlign = "center"; x.fillStyle = "#787b86";
  for (let i = S0; i <= S1; i++) {
    if ((i % every) !== 0) continue;
    const xx = X(i);
    x.strokeStyle = "#f0f3fa"; x.beginPath(); x.moveTo(xx, top); x.lineTo(xx, h - AXH); x.stroke();
    x.fillText(vTimeLabel(K[i][0]), xx, h - AXH / 2);
  }
  x.strokeStyle = "#e0e3eb";
  x.beginPath(); x.moveTo(w - AXW + .5, 0); x.lineTo(w - AXW + .5, h); x.stroke();
  x.beginPath(); x.moveTo(0, h - AXH + .5); x.lineTo(w, h - AXH + .5); x.stroke();
  // volume
  const vmax = Math.max(...vis.map(k => k[5] || 0)) || 1;
  for (let i = S0; i <= S1; i++) {
    const k = K[i], up = k[4] >= k[1], vh = (k[5] || 0) / vmax * volH;
    x.fillStyle = up ? "#08998140" : "#f2364540"; x.fillRect(X(i) - bw / 2, bot + 6 + volH - vh, bw, vh);
  }
  // indicators over all loaded candles so they don't restart at the left edge
  const ID = IND.calc(K);
  x.save(); x.beginPath(); x.rect(0, 0, w - AXW, bot); x.clip(); IND.overlay(x, ID, S0, S1, X, Y); x.restore();
  OS.forEach((k, j) => IND.osc(x, k, ID, S0, S1, X, 0, w - AXW, bot + 6 + volH + j * oscH, oscH, false));
  x.lineWidth = 1;
  // candles (clipped to the price pane)
  x.save(); x.beginPath(); x.rect(0, 0, w - AXW, bot + 4); x.clip();
  for (let i = S0; i <= S1; i++) {
    const k = K[i], up = k[4] >= k[1], col = up ? "#089981" : "#f23645";
    x.strokeStyle = col; x.fillStyle = col;
    x.beginPath(); x.moveTo(X(i), Y(k[2])); x.lineTo(X(i), Y(k[3])); x.stroke();
    const yo = Y(k[1]), yc = Y(k[4]);
    x.fillRect(X(i) - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yc - yo)));
  }
  x.restore();
  // trade lines (yours + the agents') with right-axis tags
  const tag = (p, col, label) => {
    if (!p || p < mn || p > mx) return;
    const yy = Y(p);
    x.strokeStyle = col; x.setLineDash([5, 4]); x.beginPath(); x.moveTo(0, yy); x.lineTo(w - AXW, yy); x.stroke(); x.setLineDash([]);
    x.font = "bold 10px -apple-system,sans-serif"; const tw = x.measureText(label).width + 10;
    x.fillStyle = col; x.fillRect(w - AXW - tw - 2, yy - 8, tw, 16);
    x.fillStyle = "#fff"; x.textAlign = "left"; x.fillText(label, w - AXW - tw + 3, yy);
  };
  V.pos.forEach(p => {
    const who = p.opened_by === "you" ? "YOU" : (p.opened_by || "agent");
    const q = V.drag && V.drag.p.id === p.id ? Object.assign({}, p, { [V.drag.k]: V.drag.v }) : p;
    const mine = p.opened_by === "you" ? " ⇅" : "";
    tag(q.tp, "#089981", `${who} TP${mine}${V.drag && V.drag.p.id === p.id && V.drag.k === "tp" ? " " + fmt(q.tp) : ""}`);
    tag(q.sl, "#f23645", `${who} SL${mine}${V.drag && V.drag.p.id === p.id && V.drag.k === "sl" ? " " + fmt(q.sl) : ""}`);
    if (p.status === "pending") tag(p.entry, "#7c4dff", `LIMIT ${p.side > 0 ? "BUY" : "SELL"} ${fmt(p.entry)}`);
    else tag(p.entry, p.side > 0 ? "#2962ff" : "#f23645", `${who} ${p.side > 0 ? "LONG" : "SHORT"}${p.trail ? " · trail" : ""}`);
  });
  (V.al || []).forEach(a => tag(a.price, "#ff9800", `🔔 ${fmt(a.price)}`));
  x.save(); x.beginPath(); x.rect(0, 0, w - AXW, bot); x.clip();
  drawShapes(x, V.draw || [], ts => tsIndex(K, ts, V_TFSEC[V.tf]), X, Y, 0, w - AXW, V.dpend);
  x.restore();
  // last price tag
  const last = K[K.length - 1], lup = last[4] >= last[1];
  if (last[4] >= mn && last[4] <= mx) {
    const yy = Y(last[4]);
    x.strokeStyle = lup ? "#089981" : "#f23645"; x.setLineDash([1, 2]); x.beginPath(); x.moveTo(0, yy); x.lineTo(w - AXW, yy); x.stroke(); x.setLineDash([]);
    x.fillStyle = lup ? "#089981" : "#f23645"; x.fillRect(w - AXW + 1, yy - 9, AXW - 2, 18);
    x.fillStyle = "#fff"; x.font = "bold 11px -apple-system,sans-serif"; x.textAlign = "left"; x.fillText(fmt(last[4]), w - AXW + 5, yy);
  }
  // crosshair
  if (V.hover >= S0 && V.hover <= S1 && cv._hy != null) {
    const xx = X(V.hover), yy = Math.max(top, Math.min(h - AXH, cv._hy));
    x.strokeStyle = "#9598a1"; x.setLineDash([4, 4]);
    x.beginPath(); x.moveTo(xx, 0); x.lineTo(xx, h - AXH); x.stroke();
    x.beginPath(); x.moveTo(0, yy); x.lineTo(w - AXW, yy); x.stroke(); x.setLineDash([]);
    if (yy <= bot) {
      const p = mx - (yy - top) / (bot - top) * (mx - mn);
      x.fillStyle = "#131722"; x.fillRect(w - AXW + 1, yy - 9, AXW - 2, 18);
      x.fillStyle = "#fff"; x.font = "11px -apple-system,sans-serif"; x.textAlign = "left"; x.fillText(fmt(p), w - AXW + 5, yy);
    }
    const lab = vTimeLabel(K[V.hover][0], true); x.font = "11px -apple-system,sans-serif";
    const tw = x.measureText(lab).width + 12;
    x.fillStyle = "#131722"; x.fillRect(Math.max(0, Math.min(w - AXW - tw, xx - tw / 2)), h - AXH + 1, tw, AXH - 2);
    x.fillStyle = "#fff"; x.textAlign = "center"; x.fillText(lab, Math.max(tw / 2, Math.min(w - AXW - tw / 2, xx)), h - AXH / 2);
  }
  if (S0 === 0 && V.older && !V.loading) vLoadOlder();
}
function vQuote() {
  const q = document.getElementById("cvq"); if (!q) return;
  const K = V.K; if (!K.length) { q.innerHTML = ""; return; }
  const i = V.hover >= 0 && V.hover < K.length ? V.hover : K.length - 1, k = K[i];
  const prev = i > 0 ? K[i - 1][4] : k[1], ch = (k[4] - prev) / prev * 100, cls = ch >= 0 ? "up" : "dn";
  q.innerHTML = `<b>${V.coin}USDT</b> <span class="mut">${vTimeLabel(k[0], true)}</span>
    <span>O <b class="${cls}">${fmt(k[1])}</b></span><span>H <b class="${cls}">${fmt(k[2])}</b></span>
    <span>L <b class="${cls}">${fmt(k[3])}</b></span><span>C <b class="${cls}">${fmt(k[4])}</b></span>
    <span class="${cls}">${ch >= 0 ? "+" : ""}${ch.toFixed(2)}%</span>`;
}

/* ---------- zoom / pan / crosshair (mouse + touch) ---------- */
function vAuto() { V.yr = null; vDraw(); }
function vFit() { V.yr = null; V.i1 = V.K.length - 1; V.i0 = Math.max(0, V.i1 - vDefaultSpan()); vDraw(); }
function vYScale(r0, dy) { const f = Math.exp(dy * 0.005), c = (r0.mn + r0.mx) / 2, h = (r0.mx - r0.mn) / 2 * f; return { mn: c - h, mx: c + h }; }
function vZoom(factor, anchorFrac) {
  const span = V.i1 - V.i0, ns = Math.max(8, Math.min(V.K.length - 1, Math.round(span * factor)));
  const a = V.i0 + span * anchorFrac;
  V.i0 = Math.round(a - ns * anchorFrac); V.i1 = V.i0 + ns;
  if (V.i1 > V.K.length - 1) { V.i1 = V.K.length - 1; V.i0 = V.i1 - ns; }
  if (V.i0 < 0) { V.i0 = 0; V.i1 = Math.min(V.K.length - 1, ns); }
  vDraw();
}
function vPan(dxBars) {
  const span = V.i1 - V.i0;
  V.i0 = Math.max(0, Math.min(V.K.length - 1 - span, V.i0 - dxBars)); V.i1 = V.i0 + span; vDraw();
}
function vGestures(cv) {
  let drag = null, pinch = null;
  const idx = cx => { const v = cv._v; if (!v) return -1; return Math.max(v.S0, Math.min(v.S1, Math.floor(cx / v.cw) + v.S0)); };
  const rel = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  cv.addEventListener("wheel", e => {
    e.preventDefault(); const [cx, cy] = rel(e), v = cv._v; if (!v) return;
    if (cx > v.w - v.AXW) { V.yr = vYScale(V.yr || { mn: v.mn, mx: v.mx }, e.deltaY > 0 ? 30 : -30); vDraw(); return; }
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) vPan(-e.deltaX / v.cw);
    else vZoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, Math.min(1, cx / (v.w - v.AXW)));
  }, { passive: false });
  const mineList = () => V.pos.filter(p => p.opened_by === "you");
  const grab = (cx, cy) => {
    const v = cv._v; if (!v || cx > v.w - v.AXW) return false;
    const hit = lineHit(mineList(), v.Y, cy, 12); if (!hit) return false;
    V.drag = { p: hit.p, k: hit.k, v: hit.p[hit.k] }; return true;
  };
  const dropLine = () => {
    const d = V.drag; V.drag = null; if (d && d.froze) V.yr = null;
    if (d && d.v !== d.p[d.k]) { d.p[d.k] = d.v; commitLine(Object.assign({ coin: V.coin }, d.p), d.k, +d.v.toPrecision(8)); }
    vDraw();
  };
  const zone = (cx, cy) => { const v = cv._v; if (!v) return ""; if (cx > v.w - v.AXW) return "y"; if (cy > v.h - v.AXH) return "x"; return ""; };
  cv.addEventListener("dblclick", e => { const [cx, cy] = rel(e), z = zone(cx, cy); if (z === "y") vAuto(); else vFit(); });
  cv.addEventListener("pointerdown", e => {
    if (e.pointerType !== "mouse") return;
    const [cx, cy] = rel(e), v = cv._v, z = zone(cx, cy);
    cv.setPointerCapture(e.pointerId);
    if (z === "y" && v) { drag = { axis: "y", y: e.clientY, yr: V.yr || { mn: v.mn, mx: v.mx } }; return; }
    if (z === "x" && v) { drag = { axis: "x", x: e.clientX, i0: V.i0, i1: V.i1 }; return; }
    if (V.tool) { vToolAt(cx, cy); drag = null; return; }
    if (grab(cx, cy)) { drag = { line: true }; return; }
    drag = { x: e.clientX, y: e.clientY, i0: V.i0, yr: V.yr };
  });
  cv.addEventListener("pointermove", e => {
    const [cx, cy] = rel(e);
    if (drag && drag.line && V.drag && cv._v) { V.drag.v = cv._v.P(cy); vDraw(); return; }
    if (drag && drag.axis === "y") { V.yr = vYScale(drag.yr, e.clientY - drag.y); vDraw(); return; }
    if (drag && drag.axis === "x") { vXScale(drag, e.clientX - drag.x); return; }
    if (drag && drag.yr && cv._v) { const v = cv._v, k = (drag.yr.mx - drag.yr.mn) / (v.bot - v.top), dy = e.clientY - drag.y; V.yr = { mn: drag.yr.mn + dy * k, mx: drag.yr.mx + dy * k }; }
    if (e.pointerType === "mouse" && !drag && cv._v) { const z = zone(cx, cy); cv.style.cursor = z === "y" ? "ns-resize" : z === "x" ? "ew-resize" : lineHit(mineList(), cv._v.Y, cy, 12) ? "ns-resize" : "crosshair"; }
    if (drag && cv._v) { const d = Math.round((e.clientX - drag.x) / cv._v.cw); const span = V.i1 - V.i0; V.i0 = Math.max(0, Math.min(V.K.length - 1 - span, drag.i0 - d)); V.i1 = V.i0 + span; }
    if (e.pointerType === "mouse") { V.hover = idx(cx); cv._hy = cy; }
    vDraw();
  });
  cv.addEventListener("pointerup", () => { if (drag && drag.line) dropLine(); drag = null; });
  cv.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") { V.hover = -1; cv._hy = null; vDraw(); } });
  // touch: one finger = pan (long-press-free crosshair on tap), two fingers = pinch zoom
  cv.addEventListener("touchstart", e => {
    if (e.touches.length === 2) {
      const [a, b] = e.touches, v = cv._v, cx = rel({ clientX: (a.clientX + b.clientX) / 2, clientY: 0 })[0];
      pinch = { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), i0: V.i0, i1: V.i1, f: v ? Math.max(0, Math.min(1, cx / (v.w - v.AXW))) : 0.5 }; drag = null;
    } else if (e.touches.length === 1) {
      const t = e.touches[0], [cx, cy] = rel(t), v = cv._v, z = zone(cx, cy);
      if (z) {
        const now = Date.now();
        if (now - (V.tap || 0) < 320) { V.tap = 0; z === "y" ? vAuto() : vFit(); drag = null; return; }
        V.tap = now;
        drag = z === "y" ? { axis: "y", y: t.clientY, yr: V.yr || { mn: v.mn, mx: v.mx } } : { axis: "x", x: t.clientX, i0: V.i0, i1: V.i1 };
        return;
      }
      drag = grab(cx, cy) ? { line: true, touch: true } : { x: t.clientX, y: t.clientY, i0: V.i0, yr: V.yr, moved: false };
    }
  }, { passive: true });
  cv.addEventListener("touchmove", e => {
    e.preventDefault();
    if (drag && drag.line && V.drag && cv._v && e.touches.length === 1) { V.drag.v = cv._v.P(rel(e.touches[0])[1]); vDraw(); return; }
    if (drag && drag.axis === "y" && e.touches.length === 1) { V.yr = vYScale(drag.yr, e.touches[0].clientY - drag.y); vDraw(); return; }
    if (drag && drag.axis === "x" && e.touches.length === 1) { vXScale(drag, e.touches[0].clientX - drag.x); return; }
    if (pinch && e.touches.length === 2 && cv._v) {
      const [a, b] = e.touches, d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
      const span0 = pinch.i1 - pinch.i0, ns = Math.max(8, Math.min(V.K.length - 1, Math.round(span0 * pinch.d / d)));
      const anchor = pinch.i0 + span0 * pinch.f;               // the candle under your fingers stays put
      let i0 = Math.round(anchor - ns * pinch.f); i0 = Math.max(0, Math.min(V.K.length - 1 - ns, i0));
      V.i0 = i0; V.i1 = i0 + ns; vDraw();
    } else if (drag && e.touches.length === 1 && cv._v) {
      const t = e.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
      const span = V.i1 - V.i0, d = Math.round(dx / cv._v.cw);
      V.i0 = Math.max(0, Math.min(V.K.length - 1 - span, drag.i0 - d)); V.i1 = V.i0 + span;
      if (drag.yr) { const v = cv._v, k = (drag.yr.mx - drag.yr.mn) / (v.bot - v.top); V.yr = { mn: drag.yr.mn + dy * k, mx: drag.yr.mx + dy * k }; }
      V.hover = -1; vDraw();
    }
  }, { passive: false });
  cv.addEventListener("touchend", e => {
    if (drag && drag.line) { dropLine(); drag = null; return; }
    if (drag && drag.axis) { if (!e.touches.length) drag = null; return; }
    if (drag && !drag.moved && V.tool) { const [cx, cy] = rel({ clientX: drag.x, clientY: drag.y }); vToolAt(cx, cy); drag = null; return; }
    if (drag && !drag.moved) { const [cx, cy] = rel({ clientX: drag.x, clientY: drag.y }); V.hover = V.hover === idx(cx) ? -1 : idx(cx); cv._hy = cy; vDraw(); }
    if (e.touches.length < 2) pinch = null;
    if (!e.touches.length) drag = null;
  });
}

/* drag the time axis: left = more candles (zoom out), right = fewer (zoom in), anchored at the right edge */
function vXScale(drag, dx) {
  const span0 = drag.i1 - drag.i0, ns = Math.max(8, Math.min(V.K.length - 1, Math.round(span0 * Math.exp(-dx * 0.006))));
  V.i1 = drag.i1; V.i0 = Math.max(0, V.i1 - ns); vDraw();
}
/* ---------- drawing tools: trend line (2 taps) · horizontal level (1 tap) · erase (tap a line) ---------- */
function vTool(t) {
  V.tool = V.tool === t ? null : t; V.dpend = null;
  document.querySelectorAll("#cvdraw button[data-t]").forEach(b => b.classList.toggle("on", b.dataset.t === V.tool));
  vMsg(V.tool === "trend" ? "Tap the first point of the trend line" : V.tool === "hline" ? "Tap a price to place a level" : V.tool === "erase" ? "Tap a line to erase it" : "");
  if (V.tool) setTimeout(() => vMsg(""), 1800);
  vDraw();
}
async function vLoadDraw(coin) {
  try { const d = await (await fetch(`/api/draw/${encodeURIComponent(coin)}`)).json(); if (V.coin === coin) { V.draw = d.items || []; DRAW[coin] = V.draw; vDraw(); } } catch (e) {}
}
function vSaveDraw() { saveDraw(V.coin, V.draw || []); }
function vClearDraw() { if ((V.draw || []).length && confirm(`Delete all drawings on ${V.coin}?`)) { V.draw = []; vSaveDraw(); vDraw(); } }
function vToolAt(cx, cy) {
  const v = document.getElementById("cvc")._v; if (!v || cx > v.w - v.AXW || cy > v.bot) return;
  const i = Math.max(0, Math.min(V.K.length - 1, Math.floor(cx / v.cw) + v.S0)), pt = [V.K[i][0], +v.P(cy).toPrecision(8)];
  V.draw = V.draw || [];
  if (V.tool === "hline") { V.draw.push({ t: "hline", p: [pt], c: "#2962ff" }); vSaveDraw(); }
  else if (V.tool === "trend") {
    if (!V.dpend) { V.dpend = pt; vMsg("Now tap the second point"); setTimeout(() => vMsg(""), 1500); }
    else { V.draw.push({ t: "trend", p: [V.dpend, pt], c: "#2962ff" }); V.dpend = null; vSaveDraw(); }
  } else if (V.tool === "erase") {
    const k = shapeHit(V.draw, ts => tsIndex(V.K, ts, V_TFSEC[V.tf]), v.X, v.Y, cx, cy, 12);
    if (k >= 0) { V.draw.splice(k, 1); vSaveDraw(); }
  }
  vDraw();
}
Object.assign(window, { vTool, vClearDraw, vLoadDraw, vAuto, vFit, vZoom, vLoad, vDraw, openChart, closeChart, vSetTf, vRange, vYear, vDate, vNow, vTrade });
