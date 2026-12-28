import { api, esc, $, $$, act, toast, modal, ask, confirmBox, pill, cls, roleIs } from '../../lib.js';
import { panel, bindPanel } from './design.js';

export const exportFormats = [['Model document (Word)', 'docx'], ['Model document (Markdown)', 'md'], ['Decision log (Markdown)', 'adr'], ['Excel dictionary', 'xlsx'], ['PlantUML (UML class)', 'plantuml'], ['Mermaid (ER)', 'mermaid'], ['DBML', 'dbml'], ['XMI (ERwin, Sparx EA, PowerDesigner)', 'xmi'], ['Canonical model (JSON)', 'json']];
export const generateLabel = 'Generate model';
let selEnt = null;
const kept = {};
let chat = [];
let proposal = null;

const STRAT = { kimball: ['Kimball star schema', 'Facts and dimensions joined by surrogate keys. Best for reporting and BI.'],
  data_vault: ['Data Vault 2.0', 'Hubs hold business keys, links hold relationships, satellites hold history. Best for many sources and full audit.'],
  normalised: ['Normalised (3NF)', 'One table per entity with natural keys and foreign keys. Best for operational and integration layers.'] };
const PTYPES = ['string', 'integer', 'bigint', 'decimal', 'boolean', 'date', 'timestamp'];

export const sections = [['design', 'Design input'], ['model', 'Generated model']];
let sec = sessionStorage.getItem('pf_model_tab') === 'model' ? 'model' : 'design';
export const section = () => sec;
// model check problems, listed under To do on the Activity tab
export const todos = st => ((st.content || {}).validation || []).map(v => ({ level: v.level, ref: v.ref, msg: v.msg }));
export function openTodo(ref) { setSection('model'); selEnt = String(ref).split('->')[0].split('.')[0]; }
export const setSection = k => { sec = k; sessionStorage.setItem('pf_model_tab', k); };
export const barExtra = st => `${st.editable ? '<button class="btn sm" id="bAsk" style="margin:0 6px 4px 0">Ask AI</button>' : ''}<button class="btn sm" id="bView" style="margin-bottom:4px">View model</button>`;
export function bindBar(st) {
  if ($('#bView')) $('#bView').onclick = () => viewModel(st);
  if ($('#bAsk')) $('#bAsk').onclick = () => askAI(st);
  $$('#mStrat, #dsStrat').forEach(el => el.onchange = async e => {
    const v = e.target.value, was = st.content.style || 'kimball';
    if (v === was) return;
    if (!(await confirmBox(`Switch to ${STRAT[v][0]}?`, 'The model is built again with this strategy. Your manual edits to the model are replaced by the new version; older versions stay in History. Stages after this one become stale.', 'Switch strategy'))) { e.target.value = was; return; }
    if (await act(() => api(`/products/${st.pid}/model/strategy`, { method: 'PUT', body: { style: v } }), 'Model rebuilt as ' + STRAT[v][0])) st.reload(); else e.target.value = was;
  });
}

export function center(st) {
  const m = st.content;
  if (!selEnt || !m.entities.find(e => e.id === selEnt)) selEnt = (m.entities.find(e => e.type === 'fact') || m.entities[0])?.id;
  if (sec === 'design') return panel(st);
  return '<div id="mbody"></div>';
}

