'use strict';
const rightsText = 'Bu kaynakları seçtiğim amaçla (eğitim verisi dahil) kullanma iznim olduğunu doğruladım.';
const sourceTypes = {unknown: 'Henüz doğrulanmadı', original: 'Kendi özgün içeriğim', synthetic: 'Sentetik / AI ile oluşturulmuş', open: 'Açık lisanslı', licensed: 'İzin alınmış'};
const subjectOptions = ['Matematik','Türkçe','Fizik','Kimya','Biyoloji','Tarih','Coğrafya','Felsefe','İngilizce','Fen Bilimleri','Sosyal Bilgiler','Geometri'];
const programOptions = {'': 'Belirtilmedi', 'Okul müfredatı': 'Okul müfredatı', TYT: 'TYT', AYT: 'AYT', LGS: 'LGS', DGS: 'DGS', KPSS: 'KPSS', YDT: 'YDT', ALES: 'ALES'};
const datasetNameFromFile = name => String(name || '').replace(/\.[^.]+$/, '').slice(0, 140);
const setUrl = (s) => 'datasets/' + active.id + '/' + s;
const values = (form) => Object.fromEntries(new FormData(form));
let proposed = {},
  edited = false;
const preparationSteps = `<ol class="prepareSteps">
  <li>İçerik türüne uygun CSV, Excel (XLSX) veya JSONL şablonunu indir.</li>
  <li>Ham kaynak dosyanı ve şablonu kullandığın yapay zekâya birlikte ekle.</li>
  <li>Hazır promptu kopyala, yapay zekâya yapıştır ve veri dosyasını oluşturmasını iste.</li>
  <li>Oluşturulan dosyayı indirip Dataset Studio'ya aynı içerik türüyle geri yükle.</li>
  <li>Asıl kaynağı inceleyene ulaştır. Kayıtlar kalite kontrolü ve akademik onaydan sonra sürümlenir.</li>
</ol><p>Şablonu elle doldurman veya burada bir AI API ayarlaman gerekmez. Örnek satırlar sentetiktir; eğitim verisine katma. Kişisel veri veya kullanım izni olmayan belgeleri harici servise gönderme.</p>`;
function preparationTools(kind) {
  const path = '/api/template/' + encodeURIComponent(kind);
  return `<section class="preparationTools">
    <div class="actions">${link(path, 'Boş CSV şablonu')}${link(path + '?format=jsonl', 'JSONL örneği')}${link(path + '?format=csv-example', 'Dolu CSV örneği')}${link(path + '?format=xlsx', 'Boş Excel şablonu')}${link(path + '?format=xlsx-example', 'Dolu Excel örneği')}</div>
    <p>Boş CSV yalnızca başlıkları içerir. Denemek için dolu örneği indir. Kendi dosyanı doğrudan da yükleyebilirsin.</p>
    ${btn('showPrompt', 'Hazır promptu göster', 'book', '', 'data-key="' + esc(kind) + '"')}
    <div class="preparedPrompt" hidden>
      <p class="promptVersion"></p>
      <label>Hazır veri hazırlama promptu<textarea rows="9" readonly aria-label="Hazır veri hazırlama promptu"></textarea></label>
      ${btn('copyPrompt', 'Promptu kopyala', 'copy')}
    </div>
  </section>`;
}
async function promptLibrary(kind) {
  if (!Object.hasOwn(cfg.kinds, kind)) kind = 'question';
  $('#main').innerHTML = heading('Promptlar ve şablonlar', 'Veri türünü seç, promptu kopyala ve kendi kaynağınla kullan.', owner ? btn('customSchema', 'Özel şema (önizleme)', 'book') : '') +
    `<nav class="tabs" aria-label="Veri türü">${Object.entries(cfg.kinds).map(([k, label]) =>
      `<a class="button tab ${k === kind ? 'on' : ''}" href="#prompts/${k}">${esc(label)}</a>`).join('')}</nav>
    <section class="panel">${preparationTools(kind)}
    <details><summary>Nasıl kullanılır?</summary>${preparationSteps}</details></section>`;
  await action($('#main [data-act="showPrompt"]'));
}
function uploader(append, file) {
  dialog(
    append ? 'Dosya ekle' : 'Yeni veri seti',
    `<form id="upload">
    ${
      append
        ? `<p>${esc(active.title)} · ${cfg.kinds[active.kind]}</p>`
        : field(
            'Veri seti adı (dosyadan otomatik, düzenlenebilir)',
            'title',
            '',
            'maxlength="140" placeholder="Örn. 9. Sınıf Matematik - Karma Sorular"',
          ) + select('Veri türü / içerik biçimi', 'kind', cfg.kinds)
    }
    <small id="info"></small>
    <details open class="preparationHelp"><summary>Şablon ve hazır prompt ile veri hazırla</summary>
    ${preparationSteps}<div id="preparationTools"></div></details>
    <p>Alternatif: Hazır şablon kullanmadan doğrudan ham dosyanı aşağıdan yükleyebilirsin.</p>
    <label class="file">Ham veri veya hazırlanmış veri dosyası<input name="file" type="file" accept=".pdf,.docx,.xlsx,.json,.jsonl,.csv,.tsv,.txt,.md,.jpg,.jpeg,.png,.webp"></label>
    <details id="keyupload"><summary>Ayrı cevap anahtarı ekle</summary>
    <p>Her iki tabloda da aynı benzersiz question_id olmalı. Anahtarda correct_answer ve varsa solution sütunlarını kullan. İki dosya toplam 15 MB olabilir.</p>
    <label class="file">Cevap anahtarı<input name="answer_key" type="file" accept=".csv,.tsv,.xlsx,.json,.jsonl"></label></details>
    <details><summary>Dosya yerine metin yapıştır</summary>${field('Kaynak metin', 'paste', '', 'rows="5" placeholder="Soru: 3 × 4 kaçtır?&#10;Cevap: 12&#10;Çözüm: 4 + 4 + 4 = 12"', true)}</details>
    <div class="two">${field('Ders (karma testte boş bırak)', 'subject', '', 'list="subjectList" maxlength="150" placeholder="Otomatik · Matematik"')}${field('Ortak konu (isteğe bağlı)', 'topic', '', 'maxlength="250" placeholder="Boş = her soruyu ayrı tespit et"')}</div>
    <datalist id="subjectList">${subjectOptions.map(s => `<option value="${esc(s)}"></option>`).join('')}</datalist>
    <p id="autoTopicInfo">Karma testte ders ve konuyu boş bırak. Her soru ayrı değerlendirilir. Belirsiz kalanları “Konu eksik” sekmesinde inceleyebilirsin. Onay için soru, doğru cevap, çözüm, ders, konu ve kaynak izni gerekir. Dil Türkçe, kaynak dosya adı olarak başlar.</p>
    <div class="two">${select('Hedef sınıf (biliniyorsa)', 'grade', {'': 'Belirtilmedi / karma', ...Object.fromEntries(Array.from({length:12},(_,i)=>[String(i+1),(i+1)+'. sınıf']))})}${select('Program / sınav türü', 'program', {...programOptions, '__other__': 'Diğer (belirt)'})}
    </div><div id="customProgram" hidden>${field('Diğer program', 'program_custom', '', 'maxlength="80" disabled placeholder="Program adı"')}</div><small>Okul müfredatında kaynakta belirtilen hedef sınıfı seç. TYT/AYT/DGS/KPSS gibi sınavlarda kesin sınıf bilinmiyorsa boş bırak. Karma sınıflı dosyada kayıt bazlı sınıf bilgisi kullanılabilir.</small>
    <details id="advancedUpload"><summary>Gelişmiş bilgiler</summary>
    <div id="curr">${field('Müfredat sürümü', 'curriculum_version', '', 'maxlength="80" placeholder="2024"')}</div>
    </details><small>Belirttiğin ortak bilgiler yalnızca dosyadaki boş alanları tamamlar.</small>
    ${field('Kaynak referansı (ad veya bağlantı)', 'source', '', 'maxlength="500" placeholder="Boşsa dosya adı kullanılır"')}
    <small>Kaynak adı izin belgesi değildir. İzin beyanı dosyadaki tüm kayıtlar ve varsa ek cevap anahtarı içindir.</small>
    ${select('Kaynak türü / izin dayanağı', 'source_type', sourceTypes)}
    ${field('Lisans / izin açıklaması', 'permission_basis', '', 'maxlength="500" placeholder="Lisans adı, izin belgesi veya açıklama"')}
    ${check('rights', rightsText)}
    ${actionbar(btn('close', 'Vazgeç') + submit('Veriyi hazırla', 'upload'))}</form>`,
  );
  const form = $('#upload'),
    f = form.elements;
  f.grade.value = '';
  const changeProgram = () => {
    const custom = f.program.value === '__other__';
    $('#customProgram').hidden = !custom;
    f.program_custom.disabled = !custom;
    f.program_custom.required = custom;
  };
  f.program.onchange = changeProgram;
  changeProgram();
  if (append) form.dataset.did = active.id;
  function change() {
    const k = append ? active.kind : f.kind.value;
    $('#preparationTools').innerHTML = preparationTools(k);
    $('#keyupload').hidden = k !== 'question';
    f.answer_key.disabled = k !== 'question';
    $('#info').textContent = kindText[k];
    $('#curr').hidden = false;
    $('#autoTopicInfo').hidden = k !== 'question';
    if (k === 'curriculum') $('#advancedUpload').open = true;
  }
  if (!append) f.kind.onchange = change;
  f.source_type.onchange = () => { if (f.source_type.value === 'unknown') f.rights.checked = false; };
  if (!append) {
    let lastAutoTitle = '';
    const nameFromFile = () => {
      const name = datasetNameFromFile(f.file.files[0]?.name);
      if (!f.title.value.trim() || f.title.value === lastAutoTitle) f.title.value = name;
      lastAutoTitle = name;
    };
    f.file.addEventListener('change', nameFromFile);
    if (file) { lastAutoTitle = datasetNameFromFile(file.name); f.title.value = lastAutoTitle; }
  }
  if (file) {
    const dt = new DataTransfer();
    dt.items.add(file);
    f.file.files = dt.files;
  }
  change();
}

