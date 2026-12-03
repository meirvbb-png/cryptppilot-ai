"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = { tab: "analyze", market: "", style: "", chartSig: null, chart: null, status: null };
async function api(p, opt) {
  const r = await fetch(p, Object.assign({ headers: { "content-type": "application/json" }, credentials: "same-origin" }, opt));
  if (r.status === 401 && p !== "/api/login") { showLogin(); throw new Error("קוד גישה נדרש"); }
  if (!r.ok) { let d = ""; try { d = (await r.json()).detail || ""; } catch (e) { } const er = new Error(d || r.status); er.detail = d; throw er; } return r.json();
}
function showLogin() {
  if ($("#login")) return;
  document.body.insertAdjacentHTML("beforeend", `<div id="login" class="sheet"><div class="sheet-bg"></div><div class="sheet-body">
    <div class="grab"></div><h2>🔐 קוד גישה</h2><div class="small muted">הקוד מופיע ב-Termux בטאבלט, ליד הקישור.</div>
    <input id="tok" autocomplete="off" style="margin-top:10px" placeholder="קוד גישה"><div class="btns"><button class="btn" onclick="doLogin()">כניסה</button></div>
    <div id="loginErr" class="small" style="color:var(--red)"></div></div></div>`);
}
async function doLogin() {
  try { await api("/api/login", { method: "POST", body: JSON.stringify({ token: $("#tok").value.trim() }) }); $("#login").remove(); header(); render(); }
  catch (e) { $("#loginErr").textContent = "קוד שגוי"; }
}
const fmt = (v, d) => v == null || !isFinite(v) ? "—" : Number(v).toLocaleString("en-US", { maximumFractionDigits: d ?? (Math.abs(v) >= 100 ? 2 : Math.abs(v) >= 1 ? 4 : 6) });
const usd = v => v == null ? "—" : "$" + Number(v).toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const pct = v => v == null ? "—" : (v > 0 ? "+" : "") + Number(v).toFixed(2) + "%";
const cls = v => v > 0 ? "up" : v < 0 ? "down" : "";
const when = ts => { const d = new Date(ts * 1000); return d.toLocaleDateString("he-IL", { day: "2-digit", month: "2-digit" }) + " " + d.toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" }); };
const ago = ts => { const m = Math.max(0, (Date.now() / 1000 - ts) / 60); return m < 60 ? Math.round(m) + " דק׳" : m < 1440 ? (m / 60).toFixed(1) + " שע׳" : (m / 1440).toFixed(1) + " ימים"; };
const MKT = { futures: "פיוצ'רס", spot: "ספוט" };
const RES = { tp: "✅ יעד", sl: "❌ סטופ", expired: "⏱ פג תוקף", exit: "↩️ יציאה לפי האסטרטגיה", active: "🟡 פעיל" };
const bybitUrl = s => s.market === "spot" ? `https://www.bybit.com/trade/spot/${s.symbol.replace(/USDT$/, "")}/USDT` : `https://www.bybit.com/trade/usdt/${s.symbol}`;

function sigCard(s) {
  const long = s.side > 0, R = s.live_r ?? 0;
  const pos = Math.max(0, Math.min(100, (R + 1) / (s.rr + 1) * 100));     // -1R .. +rr R
  const c = s.context || {}, z = s.size || {};
  return `<div class="card tap" onclick="openSig(${s.id})">
    <div class="sig-head"><div><span class="sig-sym">${esc(s.symbol.replace(/USDT$/, ""))}</span>
      <span class="chip ${long ? "long" : "short"}">${long ? "▲ לונג" : "▼ שורט"}</span>
      <span class="chip">${MKT[s.market]}</span> <span class="chip">${esc(s.style_he)} · ${esc(s.tf)}</span>${s.demo && s.demo.status === "sent" ? ' <span class="chip pass">🧪 Bybit דמו</span>' : ""}${s.paper ? ` <span class="chip ${s.paper.status === "open" ? "warn" : s.paper.pnl > 0 ? "pass" : "fail"}">💼 ${s.paper.status === "open" ? "בתיק" : (s.paper.pnl > 0 ? "+" : "") + usd(s.paper.pnl)}</span>` : ""}</div>
      <div class="tiny muted" style="text-align:left">${s.status === "active" ? "לפני " + ago(s.ts) : RES[s.status]}</div></div>
    <div class="levels">
      <div class="lv e"><div class="l">כניסה</div><div class="v num">${fmt(s.entry)}</div></div>
      <div class="lv s"><div class="l">סטופ</div><div class="v num">${fmt(s.sl)}</div></div>
      <div class="lv t"><div class="l">יעד (${s.rr}R)</div><div class="v num">${fmt(s.tp)}</div></div>
    </div>
    ${s.status === "active" ? `<div class="rbar"><i style="right:calc(${pos}% - 2px)"></i></div>
    <div class="row tiny" style="margin-top:6px"><span class="muted">עכשיו <span class="num">${fmt(s.last_px)}</span></span>
      <span class="num ${cls(R)}">${R >= 0 ? "+" : ""}${R.toFixed(2)}R</span></div>` :
      `<div class="row small" style="margin-top:8px"><span class="muted">יציאה <span class="num">${fmt(s.exit_px)}</span> · ${when(s.exit_ts)}</span>
      <b class="num ${cls(s.r_mult)}">${s.r_mult >= 0 ? "+" : ""}${(s.r_mult ?? 0).toFixed(2)}R נטו</b></div>`}
    <div class="ctx"><span>ביעד <b class="num up">+${usd(z.win_net)}</b> · בסטופ <b class="num down">−${usd(z.loss_net)}</b> · עמלות ~<span class="num">${usd(z.fees_rt)}</span></span>
      <span>עסקה <span class="num">${usd(z.notional)}</span>${s.market === "futures" ? ` · מרווח <span class="num">${usd(z.margin)}</span>` : ""}</span>
      ${c.funding != null ? `<span>מימון <span class="num">${c.funding.toFixed(3)}%</span></span>` : ""}
      ${c.long_ratio != null ? `<span>לונגים <span class="num">${Math.round(c.long_ratio * 100)}%</span></span>` : ""}
      <span>24ש׳ <span class="num ${cls(c.chg24)}">${pct(c.chg24)}</span></span></div>
  </div>`;
}

function filters() {
  const b = (k, v, t) => `<button class="${S[k] === v ? "on" : ""}" onclick="S.${k}='${v}';render()">${t}</button>`;
  return `<div class="seg">${b("market", "", "הכל")}${b("market", "futures", "פיוצ'רס")}${b("market", "spot", "ספוט")}</div>
    <div class="chips">${b("style", "", "כל הסגנונות")}${b("style", "scalp", "סקאלפ")}${b("style", "day", "יומי")}${b("style", "swing", "סווינג")}</div>`;
}
const qs = st => `?status=${st}&market=${S.market}&style=${S.style}`;

async function runAnalyze() {
  const v = $("#acoin").value.trim(); if (!v) return;
  S.analyzeCoin = v; S.analyzeData = "loading"; render();
  const stl = S.analyzeStyle || "day";
  try { S.analyzeData = await api("/api/analyze?symbol=" + encodeURIComponent(v) + "&style=" + stl); }
  catch (e) { S.analyzeData = { error: e.detail || "לא נמצא מטבע כזה" }; }
  render();
}
async function analyzePaper() {
  const stl = S.analyzeStyle || "day";
  try { const r = await api("/api/analyze/paper/" + encodeURIComponent(S.analyzeCoin) + "?style=" + stl, { method: "POST" }); alert("✅ נפתח בתיק הדמו"); setTab("paper"); }
  catch (e) { alert("לא נפתח: " + (e.detail || e.message)); }
}
function agentCard(a) {
  const col = a.bias > 0 ? "var(--green)" : a.bias < 0 ? "var(--red)" : "var(--muted)";
  const dir = a.veto !== undefined ? (a.veto ? "חוסם" : "מאשר") : a.bias > 0 ? "לונג" : a.bias < 0 ? "שורט" : "ניטרלי";
  return `<div class="pb-card" style="margin-top:8px"><div class="row"><b>${a.emoji} ${esc(a.name)}</b>
      <span class="chip" style="color:${col};border-color:${col}">${dir} · ${a.conf}%</span></div>
    <div class="bar" style="margin-top:6px"><i style="width:${a.conf}%;background:${col}"></i></div>
    <div class="small" style="margin-top:6px">${esc(a.say)}</div>
    <div class="tiny muted" style="margin-top:3px">${esc(a.detail || "")}</div></div>`;
}
async function renderAnalyze() {
  const d = S.analyzeData;
  const stl = S.analyzeStyle || "day";
  const sbtn = (v, l) => `<button class="${stl === v ? "on" : ""}" onclick="S.analyzeStyle='${v}';${d && d !== 'loading' ? 'runAnalyze()' : 'render()'}">${l}</button>`;
  const form = `<div class="pb-kicker">AI AGENTS · ניתוח מטבע</div>
    <div class="pb-title">מנתח <span class="hl">המטבעות</span></div>
    <div class="tiny muted">הקלד שם מטבע (SOL, PEPE, BTC...). תשעה סוכנים מנתחים נתונים אמיתיים מ-MEXC/Bybit, מדד הפחד ומיצוב ההמון, מתווכחים, ונותנים עסקה אחת.</div>
    <div class="chips" style="margin-top:8px">${sbtn("scalp", "⚡ סקאלפ")}${sbtn("day", "📅 יומי")}${sbtn("swing", "🌊 סווינג")}</div>
    <div class="row" style="gap:6px;margin:10px 0"><input id="acoin" placeholder="שם מטבע" value="${esc(S.analyzeCoin || "")}" onkeydown="if(event.key==='Enter')runAnalyze()" style="flex:1;direction:ltr;text-align:left;text-transform:uppercase">
      <button class="btn mc" style="padding:12px 18px" onclick="runAnalyze()">🧠 נתח</button></div>`;
  if (!d) return form + `<div class="empty">הקלד מטבע ולחץ "נתח".</div>`;
  if (d === "loading") return form + `<div class="loading">הסוכנים מנתחים את ${esc(S.analyzeCoin)}…</div>`;
  if (d.error) return form + `<div class="empty">${esc(d.error)}</div>`;
  const t = d.action === "trade", side = d.side > 0;
  const z = d.size || {};
  const head = `<div class="pb-card ${t ? (side ? "ok" : "bad") : ""}" style="margin-top:10px">
      <div class="row"><div><span class="sig-sym">${esc(d.symbol.replace(/USDT$/, ""))}</span> <span class="tiny muted">${d.source} · ${fmt(d.price)}</span></div>
        <b style="font-size:18px;color:${t ? (side ? "var(--green)" : "var(--red)") : "var(--muted)"}">${t ? (side ? "▲ לונג" : "▼ שורט") : "⏸ אין עסקה"}</b></div>
      ${t ? `<div class="levels"><div class="lv e"><div class="l">כניסה</div><div class="v num">${fmt(d.entry)}</div></div>
        <div class="lv s"><div class="l">סטופ</div><div class="v num">${fmt(d.sl)}</div></div>
        <div class="lv t"><div class="l">יעד (${d.rr}R)</div><div class="v num">${fmt(d.tp)}</div></div></div>
        <div class="ctx" style="margin-top:8px"><span>בסטופ <b class="num down">−${usd(z.loss_net)}</b> · ביעד <b class="num up">+${usd(z.win_net)}</b> · עסקה ${usd(z.notional)}</span></div>
        <div class="tiny" style="margin-top:6px;color:${side ? "var(--green)" : "var(--red)"}">${esc(d.reason)}</div>
        <div class="btns"><button class="btn green" onclick="analyzePaper()">💼 פתח בתיק הדמו</button></div>`
      : `<div class="small" style="margin-top:6px;color:var(--amber)">${esc(d.reason)}</div>`}</div>`;
  const reg = d.regime ? `<div class="pb-card" style="margin-top:10px"><div class="row"><b>🌍 מצב השוק</b>
      <span class="chip" style="color:${d.regime.btc_bias > 0 ? "var(--green)" : d.regime.btc_bias < 0 ? "var(--red)" : "var(--muted)"}">${d.regime.btc_bias > 0 ? "BTC עולה" : d.regime.btc_bias < 0 ? "BTC יורד" : "דשדוש"}</span></div>
      <div class="tiny muted" style="margin-top:4px">${esc(d.regime.note)}</div></div>` : "";
  const verdict = `<div class="pb-card" style="margin-top:10px"><div class="pb-h">⚖️ ההחלטה המשותפת (${d.agree}/${d.n_agents})</div>
      <div class="rbar" style="background:linear-gradient(90deg,#7f1d1d,#1f2937 50%,#14532d)"><i style="right:calc(${50 + d.score / 2}% - 2px)"></i></div>
      <div class="row tiny muted" style="margin-top:4px"><span>שורט</span><span>ציון ${d.score > 0 ? "+" : ""}${d.score} · עוצמה ${d.strength}% · ${esc(d.style_he || "")}</span><span>לונג</span></div></div>`;
  return form + head + reg + verdict + `<h2>הסוכנים</h2>` + d.agents.map(agentCard).join("") +
    `<div class="pb-take" style="margin-top:12px">💡 כל סוכן שוקל נתונים אמיתיים בלבד. זה ניתוח, לא הבטחת רווח. תרגל בדמו.</div>`;
}
async function renderLive() {
  const [sig, st] = await Promise.all([api("/api/signals" + qs("active")), api("/api/status")]);
  const specs = st.specs.filter(s => s.on && s.verdict !== "fail");
  return `${filters()}
    ${sig.length ? sig.map(sigCard).join("") : `<div class="empty">אין כרגע איתותים פעילים${S.market || S.style ? " בסינון הזה" : ""}.<br>
      <span class="small">המערכת סורקת <b>${(st.universe.futures || 0) + (st.universe.spot || 0)}</b> צמדים בכל סגירת נר. איתות נוצר רק כשכל תנאי האסטרטגיה מתקיימים.</span></div>`}
    <h2>מה נסרק עכשיו</h2>${specs.map(s => `<div class="card small"><div class="row"><b>${esc(s.style_he)} · ${esc(s.tf)}</b>
      <span class="chip ${s.verdict === "pass" ? "pass" : s.verdict === "experimental" ? "fail" : "warn"}">${s.verdict === "pass" ? "עברה בדיקות" : s.verdict === "experimental" ? "🧪 ניסיוני · נכשל" : "גבולית"}</span></div>
      <div class="muted tiny" style="margin-top:4px">${esc(s.desc || s.strategy)} · ${s.markets.map(m => MKT[m]).join(" + ")}
      ${st.last_scan[s.id] ? ` · סריקה אחרונה ${ago(st.last_scan[s.id].ts)} (${st.last_scan[s.id].coins} צמדים)` : " · ממתין לסגירת נר"}</div></div>`).join("")}
    <div class="card ins high tiny">⚠️ איתותים למידע ולתרגול בדמו, לא ייעוץ השקעות. כל האיתותים נשמרים ביומן עם התוצאה שלהם, כולל ההפסדים.</div>`;
}

function statBox(t, s) {
  return `<div class="card"><div class="row"><b>${t}</b><span class="tiny muted">${s.n} נסגרו · ${s.active} פעילים</span></div>
    <div class="stat-grid" style="margin-top:8px">
      <div class="kpi"><div class="l">הצלחה</div><div class="v num">${s.win == null ? "—" : s.win + "%"}</div></div>
      <div class="kpi"><div class="l">ממוצע לעסקה</div><div class="v num ${cls(s.avg_r)}">${s.avg_r == null ? "—" : (s.avg_r > 0 ? "+" : "") + s.avg_r + "R"}</div></div>
      <div class="kpi"><div class="l">סה״כ</div><div class="v num ${cls(s.sum_r)}">${(s.sum_r > 0 ? "+" : "") + s.sum_r}R</div></div>
      <div class="kpi"><div class="l">PF</div><div class="v num">${s.pf ?? "—"}</div></div></div>
    <div class="tiny muted" style="margin-top:6px">✅ ${s.tp} יעד · ❌ ${s.sl} סטופ · ⏱ ${s.expired} פג תוקף · ↩️ ${s.exit} יציאה לפי האסטרטגיה · נטו אחרי עמלות</div></div>`;
}

async function renderJournal() {
  const [rows, st] = await Promise.all([api("/api/signals" + qs("closed") + "&limit=300"), api("/api/stats")]);
  const mk = (o, k, lbl) => Object.entries(o[k] || {}).map(([v, s]) => statBox(lbl(v), s)).join("");
  return `${filters()}${statBox("כל האיתותים", st.all)}
    ${mk(st, "market", v => MKT[v] || v)}${mk(st, "style", v => ({ scalp: "סקאלפ", day: "יומי", swing: "סווינג" }[v] || v))}
    <h2>היסטוריה (${rows.length})</h2>
    <div class="tiny muted">1R = הסכום שסיכנת. +2R = הרווחת פי 2 ממה שסיכנת. התוצאות נטו אחרי עמלות Bybit. שום איתות לא נמחק.</div>
    ${rows.length ? rows.map(sigCard).join("") : '<div class="empty">עדיין אין איתותים שנסגרו.</div>'}`;
}

const CHART_TFS = [["1min", "1ד׳"], ["5min", "5ד׳"], ["15min", "15ד׳"], ["1h", "1ש׳"], ["4h", "4ש׳"], ["1d", "יום"]];
async function renderChart() {
  const act = await api("/api/signals?status=all&limit=60");
  if (!S.chartSig && !S.chartSym && act.length) S.chartSig = act[0].id;
  const s = S.chartSig ? act.find(x => x.id === S.chartSig) : null;
  const sym = s ? s.symbol : (S.chartSym || "BTCUSDT"), mk = s ? s.market : (S.chartMk || "futures");
  if (!S.chartTf) S.chartTf = s ? ({ "4h": "1h", "1h": "15min" }[s.tf] || "5min") : "1h";
  const tv = S.chartMode === "tv";
  setTimeout(() => tv ? drawTV(sym, mk) : drawChart(s, sym, mk), 0);
  return `<div class="seg"><button class="${!tv ? "on" : ""}" onclick="S.chartMode='own';render()">🎯 עם כניסה/סטופ/יעד</button>
      <button class="${tv ? "on" : ""}" onclick="S.chartMode='tv';render()">📊 TradingView מלא</button></div>
    <div class="row" style="gap:6px;margin-bottom:8px"><input id="csym" placeholder="מטבע (למשל SOL)" value="${esc(sym.replace(/USDT$/, ""))}" style="flex:1">
      <select id="cmk" style="width:auto"><option value="futures">פיוצ'רס</option><option value="spot" ${mk === "spot" ? "selected" : ""}>ספוט</option></select>
      <button class="btn" style="padding:10px 14px" onclick="S.chartSym=$('#csym').value.trim().toUpperCase();S.chartMk=$('#cmk').value;S.chartSig=null;render()">הצג</button></div>
    <div class="chips">${CHART_TFS.map(([t, n]) => `<button class="${t === S.chartTf ? "on" : ""}" onclick="S.chartTf='${t}';render()">${n}</button>`).join("")}
      <button class="${S.chartEma ? "on" : ""}" onclick="S.chartEma=!S.chartEma;render()">EMA 20/200</button></div>
    ${s ? `<div class="small" style="margin-bottom:6px"><b>${esc(s.symbol)}</b> · ${MKT[s.market]} · ${s.side > 0 ? "▲ לונג" : "▼ שורט"} · ${esc(s.style_he)} ${esc(s.tf)} · ${RES[s.status]}</div>`
      : `<div class="small" style="margin-bottom:6px"><b>${esc(sym)}</b> · ${MKT[mk]}</div>`}
    <div id="chartWrap" style="position:relative">
      <button class="fsbtn" onclick="chartFull()" title="מסך מלא">⛶</button>
      <div id="chart" style="height:calc(100vh - 250px);min-height:380px"></div></div>
    <div class="legend"><span><i style="background:#93c5fd"></i>כניסה</span><span><i style="background:#ef4444"></i>סטופ</span><span><i style="background:#22c55e"></i>יעד</span>${S.chartEma ? '<span><i style="background:#f59e0b"></i>EMA20</span><span><i style="background:#a78bfa"></i>EMA200</span>' : ""}</div>
    <h2>איתותים</h2><div class="chips" style="flex-wrap:wrap">${act.slice(0, 40).map(x => `<button class="${x.id === S.chartSig ? "on" : ""}" onclick="S.chartSig=${x.id};S.chartTf=null;render()">
      ${esc(x.symbol.replace(/USDT$/, ""))} ${x.side > 0 ? "▲" : "▼"} ${x.status === "active" ? "🟡" : RES[x.status].split(" ")[0]}</button>`).join("")}</div>`;
}
const TV_IV = { "1min": "1", "5min": "5", "15min": "15", "1h": "60", "4h": "240", "1d": "D" };
function drawTV(sym, mk) {
  const el = $("#chart"); if (!el) return;
  el.innerHTML = '<div id="tvchart" style="height:100%"></div>';
  const go = () => new TradingView.widget({ container_id: "tvchart", autosize: true, symbol: "BYBIT:" + sym + (mk === "futures" ? ".P" : ""),
    interval: TV_IV[S.chartTf] || "15", timezone: "Asia/Jerusalem", theme: "dark", style: "1", locale: "he_IL",
    toolbar_bg: "#0b0f17", enable_publishing: false, allow_symbol_change: true, hide_side_toolbar: false, withdateranges: true,
    studies: S.chartEma ? ["MAExp@tv-basicstudies", "Volume@tv-basicstudies"] : ["Volume@tv-basicstudies"] });
  if (window.TradingView) return go();
  const sc = document.createElement("script"); sc.src = "https://s3.tradingview.com/tv.js"; sc.onload = go;
  sc.onerror = () => { el.innerHTML = '<div class="empty">לא הצלחתי לטעון את TradingView (בדוק אינטרנט).</div>'; };
  document.head.appendChild(sc);
}
async function chartFull() {
  const w = $("#chartWrap"); if (!w) return;
  try {
    if (document.fullscreenElement) { await document.exitFullscreen(); return; }
    await w.requestFullscreen(); try { await screen.orientation.lock("landscape"); } catch (e) { }
  } catch (e) { w.classList.toggle("pseudo-fs"); }
}
document.addEventListener("fullscreenchange", () => { const c = $("#chart"); if (c) c.style.height = document.fullscreenElement ? "100vh" : "calc(100vh - 250px)"; });
function ema(vals, n) { const k = 2 / (n + 1); let e = null; return vals.map(v => (e = e == null ? v : v * k + e * (1 - k))); }
async function drawChart(s, sym, mk) {
  const el = $("#chart"); if (!el || !window.LightweightCharts) return;
  let data;
  try { data = await api(`/api/candles?symbol=${sym}&market=${mk}&tf=${S.chartTf}&limit=500`); }
  catch (e) { el.innerHTML = '<div class="empty">אין נתונים למטבע הזה.</div>'; return; }
  el.innerHTML = "";
  const ch = LightweightCharts.createChart(el, { autoSize: true, layout: { background: { color: "#0b0f17" }, textColor: "#8a98ad" },
    grid: { vertLines: { color: "#141c2a" }, horzLines: { color: "#141c2a" } }, crosshair: { mode: 0 },
    timeScale: { timeVisible: true, secondsVisible: false, borderColor: "#243044", rightOffset: 6 },
    rightPriceScale: { borderColor: "#243044", scaleMargins: { top: 0.08, bottom: 0.22 } },
    localization: { timeFormatter: t => new Date(t * 1000).toLocaleString("he-IL", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) } });
  const cs = ch.addCandlestickSeries({ upColor: "#22c55e", downColor: "#ef4444", borderVisible: false, wickUpColor: "#22c55e", wickDownColor: "#ef4444" });
  cs.setData(data);
  const vol = ch.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "vol" });
  ch.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  vol.setData(data.map(d => ({ time: d.time, value: d.volume, color: d.close >= d.open ? "rgba(34,197,94,.35)" : "rgba(239,68,68,.35)" })));
  if (S.chartEma) {
    const c = data.map(d => d.close), e1 = ema(c, 20), e2 = ema(c, 200);
    ch.addLineSeries({ color: "#f59e0b", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }).setData(data.map((d, i) => ({ time: d.time, value: e1[i] })));
    ch.addLineSeries({ color: "#a78bfa", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }).setData(data.map((d, i) => ({ time: d.time, value: e2[i] })));
  }
  if (s) {
    const line = (p, c, t) => cs.createPriceLine({ price: p, color: c, lineWidth: 2, lineStyle: 2, axisLabelVisible: true, title: t });
    line(s.entry, "#93c5fd", "כניסה"); line(s.sl, "#ef4444", "סטופ"); line(s.tp, "#22c55e", "יעד");
    const at = ts => data.reduce((a, d) => d.time <= ts ? d.time : a, data[0].time);
    const mk = [{ time: at(s.ts), position: s.side > 0 ? "belowBar" : "aboveBar", color: s.side > 0 ? "#22c55e" : "#ef4444", shape: s.side > 0 ? "arrowUp" : "arrowDown", text: "כניסה" }];
    if (s.exit_ts) mk.push({ time: at(s.exit_ts), position: "aboveBar", color: "#e6edf6", shape: "circle", text: RES[s.status].split(" ")[0] });
    cs.setMarkers(mk.sort((a, b) => a.time - b.time));
  }
  ch.timeScale().fitContent();
}

