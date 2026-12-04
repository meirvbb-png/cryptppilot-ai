"use strict";
const $ = s => document.querySelector(s);
const app = $("#app");
const S = { tab: "room", style: "day", snap: null, az: null, azCoin: "", azStyle: "day", busy: {} };

async function api(path, opt) {
  const r = await fetch(path, Object.assign({ headers: { "content-type": "application/json" } }, opt));
  if (!r.ok) { let d = {}; try { d = await r.json(); } catch (e) {} throw Object.assign(new Error("err"), d); }
  return r.json();
}
const esc = s => (s == null ? "" : String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])));
function fmt(n) {
  if (n == null || isNaN(n)) return "—";
  const a = Math.abs(n);
  const d = a >= 1000 ? 2 : a >= 1 ? 3 : a >= 0.01 ? 5 : a >= 0.0001 ? 7 : 9;
  return Number(n).toLocaleString("en-US", { maximumFractionDigits: d });
}
const usd = n => (n == null ? "—" : (n < 0 ? "-$" : "$") + fmt(Math.abs(n)));
const STYLES = [["scalp", "⚡ סקאלפ"], ["day", "📅 יומי"], ["swing", "🌊 סווינג"]];
const AGCOLOR = { entry: "#3b82f6", scalper: "#a855f7", hedge: "#06b6d4", risk: "#f59e0b", exit: "#22c55e", news: "#eab308" };
const AGHE = { entry: "כניסה", scalper: "סקאלפר", hedge: "גידור", risk: "סיכון", exit: "יציאה", news: "חדשות" };

/* ---------- candlestick canvas (stores price→y scale for the floating pins) ---------- */
function drawChart(cv, c) {
  const candles = c.candles, v = c.action === "trade" ? c : null, pos = c.position;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr;
  const x = cv.getContext("2d"); x.scale(dpr, dpr); x.clearRect(0, 0, w, h);
  if (!candles || candles.length < 2) { x.fillStyle = "#5a6782"; x.font = "12px sans-serif"; x.fillText("טוען…", 10, h / 2); return; }
  const hi = candles.map(k => k[2]), lo = candles.map(k => k[3]);
  let mn = Math.min(...lo), mx = Math.max(...hi);
  [v && v.entry, v && v.sl, v && v.tp, pos && pos.entry, pos && pos.sl, pos && pos.tp].forEach(p => { if (p) { mn = Math.min(mn, p); mx = Math.max(mx, p); } });
  const pad = (mx - mn) * 0.1 || mx * 0.01; mn -= pad; mx += pad;
  const Y = p => h - 5 - (p - mn) / (mx - mn || 1) * (h - 10);
  cv._scale = { Y, h, w };
  const n = candles.length, step = (w - 8) / n, bw = Math.max(1.5, step * 0.62);
  let k = 2 / 21, e = candles[0][4]; const ema = candles.map(z => (e = z[4] * k + e * (1 - k)));
  x.strokeStyle = "#f59e0b80"; x.lineWidth = 1; x.beginPath();
  ema.forEach((p, i) => { const px = 4 + i * step + step / 2; i ? x.lineTo(px, Y(p)) : x.moveTo(px, Y(p)); }); x.stroke();
  candles.forEach((z, i) => {
    const px = 4 + i * step + step / 2, up = z[4] >= z[1], col = up ? "#26d07c" : "#f2495c";
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = 1;
    x.beginPath(); x.moveTo(px, Y(z[2])); x.lineTo(px, Y(z[3])); x.stroke();
    const yo = Y(z[1]), yc = Y(z[4]);
    x.fillRect(px - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yc - yo)));
  });
  const lv = pos || v;
  const line = (p, col, dash) => { if (!p) return; x.strokeStyle = col; x.setLineDash(dash); x.lineWidth = 1; x.beginPath(); x.moveTo(0, Y(p)); x.lineTo(w, Y(p)); x.stroke(); x.setLineDash([]); };
  if (lv) { line(lv.entry, "#93c5fd", [4, 3]); line(lv.sl, "#f2495c", [2, 3]); line(lv.tp, "#26d07c", [2, 3]); }
}

