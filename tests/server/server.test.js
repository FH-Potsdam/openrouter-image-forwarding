// Integration tests for server.js: the real server runs as a child process and
// forwards to a mock OpenRouter, so every request it makes can be inspected.
// Run with: npm test

import { test, describe, before, after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { startMockUpstream, startServer, sendJSON, sendSSE, freePort } from './helpers.js';

const KEY = 'sk-or-test-key';

let mock;
let server;

before(async () => {
  mock = await startMockUpstream();
  server = await startServer(mock.url);
});

after(async () => {
  await server?.stop();
  await mock?.close();
});

beforeEach(() => mock.reset());

function api(path, { method = 'GET', body, key = KEY, headers = {} } = {}) {
  return fetch(`${server.base}${path}`, {
    method,
    headers: {
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(key ? { 'x-api-key': key } : {}),
      ...headers,
    },
    body: body === undefined ? undefined : (typeof body === 'string' ? body : JSON.stringify(body)),
  });
}

async function pngDataUrl(width, height) {
  const buf = await sharp({
    create: { width, height, channels: 3, background: { r: 200, g: 80, b: 30 } },
  }).png().toBuffer();
  return `data:image/png;base64,${buf.toString('base64')}`;
}

async function dimensionsOf(dataUrl) {
  const b64 = dataUrl.split(',')[1];
  const { width, height, format } = await sharp(Buffer.from(b64, 'base64')).metadata();
  return { width, height, format };
}

const ROUTES = [
  ['GET', '/api/models'],
  ['POST', '/api/chat'],
  ['POST', '/api/generate-image'],
  ['POST', '/api/image-to-prompt'],
  ['POST', '/api/improve-prompt'],
];

// ── Static files ──────────────────────────────────────────────────────────────

describe('static files', () => {
  for (const page of ['chat.html', 'image.html', 'key.html', 'credits.html', 'app.js', 'chat.js', 'i18n.js']) {
    test(`serves ${page} under /images`, async () => {
      const res = await fetch(`${server.base}/${page}`);
      assert.equal(res.status, 200);
    });
  }

  test('does not serve the frontend outside /images', async () => {
    const res = await fetch(server.base.replace('/images', '/chat.html'));
    assert.equal(res.status, 404);
  });

  test('does not expose server.js or .env', async () => {
    for (const p of ['/server.js', '/../server.js', '/.env', '/../.env']) {
      const res = await fetch(`${server.base}${p}`);
      assert.equal(res.status, 404, p);
    }
  });
});

// ── Authentication ────────────────────────────────────────────────────────────

describe('API key handling', () => {
  for (const [method, path] of ROUTES) {
    test(`${method} ${path} returns 401 without x-api-key`, async () => {
      const res = await api(path, { method, key: null, body: method === 'POST' ? {} : undefined });
      assert.equal(res.status, 401);
      assert.equal((await res.json()).error.message, 'Missing x-api-key header');
      assert.equal(mock.requests.length, 0, 'nothing must be forwarded upstream');
    });
  }

  test('converts x-api-key into a Bearer Authorization header', async () => {
    mock.handler = (req, res) => sendJSON(res, 200, { data: [] });
    await api('/api/models');
    assert.equal(mock.requests[0].headers.authorization, `Bearer ${KEY}`);
    assert.equal(mock.requests[0].headers['x-api-key'], undefined);
  });

  test('never logs the API key', async () => {
    mock.handler = (req, res) => sendJSON(res, 500, { error: { message: 'boom' } });
    await api('/api/models');
    assert.ok(!server.output().includes(KEY));
  });
});

// ── /api/models ───────────────────────────────────────────────────────────────

describe('GET /api/models', () => {
  test('proxies the upstream model list', async () => {
    const payload = { data: [{ id: 'openai/gpt-4o', name: 'GPT-4o' }] };
    mock.handler = (req, res) => sendJSON(res, 200, payload);
    const res = await api('/api/models');
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), payload);
    assert.equal(mock.requests[0].method, 'GET');
    assert.equal(mock.requests[0].url, '/api/v1/models');
  });

  test('passes upstream error status and body through', async () => {
    const err = { error: { code: 402, message: 'Insufficient credits' } };
    mock.handler = (req, res) => sendJSON(res, 402, err);
    const res = await api('/api/models');
    assert.equal(res.status, 402);
    assert.deepEqual(await res.json(), err);
  });

  test('wraps a non-JSON upstream response in an error object', async () => {
    mock.handler = (req, res) => { res.writeHead(503, { 'Content-Type': 'text/html' }); res.end('<h1>down</h1>'); };
    const res = await api('/api/models');
    assert.equal(res.status, 503);
    assert.equal((await res.json()).error.message, 'Unexpected response (HTTP 503)');
  });
});

