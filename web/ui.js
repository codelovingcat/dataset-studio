'use strict';
const $ = (s, e = document) => e.querySelector(s);
const $$ = (s, e = document) => Array.from(e.querySelectorAll(s));
const shell = $('#shell'),
  modal = $('#modal');
const paths = {
  database: 'M4 6a8 3 0 1 0 16 0a8 3 0 1 0-16 0v12a8 3 0 1 0 16 0V6M4 12a8 3 0 1 0 16 0',
  check: 'M5 12l4 4L19 6',
  review:
    'M8 4H6a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2M9 2h6v4H9zM8 13l3 3 5-6',
  package: 'm3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
  users: 'M2 20v-2q0-4 5-4h4q5 0 5 4v2M5 7a4 4 0 1 0 8 0a4 4 0 1 0-8 0M17 4a4 4 0 0 1 0 7M18 14q4 1 4 5',
  flask: 'M9 3h6M10 3v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
  clock: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l3 2',
  plug: 'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  power: 'M6 6a9 9 0 1 0 12 0M12 2v10',
  upload: 'M12 16V3m-5 5 5-5 5 5M3 14v5q0 2 2 2h14q2 0 2-2v-5',
  download: 'M12 3v13m-5-5 5 5 5-5M3 15v4q0 2 2 2h14q2 0 2-2v-4',
  plus: 'M12 5v14M5 12h14',
  next: 'm9 6 6 6-6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  x: 'M6 6l12 12M6 18 18 6',
  back: 'M20 12H4m6-6-6 6 6 6',
  book: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  text: 'M5 3h10l4 4v14H5zM14 3v6h5M9 12h6m-6 4h5',
  question: 'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M9 9a3 3 0 1 1 4 3q-1 .5-1 2M12 17h.01',
  preference: 'M5 4h14M12 2v19m-5 0h10M5 5l-4 9q4 5 8 0zM19 5l-4 9q4 5 8 0z',
  instruction: 'M20 16V6q0-2-2-2H5Q3 4 3 6v10q0 2 2 2h2l-1 4 6-4h6q2 0 2-2M7 9h9m-9 4h5',
  search: 'M3 10a7 7 0 1 0 14 0a7 7 0 1 0-14 0M15 15l6 6',
  ai: 'm11 3 2.5 7L21 13l-7.5 2.5L11 23l-2.5-7.5L1 13l7.5-3zM19 1v6m-3-3h6',
  shield: 'M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  tag: 'M3 3h9l9 9-9 9-9-9zM8 8h.01',
  copy: 'M8 8h13v13H8zM4 16H3V3h13v1',
  chart: 'M5 19V9M12 19V4M19 19v-6',
  alert: 'M12 3 2 21h20zM12 10v4m0 3h.01',
  grid: 'M3 4h18v16H3zM3 10h18m-12 0v10',
  folder: 'M2 6q0-2 2-2h5l2 3h9q2 0 2 2v9q0 2-2 2H4q-2 0-2-2Z',
};
paths.curriculum = paths.book;
const icon = (name, size = 19) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.8" aria-hidden="true"><path d="${paths[name] || paths.text}"/></svg>`;
const esc = (s = '') =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const brand = `<div class="brand"><img src="./mark.svg" alt="">Dataset Studio</div>`;
const date = (s) =>
  new Date(s).toLocaleString('tr-TR', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
const fmt = (n) => n.toLocaleString('tr-TR');
const btn = (action, text, ic = '', cl = '', attrs = '') =>
  `<button type="button" class="${cl}" data-act="${action}" ${attrs}>${ic ? icon(ic, 17) : ''}${esc(text)}</button>`;
const link = (url, text, ic = 'download', cl = '') =>
  `<a class="button ${cl}" href="${esc(url)}" download>${icon(ic, 17)}${esc(text)}</a>`;
const badge = (s, c = '') => `<span class="badge ${c}">${esc(s)}</span>`;
const mark = (kind) => `<span class="mark ${kind}">${icon(kind, 20)}</span>`;
const meta = (data) =>
  Object.entries(data)
    .map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`)
    .join('');
const field = (label, key, value = '', attrs = '', big = false) =>
  `<label>${esc(label)}${big ? `<textarea name="${key}" ${attrs}>${esc(value)}</textarea>` : `<input name="${key}" value="${esc(value)}" ${attrs}>`}</label>`;
const select = (label, key, obj) =>
  `<label>${esc(label)}<select name="${key}">${meta(obj)}</select></label>`;
const check = (key, text, on = false) =>
  `<label class="check"><input type="checkbox" name="${key}" ${on ? 'checked' : ''}><span>${esc(text)}</span></label>`;
const submit = (text, ic = 'arrow') =>
  `<button class="primary" type="submit">${esc(text)} ${icon(ic, 17)}</button>`;
const heading = (t, sub, actions = '') =>
  `<header><div><h1>${esc(t)}</h1><p>${esc(sub)}</p></div><div class="actions">${actions}</div></header>`;
const empty = (title, sub, ic = 'folder', action = '') =>
  `<div class="empty">${mark(ic)}<h3>${esc(title)}</h3><p>${esc(sub)}</p>${action}</div>`;
const grid = (heads, rows) =>
  `<div class="scroll"><table><thead><tr>${heads.map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((v) => `<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const art = `<svg viewBox="0 0 160 120" width="160" height="120" class="art" aria-hidden="true">
<path fill="#e2dbff" d="M2 69 84 28l74 37-87 46Z"/>
<path fill="#9f8ce8" stroke="#4832a4" stroke-width="1.8" stroke-linejoin="round" d="m17 64 68-34 58 30v11L75 106 17 76Z"/>
<path fill="#6651da" stroke="#4832a4" stroke-width="1.8" d="m75 96 68-36v11l-68 35Z"/>
<path fill="#b9a9ff" stroke="#4832a4" stroke-width="1.8" stroke-linejoin="round" d="m17 64 68-34 58 30-68 36Z"/>
<path fill="#e1daff" stroke="#4832a4" stroke-width="1.8" stroke-linejoin="round" d="m17 47 68-34 58 30v9L75 87 17 57Z"/>
<path fill="#fff" stroke="#4832a4" stroke-width="1.8" stroke-linejoin="round" d="m17 47 68-34 58 30-68 36Z"/>
<path fill="none" stroke="#9785ea" stroke-width="4" d="m43 46 39-20m-28 26 48-24m-37 30 31-16"/>
<path fill="#6954e7" d="m111 14 3-11 3 11 10 3-10 3-3 10-3-10-10-3ZM25 25l2-6 2 6 6 2-6 2-2 6-2-6-6-2Z"/>
<circle cx="120" cy="79" r="17" fill="#9defcf" stroke="#342980" stroke-width="2"/><path d="m112 79 6 5 10-11" fill="none" stroke="#342980" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

let waiting = false;
function statusRegion() {
  // A modal makes the rest of the document inert, including the page's live region.
  return modal.open ? $('.dialogStatus', modal) : $('#notice');
}
function notice(text, err = false) {
  const n = statusRegion();
  clearTimeout(n.hideTimer);
  n.replaceChildren(document.createTextNode(text));
  n.classList.add('show');
  n.classList.toggle('error', err);
  n.hideTimer = setTimeout(() => {
    n.classList.remove('show', 'error');
    n.textContent = '';
  }, 4200);
}
function dialog(title, html, wide = false) {
  modal.className = wide ? 'wide' : '';
  modal.innerHTML = `<div class="dlghead"><h2 id="modalTitle">${esc(title)}</h2>${btn('close', '', 'x', 'iconbtn', 'aria-label="Kapat"')}</div><div class="dialogBody">${html}<div class="errorline" role="alert"></div><div class="dialogStatus" role="status" aria-label="Pencere işlem durumu" aria-live="polite" aria-atomic="true"></div></div>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
async function api(url, data = undefined) {
  const upload = data instanceof FormData;
  const res = await fetch('/api/' + url, {
    method: data === undefined ? 'GET' : 'POST',
    ...(url === 'session' ? { signal: AbortSignal.timeout(90000), cache: 'no-store' } : {}),
    headers: {
      'X-Studio': '1',
      ...(!upload && data !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: upload ? data : JSON.stringify(data),
  });
  const info = await res.json().catch(() => undefined);
  // A static-only deployment may return index.html or 404 for /api/session.
  // Never submit credentials to that host or redirect a local installation.
  if (url === 'session' && location.origin === 'https://dataset-studio.turkishtechcommunity.com'
    && (res.status === 404 || (res.ok && !info && res.headers.get('content-type')?.includes('text/html')))) {
    location.replace('https://dataset-studio-ttc.onrender.com/');
    throw Error('Ekip çalışma alanına yönlendiriliyorsun.');
  }
  if (!res.ok) {
    if (res.status === 401 && url !== 'session' && !url.startsWith('auth')) location.reload();
    throw Error(
      typeof info?.detail === 'string' ? info.detail : 'Alanları ve yüklediğiniz dosyayı kontrol edin.',
    );
  }
  // A successful void RPC is serialized as JSON null; malformed JSON is not success.
  if (url !== 'session' && (info === null || res.status === 204)) return {};
  if (!info || (url === 'session' && typeof info.initial !== 'boolean')) {
    throw Error('Uygulama sunucusundan geçerli yanıt alınamadı.');
  }
  return info;
}
async function perform(fn, onError) {
  if (waiting) return;
  waiting = true;
  document.body.classList.add('working');
  const errorRegion = () => $('.errorline', modal.open ? modal : shell);
  errorRegion()?.replaceChildren();
  let progress, failed = false;
  const loading = setTimeout(() => {
    progress = statusRegion();
    clearTimeout(progress.hideTimer);
    progress.classList.remove('show', 'error');
    progress.textContent = 'İşleniyor…';
  }, 250);
  try {
    await fn();
  } catch (err) {
    failed = true;
    if (onError) return onError(err);
    const alert = errorRegion();
    if (alert) alert.textContent = err.message;
    else notice(err.message, true);
  } finally {
    clearTimeout(loading);
    if (progress?.textContent === 'İşleniyor…') {
      progress.textContent = '';
      if (!failed && !statusRegion().textContent) notice('İşlem tamamlandı.');
    }
    waiting = false;
    document.body.classList.remove('working');
  }
}
