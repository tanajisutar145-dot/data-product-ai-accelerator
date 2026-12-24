import { api, esc, $, $$, act, toast, pill, codeBlock } from '../../lib.js';

export const exportFormats = [['ODCS YAML (open standard)', 'odcs'], ['Data Contract Specification YAML', 'dcs'], ['Contract (JSON)', 'json']];
export const generateLabel = 'Generate contract';
let mode = 'schema', fmt = 'odcs';
export const sections = [['design', 'Design input'], ['out', 'Generated contract']];
let part = sessionStorage.getItem('pf_contract_tab') === 'out' ? 'out' : 'design';
export const section = () => part;
export const setSection = k => { part = k; sessionStorage.setItem('pf_contract_tab', k); };

function f(st, k, label, type = 'input', hint = '') {
  const v = st.content.fields[k] ?? '';
  const val = Array.isArray(v) ? v.join(', ') : v;
  return `<label class="f"><span>${label}${hint ? ` <span class="muted">${hint}</span>` : ''}</span>${type === 'textarea' ? `<textarea data-f="${k}" rows="3" ${st.editable ? '' : 'disabled'}>${esc(val)}</textarea>` : `<input data-f="${k}" value="${esc(val)}" ${st.editable ? '' : 'disabled'}>`}</label>`;
}

export function center(st) {
  const doc = st.content.document;
  if (part === 'design') {
    const tile = (title, body) => `<div class="ds-tile ds-form"><b class="ds-head">${title}</b>${body}</div>`;
    st.content.fields.purpose ??= doc.description.purpose;     // contracts made before this field existed
    return `<div class="ds"><div class="small muted" style="margin-bottom:8px">Contract standard: <span class="pill teal">ODCS ${esc(doc.apiVersion)}</span> Open Data Contract Standard (Bitol, Linux Foundation).</div><div class="ds-body">
      ${tile('Fundamentals', f(st, 'purpose', 'Purpose', 'textarea') + f(st, 'domain', 'Domain') + f(st, 'tags', 'Tags (comma separated)') + f(st, 'limitations', 'Limitations', 'textarea'))}
      ${tile('SLA and freshness', f(st, 'freshness', 'Freshness', 'input', '(hourly, daily, weekly)') + f(st, 'availability', 'Availability') + f(st, 'retention', 'Retention'))}
      ${tile('Ownership', f(st, 'owner', 'Data owner (accountable)') + f(st, 'steward', 'Data steward (day to day)') + f(st, 'support', 'Support contact', 'input', '(email or channel)'))}
      ${tile('Terms and consumers', f(st, 'permitted_use', 'Permitted use', 'textarea') + f(st, 'consumers', 'Consumers') + f(st, 'access', 'How to get access', 'textarea'))}</div>
      ${st.editable ? '<div class="ds-foot"><button class="btn p sm" id="bSave">Save</button></div>' : ''}</div>`;
  }
  const schema = `<table class="tbl" style="margin-bottom:10px"><tbody>${[['Name', doc.name], ['Id', doc.id], ['Version', doc.version], ['Status', doc.status], ['Data product', doc.dataProduct]].map(([a, b]) => `<tr><td class="muted" style="width:140px">${a}</td><td>${esc(b)}</td></tr>`).join('')}</tbody></table>
    <p class="muted small">The schema comes from the data model. Change the model and regenerate to update it. ${doc.schema.length} objects.</p>${doc.schema.map(s => `<details><summary class="bold">${esc(s.name)} <span class="muted small">${s.properties.length} columns</span></summary><table class="tbl"><thead><tr><th>Column</th><th>Type</th><th>Req.</th><th>PK</th><th>Class.</th><th>Description</th></tr></thead><tbody>${s.properties.map(p => `<tr><td>${esc(p.name)}</td><td>${esc(p.logicalType)}</td><td>${p.required ? 'yes' : ''}</td><td>${p.primaryKey ? 'PK' : ''}</td><td>${p.classification ? `<span class="cls">${esc(p.classification.toUpperCase())}</span>` : ''}</td><td class="muted small">${esc(p.description)}</td></tr>`).join('')}</tbody></table></details>`).join('')}`;
  const text = `<div class="row" style="margin-bottom:6px"><span class="small muted">Format</span><select id="fmt"><option value="odcs" ${fmt === 'odcs' ? 'selected' : ''}>ODCS (Open Data Contract Standard)</option><option value="dcs" ${fmt === 'dcs' ? 'selected' : ''}>Data Contract Specification</option></select></div><div id="yml"><div class="muted">Loading...</div></div>`;
  return `<div class="row" style="margin-bottom:8px"><h2 style="margin:0">${esc(doc.name)} contract</h2> <span class="pill teal" title="Open Data Contract Standard">ODCS ${esc(doc.apiVersion)}</span><span class="sp"></span><div class="views"><span data-m="schema" class="${mode === 'schema' ? 'on' : ''}">Schema</span><span data-m="yaml" class="${mode === 'yaml' ? 'on' : ''}">YAML</span></div></div>${mode === 'schema' ? schema : text}`;
}

// Problems for the To do box; they are fixed on Design input
export const todos = st => (st.content.lint || []).map(x => ({ level: x.level, ref: x.path, msg: x.msg }));
export function openTodo() { setSection('design'); }

export async function bind(st) {
  $$('#mid .views span').forEach(e => e.onclick = () => { mode = e.dataset.m; st.ctx.reload(); });
  if ($('#bSave')) $('#bSave').onclick = async () => {
    const fields = {};
    $$('[data-f]').forEach(i => { fields[i.dataset.f] = i.dataset.f === 'tags' ? i.value.split(',').map(x => x.trim()).filter(Boolean) : i.value.trim(); });
    if (await act(() => api(`/products/${st.pid}/contract/fields`, { method: 'PUT', body: { fields } }), 'Contract updated')) st.reload();
  };
  if (part === 'out' && mode === 'yaml') {
    $('#fmt').onchange = e => { fmt = e.target.value; st.ctx.reload(); };
    const r = await api(`/products/${st.pid}/export?stage=contract&format=${fmt}&version=${st.a.version}`, { raw: true });
    $('#yml').innerHTML = codeBlock(await r.text());
  }
}
