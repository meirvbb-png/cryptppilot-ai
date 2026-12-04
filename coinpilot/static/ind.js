/* CoinPilot — indicators (EMA, Bollinger, RSI, MACD), in-app alerts (toast + sound + vibration)
   and draggable SL/TP helpers shared by the small charts and the full-screen chart. No libraries. */
"use strict";
const IND = {
  on: (() => { try { return Object.assign({ ema: true, bb: false, rsi: false, macd: false }, JSON.parse(localStorage.getItem("cp_ind") || "{}")); } catch (e) { return { ema: true, bb: false, rsi: false, macd: false }; } })(),
  save() { try { localStorage.setItem("cp_ind", JSON.stringify(IND.on)); } catch (e) {} },
  oscs() { return ["rsi", "macd"].filter(k => IND.on[k]); },
  _cache: new WeakMap(),
  calc(K) {
    const hit = IND._cache.get(K); if (hit && hit.n === K.length && hit.last === K[K.length - 1][4]) return hit;
    const cl = K.map(k => k[4]), n = cl.length;
    const emaA = (v, p) => { const k = 2 / (p + 1); let e = v[0]; return v.map(z => (e = z * k + e * (1 - k))); };
    const d = { n, last: cl[n - 1], ema9: emaA(cl, 9), ema21: emaA(cl, 21), bbU: [], bbM: [], bbL: [], rsi: [], macd: [], sig: [], hist: [] };
    for (let i = 0; i < n; i++) {
      if (i < 19) { d.bbU.push(null); d.bbM.push(null); d.bbL.push(null); continue; }
      let s = 0, q = 0; for (let j = i - 19; j <= i; j++) { s += cl[j]; q += cl[j] * cl[j]; }
      const m = s / 20, sd = Math.sqrt(Math.max(0, q / 20 - m * m));
      d.bbM.push(m); d.bbU.push(m + 2 * sd); d.bbL.push(m - 2 * sd);
    }
    let ag = 0, al = 0;
    for (let i = 0; i < n; i++) {
      if (!i) { d.rsi.push(null); continue; }
      const ch = cl[i] - cl[i - 1], g = Math.max(0, ch), l = Math.max(0, -ch);
      if (i <= 14) { ag += g / 14; al += l / 14; d.rsi.push(i === 14 ? (al ? 100 - 100 / (1 + ag / al) : 100) : null); continue; }
      ag = (ag * 13 + g) / 14; al = (al * 13 + l) / 14;
      d.rsi.push(al ? 100 - 100 / (1 + ag / al) : 100);
    }
    const e12 = emaA(cl, 12), e26 = emaA(cl, 26);
    d.macd = e12.map((v, i) => v - e26[i]); d.sig = emaA(d.macd, 9); d.hist = d.macd.map((v, i) => v - d.sig[i]);
    IND._cache.set(K, d);
    return d;
  },
  /* overlays on the price pane: i runs over full-array indexes a..b, X(i) maps to the screen */
  overlay(x, d, a, b, X, Y) {
    const ln = (arr, col, wd, dash) => {
      x.strokeStyle = col; x.lineWidth = wd || 1.2; x.setLineDash(dash || []); x.beginPath(); let st = false;
      for (let i = a; i <= b; i++) { const v = arr[i]; if (v == null) { st = false; continue; } st ? x.lineTo(X(i), Y(v)) : x.moveTo(X(i), Y(v)); st = true; }
      x.stroke(); x.setLineDash([]); x.lineWidth = 1;
    };
    if (IND.on.bb) {
      x.fillStyle = "#2196f310"; x.beginPath(); let st = false;
      for (let i = a; i <= b; i++) if (d.bbU[i] != null) { st ? x.lineTo(X(i), Y(d.bbU[i])) : x.moveTo(X(i), Y(d.bbU[i])); st = true; }
      for (let i = b; i >= a; i--) if (d.bbL[i] != null) x.lineTo(X(i), Y(d.bbL[i]));
      x.closePath(); x.fill();
      ln(d.bbU, "#2196f3", 1); ln(d.bbL, "#2196f3", 1); ln(d.bbM, "#ff5252", 1, [3, 3]);
    }
    if (IND.on.ema) { ln(d.ema9, "#2962ff"); ln(d.ema21, "#ff9800"); }
  },
  /* one oscillator in the rect (top..top+hh) */
  osc(x, kind, d, a, b, X, x0, x1, top, hh, small) {
    x.save(); x.beginPath(); x.rect(x0, top, x1 - x0, hh); x.clip();
    x.strokeStyle = "#e0e3eb"; x.beginPath(); x.moveTo(x0, top + .5); x.lineTo(x1, top + .5); x.stroke();
    x.font = (small ? "8.5px" : "10px") + " -apple-system,sans-serif"; x.textBaseline = "top"; x.textAlign = "left";
    if (kind === "rsi") {
      const Yr = v => top + 2 + (100 - v) / 100 * (hh - 4);
      x.fillStyle = "#7e57c210"; x.fillRect(x0, Yr(70), x1 - x0, Yr(30) - Yr(70));
      x.strokeStyle = "#b2b5be"; x.setLineDash([3, 3]);
      [70, 30].forEach(v => { x.beginPath(); x.moveTo(x0, Yr(v)); x.lineTo(x1, Yr(v)); x.stroke(); }); x.setLineDash([]);
      x.strokeStyle = "#7e57c2"; x.lineWidth = 1.2; x.beginPath(); let st = false;
      for (let i = a; i <= b; i++) { const v = d.rsi[i]; if (v == null) continue; st ? x.lineTo(X(i), Yr(v)) : x.moveTo(X(i), Yr(v)); st = true; }
      x.stroke(); x.lineWidth = 1;
      const lv = d.rsi[b]; x.fillStyle = "#7e57c2"; x.fillText("RSI 14 " + (lv == null ? "" : lv.toFixed(1)), x0 + 4, top + 2);
    } else {
      let m = 0; for (let i = a; i <= b; i++) m = Math.max(m, Math.abs(d.macd[i]), Math.abs(d.sig[i]), Math.abs(d.hist[i]));
      m = m || 1; const Ym = v => top + hh / 2 - v / m * (hh / 2 - 3);
      const bw = Math.max(1, (X(a + 1) - X(a)) * 0.6);
      for (let i = a; i <= b; i++) { const v = d.hist[i]; x.fillStyle = v >= 0 ? (v >= (d.hist[i - 1] || 0) ? "#26a69a" : "#b2dfdb") : (v <= (d.hist[i - 1] || 0) ? "#ef5350" : "#ffcdd2"); x.fillRect(X(i) - bw / 2, Math.min(Ym(0), Ym(v)), bw, Math.max(1, Math.abs(Ym(v) - Ym(0)))); }
      [[d.macd, "#2962ff"], [d.sig, "#ff6d00"]].forEach(([arr, col]) => { x.strokeStyle = col; x.lineWidth = 1.1; x.beginPath(); for (let i = a; i <= b; i++) (i === a ? x.moveTo(X(i), Ym(arr[i])) : x.lineTo(X(i), Ym(arr[i]))); x.stroke(); });
      x.lineWidth = 1; x.fillStyle = "#2962ff"; x.fillText("MACD 12 26 9", x0 + 4, top + 2);
    }
    x.restore(); x.textBaseline = "alphabetic";
  },
};