async function renderMarket() {
  const m = await api("/api/market");
  const f = m.fng; const fc = !f ? "" : f.value <= 25 ? "var(--red)" : f.value < 45 ? "var(--amber)" : f.value <= 55 ? "var(--muted)" : "var(--green)";
  const lst = (t, a, k) => `<h2>${t}</h2><div class="card">${a.map(r => `<div class="row small" style="padding:4px 0">
    <b>${esc(r.symbol.replace(/USDT$/, ""))}</b><span class="num ${k === "chg" ? cls(r.chg) : ""}">${k === "chg" ? pct(r.chg) : r.funding.toFixed(3) + "%"}</span></div>`).join("")}</div>`;
  return `${f ? `<div class="card"><div class="row"><b>מדד פחד וחמדנות</b><b class="num" style="color:${fc};font-size:22px">${f.value}</b></div>
    <div class="bar"><i style="width:${f.value}%;background:${fc}"></i></div><div class="tiny muted">${esc(f.label)} · לפני שבוע ${f.week_ago ?? "—"}</div></div>` : ""}
    ${m.btc ? `<div class="card row"><b>BTC</b><span class="num">${fmt(m.btc.price, 1)} <span class="${cls(m.btc.chg)}">${pct(m.btc.chg)}</span></span></div>` : ""}
    ${lst("🚀 עולים הכי הרבה (24ש׳)", m.gainers, "chg")}${lst("📉 יורדים הכי הרבה", m.losers, "chg")}
    ${lst("🔥 מימון גבוה (הרבה לונגים במינוף)", m.funding_hi, "f")}${lst("🧊 מימון שלילי (הרבה שורטים)", m.funding_lo, "f")}`;
}

