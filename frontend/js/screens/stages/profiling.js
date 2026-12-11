import { api, esc, $, $$, act, toast, modal, cls, scoreBar, pill } from '../../lib.js';

export const exportFormats = [['Profile report (Excel)', 'xlsx'], ['Profile (JSON)', 'json']];
export const leftTitle = 'Source systems';
export const generateLabel = 'Run profiling';
let sel = null, tab = 'columns', relOnly = false;

export async function onGenerate(st, doGen) {
  const conns = (await api('/connections')).filter(c => c.role === 'source' && c.enabled);
  if (!conns.length) { toast('No source connection yet. Ask an Admin to add one in Admin > Connections.', 'warn'); return; }
  const r = await modal({ title: 'Choose sources to profile', body: `<p class="muted">Profiling is read-only. Only metadata and aggregate statistics are read, and only metadata goes to the AI.</p>${conns.map(c => `<label class="row" style="margin:6px 0"><input type="checkbox" value="${c.id}" checked> <b>${esc(c.name)}</b> <span class="muted small">${esc(c.kind)} &middot; read-only</span></label>`).join('')}`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Run profile', primary: true, collect: o => ({ ids: $$('input:checked', o).map(i => +i.value) }) }] });
  if (r && r.ids.length) doGen({ connection_ids: r.ids });
}

const maxRel = t => Math.max(0, ...Object.values(t.relevance).map(r => r.score));

let pending = null;                       // Set of "conn.table" being edited, null = no unsaved change
const keyOf = (s, t) => s.connection + '.' + t.name;
const savedSet = st => new Set(st.content.sources.flatMap(s => s.tables.filter(t => t.selected !== false).map(t => keyOf(s, t))));

export function left(st) {
  const srcs = st.content.sources;
  if (!sel) { const f = srcs[0]?.tables.find(t => maxRel(t) > 0) || srcs[0]?.tables[0]; sel = f ? `${srcs[0].connection}.${f.name}` : null; }
  const cur = pending || savedSet(st);
  const total = srcs.reduce((a, s) => a + s.tables.length, 0);
  const ed = st.editable;
  return `<div class="row" style="margin-bottom:4px"><b>${cur.size} of ${total} selected</b></div>
  <div class="small muted" style="margin-bottom:6px">Only ticked tables go on to mapping and the model.</div>
  ${ed ? '<div class="row wrap" style="margin-bottom:6px"><a data-sel="rel">Relevant</a><a data-sel="all">All</a><a data-sel="none">None</a></div>' : ''}
  <label class="small"><input type="checkbox" id="relOnly" ${relOnly ? 'checked' : ''}> show relevant tables only</label>
  <div class="tree">${srcs.map(s => `<div class="t1">&#9662; ${esc(s.connection)} <span class="pill neutral">${s.tables.length}</span></div>${s.tables.filter(t => !relOnly || maxRel(t) > 0).map(t => { const m = maxRel(t), k = keyOf(s, t); return `<div class="t2 ${sel === k ? 'on' : ''}" data-t="${esc(k)}" style="${cur.has(k) ? '' : 'opacity:.55'}"><span><input type="checkbox" data-pick="${esc(k)}" ${cur.has(k) ? 'checked' : ''} ${ed ? '' : 'disabled'} aria-label="Include ${esc(t.name)}"> ${esc(t.name)}</span>${m ? `<span class="pill ${m >= .7 ? 'ok' : 'neutral'}" title="Relevance to the requirement">${m}</span>` : '<span class="muted small">-</span>'}</div>`; }).join('')}`).join('')}</div>
  ${ed && pending ? '<div class="row" style="margin-top:8px"><button class="btn p" id="selSave">Save selection</button><button class="btn" id="selCancel">Cancel</button></div>' : ''}`;
}

function find(st) {
  for (const s of st.content.sources) for (const t of s.tables) if (s.connection + '.' + t.name === sel) return [s, t];
  return [null, null];
}

export function center(st) {
  const [s, t] = find(st);
  const total = st.content.sources.reduce((a, x) => a + x.tables.length, 0);
  const phi = st.content.sources.reduce((a, x) => a + x.tables.reduce((b, tb) => b + tb.columns.filter(c => c.classification === 'PHI').length, 0), 0);
  if (!t) return '<div class="empty">Select a table on the left.</div>';
  return `<div class="row wrap" style="margin-bottom:8px"><h2 style="margin:0">${esc(s.connection)}.${esc(t.name)}</h2><span class="pill neutral">${t.rows.toLocaleString()} rows</span><span class="pill neutral">read-only</span><span class="pill ai">AI sees: metadata only</span><span class="sp"></span><span class="muted small">${total} tables profiled &middot; ${phi} PHI columns tagged</span></div>
  <div class="tabs" id="ptabs">${[['columns', 'Columns'], ['keys', 'Keys and links'], ['relevance', 'Relevance']].map(([i, l]) => `<span data-p="${i}" class="${tab === i ? 'on' : ''}">${l}</span>`).join('')}</div><div style="padding-top:8px;max-height:calc(100vh - 400px);overflow:auto">${body(st, s, t)}</div>`;
}

function body(st, s, t) {
  if (tab === 'columns') return `<table class="tbl"><thead><tr><th>Column</th><th>Type</th><th>Null %</th><th>Distinct</th><th>Min</th><th>Max</th><th>Pattern</th><th>Class</th></tr></thead><tbody>${t.columns.map(c => `<tr title="${esc(c.cls_reason || '')}"><td class="bold">${esc(c.name)} ${c.pk_candidate ? '<span class="pill teal">key</span>' : ''}${c.fk_candidate ? `<span class="pill neutral" title="Foreign key candidate">fk</span>` : ''}</td><td class="muted">${esc(c.type)}</td><td>${c.null_pct}</td><td>${c.distinct.toLocaleString()}</td><td class="mono small">${esc((c.min || '').slice(0, 14))}</td><td class="mono small">${esc((c.max || '').slice(0, 14))}</td><td class="mono small">${esc(c.pattern)}</td><td>${st.editable ? `<select data-c="${esc(s.connection + '.' + t.name + '.' + c.name)}" aria-label="Classification of ${esc(c.name)}">${['PHI', 'PII', 'none', 'unclassified'].map(o => `<option ${o === c.classification ? 'selected' : ''}>${o}</option>`).join('')}</select>` : cls(c.classification)}</td></tr>`).join('')}</tbody></table>`;
  if (tab === 'keys') return `<p>Candidate keys: ${t.columns.filter(c => c.pk_candidate).map(c => `<span class="pill teal">${esc(c.name)}</span>`).join(' ') || 'none found'}</p><p>Foreign key candidates (same column name as a key elsewhere in this source):</p>${t.columns.filter(c => c.fk_candidate).map(c => `<div>${esc(c.name)} &rarr; <span class="mono">${esc(c.fk_candidate)}</span></div>`).join('') || '<p class="muted">None.</p>'}<p class="muted small">Freshness: ${esc(t.freshness || 'no timestamp column found')}</p>`;
  return `<table class="tbl"><thead><tr><th>Requirement entity</th><th>Relevance</th><th>Why</th></tr></thead><tbody>${Object.entries(t.relevance).map(([e, r]) => `<tr><td class="bold">${esc(e)}</td><td>${scoreBar(Math.round(r.score * 100))}</td><td class="muted">${esc(r.why)}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">This table does not match any requirement entity.</td></tr>'}</tbody></table>`;
}

export function bind(st) {
  $$('.tree .t2').forEach(e => e.onclick = ev => { if (ev.target.matches('input')) return; sel = e.dataset.t; st.ctx.reload(); });
  $$('[data-pick]').forEach(c => c.onchange = () => { pending = pending || savedSet(st); c.checked ? pending.add(c.dataset.pick) : pending.delete(c.dataset.pick); st.ctx.reload(); });
  $$('[data-sel]').forEach(a => a.onclick = () => {
    const all = st.content.sources.flatMap(s => s.tables.map(t => [keyOf(s, t), maxRel(t)]));
    pending = new Set(a.dataset.sel === 'all' ? all.map(x => x[0]) : a.dataset.sel === 'none' ? [] : all.filter(x => x[1] >= 0.3).map(x => x[0]));
    st.ctx.reload();
  });
  if ($('#selCancel')) $('#selCancel').onclick = () => { pending = null; st.ctx.reload(); };
  if ($('#selSave')) $('#selSave').onclick = async () => {
    if (!pending.size) { toast('Select at least one table', 'warn'); return; }
    if (await act(() => api(`/products/${st.pid}/profiling/selection`, { method: 'PUT', body: { keys: [...pending] } }), 'Selection saved. Later stages use only these tables.')) { pending = null; st.reload(); }
  };
  if ($('#relOnly')) $('#relOnly').onchange = e => { relOnly = e.target.checked; st.ctx.reload(); };
  $$('#ptabs span').forEach(e => e.onclick = () => { tab = e.dataset.p; st.ctx.reload(); });
  $$('select[data-c]').forEach(e => e.onchange = async () => { if (await act(() => api(`/products/${st.pid}/profiling/classify`, { method: 'POST', body: { key: e.dataset.c, value: e.value } }), 'Classification updated. It flows to the model, DDL and contract.')) st.reload(); });
}