/* ---------- indicator menu ---------- */
function indMenu(ev) {
  if (ev) ev.stopPropagation();
  let m = document.getElementById("indm");
  if (m) { m.remove(); return; }
  m = document.createElement("div"); m.id = "indm";
  const L = [["ema", "Moving averages · EMA 9 / 21"], ["bb", "Bollinger Bands · 20, 2"], ["rsi", "RSI · 14"], ["macd", "MACD · 12, 26, 9"]];
  m.innerHTML = `<div class="ih">ƒx Indicators</div>` + L.map(([k, l]) => `<label><input type="checkbox" data-k="${k}" ${IND.on[k] ? "checked" : ""}> ${l}</label>`).join("");
  m.addEventListener("click", e => e.stopPropagation());
  m.querySelectorAll("input").forEach(i => i.addEventListener("change", () => { IND.on[i.dataset.k] = i.checked; IND.save(); indRepaint(); }));
  const b = ev && ev.currentTarget ? ev.currentTarget.getBoundingClientRect() : { left: 20, bottom: 80 };
  m.style.left = Math.max(8, Math.min(window.innerWidth - 250, b.left)) + "px"; m.style.top = (b.bottom + 4) + "px";
  document.body.appendChild(m);
  setTimeout(() => document.addEventListener("click", function off() { const z = document.getElementById("indm"); if (z) z.remove(); document.removeEventListener("click", off); }), 0);
}
function indRepaint() {
  if (window.S && S.snap && window.paint) paint();
  if (typeof V !== "undefined" && V.open && window.vDraw) vDraw();
}

