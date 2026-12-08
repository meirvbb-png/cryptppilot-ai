/* CoinPilot v26 — one agent, one chart (+ full TradingView, + signals feed). The agent picks the coin, explains what it thinks, draws it, trades it. */
const S = { st: null, view: null, tf: "1h", coin: null, tab: "open", chart: null, series: {}, lines: [], plines: [], markers: null, lastView: 0, mode: "agent", sig: null, sigF: "all", tvKey: "" };
try { S.mode = localStorage.getItem("cp-mode") || "agent"; } catch (e) {}
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const usd = x => (x < 0 ? "−$" : "$") + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const sg = (x, d = 2) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(d);
const px = x => x == null ? "—" : x >= 100 ? x.toLocaleString("en-US", { maximumFractionDigits: 2 }) : x >= 1 ? x.toFixed(4) : x.toPrecision(4);
const hhmm = t => new Date(t * 1000).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" });
const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 60 ? `לפני ${m} ד׳` : m < 1440 ? `לפני ${Math.round(m / 60)} ש׳` : `לפני ${Math.round(m / 1440)} ימים`; };
const ADV = { alpha: "📐 AlphaTrend", rider: "📅 רוכב יומי" };
const KIND = { open: "🟢", close: "🏁", risk: "🛡️", skip: "↩️", agent: "🤖" };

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
  applyTheme(); buildChart(); drawView(); if (S.mode === "tv") drawTV();
}
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

/* ---------- chart: see pro.js (buildChart / drawView) ---------- */
async function loadView(force) {
  const coin = S.coin || (S.st && S.st.focus); if (!coin) return;
  if (!force && Date.now() - S.lastView < 30000 && S.view && S.view.coin === coin && S.view.tf === S.tf) return;
  S.lastView = Date.now();
  try {
    const v = await api(`/api/view/${coin}?tf=${S.tf}`);
    const changed = !S.view || S.view.coin !== v.coin || S.view.tf !== v.tf;
    S.view = v; drawView();
    if (changed) { const n = PRO.K.length; S.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - (innerWidth < 700 ? 70 : 160)), to: n + (innerWidth < 700 ? 3 : 6) }); }
    if (S.mode === "tv") drawTV();
    paintThink();
  } catch (e) { $("legend").textContent = "אין נתוני גרף כרגע: " + e.message; }
}

