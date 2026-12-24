// Source Discovery > Analysis > Datasets: one row per thing the product needs, the source table it comes from, and whether to extend, reuse or create new.
// The column profile and classification of a table open from the row, in one popup.
import { api, esc, $, $$, act, toast, modal, ask, pill, cls, scoreBar } from '../../lib.js';

let view = 'grid', relOnly = false, open = false;

const profiled = st => st.content.profile.sources.flatMap(s => s.tables.map(t => ({ ...t, key: `${s.connection}.${t.name}` })));
const best = t => Math.max(0, ...Object.values(t.relevance).map(r => r.score));
const srcKey = d => (d.source_system ? `${d.source_system}.${d.source_table}` : '');
const pct = v => Math.round(v * 100);

export function center(st) {
  const m = st.content.mapping, tables = profiled(st);
  const phi = tables.reduce((a, t) => a + t.columns.filter(c => c.classification === 'PHI').length, 0);
  return `<div class="row wrap" style="margin-bottom:8px"><span class="muted small">${tables.length} tables profiled &middot; ${phi} PHI columns tagged</span><span class="sp"></span>
      <div class="views">${['grid', 'yaml', 'json'].map(v => `<span data-v="${v}" class="${view === v ? 'on' : ''}">${v.toUpperCase()}</span>`).join('')}</div></div>
    ${view === 'grid' ? grid(st, m, tables) + others(st, m, tables) : '<div id="txt"><div class="muted">Loading...</div></div>'}`;
}

// recommended (matching) tables first, then the rest
function sourceSelect(d, i, key, tables) {
  const rel = t => (t.relevance[d.entity] ? t.relevance[d.entity].score : 0);
  const top = tables.filter(t => rel(t) > 0).sort((a, b) => rel(b) - rel(a));
  const rest = tables.filter(t => !rel(t));
  const opt = (t, label) => `<option value="${esc(t.key)}" ${t.key === key ? 'selected' : ''}>${esc(label)}</option>`;
  const full = t => t.location || t.key;                 // catalog.schema.table for a warehouse
  return `<select data-src="${i}" aria-label="Source table for ${esc(d.entity)}">
    ${top.length ? `<optgroup label="Recommended">${top.map(t => opt(t, `${full(t)} (${pct(rel(t))}%)`)).join('')}</optgroup>` : ''}
    ${rest.length ? `<optgroup label="Other tables">${rest.map(t => opt(t, full(t))).join('')}</optgroup>` : ''}
    <option value="" ${key ? '' : 'selected'}>none</option></select>`;
}

