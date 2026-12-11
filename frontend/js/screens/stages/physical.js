import { api, esc, $, $$, act, toast, pill, codeBlock, confirmBox } from '../../lib.js';

export const exportFormats = [['DDL script (.sql)', 'ddl'], ['Physical model (JSON)', 'json']];
export const leftTitle = 'Objects (dependency order)';
export const leftWidth = '250px';
export const generateLabel = 'Generate DDL';
let selObj = '__all', tab = 'ddl';

export function left(st) {
  const p = st.content;
  const cnt = k => p.objects.filter(o => o.action === k).length;
  return `<div class="small muted" style="margin-bottom:6px">${cnt('CREATE')} create, ${cnt('ALTER')} alter, ${cnt('REUSE')} reuse. Nothing is ever dropped.</div>
  <div class="tree"><div class="t2 ${selObj === '__all' ? 'on' : ''}" data-o="__all"><span>All objects</span></div>${p.objects.map(o => `<div class="t2 ${selObj === o.name ? 'on' : ''}" data-o="${esc(o.name)}"><span>${esc(o.name)}</span>${pill(o.action === 'CREATE' ? 'create' : o.action === 'ALTER' ? 'extend' : 'reuse', o.action)}</div>`).join('')}</div>`;
}

export function center(st) {
  const p = st.content;
  const o = p.objects.find(x => x.name === selObj);
  const script = o ? [`-- ${o.action} ${o.name}: ${o.note}`, ...o.statements].join('\n') : st.d.script;
  return `<div class="row wrap" style="margin-bottom:8px"><h2 style="margin:0">${esc(p.platform_name)}</h2>${p.deployable ? '<span class="pill ok">deployable from ProductForge</span>' : '<span class="pill neutral" title="Export the DDL and run it with your pipeline, or add the platform connector">DDL only in this build</span>'}<span class="sp"></span>
    ${st.editable ? `<label class="small">Target platform <select id="plat">${Object.entries(st.d.platforms).map(([k, v]) => `<option value="${k}" ${k === p.platform ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>` : ''}</div>
  <div class="tabs" id="ptabs">${[['ddl', 'DDL'], ['rollback', 'Rollback script'], ['types', 'Type mapping'], ['settings', 'Settings']].map(([i, l]) => `<span data-t="${i}" class="${tab === i ? 'on' : ''}">${l}</span>`).join('')}</div><div style="padding-top:8px">${body(st, p, script)}</div>`;
}

function body(st, p, script) {
  if (tab === 'ddl') return codeBlock(script) + `<div class="muted small" style="margin-top:4px">Extended tables get ALTER ... ADD COLUMN (nullable). Reused tables get no DDL. PHI/PII tags are emitted where the platform supports them.</div>`;
  if (tab === 'rollback') return codeBlock(p.rollback.join('\n') || '-- nothing to roll back') + '<div class="muted small" style="margin-top:4px">Applied in this order to undo a deployment.</div>';
  if (tab === 'types') return `<table class="tbl"><thead><tr><th>Logical type</th><th>${esc(p.platform_name)}</th></tr></thead><tbody>${p.type_report.map(t => `<tr><td>${esc(t.logical)}</td><td class="mono">${esc(t.physical)}</td></tr>`).join('')}</tbody></table>`;
  return `<div style="max-width:420px"><label class="f"><span>Catalog (Databricks)</span><input id="sc" value="${esc(p.settings.catalog || '')}" ${st.editable ? '' : 'disabled'}></label><label class="f"><span>Schema</span><input id="ss" value="${esc(p.settings.schema || '')}" ${st.editable ? '' : 'disabled'}></label>${st.editable ? '<button class="btn p" id="sSave">Save and regenerate DDL</button>' : ''}</div>`;
}

export function bind(st) {
  $$('.tree .t2').forEach(e => e.onclick = () => { selObj = e.dataset.o; st.ctx.reload(); });
  $$('#ptabs span').forEach(e => e.onclick = () => { tab = e.dataset.t; st.ctx.reload(); });
  if ($('#plat')) $('#plat').onchange = async e => { if (await confirmBox('Change target platform?', 'DDL is regenerated for the new platform. The model does not change. Approvals of this stage will need to be repeated.', 'Regenerate')) { if (await act(() => api(`/products/${st.pid}/stage/physical/generate`, { method: 'POST', body: { platform: e.target.value } }), 'DDL regenerated')) st.reload(); } else st.reload(); };
  if ($('#sSave')) $('#sSave').onclick = async () => { if (await act(() => api(`/products/${st.pid}/physical/settings`, { method: 'PUT', body: { settings: { catalog: $('#sc').value.trim(), schema: $('#ss').value.trim() } } }), 'Settings saved, DDL regenerated')) st.reload(); };
}
