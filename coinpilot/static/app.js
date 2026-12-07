"use strict";
/* CoinPilot — "Swarm 6": a TradingView-style 6-chart desk driven by six agent cursors,
   with a Gemini-style agent sidebar. Pure DOM + canvas, no libraries. */
const $ = (s, r = document) => r.querySelector(s);
const app = $("#app");
const LS = { get(k, d) { try { const v = localStorage.getItem("cp_" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem("cp_" + k, JSON.stringify(v)); } catch (e) {} } };
const S = { gpage: LS.get("gpage", 0), otype: LS.get("otype", "market"), trail: LS.get("trail", false), drag: null, stats: null, jr: null, ctf: LS.get("ctf", {}), cv: {}, cells: {}, amount: LS.get("amount9", 10), lev: LS.get("lev", 5), pf: LS.get("pf", 1), amode: LS.get("amode", "usd"), risk: LS.get("risk", 1),
  screen: LS.get("screen", window.innerWidth <= 900 ? "trade" : "all"), pin: null, snap: null, style: "day", bp: "mine", busy: {}, upHist: {}, eqHist: [], seen: 0, cur: {}, reply: null, sel: null };
const AG = ["entry", "scalper", "hedge", "risk", "exit", "news"];
const COL = { scanner: "#e91e63", coach: "#0ea5e9", you: "#131722", entry: "#22ab94", scalper: "#d500f9", hedge: "#7c4dff", alpha: "#00b8d4", rider: "#ff9100", risk: "#ff6d00", exit: "#00c853", news: "#ffd600" };
const STYLES = [["scalp", "scalp"], ["day", "day"], ["swing", "swing"]];
const COINCOL = { BTC: "#f7931a", ETH: "#627eea", SOL: "#9945ff", XRP: "#23292f", DOGE: "#c2a633", PEPE: "#4c9a2a", BNB: "#f3ba2f", ADA: "#0033ad" };

async function api(path, opt) {
  const r = await fetch(path, Object.assign({ headers: { "content-type": "application/json" } }, opt));
  if (!r.ok) { let d = {}; try { d = await r.json(); } catch (e) {} throw Object.assign(new Error("err"), d); }
  return r.json();
}
const esc = s => (s == null ? "" : String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])));
function fmt(n) {
  if (n == null || isNaN(n)) return "—";
  const a = Math.abs(n);
  const d = a >= 1000 ? 2 : a >= 1 ? 4 : a >= 0.01 ? 5 : a >= 0.0001 ? 7 : 10;
  return Number(n).toLocaleString("en-US", { minimumFractionDigits: a >= 1000 ? 2 : 0, maximumFractionDigits: d });
}
const usd = n => (n == null ? "—" : (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const sgn = n => (n > 0 ? "+" : "") + usd(n);
const pair = c => c + "USDT";

/* ---------- action log → the video's English click-language ---------- */
const REASON = [["לקח רווח", "take profit"], ["המומנטום נעצר", "momentum stalled"], ["נעצר", "stop"], ["פג תוקף", "expired"], ["נסגר ידנית", "manual"]];
function actText(a) {
  const c = a.coin || "";
  if (a.verb === "לחץ BUY" || a.verb === "לחץ SELL") {
    const side = a.verb.endsWith("BUY") ? "BUY" : "SELL";
    return (a.agent === "scalper" ? "Added " : "Clicked ") + side + " · " + c;
  }
  if (a.verb === "מצא איתות") return "Signal · " + c;
  if (a.verb === "סגר") {
    const r = REASON.find(([h]) => (a.detail || "").startsWith(h));
    return "Closed " + c + " · " + (r ? r[1] : "exit");
  }
  if (a.verb === "גרר סטופ לכניסה") return "Dragged stop to entry · " + c;
  if (a.verb === "בדק עסקה") return "Reviewed your trade · " + c + " → " + ({ keep: "keep", adjust: "adjust", close: "consider closing" }[a.tag] || "");
  if (a.verb === "עדכן עסקה") return "You updated " + c + " · " + (a.detail || "");
  if (a.verb === "התחיל") return "Started desk · 6 agents";
  if (a.verb === "עצר") return "Paused desk";
  return (a.verb || "") + (c ? " · " + c : "");
}

/* ---------- static skeleton (built once) ---------- */
function skeleton() {
  app.innerHTML = `
  <div class="chrome">
    <div class="ctab"><span class="fav">17</span><span class="tt" id="ttl">CoinPilot — Swarm 6</span>
      <span class="runpill" id="runpill"><i></i><span>RUNNING · 6 cursors</span></span><span class="x">✕</span></div>
    <span class="cplus">+</span>
  </div>
  <div class="main">
    <section class="tv">
      <div class="mini" id="mini"></div>
      <div class="urlbar"><span class="nav">‹ › ⟳</span><div class="omni"><b>coinpilot.ample.run</b>/chart/swarm-6</div></div>
      <div class="tvtop">
        <button class="b sym" id="tsym">BTCUSDT</button><span class="sep"></span>
        <button class="b" onclick="indMenu(event)">ƒx<span class="opt"> Indicators</span></button><span class="sep opt"></span>
        <button class="b" onclick="addAlert(S.pin || (chooseSix(S.snap)[0] || {}).coin)">⏰<span class="opt"> Alert</span></button>
        <button class="b sndbtn" title="Sound alerts on/off" onclick="NOTE.toggle()">${NOTE.sound ? "🔊" : "🔇"}</button>
        <button class="b" title="Position size calculator" onclick="calcOpen()">🧮<span class="opt"> Size</span></button>
        <button class="b" title="Compare coins on one chart" onclick="cmpOpen()">⇄<span class="opt"> Compare</span></button><span class="sp"></span>
        <span class="otype" title="Market = now · Limit = waits for your price · Trail = the stop follows the price">
          <select id="otype"><option value="market">Market</option><option value="limit">Limit</option></select>
          <label><input type="checkbox" id="trail"> Trail</label></span>
        <span class="amt" title="$ = how much of your demo money goes into each trade · % risk = how much of the portfolio you lose if the stop is hit"><select id="amode"><option value="usd">Amount $</option><option value="risk">Risk %</option></select><input id="amt" type="number" min="0.1" step="1" inputmode="decimal">
          ×<select id="lev">${[1, 2, 3, 5, 10, 20].map(l => `<option value="${l}">${l}</option>`).join("")}</select>
          <span class="free num" id="free"></span></span>
        <button class="b ag6 opt" onclick="setBp('pos')">6 agents</button>
        <button class="trade" onclick="setBp('pos')">Trade</button><button class="pub opt">Publish</button>
      </div>
      <div class="tvbody">
        <div class="ltools"><span>✚</span><span>╱</span><span>☰</span><span>⟋</span><span>T</span><span>⌘</span><span>☺</span><span>📏</span><span>🔍</span><span>🔒</span></div>
        <div class="gwrap"><div class="mkt" id="mkt"></div><div class="gpg" id="gpg"></div><div class="grid" id="grid" style="position:relative"></div></div>
        <div class="rtools"><span>☰</span><span>⏰</span><span>💬</span><span>☷</span><span>◷</span></div>
      </div>
      <div class="strip" id="strip"></div>
      <div class="bp">
        <div class="bptabs" id="bptabs"></div>
        <div class="bpbody" id="bpbody"></div>
      </div>
    </section>
    <aside class="gem">
      <div class="ghd"><span class="lg">✦</span><span class="nm">Gemini</span><span class="neon">✦ 4 Neon ⌄</span><span class="new">NEW</span>
        <span class="sp"></span><span class="ic">⧉</span><span class="ic">⟲</span><span class="ic">⋮</span><span class="ic">✕</span></div>
      <div class="share">Sharing this tab · CoinPilot · 6 charts<span class="sp"></span>
        <span class="tog" id="tog" onclick="toggleRoom()"></span><span class="am">Agent mode</span></div>
      <div class="gbody" id="gbody">
        <div class="hero"><span class="st">✦</span><div><b>Gemini 4 Neon is here</b><div class="sub">Agent mode in Chrome · drives your tabs</div></div><span class="new">NEW</span></div>
        <div class="code" id="code"></div>
        <div id="reply"></div>
        <div class="sec">⠿ Agents <span class="live" id="nlive">● 6 live</span></div>
        <div id="agents"></div>
        <div class="sec">Actions on this tab <span class="dot"></span><span class="affilt" id="affilt"></span></div>
        <div class="acts" id="acts"></div>
      </div>
      <div class="gfoot">
        <div class="runrow" id="runrow"><span class="spin"></span><span id="runtxt">Running 6 agents on this tab</span><span class="sp"></span>
          <button class="stopbtn" id="stopbtn" onclick="toggleRoom()"><i></i><span>Stop</span></button></div>
        <div class="ask"><span class="pl">+</span><input id="ask" placeholder="Ask Gemini · type a coin (SOL, PEPE…)" onkeydown="if(event.key==='Enter')ask()">
          <span class="sty" id="sty"></span></div>
        <div class="note">Live prices · demo account (paper) · not financial advice</div>
      </div>
    </aside>
  </div>
  <nav class="bnav" id="bnav"></nav>`;
}

/* ---------- charts ---------- */
function ensureCells(coins) {
  const g = $("#grid");
  const key = coins.map(c => c.coin).join(",");
  if (g.dataset.key === key) return;
  g.dataset.key = key;
  g.innerHTML = coins.map(c => `<div class="cell" data-coin="${esc(c.coin)}" onclick="pin('${esc(c.coin)}')">
      <canvas></canvas><div class="pins"></div><div class="czoom"><button title="Zoom out" onclick="event.stopPropagation();cellZoom('${esc(c.coin)}',1.25)">−</button><button title="Zoom in" onclick="event.stopPropagation();cellZoom('${esc(c.coin)}',0.8)">+</button><button class="au" title="Auto-scale prices" onclick="event.stopPropagation();cellAuto('${esc(c.coin)}')">A</button></div>
      <div class="chd"><div class="t"><span class="d"></span>${esc(c.coin)} <span class="tk">· ${esc(pair(c.coin))}</span><button class="exp" title="Full screen" onclick="event.stopPropagation();openChart('${esc(c.coin)}')">⤢</button>
          <button class="bell" title="Price alert" onclick="event.stopPropagation();addAlert('${esc(c.coin)}')">🔔</button>
          <button class="golive" title="Back to latest" onclick="event.stopPropagation();cellLive('${esc(c.coin)}')">⇥</button>
          <span class="tfs">${CELL_TFS.map(t => `<button data-tf="${t}" onclick="event.stopPropagation();cellTf('${esc(c.coin)}','${t}')">${t}</button>`).join("")}</span></div>
        <div class="ohlc num"></div>
        <div class="tb"><button class="s" onclick="event.stopPropagation();openTrade('${esc(c.coin)}','short')">SELL</button>
          <span class="pxx num"></span>
          <button class="bu" onclick="event.stopPropagation();openTrade('${esc(c.coin)}','long')">BUY</button></div></div>
    </div>`).join("") + `<div id="curs" style="position:absolute;inset:0;pointer-events:none;z-index:5"></div>`;
  S.cur = {};
  g.querySelectorAll(".cell").forEach(cellGestures);
}

function ema(vals, n) { const k = 2 / (n + 1); let e = vals[0]; return vals.map(v => (e = v * k + e * (1 - k))); }

function drawCell(cell, c, pos) {
  const cv = $("canvas", cell);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = cell.clientWidth, h = cell.clientHeight;
  if (!w || !h) return;
  cv.width = w * dpr; cv.height = h * dpr;
  const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  const K = c.candles || [];
  const OS = IND.oscs().slice(0, h < 260 ? 1 : 2), oscH = Math.max(34, h * 0.15);   // short cells: one oscillator
  const AXW = 50, top = 70, volH = OS.length ? 0 : Math.max(18, h * 0.14), bot = h - (OS.length ? OS.length * oscH : volH) - 6;
  const full = c.full || K, from = c.from || 0;
  cell._scale = null;
  if (K.length < 2) { x.fillStyle = "#b2b5be"; x.font = "11px sans-serif"; x.fillText("loading…", 10, h / 2); return; }
  let mn = Math.min(...K.map(k => k[3])), mx = Math.max(...K.map(k => k[2]));
  const lv = pos || (c.action === "trade" ? c : null);
  // auto-scale fits the candles; your entry / SL / TP are pulled in only when they are close by
  if (lv && !c.panned) { const r0 = mx - mn; [lv.entry, lv.sl, lv.tp].forEach(p => { if (p && p > mn - r0 * 0.6 && p < mx + r0 * 0.6) { mn = Math.min(mn, p); mx = Math.max(mx, p); } }); }
  const pad = (mx - mn) * 0.06 || mx * 0.005; mn -= pad; mx += pad;
  if (c.yr) { mn = c.yr.mn; mx = c.yr.mx; }
  const Y = p => top + (mx - p) / (mx - mn || 1) * (bot - top);
  const n = K.length, cw = (w - AXW - 6) / n, bw = Math.max(1.2, cw * 0.66);
  const X = i => 4 + i * cw + cw / 2;
  cell._scale = { Y, w, h, AXW, X, n, top, bot, mn, mx, P: yy => mx - (yy - top) / (bot - top) * (mx - mn) };
  // grid
  x.strokeStyle = "#f0f3fa"; x.lineWidth = 1;
  for (let i = 1; i < 5; i++) { const yy = top + (bot - top) * i / 5; x.beginPath(); x.moveTo(0, yy); x.lineTo(w - AXW, yy); x.stroke(); }
  for (let i = 1; i < 6; i++) { const xx = (w - AXW) * i / 6; x.beginPath(); x.moveTo(xx, 40); x.lineTo(xx, h); x.stroke(); }
  // price axis
  x.fillStyle = "#787b86"; x.font = "9.5px -apple-system,sans-serif"; x.textAlign = "left";
  for (let i = 0; i <= 4; i++) { const p = mx - (mx - mn) * (i + .5) / 5; x.fillText(fmt(p), w - AXW + 4, Y(p) + 3); }
  x.strokeStyle = "#e0e3eb"; x.beginPath(); x.moveTo(w - AXW + .5, 0); x.lineTo(w - AXW + .5, h); x.stroke();
  // volume (or the oscillator panes when RSI / MACD are on)
  const vmax = Math.max(...K.map(k => k[5] || 0)) || 1;
  if (!OS.length) K.forEach((k, i) => {
    const up = k[4] >= k[1], vh = (k[5] || 0) / vmax * volH;
    x.fillStyle = up ? "#08998140" : "#f2364540"; x.fillRect(X(i) - bw / 2, h - 3 - vh, bw, vh);
  });
  // indicators: computed over every loaded candle so they don't restart at the left edge
  const cl = K.map(k => k[4]);
  const ID = IND.calc(full), XI = i => X(i - from);
  x.save(); x.beginPath(); x.rect(0, top - 30, w - AXW, bot - top + 30); x.clip();
  IND.overlay(x, ID, from, from + n - 1, XI, Y); x.restore();
  OS.forEach((k, j) => IND.osc(x, k, ID, from, from + n - 1, XI, 0, w - AXW, bot + 6 + j * oscH, oscH, true));
  // candles + levels, clipped to the price pane
  x.save(); x.beginPath(); x.rect(0, 40, w - AXW, bot - 40); x.clip();
  K.forEach((k, i) => {
    const up = k[4] >= k[1], col = up ? "#089981" : "#f23645";
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = 1;
    x.beginPath(); x.moveTo(X(i), Y(k[2])); x.lineTo(X(i), Y(k[3])); x.stroke();
    const yo = Y(k[1]), yc = Y(k[4]);
    x.fillRect(X(i) - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yc - yo)));
  });
  // levels
  const line = (p, col, dash, wdt) => { if (!p) return; x.strokeStyle = col; x.setLineDash(dash); x.lineWidth = wdt || 1; x.beginPath(); x.moveTo(0, Y(p)); x.lineTo(w - AXW, Y(p)); x.stroke(); x.setLineDash([]); };
  if (lv) { line(lv.tp, "#089981", [5, 4], pos && pos.agent === "you" ? 1.6 : 1); line(lv.sl, "#f23645", [5, 4], pos && pos.agent === "you" ? 1.6 : 1); line(lv.entry, lv.side > 0 ? "#2962ff" : "#f23645", [2, 3], 1.3); }
  const inR = p => p > mn && p < mx;
  (c.pend || []).forEach(o => { if (inR(o.price)) line(o.price, "#7c4dff", [6, 3], 1.4); });
  (c.alerts || []).forEach(a => { if (inR(a.price)) line(a.price, "#ff9800", [2, 2], 1.2); });
  // entry marker triangle at the entry candle
  if (pos && pos.ts) {
    let i = K.findIndex(k => k[0] >= pos.ts); if (i < 0) i = c.panned ? -1 : n - 1;
    if (i >= 0) {
    const long = pos.side > 0, yy = long ? Y(K[i][3]) + 9 : Y(K[i][2]) - 9;
    x.fillStyle = long ? "#2962ff" : "#f23645"; x.beginPath();
    if (long) { x.moveTo(X(i), yy - 5); x.lineTo(X(i) - 4, yy + 2); x.lineTo(X(i) + 4, yy + 2); }
    else { x.moveTo(X(i), yy + 5); x.lineTo(X(i) - 4, yy - 2); x.lineTo(X(i) + 4, yy - 2); }
    x.fill();
    }
  }
  // your drawings (trend lines / levels) for this coin
  if (window.DRAW) { loadDrawOnce(c.coin, () => renderCell(c.coin)); const sec = K.length > 1 ? K[1][0] - K[0][0] : 3600;
    if ((DRAW[c.coin] || []).length) drawShapes(x, DRAW[c.coin], ts => tsIndex(full, ts, sec) - from, X, Y, 0, w - AXW); }
  // last-price dotted line
  const last = c.livePx != null ? c.livePx : cl[n - 1];
  x.strokeStyle = K[n - 1][4] >= K[n - 1][1] ? "#089981" : "#f23645"; x.setLineDash([1, 2]);
  x.beginPath(); x.moveTo(0, Y(last)); x.lineTo(w - AXW, Y(last)); x.stroke(); x.setLineDash([]);
  x.restore();
  cell.classList.toggle("manual", !!c.yr);
}

