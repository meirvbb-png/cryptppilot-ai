/* CoinPilot v17: the agents league (each trading agent has its own demo book), the agent filter
   (click an agent: only its actions and cursor) and the focus room (one coin, every agent's view of it). */
"use strict";

/* ---------- agent filter ---------- */
function agFilter(k) { S.af = !k || S.af === k ? "" : k; if (window.paint && S.snap) paint(); }

/* ---------- league ---------- */
const LG_BOOKS = {
  1: ["team", "הצוות — כל הסוכנים יחד (התיק הראשי) · מ-v20 נכנס רק לפי הכללים של סוכן הכניסות"],
  6: ["entry", "entry לבד — רק עם המגמה היומית, ו-4 מתוך 5 אנליסטים טכניים מסכימים · day"],
  7: ["scalper", "⛔ מושבת — בבדיקה העמוקה (שנה, עלויות מלאות) הפסיד: העמלות אוכלות את הרווח בנרות של 5 דקות. אפשר להפעיל ידנית"],
  8: ["hedge", "hedge לבד — רק עסקאות נגד הכיוון של הצוות, לפיזור · swing"],
  9: ["alpha", "AlphaTrend — אסטרטגיה מ-TradingView על נר שעה, רק עם המגמה היומית. ההגדרות נבחרות באופטימייזר ההוגן"],
  10: ["rider", "📅 רוכב יומי — פריצה של 20 יום בנר יומי, רק עם המגמה. הסטופ נגרר לפי ערוץ 10 הימים. עבר את הבדיקה העמוקה (שנתיים, עלויות מלאות)"],
  5: ["scanner", "הסורק — איתותים מכל השוק"],
};
async function loadLeague() {
  if (S._lgl) return; S._lgl = true;
  try { S.lg = await api("/api/portfolios"); S.lg.t = Date.now(); } catch (e) {}
  S._lgl = false; if (S.bp === "lg") paintBottom();
}
function leagueView() {
  if (!S.lg || Date.now() - S.lg.t > 20000) loadLeague();
  if (!S.lg) return `<div class="emptyrow">Loading the league…</div>`;
  const rows = S.lg.filter(p => LG_BOOKS[p.id]).sort((a, b) => b.ret - a.ret);
  const best = rows.find(r => r.n >= 5);
  let h = `<div class="emptyrow" dir="rtl" style="padding:7px 10px"><b>🏆 ליגת הסוכנים</b> · לכל סוכן שפותח עסקאות יש תיק דמו משלו, עם אותו סכום התחלתי ואותו ניהול סיכון (risk + exit).
    ככה רואים מי באמת מרוויח לבד, ומי עובד טוב רק בתוך הצוות. ${best ? `כרגע מוביל: <b>${esc(best.name)}</b>.` : "צריך לפחות 5 עסקאות סגורות לכל תיק לפני שמסיקים משהו."}</div><div class="lgl">`;
  h += rows.map((p, i) => {
    const [key, say] = LG_BOOKS[p.id], col = COL[key] || "#2962ff", up = p.ret >= 0;
    return `<div class="lgc ${S.pf === p.id ? "lgcur" : ""}"><div class="lgh"><span class="lgr">${i + 1}</span><span class="d" style="background:${col}"></span><b>${esc(p.name)}</b>
        <span class="sp"></span><b class="num ${up ? "up" : "dn"}">${up ? "+" : ""}${p.ret}%</b></div>
      <div class="lgs" dir="rtl">${esc(say)}</div>
      <div class="lgn"><span>Equity <b class="num">${usd(p.equity)}</b></span><span>Trades <b>${p.n}</b></span>
        <span>Win <b>${p.n ? p.win + "%" : "—"}</b></span><span>P&L <b class="num ${p.pnl >= 0 ? "up" : "dn"}">${p.pnl >= 0 ? "+" : ""}${usd(p.pnl)}</b></span>
        <span>Max DD <b>${p.n ? p.max_dd + "%" : "—"}</b></span><span>Open <b>${p.open}</b></span></div>
      <div class="lgb"><button class="xx tgl ${p.agents ? "on" : ""}" onclick="lgAgents(${p.id},${p.agents ? 0 : 1})">${p.agents ? "● trading" : "○ paused"}</button><span class="sp"></span>
        <button class="ap" onclick="lgOpen(${p.id})">${S.pf === p.id ? "✓ open" : "Open book ›"}</button></div></div>`;
  }).join("") + `</div>`;
  return h;
}
async function lgAgents(pf, on) { try { await api(`/api/portfolios/${pf}/agents?on=${on}`, { method: "POST" }); } catch (e) {} S.lg = null; loadLeague(); }
async function lgOpen(pf) { await setPf(pf); setScreen("trade"); }

