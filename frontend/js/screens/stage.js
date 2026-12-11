// Stage frame shared by all seven stages: header, stepper, banners, three panes, questions, comments, history.
import { S, api, esc, $, $$, act, toast, modal, ask, confirmBox, ago, when, pill, stateChip, avatar, isEditor, roleIs, popMenu, download } from '../lib.js';

const TITLES = { intake: 'Intake', profiling: 'Source profiling', mapping: 'Raw dataset mapping', model: 'Data model', physical: 'Physical model (DDL)', build: 'Build (deploy)', contract: 'Data contract' };
const ORDER = ['intake', 'profiling', 'mapping', 'model', 'physical', 'build', 'contract'];

export function stepper(prod, current) {
  return `<div class="stepper" role="navigation" aria-label="Stages">` + [
    `<a class="step ${current === 'overview' ? 'on' : ''}" href="#/products/${prod.id}"><span class="c" style="background:var(--navy)">&#8962;</span>Overview</a>`,
    ...prod.stages.map((s, i) => {
      const lock = s.status === 'locked';
      return `${'<span class="stepline"></span>'}<a class="step ${s.stage === current ? 'on' : ''} ${lock ? 'lock' : ''}" ${lock ? `title="Locked until the previous stage is approved"` : `href="#/products/${prod.id}/${s.stage}"`} data-stage="${s.stage}"><span class="c ${lock ? '' : s.status}">${lock ? '&#128274;' : i}</span>${esc(s.title.replace(' (DDL)', '').replace(' (deploy)', ''))}${s.blocking ? `<span class="qb" title="${s.blocking} blocking question(s)">${s.blocking}</span>` : ''}</a>`;
    }),
    '<span class="stepline"></span>', `<a class="step ${current === 'pack' ? 'on' : ''}" href="#/products/${prod.id}/pack"><span class="c" style="background:var(--purple)">&#9733;</span>Engagement pack</a>`,
  ].join('') + '</div>';
}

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
  if (gen) btns.push(`<button class="btn ${a ? '' : 'p'}" id="bGen">${a ? '&#8635; Regenerate' : mod.generateLabel || 'Generate with AI'}</button>`);
  if (editor && a && !viewingOld && ['draft', 'edited'].includes(a.state)) btns.push(`<button class="btn p" id="bSubmit" ${blocking ? `disabled title="${blocking} blocking question(s) must be answered first"` : ''}>Submit for approval</button>`);
  if (a && !viewingOld && a.state === 'in_review' && roleIs('approver')) btns.push('<button class="btn p" id="bApprove">Approve</button>');
  if (a && !viewingOld && a.state === 'in_review' && roleIs('approver', 'reviewer', 'admin')) btns.push('<button class="btn" id="bChanges">Request changes</button>');
  if (a && !viewingOld && a.state === 'approved' && roleIs('approver')) btns.push('<button class="btn" id="bLock" title="Make this version immutable">Lock version</button>');
  if (a && (mod.exportFormats || []).length) btns.push('<button class="btn" id="bExp">Export &#9662;</button>');
  if (a) btns.push('<button class="btn" id="bDiff" title="Compare with the last approved version">Diff</button>');
  btns.push('<button class="btn" id="bHelp" title="Help for this stage">?</button>');

  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head"><h1>Stage ${idx}: ${esc(TITLES[stage])}</h1>
    ${a ? `<select id="verSel" aria-label="Version">${d.versions.map(v => `<option value="${v.version}" ${v.version === a.version ? 'selected' : ''}>v${v.version} - ${esc(v.state)}</option>`).join('')}</select>${stateChip(a.stale ? 'stale' : a.state)}` : pill('ready', 'Not started')}
    <span class="pill neutral" title="Data sent to the AI provider">AI: ${esc(S.me.ai.mode)}</span><span class="sp"></span>${btns.join('')}</div>
  ${stepper(prod, stage)}
  <div id="banners"></div>
  <div class="stage" style="--lw:${mod.leftWidth || '240px'};--rw:350px">
    <div class="pane scroll" id="pLeft">${mod.leftTitle ? `<div class="ph">${mod.leftTitle}</div>` : ''}<div class="pb" id="left"></div></div>
    <div class="pane" id="pMid"><div class="pb" id="mid" style="min-height:320px"></div></div>
    <div class="pane" id="pRight"><div class="tabs" id="rtabs"></div><div class="pb" id="rbody" style="max-height:calc(100vh - 300px);overflow:auto"></div></div>
  </div>`;
  ctx.crumb([{ label: 'Products', href: '#/' }, { label: prod.name, href: '#/products/' + pid }, { label: `Stage ${idx}: ${TITLES[stage]}` }]);

  // banners
  const bn = [];
  if (d.status.stale) bn.push(`<div class="banner warn"><b>Stale.</b> An upstream stage changed after it was approved. Regenerate this stage, review the changes and approve it again. <span class="sp"></span>${gen ? '<button class="btn sm" id="bGen2">Regenerate now</button>' : ''}</div>`);
  if (viewingOld) bn.push(`<div class="banner info">You are viewing version ${a.version}, which is not the latest. <a href="#/products/${pid}/${stage}">Go to the latest version</a></div>`);
  if (a && a.state === 'in_review') bn.push(`<div class="banner info"><b>In review.</b> Editing is paused. ${roleIs('approver') ? 'Approve it or request changes.' : 'An Approver will approve it or request changes.'}</div>`);
  if (a && a.state === 'locked') bn.push('<div class="banner ok"><b>Locked.</b> This version is immutable. Regenerate to start a new version.</div>');
  if (a && a.state === 'approved' && editor) bn.push('<div class="banner ok">Approved. Editing from here creates a new version and marks later stages stale.</div>');
  if (assumed.length && a && ['draft', 'edited', 'in_review'].includes(a.state)) bn.push(`<div class="banner warn"><b>${assumed.length} assumption(s)</b> are in this draft: ${assumed.slice(0, 3).map(q => esc(q.text)).join(' | ')}${assumed.length > 3 ? ' ...' : ''}. They will be listed for the approver.</div>`);
  if (blocking && a) bn.push(`<div class="banner err"><b>${blocking} blocking question(s)</b> must be answered before this stage can be submitted. See the Questions panel.</div>`);
  if (state === 'locked' && !a) bn.push('<div class="banner info">This stage is locked until the previous stage is approved.</div>');
  $('#banners').innerHTML = bn.join('');

  // stage specific content
  if (!a) {
    $('#pLeft').classList.add('hide'); $('#pRight').classList.add('hide');
    $('.stage').style.gridTemplateColumns = '1fr';
    $('#mid').innerHTML = mod.empty ? mod.empty(st) : `<div class="empty"><h3>${esc(TITLES[stage])} not started</h3><p>${esc(mod.emptyText || 'Generate a first draft with AI. You can edit it, answer the questions and submit it for approval.')}</p>${gen ? '<button class="btn p" id="bGen3">' + (mod.generateLabel || 'Generate with AI') + '</button>' : ''}</div>`;
    if (state === 'locked') $('#mid').innerHTML = `<div class="empty"><h3>Locked</h3><p>Approve the previous stage first. Stages unlock in order so each one builds on approved work.</p><a class="btn" href="#/products/${pid}/${ORDER[idx - 1]}">Go to ${esc(TITLES[ORDER[idx - 1]])}</a></div>`;
  } else {
    $('#left').innerHTML = mod.left ? mod.left(st) : '';
    if (!mod.left) { $('#pLeft').classList.add('hide'); $('.stage').style.gridTemplateColumns = 'minmax(0,1fr) var(--rw)'; }
    $('#mid').innerHTML = mod.center(st);
  }
  if (a) renderRight(st, mod);
  if (mod.bind) await mod.bind(st);

  // header actions
  const doGen = async (body = {}) => {
    if (a && a.state === 'edited' && !(await confirmBox('Regenerate this stage?', 'Regenerating creates a new version. Your edits to fields you changed by hand are kept where possible, and answered questions stay answered.', 'Regenerate'))) return;
    toast('Generating... this can take a few seconds');
    const r = await act(() => api(`/products/${pid}/stage/${stage}/generate`, { method: 'POST', body }), 'Draft generated');
    if (r) ctx.reload();
  };
  ['bGen', 'bGen2', 'bGen3'].forEach(i => { const e = $('#' + i); if (e) e.onclick = () => (mod.onGenerate ? mod.onGenerate(st, doGen) : doGen()); });
  if ($('#verSel')) $('#verSel').onchange = e => ctx.go(`#/products/${pid}/${stage}${+e.target.value === cur.version ? '' : '?version=' + e.target.value}`);
  if ($('#bSubmit')) $('#bSubmit').onclick = async () => { if (await act(() => api(`/products/${pid}/stage/${stage}/submit`, { method: 'POST' }), 'Submitted for approval')) ctx.reload(); };
  if ($('#bApprove')) $('#bApprove').onclick = () => approveDialog(st);
  if ($('#bChanges')) $('#bChanges').onclick = async () => { const t = await ask('Request changes', 'What needs to change?', { textarea: true, okLabel: 'Send back' }); if (t && await act(() => api(`/products/${pid}/stage/${stage}/request-changes`, { method: 'POST', body: { reason: t } }), 'Sent back for changes')) ctx.reload(); };
  if ($('#bLock')) $('#bLock').onclick = async () => { if (await confirmBox('Lock this version?', 'A locked version cannot be edited. Regenerating later creates a new version.', 'Lock') && await act(() => api(`/products/${pid}/stage/${stage}/lock`, { method: 'POST' }), 'Locked')) ctx.reload(); };
  if ($('#bExp')) $('#bExp').onclick = e => popMenu(e.currentTarget, mod.exportFormats.map(([label, fmt]) => ({ label, run: () => act(() => download(`/products/${pid}/export?stage=${stage}&format=${fmt}&version=${a.version}`)) })));
  if ($('#bDiff')) $('#bDiff').onclick = () => ctx.go(`#/products/${pid}/diff?stage=${stage}`);
  $('#bHelp').onclick = () => ctx.go('#/help/stage-' + stage);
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

