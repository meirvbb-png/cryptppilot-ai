/* CoinPilot v10: practice mode (you trade a past day bar by bar, then compare with the agents),
   discipline score, compare coins on one chart. Loaded before app.js; uses its globals at call time. */
"use strict";

/* ---------- discipline ---------- */
function disciplineBox(d) {
  if (!d || d.score == null) return "";
  const tr = d.trend || [], w = 120, h = 26;
  const pts = tr.map((v, i) => `${(tr.length > 1 ? i / (tr.length - 1) : 0) * w},${h - 2 - v / 100 * (h - 4)}`).join(" ");
  return `<div class="disc" dir="rtl"><div class="dsc g${d.grade}"><b>${d.score}</b><small>/100</small><i>${d.grade}</i></div>
    <div class="dtx"><b>ציון משמעת</b> <span class="mut">· ${d.n} העסקאות האחרונות שלך (האחרונות שוקלות יותר)</span>
      ${tr.length > 1 ? `<svg width="${w}" height="${h}" class="dtr"><polyline points="${pts}" fill="none" stroke="#2962ff" stroke-width="1.5"/></svg>` : ""}
      ${d.habits.length ? `<div class="dhab">${d.habits.map(x => `<span>${esc(x.text)} ×${x.n} <em>-${x.cost}</em></span>`).join("")}</div>` : `<div class="mut">אין הרגלים רעים — עבדת לפי התוכנית 👏</div>`}</div></div>`;
}

