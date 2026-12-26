import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { origin, verify } from '../scripts/verify-cloudflare.mjs';

test('detects stale assets, redirects and invalid session responses',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'dataset-studio-verify-'));
  try {
    await writeFile(join(dir,'index.html'),'current html');
    await writeFile(join(dir,'app.js'),'current script');
    await writeFile(join(dir,'_worker.js'),'not a public asset');
    let result=await verify(async(url, options)=>{
      assert.equal(options.redirect,'manual');
      assert.ok(url.startsWith(origin+'/'));
      const p=new URL(url).pathname;
      if(p==='/api/session')return Response.json({user:null,kinds:{question:'Soru'},formats:{question:['sft']}});
      return new Response(p==='/'?'current html':'current script');
    },dir);
    assert.equal(result.length,3);
    assert.ok(result.every(r=>r.ok));
    result=await verify(async(url)=>{
      const p=new URL(url).pathname;
      if(p==='/api/session')return new Response('<html>',{headers:{'content-type':'text/html'}});
      if(p==='/')return Response.redirect('https://example.com');
      return new Response('stale');
    },dir);
    assert.ok(result.every(r=>!r.ok));
    assert.equal(result.find(r=>r.file==='index.html').detail,'HTTP 302');
    result=await verify(async(url)=>new URL(url).pathname==='/api/session'
      ?Response.json({user:null,kinds:[],formats:[]}):new Response('stale'),dir);
    assert.equal(result.find(r=>r.file==='api/session').ok,false);
  } finally { await rm(dir,{recursive:true,force:true}); }
});