/* floating agent "cursor" pills pinned on the chart at their price level */
function placePins(cv, c) {
  const box = cv.parentElement.querySelector(".pins"); if (!box || !cv._scale) return;
  const { Y, h } = cv._scale; const pins = [];
  const add = (p, cls, label, side) => { if (p == null) return; const y = Math.max(8, Math.min(h - 10, Y(p))); pins.push(`<span class="pin ${cls}" style="top:${y}px;${side}">${label}</span>`); };
  const t = c.action === "trade", pos = c.position;
  if (pos) {
    add(pos.tp, "t", "🎁 יעד", "inset-inline-start:4px");
    add(pos.sl, "s", "📏 סטופ" + (pos.be ? "·כניסה" : ""), "inset-inline-start:4px");
    add(pos.entry, "e", (pos.side > 0 ? "🎯 לונג" : "🎯 שורט"), "inset-inline-end:4px");
  } else if (t) {
    add(c.tp, "t", "🎁 TP", "inset-inline-start:4px");
    add(c.sl, "s", "📏 SL", "inset-inline-start:4px");
    add(c.entry, "e", (c.side > 0 ? "🎯 כניסה▲" : "🎯 כניסה▼"), "inset-inline-end:4px");
  }
  box.innerHTML = pins.join("");
}

/* ---------- views ---------- */
function topbar() {
  const s = S.snap, acc = s && s.account, running = s && s.running;
  const eqUp = acc && acc.equity >= acc.start;
  return `<div class="top">
    <div class="logo">🛰️ <b>CoinPilot</b> <span class="run ${running ? "on" : ""}">${running ? "● RUNNING · 6 סוכנים" : "○ בהשהיה"}</span></div>
    <div class="eq"><div class="tiny muted">הון דמו</div><div class="v num ${eqUp ? "up" : "down"}">${acc ? usd(acc.equity) : "—"}</div></div>
    <button class="btn ${running ? "stop" : "go"}" onclick="toggleRoom()">${running ? "■ עצור" : "▶ הפעל"}</button>
  </div>
  <div class="tabs">
    ${["room,🧠 חדר", "analyze,🔎 מנתח", "port,💼 תיק"].map(t => { const [k, l] = t.split(","); return `<button class="${S.tab === k ? "on" : ""}" onclick="setTab('${k}')">${l}</button>`; }).join("")}
  </div>`;
}

function agentChip(a) {
  return `<div class="agc ${a.live ? "live" : ""}" style="--ac:${a.color}">
    <span class="dot2"></span><span class="em">${a.emoji}</span>
    <span class="nm">${esc(a.he)}</span><span class="stt">${esc(a.status)}</span></div>`;
}

function coinCard(c) {
  const t = c.action === "trade", side = c.side > 0;
  const chg = c.chg24 == null ? "" : `<span class="${c.chg24 >= 0 ? "up" : "down"} num tiny">${c.chg24 >= 0 ? "+" : ""}${c.chg24.toFixed(1)}%</span>`;
  const busy = S.busy[c.coin];
  const p = c.position;
  const lv = t && !p ? `<div class="lvls">
      <span class="e">כניסה<br><b class="num">${fmt(c.entry)}</b></span>
      <span class="s">סטופ<br><b class="num">${fmt(c.sl)}</b></span>
      <span class="t">יעד ${c.rr ? c.rr + "R" : ""}<br><b class="num">${fmt(c.tp)}</b></span></div>` : "";
  const pos = p ? `<div class="posbar"><span>פוזיציה ${p.side > 0 ? "לונג" : "שורט"} ${p.be ? "· 🛡️" : ""} · ${p.best_r}R</span>
      <span class="num ${p.upnl >= 0 ? "up" : "down"}">${p.upnl >= 0 ? "+" : ""}${usd(p.upnl)}</span>
      <button class="xbtn" onclick="closeTrade('${c.coin}')">✕ סגור</button></div>` : "";
  const btns = p ? "" : `<div class="tbtns">
      <button class="sell ${busy ? "off" : ""}" onclick="openTrade('${c.coin}','short')">SELL</button>
      <button class="buy ${busy ? "off" : ""}" onclick="openTrade('${c.coin}','long')">BUY</button></div>`;
  return `<div class="coin ${t ? (side ? "long" : "short") : ""} ${p ? "held" : ""}">
    <div class="hd"><div><span class="sym">${esc(c.coin)}</span> ${chg}<div class="src">${esc(c.source || "")}</div></div>
      <div class="hr"><div class="px num">${fmt(c.price)}</div>${btns}</div></div>
    <div class="chartwrap"><canvas class="ch" data-coin="${esc(c.coin)}"></canvas><div class="pins"></div></div>
    <div class="ft"><span class="pill">🟢 ${c.longs} · 🔴 ${c.shorts}</span>
      <span class="pill">${t ? (side ? "▲ רוב לונג" : "▼ רוב שורט") : "⏸ ממתין"}</span></div>
    ${lv}${pos}</div>`;
}

