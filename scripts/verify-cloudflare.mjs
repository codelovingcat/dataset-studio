// Read-only production verification. No Cloudflare token or session cookie.
import { createHash } from 'node:crypto';
import { readFile, readdir } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { resolve } from 'node:path';

export const origin = 'https://dataset-studio.turkishtechcommunity.com';
const webDir = fileURLToPath(new URL('../web/', import.meta.url));
const digest = (bytes) => createHash('sha256').update(bytes).digest('hex');

export async function verify(fetcher = fetch, dir = webDir) {
  const names = (await readdir(dir)).filter(n => n === 'index.html' || n.endsWith('.css') ||
      n.endsWith('.js') && n !== '_worker.js').sort();
  const results = [];
  for (const name of names) {
    const expected = digest(await readFile(resolve(dir, name)));
    const path = name === 'index.html' ? '/' : '/' + name;
    const url = origin + path + '?verify=' + expected.slice(0, 16);
    try {
      const response = await fetcher(url, {redirect:'manual', cache:'no-store',
          headers:{'Cache-Control':'no-cache'}, signal:AbortSignal.timeout(30000)});
      if (!response.ok) {
        results.push({file:name, ok:false, detail:'HTTP ' + response.status});
        continue;
      }
      const actual = digest(Buffer.from(await response.arrayBuffer()));
      results.push({file:name, ok:actual===expected, expected, actual,
          detail:actual===expected?'current':'different content'});
    } catch(error) {
      results.push({file:name,ok:false,detail:error.message});
    }
  }
  try {
    const r = await fetcher(origin+'/api/session', {redirect:'manual', cache:'no-store',
      signal:AbortSignal.timeout(90000), headers:{'Cache-Control':'no-cache'}});
    if(!r.ok || !r.headers.get('content-type')?.includes('application/json'))
      throw Error('HTTP '+r.status+'; JSON session expected');
    const body = await r.json();
    const dictionary = value => value !== null && typeof value === 'object' &&
      !Array.isArray(value) && Object.keys(value).length > 0;
    const ok = body?.user === null && dictionary(body.kinds) && dictionary(body.formats);
    results.push({file:'api/session',ok,detail:ok?'anonymous API reachable':'invalid session response'});
  } catch(error) {
    results.push({file:'api/session',ok:false,detail:error.message});
  }
  return results;
}

if(process.argv[1] && pathToFileURL(resolve(process.argv[1])).href===import.meta.url){
  const results=await verify();
  for(const r of results)console.log((r.ok?'OK':'FAIL')+' '+r.file+' '+r.detail);
  if(results.some(r=>!r.ok))process.exitCode=1;
}
