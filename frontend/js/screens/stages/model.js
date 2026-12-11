import { api, esc, $, $$, act, toast, modal, ask, confirmBox, pill, cls, highlight } from '../../lib.js';

export const exportFormats = [['PlantUML (UML class)', 'plantuml'], ['Mermaid (ER)', 'mermaid'], ['DBML', 'dbml'], ['XMI (ERwin, Sparx EA, PowerDesigner)', 'xmi'], ['Excel', 'xlsx'], ['Word design document', 'docx'], ['Canonical model (JSON)', 'json']];
export const leftTitle = 'Templates';
export const leftWidth = '230px';
export const generateLabel = 'Generate model';
let tab = 'diagram', selEnt = null, selPattern = null;
let chat = [];
let proposal = null;

const PTYPES = ['string', 'integer', 'bigint', 'decimal', 'boolean', 'date', 'timestamp'];

export function left(st) { return '<div id="tplbox" class="small muted">Loading templates...</div>'; }

export function center(st) {
  const m = st.content;
  if (!selEnt || !m.entities.find(e => e.id === selEnt)) selEnt = (m.entities.find(e => e.type === 'fact') || m.entities[0])?.id;
  const errs = m.validation.filter(v => v.level === 'error').length, warns = m.validation.length - errs;
  const reuse = ['reuse', 'extend', 'create'].map(k => m.entities.filter(e => (e.decision || {}).decision === k).length);
  return `<div class="row wrap" style="margin-bottom:6px"><div class="tabs" style="border:0;padding:0" id="mtabs">${[['diagram', 'Diagram'], ['plantuml', 'PlantUML'], ['dbml', 'DBML'], ['grid', 'Grid'], ['checks', `Checks${errs ? ` (${errs} errors)` : warns ? ` (${warns})` : ''}`]].map(([i, l]) => `<span data-m="${i}" class="${tab === i ? 'on' : ''}">${l}</span>`).join('')}</div><span class="sp"></span>
    <span class="small muted">Reuse: ${reuse[0]} reused, ${reuse[1]} extended, ${reuse[2]} new</span></div><div id="mbody"></div>`;
}

function diagram(m) {
  const W = 210, GAP = 90;
  const fact = m.entities.filter(e => e.type === 'fact'), dims = m.entities.filter(e => e.type !== 'fact');
  const left = dims.filter((_, i) => i % 2 === 0), right = dims.filter((_, i) => i % 2 === 1);
  const hgt = e => 26 + Math.min(e.attributes.length, 9) * 15 + (e.attributes.length > 9 ? 15 : 0) + 8;
  const pos = {};
  const col = (list, x) => { let y = 20; list.forEach(e => { pos[e.id] = { x, y, h: hgt(e) }; y += hgt(e) + 22; }); return y; };
  const y1 = col(left, 20), y3 = col(right, 20 + 2 * (W + GAP));
  col(fact, 20 + W + GAP);
  const H = Math.max(y1, y3, ...fact.map(e => pos[e.id].y + pos[e.id].h + 30), 300), Wt = 40 + 3 * W + 2 * GAP;
  const lines = m.relationships.map(r => {
    const a = pos[r.from], b = pos[r.to]; if (!a || !b) return '';
    const ax = b.x < a.x ? a.x : a.x + W, bx = b.x < a.x ? b.x + W : b.x;
    const ay = a.y + 14, by = b.y + 14;
    return `<path d="M${ax},${ay} C${(ax + bx) / 2},${ay} ${(ax + bx) / 2},${by} ${bx},${by}" fill="none" stroke="#8A97A6" stroke-width="1.5"/><text x="${bx + (bx > ax ? -12 : 4)}" y="${by - 4}" style="font-size:10px;fill:#8A97A6">1</text><text x="${ax + (bx > ax ? 4 : -12)}" y="${ay - 4}" style="font-size:10px;fill:#8A97A6">*</text>`;
  }).join('');
  const boxes = m.entities.map(e => {
    const p = pos[e.id]; const color = e.type === 'fact' ? '#E8833A' : '#1F3A5F';
    const attrs = e.attributes.slice(0, 9).map((a, i) => `<text x="${p.x + 8}" y="${p.y + 40 + i * 15}">${a.key_role === 'primary' ? '<tspan style="font-weight:700">PK </tspan>' : a.key_role === 'foreign' ? '<tspan style="font-weight:700;fill:#6B5BA8">FK </tspan>' : ''}${esc(a.name)}${['PHI', 'PII'].includes(a.classification) ? ` <tspan style="fill:#C8473F;font-size:9px;font-weight:700">${a.classification}</tspan>` : ''}</text>`).join('');
    const more = e.attributes.length > 9 ? `<text x="${p.x + 8}" y="${p.y + 40 + 9 * 15}" style="fill:#8A97A6">+${e.attributes.length - 9} more</text>` : '';
    const dec = (e.decision || {}).decision;
    return `<g class="ent ${e.id === selEnt ? 'on' : ''}" data-e="${esc(e.id)}"><rect class="box" x="${p.x}" y="${p.y}" width="${W}" height="${p.h}" rx="6" fill="var(--panel)" stroke="var(--border)"/><rect x="${p.x}" y="${p.y}" width="${W}" height="24" rx="6" fill="${color}"/><rect x="${p.x}" y="${p.y + 14}" width="${W}" height="10" fill="${color}"/><text x="${p.x + 8}" y="${p.y + 16}" style="fill:#fff;font-weight:700">${esc(e.physical_name)}</text><text x="${p.x + W - 8}" y="${p.y + 16}" text-anchor="end" style="fill:#fff;font-size:9px">${dec ? dec.toUpperCase() : ''}</text>${attrs}${more}</g>`;
  }).join('');
  return `<div class="canvas"><svg width="${Wt}" height="${H}" viewBox="0 0 ${Wt} ${H}" role="img" aria-label="Entity relationship diagram">${lines}${boxes}</svg></div><div class="muted small" style="margin-top:4px">Click an entity to inspect it. The Grid tab is the keyboard-accessible alternative.</div>`;
}