/* ---------- in-app alerts: toast + sound + vibration (no external services) ---------- */
const NOTE = {
  sound: (() => { try { return localStorage.getItem("cp_sound") !== "0"; } catch (e) { return true; } })(),
  ctx: null, last: null,
  unlock() { try { if (!NOTE.ctx) NOTE.ctx = new (window.AudioContext || window.webkitAudioContext)(); if (NOTE.ctx.state === "suspended") NOTE.ctx.resume(); } catch (e) {} },
  beep(kind) {
    if (!NOTE.sound) return;
    try {
      NOTE.unlock(); const c = NOTE.ctx; if (!c) return;
      const seq = { good: [660, 880, 1100], bad: [440, 330, 260], info: [880, 880], coach: [520, 700] }[kind] || [800];
      seq.forEach((f, i) => {
        const o = c.createOscillator(), g = c.createGain(), t = c.currentTime + i * 0.14;
        o.type = kind === "bad" ? "triangle" : "sine"; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.13);
        o.connect(g); g.connect(c.destination); o.start(t); o.stop(t + 0.14);
      });
    } catch (e) {}
  },
  toast(title, body, kind, coin) {
    let box = document.getElementById("toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; document.body.appendChild(box); }
    const t = document.createElement("div"); t.className = "toast " + (kind || "info");
    t.innerHTML = `<b></b><span dir="auto"></span><i>✕</i>`;
    t.querySelector("b").textContent = title; t.querySelector("span").textContent = body || "";
    t.addEventListener("click", e => { t.remove(); if (coin && e.target.tagName !== "I" && window.openChart) openChart(coin); });
    box.prepend(t);
    while (box.children.length > 4) box.lastChild.remove();
    setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 400); }, 9000);
  },
  fire(title, body, kind, coin) {
    NOTE.toast(title, body, kind, coin); NOTE.beep(kind);
    try { if (navigator.vibrate) navigator.vibrate(kind === "bad" ? [250, 100, 250] : kind === "good" ? [120, 60, 120] : [150]); } catch (e) {}
    try {
      if (document.hidden && "Notification" in window && Notification.permission === "granted" && navigator.serviceWorker)
        navigator.serviceWorker.ready.then(r => r.showNotification(title, { body, icon: "/static/icon-192.png", tag: "cp-" + Date.now() }));
    } catch (e) {}
  },
  /* look at new actions from the snapshot and alert on the ones about YOUR trades */
  check(actions) {
    if (!actions || !actions.length) return;
    const top = actions[0].id;
    if (NOTE.last == null) { NOTE.last = top; return; }
    actions.filter(a => a.id > NOTE.last && a.mine).reverse().forEach(a => {
      const c = a.coin || "", d = a.detail || "";
      if (a.verb === "סגר") {
        const win = /\+/.test(d.split("·").pop() || "");
        const r = a.tag === "TP" ? "🎯 TP hit" : a.tag === "SL" ? "🛑 Stop hit" : "Trade closed";
        NOTE.fire(`${r} · ${c}`, d, a.tag === "TP" || win ? "good" : "bad", c);
      } else if (a.verb === "לימיט מולא") NOTE.fire(`✅ Limit filled · ${c}`, d, "good", c);
      else if (a.verb === "לימיט פג") NOTE.fire(`⌛ Limit expired · ${c}`, "", "info", c);
      else if (a.verb === "התראת מחיר") NOTE.fire(`🔔 Price alert · ${c}`, d, "info", c);
      else if (a.verb === "בדק עסקה") NOTE.fire(`🧠 Coach · ${c} → ${({ keep: "keep", adjust: "adjust", close: "consider closing" })[a.tag] || a.tag}`, d, a.tag === "close" ? "bad" : "coach", c);
    });
    NOTE.last = Math.max(NOTE.last, top);
  },
  toggle() {
    NOTE.sound = !NOTE.sound; try { localStorage.setItem("cp_sound", NOTE.sound ? "1" : "0"); } catch (e) {}
    if (NOTE.sound) { NOTE.unlock(); NOTE.beep("info"); try { if ("Notification" in window && Notification.permission === "default") Notification.requestPermission(); } catch (e) {} }
    document.querySelectorAll(".sndbtn").forEach(b => (b.textContent = NOTE.sound ? "🔊" : "🔇"));
  },
};
window.addEventListener("pointerdown", () => NOTE.unlock(), { once: true });

