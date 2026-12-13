// Coin Screener: a rules-first due-diligence filter for spot crypto. Read-only: no trading, no keys.
// Every check is deterministic code on public data; anything we cannot verify is UNKNOWN, never guessed.
const STABLES = new Set(['USDC', 'FDUSD', 'TUSD', 'DAI', 'USDE', 'USD1', 'PYUSD', 'USDD', 'USDP', 'EURC', 'XUSD', 'BUSD']);
const MAX_COINS = 16;                 // each coin costs 2 subrequests (free plan allows 50 per request)
const CFG = { maxSlipPct: 0.75, maxSpreadPct: 0.5, minVolUsd: 200_000, deadRatio: 0.4, spikeRatio: 3, ranWeek: 40, ranMonth: 100, fdvRatio: 3, mostlyOneVenue: 0.9 };
const NOW = () => Date.now();

async function getJSON(url) { const r = await fetch(url); if (!r.ok) throw new Error(new URL(url).host + ' HTTP ' + r.status); return r.json(); }
const opt = async (url, pick) => { try { return pick(await getJSON(url)); } catch { return null; } }; // null = UNKNOWN

export const median = a => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null; };

// walk the book: returns % worse than mid for filling `usd`, or null if the visible book is too thin
export function slippage(levels, usd, mid) {
  let left = usd, spent = 0, qty = 0;
  for (const [p, q] of levels) { const px = +p, take = Math.min(left, px * +q); spent += take; qty += take / px; left -= take; if (left <= 1e-9) break; }
  if (left > 1e-9 || !qty) return null;
  return Math.abs(spent / qty / mid - 1) * 100;
}

export function judge(c, cfg = CFG, now = NOW()) {
  const g = {}, why = [], flags = [];
  // 1) exit liquidity
  if (c.slipBuy == null || c.slipSell == null) { g.liquidity = 'FAIL'; why.push(['liquidity', 'הספר הדק מדי לגודל הפוזיציה (לא ניתן למלא בעומק הנראה)']); }
  else if (c.slipBuy > cfg.maxSlipPct || c.slipSell > cfg.maxSlipPct || c.spreadPct > cfg.maxSpreadPct) {
    g.liquidity = 'FAIL'; why.push(['liquidity', `סליפג' ${Math.max(c.slipBuy, c.slipSell).toFixed(2)}% / ספרד ${c.spreadPct.toFixed(2)}% מעל הסף`]);
  } else g.liquidity = 'OK';
  // 2) volume vs 30d median, corroborated on other venues
  g.volume = 'OK';
  if (c.volRatio == null) g.volume = 'UNKNOWN';
  else if (c.volRatio < cfg.deadRatio) { g.volume = 'FAIL'; why.push(['volume', `נפח ${c.volRatio.toFixed(2)}x מהחציון ל-30 יום: אין עניין`]); }
  else if (c.volRatio > cfg.spikeRatio) flags.push(`זינוק נפח ${c.volRatio.toFixed(1)}x מהחציון`);
  if (c.otherVenues == null) g.corroboration = 'UNKNOWN';
  else if (c.otherVenues === 0) { g.corroboration = 'FAIL'; why.push(['corroboration', 'הנפח נראה רק בבורסה אחת (אין אישור ממקום אחר)']); }
  else { g.corroboration = 'OK'; if (c.mexcShare > cfg.mostlyOneVenue) flags.push(`${(c.mexcShare * 100).toFixed(0)}% מהנפח בבורסה אחת`); }
  // 3) supply (honest proxies; unlock schedule itself needs a paid source)
  g.unlock = 'UNKNOWN'; g.holders = 'UNKNOWN';
  if (c.fdv != null && c.mcap) { const r = c.fdv / c.mcap; if (r > cfg.fdvRatio) flags.push(`FDV גדול פי ${r.toFixed(1)} משווי השוק: עודף היצע עתידי`); }
  // 4) already ran
  const ran = (c.chg7d != null && c.chg7d >= cfg.ranWeek) || (c.chg30d != null && c.chg30d >= cfg.ranMonth);
  if (ran) flags.push(`כבר רץ: ${c.chg7d?.toFixed(0)}% ב-7 ימים, ${c.chg30d?.toFixed(0)}% ב-30 יום`);
  // 5) catalyst must be confirmed with a source and fall in the window
  const k = c.catalyst;
  if (!k) { g.catalyst = 'UNKNOWN'; why.push(['catalyst', 'אין קטליסט מאומת (מקור + תאריך)']); }
  else if (!k.url) { g.catalyst = 'FAIL'; why.push(['catalyst', 'קטליסט ללא מקור: שמועה לא מאומתת']); }
  else {
    const d = Date.parse(k.date), days = (d - now) / 864e5;
    if (!isFinite(d) || days < -3 || days > 30) { g.catalyst = 'FAIL'; why.push(['catalyst', 'הקטליסט מחוץ לחלון 30 הימים הקרובים']); } else g.catalyst = 'OK';
  }
  const fail = Object.values(g).includes('FAIL'), watch = !fail && g.catalyst === 'OK' && g.liquidity === 'OK';
  const order = ['liquidity', 'corroboration', 'volume', 'catalyst'];
  why.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  return { gates: g, verdict: watch ? 'WATCH' : 'PASS', reason: watch ? null : (why[0]?.[1] || 'חסר מידע'), reasons: why.map(x => x[1]), flags, ran };
}