async function renderSettings() {
  const [st, dm] = await Promise.all([api("/api/status"), api("/api/demo").catch(() => ({ connected: false, reason: "—" }))]); const s = st.settings;
  return `<div class="card"><b>גודל עסקה</b><div class="tiny muted" style="margin:4px 0 10px">כל איתות מחשב כמה לשים כך שבסטופ תפסיד רק את אחוז הסיכון.</div>
    <label class="small">סכום החשבון ($)</label><input id="acc" type="number" inputmode="decimal" value="${s.account}">
    <label class="small" style="display:block;margin-top:8px">איך לקבוע סיכון לעסקה</label>
    <div class="seg" style="margin:4px 0"><button class="${s.risk_mode !== "usd" ? "on" : ""}" onclick="saveSettings({risk_mode:'pct'})">אחוז מהחשבון</button><button class="${s.risk_mode === "usd" ? "on" : ""}" onclick="saveSettings({risk_mode:'usd'})">סכום קבוע בדולרים</button></div>
    ${s.risk_mode === "usd" ? `<label class="small">כמה דולר להפסיד בסטופ</label><input id="riskusd" type="number" step="1" inputmode="decimal" value="${s.risk_usd}">
      <div class="tiny muted">למשל 12$: ביעד של 2R–3R הרווח יהיה בערך 24$–36$ פחות עמלות. כל איתות מראה את הסכום המדויק נטו.</div>`
    : `<label class="small">סיכון לכל איתות (%)</label><input id="risk" type="number" step="0.1" inputmode="decimal" value="${s.risk}">`}
    <label class="small" style="display:block;margin-top:8px">מינוף מקסימלי בפיוצ'רס</label><input id="lev" type="number" inputmode="numeric" value="${s.lev}">
    <div class="btns"><button class="btn" onclick="saveSettings()">שמור</button></div></div>
    <div class="card"><div class="row"><b>🧪 חשבון דמו של Bybit</b><span class="chip ${dm.connected ? "pass" : ""}">${dm.connected ? "מחובר" : "לא מחובר"}</span></div>
      ${dm.connected ? `<div class="small" style="margin-top:6px">${esc(dm.reason)} · יתרה <b class="num">${usd(dm.equity)}</b></div>
        <div class="tiny muted" style="margin-top:4px">בכל איתות יש עכשיו כפתור "פתח בחשבון הדמו". הכמות לפי סכום החשבון ואחוז הסיכון למעלה.</div>
        <div class="btns"><button class="btn ghost" onclick="forgetDemo()">נתק</button></div>`
      : `<div class="tiny muted" style="margin:6px 0">כסף וירטואלי בלבד. ב-Bybit: <b>Demo Trading ← פרופיל ← API ← Create New Key</b> ← "System-generated", הרשאות <b>Read-Write</b> עם <b>Trade</b> בלבד, <b>בלי Withdraw</b>. המפתחות נשמרים רק בטאבלט.</div>
        <input id="dkey" placeholder="API Key" autocomplete="off" style="direction:ltr"><input id="dsec" placeholder="API Secret" autocomplete="off" type="password" style="direction:ltr;margin-top:6px">
        <div class="btns"><button class="btn" onclick="saveDemo()">חבר</button></div>${dm.reason && dm.reason !== "לא הוזנו מפתחות" ? `<div class="tiny" style="color:var(--red)">${esc(dm.reason)}</div>` : ""}`}</div>
    <h2>אסטרטגיות ותוצאות הבדיקות</h2>
    ${st.specs.map(x => `<div class="card small"><div class="row"><b>${esc(x.style_he)} · ${esc(x.tf)} · ${esc(x.strategy)}</b>
      <span class="chip ${x.verdict === "pass" ? "pass" : x.verdict === "marginal" ? "warn" : "fail"}">${{ pass: "עברה", marginal: "גבולית", fail: "נכשלה", experimental: "🧪 ניסיוני · נכשל" }[x.verdict]}</span></div>
      <div class="tiny muted" style="margin-top:4px">${esc(x.desc || "")}</div>
      ${x.bench && x.bench.oos_avg_r != null ? `<div class="tiny" style="margin-top:4px">בדיקה על ${x.bench.coins} מטבעות, חצי שנה אחרונה: ${x.bench.trades} עסקאות · ממוצע <span class="num ${cls(x.bench.oos_avg_r)}">${x.bench.oos_avg_r}R</span> · רווחי ב-${x.bench.pct_coins_profit}% מהמטבעות${x.bench.luck_p != null ? ` · ${luckTxt(x.bench.luck_p)}` : ""}</div>` : ""}
      ${x.verdict !== "fail" ? `<div class="btns"><button class="btn mc" onclick="${x.pine ? `openMC('lab',${x.lab_run || 0},'${esc(x.strategy)}')` : `openMC('builtin','${x.id}','${esc(x.style_he)} · ${esc(x.strategy)} · ${x.markets.map(m => MKT[m]).join("+")}')`}">🎲 מונטה-קרלו: 10,000 עתידים</button></div>` : ""}
      ${x.pine ? `<div class="btns"><button class="btn red" onclick="removePine('${x.id}')">מחק סקריפט</button></div>` : ""}
      ${x.verdict === "experimental" ? `<div class="tiny" style="color:var(--amber);margin-top:6px">⚠️ הפסידה בבדיקה על ${x.bench.coins} מטבעות. מופעלת רק אם תבחר, לתרגול עסקאות קצרות בדמו. אל תשתמש בה בכסף אמיתי.</div>
        <div class="btns"><button class="btn ${x.on ? "ghost" : "green"}" onclick="toggleExp('${x.id}',${x.on})">${x.on ? "כבה" : "הפעל לתרגול בדמו"}</button></div>`
      : x.verdict !== "fail" ? `<div class="btns"><button class="btn ${x.on ? "ghost" : "green"}" onclick="toggleSpec('${x.id}',${x.on})">${x.on ? "כבה" : "הפעל"}</button></div>` : '<div class="tiny muted" style="margin-top:6px">לא מפיקה איתותים: הפסידה בבדיקות.</div>'}</div>`).join("")}
    <div class="card tiny muted">צמדים שנסרקים: ${st.universe.futures || 0} פיוצ'רס, ${st.universe.spot || 0} ספוט (נזילים בלבד, בלי מניות/סחורות/מטבעות יציבים).
    ${st.errors.length ? "<br>שגיאות אחרונות: " + st.errors.map(esc).join(" · ") : ""}</div>`;
}
const luckTxt = p => p == null ? "" : `מבחן מזל (jesse) p=<span class="num">${p}</span> ${p < 0.05 ? "✅ לא מזל" : p < 0.1 ? "⚠️ גבולי" : "❌ לא שונה ממזל"}`;
async function removePine(id) { if (confirm("למחוק את הסקריפט מהסריקה? האיתותים שכבר נוצרו נשארים ביומן.")) { await api("/api/pine/" + id, { method: "DELETE" }); render(); } }

