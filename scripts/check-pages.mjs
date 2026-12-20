// Load every root HTML page in headless Chrome and record title, visible
// text length and uncaught page errors.
//   node scripts/check-pages.mjs baseline /tmp/baseline.json
//   node scripts/check-pages.mjs compare  /tmp/baseline.json
// Compare mode fails if a page gains uncaught errors, loses its title, or
// renders less than half the baseline visible text.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import puppeteer from 'puppeteer-core';

const mode = process.argv[2];
const baselineFile = process.argv[3] || '/tmp/page-baseline.json';
if (mode !== 'baseline' && mode !== 'compare') {
  console.error('Usage: check-pages.mjs baseline|compare [file]');
  process.exit(2);
}

const ROOT = process.cwd();
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.txt': 'text/plain; charset=utf-8',
  '.xml': 'application/xml; charset=utf-8',
  '.woff2': 'font/woff2',
};

const server = http.createServer((req, res) => {
  try {
    let urlPath = decodeURIComponent(new URL(req.url, 'http://127.0.0.1').pathname);
    if (urlPath.endsWith('/')) urlPath += 'index.html';
    const file = path.normalize(path.join(ROOT, urlPath));
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404); res.end('not found'); return;
    }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(res);
  } catch (err) {
    res.writeHead(500); res.end(String(err));
  }
});
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const port = server.address().port;

const pages = fs.readdirSync(ROOT)
  .filter((name) => name.toLowerCase().endsWith('.html'))
  .sort();
console.log('Checking ' + pages.length + ' page(s) on port ' + port);

const browser = await puppeteer.launch({
  executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome',
  headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
});

const results = {};
try {
  for (const name of pages) {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 800 });
    const errors = [];
    page.on('pageerror', (err) => errors.push(String(err && err.message || err).slice(0, 300)));
    page.on('dialog', (dialog) => dialog.dismiss().catch(() => {}));
    let title = '';
    let textLength = 0;
    try {
      await page.goto('http://127.0.0.1:' + port + '/' + encodeURIComponent(name), {
        waitUntil: 'domcontentloaded',
        timeout: 30000,
      });
      await new Promise((resolve) => setTimeout(resolve, 3000));
      const info = await page.evaluate(() => ({
        title: document.title || '',
        textLength: document.body ? document.body.innerText.length : 0,
      }));
      title = info.title;
      textLength = info.textLength;
    } catch (err) {
      errors.push('navigation: ' + String(err && err.message || err).slice(0, 300));
    }
    results[name] = { title, textLength, errors };
    console.log(name + ' | title=' + JSON.stringify(title) +
      ' | text=' + textLength + ' | pageerrors=' + errors.length);
    for (const e of errors) console.log('    ERROR: ' + e);
    await page.close().catch(() => {});
  }
} finally {
  await browser.close().catch(() => {});
  server.close();
}

if (mode === 'baseline') {
  fs.writeFileSync(baselineFile, JSON.stringify(results, null, 2));
  console.log('Baseline written to ' + baselineFile);
} else {
  const baseline = JSON.parse(fs.readFileSync(baselineFile, 'utf8'));
  const regressions = [];
  for (const name of pages) {
    const before = baseline[name];
    const after = results[name];
    if (!before) { regressions.push(name + ': missing from baseline'); continue; }
    if (after.errors.length > before.errors.length) {
      regressions.push(name + ': pageerrors ' + before.errors.length +
        ' -> ' + after.errors.length + ' (' + after.errors.join(' ;; ') + ')');
    }
    if (before.title && !after.title) {
      regressions.push(name + ': title lost (was ' + JSON.stringify(before.title) + ')');
    }
    if (before.textLength > 200 && after.textLength < before.textLength * 0.5) {
      regressions.push(name + ': visible text ' + before.textLength +
        ' -> ' + after.textLength);
    }
  }
  if (regressions.length > 0) {
    console.error('REGRESSIONS:\n' + regressions.join('\n'));
    process.exit(1);
  }
  console.log('No regressions versus baseline.');
}