function pinsFor(cell, c, pos) {
  const box = $(".pins", cell), sc = cell._scale;
  if (!sc) { box.innerHTML = ""; return; }
  const clamp = y => Math.max(44, Math.min(sc.h - 8, y));
  const out = [];
  const K = c.candles, lastK = K[K.length - 1];
  const up = lastK[4] >= lastK[1];
  out.push(`<span class="ax px" style="top:${clamp(sc.Y(lastK[4]))}px;background:${up ? "#089981" : "#f23645"}">${fmt(lastK[4])}</span>`);
  const lv = pos || (c.action === "trade" ? c : null);
  if (lv) {
    const lx = Math.round((sc.w - sc.AXW) * 0.06);
    out.push(`<span class="ax tp" style="top:${clamp(sc.Y(lv.tp))}px">TP</span>`);
    out.push(`<span class="ax sl" style="top:${clamp(sc.Y(lv.sl))}px">SL</span>`);
    out.push(`<span class="ax ${lv.side > 0 ? "buy" : "sell"}" style="top:${clamp(sc.Y(lv.entry))}px">${lv.side > 0 ? "BUY" : "SELL"}</span>`);
    out.push(`<span class="lab tp" style="left:${lx}px;top:${clamp(sc.Y(lv.tp))}px">TP</span>`);
    out.push(`<span class="lab sl" style="left:${lx}px;top:${clamp(sc.Y(lv.sl))}px">SL${pos && pos.be ? " · BE" : ""}</span>`);
    if (pos) out.push(`<span class="lab ${pos.side > 0 ? "buy" : "sell"}" style="left:${Math.round((sc.w - sc.AXW) * 0.55)}px;top:${clamp(sc.Y(pos.entry))}px">${pos.side > 0 ? "BUY" : "SELL"} ${pos.qty < 1 ? pos.qty.toPrecision(2) : Math.round(pos.qty)}</span>`);
  }
  const inR = p => p > sc.mn && p < sc.mx;
  (c.pend || []).forEach(o => { if (inR(o.price)) out.push(`<span class="lab lim" style="left:${Math.round((sc.w - sc.AXW) * 0.3)}px;top:${sc.Y(o.price)}px">LIMIT ${o.side > 0 ? "BUY" : "SELL"} ${fmt(o.price)}</span>`); });
  (c.alerts || []).forEach(a => { if (inR(a.price)) out.push(`<span class="lab alr" style="left:${Math.round((sc.w - sc.AXW) * 0.78)}px;top:${sc.Y(a.price)}px">🔔 ${fmt(a.price)}</span>`); });
  if (pos && pos.agent === "you" && !S.drag) out.push(`<span class="draghint" style="top:${clamp(sc.Y(pos.sl))}px">⇅</span><span class="draghint" style="top:${clamp(sc.Y(pos.tp))}px">⇅</span>`);
  box.innerHTML = out.join("");
}

