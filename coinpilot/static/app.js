"use strict";
const $ = s => document.querySelector(s);
const app = $("#app");
const S = { tab: "room", style: "day", snap: null, az: null, azCoin: "", azStyle: "day", seen: new Set() };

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

/* ---------- candlestick canvas ---------- */
function drawChart(cv, candles, v, pos) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr;
  const x = cv.getContext("2d"); x.scale(dpr, dpr); x.clearRect(0, 0, w, h);
  if (!candles || candles.length < 2) { x.fillStyle = "#5a6782"; x.font = "12px sans-serif"; x.fillText("טוען נתונים…", 10, h / 2); return; }
  const cl = candles.map(c => c[4]), hi = candles.map(c => c[2]), lo = candles.map(c => c[3]);
  let mn = Math.min(...lo), mx = Math.max(...hi);
  [v && v.entry, v && v.sl, v && v.tp, pos && pos.entry, pos && pos.sl, pos && pos.tp].forEach(p => { if (p) { mn = Math.min(mn, p); mx = Math.max(mx, p); } });
  const pad = (mx - mn) * 0.08 || mx * 0.01; mn -= pad; mx += pad;
  const Y = p => h - 6 - (p - mn) / (mx - mn || 1) * (h - 12);
  const n = candles.length, bw = Math.max(1.5, (w - 8) / n * 0.64), step = (w - 8) / n;
  // EMA20
  let k = 2 / 21, e = cl[0]; const ema = cl.map(c => (e = c * k + e * (1 - k)));
  x.strokeStyle = "#f59e0b88"; x.lineWidth = 1; x.beginPath();
  ema.forEach((p, i) => { const px = 4 + i * step + step / 2; i ? x.lineTo(px, Y(p)) : x.moveTo(px, Y(p)); }); x.stroke();
  // candles
  candles.forEach((c, i) => {
    const px = 4 + i * step + step / 2, up = c[4] >= c[1], col = up ? "#22c55e" : "#ef4444";
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = 1;
    x.beginPath(); x.moveTo(px, Y(c[2])); x.lineTo(px, Y(c[3])); x.stroke();
    const yo = Y(c[1]), yc = Y(c[4]); x.globalAlpha = up ? .9 : .8;
    x.fillRect(px - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yc - yo))); x.globalAlpha = 1;
  });
  // level line helper
  const line = (p, col, dash) => { if (!p) return; x.strokeStyle = col; x.setLineDash(dash || []); x.lineWidth = 1; x.beginPath(); x.moveTo(0, Y(p)); x.lineTo(w, Y(p)); x.stroke(); x.setLineDash([]); };
  const lv = pos || (v && v.action === "trade" ? v : null);
  if (lv) { line(lv.entry, "#93c5fd", [4, 3]); line(lv.sl, "#ef4444", [2, 3]); line(lv.tp, "#22c55e", [2, 3]); }
}

/* ---------- views ---------- */
function topbar() {
  const s = S.snap, acc = s && s.account, running = s && s.running;
  const eqUp = acc && acc.equity >= acc.start;
  return `<div class="top">
    <div class="logo">🛰️ <b>CoinPilot</b></div>
    <div class="eq"><div class="tiny muted">הון דמו</div>
      <div class="v num ${eqUp ? "up" : "down"}">${acc ? usd(acc.equity) : "—"}</div></div>
    <button class="btn ${running ? "stop" : "go"}" onclick="toggleRoom()">${running ? "■ עצור" : "▶ הפעל"}</button>
  </div>
  <div class="tabs">
    ${["room,🧠 חדר", "analyze,🔎 מנתח", "port,💼 תיק"].map(t => { const [k, l] = t.split(","); return `<button class="${S.tab === k ? "on" : ""}" onclick="setTab('${k}')">${l}</button>`; }).join("")}
  </div>`;
}

function agentCard(a) {
  return `<div class="agent ${a.live ? "live" : ""}" style="--ac:${a.color}">
    <div class="glow"></div><div class="ld"></div>
    <div class="nm"><span class="em">${a.emoji}</span>${esc(a.he)}</div>
    <div class="stt">${esc(a.status)}</div></div>`;
}

