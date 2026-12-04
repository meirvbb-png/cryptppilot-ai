/* CoinPilot v9: screens + bottom nav, mini bar, portfolios, watchlist editor, size calculator,
   analysts leaderboard, history replay, daily summary, dark mode. Loaded before app.js (uses its globals at call time). */
"use strict";

/* ---------- small modal ---------- */
function modal(html, cls) {
  let m = document.getElementById("cpmodal");
  if (!m) { m = document.createElement("div"); m.id = "cpmodal"; document.body.appendChild(m); m.addEventListener("click", e => { if (e.target === m) modalClose(); }); }
  m.className = "on " + (cls || "");
  m.innerHTML = `<div class="mbox"><button class="mx" onclick="modalClose()">✕</button>${html}</div>`;
  return m;
}
function modalClose() { const m = document.getElementById("cpmodal"); if (m) m.className = ""; }

/* ---------- theme ---------- */
function setTheme(t) {
  S.theme = t; LS.set("theme", t);
  document.documentElement.classList.toggle("dark", t === "dark");
  const mt = document.querySelector('meta[name="theme-color"]'); if (mt) mt.content = t === "dark" ? "#0e1118" : "#131722";
  if (S.snap) paintMini();
}

/* ---------- screens ---------- */
function setScreen(k, quiet) {
  if (!SCREENS[k] && k !== "all") k = "trade";
  S.screen = k; LS.set("screen", k);
  document.body.dataset.screen = k;
  const tabs = screenTabs(); if (!tabs.some(t => t[0] === S.bp)) S.bp = tabs[0][0];
  const nav = $("#bnav");
  if (nav) nav.innerHTML = Object.entries(SCREENS).map(([key, [ic, l]]) => `<button class="${S.screen === key ? "on" : ""}" onclick="setScreen('${key}')"><i>${ic}</i><span>${l}</span></button>`).join("");
  if (!quiet) { window.scrollTo(0, 0); if (S.snap) { const g = $("#grid"); if (g) g.dataset.key = ""; paint(); } }
}

/* ---------- portfolios ---------- */
async function setPf(id) {
  id = +id || 1; if (id === S.pf) return;
  S.pf = id; LS.set("pf", id); S.stats = null; S.jr = null; S.eqHist = []; S.cv = {}; S.daily = null;
  const g = $("#grid"); if (g) g.dataset.key = "";
  await poll();
}
function pfName(p) { return `${p.name}${p.fixed ? "" : ""}`; }
function paintMini() {
  const s = S.snap, a = s.account, P = s.portfolios || [];
  const ret = a.start ? (a.equity / a.start - 1) * 100 : 0;
  $("#mini").innerHTML = `
    <select class="pfsel" onchange="setPf(this.value)" title="Portfolio">${P.map(p => `<option value="${p.id}" ${p.id === S.pf ? "selected" : ""}>💼 ${esc(p.name)} · ${esc(p.style)}</option>`).join("")}</select>
    <span class="mv bal"><small>Balance</small><b class="num">${usd(a.balance)}</b></span>
    <span class="mv"><small>Equity</small><b class="num ${ret >= 0 ? "up" : "dn"}">${usd(a.equity)} <em>${ret >= 0 ? "+" : ""}${ret.toFixed(2)}%</em></b></span>
    <span class="mv"><small>Open P&amp;L</small><b class="num ${a.upnl >= 0 ? "up" : "dn"}">${sgn(a.upnl)}</b></span>
    <span class="sp"></span>
    <span class="dsk scr">${["all", ...Object.keys(SCREENS)].map(k => `<button class="${S.screen === k ? "on" : ""}" onclick="setScreen('${k}')">${k === "all" ? "▦ All" : SCREENS[k][0] + " " + SCREENS[k][1]}</button>`).join("")}</span>
    <button class="thm" title="Dark / light" onclick="setTheme(S.theme === 'dark' ? 'light' : 'dark')">${S.theme === "dark" ? "☀️" : "🌙"}</button>`;
}
function pfTable() {
  const P = (S.snap.portfolios || []);
  return `<div class="emptyrow" style="padding:7px 10px"><b>Portfolios side by side</b> — same live market, one book per strategy (agents only), plus your main book</div>
  <table class="rt pft"><tr><th>Portfolio</th><th>Style</th><th>Equity</th><th>Return</th><th>Open</th><th>Closed</th><th>Win %</th><th>Max DD</th><th>Agents</th><th></th></tr>` +
    P.map(p => `<tr class="${p.id === S.pf ? "pfon" : ""}" onclick="setPf(${p.id})"><td data-l="" class="sy"><b>💼 ${esc(p.name)}</b></td><td data-l="Style">${esc(p.style)}</td>
      <td data-l="Equity" class="num">${usd(p.equity)}</td><td data-l="Return" class="num pl ${p.ret >= 0 ? "up" : "dn"}">${p.ret >= 0 ? "+" : ""}${p.ret}%</td>
      <td data-l="Open" class="num">${p.open}</td><td data-l="Closed" class="num">${p.n}</td><td data-l="Win %" class="num">${p.n ? p.win + "%" : "—"}</td>
      <td data-l="Max DD" class="num dn">${p.max_dd ? "-" + usd(p.max_dd) : "—"}</td>
      <td data-l="Agents"><button class="xx tgl ${p.agents ? "on" : ""}" onclick="event.stopPropagation();pfAgents(${p.id},${p.agents ? 0 : 1})">${p.agents ? "● trading" : "○ off"}</button></td>
      <td class="cx">${p.id === S.pf ? `<b style="color:#2962ff">viewing</b>` : `<button class="xx" onclick="event.stopPropagation();setPf(${p.id})">Open ›</button>`}</td></tr>`).join("") + `</table>`;
}
async function pfAgents(id, on) { try { await api(`/api/portfolios/${id}/agents?on=${on}`, { method: "POST" }); } catch (e) {} await poll(); }

