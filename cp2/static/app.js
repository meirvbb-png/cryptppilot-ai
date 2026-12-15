/* CoinPilot 2 — one file, no framework. Everything is demo: nothing here touches a real exchange account. */
"use strict";
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => [...(el || document).querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fp = p => { p = +p; if (!isFinite(p)) return "—"; const a = Math.abs(p); return p.toLocaleString("en-US", { maximumFractionDigits: a >= 1000 ? 1 : a >= 1 ? 3 : a >= 0.01 ? 5 : 8 }); };
const usd = v => (v < 0 ? "-$" : "$") + Math.abs(+v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = v => (v > 0 ? "+" : "") + (+v).toFixed(2) + "%";
const cls = v => v > 0 ? "up" : v < 0 ? "dn" : "";
const SIDE = s => s > 0 ? "לונג" : "שורט";
const FEE = 0.00055 + 0.0002;
const BOOKN = { swing: "בוט סווינג", quick: "בוט מהיר (ניסוי)", me: "התיק שלי" };

const S = { tab: "home", scanF: "best", bookT: "me", home: null, chat: [], chart: null, coin: "BTC", tf: "1h", lines: [] };

function askCode() {
  return new Promise((resolve) => {
    const el = document.createElement("div");
    el.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.72);display:flex;align-items:center;justify-content:center;z-index:80;padding:16px";
    el.innerHTML = `<form class="card" style="width:min(360px,100%)"><h2>קוד גישה</h2><p class="sub">הקוד נשמר בעוגייה. הוא לא נכנס לכתובת.</p><input id="code" autocomplete="current-password" style="width:100%;margin:8px 0"><button class="btn pri" type="submit">כניסה</button></form>`;
    document.body.appendChild(el);
    const input = el.querySelector("#code");
    input.focus();
    el.querySelector("form").onsubmit = (e) => { e.preventDefault(); const v = input.value.trim(); el.remove(); resolve(v); };
  });
}
async function api(path, opt, retry) {
  const r = await fetch("/api" + path, Object.assign({ credentials: "same-origin" }, opt || {}));
  if (r.status === 401 && !retry) {
    const code = await askCode();
    const lr = await fetch("/api/login", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: code }) });
    if (!lr.ok) { toast("קוד שגוי"); throw new Error("צריך קוד גישה"); }
    return api(path, opt, true);
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ("שגיאה " + r.status));
  return j;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
function toast(t) { const el = $("#toast"); el.textContent = t; el.hidden = false; clearTimeout(toast.h); toast.h = setTimeout(() => el.hidden = true, 3200); }

/* ── tabs ─────────────────────────────────────────────────────────────────────────── */
function go(t) {
  S.tab = t;
  $$(".tabs button").forEach(b => b.classList.toggle("on", b.dataset.t === t));
  $$(".tab").forEach(s => s.classList.toggle("on", s.id === "t-" + t));
  ({ home: loadHome, scan: loadScan, chart: loadChart, methods: loadMethods, book: loadBook })[t]();
  window.scrollTo(0, 0);
}
$$(".tabs button").forEach(b => b.onclick = () => go(b.dataset.t));

/* ── sheet ────────────────────────────────────────────────────────────────────────── */
function sheet(html) { const s = $("#sheet"); $(".sh-body", s).innerHTML = html; s.hidden = false; return $(".sh-body", s); }
function unsheet() { $("#sheet").hidden = true; }
$("#sheet .sh-bg").onclick = unsheet;