async function upload(data) {
  const result = await api('datasets', data);
  modal.close();
  const route = '#sets/' + result.id;
  if (location.hash !== route) history.pushState(null, '', route);
  await render();
  notice(
    result.reused ? 'Aynı kaynak zaten var. Mevcut set açıldı, değişiklik yapılmadı.' : result.summary.total + ' kayıt hazırlandı · ' + result.summary.issues + ' kayıtta hata bulundu.',
  );
}
function editRow(id) {
  const r = (current = active.rows.find((v) => v.id === id));
  const own = r.editors.includes(me.id);
  aiUsed = edited = false;
  proposed = {};
  const mainFields = Object.keys(r.data).slice(Object.keys(r.data).indexOf(firstField[active.kind]));
  function input(k) {
    return field(
      cfg.labels[k],
      k,
      r.data[k],
      (write ? '' : 'readonly ') + 'maxlength="24000"',
      mainFields.includes(k),
    );
  }
  const notes = (list, cl) =>
    list.map((s) => `<div class="flag ${cl}">${icon('alert', 16)}${esc(s)}</div>`).join('');
  const canApprove = review && (!own || owner) && !r.errors.length && r.state === 'pending';
  const canSelfCheck = owner && own && !r.errors.length && r.state === 'pending' && !r.self_checked;
  const visual = ['PDF', 'OCR'].includes(r.method);
  const num = r.location.match(/^Sayfa (\d+)/)?.[1] || 1;
  const preview = '/api/source/' + r.source + '/preview/' + num;
  const raw = () => {
    try {
      return JSON.stringify(JSON.parse(r.raw), null, 2);
    } catch {
      return r.raw;
    }
  };
  dialog(
    'Kayıt #' + r.number,
    `<div class="compare"><section class="original">
    <h3>Kaynak</h3><div class="row">${badge(r.method, 'purple')}${esc(r.location)}<div class="grow"></div>
    ${r.ai ? badge('AI destekli · ' + r.ai.model, 'purple') : ''}</div>
    ${visual ? `<a href="${preview}" target="_blank" rel="noopener"><img class="scan" src="${preview}" alt="Kaynak sayfa">Görseli ayrı sekmede büyüt</a>` : ''}
    <details open><summary>Ham metin</summary><pre>${esc(raw())}</pre></details>
    </section><section class="cleaned"><h3>Yapılandırılmış kayıt</h3>
    ${notes(r.errors, 'red')}${notes(r.warnings, 'amber')}
    ${r.inferred_fields?.length ? `<p>${badge('Otomatik öneri', 'purple')} ${esc(r.inferred_fields.map(k => cfg.labels[k]).join(', '))} · İnsan kontrolü gerekli.</p>` : ''}
    ${active.kind === 'question' ? `<section class="panel"><h4>Müfredat eşleşmesi (öneri)</h4><p>Hedef sınıf: ${esc(r.data.grade ? r.data.grade + '. sınıf' : 'Belirtilmedi')}. Bu bilgi, konunun öğretildiği sınıftan farklı olabilir.</p>${(r.curriculum_alignment || []).length ? r.curriculum_alignment.map(a => `<p>${esc(a.grade)}. sınıf · ${esc(a.theme)} · ${esc(a.outcome_code)} · ${esc(a.curriculum_version)}<br>${['https://tymm.meb.gov.tr/ortaokul-matematik-dersi/unite/457','https://tymm.meb.gov.tr/ortaokul-matematik-dersi/unite/451'].includes(a.source_url) ? `<a href="${esc(a.source_url)}" target="_blank" rel="noopener noreferrer">MEB resmî kaynağı</a>` : ''}</p>`).join('') : '<p>Doğrulanmış katalogda eşleşme bulunamadı. Sınıf veya kazanım kodu tahmin edilmedi.</p>'}</section>` : ''}
    <form id="edit">
      ${mainFields.map(input).join('')}<div class="two">${['subject', 'topic', 'grade', 'program', 'language', 'source_ref'].map(input).join('')}</div>
      <details ${active.kind === 'curriculum' ? 'open' : ''}><summary>Gelişmiş bilgiler</summary><div class="two">${['curriculum_version', 'outcome_code', 'exam_year', 'difficulty', 'source_id', 'family'].map(input).join('')}
      ${select('Veri bölümü', 'split', { '': 'Otomatik', ...sections })}</div></details>
      ${active.kind === 'question' ? '<small>Gelişmiş alanlar isteğe bağlıdır. Kaynak kayıt kodu yalnızca ayrı cevap anahtarını eşlerken gerekir. Aynı sorunun farklı biçimlerini tek bölümde tutmak için aynı varyant grubunu kullan.</small>' : ''}
      ${r.source_type ? `<p>Kaynak türü: ${esc(sourceTypes[r.source_type] || r.source_type)}${r.permission_basis ? ' · ' + esc(r.permission_basis) : ''}</p>` : ''}
      ${check('rights', rightsText, r.rights)}
      <div id="suggestions"></div>
      ${write ? actionbar((cfg.ai ? btn('suggest', 'AI önerisi al', 'ai') : '') + submit('Değişiklikleri kaydet', 'check')) : ''}
    </form>
    <div class="rule"></div>
    <h3>Akademik inceleme</h3><p>Hazırlayan · ${esc(r.editors.map(findName).join(', '))}</p>
    ${r.reviewer ? `<p>${r.state === 'rejected' ? 'Reddeden' : 'Onaylayan'} · ${esc(findName(r.reviewer))}</p>` : ''}
    ${r.note ? `<blockquote>${esc(r.note)}</blockquote>` : ''}
    ${r.owner_approved_by ? '<p>Yönetici kendi kaydını onayladı.</p>' : ''}
    ${own && !owner && r.state === 'pending' ? '<p>Bu kaydı yönetici veya hazırlığa katılmamış bir inceleyen onaylayabilir.</p>' : ''}
    ${owner && own && r.state === 'pending' ? `<details><summary>Başka bir inceleyenle çalış</summary>
      ${r.self_checked ? '<p>Ön kontrol tamamlandı. Akademik karar bekleniyor.</p>' : ''}
      ${canSelfCheck ? btn('selfCheck', 'Ön kontrolü kaydet', 'check') : ''}
      ${btn('inviteReviewer', 'İnceleyen davet et', 'users')}</details>` : ''}
    ${r.errors.length && r.state === 'pending' ? '<p>Onay için yukarıdaki hataları düzelt ve değişiklikleri kaydet.</p>' : ''}
    ${
      review
        ? `<form id="decision">${field('İnceleme notu', 'note', '', 'maxlength="800" placeholder="Ret için zorunlu"')}
    ${canApprove && r.method === 'OCR' ? check('original_checked', 'Sayıları, işlem işaretlerini ve metni kaynak görselle karşılaştırdım.') : ''}
    ${canApprove ? check('checked', 'Kaynağı ve kullanım iznini, akademik doğruluğu, kişisel verileri ve bölüm seçimini kontrol ettim.') : ''}
    ${actionbar((r.state !== 'pending' ? btn('pending', 'Yeniden aç') : '') + (r.state !== 'rejected' ? btn('rejected', 'Reddet', 'x', 'deny') : '') + (canApprove ? btn('approved', own ? 'Yönetici olarak onayla' : 'Onayla', 'check', 'primary') : ''))}</form>`
        : ''
    }</section></div>`,
    true,
  );
  const img = $('.scan', modal);
  if (img && $('#decision')?.elements.original_checked) {
    const confirmScan = $('#decision').elements.original_checked;
    confirmScan.disabled = true;
    img.onload = () => {
      confirmScan.disabled = false;
    };
    if (img.complete && img.naturalWidth) confirmScan.disabled = false;
  }
  const f = $('#edit').elements;
  // HTML parsing discards the first newline of textarea content. Assign the
  // value directly and keep its original line endings for unchanged fields.
  for (const k of mainFields) setContent(f[k], r.data[k]);
  f.split.value = Object.hasOwn(sections, r.split_hint) ? r.split_hint : '';
  f.rights.disabled = f.split.disabled = !write;
  $('#edit').oninput = () => (edited = true);
}
function setContent(control, raw) {
  control.value = raw;
  control.originalText = raw;
  control.displayText = control.value;
}
async function refresh(message) {
  const old = [filter, search, page],
    y = scrollY;
  await render();
  if (active) {
    [filter, search, page] = old;
    $('#query').value = search;
    $$('.tab').forEach((t) => t.classList.toggle('on', t.dataset.key === filter));
    drawRows();
    if (page && !$('#records tbody')) {
      page--;
      drawRows();
    }
    scrollTo(0, y);
  }
  notice(message);
}
async function suggest() {
  if (
    !confirm(
      'Bu kaydın ham metni ' +
        cfg.ai_host +
        ' sunucusuna gönderilecek. Kişisel veri bulunmadığını ve gönderim iznini doğruluyor musun?',
    )
  )
    return;
  const box = $('#suggestions');
  const data = await api(setUrl('suggest/' + current.id), { revision: active.revision });
  proposed = data.values;
  box.innerHTML = Object.keys(proposed).length
    ? `<section class="explain panel"><h3>${esc(data.model)} · öneriler</h3>
   ${Object.entries(proposed)
     .map(([k, v]) => check('pick_' + k, cfg.labels[k] + ' · ' + v))
     .join('')}
   ${btn('accept', 'Seçilenleri forma aktar', 'check')}</section>`
    : '<p>Farklı bir değer önerilmedi.</p>';
}
function releaseDialog() {
  const s = active.summary;
  const ready = s.approved && !s.pending && !s.issues && s.train;
  dialog(
    'Sürüm oluştur',
    `<h3>${esc(active.title)}</h3>
    <p>${s.approved} onaylı · ${s.pending} bekleyen · ${s.issues} hatalı · ${s.rejected} reddedilen</p>
    ${
      ready
        ? `<form id="release"><p>${cfg.formats[active.kind].join(' ve ').toUpperCase()} için eğitim, doğrulama ve test dosyaları hazırlanacak. Reddedilenler dışarıda kalacak.</p>
    ${!s.test || !s.validation ? '<p class="flag amber">Test veya doğrulama bölümü boş. Bağımsız değerlendirme için daha fazla grup ekle.</p>' : ''}
    ${cfg.parquet ? check('parquet', 'Parquet çıktısını da ekle') : ''}
    ${actionbar(submit('Sürümü paketle', 'package'))}</form>`
        : '<p class="flag amber">Etkin kayıtların hatalarını gider ve akademik onaylarını tamamla. Eğitim bölümünde en az bir onaylı kayıt gerekli.</p>'
    }`,
  );
}
function experiment(id) {
  dialog(
    'Deney kaydet',
    `<form id="experiment">
    ${select('Sürüm', 'release', Object.fromEntries(releases.map((r) => [r.id, r.title + ' · v' + r.version + ' · ' + r.digest.slice(0, 8)])))}
    ${field('Model', 'model', '', 'required maxlength="140" placeholder="Qwen3-8B"')}
    ${select('Ortam', 'platform', { Kaggle: 'Kaggle', Colab: 'Colab', 'Azure ML': 'Azure ML', 'Hugging Face':'Hugging Face', Yerel: 'Yerel / LM Studio', Diğer: 'Diğer' })}
    ${field('Eğitim yöntemi', 'strategy', '', 'required maxlength="120" placeholder="SFT + LoRA"')}
    ${field('Checkpoint referansı', 'checkpoint', '', 'maxlength="250"')}
    ${field('Ölçümler ve gözlemler', 'metrics', '', 'maxlength="1000"', true)}
    ${actionbar(submit('Kaydet', 'check'))}</form>`,
  );
  if (id) $('#experiment').elements.release.value = id;
}
const reviewSteps = [
  ['review', 'İnsan kontrolü ve akademik onay', 'Kaynağı karşılaştır, hataları gider. Yönetici kendi kaydını da kontrol edip onaylayabilir.'],
  ['package', 'Onaylı sürüm oluştur', 'Yönetici onaylı kayıtları sabit bir sürüm ve SHA-256 özetiyle paketler.'],
  ['download', 'Eğitime aktar', 'Sürümler ekranından ZIP dosyasını indir, uygun eğitim ortamına taşı.'],
];
function workflowDiagram(steps) {
  return `<ol class="workflowDiagram">${steps.map(([ic, title, description]) =>
    `<li><span class="workflowIcon">${icon(ic, 24)}</span><div><h4>${esc(title)}</h4><p>${esc(description)}</p></div></li>`).join('')}</ol>`;
}
function trainingDestinations() {
  const external = (url, name) => `<a class="button" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${icon('arrow', 17)}${esc(name)}</a>`;
  return `<section id="trainingTransfer" class="trainingTransfer">
    <h3>Eğitim ve model kullanım ortamları</h3>
    <p>Onaylı ZIP'i ve Sürümler ekranındaki SHA-256 özetini kullan. Aşağıdaki bağlantılar ilgili ortamı açar; veri yükleme veya eğitim kendiliğinden başlamaz.</p>
    <div class="workflowDestinations">
      <section class="panel"><h4>Google Colab</h4><p>Özel notebook'a doğrulanmış ZIP'i yükle; eğitim kodunda uygun train/validation dosyasını kullan.</p>${external('https://colab.research.google.com/', 'Colab’ı aç')}</section>
      <section class="panel"><h4>Kaggle</h4><p>Onaylı paketi özel veri seti olarak ekle veya mevcut Kaggle CLI aracını kullan. Notebook'tan eğit.</p>${external('https://www.kaggle.com/code', 'Kaggle’ı aç')}</section>
      <section class="panel"><h4>Azure Machine Learning</h4><p>Doğrulanmış paketi sürümlü veri varlığı olarak kaydet ve eğitim işine bağla.</p>${external('https://ml.azure.com/', 'Azure ML’i aç')}</section>
      <section class="panel"><h4>Hugging Face / yerel Python</h4><p>training_input.py ile paketi doğrula; uygun formatı DatasetDict veya Python kayıtları olarak yükle.</p>${external('https://huggingface.co/docs/datasets/', 'Datasets rehberini aç')}</section>
      <section class="panel"><h4>LM Studio</h4><p>Eğitilmiş uyumlu modeli içe aktar ve yerel test/çıkarım yap. Bu akışta veri ZIP'i ile doğrudan model eğitimi yapılmaz.</p>${external('https://lmstudio.ai/docs/app/advanced/import-model', 'Model içe aktarma rehberi')}</section>
    </div>
    <p>Test bölümünü eğitimden ayrı tut. RAG çıktısı bilgi erişimi içindir; ağırlık eğitimi değildir. Eğitim sonunda model, yöntem, veri sürümü ve ölçümleri Deneyler ekranına kaydet.</p>
    <p>${external('https://github.com/codelovingcat/dataset-studio/blob/main/INTEGRATIONS.md', 'Ayrıntılı aktarım rehberi')}</p>
  </section>`;
}
function guide(transferOnly = false) {
  const externalSteps = [
    ['download', 'Şablonu indir', 'İçerik türüne uygun CSV veya JSONL şablonunu seç.'],
    ['folder', 'Ham veriyi hazırla', 'İzinli PDF, Word, Excel veya metin kaynaklarını topla.'],
    ['copy', 'Hazır promptu kopyala', 'Aynı veri türünün sürümlü kurallarını kullan.'],
    ['ai', 'Yapay zekâya gönder', 'Ham kaynak + şablon + prompt. Kişisel veya izinsiz verileri paylaşma.'],
    ['upload', 'Dataset Studio’ya geri yükle', 'Oluşturulan dosyayı indir ve aynı içerik türünde içe aktar.'],
    ...reviewSteps,
  ];
  const directSteps = [
    ['folder', 'Ham veriyi hazırla', 'PDF, Word, Excel, CSV, JSONL, TXT veya desteklenen görseli seç.'],
    ['upload', 'Ham dosyayı yükle', 'Yeni veri seti ekranında içerik türünü seç, kaynak ve kullanım iznini belirt.'],
    ['grid', 'Veriyi hazırla', 'Python dosyayı okur ve kurallarla taslak kayıtlara ayrıştırır. Taranmış belgeler OCR gerektirebilir.'],
    ['check', 'Taslakları kontrol et', 'Eksik alanları, sayfa geçişlerini ve yanlış ayrıştırılan kayıtları düzelt.'],
    ...reviewSteps,
  ];
  dialog('Dataset Studio kullanım kılavuzu',
    `<div class="steps workflowGuide">
    ${!transferOnly && read ? `<section class="workflowSection"><h3>Yöntem 1 — Şablon ve harici yapay zekâ</h3>
    <p>Ortak veri standardını kullan; şablonu elle doldurmak zorunda değilsin.</p>
    ${workflowDiagram(externalSteps)}
    <h4>Veri türünü seç, şablonunu ve promptunu al</h4>
    ${Object.entries(cfg.kinds).map(([k, v]) => `<details class="preparationHelp"><summary>${esc(v)}</summary>${preparationTools(k)}</details>`).join('')}</section>
    <section class="workflowSection"><h3>Yöntem 2 — Ham dosyayı doğrudan işle</h3>
    <p>Harici yapay zekâ kullanmadan mevcut belge ayrıştırma motoruyla veri hazırla.</p>
    ${workflowDiagram(directSteps)}
    <p>Ham soru metninde “Soru”, “Cevap” ve “Çözüm” başlıkları ayrıştırmaya yardımcı olur. Çıktı kontrolü zorunludur.</p>
    ${write ? btn('upload', 'Yeni veri seti', 'upload', 'primary') : ''}</section>` : ''}
    ${trainingDestinations()}
    </div>`, true);
}