// ---------- Pine Lab ----------
const VERD = { pass: ["pass", "✅ עבר"], marginal: ["warn", "⚠️ גבולי"], fail: ["fail", "❌ נכשל"], few: ["warn", "מעט מדי עסקאות"], error: ["fail", "שגיאה"] };
const LSTAT = { queued: "בתור…", data: "מוריד נתונים מ-Bybit…", testing: "מריץ את הסקריפט ובודק…", done: "הסתיים", error: "שגיאה" };
async function renderLab() {
  const [runs, ex] = await Promise.all([api("/api/lab"), S.labSrc ? null : api("/api/lab/example")]);
  if (!S.labSrc) S.labSrc = ex.source;
  if (runs.some(r => !["done", "error"].includes(r.status))) setTimeout(() => S.tab === "lab" && render(), 4000);
  return `<div class="card small"><b>🧪 מעבדת Pine</b><div class="tiny muted" style="margin-top:4px">
    הדבק אינדיקטור מ-TradingView (Pine v5/v6). הסקריפט צריך לצייר <b>plot</b> בשם <code>"LONG"</code> ו/או <code>"SHORT"</code> (1 = איתות בנר שנסגר).
    אפשר גם <code>"SL"</code>/<code>"TP"</code> כמחיר הסטופ/היעד; אחרת לפי ATR. המעבדה מריצה אותו (PineTS) על היסטוריה אמיתית של Bybit,
    בודקת עם עמלות על חצי ראשון/שני, ומריצה מבחן מזל של jesse.</div></div>
    <input id="lname" placeholder="שם הסקריפט" value="${esc(S.labName || "")}" style="margin-bottom:8px">
    <textarea id="lsrc" class="code" spellcheck="false">${esc(S.labSrc)}</textarea>
    <div class="grid2" style="margin-top:8px">
      <div><label class="tiny muted">טיים פריים</label><select id="ltf">${["4h", "1h", "15min", "5min"].map(t => `<option ${t === (S.labTf || "4h") ? "selected" : ""}>${t}</option>`).join("")}</select></div>
      <div><label class="tiny muted">שוק</label><select id="lmk"><option value="futures">פיוצ'רס (לונג+שורט)</option><option value="spot" ${S.labMk === "spot" ? "selected" : ""}>ספוט (לונג)</option></select></div>
      <div><label class="tiny muted">סטופ (×ATR)</label><input id="lsl" type="number" step="0.5" value="${S.labSl ?? 2}"></div>
      <div><label class="tiny muted">יעד (×ATR)</label><input id="ltp" type="number" step="0.5" value="${S.labTp ?? 6}"></div>
      <div><label class="tiny muted">זמן מקסימלי (נרות)</label><input id="lhold" type="number" value="${S.labHold ?? 100}"></div>
      <div><label class="tiny muted">מספר מטבעות</label><input id="lcoins" type="number" value="${S.labCoins ?? 20}"></div>
    </div>
    <div class="btns"><button class="btn green" onclick="runLab()">▶ הרץ בדיקה</button></div>
    <h2>בדיקות אחרונות</h2>${runs.length ? runs.map(labCard).join("") : '<div class="muted small">עוד לא הרצת בדיקות.</div>'}`;
}
function labCard(r) {
  const q = r.request, res = r.result, s = res && res.summary;
  const v = s ? VERD[s.verdict] || ["", s.verdict] : null;
  return `<div class="card small"><div class="row"><b>${esc(r.name)}</b>${v ? `<span class="chip ${v[0]}">${v[1]}</span>` : `<span class="chip">${LSTAT[r.status] || r.status}</span>`}</div>
    <div class="tiny muted">${q.tf} · ${MKT[q.market]} · סטופ <bdi>${q.sl_atr}×ATR</bdi> · יעד <bdi>${q.tp_atr}×ATR</bdi> · ${when(r.ts)}</div>
    ${r.error ? `<div class="tiny" style="color:var(--red);margin-top:6px">${esc(r.error)}</div>` : ""}
    ${s ? `<div class="stat-grid" style="margin-top:8px">
      <div class="kpi"><div class="l">חצי ראשון</div><div class="v num ${cls(s.is_mean)}">${pct(s.is_mean)}</div></div>
      <div class="kpi"><div class="l">חצי שני</div><div class="v num ${cls(s.oos_mean)}">${pct(s.oos_mean)}</div></div>
      <div class="kpi"><div class="l">מטבעות ברווח</div><div class="v num">${s.pct_coins_profit}%</div></div>
      <div class="kpi"><div class="l">לעסקה</div><div class="v num ${cls(s.oos_avg_r)}">${s.oos_avg_r ?? "—"}R</div></div></div>
      <div class="tiny" style="margin-top:6px">${s.coins} מטבעות · ${s.oos_trades} עסקאות בחצי השני · ${res.seconds} שנ׳${s.luck ? " · " + luckTxt(s.luck.p_value) : ""}</div>
      <details><summary>לפי מטבע</summary><table><tr><th>מטבע</th><th>איתותים</th><th>חצי 1</th><th>חצי 2</th><th>עסקאות</th></tr>
        ${res.rows.map(x => x.error ? `<tr><td>${esc(x.symbol)}</td><td colspan="4" class="tiny">${esc(x.error)}</td></tr>` : `<tr><td>${esc(x.symbol.replace(/USDT$/, ""))}</td><td class="num">${x.signals}</td>
        <td class="num ${cls(x.is.net_pct)}">${pct(x.is.net_pct)}</td><td class="num ${cls(x.oos.net_pct)}">${pct(x.oos.net_pct)}</td><td class="num">${x.oos.trades}</td></tr>`).join("")}</table></details>
      ${["pass", "marginal"].includes(s.verdict) ? `<div class="btns"><button class="btn" onclick="activateLab(${r.id})">📣 הפעל כאיתותים חיים</button></div>` : ""}` : ""}
    <div class="btns">${s && (res.trade_returns || []).length >= 20 ? `<button class="btn mc" onclick="openMC('lab',${r.id},'${esc(r.name)}')">🎲 מונטה-קרלו</button>` : ""}<button class="btn ghost" onclick="loadLab(${r.id})">טען קוד לעריכה</button></div></div>`;
}
function labForm() { S.labSrc = $("#lsrc").value; S.labName = $("#lname").value; S.labTf = $("#ltf").value; S.labMk = $("#lmk").value; S.labSl = +$("#lsl").value; S.labTp = +$("#ltp").value; S.labHold = +$("#lhold").value; S.labCoins = +$("#lcoins").value; }
async function runLab() {
  labForm();
  await api("/api/lab", { method: "POST", body: JSON.stringify({ source: S.labSrc, name: S.labName || "סקריפט Pine", tf: S.labTf, market: S.labMk, sl_atr: S.labSl, tp_atr: S.labTp, hold: S.labHold, coins: S.labCoins }) });
  render();
}
async function loadLab(id) { const r = await api("/api/lab/" + id); const q = r.request; Object.assign(S, { labSrc: q.source, labName: q.name, labTf: q.tf, labMk: q.market, labSl: q.sl_atr, labTp: q.tp_atr, labHold: q.hold, labCoins: q.coins }); render(); window.scrollTo(0, 0); }
async function activateLab(id) { try { await api(`/api/lab/${id}/activate`, { method: "POST" }); alert("הסקריפט נוסף לסריקה החיה. איתותים יופיעו בסגירת הנר הבא."); setTab("live"); } catch (e) { alert("לא ניתן להפעיל: " + e.message); } }