function diagram(m) {
  const W = 210, GAP = 90;
  const centre = e => e.type === 'fact' || e.type === 'link';
  const fact = m.entities.filter(centre), dims = m.entities.filter(e => !centre(e));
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
    const p = pos[e.id]; const color = e.type === 'fact' || e.type === 'link' ? '#E8833A' : e.type === 'satellite' ? '#6B5BA8' : '#1F3A5F';
    const attrs = e.attributes.slice(0, 9).map((a, i) => `<text x="${p.x + 8}" y="${p.y + 40 + i * 15}">${a.key_role === 'primary' ? '<tspan style="font-weight:700">PK </tspan>' : a.key_role === 'foreign' ? '<tspan style="font-weight:700;fill:#6B5BA8">FK </tspan>' : ''}${esc(a.name)}${['PHI', 'PII'].includes(a.classification) ? ` <tspan style="fill:#C8473F;font-size:9px;font-weight:700">${a.classification}</tspan>` : ''}</text>`).join('');
    const more = e.attributes.length > 9 ? `<text x="${p.x + 8}" y="${p.y + 40 + 9 * 15}" style="fill:#8A97A6">+${e.attributes.length - 9} more</text>` : '';
    const dec = (e.decision || {}).decision;
    return `<g class="ent ${e.id === selEnt ? 'on' : ''}" data-e="${esc(e.id)}"><rect class="box" x="${p.x}" y="${p.y}" width="${W}" height="${p.h}" rx="6" fill="var(--panel)" stroke="var(--border)"/><rect x="${p.x}" y="${p.y}" width="${W}" height="24" rx="6" fill="${color}"/><rect x="${p.x}" y="${p.y + 14}" width="${W}" height="10" fill="${color}"/><text x="${p.x + 8}" y="${p.y + 16}" style="fill:#fff;font-weight:700">${esc(e.physical_name)}</text><text x="${p.x + W - 8}" y="${p.y + 16}" text-anchor="end" style="fill:#fff;font-size:9px">${dec ? dec.toUpperCase() : ''}</text>${attrs}${more}</g>`;
  }).join('');
  return `<div class="canvas"><svg width="${Wt}" height="${H}" viewBox="0 0 ${Wt} ${H}" role="img" aria-label="Entity relationship diagram">${lines}${boxes}</svg></div><div class="muted small" style="margin-top:4px">Click an entity to inspect it. The Tables tab is the keyboard-accessible alternative.</div>`;
}

