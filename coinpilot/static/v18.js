/* CoinPilot v18 — 🧪 Backtest screen: the league agents replayed on the last 90 days, refreshed weekly by the server. */
const BT_NAME = { entry: ["🎯", "סוכן הכניסות"], scalper: ["⚡", "הסקאלפר"], hedge: ["🛡️", "סוכן הגידור"], alpha: ["📐", "AlphaTrend"], rider: ["📅", "רוכב יומי"] };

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
  if (!L) return h + optView(b) + deepView();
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
  h += optView(b) + deepView();
  const hold = Object.entries(L.hold || {});
  if (hold.length) h += `<div class="emptyrow" dir="rtl" style="padding:6px 10px">להשוואה, קנייה והחזקה באותה תקופה: ${hold.map(([c, v]) =>
    `<span class="num ${v >= 0 ? "up" : "dn"}">${esc(c)} ${v >= 0 ? "+" : ""}${v}%</span>`).join(" · ")}</div>`;
  if (L.errors && L.errors.length) h += `<div class="emptyrow" style="opacity:.7">Skipped: ${L.errors.map(esc).join(" · ")}</div>`;
  return h;
}

/* ---------- fair optimizer (vectorbt) card ---------- */
function optView(b) {
  const o = b.opt || {}, L = o.last;
  if (!o.available) return `<div class="emptyrow" dir="rtl">🔧 האופטימייזר ההוגן לא זמין בשרת הזה (חסרה הספרייה vectorbt) · AlphaTrend רץ עם הגדרות ברירת המחדל.</div>`;
  if (!L) return `<div class="emptyrow" dir="rtl">🔧 האופטימייזר ההוגן ירוץ יחד עם הבדיקה השבועית${b.opt_err ? ` · שגיאה אחרונה: ${esc(b.opt_err)}` : ""}.</div>`;
  const P = [...new Set(L.grid.map(g => g.period))].sort((x, y) => x - y), K = [...new Set(L.grid.map(g => g.coeff))].sort((x, y) => x - y);
  const cell = (p, k) => L.grid.find(g => g.period === p && g.coeff === k);
  const mx = Math.max(1, ...L.grid.map(g => Math.abs(g.test)));
  const tag = (p, k) => (L.use.period === p && L.use.coeff === k ? "use" : "") + (L.default.period === p && L.default.coeff === k ? " dflt" : "");
  const tbl = `<table class="optg"><tr><th>תקופה \\ מכפיל</th>${K.map(k => `<th>${k}</th>`).join("")}</tr>` + P.map(p => `<tr><th>${p}</th>${K.map(k => {
    const g = cell(p, k), a = Math.min(0.55, Math.abs(g.test) / mx * 0.55);
    return `<td class="${tag(p, k)}" style="background:${g.test >= 0 ? `rgba(34,171,148,${a})` : `rgba(242,54,69,${a})`}" title="לימוד ${g.train}% · בדיקה ${g.test}%">${g.test >= 0 ? "+" : ""}${g.test}</td>`;
  }).join("")}</tr>`).join("") + `</table>`;
  const d = t => new Date(t * 1000).toLocaleDateString("he-IL", { day: "numeric", month: "numeric" });
  return `<div class="lgc optc" dir="rtl"><div class="lgh"><b>🔧 אופטימייזר הוגן · AlphaTrend</b><span class="sp"></span><span class="opte">${esc(L.engine)}</span></div>
    <div class="lgs">לומד על ${d(L.train[0])}–${d(L.train[1])}, בודק על ${d(L.test[0])}–${d(L.test[1])} (תקופה שהוא לא ראה). ${L.coins.length} מטבעות, ${L.grid.length} הגדרות.</div>
    <div class="optv ${L.adopted ? "up" : ""}">${L.adopted ? "✅" : "↩️"} ${esc(L.why)} · <b>בשימוש: תקופה ${L.use.period}, מכפיל ${L.use.coeff}</b></div>
    <div class="lgn"><span>הכי טוב בלימוד <b>${L.best.period}/${L.best.coeff}</b></span><span>לימוד <b class="num">${L.best.train}%</b></span>
      <span>בדיקה <b class="num ${L.best.test >= 0 ? "up" : "dn"}">${L.best.test}%</b></span><span>ברירת מחדל בבדיקה <b class="num">${L.default.test}%</b></span></div>
    <div class="optw">${tbl}</div>
    <div class="btnote">המספרים בטבלה: תשואה ממוצעת למטבע <b>בתקופת הבדיקה</b>. מסגרת עבה = ההגדרה שבשימוש, מקווקו = ברירת המחדל. vectorbt משמש לדירוג בלבד, והבדיקה השבועית מעל מודדת את ההגדרה עם הכללים המדויקים של החדר.</div></div>`;
}

