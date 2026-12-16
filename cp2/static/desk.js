/* Paper desk. Reads /api/desk and /api/desk/explain. It never calls the trade routes. */
"use strict";
const $ = (s, el) => (el || document).querySelector(s);
const replay = new URLSearchParams(location.search).get("replay") === "1";
const charts = new Map();
const chat = [];

const money = v => (v < 0 ? "-$" : "$") + Math.abs(+v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const px = p => {
  p = +p;
  if (!isFinite(p)) return "—";
  const d = Math.abs(p) >= 1000 ? 1 : Math.abs(p) >= 1 ? 2 : Math.abs(p) >= 0.01 ? 4 : 6;
  return p.toLocaleString("en-US", { maximumFractionDigits: d });
};
const when = t => new Date(t * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

async function api(path, opt, retry) {
  const r = await fetch(path, Object.assign({ credentials: "same-origin" }, opt || {}));
  if (r.status === 401 && !retry) {
    $("#login").hidden = false;
    const code = await new Promise(resolve => {
      $("#login-form").onsubmit = e => { e.preventDefault(); resolve($("#code").value.trim()); };
    });
    const lr = await fetch("/api/login", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: code }),
    });
    if (!lr.ok) {
      $("#login-err").hidden = false;
      $("#login-err").textContent = "Wrong code";
      return api(path, opt, false);
    }
    $("#login").hidden = true;
    return api(path, opt, true);
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ("error " + r.status));
  return j;
}

function renderSummary(s) {
  if (!s) { $("#sum").innerHTML = ""; return; }
  const dd = +s.drawdown_pct;
  const heatClass = s.heat_pct >= s.heat_cap ? "bad" : s.heat_pct > s.heat_cap * 0.7 ? "hot" : "";
  $("#sum").innerHTML = `
    <span>Equity <b>${money(s.equity)}</b></span>
    <span>Drawdown <b class="${dd > 0 ? "dn" : ""}">${dd.toFixed(2)}%</b></span>
    <span>Heat <b class="${heatClass}">${(+s.heat_pct).toFixed(1)} / ${s.heat_cap}%</b></span>
    <span>Open <b>${s.open}</b></span>`;
}

function renderAgents(list) {
  $("#agents").innerHTML = (list || []).map(a => `
    <article class="agent ${a.tone || "info"}">
      <div class="row"><b>${a.name}</b><span class="sig">${a.signal || ""}</span></div>
      <p>${a.reason || a.status || ""}</p>
    </article>`).join("") || `<div class="empty">No agents.</div>`;
}

function renderPositions(rows) {
  $("#positions").innerHTML = (rows || []).length ? rows.map(p => {
    const side = p.side > 0 ? "LONG" : "SHORT";
    return `<div class="pos">
      <div class="row"><b>${p.coin}</b><span class="tag ${p.side > 0 ? "buy" : "sell"}">${side}</span><span class="mono ${p.upnl >= 0 ? "up" : "dn"}">${money(p.upnl)} · ${p.r > 0 ? "+" : ""}${p.r}R</span></div>
      <div class="mono">Entry ${px(p.entry)} · Stop ${px(p.sl)}${p.tp ? " · TP " + px(p.tp) : ""} · x${p.lev}</div>
    </div>`;
  }).join("") : `<div class="empty">No open paper positions.</div>`;
}

function renderFeed(rows) {
  $("#feed").innerHTML = (rows || []).length ? rows.slice(0, 40).map(e => `
    <div class="ev"><time>${when(e.ts)}</time><span class="mod">${e.module || e.kind || ""} · ${e.action || ""}</span> ${e.coin ? e.coin + " — " : ""}${e.text || ""}</div>`).join("")
    : `<div class="empty">No events yet.</div>`;
}

function decimals(last) {
  const a = Math.abs(last || 1);
  return a >= 1000 ? 1 : a >= 1 ? 2 : a >= 0.01 ? 4 : 6;
}

