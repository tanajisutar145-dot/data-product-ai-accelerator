import { S, api, esc, $, $$, when } from '../lib.js';

let f = { actor: '', action: '' };
export default async function render(ctx) {
  const rows = await api(`/audit?actor=${encodeURIComponent(f.actor)}&action=${encodeURIComponent(f.action)}`);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Audit log</h1><span class="muted">Append-only. There are no edit or delete controls.</span><span class="sp"></span><button class="btn" id="bHelp">? About this page</button><button class="btn" id="bCsv">Export CSV</button></div>
  <div class="card"><div class="tools"><input class="fi" id="fa" placeholder="Actor (username)" value="${esc(f.actor)}"><input class="fi" id="fx" placeholder="Action starts with (e.g. model, question, auth)" value="${esc(f.action)}"><button class="btn" id="bF">Apply</button><span class="sp"></span><span class="muted small">${rows.length} event(s), newest first</span></div>
  <table class="tbl"><thead><tr><th>When (UTC)</th><th>Actor</th><th>Action</th><th>Product</th><th>Object</th><th>Detail</th></tr></thead><tbody>${rows.map(r => `<tr><td class="muted nowrap">${when(r.at)}</td><td>${esc(r.actor)}</td><td class="mono small">${esc(r.action)}</td><td>${esc(r.product || '')}</td><td>${esc(r.object_ref || '')}</td><td class="small muted" style="max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(r.detail_json)}">${esc(r.detail_json === '{}' ? '' : r.detail_json)}</td></tr>`).join('')}</tbody></table></div>`;
  ctx.crumb([{ label: 'Audit log' }]);
  $('#bF').onclick = () => { f = { actor: $('#fa').value.trim(), action: $('#fx').value.trim() }; ctx.reload(); };
  $('#bHelp').onclick = () => ctx.go('#/help/audit');
  $('#bCsv').onclick = () => { const lines = ['at,actor,action,product,object,detail'].concat(rows.map(r => [r.at, r.actor, r.action, r.product || '', r.object_ref || '', r.detail_json].map(v => `"${String(v).replace(/"/g, '""')}"`).join(','))); const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv' })); a.download = 'audit.csv'; a.click(); };
}