// ------------------------------------------------------------------ right panel
function renderRight(st, mod) {
  const { d } = st;
  const open = d.questions.filter(q => q.status === 'open');
  const tabs = [['questions', 'Questions', open.length], ...(mod.rightTabs || []).map(t => [t.id, t.label, 0]), ['comments', 'Comments', d.comments.filter(c => !c.resolved).length], ['history', 'History', 0]];
  const draw = () => {
    if (!tabs.some(t => t[0] === st.tab)) st.tab = 'questions';
    $('#rtabs').innerHTML = tabs.map(([id, l, n]) => `<span data-t="${id}" class="${st.tab === id ? 'on' : ''}">${l}${n ? `<span class="tb">${n}</span>` : ''}</span>`).join('');
    $$('#rtabs span').forEach(s => s.onclick = () => { st.tab = s.dataset.t; sessionStorage.setItem('pf_tab_' + st.stage, st.tab); draw(); });
    const body = $('#rbody');
    if (st.tab === 'questions') { body.innerHTML = questionsPanel(st); bindQuestions(st); }
    else if (st.tab === 'comments') { body.innerHTML = commentsPanel(st); bindComments(st); }
    else if (st.tab === 'history') { body.innerHTML = historyPanel(st); bindHistory(st); }
    else { const t = (mod.rightTabs || []).find(x => x.id === st.tab) || mod.rightTabs[0]; body.innerHTML = t.render(st); t.bind && t.bind(st); }
  };
  st.drawRight = draw;
  draw();
}