// ---------- Monte Carlo playbook ----------
async function openMC(kind, id, title, luckP) {
  let rets = [], meta = {};
  if (kind === "builtin") { const all = await (await fetch("/static/mc_builtin.json")).json(); meta = all[id] || {}; rets = meta.returns || []; luckP = meta.luck_p; }
  else { const r = await api("/api/lab/" + id); rets = (r.result || {}).trade_returns || []; luckP = ((r.result || {}).summary || {}).luck?.p_value; }
  if (rets.length < 20) { alert("מעט מדי עסקאות לסימולציה (צריך לפחות 20)."); return; }
  S.mc = { rets, title, luckP, n: S.mc?.n || 250, mode: S.mc?.mode || "bootstrap" };
  drawMC();
}
function drawMC() {
  const m = S.mc, sim = MC.simulate(m.rets, m.n, m.mode);
  let eq = 1; const actual = [1, ...m.rets.slice(0, sim.N).map(r => (eq *= 1 + r))];
  const pctf = v => (v > 0 ? "+" : "") + (v * 100).toFixed(1) + "%";
  const mcOk = sim.f5 > -0.15 && sim.positive >= 0.6, luckOk = m.luckP != null && m.luckP < 0.05;
  const chip = (t, k) => `<button class="${m[k[0]] === k[1] ? "on" : ""}" onclick="S.mc.${k[0]}=${typeof k[1] === "string" ? `'${k[1]}'` : k[1]};drawMC()">${t}</button>`;
  $("#sheetBody").innerHTML = `<div class="grab"></div>
    <div class="pb-kicker">QUANT · MONTE CARLO</div>
    <div class="pb-title">בקטסט אחד ← <span class="hl">10,000 עתידים</span></div>
    <div class="tiny muted">${esc(m.title)} · ${m.rets.length} עסקאות אמיתיות (חצי שנה שלא נראתה), נטו אחרי עמלות, סיכון 1% לעסקה</div>
    <div class="chips" style="margin-top:10px">${chip("100 עסקאות", ["n", 100])}${chip("250", ["n", 250])}${chip("500", ["n", 500])}
      ${chip("דגימה חוזרת", ["mode", "bootstrap"])}${chip("ערבוב סדר", ["mode", "shuffle"])}${chip("+ רעש ביצוע", ["mode", "noise"])}</div>
    <div class="pb-card"><div class="pb-h"><span class="step">01</span> 10,000 מסלולים אפשריים <span class="tiny muted">· כתום = הבקטסט שלך</span></div><canvas id="mcFan" style="width:100%;height:240px"></canvas>
      <div class="tiny muted" style="margin-top:4px">פס כהה = 50% מהמסלולים · פס בהיר = 90% · ירוק/אדום = P95/P5</div></div>
    <div class="pb-row"><div class="pb-card"><div class="pb-h">מסתיימים ברווח</div><canvas id="mcG1" style="width:100%;height:90px"></canvas></div>
      <div class="pb-card"><div class="pb-h">סיכוי לירידה של 25%</div><canvas id="mcG2" style="width:100%;height:90px"></canvas></div></div>
    <div class="pb-card"><div class="pb-h"><span class="step">02</span> התפלגות התוצאה הסופית</div><canvas id="mcF" style="width:100%;height:120px"></canvas>
      <div class="tiny">P5 <b class="num ${cls(sim.f5)}">${pctf(sim.f5)}</b> · חציון <b class="num ${cls(sim.f50)}">${pctf(sim.f50)}</b> · P95 <b class="num ${cls(sim.f95)}">${pctf(sim.f95)}</b></div></div>
    <div class="pb-card"><div class="pb-h"><span class="step">03</span> הירידה המקסימלית ב-10,000 עתידים</div><canvas id="mcD" style="width:100%;height:110px"></canvas>
      <div class="tiny">חציון <b class="num">${(sim.dd50 * 100).toFixed(1)}%</b> · במקרה הרע (P95) <b class="num down">${(sim.dd95 * 100).toFixed(1)}%</b></div></div>
    <div class="pb-card"><div class="pb-h"><span class="step">04</span> רצף ההפסדים הארוך ביותר</div><canvas id="mcS" style="width:100%;height:100px"></canvas>
      <div class="tiny">ב-95% מהעתידים: עד <b class="num">${sim.st95}</b> הפסדים ברצף. תתכונן לזה מראש.</div></div>
    <div class="pb-card ${luckOk ? "ok" : "bad"}"><div class="pb-h"><span class="step">05</span> מנצח או <span class="hl">בר מזל?</span></div>
      <div class="small">${m.luckP == null ? "אין מבחן מזל לבדיקה הזו." : `מבחן jesse (2,000 סימולציות): <b class="num">p=${m.luckP}</b> — ${luckOk ? "✅ קשה להסביר את התוצאה במזל." : m.luckP < 0.1 ? "⚠️ גבולי: ייתכן שזה מזל." : "❌ התוצאה לא שונה ממזל."}`}</div></div>
    <div class="pb-card"><div class="pb-h"><span class="step">06</span> צינור ההחלטה</div>
      <div class="pipe"><span class="pp ok">בקטסט + עמלות</span>→<span class="pp ${mcOk ? "ok" : "bad"}">מונטה-קרלו</span>→<span class="pp ${luckOk ? "ok" : "bad"}">מבחן מזל</span>→<span class="pp ${mcOk && luckOk ? "go" : "bad"}">${mcOk && luckOk ? "דמו ✓" : "חזרה למחקר"}</span></div></div>
    <div class="pb-take"><b>💡 שורה תחתונה:</b> הבקטסט הוא מסלול אחד. תכנן לפי ה-P5 והירידה של P95, לא לפי היום הכי טוב של הבקטסט.<div class="tiny muted" style="margin-top:6px">⚠️ הסימולציה מניחה שהעתיד דומה לעסקאות שנבדקו (חצי שנה, ${m.rets.length} עסקאות). שוק שמשתנה יכול לשבור את זה. תוצאה ב-${sim.N} עסקאות דורשת לעקוב אחרי הרבה מטבעות.</div></div>`;
  $("#sheet").classList.remove("hidden");
  requestAnimationFrame(() => {
    MC.fan($("#mcFan"), sim, actual.length > 2 ? actual : null);
    MC.gauge($("#mcG1"), sim.positive, "#22c55e"); MC.gauge($("#mcG2"), sim.ruin25, "#ef4444");
    MC.hist($("#mcF"), sim.final, "rgba(59,130,246,.75)", 30, v => (v * 100).toFixed(0) + "%", [[sim.f5, "P5", "#ef4444"], [sim.f50, "P50", "#e6edf6"], [sim.f95, "P95", "#22c55e"]]);
    MC.hist($("#mcD"), sim.mdd, "rgba(239,68,68,.7)", 26, v => (v * 100).toFixed(0) + "%", [[sim.dd95, "P95", "#fca5a5"]]);
    MC.hist($("#mcS"), sim.streak, "rgba(167,139,250,.75)", Math.min(24, Math.max(...sim.streak) + 1), v => Math.round(v));
  });
}