/* ---------- price alerts ---------- */
async function addAlert(coin, px) {
  if (!coin) return;
  let last = px;
  if (last == null && window.S && S.snap) { const c = S.snap.coins.find(z => z.coin === coin); last = c && c.price; }
  const v = prompt(`🔔 Price alert for ${coin}USDT\nAlert me when the price reaches:`, last ? fmt(last).replace(/,/g, "") : "");
  if (v == null) return;
  const p = parseFloat(String(v).replace(/,/g, ""));
  if (!(p > 0)) { alert("מחיר לא תקין"); return; }
  try {
    await api(`/api/alerts?coin=${encodeURIComponent(coin)}&price=${p}`, { method: "POST" });
    NOTE.toast(`🔔 Alert set · ${coin}`, `@ ${fmt(p)}`, "info", coin);
  } catch (e) { alert("לא נוצרה התראה: " + (e.detail || e.error || "")); }
  if (window.poll) poll();
  if (typeof V !== "undefined" && V.open && window.vLoad) vLoad(false, true);
}
async function delAlert(id) { try { await api(`/api/alerts/${id}`, { method: "DELETE" }); } catch (e) {} if (window.poll) poll(); }

/* ---------- drag SL / TP lines ---------- */
/* hit-test: which of YOUR trade lines (sl / tp) is within `tol` px of y? */
function lineHit(list, Y, y, tol) {
  let best = null;
  (list || []).forEach(p => ["sl", "tp"].forEach(k => {
    if (p[k] == null) return; const d = Math.abs(Y(p[k]) - y);
    if (d <= tol && (!best || d < best.d)) best = { p, k, d };
  }));
  return best;
}
async function commitLine(p, k, val) {
  try {
    await api(`/api/room/adjust/${p.id}?sl=${k === "sl" ? val : 0}&tp=${k === "tp" ? val : 0}`, { method: "POST" });
    NOTE.toast(`${k.toUpperCase()} moved · ${p.coin || ""}`, `→ ${fmt(val)}`, "info");
  } catch (e) { alert("לא עודכן: " + (e.detail || e.error || "")); }
  if (window.poll) await poll();
  if (typeof V !== "undefined" && V.open && window.vLoad) vLoad(false, true);
}

Object.assign(window, { IND, indMenu, NOTE, addAlert, delAlert, lineHit, commitLine });

