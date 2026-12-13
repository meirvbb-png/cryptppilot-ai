import w, { slippage, median, judge, scan } from './worker_src.mjs';
const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exit(1); } };
// slippage: book of $1000 at 1.00 then $5000 at 1.02; $2000 order
ok(Math.abs(slippage([[1, 1000], [1.02, 5000]], 1000, 1) ) < 1e-9, 'fits top level = 0 slip');
const s2 = slippage([[1, 1000], [1.02, 5000]], 2000, 1); ok(s2 > 0.9 && s2 < 1.1, 'slip ~1% ' + s2);
ok(slippage([[1, 100]], 1000, 1) === null, 'thin book → null');
ok(median([5, 1, 3]) === 3 && median([1, 2, 3, 4]) === 2.5, 'median');
const base = { slipBuy: 0.2, slipSell: 0.2, spreadPct: 0.1, volRatio: 1.2, otherVenues: 2, mexcShare: 0.5, fdv: null, mcap: 1e8, chg7d: 5, chg30d: 10, catalyst: null };
const NOW = Date.parse('2026-12-10');
let j = judge(base, undefined, NOW); ok(j.verdict === 'PASS' && j.gates.catalyst === 'UNKNOWN' && /קטליסט/.test(j.reason), 'no catalyst → PASS');
j = judge({ ...base, catalyst: { date: '2026-12-20', url: 'https://x.io/a' } }, undefined, NOW); ok(j.verdict === 'WATCH', 'verified catalyst + liquid → WATCH');
j = judge({ ...base, catalyst: { date: '2026-12-20', url: '' } }, undefined, NOW); ok(j.verdict === 'PASS' && j.gates.catalyst === 'FAIL', 'rumor w/o source is not a catalyst');
j = judge({ ...base, catalyst: { date: '2027-03-01', url: 'https://x.io' } }, undefined, NOW); ok(j.verdict === 'PASS', 'catalyst outside 30d');
j = judge({ ...base, slipBuy: 2, catalyst: { date: '2026-12-20', url: 'https://x.io' } }, undefined, NOW); ok(j.verdict === 'PASS' && j.gates.liquidity === 'FAIL' && /סליפג/.test(j.reason), 'thin exit liquidity beats a good catalyst');
j = judge({ ...base, otherVenues: 0, catalyst: { date: '2026-12-20', url: 'https://x.io' } }, undefined, NOW); ok(j.verdict === 'PASS' && j.gates.corroboration === 'FAIL', 'single venue');
j = judge({ ...base, otherVenues: null, catalyst: { date: '2026-12-20', url: 'https://x.io' } }, undefined, NOW); ok(j.gates.corroboration === 'UNKNOWN' && j.verdict === 'WATCH', 'unknown venues stay UNKNOWN (shown, not guessed)');
j = judge({ ...base, chg7d: 80 }, undefined, NOW); ok(j.ran && j.flags.some(f => /כבר רץ/.test(f)), 'already ran flagged');
j = judge({ ...base, volRatio: 0.1 }, undefined, NOW); ok(j.gates.volume === 'FAIL', 'dead volume');
// worker auth + catalyst validation with fake KV
const kv = new Map(), env = { ACCESS_KEY: 'k', KV: { get: async k => kv.get(k) ?? null, put: async (k, v) => kv.set(k, v) } };
const call = (p, o = {}) => w.fetch(new Request('https://x' + p, { ...o, headers: { 'x-key': 'k', ...(o.headers || {}) } }), env);
ok((await w.fetch(new Request('https://x/api/scan'), env)).status === 401, 'auth');
ok((await call('/api/catalyst', { method: 'POST', body: JSON.stringify({ sym: 'abc', date: 'nope' }) })).status === 400, 'bad date rejected');
ok((await call('/api/catalyst', { method: 'POST', body: JSON.stringify({ sym: 'abc', date: '2026-12-20', url: 'javascript:alert(1)' }) })).status === 400, 'non-https rejected');
ok((await call('/api/catalyst', { method: 'POST', body: JSON.stringify({ sym: 'abc', date: '2026-12-20', url: 'https://ex.com/post', text: 'mainnet' }) })).status === 200, 'add');
ok(JSON.parse(kv.get('catalysts')).ABC.url === 'https://ex.com/post', 'stored');
console.log('unit tests passed');
if (process.env.LIVE) {
  const r = await scan({ KV: env.KV }, { pos: 450, capMin: 1e6, capMax: 5e9 });
  console.log('LIVE', r.scannedAt, 'universe', r.universe, 'analyzed', r.analyzed, 'result', r.result, 'notes', r.notes);
  for (const c of r.coins.slice(0, 8)) console.log(c.base.padEnd(8), c.verdict, JSON.stringify(c.gates), 'slip', c.slipBuy?.toFixed(2), 'ratio', c.volRatio?.toFixed(2), 'chg7d', c.chg7d?.toFixed(0), '|', c.reason);
}