// one table at a time: what one row means (the grain) on top, then its columns
function grid(st, m) {
  const e = m.entities.find(x => x.id === selEnt), ed = st.editable;
  const checked = id => (m.grain_check || []).find(r => r.entity === id);
  const g = checked(e.id), inGrain = new Set(e.grain_columns || (g ? g.grain_columns : []));
  const state = !g ? '<span class="small muted">Click Validate model to check the grain.</span>' : g.ok ? '<span class="pill ok">grain is clear</span>' : g.issues.map(i => `<span class="pill ${TONE[i.level]}">${esc(i.msg)}</span>`).join(' ');
  return `<div class="row wrap" style="margin-bottom:8px;gap:12px"><label class="small">Table <select id="gEnt">${m.entities.map(x => `<option value="${esc(x.id)}" ${x.id === selEnt ? 'selected' : ''}>${esc(x.physical_name)}${checked(x.id) && !checked(x.id).ok ? ' \u26a0' : ''}</option>`).join('')}</select></label>${ed ? '<button class="btn sm" id="aAdd">+ Attribute</button><button class="btn sm" id="eEdit">Edit table</button><button class="btn sm d" id="eDel">Remove table</button>' : ''}
    <label class="small row" style="gap:6px;flex:1;min-width:280px"><b>One row is</b><input id="gGrain" value="${esc(e.grain || '')}" placeholder="for example: one row per claim" ${ed ? '' : 'disabled'} style="flex:1"></label>${state}</div>
  <div class="scrollbox"><table class="tbl"><thead><tr><th title="Tick the columns that together identify one row">In grain</th><th>Attribute</th><th>Type</th><th>Key</th><th>Sensitivity</th><th>Source</th><th></th></tr></thead><tbody>${e.attributes.map(a => `<tr title="${esc(a.description || '')}"><td><input type="checkbox" data-gc="${esc(a.name)}" ${inGrain.has(a.name) ? 'checked' : ''} ${ed ? '' : 'disabled'} aria-label="${esc(a.name)} is part of the grain"></td><td class="bold">${esc(a.name)}${a.derived ? ' <span class="pill neutral" title="' + esc(a.derived) + '">derived</span>' : ''}${a.ai ? ' <span class="pill ai">AI</span>' : ''}</td><td>${esc(a.type)}</td><td>${esc(a.key_role || '')}</td><td>${cls(a.classification)}</td><td class="small muted">${a.source ? esc(a.source.table + '.' + a.source.column) : ''}</td><td class="nowrap">${ed ? `<button class="btn sm" data-ea="${esc(a.name)}">Edit</button> <button class="btn sm ghost" data-da="${esc(a.name)}">Remove</button>` : ''}</td></tr>`).join('')}</tbody></table></div>`;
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

// The diagram as an image file, drawn from what is on screen. Theme colours are replaced so the file looks right anywhere.
function bindImage(root, title) {
  const name = (title || 'data-model').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'data-model';
  const make = () => {
    const svg = root.querySelector('.diagram-pop svg').cloneNode(true), w = +svg.getAttribute('width'), h = +svg.getAttribute('height');
    svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); svg.setAttribute('fill', '#22303F'); svg.setAttribute('font-family', 'Segoe UI, Arial, sans-serif'); svg.setAttribute('font-size', '11');
    svg.insertAdjacentHTML('afterbegin', '<rect width="100%" height="100%" fill="#ffffff"/>');
    const xml = new XMLSerializer().serializeToString(svg).replace(/var\(--panel\)/g, '#ffffff').replace(/var\(--border\)/g, '#B8C4D2').replace(/var\(--[a-z-]+\)/g, '#22303F');
    return { xml, w, h };
  };
  const save = (blob, file) => { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = file; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); };
  $$('[data-img]', root).forEach(b => b.onclick = () => {
    const { xml, w, h } = make();
    if (b.dataset.img === 'svg') { save(new Blob([xml], { type: 'image/svg+xml' }), name + '.svg'); return; }
    const img = new Image();
    img.onload = () => { const c = document.createElement('canvas'); c.width = w * 2; c.height = h * 2; const g = c.getContext('2d'); g.scale(2, 2); g.drawImage(img, 0, 0); const jpg = b.dataset.img === 'jpg'; c.toBlob(bl => save(bl, name + (jpg ? '.jpg' : '.png')), jpg ? 'image/jpeg' : 'image/png', 0.95); };
    img.onerror = () => toast('The image could not be made. Download the SVG instead.', 'warn');
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(xml);
  });
}

export function showDiagram(m, title = 'Data model diagram') {
  const facts = m.entities.filter(e => e.type === 'fact').length;
  return modal({ title, xl: true, onMount: o => bindImage(o, title), body: `<div class="row" style="margin-bottom:6px"><span class="small muted">${m.entities.length} tables (${facts} fact, ${m.entities.length - facts} dimension), ${m.relationships.length} relationships. Scroll to move around.</span><span class="sp"></span><button class="btn sm" data-img="svg">Download SVG</button><button class="btn sm p" data-img="png">Download PNG</button></div><div class="diagram-pop">${diagram(m)}</div>`, buttons: [{ label: 'Close', value: true }] });
}

const TONE = { error: 'failed', warn: 'in_review' };

function bodyBind(st, m) {
  if ($('#gGrain')) $('#gGrain').onchange = e => patch(st, [{ op: 'update_entity', id: selEnt, changes: { grain: e.target.value.trim() } }], 'Grain updated');
  $$('[data-gc]').forEach(c => c.onchange = () => patch(st, [{ op: 'update_entity', id: selEnt, changes: { grain_columns: $$('[data-gc]:checked').map(x => x.dataset.gc) } }], 'Grain updated'));
  if ($('#bDiagram')) $('#bDiagram').onclick = () => showDiagram(st.content);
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
    const r = await modal({ title: `Edit table ${e.physical_name}`, body: `<label class="f"><span>Description</span><textarea id="ed" rows="3">${esc(e.description)}</textarea></label><label class="f"><span>Grain</span><input id="eg" value="${esc(e.grain || '')}"></label><label class="f"><span>Owner</span><input id="eo" value="${esc(e.owner || '')}"></label>`, buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ description: $('#ed', o).value, grain: $('#eg', o).value, owner: $('#eo', o).value }) }] });
    if (r) patch(st, [{ op: 'update_entity', id: e.id, changes: r }]);
  };
  if ($('#eDel')) $('#eDel').onclick = async () => { if (await confirmBox('Remove entity?', `Remove ${esc(selEnt)} and its relationships?`, 'Remove', true)) patch(st, [{ op: 'remove_entity', id: selEnt }]); };
}


