// Crypto Office (cloud): read-only research. No trading, no private keys.
// Data: public MEXC/Bybit. Signals: deterministic code. Agents' prose: Cloudflare Workers AI (free tier).
const MODEL = '@cf/google/gemma-4-26b-a4b-it';
const PAIRS = ['BTCUSDT','ETHUSDT','SOLUSDT','XRPUSDT','DOGEUSDT','BNBUSDT','ADAUSDT','AVAXUSDT','LINKUSDT','SUIUSDT'];
const TFS = { '5m': ['5m', '5'], '15m': ['15m', '15'], '1h': ['60m', '60'], '4h': ['4h', '240'] };
const ACCOUNT = 450, RISK_PCT = 0.015, FEE = 0.00055;
const DAILY_AI_CAP = 150;
const NOTE = 'ניסיוני: בבדיקה היסטורית לא נמצא יתרון יציב באסטרטגיות מסוג זה. לא המלצה פיננסית.';

// ---------- data ----------
async function getJSON(url) { const r = await fetch(url, { cf: { cacheTtl: 20 } }); if (!r.ok) throw new Error(url.split('/')[2] + ' HTTP ' + r.status); return r.json(); }
const BYBIT = ['https://api.bybit.com', 'https://api.bytick.com', 'https://api.bybit.nl'];
export async function candles(sym, tf, limit = 300) {
  const [mx, by] = TFS[tf] || TFS['15m'];
  try {
    const k = await getJSON(`https://api.mexc.com/api/v3/klines?symbol=${sym}&interval=${mx}&limit=${Math.min(limit, 500)}`);
    return { src: 'mexc', c: k.map(x => ({ t: +x[0], o: +x[1], h: +x[2], l: +x[3], c: +x[4], v: +x[5] })) };
  } catch (e1) {
    let last = e1;
    for (const b of BYBIT) {
      try {
        const j = await getJSON(`${b}/v5/market/kline?category=spot&symbol=${sym}&interval=${by}&limit=${Math.min(limit, 1000)}`);
        if (j.retCode !== 0) throw new Error('bybit ' + j.retMsg);
        return { src: 'bybit', c: j.result.list.map(x => ({ t: +x[0], o: +x[1], h: +x[2], l: +x[3], c: +x[4], v: +x[5] })).reverse() };
      } catch (e) { last = e; }
    }
    throw last;
  }
}

