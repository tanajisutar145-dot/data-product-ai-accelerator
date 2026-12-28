// App shell: router, navigation, command palette, shortcuts, theme.
import { openChat } from './chat.js';
import { demoAvailable, demoOn, setDemo } from './demo.js';
import { S, api, esc, $, $$, toast, modal, popMenu, avatar, ago, act, confirmBox } from './lib.js';

const ROUTES = [
  [/^\/login$/, () => import('./screens/login.js')],
  [/^\/$/, () => import('./screens/home.js')],
  [/^\/portfolio$/, () => import('./screens/portfolio.js')],
  [/^\/portfolio\/(\d+)$/, () => import('./screens/portfolio-item.js')],
  [/^\/(?:library|catalog|templates)(?:\/templates|\/domains)?$/, () => import('./screens/library.js')],
  [/^\/inbox$/, () => import('./screens/inbox.js')],
  [/^\/audit$/, () => import('./screens/admin.js')],
  [/^\/admin(?:\/(\w+))?$/, () => import('./screens/admin.js')],
  [/^\/help(?:\/([\w-]+))?$/, () => import('./screens/help.js')],
  [/^\/products\/(\d+)$/, () => import('./screens/overview.js')],
  [/^\/products\/(\d+)\/(intake|sources|model|quality|contract|build|publish)$/, () => import('./screens/stage.js')],
  [/^\/products\/(\d+)\/diff$/, () => import('./screens/diff.js')],
  [/^\/products\/(\d+)\/pack$/, () => import('./screens/pack.js')],
];

const app = $('#app');
let shellReady = false;
export const ctx = { main: null, crumb: () => {}, nav: () => {}, go: h => { location.hash = h; }, reload: () => route(), params: [], query: {} };

