// Stage 2: Sources. One stage, two views of it: the tables and their classification (profile), and what the product needs from them (mapping).
// The Datasets view is in mapping.js; this file adds the Data sources section and the Relationships view.
import { ready } from '../stage-ready.js';
import { api, esc, $, $$, act, scoreBar, modal, S } from '../../lib.js';
import * as mapping from './mapping.js';
import { mountPlatform, savePending } from './data-platform.js';

export const exportFormats = [['Datasets (YAML)', 'yaml'], ['Datasets (Excel)', 'xlsx'], ['Profile report (Excel)', 'profile'], ['Everything (JSON)', 'json']];
export const generateLabel = 'Profile and map sources';
export const emptyText = 'Reads your source systems (read-only), tags sensitive columns, then decides for every dataset the product needs whether to reuse, extend or create a table.';
// what to read is chosen on the Data sources tab, so there is no separate question before profiling
export async function onGenerate(st, doGen) { if (await savePending(st)) doGen(); }
export const sections = [['platform', 'Data sources'], ['spec', 'Discovery']];
let sec = sessionStorage.getItem('pf_src_tab') === 'spec' ? 'spec' : 'platform';
export const section = () => sec;
export const setSection = k => { sec = k; sessionStorage.setItem('pf_src_tab', k); };
export function empty(st) {
  // demo: the sources are already chosen, so the screen is just the ready card with its button
  const prepared = S.me.demo_new && st.prod.name.toLowerCase() === S.me.demo_new.name.toLowerCase();
  if (prepared) return ready(st, st.editor ? `<button class="btn p" id="bGen3">${generateLabel}</button>` : '');
  return `${st.editor ? `<div class="row" style="margin-bottom:8px"><span class="sp"></span><button class="btn p" id="bGen3">${generateLabel}</button></div>` : ''}<div id="dpHost"></div>${ready(st, '')}`;
}
let tab = 'datasets', showRejected = false;

export function center(st) {
  if (sec === 'platform') return '<div id="dpHost"></div>';
  const rels = st.content.profile.relationships || [];
  const live = rels.filter(r => r.status !== 'rejected').length;
  const tabs = [['datasets', `Table mapping (${st.content.mapping.datasets.length})`], ['relationships', `Relationships (${live})`]];
  const bar = `<div class="tabs" id="stabs" style="margin-bottom:10px">${tabs.map(([i, l]) => `<span data-s="${i}" class="${tab === i ? 'on' : ''}">${l}</span>`).join('')}</div>`;
  return bar + `<div class="scrollbox">${tab === 'relationships' ? relationships(st, rels) : mapping.center(st)}</div>`;
}

