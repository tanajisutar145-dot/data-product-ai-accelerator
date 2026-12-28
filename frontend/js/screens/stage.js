// Stage frame shared by all eight stages: header, stepper, banners, three panes, questions, comments, history.
import { drawDocsTable } from '../docs-table.js';
import { ready } from './stage-ready.js';
import { openFiles, mountFiles } from '../files-dialog.js';
import { S, api, esc, $, $$, act, toast, modal, ask, confirmBox, ago, when, pill, stateChip, avatar, isEditor, roleIs, popMenu, download, working } from '../lib.js';

const scrolled = {};   // scroll position of each stage tab

const TITLES = { intake: 'Intake', sources: 'Source Discovery', model: 'Data model', quality: 'Data quality', build: 'Build', contract: 'Data contract', publish: 'Publish' };
const ORDER = ['intake', 'sources', 'model', 'quality', 'contract', 'build', 'publish'];

// Frozen phase bar: Previous, every phase, Next. One component, used on the overview, every stage and the pack.
const short = t => t.replace(' (DDL)', '').replace(' (deploy)', '').replace(' (source to product)', '');
function sequence(prod) {
  return [{ key: 'overview', label: 'Overview', href: `#/products/${prod.id}` },
    ...prod.stages.map(s => ({ key: s.stage, label: short(s.title), href: `#/products/${prod.id}/${s.stage}`, locked: s.status === 'locked' && !s.version })),
    { key: 'pack', label: 'Engagement pack', href: `#/products/${prod.id}/pack` }];
}
// The AI's name and the job it does at each stage.
export const AI_NAME = 'Forge AI';
export const ROLE = { intake: 'Requirements Analyst', sources: 'Source Scout', model: 'Data Modeler', quality: 'Quality Inspector', build: 'Build Engineer', publish: 'Release Manager', contract: 'Contract Writer' };
const WORD = { approved: ['Approved', 'ok'], locked: ['Locked', 'ok'], draft: ['Draft', 'draft'], edited: ['Edited', 'draft'], in_review: ['In review', 'review'], ready: ['Ready', 'ready'] };

export function stepper(prod, current) {
  const seq = sequence(prod), i = seq.findIndex(s => s.key === current);
  const stages = seq.filter(s => prod.stages.some(x => x.stage === s.key));
  const done = prod.stages.filter(x => (x.status === 'approved' || x.status === 'locked') && x.version).length;
  const pct = Math.round(100 * done / stages.length);
  const nav = (s, dir) => !s ? '<span class="pb-btn off"></span>' : s.locked
    ? `<button class="btn pb-btn" disabled title="Locked: approve the current phase first">${dir === 'n' ? `Next: ${esc(s.label)} &#128274;` : '&larr; Previous'}</button>`
    : `<a class="btn pb-btn ${dir === 'n' ? 'p' : ''}" href="${s.href}" data-nav="${dir}" title="${esc(s.label)}">${dir === 'n' ? `Next: ${esc(s.label)} &rarr;` : `&larr; ${esc(s.label)}`}</a>`;
  const card = (s, k) => {
    const st = prod.stages.find(x => x.stage === s.key);
    const gated = s.locked;
    const [word, tone] = gated ? ['Waiting', 'wait'] : st.stale ? ['Stale', 'stale'] : (WORD[st.status] || [st.status, 'draft']);
    const icon = gated ? '&#128274;' : (st.status === 'approved' || st.status === 'locked') && !st.stale ? '&#10003;' : '';
    const tip = gated ? 'Locked until the previous stage is approved' : st.status === 'in_review' ? 'In review: waiting for an approver' : st.stale ? 'Stale: an earlier stage changed' : `${s.label} · ${ROLE[s.key]}`;
    return `<a class="pb-card ${tone} ${s.key === current ? 'on' : ''}" ${gated ? '' : `href="${s.href}"`} title="${esc(`${tip} · ${word}`)}" data-stage="${s.key}">
      <span class="pb-ic">${icon || k + 1}</span><span class="pb-tx"><b>${esc(s.label)}</b></span>${st.blocking ? `<span class="qb" title="${st.blocking} blocking question(s)">${st.blocking}</span>` : ''}</a>`;
  };
  return `<div class="phasebar slim" role="navigation" aria-label="Phases">
    <div class="pb-row"><a class="pb-link ${current === 'overview' ? 'on' : ''}" href="#/products/${prod.id}" title="Overview" aria-label="Overview"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/></svg></a>
      <div class="pb-cards">${stages.map(card).join('')}</div>${nav(seq[i + 1], 'n')}
      <a class="pb-link ${current === 'pack' ? 'on' : ''}" href="#/products/${prod.id}/pack" title="Engagement pack" aria-label="Engagement pack">&#9733;</a></div>
    <div class="pb-prog" title="${done} of ${stages.length} stages approved"><i style="width:${pct}%"></i></div></div>`;
}


// The input documents, loaded after the page is drawn.
async function fillRail(st) {
  const { pid, stage } = st;
  try {
    const [docs, req] = await Promise.all([api(`/products/${pid}/documents`).catch(() => null), api(`/products/${pid}/requirement`).catch(() => null)]);
    if (docs && $('#docsBody')) {
      $('#docsN').textContent = docs.documents.length;
      if (stage === 'intake') drawDocsTable({ pid, editable: st.editable, documents: docs.documents, summary: req && req.has_doc && req.summary ? req.summary.text : '', reload: st.reload, rescan: () => st.doGen() });
    }
  } catch (e) { /* the rail is optional; the stage still works */ }
}

// Previous / Next step bar. Steps: Overview, the nine stages, Engagement pack.
export function stepNav() { return ''; }  // the phase bar at the top now carries Previous and Next