// ── /api/chat ─────────────────────────────────────────────────────────────────

describe('POST /api/chat', () => {
  const messages = [
    { role: 'system', content: '# Role\nYou are terse.' },
    { role: 'user', content: 'Hi' },
  ];

  test('forwards model and messages and always requests streaming', async () => {
    mock.handler = (req, res) => sendSSE(res, ['[DONE]']);
    await (await api('/api/chat', { method: 'POST', body: { model: 'm/x', messages, stream: false } })).text();
    const fwd = mock.requests[0];
    assert.equal(fwd.url, '/api/v1/chat/completions');
    assert.equal(fwd.body.model, 'm/x');
    assert.deepEqual(fwd.body.messages, messages);
    assert.equal(fwd.body.stream, true);
  });

  test('forwards sampler parameters only when present', async () => {
    mock.handler = (req, res) => sendSSE(res, ['[DONE]']);
    await (await api('/api/chat', { method: 'POST', body: { model: 'm/x', messages } })).text();
    const keys = Object.keys(mock.requests[0].body).sort();
    assert.deepEqual(keys, ['messages', 'model', 'stream']);
  });

  test('forwards all sampler parameters and coerces numeric strings', async () => {
    mock.handler = (req, res) => sendSSE(res, ['[DONE]']);
    await (await api('/api/chat', {
      method: 'POST',
      body: {
        model: 'm/x', messages,
        temperature: 0.3, top_p: 0.9, frequency_penalty: 0.5, presence_penalty: -0.5,
        max_tokens: '256', top_k: '40', seed: '7',
        unknown_field: 'dropped',
      },
    })).text();
    const b = mock.requests[0].body;
    assert.equal(b.temperature, 0.3);
    assert.equal(b.top_p, 0.9);
    assert.equal(b.frequency_penalty, 0.5);
    assert.equal(b.presence_penalty, -0.5);
    assert.equal(b.max_tokens, 256);
    assert.equal(b.top_k, 40);
    assert.equal(b.seed, 7);
    assert.equal(b.unknown_field, undefined);
  });

  test('keeps zero values and drops empty strings / null', async () => {
    mock.handler = (req, res) => sendSSE(res, ['[DONE]']);
    await (await api('/api/chat', {
      method: 'POST',
      body: { model: 'm/x', messages, temperature: 0, seed: 0, max_tokens: '', top_k: null },
    })).text();
    const b = mock.requests[0].body;
    assert.equal(b.temperature, 0);
    assert.equal(b.seed, 0);
    assert.ok(!('max_tokens' in b));
    assert.ok(!('top_k' in b));
  });

  test('streams the upstream SSE body through unchanged', async () => {
    const events = [
      { choices: [{ delta: { content: 'Hel' }, index: 0 }] },
      { choices: [{ delta: { content: 'lo' }, index: 0 }] },
      '[DONE]',
    ];
    mock.handler = (req, res) => sendSSE(res, events);
    const res = await api('/api/chat', { method: 'POST', body: { model: 'm/x', messages } });
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-type'), /text\/event-stream/);
    const text = await res.text();
    const expected = events.map(e => `data: ${typeof e === 'string' ? e : JSON.stringify(e)}\n\n`).join('');
    assert.equal(text, expected);
  });

  test('returns upstream errors as JSON with the upstream status', async () => {
    mock.handler = (req, res) => sendJSON(res, 429, { error: { message: 'Rate limited' } });
    const res = await api('/api/chat', { method: 'POST', body: { model: 'm/x', messages } });
    assert.equal(res.status, 429);
    assert.equal((await res.json()).error.message, 'Rate limited');
  });
});

