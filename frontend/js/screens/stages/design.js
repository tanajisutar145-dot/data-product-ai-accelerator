// Data model > Design panel: the modelling choices in one place, prefilled from the current model. Changes are collected and sent with Apply.
import { api, esc, $, $$, act, modal } from '../../lib.js';

const TYPES = ['string', 'integer', 'bigint', 'decimal', 'boolean', 'date', 'timestamp'];
const SENSITIVITY = ['PHI', 'PII', 'none', 'unclassified'];
let draft = null;                    // { key, audit, entities: {id: {history, grain, columns}} } = changes not applied yet

const has = (e, pattern) => (e.patterns || []).some(p => p.id === pattern);
const keyOf = st => `${st.pid}:${st.a.version}`;
const pending = st => (draft && draft.key === keyOf(st) ? draft : (draft = { key: keyOf(st), audit: null, entities: {} }));
const change = (st, id) => (pending(st).entities[id] ||= {});
const dirty = st => pending(st).audit !== null || Object.keys(pending(st).entities).length > 0;
const tag = t => `<span class="pill ${t === 'edited' ? 'teal' : 'neutral'}">${t}</span>`;

// shown in the tab bar, left of Regenerate
export function modelType(st) {
  return `<label class="small bold">Model type <select id="mStrat" ${st.editable ? '' : 'disabled'} title="Changing the type builds the model again">
    ${[['kimball', 'Kimball star schema'], ['data_vault', 'Data Vault 2.0'], ['normalised', 'Normalised (3NF)']].map(([k, v]) => `<option value="${k}" ${(st.content.style || 'kimball') === k ? 'selected' : ''}>${v}</option>`).join('')}</select></label>`;
}