/* ---------- practice mode ---------- */
const PR_TF = { "5m": [300, "scalp", 288], "15m": [900, "day", 288], "1h": [3600, "swing", 240] };
function prState() {
  return S.pr || (S.pr = { coin: (S.snap.watchlist || ["BTC"])[0], tf: "15m", risk: 1, date: new Date(Date.now() - 10 * 864e5).toISOString().slice(0, 10), K: [] });
}
function practiceView() {
  const P = prState();
  if (!P.K.length || P.loading) {
    const hist = LS.get("prhist", []);
    return `<div class="rpbar"><b>🎯 Practice</b>
      <select id="prc">${(S.snap.watchlist || []).map(c => `<option ${c === P.coin ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
      <input type="date" id="prd" value="${P.date}" max="${new Date(Date.now() - 2 * 864e5).toISOString().slice(0, 10)}">
      <select id="prtf">${Object.keys(PR_TF).map(t => `<option ${t === P.tf ? "selected" : ""}>${t}</option>`).join("")}</select>
      <label class="mut">risk <input id="prr" type="number" step="0.5" min="0.5" max="5" value="${P.risk}" style="width:52px">%</label>
      <button class="ap" onclick="prStart()">▶ Start</button></div>
      <div class="emptyrow" dir="rtl">${P.loading ? "⏳ טוען היסטוריה…" : P.err ? `<span class="dn">${esc(P.err)}</span>` :
        "בוחרים מטבע ויום בעבר. הגרף נעצר בתחילת היום — העתיד מוסתר. מתקדמים נר-נר, לוחצים BUY / SELL (סטופ ויעד נקבעים לבד לפי ATR), ובסוף רואים את התוצאה מול מה שהסוכנים עשו באותו זמן. מתחילים עם 100$."}</div>
      ${hist.length ? `<table class="rt"><tr><th>Session</th><th>Trades</th><th>Win</th><th>You</th><th>Agents</th></tr>${hist.map(x => `<tr class="done"><td data-l="" class="sy"><b>${esc(x.coin)}</b> <span class="mut">${esc(x.date)} · ${esc(x.tf)}</span></td><td data-l="Trades" class="num">${x.n}</td><td data-l="Win" class="num">${x.n ? x.win + "%" : "—"}</td><td data-l="You" class="num pl ${x.pnl >= 0 ? "up" : "dn"}">${sgn(x.pnl)}</td><td data-l="Agents" class="num ${x.ag >= 0 ? "up" : "dn"}">${x.ag == null ? "—" : sgn(x.ag)}</td></tr>`).join("")}</table>` : ""}`;
  }
  const k = P.K[P.i], eq = P.eq + prUpnl(), done = P.done;
  let h = `<div class="rpbar"><b>🎯 ${esc(P.coin)} · ${esc(P.tf)}</b><span class="mut">${new Date(k[0] * 1000).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })} · bar ${P.i - P.i0 + 1}/${P.K.length - P.i0}</span>
    <span class="sp"></span><span>Equity <b class="num ${eq >= 100 ? "up" : "dn"}">${usd(eq)}</b></span>
    ${done ? "" : `<button class="ap2" onclick="prFinish()">■ Finish</button>`}<button class="xx" onclick="prQuit()">✕</button></div>
    <div class="rpwrap prw"><canvas id="prcv"></canvas></div>`;
  if (!done) h += `<div class="prctl">
      <button onclick="prStep(1)">▶ 1 bar</button><button onclick="prStep(5)">⏩ 5</button><button class="${P.play ? "on" : ""}" onclick="prPlay()">${P.play ? "⏸ Pause" : "⏯ Play"}</button>
      <span class="sp"></span>
      ${P.pos ? `<span class="num ${prUpnl() >= 0 ? "up" : "dn"}">${P.pos.side > 0 ? "LONG" : "SHORT"} ${sgn(prUpnl())}</span><button class="xx" onclick="prClose('manual')">✕ Close</button>`
        : `<button class="s" onclick="prOpen(-1)">SELL</button><button class="bu" onclick="prOpen(1)">BUY</button>`}</div>`;
  else h += prSummary();
  if (P.trades.length) h += `<table class="rt"><tr><th>#</th><th>Side</th><th>Entry</th><th>Exit</th><th>Why</th><th>R</th><th>P&amp;L</th></tr>` +
    P.trades.slice().reverse().map((t, i) => `<tr class="done"><td data-l="" class="st mut">#${P.trades.length - i}</td><td data-l="Side" class="side ${t.side > 0 ? "l" : "s"}">${t.side > 0 ? "Long" : "Short"}</td>
      <td data-l="Entry" class="num">${fmt(t.entry)}</td><td data-l="Exit" class="num">${fmt(t.exit)}</td><td data-l="Why">${esc(t.why)}</td>
      <td data-l="R" class="num">${t.r >= 0 ? "+" : ""}${t.r}R</td><td data-l="P&amp;L" class="num pl ${t.pnl >= 0 ? "up" : "dn"}">${sgn(t.pnl)}</td></tr>`).join("") + `</table>`;
  return h;
}
async function prStart() {
  const P = prState();
  P.coin = $("#prc").value; P.date = $("#prd").value; P.tf = $("#prtf").value; P.risk = Math.max(0.5, Math.min(5, parseFloat($("#prr").value) || 1));
  const [sec, , after] = PR_TF[P.tf], t0 = Math.floor(Date.parse(P.date + "T00:00:00Z") / 1000);
  Object.assign(P, { loading: true, err: "", K: [], trades: [], pos: null, eq: 100, done: false, play: false, ag: undefined });
  paintBottom();
  try {
    const d = await api(`/api/chart/${P.coin}?tf=${P.tf}&end=${t0 + after * sec}&bars=${after + 160}`);
    const K = d.candles || [];
    const i0 = K.findIndex(k => k[0] >= t0);
    if (i0 < 30 || K.length - i0 < 20) throw { detail: "אין מספיק היסטוריה לתאריך הזה — נסה תאריך אחר" };
    Object.assign(P, { K, i0, i: i0, t0, days: (K.length - i0) * sec / 86400 });
  } catch (e) { P.err = e.detail || e.error || "error"; }
  P.loading = false; paintBottom();
}
function prAtr(i) {
  const K = S.pr.K; let a = 0, n = 0;
  for (let j = Math.max(1, i - 13); j <= i; j++) { a += Math.max(K[j][2] - K[j][3], Math.abs(K[j][2] - K[j - 1][4]), Math.abs(K[j][3] - K[j - 1][4])); n++; }
  return a / (n || 1);
}
function prUpnl() { const P = S.pr; if (!P || !P.pos) return 0; return P.pos.side * (P.K[P.i][4] - P.pos.entry) * P.pos.qty; }
function prOpen(side) {
  const P = S.pr, px = P.K[P.i][4], sl_d = Math.max(1.5 * prAtr(P.i), px * 0.003);
  const qty = Math.min(P.eq * P.risk / 100 / sl_d, P.eq * 5 / px);
  P.pos = { side, entry: px, sl: px - side * sl_d, tp: px + side * 2 * sl_d, qty, ts: P.K[P.i][0], i: P.i, sl_d };
  paintBottom();
}
function prClose(why, px) {
  const P = S.pr, p = P.pos; if (!p) return;
  px = px == null ? P.K[P.i][4] : px;
  const pnl = p.side * (px - p.entry) * p.qty - 0.0006 * p.qty * (p.entry + px);
  P.eq += pnl;
  P.trades.push({ side: p.side, entry: p.entry, exit: px, why, pnl: +pnl.toFixed(3), r: +(p.side * (px - p.entry) / p.sl_d).toFixed(2), i: p.i, j: P.i });
  P.pos = null; paintBottom();
}
function prStep(n) {
  const P = S.pr;
  for (let s = 0; s < n && !P.done; s++) {
    if (P.i >= P.K.length - 1) { prFinish(); return; }
    P.i++;
    const k = P.K[P.i], p = P.pos;
    if (p) {
      if ((p.side > 0 && k[3] <= p.sl) || (p.side < 0 && k[2] >= p.sl)) prClose("stop", p.sl);
      else if ((p.side > 0 && k[2] >= p.tp) || (p.side < 0 && k[3] <= p.tp)) prClose("target", p.tp);
    }
  }
  paintBottom();
}
function prPlay() {
  const P = S.pr; P.play = !P.play;
  clearInterval(P.timer);
  if (P.play) P.timer = setInterval(() => { if (!S.pr.play || S.pr.done || S.bp !== "pr") { clearInterval(P.timer); S.pr.play = false; return; } prStep(1); }, 450);
  paintBottom();
}
async function prFinish() {
  const P = S.pr; clearInterval(P.timer); P.play = false;
  if (P.pos) prClose("end of session");
  P.done = true; P.ag = null; paintBottom();
  const n = P.trades.length, win = n ? Math.round(100 * P.trades.filter(t => t.pnl > 0).length / n) : 0;
  let ag = null;
  try { const r = await api(`/api/replay/${P.coin}?date=${P.date}&style=${PR_TF[P.tf][1]}&days=${P.days.toFixed(2)}`); P.ag = r; ag = r.summary.pnl; }
  catch (e) { P.ag = { error: e.detail || e.error || "—" }; }
  const hist = LS.get("prhist", []); hist.unshift({ coin: P.coin, date: P.date, tf: P.tf, n, win, pnl: +(P.eq - 100).toFixed(2), ag }); LS.set("prhist", hist.slice(0, 10));
  paintBottom();
}
function prQuit() { const P = S.pr; clearInterval(P.timer); P.K = []; P.done = false; paintBottom(); }
function prSummary() {
  const P = S.pr, n = P.trades.length, win = n ? Math.round(100 * P.trades.filter(t => t.pnl > 0).length / n) : 0, you = P.eq - 100;
  const hold = (P.K[P.K.length - 1][4] / P.K[P.i0][1] - 1) * 100, A = P.ag;
  const card = (l, v, c) => `<div class="pc"><span>${l}</span><b class="num ${c || ""}">${v}</b></div>`;
  let verdict = "";
  if (A && A.summary) {
    const a = A.summary.pnl;
    verdict = you > a + 0.05 ? "🏆 ניצחת את הסוכנים!" : you < a - 0.05 ? "🤖 הסוכנים עשו יותר טוב הפעם" : "🤝 תיקו עם הסוכנים";
  }
  return `<div class="pcards">${card("Your trades", n)}${card("Win rate", n ? win + "%" : "—")}${card("You", sgn(you), you >= 0 ? "up" : "dn")}
    ${card("Agents", A == null ? "…" : A.summary ? `${sgn(A.summary.pnl)} <small>(${A.summary.n})</small>` : "—", A && A.summary ? (A.summary.pnl >= 0 ? "up" : "dn") : "")}
    ${card("Just holding", (hold >= 0 ? "+" : "") + hold.toFixed(2) + "%", hold >= 0 ? "up" : "dn")}</div>
    <div class="emptyrow" dir="rtl"><b>${verdict}</b> ${A && A.trades ? `— הסוכנים (רק הטכניים) מסומנים בגרף בסגול.` : ""}
      <button class="ap" style="margin-inline-start:8px" onclick="prQuit()">סשן חדש</button></div>`;
}
function drawPractice() {
  const cv = $("#prcv"), P = S.pr; if (!cv || !P || !P.K.length) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr; const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0);
  const end = P.done ? P.K.length - 1 : P.i, span = Math.min(P.done ? end + 1 : 90, end + 1), s0 = end - span + 1;
  const V = P.K.slice(s0, end + 1), AXW = 58;
  const lv = P.pos ? [P.pos.sl, P.pos.tp] : [];
  let mn = Math.min(...V.map(k => k[3]), ...lv), mx = Math.max(...V.map(k => k[2]), ...lv); const pd = (mx - mn) * 0.06; mn -= pd; mx += pd;
  const Y = p => 6 + (mx - p) / (mx - mn) * (h - 16), cw = (w - AXW) / (P.done ? span : span + 12), X = i => (i - s0) * cw + cw / 2, bw = Math.max(1, cw * 0.7);
  x.font = "10px sans-serif"; x.fillStyle = "#787b86";
  for (let j = 0; j <= 4; j++) { const p = mn + (mx - mn) * j / 4; x.strokeStyle = "#f0f3fa"; x.beginPath(); x.moveTo(0, Y(p)); x.lineTo(w - AXW, Y(p)); x.stroke(); x.fillText(fmt(p), w - AXW + 4, Y(p) + 3); }
  if (P.i0 >= s0) { x.strokeStyle = "#2962ff55"; x.setLineDash([3, 3]); x.beginPath(); x.moveTo(X(P.i0) - cw / 2, 0); x.lineTo(X(P.i0) - cw / 2, h); x.stroke(); x.setLineDash([]); x.fillStyle = "#2962ff"; x.fillText("start", X(P.i0) + 2, 12); }
  // EMA 20 for a bit of context
  let e = P.K[Math.max(0, s0 - 40)][4]; const ek = 2 / 21; x.strokeStyle = "#ff9800"; x.lineWidth = 1.2; x.beginPath();
  for (let i = Math.max(0, s0 - 40); i <= end; i++) { e = P.K[i][4] * ek + e * (1 - ek); if (i >= s0) (i === s0 ? x.moveTo(X(i), Y(e)) : x.lineTo(X(i), Y(e))); }
  x.stroke(); x.lineWidth = 1;
  for (let i = s0; i <= end; i++) { const k = P.K[i], up = k[4] >= k[1], c = up ? "#089981" : "#f23645"; x.strokeStyle = c; x.fillStyle = c;
    x.beginPath(); x.moveTo(X(i), Y(k[2])); x.lineTo(X(i), Y(k[3])); x.stroke(); const a = Y(k[1]), b = Y(k[4]); x.fillRect(X(i) - bw / 2, Math.min(a, b), bw, Math.max(1, Math.abs(b - a))); }
  const mark = (t, col) => { if (t.j < s0) return; const a = X(Math.max(s0, t.i)), b = X(t.j); x.strokeStyle = col; x.lineWidth = 2; x.beginPath(); x.moveTo(a, Y(t.entry)); x.lineTo(b, Y(t.exit)); x.stroke(); x.lineWidth = 1;
    x.fillStyle = col; x.beginPath(); x.arc(a, Y(t.entry), 3.5, 0, 7); x.fill(); };
  P.trades.forEach(t => mark(t, t.pnl >= 0 ? "#089981" : "#f23645"));
  if (P.done && P.ag && P.ag.trades) {
    const sec = PR_TF[P.tf][0];
    P.ag.trades.forEach(t => mark({ i: Math.round(tsIndex(P.K, t.ts, sec)), j: Math.round(tsIndex(P.K, t.exit_ts, sec)), entry: t.entry, exit: t.exit }, "#7c4dff"));
  }
  if (P.pos) {
    [[P.pos.tp, "#089981", "TP"], [P.pos.sl, "#f23645", "SL"], [P.pos.entry, "#2962ff", P.pos.side > 0 ? "LONG" : "SHORT"]].forEach(([p, c, l]) => {
      x.strokeStyle = c; x.setLineDash([5, 4]); x.beginPath(); x.moveTo(0, Y(p)); x.lineTo(w - AXW, Y(p)); x.stroke(); x.setLineDash([]);
      x.fillStyle = c; x.fillRect(w - AXW, Y(p) - 8, AXW, 16); x.fillStyle = "#fff"; x.fillText(l, w - AXW + 4, Y(p) + 3); });
  }
  if (!P.done) { x.fillStyle = "#f0f3fa"; x.fillRect(X(end) + cw, 0, w - AXW - X(end) - cw, h); if (w - AXW - X(end) - cw > 80) { x.fillStyle = "#b2b5be"; x.fillText("future hidden", X(end) + cw + 6, h / 2); } }
}

