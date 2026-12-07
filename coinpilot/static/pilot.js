/* CoinPilot v23 — one agent, one chart. The agent picks the coin, explains what it thinks, draws it, trades it. */
const S = { st: null, view: null, tf: "1h", coin: null, tab: "open", chart: null, series: {}, lines: [], plines: [], markers: null, lastView: 0 };
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const usd = x => (x < 0 ? "−$" : "$") + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const sg = (x, d = 2) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(d);
const px = x => x == null ? "—" : x >= 100 ? x.toLocaleString("en-US", { maximumFractionDigits: 2 }) : x >= 1 ? x.toFixed(4) : x.toPrecision(4);
const hhmm = t => new Date(t * 1000).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" });
const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 60 ? `לפני ${m} ד׳` : m < 1440 ? `לפני ${Math.round(m / 60)} ש׳` : `לפני ${Math.round(m / 1440)} ימים`; };
const ADV = { alpha: "📐 AlphaTrend", rider: "📅 רוכב יומי" };
const KIND = { open: "🟢", close: "🏁", risk: "🛡️", skip: "↩️", agent: "🤖" };
const TFSEC = { "1h": 3600, "4h": 14400, "1d": 86400 };

async function api(path, opt) {
  const r = await fetch(path, opt);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}

/* ---------- theme ---------- */
function applyTheme() {
  let t = null; try { t = localStorage.getItem("cp-theme"); } catch (e) {}
  if (t) document.documentElement.dataset.theme = t;
  const dark = t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  $("theme").textContent = dark ? "☀️" : "🌙";
  return dark;
}
function toggleTheme() {
  const dark = !(document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  try { localStorage.setItem("cp-theme", dark ? "dark" : "light"); } catch (e) {}
  applyTheme(); buildChart(); drawView();
}
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

/* ---------- chart ---------- */
function buildChart() {
  const el = $("chart"); el.innerHTML = "";
  const L = LightweightCharts;
  S.chart = L.createChart(el, {
    autoSize: true, layout: { background: { color: css("--card") }, textColor: css("--mut"), fontSize: 12, attributionLogo: false },
    grid: { vertLines: { color: css("--line") + "66" }, horzLines: { color: css("--line") + "66" } },
    rightPriceScale: { borderColor: css("--line") }, timeScale: { borderColor: css("--line"), timeVisible: true, rightOffset: 4 },
    crosshair: { mode: 0 }, localization: { locale: "he-IL" },
  });
  S.series.c = S.chart.addSeries(L.CandlestickSeries, { upColor: "#089981", downColor: "#f23645", borderVisible: false, wickUpColor: "#089981", wickDownColor: "#f23645" });
  S.markers = L.createSeriesMarkers(S.series.c, []);
  S.lines = []; S.plines = [];
}

function drawView() {
  const v = S.view; if (!v || !S.chart) return;
  const L = LightweightCharts, sec = TFSEC[v.tf];
  S.series.c.setData(v.candles.map(k => ({ time: k[0], open: k[1], high: k[2], low: k[3], close: k[4] })));
  S.lines.forEach(s => S.chart.removeSeries(s)); S.lines = [];
  S.plines.forEach(p => S.series.c.removePriceLine(p)); S.plines = [];
  const leg = [];
  for (const ln of v.lines) {
    const s = S.chart.addSeries(L.LineSeries, { color: ln.color, lineWidth: 2, lineStyle: ln.dashed ? 2 : 0, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    s.setData(ln.pts.map(p => ({ time: p[0], value: p[1] }))); S.lines.push(s);
    leg.push(`<span><i class="${ln.dashed ? "dash" : ""}" style="background:${ln.color};color:${ln.color}"></i>${esc(ln.name)}</span>`);
  }
  const pl = (price, color, title, style = 2, w = 1) => S.plines.push(S.series.c.createPriceLine({ price, color, lineWidth: w, lineStyle: style, axisLabelVisible: true, title }));
  for (const z of v.zones) pl(z.price, z.color, z.label, 1);
  if (v.zones.length) leg.push(`<span><i style="background:#2962ff"></i>פריצה/שבירה של 20 יום</span><span><i style="background:#9598a1"></i>תמיכה / התנגדות</span>`);
  for (const p of v.positions) {
    pl(p.entry, "#2962ff", `${p.side > 0 ? "BUY" : "SELL"} · ${ADV[p.advisor] || ""}`, 0, 2);
    pl(p.sl, "#f23645", "סטופ", 0, 2);
    if (Math.abs(p.tp - p.entry) < Math.abs(p.entry - p.sl) * 20) pl(p.tp, "#089981", "יעד", 0, 2);
  }
  if (v.positions.length) leg.push(`<span><i style="background:#f23645"></i>סטופ</span><span><i style="background:#089981"></i>יעד</span>`);
  const t0 = v.candles.length ? v.candles[0][0] : 0;
  const mk = v.marks.filter(m => m.t >= t0).map(m => ({
    time: m.t - (m.t % sec), position: m.kind === "in" ? (m.side > 0 ? "belowBar" : "aboveBar") : (m.side > 0 ? "aboveBar" : "belowBar"),
    color: m.kind === "in" ? (m.side > 0 ? "#089981" : "#f23645") : "#787b86", shape: m.kind === "in" ? (m.side > 0 ? "arrowUp" : "arrowDown") : "circle", text: m.text,
  })).sort((a, b) => a.time - b.time);
  S.markers.setMarkers(mk);
  $("legend").innerHTML = leg.join("") || `<span>בגרף היומי: קו המגמה (EMA50) · בגרף השעתי: קו ה-AlphaTrend</span>`;
}

async function loadView(force) {
  const coin = S.coin || (S.st && S.st.focus); if (!coin) return;
  if (!force && Date.now() - S.lastView < 30000 && S.view && S.view.coin === coin && S.view.tf === S.tf) return;
  S.lastView = Date.now();
  try {
    const v = await api(`/api/view/${coin}?tf=${S.tf}`);
    const changed = !S.view || S.view.coin !== v.coin || S.view.tf !== v.tf;
    S.view = v; drawView(); if (changed) S.chart.timeScale().fitContent();
    paintThink();
  } catch (e) { $("legend").textContent = "אין נתוני גרף כרגע: " + e.message; }
}

/* ---------- panels ---------- */
function paintTop() {
  const st = S.st, a = st.account;
  $("eq").textContent = usd(a.equity);
  $("pnl").innerHTML = `<span class="${a.pnl >= 0 ? "up" : "dn"}">${a.pnl >= 0 ? "+" : "−"}${usd(Math.abs(a.pnl)).replace("−", "")} (${sg(100 * a.pnl / a.start, 1)}%)</span>`;
  const r = $("run"); r.textContent = st.running ? "● עובד" : "○ בהשהיה"; r.classList.toggle("on", st.running);
  const cur = S.coin || st.focus;
  $("coins").innerHTML = `<button class="coin auto ${S.coin ? "" : "cur"}" onclick="pick(null)">🤖 הסוכן בוחר</button>` + st.coins.map(c => {
    const d = c.open.length ? (c.open[0] > 0 ? "long" : "short") : c.signal ? "sig" : "";
    return `<button class="coin ${S.coin === c.coin ? "cur" : ""}" onclick="pick('${c.coin}')"><span class="d ${d}"></span>${c.coin}</button>`;
  }).join("");
  $("ccoin").textContent = cur + "/USDT";
  $("cwhy").textContent = S.coin ? "בחרת ידנית" : "🤖 " + (st.focus_why || "");
}

function paintThink() {
  const c = S.view && S.view.consult;
  $("cprice").textContent = c ? px(c.price) : "";
  if (!c) { $("think").innerHTML = `<h3>🧠 מה הסוכן חושב</h3><div class="empty">${S.view ? "המטבע הזה לא ברשימת 10 המטבעות שהסוכן נבדק עליהם — הוא רק מציג אותו." : "טוען…"}</div>`; return; }
  const bias = b => b > 0 ? `<span class="bias l">לונג</span>` : b < 0 ? `<span class="bias s">שורט</span>` : `<span class="bias">ניטרלי</span>`;
  $("think").innerHTML = `<h3>🧠 מה הסוכן חושב על ${esc(c.coin)}<span class="sp"></span><small>מגמה יומית: ${c.trend > 0 ? "▲ עולה" : c.trend < 0 ? "▼ יורדת" : "—"}</small></h3>
    <div class="decision ${c.signal ? "go" : ""}">${esc(c.decision)}</div>
    <div class="sub">היועצים שמותר להם לפתוח עסקה (עברו את הבדיקה העמוקה)</div>
    ${c.advisors.map(a => `<div class="row"><span class="nm">${esc(a.name)}${a.action === "trade" ? `<span class="badge">אות!</span>` : ""}</span><span class="tx">${esc(a.say)}</span></div>`).join("")}
    <div class="sub">האנליסטים — מייעצים ומסבירים, לא פותחים עסקאות</div>
    ${c.analysts.map(a => `<div class="row"><span class="nm">${a.emoji} ${esc(a.name)}</span><span class="tx">${esc(a.say)}</span>${bias(a.bias)}</div>`).join("")}`;
}

function paintTrades() {
  const st = S.st, P = st.positions, H = st.history;
  const open = P.length ? P.map(p => `<div class="pos"><div class="h"><span class="tag ${p.side > 0 ? "l" : "s"}">${p.side > 0 ? "לונג" : "שורט"}</span><b>${p.coin}</b>
      <span class="mut" style="font-size:12.5px">${ADV[p.advisor] || ""} · ${ago(p.ts)}</span><span class="sp"></span>
      <span class="num r ${p.upnl >= 0 ? "up" : "dn"}">${sg(p.upnl)}$ · ${sg(p.r)}R</span></div>
      <div class="lv"><span>כניסה <b class="num">${px(p.entry)}</b></span><span>סטופ <b class="num">${px(p.sl)}</b>${p.be ? " 🛡️" : ""}</span>${Math.abs(p.tp - p.entry) < Math.abs(p.entry - p.sl) * 20 ? `<span>יעד <b class="num">${px(p.tp)}</b></span>` : `<span>יעד: הסטופ רודף אחרי המחיר</span>`}
      <span class="sp" style="flex:1"></span><button class="cls" onclick="closeTrade(${p.id})">סגור</button></div>
      ${p.why ? `<span class="why">💬 ${esc(p.why)}</span>` : ""}</div>`).join("") : `<div class="empty">אין עסקאות פתוחות. הסוכן נכנס רק כשאחד משני היועצים נותן אות עם המגמה היומית — זה יכול לקחת כמה שעות.</div>`;
  const hist = H.length ? H.slice(0, 40).map(h => `<div class="hist"><span class="tag ${h.side > 0 ? "l" : "s"}">${h.side > 0 ? "לונג" : "שורט"}</span><b>${h.coin}</b>
      <span class="mut">${ADV[h.advisor] || ""}</span><span class="sp"></span><span class="mut" style="font-size:12px">${ago(h.exit_ts)}</span>
      <b class="num ${h.pnl >= 0 ? "up" : "dn"}">${sg(h.pnl)}$</b></div>`).join("") : `<div class="empty">עוד אין עסקאות סגורות.</div>`;
  const a = st.account;
  $("trades").innerHTML = `<h3>💼 העסקאות<span class="sp"></span><small>${a.closed} נסגרו${a.win != null ? ` · ${a.win}% הצלחה` : ""}</small></h3>
    <div class="tabs"><button class="${S.tab === "open" ? "on" : ""}" onclick="S.tab='open';paintTrades()">פתוחות (${P.length})</button><button class="${S.tab === "hist" ? "on" : ""}" onclick="S.tab='hist';paintTrades()">היסטוריה</button></div>
    ${S.tab === "open" ? open : hist}`;
}

function paintLog() {
  const L = S.st.log;
  $("log").innerHTML = `<h3>📓 יומן הסוכן</h3><div class="feed">${L.length ? L.map(e => `<div class="ev"><span class="t">${hhmm(e.ts)}</span><span class="k">${KIND[e.kind] || "•"}</span>
    <span>${e.coin ? `<span class="c">${esc(e.coin)}</span>` : ""}${esc(e.text)}</span></div>`).join("") : `<div class="empty">עוד אין פעולות.</div>`}</div>`;
}

function spark(curve) {
  if (!curve || curve.length < 2) return "";
  const ys = curve.map(p => p[1]), mn = Math.min(0, ...ys), mx = Math.max(0, ...ys), W = 300, H = 64;
  const x = i => (i / (curve.length - 1)) * W, y = v => H - 4 - ((v - mn) / (mx - mn || 1)) * (H - 8);
  const d = curve.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="currentColor" opacity=".2"/>
    <path d="${d}" fill="none" stroke="${ys[ys.length - 1] >= 0 ? "#089981" : "#f23645"}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}

function paintProof() {
  const b = S.st.backtest || {}, L = b.last;
  let h = `<h3>🔬 למה לסמוך עליו<span class="sp"></span><small>${b.running ? "בודק עכשיו… " + esc(b.progress || "") : L ? "נבדק " + ago(L.t) : ""}</small></h3>`;
  if (L) {
    const A = L.agent;
    h += `<div class="kpis"><div class="kpi"><span>תוצאה בשנה האחרונה</span><b class="num ${A.sum >= 0 ? "up" : "dn"}">${sg(A.sum, 1)}R</b></div>
      <div class="kpi"><span>עסקאות</span><b class="num">${A.n}</b></div><div class="kpi"><span>ירידה מקסימלית</span><b class="num">${A.dd}R</b></div></div>
      ${spark(L.curve)}
      <div class="note">📐 AlphaTrend: <b class="num">${sg(L.advisors.alpha.sum, 1)}R</b> (${L.advisors.alpha.n} עסקאות, הגדרות ${L.params.period}/${L.params.coeff}) · 📅 רוכב יומי: <b class="num">${sg(L.advisors.rider.sum, 1)}R</b> (${L.advisors.rider.n} עסקאות)<br>
      R = כמה שעסקה סיכנה. +1R = הרווחת בדיוק את מה שסיכנת. אחרי עמלות והחלקה.</div>`;
  } else h += `<div class="empty">הבדיקה השבועית רצה כמה דקות אחרי שהשרת עולה. עד אז — תוצאות הבדיקה העמוקה למטה.</div>`;
  h += `<div class="note"><b>הבדיקה העמוקה</b> (360 יום, 10 מטבעות, עמלות + מימון אמיתי): שני היועצים יחד הרוויחו <b>+226R</b>, ברווח בכל אחד מ-4 הרבעונים, וניצחו כניסות אקראיות ב-100% מהמקרים.
    הם נבחרו מתוך 15 אסטרטגיות שנבדקו — רוב השאר הפסידו אחרי עלויות. ביצועי עבר לא מבטיחים את העתיד.</div>
    <button class="btn" onclick="runBT()" ${b.running ? "disabled" : ""}>▶ הרץ בדיקה עכשיו</button>
    <button class="btn" onclick="resetBook()">↺ אפס תיק</button>`;
  $("proof").innerHTML = h;
}

/* ---------- actions ---------- */
async function refresh() {
  try {
    S.st = await api("/api/state");
    paintTop(); paintTrades(); paintLog(); paintProof();
    await loadView(false);
  } catch (e) { $("cwhy").textContent = "אין חיבור לשרת: " + e.message; }
}
async function pick(coin) {
  S.coin = coin;
  await api(`/api/focus/${coin || "auto"}`, { method: "POST" }).catch(() => {});
  await refresh(); await loadView(true);
}
async function toggleRun() { await api(`/api/run?on=${S.st.running ? 0 : 1}`, { method: "POST" }); refresh(); }
async function closeTrade(id) { if (!confirm("לסגור את העסקה עכשיו במחיר השוק?")) return; try { await api(`/api/close/${id}`, { method: "POST" }); } catch (e) { alert(e.message); } refresh(); loadView(true); }
async function runBT() { await api("/api/backtest/run", { method: "POST" }); refresh(); }
async function resetBook() {
  const v = prompt("לאפס את התיק? כל העסקאות יימחקו. סכום התחלתי בדולרים:", "1000"); if (!v) return;
  try { await api(`/api/reset?balance=${encodeURIComponent(v)}`, { method: "POST" }); } catch (e) { alert(e.message); } refresh();
}
document.getElementById("tfs").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  S.tf = b.dataset.tf; document.querySelectorAll("#tfs button").forEach(x => x.classList.toggle("on", x === b)); loadView(true);
});

applyTheme(); buildChart(); refresh();
setInterval(refresh, 15000);
setInterval(() => loadView(true), 60000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