/* ---------- drawings (trend lines / levels), saved on the server per coin ---------- */
const DRAW = {};
function saveDraw(coin, items) {
  DRAW[coin] = items;
  fetch(`/api/draw/${encodeURIComponent(coin)}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ items }) }).catch(() => {});
}
function loadDrawOnce(coin, cb) {
  if (DRAW[coin] || loadDrawOnce.busy[coin]) return;
  loadDrawOnce.busy[coin] = 1;
  fetch(`/api/draw/${encodeURIComponent(coin)}`).then(r => r.json()).then(d => { DRAW[coin] = d.items || []; cb && cb(); }).catch(() => {});
}
loadDrawOnce.busy = {};
/* candle index (fractional, may be outside the loaded range) for a timestamp */
function tsIndex(K, ts, sec) {
  const n = K.length; if (!n) return 0;
  if (ts <= K[0][0]) return (ts - K[0][0]) / sec;
  if (ts >= K[n - 1][0]) return n - 1 + (ts - K[n - 1][0]) / sec;
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (K[m][0] <= ts) lo = m; else hi = m; }
  return lo + (ts - K[lo][0]) / ((K[hi][0] - K[lo][0]) || sec);
}
const FIB = [[0, "#787b86"], [0.236, "#f23645"], [0.382, "#ff9800"], [0.5, "#4caf50"], [0.618, "#089981"], [0.786, "#2962ff"], [1, "#787b86"]];
/* the long / short position tool: p = [entry, stop]; target = 2R by default (it.rr) */
function posBox(it) {
  const e = it.p[0][1], s = it.p[1][1], side = it.t === "long" ? 1 : -1, rr = it.rr || 2;
  const risk = Math.abs(e - s) || e * 0.005, sl = e - side * risk, tp = e + side * risk * rr;
  return { e, sl, tp, side, rr, risk };
}
function drawShapes(x, items, idxOf, X, Y, x0, x1, pend) {
  x.lineWidth = 1.5;
  const txt = (t, px, py, col, bg, al) => {
    x.font = "bold 10px -apple-system,sans-serif"; x.textBaseline = "middle"; const tw = x.measureText(t).width + 8;
    const lx = al === "right" ? px - tw : px;
    if (bg) { x.fillStyle = bg; x.fillRect(lx, py - 8, tw, 16); }
    x.fillStyle = col; x.textAlign = "left"; x.fillText(t, lx + 4, py);
  };
  items.forEach(it => {
    const c = it.c || "#2962ff"; x.strokeStyle = c; x.fillStyle = c; x.setLineDash([]);
    const P = k => [X(idxOf(it.p[k][0])), Y(it.p[k][1])];
    if (it.t === "hline") {
      const yy = Y(it.p[0][1]); x.beginPath(); x.moveTo(x0, yy); x.lineTo(x1, yy); x.stroke();
      x.font = "bold 10px -apple-system,sans-serif"; x.textAlign = "left"; x.fillText(fmt(it.p[0][1]), x0 + 4, yy - 4);
    } else if (it.t === "text") {
      const [px, py] = P(0); x.beginPath(); x.arc(px, py, 3, 0, 7); x.fill(); txt(it.s || "", px + 6, py, "#fff", c);
    } else if (it.t === "rect" && it.p.length === 2) {
      const [ax, ay] = P(0), [bx, by] = P(1);
      x.fillStyle = (it.c || "#2962ff") + "22"; x.fillRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
      x.strokeRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
    } else if (it.t === "fib" && it.p.length === 2) {
      const [ax] = P(0), [bx] = P(1), a = it.p[0][1], b = it.p[1][1], left = Math.min(ax, bx);
      x.lineWidth = 1;
      FIB.forEach(([f, col], k) => {
        const p = b + (a - b) * f, yy = Y(p);                       // 0 at the second point (the end of the move), 1 at the start
        if (k < FIB.length - 1) { const p2 = b + (a - b) * FIB[k + 1][0]; x.fillStyle = col + "14"; x.fillRect(left, Math.min(yy, Y(p2)), x1 - left, Math.abs(Y(p2) - yy)); }
        x.strokeStyle = col; x.beginPath(); x.moveTo(left, yy); x.lineTo(x1, yy); x.stroke();
        txt(`${f} (${fmt(p)})`, left + 2, yy - 7, col);
      });
      x.strokeStyle = "#787b86"; x.setLineDash([3, 3]); x.beginPath(); x.moveTo(ax, Y(a)); x.lineTo(bx, Y(b)); x.stroke(); x.setLineDash([]);
    } else if ((it.t === "long" || it.t === "short") && it.p.length === 2) {
      const b = posBox(it), ax = X(idxOf(it.p[0][0])), bx = Math.max(X(idxOf(it.p[1][0])), ax + 60), ye = Y(b.e), ys = Y(b.sl), yt = Y(b.tp);
      x.fillStyle = "#08998126"; x.fillRect(ax, Math.min(ye, yt), bx - ax, Math.abs(yt - ye));
      x.fillStyle = "#f2364526"; x.fillRect(ax, Math.min(ye, ys), bx - ax, Math.abs(ys - ye));
      x.lineWidth = 1; x.strokeStyle = "#787b86"; x.beginPath(); x.moveTo(ax, ye); x.lineTo(bx, ye); x.stroke();
      const pct = v => ((v / b.e - 1) * 100 * b.side).toFixed(2);
      txt(`Target ${fmt(b.tp)} · ${pct(b.tp) > 0 ? "+" : ""}${pct(b.tp)}% · ${b.rr}R`, ax + 2, yt + (b.side > 0 ? 9 : -9), "#fff", "#089981");
      txt(`Stop ${fmt(b.sl)} · ${pct(b.sl)}%`, ax + 2, ys + (b.side > 0 ? -9 : 9), "#fff", "#f23645");
      txt(`${it.t === "long" ? "LONG" : "SHORT"} ${fmt(b.e)} · R:R ${b.rr}`, ax + 2, ye + (b.side > 0 ? -9 : 9) * -1, "#fff", "#131722");
    } else if (it.p.length === 2) {
      const [ax, ay] = P(0), [bx, by] = P(1);
      const k = bx !== ax ? (by - ay) / (bx - ax) : 0, ex = x1, ey = by + k * (ex - bx);   // extend to the right like a ray
      x.beginPath(); x.moveTo(ax, ay); x.lineTo(bx !== ax ? ex : bx, bx !== ax ? ey : by); x.stroke();
      [[ax, ay], [bx, by]].forEach(([px, py]) => { x.beginPath(); x.arc(px, py, 2.5, 0, 7); x.fill(); });
    }
  });
  if (pend) { x.fillStyle = "#2962ff"; x.beginPath(); x.arc(X(idxOf(pend[0])), Y(pend[1]), 4, 0, 7); x.fill(); }
  x.lineWidth = 1; x.textBaseline = "alphabetic";
}
function shapeHit(items, idxOf, X, Y, cx, cy, tol) {
  let best = -1, bd = tol;
  const inBox = (l, t, r, b) => cx >= l - tol && cx <= r + tol && cy >= t - tol && cy <= b + tol ? 0 : 1e9;
  items.forEach((it, k) => {
    let d;
    const P = j => [X(idxOf(it.p[j][0])), Y(it.p[j][1])];
    if (it.t === "hline") d = Math.abs(Y(it.p[0][1]) - cy);
    else if (it.t === "text") { const [px, py] = P(0); d = Math.hypot(cx - px, cy - py) < 40 ? Math.abs(cy - py) : 1e9; }
    else if (it.t === "rect") { const [ax, ay] = P(0), [bx, by] = P(1); d = inBox(Math.min(ax, bx), Math.min(ay, by), Math.max(ax, bx), Math.max(ay, by)); }
    else if (it.t === "fib") { const [ax] = P(0), [bx] = P(1); d = cx < Math.min(ax, bx) - tol ? 1e9 : Math.min(...FIB.map(([f]) => Math.abs(Y(it.p[1][1] + (it.p[0][1] - it.p[1][1]) * f) - cy))); }
    else if (it.t === "long" || it.t === "short") { const b = posBox(it), ax = X(idxOf(it.p[0][0])), bx = Math.max(X(idxOf(it.p[1][0])), ax + 60); d = inBox(ax, Math.min(Y(b.tp), Y(b.sl)), bx, Math.max(Y(b.tp), Y(b.sl))); }
    else {
      const [ax, ay] = P(0), [bx, by] = P(1);
      if (bx === ax) d = Math.abs(cx - ax);
      else { const kk = (by - ay) / (bx - ax); d = cx < Math.min(ax, bx) - tol ? 1e9 : Math.abs(ay + kk * (cx - ax) - cy) / Math.sqrt(1 + kk * kk); }
    }
    if (d < bd || (d === 0 && bd >= 0)) { bd = d; best = k; }
  });
  return best;
}
Object.assign(window, { DRAW, saveDraw, loadDrawOnce, tsIndex, drawShapes, shapeHit, posBox, FIB });