/* ---------- compare coins ---------- */
const CMP_RG = [["1D", "5m", 288], ["1W", "1h", 168], ["1M", "4h", 180], ["3M", "1D", 90], ["1Y", "1D", 365]];
const CMP_COL = ["#2962ff", "#f23645", "#089981", "#ff9800", "#9c27b0", "#00bcd4", "#795548", "#e91e63", "#607d8b", "#8bc34a"];
function cmpOpen() {
  const C = S.cmp || (S.cmp = { coins: (S.snap.watchlist || []).slice(0, 5), rg: "1W" });
  modal(`<h3>⇄ Compare coins</h3><div class="mut">% change from the start of the period — who is strong, who is weak</div>
    <div class="cmpchips">${(S.snap.watchlist || []).map(c => `<button class="${C.coins.includes(c) ? "on" : ""}" onclick="cmpToggle('${esc(c)}')">${esc(c)}</button>`).join("")}</div>
    <div class="seg cmprg">${CMP_RG.map(r => `<button class="${C.rg === r[0] ? "on" : ""}" onclick="cmpRange('${r[0]}')">${r[0]}</button>`).join("")}</div>
    <div class="cmpwrap"><canvas id="cmpcv"></canvas></div><div id="cmpleg" class="cmpleg">Loading…</div>`, "cmpm");
  cmpLoad();
}
function cmpToggle(c) { const C = S.cmp; C.coins = C.coins.includes(c) ? C.coins.filter(z => z !== c) : C.coins.concat(c).slice(-10); cmpOpen(); }
function cmpRange(r) { S.cmp.rg = r; cmpOpen(); }
async function cmpLoad() {
  const C = S.cmp, r = CMP_RG.find(z => z[0] === C.rg);
  if (!C.coins.length) { $("#cmpleg").textContent = "Pick at least one coin"; return; }
  try { C.d = await api(`/api/compare?coins=${C.coins.join(",")}&tf=${r[1]}&bars=${r[2]}`); } catch (e) { $("#cmpleg").textContent = e.detail || "error"; return; }
  cmpDraw();
}
function cmpDraw() {
  const C = S.cmp, cv = $("#cmpcv"); if (!cv || !C.d) return;
  const ser = C.d.series, col = {}; C.coins.forEach((c, i) => (col[c] = CMP_COL[i % CMP_COL.length]));
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr; const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0);
  const all = ser.flatMap(s => s.pts.map(p => p[1])); if (!all.length) return;
  let mn = Math.min(0, ...all), mx = Math.max(0, ...all); const pd = (mx - mn) * 0.08 || 1; mn -= pd; mx += pd;
  const t0 = Math.min(...ser.map(s => s.pts[0][0])), t1 = Math.max(...ser.map(s => s.pts[s.pts.length - 1][0])), AXW = 52;
  const X = t => (t - t0) / ((t1 - t0) || 1) * (w - AXW - 4), Y = v => 6 + (mx - v) / (mx - mn) * (h - 22);
  x.font = "10px sans-serif"; x.fillStyle = "#787b86";
  for (let j = 0; j <= 4; j++) { const v = mn + (mx - mn) * j / 4; x.strokeStyle = "#f0f3fa"; x.beginPath(); x.moveTo(0, Y(v)); x.lineTo(w - AXW, Y(v)); x.stroke(); x.fillText((v >= 0 ? "+" : "") + v.toFixed(1) + "%", w - AXW + 4, Y(v) + 3); }
  x.strokeStyle = "#787b86"; x.setLineDash([3, 3]); x.beginPath(); x.moveTo(0, Y(0)); x.lineTo(w - AXW, Y(0)); x.stroke(); x.setLineDash([]);
  [0, 0.5, 1].forEach(f => { const t = t0 + (t1 - t0) * f; x.fillText(new Date(t * 1000).toLocaleDateString("en-GB", { day: "2-digit", month: "short" }), Math.min(w - AXW - 40, X(t)), h - 4); });
  ser.forEach(s => { x.strokeStyle = col[s.coin]; x.lineWidth = 1.8; x.beginPath(); s.pts.forEach((p, i) => (i ? x.lineTo(X(p[0]), Y(p[1])) : x.moveTo(X(p[0]), Y(p[1])))); x.stroke(); });
  x.lineWidth = 1;
  $("#cmpleg").innerHTML = ser.map((s, i) => `<span><i style="background:${col[s.coin]}"></i><b>${i + 1}. ${esc(s.coin)}</b> <b class="num ${s.chg >= 0 ? "up" : "dn"}">${s.chg >= 0 ? "+" : ""}${s.chg}%</b></span>`).join("");
}

/* ---------- release guard notice: if the server rolled back a broken update, say so in the app ---------- */
async function guardNotice() {
  try {
    const r = await (await fetch("/api/health")).json(), last = (r.guard || []).filter(l => l.includes("rollback")).pop();
    if (!last || LS.get("guardseen", "") === last) return;
    const t = Date.parse(last.split(" ")[0]); if (Date.now() - t > 3 * 864e5) return;
    const d = document.createElement("div"); d.className = "gnote"; d.dir = "rtl";
    d.innerHTML = `🛡️ עדכון גרסה נכשל בבדיקת התקינות ולכן המערכת חזרה אוטומטית לגרסה הקודמת (${new Date(t).toLocaleString("he-IL")}). הנתונים שלך לא נפגעו. <button>הבנתי</button>`;
    d.querySelector("button").onclick = () => { LS.set("guardseen", last); d.remove(); };
    document.body.appendChild(d);
  } catch (e) {}
}
setTimeout(guardNotice, 4000);

Object.assign(window, { disciplineBox, practiceView, drawPractice, prStart, prOpen, prClose, prStep, prPlay, prFinish, prQuit, cmpOpen, cmpToggle, cmpRange });
