// Scout App: phone dashboard for the crypto-scout agent. The agent (Claude, scheduled) writes reports to KV;
// this Worker only stores settings/requests and serves reports. It never trades and holds no exchange keys.
const j = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
const rd = async (env, k, d) => { try { const v = await env.KV.get(k); return v ? JSON.parse(v) : d; } catch { return d; } };
export const DEFAULTS = { exchange: 'MEXC', capMin: 20e6, capMax: 500e6, position: 450, auto: false };
export function cleanConfig(b) {
  const c = { exchange: 'MEXC', capMin: +b.capMin, capMax: +b.capMax, position: +b.position, auto: !!b.auto };
  if (!(c.capMin >= 0 && c.capMax > c.capMin && c.capMax <= 1e12)) return null;
  if (!(c.position >= 50 && c.position <= 50000)) return null;
  return c;
}
export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!u.pathname.startsWith('/api/')) {
      const f = (globalThis.FILES || {})[u.pathname === '/' ? '/index.html' : u.pathname];
      if (!f) return new Response('not found', { status: 404 });
      return new Response(f.b64 ? Uint8Array.from(atob(f.b64), c => c.charCodeAt(0)) : f.text, { headers: { 'content-type': f.type, 'cache-control': 'no-cache' } });
    }
    if (!env.ACCESS_KEY || req.headers.get('x-key') !== env.ACCESS_KEY) return j({ error: 'unauthorized' }, 401);
    if (!env.KV) return j({ error: 'storage unavailable' }, 503);
    if (u.pathname === '/api/state') {
      const [config, report, hist, pending] = await Promise.all([rd(env, 'config', DEFAULTS), rd(env, 'report', null), rd(env, 'hist', []), rd(env, 'pending', null)]);
      return j({ config, report, pending, hist: hist.map(h => ({ id: h.id, scannedAt: h.scannedAt, result: h.result, n: h.coins?.length || 0 })) });
    }
    if (u.pathname === '/api/report') { const id = u.searchParams.get('id'); const h = (await rd(env, 'hist', [])).find(x => x.id === id); return h ? j(h) : j({ error: 'not found' }, 404); }
    if (req.method !== 'POST') return j({ error: 'not found' }, 404);
    if (u.pathname === '/api/config') {
      const c = cleanConfig(await req.json().catch(() => ({}))); if (!c) return j({ error: 'bad config' }, 400);
      await env.KV.put('config', JSON.stringify(c)); return j({ ok: true, config: c });
    }
    if (u.pathname === '/api/request') {
      const p = await rd(env, 'pending', null); if (p) return j({ ok: true, pending: p });
      const n = { at: new Date().toISOString() }; await env.KV.put('pending', JSON.stringify(n)); return j({ ok: true, pending: n });
    }
    return j({ error: 'not found' }, 404);
  },
};