/* ---------- full TradingView chart ---------- */
function tvLoad() {
  return new Promise((ok, no) => {
    if (window.TradingView) return ok();
    const sc = document.createElement("script"); sc.src = "https://s3.tradingview.com/tv.js"; sc.onload = ok; sc.onerror = no;
    document.head.appendChild(sc);
  });
}
async function drawTV() {
  const coin = S.coin || (S.st && S.st.focus); if (!coin) return;
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  const key = coin + S.tf + dark; if (S.tvKey === key && $("tv").children.length) return;
  S.tvKey = key;
  try { await tvLoad(); } catch (e) { $("tv").innerHTML = `<div class="empty">לא הצלחתי לטעון את TradingView. בדוק חיבור לאינטרנט.</div>`; return; }
  $("tv").innerHTML = "";
  new TradingView.widget({
    container_id: "tv", autosize: true, symbol: `BINANCE:${coin}USDT`, interval: { "1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "2h": "120", "4h": "240", "6h": "360", "12h": "720", "1d": "D", "3d": "3D", "1w": "W", "1M": "M" }[S.tf] || "60",
    timezone: "Asia/Jerusalem", theme: dark ? "dark" : "light", style: "1", locale: "he_IL", allow_symbol_change: true,
    hide_side_toolbar: false, withdateranges: true, details: false, studies: ["STD;EMA", "STD;RSI"],
  });
}
function setMode(m) {
  S.mode = m; try { localStorage.setItem("cp-mode", m); } catch (e) {}
  document.querySelectorAll("#mode button").forEach(b => b.classList.toggle("on", b.dataset.m === m));
  $("cbody").hidden = m === "tv"; $("legend").hidden = m === "tv"; $("tv").hidden = m !== "tv";
  if (m === "tv") drawTV();
}

/* ---------- signals ---------- */
const STX = { target: "✓ הגיע ליעד", stop: "✗ סטופ", trail: "סטופ נגרר", expired: "⌛ פג תוקף", live: "● פעיל" };
async function loadSignals() {
  try { S.sig = await api("/api/signals"); paintSignals(); } catch (e) { $("signals").innerHTML = `<h3>📡 איתותים</h3><div class="empty">טוען איתותים…</div>`; }
}
function paintSignals() {
  const d = S.sig; if (!d) { $("signals").innerHTML = `<h3>📡 איתותים</h3><div class="empty">טוען איתותים מכל 10 המטבעות…</div>`; return; }
  let L = d.signals;
  if (S.sigF === "live") L = L.filter(x => x.status === "live");
  if (S.sigF === "coin") { const c = S.coin || (S.st && S.st.focus); L = L.filter(x => x.coin === c); }
  const now = Date.now() / 1000;
  const row = x => {
    const cls = x.status === "live" ? "live" : x.r > 0.05 ? "win" : x.r < -0.05 ? "loss" : "flat";
    return `<div class="sg ${now - x.t < 6 * 3600 ? "new" : ""}" onclick="pick('${x.coin}')">
      <span class="dir ${x.side > 0 ? "l" : "s"}">${x.side > 0 ? "▲ קנייה" : "▼ מכירה"}</span>
      <span class="mid"><b>${x.coin}/USDT</b><span>${ADV[x.adv]} · ${ago(x.t)}${x.taken ? " · 🤖 הסוכן נכנס" : ""}</span></span>
      <span class="st ${cls}">${STX[x.status]} ${sg(x.r, 1)}R</span>
      <span class="lv"><span>כניסה <b class="num">${px(x.entry)}</b></span><span>סטופ <b class="num">${px(x.sl)}</b></span>${x.tp ? `<span>יעד <b class="num">${px(x.tp)}</b></span>` : `<span>יעד: סטופ נגרר</span>`}</span>
    </div>`;
  };
  const st = d.stats, near = S.st ? S.st.coins.filter(c => c.to_break != null).sort((a, b) => a.to_break - b.to_break).slice(0, 4) : [];
  $("signals").innerHTML = `<h3>📡 איתותים<span class="sp"></span><small>${d.days_h1} ימים · כל 10 המטבעות</small></h3>
    <div class="sgsum"><span>פעילים: <b>${st.live}</b></span><span>הסתיימו: <b>${st.n}</b></span>${st.win != null ? `<span>הצליחו: <b>${st.win}%</b></span>` : ""}<span>סה״כ: <b class="${st.sum >= 0 ? "up" : "dn"}">${sg(st.sum, 1)}R</b></span></div>
    ${near.length ? `<div class="sub">הכי קרובים לאיתות הבא (פריצת 20 יום)</div><div class="near">${near.map(c => `<button onclick="pick('${c.coin}')">${c.coin} · ${c.to_break} ATR</button>`).join("")}</div>` : ""}
    <div class="tabs"><button class="${S.sigF === "all" ? "on" : ""}" onclick="S.sigF='all';paintSignals()">הכל</button><button class="${S.sigF === "live" ? "on" : ""}" onclick="S.sigF='live';paintSignals()">פעילים (${st.live})</button><button class="${S.sigF === "coin" ? "on" : ""}" onclick="S.sigF='coin';paintSignals()">המטבע בגרף</button></div>
    <div class="sigs">${L.length ? L.map(row).join("") : `<div class="empty">אין איתותים כאן כרגע.</div>`}</div>
    <div class="sub" style="margin-top:8px">R = כמה פעמים הסיכון. ‎+2.5R = הרווחת פי 2.5 ממה שסיכנת. ‎−1R = הפסדת את הסיכון. כל האיתותים לפי אותם כללים שהסוכן סוחר בהם.</div>`;
}

/* ---------- day-trade desk (the trader-entry / trader-exit / trader-risk skills, on crypto) ---------- */
const DST = { triggered: ["⚡ טריגר", "live"], waiting: ["⏳ מחכה", "flat"], forming: ["🧱 טווח נבנה", "flat"], expired: ["⌛ אין טריגר", "flat"], closed: ["🌙 הסשן נגמר", "flat"], nodata: ["— אין נתונים", "flat"] };
const DRES = { target: ["✓ יעד", "win"], stop: ["✗ סטופ", "loss"], flat: ["⏹ יצא בסוף הסשן", "flat"], live: ["● פתוח", "live"] };
async function loadDesk() {
  const c = S.coin || (S.st && S.st.focus) || "";
  try { PRO.desk = await api(`/api/desk?coin=${encodeURIComponent(c)}`); paintDesk(); if (S.view && (TFSEC[S.tf] || 3600) <= 3600) drawView(); } catch (e) {}
}
function paintDesk() {
  const D = PRO.desk; if (!D) { $("desk").innerHTML = `<h3>⏱️ שולחן דיי-טרייד</h3><div class="empty">טוען…</div>`; return; }
  const cur = S.coin || (S.st && S.st.focus), d = D.board.find(b => b.coin === cur) || D.board[0], c = D.cfg;
  const p = d.plan, g = d.risk;
  const res = p ? (DRES[p.result] || DRES.live) : null;
  const plan = p ? `<div class="dplan"><div class="h"><span class="tag ${p.side > 0 ? "l" : "s"}">${p.side > 0 ? "לונג" : "שורט"}</span><b>טריגר ${esc(p.t_hm)}</b>
      <span class="mut">נפח ×${p.vx}</span><span class="sp"></span>${res ? `<span class="st ${res[1]}">${res[0]} ${p.r_now != null ? sg(p.r_now, 1) + "R" : ""}</span>` : ""}</div>
      <div class="lv"><span>כניסה <b class="num">${px(p.entry)}</b></span><span>סטופ <b class="num">${px(p.sl)}</b></span><span>יעד <b class="num">${px(p.tp)}</b></span><span>סיכון ליחידה <b class="num">${px(p.risk)}</b></span></div>
      ${g ? `<div class="gate ${g.ok ? "pass" : "block"}"><b>${g.ok ? "PASS ✓" : "BLOCK ✗"}</b> מנהל הסיכונים · גודל ${g.qty.toPrecision(4)} (${usd(g.notional)}) · הפסד בסטופ ${usd(g.loss)} · סיכוי:סיכון ${g.rr.toFixed(2)} · היום ${g.trades}/${c.max_trades} עסקאות, ${usd(g.used)}/${usd(c.daily_loss)}
        ${g.why.map(w => `<div>• ${esc(w)}</div>`).join("")}${g.warn.map(w => `<div class="mut">⚠️ ${esc(w)}</div>`).join("")}</div>
        ${g.ok && d.status === "triggered" ? `<button class="go" onclick="deskOpen('${d.coin}')">פתח בדמו לפי התוכנית</button>` : ""}` : ""}</div>` : "";
  const row = b => { const s = DST[b.status] || DST.nodata, r = b.plan ? DRES[b.plan.result] : null;
    const dist = b.status === "waiting" ? Math.min(...[b.dist_up, b.dist_dn].filter(x => x != null)).toFixed(2) + "%" : "";
    return `<button class="drow ${b.coin === cur ? "cur" : ""}" onclick="pick('${b.coin}');setTF('5m')"><b>${b.coin}</b>
      ${b.plan ? `<span class="tag ${b.plan.side > 0 ? "l" : "s"}">${b.plan.side > 0 ? "▲" : "▼"} ${esc(b.plan.t_hm)}</span>` : ""}<span class="sp"></span>
      ${r ? `<span class="st ${r[1]}">${r[0]} ${b.plan.r_now != null ? sg(b.plan.r_now, 1) + "R" : ""}</span>` : `<span class="st ${s[1]}">${s[0]} ${dist}</span>`}</button>`; };
  const sel = (k, opts) => `<select data-k="${k}">${opts.map(([v, n]) => `<option value="${v}" ${String(c[k]) === String(v) ? "selected" : ""}>${n}</option>`).join("")}</select>`;
  const num = (k, step) => `<input data-k="${k}" type="number" inputmode="decimal" step="${step}" value="${c[k]}">`;
  $("desk").innerHTML = `<h3>⏱️ שולחן דיי-טרייד<span class="sp"></span><small>Entry Timer · Exit Planner · Risk Manager</small></h3>
    <div class="dsess">סשן: פתיחה <b>${esc(d.open_hm)}</b> · טווח עד <b>${esc(d.or_end_hm)}</b> · כניסות עד <b>${esc(d.win_end_hm)}</b> · יוצאים עד <b>${esc(d.flat_hm)}</b> (שעון ישראל)</div>
    <div class="decision ${d.status === "triggered" ? "go" : ""}"><b>${esc(d.coin)}</b> · ${esc(d.say || "")}${d.or_hi ? `<br><small>טווח הפתיחה: ${px(d.or_lo)} – ${px(d.or_hi)} · אמצע ${px(d.or_mid)}</small>` : ""}</div>
    ${plan}
    <div class="sub">כל המטבעות היום (לחיצה = גרף 5 דקות)</div><div class="dboard">${D.board.map(row).join("")}</div>
    <details class="dcfg"><summary>⚙️ הגדרות וחוקים</summary>
      <label>סשן ${sel("session", [["ny", "פתיחת ניו יורק (16:30)"], ["utc", "חצות UTC (02:00)"]])}</label>
      <label>סטאפ ${sel("setup", [["orb", "פריצת טווח פתיחה"], ["level", "שיא/שפל 20 יום"]])}</label>
      <label>סטופ ${sel("stop", [["or-mid", "אמצע הטווח"], ["or-far", "הצד הרחוק של הטווח"], ["atr", "1.5 ATR"]])}</label>
      <label>טווח פתיחה (דקות) ${num("or_min", 5)}</label><label>יעד (R) ${num("target_r", 0.5)}</label>
      <label>הפסד מקסימלי לעסקה ($) ${num("max_loss", 1)}</label><label>הפסד מקסימלי ליום ($) ${num("daily_loss", 5)}</label>
      <label>עסקאות ביום ${num("max_trades", 1)}</label><label>סיכוי:סיכון מינימלי ${num("rr_min", 0.1)}</label><label>נפח מינימלי (× ממוצע הטווח, 0 = כבוי) ${num("vol_x", 0.1)}</label>
      <button class="go" onclick="deskSave()">שמור</button></details>
    <div class="sub" style="margin-top:8px">רק נר 5 דקות <b>סגור</b> נחשב (פתיל לא נחשב), טריגר אחד ליום. PASS = בדיקת חוקים, לא המלצה. מסחר דמו בלבד.</div>`;
}
async function deskSave() {
  const body = {}; document.querySelectorAll("#desk [data-k]").forEach(el => body[el.dataset.k] = el.value);
  try { await api("/api/desk/cfg", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); } catch (e) { alert(e.message); }
  loadDesk();
}
async function deskOpen(coin) {
  if (!confirm(`לפתוח עסקת דמו ב-${coin} לפי התוכנית?`)) return;
  try { await api(`/api/desk/open/${coin}`, { method: "POST" }); } catch (e) { alert(e.message); }
  refresh(); loadDesk(); loadView(true);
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
    const sl = document.querySelector("#signals .sigs"); if (S.sig && (!sl || sl.scrollTop === 0)) paintSignals();
    await loadView(false);
  } catch (e) { $("cwhy").textContent = "אין חיבור לשרת: " + e.message; }
}
async function pick(coin) {
  S.coin = coin;
  if (S.sigF === "coin") paintSignals();
  if (PRO.desk) paintDesk(); setTimeout(loadDesk, 50);
  window.scrollTo({ top: 0, behavior: "smooth" });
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

document.getElementById("mode").addEventListener("click", e => { const b = e.target.closest("button"); if (b) setMode(b.dataset.m); });

applyTheme(); buildChart(); paintSignals(); refresh().then(() => setMode(S.mode)); loadSignals();
setInterval(loadSignals, 60000);
paintDesk(); loadDesk(); setInterval(loadDesk, 30000);
setInterval(refresh, 15000);
setInterval(() => loadView(true), 60000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});


