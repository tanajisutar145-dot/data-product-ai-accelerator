import { api, esc, $, $$, act, toast, isEditor, pill, working, S } from '../../lib.js';
import { ready } from '../stage-ready.js';
import { openDocs } from '../../docs-dialog.js';

export const exportFormats = [['Requirement spec (JSON)', 'json']];
export const generateLabel = 'Extract from document';

export function empty(st) {
  if (!st.editor) return '<div class="empty"><h3>No requirement uploaded yet</h3><p>An Architect uploads the requirement document to start this data product.</p></div>';
  return ready(st, `<label class="btn p" style="cursor:pointer">Upload document<input type="file" id="fUp" accept=".docx,.pdf,.txt,.md" class="hide"></label>${S.me.session ? '' : '<button class="btn" id="bPaste">Paste text</button>'}${st.prod.template_pack ? '<button class="btn" id="bSample">Use sample requirement</button>' : ''}<div class="muted small" style="width:100%">.docx, .pdf (text), .txt or .md</div>`);
}

// Shown inside the Analyst card in the right rail: readiness score and what was found.
export function analystExtra(st) {
  const k = st.content.check;
  if (!k) return '<div class="small muted" style="margin-top:6px">Run the readiness check to score this requirement.</div>';
  return `<div class="row" style="margin-top:8px"><b>Readiness ${k.score}/100</b></div><div style="margin-top:6px">${k.items.map(i => `<span class="pill ${i.status === 'found' ? 'ok' : 'open'}" style="margin:0 4px 4px 0">${i.status === 'found' ? '&#10003;' : '?'} ${esc(i.label)}</span>`).join('')}</div>`;
}

const editing = new Set();
const NFR = [['availability', 'Availability'], ['performance', 'Performance'], ['volume', 'Volume'], ['security', 'Security and access']];
const lines = v => (v || []).join('\n');

// stories <-> text: "As a role, I want goal, so that benefit [Priority]" with acceptance criteria as indented "- " lines
const storiesToText = list => (list || []).map(x => `As a ${x.role || '...'}, I want ${x.goal}${x.benefit ? `, so that ${x.benefit}` : ''} [${x.priority || 'Should'}]${(x.acceptance || []).map(a => `\n  - ${a}`).join('')}`).join('\n');
function textToStories(t, old) {
  const out = [];
  t.split('\n').forEach(raw => {
    const l = raw.trim();
    if (!l) return;
    if (/^[-*]/.test(l) && out.length) { out[out.length - 1].acceptance.push(l.replace(/^[-*]\s*/, '')); return; }
    const pr = /\[(Must|Should|Could)\]\s*$/i.exec(l);
    const m = /^as an?\s+(.+?),?\s+i\s+(?:want|need|would like)\s+(?:to\s+)?(.+?)(?:,?\s+so that\s+(.+?))?\s*(?:\[[^\]]*\])?$/i.exec(l);
    const prev = old[out.length] || {};
    out.push({ id: 's' + (out.length + 1), role: m ? m[1].replace(/^\.\.\.$/, '') : '', goal: m ? m[2] : l.replace(/\[[^\]]*\]\s*$/, '').trim(), benefit: m && m[3] ? m[3] : '', priority: pr ? pr[1][0].toUpperCase() + pr[1].slice(1).toLowerCase() : 'Should', acceptance: [], cite: prev.cite || null });
  });
  return out;
}