/* ---------- agent cursors: one glowing pointer per role, gliding to what it's working on ---------- */
const ARROW = c => `<svg viewBox="0 0 12 12"><path d="M1 1 L11 5 L6.5 6.5 L5 11 Z" fill="${c}" stroke="#fff" stroke-width="1"/></svg>`;
function cellPoint(coin, price, fx) {
  const cell = document.querySelector(`.cell[data-coin="${coin}"]`); if (!cell) return null;
  const sc = cell._scale;
  const y = sc && price ? Math.max(48, Math.min(sc.h - 24, sc.Y(price))) : cell.clientHeight * (0.35 + Math.random() * 0.4);
  const xw = sc ? (sc.w - sc.AXW) : cell.clientWidth;
  return { x: cell.offsetLeft + xw * fx, y: cell.offsetTop + y - 8 };
}
function targets(s) {
  const P = s.positions || [], coins = s.coins.map(c => c.coin);
  const lastBy = ag => (s.actions || []).find(a => a.agent === ag && a.coin && coins.includes(a.coin));
  const pick = arr => arr[Math.floor(Date.now() / 9000) % arr.length];
  const t = {};
  const entryA = lastBy("entry"), best = s.coins.filter(c => c.action === "trade").sort((a, b) => (b.strength || 0) - (a.strength || 0))[0];
  const ec = (entryA && entryA.coin) || (best && best.coin) || coins[0];
  const ecard = s.coins.find(c => c.coin === ec);
  t.entry = [ec, ecard && (ecard.position ? ecard.position.entry : ecard.entry || ecard.price), 0.58];
  const sc = lastBy("scalper"); const scc = (sc && sc.coin) || (best && best.coin) || coins[1 % coins.length];
  t.scalper = [scc, (s.coins.find(c => c.coin === scc) || {}).price, 0.72];
  const net = P.reduce((a, p) => a + p.side, 0);
  const hedgeP = P.filter(p => (net >= 0 ? p.side < 0 : p.side > 0));
  const hc = hedgeP.length ? pick(hedgeP).coin : coins[2 % coins.length];
  const hcard = s.coins.find(c => c.coin === hc) || {};
  t.hedge = [hc, hcard.position ? hcard.position.entry : hcard.price, 0.42];
  if (P.length) { const rp = pick(P); t.risk = [rp.coin, rp.sl, 0.3]; }
  else t.risk = [coins[3 % coins.length], null, 0.3];
  const win = P.slice().sort((a, b) => b.upnl - a.upnl)[0];
  t.exit = win ? [win.coin, win.tp, 0.8] : [coins[4 % coins.length], null, 0.8];
  t.news = [coins[Math.floor(Date.now() / 14000) % coins.length], null, 0.5];
  return t;
}
function moveCursors(jitterOnly) {
  const s = S.snap, layer = $("#curs"); if (!s || !layer) return;
  if (!jitterOnly || !S.tg) S.tg = targets(s);
  AG.forEach(ag => {
    let el = S.cur[ag];
    if (!el || !el.isConnected) {
      el = document.createElement("div"); el.className = "cur " + ag; el.style.setProperty("--cc", COL[ag]);
      el.innerHTML = ARROW(COL[ag]) + `<span>${ag}</span>`; layer.appendChild(el); S.cur[ag] = el;
    }
    const [coin, price, fx] = S.tg[ag];
    const p = cellPoint(coin, price, fx + (Math.random() - .5) * 0.08);
    if (!p) { el.style.opacity = 0; return; }                  // working on a chart in the other room
    if (S.af && S.af !== ag) { el.style.opacity = 0.12; return; }  // agent filter: the others fade out
    if (!s.running) { p.y = (el._y != null ? el._y : p.y); p.x = (el._x != null ? el._x : p.x); }
    el._x = p.x; el._y = p.y;
    el.style.left = p.x + "px"; el.style.top = (p.y + (Math.random() - .5) * 10) + "px";
    el.style.opacity = s.running ? 1 : .45;
  });
}
function bigPills(s) {
  const layer = $("#curs"); if (!layer) return;
  layer.querySelectorAll(".big").forEach(e => e.remove());
  const now = Date.now() / 1000;
  (s.actions || []).filter(a => a.verb === "סגר" && (a.tag === "TP" || a.tag === "SL") && now - a.ts < 90).slice(0, 3).forEach(a => {
    const cell = document.querySelector(`.cell[data-coin="${a.coin}"]`); if (!cell) return;
    const b = document.createElement("div"); b.className = "big " + (a.tag === "TP" ? "tp" : "sl");
    b.textContent = a.tag === "TP" ? "take profit" : "stop hit";
    b.style.left = (cell.offsetLeft + cell.clientWidth * 0.62) + "px"; b.style.top = (cell.offsetTop + cell.clientHeight * 0.42) + "px";
    layer.appendChild(b);
  });
}

function paintGrid() {
  const s = S.snap; if (!s) return;
  const six = chooseSix(s);
  // a coin you picked elsewhere (watchlist, chart, signal) opens the room it is in
  if (S.pin !== S._gpin) { S._gpin = S.pin; const i = six.findIndex(c => c.coin === S.pin); if (i >= 0 && S.gpage !== 2) S.gpage = i < 3 ? 0 : 1; }
  const coins = S.gpage === 2 ? six : six.slice(S.gpage * 3, S.gpage * 3 + 3);
  paintPager(six, s);
  $("#grid").classList.toggle("g3", S.gpage !== 2 && coins.length === 3);
  ensureCells(coins);
  const byCoin = {}, mineBy = {};
  (s.positions || []).forEach(p => { if (!byCoin[p.coin] || p.agent === "you") byCoin[p.coin] = p; if (p.agent === "you") mineBy[p.coin] = p; });
  coins.forEach(c => {
    const cell = document.querySelector(`.cell[data-coin="${c.coin}"]`); if (!cell) return;
    const K = c.candles || [], k = K[K.length - 1];
    const pos = byCoin[c.coin];
    cell.classList.toggle("sel", S.pin === c.coin);
    $(".t .d", cell).style.background = c.chg24 == null || c.chg24 >= 0 ? "#089981" : "#f23645";
    $(".ohlc", cell).innerHTML = k ? `O <b class="${k[4] >= k[1] ? "up" : "dn"}">${fmt(k[1])}</b> H <b class="${k[4] >= k[1] ? "up" : "dn"}">${fmt(k[2])}</b> L <b class="${k[4] >= k[1] ? "up" : "dn"}">${fmt(k[3])}</b> C <b class="${k[4] >= k[1] ? "up" : "dn"}">${fmt(k[4])}</b>`
      + (c.chg24 != null ? ` <b class="${c.chg24 >= 0 ? "up" : "dn"}">${c.chg24 >= 0 ? "+" : ""}${c.chg24.toFixed(2)}%</b>` : "") : "";
    $(".pxx", cell).textContent = pos ? (pos.agent === "you" ? "YOU " : "") + (pos.side > 0 ? "LONG " : "SHORT ") + sgn(pos.upnl) : "—";
    $(".pxx", cell).className = "pxx num " + (pos ? (pos.upnl >= 0 ? "up" : "dn") : "");
    cell.querySelectorAll(".tb button").forEach(b => b.classList.toggle("off", !!(S.busy[c.coin] || mineBy[c.coin])));
    const tf = S.ctf[c.coin] || baseTf();
    cell.querySelectorAll(".tfs button").forEach(b => b.classList.toggle("on", b.dataset.tf === tf));
    S.cells[c.coin] = { c, pos };
    renderCell(c.coin);
  });
  moveCursors(false);
  bigPills(s);
}