// ---------- indicators ----------
export const ema = (a, n) => { const k = 2 / (n + 1); const o = []; let p = a[0]; for (let i = 0; i < a.length; i++) { p = i ? a[i] * k + p * (1 - k) : a[0]; o.push(p); } return o; };
export function rsi(a, n = 14) {
  const o = Array(a.length).fill(null); let g = 0, l = 0;
  for (let i = 1; i < a.length; i++) {
    const d = a[i] - a[i - 1], u = Math.max(d, 0), w = Math.max(-d, 0);
    if (i <= n) { g += u / n; l += w / n; } else { g = (g * (n - 1) + u) / n; l = (l * (n - 1) + w) / n; }
    if (i >= n) o[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
  } return o;
}
export function atr(c, n = 14) {
  const tr = c.map((x, i) => i ? Math.max(x.h - x.l, Math.abs(x.h - c[i - 1].c), Math.abs(x.l - c[i - 1].c)) : x.h - x.l);
  const o = []; let p = 0;
  for (let i = 0; i < tr.length; i++) { p = i < n ? (p * i + tr[i]) / (i + 1) : (p * (n - 1) + tr[i]) / n; o.push(p); } return o;
}
export function analyze(cs) {
  const cl = cs.map(x => x.c), i = cl.length - 1;
  const e20 = ema(cl, 20), e50 = ema(cl, 50), e200 = ema(cl, 200), r = rsi(cl), a = atr(cs);
  const vAvg = cs.slice(-21, -1).reduce((s, x) => s + x.v, 0) / 20;
  const hi = Math.max(...cs.slice(-48).map(x => x.h)), lo = Math.min(...cs.slice(-48).map(x => x.l));
  return {
    price: cl[i], ema20: e20[i], ema50: e50[i], ema200: e200[i], rsi: r[i], atr: a[i], atrPct: a[i] / cl[i] * 100,
    volRatio: vAvg ? cs[i].v / vAvg : 1, hi48: hi, lo48: lo,
    trend: e20[i] > e50[i] && e50[i] > e200[i] ? 'up' : e20[i] < e50[i] && e50[i] < e200[i] ? 'down' : 'range',
  };
}

// ---------- deterministic signal + risk sizing ----------
export function makeSignal(sym, tf, ind) {
  const { price, ema20, atr: A, rsi: R, trend } = ind;
  const near = Math.abs(price - ema20) <= 0.6 * A;
  let side = null, why = [];
  if (trend === 'up' && near && R > 38 && R < 62) { side = 'LONG'; why = ['מגמת עלייה (EMA20>50>200)', 'תיקון לקרבת EMA20', `RSI ${R.toFixed(0)} ניטרלי`]; }
  if (trend === 'down' && near && R > 38 && R < 62) { side = 'SHORT'; why = ['מגמת ירידה (EMA20<50<200)', 'תיקון לקרבת EMA20', `RSI ${R.toFixed(0)} ניטרלי`]; }
  if (!side) return { sym, tf, side: null, trend, price, reason: trend === 'range' ? 'שוק צדדי: אין מגמה ברורה' : 'המחיר רחוק מאזור הכניסה (אין תיקון)' };
  const dir = side === 'LONG' ? 1 : -1, risk = 1.5 * A;
  const entry = price, sl = entry - dir * risk, tp1 = entry + dir * 1.5 * risk, tp2 = entry + dir * 2.5 * risk;
  const riskUsd = ACCOUNT * RISK_PCT, qty = riskUsd / risk, notional = qty * entry;
  const lev = Math.min(20, Math.max(1, Math.ceil(notional / ACCOUNT)));
  const fees = notional * FEE * 2;
  const liqDist = 0.9 / lev * entry, ok = liqDist > risk * 1.5;
  const conf = [ind.volRatio > 1, trend !== 'range', Math.abs(R - 50) < 8, ind.atrPct > 0.15].filter(Boolean).length;
  return { sym, tf, side, trend, price, entry, sl, tp1, tp2, why, conf, leverage: lev, qty, notional, riskUsd, feesUsd: fees,
    rr1: 1.5, rr2: 2.5, safeLeverage: ok, note: NOTE };
}

// ---------- free-model agents ----------
async function budget(env) {
  if (!env.KV) return true;
  const k = 'ai:' + new Date().toISOString().slice(0, 10), n = +(await env.KV.get(k) || 0);
  if (n >= DAILY_AI_CAP) return false;
  await env.KV.put(k, String(n + 1), { expirationTtl: 172800 });
  return true;
}
export async function llm(env, system, user, max = 350) {
  if (!env.AI || !(await budget(env))) return null;
  try {
    const r = await env.AI.run(MODEL, { messages: [{ role: 'system', content: system }, { role: 'user', content: user }], max_tokens: max, temperature: 0.3 });
    const t = r?.response ?? r?.choices?.[0]?.message?.content ?? r?.result?.response;
    return typeof t === 'string' && t.trim() ? t.trim() : null;
  } catch { return null; }
}
const SYS = 'אתה חבר בצוות מחקר קריפטו. ענה בעברית קצרה וענינית (עד 5 משפטים). הסתמך רק על המספרים שניתנו, אל תמציא נתונים, אל תבטיח רווח, ואל תיתן המלצה אישית. זה מחקר בלבד.';
export async function office(env, sym, tf, question) {
  const { src, c } = await candles(sym, tf);
  const ind = analyze(c), sig = makeSignal(sym, tf, ind);
  const data = JSON.stringify({ sym, tf, ...Object.fromEntries(Object.entries(ind).map(([k, v]) => [k, typeof v === 'number' ? +v.toPrecision(6) : v])) });
  const q = question ? `שאלת המשתמש: ${question}\n` : '';
  const [analyst, risk] = await Promise.all([
    llm(env, SYS + ' תפקידך: אנליסט טכני.', `${q}נתוני שוק: ${data}\nתאר מגמה, רמות עיקריות ותנודתיות.`),
    llm(env, SYS + ' תפקידך: מנהל סיכונים.', `${q}נתוני שוק: ${data}\nאיתות הקוד: ${JSON.stringify(sig)}\nהערך את הסיכון (ATR, מינוף, עמלות). אם אין איתות, הסבר למה כדאי להמתין.`),
  ]);
  const manager = await llm(env, SYS + ' תפקידך: מנהל המשרד. סכם את דעות הצוות בשורה תחתונה אחת, וציין אי-ודאות.', `${q}אנליסט: ${analyst}\nסיכון: ${risk}\nאיתות: ${sig.side || 'אין'}`, 200);
  const fb = sig.side ? `${sig.side}: ${sig.why.join('; ')}.` : sig.reason + '.';
  return { src, sig, ind, agents: { analyst: analyst || 'מודל חינמי לא זמין כרגע. ' + fb, risk: risk || (sig.side ? `סיכון $${sig.riskUsd.toFixed(2)} (1.5%), מינוף ${sig.leverage}x, עמלות כ-$${sig.feesUsd.toFixed(2)}.` : 'אין איתות: ממתינים.'), manager: manager || fb }, aiUsed: !!(analyst || risk || manager) };
}

// ---------- HTTP ----------
const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
const okKey = (req, env) => !env.ACCESS_KEY || req.headers.get('x-key') === env.ACCESS_KEY;
export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!u.pathname.startsWith('/api/')) {
      const f = (globalThis.FILES || {})[u.pathname === '/' ? '/index.html' : u.pathname];
      if (!f) return new Response('not found', { status: 404 });
      const body = f.b64 ? Uint8Array.from(atob(f.b64), c => c.charCodeAt(0)) : f.text;
      return new Response(body, { headers: { 'content-type': f.type, 'cache-control': 'no-cache' } });
    }
    if (!okKey(req, env)) return json({ error: 'unauthorized' }, 401);
    try {
      const sym = (u.searchParams.get('symbol') || 'BTCUSDT').toUpperCase().replace(/[^A-Z0-9]/g, '');
      const tf = TFS[u.searchParams.get('tf')] ? u.searchParams.get('tf') : '15m';
      if (!PAIRS.includes(sym) && u.pathname !== '/api/pairs') return json({ error: 'pair not supported' }, 400);
      if (u.pathname === '/api/pairs') return json({ pairs: PAIRS, tfs: Object.keys(TFS) });
      if (u.pathname === '/api/ohlcv') { const { src, c } = await candles(sym, tf, 300); const cl = c.map(x => x.c); return json({ src, c, ema20: ema(cl, 20), ema50: ema(cl, 50) }); }
      if (u.pathname === '/api/signals') {
        const out = await Promise.allSettled(PAIRS.map(async p => { const { c } = await candles(p, tf); return makeSignal(p, tf, analyze(c)); }));
        return json({ tf, signals: out.map((r, i) => r.status === 'fulfilled' ? r.value : { sym: PAIRS[i], error: String(r.reason?.message || r.reason).slice(0, 80) }) });
      }
      if (u.pathname === '/api/ask' && req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        return json(await office(env, sym, tf, String(b.question || '').slice(0, 300)));
      }
      return json({ error: 'not found' }, 404);
    } catch (e) { return json({ error: String(e.message || e).slice(0, 160) }, 502); }
  },
};
