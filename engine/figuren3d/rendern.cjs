// Rendert alle 3D-Modelle als Bildstreifen nach assets/figuren/ (nur nötig, wenn sich modelle.js ändert).
//   npm i three   (irgendwo), dann: THREE_DIR=.../node_modules/three node engine/figuren3d/rendern.cjs [name ...]
const http = require('http'), fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const D = process.env.THREE_DIR, HIER = __dirname, ZIEL = path.join(HIER, '..', '..', 'assets', 'figuren');
const srv = http.createServer((q, r) => {
  const u = q.url.split('?')[0], f = u.startsWith('/three/') ? path.join(D, u.slice(7)) : path.join(HIER, u === '/' ? 'seite.html' : u);
  if (!fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'content-type': f.endsWith('.html') ? 'text/html' : 'text/javascript' }); r.end(fs.readFileSync(f));
}).listen(0, async () => {
  fs.mkdirSync(ZIEL, { recursive: true });
  const b = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const wahl = process.argv.slice(2), p = await b.newPage();
  p.on('pageerror', e => console.log('FEHLER', e.message)); p.on('console', m => m.type() === 'error' && console.log(m.text()));
  await p.goto(`http://localhost:${srv.address().port}/`); await p.waitForFunction('window.bereit');
  const alle = await p.evaluate('namen()');
  for (const n of alle.filter(n => !wahl.length || wahl.includes(n))) {
    const t = Date.now();
    try { const d = await p.evaluate(n => zeichne(n), n); fs.writeFileSync(path.join(ZIEL, n + '.webp'), Buffer.from(d.split(',')[1], 'base64')); console.log(n, Date.now() - t, 'ms'); } catch (e) { console.log('FEHLER', n, e.message.slice(0, 300)); }
  }
  await b.close(); srv.close();
});