function coinCard(c) {
  const t = c.action === "trade", side = c.side > 0;
  const badge = t ? (side ? `<span class="badge l">▲ לונג</span>` : `<span class="badge s">▼ שורט</span>`)
                  : `<span class="badge n">⏸ ממתין</span>`;
  const chg = c.chg24 == null ? "" : `<span class="${c.chg24 >= 0 ? "up" : "down"} num tiny">${c.chg24 >= 0 ? "+" : ""}${c.chg24.toFixed(1)}%</span>`;
  const lv = t ? `<div class="lvls">
      <span class="e">כניסה<br><b class="num">${fmt(c.entry)}</b></span>
      <span class="s">סטופ<br><b class="num">${fmt(c.sl)}</b></span>
      <span class="t">יעד ${c.rr ? c.rr + "R" : ""}<br><b class="num">${fmt(c.tp)}</b></span></div>` : "";
  const p = c.position;
  const pos = p ? `<div class="posbar"><span>פוזיציה ${p.side > 0 ? "לונג" : "שורט"} ${p.be ? "· 🛡️ בכניסה" : ""}</span>
      <span class="num ${p.upnl >= 0 ? "up" : "down"}">${p.upnl >= 0 ? "+" : ""}${usd(p.upnl)} · ${p.best_r}R</span></div>` : "";
  return `<div class="coin ${t ? (side ? "long" : "short") : ""}">
    <div class="hd"><div><span class="sym">${esc(c.coin)}</span> ${chg}</div>
      <div style="text-align:left"><div class="px num">${fmt(c.price)}</div><div class="src">${esc(c.source || "")}</div></div></div>
    <canvas class="ch" data-coin="${esc(c.coin)}"></canvas>
    <div class="ft"><span>${badge}</span><span class="pill">🟢 ${c.longs} · 🔴 ${c.shorts} סוכנים</span></div>
    ${lv}${pos}</div>`;
}

function feedItem(a) {
  const col = AGCOLOR[a.agent] || "#8a97b0";
  const tag = a.tag ? `<span class="tag ${a.tag}">${a.tag}</span>` : "";
  return `<div class="it"><span class="ag" style="background:${col}">${esc(AGHE[a.agent] || a.agent)}</span>
    <span>${esc(a.verb)} ${a.coin ? `<span class="co">${esc(a.coin)}</span>` : ""} ${a.detail ? `· <span class="muted">${esc(a.detail)}</span>` : ""}</span>${tag}</div>`;
}

function renderRoom() {
  const s = S.snap;
  if (!s) return `<div class="empty">טוען את החדר…</div>`;
  const styleChips = `<div class="chips" style="margin:4px 0 2px">${STYLES.map(([k, l]) => `<button class="${s.style === k ? "on" : ""}" onclick="setStyle('${k}')">${l}</button>`).join("")}</div>`;
  const agents = `<div class="agents">${s.agents.map(agentCard).join("")}</div>`;
  const grid = `<div class="grid">${s.coins.map(coinCard).join("")}</div>`;
  const feed = `<div class="feed">${(s.actions.length ? s.actions : [{ agent: "entry", verb: "החדר מוכן. לחץ ▶ הפעל כדי שהסוכנים יתחילו לפעול.", coin: "", detail: "", tag: "" }]).map(feedItem).join("")}</div>`;
  const acc = s.account;
  const stat = `<div class="row" style="margin:2px 0 4px"><span class="tiny muted">${s.running ? "🟢 הסוכנים פועלים" : "⚪ בהשהיה"} · ${acc.open} פתוחות · ${acc.closed} נסגרו${acc.win != null ? " · " + acc.win + "% הצלחה" : ""}</span>
    <span class="tiny muted">מדד פחד ${s.fng ? s.fng.value : "—"}</span></div>`;
  return styleChips + stat + agents + `<h2>הגרפים החיים</h2>` + grid + `<h2>פעולות הסוכנים</h2>` + feed +
    `<div class="note">כל הנתונים אמיתיים (MEXC/Bybit). העסקאות הן דמו בלבד — תרגול, לא ברוקר אמיתי ולא ייעוץ.</div>`;
}

