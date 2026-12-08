// Test helpers: a mock OpenRouter upstream and a launcher for the real server.js.

import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');

export async function freePort() {
  const srv = createServer();
  srv.listen(0, '127.0.0.1');
  await once(srv, 'listening');
  const { port } = srv.address();
  srv.close();
  await once(srv, 'close');
  return port;
}

// Mock upstream. Every request is recorded in `requests`; responses come from
// `mock.handler(req, res, body)`, which tests replace as needed.
export async function startMockUpstream() {
  const mock = {
    requests: [],
    handler: (req, res) => sendJSON(res, 200, { ok: true }),
  };
  const server = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const raw = Buffer.concat(chunks).toString();
    let body = null;
    try { body = raw ? JSON.parse(raw) : null; } catch { body = raw; }
    mock.requests.push({ method: req.method, url: req.url, headers: req.headers, body });
    mock.handler(req, res, body);
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  mock.url = `http://127.0.0.1:${server.address().port}/api/v1`;
  mock.reset = () => {
    mock.requests.length = 0;
    mock.handler = (req, res) => sendJSON(res, 200, { ok: true });
  };
  mock.close = () => new Promise(r => { server.closeAllConnections(); server.close(r); });
  return mock;
}

export function sendJSON(res, status, data) {
  res.writeHead(status, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(data));
}

export function sendSSE(res, events) {
  res.writeHead(200, { 'Content-Type': 'text/event-stream' });
  for (const e of events) res.write(`data: ${typeof e === 'string' ? e : JSON.stringify(e)}\n\n`);
  res.end();
}

// Starts server.js on a free port with the given upstream base URL.
export async function startServer(upstreamUrl) {
  const port = await freePort();
  const proc = spawn(process.execPath, ['server.js'], {
    cwd: ROOT,
    env: { ...process.env, PORT: String(port), OPENROUTER_BASE_URL: upstreamUrl },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let output = '';
  proc.stdout.on('data', d => { output += d; });
  proc.stderr.on('data', d => { output += d; });
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`server did not start:\n${output}`)), 10_000);
    proc.stdout.on('data', () => {
      if (output.includes('Server running')) { clearTimeout(timer); resolve(); }
    });
    proc.on('exit', code => { clearTimeout(timer); reject(new Error(`server exited (${code}):\n${output}`)); });
  });
  return {
    base: `http://127.0.0.1:${port}/images`,
    output: () => output,
    stop: async () => { proc.kill(); await once(proc, 'exit'); },
  };
}
