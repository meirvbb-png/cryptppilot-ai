import w, { ema, rsi, atr, analyze, makeSignal, office } from './worker_src.mjs';
const assert = (c, m) => { if (!c) { console.log('FAIL', m); process.exit(1); } };
// synthetic uptrend with pullback
const mk = (f, n = 300) => Array.from({ length: n }, (_, i) => { const p = f(i); return { t: i * 9e5, o: p, h: p * 1.003, l: p * 0.997, c: p, v: 100 + (i % 7) }; });
const up = mk(i => 100 + i * 0.3 + Math.sin(i / 5) * 1.2);
const ind = analyze(up); assert(ind.trend === 'up', 'trend up');
assert(rsi(up.map(x => x.c)).at(-1) > 0 && atr(up).at(-1) > 0, 'rsi/atr');
const flat = analyze(mk(i => 100 + Math.sin(i / 3)));
assert(makeSignal('X', '15m', flat).side === null, 'range → no signal');
// force a signal
const s = makeSignal('X', '15m', { ...ind, price: ind.ema20, rsi: 50 });
assert(s.side === 'LONG' && s.sl < s.entry && s.tp1 > s.entry && s.tp2 > s.tp1, 'long levels');
assert(Math.abs((s.entry - s.sl) * s.qty - 6.75) < 1e-6, 'risk = 1.5% of $450');
const sd = makeSignal('X', '15m', { ...analyze(mk(i => 300 - i * 0.3 + Math.sin(i / 5) * 1.2)), price: 0, rsi: 50 });
console.log('short-ish sample side:', sd.side);
// worker with stub AI + no network for static/404/auth
globalThis.FILES = { '/index.html': { text: '<h1>ok</h1>', type: 'text/html' } };
let r = await w.fetch(new Request('https://x/'), {}); assert(r.status === 200 && (await r.text()) === '<h1>ok</h1>', 'static');
r = await w.fetch(new Request('https://x/api/pairs'), { ACCESS_KEY: 'k' }); assert(r.status === 401, 'auth required');
r = await w.fetch(new Request('https://x/api/pairs', { headers: { 'x-key': 'k' } }), { ACCESS_KEY: 'k' }); assert(r.status === 200, 'auth ok');
r = await w.fetch(new Request('https://x/api/ohlcv?symbol=EVILUSDT'), {}); assert(r.status === 400, 'unsupported pair rejected');
console.log('unit tests passed');
if (process.env.LIVE) {
  const env = { AI: { run: async (m, a) => ({ response: 'STUB ' + a.messages[0].content.slice(-20) }) } };
  const res = await office(env, 'ETHUSDT', '15m', 'מה המצב?');
  console.log('live:', res.src, res.sig.side, res.ind.trend, res.ind.price, '| ai', res.aiUsed);
  const sigs = await (await w.fetch(new Request('https://x/api/signals?tf=15m'), env)).json();
  console.log('signals:', sigs.signals.map(s => `${s.sym}:${s.side || (s.error ? 'ERR' : '-')}`).join(' '));
  const noai = await office({}, 'BTCUSDT', '1h', ''); console.log('fallback ok:', !noai.aiUsed, noai.agents.manager.slice(0, 50));
}
// ---- demo engine tests ----
import { openTrade, runTrade, stats as stt, tick } from './worker_src.mjs';
{
  const st = { open: [], closed: [], seen: {}, cool: {} };
  const sig = { sym: 'T', tf: '15m', side: 'LONG', entry: 100, sl: 98, tp1: 103, tp2: 105, barT: 1, safeLeverage: true };
  const t = openTrade(st, sig, 1_000_000_000_000); assert(t && Math.abs(t.qty * (t.entry - t.sl) - 6.75) < 1e-6, 'demo risk 1.5%');
  assert(openTrade(st, sig, 1_000_000_001_000) === null, 'no duplicate');
  const m = (t0, o, h, l, c) => ({ t: t0, o, h, l, c, v: 1 }), T0 = Math.floor(t.openedMs / 60000) * 60000 + 60000;
  // TP1 then TP2
  runTrade(t, [m(T0, 100, 103.5, 99.5, 103), m(T0 + 6e4, 103, 105.5, 102, 105)], t.openedMs + 1e5);
  assert(t.status === 'closed' && t.reason === 'tp2' && t.pnl > 0 && t.r > 1, 'tp1+tp2 profit ' + t.pnl);
  const st2 = { open: [], closed: [], seen: {}, cool: {} }; const u = openTrade(st2, { ...sig, sym: 'U' }, 1_000_000_000_000);
  runTrade(u, [m(T0, 100, 100.5, 97.5, 98)], u.openedMs + 1e5);
  assert(u.status === 'closed' && u.reason === 'sl' && u.pnl < -6.7 && u.pnl > -7.5, 'sl loss ~ -1.5% incl fees ' + u.pnl);
  // SL and TP in the same candle → SL first
  const v = openTrade({ open: [], closed: [], seen: {}, cool: {} }, { ...sig, sym: 'V' }, 1_000_000_000_000);
  runTrade(v, [m(T0, 100, 104, 97, 100)], v.openedMs + 1e5); assert(v.reason === 'sl', 'sl wins ties');
  // short + breakeven after tp1
  const sh = openTrade({ open: [], closed: [], seen: {}, cool: {} }, { sym: 'W', tf: '15m', side: 'SHORT', entry: 100, sl: 102, tp1: 97, tp2: 95, barT: 2, safeLeverage: true }, 1_000_000_000_000);
  runTrade(sh, [m(T0, 100, 100, 96.5, 97), m(T0 + 6e4, 97, 100.5, 96, 100)], sh.openedMs + 1e5);
  assert(sh.reason === 'be' && sh.pnl > 3.5 && sh.pnl < 5.5, 'be after tp1 keeps half profit ' + sh.pnl);
  assert(stt({ open: [], closed: [t, u] }).n === 2, 'stats');
  // time stop
  const tm = openTrade({ open: [], closed: [], seen: {}, cool: {} }, { ...sig, sym: 'X' }, 1_000_000_000_000);
  runTrade(tm, [m(T0, 100, 101, 99.5, 100.5)], tm.openedMs + 25 * 3600e3); assert(tm.reason === 'time', 'time stop');
  // KV-backed tick with fake storage
  const kv = new Map(); const env = { KV: { get: async k => kv.get(k) ?? null, put: async (k, v) => kv.set(k, v) } };
  await tick(env, Date.now(), 3); assert(!kv.has('S'), 'no scan off-schedule');
  console.log('demo engine tests passed');
  if (process.env.LIVE) { await tick(env, Date.now(), 2); const S = JSON.parse(kv.get('S') || '{"open":[]}'); console.log('live tick open trades:', S.open.map(x => x.sym + ' ' + x.side)); }
}
