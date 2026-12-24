// Stage 4: data quality. AI assisted rule recommendations that a person accepts, rejects or edits.
import { api, esc, $, $$, act, toast, modal, pill } from '../../lib.js';
import { openFiles } from '../../files-dialog.js';

export const exportFormats = [];
export const generateLabel = 'Recommend rules';
export const emptyText = 'The AI recommends data quality rules from the approved model and the source profile: keys, mandatory columns, valid ranges and codes, links between tables and freshness. You accept, reject or edit each rule.';
let dim = 'all', status = 'all', table = 'all', kept = 0;

const CHECK = { not_null: 'No missing values', unique: 'No duplicates', range: 'Value range', in_set: 'Allowed values', regex: 'Pattern', referential: 'Exists in another table', freshness: 'Freshness', row_count: 'Minimum rows', compare: 'Column comparison' };
const DIMS = ['accuracy', 'completeness', 'uniqueness', 'validity', 'integrity', 'consistency', 'timeliness'];
export const sections = [['design', 'Design input'], ['out', 'Generated rules']];
let part = sessionStorage.getItem('pf_quality_tab') === 'out' ? 'out' : 'design';
export const section = () => part;
export const setSection = k => { part = k; sessionStorage.setItem('pf_quality_tab', k); };

const FORMATS = { sql: 'SQL checks', dbt: 'dbt tests', great_expectations: 'Great Expectations', soda: 'Soda checks' };

function design(st) {
  const d = st.content.design || {}, on = d.dimensions || DIMS, std = d.compliance || [], dis = st.editable ? '' : 'disabled';
  const outs = d.output_formats || [d.output_format];
  const tick = (attr, label, checked) => `<label class="small"><input type="checkbox" ${attr} ${checked ? 'checked' : ''} ${dis}> ${label}</label>`;
  const limit = (id, value, hint, unit, title) => `<input type="number" id="${id}" class="qd-num" min="1" value="${value}" placeholder="${hint}" title="${title}" ${dis}><span class="small muted">${unit}</span>`;
  const extra = x => (x === 'completeness' ? limit('qdNull', d.null_pct ?? 99, '', '%', 'Minimum filled, for columns that are nearly complete')
    : x === 'timeliness' ? limit('qdFresh', d.freshness_days ?? '', 'auto', 'days', 'Newest row no older than this; empty follows the refresh rate') : '');
  const row = (title, body) => `<div class="ds-step"><b class="ds-head">${title}</b><div class="qd-body">${body}</div></div>`;
  return `<div class="ds"><div class="ds-steps">
    ${row('Output format', `<label class="small" title="The rules file is always produced"><input type="checkbox" checked disabled> YAML</label>${Object.entries(FORMATS).map(([k, l]) => tick(`data-out="${k}"`, l, outs.includes(k))).join('')}<span class="small muted">The files appear under Generated files.</span>`)}
    ${row('Quality pillars', DIMS.map(x => `<span class="qd-item">${tick(`data-dim="${x}"`, x[0].toUpperCase() + x.slice(1), on.includes(x))}${extra(x)}</span>`).join(''))}
    ${row('Compliance', `${['PII', 'HIPAA'].map(x => tick(`data-std="${x}"`, x, std.includes(x))).join('')}<span class="small muted">Adds checks on sensitive columns. It does not show compliance.</span>`)}
    </div>${st.editable ? '<div class="ds-foot ds-apply"><span class="small muted">Apply recommends the rules again. Rules you added or decided are kept, except in a pillar you untick.</span><button class="btn p sm" id="qdApply">Apply</button></div>' : ''}</div>`;
}

function count(rules, f) { return rules.filter(f).length; }

function filters(st) {
  const r = st.content.rules;
  const pick = (kind, label, cur, values) => `<select data-f="${kind}" aria-label="${label}" title="${label}"><option value="all">${label}: all</option>${values.map(v =>
    `<option value="${esc(v)}" ${cur === v ? 'selected' : ''}>${esc(v)} (${count(r, x => x[kind === 'dim' ? 'dimension' : kind === 'table' ? 'entity' : 'status'] === v)})</option>`).join('')}</select>`;
  return pick('dim', 'Pillar', dim, DIMS) + pick('status', 'Status', status, ['recommended', 'accepted', 'rejected']) + pick('table', 'Table', table, [...new Set(r.map(x => x.entity))]);
}
const LAYER = { silver: 'Silver', gold: 'Gold' };
const FAIL = { set_aside: 'Set rows aside', block: 'Do not publish', report: 'Report only' };
function param(r) {
  const p = r.params || {};
  const k = r.check;
  if (k === 'range') return [p.min !== undefined ? `min ${p.min}` : '', p.max !== undefined ? `max ${p.max}` : ''].filter(Boolean).join(', ');
  if (k === 'in_set') return (p.values || []).join(', ');
  if (k === 'regex') return p.pattern || '';
  if (k === 'referential') return `${p.ref_table}.${p.ref_column}`;
  if (k === 'freshness') return `within ${p.max_age_days} day(s)`;
  if (k === 'row_count') return `at least ${p.min}`;
  if (k === 'compare') return `${p.left} ${p.op} ${p.right}`;
  if (k === 'not_null' && p.threshold_pct) return `at least ${p.threshold_pct}% filled`;
  return '';
}