/* ---------- account strip + bottom panel ---------- */
function spark(vals, col, w = 46, h = 12) {
  if (!vals || vals.length < 2) vals = [0, 0];
  const mn = Math.min(...vals), mx = Math.max(...vals);
  const pts = vals.map((v, i) => `${(i / (vals.length - 1) * w).toFixed(1)},${(h - 1 - (v - mn) / ((mx - mn) || 1) * (h - 2)).toFixed(1)}`).join(" ");
  return `<svg class="spk" width="${w}" height="${h}"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.3"/></svg>`;
}
function paintStrip() {
  const s = S.snap, a = s.account, t = s.totals || {};
  const realizedSeries = (s.history || []).slice().reverse().reduce((acc, h) => (acc.push((acc[acc.length - 1] || 0) + h.pnl), acc), [0]);
  $("#strip").innerHTML = `
    <span>Account Balance<b class="num">${usd(a.balance)}</b>${spark(realizedSeries.map(v => a.start + v), "#2962ff")}</span>
    <span>Equity<b class="num">${usd(a.equity)}</b>${spark(S.eqHist, a.equity >= a.start ? "#089981" : "#f23645")}</span>
    <span>Realized P&amp;L<b class="num ${t.realized >= 0 ? "up" : "dn"}">${sgn(t.realized || 0)}</b>${spark(realizedSeries, "#089981")}</span>
    <span>Unrealized P&amp;L<b class="num ${a.upnl >= 0 ? "up" : "dn"}">${sgn(a.upnl)}</b></span>
    <span>Trades<b class="num">${t.trades || 0}</b></span>
    <span>Win rate<b class="num">${a.win != null ? a.win + "%" : "—"}</b></span>
    <span>Fees<b class="num">${usd(t.fees || 0)}</b></span>`;
}
const TABS = [["mine", "My Trades"], ["pos", "Positions"], ["ord", "Orders"], ["hist", "Order History"], ["day", "Summary"], ["perf", "Performance"], ["jr", "Trading Journal"], ["bal", "Balance History"], ["sig", "🔭 Signals"], ["lg", "🏆 League"], ["bt", "🧪 Backtest"], ["ana", "Analysts"], ["rp", "Replay"], ["pr", "Practice"], ["log", "Activity"]];
const SCREENS = { trade: ["📈", "Trade", []], trades: ["💼", "Trades", ["mine", "pos", "ord", "hist", "pr"]], account: ["💰", "Account", ["day", "perf", "jr", "bal"]], agents: ["🤖", "Agents", ["lg", "bt", "ana", "rp", "log"]], scan: ["🔭", "Scanner", ["sig"]] };
function screenTabs() { const sc = SCREENS[S.screen]; return sc && sc[2].length ? TABS.filter(t => sc[2].includes(t[0])) : TABS; }
function agPill(ag) { return `<span class="agp ${ag}" style="background:${COL[ag] || "#787b86"}">${esc(ag)}</span>`; }
function coinIc(c) { return `<span class="ic" style="background:${COINCOL[c] || "#787b86"}">${esc(c.slice(0, 1))}</span>`; }
function hhmm(ts) { if (!ts) return "—"; const d = new Date(ts * 1000); return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }); }
function paintBottom() {
  const s = S.snap, P = s.positions || [];
  const live = (s.agents || []).filter(a => a.live).length;
  const nOrd = (s.pending || []).length + (s.alerts || []).filter(a => a.status === "active").length;
  if (!screenTabs().some(t => t[0] === S.bp)) S.bp = (screenTabs()[0] || TABS[0])[0];
  $("#bptabs").innerHTML = screenTabs().map(([k, l]) => `<button class="${S.bp === k ? "on" : ""}" onclick="setBp('${k}')">${l}${k === "pos" && P.length ? " " + P.length : ""}${k === "ord" && nOrd ? " " + nOrd : ""}</button>`).join("")
    + `<span class="sp"></span><span class="ag">Agents ${s.running ? 6 : 0}/6 · ${live} active</span>`;
  let h = "";
  if (S.bp === "mine") {
    h = mineTable(s);
  } else if (S.bp === "pos") {
    h = P.length ? `<table><tr><th>Symbol</th><th>Side</th><th>Size</th><th>Entry</th><th>Take Profit</th><th>Stop Loss</th><th>Last</th><th>Unrealized P&amp;L</th><th>Agent</th><th></th></tr>` +
      P.map(p => `<tr><td>${coinIc(p.coin)}<b>${esc(p.symbol)}</b></td>
        <td class="side ${p.side > 0 ? "l" : "s"}">${p.side > 0 ? "Long" : "Short"}</td>
        <td class="num">${fmt(p.qty)}</td><td class="num">${fmt(p.entry)}</td>
        <td class="num up">${fmt(p.tp)}</td><td class="num dn">${fmt(p.sl)}${p.be ? " · BE" : ""}</td><td class="num">${fmt(p.last)}</td>
        <td class="num ${p.upnl >= 0 ? "up" : "dn"}">${spark(S.upHist[p.id], p.upnl >= 0 ? "#089981" : "#f23645", 54, 14)} ${sgn(p.upnl)}</td>
        <td>${agPill(p.agent)}</td><td><button class="xx" title="Close" onclick="closeTrade('${esc(p.coin)}',${p.id})">✕</button></td></tr>`).join("") + `</table>`
      : `<div class="emptyrow">No open positions. Agents will click BUY/SELL when a setup appears — or click one yourself on a chart.</div>`;
  } else if (S.bp === "ord") {
    const O = s.coins.filter(c => c.action === "trade" && !c.position);
    const PO = s.pending || [], AL = (s.alerts || []);
    h = `<div class="emptyrow" style="padding:7px 10px"><b>Your limit orders</b> · ${PO.length} &nbsp; <b>Price alerts</b> · ${AL.filter(a => a.status === "active").length}</div>`;
    if (PO.length) h += `<table class="rt"><tr><th>Symbol</th><th>Side</th><th>Limit</th><th>Now</th><th>Invested</th><th>Take Profit</th><th>Stop Loss</th><th>Expires</th><th></th></tr>` +
      PO.map(o => `<tr onclick="openChart('${esc(o.coin)}')"><td data-l="" class="sy">${coinIc(o.coin)}<b>${esc(pair(o.coin))}</b></td><td data-l="Side" class="side ${o.side > 0 ? "l" : "s"}">Limit ${o.side > 0 ? "Buy" : "Sell"}${o.trail ? " · trail" : ""}</td>
        <td data-l="Limit" class="num"><b>${fmt(o.price)}</b></td><td data-l="Now" class="num">${fmt(o.last)} <span class="mut">(${o.last ? ((o.price / o.last - 1) * 100).toFixed(2) : "—"}%)</span></td>
        <td data-l="Invested" class="num">${usd(o.margin)} ×${o.lev}</td><td data-l="Take Profit" class="num up">${fmt(o.tp)}</td><td data-l="Stop Loss" class="num dn">${fmt(o.sl)}</td>
        <td data-l="Expires" class="mut">in ${Math.max(0, (o.expires - Date.now() / 1000) / 3600).toFixed(1)}h</td><td class="cx"><button class="xx" onclick="event.stopPropagation();cancelOrder(${o.id})">✕ Cancel</button></td></tr>`).join("") + `</table>`;
    if (AL.length) h += `<table class="rt"><tr><th>Alert</th><th>Price</th><th>Status</th><th></th></tr>` +
      AL.map(a => `<tr><td data-l="" class="sy">🔔 ${coinIc(a.coin)}<b>${esc(pair(a.coin))}</b></td><td data-l="${a.dir > 0 ? "Rises to" : "Falls to"}" class="num">${a.dir > 0 ? "▲" : "▼"} ${fmt(a.price)}</td>
        <td data-l="Status">${a.status === "active" ? `<b style="color:#ff9800">waiting</b>` : `<span class="up">hit ${hhmm(a.hit_ts)}</span>`}</td>
        <td class="cx">${a.status === "active" ? `<button class="xx" onclick="delAlert(${a.id})">✕</button>` : ""}</td></tr>`).join("") + `</table>`;
    h += `<div class="emptyrow" style="padding:7px 10px"><b>Agent signals</b> — press ▶ to open one yourself</div>`;
    h += O.length ? `<table><tr><th>Symbol</th><th>Side</th><th>Type</th><th>Price</th><th>Take Profit</th><th>Stop Loss</th><th>R:R</th><th>Strength</th><th></th></tr>` +
      O.map(c => `<tr><td>${coinIc(c.coin)}<b>${esc(pair(c.coin))}</b></td><td class="side ${c.side > 0 ? "l" : "s"}">${c.side > 0 ? "Buy" : "Sell"}</td>
        <td>Signal</td><td class="num">${fmt(c.entry)}</td><td class="num up">${fmt(c.tp)}</td><td class="num dn">${fmt(c.sl)}</td>
        <td class="num">${c.rr || "—"}</td><td class="num">${c.strength != null ? Math.round(c.strength) : "—"}</td>
        <td><button class="xx" style="color:#2962ff" onclick="openTrade('${esc(c.coin)}','${c.side > 0 ? "long" : "short"}')">▶</button></td></tr>`).join("") + `</table>`
      : `<div class="emptyrow">No pending signals right now.</div>`;
  } else if (S.bp === "hist") {
    const H = s.history || [];
    h = H.length ? `<table><tr><th>Time</th><th>Symbol</th><th>Side</th><th>Size</th><th>Entry</th><th>Exit</th><th>Reason</th><th>Fees</th><th>P&amp;L</th><th>Agent</th></tr>` +
      H.map(p => `<tr><td class="mut">${hhmm(p.exit_ts)}</td><td>${coinIc(p.coin)}<b>${esc(pair(p.coin))}</b></td><td class="side ${p.side > 0 ? "l" : "s"}">${p.side > 0 ? "Long" : "Short"}</td>
        <td class="num">${fmt(p.qty)}</td><td class="num">${fmt(p.entry)}</td><td class="num">${fmt(p.exit)}</td>
        <td>${({ tp: "take profit", sl: "stop", stall: "momentum stalled", expired: "expired", manual: "manual" })[p.reason] || esc(p.reason)}</td>
        <td class="num mut">${usd(p.fees)}</td><td class="num ${p.pnl >= 0 ? "up" : "dn"}">${sgn(p.pnl)}</td><td>${agPill(p.agent)}</td></tr>`).join("") + `</table>`
      : `<div class="emptyrow">No closed trades yet.</div>`;
  } else if (S.bp === "day") {
    h = dailyView();
  } else if (S.bp === "ana") {
    h = analystsView();
  } else if (S.bp === "rp") {
    h = replayView();
  } else if (S.bp === "sig") {
    h = signalsView();
  } else if (S.bp === "lg") {
    h = leagueView();
  } else if (S.bp === "bt") {
    h = btView();
  } else if (S.bp === "pr") {
    h = practiceView();
  } else if (S.bp === "perf") {
    h = perfView();
  } else if (S.bp === "jr") {
    h = journalView();
  } else if (S.bp === "bal") {
    h = `<div style="position:relative;height:100%;min-height:120px"><canvas id="balcv" style="position:absolute;inset:0;width:100%;height:100%"></canvas></div>`;
  } else {
    const A = s.actions || [];
    h = `<div class="emptyrow" style="padding:7px 10px">Everything the agents and you did, newest first</div>`;
    h += `<table><tr><th>#</th><th>Time</th><th>Agent</th><th>Action</th><th>Note</th></tr>` +
      A.map(a => `<tr><td class="mut">${a.id}</td><td class="mut">${hhmm(a.ts)}</td><td>${agPill(a.agent)}</td><td>${esc(actText(a))}</td><td class="mut" dir="auto">${esc(a.detail || "")}</td></tr>`).join("") + `</table>`;
  }
  $("#bpbody").innerHTML = h;
  if (S.bp === "bal") drawBalance();
  if (S.bp === "perf") drawPerf();
  if (S.bp === "rp") drawReplay();
  if (S.bp === "pr") drawPractice();
}
function drawBalance() {
  const cv = $("#balcv"); if (!cv) return;
  const s = S.snap, a = s.account;
  const pts = [a.start]; (s.history || []).slice().reverse().forEach(h => pts.push(pts[pts.length - 1] + h.pnl)); pts.push(a.equity);
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr; const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0);
  const mn = Math.min(...pts), mx = Math.max(...pts), Y = v => 10 + (mx - v) / ((mx - mn) || 1) * (h - 24), X = i => 10 + i / (pts.length - 1) * (w - 70);
  x.strokeStyle = "#2962ff"; x.lineWidth = 1.6; x.beginPath(); pts.forEach((v, i) => (i ? x.lineTo(X(i), Y(v)) : x.moveTo(X(i), Y(v)))); x.stroke();
  x.lineTo(X(pts.length - 1), h - 10); x.lineTo(X(0), h - 10); x.closePath(); x.fillStyle = "#2962ff14"; x.fill();
  x.fillStyle = "#787b86"; x.font = "10px sans-serif"; x.fillText(usd(mx), w - 56, 14); x.fillText(usd(mn), w - 56, h - 12);
}

