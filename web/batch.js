'use strict';
let topicImportPayload = null;
function topicBatchDialog() {
  topicImportPayload = null;
  dialog('Toplu konu sınıflandırma', `<form id="topicExport">
    <p>Eksik ders/konu içeren izinli taslakları, izin verilen konu kimlikleri ve sürümlü talimatla JSON olarak indir. Kendi yerel modelini veya tercih ettiğin AI aracını kullanabilirsin; uygulama hiçbir servise otomatik veri göndermez.</p>
    ${check('confirm','Kullanım ve dışarı aktarma iznini doğruladım; kişisel veri paylaşmayacağım.')}
    ${actionbar(submit('Sınıflandırma dosyasını indir','download'))}</form>
    <div class="rule"></div><form id="topicImport">
    <p>AI sonucunu JSON dosyası olarak seç veya aşağıya yapıştır. Kaydetmeden önce tüm eşleşmeleri kontrol et.</p>
    <label class="file">Öneri dosyası<input name="file" type="file" accept=".json,application/json"></label>
    ${field('Öneri JSON','payload','','rows="7"',true)}
    ${actionbar(submit('Önerileri doğrula','check'))}</form>`, true);
}
async function exportTopicBatch(form) {
  if (!form.elements.confirm.checked) throw Error('Dışarı aktarma iznini doğrula.');
  const result = await api(setUrl('topic-batch'), {revision: active.revision, confirm: true});
  if (!result.records.length) throw Error('Sınıflandırılabilecek izinli eksik kayıt yok.');
  const url = URL.createObjectURL(new Blob([JSON.stringify(result,null,2)], {type:'application/json'}));
  const a = document.createElement('a');
  a.href = url;
  a.download = 'topic-batch-' + active.id.slice(0,8) + '.json';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
  notice(result.records.length+' kayıt hazırlandı; '+result.skipped+' kayıt atlandı.');
}
async function previewTopicBatch(form) {
  const file = form.elements.file.files[0];
  const pasted = form.elements.payload.value.trim();
  if (file && pasted) throw Error('Tek bir dosya veya metin seç.');
  if (file && file.size > 1000000 || pasted.length > 1000000) throw Error('Öneri JSON dosyası çok büyük.');
  let payload;
  try { payload=JSON.parse(file ? await file.text() : pasted); }
  catch { throw Error('Geçerli JSON seç veya yapıştır.'); }
  const result = await api(setUrl('topic-batch/preview'), payload);
  topicImportPayload = payload;
  dialog('Konu önerilerini incele', `<form id="topicApply"><p>${result.changes.length} uygulanabilir öneri. Seçmediğin kayıtlar değişmez; akademik onay verilmez.</p>
    <div class="candidates">${result.changes.map((r,i)=>check('topic_'+i,'#'+r.number+' · '+r.question+' → '+[r.subject,r.topic].filter(Boolean).join(' / '))).join('')}</div>
    ${check('all','Tüm önerileri kontrol ettim; hepsini seç')}${actionbar(submit('Seçilen önerileri uygula','check'))}</form>`,true);
  const f = $('#topicApply');
  f.topicChanges = result.changes;
  f.elements.all.onchange = () => { result.changes.forEach((_,i)=>f.elements['topic_'+i].checked = f.elements.all.checked); };
}
async function applyTopicBatch(form) {
  if (!topicImportPayload) throw Error('Öneri önizlemesi gerekli.');
  const selected = new Set(form.topicChanges.filter((_,i)=>form.elements['topic_'+i].checked).map(r=>r.id));
  if (!selected.size) throw Error('En az bir öneri seç.');
  const result = await api(setUrl('topic-batch/apply'), {...topicImportPayload, suggestions:topicImportPayload.suggestions.filter(s=>selected.has(s.id)), confirm:true});
  topicImportPayload=null;
  return refresh(result.changed+' kayda konu önerisi uygulandı.');
}

let batch = [],
  patches = [];
function missingFields(row) {
  const fields = ['subject', 'topic'];
  if (active.kind === 'question') fields.push('correct_answer', 'solution');
  return fields.filter((k) => !row.data[k]);
}
function bulkDialog() {
  batch = active.rows.filter((r) => r.state === 'pending' && r.rights && missingFields(r).length);
  if (!batch.length) {
    dialog('AI ile tamamla', '<p>İzinli taslaklarda eksik ders, konu, cevap veya çözüm bulunamadı.</p>');
    return;
  }
  dialog(
    'AI ile tamamla',
    `<form id="requestBatch">
    <p>${batch.length} kayıtta eksik alan var. Bir seferde en fazla 10 kayıt seçebilirsin.</p>
    <p>Seçilen ham metinler ${esc(cfg.ai_host)} sunucusuna gönderilir. Model önerilerini kaydetmeden önce inceleyeceksin.</p>
    <div class="candidates">${batch
      .map((r, i) =>
        check(
          'row_' + i,
          '#' +
            r.number +
            ' · ' +
            (r.data[firstField[active.kind]] || r.raw).slice(0, 80) +
            ' — ' +
            missingFields(r)
              .map((k) => cfg.labels[k])
              .join(', '),
        ),
      )
      .join('')}</div>
    ${check('consent', 'Seçtiğim ham metinlerde kişisel veri olmadığını ve gönderme iznim olduğunu doğruluyorum.')}
    <p id="progress" aria-live="polite"></p>${actionbar(submit('Öneri al', 'ai'))}</form>`,
    true,
  );
}
async function requestBatch(form) {
  const selected = batch.filter((_, i) => form.elements['row_' + i].checked);
  if (selected.length < 1 || selected.length > 10 || !form.elements.consent.checked)
    throw Error('1–10 kayıt seç ve gönderme iznini doğrula.');
  const results = [];
  patches = [];
  for (const r of selected) {
    if (!modal.open || !form.isConnected) return;
    $('#progress').textContent =
      'Öneriler hazırlanıyor · ' + (results.length + 1) + ' / ' + selected.length;
    let html = '';
    try {
      const res = await api(setUrl('suggest/' + r.id), { revision: active.revision });
      for (const k of missingFields(r)) {
        if (!res.values[k]) continue;
        html += check('patch_' + patches.length, cfg.labels[k] + ' · ' + res.values[k]);
        patches.push([r.id, k, res.values[k]]);
      }
    } catch (err) {
      html = `<p class="danger">${esc(err.message)}</p>`;
    }
    results.push(
      `<section class="panel"><h3>#${r.number} · ${esc(r.data[firstField[active.kind]].slice(0, 160))}</h3>${html || '<p>Bu kayıt için öneri yok.</p>'}</section>`,
    );
  }
  if (modal.open && form.isConnected)
    dialog(
      'Önerileri kontrol et',
      `<form id="acceptBatch">
    <p>Yalnızca seçtiğin alanlar güncellenecek. Kayıtlar akademik onay bekleyecek.</p>
    ${results.join('')}${actionbar(btn('close', 'Vazgeç') + (patches.length ? submit('Seçilenleri kaydet', 'check') : ''))}
  </form>`,
      true,
    );
}
async function acceptBatch(form) {
  const changes = {};
  patches.forEach(([rid, k, value], i) => {
    if (form.elements['patch_' + i].checked) (changes[rid] ??= {})[k] = value;
  });
  if (!Object.keys(changes).length) throw Error('En az bir öneri seç.');
  await api(setUrl('fill'), { revision: active.revision, changes });
  return refresh('Seçtiğin öneriler kaydedildi.');
}
