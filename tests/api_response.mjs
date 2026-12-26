// node --test tests/api_response.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../web/ui.js', import.meta.url), 'utf8');
const start = source.indexOf('async function api(');
const end = source.indexOf('async function perform(', start);
assert.ok(start >= 0 && end > start);

function harness(response, origin = 'http://localhost:8000') {
  const redirects = [];
  const context = vm.createContext({
    fetch: async () => response,
    FormData, AbortSignal,
    location: { origin, replace: (url) => redirects.push(url), reload() {} },
  });
  vm.runInContext(source.slice(start, end), context);
  return { api: context.api, redirects };
}

test('successful void Supabase RPC and HTTP 204 are accepted', async () => {
  for (const response of [Response.json(null), new Response(null, {status: 204})]) {
    const { api } = harness(response);
    assert.equal(JSON.stringify(await api('team/test/toggle', {})), '{}');
  }
});

test('malformed JSON remains an error for non-session calls', async () => {
  const { api } = harness(new Response('<html>error</html>', {headers: {'Content-Type':'text/html'}}));
  await assert.rejects(api('team/test/toggle', {}), /geçerli yanıt/);
});

test('session requires the expected initial boolean', async () => {
  for (const response of [Response.json(null), Response.json({}), new Response(null, {status:204})]) {
    const { api } = harness(response);
    await assert.rejects(api('session'), /geçerli yanıt/);
  }
  const { api } = harness(Response.json({initial:false}));
  assert.equal((await api('session')).initial, false);
});

test('static-only fallback redirects only the approved custom domain', async () => {
  const html = () => new Response('<html>static</html>', {headers:{'Content-Type':'text/html'}});
  const custom = harness(html(), 'https://dataset-studio.turkishtechcommunity.com');
  await assert.rejects(custom.api('session'), /yönlendiriliyorsun/);
  assert.deepEqual(custom.redirects, ['https://dataset-studio-ttc.onrender.com/']);
  const preview = harness(html(), 'https://preview.invalid');
  await assert.rejects(preview.api('session'), /geçerli yanıt/);
  assert.deepEqual(preview.redirects, []);
});