/* ---------- Gemini sidebar ---------- */
function paintSide() {
  const s = S.snap;
  const model = s.llm ? s.llm.replace(/^openai\//, "") : "rules-engine";
  $("#code").innerHTML = `<span class="p">›</span> <span class="k">build</span> desk · CoinPilot<br>
    <span class="p">›</span> <span class="k">split</span> roles → 6 agents<br>
    <span class="p">›</span> <span class="k">spawn</span> <span class="ce">entry</span> <span class="cs">scalper</span> <span class="ch">hedge</span><br>
    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span class="cr">risk</span> <span class="cx">exit</span> <span class="cn">news</span><br>
    <span class="p">›</span> <span class="k">model</span> ${esc(model)} · ${esc(s.style)}<br>
    <span class="p">›</span> <span class="k">click</span> BUY / SELL · ${Math.min(6, s.coins.length)} charts <span class="caret"></span>`;
  // per-agent activity bars from the last actions (8 buckets of ~recent activity)
  const A = s.actions || [];
  const live = (s.agents || []).filter(a => a.live).length;
  $("#nlive").textContent = s.running ? `● ${6} live` : "○ paused";
  $("#agents").innerHTML = (s.agents || []).map(a => {
    const mine = A.filter(z => z.agent === a.key).length;
    const bars = Array.from({ length: 8 }, (_, i) => 3 + ((mine * 7 + i * 13 + a.key.length * 5) % 8) * (a.live ? 1 : .4));
    return `<div class="agrow ${S.af ? (S.af === a.key ? "afon" : "afoff") : ""}" title="${esc(a.say || a.status || "")} · click: show only ${a.key}" onclick="agFilter('${a.key}')"><span class="d" style="background:${COL[a.key]}"></span><span class="n">${a.key}</span>
      <span class="s">${esc(a.en || a.status || "")}</span>
      <span class="bars">${bars.map(b => `<i style="height:${b}px;background:${COL[a.key]}"></i>`).join("")}</span></div>`;
  }).join("");
  // actions: oldest → newest, auto-scroll to the newest like the video
  const acts = (S.af ? A.filter(z => z.agent === S.af) : A).slice(0, 24).reverse();
  const af = $("#affilt"); if (af) af.innerHTML = S.af ? `showing only <b style="color:${COL[S.af]}">${S.af}</b> <button onclick="agFilter('')">✕ all</button>` : "";
  const box = $("#acts"), gb = $("#gbody");
  const atBottom = gb.scrollHeight - gb.scrollTop - gb.clientHeight < 40;
  const maxId = A.length ? A[0].id : 0;
  box.innerHTML = acts.length ? acts.map(a => `<div class="act ${a.id > S.seen && S.seen ? "fresh" : ""}"><span class="no">${a.id}</span>
      <span class="tag ${a.agent}" style="background:${COL[a.agent] || "#787b86"}">${esc(a.agent)}</span>
      <span class="tx" title="${esc(a.detail || "")}">${esc(actText(a))}</span>${a.tag ? `<span class="tt ${a.tag}">${a.tag}</span>` : "<span></span>"}</div>`).join("")
    : `<div class="mut" style="padding:6px 0">Press ▶ Start — the agents begin clicking.</div>`;
  if (maxId > S.seen && (atBottom || !S.seen)) gb.scrollTop = gb.scrollHeight;
  S.seen = maxId;
  $("#reply").innerHTML = S.reply || "";
  $("#sty").innerHTML = STYLES.map(([k, l]) => `<button class="${s.style === k ? "on" : ""}" onclick="setStyle('${k}')">${l}</button>`).join("");
}

function paintChrome() {
  const s = S.snap, A = s.actions || [];
  const top = (A.find(a => a.coin) || {}).coin || (s.coins[0] || {}).coin || "BTC";
  $("#ttl").textContent = `${top} — Swarm 6`;
  document.title = `${top} — Swarm 6 · CoinPilot`;
  $("#tsym").textContent = pair(top);
  const rp = $("#runpill"); rp.classList.toggle("off", !s.running);
  $("span", rp).textContent = s.running ? "RUNNING · 6 cursors" : "PAUSED · 6 cursors";
  $("#tog").classList.toggle("off", !s.running);
  $("#runrow").classList.toggle("off", !s.running);
  $("#runtxt").textContent = s.running ? "Running 6 agents on this tab" : "Agents paused";
  const sb = $("#stopbtn"); sb.classList.toggle("go", !s.running); $("span", sb).textContent = s.running ? "Stop" : "Start";
}

function paint() {
  if (!S.snap) return;
  paintMini(); paintChrome(); paintMkt();
  if (S.screen === "trade" || S.screen === "all") paintGrid();
  paintStrip(); paintBottom(); paintSide();
}

/* ---------- actions ---------- */
async function openTrade(coin, side) {
  if (S.busy[coin]) return;
  let q = "";
  if (S.otype === "limit") {
    const c = (S.snap.coins || []).find(z => z.coin === coin), px = c && c.price;
    const def = px ? px * (side === "long" ? 0.99 : 1.01) : "";
    const v = prompt(`Limit ${side === "long" ? "BUY" : "SELL"} ${coin}USDT — now ${fmt(px)}\nEnter your price (${side === "long" ? "below" : "above"} the market):`, def ? (+def.toPrecision(6)).toString() : "");
    if (v == null) return;
    const lp = parseFloat(String(v).replace(/,/g, "")); if (!(lp > 0)) { alert("מחיר לא תקין"); return; }
    q += `&limit=${lp}`;
  }
  if (S.trail) q += "&trail=1";
  S.busy[coin] = true; paint();
  let ok = false, r = null;
  const sz = S.amode === "risk" ? `risk=${S.risk}` : `amount=${S.amount}`;
  try { r = await api(`/api/room/open/${encodeURIComponent(coin)}?side=${side}&${sz}&lev=${S.lev}&pf=${S.pf}${q}`, { method: "POST" }); ok = true; }
  catch (e) { alert("לא נפתחה עסקה: " + (e.detail || e.error || "")); }
  S.busy[coin] = false; if (ok) { S.bp = r && r.pending ? "ord" : "mine"; S.pin = coin; if (r && r.pending) NOTE.toast(`⏳ Limit order placed · ${coin}`, "Waiting for your price (24h)", "info", coin); }
  await poll(); if (ok) showChart(coin);
}
async function partialClose(id) {
  try { await api(`/api/room/partial/${id}?frac=0.5`, { method: "POST" }); } catch (e) { alert("לא נסגר: " + (e.detail || e.error || "")); }
  await poll();
}
async function cancelOrder(id) {
  try { await api(`/api/room/cancel/${id}`, { method: "POST" }); } catch (e) { alert("לא בוטל: " + (e.detail || e.error || "")); }
  await poll();
}
async function setTrail(id, on) {
  try { await api(`/api/room/trail/${id}?on=${on ? 1 : 0}`, { method: "POST" }); } catch (e) {}
  await poll();
}
async function closeTrade(coin, id) {
  try { await api(`/api/room/close/${encodeURIComponent(coin)}?pf=${S.pf}${id ? "&id=" + id : ""}`, { method: "POST" }); }
  catch (e) { alert("לא נסגר: " + (e.detail || e.error || "")); }
  await poll();
}
async function toggleRoom() {
  const on = S.snap && S.snap.running;
  await api(`/api/room/${on ? "stop" : "start"}`, { method: "POST" });
  await poll();
}
function setStyle(k) { S.style = k; api(`/api/room/style/${k}`, { method: "POST" }).then(poll); }
/* which 6 charts are on screen: the one you picked/just traded, your trades, the agents' trades, the strongest signals */
function chooseSix(s) {
  const by = {}; s.coins.forEach(c => (by[c.coin] = c));
  const P = (s.positions || []).slice().sort((a, b) => b.ts - a.ts);
  const sig = s.coins.filter(c => c.action === "trade").sort((a, b) => (b.strength || 0) - (a.strength || 0)).map(c => c.coin);
  const order = [...P.filter(p => p.agent === "you").map(p => p.coin), ...P.filter(p => p.agent !== "you").map(p => p.coin), ...sig, ...s.coins.map(c => c.coin)];
  const out = [];
  order.forEach(c => { if (c && by[c] && !out.includes(c) && out.length < 6) out.push(c); });
  if (S.pin && by[S.pin] && !out.includes(S.pin)) out[Math.min(5, out.length)] = S.pin;   // the coin you picked always gets a chart
  return out.map(c => by[c]);
}
/* the 6 agent charts are split into two rooms of 3 (bigger, calmer), or all 6 at once */
function setGpage(pg) { S.gpage = pg; LS.set("gpage", pg); const g = $("#grid"); if (g) g.dataset.key = ""; paintGrid(); }
function paintPager(six, s) {
  const el = $("#gpg"); if (!el) return;
  const P = s.positions || [], open = new Set(P.map(p => p.coin)), mine = new Set(P.filter(p => p.agent === "you").map(p => p.coin));
  const room = pg => {
    const cs = six.slice(pg * 3, pg * 3 + 3); if (!cs.length) return "";
    const n = cs.filter(c => open.has(c.coin)).length;
    return `<button class="${S.gpage === pg ? "on" : ""}" onclick="setGpage(${pg})"><b>${pg ? "② Room 2" : "① Room 1"}</b>${cs.map(c => `<span class="${mine.has(c.coin) ? "me" : open.has(c.coin) ? "in" : ""}">${esc(c.coin)}</span>`).join("")}${n ? `<i>${n} open</i>` : ""}</button>`;
  };
  el.innerHTML = room(0) + room(1) + (six.length > 3 ? `<button class="all ${S.gpage === 2 ? "on" : ""}" onclick="setGpage(2)">▦ All 6</button>` : "")
    + `<button class="foc" title="One coin, every agent's view of it" onclick="openFocus('${esc(S.pin || (six[0] || {}).coin || "BTC")}')">🎯 Focus ${esc(S.pin || (six[0] || {}).coin || "")}</button>`;
}
/* ---------- per-chart timeframe (stays in the small chart) ---------- */
const CELL_TFS = ["1m", "5m", "15m", "1h", "4h", "1D", "1W"];
function baseTf() { return ({ scalp: "5m", day: "15m", swing: "1h" })[S.snap ? S.snap.style : "day"] || "15m"; }
function cellTf(coin, tf) {
  if (tf === baseTf()) delete S.ctf[coin]; else S.ctf[coin] = tf;
  LS.set("ctf", S.ctf); delete S.cv[coin]; renderCell(coin);
}
/* each small chart keeps its own candles + a view window: span = bars shown, off = bars scrolled back */
function cvState(coin) {
  const tf = S.ctf[coin] || baseTf();
  let st = S.cv[coin];
  if (!st || st.tf !== tf) st = S.cv[coin] = { tf, K: [], off: 0, span: 80, t: 0, more: true, busy: false };
  return st;
}
async function cvLoad(coin, older) {
  const st = cvState(coin); if (st.busy) return; st.busy = true;
  const tf = st.tf;
  try {
    const end = older && st.K.length ? st.K[0][0] - 1 : 0;
    const r = await fetch(`/api/chart/${encodeURIComponent(coin)}?tf=${tf}&bars=300&end=${end}&pf=${S.pf}`);
    const d = r.ok ? await r.json() : { candles: [] };
    if (S.cv[coin] !== st) return;
    const rows = d.candles || [];
    if (older) { const old = rows.filter(k => !st.K.length || k[0] < st.K[0][0]); if (!old.length) st.more = false; st.K = old.concat(st.K); }
    else if (rows.length) { st.K = st.K.filter(k => k[0] < rows[0][0]).concat(rows); }
    st.t = Date.now();
  } catch (e) { st.t = Date.now(); }
  st.busy = false; renderCell(coin);
}
function renderCell(coin) {
  const cell = document.querySelector(`.cell[data-coin="${coin}"]`), d = S.cells[coin];
  if (!cell || !d) return;
  const st = cvState(coin);
  if (!st.busy && Date.now() - st.t > 30000) cvLoad(coin, false);
  let K = st.K, cc = d.c;
  if (!K.length && st.tf === baseTf()) K = d.c.candles || [];
  if (K.length) {
    st.span = Math.max(10, Math.min(st.span, 600));
    const span = Math.min(st.span, K.length);
    st.off = Math.max(0, Math.min(st.off, K.length - span));
    const end = K.length - st.off, from = Math.max(0, end - span), vis = K.slice(from, end);
    cc = Object.assign({}, d.c, { candles: vis, full: K, from, panned: st.off > 0, livePx: K[K.length - 1][4] });
    if (end - span <= 0 && (st.off > 0 || st.span > K.length) && st.more && st.K.length) cvLoad(coin, true);
  } else cc = Object.assign({}, d.c, { candles: [] });
  cell.classList.toggle("panned", st.off > 0);
  cc.pend = (S.snap.pending || []).filter(o => o.coin === coin);
  cc.alerts = (S.snap.alerts || []).filter(a => a.coin === coin && a.status === "active");
  let pos = d.pos;
  cc.yr = st.yr || null;
  if (S.drag && S.drag.coin === coin && pos && pos.id === S.drag.p.id) { pos = Object.assign({}, pos, { [S.drag.k]: S.drag.v }); cc.yr = cc.yr || S.drag.yr; }
  drawCell(cell, cc, pos);
  if (cc.candles.length) pinsFor(cell, cc, pos); else $(".pins", cell).innerHTML = "";
}
function cellLive(coin) { const st = cvState(coin); st.off = 0; renderCell(coin); }
/* finger / mouse: drag sideways = scroll through time, pinch / wheel = zoom (page still scrolls vertically) */
/* TradingView-style controls on every small chart:
   drag = scroll through time · wheel / pinch = zoom around the cursor / fingers
   drag the PRICE AXIS up/down = stretch / squeeze the candles · double-click (double-tap) the axis = auto-scale
   while scaled by hand, mouse drag also moves the chart up/down; the "A" chip on the axis returns to auto */
function cellZoom(coin, factor, frac) {
  const st = cvState(coin), K = st.K.length ? st.K : ((S.cells[coin] || {}).c || {}).candles || [];
  const n = K.length; if (!n) return;
  const span = Math.min(st.span, n), end = n - st.off, from = end - span;
  const f = frac == null ? 1 : Math.max(0, Math.min(1, frac));
  const anchor = from + span * f;
  const ns = Math.max(10, Math.min(600, Math.round(span * factor)));
  let nf = Math.round(anchor - ns * f);
  st.span = ns; st.off = Math.max(0, n - (nf + ns));
  renderCell(coin);
}
function cellAuto(coin) { const st = cvState(coin); st.yr = null; renderCell(coin); }
function yScaled(r0, dy) { const f = Math.exp(dy * 0.006), c = (r0.mn + r0.mx) / 2, h = (r0.mx - r0.mn) / 2 * f; return { mn: c - h, mx: c + h }; }
function cellGestures(cell) {
  const coin = cell.dataset.coin, cv = $("canvas", cell);
  const bw = () => (cell.clientWidth - 56) / Math.max(1, cvState(coin).span);
  let drag = null, pinch = null, lastTap = 0;
  const rel = (cx, cy) => { const r = cv.getBoundingClientRect(); return [cx - r.left, cy - r.top]; };
  const onAxis = cx => { const sc = cell._scale; return sc && rel(cx, 0)[0] > sc.w - sc.AXW; };
  const frac = cx => { const sc = cell._scale; return sc ? rel(cx, 0)[0] / (sc.w - sc.AXW) : 1; };
  const pan = (dx, dy) => {
    const st = cvState(coin); st.off = Math.max(0, drag.off + Math.round(dx / bw()));
    if (dy != null && st.yr && drag.yr) { const sc = cell._scale, k = (drag.yr.mx - drag.yr.mn) / Math.max(1, sc.bot - sc.top); st.yr = { mn: drag.yr.mn + dy * k, mx: drag.yr.mx + dy * k }; }
    renderCell(coin);
  };
  const startY = () => { const st = cvState(coin), sc = cell._scale; return st.yr || (sc ? { mn: sc.mn, mx: sc.mx } : null); };
  cv.addEventListener("wheel", e => {
    const st = cvState(coin);
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) { e.preventDefault(); st.off = Math.max(0, st.off + Math.round(e.deltaX / bw())); renderCell(coin); return; }
    if (!e.ctrlKey && !e.altKey && !cell.matches(":hover")) return;
    e.preventDefault();
    if (onAxis(e.clientX)) { const r0 = startY(); if (r0) { st.yr = yScaled(r0, e.deltaY > 0 ? 25 : -25); renderCell(coin); } return; }
    cellZoom(coin, e.deltaY > 0 ? 1.12 : 1 / 1.12, frac(e.clientX));
  }, { passive: false });
  cv.addEventListener("dblclick", e => { if (onAxis(e.clientX)) cellAuto(coin); else { const st = cvState(coin); st.off = 0; st.span = 80; st.yr = null; renderCell(coin); } });
  /* grab YOUR SL / TP line and drag it up / down (released → saved) */
  const grab = (cx, cy) => {
    const sc = cell._scale, d = S.cells[coin]; if (!sc || !d || !d.pos || d.pos.agent !== "you") return null;
    const [x, y] = rel(cx, cy); if (x > sc.w - sc.AXW) return null;
    const hit = lineHit([d.pos], sc.Y, y, 12); if (!hit) return null;
    S.drag = { coin, p: d.pos, k: hit.k, v: d.pos[hit.k], yr: { mn: sc.mn, mx: sc.mx } }; cell.classList.add("lining"); return S.drag;
  };
  const moveLine = cy => { const sc = cell._scale; if (!sc) return; S.drag.v = sc.P(rel(0, cy)[1]); renderCell(coin); };
  const dropLine = () => { const d = S.drag; S.drag = null; cell.classList.remove("lining"); cell._noclick = Date.now(); if (d && Math.abs(d.v - d.p[d.k]) > 0) commitLine(d.p, d.k, +d.v.toPrecision(8)); else renderCell(coin); };
  const axisMove = cy => { const st = cvState(coin); st.yr = yScaled(drag.yr, cy - drag.y); renderCell(coin); };
  cv.addEventListener("mousedown", e => {
    e.preventDefault();
    if (onAxis(e.clientX)) { const r0 = startY(); if (r0) drag = { axis: true, y: e.clientY, yr: r0 }; return; }
    if (grab(e.clientX, e.clientY)) { drag = { line: true }; return; }
    drag = { x: e.clientX, y: e.clientY, off: cvState(coin).off, yr: cvState(coin).yr, moved: false };
  });
  window.addEventListener("mousemove", e => {
    if (!drag || drag.touch) return;
    if (drag.line) { moveLine(e.clientY); return; }
    if (drag.axis) { drag.moved = true; axisMove(e.clientY); return; }
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true; pan(dx, dy);
  });
  window.addEventListener("mouseup", () => { if (drag && !drag.touch) { if (drag.line) dropLine(); else if (drag.moved) cell._noclick = Date.now(); drag = null; } });
  cv.addEventListener("mousemove", e => {
    if (drag) return;
    if (onAxis(e.clientX)) { cv.style.cursor = "ns-resize"; return; }
    const sc = cell._scale, d = S.cells[coin];
    cv.style.cursor = sc && d && d.pos && d.pos.agent === "you" && lineHit([d.pos], sc.Y, rel(0, e.clientY)[1], 12) ? "ns-resize" : "grab";
  });
  cv.addEventListener("touchstart", e => {
    if (e.touches.length === 2) {
      const [a, b] = e.touches;
      pinch = { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) || 1, span: cvState(coin).span, off: cvState(coin).off, f: frac((a.clientX + b.clientX) / 2) };
      if (S.drag) { S.drag = null; renderCell(coin); } drag = null;
    } else if (e.touches.length === 1) {
      const t = e.touches[0];
      if (onAxis(t.clientX)) {
        const now = Date.now(); if (now - lastTap < 320) { cellAuto(coin); lastTap = 0; drag = null; return; } lastTap = now;
        const r0 = startY(); drag = r0 ? { axis: true, y: t.clientY, yr: r0, touch: true } : null; return;
      }
      drag = grab(t.clientX, t.clientY) ? { line: true, touch: true } : { x: t.clientX, y: t.clientY, off: cvState(coin).off, touch: true, dir: 0 };
    }
  }, { passive: true });
  cv.addEventListener("touchmove", e => {
    if (drag && drag.line && e.touches.length === 1) { e.preventDefault(); moveLine(e.touches[0].clientY); return; }
    if (drag && drag.axis && e.touches.length === 1) { e.preventDefault(); drag.moved = true; axisMove(e.touches[0].clientY); return; }
    if (pinch && e.touches.length === 2) {
      e.preventDefault(); const [a, b] = e.touches, d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) || 1;
      const st = cvState(coin); st.span = pinch.span; st.off = pinch.off;
      cellZoom(coin, pinch.d / d, pinch.f); return;
    }
    if (!drag || e.touches.length !== 1) return;
    const t = e.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
    if (!drag.dir && Math.abs(dx) + Math.abs(dy) > 6) drag.dir = Math.abs(dx) > Math.abs(dy) ? 1 : 2;
    if (drag.dir === 1) { e.preventDefault(); drag.moved = true; pan(dx); }
  }, { passive: false });
  cv.addEventListener("touchend", e => {
    if (drag && drag.line) { dropLine(); drag = null; return; }
    if (drag && drag.moved) cell._noclick = Date.now();
    if (e.touches.length < 2) pinch = null; if (!e.touches.length) drag = null;
  });
}
function pin(coin) { const c = document.querySelector(`.cell[data-coin="${coin}"]`); if (c && c._noclick && Date.now() - c._noclick < 400) return; S.pin = coin; paint(); }
function showChart(coin) {
  if (typeof V !== "undefined" && V.open) return;
  const cell = document.querySelector(`.cell[data-coin="${coin}"]`); if (!cell) return;
  cell.scrollIntoView({ behavior: "smooth", block: "center" });
  cell.classList.remove("flash"); void cell.offsetWidth; cell.classList.add("flash");
}
function paintMkt() {
  const s = S.snap, mine = {}, ag = {};
  (s.positions || []).forEach(p => (p.agent === "you" ? (mine[p.coin] = p) : (ag[p.coin] = p)));
  const shown = new Set(chooseSix(s).map(c => c.coin));
  $("#mkt").innerHTML = `<button class="mc wled" title="Edit watchlist: choose, order and add coins" onclick="wlOpen()">✎ Watchlist</button><span class="mh">Agents research ${s.coins.length} coins</span>` + s.coins.map(c => {
    const t = c.action === "trade", m = mine[c.coin], a = ag[c.coin];
    return `<button class="mc ${shown.has(c.coin) ? "on" : ""}" onclick="openChart('${esc(c.coin)}')">
      <b>${esc(c.coin)}</b><span class="num ${c.chg24 == null || c.chg24 >= 0 ? "up" : "dn"}">${c.chg24 == null ? "" : (c.chg24 >= 0 ? "+" : "") + c.chg24.toFixed(1) + "%"}</span>
      ${t ? `<i class="${c.side > 0 ? "sb" : "ss"}">${c.side > 0 ? "▲" : "▼"}</i>` : ""}${m ? `<i class="me">you</i>` : ""}${a ? `<i class="ag" style="background:${COL[a.agent] || "#787b86"}"></i>` : ""}</button>`;
  }).join("");
  const free = s.account.free;
  $("#free").textContent = `free ${usd(free)}`;
  const amt = $("#amt"), lev = $("#lev");
  if (document.activeElement !== amt) amt.value = S.amode === "risk" ? S.risk : S.amount;
  $("#amode").value = S.amode;
  lev.value = String(S.lev);
}
function showMine() { const t = $("#bptabs"); if (t) t.scrollIntoView({ behavior: "smooth", block: "start" }); }
function mineTable(s) {
  const P = (s.positions || []).filter(p => p.agent === "you"), H = (s.history || []).filter(p => p.agent === "you");
  const real = H.reduce((a, p) => a + p.pnl, 0), un = P.reduce((a, p) => a + p.upnl, 0);
  let h = `<div class="emptyrow" style="padding:7px 10px">Your trades · open <b>${P.length}</b> · unrealized <b class="${un >= 0 ? "up" : "dn"}">${sgn(un)}</b> · closed <b>${H.length}</b> · realized <b class="${real >= 0 ? "up" : "dn"}">${sgn(real)}</b></div>`;
  const PO = s.pending || [];
  if (PO.length) h += `<div class="emptyrow" style="padding:4px 10px">⏳ ${PO.length} limit order${PO.length > 1 ? "s" : ""} waiting — <a href="#" onclick="setBp('ord');return false">see Orders</a></div>`;
  if (!P.length && !H.length) return h + `<div class="emptyrow">You haven't traded yet. Press <b style="color:#2962ff">BUY</b> or <b style="color:#f23645">SELL</b> on any chart — your trade will appear here.</div>`;
  const td = (l, v, c) => `<td data-l="${l}" class="${c || ""}">${v}</td>`;
  h += `<table class="rt"><tr><th>Status</th><th>Symbol</th><th>Side</th><th>Invested</th><th>Size</th><th>Entry</th><th>Take Profit</th><th>Stop Loss</th><th>Last / Exit</th><th>P&amp;L</th><th></th></tr>`;
  h += P.map(p => `<tr onclick="openChart('${esc(p.coin)}')">` + td("", `<b style="color:#2962ff">OPEN</b>`, "st") + td("", coinIc(p.coin) + `<b>${esc(p.symbol)}</b>`, "sy")
      + td("Side", p.side > 0 ? "Long" : "Short", "side " + (p.side > 0 ? "l" : "s")) + td("Invested", `${usd(p.margin)} ×${p.lev}`, "num")
      + td("Size", fmt(p.qty), "num") + td("Entry", fmt(p.entry), "num") + td("Take Profit", fmt(p.tp), "num up") + td("Stop Loss", fmt(p.sl) + (p.be ? " · BE" : ""), "num dn")
      + td("Last", fmt(p.last), "num") + td("P&amp;L", `${spark(S.upHist[p.id], p.upnl >= 0 ? "#089981" : "#f23645", 54, 14)} ${sgn(p.upnl)} <span class="mut">(${(p.upnl / (p.margin || 1) * 100).toFixed(1)}%)</span>`, "num pl " + (p.upnl >= 0 ? "up" : "dn"))
      + `<td class="cx"><button class="xx half" title="Close half" onclick="event.stopPropagation();partialClose(${p.id})">½</button><button class="xx trl ${p.trail ? "on" : ""}" title="Trailing stop" onclick="event.stopPropagation();setTrail(${p.id},${p.trail ? 0 : 1})">⤴ Trail</button><button class="xx" title="Close" onclick="event.stopPropagation();closeTrade('${esc(p.coin)}',${p.id})">✕ Close</button></td></tr>`
      + `<tr class="rvrow"><td colspan="11">${coachBox(p)}</td></tr>`).join("");
  h += H.map(p => `<tr class="done">` + td("", `<span class="mut">${hhmm(p.exit_ts)} · ${({ tp: "take profit", sl: "stop", stall: "stalled", expired: "expired", manual: "closed" })[p.reason] || esc(p.reason)}</span>`, "st")
      + td("", coinIc(p.coin) + `<b>${esc(pair(p.coin))}</b>`, "sy") + td("Side", p.side > 0 ? "Long" : "Short", "side " + (p.side > 0 ? "l" : "s"))
      + td("Invested", "—", "mut hide") + td("Size", fmt(p.qty), "num") + td("Entry", fmt(p.entry), "num") + td("Take Profit", "—", "mut hide") + td("Stop Loss", "—", "mut hide")
      + td("Exit", fmt(p.exit), "num") + td("P&amp;L", sgn(p.pnl), "num pl " + (p.pnl >= 0 ? "up" : "dn")) + `<td class="cx"></td></tr>`).join("");
  return h + `</table>`;
}
/* ---------- trade coach ---------- */
const VERD = { keep: ["KEEP", "keep", "להשאיר"], adjust: ["ADJUST", "adj", "לשנות"], close: ["CLOSE?", "cls", "לשקול סגירה"], unknown: ["?", "unk", ""] };
function coachBox(p) {
  const r = p.review;
  if (!r) return `<div class="coach wait">🧠 <b>Trade coach</b> מנתח את העסקה שלך…</div>`;
  const [lab, cls, he] = VERD[r.verdict] || VERD.unknown;
  const ic = { ok: "✓", warn: "!", bad: "✕" };
  const sg = r.suggest || {};
  const btns = [];
  if (sg.sl != null && sg.tp != null) btns.push(`<button class="ap" onclick="applyCoach(${p.id},${sg.sl},${sg.tp})">החל סטופ ${fmt(sg.sl)} + יעד ${fmt(sg.tp)}</button>`);
  if (sg.sl != null) btns.push(`<button class="ap2" onclick="applyCoach(${p.id},${sg.sl},0)">רק סטופ → ${fmt(sg.sl)}</button>`);
  if (sg.tp != null) btns.push(`<button class="ap2" onclick="applyCoach(${p.id},0,${sg.tp})">רק יעד → ${fmt(sg.tp)}</button>`);
  if (r.verdict === "close") btns.push(`<button class="cl" onclick="closeTrade('${esc(p.coin)}',${p.id})">✕ סגור עסקה</button>`);
  const age = Math.max(0, Math.round((Date.now() / 1000 - r.ts) / 60));
  return `<div class="coach ${cls}" dir="rtl">
    <div class="ch"><span class="vb ${cls}">${lab}</span><b>${esc(r.headline)}</b><span class="sp"></span>
      <span class="mut">Trade coach · ${age ? age + " דק׳" : "עכשיו"}</span>
      <button class="rc" title="בדוק שוב" onclick="recheck(${p.id})">↻</button></div>
    ${r.ai ? `<div class="ai">🤖 ${esc(r.ai)}</div>` : ""}
    <ul>${(r.points || []).map(t => `<li class="${t.kind}"><i>${ic[t.kind] || "·"}</i>${esc(t.text)}</li>`).join("")}</ul>
    ${btns.length ? `<div class="acts2">${btns.join("")}</div>` : ""}</div>`;
}
async function applyCoach(id, sl, tp) {
  try { await api(`/api/room/adjust/${id}?sl=${sl || 0}&tp=${tp || 0}`, { method: "POST" }); }
  catch (e) { alert("לא עודכן: " + (e.detail || e.error || "")); }
  await poll();
}
async function recheck(id) {
  const b = event && event.target; if (b) b.classList.add("spin1");
  try { await api(`/api/review/${id}`, { method: "POST" }); } catch (e) {}
  await poll();
}
function setBp(k) { S.bp = k; if (S.snap) paintBottom(); }

