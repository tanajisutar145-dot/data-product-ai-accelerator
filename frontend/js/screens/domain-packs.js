// Asset library > Domain packs: industry material by type. People add to it here; product generation does not read it yet.
import { api, esc, $, $$, act, modal, confirmBox, roleIs, when } from '../lib.js';

const TYPES = [['dq_rules', 'DQ rules'], ['data_model', 'Data model'], ['data_contract', 'Data contract'], ['glossary', 'Glossary'], ['classification', 'Classification']];
let sel = null, type = 'dq_rules';

const slug = v => v.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const save = (name, text) => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1500); };

export default async function render(ctx) {
  const list = await api('/domain-packs');
  const p = list.find(x => x.id === sel) || list[0];
  sel = p?.id;
  const adm = roleIs('admin'), items = p ? p.items.filter(i => i.type === type) : [], label = TYPES.find(t => t[0] === type)[1];
  ctx.main.innerHTML = `<div class="head"><h1>Domain packs</h1><span class="muted">Industry rules, models and contracts to reuse.</span><span class="sp"></span>${adm ? '<button class="btn" id="dNew">+ New domain pack</button>' : ''}</div>
    <div class="row wrap" style="margin-bottom:10px;gap:12px"><label class="small">Domain pack <select id="dSel">${list.map(x => `<option value="${esc(x.id)}" ${x.id === sel ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label></div>
    <div class="banner info">Items are kept here for your team. They are not yet used when a product is generated.</div>
    <div class="tabs" id="dTabs" style="margin-bottom:8px">${TYPES.map(([k, l]) => `<span data-t="${k}" class="${type === k ? 'on' : ''}">${l} (${p ? p.items.filter(i => i.type === k).length : 0})</span>`).join('')}</div>
    ${adm && p ? `<div class="row" style="margin-bottom:8px"><span class="sp"></span><button class="btn p sm" id="dAdd">+ Add to ${label}</button></div>` : ''}
    <table class="tbl"><thead><tr><th>Name</th><th>Added by</th><th>Added</th><th></th></tr></thead><tbody>${items.map(i => `<tr><td class="bold">${esc(i.name)}</td><td>${esc(i.added_by || '-')}</td><td>${i.added_at ? when(i.added_at) : '-'}</td>
      <td class="nowrap"><button class="btn sm" data-view="${i.id}">View</button> <button class="btn sm" data-dl="${i.id}">Download</button>${adm ? ` <button class="btn sm ghost" data-del="${i.id}">Delete</button>` : ''}</td></tr>`).join('') || `<tr><td colspan="4" class="muted">Nothing added under ${label} yet.</td></tr>`}</tbody></table>`;

  const one = id => items.find(i => i.id === +id);
  const post = async (pack, body, msg) => { if (await act(() => api(`/domain-packs/${encodeURIComponent(pack)}/items`, { method: 'POST', body }), msg)) await render(ctx); };
  $('#dSel', ctx.main).onchange = e => { sel = e.target.value; render(ctx); };
  $$('#dTabs span', ctx.main).forEach(s => s.onclick = () => { type = s.dataset.t; render(ctx); });
  if ($('#dNew', ctx.main)) $('#dNew', ctx.main).onclick = async () => {
    const r = await modal({ title: 'New domain pack', body: '<label class="f"><span>Name (for example Banking)</span><input id="dn"></label>',
      buttons: [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, collect: o => { const v = $('#dn', o).value.trim(); return slug(v) ? v : undefined; } }] });
    if (r) { sel = slug(r); await post(sel, { type: '_pack', name: r }, 'Domain pack created'); }
  };
  if ($('#dAdd', ctx.main)) $('#dAdd', ctx.main).onclick = async () => {
    const r = await modal({ title: `Add to ${label}`, wide: true,
      body: '<label class="f"><span>File (text, YAML, JSON, CSV or SQL)</span><input type="file" id="df" accept=".txt,.md,.yaml,.yml,.json,.csv,.sql"></label><label class="f"><span>Name</span><input id="dn"></label><label class="f"><span>Content (from the file, or type it)</span><textarea id="dc" rows="12" class="mono"></textarea></label>',
      onMount: o => { $('#df', o).onchange = async e => { const f = e.target.files[0]; if (!f) return; $('#dc', o).value = await f.text(); if (!$('#dn', o).value) $('#dn', o).value = f.name; }; },
      buttons: [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, collect: o => { const name = $('#dn', o).value.trim(); return name ? { type, name, content: $('#dc', o).value } : undefined; } }] });
    if (r) await post(sel, r, 'Added');
  };
  $$('[data-view]', ctx.main).forEach(b => b.onclick = () => { const i = one(b.dataset.view); modal({ title: i.name, wide: true, body: `<pre class="code">${esc(i.content || '(empty)')}</pre>` }); });
  $$('[data-dl]', ctx.main).forEach(b => b.onclick = () => { const i = one(b.dataset.dl); save(i.name, i.content); });
  $$('[data-del]', ctx.main).forEach(b => b.onclick = async () => {
    const i = one(b.dataset.del);
    if (await confirmBox('Delete this item?', `Delete <b>${esc(i.name)}</b> from the domain pack?`, 'Delete', true) && await act(() => api(`/domain-packs/items/${i.id}`, { method: 'DELETE' }), 'Deleted')) await render(ctx);
  });
}