function feedItem(a) {
  const col = AGCOLOR[a.agent] || "#8a97b0";
  const tag = a.tag ? `<span class="tag ${a.tag}">${a.tag}</span>` : "";
  return `<div class="it"><span class="no">${a.id}</span><span class="ag" style="background:${col}">${esc(AGHE[a.agent] || a.agent)}</span>
    <span class="tx">${esc(a.verb)} ${a.coin ? `<span class="co">${esc(a.coin)}</span>` : ""}${a.detail ? ` · <span class="muted">${esc(a.detail)}</span>` : ""}</span>${tag}</div>`;
}

function renderRoom() {
  const s = S.snap;
  if (!s) return `<div class="empty">טוען את החדר…</div>`;
  const chips = `<div class="chips" style="margin:2px 0">${STYLES.map(([k, l]) => `<button class="${s.style === k ? "on" : ""}" onclick="setStyle('${k}')">${l}</button>`).join("")}</div>`;
  const agents = `<div class="agentbar">${s.agents.map(agentChip).join("")}</div>`;
  const acc = s.account;
  const stat = `<div class="row statrow"><span class="tiny muted">${acc.open} פתוחות · ${acc.closed} נסגרו${acc.win != null ? " · " + acc.win + "% הצלחה" : ""}</span>
    <span class="tiny muted">מדד פחד/חמדנות ${s.fng ? s.fng.value : "—"}</span></div>`;
  const grid = `<div class="grid">${s.coins.map(coinCard).join("")}</div>`;
  const feed = `<div class="feed"><div class="fh">⚡ פעולות הסוכנים על הטאב</div>${(s.actions.length ? s.actions : [{ id: 0, agent: "entry", verb: "לחץ ▶ הפעל כדי שהסוכנים יתחילו", coin: "", detail: "", tag: "" }]).map(feedItem).join("")}</div>`;
  return chips + agents + stat + grid + feed +
    `<div class="note">מחירים אמיתיים (MEXC/Bybit) · עסקאות דמו לתרגול — לא ברוקר אמיתי, לא ייעוץ. לחצני BUY/SELL פותחים עסקת דמו ידנית.</div>`;
}

function paintRoom() {
  const s = S.snap; if (!s) return;
  document.querySelectorAll("canvas.ch").forEach(cv => {
    const c = s.coins.find(z => z.coin === cv.dataset.coin); if (!c) return;
    drawChart(cv, c); placePins(cv, c);
  });
}

/* trade actions */
async function openTrade(coin, side) {
  if (S.busy[coin]) return; S.busy[coin] = true; render();
  try { await api(`/api/room/open/${encodeURIComponent(coin)}?side=${side}`, { method: "POST" }); }
  catch (e) { alert("לא נפתחה עסקה: " + (e.error || "")); }
  S.busy[coin] = false; await poll(true);
}
async function closeTrade(coin) {
  try { await api(`/api/room/close/${encodeURIComponent(coin)}`, { method: "POST" }); }
  catch (e) { alert("לא נסגר: " + (e.error || "")); }
  await poll(true);
}

