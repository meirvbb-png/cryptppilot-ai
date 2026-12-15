// Simple paper-trading app. Demo money only: no real trades, no exchange keys. Prices: public MEXC spot.
export const START = 450, RISK = 0.015, FEE = 0.00055, SLIP = 0.0002, MAX_LEV = 20, MAX_OPEN = 8, MAX_AGE = 5 * 864e5;
const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
const get = async u => { const r = await fetch(u); if (!r.ok) throw new Error('MEXC HTTP ' + r.status); return r.json(); };
const B = 'https://api.mexc.com/api/v3';

export const newState = () => ({ id: 0, open: [], closed: [] });
export const equity = st => START + st.closed.reduce((a, t) => a + t.pnl, 0);
export const pairOf = s => { const x = String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, ''); return /^[A-Z0-9]{2,15}USDT$/.test(x) ? x : /^[A-Z0-9]{2,15}$/.test(x) ? x + 'USDT' : null; };
const num = v => (v === '' || v == null ? NaN : +v);

// walk the book for `usd`; % worse than mid, or null if the visible book is too thin
export function slippage(levels, usd, mid) {
  let left = usd, spent = 0, qty = 0;
  for (const [p, q] of levels) { const px = +p, take = Math.min(left, px * +q); spent += take; qty += take / px; left -= take; if (left <= 1e-9) break; }
  return left > 1e-9 || !qty ? null : Math.abs(spent / qty / mid - 1) * 100;
}

// pure: validate an idea against a quote and size it. Returns {error} or the plan.
export function plan(st, b, q) {
  const side = b.side === 'SHORT' ? 'SHORT' : b.side === 'LONG' ? 'LONG' : null, dir = side === 'LONG' ? 1 : -1;
  const sl = num(b.sl), tp = num(b.tp);
  if (!side) return { error: 'צריך לבחור LONG או SHORT' };
  if (!(sl > 0)) return { error: 'חסר סטופ (SL)' };
  const entry = (dir === 1 ? q.ask : q.bid) * (1 + dir * SLIP);
  if (dir * (entry - sl) <= 0) return { error: `ה-SL (${sl}) חייב להיות ${side === 'LONG' ? 'מתחת' : 'מעל'} למחיר הנוכחי (${entry.toPrecision(6)})` };
  if (isFinite(tp) && dir * (tp - entry) <= 0) return { error: `ה-TP חייב להיות ${side === 'LONG' ? 'מעל' : 'מתחת'} למחיר הנוכחי` };
  const eq = equity(st), riskUsd = eq * RISK, risk = Math.abs(entry - sl), qty = riskUsd / risk, notional = qty * entry, lev = notional / eq;
  const out = { sym: q.sym, side, dir, entry, sl, tp: isFinite(tp) ? tp : null, qty, notional, leverage: lev, riskUsd, feeUsd: notional * FEE * 2,
    rr: isFinite(tp) ? Math.abs(tp - entry) / risk : null, warnings: [] };
  const mid = (q.bid + q.ask) / 2;
  out.spreadPct = (q.ask - q.bid) / mid * 100;
  const sl1 = q.asks && q.bids ? Math.max(slippage(q.asks, notional, mid) ?? Infinity, slippage(q.bids, notional, mid) ?? Infinity) : null;
  out.slipPct = sl1 != null && isFinite(sl1) ? sl1 : null;
  if (lev > MAX_LEV) return { error: `הסטופ צמוד מדי: דורש מינוף ${lev.toFixed(1)}x (המקסימום ${MAX_LEV}x) כדי לסכן 1.5%` };
  if (q.asks && out.slipPct == null) out.warnings.push('הספר דק מדי: לא ניתן למלא את הפוזיציה בעומק הנראה');
  else if (out.slipPct > 0.5) out.warnings.push(`סליפג' משוער גבוה: ${out.slipPct.toFixed(2)}%`);
  if (out.spreadPct > 0.3) out.warnings.push(`ספרד רחב: ${out.spreadPct.toFixed(2)}%`);
  if (out.rr != null && out.rr < 1) out.warnings.push(`יחס סיכון/רווח נמוך: ${out.rr.toFixed(2)}`);
  if (lev > 10) out.warnings.push(`מינוף גבוה: ${lev.toFixed(1)}x`);
  return out;
}
export function openTrade(st, p, meta, now) {
  if (st.open.length >= MAX_OPEN) return { error: `מקסימום ${MAX_OPEN} עסקאות פתוחות` };
  if (st.open.some(t => t.sym === p.sym)) return { error: 'כבר יש עסקה פתוחה על המטבע הזה' };
  const t = { id: ++st.id, sym: p.sym, side: p.side, dir: p.dir, entry: p.entry, sl: p.sl, tp: p.tp, qty: p.qty, riskUsd: p.riskUsd,
    source: String(meta.source || 'עצמי').slice(0, 20), note: String(meta.note || '').slice(0, 300), openedMs: now, pnl: -FEE * p.entry * p.qty, status: 'open' };
  st.open.push(t); return t;
}
const fin = (t, px, why, ms) => { t.pnl += t.dir * (px - t.entry) * t.qty - FEE * px * t.qty; t.status = 'closed'; t.reason = why; t.closedMs = ms; t.r = t.pnl / t.riskUsd; return t; };
export function runTrade(t, cs, now) {
  const start = Math.floor(t.openedMs / 60000) * 60000 + 60000; // first full candle after entry
  for (const c of cs) {
    if (c.t < start) continue;
    const hitSL = t.dir === 1 ? c.l <= t.sl : c.h >= t.sl, hitTP = t.tp != null && (t.dir === 1 ? c.h >= t.tp : c.l <= t.tp);
    if (hitSL) return fin(t, t.sl * (1 - t.dir * SLIP), 'sl', c.t + 60000);   // SL wins ties
    if (hitTP) return fin(t, t.tp, 'tp', c.t + 60000);
  }
  if (now - t.openedMs > MAX_AGE && cs.length) return fin(t, cs[cs.length - 1].c, 'time', now);
  return t;
}
export function stats(list) {
  const w = list.filter(t => t.pnl > 0), g = w.reduce((a, t) => a + t.pnl, 0), l = -list.filter(t => t.pnl <= 0).reduce((a, t) => a + t.pnl, 0);
  return { n: list.length, winRate: list.length ? w.length / list.length : null, avgR: list.length ? list.reduce((a, t) => a + t.r, 0) / list.length : null, pnl: list.reduce((a, t) => a + t.pnl, 0), pf: l ? g / l : null };
}
export const statsBySource = st => Object.fromEntries([...new Set(st.closed.map(t => t.source))].map(s => [s, stats(st.closed.filter(t => t.source === s))]));

