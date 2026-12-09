#!/usr/bin/env node
// Read-only public MEXC spot data. No keys, no trading.
const [,, cmd, sym = 'BTCUSDT', iv = '15m', lim = '200'] = process.argv;
const B = 'https://api.mexc.com/api/v3';
const get = async p => { const r = await fetch(B + p); if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); };
const S = sym.replace(/[^A-Za-z0-9]/g, '').toUpperCase();
try {
  if (cmd === 'price') console.log(JSON.stringify(await get(`/ticker/24hr?symbol=${S}`)));
  else if (cmd === 'klines') console.log(JSON.stringify((await get(`/klines?symbol=${S}&interval=${iv}&limit=${Math.min(+lim, 500)}`))
    .map(k => ({ t: k[0], o: +k[1], h: +k[2], l: +k[3], c: +k[4], v: +k[5] }))));
  else if (cmd === 'depth') console.log(JSON.stringify(await get(`/depth?symbol=${S}&limit=20`)));
  else console.log('usage: market.mjs price|klines|depth SYMBOL [INTERVAL] [LIMIT]');
} catch (e) { console.error('error', e.message); process.exit(1); }