function inspector(st, m) {
  const e = m.entities.find(x => x.id === selEnt);
  if (!e) return '';
  const d = e.decision || {};
  return `<div class="card" style="margin-top:10px"><h3>${esc(e.physical_name)} <span class="muted small">${esc(e.type)}${e.grain ? ' &middot; ' + esc(e.grain) : ''}</span><span>${pill(d.decision || 'create', (d.decision || 'create').toUpperCase())} ${d.target_ref ? `<span class="small muted">existing: ${esc(d.target_ref)}</span>` : ''}</span></h3>
  <div class="pad"><p style="margin-top:0">${esc(e.description)}</p>${(e.patterns || []).map(p => `<span class="pill teal">${esc(p.id)}</span>`).join(' ')}
  ${st.editable ? `<div class="row wrap" style="margin:8px 0"><button class="btn sm" id="eEdit">Edit entity</button><button class="btn sm" id="aAdd">+ Attribute</button><button class="btn sm" id="ePat">Apply pattern</button><button class="btn sm d" id="eDel">Remove entity</button></div>` : ''}</div></div>`;
}

function grid(st, m) {
  const e = m.entities.find(x => x.id === selEnt);
  return `<div class="row" style="margin-bottom:8px"><label class="small">Entity <select id="gEnt">${m.entities.map(x => `<option value="${esc(x.id)}" ${x.id === selEnt ? 'selected' : ''}>${esc(x.physical_name)}</option>`).join('')}</select></label></div>
  <table class="tbl"><thead><tr><th>Attribute</th><th>Type</th><th>Null</th><th>Key</th><th>Class</th><th>Description</th><th>Source</th><th></th></tr></thead><tbody>${e.attributes.map(a => `<tr><td class="bold">${esc(a.name)}${a.derived ? ' <span class="pill neutral" title="' + esc(a.derived) + '">derived</span>' : ''}${a.ai ? ' <span class="pill ai">AI</span>' : ''}</td><td>${esc(a.type)}</td><td>${a.nullable ? 'yes' : 'no'}</td><td>${esc(a.key_role || '')}</td><td>${cls(a.classification)}</td><td class="muted small">${esc(a.description)}</td><td class="small muted">${a.source ? esc(a.source.table + '.' + a.source.column) : ''}</td><td class="nowrap">${st.editable ? `<button class="btn sm" data-ea="${esc(a.name)}">Edit</button> <button class="btn sm ghost" data-da="${esc(a.name)}">Remove</button>` : ''}</td></tr>`).join('')}</tbody></table>`;
}

