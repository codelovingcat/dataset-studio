
'use strict';
let schemaPresets = [];
let compiledSchema = null;
async function customSchemaDialog() {
  schemaPresets = await api('schema/presets');
  compiledSchema = null;
  dialog('Özel şema hazırlama · önizleme', `<form id="schemaCompile">
    <p>Alanlarını, türlerini ve kanonik eğitim formatına eşlemelerini tanımla. Henüz kalıcı şema kayıt sistemi değil: sürümlü tanımı ve taslak JSONL dosyasını indirip normal yükleme/onay akışında kullan.</p>
    ${select('Başlangıç şablonu','preset',Object.fromEntries(schemaPresets.map((p,i)=>[String(i),p.definition.label])))}
    ${field('Şema tanımı (JSON)','definition','','rows="14" spellcheck="false"',true)}
    ${field('Kayıtlar (JSON dizisi)','records','','rows="10" spellcheck="false"',true)}
    <p>Gerçek öğrenci kimliği, iletişim bilgisi veya hassas profil kullanma. Örnekler sentetiktir.</p>
    ${check('confirm','Kayıtları ve eğitim formatı eşlemelerini kontrol ettim.')}
    ${actionbar(submit('Doğrula ve taslağı hazırla','check'))}
  </form>`,true);
  const f = $('#schemaCompile').elements;
  const load=()=>{const p=schemaPresets[Number(f.preset.value)]; f.definition.value=JSON.stringify(p.definition,null,2); f.records.value=JSON.stringify(p.records,null,2);};
  f.preset.onchange=load;
  load();
}
async function compileCustomSchema(form) {
  if (!form.elements.confirm.checked) throw Error('Eşleme ve veri kontrolünü doğrula.');
  const f=form.elements;
  if(f.definition.value.length>200000||f.records.value.length>2000000)throw Error('JSON boyutu sınırı aşıldı.');
  let definition,records;
  try { definition=JSON.parse(f.definition.value); records=JSON.parse(f.records.value); }
  catch { throw Error('Geçerli şema JSON ve kayıt dizisi gir.'); }
  compiledSchema = await api('schema/compile',{definition,records});
  dialog('Özel şema taslağı hazır',`<p>${esc(compiledSchema.schema.label)} · v${compiledSchema.schema.version} · ${compiledSchema.rows.length} kayıt · ${esc(cfg.kinds[compiledSchema.kind])}</p>
    <p>Bu dosya onaylı eğitim paketi değildir. Şema tanımını sakla; JSONL dosyasını belirtilen içerik türüyle yeni veri seti olarak yükle.</p>
    <pre>${esc(compiledSchema.schema_sha256)}</pre>
    ${actionbar(btn('schemaDefinitionDownload','Şemayı indir','download')+btn('schemaRowsDownload','Taslak JSONL indir','download','primary'))}`,true);
}
function downloadSchemaPart(definition) {
  if(!compiledSchema)throw Error('Önce taslak oluştur.');
  const s=compiledSchema.schema;
  const body=definition ? JSON.stringify({schema:s,sha256:compiledSchema.schema_sha256},null,2) : compiledSchema.rows.map(r=>JSON.stringify(r)).join('\n')+'\n';
  const uri=URL.createObjectURL(new Blob([body],{type:definition?'application/json':'application/x-ndjson'}));
  const a=document.createElement('a');a.href=uri;a.download=s.id+'-v'+s.version+(definition?'.schema.json':'.draft.jsonl');a.click();
  setTimeout(()=>URL.revokeObjectURL(uri),1000);
}