/* ── home ─────────────────────────────────────────────────────────────────────────── */
async function loadHome() {
  const el = $("#t-home");
  if (!S.home) el.innerHTML = `<div class="empty">טוען…</div>`;
  try { S.home = await api("/home"); } catch (e) { el.innerHTML = `<div class="card">${esc(e.message)}</div>`; return; }
  const h = S.home, b = h.brief || {};
  setUnread(h.unread);
  const bk = h.books.map(a => {
    const bot = a.book !== "me";
    return `<div class="bk" data-b="${a.book}"><div class="n">${esc(a.name)}</div><div class="e mono">${usd(a.equity)}</div>
      <div class="r ${cls(a.ret)}">${pct(a.ret)}</div>
      <div class="t"><span>${a.open} פתוחות</span>${bot ? `<button class="sw ${h.bots[a.book] ? "on" : ""}" data-bot="${a.book}" aria-label="הפעלה"></button>` : ""}</div></div>`;
  }).join("");
  el.innerHTML = `
  <h2>שלום 👋</h2>
  <div class="books">${bk}</div>
  <div class="card agent">
    <div class="row"><h3 class="sp">🤖 הסוכן</h3><span class="sub">${b.ts ? "עודכן " + ago(b.ts) : ""}</span></div>
    <div class="lines">${(b.lines || []).map(l => `<p>${esc(l)}</p>`).join("")}</div>
    ${(b.warnings || []).map(w => `<p class="warn">⚠️ ${esc(w)}</p>`).join("")}
    ${b.setups && b.setups.length ? `<div class="sub" style="margin-top:8px">שווה להסתכל:</div><div class="chips">${b.setups.map(s => `<button class="chip" data-coin="${s.coin}">${s.coin} · ${esc(s.verdict)}</button>`).join("")}</div>` : ""}
    <div class="chat">
      <div class="msgs" id="msgs">${S.chat.map(m => `<div class="msg ${m.role === "user" ? "u" : "a"}">${esc(m.content)}</div>`).join("")}</div>
      <div class="chips" id="sugg">${["מה כדאי עכשיו?", "מה עם ביטקוין?", "איך התיקים שלי?", "למה לא להיכנס ל-" + ((b.setups || [])[0]?.coin || "SOL") + "?"].map(q => `<button class="chip">${esc(q)}</button>`).join("")}</div>
      <form class="ask" id="ask"><input id="q" placeholder="שאל את הסוכן…" autocomplete="off"><button class="btn pri">שלח</button></form>
      ${h.ai ? "" : `<div class="sub" style="margin-top:6px">הסוכן עונה לפי הכללים (אין מפתח AI מוגדר).</div>`}
    </div>
  </div>
  <div class="card"><div class="row"><h3 class="sp">עקומת הון</h3></div>${curveSvg(h.curves)}<div class="sub">🟢 שלי · 🔵 סווינג · 🟠 מהיר</div></div>`;
  $$(".bk", el).forEach(d => d.onclick = e => { if (e.target.dataset.bot) return; S.bookT = d.dataset.b; go("book"); });
  $$("[data-bot]", el).forEach(t => t.onclick = async e => {
    e.stopPropagation(); const on = !t.classList.contains("on");
    await post(`/bot/${t.dataset.bot}?on=${on ? 1 : 0}`); t.classList.toggle("on", on); toast(BOOKN[t.dataset.bot] + (on ? " פועל" : " מושהה"));
  });
  $$("[data-coin]", el).forEach(c => c.onclick = () => coinSheet(c.dataset.coin));
  $$("#sugg .chip", el).forEach(c => c.onclick = () => ask(c.textContent));
  $("#ask").onsubmit = e => { e.preventDefault(); const q = $("#q").value.trim(); if (q) ask(q); };
  const m = $("#msgs"); m.scrollTop = m.scrollHeight;
}
async function ask(q) {
  S.chat.push({ role: "user", content: q });
  const m = $("#msgs");
  m.insertAdjacentHTML("beforeend", `<div class="msg u">${esc(q)}</div><div class="msg a" id="typing">חושב…</div>`);
  m.scrollTop = m.scrollHeight; $("#q").value = "";
  try {
    const r = await post("/agent/ask", { q, hist: S.chat.slice(-7, -1) });
    S.chat.push({ role: "assistant", content: r.answer });
    $("#typing").outerHTML = `<div class="msg a">${esc(r.answer)}</div>`;
    if (r.coins && r.coins.length) m.insertAdjacentHTML("beforeend", `<div class="chips">${r.coins.map(c => `<button class="chip" data-coin="${c}">פתח ${c}</button>`).join("")}</div>`);
    $$("[data-coin]", m).forEach(c => c.onclick = () => coinSheet(c.dataset.coin));
  } catch (e) { $("#typing").textContent = "לא הצלחתי לענות: " + e.message; }
  m.scrollTop = m.scrollHeight;
}
function curveSvg(curves) {
  const col = { me: "var(--up)", swing: "var(--acc)", quick: "var(--warn)" };
  if (Object.values(curves).every(c => c.length <= 2)) return `<div class="empty">העקומה תופיע אחרי העסקה הסגורה הראשונה</div>`;
  const all = Object.values(curves).flat(); if (all.length < 2) return `<div class="empty">אין עדיין עסקאות סגורות</div>`;
  const t0 = Math.min(...all.map(p => p[0])), t1 = Math.max(...all.map(p => p[0])) || t0 + 1;
  const v0 = Math.min(...all.map(p => p[1])), v1 = Math.max(...all.map(p => p[1]));
  const pad = (v1 - v0) * 0.1 || 10, lo = v0 - pad, hi = v1 + pad;
  const X = t => 4 + 292 * (t - t0) / ((t1 - t0) || 1), Y = v => 104 - 98 * (v - lo) / (hi - lo);
  return `<svg class="curve" viewBox="0 0 300 110" preserveAspectRatio="none">${Object.entries(curves).map(([k, pts]) =>
    `<polyline fill="none" stroke="${col[k]}" stroke-width="2" vector-effect="non-scaling-stroke" points="${pts.map(p => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" ")}"/>`).join("")}</svg>`;
}
function ago(ts) { const s = Date.now() / 1000 - ts; return s < 90 ? "עכשיו" : s < 3600 ? `לפני ${Math.round(s / 60)} דק'` : `לפני ${Math.round(s / 3600)} שע'`; }

