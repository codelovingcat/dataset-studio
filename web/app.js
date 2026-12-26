'use strict';
let cfg, me, owner, write, read, review, engineer;
let sets = [],
  releases = [],
  members = [],
  active,
  area,
  filter = '',
  search = '',
  page = 0,
  current,
  aiUsed = false;
const labels = {
  sets: 'Veri setleri',
  review: 'Onay bekleyen',
  prompts: 'Promptlar',
  releases: 'Sürümler',
  runs: 'Deneyler',
  team: 'Ekip',
  audit: 'İşlem geçmişi',
  connect: 'Bağlantılar',
};
const sections = { train: 'Eğitim', validation: 'Doğrulama', test: 'Test' };
const firstField = {
  question: 'question_text',
  instruction: 'prompt',
  preference: 'prompt',
  curriculum: 'learning_outcome',
  text: 'text',
};
const kindText = {
  question: 'Soru, seçenekler, doğru cevap ve çözüm',
  curriculum: 'Sınıf, program, konu ve öğrenme çıktısı',
  instruction: 'Talimat, ek bağlam ve örnek yanıt',
  preference: 'Aynı talimat için iki yanıt',
  text: 'Temiz metin ve kaynak bilgisi',
};
const findName = (id) => members.find((m) => m.id === id)?.name || '—';
const sum = (key) => sets.reduce((n, s) => n + s.summary[key], 0);
const actionbar = (html) => `<div class="actions bottom">${html}</div>`;