/* analyzer */
async function runAnalyze() {
  const v = $("#azi").value.trim(); if (!v) return;
  S.azCoin = v; S.az = "load"; render();
  try { S.az = await api(`/api/analyze?symbol=${encodeURIComponent(v)}&style=${S.azStyle}`); }
  catch (e) { S.az = { error: e.error || "לא נמצא מטבע כזה" }; }
  render();
}
async function azPaper() {
  try { await api(`/api/analyze/paper/${encodeURIComponent(S.azCoin)}?style=${S.azStyle}`, { method: "POST" }); alert("✅ נפתח בתיק הדמו"); setTab("port"); }
  catch (e) { alert("לא נפתח: " + (e.error || e.message)); }
}
function azAgent(a) {
  const col = a.bias > 0 ? "var(--green)" : a.bias < 0 ? "var(--red)" : "var(--muted)";
  const dir = a.veto !== undefined ? (a.veto ? "חוסם" : "מאשר") : a.bias > 0 ? "לונג" : a.bias < 0 ? "שורט" : "ניטרלי";
  return `<div class="acard"><div class="row"><b>${a.emoji} ${esc(a.name)}</b><span class="tiny" style="color:${col}">${dir} · ${a.conf}%</span></div>
    <div class="bar"><i style="width:${a.conf}%;background:${col}"></i></div>
    <div class="small" style="margin-top:6px">${esc(a.say)}</div><div class="tiny dim">${esc(a.detail || "")}</div></div>`;
}
function renderAnalyze() {
  const d = S.az;
  const form = `<div class="chips">${STYLES.map(([k, l]) => `<button class="${S.azStyle === k ? "on" : ""}" onclick="S.azStyle='${k}';${d && d !== 'load' ? 'runAnalyze()' : 'render()'}">${l}</button>`).join("")}</div>
    <div class="inp"><input id="azi" placeholder="שם מטבע" value="${esc(S.azCoin)}" onkeydown="if(event.key==='Enter')runAnalyze()">
      <button class="btn go" onclick="runAnalyze()">נתח 🔎</button></div>`;
  if (!d) return form + `<div class="empty">הקלד מטבע (SOL, PEPE, BTC…) — תשעה סוכנים ינתחו וייתנו עסקה אחת.</div>`;
  if (d === "load") return form + `<div class="empty">הסוכנים מנתחים את ${esc(S.azCoin)}…</div>`;
  if (d.error) return form + `<div class="empty">${esc(d.error)}</div>`;
  const t = d.action === "trade", side = d.side > 0;
  const head = `<div class="verdict ${t ? (side ? "l" : "s") : ""}">
    <div class="row"><div><b style="font-size:17px">${esc(d.symbol.replace(/USDT$/, ""))}</b> <span class="src">${d.source} · ${fmt(d.price)}</span></div>
      <b style="color:${t ? (side ? "var(--green)" : "var(--red)") : "var(--muted)"}">${t ? (side ? "▲ לונג" : "▼ שורט") : "⏸ אין עסקה"}</b></div>
    ${t ? `<div class="lvls"><span class="e">כניסה<br><b class="num">${fmt(d.entry)}</b></span><span class="s">סטופ<br><b class="num">${fmt(d.sl)}</b></span><span class="t">יעד ${d.rr}R<br><b class="num">${fmt(d.tp)}</b></span></div>
      <button class="btn go" style="width:100%;margin-top:9px" onclick="azPaper()">💼 פתח בתיק הדמו</button>` : ""}
    <div class="small" style="margin-top:8px;color:${t ? (side ? "var(--green)" : "var(--red)") : "var(--amber)"}">${esc(d.reason)}</div></div>`;
  const reg = d.regime ? `<div class="acard"><div class="row"><b>🌍 מצב השוק</b><span class="tiny" style="color:${d.regime.btc_bias > 0 ? "var(--green)" : d.regime.btc_bias < 0 ? "var(--red)" : "var(--muted)"}">${d.regime.btc_bias > 0 ? "BTC עולה" : d.regime.btc_bias < 0 ? "BTC יורד" : "דשדוש"}</span></div><div class="tiny dim">${esc(d.regime.note)}</div></div>` : "";
  return form + head + reg + `<h2>הסוכנים (${d.agree}/${d.n_agents})</h2>` + d.agents.map(azAgent).join("");
}