/* ── scanner ──────────────────────────────────────────────────────────────────────── */
async function loadScan() {
  const el = $("#t-scan");
  el.innerHTML = `<h2>סורק השוק</h2>
  <div class="seg" id="sf">${[["best", "מה כדאי"], ["up", "עולים"], ["down", "יורדים"], ["volume", "נפח"]].map(([k, t]) => `<button data-f="${k}" class="${S.scanF === k ? "on" : ""}">${t}</button>`).join("")}</div>
  <div class="card list" id="sl"><div class="empty">סורק…</div></div>
  <p class="sub">"לונג/שורט" ירוק = הכלל של הבוט המהיר נדלק (ניסוי, לא מוכח). "לא כדאי" = כבר זז חזק או נגד המגמה. הקש על מטבע לתוכנית מסחר.</p>`;
  $$("#sf button").forEach(b => b.onclick = () => { S.scanF = b.dataset.f; loadScan(); });
  try {
    const d = await api("/scanner?f=" + S.scanF);
    const L = $("#sl");
    if (!d.rows.length) { L.innerHTML = `<div class="empty">הסורק עדיין אוסף נתונים — עוד דקה</div>`; return; }
    L.innerHTML = `<div class="sub" style="padding-bottom:6px">${d.total} מטבעות · ${d.breadth}% עולים · עודכן ${ago(d.ts)}</div>` + d.rows.map(r => `
      <div class="it" data-coin="${r.coin}">
        <div class="c">${r.coin}${r.universe ? "" : `<div class="sub" style="font-size:10px;font-weight:400">מחוץ ל-30</div>`}</div>
        <div class="sp" style="min-width:0">${r.verdict ? `<span class="pill ${r.tag}">${esc(r.verdict)}</span>` : `<span class="sub">נפח ${(r.turnover / 1e6).toFixed(0)}M$</span>`}
          ${r.why && r.why.length ? `<div class="w">${esc(r.why[0])}</div>` : ""}</div>
        <div class="p mono"><b>${fp(r.price)}</b><small class="${cls(r.chg24)}">${pct(r.chg24)}</small></div>
      </div>`).join("");
    $$("[data-coin]", L).forEach(c => c.onclick = () => coinSheet(c.dataset.coin));
  } catch (e) { $("#sl").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

/* ── coin sheet: verdict + plan + one-tap demo trade ─────────────────────────────── */
async function coinSheet(coin) {
  const b = sheet(`<div class="empty">טוען ${esc(coin)}…</div>`);
  let d; try { d = await api("/coin/" + coin); } catch (e) { b.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  const p = d.plan, sw = d.rider;
  b.innerHTML = `
   <div class="row"><h3 class="sp" style="font-size:22px;margin:0">${d.coin}</h3><span class="pill ${d.tag}">${esc(d.verdict)}</span></div>
   <div class="row mono" style="margin-top:4px"><b style="font-size:18px">${fp(d.live || d.close)}</b><span class="${cls(d.chg24)}">${pct(d.chg24)} ב-24ש'</span></div>
   <ul class="why">${d.why.map(w => `<li>${esc(w)}</li>`).join("")}</ul>
   <div class="kv"><div><small>RSI (שעה)</small><b>${d.rsi}</b></div><div><small>נפח מול הרגיל</small><b>x${d.vol_x}</b></div><div><small>מגמה יומית</small><b class="${cls(d.dtrend)}">${d.dtrend > 0 ? "עולה" : d.dtrend < 0 ? "יורדת" : "—"}</b></div></div>
   ${sw ? `<div class="sub">שיטת הסווינג: ${sw.side ? `<b class="${cls(sw.side)}">איתות ${SIDE(sw.side)} פעיל היום</b>` : sw.trend > 0 ? `עוד ${sw.dist_hi}% לפריצת שיא 30 יום` : `עוד ${sw.dist_lo}% לשבירת שפל 30 יום`}</div>` : ""}
   <h3 style="margin-top:14px">עסקה מהירה (1:2 / 1:3)</h3>
   ${ticketHtml(d.coin, p)}
   <button class="btn" style="width:100%;margin-top:8px" id="toChart">📈 פתח בגרף</button>`;
  bindTicket(b, d.coin, p, d.live || d.close);
  $("#toChart", b).onclick = () => { unsheet(); S.coin = d.coin; go("chart"); };
}

function ticketHtml(coin, p) {
  return `<div class="tk">
    <div class="seg tk-side"><button data-s="1" class="${p.side > 0 ? "on" : ""}">לונג ⬆</button><button data-s="-1" class="${p.side < 0 ? "on" : ""}">שורט ⬇</button></div>
    <div class="two"><div><label>סטופ</label><input class="tk-sl mono" inputmode="decimal" value="${fp(p.sl)}"></div>
    <div><label>יעד</label><input class="tk-tp mono" inputmode="decimal" value="${fp(p.tp2)}"></div></div>
    <label>יחס סיכון/סיכוי</label>
    <div class="opts tk-rr">${[[1.5, "1:1.5"], [2, "1:2"], [3, "1:3"], [0, "בלי יעד"]].map(([v, t]) => `<button data-rr="${v}" class="${v === 2 ? "on" : ""}">${t}</button>`).join("")}</div>
    <div class="two"><div><label>סיכון לעסקה (% מהתיק)</label><select class="tk-risk">${[0.5, 1, 2, 3, 5].map(v => `<option ${v === 1 ? "selected" : ""} value="${v}">${v}%</option>`).join("")}</select></div>
    <div><label>מינוף</label><select class="tk-lev">${[1, 2, 3, 5, 10, 15, 20, 25].map(v => `<option value="${v}" ${v === p.lev ? "selected" : ""}>x${v}${v > p.lev_max ? " ⚠️" : ""}</option>`).join("")}</select></div></div>
    <div class="sum tk-sum"></div>
    <button class="btn buy tk-go" style="width:100%">פתח עסקת דמו</button>
  </div>`;
}

function bindTicket(root, coin, p, px) {
  const st = { side: p.side, rr: 2 };
  const r0 = Math.abs(p.entry - p.sl);
  const num = s => parseFloat(String(s).replace(/,/g, ""));
  const slI = $(".tk-sl", root), tpI = $(".tk-tp", root);
  const setRR = () => { const sl = num(slI.value), r = Math.abs(px - sl); tpI.value = st.rr ? fp(px + st.side * st.rr * r) : ""; };
  const calc = () => {
    const sl = num(slI.value), tp = num(tpI.value), risk = +$(".tk-risk", root).value, lev = +$(".tk-lev", root).value;
    const eq = (S.home?.books || []).find(b => b.book === "me")?.equity || 1000;
    const dist = st.side * (px - sl), ok = dist > 0;
    const qty = ok ? eq * risk / 100 / (dist + FEE * 2 * px) : 0, notional = qty * px, margin = notional / lev;
    const liq = px * (1 - st.side * (1 / lev - 0.005));
    const liqBad = st.side * (sl - liq) <= 0;
    const rr = tp && ok ? (st.side * (tp - px) / dist) : 0;
    const go = $(".tk-go", root);
    go.className = "btn tk-go " + (st.side > 0 ? "buy" : "sell"); go.textContent = `פתח ${SIDE(st.side)} דמו על ${coin}`;
    go.disabled = !ok || liqBad;
    $(".tk-sum", root).innerHTML = !ok ? `<div class="dn">הסטופ צריך להיות ${st.side > 0 ? "מתחת" : "מעל"} למחיר</div>` : `
      <div><span>סכום אם הסטופ נפגע</span><b class="dn mono">-${usd(eq * risk / 100).slice(1)}</b></div>
      ${rr ? `<div><span>רווח ביעד (בערך)</span><b class="up mono">+${usd(qty * st.side * (tp - px)).slice(1)} · 1:${rr.toFixed(1)}</b></div>` : ""}
      <div><span>גודל פוזיציה</span><b class="mono">${usd(notional)}</b></div>
      <div><span>מרג'ין (כסף נעול)</span><b class="mono">${usd(margin)}</b></div>
      <div><span>מחיר חיסול משוער</span><b class="mono ${liqBad ? "dn" : ""}">${fp(liq)}</b></div>
      ${liqBad ? `<div class="dn">המינוף גבוה מדי: החיסול קורה לפני הסטופ</div>` : ""}
      <div class="sub" style="display:block;margin-top:4px">${Math.abs(100 * dist / px).toFixed(2)}% עד הסטופ. המינוף לא משנה כמה אתה מסכן — רק כמה כסף ננעל.</div>`;
  };
  $$(".tk-side button", root).forEach(b => b.onclick = () => {
    st.side = +b.dataset.s; $$(".tk-side button", root).forEach(x => x.classList.toggle("on", x === b));
    slI.value = fp(px - st.side * r0); setRR(); calc();
  });
  $$(".tk-rr button", root).forEach(b => b.onclick = () => { st.rr = +b.dataset.rr; $$(".tk-rr button", root).forEach(x => x.classList.toggle("on", x === b)); setRR(); calc(); });
  [slI, tpI, $(".tk-risk", root), $(".tk-lev", root)].forEach(i => i.oninput = i.onchange = () => { if (i === slI) setRR(); calc(); });
  $(".tk-go", root).onclick = async () => {
    const btn = $(".tk-go", root); btn.disabled = true;
    try {
      await post("/trade", { coin, side: st.side, sl: num(slI.value), tp: num(tpI.value) || null, risk: +$(".tk-risk", root).value, lev: +$(".tk-lev", root).value });
      toast(`✅ נפתח ${SIDE(st.side)} ${coin} בתיק שלך (דמו)`); unsheet(); S.home = null; if (S.tab === "chart") drawLines(); if (S.tab === "book") loadBook();
    } catch (e) { toast("❌ " + e.message); btn.disabled = false; }
  };
  setRR(); calc();
}

/* ── chart ────────────────────────────────────────────────────────────────────────── */
async function loadChart() {
  const el = $("#t-chart");
  if (!$("#chart")) {
    el.innerHTML = `<h2>גרף</h2>
    <div class="row"><form class="cin" id="cf"><input id="ci" value="${S.coin}" maxlength="12"><button class="btn sm">הצג</button></form><span class="sp"></span><b id="cpx" class="mono"></b></div>
    <div class="tfs" id="tfs">${["5m", "15m", "1h", "4h", "1D", "1W"].map(t => `<button data-tf="${t}" class="${t === S.tf ? "on" : ""}">${t}</button>`).join("")}</div>
    <div class="card" style="padding:6px"><div id="chart"></div></div>
    <div class="card" id="ctk"></div>`;
    $("#cf").onsubmit = e => { e.preventDefault(); S.coin = $("#ci").value.trim().toUpperCase() || "BTC"; drawChart(); };
    $$("#tfs button").forEach(b => b.onclick = () => { S.tf = b.dataset.tf; $$("#tfs button").forEach(x => x.classList.toggle("on", x === b)); drawChart(); });
  }
  $("#ci").value = S.coin; drawChart();
}
async function drawChart() {
  const L = window.LightweightCharts, el = $("#chart");
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  if (!S.chart) {
    S.chart = L.createChart(el, { autoSize: true, layout: { background: { color: "transparent" }, textColor: dark ? "#9a9aa3" : "#6e6e73", attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: dark ? "#1f232c" : "#f0f0f3" } }, rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, timeVisible: true } });
    S.series = S.chart.addSeries(L.CandlestickSeries, { upColor: "#0a9f5c", downColor: "#e5383b", borderVisible: false, wickUpColor: "#0a9f5c", wickDownColor: "#e5383b" });
  }
  try {
    const d = await api(`/candles/${S.coin}?tf=${S.tf}&bars=500`);
    if (!d.rows.length) { toast("אין נתונים ל-" + S.coin); return; }
    const last = d.rows[d.rows.length - 1][4], dec = last >= 1000 ? 1 : last >= 1 ? 3 : last >= 0.01 ? 5 : 8;
    S.series.applyOptions({ priceFormat: { type: "price", precision: dec, minMove: 1 / 10 ** dec } });
    S.series.setData(d.rows.map(k => ({ time: k[0], open: k[1], high: k[2], low: k[3], close: k[4] })));
    S.chart.timeScale().fitContent();
    $("#cpx").textContent = fp(last);
    drawLines();
    const c = await api("/coin/" + S.coin);
    $("#ctk").innerHTML = `<div class="row"><h3 class="sp">עסקת דמו על ${S.coin}</h3><span class="pill ${c.tag}">${esc(c.verdict)}</span></div>
      <div class="sub">${esc(c.why.slice(0, 2).join(" · "))}</div>${ticketHtml(S.coin, c.plan)}`;
    bindTicket($("#ctk"), S.coin, c.plan, c.live || c.close);
  } catch (e) { toast(e.message); }
}
async function drawLines() {
  if (!S.series) return;
  S.lines.forEach(l => S.series.removePriceLine(l)); S.lines = [];
  for (const bk of ["me", "swing", "quick"]) {
    const d = await api("/book/" + bk).catch(() => null); if (!d) continue;
    d.open.filter(t => t.coin === S.coin).forEach(t => {
      const tag = bk === "me" ? "שלי" : bk === "swing" ? "סווינג" : "מהיר";
      S.lines.push(S.series.createPriceLine({ price: t.entry, color: "#0a66ff", lineWidth: 1, lineStyle: 0, title: `${tag} ${SIDE(t.side)}` }));
      S.lines.push(S.series.createPriceLine({ price: t.sl, color: "#e5383b", lineWidth: 1, lineStyle: 2, title: "סטופ" }));
      if (t.tp) S.lines.push(S.series.createPriceLine({ price: t.tp, color: "#0a9f5c", lineWidth: 1, lineStyle: 2, title: "יעד" }));
    });
  }
}

/* ── methods ──────────────────────────────────────────────────────────────────────── */
async function loadMethods() {
  const el = $("#t-methods");
  el.innerHTML = `<div class="empty">טוען…</div>`;
  const [m, w] = await Promise.all([api("/methods"), api("/watch").catch(() => ({ rows: [] }))]);
  const R = m.research, rd = R.rider, qk = R.quick, lr = m.live.rider, lq = m.live.quick;
  const tbl = x => `<table><tr><th></th><th>עסקאות</th><th>סה"כ</th><th>הצלחה</th><th>מטבעות ברווח</th></tr>
    <tr><td>ישן (A)</td><td>${x.A.n}</td><td class="${cls(x.A.sum)}">${x.A.sum > 0 ? "+" : ""}${x.A.sum}R</td><td>${x.A.win}%</td><td>${x.A.coins_pos}%</td></tr>
    <tr><td><b>שנה אחרונה (B)</b></td><td>${x.B.n}</td><td class="${cls(x.B.sum)}"><b>${x.B.sum > 0 ? "+" : ""}${x.B.sum}R</b></td><td>${x.B.win}%</td><td>${x.B.coins_pos}%</td></tr>
    <tr><td>B עם עמלות כפולות</td><td></td><td class="${cls(x.x2B)}">${x.x2B > 0 ? "+" : ""}${x.x2B}R</td><td colspan="2" class="sub">${x.grid_pos}% מההגדרות ברווח</td></tr></table>`;
  const live = l => l.n ? `<div class="kv"><div><small>עסקאות חיות</small><b>${l.n}</b></div><div><small>סה"כ</small><b class="${cls(l.sum_r)}">${l.sum_r > 0 ? "+" : ""}${l.sum_r}R</b></div><div><small>הצלחה</small><b>${l.win}%</b></div></div>`
    : `<div class="sub" style="margin-top:8px">עוד אין עסקאות חיות סגורות.</div>`;
  el.innerHTML = `<h2>השיטות</h2>
  <p class="sub" style="margin-top:-4px">R = כמה פעמים הסכום שסיכנת. +63R = הרווחת פי 63 מהסיכון של עסקה אחת. ${esc(R.tested)}.</p>
  <div class="card">
    <div class="row"><h3 class="sp">🏄 רוכב המגמה (בוט סווינג)</h3><span class="pill ok">מוכח ✓</span></div>
    <p style="margin:2px 0 6px"><b>במשפט אחד:</b> נכנסים רק כשמטבע סוגר יום בשיא חדש של 30 יום עם המגמה, ונשארים כל עוד המגמה מחזיקה.</p>
    <ul class="rules">
      <li><b>כניסה לונג:</b> סגירה יומית מעל השיא של 30 הימים הקודמים, ומעל ממוצע EMA50 היומי. (שורט — הפוך).</li>
      <li><b>סטופ:</b> 2×ATR יומי מתחת לכניסה.</li>
      <li><b>יציאה:</b> הסטופ נגרר כל יום לשפל של 20 הימים האחרונים. אין יעד קבוע — המגמה מחליטה. מקסימום 60 יום.</li>
      <li><b>גודל:</b> 1.5% מהתיק בסיכון, מינוף x3.</li>
      <li><b>למה זה עובד:</b> רוב העסקאות מפסידות קצת (הצלחה ~30%), אבל המגמות הגדולות מרוויחות פי כמה.</li>
    </ul>${tbl(rd)}<h3 style="margin-top:12px">חי באפליקציה</h3>${live(lr)}
    <h3 style="margin-top:12px">הכי קרובים לאיתות</h3>
    <div class="list">${w.rows.slice(0, 8).map(s => `<div class="it" data-coin="${s.coin}"><div class="c">${s.coin}</div><div class="sp w">${s.side ? `<b class="${cls(s.side)}">איתות ${SIDE(s.side)} היום</b>` : s.trend > 0 ? `מגמה עולה · ${s.dist_hi}% מתחת לשיא 30 יום` : `מגמה יורדת · ${s.dist_lo}% מעל שפל 30 יום`}</div><div class="p mono"><b>${fp(s.close)}</b></div></div>`).join("") || `<div class="empty">טוען…</div>`}</div>
  </div>
  <div class="card">
    <div class="row"><h3 class="sp">⚡ מומנטום מהיר (בוט מהיר)</h3><span class="pill exp">ניסוי — לא מוכח</span></div>
    <p style="margin:2px 0 6px"><b>במשפט אחד:</b> מטבע מבין 3 העולים (או היורדים) הכי חזקים שפורץ שיא של 24 שעות בנפח גבוה — נכנסים ל-1:3 מהיר.</p>
    <ul class="rules">
      <li><b>כניסה לונג:</b> בין 3 העולים הגדולים מתוך 30 המטבעות, שעה נסגרת מעל שיא 24 שעות, נפח פי 1.5 לפחות, מגמה יומית עולה.</li>
      <li><b>סטופ:</b> 2×ATR של שעה (לפחות 0.6%). <b>יעד:</b> פי 3 מהסטופ (1:3). <b>זמן מקסימלי:</b> 48 שעות.</li>
      <li><b>גודל:</b> 0.5% מהתיק בסיכון, מינוף עד x10.</li>
      <li class="warn"><b>אזהרה כנה:</b> בבדיקה הרוויח קצת, אבל עם עמלות כפולות הפסיד. לכן הוא רץ בתיק נפרד — הנתונים החיים יחליטו.</li>
    </ul>${tbl(qk)}<h3 style="margin-top:12px">חי באפליקציה</h3>${live(lq)}
  </div>
  <div class="card"><h3>❌ מה נבדק ונפסל</h3>
    <table><tr><th>שיטה</th><th>B</th><th>עמלות x2</th><th>למה נפסל</th></tr>${R.failed.map(f => `<tr><td>${esc(f.name)}</td><td class="${cls(f.B)}">${f.B}R</td><td class="${cls(f.x2B)}">${f.x2B}R</td><td class="sub">${esc(f.why)}</td></tr>`).join("")}</table>
    <p class="sub">גם מסחר יומי וסקאלפינג נבדקו בעבר והפסידו אחרי עמלות בכל המטבעות.</p></div>`;
  $$("[data-coin]", el).forEach(c => c.onclick = () => coinSheet(c.dataset.coin));
}

/* ── books ────────────────────────────────────────────────────────────────────────── */
async function loadBook() {
  const el = $("#t-book");
  el.innerHTML = `<h2>תיקים</h2>
  <div class="seg" id="bs">${Object.entries(BOOKN).map(([k, t]) => `<button data-b="${k}" class="${S.bookT === k ? "on" : ""}">${t.replace(" (ניסוי)", "")}</button>`).join("")}</div><div id="bb"><div class="empty">טוען…</div></div>`;
  $$("#bs button").forEach(b => b.onclick = () => { S.bookT = b.dataset.b; loadBook(); });
  const d = await api("/book/" + S.bookT), a = d.account, me = S.bookT === "me";
  $("#bb").innerHTML = `
  <div class="card"><div class="row"><div class="sp"><div class="sub">${esc(a.name)}</div><div style="font-size:26px;font-weight:700" class="mono">${usd(a.equity)}</div></div><div class="${cls(a.ret)}" style="font-size:18px;font-weight:700">${pct(a.ret)}</div></div>
   <div class="kv"><div><small>כסף פנוי</small><b class="mono">${usd(a.free)}</b></div><div><small>עסקאות סגורות</small><b>${a.closed}</b></div><div><small>אחוז הצלחה</small><b>${a.win ?? "—"}${a.win != null ? "%" : ""}</b></div></div>
   ${curveSvg({ [S.bookT]: d.curve })}
   <div class="row" style="margin-top:8px">${me ? `<button class="btn sm pri" id="newT">+ עסקה חדשה</button>` : ""}<span class="sp"></span><button class="btn sm" id="rst">איפוס ל-$1,000</button></div></div>
  <div class="card"><h3>פתוחות (${d.open.length})</h3>${d.open.length ? d.open.map(t => `
    <div class="pos"><div class="row"><b>${t.coin}</b><span class="pill ${t.side > 0 ? "enter" : "chase"}">${SIDE(t.side)} x${+t.lev}</span><span class="sp"></span><b class="mono ${cls(t.upnl)}">${usd(t.upnl)} · ${t.r > 0 ? "+" : ""}${t.r}R</b></div>
     <div class="sub mono">כניסה ${fp(t.entry)} · עכשיו ${fp(t.last_px)} · סטופ ${fp(t.sl)}${t.tp ? " · יעד " + fp(t.tp) : ""}</div>
     ${t.note ? `<div class="sub">${esc(t.note)}</div>` : ""}
     <div class="row" style="margin-top:6px"><span class="sub">${ago(t.ts).replace("לפני ", "נפתחה לפני ")}</span><span class="sp"></span>
      ${me && t.r > 0.3 && t.sl !== t.entry ? `<button class="btn sm" data-be="${t.id}" data-px="${t.entry}">סטופ לכניסה</button>` : ""}
      <button class="btn sm" data-chart="${t.coin}">גרף</button><button class="btn sm sell" data-close="${t.id}">סגור</button></div></div>`).join("") : `<div class="empty">${me ? "אין עסקאות פתוחות. פתח מהסורק או מהגרף." : "הבוט מחכה לאיתות."}</div>`}</div>
  <div class="card"><h3>היסטוריה</h3>${d.history.length ? `<table><tr><th>מטבע</th><th>כיוון</th><th>תוצאה</th><th>סיבה</th></tr>${d.history.slice(0, 50).map(t => `<tr><td><b>${t.coin}</b></td><td>${SIDE(t.side)}</td><td class="mono ${cls(t.pnl)}">${usd(t.pnl)}<br><small>${t.r > 0 ? "+" : ""}${t.r}R</small></td><td class="sub">${esc(t.reason)}</td></tr>`).join("")}</table>` : `<div class="empty">עוד אין עסקאות סגורות</div>`}</div>`;
  $("#rst").onclick = async () => { if (!confirm(`לאפס את ${a.name}? כל העסקאות שלו יימחקו.`)) return; await post(`/reset/${S.bookT}`); toast("אופס"); S.home = null; loadBook(); };
  if (me) $("#newT").onclick = () => go("scan");
  $$("[data-close]").forEach(b => b.onclick = async () => { if (!confirm("לסגור את העסקה במחיר השוק?")) return; try { const r = await post("/close/" + b.dataset.close); toast(`נסגר: ${usd(r.pnl)}`); loadBook(); } catch (e) { toast(e.message); } });
  $$("[data-be]").forEach(b => b.onclick = async () => { try { await post(`/stop/${b.dataset.be}?sl=${b.dataset.px}`); toast("הסטופ הוזז לנקודת הכניסה"); loadBook(); } catch (e) { toast(e.message); } });
  $$("[data-chart]").forEach(b => b.onclick = () => { S.coin = b.dataset.chart; go("chart"); });
}

/* ── notifications (in-app only) ──────────────────────────────────────────────────── */
let lastEv = 0;
function setUnread(n) { const u = $("#unread"); u.hidden = !n; u.textContent = n > 99 ? "99+" : n; }
$("#bell").onclick = async () => {
  const d = await api("/events"); await post("/events/seen"); setUnread(0);
  sheet(`<h3 style="font-size:20px">התראות</h3>${d.rows.length ? d.rows.map(e => `<div class="ev"><time>${new Date(e.ts * 1000).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" })}</time>${esc(e.text)}</div>`).join("") : `<div class="empty">אין התראות</div>`}`);
};
async function poll() {
  try {
    const d = await api("/events?n=5");
    const fresh = d.rows.filter(e => e.id > lastEv && !e.seen && e.kind !== "info");
    if (lastEv && fresh.length) toast(fresh[0].text);
    if (d.rows.length) lastEv = Math.max(lastEv, d.rows[0].id);
    const h = await api("/home"); S.home = h; setUnread(h.unread);
    if (S.tab === "home" && document.activeElement?.id !== "q" && $("#sheet").hidden) loadHome();
  } catch (e) { }
}
setInterval(poll, 30000);

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => { });
go("home"); poll();
