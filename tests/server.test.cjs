const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { handleRequest } = require('../server.cjs');

function invokeHandler(reqPath, method = 'GET') {
  return new Promise(resolve => {
    const headers = {};
    let statusCode = 200;
    const chunks = [];
    const req = { url: reqPath, method };
    const res = {
      setHeader(k, v) { headers[k.toLowerCase()] = v; },
      writeHead(code, extraHeaders = {}) {
        statusCode = code;
        for (const [k, v] of Object.entries(extraHeaders)) {
          headers[k.toLowerCase()] = v;
        }
      },
      end(chunk) {
        if (chunk) chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk)));
        resolve({ status: statusCode, headers, body: Buffer.concat(chunks).toString('utf8') });
      }
    };
    handleRequest(req, res);
  });
}

test('HTTP handler enforces security headers, routes, and method allowlist', async () => {
  const rootRes = await invokeHandler('/');
  assert.equal(rootRes.status, 200);
  assert.equal(rootRes.headers['x-content-type-options'], 'nosniff');
  assert.equal(rootRes.headers['x-frame-options'], 'DENY');
  assert.match(rootRes.headers['content-security-policy'], /default-src 'self'/);

  const catalogRes = await invokeHandler('/shared/catalog.json');
  assert.equal(catalogRes.status, 200);
  const catalog = JSON.parse(catalogRes.body);
  assert.ok(catalog.cards.Knight && catalog.locations['back left']);

  const healthRes = await invokeHandler('/healthz');
  assert.equal(healthRes.status, 200);
  assert.equal(JSON.parse(healthRes.body).status, 'ok');

  const notFound = await invokeHandler('/../bridge.py');
  assert.equal(notFound.status, 404);

  const methodNotAllowed = await invokeHandler('/', 'POST');
  assert.equal(methodNotAllowed.status, 405);
});

test('HTML meets core WCAG 2.2 AA semantic and accessibility landmarks', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
  assert.match(html, /<html lang="en">/);
  assert.match(html, /class="skip-link" href="#main-content"/);
  assert.match(html, /<main id="main-content"/);
  assert.match(html, /aria-live="polite"/);
  assert.match(html, /aria-live="assertive"/);
  assert.match(html, /id="emergency-stop"/);
  assert.match(html, /id="mic-select"/);
  assert.match(html, /id="text-size-select"/);
  assert.match(html, /id="contrast-toggle"/);
  assert.match(html, /id="motion-toggle"/);
});