// the model as a picture: one list of what to take away, then Download or Copy
const VIEW_FORMATS = { png: 'PNG image', jpg: 'JPEG image', svg: 'SVG image', plantuml: 'PlantUML', mermaid: 'Mermaid', dbml: 'DBML' };
const CODE_EXT = { plantuml: 'puml', mermaid: 'mmd', dbml: 'dbml' };
function viewModel(st) {
  const code = async kind => (await api(`/products/${st.pid}/export?stage=model&format=${kind}&version=${st.a.version}`, { raw: true })).text();
  // editing happens on Generated model; a version in review is sent back to draft first
  const reopen = !st.viewingOld && st.a.state === 'in_review' && roleIs('approver', 'reviewer', 'admin');
  const label = reopen ? 'Reopen and edit' : st.editable ? 'Edit model' : '';
  modal({ title: 'View model', xl: true, buttons: [{ label: 'Close', value: null }, ...(label ? [{ label, primary: true, value: 'edit' }] : [])],
    body: `<div class="row wrap" style="margin-bottom:6px;gap:8px"><label class="small">Download as <select id="vFmt">${Object.entries(VIEW_FORMATS).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label><button class="btn sm p" id="vGet">Download</button><button class="btn sm" id="vCopy" disabled title="Copy works for PlantUML, Mermaid and DBML">Copy</button></div>
      <span hidden><button data-img="png"></button><button data-img="jpg"></button><button data-img="svg"></button></span><div class="diagram-pop">${diagram(st.content)}</div>`,
    onMount: o => {
      bindImage(o, 'data-model');
      // a click on a table goes straight to editing it
      if (label) $$('.ent', o).forEach(g => { g.style.cursor = 'pointer'; g.onclick = () => { selEnt = g.dataset.e; [...document.querySelectorAll('button')].find(b => b.textContent.trim() === label)?.click(); }; });
      const sel = $('#vFmt', o);
      sel.onchange = () => { $('#vCopy', o).disabled = !CODE_EXT[sel.value]; };
      $('#vCopy', o).onclick = async () => { await navigator.clipboard.writeText(await code(sel.value)); toast('Copied'); };
      $('#vGet', o).onclick = async () => {
        const k = sel.value;
        if (!CODE_EXT[k]) { $(`[data-img="${k}"]`, o).click(); return; }
        const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([await code(k)], { type: 'text/plain' })); a.download = `data-model.${CODE_EXT[k]}`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      };
    } }).then(async choice => {
    if (choice !== 'edit') return;
    if (reopen && !(await act(() => api(`/products/${st.pid}/stage/model/request-changes`, { method: 'POST', body: { reason: 'Reopened to edit the model' } }), 'Back in draft. Submit it again when you are done.'))) return;
    setSection('model');
    st.ctx.reload();
  });
}

function draw(st) {
  const b = $('#mbody');
  if (!b) return;                                   // the Design input tab has no model views
  b.innerHTML = grid(st, st.content);
  const box = $('.scrollbox', b);                  // ticking a column redraws; stay on the same row
  box.scrollTop = kept[selEnt] || 0;
  box.onscroll = () => { kept[selEnt] = box.scrollTop; };
  bodyBind(st, st.content);
}