function signin(join) {
  const first = cfg.initial;
  shell.innerHTML = `<main class="welcome"><div class="welcomeLeft">${brand}
    <div class="welcomeIntro"><div class="welcomeArt">${art}</div>
      <h1>Ham veriden<br><span>eğitim setine.</span></h1>
      <p>Belgeleri yapılandır, hataları düzelt ve ekibinle doğruladığın veriyi sürümle.</p>
    </div><div class="smallInfo">${icon('shield')} ${cfg.supabase ? 'Supabase · Ekip çalışma alanı' : cfg.postgres ? 'PostgreSQL çalışma alanı' : 'Verilerin bu bilgisayarda saklanır'}</div></div>
    <section class="signin"><form id="auth" data-mode="${join ? 'join' : 'login'}">
    <div class="mobileLogo">${brand}</div>
    <h1>${first ? 'Çalışma alanını kur' : join ? 'Ekibe katıl' : 'Tekrar merhaba'}</h1>
    <p>${first ? 'İlk hesabınla veri setlerini ve ekip erişimini yönetebilirsin.' : join ? 'Yöneticinden aldığın tek kullanımlık davet kodunu gir.' : 'Dataset Studio hesabınla giriş yap.'}</p>
    ${join ? field('Ad soyad', 'name', '', 'required maxlength="80" autocomplete="name"') : ''}
    ${field(cfg.supabase?'E-posta':'Kullanıcı adı', 'login', '', (cfg.supabase?'type="email" ':'')+'required minlength="3" maxlength="100" autocomplete="username"')}
    ${field('Parola', 'password', '', `required type="password" minlength="10" maxlength="200" placeholder="En az 10 karakter" autocomplete="${join ? 'new' : 'current'}-password"`)}
    ${join && (!first || cfg.protected) ? field(first ? 'Kurulum kodu' : 'Davet veya yönetici kodu', 'invite', '', 'required type="password" autocomplete="off"') : ''}
    ${cfg.supabase&&!join?`<details id="firstLogin"><summary>İlk giriş · ekip daveti veya yönetici kodu</summary><p>E-postanı doğruladıktan sonra ilk girişinde bu alanları doldur.</p>${field('Ad soyad','name','','maxlength="80" autocomplete="name"')}${field('Davet veya yönetici kodu','invite','','type="password" autocomplete="off"')}</details>`:''}
    ${submit(first ? 'Çalışma alanını oluştur' : join ? 'Hesap oluştur' : 'Giriş yap')}
    <div class="errorline" role="alert"></div>
    ${first ? '' : btn(join ? 'login' : 'join', join ? 'Hesabım var' : 'Davet koduyla katıl', '', 'ghost')}
    </form></section></main>`;
}
async function init() {
  cfg = await api('session');
  me = cfg.user;
  if (!me) {
    signin(cfg.initial);
    return;
  }
  owner = me.role === 'owner';
  write = owner || me.role === 'contributor';
  review = owner || me.role === 'reviewer';
  read = me.role !== 'engineer';
  engineer = owner || !read;
  await render();
}
function layout() {
  const nav = (id, ic, count) =>
    `<a href="#${id}" class="nav ${id === area ? 'selected' : ''}">${icon(ic)}${labels[id]}${count ? `<small>${count}</small>` : ''}</a>`;
  shell.innerHTML = `<aside>${brand}<div class="navgroup">Çalışma alanı</div>
    ${read ? nav('sets', 'database') + nav('review', 'review', sum('pending')) + nav('prompts', 'book') : ''}
    ${nav('releases', 'package')}${engineer ? nav('runs', 'flask') : ''}
    <div class="navgroup">Yönetim</div>
    ${nav('team', 'users')}${owner ? nav('audit', 'clock') : ''}${nav('connect', 'plug')}
    <div class="grow"></div>
    <div class="server"><i></i>${cfg.supabase ? 'Supabase' : cfg.postgres ? 'PostgreSQL' : 'Yerel çalışma alanı'}</div>
    <div class="user"><span class="avatar">${esc(me.name.slice(0, 2).toLocaleUpperCase('tr'))}</span>
    <div><strong>${esc(me.name)}</strong><small>${cfg.roles[me.role]}</small></div>${btn('logout', '', 'power', 'iconbtn', 'title="Çıkış yap" aria-label="Çıkış yap"')}</div>
    </aside><div class="scrim" data-act="menu"></div>
    <div class="right"><div class="topbar">${btn('menu', '', 'menu', 'iconbtn mobile', 'aria-label="Menü"')}<span>Dataset Studio</span>${icon('next', 14)}
    <b>${labels[area]}</b><div class="grow"></div>${btn('guide', 'Kılavuz', 'book', 'ghost')}</div><main id="main"></main></div>`;
}
async function render() {
  if (!me) return;
  modal.close();
  const [route, id] = location.hash.slice(1).split('/');
  area = Object.hasOwn(labels, route) ? route : 'sets';
  if (!read && ['sets', 'review', 'prompts'].includes(area)) area = 'releases';
  if ((area === 'runs' && !engineer) || (area === 'audit' && !owner)) area = 'team';
  [sets, releases, members] = await Promise.all([
    read ? api('datasets') : [],
    api('releases'),
    api('team'),
  ]);
  layout();
  active = null;
  const main = $('#main');
  if (area === 'prompts') {
    await promptLibrary(id);
  } else if (id && read && ['sets', 'review'].includes(area) && sets.some((d) => d.id === id)) {
    active = await api('datasets/' + id);
    detail();
  } else if (['sets', 'review'].includes(area)) {
    home(id);
  } else if (area === 'releases') {
    main.innerHTML =
      heading('Sürümler', 'Onaylanmış paketler ve doğrulama özetleri.') +
      (releases.length
        ? `<div class="cards">${releases
            .map(
              (
                r,
              ) => `<section class="panel release"><div class="row">${mark(r.kind)}<div class="grow"><h3>${esc(r.title)}</h3><small>${date(r.created_at)}</small></div>${badge('v' + r.version, 'green')}</div>
       <div class="row">${Object.entries(r.details.counts)
         .map(([k, n]) => badge(sections[k] + ' ' + n))
         .join('')}${badge(r.details.formats.join(' + ').toUpperCase(), 'purple')}</div>
       <p>${r.details.gate === 'owner_review' ? 'Yönetici kendi hazırladığı ' + esc(r.details.owner_approvals) + ' kaydı onayladı.' : 'Bağımsız inceleme'}</p>
       <details><summary>SHA-256 ve paket içeriği</summary><pre>${esc(r.digest)}\n\n${esc(Object.keys(r.details.files).join('\n'))}</pre></details>
       ${engineer ? actionbar(btn('transferGuide', 'Aktarım rehberi', 'plug') + btn('run', 'Deney kaydet', 'flask', '', 'data-id="' + r.id + '"') + link('/api/releases/' + r.id + '/xlsx', 'Onaylı Excel') + link('/api/releases/' + r.id + '/zip', 'ZIP indir', 'download', 'primary')) : ''}</section>`,
            )
            .join('')}</div>`
        : empty(
            'Henüz sürüm yok',
            'Akademik onay tamamlandığında yönetici veri setinden yeni bir sürüm oluşturabilir.',
            'package',
          ));
  } else if (area === 'team') {
    main.innerHTML =
      heading(
        'Ekip',
        'Üyeler aynı veri setleri üzerinde çalışır. Yönetici kendi hazırladığı kayıtları da onaylayabilir.',
        owner ? btn('invite', 'Davet kodu oluştur', 'plus', 'primary') : '',
      ) +
      grid(
        ['Üye', 'Rol', 'Katılım', 'Durum', ''],
        members.map((m) => [
          `<b>${esc(m.name)}${m.id === me.id ? ' (sen)' : ''}</b>`,
          cfg.roles[m.role],
          date(m.created_at),
          badge(m.active ? 'Aktif' : 'Pasif', m.active ? 'green' : ''),
          owner && m.role !== 'owner'
            ? btn('changeRole','Rol değiştir','','ghost','data-id="'+m.id+'"')+btn('toggle', m.active ? 'Pasife al' : 'Etkinleştir', '', '', 'data-id="' + m.id + '"')
            : '',
        ]),
      ) +
      `<section class="panel explain"><h3>Görev paylaşımı</h3><p>Hazırlayan kaynak yükler ve düzenler. İnceleyen doğrular veya gerekçeyle reddeder. Yönetici diğer üyelerin kayıtlarını da inceleyebilir ve sürüm oluşturur. AI mühendisi onaylı paketleri indirir ve deney kaydeder.</p></section>`;
  } else if (area === 'runs') {
    const runs = await api('experiments');
    main.innerHTML =
      heading(
        'Deneyler',
        'Eğitim ortamında aldığın sonuçları kullandığın sürümle eşleştir.',
        releases.length ? btn('run', 'Deney kaydet', 'plus', 'primary') : '',
      ) +
      (runs.length
        ? grid(
            ['Model', 'Veri seti', 'Ortam', 'Yöntem', 'Checkpoint', 'Sonuçlar', 'Kaydeden'],
            runs.map((r) => [
              esc(r.model),
              esc(r.title) + ' · v' + r.version,
              esc(r.platform),
              esc(r.strategy),
              esc(r.checkpoint),
              esc(r.metrics),
              esc(r.name),
            ]),
          )
        : empty(
            'Deney kaydı yok',
            'İlk sürümden sonra model, eğitim yöntemi, checkpoint ve ölçümleri buraya kaydedebilirsin.',
            'flask',
          ));
  } else if (area === 'audit') {
    const logs = await api('audit');
    main.innerHTML =
      heading('İşlem geçmişi', 'En son 300 ekip işlemi.') +
      grid(
        ['Zaman', 'Üye', 'İşlem', 'Veri seti', 'Ayrıntı'],
        logs.map((l) => [
          date(l.happened),
          esc(l.name),
          esc(l.action),
          esc(l.title || '—'),
          `<span class="clamp" title="${esc(l.detail)}">${esc(l.detail)}</span>`,
        ]),
      );
  } else {
    main.innerHTML =
      heading('Bağlantılar', 'Bu kurulumdaki veri kaynakları ve eğitim ortamları.') +
      `<div class="cards">${[
        [
          'database',
          cfg.supabase ? 'Supabase' : cfg.postgres ? 'PostgreSQL' : 'Yerel SQLite',
          'Etkin',
          cfg.supabase ? 'Ekip kimlikleri Supabase Auth ile doğrulanır. Ham dosyalar, işlenmiş kayıtlar ve onaylı paketler özel depolama alanlarındadır.' : cfg.postgres
            ? 'Sunucu, özel dataset_studio şemasını kullanıyor.'
            : 'Ham dosyalar, incelemeler ve sürümler aynı bilgisayardaki veritabanında saklanır.',
        ],
        [
          'ai',
          'AI önerileri',
          cfg.ai ? 'Ayarlı' : 'İsteğe bağlı',
          cfg.ai
            ? esc(cfg.ai) + ' · ' + esc(cfg.ai_host) + ' · ' + cfg.prompt
            : 'LM Studio veya OpenAI uyumlu bir sunucu için .env dosyasında STUDIO_AI_URL ve STUDIO_AI_MODEL alanlarını ayarla.',
        ],
        [
          'package',
          'Kaggle',
          'Özel yükleme',
          'Sürümlerden onaylı ZIP’i al. kaggle_publish.py ile paketi doğrulayıp yalnızca açık komutla yeni bir özel veri seti oluşturabilirsin.',
        ],
        [
          'text',
          'Colab ve Jupyter',
          'Paket',
          'ZIP’i açıp load_release.py ile seçtiğin biçimi ve veri bölümünü doğrulayarak yükle.',
        ],
        [
          'plug',
          'Azure ML Studio',
          'Dosya aktarımı',
          'ZIP’in içeriğini bir uri_folder olarak kaydet. Eğitim işinde aynı yükleyiciyi kullan.',
        ],
        [
          'database','Hugging Face','Datasets',
          'Doğrulanmış sürümü training_input.py ile aç. Kanonik veya eğitim JSONL satırlarını yerel bir DatasetDict olarak yükleyebilirsin.',
        ],
        [
          'grid',
          'Parquet',
          cfg.parquet ? 'Etkin' : 'İsteğe bağlı',
          cfg.parquet
            ? 'Sürüm oluştururken Parquet çıktısını ekleyebilirsin.'
            : 'Parquet için pyarrow kur. JSONL ve CSV her sürümde yer alır.',
        ],
      ]
        .map(
          ([ic, t, state, p]) =>
            `<section class="panel release"><div class="row">${mark(ic)}<h3 class="grow">${t}</h3>${badge(state, state === 'Etkin' ? 'green' : '')}</div><p>${p}</p></section>`,
        )
        .join('')}</div>`;
  }
}
function home(id) {
  const rev = area === 'review';
  const view = rev ? 'pending' : ['issues', 'approved'].includes(id) ? id : '';
  const list = view ? sets.filter(s => s.summary[view]) : sets;
  const route = (d) => '#' + area + '/' + d.id + (view && !rev ? '/' + view : '');
  $('#main').innerHTML =
    heading(
      rev ? 'Onay bekleyen kayıtlar' : 'Veri setleri',
      rev
        ? 'Yalnızca hatası kalmamış ve akademik karar bekleyen kayıtlar gösteriliyor.'
        : 'Kaynaklarını düzenle, kontrol et ve eğitim paketine dönüştür.',
      write && !rev
        ? (owner ? btn('archivedDrafts', 'Arşiv', 'folder') : '') + '<a class="button" href="#prompts">Promptlar ve şablonlar</a>' + btn('demo', 'Örnekle dene', 'flask') + btn('upload', 'Yeni veri seti', 'plus', 'primary')
        : '',
    ) +
    (!rev && write
      ? `<button type="button" class="drop" data-act="upload">${art}<div><h2>Ham veri dosyanı buraya yükle</h2>
    <p>veya <span>bilgisayarından seç</span></p><small>PDF, Word, Excel, CSV, JSON, JSONL, metin ve görsel · En fazla 15 MB</small></div>${icon('upload', 24)}</button>`
      : '') +
    (sets.length
      ? `<div class="stats">${[
          ['database', 'Toplam kayıt', sum('total'), '#sets'],
          ['review', 'Onay bekleyen', sum('pending'), '#review'],
          ['alert', 'Hatalı kayıt', sum('issues'), '#sets/issues'],
          ['check', 'Onaylı kayıt', sum('approved'), '#sets/approved'],
        ]
          .map(
            ([ic, t, n, href]) =>
              `<a href="${href}" ${href === (location.hash || '#sets') ? 'aria-current="page"' : ''}>${mark(ic)}<div><small>${t}</small><strong>${fmt(n)}</strong></div></a>`,
          )
          .join('')}</div>`
      : '') +
    (list.length
      ? `<div class="section"><h2>${({pending: 'Onay bekleyenler', issues: 'Hatalı kayıtlar', approved: 'Onaylı kayıtlar'})[view] || 'Tüm veri setleri'} <em>${list.length}</em></h2><label class="search">${icon('search', 17)}<input id="query" type="search" aria-label="Veri seti ara" placeholder="Veri seti ara"></label></div><div id="collection"></div>`
      : !view && write
        ? `<div class="section"><h2>Başlangıç şablonları</h2><small>CSV · JSONL ve hazır promptlar için Kılavuz</small></div>
      <div class="templates">${Object.entries(cfg.kinds)
        .map(
          ([k, t]) =>
            `<a href="/api/template/${k}" download>${mark(k)}<div><h3>${t}</h3><p>${kindText[k]}</p></div>${icon('download', 17)}</a>`,
        )
        .join('')}</div>`
        : empty(
            view ? 'Bu filtreye uygun kayıt yok' : 'Henüz veri seti yok',
            'Yeni kayıtlar eklendiğinde burada görünecek.',
            'review',
          ));
  if (!list.length) return;
  const draw = () => {
    const results = list.filter((d) =>
      d.title.toLocaleLowerCase('tr').includes($('#query').value.toLocaleLowerCase('tr')),
    );
    $('#collection').innerHTML = results.length
      ? grid(
          ['Veri seti', 'Kayıt', 'Kalite kontrolü', 'Onay', 'Son güncelleme', ''],
          results.map((d) => {
            const s = d.summary,
              count = s.total - s.rejected;
            return [
              `<a class="row dataset" href="${route(d)}">${mark(d.kind)}<div><b>${esc(d.title)}</b><small>${cfg.kinds[d.kind]} · ${esc(d.name)}</small></div></a>`,
              view ? fmt(s[view]) + ' / ' + fmt(s.total) : fmt(s.total),
              rev ? badge('Onaya hazır', 'green') : s.issues
                ? badge(s.issues + ' hata', 'red')
                : s.warnings
                  ? badge(s.warnings + ' uyarı', 'amber')
                  : badge('Sorun yok', 'green'),
              `<span>${s.approved} / ${count}</span><div class="bar"><i style="width:${count ? (s.approved / count) * 100 : 0}%"></i></div>`,
              date(d.updated_at),
              `<a class="iconbtn" aria-label="Aç" href="${route(d)}">${icon('next')}</a>` +
                (owner && !view && !d.versions && !s.approved ? btn('archiveDraft', 'Sil', 'x', 'deny ghost', 'data-id="'+esc(d.id)+'"') : ''),
            ];
          }),
        )
      : empty('Eşleşme yok', 'Farklı bir adla ara.', 'search');
    $$('#collection tr').forEach(
      (tr) =>
        (tr.onclick = (event) => {
          if (event.target.closest('button,a')) return;
          const a = $('a', tr);
          if (a) location.hash = a.hash;
        }),
    );
  };
  $('#query').oninput = draw;
  draw();
}
function detail() {
  const d = active,
    st = d.summary;
  page = 0;
  const requested = location.hash.split('/')[2];
  filter = area === 'review' ? 'pending' : ['issues', 'approved'].includes(requested) ? requested : '';
  const missingTopic = d.rows.filter(r => r.state === 'pending' && !r.data.topic).length;
  const missingRights = d.rows.filter(r => r.state === 'pending' && !r.rights).length;
  search = '';
  $('#main').innerHTML =
    `<a class="back" href="#${area}${filter && area === 'sets' ? '/' + filter : ''}">${icon('back', 16)} ${labels[area]}</a>` +
    heading(
      d.title,
      cfg.kinds[d.kind] +
        ' · ' +
        d.sources.length +
        ' kaynak · ' +
        cfg.formats[d.kind].join(' / ').toUpperCase(),
      `<a class="button" href="#prompts/${d.kind}">${icon('book', 17)} Hazır prompt</a>` +
      link('/api/datasets/' + d.id + '/sheet', 'İnceleme CSV') + link('/api/datasets/' + d.id + '/sheet?format=xlsx', 'Taslak Excel') +
        (write && d.kind === 'question' && d.rows.some(r => r.state === 'pending' && (!r.data.topic || !r.data.subject)) ? btn('inferTopics', 'Konuları otomatik tamamla', 'ai') : '') +
        (write && missingRights ? btn('sourceRights', 'Toplu kaynak izni', 'shield') : '') +
        (write && d.kind === 'question' && d.rows.some(r => r.state === 'pending' && r.rights && (!r.data.topic || !r.data.subject)) ? btn('topicBatch', 'Toplu konu sınıflandırma', 'ai') : '') +
        (write && cfg.ai ? btn('bulk', 'AI ile tamamla', 'ai') : '') +
        (write ? btn('append', 'Dosya ekle', 'plus') : '') +
        (owner && !(sets.find(s => s.id === d.id)?.versions) && !d.rows.some(r => r.state === 'approved') ? btn('archiveDraft', 'Taslağı sil', 'x', 'deny') : '') +
        (owner ? btn('release', 'Sürüm oluştur', 'package', 'primary') : ''),
    ) +
    `<section class="panel summary"><div class="row">${mark('shield')}<div class="grow"><h3>${st.approved} / ${st.total - st.rejected} kayıt onaylandı</h3>
   <p>${st.pending ? st.pending + ' kayıt onaya hazır. ' + (owner ? 'Kendi kayıtlarını da onaylayabilirsin.' : 'İncelemek için kaydı aç.') : st.issues ? st.issues + ' kayıtta hata var. Düzeltmek için kaydı aç.' : 'Reddedilen kayıtlar sürüme eklenmez.'}</p></div>
   ${st.warnings ? badge(st.warnings + ' uyarı', 'amber') : ''}</div>
   <div class="bar"><i style="width:${(st.approved / Math.max(1, st.total - st.rejected)) * 100}%"></i></div>
   <div class="row splits">${Object.entries(sections)
     .map(([k, v]) => badge(v + ' ' + st[k]))
     .join(
       '',
     )}<div class="grow"></div>${btn('sources', 'Kaynak dosyaları', 'folder', 'ghost')}</div></section>
   <div class="section"><div class="tabs">${[
     ['', 'Tümü', st.total],
     ['issues', 'Hatalı', st.issues],
     ...(missingTopic ? [['topic', 'Konu eksik', missingTopic]] : []),
     ...(missingRights ? [['rights', 'İzin eksik', missingRights]] : []),
     ['warnings', 'Uyarı', st.warnings],
     ['pending', 'Onay bekleyen', st.pending],
     ['approved', 'Onaylı', st.approved],
     ['rejected', 'Reddedilen', st.rejected],
   ]
     .map(([k, t, n]) =>
       btn('filter', t + ' ' + n, '', k === filter ? 'tab on' : 'tab', 'data-key="' + k + '"'),
     )
     .join('')}</div>
   <label class="search">${icon('search', 17)}<input id="query" type="search" aria-label="Kayıt ara" placeholder="Kayıt ara"></label></div><div id="records"></div>`;
  $('#query').oninput = (e) => {
    search = e.target.value;
    page = 0;
    drawRows();
  };
  drawRows();
}
function drawRows() {
  const result = active.rows.filter(
    (r) =>
      (!filter ||
        (filter === 'topic'
          ? r.state === 'pending' && !r.data.topic
          : filter === 'rights'
          ? r.state === 'pending' && !r.rights
          : filter === 'issues'
          ? r.errors.length
          : filter === 'warnings'
            ? r.warnings.length
            : filter === 'pending'
              ? r.state === 'pending' && !r.errors.length
              : filter === 'approved'
                ? r.state === 'approved' && !r.errors.length
                : r.state === filter)) &&
      (!search ||
        Object.values(r.data)
          .join(' ')
          .toLocaleLowerCase('tr')
          .includes(search.toLocaleLowerCase('tr'))),
  );
  const visible = result.slice(page * 30, (page + 1) * 30);
  $('#records').innerHTML = visible.length
    ? grid(
        ['#', 'İçerik', 'Ders ve konu', 'Bölüm', 'Durum', ''],
        visible.map((r) => {
          const status = r.errors.length
            ? badge(r.errors.length + ' hata', 'red')
            : r.state === 'rejected'
              ? badge('Reddedildi')
              : r.state === 'approved'
                ? badge('Onaylı', 'green')
                : badge(r.self_checked ? 'Öz kontrol yapıldı · Onay bekliyor' : 'Onay bekliyor', 'amber');
          return [
            r.number,
            `<button class="textbtn" data-act="open" data-id="${r.id}"><b>${esc(r.data[firstField[active.kind]] || 'Boş kayıt')}</b></button>
    <small class="clamp ${r.errors.length ? 'danger' : ''}">${esc(r.errors[0] || r.warnings[0] || r.note || r.location)}</small>`,
            `${esc(r.data.subject || '—')}<small>${esc(r.data.topic || '—')}</small>${active.kind === 'question' ? `<small>Hedef: ${esc(r.data.grade ? r.data.grade + '. sınıf' : 'Belirtilmedi')}${r.data.program ? ' · ' + esc(r.data.program) : ''}</small>${(r.curriculum_alignment || []).map(a=>`<small>Müfredat önerisi: ${esc(a.grade)}. sınıf</small>`).join('')}` : ''}${r.inferred_fields?.length ? badge('Otomatik öneri', 'purple') : ''}`,
            sections[r.split] || '—',
            status,
            btn('open', '', 'next', 'iconbtn', 'aria-label="Kaydı aç" data-id="' + r.id + '"'),
          ];
        }),
      ) +
      `<div class="section"><small>${result.length} kayıt · Sayfa ${page + 1} / ${Math.ceil(result.length / 30)}</small><div class="actions">${btn('prev', 'Önceki', 'back', '', page ? '' : 'disabled')}${btn('next', 'Sonraki', 'arrow', '', (page + 1) * 30 >= result.length ? 'disabled' : '')}</div></div>`
    : empty('Bu görünümde kayıt yok', 'Diğer filtreleri kontrol et.', 'search');
  $$('#records tbody tr').forEach(
    (tr) =>
      (tr.onclick = (e) => {
        if (!e.target.closest('button')) $('button', tr).click();
      }),
  );
}