/* ---------- performance ---------- */
async function loadStats() {
  if (S._stl) return; S._stl = true;
  try { S.stats = await api("/api/stats?pf=" + S.pf); S.stats.t = Date.now(); } catch (e) {}
  S._stl = false; if (S.bp === "perf") paintBottom();
}
const AGNAME = { you: "You", agents: "Agents (all)", entry: "entry", scalper: "scalper", hedge: "hedge", risk: "risk", exit: "exit", news: "news" };
function perfSel(k) { S.perfBy = k; paintBottom(); }
function perfView() {
  const st = S.stats;
  if (!st || Date.now() - st.t > 30000) loadStats();
  if (!st) return `<div class="emptyrow">Loading performance…</div>`;
  const a = st.all;
  if (!a.n) return `<div class="emptyrow">No closed trades yet — performance appears after the first trade closes.</div>`;
  const card = (l, v, c) => `<div class="pc"><span>${l}</span><b class="num ${c || ""}">${v}</b></div>`;
  let h = `<div class="pcards">${card("Closed trades", a.n)}${card("Win rate", a.win + "%")}${card("Total P&amp;L", sgn(a.pnl), a.pnl >= 0 ? "up" : "dn")}${card("Max drawdown", "-" + usd(a.max_dd).replace("$", "$") + ` <small>(${a.max_dd_pct}%)</small>`, "dn")}${card("Avg R", (a.avg_r >= 0 ? "+" : "") + a.avg_r + "R")}${card("Profit factor", a.pf == null ? "∞" : a.pf)}${card("Best", sgn(a.best), "up")}${card("Worst", sgn(a.worst), "dn")}</div>`;
  h += `<div class="eqwrap"><canvas id="perfcv"></canvas></div>`;
  const by = S.perfBy || "owner";
  h += `<div class="pseg">${[["owner", "You vs agents"], ["agent", "By agent"], ["coin", "By coin"]].map(([k, l]) => `<button class="${by === k ? "on" : ""}" onclick="perfSel('${k}')">${l}</button>`).join("")}</div>`;
  const rows = by === "coin" ? st.coins.map(c => [c.coin, c]) : Object.entries(by === "agent" ? st.agents : st.owners);
  const nm = k => by === "coin" ? coinIc(k) + `<b>${esc(k)}</b>` : (COL[k] ? agPill(k) : `<b>${esc(AGNAME[k] || k)}</b>`);
  h += `<table class="rt"><tr><th>${by === "coin" ? "Coin" : "Who"}</th><th>Trades</th><th>Win %</th><th>P&amp;L</th><th>Avg R</th><th>Max DD</th><th>Best</th><th>Worst</th></tr>` +
    rows.map(([k, g]) => `<tr><td data-l="" class="sy">${nm(k)}</td><td data-l="Trades" class="num">${g.n}</td><td data-l="Win %" class="num">${g.win}%</td>
      <td data-l="P&amp;L" class="num ${g.pnl >= 0 ? "up" : "dn"}">${sgn(g.pnl)}</td><td data-l="Avg R" class="num">${g.avg_r}R</td><td data-l="Max DD" class="num dn">-${usd(g.max_dd)}</td>
      <td data-l="Best" class="num up">${sgn(g.best)}</td><td data-l="Worst" class="num dn">${sgn(g.worst)}</td></tr>`).join("") + `</table>`;
  return h;
}
function drawPerf() {
  const cv = $("#perfcv"), st = S.stats; if (!cv || !st || !st.curve.length) return;
  const pts = [[st.curve[0][0] - 1, st.start]].concat(st.curve);
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr; const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0);
  const vals = pts.map(p => p[1]); let mn = Math.min(...vals, st.start), mx = Math.max(...vals, st.start); const pd = (mx - mn) * 0.1 || 1; mn -= pd; mx += pd;
  const Y = v => 8 + (mx - v) / (mx - mn) * (h - 22), X = i => 8 + i / Math.max(1, pts.length - 1) * (w - 76);
  x.strokeStyle = "#b2b5be"; x.setLineDash([3, 3]); x.beginPath(); x.moveTo(8, Y(st.start)); x.lineTo(w - 68, Y(st.start)); x.stroke(); x.setLineDash([]);
  let peak = -1e18; x.fillStyle = "#f2364522";
  pts.forEach((p, i) => { peak = Math.max(peak, p[1]); if (p[1] < peak) x.fillRect(X(i) - 1, Y(peak), 2, Y(p[1]) - Y(peak)); });
  const up = vals[vals.length - 1] >= st.start;
  x.strokeStyle = up ? "#089981" : "#f23645"; x.lineWidth = 1.8; x.beginPath(); pts.forEach((p, i) => (i ? x.lineTo(X(i), Y(p[1])) : x.moveTo(X(i), Y(p[1])))); x.stroke();
  x.lineTo(X(pts.length - 1), h - 14); x.lineTo(X(0), h - 14); x.closePath(); x.fillStyle = up ? "#08998114" : "#f2364514"; x.fill();
  x.fillStyle = "#787b86"; x.font = "10px sans-serif"; x.fillText(usd(mx - pd), w - 64, 14); x.fillText(usd(mn + pd), w - 64, h - 16);
  x.fillText("Equity curve · red = drawdown", 10, h - 2);
}