async function action(el) {
  const { act, id, key } = el.dataset;
  switch (act) {
    case 'join':
      return signin(true);
    case 'login':
      return signin(false);
    case 'logout':
      await api('logout', {});
      history.replaceState({}, '', '/');
      location.reload();
      return;
    case 'menu':
      return shell.classList.toggle('menuOpen');
    case 'close':
      return modal.close();
    case 'guide':
      return guide();
    case 'transferGuide':
      return guide(true);
    case 'showPrompt': {
      const panel = el.closest('.preparationTools');
      const result = await api('template/' + encodeURIComponent(key) + '/prompt');
      if (!panel.isConnected) return;
      const box = $('.preparedPrompt', panel);
      $('.promptVersion', box).textContent = 'Prompt sürümü: ' + result.version;
      $('textarea', box).value = result.prompt;
      box.hidden = false;
      if (modal.open) $('textarea', box).focus();
      return;
    }
    case 'copyPrompt': {
      const input = $('textarea', el.closest('.preparedPrompt'));
      if (!input.value) return;
      try {
        await navigator.clipboard.writeText(input.value);
        notice('Prompt kopyalandı.');
      } catch {
        input.focus();
        input.select();
        notice('Prompt seçildi. Cihazının kopyalama komutunu kullan.');
      }
      return;
    }
    case 'demo': {
      const data = new FormData();
      data.set('demo', 'true');
      return upload(data);
    }
    case 'upload':
    case 'append':
      return uploader(act === 'append');
    case 'customSchema':
      return customSchemaDialog();
    case 'schemaDefinitionDownload':
      return downloadSchemaPart(true);
    case 'schemaRowsDownload':
      return downloadSchemaPart(false);
    case 'topicBatch':
      return topicBatchDialog();
    case 'inferTopics': {
      const result = await api(setUrl('infer-topics'), { revision: active.revision });
      return refresh(result.changed + ' kayıt otomatik tamamlandı · ' + result.missing + ' kayıt konu incelemesi bekliyor.');
    }
    case 'archiveDraft': {
      const draft = id ? sets.find(d => d.id === id) : active;
      if (!confirm(draft.title + ' taslağı listeden kaldırılacak. Ham kaynak ve işlem geçmişi korunur; Arşiv’den geri yüklenebilir. Devam?')) return;
      await api('datasets/' + draft.id + '/archive', { revision: draft.revision, confirm: true });
      modal.close();
      if (active) location.hash = '#sets';
      else await render();
      return notice('Taslak arşivlendi.');
    }
    case 'archivedDrafts': {
      const items = await api('datasets?archived=true');
      return dialog('Arşivlenen taslaklar', items.length ? items.map(d => `<section class="panel"><div class="row"><div class="grow"><b>${esc(d.title)}</b><p>${d.summary.total} kayıt · ${esc(date(d.updated_at))}</p></div>${btn('restoreDraft', 'Geri yükle', 'back', '', 'data-id="'+esc(d.id)+'" data-revision="'+esc(d.revision)+'"')}</div></section>`).join('') : '<p>Arşivde taslak yok.</p>');
    }
    case 'restoreDraft': {
      if (!confirm('Bu taslak tekrar çalışma alanına eklensin mi?')) return;
      await api('datasets/' + id + '/restore', { revision: Number(el.dataset.revision), confirm: true });
      await render();
      return notice('Taslak geri yüklendi.');
    }
    case 'sourceRights': {
      const options = Object.fromEntries(active.sources.map(s => [s.id, [s.name, active.rows.filter(r=>r.source===s.id && r.state==='pending' && !r.rights).length]]).filter(([,v])=>v[1]).map(([id,v])=>[id,v[0]+' · '+v[1]+' kayıt']));
      if (!Object.keys(options).length) return notice('İzin bekleyen taslak yok.');
      return dialog('Toplu kaynak izni', `<form id="sourceRightsForm">${select('Kaynak dosya', 'source_id', options)}${select('İzin dayanağı', 'source_type', sourceTypes)}${field('Lisans / izin açıklaması', 'permission_basis', '', 'maxlength="500"')}${check('confirm',rightsText)}<p>Yalnızca seçilen dosyanın izin bekleyen taslakları (varsa ilgili cevap anahtarı dahil) güncellenir. Akademik onay verilmez.</p>${actionbar(submit('İzni kaydet', 'check'))}</form>`);
    }
    case 'selfCheck': {
      if (edited) throw Error('Önce değişikliklerini kaydet.');
      if (!confirm('Kaynağı ve akademik doğruluğu kontrol ettim. Bu ön kontrol onay sayılmaz.')) return;
      await api(setUrl('self-check/' + current.id), {revision: active.revision, confirm:true});
      return refresh('Ön kontrol kaydedildi. Akademik karar bekleniyor.');
    }
    case 'inviteReviewer': {
      dialog('İnceleyen davet et', `<form id="invite"><input type="hidden" name="role" value="reviewer"><p>Kaydı hazırlamamış bir ekip üyesi, davet koduyla katılarak akademik onay verebilir.</p>${actionbar(submit('Davet kodu oluştur'))}</form>`);
      return;
    }
    case 'filter':
      filter = key;
      page = 0;
      $$('.tab').forEach((t) => t.classList.toggle('on', t === el));
      return drawRows();
    case 'prev':
    case 'next':
      page += act === 'prev' ? -1 : 1;
      drawRows();
      return $('.tabs').scrollIntoView();
    case 'open':
      return editRow(id);
    case 'bulk':
      return bulkDialog();
    case 'suggest':
      return suggest();
    case 'accept': {
      const f = $('#edit').elements;
      for (const [k, v] of Object.entries(proposed)) {
        if (f['pick_' + k].checked) {
          setContent(f[k], v);
          aiUsed = edited = true;
        }
      }
      $('#suggestions').textContent = aiUsed
        ? 'Öneriler taslağa aktarıldı. Kontrol edip kaydet.'
        : 'Öneri seçilmedi.';
      return;
    }
    case 'pending':
    case 'rejected':
    case 'approved': {
      if (edited) throw Error('Önce değişikliklerini kaydet.');
      const f = $('#decision').elements;
      await api(setUrl('review'), {
        revision: active.revision,
        ids: [current.id],
        decision: act,
        note: f.note.value,
        checked: !!f.checked?.checked,
        owner_approval: act === 'approved' && owner && current.editors.includes(me.id),
        original_checked: !!f.original_checked?.checked,
      });
      return refresh(act === 'approved' ? 'Kayıt onaylandı.' : 'İnceleme kaydedildi.');
    }
    case 'sources':
      return dialog(
        'Kaynak dosyaları',
        active.sources
          .map(
            (s) =>
              `<section>${link('/api/source/' + s.id, s.name)}<pre>SHA-256 · ${s.digest}</pre></section>`,
          )
          .join(''),
      );
    case 'release':
      return releaseDialog();
    case 'run':
      return experiment(id);
    case 'invite':
      return dialog(
        'Davet kodu oluştur',
        `<form id="invite">${select('Ekip rolü', 'role', { reviewer: 'İnceleyen', contributor: 'Hazırlayan', engineer: 'AI mühendisi' })}${actionbar(submit('Kodu oluştur'))}</form>`,
      );
    case 'copy':
      await navigator.clipboard.writeText($('#code').textContent);
      el.textContent = 'Kopyalandı';
      return;
    case 'changeRole':
      dialog('Ekip rolünü değiştir',`<form id="roleForm" data-id="${id}"><p>${esc(findName(id))}</p>${select('Yeni rol','role',{reviewer:'İnceleyen',contributor:'Hazırlayan',engineer:'AI mühendisi'})}${actionbar(submit('Rolü kaydet','check'))}</form>`);
      $('#roleForm').elements.role.value=members.find(m=>m.id===id).role;
      return;
    case 'toggle':
      if (
        confirm(findName(id) + ' için ekip erişimi değişecek. Devam edilsin mi?')
      ) {
        await api('team/' + id + '/toggle', {});
        await render();
      }
  }
}
async function send(form) {
  const f = form.elements,
    obj = values(form);
  switch (form.id) {
    case 'roleForm':
      await api('team/'+form.dataset.id+'/role/'+obj.role,{});
      return render();
    case 'auth': {
      const loginResult=await api('auth/' + form.dataset.mode, obj);
      if(loginResult.confirmation){
        signin(false);
        const f=$('#auth').elements;
        f.login.value=obj.login;
        f.name.value=obj.name;
        f.invite.value=obj.invite;
        $('#firstLogin').open=true;
        $('#auth p').textContent='E-postandaki doğrulama bağlantısını aç, ardından bu ekrana geri dön. İlk girişte davet kodunu kullan.';
        return;
      }
      return init();
    }
    case 'invite': {
      const r = await api('invite/' + obj.role, {});
      return dialog(
        'Davet kodu',
        `<p>${cfg.roles[obj.role]} rolü için tek kullanımlık kod 24 saat geçerli. Kodu güvenilir bir kanaldan paylaş. Üye aynı sunucuda “Davet koduyla katıl” seçeneğini kullanmalı.</p>
      <pre id="code">${esc(r.code)}</pre>${btn('copy', 'Kodu kopyala', 'copy')}`,
      );
    }
    case 'upload': {
      const data = new FormData(form);
      if (obj.paste.trim() && obj.file.size) throw Error('Tek bir dosya veya metin seç.');
      if (obj.paste.trim()) data.set('file', new File([obj.paste], 'metin.txt', { type: 'text/plain' }));
      data.delete('paste');
      if (obj.program === '__other__') {
        const custom = String(obj.program_custom || '').trim();
        if (!custom) throw Error('Program adını belirt.');
        data.set('program', custom);
      }
      data.delete('program_custom');
      if (!obj.answer_key?.size) data.delete('answer_key');
      if (!data.get('file').size) throw Error('Dosya seç veya metin yapıştır.');
      if (form.dataset.did) {
        data.set('did', active.id);
        data.set('revision', active.revision);
        data.set('kind', active.kind);
      }
      return upload(data);
    }
    case 'sourceRightsForm': {
      if (!f.confirm.checked) throw Error('Kaynak kullanım hakkını doğrula.');
      if (obj.source_type === 'unknown') throw Error('İzin dayanağı seç.');
      const result = await api(setUrl('source-rights'), { revision: active.revision, source_id: obj.source_id, source_type: obj.source_type, permission_basis: obj.permission_basis, confirm:true });
      return refresh(result.changed + ' kaydın kaynak izni kaydedildi.');
    }
    case 'topicExport':
      return exportTopicBatch(form);
    case 'topicImport':
      return previewTopicBatch(form);
    case 'topicApply':
      return applyTopicBatch(form);
    case 'schemaCompile':
      return compileCustomSchema(form);
    case 'requestBatch':
      return requestBatch(form);
    case 'acceptBatch':
      return acceptBatch(form);
    case 'edit': {
      const data = Object.fromEntries(Object.keys(current.data).map((k) => {
        const { value, displayText, originalText } = f[k];
        return [k, value === displayText ? originalText : value];
      }));
      const rid = current.id, before = current.errors.length;
      await api(setUrl('edit/' + rid), {
        revision: active.revision,
        data,
        split: obj.split,
        rights: f.rights.checked,
        ai_used: aiUsed,
      });
      await refresh('Kaydedildi. Kalite kontrolü yenilendi.');
      const saved = active?.rows.find(r => r.id === rid);
      if (before && saved && !saved.errors.length && review && (owner || !saved.editors.includes(me.id))) {
        editRow(rid);
        $('#decision').scrollIntoView({ block: 'center' });
      }
      if (saved) notice(before && !saved.errors.length ? 'Kaydedildi. Hatalar giderildi; onay bekliyor.' : saved.errors.length ? 'Kaydedildi. ' + saved.errors.length + ' hata kaldı.' : 'Kaydedildi. Onay bekliyor.');
      return;
    }
    case 'release':
      await api(setUrl('release'), { revision: active.revision, parquet: !!obj.parquet });
      modal.close();
      location.hash = 'releases';
      return;
    case 'experiment': {
      const { release, ...body } = obj;
      await api('releases/' + release + '/experiment', body);
      modal.close();
      if (area === 'runs') await render();
      else location.hash = 'runs';
      return notice('Deney kaydedildi.');
    }
  }
}
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-act]');
  if (el) perform(() => action(el));
  if (e.target.closest('a.nav')) shell.classList.remove('menuOpen');
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  perform(() => send(e.target));
});
document.addEventListener('dragover', (e) => {
  e.preventDefault();
  e.target.closest('.drop')?.classList.add('drag');
});
document.addEventListener('dragleave', (e) => e.target.closest('.drop')?.classList.remove('drag'));
document.addEventListener('drop', (e) => {
  e.preventDefault();
  const box = e.target.closest('.drop');
  if (!box || !write || !me) return;
  box.classList.remove('drag');
  if (e.dataTransfer.files.length !== 1) return notice('Her seferinde bir dosya ekle.', true);
  uploader(false, e.dataTransfer.files[0]);
});
addEventListener('hashchange', () => perform(render));
function startupError() {
  shell.innerHTML = `<main class="loading">
    <h1>Dataset Studio açılamadı</h1>
    <p role="alert">Uygulama sunucusuna bağlanılamadı. Sunucu başlatılıyorsa bir dakika bekleyip yeniden dene.</p>
    <button class="primary" type="button">Yeniden dene</button>
  </main>`;
  $('button', shell).onclick = () => location.reload();
}
perform(init, startupError);
