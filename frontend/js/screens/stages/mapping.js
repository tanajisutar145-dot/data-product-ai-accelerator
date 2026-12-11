import { api, esc, $, $$, act, toast, modal, ask, pill, scoreBar, download } from '../../lib.js';

export const exportFormats = [['Datasets (YAML)', 'yaml'], ['Datasets (JSON)', 'json'], ['Datasets (CSV)', 'csv'], ['Datasets (Excel)', 'xlsx']];
export const generateLabel = 'Generate mapping';
export const leftWidth = '1px';
let view = 'grid', selE = null, text = '';

export function center(st) {
  const m = st.content;
  if (!selE || !m.datasets.find(d => d.entity === selE)) selE = m.datasets[0]?.entity;
  const d = m.datasets.find(x => x.entity === selE);
  return `<div class="row wrap" style="margin-bottom:8px"><h2 style="margin:0">Datasets required</h2><span class="muted small">Reuse at ${m.reuse_threshold}+, extend at ${m.extend_threshold}+, else create. Target inventory: ${esc(m.target || 'none')}</span><span class="sp"></span>
    <div class="views">${['grid', 'yaml', 'json'].map(v => `<span data-v="${v}" class="${view === v ? 'on' : ''}">${v.toUpperCase()}</span>`).join('')}</div>${st.editable ? '<button class="btn" id="bReuse" title="Re-score against the current target inventory">Run reuse check</button>' : ''}</div>
  ${view === 'grid' ? grid(st, m) + (d ? detail(st, d) : '') : `<div id="txt"><div class="muted">Loading...</div></div>`}`;
}

function grid(st, m) {
  return `<table class="tbl"><thead><tr><th>Requirement entity</th><th>Dataset / table</th><th>Source system</th><th>Decision</th><th>Existing table</th><th>Score</th><th>Rows</th></tr></thead><tbody>${m.datasets.map(d => `<tr class="r ${d.entity === selE ? 'sel' : ''}" data-e="${esc(d.entity)}"><td class="bold">${esc(d.entity)}</td><td>${esc(d.dataset_name)}</td><td>${esc(d.source_system || '-')}</td><td>${pill(d.decision, d.decision.toUpperCase())}${d.decision_by_human ? ' <span class="pill teal" title="Decided by a person">person</span>' : ''}</td><td>${esc(d.target_ref || 'new table')}</td><td>${scoreBar(d.coverage)}</td><td class="muted">${d.rows ? d.rows.toLocaleString() : '-'}</td></tr>`).join('')}</tbody></table>`;
}

function detail(st, d) {
  const sg = d.signals || {};
  return `<div class="card" style="margin-top:12px"><h3>${esc(d.entity)}: why and how it was scored</h3><div class="pad"><p>${esc(d.why)}</p>
  ${d.candidates && d.candidates.length ? `<table class="tbl"><thead><tr><th>Candidate in target</th><th>Score</th><th>Columns</th><th>Keys</th><th>Naming</th><th>Class.</th><th>Fresh</th><th>Missing columns</th></tr></thead><tbody>${d.candidates.map(c => `<tr><td class="bold">${esc(c.table)}</td><td>${scoreBar(c.score)}</td>${['columns', 'keys', 'naming', 'classification', 'freshness'].map(k => `<td>${c.signals[k]}</td>`).join('')}<td class="small muted">${esc(c.missing_columns.join(', ') || '-')}</td></tr>`).join('')}</tbody></table>` : '<p class="muted">No similar table exists in the target, so a new table is proposed.</p>'}
  <p class="small muted" style="margin-top:8px">Columns needed (${d.columns_needed.length}): ${esc(d.columns_needed.join(', '))}${d.excluded_columns.length ? `<br>Excluded: ${d.excluded_columns.map(e => esc(e.name + ' (' + e.reason + ')')).join('; ')}` : ''}</p>
  ${st.editable ? `<div class="row"><b>Your decision:</b>${['reuse', 'extend', 'create'].map(x => `<button class="btn sm ${d.decision === x ? 'p' : ''}" data-d="${x}">${x}</button>`).join('')}${d.decision_reason ? `<span class="muted small">Reason: ${esc(d.decision_reason)}</span>` : ''}</div>` : ''}</div></div>`;
}

export async function bind(st) {
  $$('#mid .views span').forEach(e => e.onclick = () => { view = e.dataset.v; st.ctx.reload(); });
  $$('tr[data-e]').forEach(e => e.onclick = () => { selE = e.dataset.e; st.ctx.reload(); });
  $$('[data-d]').forEach(b => b.onclick = async () => {
    const d = st.content.datasets.find(x => x.entity === selE);
    let reason = '';
    if (b.dataset.d !== d.ai_decision) { reason = await ask('You differ from the AI recommendation', `The AI recommended "${d.ai_decision}". Why do you choose "${b.dataset.d}"?`, { textarea: true }); if (!reason) return; }
    if (await act(() => api(`/products/${st.pid}/mapping/decision`, { method: 'POST', body: { entity: selE, decision: b.dataset.d, target_ref: d.target_ref, reason } }), 'Decision saved')) st.reload();
  });
  if ($('#bReuse')) $('#bReuse').onclick = async () => { if (await act(() => api(`/products/${st.pid}/mapping/reuse-check`, { method: 'POST' }), 'Reuse check refreshed')) st.reload(); };
  if (view !== 'grid') {
    const r = await api(`/products/${st.pid}/export?stage=mapping&format=${view === 'yaml' ? 'yaml' : 'json'}&version=${st.a.version}`, { raw: true });
    $('#txt').innerHTML = `<pre class="code">${esc(await r.text())}</pre>`;
  }
}