// the section cards: view mode summarises, Edit opens the fields of that one card
function sections(st) {
  const s = { objective: '', stories: [], nfr: {}, acceptance: [], ...st.content.spec }, c = st.content.cites || {}, ed = st.editable;
  const edited = f => (st.content.edited || []).includes(f);
  const chip = (f, has) => {
    const cite = typeof c[f] === 'string' ? c[f] : null;
    return cite ? `<a class="pill ok" data-cite="${cite}" title="Show the source paragraph">&#10003; ${cite}</a>` : edited(f) ? '<span class="pill teal">edited</span>' : has ? '<span class="pill neutral">set</span>' : '<span class="pill open">missing</span>';
  };
  const text = v => v ? `<div style="white-space:pre-wrap">${esc(v)}</div>` : '<span class="muted">Not stated.</span>';
  const kv = (label, v) => `<div class="small"><span class="muted">${label}:</span> ${v ? esc(v) : '<span class="muted">not stated</span>'}</div>`;
  const inp = (f, v, type = 'text', rows = 3) => type === 'ta' ? `<textarea data-f="${f}" rows="${rows}">${esc(v || '')}</textarea>` : `<input data-f="${f}" value="${esc(v || '')}">`;
  const lab = (l, h) => `<label class="f"><span>${l}</span>${h}</label>`;
  const card = (id, title, hasAll, view, form, wide) => `<div class="card sec ${editing.has(id) ? 'editing' : ''}" data-sec="${id}" style="margin:0"><h3>${title} ${chip(id.split(',')[0], hasAll)}
      <span>${ed ? (editing.has(id) ? '<button class="btn sm p" data-save="' + id + '">Save</button> <button class="btn sm" data-cancel="' + id + '">Cancel</button>' : '<button class="btn sm" data-edit="' + id + '">Edit</button>') : ''}</span></h3>
      <div class="pad">${editing.has(id) ? form : view}</div></div>`;
  const kpiRows = s.kpis.map((k, i) => `<tr><td><input data-k="${i}" data-kf="name" value="${esc(k.name)}"></td><td><input data-k="${i}" data-kf="definition" value="${esc(k.definition || '')}"></td></tr>`).join('');
  const prio = { Must: 'failed', Should: 'in_review', Could: 'draft' };
  return `<div class="secgrid">
    ${card('objective', 'Business objective', s.objective || s.purpose, `${text(s.objective)}<div class="small muted" style="margin-top:8px">Purpose</div>${text(s.purpose)}`,
      lab('Business objective and expected benefit', inp('objective', s.objective, 'ta')) + lab('Purpose', inp('purpose', s.purpose, 'ta')))}
    ${card('consumers', 'Users and consumers', s.consumers, text(s.consumers), lab('Who uses it, and how (BI tool, API, extract)', inp('consumers', s.consumers)))}
    ${card('stories', `User stories and use cases (${s.stories.length})`, s.stories.length,
      s.stories.length ? `<table class="tbl"><tbody>${s.stories.map(x => `<tr><td>As a <b>${esc(x.role || '...')}</b>, I want ${esc(x.goal)}${x.benefit ? `, so that ${esc(x.benefit)}` : ''}${(x.acceptance || []).length ? `<div class="small muted">${x.acceptance.length} acceptance criteria</div>` : ''}</td><td style="width:70px">${pill(prio[x.priority] || 'draft', x.priority || 'Should')}</td></tr>`).join('')}</tbody></table>` : '<span class="muted">None found.</span>',
      lab('One story per line. Add acceptance criteria as indented "- ..." lines under it. Priority in brackets: [Must], [Should], [Could].', `<textarea data-f="stories" rows="10" class="mono">${esc(storiesToText(s.stories))}</textarea>`), true)}
    ${card('grain,entities,kpis', 'Data content', s.grain && s.entities.length, `${kv('Grain', s.grain)}${kv('Entities', s.entities.join(', '))}${s.kpis.length ? `<table class="tbl" style="margin-top:6px"><thead><tr><th>Measure</th><th>Definition</th></tr></thead><tbody>${s.kpis.map(k => `<tr><td class="bold">${esc(k.name)}</td><td>${esc(k.definition || '') || '<span class="muted">no definition</span>'}</td></tr>`).join('')}</tbody></table>` : ''}`,
      lab('Grain (one row per)', inp('grain', s.grain)) + lab('Entities (comma separated)', `<input data-f="entities" value="${esc(s.entities.join(', '))}">`) + `<table class="tbl"><thead><tr><th>Measure</th><th>Definition</th></tr></thead><tbody>${kpiRows}</tbody></table>`, true)}
    ${card('nfr,latency,retention,sensitivity', 'Non-functional requirements and SLA', Object.keys(s.nfr).length || s.latency, `${kv('Refresh', s.latency)}${kv('Retention', s.retention)}${kv('Sensitivity', s.sensitivity)}${NFR.map(([k, l]) => kv(l, s.nfr[k])).join('')}`,
      lab('Refresh / latency', inp('latency', s.latency)) + lab('Retention', inp('retention', s.retention)) + lab('Sensitivity (PHI, PII)', inp('sensitivity', s.sensitivity)) + NFR.map(([k, l]) => lab(l, `<input data-nfr="${k}" value="${esc(s.nfr[k] || '')}">`)).join(''))}
    ${card('acceptance', `Acceptance criteria (${s.acceptance.length})`, s.acceptance.length, s.acceptance.length ? `<ul style="margin:0;padding-left:18px">${s.acceptance.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : '<span class="muted">None found.</span>',
      lab('One testable statement per line', inp('acceptance', lines(s.acceptance), 'ta', 6)))}
    ${card('assumptions', 'Assumptions', (s.assumptions || []).length, (s.assumptions || []).length ? `<ul style="margin:0;padding-left:18px">${s.assumptions.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : '<span class="muted">None recorded.</span>', lab('One per line', inp('assumptions', lines(s.assumptions), 'ta', 4)))}
  </div>`;
}

export function center(st) {
  return `<div class="row" style="margin:2px 0 10px"><h2 style="margin:0">Data product specification</h2><span class="small muted">What this product must deliver, taken from the input documents</span></div>${sections(st)}`;
}

export function bind(st) {
  const go = async p => { const r = await working('Extract requirements', 'intake', () => p); if (r) st.reload(); };
  const up = $('#fUp');
  if (up) up.onchange = async () => { const f = up.files[0]; if (!f) return; const fd = new FormData(); fd.append('file', f); await go(act(() => api(`/products/${st.pid}/requirement`, { method: 'POST', form: fd }), 'Requirement extracted. Review the questions.')); };
  if ($('#bSample')) $('#bSample').onclick = () => go(act(() => api(`/products/${st.pid}/requirement/sample`, { method: 'POST' }), 'Sample requirement extracted.'));
  if ($('#bPaste')) ($('#bPaste') || {}).onclick = async () => { const { ask } = await import('../../lib.js'); const t = await ask('Paste requirement text', 'Requirement text', { textarea: true, okLabel: 'Extract', wide: true, rows: 22, help: 'Paste the whole requirement. Headings such as Purpose, Key measures and Data and sensitivity help the AI find each item.' }); if (t) go(act(() => api(`/products/${st.pid}/requirement/text`, { method: 'POST', body: { name: 'pasted.txt', text: t } }), 'Requirement extracted.')); };
  $$('[data-cite]').forEach(a => a.onclick = () => openDocs(st, a.dataset.cite));
  $$('[data-edit]').forEach(b => b.onclick = () => { editing.add(b.dataset.edit); st.ctx.reload(); });
  $$('[data-cancel]').forEach(b => b.onclick = () => { editing.delete(b.dataset.cancel); st.ctx.reload(); });
  $$('[data-save]').forEach(b => b.onclick = async () => {
    const id = b.dataset.save, box = b.closest('.sec'), cur = st.content.spec, spec = {};
    $$('[data-f]', box).forEach(i => {
      const k = i.dataset.f, v = i.value;
      spec[k] = k === 'entities' ? v.split(',').map(x => x.trim()).filter(Boolean) : (k === 'assumptions' || k === 'acceptance') ? v.split('\n').map(x => x.trim()).filter(Boolean) : k === 'stories' ? textToStories(v, cur.stories || []) : v.trim();
    });
    if ($$('[data-nfr]', box).length) spec.nfr = Object.fromEntries($$('[data-nfr]', box).map(i => [i.dataset.nfr, i.value.trim()]).filter(x => x[1]));
    if ($$('[data-k]', box).length) spec.kpis = cur.kpis.map((k, i) => ({ ...k, name: $(`[data-k="${i}"][data-kf="name"]`, box).value, definition: $(`[data-k="${i}"][data-kf="definition"]`, box).value }));
    const changed = {};
    Object.keys(spec).forEach(k => { if (JSON.stringify(spec[k]) !== JSON.stringify(cur[k] ?? (Array.isArray(spec[k]) ? [] : ''))) changed[k] = spec[k]; });
    if (!Object.keys(changed).length) { editing.delete(id); st.ctx.reload(); return; }
    if (await act(() => api(`/products/${st.pid}/intake/spec`, { method: 'PUT', body: { spec: changed } }), 'Saved')) { editing.delete(id); st.reload(); }
  });
}
