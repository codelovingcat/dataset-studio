// node --test tests/cloudflare.mjs (Node 22+). No live credentials or network calls.
import assert from 'node:assert/strict';
import test from 'node:test';
import worker from '../web/_worker.js';

const site = 'https://dataset-studio.turkishtechcommunity.com';
const backend = 'https://dataset-studio-ttc.onrender.com';
const request = (path, options) => new Request(site + path, options);
const headers = { Origin: site, 'X-Studio': '1', 'Content-Length': '2' };

test('static files stay on Cloudflare', async () => {
  const env = { ASSETS: { fetch: (req) => new Response(new URL(req.url).pathname) } };
  for (const path of ['/', '/ui.js', '/app.js', '/style.css', '/actions.js', '/batch.js', '/mark.svg']) {
    const response = await worker.fetch(request(path), env);
    assert.equal(await response.text(), path);
  }
});

test('only the approved site and bounded same-origin writes reach FastAPI', async (t) => {
  const upstream = t.mock.method(globalThis, 'fetch', async () => new Response('unexpected'));
  for (const [extra, status] of [
    [{ Origin: 'https://other.invalid' }, 403],
    [{ 'X-Studio': '0' }, 403],
    [{ 'Content-Length': '' }, 411],
    [{ 'Content-Length': '16000000' }, 413],
  ]) {
    const req = request('/api/datasets', { method: 'POST', headers: { ...headers, ...extra }, body: '{}' });
    assert.equal((await worker.fetch(req, {})).status, status);
  }
  const preview = new Request('https://preview.invalid/api/session');
  assert.equal((await worker.fetch(preview, {})).status, 403);
  assert.equal(upstream.mock.callCount(), 0);
});

test('session cookie, POST and file responses are passed through without caching', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    assert.equal(init.redirect, 'manual');
    assert.equal(init.headers.get('Cookie'), 'studio=sample_token');
    assert.equal(init.headers.get('Authorization'), null);
    if (init.method === 'POST') {
      assert.equal(url, backend + '/api/auth/login');
      assert.equal(init.headers.get('Origin'), backend);
      assert.equal(init.headers.get('X-Studio'), '1');
      assert.equal(await init.body.text(), '{}');
      return Response.json({ ok: true }, { headers: { 'Set-Cookie': 'studio=test; Secure; HttpOnly' } });
    }
    assert.equal(url, backend + '/api/releases/1/zip');
    return new Response(new Uint8Array([0, 1, 255]));
  });
  const extra = { Cookie: 'other=omit; studio=sample_token; session=omit', Authorization: 'omit' };
  const login = request('/api/auth/login', { method: 'POST', headers: { ...headers, ...extra }, body: '{}' });
  const response = await worker.fetch(login, {});
  assert.equal(response.headers.get('Set-Cookie'), 'studio=test; Secure; HttpOnly');
  assert.deepEqual(await response.json(), { ok: true });
  const zip = await worker.fetch(request('/api/releases/1/zip', { headers: extra }), {});
  assert.match(zip.headers.get('Cache-Control'), /no-store/);
  assert.deepEqual(new Uint8Array(await zip.arrayBuffer()), new Uint8Array([0, 1, 255]));
});

test('a streamed upload with no declared length preserves file bytes and multipart boundary', async (t) => {
  const type = 'multipart/form-data; boundary=example';
  const bytes = new Uint8Array([45, 45, 0, 255, 13, 10]);
  t.mock.method(globalThis, 'fetch', async (_, init) => {
    assert.equal(init.headers.get('Content-Type'), type);
    assert.deepEqual(new Uint8Array(await init.body.arrayBuffer()), bytes);
    return Response.json({ ok: true });
  });
  const req = request('/api/datasets', {
    method: 'POST', body: bytes,
    headers: { 'Content-Type': type, Origin: site, 'X-Studio': '1' },
  });
  assert.equal((await worker.fetch(req, {})).status, 200);
});
