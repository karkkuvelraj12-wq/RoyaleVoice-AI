const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const root = __dirname;
const HOST = process.env.HOST || '127.0.0.1';
const PORT = Number(process.env.PORT || 5173);

const STATIC_FILES = {
  '/': { file: 'index.html', type: 'text/html; charset=utf-8' },
  '/index.html': { file: 'index.html', type: 'text/html; charset=utf-8' },
  '/styles.css': { file: 'styles.css', type: 'text/css; charset=utf-8' },
  '/app.js': { file: 'app.js', type: 'text/javascript; charset=utf-8' },
  '/frontend/catalog.js': { file: 'frontend/catalog.js', type: 'text/javascript; charset=utf-8' },
  '/frontend/parser.js': { file: 'frontend/parser.js', type: 'text/javascript; charset=utf-8' },
  '/frontend/a11y.js': { file: 'frontend/a11y.js', type: 'text/javascript; charset=utf-8' },
  '/frontend/render.js': { file: 'frontend/render.js', type: 'text/javascript; charset=utf-8' },
  '/frontend/bridge-client.js': { file: 'frontend/bridge-client.js', type: 'text/javascript; charset=utf-8' },
  '/shared/catalog.json': { file: 'shared/catalog.json', type: 'application/json; charset=utf-8' }
};

function setSecurityHeaders(res) {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader(
    'Content-Security-Policy',
    "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:* ws://[::1]:*; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
  );
}

function handleRequest(req, res) {
  setSecurityHeaders(res);
  if (!['GET', 'HEAD'].includes(req.method)) {
    res.writeHead(405, { Allow: 'GET, HEAD' });
    res.end('Method not allowed');
    return;
  }

  let pathname;
  try {
    pathname = new URL(req.url || '/', 'http://127.0.0.1').pathname;
  } catch {
    res.writeHead(400);
    res.end('Bad request');
    return;
  }

  if (pathname === '/healthz') {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify({ status: 'ok', mode: 'dashboard' }));
    return;
  }

  const entry = STATIC_FILES[pathname];
  if (!entry) {
    res.writeHead(404);
    res.end('Not found');
    return;
  }

  const targetPath = path.resolve(root, entry.file);
  if (!targetPath.startsWith(root + path.sep)) {
    res.writeHead(403);
    res.end('Forbidden');
    return;
  }

  fs.readFile(targetPath, (error, data) => {
    if (error) {
      res.writeHead(500);
      res.end('Could not load file');
      return;
    }
    res.setHeader('Content-Type', entry.type);
    res.writeHead(200);
    if (req.method === 'HEAD') {
      res.end();
      return;
    }
    res.end(data);
  });
}

const server = http.createServer(handleRequest);

if (require.main === module) {
  server.listen(PORT, HOST, () => {
    console.log(`RoyaleVoice: http://${HOST}:${PORT}`);
  });
}

module.exports = { server, handleRequest, STATIC_FILES };