function renderCharts(list) {
  const root = $("#charts");
  const seen = new Set();
  (list || []).forEach(spec => {
    seen.add(spec.coin);
    let pane = document.getElementById("pane-" + spec.coin);
    if (!pane) {
      pane = document.createElement("article");
      pane.className = "pane";
      pane.id = "pane-" + spec.coin;
      pane.innerHTML = `<header><b></b><span></span></header><div class="cv"></div>`;
      root.appendChild(pane);
    }
    const last = spec.candles.length ? spec.candles[spec.candles.length - 1].close : null;
    $("b", pane).textContent = spec.coin;
    $("span", pane).textContent = (last != null ? px(last) + " · " : "") + (spec.source || "");
    draw(pane, spec);
  });
  root.querySelectorAll(".pane").forEach(p => { if (!seen.has(p.id.slice(5))) p.remove(); });
}

function draw(pane, spec) {
  const L = window.LightweightCharts;
  const el = $(".cv", pane);
  let rec = charts.get(spec.coin);
  if (!rec) {
    const chart = L.createChart(el, {
      autoSize: true,
      layout: { background: { color: "#0e1524" }, textColor: "#8ea0c0", attributionLogo: false },
      grid: { vertLines: { color: "#152033" }, horzLines: { color: "#152033" } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: true },
    });
    const series = chart.addSeries(L.CandlestickSeries, {
      upColor: "#3dff9a", downColor: "#ff4d6d", borderVisible: false,
      wickUpColor: "#3dff9a", wickDownColor: "#ff4d6d",
    });
    rec = { chart, series, plugin: null, lines: [] };
    charts.set(spec.coin, rec);
  }
  const dec = decimals(spec.candles.length ? spec.candles[spec.candles.length - 1].close : 1);
  rec.series.applyOptions({ priceFormat: { type: "price", precision: dec, minMove: 1 / 10 ** dec } });
  rec.series.setData(spec.candles);
  try {
    if (!rec.plugin) rec.plugin = L.createSeriesMarkers(rec.series, spec.markers || []);
    else rec.plugin.setMarkers(spec.markers || []);
  } catch (e) { /* price lines still show the levels */ }
  rec.lines.forEach(l => rec.series.removePriceLine(l));
  rec.lines = (spec.lines || []).map(l => rec.series.createPriceLine({
    price: l.price, color: l.color, lineWidth: 1, lineStyle: l.title === "ENTRY" ? 0 : 2, title: l.title,
  }));
  rec.chart.timeScale().fitContent();
}

function renderChat() {
  $("#msgs").innerHTML = chat.map(m => `<div class="msg ${m.role === "user" ? "me" : ""}">${m.text}</div>`).join("");
  const box = $("#msgs");
  box.scrollTop = box.scrollHeight;
}

async function refresh() {
  const q = replay ? "?replay=1" : "?live=1";
  const d = await api("/api/desk" + q);
  $("#mode").textContent = d.replay ? "replay" : "paper";
  $("#banner").hidden = !d.replay;
  $("#banner").textContent = "Replay fixture. These candles and fills are not the live paper book, and this screen still cannot send an order.";
  renderSummary(d.summary);
  renderAgents(d.agents);
  renderPositions(d.positions);
  renderFeed(d.events);
  renderCharts(d.charts);
}

$("#ask").onsubmit = async e => {
  e.preventDefault();
  const q = $("#q").value.trim();
  if (!q) return;
  $("#q").value = "";
  chat.push({ role: "user", text: q });
  renderChat();
  try {
    const r = await api("/api/desk/explain", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q, replay: replay ? 1 : 0 }),
    });
    chat.push({ role: "agent", text: r.answer });
  } catch (err) {
    chat.push({ role: "agent", text: err.message });
  }
  renderChat();
};

refresh().catch(err => {
  if (!$("#login").hidden) return;
  $("#banner").hidden = false;
  $("#banner").textContent = err.message;
});
setInterval(() => { refresh().catch(() => {}); }, 20000);