/* ---------- focus room: one coin, all the agents ---------- */
const FOC = { coin: "", v: null, t: 0, busy: false };
function focusToggle(on) {
  V.focus = on == null ? !V.focus : !!on;
  try { localStorage.setItem("cp_focus", V.focus ? "1" : "0"); } catch (e) {}
  const el = document.getElementById("cview"); if (el) el.classList.toggle("focus", V.focus);
  const b = document.getElementById("cvfoc"); if (b) b.classList.toggle("on", V.focus);
  focusPaint(); setTimeout(() => window.vDraw && vDraw(), 50);
}
function openFocus(coin) { openChart(coin); focusToggle(true); }
async function focusLoad(coin) {
  if (FOC.busy) return; FOC.busy = true;
  const style = (S.snap && S.snap.style) || "day";
  try { const v = await api(`/api/analyze?symbol=${encodeURIComponent(coin)}&style=${style}`); if (V.coin === coin) { FOC.v = v; FOC.coin = coin; FOC.t = Date.now(); } }
  catch (e) { if (V.coin === coin) { FOC.v = { error: e.detail || "no data" }; FOC.coin = coin; FOC.t = Date.now(); } }
  FOC.busy = false; focusPaint(true);
}
function focusPaint(fromLoad) {
  const box = document.getElementById("cvfp"); if (!box || !V.focus || !V.open) return;
  const coin = V.coin;
  if (!fromLoad && (FOC.coin !== coin || Date.now() - FOC.t > 30000)) focusLoad(coin);
  const v = FOC.coin === coin ? FOC.v : null, s = S.snap || {};
  const bias = b => b > 0 ? `<b class="up">▲</b>` : b < 0 ? `<b class="dn">▼</b>` : `<b class="mut">•</b>`;
  let h = `<div class="fph"><b>🎯 Focus · ${esc(coin)}</b><span class="sp"></span><button onclick="focusToggle(false)" title="Close">✕</button></div>`;
  if (!v) h += `<div class="fpm">The analysts are reading ${esc(coin)}…</div>`;
  else if (v.error) h += `<div class="fpm dn">${esc(v.error)}</div>`;
  else {
    const tr = v.action === "trade";
    h += `<div class="fpv ${tr ? (v.side > 0 ? "l" : "s") : ""}"><b>${tr ? (v.side > 0 ? "▲ LONG setup" : "▼ SHORT setup") : "⏸ No trade now"}</b>
      <span>${v.agree != null ? `${v.agree}/${v.n_agents} agree` : ""}${v.strength != null ? ` · strength ${v.strength}%` : ""}</span>
      ${tr ? `<div class="num">Entry ${fmt(v.entry)} · SL <i class="dn">${fmt(v.sl)}</i> · TP <i class="up">${fmt(v.tp)}</i></div>` : ""}
      ${v.reason ? `<div class="fpr" dir="rtl">${esc(v.reason)}</div>` : ""}</div>
      <div class="fps">The analysts</div>` + (v.agents || []).map(a => `<div class="fpa" title="${esc(a.say || "")}">${bias(a.bias)}<span class="n">${esc(a.emoji || "")} ${esc(a.name)}</span>
        <span class="cf"><i style="width:${Math.max(4, a.conf || 0)}%;background:${a.bias > 0 ? "#089981" : a.bias < 0 ? "#f23645" : "#b2b5be"}"></i></span><b class="c">${a.conf || 0}</b>
        ${a.say ? `<div class="say" dir="rtl">${esc(a.say)}</div>` : ""}</div>`).join("");
  }
  const P = (s.positions || []).filter(p => p.coin === coin);
  h += `<div class="fps">Trades on ${esc(coin)}</div>` + (P.length ? P.map(p => `<div class="fpt"><span class="tag" style="background:${COL[p.agent] || "#787b86"}">${esc(p.agent)}</span>
      <b class="${p.side > 0 ? "up" : "dn"}">${p.side > 0 ? "LONG" : "SHORT"}</b> <span class="num">${fmt(p.entry)}</span><span class="sp"></span><b class="num ${p.upnl >= 0 ? "up" : "dn"}">${sgn(p.upnl)}</b></div>`).join("")
    : `<div class="fpm">No open trade on ${esc(coin)} in this book.</div>`);
  const A = (s.actions || []).filter(a => a.coin === coin && (!S.af || a.agent === S.af)).slice(0, 12);
  h += `<div class="fps">What the agents did${S.af ? ` · only ${esc(S.af)}` : ""}</div>` + (A.length ? A.map(a => `<div class="fpt"><span class="tag" style="background:${COL[a.agent] || "#787b86"}">${esc(a.agent)}</span>
      <span class="tx" title="${esc(a.detail || "")}">${esc(actText(a))}</span><span class="sp"></span><span class="mut">${sigAgo(a.ts)}</span></div>`).join("")
    : `<div class="fpm">No agent action on ${esc(coin)} yet.</div>`);
  box.innerHTML = h;
}
(function () { try { V.focus = localStorage.getItem("cp_focus") === "1"; } catch (e) {} })();

Object.assign(window, { agFilter, leagueView, loadLeague, lgAgents, lgOpen, focusToggle, focusPaint, openFocus });