/* ---------- trading journal ---------- */
async function loadJr(ai) {
  if (S._jrl) return; S._jrl = true;
  if (ai) { S.jrAi = "…"; paintBottom(); }
  try { const d = await api("/api/journal" + (ai ? "?ai=1" : "")); d.t = Date.now(); if (ai) S.jrAi = d.ai || "המאמן החכם לא זמין כרגע (אין חיבור ל-LLM)"; S.jr = d; } catch (e) { if (ai) S.jrAi = "שגיאה"; }
  S._jrl = false; if (S.bp === "jr") paintBottom();
}
function journalView() {
  const j = S.jr;
  if (!j || Date.now() - j.t > 30000) loadJr(false);
  if (!j) return `<div class="emptyrow">Loading journal…</div>`;
  if (!j.n) return `<div class="emptyrow" dir="rtl">היומן ריק. אחרי שתסגור עסקה שלך, יופיע כאן סיכום אוטומטי: תוצאה, כמה R, כמה זמן החזקת, האם הקשבת למאמן — ותובנות על טעויות שחוזרות.</div>`;
  let h = `<div class="jr" dir="rtl"><div class="jh"><b>📓 יומן מסחר חכם</b> · ${j.n} עסקאות שלך<span class="sp"></span><button class="ap2" onclick="loadJr(true)">🤖 סיכום מהמאמן</button></div>`;
  h += disciplineBox(j.discipline);
  if (S.jrAi) h += `<div class="ai">${esc(S.jrAi).replace(/\n/g, "<br>")}</div>`;
  if (j.tips.length) h += `<div class="tips"><b>תובנות</b><ul>${j.tips.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>`;
  const pats = j.patterns.filter(p => p.tag !== "followed_plan");
  if (pats.length) h += `<div class="pats">${pats.map(p => `<span class="pt ${p.pnl < 0 ? "dn" : "up"}">${esc(p.text)} · ×${p.n} · ${sgn(p.pnl)}</span>`).join("")}</div>`;
  h += `<div class="notes">${j.notes.map(n => `<div class="note ${n.pnl >= 0 ? "w" : "l"}" onclick="openChart('${esc(n.coin)}')">
      <div class="nh">${coinIc(n.coin)}<b>${esc(n.coin)}</b> <span class="side ${n.side > 0 ? "l" : "s"}">${n.side > 0 ? "Long" : "Short"}</span>
        <span class="num ${n.pnl >= 0 ? "up" : "dn"}">${sgn(n.pnl)} · ${n.r >= 0 ? "+" : ""}${n.r}R</span><span class="sp"></span><span class="mut">${hhmm(n.exit_ts)} · ${esc(n.hold)}</span></div>
      <div class="nt">${esc(n.lesson)}</div>
      <div class="ntags">${n.tag_text.map((t, i) => `<i class="${n.tags[i] === "followed_plan" ? "ok" : ""}">${esc(t)}</i>`).join("")}${n.coach ? `<i class="co">מאמן בפתיחה: ${({ keep: "להשאיר", adjust: "לשנות", close: "לא להיכנס" })[n.coach] || n.coach}</i>` : ""}</div></div>`).join("")}</div></div>`;
  return h;
}