export async function scan(env, q = {}) {
  const pos = Math.min(Math.max(+q.pos || 450, 50), 50000), capMin = +q.capMin || 20e6, capMax = +q.capMax || 500e6, t0 = NOW();
  const tick = await getJSON('https://api.mexc.com/api/v3/ticker/24hr');
  let cg = null, cgNote = null;
  try {
    const pages = await Promise.all([1, 2].map(p => getJSON(`https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page=${p}`)));
    cg = new Map(); for (const x of pages.flat()) { const s = x.symbol.toUpperCase(); if (!cg.has(s)) cg.set(s, x); }
  } catch { cgNote = 'שווי שוק/FDV לא זמין כרגע (CoinGecko): לא הוחל סינון לפי שווי שוק'; }
  const [bybit, okx] = await Promise.all([
    opt('https://api.bybit.com/v5/market/tickers?category=spot', j => new Map(j.result.list.map(x => [x.symbol, +x.turnover24h]))),
    opt('https://www.okx.com/api/v5/market/tickers?instType=SPOT', j => new Map(j.data.map(x => [x.instId.replace('-', ''), +x.volCcy24h]))),
  ]);
  const venuesKnown = !!(bybit || okx);
  let uni = tick.filter(t => /USDT$/.test(t.symbol) && +t.quoteVolume >= CFG.minVolUsd).map(t => ({ t, base: t.symbol.slice(0, -4) }))
    .filter(x => !STABLES.has(x.base) && !/(3L|3S|5L|5S)$/.test(x.base));
  let excluded = 0;
  if (cg) uni = uni.filter(x => { const m = cg.get(x.base)?.market_cap; const ok = m >= capMin && m <= capMax; if (!ok) excluded++; return ok; });
  uni.forEach(x => { x.mcap = cg?.get(x.base)?.market_cap ?? null; x.turn = x.mcap ? +x.t.quoteVolume / x.mcap : +x.t.quoteVolume; });
  uni.sort((a, b) => b.turn - a.turn);
  const picked = uni.slice(0, MAX_COINS);
  const cats = env.KV ? JSON.parse(await env.KV.get('catalysts') || '{}') : {};
  const coins = await Promise.all(picked.map(async ({ t, base, mcap }) => {
    const sym = t.symbol, price = +t.lastPrice, vol24 = +t.quoteVolume;
    const [kl, book] = await Promise.all([
      opt(`https://api.mexc.com/api/v3/klines?symbol=${sym}&interval=1d&limit=31`, j => j),
      opt(`https://api.mexc.com/api/v3/depth?symbol=${sym}&limit=100`, j => j),
    ]);
    const days = kl ? kl.slice(0, -1) : [];              // closed days only
    const med = days.length >= 14 ? median(days.map(k => +k[7])) : null;
    const closes = days.map(k => +k[4]);
    const ch = n => closes.length > n ? (price / closes[closes.length - n] - 1) * 100 : null;
    let spreadPct = null, slipBuy = null, slipSell = null;
    if (book?.bids?.length && book?.asks?.length) {
      const bid = +book.bids[0][0], ask = +book.asks[0][0], mid = (bid + ask) / 2;
      spreadPct = (ask - bid) / mid * 100; slipBuy = slippage(book.asks, pos, mid); slipSell = slippage(book.bids, pos, mid);
    }
    let otherVenues = null, others = 0;
    if (venuesKnown) { otherVenues = 0; for (const m of [bybit, okx]) if (m?.get(sym) > 0) { otherVenues++; others += m.get(sym); } }
    const g = cg?.get(base);
    const c = { sym, base, price, vol24, volMedian: med, volRatio: med ? vol24 / med : null, spreadPct, slipBuy, slipSell, otherVenues,
      mexcShare: others ? vol24 / (vol24 + others) : 1, mcap, fdv: g?.fully_diluted_valuation ?? null, chg7d: ch(7), chg30d: ch(30), catalyst: cats[base] || null };
    const j = judge(c);
    const bear = [j.reason, ...j.flags].filter(Boolean).slice(0, 3).join(' · ') || 'לא זוהה סיכון מובהק מהנתונים הקיימים (אך שחרורי טוקנים ופיזור אחזקות לא נבדקו)';
    return { ...c, ...j, bear, sources: [
      { label: 'MEXC', url: `https://www.mexc.com/exchange/${base}_USDT` },
      ...(g ? [{ label: 'CoinGecko', url: `https://www.coingecko.com/en/coins/${g.id}` }] : []),
      ...(c.catalyst?.url ? [{ label: 'קטליסט', url: c.catalyst.url }] : []) ] };
  }));
  const watch = coins.filter(c => c.verdict === 'WATCH').slice(0, 5);
  return { scannedAt: new Date(t0).toISOString(), pos, capMin, capMax, universe: uni.length, excludedByCap: excluded, analyzed: coins.length, notes: [cgNote, venuesKnown ? null : 'בורסות נוספות (Bybit/OKX) לא זמינות: אימות נפח בין-בורסאי הוא UNKNOWN'].filter(Boolean),
    result: watch.length ? 'WATCH' : 'NO CANDIDATES', watch, ran: coins.filter(c => c.ran), coins: coins.sort((a, b) => (a.verdict === 'WATCH' ? -1 : 0) - (b.verdict === 'WATCH' ? -1 : 0) || b.turn - a.turn) };
}

