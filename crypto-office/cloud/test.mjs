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