function paintCharts() {
  const s = S.snap; if (!s) return;
  document.querySelectorAll("canvas.ch").forEach(cv => {
    const c = s.coins.find(x => x.coin === cv.dataset.coin); if (!c) return;
    drawChart(cv, c.candles, c.action === "trade" ? c : null, c.position);
  });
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
  let rows = [];
  try { rows = await api("/api/snapshot"); } catch (e) {}
  const s = S.snap; const acc = s ? s.account : null;
  const open = s ? s.coins.filter(c => c.position) : [];
  const stat = acc ? `<div class="agents" style="grid-template-columns:repeat(3,1fr)">
      <div class="agent"><div class="nm">הון</div><div class="num" style="font-size:18px;font-weight:800">${usd(acc.equity)}</div></div>
      <div class="agent"><div class="nm">פתוחות</div><div class="num" style="font-size:18px;font-weight:800">${acc.open}</div></div>
      <div class="agent"><div class="nm">הצלחה</div><div class="num" style="font-size:18px;font-weight:800">${acc.win != null ? acc.win + "%" : "—"}</div></div>
    </div>` : "";
  const openList = open.length ? open.map(c => `<div class="acard"><div class="row"><b>${esc(c.coin)} ${c.position.side > 0 ? "▲ לונג" : "▼ שורט"}</b>
      <span class="num ${c.position.upnl >= 0 ? "up" : "down"}">${c.position.upnl >= 0 ? "+" : ""}${usd(c.position.upnl)} · ${c.position.best_r}R</span></div>
      <div class="lvls"><span class="e">כניסה<br>${fmt(c.position.entry)}</span><span class="s">סטופ ${c.position.be ? "🛡️" : ""}<br>${fmt(c.position.sl)}</span><span class="t">יעד<br>${fmt(c.position.tp)}</span></div></div>`).join("")
    : `<div class="empty">אין פוזיציות פתוחות. הפעל את החדר או פתח עסקה מהמנתח.</div>`;
  return stat + `<div class="row" style="margin-top:10px"><h2>פוזיציות פתוחות</h2><button class="btn ghost tiny" onclick="resetPort()">איפוס תיק</button></div>` + openList;
}
async function resetPort() { if (!confirm("לאפס את תיק הדמו ל-$1000?")) return; await api("/api/room/reset", { method: "POST" }); poll(true); setTab("port"); }

/* ---------- shell ---------- */
async function render() {
  app.innerHTML = topbar() + `<div id="view"></div>`;
  const v = $("#view");
  if (S.tab === "room") { v.innerHTML = renderRoom(); paintCharts(); }
  else if (S.tab === "analyze") v.innerHTML = renderAnalyze();
  else if (S.tab === "port") v.innerHTML = await renderPort();
}
function setTab(t) { S.tab = t; render(); }
function setStyle(k) { S.style = k; api(`/api/room/style/${k}`, { method: "POST" }).then(() => poll(true)); }
async function toggleRoom() {
  const on = S.snap && S.snap.running;
  await api(`/api/room/${on ? "stop" : "start"}`, { method: "POST" });
  poll(true);
}
async function poll(force) {
  try {
    const snap = await api(`/api/snapshot?style=${S.style}`);
    S.snap = snap; S.style = snap.style;
    if (S.tab === "room") { if (document.querySelector(".grid")) { // live-patch feed + charts without full rerender when possible
        render();
      } else render(); }
    else if (force) render();
  } catch (e) { if (!S.snap) app.innerHTML = topbar() + `<div class="empty">אין חיבור לשרת. ודא שהאפליקציה רצה.</div>`; }
}

render(); poll(true);
setInterval(() => { if (S.tab === "room") poll(); }, 5000);
window.addEventListener("resize", paintCharts);
Object.assign(window, { setTab, setStyle, toggleRoom, runAnalyze, azPaper, resetPort, S, render });
