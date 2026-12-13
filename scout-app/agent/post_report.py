#!/usr/bin/env python3
"""Validate a scout report (JSON file) and publish it to the app's KV store. Stdlib only.
Usage: post_report.py report.json     |     get_task: post_report.py --task
Auth: the environment's proxy injects the Cloudflare credential; the Authorization value below is a placeholder."""
import json, os, subprocess, sys, re, datetime
D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'deploy.json')))
BASE = f"https://api.cloudflare.com/client/v4/accounts/{D['account']}/storage/kv/namespaces/{D['kv']}"
CA = os.environ.get('SSL_CERT_FILE') or '/root/.ccr/ca-bundle.crt'

def kv(method, key, body=None):
    cmd = ['curl', '-sS', '--cacert', CA, '-X', method, f'{BASE}/values/{key}', '-H', 'Authorization: Bearer x']
    if body is not None: cmd += ['-H', 'content-type: text/plain', '--data-binary', body]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    return out

def get(key, default):
    out = kv('GET', key)
    try:
        v = json.loads(out); return default if isinstance(v, dict) and v.get('success') is False else v
    except Exception: return default

HTTPS = re.compile(r'^https://[^\s<>"]{3,300}$')
def s(x, n=400): return str(x if x is not None else '')[:n]
def url(x): return x if isinstance(x, str) and HTTPS.match(x) else None

def clean(r):
    assert isinstance(r, dict), 'report must be an object'
    coins = []
    for c in (r.get('coins') or [])[:12]:
        label = c.get('label'); assert label in ('WATCH', 'PASS'), f"bad label {label!r}"
        cat = c.get('catalyst') or {}
        st = cat.get('status') if cat.get('status') in ('CONFIRMED', 'UNCONFIRMED', 'UNKNOWN') else 'UNKNOWN'
        if label == 'WATCH': assert st == 'CONFIRMED' and url(cat.get('url')), 'WATCH requires a CONFIRMED catalyst with an https source'
        coins.append({'ticker': s(c.get('ticker'), 20), 'chain': s(c.get('chain'), 30), 'label': label, 'reason': s(c.get('reason')),
            'catalyst': {'status': st, 'text': s(cat.get('text')), 'date': s(cat.get('date'), 20), 'url': url(cat.get('url'))},
            'liquidity': s(c.get('liquidity')), 'volume': s(c.get('volume')), 'unlock': s(c.get('unlock')), 'supply': s(c.get('supply')),
            'move': s(c.get('move')), 'bear': s(c.get('bear')), 'unknown': [s(x, 80) for x in (c.get('unknown') or [])[:10]],
            'sources': [{'label': s(x.get('label'), 40), 'url': url(x.get('url'))} for x in (c.get('sources') or [])[:8] if url(x.get('url'))]})
    watch = [c for c in coins if c['label'] == 'WATCH']; assert len(watch) <= 5, 'max 5 WATCH'
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return {'id': now.replace(':', '').replace('-', ''), 'scannedAt': s(r.get('scannedAt'), 40) or now, 'inputs': s(r.get('inputs'), 300),
        'result': 'WATCH' if watch else 'NO CANDIDATES', 'coins': coins, 'gaps': [s(x, 300) for x in (r.get('gaps') or [])[:20]],
        'sources': [s(x, 200) for x in (r.get('sources') or [])[:20]]}

if __name__ == '__main__':
    if sys.argv[1:] == ['--task']:
        cfg, pend, rep = get('config', None), get('pending', None), get('report', None)
        print(json.dumps({'config': cfg, 'pending': pend, 'lastScanAt': (rep or {}).get('scannedAt')}, ensure_ascii=False)); sys.exit(0)
    rep = clean(json.load(open(sys.argv[1])))
    hist = [h for h in get('hist', []) if isinstance(h, dict)]
    hist = ([rep] + hist)[:10]
    kv('PUT', 'report', json.dumps(rep, ensure_ascii=False)); kv('PUT', 'hist', json.dumps(hist, ensure_ascii=False)); kv('DELETE', 'pending')
    print('published', rep['id'], rep['result'], len(rep['coins']), 'coins')
