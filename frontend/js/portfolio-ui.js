// Shared by the Product Catalog and the product page: health badge, lifecycle strip, and the actions on a data product.
import { api, esc, act, pill, ask, confirmBox, modal, popMenu, download, S } from './lib.js';

const HEALTH = { healthy: ['ok', 'Healthy'], watch: ['in_review', 'Watch'], risk: ['failed', 'At risk'] };
const can = (...r) => S.user && (S.user.role === 'demo' || r.includes(S.user.role));

export const healthPill = h => h ? `<span title="${esc(h.reasons.length ? h.reasons.join('. ') : 'Everything checked is fine.')}">${pill(HEALTH[h.level][0], HEALTH[h.level][1])}</span>` : '';
export const lifeStrip = life => `<span class="lc">${life.map(s => `<i class="${esc(s.status)}" title="${esc(s.title)}: ${esc(s.status.replace('_', ' '))}"></i>`).join('')}</span>`;

function field(a, b) {
  const t = v => Array.isArray(v) ? v.join(', ') : (v == null || v === '' ? 'empty' : String(v));
  return `${esc(t(a))} &rarr; ${esc(t(b))}`;
}

function diffList(title, rows) {
  return `<h3 style="margin:14px 0 4px">${title} <span class="muted small">${rows.length}</span></h3>${rows.length ? `<div class="mono small" style="max-height:200px;overflow:auto">${rows.map(r => `<div style="color:${r.kind === 'added' ? 'var(--green)' : r.kind === 'removed' ? 'var(--red)' : 'inherit'}">${esc(r.text)}</div>`).join('')}</div>` : '<div class="muted small">No change.</div>'}`;
}

export async function openCompare(pid) {
  const d = await api('/portfolio/' + pid);
  const rs = d.releases;
  if (rs.length < 2) { await modal({ title: 'Compare releases', body: '<p>There is only one release so far. Publish a second version to compare.</p>', buttons: [{ label: 'Close', value: true }] }); return; }
  const opt = sel => rs.map(r => `<option value="${r.release_no}" ${r.release_no === sel ? 'selected' : ''}>Release ${r.release_no}${r.state === 'published' ? ' (live)' : ''}</option>`).join('');
  await modal({
    title: `Compare releases of ${d.listing.name || d.product.name}`, xl: true, buttons: [{ label: 'Close', value: true }],
    body: `<div class="row wrap" style="gap:10px"><label class="small">From <select id="cA">${opt(rs[1].release_no)}</select></label><label class="small">To <select id="cB">${opt(rs[0].release_no)}</select></label><button class="btn p" id="cGo">Compare</button></div><div id="cOut" style="margin-top:8px"></div>`,
    onMount: o => {
      const run = async () => {
        const a = o.querySelector('#cA').value, b = o.querySelector('#cB').value;
        const r = await act(() => api(`/products/${pid}/releases/compare?a=${a}&b=${b}`));
        if (!r) return;
        o.querySelector('#cOut').innerHTML = `<table class="tbl"><thead><tr><th>Stage</th><th>Release ${r.a}</th><th>Release ${r.b}</th></tr></thead><tbody>${r.versions.map(v => `<tr><td>${esc(v.stage)}</td><td>${v.a ? 'v' + v.a : '-'}</td><td>${v.b ? 'v' + v.b : '-'}</td></tr>`).join('')}</tbody></table>`
          + diffList('Data model', r.model) + diffList('Quality rules', r.rules)
          + `<h3 style="margin:14px 0 4px">Listing <span class="muted small">${r.listing.length}</span></h3>${r.listing.length ? r.listing.map(l => `<div class="small"><b>${esc(l.field)}</b>: ${field(l.a, l.b)}</div>`).join('') : '<div class="muted small">No change.</div>'}`;
      };
      o.querySelector('#cGo').onclick = run;
      run();
    },
  });
}

async function retire(p, reload) {
  if (await confirmBox('Retire this release?', 'It stays in Product Catalog as retired, with its history. The deployed tables are not touched.', 'Retire', true) && await act(() => api(`/products/${p.id}/release/retire`, { method: 'POST' }), 'Release retired')) reload();
}

export function productMenu(anchor, p, reload, onPage = false, extra = []) {
  const live = p.state === 'Published' || p.state === 'Updating', released = live || p.state === 'Retired', items = [];
  if (!onPage && (released || p.release_no)) items.push({ label: 'Open product page', run: () => { location.hash = '#/portfolio/' + p.id; } });
  items.push({ label: 'Open in Product Builder', run: () => { location.hash = '#/products/' + p.id; } });
  if (live && can('admin', 'architect')) items.push({ label: 'Edit listing (new version)', run: async () => { if (await act(() => api(`/products/${p.id}/release/edit-listing`, { method: 'POST' }), 'New listing version started')) location.hash = `#/products/${p.id}/publish`; } });
  if (p.release_no > 1 || onPage) items.push({ label: 'Compare releases', run: () => openCompare(p.id) });
  if (released) items.push({ label: 'Download package (ZIP)', run: () => download(`/products/${p.id}/export?stage=publish&format=zip`) });
  if (can('admin', 'architect')) items.push({ label: 'Clone as a new product', run: async () => { const n = await ask('Clone as a new product', 'Name of the new product', { okLabel: 'Clone', help: 'Copies the requirements, sources, data model and quality rules as drafts. Every stage is approved again.' }); if (n) { const r = await act(() => api(`/products/${p.id}/clone`, { method: 'POST', body: { name: n } }), 'Cloned'); if (r) location.hash = '#/products/' + r.id; } } });
  if (live && can('approver', 'admin')) items.push({ label: 'Retire', run: () => retire(p, reload) });
  if (p.state === 'Retired' && can('approver', 'admin')) items.push({ label: 'Reinstate', run: async () => { if (await act(() => api(`/products/${p.id}/release/reinstate`, { method: 'POST' }), 'Release reinstated')) reload(); } });
  popMenu(anchor, [...extra, ...items]);
}