const copilot = {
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
      if (r.question) { chat.push({ who: 'a', text: 'I added this as a question under To do on the Activity tab.' }); st.drawRight(); st.reload(); return; }
      proposal = r.proposal || null;
      st.drawRight();
    };
    if ($('#csend')) $('#csend').onclick = send;
    if ($('#cin')) $('#cin').onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(); };
    if ($('#pAcc')) $('#pAcc').onclick = async () => { const p = proposal; proposal = null; chat.push({ who: 'a', text: 'Accepted: ' + p.summary }); if (await act(() => api(`/products/${st.pid}/model/copilot/accept`, { method: 'POST', body: { ops: p.ops } }), 'Proposal applied as a new edit')) st.reload(); };
    if ($('#pRej')) $('#pRej').onclick = async () => { await api(`/products/${st.pid}/model/copilot/reject`, { method: 'POST' }); chat.push({ who: 'a', text: 'Rejected.' }); proposal = null; st.drawRight(); };
    const c = $('#chat'); if (c) c.scrollTop = c.scrollHeight;
  },
};

// Ask the AI for a model change, in a window over the model it changes
function askAI(st) {
  modal({ title: 'Ask AI for a model change', wide: true, body: '<div id="askBox"></div>', buttons: [{ label: 'Close', value: true }],
    onMount: o => {
      const draw = () => { $('#askBox', o).innerHTML = copilot.render(st); copilot.bind(st); };
      st.drawRight = draw; draw();
    } });
}

function proposalHtml(p) {
  return `<div class="card" style="border-color:var(--purple)"><h3 style="color:var(--purple)">Proposed change ${p.valid ? '' : '<span class="pill failed">fails validation</span>'}</h3><div class="pad"><b>${esc(p.summary)}</b><div class="diffbox">${p.diff.map(d => `<span class="${d.kind === 'removed' ? 'diff-del' : d.kind === 'added' ? 'diff-add' : 'diff-h'}">${esc(d.text)}</span>`).join('')}</div>${p.issues.map(i => `<div class="small" style="color:var(--red)">${esc(i.msg)}</div>`).join('')}<div class="row" style="margin-top:8px"><button class="btn p" id="pAcc" ${p.valid ? '' : 'disabled'}>Accept</button><button class="btn" id="pRej">Reject</button></div></div></div>`;
}

const slug = v => v.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');

async function validateNow(st) {
  const r = await act(() => api(`/products/${st.pid}/model/validate`, { method: 'POST' }));
  if (!r) return;
  const head = r.errors ? `<div class="banner err"><b>${r.errors} error(s)</b>${r.warnings ? ` and ${r.warnings} warning(s)` : ''} found. Errors must be fixed before you submit.</div>`
    : r.warnings ? `<div class="banner warn"><b>No errors</b>, ${r.warnings} warning(s).</div>` : '<div class="banner ok"><b>The model is valid.</b> Every foreign key resolves and every table has a key and a grain.</div>';
  const extra = `<div class="small muted" style="margin:8px 0">Grain: ${r.grain_check.filter(g => !g.ok).length ? `${r.grain_check.filter(g => !g.ok).length} table(s) with a problem, see Generated model` : 'all tables clear'}.</div>`;
  st.content.grain_check = r.grain_check; st.content.standards = r.standards;
  await modal({ title: `Model check: v${r.version}`, wide: true, body: `<div class="small muted" style="margin-bottom:6px">${r.entities} tables, ${r.relationships} relationships checked.</div>${head}${r.validation.map(v => `<div style="margin:4px 0"><span class="pill ${v.level === 'error' ? 'failed' : 'in_review'}">${esc(v.level)}</span> <span class="mono small">${esc(v.ref)}</span> <span class="small">${esc(v.msg)}</span></div>`).join('')}${extra}` });
}

