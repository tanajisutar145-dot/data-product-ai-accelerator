import { api, esc, $, $$, act, toast, pill, codeBlock, confirmBox } from '../../lib.js';

export const exportFormats = [['DDL script (.sql)', 'ddl'], ['Physical model (JSON)', 'json']];
export const generateLabel = 'Generate DDL';
let selObj = '__all', tab = 'ddl';

export function center(st) {
  const p = st.content;
  const o = p.objects.find(x => x.name === selObj);
  const script = o ? [`-- ${o.action} ${o.name}: ${o.note}`, ...o.statements].join('\n') : st.d.script;
  const cnt = k => p.objects.filter(x => x.action === k).length;
  return `<div class="row wrap" style="margin-bottom:8px"><label class="small" title="In dependency order. Nothing is ever dropped.">Object <select id="tObj"><option value="__all">All objects (${cnt('CREATE')} create, ${cnt('ALTER')} alter, ${cnt('REUSE')} reuse)</option>${p.objects.map(x => `<option value="${esc(x.name)}" ${selObj === x.name ? 'selected' : ''}>${esc(x.name)} - ${esc(x.action)}</option>`).join('')}</select></label>${p.deployable ? '<span class="pill ok">deployable from ProductForge</span>' : '<span class="pill neutral" title="ProductForge dry-runs the DDL. Deploy it in your platform with the build stack (ZIP).">dry-run only</span>'}<span class="sp"></span>
    ${st.editable ? '<button class="btn sm" id="tRegen" title="Rebuild the DDL from the model. Files you edited by hand are kept.">Regenerate tables</button>' : ''}<button class="btn sm" id="tYaml" title="Open tables.yaml in a popup">Edit tables (YAML)</button></div>
  <div class="tabs" id="ptabs">${[['ddl', 'DDL'], ['rollback', 'Rollback']].map(([i, l]) => `<span data-t="${i}" class="${tab === i ? 'on' : ''}">${l}</span>`).join('')}</div><div style="padding-top:8px">${body(st, p, script)}</div>`;
}

function body(st, p, script) {
  if (tab === 'ddl') return codeBlock(script) + `<div class="muted small" style="margin-top:4px">Extended tables get ALTER ... ADD COLUMN (nullable). Reused tables get no DDL. PHI/PII tags are emitted where the platform supports them.</div>`;
  return codeBlock(p.rollback.join('\n') || '-- nothing to roll back') + '<div class="muted small" style="margin-top:4px">Applied in this order to undo a deployment.</div>';
}

export function bind(st) {
  if ($('#tYaml')) $('#tYaml').onclick = () => window.dispatchEvent(new CustomEvent('pf-open-file', { detail: 'tables.yaml' }));
  if ($('#tRegen')) $('#tRegen').onclick = async () => { if (await confirmBox('Regenerate the tables?', 'The DDL and rollback are rebuilt from the model. If this stage was approved, a new version starts.', 'Regenerate') && await act(() => api(`/products/${st.pid}/physical/settings`, { method: 'PUT', body: { settings: {} } }), 'Tables regenerated')) st.ctx.reload(); };
  if ($('#tObj')) $('#tObj').onchange = e => { selObj = e.target.value; st.ctx.reload(); };
  $$('#ptabs span').forEach(e => e.onclick = () => { tab = e.dataset.t; st.ctx.reload(); });
}