function qCard(q, st) {
  const can = st.editor || (S.user.role === 'reviewer' && [S.user.username, 'reviewer'].includes(q.asked_of)) || roleIs('approver');
  const open = q.status === 'open';
  const def = q.default !== null && q.default !== undefined ? `<div class="def"><b>Recommended:</b> ${esc(typeof q.default === 'object' ? JSON.stringify(q.default) : q.default)} <span class="muted small">(${Math.round((q.confidence || 0) * 100)}% confident${q.default_why ? ': ' + esc(q.default_why) : ''})</span></div>` : '';
  const input = !open ? '' : (q.qtype === 'choice' && q.options ? `<select data-ans="${q.id}"><option value="">Choose...</option>${q.options.map(o => `<option>${esc(o)}</option>`).join('')}</select>` : `<input data-ans="${q.id}" placeholder="Your answer" style="width:100%">`);
  return `<div class="qcard ${q.severity} ${open ? '' : 'done'}" data-q="${q.id}">
    <div class="row">${pill(q.severity, q.severity === 'blocking' ? 'Blocking' : 'Non-blocking')}${pill(q.status)}<span class="sp"></span><span class="small muted">to ${esc(q.asked_of)}</span></div>
    <div class="t">${esc(q.text)}</div><div class="w">Why it matters: ${esc(q.why)}${q.element_ref ? ` &middot; <span class="mono">${esc(q.element_ref)}</span>` : ''}</div>
    ${open ? def + input : `<div class="def"><b>${q.status === 'answered' ? 'Answer' : q.status === 'assumed' ? 'Assumed' : 'Status'}:</b> ${esc(q.answer !== null && q.answer !== undefined ? (typeof q.answer === 'object' ? JSON.stringify(q.answer) : q.answer) : (q.status === 'assumed' ? JSON.stringify(q.default) : '-'))} <span class="muted small">${q.answered_by ? 'by ' + esc(q.answered_by) + ' ' + ago(q.answered_at) : ''}</span></div>`}
    ${can ? `<div class="acts">${open ? `<button class="btn sm p" data-a="answer">Answer</button>${q.default !== null && q.default !== undefined ? '<button class="btn sm" data-a="default">Use recommended</button>' : ''}${q.severity !== 'blocking' ? '<button class="btn sm" data-a="assume">Assume and note</button>' : ''}<button class="btn sm" data-a="assign">Assign</button>${q.severity !== 'blocking' ? '<button class="btn sm ghost" data-a="defer">Defer</button>' : ''}<button class="btn sm ghost" data-a="withdraw">Withdraw</button>` : `<button class="btn sm" data-a="reopen">Reopen</button>`}</div>` : ''}</div>`;
}