/* the "Ask Gemini" box: type a coin → the 9-agent analyzer answers in the sidebar */
async function ask() {
  const inp = $("#ask"), q = inp.value.trim(); if (!q) return;
  inp.value = "";
  const low = q.toLowerCase();
  if (["stop", "pause", "עצור"].includes(low)) { if (S.snap.running) await toggleRoom(); return; }
  if (["start", "run", "go", "הפעל"].includes(low)) { if (!S.snap.running) await toggleRoom(); return; }
  const sym = q.replace(/[^A-Za-z0-9]/g, "").toUpperCase();
  S.reply = `<div class="hero" style="border-color:#dadce0;box-shadow:none"><span class="st">✦</span><div><b style="color:#202124">${esc(sym)}</b><div class="sub">9 agents analyzing…</div></div></div>`;
  paintSide();
  try {
    const d = await api(`/api/analyze?symbol=${encodeURIComponent(sym)}&style=${S.snap.style}`);
    const t = d.action === "trade", L = d.side > 0;
    S.reply = `<div class="hero" style="border-color:${t ? (L ? "#2962ff" : "#f23645") : "#dadce0"};box-shadow:none;flex-direction:column;gap:3px">
      <div style="display:flex;width:100%;align-items:center"><b style="color:#202124">${esc(d.symbol)}</b><span class="mut" style="margin-left:6px">${fmt(d.price)}</span>
        <span style="margin-left:auto;font-weight:700;color:${t ? (L ? "#2962ff" : "#f23645") : "#787b86"}">${t ? (L ? "BUY" : "SELL") : "NO TRADE"}</span></div>
      ${t ? `<div class="sub num">entry ${fmt(d.entry)} · SL <span class="dn">${fmt(d.sl)}</span> · TP <span class="up">${fmt(d.tp)}</span> · ${d.rr}R · ${d.agree}/${d.n_agents} agree</div>` : ""}
      <div class="sub" dir="auto">${esc(d.reason || "")}</div>
      ${t ? `<button class="stopbtn" style="margin-top:4px" onclick="paperAsk('${esc(sym)}')">▶ Open in demo</button>` : ""}</div>`;
  } catch (e) { S.reply = `<div class="hero" style="border-color:#dadce0;box-shadow:none"><span class="st">✦</span><div class="sub">${esc(e.detail || e.error || "Couldn't find that coin")}</div></div>`; }
  paintSide();
}
async function paperAsk(sym) {
  let ok = false;
  try { await api(`/api/analyze/paper/${encodeURIComponent(sym)}?style=${S.snap.style}&amount=${S.amount}&lev=${S.lev}&pf=${S.pf}`, { method: "POST" }); S.reply = ""; S.bp = "mine"; S.pin = sym; ok = true; }
  catch (e) { alert("לא נפתחה עסקה: " + (e.detail || e.error || "")); }
  await poll(); if (ok) showChart(sym);
}

async function poll() {
  try {
    const pf = S.pf, snap = await api(`/api/snapshot?style=${S.style}&pf=${pf}`);
    if (pf !== S.pf) return;
    S.snap = snap; S.style = snap.style;
    NOTE.check(snap.actions);
    S.eqHist.push(snap.account.equity); if (S.eqHist.length > 60) S.eqHist.shift();
    (snap.positions || []).forEach(p => { const h = (S.upHist[p.id] = S.upHist[p.id] || []); h.push(p.upnl); if (h.length > 40) h.shift(); });
    paint(); dailyPopup();
  } catch (e) {
    if (!S.snap) $("#acts").innerHTML = `<div class="mut">No connection to the server${e.error ? " · " + esc(e.error) : ""}.</div>`;
  }
}

skeleton();
$("#amt").addEventListener("change", e => {
  const v = parseFloat(e.target.value);
  if (S.amode === "risk") { if (v > 0 && v <= 10) { S.risk = Math.round(v * 10) / 10; LS.set("risk", S.risk); } e.target.value = S.risk; }
  else { if (v >= 0.5) { S.amount = Math.round(v * 100) / 100; LS.set("amount9", S.amount); } e.target.value = S.amount; }
});
$("#amode").addEventListener("change", e => { S.amode = e.target.value; LS.set("amode", S.amode); $("#amt").value = S.amode === "risk" ? S.risk : S.amount; });
setTheme(LS.get("theme", "light")); setScreen(S.screen, true);
$("#lev").addEventListener("change", e => { S.lev = parseFloat(e.target.value) || 5; LS.set("lev", S.lev); });
$("#otype").value = S.otype; $("#trail").checked = S.trail;
$("#otype").addEventListener("change", e => { S.otype = e.target.value; LS.set("otype", S.otype); });
$("#trail").addEventListener("change", e => { S.trail = e.target.checked; LS.set("trail", S.trail); });
if ("serviceWorker" in navigator) window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
poll();
setInterval(poll, 5000);
setInterval(() => moveCursors(true), 2600);   // cursors keep drifting between polls, like live pointers
let rz; window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(paint, 120); });
Object.assign(window, { cellZoom, cellAuto, partialClose, cancelOrder, setTrail, loadJr, perfSel, cellLive, cellTf, applyCoach, recheck, pin, showChart, S, openTrade, closeTrade, toggleRoom, setStyle, setBp, ask, paperAsk });
