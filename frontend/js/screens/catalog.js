import { S, api, esc, $, $$, act, toast, pill, isEditor, ago } from '../lib.js';

let type = '', text = '', sel = null;
export default async function render(ctx) {
  if (ctx.query.q) text = ctx.query.q;
  const rows = await api(`/assets?type=${type}&q=${encodeURIComponent(text)}`);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Asset catalog</h1><span class="muted">Shared across all data products in this workspace</span><span class="sp"></span><button class="btn" id="bHelp">? About this page</button>${isEditor() ? '<button class="btn p" id="bRef">Refresh from connections</button>' : ''}</div>
  <div class="card"><div class="tools"><input class="fi" id="q" placeholder="Search tables, columns, templates..." value="${esc(text)}" aria-label="Search assets"><span class="chip ${type === '' ? 'on' : ''}" data-t="">All</span><span class="chip ${type === 'source' ? 'on' : ''}" data-t="source">Sources</span><span class="chip ${type === 'target' ? 'on' : ''}" data-t="target">Target tables</span><span class="chip ${type === 'template' ? 'on' : ''}" data-t="template">Templates</span><span class="sp"></span><span class="muted small">${rows.length} asset(s)</span></div>
  <table class="tbl"><thead><tr><th>Asset</th><th>Type</th><th>Platform</th><th>Rows</th><th>Columns</th><th>Used by</th><th>Refreshed</th></tr></thead><tbody>${rows.map(r => `<tr class="r ${sel === r.id ? 'sel' : ''}" data-id="${r.id}"><td class="bold">${esc(r.name)}</td><td>${pill(r.type === 'target' ? 'extend' : r.type === 'source' ? 'create' : 'neutral', r.type)}</td><td>${esc(r.platform || '')}</td><td>${r.payload.rows !== undefined ? r.payload.rows.toLocaleString() : '-'}</td><td>${r.payload.columns ? r.payload.columns.length : (r.payload.entities || '-')}</td><td>${r.used_by.map(u => `<span class="pill teal">${esc(u)}</span>`).join(' ') || '<span class="muted">-</span>'}</td><td class="muted">${ago(r.refreshed_at)}</td></tr>`).join('') || '<tr><td colspan="7"><div class="empty">No assets match. Admins can add connections, then use Refresh.</div></td></tr>'}</tbody></table></div>`;
  ctx.crumb([{ label: 'Asset catalog' }]);
  $('#q').oninput = e => { text = e.target.value; clearTimeout(window._cq); window._cq = setTimeout(() => ctx.reload(), 300); };
  $$('.chip[data-t]').forEach(c => c.onclick = () => { type = c.dataset.t; ctx.reload(); });
  $('#bHelp').onclick = () => ctx.go('#/help/catalog');
  if ($('#bRef')) $('#bRef').onclick = async () => { const r = await act(() => api('/assets/refresh', { method: 'POST' })); if (r) { toast(`${r.count} assets refreshed`); ctx.reload(); } };
  $$('tr.r').forEach(tr => tr.onclick = () => {
    const r = rows.find(x => x.id === +tr.dataset.id); sel = r.id;
    const d = $('#drawer');
    d.innerHTML = `<div class="row"><h2 style="margin:0">${esc(r.name)}</h2><span class="sp"></span><a id="dc">Close</a></div><p class="muted">${esc(r.type)} &middot; ${esc(r.platform || '')}</p>${r.payload.columns ? `<table class="tbl"><thead><tr><th>Column</th><th>Type</th></tr></thead><tbody>${r.payload.columns.map(c => `<tr><td>${esc(c.name)} ${c.pk ? '<span class="pill teal">pk</span>' : ''}</td><td class="muted">${esc(c.type)}</td></tr>`).join('')}</tbody></table>` : ''}<p class="small muted">Used by: ${r.used_by.join(', ') || 'no product yet'}. Linking is by reference, so a change here flags every product that uses it.</p>`;
    d.classList.add('open'); $('#dc').onclick = () => d.classList.remove('open');
  });
}