// ── /api/generate-image ───────────────────────────────────────────────────────

describe('POST /api/generate-image', () => {
  const imageResponse = {
    choices: [{ message: { role: 'assistant', images: [{ image_url: { url: 'data:image/png;base64,AAAA' } }] } }],
  };

  test('sends a text-only prompt with image modality', async () => {
    mock.handler = (req, res) => sendJSON(res, 200, imageResponse);
    const res = await api('/api/generate-image', { method: 'POST', body: { prompt: 'a cat', model: 'img/m' } });
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), imageResponse);
    const b = mock.requests[0].body;
    assert.equal(b.model, 'img/m');
    assert.deepEqual(b.modalities, ['image']);
    assert.deepEqual(b.messages, [{ role: 'user', content: 'a cat' }]);
    assert.ok(!('image_config' in b));
    assert.ok(!('stream' in b));
  });

  test('passes aspect_ratio as image_config', async () => {
    mock.handler = (req, res) => sendJSON(res, 200, imageResponse);
    await api('/api/generate-image', { method: 'POST', body: { prompt: 'p', model: 'img/m', aspect_ratio: '16:9' } });
    assert.deepEqual(mock.requests[0].body.image_config, { aspect_ratio: '16:9' });
  });

  test('sends a small reference image unchanged before the prompt', async () => {
    mock.handler = (req, res) => sendJSON(res, 200, imageResponse);
    const ref = await pngDataUrl(64, 32);
    await api('/api/generate-image', { method: 'POST', body: { prompt: 'p', model: 'img/m', reference_image: ref } });
    const content = mock.requests[0].body.messages[0].content;
    assert.deepEqual(content, [
      { type: 'image_url', image_url: { url: ref } },
      { type: 'text', text: 'p' },
    ]);
  });

  test('resizes a large reference image to max 1024px JPEG', async () => {
    mock.handler = (req, res) => sendJSON(res, 200, imageResponse);
    const ref = await pngDataUrl(3000, 1500);
    await api('/api/generate-image', { method: 'POST', body: { prompt: 'p', model: 'img/m', reference_image: ref } });
    const url = mock.requests[0].body.messages[0].content[0].image_url.url;
    assert.match(url, /^data:image\/jpeg;base64,/);
    assert.deepEqual(await dimensionsOf(url), { width: 1024, height: 512, format: 'jpeg' });
  });

  test('passes an https reference URL through unchanged', async () => {
    mock.handler = (req, res) => sendJSON(res, 200, imageResponse);
    const ref = 'https://example.com/cat.jpg';
    await api('/api/generate-image', { method: 'POST', body: { prompt: 'p', model: 'img/m', reference_image: ref } });
    assert.equal(mock.requests[0].body.messages[0].content[0].image_url.url, ref);
  });

  test('rejects an undecodable reference image with 400', async () => {
    const res = await api('/api/generate-image', {
      method: 'POST',
      body: { prompt: 'p', model: 'img/m', reference_image: 'data:image/png;base64,bm90IGFuIGltYWdl' },
    });
    assert.equal(res.status, 400);
    assert.match((await res.json()).error.message, /could not be read/);
    assert.equal(mock.requests.length, 0);
  });

  test('returns 413 when the body exceeds 20 MB', async () => {
    const huge = 'data:image/png;base64,' + 'A'.repeat(21 * 1024 * 1024);
    const res = await api('/api/generate-image', { method: 'POST', body: { prompt: 'p', model: 'm', reference_image: huge } });
    assert.equal(res.status, 413);
    assert.match((await res.json()).error.message, /too large/i);
  });
});

// ── /api/image-to-prompt ──────────────────────────────────────────────────────