function questionsPanel(st) {
  const qs = st.d.questions;
  const open = qs.filter(q => q.status === 'open');
  const high = open.filter(q => q.severity !== 'blocking' && q.default !== null && q.default !== undefined && (q.confidence || 0) >= 0.6);
  const show = st.showAll ? qs.filter(q => q.status !== 'withdrawn') : open;
  return `<div class="row" style="margin-bottom:8px"><b>${open.length} open</b><span class="muted small">${qs.filter(q => q.status !== 'open' && q.status !== 'withdrawn').length} resolved</span><span class="sp"></span><label class="small"><input type="checkbox" id="qAll" ${st.showAll ? 'checked' : ''}> show resolved</label></div>
  <div class="banner info small" style="padding:6px 9px">The AI asks when it finds gaps. Blocking questions must be answered before you can submit.</div>
  ${show.map(q => qCard(q, st)).join('') || '<div class="empty small">No open questions. The AI found no gaps for this stage.</div>'}
  ${high.length && st.editor && st.a && st.a.state !== 'in_review' ? `<button class="btn" id="qHigh" style="width:100%">Accept ${high.length} high-confidence recommended answer(s)</button>` : ''}`;
}

function bindQuestions(st) {
  $('#qAll') && ($('#qAll').onchange = e => { st.showAll = e.target.checked; st.drawRight(); });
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
  return `${cs.map(c => `<div class="qcard ${c.resolved ? 'done' : ''}"><div class="row">${avatar(c.author)}<b>${esc(c.author)}</b><span class="muted small">${ago(c.created_at)}</span><span class="sp"></span>${c.element_ref ? `<span class="pill neutral">${esc(c.element_ref)}</span>` : ''}</div><div style="margin:5px 0">${esc(c.text)}</div><button class="btn sm ghost" data-r="${c.id}">${c.resolved ? 'Reopen' : 'Resolve'}</button></div>`).join('') || '<div class="empty small">No comments yet.</div>'}
  <label class="f"><span>Element (optional, e.g. dim_patient.mrn)</span><input id="cref" value="${esc(st.commentRef || '')}"></label><textarea id="ctxt" rows="3" placeholder="Add a comment for reviewers..."></textarea><button class="btn p" id="cadd" style="margin-top:6px">Add comment</button>`;
}
function bindComments(st) {
  $('#cadd').onclick = async () => { const t = $('#ctxt').value.trim(); if (!t) return; if (await act(() => api(`/products/${st.pid}/comments`, { method: 'POST', body: { stage: st.stage, element_ref: $('#cref').value.trim(), text: t } }), 'Comment added')) { st.commentRef = ''; st.reload(); } };
  $$('[data-r]').forEach(b => b.onclick = async () => { await act(() => api(`/comments/${b.dataset.r}/resolve`, { method: 'POST' })); st.reload(); });
}

function historyPanel(st) {
  const ap = st.d.approvals;
  return `<table class="tbl"><thead><tr><th>Ver</th><th>State</th><th>By</th><th>When</th></tr></thead><tbody>${st.d.versions.map(v => `<tr class="r" data-v="${v.version}"><td>v${v.version}</td><td>${stateChip(v.stale ? 'stale' : v.state)}</td><td>${avatar(v.created_by)}</td><td class="muted small">${ago(v.created_at)}</td></tr><tr><td colspan="4" class="small muted" style="height:auto;padding-top:0">${esc(v.note || '')} ${st.editor && v.version !== st.d.versions[0].version ? `<a data-restore="${v.version}">Restore as new draft</a>` : ''}</td></tr>`).join('')}</tbody></table>
  <h3 style="margin:12px 0 6px">Approvals</h3>${ap.map(x => `<div class="small" style="margin-bottom:6px"><b>${esc(x.approver)}</b> ${ago(x.at)}<br>${esc(x.reason)}<br><span class="mono muted">${esc(x.signed_hash.slice(0, 16))}...</span></div>`).join('') || '<p class="muted small">Not approved yet.</p>'}`;
}
function bindHistory(st) {
  $$('#rbody tr.r').forEach(tr => tr.onclick = () => st.ctx.go(`#/products/${st.pid}/${st.stage}?version=${tr.dataset.v}`));
  $$('[data-restore]').forEach(a => a.onclick = async () => { if (await confirmBox('Restore this version?', 'It becomes a new draft version. Later stages will be marked stale if this stage was approved.', 'Restore') && await act(() => api(`/products/${st.pid}/stage/${st.stage}/restore?version=${a.dataset.restore}`, { method: 'POST' }), 'Restored as a new version')) st.reload(); });
}