const DECISION = { extend: 'Extend', reuse: 'Reuse', create: 'Create new' };
// with a source table: extend it (default), reuse it, or create a new table
function decisionSelect(d, i) {
  return `<select data-dec="${i}" aria-label="Decision for ${esc(d.entity)}">${Object.entries(DECISION).map(([v, l]) => `<option value="${v}" ${d.decision === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
}

const LAYERS = { raw: 'Source', bronze: 'Bronze', silver: 'Silver', gold: 'Gold' };
// which layer the source table is already in: Build generates only the later stages
function layerCell(st, key) {
  if (!key) return '<span class="muted">-</span>';
  const v = (st.content.profile.layers || {})[key] || 'raw';
  return st.editable ? `<select data-layer="${esc(key)}" aria-label="Layer of ${esc(key)}">${Object.entries(LAYERS).map(([k, l]) => `<option value="${k}" ${k === v ? 'selected' : ''}>${l}</option>`).join('')}</select>` : LAYERS[v];
}

function grid(st, m, tables) {
  const ed = st.editable;
  const row = (d, i) => {
    const key = srcKey(d), t = tables.find(x => x.key === key), rel = t && t.relevance[d.entity];
    const decision = !key ? '<span class="muted">Create new</span>' : ed ? decisionSelect(d, i) : pill(d.decision, DECISION[d.decision]);
    return `<tr><td><input type="checkbox" data-use="${i}" ${key ? 'checked' : ''} ${ed && key ? '' : 'disabled'} aria-label="Include ${esc(key || d.entity)}"></td>
      <td><b>${esc(d.entity)}</b></td><td>${ed ? sourceSelect(d, i, key, tables) : esc(key || 'none')}</td>
      <td>${layerCell(st, key)}</td>
      <td>${rel ? scoreBar(pct(rel.score)) : '<span class="muted">-</span>'}</td>
      <td class="nowrap">${decision}${d.decision_by_human ? ' <span class="pill teal" title="Decided by a person">person</span>' : ''}</td>
      <td><button class="btn sm" data-ds="${i}">Details</button></td></tr>`;
  };
  return `${ed ? '' : '<div class="banner small" style="margin-bottom:8px">Read only: the stage is in review or locked, you are viewing an older version, or your role cannot edit.</div>'}
    <table class="tbl"><thead><tr><th>Include</th><th>Entity</th><th>Source table</th><th title="The layer the table is already in">Layer</th><th>Relevance</th><th>Decision</th><th></th></tr></thead><tbody>${m.datasets.map(row).join('')}</tbody></table>`;
}

// profiled tables no dataset reads from; including one lets it go on to mapping and the model
function others(st, m, tables) {
  const used = new Set(m.datasets.map(srcKey));
  const rest = tables.filter(t => !used.has(t.key) && (!relOnly || best(t) > 0)).sort((a, b) => best(b) - best(a));
  const total = tables.filter(t => !used.has(t.key)).length, ed = st.editable;
  return `<div style="margin-top:12px"><a id="bOthers">${open ? '&#9662;' : '&#9656;'} Other tables not used (${total})</a>
    ${open ? `<div class="row wrap" style="gap:12px;margin:6px 0"><label class="small"><input type="checkbox" id="relOnly" ${relOnly ? 'checked' : ''}> relevant only</label>${ed ? '<span class="small muted">Include:</span><a data-sel="rel">relevant</a><a data-sel="all">all</a><a data-sel="none">none</a>' : ''}</div>
    <table class="tbl"><thead><tr><th>Include</th><th>Source table</th><th>Relevance</th><th></th></tr></thead><tbody>${rest.map(t => `<tr><td><input type="checkbox" data-inc="${esc(t.key)}" ${t.selected !== false ? 'checked' : ''} ${ed ? '' : 'disabled'} aria-label="Include ${esc(t.key)}"></td><td class="mono">${esc(t.location || t.key)}</td><td>${best(t) ? scoreBar(pct(best(t))) : '<span class="muted">-</span>'}</td><td><button class="btn sm" data-tb="${esc(t.key)}">Details</button></td></tr>`).join('') || '<tr><td colspan="4" class="muted">None.</td></tr>'}</tbody></table>` : ''}</div>`;
}

// one popup for a dataset (with its source table) or for a table nobody uses
async function details(st, d, key) {
  const t = profiled(st).find(x => x.key === key), ed = st.editable;
  const cols = [...(t ? t.columns : []), ...(d ? d.columns_needed.filter(n => !t || !t.columns.some(c => c.name === n)).map(name => ({ name })) : [])];
  const klass = c => (!c.classification ? '-' : ed ? `<select data-cls="${esc(c.name)}" data-was="${esc(c.classification)}" aria-label="Classification of ${esc(c.name)}">${['PHI', 'PII', 'none', 'unclassified'].map(o => `<option ${o === c.classification ? 'selected' : ''}>${o}</option>`).join('')}</select>` : cls(c.classification));
  const columns = cols.length ? `<div style="max-height:40vh;overflow:auto"><table class="tbl"><thead><tr>${d ? '<th>Needed</th>' : ''}<th>Column</th><th>Type</th><th>Null %</th><th>Distinct</th><th>Min</th><th>Max</th><th>Pattern</th><th>Class</th></tr></thead><tbody>${cols.map(c => `<tr title="${esc(c.cls_reason || '')}">${d ? `<td><input type="checkbox" data-need="${esc(c.name)}" ${d.columns_needed.includes(c.name) ? 'checked' : ''} ${ed ? '' : 'disabled'} aria-label="Need ${esc(c.name)}"></td>` : ''}<td class="bold">${esc(c.name)} ${c.pk_candidate ? '<span class="pill teal">key</span>' : ''}${c.fk_candidate ? `<span class="pill neutral" title="Foreign key candidate: ${esc(c.fk_candidate)}">fk</span>` : ''}</td><td class="muted">${esc(c.type || '-')}</td><td>${c.null_pct ?? '-'}</td><td>${c.distinct != null ? c.distinct.toLocaleString() : '-'}</td><td class="mono small">${esc(String(c.min || '').slice(0, 14))}</td><td class="mono small">${esc(String(c.max || '').slice(0, 14))}</td><td class="mono small">${esc(c.pattern || '')}</td><td>${klass(c)}</td></tr>`).join('')}</tbody></table></div>` : '<p class="muted">No source table, so there are no columns.</p>';
  const notes = !d ? '' : `${d.excluded_columns.length ? `<p class="small muted">Excluded: ${d.excluded_columns.map(e => esc(`${e.name} (${e.reason})`)).join('; ')}</p>` : ''}${d.decision_reason ? `<p class="small">Your reason: ${esc(d.decision_reason)}</p>` : ''}`;
  const why = t ? Object.entries(t.relevance).map(([e, r]) => `<tr><td class="bold">${esc(e)}</td><td>${scoreBar(pct(r.score))}</td><td class="muted">${esc(r.why)}</td></tr>`).join('') : '';
  const r = await modal({
    title: d ? `${d.entity}${key ? ': ' + key : ''}` : key, wide: true,
    body: `${d ? `<p>${esc(d.why)}</p><label class="f"><span>Raw dataset name</span><input id="dsName" value="${esc(d.dataset_name)}" ${ed ? '' : 'disabled'}></label>` : ''}
      ${t ? `<p class="small muted">${t.rows.toLocaleString()} rows &middot; read-only &middot; the AI sees metadata only &middot; freshness: ${esc(t.freshness || 'no timestamp column found')}</p>` : ''}
      ${columns}
      ${why ? `<h4>Relevance to the requirement</h4><table class="tbl"><tbody>${why}</tbody></table>` : ''}${notes}`,
    buttons: ed ? [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => {
      const name = d ? $('#dsName', o).value.trim() : '';
      if (d && !name) return undefined;
      return { name, cols: $$('[data-need]', o).filter(e => e.checked).map(e => e.dataset.need), classes: $$('[data-cls]', o).filter(e => e.value !== e.dataset.was).map(e => [e.dataset.cls, e.value]) };
    } }] : [{ label: 'Close', value: null }],
  });
  if (!r) return;
  let changed = false;
  if (d && (r.name !== d.dataset_name || [...r.cols].sort().join() !== [...d.columns_needed].sort().join())) {
    const datasets = st.content.mapping.datasets.map(x => (x.entity === d.entity ? { ...x, dataset_name: r.name, columns_needed: r.cols, edited: true } : x));
    if (!await act(() => api(`/products/${st.pid}/mapping`, { method: 'PUT', body: { datasets } }))) return;
    changed = true;
  }
  for (const [column, value] of r.classes) {
    if (!await act(() => api(`/products/${st.pid}/profiling/classify`, { method: 'POST', body: { key: `${key}.${column}`, value } }))) break;
    changed = true;
  }
  if (changed) { toast('Saved'); st.reload(); }
}

