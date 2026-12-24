// Stage 6: Publish. The release sign-off: what goes out, how it is listed, and the files for catalogs. Approving it creates the release shown in Product Catalog.
import { api, esc, $, $$, act, toast, pill, download, when, confirmBox, modal } from '../../lib.js';
import { treePanel } from '../../files-dialog.js';

export const exportFormats = [['Data product package (ZIP)', 'zip'], ['Release listing (JSON)', 'json']];
export const generateLabel = 'Prepare release';
export const filesLabel = 'Release pack';
export const emptyText = 'Prepare the release listing and the files that go with it. Approving this stage publishes the data product: it appears in Product Catalog and this version is locked.';

// the same tiles as the design inputs of the other phases
const tile = (title, body) => `<div class="ds-step"><b class="ds-head">${title}</b>${body}</div>`;

// only what is still open; passed checks are not listed. data-fix keeps the item's place in the full list
function checks(st) {
  const open = st.d.checklist.map((c, n) => [c, n]).filter(([c]) => !c.ok);
  const rows = open.map(([c, n]) => `<div class="ds-line">${pill(c.level === 'warn' ? 'in_review' : 'failed', c.level === 'warn' ? 'note' : 'blocked')}<span class="small">${esc(c.text)}${c.detail ? ` <span class="muted">&middot; ${esc(c.detail)}</span>` : ''}</span>${c.go || (c.edit && st.editable) ? `<button class="btn sm" data-fix="${n}">${c.edit ? 'Edit' : 'Open'}</button>` : ''}</div>`).join('');
  return tile(`Open items (${open.length})${open.length ? ' <span class="small muted" style="font-weight:400">blocked stops the submit; notes are shown to the approver</span>' : ''}`,
    open.length ? `<div class="ds-row ds-top">${rows}</div>` : '<div class="small muted">Nothing open, ready to submit.</div>');
}

// the link that helps with a step, shown in brackets after what to check
const STEP_LINK = { deploy: 'open pull request', load: 'quality rules', catalog: 'files', access: 'access text', promise: 'contract', announce: 'files', operate: 'catalog' };

// the steps of publishing in practice: a tick, what to check before ticking, and a comment
function steps(st) {
  const list = st.d.steps || [];
  const rows = list.map((i, n) => `<tr><td><input type="checkbox" data-step="${i.id}" aria-label="${esc(i.title)}" ${i.done ? 'checked' : ''} ${i.auto || !st.editor ? 'disabled' : ''}></td>
    <td class="nowrap" title="${esc(i.what)}"><b>${n + 1}. ${esc(i.title)}</b>${i.done ? `<div class="small muted">${esc(i.by)}, ${when(i.at)}</div>` : ''}</td>
    <td class="small">${esc(i.how)}${STEP_LINK[i.id] ? `<span data-go="${i.id}" ${i.id === 'deploy' ? 'hidden' : ''}> (<a>${STEP_LINK[i.id]}</a>)</span>` : ''}</td>
    <td class="pub-note"><div class="ds-line" style="flex-wrap:nowrap"><input type="text" data-note="${i.id}" value="${esc(drafts[`${st.pid}:${i.id}`] ?? i.comment ?? '')}" maxlength="500" placeholder="Add a comment" aria-label="Comment on ${esc(i.title)}"><button class="btn sm" data-save="${i.id}" ${`${st.pid}:${i.id}` in drafts ? '' : 'disabled'}>Save</button></div></td></tr>`).join('');
  return `<div class="ds-step pub-steps"><b class="ds-head">Publish steps (${list.filter(i => i.done).length} of ${list.length} done)</b><div class="pub-scroll"><table class="tbl"><thead><tr><th>Done</th><th>Step</th><th>Check before you tick</th><th>Comments</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
}

// typed but not saved yet: kept while a tick redraws the page
const drafts = {};

// where each bracket link goes
function openStep(st, id) {
  const i = st.d.steps.find(k => k.id === id);
  if (i.files.length) return viewFiles(st, i.title, i.files);
  if (id === 'access') return st.editable ? editListing(st) : viewFiles(st, 'Catalog listing', ['listing.yaml']);
  if (id === 'operate') return st.ctx.go(st.d.release ? `#/portfolio/${st.pid}` : '#/portfolio');
  st.ctx.go(`#/products/${st.pid}/${id === 'load' ? 'quality' : 'contract'}`);
}