/* portfolio */
async function renderPort() {
  const s = S.snap; const acc = s ? s.account : null;
  const open = s ? s.coins.filter(c => c.position) : [];
  const stat = acc ? `<div class="agentbar" style="grid-template-columns:repeat(3,1fr)">
      <div class="agc"><span class="nm">הון</span><span class="num" style="font-size:16px;font-weight:800">${usd(acc.equity)}</span></div>
      <div class="agc"><span class="nm">פתוחות</span><span class="num" style="font-size:16px;font-weight:800">${acc.open}</span></div>
      <div class="agc"><span class="nm">הצלחה</span><span class="num" style="font-size:16px;font-weight:800">${acc.win != null ? acc.win + "%" : "—"}</span></div>
    </div>` : "";
  const openList = open.length ? open.map(c => `<div class="acard"><div class="row"><b>${esc(c.coin)} ${c.position.side > 0 ? "▲ לונג" : "▼ שורט"}</b>
      <span class="num ${c.position.upnl >= 0 ? "up" : "down"}">${c.position.upnl >= 0 ? "+" : ""}${usd(c.position.upnl)} · ${c.position.best_r}R</span></div>
      <div class="lvls"><span class="e">כניסה<br>${fmt(c.position.entry)}</span><span class="s">סטופ ${c.position.be ? "🛡️" : ""}<br>${fmt(c.position.sl)}</span><span class="t">יעד<br>${fmt(c.position.tp)}</span></div>
      <button class="btn ghost" style="width:100%;margin-top:8px" onclick="closeTrade('${c.coin}')">✕ סגור עסקה</button></div>`).join("")
    : `<div class="empty">אין פוזיציות פתוחות. פתח מהחדר (BUY/SELL) או מהמנתח.</div>`;
  return stat + `<div class="row" style="margin-top:10px"><h2>פוזיציות פתוחות</h2><button class="btn ghost tiny" onclick="resetPort()">איפוס תיק</button></div>` + openList;
}
async function resetPort() { if (!confirm("לאפס את תיק הדמו ל-$1000?")) return; await api("/api/room/reset", { method: "POST" }); await poll(true); }

/* ---------- shell ---------- */
async function render() {
  app.innerHTML = topbar() + `<div id="view"></div>`;
  const v = $("#view");
  if (S.tab === "room") { v.innerHTML = renderRoom(); paintRoom(); }
  else if (S.tab === "analyze") v.innerHTML = renderAnalyze();
  else if (S.tab === "port") v.innerHTML = await renderPort();
}
function setTab(t) { S.tab = t; render(); }
function setStyle(k) { S.style = k; api(`/api/room/style/${k}`, { method: "POST" }).then(() => poll(true)); }
async function toggleRoom() {
  const on = S.snap && S.snap.running;
  await api(`/api/room/${on ? "stop" : "start"}`, { method: "POST" });
  await poll(true);
}
async function poll(force) {
  try {
    const snap = await api(`/api/snapshot?style=${S.style}`);
    S.snap = snap; S.style = snap.style;
    if (S.tab === "room") render();
    else if (force) render();
  } catch (e) { if (!S.snap) app.innerHTML = topbar() + `<div class="empty">אין חיבור לשרת.</div>`; }
}

render(); poll(true);
setInterval(() => { if (S.tab === "room") poll(); }, 5000);
window.addEventListener("resize", paintRoom);
Object.assign(window, { setTab, setStyle, toggleRoom, runAnalyze, azPaper, resetPort, openTrade, closeTrade, S, render });
