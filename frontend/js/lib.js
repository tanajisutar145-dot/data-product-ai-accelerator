// Shared helpers: API, escaping, toasts, modals, small UI builders.
export const S = { token: localStorage.getItem('pf_token') || '', me: null, user: null };

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

export async function api(path, { method = 'GET', body, raw, form } = {}) {
  const opt = { method, headers: {} };
  if (S.token) opt.headers.Authorization = 'Bearer ' + S.token;
  if (form) opt.body = form;
  else if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  const r = await fetch('/api' + path, opt);
  if (r.status === 401 && !path.startsWith('/auth')) { S.token = ''; localStorage.removeItem('pf_token'); location.hash = '#/login'; throw new Error('Please sign in.'); }
  if (!r.ok) {
    let d = r.statusText;
    try { d = (await r.json()).detail || d; } catch (e) { /* ignore */ }
    throw new Error(typeof d === 'string' ? d : JSON.stringify(d));
  }
  if (raw) return r;
  return r.json();
}

export function toast(msg, kind = '') {
  const t = document.createElement('div');
  t.className = 'toast ' + kind;
  t.textContent = msg;
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), kind === 'err' ? 9000 : 4500);
}

// Run an async action; show errors as toasts.
export async function act(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(okMsg); return r; } catch (e) { toast(e.message, 'err'); return undefined; }
}

export function modal({ title, body, buttons = [{ label: 'Close', value: null }], wide = false, xl = false, onMount, beforeClose }) {
  return new Promise(resolve => {
    const ov = document.createElement('div');
    ov.className = 'overlay';
    ov.innerHTML = `<div class="modal ${xl ? 'xl' : wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><h3>${esc(title)}</h3><div class="mb">${body}</div><div class="mf">${buttons.map((b, i) => `<button class="btn ${b.primary ? 'p' : ''} ${b.danger ? 'd' : ''}" data-i="${i}">${esc(b.label)}</button>`).join('')}</div></div>`;
    let closing = false;
    const done = async v => {
      if (closing) return;
      closing = true;
      if (beforeClose && !(await beforeClose(v))) { closing = false; return; }
      ov.remove(); document.removeEventListener('keydown', key); resolve(v);
    };
    const key = e => { if (e.key === 'Escape' && [...document.querySelectorAll('.overlay')].pop() === ov) { e.stopImmediatePropagation(); done(null); } };
    document.addEventListener('keydown', key);
    ov.addEventListener('mousedown', e => { if (e.target === ov) done(null); });
    ov.querySelectorAll('.mf button').forEach(b => b.addEventListener('click', () => {
      const btn = buttons[+b.dataset.i];
      if (btn.collect) { const v = btn.collect(ov); if (v === undefined) return; done(v); } else done(btn.value);
    }));
    document.body.appendChild(ov);
    if (onMount) onMount(ov);
    const f = ov.querySelector('input,select,textarea,button.p');
    if (f) f.focus();
  });
}

export const confirmBox = (title, text, label = 'Confirm', danger = false) =>
  modal({ title, body: `<p>${text}</p>`, buttons: [{ label: 'Cancel', value: false }, { label, value: true, primary: !danger, danger }] });

export async function ask(title, label, { value = '', required = true, textarea = false, placeholder = '', okLabel = 'OK', help = '', wide = false, rows = 4 } = {}) {
  const r = await modal({
    wide, title, body: `<label class="f"><span>${esc(label)}</span>${textarea ? `<textarea rows="${rows}" id="askv" style="width:100%;${wide ? 'min-height:55vh;font-family:inherit;line-height:1.5' : ''}" placeholder="${esc(placeholder)}">${esc(value)}</textarea>` : `<input id="askv" value="${esc(value)}" placeholder="${esc(placeholder)}">`}</label>${help ? `<div class="muted small">${help}</div>` : ''}`,
    buttons: [{ label: 'Cancel', value: null }, { label: okLabel, primary: true, collect: o => { const v = $('#askv', o).value.trim(); if (required && !v) { $('#askv', o).focus(); return undefined; } return { v }; } }],
  });
  return r ? r.v : null;
}