async function addEntity(st) {
  const r = await modal({ title: 'Add an entity', body: `<label class="f"><span>Table name (snake_case, e.g. dim_payer)</span><input id="en"></label>
    <div class="grid g2"><label class="f"><span>Type</span><select id="et"><option value="dimension">Dimension</option><option value="fact">Fact</option></select></label>
    <label class="f"><span>Grain (one row per)</span><input id="eg" placeholder="one row per payer"></label></div><label class="f"><span>Description</span><textarea id="ed" rows="2"></textarea></label>
    <div class="muted small">A surrogate key and audit columns are not added automatically. Use Add attribute afterwards.</div>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, collect: o => { const n = slug($('#en', o).value); if (!n) { toast('Give the table a name', 'warn'); return undefined; } return { n, t: $('#et', o).value, g: $('#eg', o).value.trim(), d: $('#ed', o).value.trim() }; } }] });
  if (!r) return;
  selEnt = r.n;
  patch(st, [{ op: 'add_entity', entity: { id: r.n, name: r.n, physical_name: r.n, layer: 'gold', type: r.t, grain: r.g, description: r.d, owner: '' } }], 'Entity added');
}

export async function bind(st) {
  if (!st.a) return;
  if ($('#mValidate')) $('#mValidate').onclick = () => validateNow(st);
  if ($('#mAddEnt')) $('#mAddEnt').onclick = () => addEntity(st);
  if ($('#mYaml')) $('#mYaml').onclick = () => { sessionStorage.setItem('pf_mode_model', 'files'); st.ctx.reload(); };
  draw(st);
  bindPanel(st);
  // reference models: optional help, so one quiet control
  const packs = await api('/templates');
  const pk = packs.find(p => p.id === st.content.pack) || packs[0];
  const box = $('#tplbox');
  if (!box) return;
  if (!pk) return;
  box.innerHTML = `<select id="dsRef" aria-label="Compare with a reference model" title="${esc(`${pk.name}: ${pk.standards.join(', ')}`)}"><option value="">Compare with a reference…</option>${pk.models.map(m => `<option value="${esc(m.id)}">${esc(m.name)} (${m.entities.length} tables)</option>`).join('')}</select>`;
  $('#dsRef').onchange = ev => {
    const mdl = pk.models.find(x => x.id === ev.target.value);
    ev.target.value = '';
    if (!mdl) return;
    const mine = new Set(st.content.entities.map(e => e.physical_name.replace(/^(dim|fct)_/, '')));
    modal({ title: `${mdl.name} (reference)`, wide: true, body: `<p class="muted">${esc(mdl.description)}</p><table class="tbl"><thead><tr><th>Entity</th><th>Type</th><th>Attributes</th><th>In your model</th>${st.editable ? '<th></th>' : ''}</tr></thead><tbody>${mdl.entities.map((e, i) => { const base = e.name.replace(/^(dim|fct)_/, ''); return `<tr><td class="bold">${esc(e.name)}</td><td>${esc(e.type)}</td><td class="small muted">${esc((e.attributes || []).join(', '))}</td><td>${mine.has(base) ? pill('ok', 'present') : pill('neutral', 'missing')}</td>${st.editable ? `<td>${mine.has(base) ? '' : `<button class="btn sm" data-x="${i}">Copy into product</button>`}</td>` : ''}</tr>`; }).join('')}</tbody></table>`, buttons: [{ label: 'Close', value: null, primary: true }],
      onMount: o => $$('[data-x]', o).forEach(b => b.onclick = () => { const e = mdl.entities[+b.dataset.x]; const id = (e.type === 'fact' ? 'fct_' : 'dim_') + e.name.replace(/^(dim|fct)_/, ''); o.remove(); patch(st, [{ op: 'add_entity', entity: { id, name: e.name, physical_name: id, layer: 'gold', type: e.type, grain: e.grain || '', description: `From template ${mdl.name}.`, owner: '', attributes: (e.attributes || []).map((n, k) => ({ id: `${id}.${n}`, name: n, type: n.endsWith('_key') ? 'bigint' : 'string', nullable: k !== 0, key_role: k === 0 ? 'primary' : '', classification: 'none', description: '' })) } }], 'Entity copied from template'); }) });
  };
}