function checks(m) {
  if (!m.validation.length) return '<div class="banner ok">No problems found. Every foreign key resolves, every table has a key and a grain.</div>';
  return `<table class="tbl"><thead><tr><th>Level</th><th>Element</th><th>Problem</th></tr></thead><tbody>${m.validation.map(v => `<tr><td>${pill(v.level === 'error' ? 'failed' : 'in_review', v.level)}</td><td class="mono">${esc(v.ref)}</td><td>${esc(v.msg)}</td></tr>`).join('')}</tbody></table><p class="muted small">Errors block "Submit for approval".</p>`;
}

async function patch(st, ops, okMsg) {
  if (await act(() => api(`/products/${st.pid}/model`, { method: 'PATCH', body: { ops } }), okMsg || 'Model updated')) st.reload();
}

function attrForm(a = {}) {
  return `<label class="f"><span>Name (snake_case)</span><input id="an" value="${esc(a.name || '')}"></label><div class="grid g3"><label class="f"><span>Type</span><select id="at">${PTYPES.map(t => `<option ${t === (a.type || 'string') ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
  <label class="f"><span>Key role</span><select id="ak">${['', 'primary', 'foreign', 'business', 'measure'].map(t => `<option value="${t}" ${t === (a.key_role || '') ? 'selected' : ''}>${t || 'none'}</option>`).join('')}</select></label>
  <label class="f"><span>Classification</span><select id="ac">${['none', 'PHI', 'PII'].map(t => `<option ${t === (a.classification || 'none') ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
  <label class="f"><span><input type="checkbox" id="anl" ${a.nullable === false ? '' : 'checked'}> Nullable</span></label><label class="f"><span>Description</span><textarea id="ad" rows="2">${esc(a.description || '')}</textarea></label>`;
}
const readAttr = o => ({ name: $('#an', o).value.trim(), type: $('#at', o).value, key_role: $('#ak', o).value, classification: $('#ac', o).value, nullable: $('#anl', o).checked, description: $('#ad', o).value.trim() });

function bodyBind(st, m) {
  $$('#mbody .ent').forEach(g => g.onclick = () => { selEnt = g.dataset.e; draw(st); });
  if ($('#gEnt')) $('#gEnt').onchange = e => { selEnt = e.target.value; draw(st); };
  $$('[data-ea]').forEach(b => b.onclick = async () => {
    const e = m.entities.find(x => x.id === selEnt), a = e.attributes.find(x => x.name === b.dataset.ea);
    const r = await modal({ title: `Edit ${e.physical_name}.${a.name}`, body: attrForm(a), buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => readAttr(o) }] });
    if (r) patch(st, [{ op: 'update_attribute', entity: e.id, name: a.name, changes: r }], 'Attribute updated');
  });
  $$('[data-da]').forEach(b => b.onclick = async () => { if (await confirmBox('Remove attribute?', `Remove ${esc(b.dataset.da)} from ${esc(selEnt)}?`, 'Remove', true)) patch(st, [{ op: 'remove_attribute', entity: selEnt, name: b.dataset.da }]); });
  if ($('#aAdd')) $('#aAdd').onclick = async () => { const r = await modal({ title: `Add attribute to ${selEnt}`, body: attrForm(), buttons: [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, collect: o => { const v = readAttr(o); if (!v.name) return undefined; return v; } }] }); if (r) patch(st, [{ op: 'add_attribute', entity: selEnt, attribute: r }], 'Attribute added'); };
  if ($('#eEdit')) $('#eEdit').onclick = async () => {
    const e = m.entities.find(x => x.id === selEnt);
    const r = await modal({ title: `Edit ${e.physical_name}`, body: `<label class="f"><span>Description</span><textarea id="ed" rows="3">${esc(e.description)}</textarea></label><label class="f"><span>Grain</span><input id="eg" value="${esc(e.grain || '')}"></label><label class="f"><span>Owner</span><input id="eo" value="${esc(e.owner || '')}"></label>`, buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ description: $('#ed', o).value, grain: $('#eg', o).value, owner: $('#eo', o).value }) }] });
    if (r) patch(st, [{ op: 'update_entity', id: e.id, changes: r }]);
  };
  if ($('#eDel')) $('#eDel').onclick = async () => { if (await confirmBox('Remove entity?', `Remove ${esc(selEnt)} and its relationships?`, 'Remove', true)) patch(st, [{ op: 'remove_entity', id: selEnt }]); };
  if ($('#ePat')) $('#ePat').onclick = () => applyPattern(st);
}

