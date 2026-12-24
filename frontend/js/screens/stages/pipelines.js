// Build, Data pipeline tab: the run order as a graph. The column mapping is source-to-target.yaml under Generated files.
import { api, esc, $, act, toast } from '../../lib.js';
import { draw } from './pipeline-graph.js';
import { openFiles } from '../../files-dialog.js';

export const exportFormats = [];
export const generateLabel = 'Generate pipeline';
export const leftWidth = '230px';
export const emptyText = 'The AI maps every source column to the data product tables and writes the load code for your platform: MERGE statements, a PySpark or Snowpark program, quality checks and a schedule. You can read and edit every file.';
let sel = null;

export function center(st) {
  const c = st.content;
  if (!c.mappings.some(x => x.target === sel) && !(String(sel).startsWith('src:') || /^(bronze|silver)_/.test(String(sel)))) sel = c.mappings[0]?.target;
  const nfile = c.files.length, todo = c.mappings.reduce((a, x) => a + x.todo, 0);
  return `<div class="row wrap" style="margin-bottom:8px"><label class="small" title="Dimensions load first, facts last">Load order <select id="pSel">${c.mappings.map((x, i) => `<option value="${esc(x.target)}" ${x.target === sel ? 'selected' : ''}>${i + 1}. ${esc(x.target)}${x.todo ? ` (${x.todo} TODO)` : ''}</option>`).join('')}</select></label><span class="muted small">${esc(c.platform)} &middot; ${c.mappings.length} tables &middot; ${nfile} files${todo ? ` &middot; <b style="color:var(--red)">${todo} TODO</b>` : ''}</span><span class="sp"></span>
    <button class="btn" id="pRegen" title="Rebuild the mapping and code from the model. Files you edited by hand are kept.">Regenerate pipeline</button><button class="btn p" id="pFiles">All files (${nfile})</button></div>
  <div id="dagBox"></div>`;
}

export async function bind(st) {
  if ($('#dagBox')) draw($('#dagBox'), st, sel, id => { sel = id; const o = $('#pSel'); if (o && [...o.options].some(x => x.value === id)) o.value = id; });
  if ($('#pSel')) $('#pSel').onchange = e => { sel = e.target.value; st.ctx.reload(); };
  const open = n => window.dispatchEvent(new CustomEvent('pf-open-file', { detail: n }));
  $('#pFiles').onclick = () => open(null);
  if ($('#pRegen')) $('#pRegen').onclick = async () => { const { confirmBox } = await import('../../lib.js'); if (await confirmBox('Regenerate the pipeline?', 'The mapping and code are rebuilt from the model. Files you edited by hand are kept. If this stage was approved, a new version starts.', 'Regenerate') && await act(() => api(`/products/${st.pid}/pipeline/settings`, { method: 'PUT', body: {} }), 'Pipeline regenerated')) st.reload(); };
}