/* ---------- daily summary ---------- */
async function loadDaily() {
  if (S._dl) return; S._dl = true;
  try { S.daily = await api(`/api/daily?pf=${S.pf}`); S.daily.t = Date.now(); } catch (e) {}
  S._dl = false; if (S.bp === "day") paintBottom();
}
function dailyCard(d) {
  const tr = (r, l) => r ? `<div class="dbw"><small>${l}</small>${coinIc(r.coin)}<b>${esc(r.coin)}</b> <span class="side ${r.side > 0 ? "l" : "s"}">${r.side > 0 ? "Long" : "Short"}</span> <b class="num ${r.pnl >= 0 ? "up" : "dn"}">${sgn(r.pnl)}</b> <span class="mut">${esc(r.agent)}</span></div>` : "";
  return `<div class="dcard">
    <div class="dh"><b>☀️ Yesterday · ${esc(d.day)}</b><span class="sp"></span><span class="mut">${esc((S.snap.portfolios || []).find(p => p.id === d.pf)?.name || "")}</span></div>
    <div class="dbig num ${d.pnl >= 0 ? "up" : "dn"}">${sgn(d.pnl)} <small>(${d.change_pct >= 0 ? "+" : ""}${d.change_pct}%)</small></div>
    <div class="dg">
      <span><small>Closed</small><b>${d.n}</b></span><span><small>Win rate</small><b>${d.n ? d.win + "%" : "—"}</b></span>
      <span><small>You</small><b class="${d.you.pnl >= 0 ? "up" : "dn"}">${d.you.n} · ${sgn(d.you.pnl)}</b></span>
      <span><small>Agents</small><b class="${d.agents.pnl >= 0 ? "up" : "dn"}">${d.agents.n} · ${sgn(d.agents.pnl)}</b></span>
      <span><small>Equity now</small><b>${usd(d.equity)}</b></span></div>
    ${d.discipline && d.discipline.score != null ? `<div class="dbw"><small>Discipline</small><b class="dsc g${d.discipline.grade}">${d.discipline.score}/100 · ${d.discipline.grade}</b>${d.discipline.yesterday != null ? ` <span class="mut">yesterday ${d.discipline.yesterday}</span>` : ""}</div>` : ""}
    ${tr(d.best, "Best")}${d.worst && d.n > 1 ? tr(d.worst, "Worst") : ""}
    <div class="dtips" dir="rtl"><b>🧠 המאמן ממליץ</b><ul>${d.tips.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div></div>`;
}
function dailyView() {
  const d = S.daily;
  if (!d || Date.now() - d.t > 60000 || d.pf !== S.pf) loadDaily();
  return (d ? dailyCard(d) : `<div class="emptyrow">Loading yesterday's summary…</div>`) + pfTable();
}
async function dailyPopup() {
  const key = new Date().toISOString().slice(0, 10);
  if (LS.get("dailySeen", "") === key || S._dp) return;
  S._dp = true;
  try {
    const d = await api(`/api/daily?pf=${S.pf}`);
    LS.set("dailySeen", key);
    if (!d.n && !d.opened) return;                      // nothing happened yesterday: don't interrupt
    modal(dailyCard(d) + `<div style="text-align:center;margin-top:10px"><button class="ap2" onclick="modalClose();setScreen('account')">Open Account ›</button></div>`, "daily");
  } catch (e) { S._dp = false; }
}