export function panel(st) {
  const m = st.content, d = pending(st), ed = st.editable, dis = ed ? '' : 'disabled';
  const audit = d.audit ?? m.design?.audit ?? m.entities.every(e => has(e, 'audit-columns'));
  const row = e => {
    const saved = m.design?.entities?.[e.id] || {}, now = d.entities[e.id] || {};
    const history = now.history || (has(e, 'scd2') ? 'scd2' : 'scd1');
    const from = now.history || saved.history ? 'edited' : has(e, 'scd2') ? 'suggested' : 'default';
    const choice = e.type === 'dimension'
      ? `<select data-hist="${esc(e.id)}" aria-label="History of ${esc(e.physical_name)}" ${dis}><option value="scd1" ${history === 'scd1' ? 'selected' : ''}>Overwrite (SCD1)</option><option value="scd2" ${history === 'scd2' ? 'selected' : ''}>Keep history (SCD2)</option></select> ${tag(from)}`
      : `<span class="small muted" title="History versions are chosen on dimension tables only">not applicable</span>`;
    return `<tr><td class="mono bold">${esc(e.physical_name)}${d.entities[e.id] ? ' *' : ''}</td><td class="small">${esc(e.type)}</td><td>${choice}</td><td><button class="btn sm" data-cols="${esc(e.id)}">Attributes (${e.attributes.length})</button></td></tr>`;
  };
  const dims = m.entities.some(e => e.type === 'dimension');
  return `<div class="ds"><div class="ds-steps">
    <div class="ds-step"><b class="ds-head">Model</b><div class="ds-row ds-top">
      <label class="small bold">Model type <select id="dsStrat" ${dis} title="Changing the type builds the model again">${[['kimball', 'Kimball star schema'], ['data_vault', 'Data Vault 2.0'], ['normalised', 'Normalised (3NF)']].map(([k, v]) => `<option value="${k}" ${(m.style || 'kimball') === k ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label class="small"><input type="checkbox" id="dsAudit" ${audit ? 'checked' : ''} ${dis}> Audit columns on all tables</label>
      <span class="sp"></span><span id="tplbox"></span></div></div>
    <div class="ds-step"><b class="ds-head">Tables and history</b><table class="tbl"><thead><tr><th>Table</th><th>Type</th><th>History</th><th></th></tr></thead><tbody>${m.entities.map(row).join('')}</tbody></table>
      ${ed && dims ? '<div class="ds-line"><span class="small muted">History for all dimensions</span><button class="btn sm" data-all-hist="scd1">Overwrite</button><button class="btn sm" data-all-hist="scd2">Keep history</button></div>' : ''}</div></div>
    ${ed && dirty(st) ? '<div class="ds-foot ds-apply"><span class="small muted">Changes marked * are not applied yet.</span><span class="ds-line"><a id="dsReset">Discard</a><button class="btn p sm" id="dsApply">Apply</button></span></div>' : ''}</div>`;
}

export function bindPanel(st) {
  const redraw = () => st.ctx.reload();
  $$('[data-all-hist]').forEach(a => a.onclick = () => { st.content.entities.filter(e => e.type === 'dimension').forEach(e => { change(st, e.id).history = a.dataset.allHist; }); redraw(); });
  $$('[data-hist]').forEach(e => e.onchange = () => { change(st, e.dataset.hist).history = e.value; redraw(); });
  $$('[data-cols]').forEach(b => b.onclick = () => columns(st, b.dataset.cols));
  if ($('#dsAudit')) $('#dsAudit').onchange = e => { pending(st).audit = e.target.checked; redraw(); };
  if ($('#dsReset')) $('#dsReset').onclick = () => { draft = null; redraw(); };
  if ($('#dsApply')) $('#dsApply').onclick = async () => {
    const d = pending(st);
    if (await act(() => api(`/products/${st.pid}/model/design`, { method: 'PUT', body: { audit: d.audit, entities: d.entities } }), 'Model updated')) { draft = null; st.reload(); }
  };
}

// one table's columns: include, type, key, keep history or overwrite, sensitivity
async function columns(st, id) {
  const e = st.content.entities.find(x => x.id === id), now = pending(st).entities[id] || {}, ed = st.editable, dis = ed ? '' : 'disabled';
  const saved = st.content.design?.entities?.[id]?.columns || {};
  const history = (now.history || (has(e, 'scd2') ? 'scd2' : 'scd1')) === 'scd2';
  const list = [...e.attributes.map(a => ({ ...a, include: true })), ...(e.excluded || []).map(a => ({ ...a, include: false }))].map(a => ({ ...a, ...(now.columns?.[a.name] || {}) }));
  const pick = (field, a, values, current, label = v => v) => `<select data-f="${field}" ${dis}>${values.map(v => `<option value="${v}" ${v === current ? 'selected' : ''}>${label(v)}</option>`).join('')}</select>`;
  const row = a => {
    const locked = a.key_role === 'primary' || a.key_role === 'foreign' || a.key_role === 'business';
    const key = a.key_role === 'primary' ? 'Primary' : a.key_role === 'foreign' ? 'Foreign' : pick('key_role', a, ['', 'business'], a.key_role || '', v => (v ? 'Business' : '-'));
    const onChange = history && !a.key_role && !a.pattern ? pick('on_change', a, ['history', 'overwrite'], a.on_change || 'history', v => (v === 'history' ? 'Keep history' : 'Overwrite')) : '<span class="muted">-</span>';
    return `<tr data-name="${esc(a.name)}"><td><input type="checkbox" data-f="include" ${a.include ? 'checked' : ''} ${locked || !ed ? 'disabled' : ''} aria-label="Include ${esc(a.name)}"></td>
      <td class="mono">${esc(a.name)}${saved[a.name] || now.columns?.[a.name] ? ` ${tag('edited')}` : ''}</td><td>${pick('type', a, [...new Set([a.type, ...TYPES])], a.type)}</td><td>${key}</td><td>${onChange}</td>
      <td>${pick('classification', a, SENSITIVITY, a.classification || 'none')}</td><td class="small muted">${a.source ? esc(`${a.source.table}.${a.source.column}`) : a.pattern ? esc(a.pattern) : 'generated'}</td></tr>`;
  };
  const changed = {};
  const r = await modal({
    title: `${e.physical_name}: attributes`, wide: true,
    body: `<div class="row wrap" style="gap:12px;margin-bottom:8px"><input id="colQ" placeholder="Search attributes">${ed ? `<a data-all="1">Select all</a><a data-all="0">none</a>${history ? '<a data-oc="history">keep history for all</a><a data-oc="overwrite">overwrite all</a>' : ''}` : ''}</div>
      <div style="max-height:55vh;overflow:auto"><table class="tbl"><thead><tr><th>Include</th><th>Attribute</th><th>Type</th><th>Key</th><th>On change</th><th>Sensitivity</th><th>Source</th></tr></thead><tbody id="colRows">${list.map(row).join('')}</tbody></table></div>
      ${ed ? `<div class="row wrap" style="gap:8px;margin-top:10px"><b class="small">Add attribute</b><input id="newName" placeholder="name (snake_case)"><select id="newType">${TYPES.map(t => `<option>${t}</option>`).join('')}</select>
        <select id="newClass">${['none', 'PHI', 'PII'].map(t => `<option>${t}</option>`).join('')}</select><input id="newDesc" placeholder="description" style="flex:1;min-width:160px"></div>` : ''}`,
    buttons: ed ? [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ add: { name: $('#newName', o).value.trim(), type: $('#newType', o).value, classification: $('#newClass', o).value, description: $('#newDesc', o).value.trim() } }) }] : [{ label: 'Close', value: null }],
    onMount: o => {
      const note = el => { const name = el.closest('tr').dataset.name; (changed[name] ||= {})[el.dataset.f] = el.type === 'checkbox' ? el.checked : el.value; };
      $$('[data-f]', o).forEach(el => el.onchange = () => note(el));
      $('#colQ', o).oninput = ev => { const q = ev.target.value.toLowerCase(); $$('#colRows tr', o).forEach(tr => { tr.style.display = tr.dataset.name.toLowerCase().includes(q) ? '' : 'none'; }); };
      $$('[data-all]', o).forEach(a => a.onclick = () => $$('[data-f="include"]:not(:disabled)', o).forEach(b => { b.checked = a.dataset.all === '1'; note(b); }));
      $$('[data-oc]', o).forEach(a => a.onclick = () => $$('[data-f="on_change"]', o).forEach(s => { s.value = a.dataset.oc; note(s); }));
    },
  });
  if (!r) return;
  if (Object.keys(changed).length) {
    const d = change(st, id);
    d.columns ||= {};
    for (const [name, c] of Object.entries(changed)) d.columns[name] = { ...(d.columns[name] || {}), ...c };
  }
  if (r.add?.name && await act(() => api(`/products/${st.pid}/model`, { method: 'PATCH', body: { ops: [{ op: 'add_attribute', entity: id, attribute: r.add }] } }), 'Attribute added')) return st.reload();
  st.ctx.reload();
}
