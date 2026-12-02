// Pine Script runner: stdin {source, series:[{symbol, tf, candles:[[t,o,h,l,c,v],...]}]}
// stdout {symbol: {long:[0/1...], short:[...], sl:[...]|null, tp:[...]|null, plots:[names]}} or {error}
// A script gives signals by plotting series named LONG and SHORT (1 = signal on that closed bar).
// Optional plots SL / TP = stop / target PRICE for the signal bar (otherwise ATR multiples are used).
const { PineTS } = require('pinets');
const TF = { '5min': '5', '15min': '15', '1h': '60', '4h': '240', '1d': 'D' };
let input = '';
process.stdin.on('data', d => input += d);
process.stdin.on('end', async () => {
  try {
    const { source, series } = JSON.parse(input);
    const out = {};
    for (const s of series) {
      const sec = { '5min': 300, '15min': 900, '1h': 3600, '4h': 14400, '1d': 86400 }[s.tf] * 1000;
      const candles = s.candles.map(k => ({ openTime: k[0], open: k[1], high: k[2], low: k[3], close: k[4], volume: k[5], closeTime: k[0] + sec - 1 }));
      try {
        const r = await new PineTS(candles, s.symbol, TF[s.tf] || '240').run(source);
        const P = r.plots || {}, get = n => P[n] ? P[n].data.map(x => (x.value == null || Number.isNaN(x.value)) ? 0 : +x.value) : null;
        if (!P.LONG && !P.SHORT) { out[s.symbol] = { error: 'no LONG/SHORT plot' }; continue; }
        out[s.symbol] = { long: get('LONG') || candles.map(() => 0), short: get('SHORT') || candles.map(() => 0),
                          sl: get('SL'), tp: get('TP'), plots: Object.keys(P).filter(k => !k.startsWith('__')) };
      } catch (e) { out[s.symbol] = { error: String(e.message || e).slice(0, 300) }; }
    }
    process.stdout.write(JSON.stringify(out));
  } catch (e) { process.stdout.write(JSON.stringify({ error: String(e.message || e) })); }
});