/* ---------- watchlist editor ---------- */
function wlOpen() {
  S.wl = (S.snap.watchlist || []).slice();
  wlPaint();
}
function wlPaint() {
  modal(`<h3>✎ Watchlist</h3><div class="mut" style="margin-bottom:8px">The coins the agents research and trade. Order = order on screen.</div>
    <div class="wl">${S.wl.map((c, i) => `<div class="wlr">${coinIc(c)}<b>${esc(c)}</b><span class="sp"></span>
      <button ${i ? "" : "disabled"} onclick="wlMove(${i},-1)">↑</button><button ${i < S.wl.length - 1 ? "" : "disabled"} onclick="wlMove(${i},1)">↓</button>
      <button class="del" onclick="wlDel(${i})">✕</button></div>`).join("")}</div>
    <div class="wladd"><input id="wlin" placeholder="Add coin: e.g. LINK, WIF, TAO" onkeydown="if(event.key==='Enter')wlAdd()"><button onclick="wlAdd()">＋ Add</button></div>
    <div class="wlmsg" id="wlmsg"></div>
    <div class="mfoot"><button class="ap2" onclick="wlReset()">Default list</button><span class="sp"></span><button class="ap" onclick="wlSave()">Save</button></div>`, "wlm");
}
function wlMove(i, d) { const j = i + d; [S.wl[i], S.wl[j]] = [S.wl[j], S.wl[i]]; wlPaint(); }
function wlDel(i) { if (S.wl.length > 1) S.wl.splice(i, 1); wlPaint(); }
function wlAdd() {
  const v = ($("#wlin").value || "").toUpperCase().replace(/[^A-Z0-9]/g, "").replace(/USDT$/, "");
  if (v && !S.wl.includes(v)) S.wl.push(v);
  wlPaint(); setTimeout(() => { const i = $("#wlin"); if (i) i.focus(); }, 0);
}
async function wlReset() { try { const d = await api("/api/watchlist"); S.wl = d.default.slice(); wlPaint(); } catch (e) {} }
async function wlSave() {
  $("#wlmsg").textContent = "Checking live prices…";
  try { await api("/api/watchlist", { method: "POST", body: JSON.stringify({ coins: S.wl }) }); modalClose(); const g = $("#grid"); if (g) g.dataset.key = ""; await poll(); }
  catch (e) { $("#wlmsg").textContent = e.detail || e.error || "Error"; }
}