async function quote(sym) {
  const [bt, d] = await Promise.all([get(`${B}/ticker/bookTicker?symbol=${sym}`), get(`${B}/depth?symbol=${sym}&limit=100`)]);
  return { sym, bid: +bt.bidPrice, ask: +bt.askPrice, asks: d.asks, bids: d.bids };
}
const load = async env => { try { return JSON.parse(await env.KV.get('S')) || newState(); } catch { return newState(); } };
const save = (env, st) => env.KV.put('S', JSON.stringify(st));

export async function tick(env, now = Date.now()) {
  const st = await load(env); if (!st.open.length) return;
  let dirty = false;
  await Promise.allSettled(st.open.map(async t => {
    const age = now - t.openedMs, [iv, lim] = age < 480 * 60000 ? ['1m', 500] : ['15m', 500];
    const k = await get(`${B}/klines?symbol=${t.sym}&interval=${iv}&limit=${lim}`);
    runTrade(t, k.map(x => ({ t: +x[0], h: +x[2], l: +x[3], c: +x[4] })), now);
  }));
  const done = st.open.filter(t => t.status === 'closed');
  if (done.length) { st.closed.push(...done); st.open = st.open.filter(t => t.status === 'open'); st.closed = st.closed.slice(-300); dirty = true; }
  if (dirty) await save(env, st);
}

export default {
  async scheduled(ev, env, ctx) { ctx.waitUntil(tick(env, ev.scheduledTime)); },
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!u.pathname.startsWith('/api/')) {
      const f = (globalThis.FILES || {})[u.pathname === '/' ? '/index.html' : u.pathname];
      if (!f) return new Response('not found', { status: 404 });
      return new Response(f.b64 ? Uint8Array.from(atob(f.b64), c => c.charCodeAt(0)) : f.text, { headers: { 'content-type': f.type, 'cache-control': 'no-cache' } });
    }
    if (!env.ACCESS_KEY || req.headers.get('x-key') !== env.ACCESS_KEY) return json({ error: 'unauthorized' }, 401);
    try {
      const st = await load(env);
      if (u.pathname === '/api/state') {
        let px = {}; if (st.open.length) try { px = Object.fromEntries((await get(`${B}/ticker/price`)).map(x => [x.symbol, +x.price])); } catch {}
        const open = st.open.map(t => ({ ...t, last: px[t.sym] ?? null, upnl: px[t.sym] ? t.pnl + t.dir * (px[t.sym] - t.entry) * t.qty - FEE * px[t.sym] * t.qty : null }));
        const eq = equity(st);
        return json({ start: START, equity: eq, openPnl: open.reduce((a, t) => a + (t.upnl ?? 0), 0), open, closed: st.closed.slice(-50).reverse(), stats: stats(st.closed), bySource: statsBySource(st) });
      }
      if (req.method !== 'POST') return json({ error: 'not found' }, 404);
      const b = await req.json().catch(() => ({}));
      if (u.pathname === '/api/preview' || u.pathname === '/api/trade') {
        const sym = pairOf(b.sym); if (!sym) return json({ error: 'סימול לא תקין' }, 400);
        const q = await quote(sym);
        const p = plan(st, b, q); if (p.error) return json({ error: p.error }, 400);
        if (u.pathname === '/api/preview') return json({ plan: p });
        const t = openTrade(st, p, b, Date.now()); if (t.error) return json({ error: t.error }, 400);
        await save(env, st); return json({ ok: true, trade: t, warnings: p.warnings });
      }
      if (u.pathname === '/api/close') {
        const t = st.open.find(x => x.id === +b.id); if (!t) return json({ error: 'עסקה לא נמצאה' }, 404);
        const q = await quote(t.sym); fin(t, t.dir === 1 ? q.bid : q.ask, 'manual', Date.now());
        st.open = st.open.filter(x => x !== t); st.closed.push(t); await save(env, st); return json({ ok: true, trade: t });
      }
      return json({ error: 'not found' }, 404);
    } catch (e) { return json({ error: String(e.message || e).slice(0, 160) }, 502); }
  },
};
