// Cloudflare Pages advanced mode / Workers. Public origins only. No Supabase keys at the edge.
const site = 'https://dataset-studio.turkishtechcommunity.com';
const backend = 'https://dataset-studio-ttc.onrender.com';
const maxBody = 15 * 1024 * 1024 + 100000;

function error(status, detail) {
  return Response.json({ detail }, { status, headers: { 'Cache-Control': 'no-store' } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith('/api/')) return env.ASSETS.fetch(request);
    if (url.origin !== site) return error(403, 'Bu alan adında ekip erişimi kapalı.');
    const { method, headers } = request;
    if (!['GET', 'HEAD', 'POST'].includes(method)) return error(405, 'Geçersiz yöntem.');

    // Never forward unrelated parent-domain cookies or client-supplied proxy headers.
    const outgoing = new Headers();
    const session = headers.get('cookie')?.match(/(?:^|;\s*)studio=([A-Za-z0-9_-]+)(?:;|$)/);
    if (session) outgoing.set('Cookie', 'studio=' + session[1]);
    let body;
    if (method === 'POST') {
      if (headers.get('origin') !== site || headers.get('x-studio') !== '1') {
        return error(403, 'İstek kaynağı doğrulanamadı.');
      }
      const length = headers.get('content-length');
      if (length !== null && !/^\d+$/.test(length)) return error(411, 'İstek boyutu geçersiz.');
      if (Number(length) > maxBody) return error(413, 'Dosya 15 MB sınırını aşıyor.');
      // Some clients stream uploads without a length. Bound actual bytes before
      // sending a fixed-size body so FastAPI can still enforce its own limit.
      const parts = [];
      let bytes = 0;
      for await (const chunk of request.body || []) {
        bytes += chunk.byteLength;
        if (bytes > maxBody) return error(413, 'Dosya 15 MB sınırını aşıyor.');
        parts.push(chunk);
      }
      if (length !== null && bytes !== Number(length)) return error(400, 'İstek boyutu uyuşmadı.');
      body = new Blob(parts);
      outgoing.set('Origin', backend);
      outgoing.set('X-Studio', '1');
      outgoing.set('Content-Type', headers.get('content-type') || 'application/json');
    }
    try {
      const upstream = await fetch(backend + url.pathname + url.search, {
        method, headers: outgoing, body, redirect: 'manual', cache: 'no-store',
      });
      if (upstream.status >= 300 && upstream.status < 400) {
        return error(502, 'Sunucudan beklenmeyen yönlendirme geldi.');
      }
      const response = new Response(upstream.body, upstream);
      response.headers.set('Cache-Control', 'private, no-store');
      return response;
    } catch {
      return error(502, 'Uygulama sunucusu yanıt vermiyor.');
    }
  },
};
