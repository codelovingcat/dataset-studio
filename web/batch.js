'use strict';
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