// ------------------------------------------------------------------ formatters
export function ago(iso) {
  if (!iso) return '';
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + 'm ago';
  if (s < 86400) return Math.floor(s / 3600) + 'h ago';
  if (s < 86400 * 14) return Math.floor(s / 86400) + 'd ago';
  return iso.slice(0, 10);
}
export const when = iso => (iso || '').replace('T', ' ').replace('Z', '');
export const LABEL = { draft: 'Draft', edited: 'Edited', in_review: 'In review', approved: 'Approved', locked: 'Locked', stale: 'Stale', ready: 'Ready', 'locked_stage': 'Locked' };
export const pill = (cls, text) => `<span class="pill ${esc(String(cls).replace(' ', '-'))}">${esc(text ?? LABEL[cls] ?? cls)}</span>`;
export const stateChip = st => pill(st, LABEL[st] || st);
export const seg = states => `<span class="seg" title="Stage progress 0-7">${states.map(s => `<i class="${s === 'ready' ? '' : s}"></i>`).join('')}</span>`;
const COLORS = ['#1F3A5F', '#6B5BA8', '#0E8F8A', '#C8473F', '#3C9D5D', '#E8833A'];
export function avatar(name) {
  const n = name || '?';
  const c = COLORS[[...n].reduce((a, ch) => a + ch.charCodeAt(0), 0) % COLORS.length];
  return `<span class="av" style="background:${c}" title="${esc(n)}">${esc(n.slice(0, 2).toUpperCase())}</span>`;
}
export const cls = c => `<span class="cls ${esc(c)}">${esc(c === 'none' ? 'none' : c)}</span>`;
export const scoreBar = n => `<span class="bar" title="${n}%"><i style="width:${Math.min(100, n)}%"></i></span> <span class="small muted">${n}</span>`;
export const isEditor = () => S.user && ['admin', 'architect', 'demo'].includes(S.user.role);
export const roleIs = (...r) => S.user && (S.user.role === 'demo' || r.includes(S.user.role));

export function download(url, filename) {
  return fetch('/api' + url, { headers: { Authorization: 'Bearer ' + S.token } }).then(async r => {
    if (!r.ok) throw new Error((await r.json()).detail || 'Export failed');
    const cd = r.headers.get('content-disposition') || '';
    const m = /filename="([^"]+)"/.exec(cd);
    const blob = await r.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename || (m ? m[1] : 'export');
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });
}

export function popMenu(anchor, items) {
  document.querySelectorAll('.menu').forEach(m => m.remove());
  const m = document.createElement('div');
  m.className = 'menu';
  const r = anchor.getBoundingClientRect();
  m.style.top = r.bottom + 4 + 'px';
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - 210)) + 'px';
  m.style.position = 'fixed';
  m.innerHTML = items.map((i, n) => (i.on === undefined ? `<div data-n="${n}">${esc(i.label)}</div>`
    : `<div data-n="${n}" class="tg-row" role="switch" aria-checked="${i.on}"><span>${esc(i.label)}</span><span class="tg ${i.on ? 'on' : ''}"><b>${i.on ? 'ON' : 'OFF'}</b><i></i></span></div>`)).join('');
  m.addEventListener('click', e => { const d = e.target.closest('[data-n]'); if (d) { m.remove(); items[+d.dataset.n].run(); } });
  document.body.appendChild(m);
  if (m.getBoundingClientRect().bottom > innerHeight - 8) m.style.top = Math.max(8, r.top - m.offsetHeight - 4) + 'px';
  setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }), 0);
}

// Light syntax colouring for SQL / YAML / DBML text.
export function highlight(text) {
  return esc(text)
    .replace(/(--.*|#.*)$/gm, '<span class="cm">$1</span>')
    .replace(/\b(CREATE|TABLE|ALTER|ADD|COLUMN|DROP|PRIMARY|KEY|NOT|NULL|USING|DELTA|COMMENT|SET|TAGS|CONSTRAINT|Table|Ref|apiVersion|kind|schema|properties|name|version|status|id)\b/g, '<span class="kw">$1</span>');
}

export const codeBlock = (text, hl = true) => `<pre class="code">${hl ? highlight(text) : esc(text)}</pre>`;

// Debounce helper
export const debounce = (fn, ms = 250) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

// Shown while files are generated: covers the page (no second click) and says what is being worked on.
// The steps are a guide to what happens, not live progress, so the last one stays until the work ends.
export const WORK_STEPS = {
  intake: ['Reading your documents', 'Picking out requirements', 'Checking for gaps'],
  sources: ['Reading table and column details', 'Tagging sensitive data', 'Matching your entities to source tables', 'Finding relationships between tables'],
  model: ['Designing entities', 'Setting keys and history', 'Drawing relationships'],
  quality: ['Choosing quality rules', 'Setting severity and thresholds', 'Writing the rule files'],
  contract: ['Listing fields', 'Adding quality and access terms', 'Writing the data contract'],
  build: ['Writing table scripts', 'Writing data pipelines', 'Adding quality checks'],
  publish: ['Collecting approved files', 'Preparing the release pack'],
  bundle: ['Writing the bundle files', 'Waiting for Databricks'],
};

export async function working(title, stage, fn) {
  const steps = WORK_STEPS[stage] || ['Generating files'], from = Date.now(), busy = document.createElement('div');
  busy.className = 'overlay';
  busy.innerHTML = `<div class="busy" role="status" aria-live="polite"><i class="spin"></i><div><b>ProductForge AI Agent is working...</b><div class="small muted">${esc(title)} <span></span></div><div class="busy-step">${esc(steps[0])}...</div></div></div>`;
  document.body.appendChild(busy);
  const tick = setInterval(() => {
    const sec = Math.round((Date.now() - from) / 1000);
    busy.querySelector('span').textContent = `- ${sec}s`;
    busy.querySelector('.busy-step').textContent = `${steps[Math.min(steps.length - 1, Math.floor(sec / 3))]}...`;
  }, 1000);
  try { return await fn(); } finally { clearInterval(tick); busy.remove(); }
}