export default async function render(ctx) {
  const pid = +ctx.params[0], stage = ctx.params[1];
  const ver = ctx.query.version ? '?version=' + ctx.query.version : '';
  const [prod, d] = await Promise.all([api('/products/' + pid), api(`/products/${pid}/stage/${stage}${ver}`)]);
  const mod = (await import(`./stages/${stage}.js`));
  const a = d.artifact;
  const cur = d.versions[0];
  const viewingOld = a && cur && a.version !== cur.version;
  const state = d.status.status;
  const editor = isEditor();
  const st = { ctx, pid, stage, prod, d, a, content: a ? a.content : null, status: d.status, state: a ? a.state : null, editor, viewingOld,
    editable: editor && a && !viewingOld && a.state !== 'in_review' && a.state !== 'locked', reload: () => ctx.reload(), tab: sessionStorage.getItem('pf_tab_' + stage) || 'questions' };
  const idx = ORDER.indexOf(stage);
  const locked = state === 'locked';
  const openQ = d.questions.filter(q => q.status === 'open');
  const blocking = openQ.filter(q => q.severity === 'blocking').length;
  const assumed = d.questions.filter(q => q.status === 'assumed');
  const deferred = d.questions.filter(q => q.status === 'deferred');

  const gen = !locked && editor && state !== 'in_review';
  const btns = [];
  if (gen && !a && stage !== 'sources') btns.push(`<button class="btn p" id="bGen">${mod.generateLabel || 'Generate with AI'}</button>`);
  if (editor && a && !viewingOld && ['draft', 'edited'].includes(a.state)) btns.push(`<button class="btn p" id="bSubmit" ${blocking ? `disabled title="${blocking} blocking question(s) must be answered first"` : ''}>Submit for approval</button>`);
  if (a && !viewingOld && a.state === 'in_review' && roleIs('approver')) btns.push('<button class="btn p" id="bApprove">Approve</button>');
  if (a && !viewingOld && a.state === 'in_review' && roleIs('approver', 'reviewer', 'admin')) btns.push('<button class="btn" id="bChanges">Request changes</button>');
  if (a && !viewingOld && a.state === 'approved' && roleIs('approver')) btns.push('<button class="btn" id="bLock" title="Make this version immutable">Lock version</button>');
  if (a && (mod.exportFormats || []).length) btns.push('<button class="btn" id="bExp">Export &#9662;</button>');
  if (a) btns.push('<button class="btn" id="bFiles" title="View and edit the generated files of this stage">Generated files</button>');
  if (a && editor) btns.push('<button class="btn" id="bReset" title="Start this stage over">Reset</button>');
  if (a) btns.push('<button class="btn" id="bDiff" title="Compare with the last approved version">Diff</button>');
  if (a) btns.push('<button class="btn" id="bHist" title="Versions and approvals of this stage">History</button>');
  btns.push('<button class="btn" id="pHelp" title="Help for this stage">?</button>');

  const hint = !a ? 'Not started yet.' : a.state === 'approved' ? `Editing approved work creates v${a.version + 1} and marks later stages stale.` : a.state === 'in_review' ? 'Editing is paused until it is approved or changes are requested.'
    : a.state === 'locked' ? 'Locked: this version cannot change.' : 'AI drafted this. Review it, answer the questions, then submit.';
  const MORE = ['bLock', 'bExp', 'bFiles', 'bReset', 'bDiff', 'bHist'];
  const moreBtns = btns.filter(b => MORE.some(i => b.includes(`id="${i}"`)));
  const mainBtns = btns.filter(b => !moreBtns.includes(b));
  const moreHtml = moreBtns.length ? `<div class="moremenu"><button class="btn" id="bMore" aria-haspopup="true">&#8943; More</button><div class="more-list hide" id="moreList">${moreBtns.join('')}</div></div>` : '';
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head" style="align-items:flex-start"><div><div class="row wrap"><h1 class="st-prod" title="${esc(prod.name)}">${esc(prod.name)}</h1><span class="st-sep">&rsaquo;</span><h1 title="${esc(`Step ${idx + 1} of ${ORDER.length}. ${hint}`)}">${esc(TITLES[stage])}</h1>
    ${a ? `<select id="verSel" aria-label="Version">${d.versions.map(v => `<option value="${v.version}" ${v.version === a.version ? 'selected' : ''}>v${v.version} - ${esc(v.state)}</option>`).join('')}</select>${stateChip(a.stale ? 'stale' : a.state)}` : pill('ready', 'Not started')}
    <label class="small">Domain pack <select id="domSel" ${editor ? '' : 'disabled'}><option value="${esc(prod.template_pack || '')}">${esc(prod.template_pack || '-')}</option></select></label>
    ${S.me.session ? '' : `<span class="pill neutral" title="Data sent to the AI provider">AI: ${esc(S.me.ai.mode)}</span>`}<span id="notes" class="row wrap" style="gap:6px"></span>
    ${assumed.length && a && ['draft', 'edited', 'in_review'].includes(a.state) ? `<button class="btn sm" id="bAssume" title="Shown to the approver">&#9888; ${assumed.length} assumption${assumed.length > 1 ? 's' : ''}</button>` : ''}</div></div><span class="sp"></span><div class="row wrap">${mainBtns.join('')}${moreHtml}</div></div>
  ${stepper(prod, stage)}
  <div class="stage-scroll">
  <div class="stage" style="--lw:${mod.leftWidth || '240px'};--rw:350px">
    <div class="pane scroll" id="pLeft">${mod.leftTitle ? `<div class="ph">${mod.leftTitle}</div>` : ''}<div class="pb" id="left"></div></div>
    <div class="pane" id="pMid"><div class="pb" id="mid" style="min-height:320px"></div></div>
    <div id="pRight"></div>
  </div>${stepNav(prod, stage)}</div>`;
  ctx.crumb([{ label: 'Products', href: '#/' }, { label: prod.name, href: '#/products/' + pid }, { label: TITLES[stage] }]);
  if ($('#bMore')) {
    $('#bMore').onclick = e => { e.stopPropagation(); $('#moreList').classList.toggle('hide'); };
    document.addEventListener('click', e => { const l = $('#moreList'); if (l && !e.target.closest('#bMore') && !e.target.closest('.menu')) l.classList.add('hide'); });
  }

  api('/domain-packs').then(list => {                     // names arrive after the page is drawn
    const sel = $('#domSel'); if (!sel) return;
    sel.innerHTML = list.map(x => `<option value="${esc(x.id)}" ${x.id === prod.template_pack ? 'selected' : ''}>${esc(x.name)}</option>`).join('');
    sel.onchange = async () => { if (await act(() => api(`/products/${pid}/domain-pack`, { method: 'PUT', body: { pack_id: sel.value } }), 'Domain pack changed. Regenerate a stage to apply it.')) prod.template_pack = sel.value; else sel.value = prod.template_pack; };
  }).catch(() => {});
  if ($('#bAssume')) $('#bAssume').onclick = () => modal({ title: `${assumed.length} assumption${assumed.length > 1 ? 's' : ''} in this draft`,
    body: `<p class="small muted">These answers were assumed, not confirmed. They are listed for the approver.</p><ul>${assumed.map(q => `<li style="margin-bottom:6px">${esc(q.text)}</li>`).join('')}</ul>`,
    buttons: [{ label: 'Close', value: true, primary: true }] });

  // messages about this stage: a small button each beside the version, the text opens in a popup
  const notes = [];
  if (d.status.stale) notes.push({ label: '&#9888; Stale', title: 'This stage is stale', text: 'An upstream stage changed after it was approved. Regenerate this stage, review the changes and approve it again.', regen: !!gen });
  if (a && a.state === 'in_review') notes.push({ label: 'In review', title: 'In review', text: `Editing is paused. ${roleIs('approver') ? 'Approve it or request changes.' : 'An Approver will approve it or request changes.'}` });
  if (a && a.state === 'locked') notes.push({ label: '&#128274; Locked', title: 'Locked', text: 'This version cannot change. Regenerate to start a new version.' });
  if (blocking && a) notes.push({ label: `&#9888; ${blocking} blocking`, title: `${blocking} blocking question(s)`, text: 'Answer them before you submit this stage. They are under To do on the Activity tab.' });
  if (state === 'locked' && !a) notes.push({ label: '&#128274; Locked', title: 'Locked', text: 'This stage is locked until the previous stage is approved.' });
  $('#notes').innerHTML = notes.map((n, k) => `<button class="btn sm" data-note="${k}">${n.label}</button>`).join('')
    + (viewingOld ? ` <a class="small" href="#/products/${pid}/${stage}">Old version v${a.version}: go to the latest</a>` : '');
  $$('#notes [data-note]').forEach(b => b.onclick = async () => {
    const n = notes[+b.dataset.note];
    const go = await modal({ title: n.title, body: `<p>${esc(n.text)}</p>`, buttons: [{ label: 'Close', value: null, primary: !n.regen }, ...(n.regen ? [{ label: 'Regenerate now', value: true, primary: true }] : [])] });
    if (go) await st.doGen();
  });
  fillRail(st);

  // stage specific content
  if (!a) {
    $('#pLeft').classList.add('hide'); $('#pRight').classList.add('hide');
    $('.stage').style.gridTemplateColumns = '1fr';
    $('#mid').innerHTML = mod.empty ? mod.empty(st) : ready(st, gen ? `<button class="btn p" id="bGen3">${mod.generateLabel || 'Generate'}</button>` : '');
    if (state === 'locked') $('#mid').innerHTML = `<div class="empty"><h3>Locked</h3><p>Approve the previous stage first. Stages unlock in order so each one builds on approved work.</p><a class="btn" href="#/products/${pid}/${ORDER[idx - 1]}">Go to ${esc(TITLES[ORDER[idx - 1]])}</a></div>`;
  } else {
    $('#left').innerHTML = mod.left ? mod.left(st) : '';
    $('#pRight').classList.add('hide');                     // the right panel is now the Activity tab
    const noLeft = !mod.left || (mod.hideLeft && mod.hideLeft(st));
    $('.stage').style.gridTemplateColumns = noLeft ? '1fr' : 'var(--lw) minmax(0,1fr)';
    if (noLeft) $('#pLeft').classList.add('hide');
    // Every stage has two views of the same content: the Form (this stage's screen) and Files (YAML, SQL, code: list, view, edit).
    const m0 = sessionStorage.getItem('pf_mode_' + stage);
    st.mode = (m0 === 'files' && !mod.noFilesTab) || m0 === 'activity' || (m0 === 'documents' && stage === 'intake') ? m0 : 'form';
    const nDocs = (st.content.documents || (st.content.document ? [1] : [])).length;
    const nAct = openQ.length + (a && mod.todos ? mod.todos(st).length : 0) + openTasks(d);      // what the To do box lists
    const extra = a && mod.barExtra ? mod.barExtra(st) || '' : '';   // a stage's own control, left of Regenerate
    const run = (extra ? `<div class="bar-extra">${extra}</div>` : '') + (gen && a ? `<button class="btn sm ${d.status.stale ? 'p' : ''}" id="bRun" style="${extra ? 'margin-left:8px' : 'margin-left:auto'};margin-bottom:4px">&#8635; Regenerate</button>` : '');
    const bar = `<div class="vmode seg folder" id="vmode">${stage === 'intake' ? `<span data-m="documents" class="${st.mode === 'documents' ? 'on' : ''}">Input documents<span class="tb">${nDocs}</span></span>` : ''}${mod.sections ? mod.sections.map(([k, l]) => `<span data-m="form" data-sec="${k}" class="${st.mode === 'form' && mod.section() === k ? 'on' : ''}">${l}</span>`).join('') : `<span data-m="form" class="${st.mode === 'form' ? 'on' : ''}">${{ intake: 'Extracted requirements', model: 'Model', quality: 'Rules', contract: 'Contract', publish: 'Checklist' }[stage] || 'Specification'}</span>`}${mod.noFilesTab ? '' : `<span data-m="files" class="${st.mode === 'files' ? 'on' : ''}">${mod.filesLabel || 'Generated files'}</span>`}<span data-m="activity" class="${st.mode === 'activity' ? 'on' : ''}">Activity${nAct ? `<span class="tb">${nAct}</span>` : ''}</span>${run}</div>`;
    $('#mid').innerHTML = bar + (st.mode === 'files' ? '<div id="filesHost"></div>' : st.mode === 'activity' ? '<div id="actHost"></div>' : st.mode === 'documents' ? '<div class="fm" id="docsCard"><div class="fm-head"><h3>Input documents <span id="docsN"></span></h3><span class="fm-path">&#8962; / input-documents</span><span class="sp"></span><span id="docsActions" class="row wrap"></span></div><div id="docsBody"><span class="muted small">Loading...</span></div></div>' : mod.center(st));
    if (st.mode === 'activity') {                          // Activity: To do and Comments
      $('#actHost').appendChild($('#pRight')); $('#pRight').classList.remove('hide');
      $('#pLeft').classList.add('hide');
      $('.stage').style.gridTemplateColumns = '1fr';
    }
  }
  st.todos = a && mod.todos ? mod.todos(st) : [];
  st.openTodo = mod.openTodo;
  if (a && st.mode === 'activity') renderActivity(st, mod);
  if (a && st.mode === 'files') { st.files = mod.mountTree ? await mod.mountTree($('#filesHost'), st) : await mountFiles($('#filesHost'), st); }
  else if ((!st.mode || st.mode === 'form') && mod.bind && (a || mod.empty)) await mod.bind(st);   // a stage not generated yet has nothing to bind
  const sc = $('.stage-scroll');                          // a redraw after an edit keeps the place
  if (sc) {
    const key = [pid, stage, st.mode || 'form', mod.section ? mod.section() : ''].join('/');
    sc.style.setProperty('--tabh', `${$('.vmode', sc)?.offsetHeight || 0}px`);   // file list headers stick below the tab bar
    sc.style.setProperty('--sch', `${sc.clientHeight}px`);
    sc.scrollTop = scrolled[key] || 0;
    sc.onscroll = () => { scrolled[key] = sc.scrollTop; };
  }
  if (a && mod.bindBar) mod.bindBar(st);                  // the stage's bar control works on every tab
  if ($('#vmode')) $$('#vmode span').forEach(e => e.onclick = async () => {
    if (!e.dataset.sec && e.dataset.m === st.mode) return;
    if (st.files && st.files.dirty() && !(await confirmBox('Discard your changes?', 'The open file has changes that are not saved.', 'Discard', true))) return;
    if (e.dataset.sec) { mod.setSection(e.dataset.sec); sessionStorage.setItem('pf_mode_' + stage, 'form'); ctx.reload(); return; }
    sessionStorage.setItem('pf_mode_' + stage, e.dataset.m); ctx.reload();
  });

  // header actions
  const doGen = async (body = {}) => {
    const kept = stage === 'sources' ? 'included tables, your decisions, edited and removed relationships, and PHI/PII tags' : 'fields you changed by hand, where possible, and answered questions';
    if (a && !(await confirmBox('Regenerate this stage?', `${stage === 'sources' ? 'Profiles your sources again and creates' : 'Creates'} a new version that needs approval. Kept: ${kept}.`, 'Regenerate'))) return;
    const r = await working(mod.generateLabel || 'Generate', stage, () => act(() => api(`/products/${pid}/stage/${stage}/generate`, { method: 'POST', body }), 'Draft generated'));
    if (r) ctx.reload();
  };
  st.doGen = doGen;
  if ($('#bHist')) $('#bHist').onclick = () => openHistory(st);
  ['bGen', 'bGen2', 'bGen3', 'bReady', 'bRun'].forEach(i => { const e = $('#' + i); if (e) e.onclick = () => (mod.onGenerate ? mod.onGenerate(st, doGen) : doGen()); });
  if ($('#verSel')) $('#verSel').onchange = e => ctx.go(`#/products/${pid}/${stage}${+e.target.value === cur.version ? '' : '?version=' + e.target.value}`);
  if ($('#bFiles')) $('#bFiles').onclick = () => { if (mod.noFilesTab) { mod.setSection('overview'); sessionStorage.setItem('pf_mode_' + stage, 'form'); } else sessionStorage.setItem('pf_mode_' + stage, 'files'); ctx.reload(); };
  if ($('#bReset')) $('#bReset').onclick = async () => {
    const later = ORDER.slice(idx);
    const ok = await confirmBox(`Reset ${TITLES[stage]}?`, `This removes every version, question and comment of <b>${later.map(s => esc(TITLES[s])).join(', ')}</b>${later.length > 1 ? ' (later stages were built on this one)' : ''}, and you start again from scratch.${stage === 'intake' ? ' The uploaded requirement document is removed too.' : ''} Tables already deployed to a target are not touched. This cannot be undone.`, 'Reset', true);
    if (ok && await act(() => api(`/products/${pid}/stage/${stage}/reset`, { method: 'POST' }), 'Stage reset.')) ctx.reload();
  };
  if ($('#bSubmit')) $('#bSubmit').onclick = async () => { if (await act(() => api(`/products/${pid}/stage/${stage}/submit`, { method: 'POST' }), 'Submitted for approval')) ctx.reload(); };
  if ($('#bApprove')) $('#bApprove').onclick = () => approveDialog(st);
  if ($('#bChanges')) $('#bChanges').onclick = async () => { const t = await ask('Request changes', 'What needs to change?', { textarea: true, okLabel: 'Send back' }); if (t && await act(() => api(`/products/${pid}/stage/${stage}/request-changes`, { method: 'POST', body: { reason: t } }), 'Sent back for changes')) ctx.reload(); };
  if ($('#bLock')) $('#bLock').onclick = async () => { if (await confirmBox('Lock this version?', 'A locked version cannot be edited. Regenerating later creates a new version.', 'Lock') && await act(() => api(`/products/${pid}/stage/${stage}/lock`, { method: 'POST' }), 'Locked')) ctx.reload(); };
  if ($('#bExp')) $('#bExp').onclick = e => popMenu(e.currentTarget, mod.exportFormats.map(([label, fmt]) => ({ label, run: () => act(() => download(`/products/${pid}/export?stage=${stage}&format=${fmt}&version=${a.version}`)) })));
  if ($('#bDiff')) $('#bDiff').onclick = () => ctx.go(`#/products/${pid}/diff?stage=${stage}`);
  $('#pHelp').onclick = () => ctx.go('#/help/stage-' + stage);
}