export function center(st) {
  if (part === 'design') return design(st);
  const c = st.content, rules = c.rules.filter(r => (dim === 'all' || r.dimension === dim) && (status === 'all' || r.status === status) && (table === 'all' || r.entity === table));
  const a = c.assistant || {};
  const rec = count(c.rules, r => r.status === 'recommended'), acc = count(c.rules, r => r.status === 'accepted'), rej = count(c.rules, r => r.status === 'rejected');
  const errs = c.validation.filter(v => v.level === 'error').length;
  return `<div class="small muted" style="margin-bottom:6px"><b>${a.source === 'ai' ? 'AI assisted' : 'Rule based'}.</b> ${esc(a.note || '')} Nothing is enforced until you accept it.</div>
    <div class="row wrap" style="margin-bottom:8px"><span class="muted small">${acc} accepted, ${rec} to review, ${rej} rejected${errs ? `, <b style="color:var(--red)">${errs} problem(s)</b>` : ''}</span><span class="sp"></span>
      ${filters(st)}<button class="btn" id="qFiles">Edit as YAML</button>${st.editable ? `<button class="btn" id="qAdd">+ Add rule</button><button class="btn p" id="qAcceptAll" ${rec ? '' : 'disabled'}>Accept all ${rec} recommended</button>` : ''}</div>
    <div class="scrollbox" id="qbox"><table class="tbl"><thead><tr><th>Table . column</th><th>Check</th><th>Detail</th><th>Severity</th><th title="The layer the check belongs to">Runs in</th><th>If it fails</th><th>Why</th><th>Conf.</th><th>Decision</th><th></th></tr></thead><tbody>
    ${rules.map(r => `<tr class="${r.status === 'rejected' ? 'muted' : ''}" data-r="${esc(r.id)}"><td class="bold">${esc(r.entity)}${r.column ? `<br><span class="mono small">${esc(r.column)}</span>` : ''}</td>
      <td>${esc(CHECK[r.check] || r.check)}<br><span class="small muted">${esc(r.dimension)}${r.source === 'ai' ? ' &middot; AI' : r.source === 'person' ? ' &middot; added by a person' : ''}</span>${r.compliance ? ` <span class="pill teal">${esc(r.compliance)}</span>` : ''}</td>
      <td class="small mono" style="max-width:180px;overflow-wrap:anywhere">${esc(param(r))}</td>
      <td>${pill(r.severity === 'error' ? 'failed' : 'in_review', r.severity)}</td><td>${LAYER[r.layer] || ''}</td><td class="small">${FAIL[r.on_fail] || ''}</td><td class="small" style="max-width:260px">${esc(r.rationale)}</td><td>${Math.round((r.confidence || 0) * 100)}%</td>
      <td>${pill(r.status === 'accepted' ? 'approved' : r.status === 'rejected' ? 'failed' : 'draft', r.status)}</td>
      <td style="white-space:nowrap">${st.editable ? `<button class="btn sm" data-a="accepted" title="Accept">&#10003;</button> <button class="btn sm ghost" data-a="rejected" title="Reject">&#10005;</button> <button class="btn sm ghost" data-a="edit">Edit</button>${r.source === 'person' ? ' <button class="btn sm ghost" data-a="delete">Delete</button>' : ''}` : ''}</td></tr>`).join('') || '<tr><td colspan="10" class="muted">No rules match this filter.</td></tr>'}
    </tbody></table></div>`;
}

// Problems for the To do box
export const todos = st => (st.content.validation || []).map(v => ({ level: v.level, ref: v.where, msg: v.message }));
export function openTodo() { setSection('out'); }