async function applyPattern(st, pid) {
  const t = (await api('/templates')).find(p => p.id === st.content.pack) || (await api('/templates'))[0];
  const pats = t ? t.patterns : [];
  const r = await modal({ title: `Apply a pattern to ${selEnt}`, body: pats.map(p => `<label class="row" style="margin:8px 0;align-items:flex-start"><input type="radio" name="pp" value="${esc(p.id)}" ${p.id === pid ? 'checked' : ''}><span><b>${esc(p.name)}</b><br><span class="muted small">${esc(p.description)} Adds: ${esc(p.adds_columns.map(c => c.name).join(', '))}</span></span></label>`).join('') || '<p>No patterns in this pack.</p>', buttons: [{ label: 'Cancel', value: null }, { label: 'Apply', primary: true, collect: o => { const x = $('input:checked', o); return x ? { id: x.value } : undefined; } }] });
  if (r) patch(st, [{ op: 'apply_pattern', entity: selEnt, pattern: r.id }], 'Pattern applied');
}

async function draw(st) {
  const m = st.content;
  $$('#mtabs span').forEach(s => s.classList.toggle('on', s.dataset.m === tab));
  const b = $('#mbody');
  if (tab === 'diagram') b.innerHTML = diagram(m) + inspector(st, m);
  else if (tab === 'grid') b.innerHTML = grid(st, m) + inspector(st, m);
  else if (tab === 'checks') b.innerHTML = checks(m);
  else {
    b.innerHTML = '<div class="muted">Rendering...</div>';
    const r = await api(`/products/${st.pid}/export?stage=model&format=${tab}&version=${st.a.version}`, { raw: true });
    b.innerHTML = `<pre class="code">${highlight(await r.text())}</pre><div class="muted small" style="margin-top:4px">Generated from the canonical model. Edit in the Grid or with the copilot; this view is read-only.</div>`;
  }
  bodyBind(st, m);
}

export const rightTabs = [{
  id: 'copilot', label: 'Copilot',
  render(st) {
    return `<div class="muted small" style="margin-bottom:6px">Ask for a model change. The copilot proposes a patch with a diff. It never approves or deploys.</div>
    <div class="chat" id="chat">${chat.map(c => `<div class="msg ${c.who}">${esc(c.text)}</div>`).join('') || '<div class="msg a">Try: <i>add dimension facility_type</i>, <i>add column bed_count to dim_facility</i>, or <i>mark patient.phone as PHI</i>.</div>'}</div>
    ${proposal ? proposalHtml(proposal) : ''}
    ${st.editable ? '<textarea id="cin" rows="2" placeholder="Describe a change... (Ctrl+Enter to send)"></textarea><button class="btn p" id="csend" style="margin-top:6px">Send</button>' : '<p class="muted small">Copilot is available to Architects while the model is editable.</p>'}`;
  },
  bind(st) {
    const send = async () => {
      const t = $('#cin').value.trim(); if (!t) return;
      chat.push({ who: 'u', text: t }); proposal = null;
      const r = await act(() => api(`/products/${st.pid}/model/copilot`, { method: 'POST', body: { message: t } }));
      if (!r) return;
      chat.push({ who: 'a', text: r.reply });
      if (r.question) { chat.push({ who: 'a', text: 'I added this as a question in the Questions tab.' }); st.reload(); return; }
      proposal = r.proposal || null;
      st.drawRight();
    };
    if ($('#csend')) $('#csend').onclick = send;
    if ($('#cin')) $('#cin').onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(); };
    if ($('#pAcc')) $('#pAcc').onclick = async () => { const p = proposal; proposal = null; chat.push({ who: 'a', text: 'Accepted: ' + p.summary }); if (await act(() => api(`/products/${st.pid}/model/copilot/accept`, { method: 'POST', body: { ops: p.ops } }), 'Proposal applied as a new edit')) st.reload(); };
    if ($('#pRej')) $('#pRej').onclick = async () => { await api(`/products/${st.pid}/model/copilot/reject`, { method: 'POST' }); chat.push({ who: 'a', text: 'Rejected.' }); proposal = null; st.drawRight(); };
    const c = $('#chat'); if (c) c.scrollTop = c.scrollHeight;
  },
}];