function parse() {
  const h = location.hash.replace(/^#/, '') || '/';
  const [path, qs] = h.split('?');
  const query = Object.fromEntries(new URLSearchParams(qs || ''));
  return { path, query };
}

async function boot() {
  applyPrefs();
  if (!S.token) { if (!location.hash.startsWith('#/login')) location.hash = '#/login'; return route(); }
  try {
    S.me = await api('/me'); S.user = S.me.user;
  } catch (e) { S.token = ''; localStorage.removeItem('pf_token'); location.hash = '#/login'; }
  route();
}

function applyPrefs() {
  document.body.classList.toggle('dark', localStorage.pf_theme === 'dark');
  document.documentElement.style.setProperty('--row', { compact: '28px', default: '36px', comfortable: '44px' }[localStorage.pf_density || 'default']);
}

export async function route() {
  const { path, query } = parse();
  if (!S.token && path !== '/login') { location.hash = '#/login'; return; }
  if (S.token && !S.user) { try { S.me = await api('/me'); S.user = S.me.user; } catch (e) { return; } }
  const hit = ROUTES.map(([re, load]) => [re.exec(path), load]).find(([m]) => m);
  if (path === '/login') { shellReady = false; app.innerHTML = '<div id="loginroot" style="overflow:auto;flex:1"></div>'; ctx.main = $('#loginroot'); (await import('./screens/login.js')).default(ctx); return; }
  if (!shellReady) buildShell();
  ctx.params = hit ? hit[0].slice(1) : [];
  ctx.query = query;
  ctx.path = path;
  const main = $('#main');
  ctx.main = main;
  main.innerHTML = '<div class="empty muted">Loading...</div>';
  ctx.crumb([]);
  markNav(path);
  const open = /^\/products\/(\d+)\/open$/.exec(path);
  if (open) {
    const p = (await api('/products')).find(x => x.id === +open[1]);
    const done = s => s.status === 'approved' || (s.status === 'locked' && !!s.approved_version);
    const step = p && (p.stages.find(s => !done(s)) || p.stages[p.stages.length - 1]);
    location.replace(`#/products/${open[1]}${step ? '/' + step.stage : ''}`);      // replace, so Back does not bounce
    return;
  }
  if (!hit) { main.innerHTML = '<div class="empty"><h3>Page not found</h3><a href="#/">Go to products</a></div>'; return; }
  try {
    const mod = await hit[1]();
    main.scrollTop = 0;
    await mod.default(ctx);
  } catch (e) {
    console.error(e);
    main.innerHTML = `<div class="banner err"><b>Something went wrong.</b> ${esc(e.message)}</div><a href="#/">Back to products</a>`;
  }
  refreshCounts();
}

function buildShell() {
  shellReady = true;
  const collapsed = localStorage.pf_nav === '1';
  app.innerHTML = `
  <div class="top">
    <div class="tagline"><b>AI Data Product Accelerator</b><span>From requirement to release, with your approval at every step</span></div>
    <span class="sp"></span>
    ${S.me.session ? '<span class="demo-on" role="status" title="Changes are temporary. Nothing is sent to Databricks or GitHub.">&#9679; Demo mode is on</span>' : ''}
    <button class="chipbtn ask" id="bAsk" title="Ask Forge AI about this workspace">&#10022; Ask Forge AI</button>
    <button class="chipbtn" id="bNotif" title="Notifications">Notifications<span class="badge hide" id="nbadge">0</span></button>
    <button class="chipbtn" id="bUser" title="Account and preferences">${avatar(S.user.display_name)} ${esc(S.user.display_name)} &#9662;</button>
  </div>
  <div class="body">
    <nav class="side ${collapsed ? 'collapsed' : ''}" id="side" aria-label="Main navigation"></nav>
    <main id="main" tabindex="-1"></main>
  </div>
  <div class="status" id="statusbar"></div>
  <div class="drawer" id="drawer" aria-live="polite"></div>`;
  $('#bAsk').onclick = () => openChat(ctx);
  $('#bNotif').onclick = showNotifs;
  $('#bUser').onclick = e => popMenu(e.currentTarget, [
    { label: `Signed in as ${S.user.username} (${S.user.role})`, run() {} },
    { label: document.body.classList.contains('dark') ? 'Switch to light theme' : 'Switch to dark theme', run: toggleTheme },
    { label: 'Density: ' + (localStorage.pf_density || 'default') + ' (change)', run: cycleDensity },
    { label: 'Collapse / expand navigation', run: toggleNav },
    { label: 'Recent jobs', run: showJobs },
    { label: 'Keyboard shortcuts', run: showShortcuts },
    { label: 'Sign out', run: signOut },
  ]);
  ctx.crumb = parts => { /* set per screen via setCrumb */ };
  renderNav();
  renderStatus();
}

// Demo control: every demo switch in one popup, opened from the side menu
function demoControl(anchor) {
  const restart = () => { sessionStorage.clear(); location.hash = '#/portfolio'; location.reload(); };
  const save = () => act(() => api('/demo/save', { method: 'POST' }), 'Demo state saved');
  const items = [{ label: 'Demo mode', on: !!S.me.session, run: async () => {
    const on = !S.me.session;
    if (on && !S.me.demo_saved) {
      if (!(await confirmBox('Save the demo state first?', 'There is no saved demo state yet. Save the data as it is now and turn demo mode on?', 'Save and turn on'))) return;
      if (!(await save())) return;
    }
    if (await act(() => api('/demo/mode', { method: 'POST', body: { on } }), on ? 'Demo mode on' : 'Demo mode off')) restart();
  } }];
  if (demoAvailable()) items.push({ label: 'Guide me', on: demoOn(), run: () => { setDemo(!demoOn()); location.reload(); } });
  if (S.me.session) items.push({ label: 'Reset demo', run: async () => {
    if (!(await confirmBox('Reset the demo?', 'Everything goes back to the saved demo state. Changes made in this session are dropped.', 'Reset'))) return;
    if (await act(() => api('/demo/reset', { method: 'POST' }), 'Demo reset')) restart();
  } });
  else items.push({ label: S.me.demo_saved ? `Save as demo state (saved ${S.me.demo_saved})` : 'Save as demo state', run: async () => {
    if (!(await confirmBox('Save as demo state?', 'The data as it is now becomes the starting state for demos. The previous demo state is kept under a dated name.', 'Save'))) return;
    const r = await save();
    if (r) S.me.demo_saved = r.saved;
  } });
  popMenu(anchor, items);
}

export function setCrumb(parts) {
  const el = $('#crumb');
  if (el) el.innerHTML = parts.map((p, i) => (p.href && i < parts.length - 1) ? `<a href="${p.href}">${esc(p.label)}</a>` : (i === parts.length - 1 ? `<b>${esc(p.label)}</b>` : esc(p.label))).join(' &rsaquo; ');
}
ctx.crumb = setCrumb;

async function renderNav() {
  const side = $('#side');
  if (!side) return;
  let prods = [], counts = { reviews: 0, questions: 0 };
  try { prods = await api('/products'); const ib = await api('/inbox'); counts = { n: ib.reviews.length + ib.questions.length + ib.stale.length }; } catch (e) { /* ignore */ }
  // line icons, all drawn on the same 24px grid so they match in size and weight
  const icon = d => `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const ICONS = {
    catalog: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    builder: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    approvals: '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.8 2.8L16.5 9.5"/>',
    library: '<path d="M5 4h13v16H6.5A2.5 2.5 0 0 1 4 17.5V5a1 1 0 0 1 1-1z"/><path d="M4 17.5A2.5 2.5 0 0 1 6.5 15H18"/>',
    admin: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.3a2.6 2.6 0 0 1 5 .9c0 1.8-2.5 2.2-2.5 3.8M12 17.2v.1"/>',
    pin: '<path d="M12 4l2.4 5 5.6.7-4.1 3.8 1.1 5.5-5-2.8-5 2.8 1.1-5.5L4 9.7 9.6 9z"/>',
  };
  const link = ([h, l, ic, c]) => `<a href="${h}" data-h="${h}" title="${esc(l)}"><span class="ic">${icon(ICONS[ic])}</span><span class="lbl">${esc(l)}</span>${c !== undefined && c !== '' ? `<span class="cnt" ${l === 'Approvals' ? 'style="background:var(--orange);color:#fff"' : ''}>${c}</span>` : ''}</a>`;
  const groups = [
    ['Studio', [['#/portfolio', 'Product Catalog', 'catalog'], ['#/', 'Product Builder', 'builder', prods.length], ['#/inbox', 'Approvals', 'approvals', counts.n || '']]],
    ['Library', [['#/library', 'Asset library', 'library']]],
  ];
  const setup = [['#/admin', 'Admin', 'admin'], ['#/help', 'Help & UI guide', 'help']]
    .filter(i => !(i[0] === '#/admin' && !['admin', 'approver', 'demo'].includes(S.user.role)));
  const pinned = prods.filter(p => p.pinned);
  const brand = `<div class="brand" id="logo" title="Home"><img class="mark-img" src="/static/img/productforge-icon.svg" alt=""><span class="lbl">ProductForge</span>${S.me.demo ? '<span class="env lbl">DEMO</span>' : ''}</div>
    <button class="wsbtn" id="wsw" title="Workspace"><span class="lbl">${esc(S.me.workspace.name)}</span><span>&#8645;</span></button>`;
  side.innerHTML = brand + groups.map(([h, list]) => `<div class="h">${h}</div>${list.map(link).join('')}`).join('')
    + (pinned.length ? '<div class="h">Pinned</div>' + pinned.map(p => link([`#/products/${p.id}/open`, p.name, 'pin'])).join('') : '')
    + `<div class="bottom">${setup.map(link).join('')}${['admin', 'demo'].includes(S.user.role) ? `<a href="#" id="navDemo" data-h="#demo-control" title="Demo control"><span class="ic">${icon('<path d="M7 5l12 7-12 7z"/>')}</span><span class="lbl">Demo control</span>${S.me.session ? '<span class="cnt" style="background:#F2B84B;color:#2B2100">ON</span>' : ''}</a>` : ''}<div class="foot">Role: ${esc(S.user.role)}<br>v${esc(S.me.version)}</div></div>`;
  $('#logo').onclick = () => ctx.go('#/');
  if ($('#navDemo')) $('#navDemo').onclick = e => { e.preventDefault(); demoControl(e.currentTarget); };
  $('#wsw').onclick = e => popMenu(e.currentTarget, [{ label: `Workspace: ${S.me.workspace.name}`, run() {} }, { label: `Client: ${S.me.workspace.client}`, run() {} }]);
  markNav(parse().path);
}

function markNav(path) {
  path = path.replace(/^\/(catalog|templates)/, '/library').replace(/^\/audit/, '/admin');
  $$('#side a').forEach(a => {
    const h = a.dataset.h.slice(1);
    a.classList.toggle('on', h === '/' ? path === '/' || path.startsWith('/products') && !$$('#side a').some(x => x !== a && x.dataset.h.slice(1) === path.split('/').slice(0, 3).join('/')) : path.startsWith(h));
  });
}

async function refreshCounts() {
  if (!shellReady) return;
  renderNav();
  try {
    const n = await api('/notifications');
    const b = $('#nbadge');
    if (b) { b.textContent = n.length; b.classList.toggle('hide', !n.length); }
  } catch (e) { /* ignore */ }
}

async function renderStatus() {
  let conns = [];
  try { conns = await api('/connections'); } catch (e) { /* ignore */ }
  const t = conns.find(c => c.role === 'target') || conns.find(c => c.role === 'any');
  $('#statusbar').innerHTML = `<span><span class="dot"></span>${t ? 'Target: ' + esc(t.name) : 'No target connection'}</span><span>${conns.filter(c => c.role !== 'target').length} source connection(s), read-only</span>${S.me.session ? '' : `<span>AI: ${esc(S.me.ai.mode)}${S.me.ai.metadata_only ? ' &middot; metadata only' : ''}</span>`}<span class="sp"></span><span>ProductForge v${esc(S.me.version)}</span>`;
}

// ------------------------------------------------------------------ drawers, prefs
function drawer(html) { const d = $('#drawer'); d.style.display = ''; d.style.flexDirection = ''; d.innerHTML = html; d.classList.add('open'); }
export function closeDrawer() { $('#drawer')?.classList.remove('open'); }
async function showJobs() {
  const j = await act(() => api('/jobs'));
  drawer(`<div class="row"><h2 style="margin:0">Recent jobs</h2><span class="sp"></span><a id="dc">Close</a></div><div class="tl" style="margin-top:10px">${(j || []).map(x => `<div>${esc(x.object_ref)}<small>${esc(x.actor)} &middot; ${ago(x.at)}</small></div>`).join('') || '<p class="muted">No jobs yet. AI drafts and profile runs appear here.</p>'}</div><p class="muted small">All jobs in this build run to completion before the page updates.</p>`);
  $('#dc').onclick = closeDrawer;
}
async function showNotifs() {
  const n = await act(() => api('/notifications'));
  const txt = x => ({ 'question.assign': 'A question was assigned', 'stage.stale': 'A stage became stale', 'questions.raised': 'The AI asked new questions' }[x.action] || (x.action.endsWith('.submit') ? 'Submitted for review: ' + x.action.split('.')[0] : x.action));
  drawer(`<div class="row"><h2 style="margin:0">Notifications</h2><span class="sp"></span><a id="dc">Close</a></div><div class="tl" style="margin-top:10px">${(n || []).map(x => `<div><a href="#/products/${x.product_id || ''}" onclick="document.getElementById('drawer').classList.remove('open')">${esc(txt(x))}</a><small>${esc(x.actor)} &middot; ${ago(x.at)}</small></div>`).join('') || '<p class="muted">Nothing new.</p>'}</div>`);
  $('#dc').onclick = closeDrawer;
}
function toggleTheme() { localStorage.pf_theme = document.body.classList.contains('dark') ? 'light' : 'dark'; applyPrefs(); }
function cycleDensity() { const o = ['compact', 'default', 'comfortable']; localStorage.pf_density = o[(o.indexOf(localStorage.pf_density || 'default') + 1) % 3]; applyPrefs(); toast('Density: ' + localStorage.pf_density); }
function toggleNav() { const s = $('#side'); s.classList.toggle('collapsed'); localStorage.pf_nav = s.classList.contains('collapsed') ? '1' : '0'; }
async function signOut() { try { await api('/auth/logout', { method: 'POST' }); } catch (e) { /* ignore */ } S.token = ''; S.user = null; localStorage.removeItem('pf_token'); shellReady = false; location.hash = '#/login'; }

export function showShortcuts() {
  modal({
    title: 'Keyboard shortcuts', body: `<table class="tbl"><tbody>
    ${[['Ctrl K', 'Command palette: search and run commands'], ['F1 or ?', 'Open Help and UI guide'], ['g then h', 'Go to Product Builder'], ['g then p', 'Go to Product Catalog'], ['g then i', 'Go to Approvals'], ['g then c', 'Go to Asset library'], ['g then t', 'Go to Asset library: Templates'],
      ['Esc', 'Close dialog, drawer or palette'], ['Ctrl Enter', 'Send copilot message / submit dialog'], ['Alt 1 to 8', 'Jump to stage 1 to 8 of the open product']].map(([k, d]) => `<tr><td style="width:130px"><span class="kbd l">${k}</span></td><td>${d}</td></tr>`).join('')}</tbody></table>`, buttons: [{ label: 'Close', value: null, primary: true }],
  });
}

// ------------------------------------------------------------------ command palette
let palOpen = false;
async function openPalette() {
  if (palOpen) return;
  palOpen = true;
  const base = [
    { l: 'Go to Product Builder', s: 'g h', run: () => ctx.go('#/') }, { l: 'Go to Product Catalog', s: 'g p', run: () => ctx.go('#/portfolio') }, { l: 'Go to Approvals', s: 'g i', run: () => ctx.go('#/inbox') }, { l: 'Go to Asset library', s: 'g c', run: () => ctx.go('#/catalog') },
    { l: 'Go to Asset library', s: 'g t', run: () => ctx.go('#/library') }, { l: 'Go to Template packs', s: '', run: () => ctx.go('#/library/templates') }, { l: 'Open Help and UI guide', s: 'F1', run: () => ctx.go('#/help') }, { l: 'Keyboard shortcuts', s: '?', run: showShortcuts },
    { l: 'Toggle dark theme', s: '', run: toggleTheme }, { l: 'Change density', s: '', run: cycleDensity }, { l: 'Collapse / expand navigation', s: '', run: toggleNav },
  ];
  if (['admin', 'architect', 'demo'].includes(S.user.role)) base.unshift({ l: 'New data product', s: 'Command', run: () => { ctx.go('#/'); setTimeout(() => window.dispatchEvent(new Event('pf-new-product')), 250); } });
  const ov = document.createElement('div');
  ov.className = 'overlay';
  ov.innerHTML = '<div class="pal"><input id="pin" placeholder="Type a command or search products, assets, questions..." aria-label="Command palette"><ul id="plist"></ul></div>';
  document.body.appendChild(ov);
  const inp = $('#pin', ov), list = $('#plist', ov);
  let items = [], idx = 0;
  const draw = () => { list.innerHTML = items.map((i, n) => `<li class="${n === idx ? 'on' : ''}" data-n="${n}"><span>${esc(i.l)}</span><small>${esc(i.s || '')}</small></li>`).join('') || '<li><small>No matches</small></li>'; };
  const close = () => { ov.remove(); palOpen = false; };
  const refresh = async () => {
    const t = inp.value.trim().toLowerCase();
    items = base.filter(b => !t || b.l.toLowerCase().includes(t));
    if (t.length >= 2) { try { (await api('/search?q=' + encodeURIComponent(t))).forEach(r => items.push({ l: r.label, s: r.type, run: () => ctx.go(r.link) })); } catch (e) { /* ignore */ } }
    idx = 0; draw();
  };
  inp.oninput = refresh;
  inp.onkeydown = e => {
    if (e.key === 'ArrowDown') { idx = Math.min(items.length - 1, idx + 1); draw(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { idx = Math.max(0, idx - 1); draw(); e.preventDefault(); }
    else if (e.key === 'Enter' && items[idx]) { const r = items[idx].run; close(); r(); }
    else if (e.key === 'Escape') close();
  };
  list.onclick = e => { const li = e.target.closest('li[data-n]'); if (li) { const r = items[+li.dataset.n].run; close(); r(); } };
  ov.onmousedown = e => { if (e.target === ov) close(); };
  refresh(); inp.focus();
}

// ------------------------------------------------------------------ keyboard
let gPending = false;
document.addEventListener('keydown', e => {
  const tag = (e.target.tagName || '').toLowerCase();
  const typing = ['input', 'textarea', 'select'].includes(tag) || e.target.isContentEditable;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (S.user) openPalette(); return; }
  if (e.key === 'F1') { e.preventDefault(); ctx.go('#/help'); return; }
  if (typing || !S.user) return;
  if (e.key === '?') { showShortcuts(); return; }
  if (e.altKey && /^[1-8]$/.test(e.key)) {
    const m = /^\/products\/(\d+)/.exec(parse().path);
    if (m) ctx.go(`#/products/${m[1]}/${['intake', 'sources', 'model', 'quality', 'contract', 'build', 'publish'][+e.key - 1]}`);
    return;
  }
  if (gPending) {
    gPending = false;
    const t = { h: '#/', p: '#/portfolio', i: '#/inbox', c: '#/library', t: '#/library/templates' }[e.key];
    if (t) ctx.go(t);
    return;
  }
  if (e.key === 'g') { gPending = true; setTimeout(() => { gPending = false; }, 1200); }
});

window.addEventListener('hashchange', route);
boot();
