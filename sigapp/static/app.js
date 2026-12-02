"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = { tab: "live", market: "", style: "", chartSig: null, chart: null, status: null };
async function api(p, opt) { const r = await fetch(p, Object.assign({ headers: { "content-type": "application/json" } }, opt)); if (!r.ok) throw new Error(r.status); return r.json(); }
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
      <span class="chip">${MKT[s.market]}</span> <span class="chip">${esc(s.style_he)} · ${esc(s.tf)}</span></div>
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
    <div class="ctx"><span>סיכון <b class="num">${usd(z.risk_usd)}</b> · עסקה <span class="num">${usd(z.notional)}</span>${s.market === "futures" ? ` · מרווח <span class="num">${usd(z.margin)}</span>` : ""}</span>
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

async function renderLive() {
  const [sig, st] = await Promise.all([api("/api/signals" + qs("active")), api("/api/status")]);
  const specs = st.specs.filter(s => s.on && s.verdict !== "fail");
  return `${filters()}
    ${sig.length ? sig.map(sigCard).join("") : `<div class="empty">אין כרגע איתותים פעילים${S.market || S.style ? " בסינון הזה" : ""}.<br>
      <span class="small">המערכת סורקת <b>${(st.universe.futures || 0) + (st.universe.spot || 0)}</b> צמדים בכל סגירת נר. איתות נוצר רק כשכל תנאי האסטרטגיה מתקיימים.</span></div>`}
    <h2>מה נסרק עכשיו</h2>${specs.map(s => `<div class="card small"><div class="row"><b>${esc(s.style_he)} · ${esc(s.tf)}</b>
      <span class="chip ${s.verdict === "pass" ? "pass" : "warn"}">${s.verdict === "pass" ? "עברה בדיקות" : "גבולית"}</span></div>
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

async function renderChart() {
  const act = await api("/api/signals?status=all&limit=60");
  if (!S.chartSig && act.length) S.chartSig = act[0].id;
  const s = act.find(x => x.id === S.chartSig);
  setTimeout(() => drawChart(s), 0);
  return `<div class="chips">${act.slice(0, 30).map(x => `<button class="${x.id === S.chartSig ? "on" : ""}" onclick="S.chartSig=${x.id};render()">
    ${esc(x.symbol.replace(/USDT$/, ""))} ${x.side > 0 ? "▲" : "▼"} ${x.status === "active" ? "" : RES[x.status].split(" ")[0]}</button>`).join("")}</div>
    ${s ? `<div class="small" style="margin-bottom:6px"><b>${esc(s.symbol)}</b> · ${MKT[s.market]} · ${esc(s.style_he)} ${esc(s.tf)}</div>` : '<div class="empty">אין עדיין איתותים להצגה.</div>'}
    <div id="chart"></div>
    <div class="legend"><span><i style="background:#93c5fd"></i>כניסה</span><span><i style="background:#ef4444"></i>סטופ</span><span><i style="background:#22c55e"></i>יעד</span></div>`;
}
async function drawChart(s) {
  const el = $("#chart"); if (!el || !s || !window.LightweightCharts) return;
  const tf = s.tf === "4h" ? "1h" : s.tf === "1h" ? "15min" : "5min";
  const data = await api(`/api/candles?symbol=${s.symbol}&market=${s.market}&tf=${tf}`);
  el.innerHTML = "";
  const ch = LightweightCharts.createChart(el, { layout: { background: { color: "#0b0f17" }, textColor: "#8a98ad" },
    grid: { vertLines: { color: "#1a2333" }, horzLines: { color: "#1a2333" } }, timeScale: { timeVisible: true }, rightPriceScale: { borderColor: "#243044" } });
  const cs = ch.addCandlestickSeries({ upColor: "#22c55e", downColor: "#ef4444", borderVisible: false, wickUpColor: "#22c55e", wickDownColor: "#ef4444" });
  cs.setData(data);
  const line = (p, c, t) => cs.createPriceLine({ price: p, color: c, lineWidth: 2, lineStyle: 2, axisLabelVisible: true, title: t });
  line(s.entry, "#93c5fd", "כניסה"); line(s.sl, "#ef4444", "סטופ"); line(s.tp, "#22c55e", "יעד");
  cs.setMarkers([{ time: Math.floor(s.ts / 3600) * 3600 > data[data.length - 1].time ? data[data.length - 1].time : data.reduce((a, d) => d.time <= s.ts ? d.time : a, data[0].time),
    position: s.side > 0 ? "belowBar" : "aboveBar", color: s.side > 0 ? "#22c55e" : "#ef4444", shape: s.side > 0 ? "arrowUp" : "arrowDown", text: "איתות" }]);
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
  const st = await api("/api/status"); const s = st.settings;
  return `<div class="card"><b>גודל עסקה</b><div class="tiny muted" style="margin:4px 0 10px">כל איתות מחשב כמה לשים כך שבסטופ תפסיד רק את אחוז הסיכון.</div>
    <label class="small">סכום החשבון ($)</label><input id="acc" type="number" inputmode="decimal" value="${s.account}">
    <label class="small" style="display:block;margin-top:8px">סיכון לכל איתות (%)</label><input id="risk" type="number" step="0.1" inputmode="decimal" value="${s.risk}">
    <label class="small" style="display:block;margin-top:8px">מינוף מקסימלי בפיוצ'רס</label><input id="lev" type="number" inputmode="numeric" value="${s.lev}">
    <div class="btns"><button class="btn" onclick="saveSettings()">שמור</button></div></div>
    <h2>אסטרטגיות ותוצאות הבדיקות</h2>
    ${st.specs.map(x => `<div class="card small"><div class="row"><b>${esc(x.style_he)} · ${esc(x.tf)} · ${esc(x.strategy)}</b>
      <span class="chip ${x.verdict === "pass" ? "pass" : x.verdict === "marginal" ? "warn" : "fail"}">${{ pass: "עברה", marginal: "גבולית", fail: "נכשלה" }[x.verdict]}</span></div>
      <div class="tiny muted" style="margin-top:4px">${esc(x.desc || "")}</div>
      ${x.bench && x.bench.oos_avg_r != null ? `<div class="tiny" style="margin-top:4px">בדיקה על ${x.bench.coins} מטבעות, חצי שנה אחרונה: ${x.bench.trades} עסקאות · ממוצע <span class="num ${cls(x.bench.oos_avg_r)}">${x.bench.oos_avg_r}R</span> · רווחי ב-${x.bench.pct_coins_profit}% מהמטבעות</div>` : ""}
      ${x.verdict !== "fail" ? `<div class="btns"><button class="btn ${x.on ? "ghost" : "green"}" onclick="toggleSpec('${x.id}',${x.on})">${x.on ? "כבה" : "הפעל"}</button></div>` : '<div class="tiny muted" style="margin-top:6px">לא מפיקה איתותים: הפסידה בבדיקות.</div>'}</div>`).join("")}
    <div class="card tiny muted">צמדים שנסרקים: ${st.universe.futures || 0} פיוצ'רס, ${st.universe.spot || 0} ספוט (נזילים בלבד, בלי מניות/סחורות/מטבעות יציבים).
    ${st.errors.length ? "<br>שגיאות אחרונות: " + st.errors.map(esc).join(" · ") : ""}</div>`;
}
async function saveSettings() { await api("/api/settings", { method: "POST", body: JSON.stringify({ account: +$("#acc").value, risk: +$("#risk").value, lev: +$("#lev").value }) }); render(); }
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
      <a class="btn" style="display:block;text-align:center;text-decoration:none;margin-top:8px" href="${bybitUrl(s)}" target="_blank" rel="noopener">פתח ב-Bybit ↗</a></div>
    <div class="card tiny muted">נוצר ${when(s.ts)} מנר ${esc(s.bar_time)} · אסטרטגיה ${esc(s.strategy)}${c.oi ? ` · OI <span class="num">${usd(c.oi)}</span>` : ""}
      · נפח 24ש׳ <span class="num">${usd(c.turnover)}</span></div>
    <div class="btns"><button class="btn ghost" onclick="S.chartSig=${id};closeSheet();setTab('chart')">הצג בגרף</button></div>`;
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
  const f = { live: renderLive, journal: renderJournal, chart: renderChart, market: renderMarket, settings: renderSettings }[S.tab];
  try { $("#view").innerHTML = await f(); } catch (e) { $("#view").innerHTML = `<div class="empty">שגיאה בטעינה (${esc(e.message)}). מנסה שוב…</div>`; }
}
function setTab(t) { S.tab = t; document.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === t)); render(); }
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => setTab(b.dataset.tab));
header(); render();
setInterval(header, 15000);
setInterval(() => { if (["live"].includes(S.tab) && $("#sheet").classList.contains("hidden")) render(); }, 30000);