async function openPaper(id, btn) {
  btn.disabled = true; btn.textContent = "פותח…";
  try { const r = await api("/api/paper/open/" + id, { method: "POST" }); closeSheet(); setTab("paper"); }
  catch (e) { alert("לא נפתח: " + (e.detail || e.message)); btn.disabled = false; btn.textContent = "💼 פתח בתיק הדמו של האפליקציה"; }
}
async function closePaper(id) {
  if (!confirm("לסגור את העסקה עכשיו במחיר השוק?")) return;
  const r = await api("/api/paper/close/" + id, { method: "POST" }); alert(`נסגרה: ${r.pnl >= 0 ? "+" : ""}${usd(r.pnl)}`); render();
}
async function resetPaper() {
  const v = prompt("להתחיל תיק דמו חדש? כל העסקאות יימחקו. יתרת פתיחה ($):", "1000"); if (!v) return;
  await api("/api/paper/reset", { method: "POST", body: JSON.stringify({ balance: +v }) }); render();
}
async function renderPaper() {
  const d = await api("/api/paper"), a = d.account, st = d.stats;
  const RESP = { tp: "✅ יעד", sl: "❌ סטופ", expired: "⏱ פג תוקף", manual: "✋ ידני" };
  const row = t => { const live = t.status === "open", pnl = live ? t.upnl : t.pnl, risk = Math.abs(t.entry - t.sl) * t.qty;
    return `<div class="card"><div class="sig-head"><div><span class="sig-sym">${esc(t.symbol.replace(/USDT$/, ""))}</span>
      <span class="chip ${t.side > 0 ? "long" : "short"}">${t.side > 0 ? "▲ לונג" : "▼ שורט"}</span> <span class="chip">${MKT[t.market]}</span></div>
      <b class="num ${cls(pnl)}" style="font-size:20px">${pnl >= 0 ? "+" : ""}${usd(pnl)}</b></div>
      <div class="levels"><div class="lv e"><div class="l">כניסה</div><div class="v num">${fmt(t.entry)}</div></div>
        <div class="lv s"><div class="l">סטופ</div><div class="v num">${fmt(t.sl)}</div></div><div class="lv t"><div class="l">יעד</div><div class="v num">${fmt(t.tp)}</div></div></div>
      <div class="row tiny muted" style="margin-top:6px"><span>${live ? "עכשיו <span class='num'>" + fmt(t.last_px) + "</span> · " : "יציאה <span class='num'>" + fmt(t.exit_px) + "</span> · " + (RESP[t.status] || t.status) + " · "}
        ${risk > 0 ? `<span class="num ${cls(pnl)}">${(pnl / risk).toFixed(2)}R</span> · ` : ""}שווי <span class="num">${usd(t.notional)}</span> · עמלות <span class="num">${usd(t.fees)}</span></span>
        <span>${when(live ? t.ts : t.exit_ts)}</span></div>
      ${live ? `<div class="btns"><button class="btn ghost" onclick="S.chartSig=${t.signal_id};S.chartTf=null;setTab('chart')">גרף</button><button class="btn red" onclick="closePaper(${t.id})">סגור עכשיו</button></div>` : ""}</div>`; };
  return `<div class="card"><div class="row"><b>💼 תיק הדמו שלך</b><span class="chip pass">בלי חיבור ל-Bybit</span></div>
    <div class="stat-grid" style="margin-top:10px">
      <div class="kpi"><div class="l">שווי עכשיו</div><div class="v num">${usd(a.equity)}</div></div>
      <div class="kpi"><div class="l">רווח/הפסד כולל</div><div class="v num ${cls(a.equity - a.start)}">${a.equity - a.start >= 0 ? "+" : ""}${usd(a.equity - a.start)}</div></div>
      <div class="kpi"><div class="l">פתוח עכשיו</div><div class="v num ${cls(a.upnl)}">${a.upnl >= 0 ? "+" : ""}${usd(a.upnl)}</div></div>
      <div class="kpi"><div class="l">יתרה פנויה</div><div class="v num">${usd(a.free)}</div></div></div>
    <div class="tiny muted" style="margin-top:6px">התחלה ${usd(a.start)} · ${a.open} פתוחות · ${a.closed} נסגרו${st.n ? ` · הצלחה ${st.win}% · ממוצע רווח ${usd(st.avg_win)} · ממוצע הפסד ${usd(st.avg_loss)}` : ""}</div>
    <div class="btns"><button class="btn ghost" onclick="setTab('live')">📣 לאיתותים</button><button class="btn ghost" onclick="resetPaper()">↺ תיק חדש</button></div></div>
    <h2>עסקאות פתוחות (${d.open.length})</h2>${d.open.length ? d.open.map(row).join("") : '<div class="empty">אין עסקאות פתוחות. פתח איתות ולחץ "פתח בתיק הדמו".</div>'}
    <h2>היסטוריה (${d.closed.length})</h2>${d.closed.map(row).join("") || '<div class="muted small">עוד אין עסקאות שנסגרו.</div>'}`;
}
async function openDemo(id, btn) {
  btn.disabled = true; btn.textContent = "שולח ל-Bybit…";
  try { const r = await api("/api/demo/open/" + id, { method: "POST" }); alert(`✅ נפתח בדמו: כמות ${r.qty}, סטופ ${r.sl}, יעד ${r.tp}`); openSig(id); render(); }
  catch (e) {
    const st = await api("/api/demo").catch(() => ({}));
    alert(st.connected ? "Bybit דחה את הפקודה. פרטים בהגדרות ← חשבון דמו." : "קודם צריך לחבר את חשבון הדמו: הגדרות ← חשבון דמו של Bybit.");
    btn.disabled = false; btn.textContent = "🧪 פתח את העסקה בחשבון הדמו";
  }
}
async function saveDemo() {
  const r = await api("/api/demo/keys", { method: "POST", body: JSON.stringify({ key: $("#dkey").value.trim(), secret: $("#dsec").value.trim() }) }).catch(e => ({ connected: false, reason: "שגיאה: " + e.message }));
  alert(r.connected ? "✅ " + r.reason : "❌ " + r.reason); render();
}
async function forgetDemo() { if (confirm("לנתק את חשבון הדמו ולמחוק את המפתחות מהטאבלט?")) { await api("/api/demo/keys", { method: "DELETE" }); render(); } }