function proposalHtml(p) {
  return `<div class="card" style="border-color:var(--purple)"><h3 style="color:var(--purple)">Proposed change ${p.valid ? '' : '<span class="pill failed">fails validation</span>'}</h3><div class="pad"><b>${esc(p.summary)}</b><div class="diffbox">${p.diff.map(d => `<span class="${d.kind === 'removed' ? 'diff-del' : d.kind === 'added' ? 'diff-add' : 'diff-h'}">${esc(d.text)}</span>`).join('')}</div>${p.issues.map(i => `<div class="small" style="color:var(--red)">${esc(i.msg)}</div>`).join('')}<div class="row" style="margin-top:8px"><button class="btn p" id="pAcc" ${p.valid ? '' : 'disabled'}>Accept</button><button class="btn" id="pRej">Reject</button></div></div></div>`;
}

export async function bind(st) {
  if (!st.a) return;
  $$('#mtabs span').forEach(s => s.onclick = () => { tab = s.dataset.m; draw(st); });
  draw(st);
  // template browser
  const packs = await api('/templates');
  const pk = packs.find(p => p.id === st.content.pack) || packs[0];
  const box = $('#tplbox');
  if (!pk) { box.textContent = 'No template pack found.'; return; }
  box.innerHTML = `<div class="bold" style="margin-bottom:4px">${esc(pk.name)}</div><div class="muted small" style="margin-bottom:8px">${esc(pk.standards.join(', '))}</div>
  <div class="bold small" style="margin:6px 0 3px">Reference models</div>${pk.models.map(m => `<div class="t2" style="padding:5px 4px;cursor:pointer;border-radius:5px" data-m="${esc(m.id)}">${esc(m.name)} <span class="muted small">${m.entities.length} ent.</span></div>`).join('')}
  <div class="bold small" style="margin:10px 0 3px">Patterns</div>${pk.patterns.map(p => `<div style="padding:5px 4px;cursor:pointer;border-radius:5px" data-p="${esc(p.id)}">${esc(p.name)}</div>`).join('')}
  <div class="small muted" style="margin-top:10px">Click a model to compare it with yours or copy entities in. Click a pattern to apply it to the selected entity.</div>`;
  $$('[data-m]', box).forEach(el => el.onclick = () => {
    const mdl = pk.models.find(x => x.id === el.dataset.m);
    const mine = new Set(st.content.entities.map(e => e.physical_name.replace(/^(dim|fct)_/, '')));
    modal({ title: `${mdl.name} (reference)`, wide: true, body: `<p class="muted">${esc(mdl.description)}</p><table class="tbl"><thead><tr><th>Entity</th><th>Type</th><th>Attributes</th><th>In your model</th>${st.editable ? '<th></th>' : ''}</tr></thead><tbody>${mdl.entities.map((e, i) => { const base = e.name.replace(/^(dim|fct)_/, ''); return `<tr><td class="bold">${esc(e.name)}</td><td>${esc(e.type)}</td><td class="small muted">${esc((e.attributes || []).join(', '))}</td><td>${mine.has(base) ? pill('ok', 'present') : pill('neutral', 'missing')}</td>${st.editable ? `<td>${mine.has(base) ? '' : `<button class="btn sm" data-x="${i}">Copy into product</button>`}</td>` : ''}</tr>`; }).join('')}</tbody></table>`, buttons: [{ label: 'Close', value: null, primary: true }],
      onMount: o => $$('[data-x]', o).forEach(b => b.onclick = () => { const e = mdl.entities[+b.dataset.x]; const id = (e.type === 'fact' ? 'fct_' : 'dim_') + e.name.replace(/^(dim|fct)_/, ''); o.remove(); patch(st, [{ op: 'add_entity', entity: { id, name: e.name, physical_name: id, layer: 'gold', type: e.type, grain: e.grain || '', description: `From template ${mdl.name}.`, owner: '', attributes: (e.attributes || []).map((n, k) => ({ id: `${id}.${n}`, name: n, type: n.endsWith('_key') ? 'bigint' : 'string', nullable: k !== 0, key_role: k === 0 ? 'primary' : '', classification: 'none', description: '' })) } }], 'Entity copied from template'); }) });
  });
  $$('[data-p]', box).forEach(el => el.onclick = () => { if (!st.editable) { toast('The model is not editable right now', 'warn'); return; } applyPattern(st, el.dataset.p); });
}
