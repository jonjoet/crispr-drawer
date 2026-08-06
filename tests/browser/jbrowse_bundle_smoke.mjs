#!/usr/bin/env node
/** Open a generated guide bundle in pinned JBrowse Web and verify target-local tracks load. */

import { createReadStream, readFileSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { extname, join, normalize, resolve } from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const [bundleArg, webArg, artifactArg] = process.argv.slice(2);
if (!bundleArg || !webArg || !artifactArg) {
  throw new Error('usage: jbrowse_bundle_smoke.mjs BUNDLE WEB_ROOT ARTIFACT_DIR');
}
const bundle = resolve(bundleArg);
const webRoot = resolve(webArg);
const artifactRoot = resolve(artifactArg);
const config = JSON.parse(readFileSync(join(bundle, 'config.json'), 'utf8'));
const failures = [];
const requests = [];

const mime = {
  '.css': 'text/css', '.fai': 'text/plain', '.fasta': 'text/plain',
  '.gff3': 'text/plain', '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png',
  '.svg': 'image/svg+xml', '.wasm': 'application/wasm',
};

function safe(root, requested) {
  const path = resolve(root, `.${normalize(`/${requested}`)}`);
  if (!(path === root || path.startsWith(`${root}/`))) throw new Error('request path traversal');
  return path;
}

function serve(req, res) {
  const raw = new URL(req.url, 'http://127.0.0.1').pathname;
  requests.push(raw);
  const isBundle = raw === '/bundle' || raw.startsWith('/bundle/');
  const root = isBundle ? bundle : webRoot;
  const requested = isBundle ? raw.slice('/bundle'.length) || '/' : raw;
  let path = safe(root, requested);
  try { if (statSync(path).isDirectory()) path = join(path, 'index.html'); } catch {}
  let stat;
  try { stat = statSync(path); } catch { res.writeHead(404); res.end(); return; }
  res.setHeader('Accept-Ranges', 'bytes');
  res.setHeader('Content-Type', mime[extname(path)] || 'application/octet-stream');
  const range = req.headers.range;
  if (range) {
    const match = /^bytes=(\d*)-(\d*)$/.exec(range);
    if (!match) { res.writeHead(416); res.end(); return; }
    const start = match[1] ? Number(match[1]) : 0;
    const end = match[2] ? Math.min(Number(match[2]), stat.size - 1) : stat.size - 1;
    res.writeHead(206, {
      'Content-Length': end - start + 1,
      'Content-Range': `bytes ${start}-${end}/${stat.size}`,
    });
    createReadStream(path, { start, end }).pipe(res);
  } else {
    res.writeHead(200, { 'Content-Length': stat.size });
    createReadStream(path).pipe(res);
  }
}

const server = createServer(serve);
await new Promise(done => server.listen(0, '127.0.0.1', done));
const port = server.address().port;
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
page.on('pageerror', error => failures.push(`pageerror: ${error.message}`));
page.on('console', message => {
  if (message.type() === 'error') failures.push(`console.error: ${message.text()}`);
});
page.on('requestfailed', request => failures.push(`requestfailed: ${request.url()}`));
page.on('response', response => {
  if (response.status() >= 400) failures.push(`HTTP ${response.status()}: ${response.url()}`);
});

try {
  await page.goto(`http://127.0.0.1:${port}/?config=/bundle/config.json`, {
    timeout: 60_000, waitUntil: 'domcontentloaded',
  });
  await page.waitForSelector('[data-testid^="view-container-"]', { timeout: 60_000 });
  for (const track of config.tracks) {
    await page.waitForSelector(`[data-testid^="display-${track.trackId}"]`, {
      state: 'attached', timeout: 60_000,
    });
  }
  await page.waitForFunction(
    () => document.body.innerText.includes('annotated'), null, { timeout: 60_000 },
  );
  await page.waitForTimeout(1500);
  if (failures.length) throw new Error(failures.join('\n'));
  const bundleRequests = [...new Set(requests.filter(path => path.startsWith('/bundle/')))].sort();
  for (const required of ['/bundle/config.json', '/bundle/guides.gff3',
    '/bundle/targets.fasta.fai']) {
    if (!bundleRequests.includes(required)) throw new Error(`missing bundle request: ${required}`);
  }
  await page.screenshot({ path: join(artifactRoot, 'jbrowse-guide-bundle.png'), fullPage: true });
  writeFileSync(join(artifactRoot, 'browser-assertions.json'), `${JSON.stringify({
    browser_errors: failures,
    bundle_requests: bundleRequests,
    jbrowse_version: '4.3.0',
    tracks_opened: config.tracks.map(track => track.trackId),
  }, null, 2)}\n`);
  console.log(`guide bundle browser smoke: PASS (${config.tracks.length} tracks)`);
} finally {
  await page.close();
  await browser.close();
  await new Promise(done => server.close(done));
}
