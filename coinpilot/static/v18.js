/* CoinPilot v18 — 🧪 Backtest screen: the league agents replayed on the last 90 days, refreshed weekly by the server. */
const BT_NAME = { entry: ["🎯", "סוכן הכניסות"], scalper: ["⚡", "הסקאלפר"], hedge: ["🛡️", "סוכן הגידור"] };

async function loadBt() {
  if (S.btBusy) return; S.btBusy = true;
  try { S.bt = await api("/api/backtest"); S.bt.at = Date.now(); } catch (e) { S.bt = { error: e.detail || "error", at: Date.now() }; }
  S.btBusy = false;
  if (S.bp === "bt") paintBottom();
}
async function btRun() {
  try { await api("/api/backtest/run", { method: "POST" }); } catch (e) {}
  S.bt = null; loadBt();
}
function btAgo(t) {
  const d = (Date.now() / 1000 - t) / 86400;
  return d < 1 ? "היום" : d < 2 ? "אתמול" : `לפני ${Math.floor(d)} ימים`;
}
function btSpark(hist, key) {
  const v = hist.map(h => h[key] ? h[key].sum : null).filter(x => x != null);
  if (v.length < 2) return "";
  const mx = Math.max(...v.map(Math.abs), 1), w = 80, hgt = 22;
  const pts = v.map((x, i) => `${(i / (v.length - 1)) * w},${hgt / 2 - (x / mx) * (hgt / 2 - 2)}`).join(" ");
  return `<svg class="btsp" viewBox="0 0 ${w} ${hgt}" width="${w}" height="${hgt}"><line x1="0" x2="${w}" y1="${hgt / 2}" y2="${hgt / 2}" class="z"/><polyline points="${pts}"/></svg>`;
}

function btView() {
  const b = S.bt;
  if (!b || Date.now() - b.at > (b.running ? 5000 : 60000)) loadBt();
  if (!b) return `<div class="emptyrow">Loading the backtest…</div>`;
  if (b.error) return `<div class="emptyrow">Backtest unavailable: ${esc(b.error)}</div>`;
  const L = b.last;
  let h = `<div class="emptyrow" dir="rtl" style="padding:7px 10px"><b>🧪 בדיקה לאחור</b> · כל שבוע השרת מריץ את סוכני הליגה על 90 הימים האחרונים (הסקאלפר על 45), נר אחרי נר, עם אותם כללי כניסה וניהול סיכון שהם משתמשים בהם בזמן אמת.
    התוצאות ב<b>יחידות סיכון</b>: יחידה אחת = הסכום שהסוכן מסכן בעסקה. כולל עמלות.
    <span class="btnote">רק הסוכנים הטכניים משתתפים, כי לחדשות, לסנטימנט ולזרימת ההזמנות אין היסטוריה.</span></div>`;
  h += `<div class="btbar" dir="rtl">${b.running ? `<span class="btrun">⏳ בדיקה רצה… ${esc(b.progress || "")}</span>`
    : `<span>${L ? `עודכן ${btAgo(L.t)} · ${L.coins.length} מטבעות · ${Math.round((L.took || 0) / 60)} דק׳ ריצה` : "עוד לא רצה בדיקה"}</span>
       <span class="sp"></span><button class="ap" onclick="btRun()">▶ הרץ עכשיו</button>`}</div>`;
  if (!L) return h;
  const books = Object.entries(L.books).sort((x, y) => y[1].sum - x[1].sum);
  h += `<div class="lgl">` + books.map(([k, s], i) => {
    const [em, he] = BT_NAME[k] || ["•", k], up = s.sum >= 0, col = COL[k] || "#2962ff", n = Object.keys(s.coins).length;
    const verdict = s.n < 30 ? "מעט מדי עסקאות כדי לקבוע" : s.avg >= 0.05 ? "יש יתרון ✅" : s.avg > -0.03 ? "בערך מאוזן ➖" : "מפסיד — צריך שיפור ❌";
    const coins = Object.entries(s.coins).sort((x, y) => y[1].sum - x[1].sum).map(([c, r]) =>
      `<span class="btc ${r.sum >= 0 ? "up" : "dn"}" title="${r.n} trades">${esc(c)} ${r.sum >= 0 ? "+" : ""}${r.sum}</span>`).join("");
    return `<div class="lgc"><div class="lgh"><span class="lgr">${i + 1}</span><span class="d" style="background:${col}"></span>
        <b dir="rtl">${em} ${he}</b><span class="sp"></span>${btSpark(b.hist, k)}
        <b class="num ${up ? "up" : "dn"}">${up ? "+" : ""}${s.sum} יח׳</b></div>
      <div class="lgs" dir="rtl">${verdict} · ${esc(s.rule || "")}</div>
      <div class="lgn"><span>Trades <b>${s.n}</b></span><span>Win <b>${s.win}%</b></span><span>Avg <b class="num ${s.avg >= 0 ? "up" : "dn"}">${s.avg >= 0 ? "+" : ""}${s.avg}</b></span>
        <span>Max DD <b>${s.dd}</b></span><span>Coins + <b>${s.up}/${n}</b></span></div>
      <div class="btcs">${coins}</div></div>`;
  }).join("") + `</div>`;
  const hold = Object.entries(L.hold || {});
  if (hold.length) h += `<div class="emptyrow" dir="rtl" style="padding:6px 10px">להשוואה, קנייה והחזקה באותה תקופה: ${hold.map(([c, v]) =>
    `<span class="num ${v >= 0 ? "up" : "dn"}">${esc(c)} ${v >= 0 ? "+" : ""}${v}%</span>`).join(" · ")}</div>`;
  if (L.errors && L.errors.length) h += `<div class="emptyrow" style="opacity:.7">Skipped: ${L.errors.map(esc).join(" · ")}</div>`;
  return h;
}
