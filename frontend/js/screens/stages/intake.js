import { api, esc, $, $$, act, toast, isEditor } from '../../lib.js';

export const exportFormats = [['Requirement spec (JSON)', 'json']];
export const leftTitle = 'Requirement document';
export const leftWidth = '300px';
export const generateLabel = 'Extract from document';

export function empty(st) {
  if (!st.editor) return '<div class="empty"><h3>No requirement uploaded yet</h3><p>An Architect uploads the requirement document to start this data product.</p></div>';
  return `<div class="empty" style="max-width:640px;margin:0 auto"><h3>Start with the requirement document</h3>
  <p>Upload a Word, PDF, text or Markdown file. The AI extracts purpose, entities, measures, grain, latency and sensitivity, then asks you about every gap. Each extracted item links back to its source paragraph.</p>
  <div class="row" style="justify-content:center;gap:10px"><label class="btn p" style="cursor:pointer">Upload document<input type="file" id="fUp" accept=".docx,.pdf,.txt,.md" class="hide"></label><button class="btn" id="bPaste">Paste text</button>${st.prod.template_pack ? '<button class="btn" id="bSample">Use sample requirement</button>' : ''}</div>
  <p class="muted small" style="margin-top:14px">Accepted: .docx, .pdf (text), .txt, .md. The sample is a hospital readmissions requirement used in the demo.</p></div>`;
}

export function left(st) {
  const paras = st.content.document ? st.content.document.paragraphs : [];
  const cited = new Set(Object.values(st.content.cites || {}).flatMap(v => typeof v === 'object' ? Object.values(v) : [v]));
  return `<div class="muted small" style="margin-bottom:6px">${esc(st.content.document?.name || '')}. Highlighted paragraphs were used by the AI.</div><div class="doc">${paras.map(p => `<p id="par-${p.id}" class="${cited.has(p.id) ? 'cited' : ''}"><span class="muted small">${p.id}</span><br>${esc(p.text).replace(/\n/g, '<br>')}</p>`).join('')}</div>`;
}

const FIELDS = [['purpose', 'Purpose', 'textarea'], ['grain', 'Grain (one row per)', 'text'], ['consumers', 'Consumers', 'text'], ['latency', 'Refresh / latency', 'text'], ['retention', 'Retention', 'text'], ['sensitivity', 'Sensitivity (PHI, PII)', 'text']];

export function center(st) {
  const s = st.content.spec, c = st.content.cites || {}, ro = st.editable ? '' : 'disabled';
  const cite = k => { const v = c[k]; return v && typeof v === 'string' ? `<a class="small" data-cite="${v}" title="Show source paragraph">source ${v}</a>` : (s[k] ? '<span class="small muted">edited</span>' : '<span class="pill open" style="font-size:10px">gap</span>'); };
  return `<div class="row" style="margin-bottom:8px"><h2 style="margin:0">Structured requirement spec</h2><span class="sp"></span>${st.editable ? '<button class="btn p" id="bSave">Save changes</button>' : ''}</div>
  ${FIELDS.map(([k, l, t]) => `<label class="f"><span>${l} &middot; ${cite(k)}${(st.content.edited || []).includes(k) ? ' &middot; <span class="pill teal" style="font-size:10px">edited by a person</span>' : ''}</span>${t === 'textarea' ? `<textarea data-f="${k}" rows="3" ${ro}>${esc(s[k])}</textarea>` : `<input data-f="${k}" value="${esc(s[k])}" ${ro} placeholder="${k === 'grain' ? 'Not found. The AI will ask.' : ''}">`}</label>`).join('')}
  <label class="f"><span>Entities found (comma separated) &middot; ${Object.keys(c.entities || {}).length ? 'cited' : ''}</span><input data-f="entities" value="${esc(s.entities.join(', '))}" ${ro}></label>
  <div class="small muted" style="margin:-6px 0 10px">${s.entities.map(e => `<a data-cite="${(c.entities || {})[e] || ''}">${esc(e)}</a>`).join(' &middot; ')}</div>
  <h3 style="margin:10px 0 6px">Measures (KPIs)</h3><table class="tbl"><thead><tr><th>Name</th><th>Definition</th><th>Source</th></tr></thead><tbody>${s.kpis.map((k, i) => `<tr><td><input data-k="${i}" data-kf="name" value="${esc(k.name)}" ${ro} style="width:100%"></td><td><input data-k="${i}" data-kf="definition" value="${esc(k.definition)}" ${ro} placeholder="Missing: the AI asks" style="width:100%"></td><td>${k.cite ? `<a class="small" data-cite="${k.cite}">${k.cite}</a>` : ''}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">No measures found.</td></tr>'}</tbody></table>
  <label class="f" style="margin-top:10px"><span>Assumptions (one per line)</span><textarea data-f="assumptions" rows="2" ${ro}>${esc((s.assumptions || []).join('\n'))}</textarea></label>`;
}

export function bind(st) {
  const go = async p => { toast('Reading the document and checking for gaps...'); const r = await p; if (r) st.reload(); };
  const up = $('#fUp');
  if (up) up.onchange = async () => { const f = up.files[0]; if (!f) return; const fd = new FormData(); fd.append('file', f); await go(act(() => api(`/products/${st.pid}/requirement`, { method: 'POST', form: fd }), 'Requirement extracted. Review the questions.')); };
  if ($('#bSample')) $('#bSample').onclick = () => go(act(() => api(`/products/${st.pid}/requirement/sample`, { method: 'POST' }), 'Sample requirement extracted.'));
  if ($('#bPaste')) $('#bPaste').onclick = async () => { const { ask } = await import('../../lib.js'); const t = await ask('Paste requirement text', 'Requirement text', { textarea: true, okLabel: 'Extract' }); if (t) go(act(() => api(`/products/${st.pid}/requirement/text`, { method: 'POST', body: { name: 'pasted.txt', text: t } }), 'Requirement extracted.')); };
  $$('[data-cite]').forEach(a => a.onclick = () => { const el = document.getElementById('par-' + a.dataset.cite); if (!el) return; $$('.doc p').forEach(p => p.classList.remove('hl')); el.classList.add('hl'); el.scrollIntoView({ block: 'center', behavior: 'smooth' }); });
  if ($('#bSave')) $('#bSave').onclick = async () => {
    const spec = {};
    $$('[data-f]').forEach(i => { const k = i.dataset.f; spec[k] = k === 'entities' ? i.value.split(',').map(x => x.trim()).filter(Boolean) : k === 'assumptions' ? i.value.split('\n').map(x => x.trim()).filter(Boolean) : i.value.trim(); });
    spec.kpis = st.content.spec.kpis.map((k, i) => ({ ...k, name: $(`[data-k="${i}"][data-kf="name"]`).value, definition: $(`[data-k="${i}"][data-kf="definition"]`).value }));
    const cur = st.content.spec;
    const changed = {};
    Object.keys(spec).forEach(k => { if (JSON.stringify(spec[k]) !== JSON.stringify(cur[k])) changed[k] = spec[k]; });
    if (!Object.keys(changed).length) { toast('Nothing changed'); return; }
    if (await act(() => api(`/products/${st.pid}/intake/spec`, { method: 'PUT', body: { spec: changed } }), 'Saved')) st.reload();
  };
}