export async function bind(st) {
  const m = st.content.mapping, tables = profiled(st);
  const selected = () => new Set(tables.filter(t => t.selected !== false).map(t => t.key));
  const saveSelection = async keys => {
    if (!keys.size) { toast('Keep at least one table', 'warn'); return st.ctx.reload(); }
    if (await act(() => api(`/products/${st.pid}/profiling/selection`, { method: 'PUT', body: { keys: [...keys] } }), 'Selection saved')) st.reload(); else st.ctx.reload();
  };
  $$('#mid .views span').forEach(e => e.onclick = () => { view = e.dataset.v; st.ctx.reload(); });
  $$('[data-use]').forEach(e => e.onchange = () => { const k = selected(); k.delete(srcKey(m.datasets[e.dataset.use])); saveSelection(k); });
  $$('[data-inc]').forEach(e => e.onchange = () => { const k = selected(); e.checked ? k.add(e.dataset.inc) : k.delete(e.dataset.inc); saveSelection(k); });
  $$('[data-sel]').forEach(a => a.onclick = () => saveSelection(new Set(a.dataset.sel === 'all' ? tables.map(t => t.key) : a.dataset.sel === 'rel' ? tables.filter(t => best(t) >= 0.3).map(t => t.key) : m.datasets.map(srcKey).filter(Boolean))));
  $$('[data-src]').forEach(e => e.onchange = async () => {
    if (await act(() => api(`/products/${st.pid}/mapping/source`, { method: 'PUT', body: { entity: m.datasets[e.dataset.src].entity, key: e.value } }), 'Source table saved')) st.reload(); else st.ctx.reload();
  });
  const decide = async (d, decision) => {
    let reason = d.decision_reason || '';
    if (decision !== d.ai_decision && decision !== d.decision) reason = await ask('You differ from the AI recommendation', `The AI recommended "${d.ai_decision}". Why do you choose "${decision}"?`, { textarea: true });
    if (decision !== d.ai_decision && !reason) return st.ctx.reload();             // cancelled: show the saved value again
    if (await act(() => api(`/products/${st.pid}/mapping/decision`, { method: 'POST', body: { entity: d.entity, decision, reason } }), 'Decision saved')) st.reload(); else st.ctx.reload();
  };
  $$('[data-layer]').forEach(e => e.onchange = async () => {
    if (await act(() => api(`/products/${st.pid}/mapping/layer`, { method: 'PUT', body: { key: e.dataset.layer, layer: e.value } }), 'Layer saved')) st.reload(); else st.ctx.reload();
  });
  $$('[data-dec]').forEach(e => e.onchange = () => decide(m.datasets[e.dataset.dec], e.value));
  $$('[data-ds]').forEach(e => e.onclick = () => { const d = m.datasets[e.dataset.ds]; details(st, d, srcKey(d)); });
  $$('[data-tb]').forEach(e => e.onclick = () => details(st, null, e.dataset.tb));
  if ($('#bOthers')) $('#bOthers').onclick = () => { open = !open; st.ctx.reload(); };
  if ($('#relOnly')) $('#relOnly').onchange = e => { relOnly = e.target.checked; st.ctx.reload(); };
  if (view !== 'grid') {
    const txt = view === 'yaml' ? await (await api(`/products/${st.pid}/export?stage=sources&format=yaml&version=${st.a.version}`, { raw: true })).text() : JSON.stringify(m, null, 2);
    if ($('#txt')) $('#txt').innerHTML = `<pre class="code">${esc(txt)}</pre>`;
  }
}