const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!u.pathname.startsWith('/api/')) {
      const f = (globalThis.FILES || {})[u.pathname === '/' ? '/index.html' : u.pathname];
      if (!f) return new Response('not found', { status: 404 });
      return new Response(f.b64 ? Uint8Array.from(atob(f.b64), c => c.charCodeAt(0)) : f.text, { headers: { 'content-type': f.type, 'cache-control': 'no-cache' } });
    }
    if (env.ACCESS_KEY && req.headers.get('x-key') !== env.ACCESS_KEY) return json({ error: 'unauthorized' }, 401);
    try {
      if (u.pathname === '/api/scan') {
        const ck = new Request('https://cache.local/scan?' + u.searchParams.toString()), cache = globalThis.caches?.default;
        const hit = cache && await cache.match(ck); if (hit && !u.searchParams.get('fresh')) return new Response(hit.body, hit);
        const r = json(await scan(env, Object.fromEntries(u.searchParams))); const c = r.clone();
        if (cache) { const cr = new Response(c.body, { headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'max-age=300' } }); await cache.put(ck, cr); }
        return r;
      }
      if (u.pathname === '/api/catalyst' && req.method === 'POST') {
        if (!env.KV) return json({ error: 'storage unavailable' }, 503);
        const b = await req.json().catch(() => ({})), base = String(b.sym || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 15);
        if (!base) return json({ error: 'sym required' }, 400);
        const all = JSON.parse(await env.KV.get('catalysts') || '{}');
        if (b.delete) delete all[base];
        else {
          const url = String(b.url || '').trim();
          if (url && !/^https:\/\/[^\s]+$/.test(url)) return json({ error: 'url must be https' }, 400);
          if (!isFinite(Date.parse(b.date))) return json({ error: 'bad date' }, 400);
          all[base] = { date: b.date, text: String(b.text || '').slice(0, 200), url, addedAt: NOW() };
        }
        await env.KV.put('catalysts', JSON.stringify(all)); return json({ ok: true });
      }
      if (u.pathname === '/api/catalysts') return json(env.KV ? JSON.parse(await env.KV.get('catalysts') || '{}') : {});
      return json({ error: 'not found' }, 404);
    } catch (e) { return json({ error: String(e.message || e).slice(0, 160) }, 502); }
  },
};
