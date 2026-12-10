import base64, json, pathlib
R = pathlib.Path(__file__).parent
T = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.png': 'image/png'}
files = {}
for p in sorted((R / 'web').iterdir()):
    t = T[p.suffix]
    files['/' + p.name] = {'type': t, 'b64': base64.b64encode(p.read_bytes()).decode()} if p.suffix == '.png' else {'type': t, 'text': p.read_text()}
(R / 'dist').mkdir(exist_ok=True)
(R / 'dist/worker.js').write_text('globalThis.FILES = ' + json.dumps(files) + ';\n' + (R / 'worker_src.mjs').read_text())
print('dist/worker.js', (R / 'dist/worker.js').stat().st_size)