async function saveSettings(extra) {
  const b = Object.assign({ account: +$("#acc").value, lev: +$("#lev").value }, $("#risk") ? { risk: +$("#risk").value } : {}, $("#riskusd") ? { risk_usd: +$("#riskusd").value } : {}, extra || {});
  await api("/api/settings", { method: "POST", body: JSON.stringify(b) }); render();
}
async function toggleExp(id, on) {
  if (!on && !confirm("האסטרטגיה הזו הפסידה בבדיקות. להפעיל אותה לתרגול בדמו בלבד?")) return;
  const st = await api("/api/status"); let e = st.settings.experimental_on.filter(x => x !== id); if (!on) e.push(id);
  await api("/api/settings", { method: "POST", body: JSON.stringify({ experimental_on: e }) }); render();
}
async function toggleSpec(id, on) {
  const st = await api("/api/status"); let d = st.settings.disabled.filter(x => x !== id); if (on) d.push(id);
  await api("/api/settings", { method: "POST", body: JSON.stringify({ disabled: d }) }); render();
}

async function openSig(id) {
  const all = await api("/api/signals?status=all&limit=500"); const s = all.find(x => x.id === id); if (!s) return;
  const z = s.size, c = s.context || {};
  $("#sheetBody").innerHTML = `<div class="grab"></div>${sigCard(s).replace('onclick="openSig(' + id + ')"', "")}
    <div class="card small"><b>איך לבצע</b><ol style="margin:6px 0;padding-inline-start:18px">
      <li>${s.market === "spot" ? "קנייה בספוט" : (s.side > 0 ? "פתיחת לונג" : "פתיחת שורט") + ` בפיוצ'רס USDT, מינוף עד ${Math.max(1, Math.ceil(z.notional / Math.max(1, z.margin)))}x`}</li>
      <li>כמות: <b class="num">${fmt(z.qty, 6)}</b> ${esc(s.symbol.replace(/USDT$/, ""))} (שווי <span class="num">${usd(z.notional)}</span>)</li>
      <li>סטופ-לוס <b class="num">${fmt(s.sl)}</b> · טייק-פרופיט <b class="num">${fmt(s.tp)}</b></li>
      <li>אם לא הגיע ליעד או לסטופ עד <b>${when(s.expires)}</b>, סוגרים.</li></ol>
      ${z.capped ? '<div class="tiny" style="color:var(--amber)">הגודל הוגבל לפי המינוף/הכסף בחשבון, ולכן הסיכון בפועל קטן מהמוגדר.</div>' : ""}
      ${s.status === "active" && !(s.paper && s.paper.status === "open") && !(s.market === "spot" && s.side < 0) ? `<button class="btn green" style="width:100%;margin-top:8px;font-size:17px" onclick="openPaper(${s.id}, this)">💼 פתח בתיק הדמו של האפליקציה</button>
        <div class="tiny muted" style="margin-top:4px">בלי חיבור ל-Bybit: מחיר חי, אותו סטופ ויעד, עמלות כמו ב-Bybit.</div>` : ""}
      ${s.paper && s.paper.status === "open" ? '<div class="small" style="margin-top:8px;color:var(--amber)">💼 העסקה פתוחה בתיק הדמו ← לשונית "תיק דמו"</div>' : ""}
      ${s.status === "active" && !(s.demo && s.demo.status === "sent") && !(s.market === "spot" && s.side < 0) ? `<button class="btn ghost" style="width:100%;margin-top:8px" onclick="openDemo(${s.id}, this)">🧪 פתח בחשבון הדמו של Bybit (אם חיברת)</button>` : ""}
      ${s.demo && s.demo.status === "sent" ? '<div class="small" style="margin-top:8px;color:var(--green)">✅ נפתח בחשבון הדמו, עם סטופ ויעד אצל Bybit</div>' : ""}
      <a class="btn ghost" style="display:block;text-align:center;text-decoration:none;margin-top:8px" href="${bybitUrl(s)}" target="_blank" rel="noopener">פתח ב-Bybit ↗</a></div>
    <div class="card tiny muted">נוצר ${when(s.ts)} מנר ${esc(s.bar_time)} · אסטרטגיה ${esc(s.strategy)}${c.oi ? ` · OI <span class="num">${usd(c.oi)}</span>` : ""}
      · נפח 24ש׳ <span class="num">${usd(c.turnover)}</span></div>
    <div class="btns"><button class="btn ghost" onclick="S.chartSig=${id};S.chartTf=null;closeSheet();setTab('chart')">הצג בגרף</button></div>`;
  $("#sheet").classList.remove("hidden");
}
function closeSheet() { $("#sheet").classList.add("hidden"); }

async function header() {
  try {
    const [st, stats] = await Promise.all([api("/api/status"), api("/api/stats")]);
    S.status = st;
    $("#hdrActive").innerHTML = `${stats.all.active} <span class="small muted">איתותים פעילים</span>`;
    $("#hdrStats").innerHTML = stats.all.n ? `<span class="num ${cls(stats.all.sum_r)}">${stats.all.sum_r > 0 ? "+" : ""}${stats.all.sum_r}R</span> <span class="tiny muted">${stats.all.win}% הצלחה</span>` : '<span class="small muted">עוד אין תוצאות</span>';
    $("#dot").className = "dot " + (st.universe.futures ? "ok" : "");
    $("#hdrScan").textContent = st.scanning ? "סורק עכשיו…" : `${(st.universe.futures || 0) + (st.universe.spot || 0)} צמדים במעקב`;
  } catch (e) { $("#dot").className = "dot bad"; $("#hdrScan").textContent = "אין חיבור לשרת"; }
}
async function render() {
  const f = { analyze: renderAnalyze, live: renderLive, paper: renderPaper, journal: renderJournal, chart: renderChart, lab: renderLab, market: renderMarket, settings: renderSettings }[S.tab];
  try { $("#view").innerHTML = await f(); } catch (e) { $("#view").innerHTML = `<div class="empty">שגיאה בטעינה (${esc(e.message)}). מנסה שוב…</div>`; }
}
function setTab(t) { S.tab = t; document.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === t)); render(); }
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => setTab(b.dataset.tab));
header(); render();
setInterval(header, 15000);
setInterval(() => { if (["live", "paper"].includes(S.tab) && $("#sheet").classList.contains("hidden")) render(); }, 15000);