/* ---------- position size calculator ---------- */
function calcOpen(coin) {
  const C = S.calc = S.calc || { side: "long", risk: S.risk || 1, lev: S.lev || 5 };
  C.coin = coin || S.pin || (S.snap.watchlist || ["BTC"])[0];
  modal(`<h3>🧮 Position size</h3><div class="mut" style="margin-bottom:8px">How much to put in so that if the stop is hit you lose exactly the % you choose.</div>
    <div class="cgrid">
      <label>Coin <select id="ccoin">${(S.snap.coins || []).map(c => `<option ${c.coin === C.coin ? "selected" : ""}>${esc(c.coin)}</option>`).join("")}</select></label>
      <label>Side <select id="cside"><option value="long" ${C.side === "long" ? "selected" : ""}>Long / BUY</option><option value="short" ${C.side === "short" ? "selected" : ""}>Short / SELL</option></select></label>
      <label>Risk % of portfolio <input id="crisk" type="number" step="0.5" min="0.1" max="10" value="${C.risk}"></label>
      <label>Leverage <select id="clev">${[1, 2, 3, 5, 10, 20].map(l => `<option ${l == C.lev ? "selected" : ""}>${l}</option>`).join("")}</select></label>
    </div><div id="cres" class="cres">…</div>`, "calcm");
  ["ccoin", "cside", "crisk", "clev"].forEach(id => $("#" + id).addEventListener("change", calcRun));
  calcRun();
}
async function calcRun() {
  const C = S.calc; C.coin = $("#ccoin").value; C.side = $("#cside").value; C.risk = parseFloat($("#crisk").value) || 1; C.lev = +$("#clev").value;
  const box = $("#cres"); box.innerHTML = "…";
  try {
    const r = await api(`/api/size/${C.coin}?side=${C.side}&risk=${C.risk}&lev=${C.lev}&pf=${S.pf}`); C.r = r;
    const row = (l, v, c) => `<div class="cr"><span>${l}</span><b class="num ${c || ""}">${v}</b></div>`;
    box.innerHTML = row("Entry (now)", fmt(r.price)) + row("Stop loss", `${fmt(r.sl)} <small>(-${r.sl_pct}%)</small>`, "dn") + row("Take profit", `${fmt(r.tp)} <small>(${r.rr}R)</small>`, "up")
      + `<div class="csep"></div>` + row("Put in (margin)", usd(r.margin)) + row("Position size", `${usd(r.notional)} <small>· ${fmt(r.qty)} ${esc(r.coin)}</small>`)
      + row("If the stop hits you lose", "-" + usd(r.risk_usd), "dn") + row("If the target hits you make", "+" + usd(r.gain_usd), "up")
      + row("Liquidation price", fmt(r.liq) + (r.liq_before_stop ? " ⚠️ before your stop!" : ""), r.liq_before_stop ? "dn" : "")
      + (r.capped ? `<div class="cwarn">Not enough free money for ${C.risk}% risk — size capped at your free ${usd(r.free)}.</div>` : "")
      + `<div class="mfoot"><button class="ap2" onclick="calcUse()">Use ${C.risk}% risk for my trades</button><span class="sp"></span>
         <button class="${C.side === "long" ? "bu" : "s"} cbig" onclick="calcTrade()">${C.side === "long" ? "BUY" : "SELL"} ${esc(C.coin)} · ${usd(r.margin)} ×${C.lev}</button></div>`;
  } catch (e) { box.innerHTML = `<div class="cwarn">${esc(e.detail || e.error || "error")}</div>`; }
}
function calcUse() { const C = S.calc; S.amode = "risk"; S.risk = C.risk; S.lev = C.lev; LS.set("amode", "risk"); LS.set("risk", C.risk); LS.set("lev", C.lev); modalClose(); paint(); }
async function calcTrade() {
  const C = S.calc;
  try { await api(`/api/room/open/${C.coin}?side=${C.side}&risk=${C.risk}&lev=${C.lev}&pf=${S.pf}`, { method: "POST" }); modalClose(); S.pin = C.coin; S.bp = "mine"; await poll(); }
  catch (e) { alert("לא נפתחה עסקה: " + (e.detail || e.error || "")); }
}

/* ---------- analysts leaderboard ---------- */
async function loadAna() {
  if (S._al) return; S._al = true;
  try { S.ana = await api("/api/analysts"); S.ana.t = Date.now(); } catch (e) {}
  S._al = false; if (S.bp === "ana") paintBottom();
}
function analystsView() {
  const a = S.ana;
  if (!a || Date.now() - a.t > 60000) loadAna();
  if (!a) return `<div class="emptyrow">Loading leaderboard…</div>`;
  const rows = a.board;
  let h = `<div class="emptyrow" style="padding:7px 10px"><b>🏆 Analysts leaderboard</b> · scored on ${a.trades} closed agent trades · "right" = voted with a winner or against a loser.
    Switch off an analyst and it stops voting on new trades.</div>
    <div class="emptyrow autow" style="padding:7px 10px"><button class="xx tgl ${a.auto ? "on" : ""}" onclick="anaAuto(${a.auto ? 0 : 1})">${a.auto ? "● Auto-weight ON" : "○ Auto-weight OFF"}</button>
      <span class="mut">${a.auto ? `Analysts who are right more often get a bigger vote (0.4×–1.6×), after ${a.min_votes} scored votes each.` : "Every analyst votes with the same weight."}</span></div>`;
  h += `<table class="rt ana"><tr><th>#</th><th>Analyst</th><th>Accuracy</th><th>Votes</th><th>Won when it agreed</th><th>P&amp;L if you followed it</th><th>Vote weight</th><th>Votes on trades</th></tr>` +
    rows.map((r, i) => `<tr class="${r.off ? "offr" : ""}"><td data-l="" class="sy"><b>${r.acc == null ? "·" : ["🥇", "🥈", "🥉"][i] || i + 1}</b> <b>${esc(r.name)}</b></td>
      <td data-l="Accuracy" class="num pl ${r.acc == null ? "" : r.acc >= 50 ? "up" : "dn"}">${r.acc == null ? "no data yet" : r.acc + "%"} ${r.acc != null ? `<span class="accbar"><i style="width:${r.acc}%"></i></span>` : ""}</td>
      <td data-l="Votes" class="num">${r.votes}</td><td data-l="Won when agreed" class="num">${r.with_n ? Math.round(100 * r.with_win / r.with_n) + "% of " + r.with_n : "—"}</td>
      <td data-l="If followed" class="num ${r.pnl >= 0 ? "up" : "dn"}">${r.votes ? sgn(r.pnl) : "—"}</td>
      <td data-l="Vote weight" class="num"><b class="${r.w > 1 ? "up" : r.w < 1 ? "dn" : ""}">×${(r.w || 1).toFixed(2)}</b>${r.votes < a.min_votes ? ` <span class="mut">(${r.votes}/${a.min_votes})</span>` : ""}</td>
      <td class="cx"><button class="xx tgl ${r.off ? "" : "on"}" onclick="anaToggle('${esc(r.name)}',${r.off ? 1 : 0})">${r.off ? "○ off" : "● voting"}</button></td></tr>`).join("") + `</table>`;
  return h;
}
async function anaAuto(on) {
  try { S.ana = await api(`/api/analysts/auto?on=${on}`, { method: "POST" }); S.ana.t = Date.now(); } catch (e) {}
  paintBottom();
}
async function anaToggle(name, on) {
  try { S.ana = await api(`/api/analysts/toggle?name=${encodeURIComponent(name)}&on=${on}`, { method: "POST" }); S.ana.t = Date.now(); }
  catch (e) { alert(e.detail || e.error || "error"); }
  paintBottom();
}