/* ---------- 🧪 simulation lab (lab.json, built offline by coinpilot/lab.py) ---------- */
function labHist(h, mark, unit = "R") {
  const c = h.counts, e = h.edges, mx = Math.max(...c, 1), W = 300, H = 70;
  const lo = Math.min(e[0], mark ?? e[0]), hi = Math.max(e[e.length - 1], mark ?? e[0]), pad = (hi - lo) * .02;
  const x = v => Math.max(1, Math.min(W - 1, (v - lo + pad) / (hi - lo + 2 * pad) * W));
  let bars = c.map((n, i) => { const mid = (e[i] + e[i + 1]) / 2, hh = n / mx * (H - 4), x0 = x(e[i]), x1 = x(e[i + 1]);
    return `<rect x="${(x0 + .6).toFixed(1)}" y="${(H - hh).toFixed(1)}" width="${Math.max(.5, x1 - x0 - 1.2).toFixed(1)}" height="${hh.toFixed(1)}" rx="1.5" fill="${mid >= 0 ? "var(--up)" : "var(--dn)"}" opacity=".55"/>`; }).join("");
  const z = lo < 0 && hi > 0 ? `<line x1="${x(0)}" x2="${x(0)}" y1="0" y2="${H}" stroke="var(--mut)" stroke-dasharray="2 3"/>` : "";
  const m = mark == null ? "" : `<line x1="${x(mark)}" x2="${x(mark)}" y1="0" y2="${H}" stroke="var(--acc)" stroke-width="2.5"/>`;
  return `<svg class="lhist" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="התפלגות">${bars}${z}${m}</svg>
    <div class="lax"><span>${sg(lo, 0)}${unit}</span><span>${sg(hi, 0)}${unit}</span></div>`;
}
function labTest(icon, title, ok, line, body) {
  return `<div class="ltest ${ok === true ? "pass" : ok === false ? "fail" : "warn"}"><div class="lth"><b>${icon} ${title}</b><span class="lv">${ok === true ? "✓ עבר" : ok === false ? "✗ נכשל" : "⚠️ גבולי"}</span></div>
    <div class="ll">${line}</div>${body || ""}</div>`;
}
async function loadLab() {
  let L; try { L = await (await fetch("/static/lab.json?v=" + Math.floor(Date.now() / 3.6e6))).json(); } catch (e) { $("lab").innerHTML = ""; return; }
  const r = L.real, mc = L.mc, mk = L.monkey, w = L.worlds, c2 = L.costs.find(x => x.x === 2), c3 = L.costs.find(x => x.x === 3), q = L.q90;
  const d = t => new Date(t * 1000).toLocaleDateString("he-IL", { day: "numeric", month: "short" });
  const tests = [
    labTest("🎲", "מזל או שיטה?", mc.p_profit >= 95,
      `ערבבתי את ${r.n.toLocaleString()} העסקאות האמיתיות של השנה ל-${mc.n.toLocaleString()} שנים מדומות. <b>${mc.p_profit}%</b> מהן הסתיימו ברווח. שנה גרועה (5%): <b>${sg(mc.p5, 0)}R</b> · רגילה: <b>${sg(mc.p50, 0)}R</b>.${r.dd > mc.dd95 ? ` <br>⚠️ הירידה האמיתית השנה (<b>${r.dd}R</b>) הייתה עמוקה מ-95% מהשנים המעורבבות (${mc.dd95}R) — ההפסדים שלו מגיעים ברצף, לא מפוזרים.` : ""}`,
      labHist(mc.hist, r.sum)),
    labTest("🐒", `${mk.n.toLocaleString()} בוטים אקראיים`, mk.beat >= 95,
      `אותם מטבעות, אותו סטופ/יעד, אותו מספר כניסות — רק הכניסה אקראית. הבוט שלנו (<b>${sg(r.sum, 0)}R</b>) ניצח <b>${mk.beat}%</b> מהם.
       בוט שבוחר כיוון באקראי: חציון <b>${sg(mk.med_random, 0)}R</b> · בוט שרק הולך עם המגמה היומית: <b>${sg(mk.med_trend, 0)}R</b>.`,
      labHist(mk.hist, r.sum)),
    labTest("🌍", `${w.n} שווקים מדומים`, w.p_profit >= 70 ? true : w.p_profit >= 45 ? null : false,
      `חתכתי את השוק האמיתי לבלוקים של 3 ימים וערבבתי — אותן תנודות, בלי המגמות הארוכות שהיו השנה. רווח ב-<b>${w.p_profit}%</b> מהעולמות · חציון <b>${sg(w.p50, 0)}R</b>.`,
      labHist(w.hist, r.sum)),
    labTest("💸", "עמלות גבוהות יותר", c2.sum > 0 ? true : c2.sum > -20 ? null : false,
      `עמלות רגילות: <b>${sg(r.sum, 0)}R</b> · כפול: <b>${sg(c2.sum, 0)}R</b> · פי 3: <b>${sg(c3.sum, 0)}R</b>.`),
    labTest("📅", "התקופה הכי גרועה", q.p_pos >= 75 ? true : null,
      `90 הימים הגרועים בשנה (מ-${d(q.worst_t)}): <b>${sg(q.worst, 0)}R</b>. הכי טובים: <b>${sg(q.best, 0)}R</b>. ${q.p_pos}% מחלונות ה-90 יום היו ברווח.`),
  ];
  const pass = tests.filter(t => t.includes("ltest pass")).length;
  let cmp = "";
  if (L.before) {
    const B = L.before, c2b = B.costs.find(x => x.x === 2), row = (k, b, a, good) => `<tr><td>${k}</td><td class="num">${b}</td><td class="num ${good ? "up" : ""}"><b>${a}</b></td></tr>`;
    cmp = `<div class="lcmp"><b>🔧 מה שינינו: ${esc(L.change || "")}</b>
      <table><tr><th></th><th>לפני</th><th>אחרי</th></tr>
      ${row("רווח בשנה", sg(B.real.sum, 0) + "R", sg(r.sum, 0) + "R", r.sum > B.real.sum)}
      ${row("ירידה מקסימלית", B.real.dd + "R", r.dd + "R", r.dd < B.real.dd)}
      ${row("עסקאות", B.real.n, r.n, false)}
      ${row("עם עמלות כפולות", sg(c2b.sum, 0) + "R", sg(c2.sum, 0) + "R", c2.sum > c2b.sum)}
      ${row("שווקים מדומים ברווח", B.worlds.p_profit + "%", w.p_profit + "%", w.p_profit > B.worlds.p_profit)}
      ${row("שנים מעורבבות ברווח", B.mc.p_profit + "%", mc.p_profit + "%", mc.p_profit > B.mc.p_profit)}</table>
      <div class="mut small2">השינוי נבחר על השנה הקודמת (2024-25) ואושר על השנה האחרונה שהוא לא ראה.</div></div>`;
  }
  $("lab").innerHTML = `<h3>🧪 מעבדת סימולציה<span class="sp"></span><small>${L.days} ימים · ${L.coins.length} מטבעות · נבדק ${ago(L.t)}</small></h3>
    <p class="lsum">הבוט נבדק מול אלפי שנים, בוטים ושווקים מדומים לפני שסומכים עליו. <b>${pass}/${tests.length}</b> בדיקות עברו.
    <span class="mut">הקו הכחול בכל גרף = התוצאה האמיתית של הבוט.</span></p>${cmp}${tests.join("")}
    <div class="note">R = כמה פעמים הסיכון. בסיכון של 2% מהתיק, 1R ≈ $20 על $1,000. סימולציה היא לא הבטחה — היא מראה איפה הבוט חזק ואיפה הוא שביר.</div>`;
}
loadLab();