describe('POST /api/image-to-prompt', () => {
  test('sends the hidden system prompt and the image, streaming', async () => {
    mock.handler = (req, res) => sendSSE(res, [{ choices: [{ delta: { content: 'a red square' } }] }, '[DONE]']);
    const img = await pngDataUrl(10, 10);
    const res = await api('/api/image-to-prompt', { method: 'POST', body: { image: img, model: 'vis/m' } });
    assert.equal(res.status, 200);
    assert.match(await res.text(), /a red square/);
    const b = mock.requests[0].body;
    assert.equal(b.model, 'vis/m');
    assert.equal(b.stream, true);
    assert.equal(b.messages[0].role, 'system');
    assert.match(b.messages[0].content, /analysing images/);
    assert.deepEqual(b.messages[1].content[0], { type: 'image_url', image_url: { url: img } });
  });

  test('passes an https image URL through unchanged', async () => {
    mock.handler = (req, res) => sendSSE(res, ['[DONE]']);
    await (await api('/api/image-to-prompt', { method: 'POST', body: { image: 'https://example.com/a.png', model: 'v' } })).text();
    assert.equal(mock.requests[0].body.messages[1].content[0].image_url.url, 'https://example.com/a.png');
  });

  test('returns 400 when no image is given', async () => {
    const res = await api('/api/image-to-prompt', { method: 'POST', body: { model: 'v' } });
    assert.equal(res.status, 400);
    assert.equal(mock.requests.length, 0);
  });

  test('returns 400 for an undecodable image', async () => {
    const res = await api('/api/image-to-prompt', {
      method: 'POST', body: { model: 'v', image: 'data:image/png;base64,bm9wZQ==' },
    });
    assert.equal(res.status, 400);
    assert.equal(mock.requests.length, 0);
  });

  test('passes upstream errors through', async () => {
    mock.handler = (req, res) => sendJSON(res, 401, { error: { message: 'No auth' } });
    const res = await api('/api/image-to-prompt', { method: 'POST', body: { image: 'https://x/y.png', model: 'v' } });
    assert.equal(res.status, 401);
  });
});

// ── /api/improve-prompt ───────────────────────────────────────────────────────

describe('POST /api/improve-prompt', () => {
  test('sends the hidden system prompt and the user prompt, streaming', async () => {
    mock.handler = (req, res) => sendSSE(res, [{ choices: [{ delta: { content: 'better' } }] }, '[DONE]']);
    const res = await api('/api/improve-prompt', { method: 'POST', body: { prompt: 'dog in forest', model: 't/m' } });
    assert.match(await res.text(), /better/);
    const b = mock.requests[0].body;
    assert.equal(b.stream, true);
    assert.equal(b.messages[0].role, 'system');
    assert.match(b.messages[0].content, /prompt engineer/);
    assert.deepEqual(b.messages[1], { role: 'user', content: 'dog in forest' });
  });

  test('passes upstream errors through', async () => {
    mock.handler = (req, res) => sendJSON(res, 402, { error: { message: 'Pay up' } });
    const res = await api('/api/improve-prompt', { method: 'POST', body: { prompt: 'p', model: 't' } });
    assert.equal(res.status, 402);
    assert.equal((await res.json()).error.message, 'Pay up');
  });
});

// ── Upstream unreachable ──────────────────────────────────────────────────────

describe('upstream unreachable', () => {
  let offline;
  before(async () => {
    const deadPort = await freePort(); // nothing listens here
    offline = await startServer(`http://127.0.0.1:${deadPort}/api/v1`);
  });
  after(() => offline?.stop());

  for (const [method, path] of ROUTES) {
    test(`${method} ${path} returns 502`, async () => {
      const res = await fetch(`${offline.base}${path}`, {
        method,
        headers: { 'Content-Type': 'application/json', 'x-api-key': KEY },
        body: method === 'POST' ? JSON.stringify({ model: 'm', prompt: 'p', messages: [], image: 'https://x/y.png' }) : undefined,
      });
      assert.equal(res.status, 502);
      assert.match((await res.json()).error.message, /Could not reach OpenRouter/);
    });
  }
});