/* ---------- replay: how the agents would have traded a past date ---------- */
function replayView() {
  const R = S.rp || (S.rp = { coin: (S.snap.watchlist || ["BTC"])[0], style: S.snap.style || "day", date: new Date(Date.now() - 8 * 864e5).toISOString().slice(0, 10) });
  let h = `<div class="rpbar"><b>⏪ Replay</b>
    <select id="rpc">${(S.snap.watchlist || []).map(c => `<option ${c === R.coin ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
    <input type="date" id="rpd" value="${R.date}" max="${new Date(Date.now() - 864e5).toISOString().slice(0, 10)}">
    <select id="rps">${STYLES.map(([k]) => `<option ${k === R.style ? "selected" : ""}>${k}</option>`).join("")}</select>
    <button class="ap" onclick="replayRun()">▶ Run</button><span class="mut">${{ scalp: "2 days", day: "7 days", swing: "30 days" }[R.style] || ""} from that date · $100 start</span></div>`;
  if (R.busy) return h + `<div class="emptyrow">⏳ Rewinding the market and letting the analysts trade it bar by bar…</div>`;
  if (R.err) return h + `<div class="emptyrow dn">${esc(R.err)}</div>`;
  const d = R.d; if (!d) return h + `<div class="emptyrow">Pick a coin and a past date — see what the agents would have done, trade by trade.</div>`;
  const m = d.summary, card = (l, v, c) => `<div class="pc"><span>${l}</span><b class="num ${c || ""}">${v}</b></div>`;
  h += `<div class="pcards">${card("Trades", m.n)}${card("Win rate", m.n ? m.win + "%" : "—")}${card("Result on $100", sgn(m.pnl), m.pnl >= 0 ? "up" : "dn")}${card("Avg R", (m.avg_r >= 0 ? "+" : "") + m.avg_r + "R")}${card("Max DD", "-" + m.max_dd + "%", "dn")}${card("Just holding", (m.hold >= 0 ? "+" : "") + m.hold + "%", m.hold >= 0 ? "up" : "dn")}</div>`;
  h += `<div class="rpwrap"><canvas id="rpcv"></canvas></div>`;
  h += d.trades.length ? `<table class="rt"><tr><th>Opened</th><th>Side</th><th>Entry</th><th>Exit</th><th>Why</th><th>Agreed</th><th>R</th><th>P&amp;L</th></tr>` +
    d.trades.map(t => `<tr class="done"><td data-l="" class="st mut">${new Date(t.ts * 1000).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
      <td data-l="Side" class="side ${t.side > 0 ? "l" : "s"}">${t.side > 0 ? "Long" : "Short"}</td><td data-l="Entry" class="num">${fmt(t.entry)}</td><td data-l="Exit" class="num">${fmt(t.exit)}</td>
      <td data-l="Why" dir="auto">${esc(t.why)}</td><td data-l="Agreed" class="num">${t.agree}/5</td><td data-l="R" class="num">${t.r >= 0 ? "+" : ""}${t.r}R</td>
      <td data-l="P&amp;L" class="num pl ${t.pnl >= 0 ? "up" : "dn"}">${sgn(t.pnl)}</td></tr>`).join("") + `</table>`
    : `<div class="emptyrow">The analysts found no trade they agreed on in this window (${d.decisions} checks, ${d.vetoes} skeptic vetoes).</div>`;
  h += `<div class="emptyrow mut" dir="rtl" style="font-size:11px">${esc(d.note)}</div>`;
  return h;
}
async function replayRun() {
  const R = S.rp; R.coin = $("#rpc").value; R.date = $("#rpd").value; R.style = $("#rps").value; R.busy = true; R.err = ""; paintBottom();
  try { R.d = await api(`/api/replay/${R.coin}?date=${R.date}&style=${R.style}`); }
  catch (e) { R.err = e.detail || e.error || "error"; R.d = null; }
  R.busy = false; paintBottom();
}
function drawReplay() {
  const cv = $("#rpcv"), d = S.rp && S.rp.d; if (!cv || !d) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr; const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0);
  const K = d.candles; if (K.length < 2) return;
  const AXW = 56, mn = Math.min(...K.map(k => k[3])), mx = Math.max(...K.map(k => k[2])), pd = (mx - mn) * 0.05;
  const Y = p => 8 + (mx + pd - p) / (mx - mn + 2 * pd) * (h - 16), cw = (w - AXW) / K.length, X = i => i * cw + cw / 2, bw = Math.max(1, cw * 0.7);
  const sec = K[1][0] - K[0][0], I = ts => tsIndex(K, ts, sec);
  x.fillStyle = "#787b86"; x.font = "10px sans-serif";
  for (let i = 0; i <= 4; i++) { const p = mn + (mx - mn) * i / 4; x.fillText(fmt(p), w - AXW + 4, Y(p) + 3); x.strokeStyle = "#f0f3fa"; x.beginPath(); x.moveTo(0, Y(p)); x.lineTo(w - AXW, Y(p)); x.stroke(); }
  const s0 = X(I(d.start)); x.fillStyle = "#2962ff10"; x.fillRect(s0, 0, w - AXW - s0, h);
  K.forEach((k, i) => { const up = k[4] >= k[1], c = up ? "#089981" : "#f23645"; x.strokeStyle = c; x.fillStyle = c;
    x.beginPath(); x.moveTo(X(i), Y(k[2])); x.lineTo(X(i), Y(k[3])); x.stroke(); const a = Y(k[1]), b = Y(k[4]); x.fillRect(X(i) - bw / 2, Math.min(a, b), bw, Math.max(1, Math.abs(b - a))); });
  d.trades.forEach(t => {
    const a = X(I(t.ts)), b = X(I(t.exit_ts)), win = t.pnl >= 0;
    x.fillStyle = win ? "#08998122" : "#f2364522"; x.fillRect(a, Math.min(Y(t.entry), Y(t.exit)), Math.max(2, b - a), Math.abs(Y(t.exit) - Y(t.entry)) || 2);
    x.strokeStyle = win ? "#089981" : "#f23645"; x.lineWidth = 1.5; x.beginPath(); x.moveTo(a, Y(t.entry)); x.lineTo(b, Y(t.exit)); x.stroke(); x.lineWidth = 1;
    x.fillStyle = t.side > 0 ? "#2962ff" : "#f23645"; const yy = Y(t.entry); x.beginPath();
    if (t.side > 0) { x.moveTo(a, yy - 6); x.lineTo(a - 5, yy + 3); x.lineTo(a + 5, yy + 3); } else { x.moveTo(a, yy + 6); x.lineTo(a - 5, yy - 3); x.lineTo(a + 5, yy - 3); } x.fill();
  });
  x.fillStyle = "#787b86"; x.fillText(`${d.coin} · ${d.tf} · shaded = replay window · ▲ long ▼ short`, 6, h - 4);
}

Object.assign(window, { modal, modalClose, setTheme, setScreen, setPf, pfAgents, wlOpen, wlMove, wlDel, wlAdd, wlReset, wlSave,
  calcOpen, calcRun, calcUse, calcTrade, anaToggle, anaAuto, replayRun, loadDaily });
