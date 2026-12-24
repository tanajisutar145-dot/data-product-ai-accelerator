// Source Discovery > Data sources: one row per source (platform, connection, database, schema, table prefix, tables).
import { api, esc, $, $$, act, modal } from '../../lib.js';

const KIND = { snowflake: 'Snowflake', databricks: 'Databricks', sqlite: 'SQLite', csv: 'CSV folders' };
const WAREHOUSE = ['snowflake', 'databricks'];
let draft = null;                    // { pid, rows, dirty }
const cache = new Map();             // one catalog request per connection, database and schema

const blank = c => ({ connection_id: c.id, database: '', schemas: c.schema ? [c.schema] : [], prefix: '', tables: [] });
const keyOf = r => `${r.connection_id}|${r.database}|${r.schemas.join(',')}`;

async function save(st) {
  const r = await act(() => api(`/products/${st.pid}/platform`, { method: 'PUT', body: { sources: draft.rows } }), 'Sources saved');
  if (r) draft.dirty = false;
  return !!r;
}

// called before profiling, so an unsaved choice is not ignored
export async function savePending(st) {
  return !draft || draft.pid !== st.pid || !draft.dirty ? true : save(st);
}

export async function mountPlatform(root, st) {
  const view = await api(`/products/${st.pid}/platform`);
  const conns = view.connections, byId = id => conns.find(c => c.id === id);
  const canEdit = st.editor && !['in_review', 'locked'].includes(st.state) && !st.viewingOld;
  if (!conns.length) { root.innerHTML = '<div class="empty"><h3>No source connection yet</h3><p>An Admin adds one under Admin, on the Platforms tab.</p></div>'; return; }
  if (!draft || draft.pid !== st.pid || !draft.dirty) {
    const saved = view.selection ? view.selection.sources : conns.map(blank);
    // one schema per row
    const rows = saved.filter(r => byId(r.connection_id)).flatMap(r => (r.schemas.length ? r.schemas : ['']).map(s => ({ connection_id: r.connection_id, database: r.database || '', schemas: s ? [s] : [], prefix: r.prefix || '', tables: [...r.tables] })));
    draft = { pid: st.pid, rows, dirty: false };
  }
  const kinds = [...new Set(conns.map(c => c.kind))];
  const dis = canEdit ? '' : 'disabled';
  const touch = () => { draft.dirty = true; draw(); };

  function catalog(r) {
    const key = keyOf(r), hit = cache.get(key);
    if (hit) return hit;
    cache.set(key, { loading: true });
    api(`/products/${st.pid}/platform/catalog?connection_id=${r.connection_id}&database=${encodeURIComponent(r.database)}&schemas=${encodeURIComponent(r.schemas.join(','))}`)
      .then(x => { cache.set(key, x); draw(); }, e => { cache.set(key, { error: e.message, databases: [], schemas: [], tables: [] }); draw(); });
    return cache.get(key);
  }

  const matching = (r, x) => (x.tables || []).filter(t => t.toLowerCase().startsWith(r.prefix.toLowerCase()));
  const chosen = (r, x) => (r.tables.length ? r.tables.length : matching(r, x).length);
  const select = (attr, i, values, current, label = v => v) => `<select data-${attr}="${i}" ${dis}>${values.map(v => `<option value="${esc(v)}" ${v === current ? 'selected' : ''}>${esc(label(v))}</option>`).join('')}</select>`;

  function row(r, i) {
    const c = byId(r.connection_id), wh = WAREHOUSE.includes(c.kind), x = catalog(r);
    const database = r.database || c.database, schema = r.schemas[0] || '';
    const dbs = [...new Set([database, ...(x.databases || [])])].filter(Boolean);
    const schemas = [...new Set([schema, ...(x.schemas || [])])].filter(Boolean);
    const total = (x.tables || []).length;
    const count = x.loading ? '<span class="muted small">Reading...</span>' : x.error ? `<span class="pill failed" title="${esc(x.error)}">could not read</span>` : wh && !schema ? '<span class="muted small">pick a schema</span>'
      : `<button class="btn sm" data-tables="${i}">${r.tables.length || r.prefix ? `${chosen(r, x)} of ${total}` : `All (${total})`} &#9662;</button>`;
    return `<tr><td>${select('kind', i, kinds, c.kind, k => KIND[k] || k)}</td>
      <td>${select('conn', i, conns.filter(k => k.kind === c.kind).map(k => k.id), c.id, id => byId(id).name)}</td>
      <td>${wh ? `<div class="dp-ds">${select('db', i, dbs, database)}<span class="muted">.</span>${select('schema', i, schema ? schemas : ['', ...schemas], schema, v => v || 'Pick a schema')}</div>` : `<span class="mono small">${esc(c.location || '-')}</span>`}</td>
      <td><input type="text" data-prefix="${i}" value="${esc(r.prefix)}" placeholder="all" ${dis} aria-label="Table prefix"></td>
      <td class="nowrap">${count}</td>
      <td>${canEdit ? `<button class="fm-btn del" data-drop="${i}" title="Remove this source">&#10005;</button>` : ''}</td></tr>`;
  }

  // popup: search and tick tables; "all" keeps the prefix rule
  async function pickTables(i) {
    const r = draft.rows[i], x = cache.get(keyOf(r)), list = matching(r, x), on = new Set(r.tables.length ? r.tables : list);
    const res = await modal({
      title: 'Tables to read', wide: true,
      body: `<label class="row" style="margin-bottom:6px"><input type="checkbox" id="tpAll" ${r.tables.length ? '' : 'checked'} ${dis}> <b>${r.prefix ? `Every table starting with "${esc(r.prefix)}"` : 'Every table'}</b> <span class="muted small">including ones added later</span></label>
        <input id="tpQ" placeholder="Search" style="width:100%;margin-bottom:6px">
        <div class="dp-pick">${list.map(t => `<label data-t="${esc(t.toLowerCase())}"><input type="checkbox" value="${esc(t)}" ${on.has(t) ? 'checked' : ''} ${dis}> ${esc(t)}</label>`).join('') || '<span class="muted">No table starts with this prefix.</span>'}</div>`,
      buttons: canEdit ? [{ label: 'Cancel', value: null }, { label: 'OK', primary: true, collect: o => {
        if ($('#tpAll', o).checked) return { tables: [] };
        const tables = $$('.dp-pick input:checked', o).map(e => e.value);
        return tables.length ? { tables } : undefined;
      } }] : [{ label: 'Close', value: null }],
      onMount: o => {
        $('#tpQ', o).oninput = e => { const q = e.target.value.toLowerCase(); $$('.dp-pick label', o).forEach(l => { l.style.display = l.dataset.t.includes(q) ? '' : 'none'; }); };
        $$('.dp-pick input', o).forEach(b => b.onchange = () => { $('#tpAll', o).checked = false; });
        $('#tpAll', o).onchange = e => { if (e.target.checked) $$('.dp-pick input', o).forEach(b => { b.checked = true; }); };
      },
    });
    if (res) { r.tables = res.tables; touch(); }
  }

  function draw() {
    if (!root.isConnected) return;
    const tables = draft.rows.reduce((a, r) => a + chosen(r, cache.get(keyOf(r)) || {}), 0);
    const done = Object.values(view.profiled).reduce((a, n) => a + n, 0);
    const body = draft.rows.map(row).join('');
    root.innerHTML = `${canEdit ? `<div class="row wrap" style="gap:8px;margin-bottom:8px"><span class="sp"></span><button class="btn" id="dpSave" ${draft.dirty && draft.rows.length ? '' : 'disabled'}>Save selection</button></div>` : ''}<div class="card"><table class="tbl dp-tbl"><thead><tr><th>Platform</th><th>Connection</th><th>Database / schema</th><th>Table prefix</th><th>Tables</th><th></th></tr></thead>
        <tbody>${body || '<tr><td colspan="6" class="muted">No source yet. Add a row.</td></tr>'}</tbody></table></div>
      <div class="row wrap" style="gap:12px;margin-top:10px">${canEdit ? '<button class="btn sm" id="dpAdd">+ Add row</button>' : ''}
        <span class="small muted">${draft.rows.length} source(s) &middot; ${tables} table(s) selected${done ? ` &middot; ${done} profiled last time` : ''} &middot; read-only</span></div>
      <p class="small muted">Platforms and passwords are set up in <a href="#/admin">Admin</a>.</p>`;

    const set = (i, patch) => { Object.assign(draft.rows[i], patch); touch(); };
    $$('[data-kind]', root).forEach(e => e.onchange = () => { draft.rows[e.dataset.kind] = blank(conns.find(c => c.kind === e.value)); touch(); });
    $$('[data-conn]', root).forEach(e => e.onchange = () => { draft.rows[e.dataset.conn] = blank(byId(+e.value)); touch(); });
    $$('[data-db]', root).forEach(e => e.onchange = () => set(e.dataset.db, { database: e.value, schemas: [], tables: [] }));
    $$('[data-schema]', root).forEach(e => e.onchange = () => set(e.dataset.schema, { schemas: e.value ? [e.value] : [], tables: [] }));
    $$('[data-prefix]', root).forEach(e => e.onchange = () => set(e.dataset.prefix, { prefix: e.value.trim(), tables: [] }));
    $$('[data-tables]', root).forEach(e => e.onclick = () => pickTables(+e.dataset.tables));
    $$('[data-drop]', root).forEach(e => e.onclick = () => { draft.rows.splice(+e.dataset.drop, 1); touch(); });
    if ($('#dpAdd', root)) $('#dpAdd', root).onclick = () => { draft.rows.push(blank(conns[0])); touch(); };
    if ($('#dpSave', root)) $('#dpSave', root).onclick = async () => { if (await save(st)) draw(); };
  }
  draw();
}