/* ---------- v20: the deep test (one year, full costs, monkey + luck tests) — the reasons behind the v20 changes ---------- */
function deepView() {
  if (S.deep === undefined) { S.deep = null; fetch("/static/deep.json?v=21").then(r => r.json()).then(d => { S.deep = d; if (S.bp === "bt") paintBottom(); }).catch(() => {}); }
  const D = S.deep; if (!D) return "";
  const V = { keep: ["✅", "נשאר"], fixed: ["🔧", "תוקן: מעכשיו עם הכללים של סוכן הכניסות"], off: ["⛔", "הושבת"] };
  const sg = x => (x >= 0 ? "+" : "") + x;
  const rows = D.rows.map(r => `<tr class="dv-${r.verdict}"><td>${esc(r.name)}</td><td>${r.n}</td>
      <td class="num ${r.net >= 0 ? "up" : "dn"}"><b>${sg(r.net)}</b></td><td class="num">${sg(r.gross)}</td><td class="num">−${r.fees}</td>
      <td>${r.p}%</td><td>${r.mk}%</td><td>${r.mkt}%</td><td>${r.dd95}</td><td>${V[r.verdict][0]} ${V[r.verdict][1]}</td></tr>`).join("");
  return `<div class="lgc optc" dir="rtl"><div class="lgh"><b>🔬 הבדיקה העמוקה · ${esc(D.date)}</b></div>
    <div class="lgs">${D.days} ימים על ${D.coins} מטבעות (AlphaTrend: ${D.alpha_days} ימים), ${esc(D.costs)}. כל המספרים ביחידות סיכון, אחרי עלויות.</div>
    <div class="optw"><table class="optg dv"><tr><th>סוכן</th><th>עסקאות</th><th>נטו</th><th>לפני עלויות</th><th>עלויות</th>
      <th title="מבחן המזל: באיזה אחוז מ-5,000 ערבובים התוצאה רווחית">סיכוי לרווח</th><th title="כמה אחוז מ-300 קופים (כניסה אקראית, כיוון אקראי) הוא ניצח">מנצח קוף</th>
      <th title="קוף חכם: כניסה אקראית אבל תמיד עם המגמה היומית">מנצח קוף חכם</th><th title="הירידה הגרועה ב-95% מהמקרים">ירידה גרועה</th><th>החלטה</th></tr>${rows}</table></div>
    <div class="btnote"><b>קוף</b> = כניסות אקראיות עם אותן יציאות בדיוק. <b>קוף חכם</b> = כניסה אקראית אבל תמיד עם המגמה היומית: מי שמנצח אותו מוסיף משהו מעבר למסנן.
      <b>מבחן מתגלגל ל-AlphaTrend</b> (לומד 180 ימים, סוחר 90, ממשיך הלאה): ${sg(D.wf.net)} על ${D.wf.days} ימים שלא ראה, ${D.wf.n} עסקאות, סיכוי לרווח ${D.wf.p}%.</div></div>` + deep21(D, sg);
}

/* ---------- v21: analysts ablation · four candidate agents · money management ---------- */
function deep21(D, sg) {
  const ok = v => v ? "✅" : "❌";
  let h = "";
  if (D.ablate) h += `<div class="lgc optc" dir="rtl"><div class="lgh"><b>🧹 שלב 1 · מי מהאנליסטים עוזר?</b></div>
    <div class="lgs">${esc(D.ablate.say)}</div>
    <div class="optw"><table class="optg dv"><tr><th>ניסוי</th><th>עסקאות</th><th>נטו</th><th>שינוי מול הבסיס</th><th>החלטה</th></tr>${D.ablate.rows.map(r =>
      `<tr class="dv-${r.keep ? "keep" : "off"}"><td>${esc(r.name)}</td><td>${r.n}</td><td class="num ${r.net >= 0 ? "up" : "dn"}"><b>${sg(r.net)}</b></td>
        <td class="num ${r.diff >= 0 ? "up" : "dn"}">${r.diff === null ? "—" : sg(r.diff)}</td><td>${esc(r.verdict)}</td></tr>`).join("")}</table></div>
    <div class="btnote">${esc(D.ablate.note)}</div></div>`;
  if (D.cands) h += `<div class="lgc optc" dir="rtl"><div class="lgh"><b>🆕 שלב 2 · ארבעה סוכנים חדשים במבחן (${D.cands.days} ימים)</b></div>
    <div class="lgs">הגדרות מהספר, בלי כיוונון. עובר רק מי שמרוויח אחרי עלויות, עם סיכוי לרווח גבוה, ומנצח את שני הקופים.</div>
    <div class="optw"><table class="optg dv"><tr><th>סוכן</th><th>עסקאות</th><th>נטו</th><th>עלויות</th><th>שנה 1</th><th>שנה 2</th><th>סיכוי לרווח</th><th>מנצח קוף</th><th>מנצח קוף חכם</th><th>תוצאה</th></tr>${D.cands.rows.map(r =>
      `<tr class="dv-${r.pass ? "keep" : "off"}"><td>${esc(r.name)}</td><td>${r.n}</td><td class="num ${r.net >= 0 ? "up" : "dn"}"><b>${sg(r.net)}</b></td><td class="num">−${r.fees}</td>
        <td class="num ${r.y1 >= 0 ? "up" : "dn"}">${sg(r.y1)}</td><td class="num ${r.y2 >= 0 ? "up" : "dn"}">${sg(r.y2)}</td><td>${r.p}%</td><td>${r.mk}%</td><td>${r.mkt}%</td>
        <td>${ok(r.pass)} ${esc(r.verdict)}</td></tr>`).join("")}</table></div>
    <div class="btnote">${esc(D.cands.note)}</div></div>`;
  if (D.money) h += `<div class="lgc optc" dir="rtl"><div class="lgh"><b>💼 שלב 3 · ניהול כסף</b></div>
    <div class="optw"><table class="optg dv"><tr><th>רעיון</th><th>בלי</th><th>עם</th><th>ירידה בלי</th><th>ירידה עם</th><th>החלטה</th></tr>${D.money.rows.map(r =>
      `<tr class="dv-${r.pass ? "keep" : "off"}"><td>${esc(r.name)}</td><td class="num">${sg(r.off)}</td><td class="num ${r.on >= r.off ? "up" : "dn"}"><b>${sg(r.on)}</b></td>
        <td>${r.dd_off}</td><td>${r.dd_on}</td><td>${ok(r.pass)} ${esc(r.verdict)}</td></tr>`).join("")}</table></div>
    <div class="btnote">${esc(D.money.note)}</div></div>`;
  return h;
}