async function ruleForm(st, r) {
  const mdl = (await api(`/products/${st.pid}/stage/model`)).artifact?.content;
  const ents = (mdl?.entities || []).map(e => e.physical_name);
  const cols = e => ((mdl?.entities || []).find(x => x.physical_name === e)?.attributes || []).map(a => a.name);
  const p = r ? r.params || {} : {};
  const body = `${r ? '' : `<label class="f"><span>Table</span><select id="qe">${ents.map(e => `<option>${esc(e)}</option>`).join('')}</select></label>
    <label class="f"><span>Column</span><select id="qc"></select></label><label class="f"><span>Check</span><select id="qk">${Object.entries(CHECK).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select></label>`}
    <label class="f"><span>Severity (error fails the run, warn is reported)</span><select id="qs"><option ${r && r.severity === 'error' ? 'selected' : ''}>error</option><option ${!r || r.severity === 'warn' ? 'selected' : ''}>warn</option></select></label>
    <label class="f"><span>Runs in (silver: row checks; gold: whole tables)</span><select id="ql">${r ? '' : '<option value="">Default for this check</option>'}${Object.entries(LAYER).map(([k, l]) => `<option value="${k}" ${r && r.layer === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="f"><span>If it fails (rows can be set aside only in silver)</span><select id="qf">${r ? '' : '<option value="">Default for this check</option>'}${Object.entries(FAIL).map(([k, l]) => `<option value="${k}" ${r && r.on_fail === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="f"><span>Parameters (JSON)</span><textarea id="qp" rows="4" class="mono">${esc(JSON.stringify(p, null, 2))}</textarea></label>
    <label class="f"><span>Why</span><input id="qw" value="${esc(r ? r.rationale : '')}"></label>`;
  return modal({ title: r ? `Edit rule ${r.id}` : 'Add a rule', body, onMount: o => {
      if (!r) { const fill = () => { $('#qc', o).innerHTML = cols($('#qe', o).value).map(c => `<option>${esc(c)}</option>`).join(''); }; $('#qe', o).onchange = fill; fill(); }
    },
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => {
      let params; try { params = JSON.parse($('#qp', o).value || '{}'); } catch (e) { toast('The parameters are not valid JSON.', 'err'); return undefined; }
      const v = { severity: $('#qs', o).value, layer: $('#ql', o).value, on_fail: $('#qf', o).value, params, rationale: $('#qw', o).value.trim() };
      if (!r) Object.assign(v, { entity: $('#qe', o).value, column: $('#qc', o).value, check: $('#qk', o).value });
      return v; } }] });
}

export async function bind(st) {
  const box = $('#qbox');                          // accepting a rule redraws; stay on the same row
  if (box) { box.scrollTop = kept; box.onscroll = () => { kept = box.scrollTop; }; }
  const patch = async (ops, msg) => { if (await act(() => api(`/products/${st.pid}/quality/patch`, { method: 'POST', body: { ops } }), msg)) st.reload(); };
  if ($('#qdApply')) $('#qdApply').onclick = async () => {
    const dimensions = $$('[data-dim]:checked').map(x => x.dataset.dim);
    if (!dimensions.length) return toast('Tick at least one check type.', 'warn');
    const body = { dimensions, null_pct: +$('#qdNull').value || 99, freshness_days: +$('#qdFresh').value || null,
      output_formats: $$('[data-out]:checked').map(x => x.dataset.out), compliance: $$('[data-std]:checked').map(x => x.dataset.std) };
    if (await act(() => api(`/products/${st.pid}/quality/design`, { method: 'PUT', body }), 'Rules recommended again')) st.reload();
  };
  $$('[data-f]').forEach(e => e.onchange = () => { const k = e.dataset.f, v = e.value; if (k === 'dim') dim = v; else if (k === 'status') status = v; else table = v; st.ctx.reload(); });
  if ($('#qFiles')) $('#qFiles').onclick = () => openFiles(st, 'data-quality-rules.yaml');
  if ($('#qAcceptAll')) $('#qAcceptAll').onclick = () => patch([{ op: 'status', all: true, value: 'accepted' }], 'All recommended rules accepted');
  if ($('#qAdd')) $('#qAdd').onclick = async () => { const v = await ruleForm(st, null); if (v) patch([{ op: 'add', ...v }], 'Rule added'); };
  $$('tr[data-r] [data-a]').forEach(b => b.onclick = async () => {
    const id = b.closest('tr').dataset.r, a = b.dataset.a, r = st.content.rules.find(x => x.id === id);
    if (a === 'edit') { const v = await ruleForm(st, r); if (v) patch([{ op: 'update', id, ...v }], 'Rule updated'); }
    else if (a === 'delete') patch([{ op: 'delete', id }], 'Rule deleted');
    else patch([{ op: 'status', ids: [id], value: a }]);
  });
}