// Likely joins between source tables, with the evidence. Every join in the list goes to the data model; a person removes the wrong ones.
function relationships(st, rels) {
  const ed = st.editable;
  const rank = r => (r.added ? 2 : r.edited ? 1 : r.confidence);          // weakest AI guesses first
  const shown = rels.filter(r => showRejected || r.status !== 'rejected').sort((a, b) => rank(a) - rank(b));
  const origin = r => (r.added ? '<span class="pill teal">Added</span>' : r.edited ? '<span class="pill teal">Edited</span>' : '<span class="pill neutral">AI proposed</span>');
  const confidence = r => (r.edited && !r.confidence ? '<span class="muted">-</span>' : `${scoreBar(Math.round(r.confidence * 100))}${r.confidence < 0.6 ? ' <span class="pill in_review" title="Low confidence: check before approving">Check</span>' : ''}`);
  return `<div class="row wrap" style="margin-bottom:8px;gap:12px"><span class="muted small">Every relationship listed goes to the data model. Remove the wrong ones; approving the stage signs them off. Only counts of matching values are kept, never the values.</span><span class="sp"></span>
    <label class="small"><input type="checkbox" id="relRej" ${showRejected ? 'checked' : ''}> show removed</label>${ed ? '<button class="btn sm" id="relAdd">+ Add relationship</button>' : ''}</div>
  <table class="tbl"><thead><tr><th>From</th><th>To</th><th>Relation type</th><th>Confidence</th><th>Evidence</th><th>Origin</th>${ed ? '<th></th>' : ''}</tr></thead><tbody>${shown.map(r => { const gone = r.status === 'rejected'; return `<tr style="${gone ? 'opacity:.55' : ''}">
    <td class="mono">${side(st, r, 'from', ed && !gone)}</td><td class="mono">${side(st, r, 'to', ed && !gone)}</td><td class="small">${kind(r, ed && !gone)}</td>
    <td class="nowrap">${confidence(r)}</td><td class="small muted">${esc(r.why)}</td><td>${origin(r)}${gone ? '<div class="small muted">removed</div>' : ''}</td>
    ${ed ? `<td>${gone ? `<button class="btn sm" data-rel="${esc(r.id)}" data-to="proposed">Restore</button>` : `<button class="fm-btn del" data-rel="${esc(r.id)}" data-to="rejected" title="Remove">&#10005;</button>`}</td>` : ''}</tr>`; }).join('') || `<tr><td colspan="7" class="muted">${rels.length ? 'Everything is removed. Tick show removed to see it.' : 'No relationships found. Add one, or profile again.'}</td></tr>`}</tbody></table>`;
}

// a join the AI missed
async function addRelationship(st) {
  const sources = st.content.profile.sources;
  const cols = name => sources.find(x => x.connection === name).tables.map(t => `<optgroup label="${esc(t.name)}">${t.columns.map(c => `<option>${esc(`${t.name}.${c.name}`)}</option>`).join('')}</optgroup>`).join('');
  const r = await modal({
    title: 'Add relationship', wide: true,
    body: `<label class="f"><span>Source</span><select id="rSrc">${sources.map(x => `<option>${esc(x.connection)}</option>`).join('')}</select></label>
      <label class="f"><span>From</span><select id="rFrom">${cols(sources[0].connection)}</select></label>
      <label class="f"><span>To</span><select id="rTo">${cols(sources[0].connection)}</select></label>
      <label class="f"><span>Relation type</span><select id="rType">${TYPES.map(v => `<option ${v === 'many-to-one' ? 'selected' : ''}>${v}</option>`).join('')}</select></label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, collect: o => ({ connection: $('#rSrc', o).value, from_ref: $('#rFrom', o).value, to_ref: $('#rTo', o).value, cardinality: $('#rType', o).value }) }],
    onMount: o => { $('#rSrc', o).onchange = e => { $('#rFrom', o).innerHTML = $('#rTo', o).innerHTML = cols(e.target.value); }; },
  });
  if (r && await act(() => api(`/products/${st.pid}/profiling/relationship`, { method: 'POST', body: r }), 'Relationship added')) st.reload();
}

const TYPES = ['one-to-one', 'one-to-many', 'many-to-one', 'many-to-many'];

// one end of a join: a dropdown of every column in that source
function side(st, r, end, ed) {
  const value = `${r[end + '_table']}.${r[end + '_column']}`;
  if (!ed) return esc(value);
  const tables = st.content.profile.sources.filter(s => s.connection === r.connection).flatMap(s => s.tables);
  return `<select data-end="${end}" data-id="${esc(r.id)}" aria-label="${end} column">${tables.map(t => `<optgroup label="${esc(t.name)}">${t.columns.map(c => `<option ${`${t.name}.${c.name}` === value ? 'selected' : ''}>${esc(`${t.name}.${c.name}`)}</option>`).join('')}</optgroup>`).join('')}</select>`;
}

function kind(r, ed) {
  if (!ed) return esc(r.cardinality);
  const rec = r.ai_cardinality || r.cardinality;
  return `<select data-type="${esc(r.id)}" aria-label="Relation type">${TYPES.map(v => `<option value="${v}" ${v === r.cardinality ? 'selected' : ''}>${v}${v === rec ? ' (recommended)' : ''}</option>`).join('')}</select>`;
}

export async function bind(st) {
  if (!st.a || sec === 'platform') { if ($('#dpHost')) await mountPlatform($('#dpHost'), st); return; }
  $$('#stabs span').forEach(e => e.onclick = () => { tab = e.dataset.s; st.ctx.reload(); });
  if ($('#relRej')) $('#relRej').onchange = e => { showRejected = e.target.checked; st.ctx.reload(); };
  $$('[data-rel]').forEach(b => b.onclick = async () => { if (await act(() => api(`/products/${st.pid}/profiling/relationship`, { method: 'PUT', body: { id: b.dataset.rel, status: b.dataset.to } }))) st.reload(); });
  const saveRel = async (id, change) => {
    const r = st.content.profile.relationships.find(x => x.id === id);
    const body = { id, from_ref: `${r.from_table}.${r.from_column}`, to_ref: `${r.to_table}.${r.to_column}`, cardinality: r.cardinality, ...change };
    if (await act(() => api(`/products/${st.pid}/profiling/relationship/edit`, { method: 'PUT', body }), 'Relationship saved')) st.reload(); else st.ctx.reload();
  };
  if ($('#relAdd')) $('#relAdd').onclick = () => addRelationship(st);
  $$('[data-end]').forEach(e => e.onchange = () => saveRel(e.dataset.id, { [e.dataset.end + '_ref']: e.value }));
  $$('[data-type]').forEach(e => e.onchange = () => saveRel(e.dataset.type, { cardinality: e.value }));
  if (tab === 'datasets') return mapping.bind(st);
}
