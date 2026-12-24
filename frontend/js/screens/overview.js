import { api, esc, $, $$, act, pill, stateChip, seg, ago, avatar, isEditor, when } from '../lib.js';
import { stepper, stepNav } from './stage.js';
import { mountReqPanel } from '../req-panel.js';
import { editProduct, deleteProduct } from '../product-actions.js';

export default async function render(ctx) {
  const pid = +ctx.params[0];
  const [p, act_, deps] = await Promise.all([api('/products/' + pid), api(`/products/${pid}/activity`), api(`/products/${pid}/stage/build`).catch(() => ({ deployments: [] }))]);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head"><h1>${esc(p.name)}</h1>${pill(p.state.replace(' ', '-'), p.state)}<span class="pill neutral">${esc(p.target_platform)}</span><span class="pill neutral">${esc(p.model_style)}</span><span class="pill teal">${esc(p.template_pack)}</span><span class="sp"></span>
    <button class="btn" id="bPin">${p.pinned ? 'Unpin' : 'Pin'}</button><button class="btn" id="bPack">Engagement pack</button>${isEditor() ? '<button class="btn" id="bEdit">Edit</button><button class="btn" id="bDel">Delete</button>' : ''}<button class="btn" id="pHelp">? Help</button></div>
  <p class="muted" style="margin-top:-4px">${esc(p.description || 'No description.')}</p>${stepper(p, 'overview')}
  ${p.stale ? '<div class="banner warn"><b>Stale stages.</b> An upstream stage changed after approval. Open the stage marked stale and regenerate it.</div>' : ''}
  <div id="reqPanel"></div>
  <div class="grid g4" style="margin-bottom:12px">${[['Open questions', p.open_questions, 'var(--navy)'], ['Blocking', p.blocking, 'var(--red)'], ['Tables (reuse / extend / new)', p.reuse || '-', 'var(--teal)'], ['PHI columns tagged', p.phi_count, 'var(--purple)']].map(([l, n, c]) => `<div class="kpi" style="cursor:default"><div class="n" style="color:${c}">${n}</div><div class="l">${l}</div></div>`).join('')}</div>
  <div class="grid g2"><div class="card" style="margin:0"><h3>Stages</h3><table class="tbl"><thead><tr><th>Stage</th><th>State</th><th>Version</th><th>Questions</th><th></th></tr></thead><tbody>${p.stages.map((s, i) => `<tr><td class="bold">${i} ${esc(s.title)}</td><td>${s.status === 'locked' ? pill('locked', s.version ? 'Locked version' : 'Locked') : s.status === 'ready' ? pill('ready', 'Not started') : stateChip(s.status)}</td><td>${s.version ? 'v' + s.version + (s.approved_version ? ` (approved v${s.approved_version})` : '') : '-'}</td><td style="color:${s.blocking ? 'var(--red)' : 'inherit'}">${s.blocking ? s.blocking + ' blocking' : s.open_questions ? s.open_questions + ' open' : '-'}</td><td>${s.status === 'locked' && !s.version ? '' : `<a class="btn sm" href="#/products/${pid}/${s.stage}">${s.status === 'ready' ? 'Start' : 'Open'}</a>`}</td></tr>`).join('')}</tbody></table></div>
  <div class="card" style="margin:0"><h3>Activity</h3><div class="tl" style="padding:6px 12px;max-height:380px;overflow:auto">${act_.map(a => `<div>${esc(a.actor)}: ${esc(a.action.replace(/[._]/g, ' '))} ${esc(a.object_ref || '')}<small>${when(a.at)}</small></div>`).join('') || '<p class="muted">No activity yet.</p>'}</div></div></div>${stepNav(p, 'overview')}`;
  ctx.crumb([{ label: 'Product Builder', href: '#/' }, { label: p.name }]);
  mountReqPanel($('#reqPanel'), pid, { open: true });
  if ($('#bEdit')) $('#bEdit').onclick = async () => { if (await editProduct(p)) ctx.reload(); };
  if ($('#bDel')) $('#bDel').onclick = async () => { if (await deleteProduct(p)) ctx.go('#/'); };
  $('#bPack').onclick =() => ctx.go(`#/products/${pid}/pack`);
  $('#pHelp').onclick = () => ctx.go('#/help/workflow');
  $('#bPin').onclick = async () => { await act(() => api('/products/' + pid, { method: 'PUT', body: { pinned: !p.pinned } })); ctx.reload(); };
}
