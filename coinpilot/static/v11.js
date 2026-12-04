/* CoinPilot v11: the Scanner agent's Signals tab. The scanner sweeps the whole MEXC market, the analyst panel
   checks the movers, agreed setups become signals. The agents take them in the "סורק" book; you can take any. */
"use strict";

async function loadSig(force) {
  if (S._sl) return; S._sl = true;
  try { S.sig = await api(force ? "/api/signals/scan" : "/api/signals", force ? { method: "POST" } : undefined); S.sig.t = Date.now(); } catch (e) {}
  S._sl = false; if (S.bp === "sig") paintBottom();
}
function sigAgo(ts) { const m = Math.round((Date.now() / 1000 - ts) / 60); return m < 60 ? m + "m" : m < 1440 ? Math.round(m / 60) + "h" : Math.round(m / 1440) + "d"; }
const SIG_ST = { open: ["פתוח", ""], win: ["✅ יעד", "up"], loss: ["❌ סטופ", "dn"], expired: ["⌛ פג", "mut"] };
function signalsView() {
  const g = S.sig;
  if (!g || Date.now() - g.t > 30000) loadSig();
  if (!g) return `<div class="emptyrow">Loading signals…</div>`;
  const st = g.stats, bk = g.book, sc = g.state, f = S.sigf || "open";
  const card = (l, v, c) => `<div class="pc"><span>${l}</span><b class="num ${c || ""}">${v}</b></div>`;
  let h = `<div class="emptyrow" dir="rtl" style="padding:7px 10px"><b>🔭 סוכן סורק</b> · כל ${Math.round(g.every / 60)} דק׳ עובר על ${sc.n_market || "—"} חוזים ב-MEXC,
    מסנן ל-${sc.n_liquid || "—"} עם מחזור מעל $${(g.min_turnover / 1e6).toFixed(0)}M, ושולח את ה-12 שהכי זזים לכל האנליסטים. רק מה שהם מסכימים עליו הופך לאיתות.
    הסוכנים נכנסים לכל איתות בתיק <b>סורק</b> — ואתה יכול להיכנס לכל איתות בתיק שבחרת למעלה.</div>
    <div class="pcards">${card("Signals scored", st.n)}${card("Hit target", st.win == null ? "—" : st.win + "%", st.win >= 50 ? "up" : st.win == null ? "" : "dn")}
    ${card("Avg R", st.avg_r == null ? "—" : (st.avg_r >= 0 ? "+" : "") + st.avg_r + "R", st.avg_r >= 0 ? "up" : "dn")}${card("Open", st.open)}
    ${card("Scanner book", `${usd(bk.equity)} <small>(${bk.ret >= 0 ? "+" : ""}${bk.ret}%)</small>`, bk.ret >= 0 ? "up" : "dn")}</div>
    <div class="rpbar"><div class="seg sigf">${[["open", "Open"], ["all", "All"], ["done", "Closed"]].map(([k, l]) => `<button class="${f === k ? "on" : ""}" onclick="sigFilter('${k}')">${l}</button>`).join("")}</div>
    <span class="sp"></span><span class="mut">${sc.running ? "⏳ scanning…" : "next scan in " + Math.ceil(sc.next / 60) + "m"}</span>
    <button class="xx tgl ${bk.agents ? "on" : ""}" onclick="sigAgents(${bk.agents ? 0 : 1})">${bk.agents ? "● Agents take signals" : "○ Agents off"}</button>
    <button class="ap" onclick="sigScan()" ${sc.running || S._sl ? "disabled" : ""}>🔭 Scan now</button></div>`;
  if (sc.err) h += `<div class="emptyrow dn">${esc(sc.err)}</div>`;
  const rows = g.signals.filter(s => f === "all" || (f === "open" ? s.status === "open" : s.status !== "open"));
  if (!rows.length) {
    h += `<div class="emptyrow" dir="rtl">${f === "open" ? "אין כרגע איתות פתוח — השוק לא נתן הסכמה מספקת. הסורק ימשיך לחפש." : "אין עדיין איתותים סגורים."}</div>`;
    if (sc.cands && sc.cands.length) h += `<div class="emptyrow" dir="rtl"><b>נבדקו בסריקה האחרונה:</b> ${sc.cands.map(c => `<span class="sgc">${esc(c.coin)} <i class="${c.chg >= 0 ? "up" : "dn"}">${c.chg >= 0 ? "+" : ""}${c.chg}%</i> · ${esc(c.trigger)}</span>`).join(" ")}</div>`;
    return h;
  }
  h += `<div class="sgl">` + rows.map(s => {
    const [stl, stc] = SIG_ST[s.status] || [s.status, ""], open = s.status === "open";
    return `<div class="sgcard ${open ? "" : "done"}"><div class="sgh"><b class="side ${s.side > 0 ? "l" : "s"}">${s.side > 0 ? "▲ LONG" : "▼ SHORT"}</b>
      <b class="sgcoin" onclick="openChart('${esc(s.coin)}')">${esc(s.coin)}</b><span class="mut">${sigAgo(s.ts)} ago · <bdi>${esc(s.trigger || "")}</bdi> · 24h ${s.chg24 >= 0 ? "+" : ""}${s.chg24}%</span>
      <span class="sp"></span><span class="sgst ${stc}">${stl}${s.r != null && !open ? ` ${s.r >= 0 ? "+" : ""}${s.r}R` : ""}</span></div>
      <div class="sglv"><span>Entry <b class="num">${fmt(s.entry)}</b></span><span>SL <b class="num dn">${fmt(s.sl)}</b></span><span>TP <b class="num up">${fmt(s.tp)}</b></span>
        <span>R:R <b>${s.rr}</b></span><span>Strength <b>${s.strength}%</b></span><span>Agree <b>${s.agree}/${s.n_agents}</b></span></div>
      <div class="sgwhy" dir="rtl">${s.reasons.map(r => `<span title="${esc(r.say)}">${esc(r.name)} ${r.conf}%</span>`).join("")}</div>
      <div class="sgb">${s.agent_pos ? `<span class="agp" style="background:${COL.scanner}">agents in</span>` : ""}${s.your_pos ? `<span class="agp" style="background:${COL.you}">you in</span>` : ""}
        <span class="sp"></span>${!(S.snap.watchlist || []).includes(s.coin) ? `<button class="xx" onclick="sigWatch('${esc(s.coin)}')">+ Watch</button>` : ""}
        ${open && !s.your_pos ? `<button class="${s.side > 0 ? "bu" : "s"} sgtake" onclick="sigTake(${s.id})">${s.side > 0 ? "BUY" : "SELL"} $${S.amount} ×${S.lev}</button>` : ""}</div></div>`;
  }).join("") + `</div>`;
  return h;
}
function sigFilter(k) { S.sigf = k; paintBottom(); }
async function sigScan() { S.sig && (S.sig.state.running = true); paintBottom(); await loadSig(true); }
async function sigAgents(on) {
  try { await api(`/api/portfolios/5/agents?on=${on}`, { method: "POST" }); } catch (e) {}
  S.sig = null; loadSig();
}
async function sigTake(id) {
  const s = S.sig.signals.find(z => z.id === id); if (!s) return;
  if (!confirm(`${s.side > 0 ? "BUY" : "SELL"} ${s.coin} — $${S.amount} × ${S.lev}\nבמחיר הנוכחי, עם אותו מרחק סטופ ויעד כמו באיתות.\nלתיק: ${(S.snap.portfolios || []).find(p => p.id === S.pf)?.name || S.pf}`)) return;
  try { await api(`/api/signals/${id}/take?pf=${S.pf}&amount=${S.amount}&lev=${S.lev}`, { method: "POST" }); NOTE.toast(`✅ נכנסת לאיתות · ${s.coin}`, "", "info", s.coin); }
  catch (e) { alert("לא נפתחה עסקה: " + (e.detail || e.error || "")); }
  S.sig = null; await poll(); loadSig();
}
async function sigWatch(coin) {
  try { await api("/api/watchlist", { method: "POST", body: JSON.stringify({ coins: (S.snap.watchlist || []).concat(coin) }) }); } catch (e) { alert(e.detail || "error"); }
  await poll(); paintBottom();
}

Object.assign(window, { signalsView, sigFilter, sigScan, sigAgents, sigTake, sigWatch });
