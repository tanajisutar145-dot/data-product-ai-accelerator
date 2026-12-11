import { api, esc, $, $$, act, toast, pill, codeBlock } from '../../lib.js';

export const exportFormats = [['ODCS YAML (open standard)', 'odcs'], ['Data Contract Specification YAML', 'dcs'], ['Contract (JSON)', 'json']];
export const leftTitle = 'Sections';
export const leftWidth = '200px';
export const generateLabel = 'Generate contract';
let sec = 'fundamentals', mode = 'form', fmt = 'odcs';
const SECTIONS = [['fundamentals', 'Fundamentals'], ['schema', 'Schema'], ['sla', 'SLA and freshness'], ['owner', 'Ownership'], ['terms', 'Terms and consumers']];

export function left(st) { return `<div class="tree">${SECTIONS.map(([i, l]) => `<div class="t2 ${sec === i ? 'on' : ''}" data-s="${i}"><span>${l}</span></div>`).join('')}</div><p class="small muted" style="margin-top:10px">Data quality rules are authored in your rule engine. They are out of scope here.</p>`; }

function f(st, k, label, type = 'input', hint = '') {
  const v = st.content.fields[k] ?? '';
  const val = Array.isArray(v) ? v.join(', ') : v;
  return `<label class="f"><span>${label}${hint ? ` <span class="muted">${hint}</span>` : ''}</span>${type === 'textarea' ? `<textarea data-f="${k}" rows="3" ${st.editable ? '' : 'disabled'}>${esc(val)}</textarea>` : `<input data-f="${k}" value="${esc(val)}" ${st.editable ? '' : 'disabled'}>`}</label>`;
}

export function center(st) {
  const doc = st.content.document;
  const form = {
    fundamentals: `<h3>Fundamentals</h3><table class="tbl"><tbody>${[['Name', doc.name], ['Id', doc.id], ['Version', doc.version], ['Status', doc.status], ['Data product', doc.dataProduct]].map(([a, b]) => `<tr><td class="muted" style="width:140px">${a}</td><td>${esc(b)}</td></tr>`).join('')}</tbody></table>${f(st, 'domain', 'Domain')}${f(st, 'tags', 'Tags (comma separated)')}${f(st, 'limitations', 'Limitations', 'textarea')}`,
    schema: `<h3>Schema (from the canonical model)</h3><p class="muted small">Read-only here. Change the model and regenerate to update it. ${doc.schema.length} objects.</p>${doc.schema.map(s => `<details><summary class="bold">${esc(s.name)} <span class="muted small">${s.properties.length} columns</span></summary><table class="tbl"><thead><tr><th>Column</th><th>Type</th><th>Req.</th><th>PK</th><th>Class.</th><th>Description</th></tr></thead><tbody>${s.properties.map(p => `<tr><td>${esc(p.name)}</td><td>${esc(p.logicalType)}</td><td>${p.required ? 'yes' : ''}</td><td>${p.primaryKey ? 'PK' : ''}</td><td>${p.classification ? `<span class="cls">${esc(p.classification.toUpperCase())}</span>` : ''}</td><td class="muted small">${esc(p.description)}</td></tr>`).join('')}</tbody></table></details>`).join('')}`,
    sla: `<h3>SLA and freshness</h3>${f(st, 'freshness', 'Freshness', 'input', '(hourly, daily, weekly)')}${f(st, 'availability', 'Availability')}${f(st, 'retention', 'Retention')}`,
    owner: `<h3>Ownership</h3>${f(st, 'owner', 'Data owner (accountable)')}${f(st, 'steward', 'Data steward (day to day)')}`,
    terms: `<h3>Terms and consumers</h3>${f(st, 'permitted_use', 'Permitted use', 'textarea')}${f(st, 'consumers', 'Consumers')}`,
  }[sec];
  const text = `<div class="row" style="margin-bottom:6px"><span class="small muted">Format</span><select id="fmt"><option value="odcs" ${fmt === 'odcs' ? 'selected' : ''}>ODCS (Open Data Contract Standard)</option><option value="dcs" ${fmt === 'dcs' ? 'selected' : ''}>Data Contract Specification</option></select></div><div id="yml"><div class="muted">Loading...</div></div>`;
  return `<div class="row" style="margin-bottom:8px"><h2 style="margin:0">${esc(st.content.document.name)} contract</h2><span class="sp"></span><div class="views"><span data-m="form" class="${mode === 'form' ? 'on' : ''}">Form</span><span data-m="yaml" class="${mode === 'yaml' ? 'on' : ''}">YAML</span></div>${mode === 'form' && st.editable && sec !== 'schema' ? '<button class="btn p" id="bSave">Save</button>' : ''}</div>${mode === 'form' ? form : text}`;
}

export const rightTabs = [{
  id: 'lint', label: 'Validation',
  render(st) {
    const l = st.content.lint;
    return `<div class="banner ${l.some(x => x.level === 'error') ? 'err' : l.length ? 'warn' : 'ok'}">${l.length ? `${l.filter(x => x.level === 'error').length} error(s), ${l.filter(x => x.level !== 'error').length} warning(s)` : 'The contract passes validation.'}</div>${l.map(x => `<div class="qcard ${x.level === 'error' ? 'blocking' : ''}"><div class="row">${pill(x.level === 'error' ? 'failed' : 'in_review', x.level)}<span class="mono small">${esc(x.path)}</span></div><div class="t">${esc(x.msg)}</div></div>`).join('')}<p class="muted small">Lint checks required fields, owner, SLA, descriptions and sensitive columns against the selected standard.</p>`;
  },
}];

export async function bind(st) {
  $$('.tree .t2').forEach(e => e.onclick = () => { sec = e.dataset.s; mode = 'form'; st.ctx.reload(); });
  $$('#mid .views span').forEach(e => e.onclick = () => { mode = e.dataset.m; st.ctx.reload(); });
  if ($('#bSave')) $('#bSave').onclick = async () => {
    const fields = {};
    $$('[data-f]').forEach(i => { fields[i.dataset.f] = i.dataset.f === 'tags' ? i.value.split(',').map(x => x.trim()).filter(Boolean) : i.value.trim(); });
    if (await act(() => api(`/products/${st.pid}/contract/fields`, { method: 'PUT', body: { fields } }), 'Contract updated')) st.reload();
  };
  if (mode === 'yaml') {
    $('#fmt').onchange = e => { fmt = e.target.value; st.ctx.reload(); };
    const r = await api(`/products/${st.pid}/export?stage=contract&format=${fmt}&version=${st.a.version}`, { raw: true });
    $('#yml').innerHTML = codeBlock(await r.text());
  }
}
