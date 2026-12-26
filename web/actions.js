'use strict';
const rightsText = 'Bu kaynağı seçtiğim amaçla kullanma iznim olduğunu doğruladım.';
const setUrl = (s) => 'datasets/' + active.id + '/' + s;
const values = (form) => Object.fromEntries(new FormData(form));
let proposed = {},
  edited = false;
const preparationSteps = `<ol class="prepareSteps">
  <li>İçerik türüne uygun CSV veya JSONL şablonunu indir.</li>
  <li>Ham kaynak dosyanı ve şablonu kullandığın yapay zekâya birlikte ekle.</li>
  <li>Hazır promptu kopyala, yapay zekâya yapıştır ve veri dosyasını oluşturmasını iste.</li>
  <li>Oluşturulan dosyayı indirip Dataset Studio'ya aynı içerik türüyle geri yükle.</li>
  <li>Asıl kaynağı inceleyene ulaştır. Kayıtlar kalite kontrolü ve bağımsız onaydan sonra sürümlenir.</li>
</ol><p>Şablonu elle doldurman veya burada bir AI API ayarlaman gerekmez. Örnek satırlar sentetiktir; eğitim verisine katma. Kişisel veri veya kullanım izni olmayan belgeleri harici servise gönderme.</p>`;
function preparationTools(kind) {
  const path = '/api/template/' + encodeURIComponent(kind);
  return `<section class="preparationTools">
    <div class="actions">${link(path, 'CSV şablonu')}${link(path + '?format=jsonl', 'JSONL şablonu')}${link(path + '?format=csv-example', 'CSV örneği')}</div>
    ${btn('showPrompt', 'Hazır promptu göster', 'book', '', 'data-key="' + esc(kind) + '"')}
    <div class="preparedPrompt" hidden>
      <p class="promptVersion"></p>
      <label>Hazır veri hazırlama promptu<textarea rows="9" readonly aria-label="Hazır veri hazırlama promptu"></textarea></label>
      ${btn('copyPrompt', 'Promptu kopyala', 'copy')}
    </div>
  </section>`;
}
function uploader(append, file) {
  dialog(
    append ? 'Dosya ekle' : 'Yeni veri seti',
    `<form id="upload">
    ${
      append
        ? `<p>${esc(active.title)} · ${cfg.kinds[active.kind]}</p>`
        : field(
            'Veri seti adı',
            'title',
            '',
            'maxlength="140" placeholder="Örn. TYT Matematik · Aralık"',
          ) + select('İçerik türü', 'kind', cfg.kinds)
    }
    <small id="info"></small>
    <details open class="preparationHelp"><summary>Şablon ve hazır prompt ile veri hazırla</summary>
    ${preparationSteps}<div id="preparationTools"></div></details>
    <p>Alternatif: Hazır şablon kullanmadan doğrudan ham dosyanı aşağıdan yükleyebilirsin.</p>
    <label class="file">Kaynak dosya<input name="file" type="file" accept=".pdf,.docx,.xlsx,.json,.jsonl,.csv,.tsv,.txt,.md,.jpg,.jpeg,.png,.webp"></label>
    <details id="keyupload"><summary>Ayrı cevap anahtarı ekle</summary>
    <p>Her iki tabloda da aynı benzersiz question_id olmalı. Anahtarda correct_answer ve varsa solution sütunlarını kullan. İki dosya toplam 15 MB olabilir.</p>
    <label class="file">Cevap anahtarı<input name="answer_key" type="file" accept=".csv,.tsv,.xlsx,.json,.jsonl"></label></details>
    <details><summary>Dosya yerine metin yapıştır</summary>${field('Kaynak metin', 'paste', '', 'rows="5" placeholder="Soru: 3 × 4 kaçtır?&#10;Cevap: 12&#10;Çözüm: 4 + 4 + 4 = 12"', true)}</details>
    <div class="two">${field('Ders', 'subject', '', 'maxlength="150" placeholder="Matematik"')}${field('Konu', 'topic', '', 'maxlength="250" placeholder="Üslü ifadeler"')}</div>
    <div class="two" id="curr">${field('Sınıf', 'grade', '', 'maxlength="4" placeholder="9"')}${field('Müfredat sürümü', 'curriculum_version', '', 'maxlength="80" placeholder="2024"')}</div>
    <small>Bu bilgiler dosyadaki boş alanları tamamlar.</small>
    ${field('Kaynak referansı', 'source', '', 'maxlength="500" placeholder="Boşsa dosya adı kullanılır"')}
    ${check('rights', rightsText)}
    ${actionbar(btn('close', 'Vazgeç') + submit('Veriyi hazırla', 'upload'))}</form>`,
  );
  const form = $('#upload'),
    f = form.elements;
  if (append) form.dataset.did = active.id;
  function change() {
    const k = append ? active.kind : f.kind.value;
    $('#preparationTools').innerHTML = preparationTools(k);
    $('#keyupload').hidden = k !== 'question';
    f.answer_key.disabled = k !== 'question';
    $('#info').textContent = kindText[k];
    $('#curr').hidden = k !== 'curriculum';
  }
  if (!append) f.kind.onchange = change;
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
  if (location.hash === route) await render();
  else location.hash = route;
  notice(
    result.summary.total + ' kayıt hazırlandı · ' + result.summary.issues + ' kayıtta hata bulundu.',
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
  const canApprove = review && !own && !r.errors.length && r.state === 'pending';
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
    <form id="edit">
      ${mainFields.map(input).join('')}<div class="two">${['subject', 'topic', 'grade', 'curriculum_version', 'outcome_code', 'program', 'exam_year', 'difficulty', 'language', 'source_ref', 'source_id', 'family'].map(input).join('')}
      ${select('Veri bölümü', 'split', { '': 'Otomatik', ...sections })}</div>
      <small>Aynı sorunun türevlerine aynı varyant grubunu ver. Bu kayıtlar birlikte ayrılır.</small>
      ${check('rights', rightsText, r.rights)}
      <div id="suggestions"></div>
      ${write ? actionbar((cfg.ai ? btn('suggest', 'AI önerisi al', 'ai') : '') + submit('Değişiklikleri kaydet', 'check')) : ''}
    </form>
    <div class="rule"></div>
    <h3>Akademik inceleme</h3><p>Hazırlayan · ${esc(r.editors.map(findName).join(', '))}</p>
    ${r.reviewer ? `<p>${r.state === 'rejected' ? 'Reddeden' : 'Onaylayan'} · ${esc(findName(r.reviewer))}</p>` : ''}
    ${r.note ? `<blockquote>${esc(r.note)}</blockquote>` : ''}
    ${own ? '<p>Kendi kaydını onaylayamazsın. Yönetici, Ekip sekmesinden bir inceleyen davet edebilir.</p>' : ''}
    ${
      review
        ? `<form id="decision">${field('İnceleme notu', 'note', '', 'maxlength="800" placeholder="Ret için zorunlu"')}
    ${canApprove && r.method === 'OCR' ? check('original_checked', 'Sayıları, işlem işaretlerini ve metni kaynak görselle karşılaştırdım.') : ''}
    ${canApprove ? check('checked', 'Kaynağı ve kullanım iznini, akademik doğruluğu, kişisel verileri ve bölüm seçimini kontrol ettim.') : ''}
    ${actionbar((r.state !== 'pending' ? btn('pending', 'Yeniden aç') : '') + (r.state !== 'rejected' ? btn('rejected', 'Reddet', 'x', 'deny') : '') + (canApprove ? btn('approved', 'Onayla', 'check', 'primary') : ''))}</form>`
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
        : '<p class="flag amber">Etkin kayıtların hatalarını gider ve bağımsız onaylarını tamamla. Eğitim bölümünde en az bir onaylı kayıt gerekli.</p>'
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
function guide() {
  dialog(
    'Hızlı başlangıç',
    `<div class="steps">
    <h3>1. Bir dosyayla başla</h3><p>Ham belgeyi doğrudan yükleyebilir veya aşağıdaki ortak veri hazırlama yöntemini kullanabilirsin.</p>
    ${read ? preparationSteps + Object.entries(cfg.kinds).map(([k, v]) =>
      `<details class="preparationHelp"><summary>${esc(v)}</summary>${preparationTools(k)}</details>`).join('') : ''}
    <p>Ham soru metninde “Soru”, “Cevap” ve “Çözüm” başlıkları kullanabilirsin. Tarama için Tesseract gerekir.</p>
    <h3>2. Taslakları kontrol et</h3><p>Başlık, seçenek, formül ve sayfa sonlarını asıl belgeyle karşılaştır. Hatalı kayıtları düzelt. Birden fazla belgeyi aynı sette toplayarak ortak tekrar kontrolü yap.</p>
    <h3>3. Akademik onay al</h3><p>Yönetici ekip davetleri oluşturur. İnceleyen kendi hesabıyla aynı sunucuda oturum açar. Her düzenleme önceki onayı kaldırır.</p>
    <h3>4. Sürümü indir</h3><p>Yönetici sürümü oluşturur. AI mühendisi ZIP’i indirir, istediği ortamda eğitir ve sonucu Deneyler sayfasına kaydeder.</p></div>`,
  );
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
    case 'showPrompt': {
      const panel = el.closest('.preparationTools');
      const result = await api('template/' + encodeURIComponent(key) + '/prompt');
      if (!panel.isConnected) return;
      const box = $('.preparedPrompt', panel);
      $('.promptVersion', box).textContent = 'Prompt sürümü: ' + result.version;
      $('textarea', box).value = result.prompt;
      box.hidden = false;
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
        original_checked: !!f.original_checked?.checked,
      });
      return refresh('İnceleme kaydedildi.');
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
      if (!obj.answer_key?.size) data.delete('answer_key');
      if (!data.get('file').size) throw Error('Dosya seç veya metin yapıştır.');
      if (form.dataset.did) {
        data.set('did', active.id);
        data.set('revision', active.revision);
        data.set('kind', active.kind);
      }
      return upload(data);
    }
    case 'requestBatch':
      return requestBatch(form);
    case 'acceptBatch':
      return acceptBatch(form);
    case 'edit': {
      const data = Object.fromEntries(Object.keys(current.data).map((k) => {
        const { value, displayText, originalText } = f[k];
        return [k, value === displayText ? originalText : value];
      }));
      await api(setUrl('edit/' + current.id), {
        revision: active.revision,
        data,
        split: obj.split,
        rights: f.rights.checked,
        ai_used: aiUsed,
      });
      return refresh('Kaydedildi. Kayıt yeniden inceleme bekliyor.');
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
