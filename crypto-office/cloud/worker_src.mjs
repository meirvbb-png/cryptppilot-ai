// Crypto Office (cloud): read-only research. No trading, no private keys.
// Data: public MEXC/Bybit. Signals: deterministic code. Agents' prose: Cloudflare Workers AI (free tier).
const MODEL = '@cf/google/gemma-4-26b-a4b-it';
const PAIRS = ['BTCUSDT','ETHUSDT','SOLUSDT','XRPUSDT','DOGEUSDT','BNBUSDT','ADAUSDT','AVAXUSDT','LINKUSDT','SUIUSDT'];
const TFS = { '1m': ['1m', '1'], '5m': ['5m', '5'], '15m': ['15m', '15'], '1h': ['60m', '60'], '4h': ['4h', '240'] };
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


// signal on CLOSED candles (the last candle is still forming); entry price = live price
export function sigFor(sym, tf, cs) {
  const ind = analyze(cs.slice(0, -1));
  ind.price = cs[cs.length - 1].c;
  const sig = makeSignal(sym, tf, ind);
  sig.barT = cs[cs.length - 2].t;
  return { sig, ind };
}

// ---------- demo forward-test engine (paper only) ----------
const SLIP = 0.0002, MAX_OPEN = 4, HOLD_MS = 24 * 3600e3, COOLDOWN_MS = 3600e3;
const newState = () => ({ open: [], closed: [], seen: {}, cool: {} });
const equity = st => ACCOUNT + st.closed.reduce((a, t) => a + t.pnl, 0);
export function openTrade(st, sig, now) {
  const k = sig.sym + '_' + sig.tf;
  if (!sig.side || !sig.safeLeverage) return null;
  if (st.seen[k] === sig.barT || st.open.some(t => t.sym === sig.sym) || st.open.length >= MAX_OPEN) return null;
  if (now - (st.cool[sig.sym] || 0) < COOLDOWN_MS) return null;
  const dir = sig.side === 'LONG' ? 1 : -1, entry = sig.entry * (1 + dir * SLIP);
  const riskUsd = equity(st) * RISK_PCT, qty = riskUsd / Math.abs(entry - sig.sl);
  if (qty * entry / equity(st) > 20) return null;
  st.seen[k] = sig.barT;
  const t = { id: now + '-' + sig.sym, sym: sig.sym, tf: sig.tf, side: sig.side, dir, entry, sl: sig.sl, tp1: sig.tp1, tp2: sig.tp2, qty, qtyOpen: qty, stage: 0, openedMs: now, riskUsd, pnl: -FEE * entry * qty, status: 'open' };
  st.open.push(t); return t;
}
const leg = (t, px, q) => t.dir * (px - t.entry) * q - FEE * px * q;
export function runTrade(t, cs1m, now) {
  const start = Math.floor(t.openedMs / 60000) * 60000 + 60000;
  for (const c of cs1m) {
    if (c.t < start || t.status !== 'open') continue;
    const hitSL = t.dir === 1 ? c.l <= t.sl : c.h >= t.sl;
    const hit = p => t.dir === 1 ? c.h >= p : c.l <= p;
    if (hitSL) { const px = t.sl * (1 - t.dir * SLIP); t.pnl += leg(t, px, t.qtyOpen); fin(t, t.stage ? 'be' : 'sl', c.t + 60000); break; }
    if (t.stage === 0 && hit(t.tp1)) { const q = t.qty / 2; t.pnl += leg(t, t.tp1, q); t.qtyOpen -= q; t.stage = 1; t.sl = t.entry; continue; }
    if (t.stage === 1 && hit(t.tp2)) { t.pnl += leg(t, t.tp2, t.qtyOpen); fin(t, 'tp2', c.t + 60000); break; }
  }
  if (t.status === 'open' && now - t.openedMs > HOLD_MS && cs1m.length) { t.pnl += leg(t, cs1m[cs1m.length - 1].c, t.qtyOpen); fin(t, 'time', now); }
  return t;
}
function fin(t, why, ms) { t.status = 'closed'; t.reason = why; t.closedMs = ms; t.qtyOpen = 0; t.r = t.pnl / t.riskUsd; }
export function stats(st) {
  const c = st.closed, w = c.filter(t => t.pnl > 0), g = w.reduce((a, t) => a + t.pnl, 0), l = -c.filter(t => t.pnl <= 0).reduce((a, t) => a + t.pnl, 0);
  return { balance: equity(st), n: c.length, winRate: c.length ? w.length / c.length : null, avgR: c.length ? c.reduce((a, t) => a + t.r, 0) / c.length : null, pf: l ? g / l : null, pnl: equity(st) - ACCOUNT };
}
async function load(env) { try { return JSON.parse(await env.KV.get('S')) || newState(); } catch { return newState(); } }
export async function tick(env, now = Date.now(), minute = new Date(now).getUTCMinutes()) {
  if (!env.KV) return;
  const st = await load(env); let dirty = false;
  if (st.open.length) {
    await Promise.allSettled(st.open.map(async t => {
      try { const { c } = await candles(t.sym, '1m', 120); runTrade(t, c, now); } catch {}
    }));
    for (const t of st.open.filter(t => t.status === 'closed')) { st.closed.push(t); st.cool[t.sym] = now; dirty = true; }
    st.open = st.open.filter(t => t.status === 'open'); st.closed = st.closed.slice(-300);
  }
  if (minute % 15 === 2) {
    const tfs = minute === 2 ? ['15m', '1h'] : ['15m'];
    for (const tf of tfs) {
      const out = await Promise.allSettled(PAIRS.map(async p => { const { c } = await candles(p, tf); return sigFor(p, tf, c).sig; }));
      for (const r of out) if (r.status === 'fulfilled' && openTrade(st, r.value, now)) dirty = true;
    }
  }
  if (dirty) await env.KV.put('S', JSON.stringify(st));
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
  const { sig, ind } = sigFor(sym, tf, c);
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
  async scheduled(ev, env, ctx) { ctx.waitUntil(tick(env, ev.scheduledTime)); },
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
      if (!PAIRS.includes(sym) && u.pathname !== '/api/pairs' && u.pathname !== '/api/stats') return json({ error: 'pair not supported' }, 400);
      if (u.pathname === '/api/pairs') return json({ pairs: PAIRS, tfs: Object.keys(TFS) });
      if (u.pathname === '/api/ohlcv') { const { src, c } = await candles(sym, tf, 300); const cl = c.map(x => x.c); return json({ src, c, ema20: ema(cl, 20), ema50: ema(cl, 50) }); }
      if (u.pathname === '/api/signals') {
        const out = await Promise.allSettled(PAIRS.map(async p => { const { c } = await candles(p, tf); return sigFor(p, tf, c).sig; }));
        return json({ tf, signals: out.map((r, i) => r.status === 'fulfilled' ? r.value : { sym: PAIRS[i], error: String(r.reason?.message || r.reason).slice(0, 80) }) });
      }
      if (u.pathname === '/api/stats') {
        const st = env.KV ? await load(env) : newState();
        let px = {};
        if (st.open.length) try { const a = await getJSON('https://api.mexc.com/api/v3/ticker/price'); px = Object.fromEntries(a.map(x => [x.symbol, +x.price])); } catch {}
        const open = st.open.map(t => ({ ...t, last: px[t.sym] ?? null, upnl: px[t.sym] ? t.pnl + leg(t, px[t.sym], t.qtyOpen) : null }));
        return json({ ...stats(st), open, closed: st.closed.slice(-30).reverse() });
      }
      if (u.pathname === '/api/ask' && req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        return json(await office(env, sym, tf, String(b.question || '').slice(0, 300)));
      }
      return json({ error: 'not found' }, 404);
    } catch (e) { return json({ error: String(e.message || e).slice(0, 160) }, 502); }
  },
};
