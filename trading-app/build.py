import base64, json, pathlib
R = pathlib.Path(__file__).parent
T = {'.html': 'text/html; charset=utf-8', '.json': 'application/json', '.js': 'text/javascript; charset=utf-8', '.png': 'image/png'}
F = {}
for p in sorted((R / 'web').iterdir()):
    F['/' + p.name] = {'type': T[p.suffix], 'b64': base64.b64encode(p.read_bytes()).decode()} if p.suffix == '.png' else {'type': T[p.suffix], 'text': p.read_text()}
(R / 'dist').mkdir(exist_ok=True)
(R / 'dist/worker.js').write_text('globalThis.FILES = ' + json.dumps(F) + ';\n' + (R / 'worker_src.mjs').read_text())
print('dist/worker.js', (R / 'dist/worker.js').stat().st_size)