async function approveDialog(st) {
  const { pid, stage, d, a } = st;
  let diffTxt = '';
  try { const df = await api(`/products/${pid}/diff?stage=${stage}`); diffTxt = df.kind === 'structural' ? `${df.summary.added} added, ${df.summary.changed} changed, ${df.summary.removed} removed since v${df.from}` : `${df.summary.added} line(s) added, ${df.summary.removed} removed since v${df.from}`; } catch (e) { diffTxt = 'No earlier version to compare.'; }
  const assumed = d.questions.filter(q => q.status === 'assumed'), deferred = d.questions.filter(q => q.status === 'deferred');
  const r = await modal({
    title: `Approve ${TITLES[stage]} v${a.version}`, wide: true,
    body: `<div class="banner info">${esc(diffTxt)}</div>
      <h3>Assumptions made by the AI (${assumed.length})</h3>${assumed.length ? `<ul>${assumed.map(q => `<li>${esc(q.text)} <span class="muted">default: ${esc(JSON.stringify(q.default))}</span></li>`).join('')}</ul>` : '<p class="muted">None.</p>'}
      <h3>Deferred questions (${deferred.length})</h3>${deferred.length ? `<ul>${deferred.map(q => `<li>${esc(q.text)}</li>`).join('')}</ul>` : '<p class="muted">None.</p>'}
      <p class="muted small">Content hash: <span class="mono">${esc(a.content_hash.slice(0, 24))}...</span> &middot; created by ${esc(a.created_by)}, editors: ${esc(a.editors.join(', ') || 'none')}</p>
      <label class="f"><span>Reason for approval (required, recorded in the audit log)</span><textarea id="apr" rows="3"></textarea></label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Approve', primary: true, collect: o => { const v = $('#apr', o).value.trim(); if (!v) { $('#apr', o).focus(); return undefined; } return { v }; } }],
  });
  if (r && await act(() => api(`/products/${pid}/stage/${stage}/approve`, { method: 'POST', body: { reason: r.v } }), 'Approved. The next stage is unlocked.')) st.ctx.reload();
}

// ------------------------------------------------------------------ Activity: what to do, and comments
function renderActivity(st, mod) {
  const draw = () => {
    const n = st.d.questions.filter(q => q.status === 'open').length + st.todos.length + openTasks(st.d);
    const ready = st.stage === 'intake'                  // the readiness check belongs to what has to be done
      ? `${mod.analystExtra ? mod.analystExtra(st) : ''}${st.editable ? '<button class="btn sm" id="bReady" style="margin-top:8px">Run readiness check</button>' : ''}` : '';
    $('#pRight').innerHTML = `<div class="ds-steps"><div class="ds-step"><b class="ds-head">To do${n ? ` (${n})` : ''}</b><div id="rbody">${questionsPanel(st)}</div>${tasksPanel(st)}${ready}</div>
      <div class="ds-step"><b class="ds-head">Comments</b><div id="cbody">${commentsPanel(st)}</div></div>
      <div class="ds-step"><b class="ds-head">Recent activity</b><div id="hbody"><span class="small muted">Loading...</span></div></div></div>`;
    bindQuestions(st);
    bindTasks(st, draw);
    bindComments(st);
    recentActivity(st);
  };
  st.drawRight = draw;
  draw();
}

// Tasks people add by hand, kept per phase. A ticked one stays, struck through, until it is removed.
const openTasks = d => (d.tasks || []).filter(t => !t.done_at).length;

function tasksPanel(st) {
  const rows = (st.d.tasks || []).map(t => `<div class="row" style="gap:8px;padding:5px 0;border-bottom:1px solid var(--border)"><input type="checkbox" data-task="${t.id}" aria-label="Done: ${esc(t.text)}" ${t.done_at ? 'checked' : ''}>
    <span class="small" style="flex:1;min-width:0${t.done_at ? ';text-decoration:line-through;color:var(--muted)' : ''}">${esc(t.text)}</span>
    <span class="small muted nowrap">${t.done_at ? `done by ${esc(t.done_by)} ${ago(t.done_at)}` : `${esc(t.created_by)} ${ago(t.at)}`}</span><button class="btn sm ghost" data-untask="${t.id}" title="Remove this task">&#10005;</button></div>`).join('');
  return `${rows}<div class="row" style="gap:8px;padding-top:6px"><input id="taskNew" maxlength="300" placeholder="Add a task" aria-label="Add a task" style="flex:1"><button class="btn sm" id="taskAdd">Add</button></div>`;
}

function bindTasks(st, redraw) {
  const save = async (path, method, body) => {
    const list = await act(() => api(`/products/${st.pid}${path}`, { method, body }));
    if (!list) return;
    st.d.tasks = list;
    st.log = null;                                          // Recent activity is read again
    redraw();
    const tab = $('#vmode span[data-m="activity"]'), n = st.d.questions.filter(q => q.status === 'open').length + st.todos.length + openTasks(st.d);
    if (tab) { tab.querySelector('.tb')?.remove(); if (n) tab.insertAdjacentHTML('beforeend', `<span class="tb">${n}</span>`); }
  };
  const add = () => { const text = $('#taskNew').value.trim(); if (text) save(`/stage/${st.stage}/todos`, 'POST', { text }); };
  $('#taskAdd').onclick = add;
  $('#taskNew').onkeydown = e => { if (e.key === 'Enter') add(); };
  $$('[data-task]').forEach(x => x.onchange = () => save(`/todos/${x.dataset.task}`, 'PUT', { done: x.checked }));
  $$('[data-untask]').forEach(x => x.onclick = async () => { if (await confirmBox('Remove this task?', 'It cannot be brought back.', 'Remove', true)) save(`/todos/${x.dataset.untask}`, 'DELETE'); });
}

// Who changed this phase, and when: the product's audit entries that belong to it, newest first. The full log stays under Admin.
const DID = { edit: 'edited it', submit: 'submitted it for approval', approve: 'approved it', request_changes: 'asked for changes', lock: 'locked it', reset: 'reset it',
  'comment.add': 'added a comment', 'questions.raised': 'raised questions', 'question.answer': 'answered a question', 'question.assume': 'recorded an assumption',
  'question.accept_default': 'used a recommended answer', 'question.assign': 'assigned a question', 'question.defer': 'deferred a question', 'question.withdraw': 'withdrew a question',
  'question.accept_high_confidence': 'accepted recommended answers', 'question.accept_all_demo': 'accepted recommended answers', 'file.edit': 'edited a file',
  'file.delete': 'deleted a file', 'file.restore': 'restored a file', 'file.regenerate': 'regenerated a file', 'git.push_files': 'synced files to Git', 'git.push': 'pushed the release to Git',
  'stage.stale': 'marked it out of date', 'stage.reset': 'reset it', 'sources.selection': 'changed the selected tables', 'quality.edit': 'changed the rules', 'quality.design': 'changed the rule settings',
  'pipeline.settings': 'changed the pipeline settings', 'model.strategy': 'changed the model type', 'copilot.accept': 'accepted an AI change', 'copilot.reject': 'rejected an AI change',
  'todo.add': 'added a task', 'todo.done': 'finished a task', 'todo.reopen': 'reopened a task', 'todo.delete': 'removed a task', 'release.publish': 'published a release', 'release.check': 'ticked a publishing step', 'release.note': 'commented on a publishing step', 'release.uncheck': 'unticked a publishing step', 'release.retire': 'retired a release', 'release.reinstate': 'reinstated a release' };
const OWNER = { 'pipeline.settings': 'build', 'model.strategy': 'model', 'copilot.accept': 'model', 'copilot.reject': 'model', 'git.push': 'publish' };

function ofStage(e, st) {
  const [head] = e.action.split('.'), ref = String(e.object_ref || '');
  if (e.action === 'export' || e.action === 'job.generate') return false;     // the new version already says it was generated
  if (OWNER[e.action]) return OWNER[e.action] === st.stage;
  if (head === 'release') return st.stage === 'publish';
  if (head === 'file') return ref.startsWith(st.stage + '/');
  if (head === 'git') { try { return JSON.parse(e.detail_json || '{}').stage === st.stage; } catch (x) { return false; } }
  if (/^Q\d+$/.test(ref)) return st.d.questions.some(q => 'Q' + q.id === ref);
  if (['comment', 'question', 'questions', 'stage', 'todo'].includes(head)) return ref === st.stage;
  return head === st.stage;
}

async function recentActivity(st) {
  st.log ||= (await api(`/products/${st.pid}/activity`).catch(() => [])).filter(e => ofStage(e, st));
  const box = $('#hbody');
  if (!box) return;
  const said = e => (e.action.endsWith('.version') ? `created ${esc(String(e.object_ref).split(' ').pop())}` : DID[e.action] || DID[e.action.split('.')[1]] || esc(e.action));
  const line = e => `<div class="row small" style="gap:8px;padding:4px 0;border-bottom:1px solid var(--border)"><b>${esc(e.actor)}</b><span style="flex:1">${said(e)}</span><span class="muted" title="${esc(when(e.at))}">${ago(e.at)}</span></div>`;
  box.innerHTML = st.log.slice(0, st.allLog ? st.log.length : 5).map(line).join('') || '<div class="small muted" style="padding:6px 0">No activity yet.</div>';
  if (st.log.length > 5) {
    box.insertAdjacentHTML('beforeend', `<a class="small" id="hAll">${st.allLog ? 'Show fewer' : `Show all ${st.log.length}`}</a>`);
    $('#hAll').onclick = () => { st.allLog = !st.allLog; recentActivity(st); };
  }
}

function qCard(q, st) {
  const can = st.editor || (S.user.role === 'reviewer' && [S.user.username, 'reviewer'].includes(q.asked_of)) || roleIs('approver');
  const open = q.status === 'open';
  const def = q.default !== null && q.default !== undefined ? `<div class="def"><b>Recommended:</b> ${esc(typeof q.default === 'object' ? JSON.stringify(q.default) : q.default)} <span class="muted small">(${Math.round((q.confidence || 0) * 100)}% confident${q.default_why ? ': ' + esc(q.default_why) : ''})</span></div>` : '';
  const sug = q.default !== null && q.default !== undefined ? esc(typeof q.default === 'object' ? JSON.stringify(q.default) : String(q.default)) : 'Confirmed for the demo';
  const input = !open ? '' : (q.qtype === 'choice' && q.options ? `<select data-ans="${q.id}" data-sug="${sug}"><option value="">Choose...</option>${q.options.map(o => `<option>${esc(o)}</option>`).join('')}</select>` : `<input data-ans="${q.id}" data-sug="${sug}" placeholder="Your answer" style="width:100%">`);
  return `<div class="qcard ${q.severity} ${open ? '' : 'done'}" data-q="${q.id}">
    <div class="row">${pill(q.severity, q.severity === 'blocking' ? 'Blocking' : 'Non-blocking')}${pill(q.status)}<span class="sp"></span><span class="small muted">to ${esc(q.asked_of)}</span></div>
    <div class="t">${esc(q.text)}</div><div class="w">Why it matters: ${esc(q.why)}${q.element_ref ? ` &middot; <span class="mono">${esc(q.element_ref)}</span>` : ''}</div>
    ${open ? def + input : `<div class="def"><b>${q.status === 'answered' ? 'Answer' : q.status === 'assumed' ? 'Assumed' : 'Status'}:</b> ${esc(q.answer !== null && q.answer !== undefined ? (typeof q.answer === 'object' ? JSON.stringify(q.answer) : q.answer) : (q.status === 'assumed' ? JSON.stringify(q.default) : '-'))} <span class="muted small">${q.answered_by ? 'by ' + esc(q.answered_by) + ' ' + ago(q.answered_at) : ''}</span></div>`}
    ${can ? `<div class="acts">${open ? `<button class="btn sm p" data-a="answer">Answer</button>${q.default !== null && q.default !== undefined ? '<button class="btn sm" data-a="default">Use recommended</button>' : ''}${q.severity !== 'blocking' ? '<button class="btn sm" data-a="assume">Assume and note</button>' : ''}<button class="btn sm" data-a="assign">Assign</button>${q.severity !== 'blocking' ? '<button class="btn sm ghost" data-a="defer">Defer</button>' : ''}<button class="btn sm ghost" data-a="withdraw">Withdraw</button>` : `<button class="btn sm" data-a="reopen">Reopen</button>`}</div>` : ''}</div>`;
}

function questionsPanel(st) {
  const qs = st.d.questions;
  const open = qs.filter(q => q.status === 'open');
  const done = qs.filter(q => q.status !== 'open' && q.status !== 'withdrawn').length;
  const high = open.filter(q => q.severity !== 'blocking' && q.default !== null && q.default !== undefined && (q.confidence || 0) >= 0.6);
  const show = st.showAll ? qs.filter(q => q.status !== 'withdrawn') : open;
  const problem = t => `<div class="row" style="gap:8px;padding:6px 0;border-bottom:1px solid var(--border)"><span class="pill ${t.level === 'error' ? 'failed' : 'in_review'}" title="${t.level === 'error' ? 'Blocks submit for approval' : 'Does not block submit'}">${esc(t.level)}</span>
    <span class="small" style="flex:1;min-width:0"><b class="mono">${esc(t.ref)}</b> ${esc(t.msg)}</span>${st.openTodo ? `<button class="btn sm" data-todo="${esc(t.ref)}">${st.editable ? 'Fix' : 'View'}</button>` : ''}</div>`;
  return `${st.todos.map(problem).join('')}
  ${show.map(q => qCard(q, st)).join('') || (st.todos.length || st.d.tasks?.length ? '' : '<div class="small muted" style="padding:6px 0">Nothing to do.</div>')}
  ${done ? `<label class="small"><input type="checkbox" id="qAll" ${st.showAll ? 'checked' : ''}> Show ${done} answered</label>` : ''}
  ${high.length && st.editor && st.a && st.a.state !== 'in_review' ? `<button class="btn sm" id="qHigh">Accept ${high.length} high-confidence recommended answer(s)</button>` : ''}
  ${S.user.role === 'demo' && st.editor && st.a && st.a.state !== 'in_review' && open.some(q => q.default != null) ? `<button class="btn sm p" id="qAllDemo" title="Demo only">Use all recommended answers (${open.filter(q => q.default != null).length})</button>` : ''}`;
}

function bindQuestions(st) {
  $$('[data-todo]').forEach(a => a.onclick = () => { if (st.openTodo(a.dataset.todo, st)) return; sessionStorage.setItem('pf_mode_' + st.stage, 'form'); st.ctx.reload(); });
  $('#qAll') && ($('#qAll').onchange = e => { st.showAll = e.target.checked; st.drawRight(); });
  $('#qAllDemo') && ($('#qAllDemo').onclick = async () => { const r = await act(() => api(`/products/${st.pid}/stage/${st.stage}/accept-all`, { method: 'POST' })); if (r) { toast(`${r.accepted} recommended answer(s) used`); st.reload(); } });
  $('#qHigh') && ($('#qHigh').onclick = async () => { const r = await act(() => api(`/products/${st.pid}/stage/${st.stage}/accept-defaults`, { method: 'POST' })); if (r) { toast(`${r.accepted} assumption(s) recorded and listed for the approver`); st.reload(); } });
  $$('#rbody .qcard').forEach(card => {
    const id = +card.dataset.q;
    card.querySelectorAll('[data-a]').forEach(b => b.onclick = async () => {
      const a = b.dataset.a;
      let r;
      if (a === 'answer') { const v = $('[data-ans]', card).value.trim(); if (!v) { toast('Type or choose an answer first', 'warn'); return; } r = await act(() => api(`/questions/${id}/answer`, { method: 'POST', body: { answer: v } })); }
      else if (a === 'default') r = await act(() => api(`/questions/${id}/accept-default`, { method: 'POST' }));
      else if (a === 'assume') r = await act(() => api(`/questions/${id}/assume`, { method: 'POST' }), 'Assumption recorded and marked for the approver');
      else if (a === 'defer') r = await act(() => api(`/questions/${id}/defer`, { method: 'POST' }), 'Deferred. It will be listed at approval.');
      else if (a === 'withdraw') r = await act(() => api(`/questions/${id}/withdraw`, { method: 'POST' }), 'Withdrawn');
      else if (a === 'reopen') r = await act(() => api(`/questions/${id}/reopen`, { method: 'POST' }));
      else if (a === 'assign') { const v = await ask('Assign question', 'Who should answer? (a username such as "reviewer", or a role)', { value: 'reviewer' }); if (!v) return; r = await act(() => api(`/questions/${id}/assign`, { method: 'POST', body: { assign_to: v } }), 'Assigned. It appears in their inbox.'); }
      if (r) { if (r.note) toast(r.note, 'warn'); st.reload(); }
    });
  });
}

function commentsPanel(st) {
  const cs = st.d.comments;
  return `${cs.map(c => `<div class="qcard ${c.resolved ? 'done' : ''}"><div class="row">${avatar(c.author)}<b>${esc(c.author)}</b><span class="muted small">${ago(c.created_at)}</span><span class="sp"></span>${c.element_ref ? `<span class="pill neutral">${esc(c.element_ref)}</span>` : ''}</div><div style="margin:5px 0">${esc(c.text)}</div><button class="btn sm ghost" data-r="${c.id}">${c.resolved ? 'Reopen' : 'Resolve'}</button></div>`).join('')}
  <div class="row" style="gap:8px"><input id="ctxt" placeholder="Add a comment for reviewers..." aria-label="Comment" style="flex:1"><button class="btn sm p" id="cadd">Add</button></div>`;
}
function bindComments(st) {
  const add = async () => { const t = $('#ctxt').value.trim(); if (!t) return; if (await act(() => api(`/products/${st.pid}/comments`, { method: 'POST', body: { stage: st.stage, element_ref: '', text: t } }), 'Comment added')) st.reload(); };
  $('#cadd').onclick = add;
  $('#ctxt').onkeydown = e => { if (e.key === 'Enter') add(); };
  $$('[data-r]').forEach(b => b.onclick = async () => { await act(() => api(`/comments/${b.dataset.r}/resolve`, { method: 'POST' })); st.reload(); });
}

function historyPanel(st) {
  const ap = st.d.approvals;
  return `<table class="tbl"><thead><tr><th>Ver</th><th>State</th><th>By</th><th>When</th></tr></thead><tbody>${st.d.versions.map(v => `<tr class="r" data-v="${v.version}"><td>v${v.version}</td><td>${stateChip(v.stale ? 'stale' : v.state)}</td><td>${avatar(v.created_by)}</td><td class="muted small">${ago(v.created_at)}</td></tr><tr><td colspan="4" class="small muted" style="height:auto;padding-top:0">${esc(v.note || '')} ${st.editor && v.version !== st.d.versions[0].version ? `<a data-restore="${v.version}">Restore as new draft</a>` : ''}</td></tr>`).join('')}</tbody></table>
  <h3 style="margin:12px 0 6px">Approvals</h3>${ap.map(x => `<div class="small" style="margin-bottom:6px"><b>${esc(x.approver)}</b> ${ago(x.at)}<br>${esc(x.reason)}<br><span class="mono muted">${esc(x.signed_hash.slice(0, 16))}...</span></div>`).join('') || '<p class="muted small">Not approved yet.</p>'}`;
}
// History is not a card: it opens in a window on request.
function openHistory(st) {
  modal({ title: `Version history: ${TITLES[st.stage]}`, wide: true, body: historyPanel(st), onMount: ov => {
    bindHistory(st, ov);
    ov.addEventListener('click', e => { if (e.target.closest('tr.r,[data-restore]')) ov.remove(); });
  } });
}

function bindHistory(st, root) {
  $$('tr.r', root).forEach(tr => tr.onclick = () => st.ctx.go(`#/products/${st.pid}/${st.stage}?version=${tr.dataset.v}`));
  $$('[data-restore]').forEach(a => a.onclick = async () => { if (await confirmBox('Restore this version?', 'It becomes a new draft version. Later stages will be marked stale if this stage was approved.', 'Restore') && await act(() => api(`/products/${st.pid}/stage/${st.stage}/restore?version=${a.dataset.restore}`, { method: 'POST' }), 'Restored as a new version')) st.reload(); });
}