async function viewFiles(st, title, names) {
  const d = await act(() => api(`/products/${st.pid}/release/files`));
  if (!d) return;
  modal({ title, xl: true, body: `<div style="max-height:65vh;overflow:auto">${names.map(n => `<div class="mono small bold">${esc(n)}</div><pre class="mono small" style="white-space:pre-wrap;margin:4px 0 14px">${esc(d.files[`design/07-publish/${n}`] || 'Not part of this release.')}</pre>`).join('')}</div>`,
    buttons: [{ label: 'Close', value: true }] });
}

function listing(st) {
  const l = st.content.listing;
  const facts = [l.owner || 'no owner', l.sensitivity || 'none', l.sla].filter(Boolean).join(' \u00b7 ');
  return `<span class="small" title="${esc(l.description || '')}"><span class="muted">Catalog listing:</span> ${esc(facts)}</span>${st.editable ? '<button class="btn sm" id="lEdit">Edit listing</button>' : ''}`;
}

async function editListing(st) {
  const l = st.content.listing;
  const field = (label, id, value) => `<label class="f"><span>${label}</span><input id="${id}" value="${esc(value || '')}"></label>`;
  const fields = await modal({ title: 'Catalog listing', wide: true,
    body: `<div class="ds-form"><label class="f"><span>Description</span><textarea id="lDesc" rows="2">${esc(l.description || '')}</textarea></label>
      <div class="grid g2">${field('Owner', 'lOwner', l.owner)}<label class="f"><span>Sensitivity</span><select id="lSens">${['none', 'PII', 'PHI'].map(x => `<option ${x === (l.sensitivity || 'none') ? 'selected' : ''}>${x}</option>`).join('')}</select></label></div>
      <div class="grid g2">${field('Refresh (SLA)', 'lSla', l.sla)}${field('Intended consumers', 'lCons', l.consumers)}</div>
      ${field('Tags (comma separated)', 'lTags', (l.tags || []).join(', '))}${field('How to get access', 'lAcc', l.access)}</div>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ description: $('#lDesc', o).value, owner: $('#lOwner', o).value.trim(), sensitivity: $('#lSens', o).value,
      tags: $('#lTags', o).value, consumers: $('#lCons', o).value.trim(), sla: $('#lSla', o).value.trim(), access: $('#lAcc', o).value.trim() }) }] });
  if (fields && await act(() => api(`/products/${st.pid}/publish/listing`, { method: 'PUT', body: { fields } }), 'Listing saved')) st.reload();
}

function release(st) {
  const d = st.d, rel = d.release;
  const live = rel && rel.state === 'published' && (st.state === 'approved' || st.state === 'locked');
  const old = st.d.status.stale;
  const warn = old ? `<div class="banner warn"><div><b>Publish is out of date.</b> An earlier phase changed after ${rel ? `release ${rel.release_no}` : 'this release'} was prepared. Click <b>Regenerate</b>, then <b>Finalise</b>, then <b>Approve and publish</b>.</div></div>` : '';
  return `<div class="ds-steps" id="pubBox">${warn}${live && !old ? `<div class="banner ok"><div><b>Published as release ${rel.release_no}</b> by ${esc(rel.published_by)} on ${when(rel.published_at)}. It is listed in <a href="#/portfolio/${st.pid}">Product Catalog</a>.</div></div>` : ''}
    ${live ? '' : checks(st)}
    ${steps(st)}
    <div class="ds-foot ds-apply" style="flex-wrap:wrap"><span class="ds-line">${listing(st)}</span><span class="ds-line"><b class="small">Release ${d.release_no}</b><button class="btn sm" id="bZip">Download package (ZIP)</button><button class="btn p sm" id="bGit" disabled>Push to GitHub</button></span></div>
    <div id="gitNote" class="small muted"></div>
  </div>`;
}

export const center = release;
let stepsAt = 0;

// one button beside Regenerate for the next step of the release; it replaces Submit and Approve in the page header
export const barExtra = () => '<button type="button" class="btn sm p" id="bFinal" style="margin-bottom:4px;display:none"></button>';

export function bindBar(st) {
  const btn = $('#bFinal'), submit = $('#bSubmit'), approve = $('#bApprove');
  if (!btn) return;
  const done = st.state === 'approved' || st.state === 'locked';
  const label = submit ? 'Finalise' : approve ? 'Approve and publish' : st.state === 'in_review' ? 'Waiting for approval' : done ? (st.d.status.stale ? 'Finalise' : 'Published') : '';
  if (!label) return;
  const next = submit || approve;
  btn.innerHTML = `&#10003; ${label}`;
  btn.style.display = '';
  btn.disabled = !next || next.disabled;
  btn.title = submit ? (submit.disabled ? submit.title : 'Saves your comments and sends the release for approval') : approve ? 'Publishes the release' : st.d.status.stale ? 'Publish is out of date: click Regenerate first, then Finalise' : '';
  if (next) next.style.display = 'none';
  btn.onclick = async () => {
    btn.disabled = true;
    for (const key of Object.keys(drafts).filter(k => k.startsWith(`${st.pid}:`))) {        // comments typed but not saved
      if (!(await act(() => api(`/products/${st.pid}/release/comment`, { method: 'PUT', body: { item: key.split(':')[1], text: drafts[key] } })))) { btn.disabled = false; return; }
      delete drafts[key];
    }
    btn.disabled = false;
    next.click();
  };
}

// Generated files for Publish: the whole release as it lands in Git, read only
export async function mountTree(root, st) {
  const none = { dirty: () => false, changed: () => false, open: () => {} };
  const d = await act(() => api(`/products/${st.pid}/release/files`));
  if (!d) return none;
  treePanel(root, { title: 'Release pack', base: d.root, paths: Object.keys(d.files).sort(), load: path => d.files[path],
    note: d.missing.length ? `Not included until approved: ${d.missing.join(', ')}.` : '' });
  return none;
}

export async function bind(st) {
  if ($('#bZip')) $('#bZip').onclick = () => download(`/products/${st.pid}/export?stage=publish&format=zip&version=${st.a.version}`);
  if ($('#bGit')) {
    const g = await api(`/products/${st.pid}/git`), approved = st.state === 'approved' || st.state === 'locked';
    const btn = $('#bGit'), note = $('#gitNote');
    btn.disabled = !(g.ready && approved && st.editor);
    const pr = $('[data-go="deploy"]');
    if (pr && g.last) { pr.hidden = false; const a = $('a', pr); a.href = g.last.url; a.target = '_blank'; a.rel = 'noopener'; }
    note.innerHTML = !g.ready ? 'To push to GitHub, an Admin sets the repository under Admin, Git.' : !approved ? 'Approve this stage to push it to GitHub.'
      : `Pushes to <b>${esc(g.repo)}</b> on a new branch and opens a pull request into ${esc(g.base)}.${g.last ? ` Last pushed by ${esc(g.last.pushed_by)} on ${when(g.last.at)}: <a href="${esc(g.last.url)}" target="_blank" rel="noopener">pull request for release ${g.last.release_no}</a>.` : ''}`;
    btn.onclick = async () => {
      if (!(await confirmBox('Push to GitHub?', `The approved files of this release are sent to <b>${esc(g.repo)}</b>: design decisions under <b>design/</b> and the deployment package under <b>deploy/</b>. A pull request is opened; nothing is deployed.`, 'Push'))) return;
      btn.disabled = true;
      if (await act(() => api(`/products/${st.pid}/git/push`, { method: 'POST' }), 'Pushed. Pull request ready.')) st.ctx.reload(); else btn.disabled = false;
    };
  }
  if ($('#lEdit')) $('#lEdit').onclick = () => editListing(st);
  const box = $('.pub-scroll');
  if (box) { box.scrollTop = stepsAt; box.onscroll = () => { stepsAt = box.scrollTop; }; }
  $$('[data-step]').forEach(x => x.onchange = async () => {
    await act(() => api(`/products/${st.pid}/release/checks`, { method: 'PUT', body: { item: x.dataset.step, done: x.checked } }));
    st.reload();
  });
  $$('[data-go] a').forEach(a => { const id = a.parentElement.dataset.go; if (id !== 'deploy') a.onclick = () => openStep(st, id); });
  $$('#pubBox input[data-note]').forEach(x => {
    const id = x.dataset.note, key = `${st.pid}:${id}`, btn = $(`[data-save="${id}"]`), step = st.d.steps.find(k => k.id === id);
    x.oninput = () => {
      if (x.value === (step.comment || '')) delete drafts[key]; else drafts[key] = x.value;
      btn.disabled = !(key in drafts);
    };
    btn.onclick = async () => {
      if (!(key in drafts)) return;
      btn.disabled = true;
      if (await act(() => api(`/products/${st.pid}/release/comment`, { method: 'PUT', body: { item: id, text: x.value } }), 'Comment saved')) { step.comment = x.value; delete drafts[key]; } else btn.disabled = false;
    };
    x.onkeydown = e => { if (e.key === 'Enter') btn.click(); };
  });
  $$('[data-fix]').forEach(x => x.onclick = () => {
    const i = st.d.checklist[+x.dataset.fix];
    if (i.edit) return editListing(st);
    if (i.mode) sessionStorage.setItem('pf_mode_' + i.go, i.mode);
    if (i.go === 'publish') st.reload(); else st.ctx.go(`#/products/${st.pid}/${i.go}`);
  });
}
