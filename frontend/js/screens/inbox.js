import { S, api, esc, $, $$, act, toast, pill, ago, avatar, roleIs } from '../lib.js';

let tab = 'reviews';
export default async function render(ctx) {
  const d = await api('/inbox');
  const tabs = [['reviews', 'Reviews and approvals', d.reviews.length], ['questions', 'Questions for me', d.questions.length], ['stale', 'Stale stages', d.stale.length], ['environments', 'Environments', d.environments.length]];
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Approval inbox</h1><span class="muted">Everything waiting on you</span><span class="sp"></span><button class="btn" id="bHelp">? About this page</button></div>
  <div class="card"><div class="tabs">${tabs.map(([i, l, n]) => `<span data-t="${i}" class="${tab === i ? 'on' : ''}">${l}${n ? `<span class="tb">${n}</span>` : ''}</span>`).join('')}</div><div id="ib"></div></div>`;
  ctx.crumb([{ label: 'Approval inbox' }]);
  const draw = () => {
    $$('.tabs span').forEach(s => s.classList.toggle('on', s.dataset.t === tab));
    const b = $('#ib');
    if (tab === 'reviews') b.innerHTML = d.reviews.map(r => `<div class="act">${avatar(r.submitted_by)}<div class="t"><b>${esc(r.product)} / ${esc(r.title)} v${r.version}</b><span>Submitted by ${esc(r.submitted_by)} ${ago(r.at)} &middot; ${r.assumptions} assumption(s) &middot; ${r.deferred} deferred</span></div><a class="btn sm" href="#/products/${r.product_id}/diff?stage=${r.stage}">Open diff</a><a class="btn sm p" href="#/products/${r.product_id}/${r.stage}">${r.can_approve ? 'Review and approve' : 'Review'}</a></div>`).join('') || '<div class="empty">Nothing is waiting for review.</div>';
    else if (tab === 'questions') b.innerHTML = d.questions.map(q => `<div class="act"><div class="t"><b>${esc(q.text)}</b><span>${esc(q.product)} / ${esc(q.stage)} &middot; ${esc(q.why)}</span></div>${pill(q.severity, q.severity)}<a class="btn sm p" href="#/products/${q.product_id}/${q.stage}">Answer</a></div>`).join('') || '<div class="empty">No questions are waiting for you.</div>';
    else if (tab === 'stale') b.innerHTML = d.stale.map(r => `<div class="act"><div class="t"><b>${esc(r.product)} / ${esc(r.title)}</b><span>Upstream changed after approval. Regenerate and re-approve.</span></div><a class="btn sm p" href="#/products/${r.product_id}/${r.stage}">Open</a></div>`).join('') || '<div class="empty">No stale stages.</div>';
    else b.innerHTML = d.environments.map(e => `<div class="act"><div class="t"><b>${esc(e.name)}</b><span>${e.connection_id ? 'Target connection configured. Not enabled for deployment.' : 'No target connection yet.'}</span></div>${pill('neutral', 'disabled')}${roleIs('approver') && e.connection_id ? `<button class="btn sm p" data-en="${esc(e.name)}">Enable</button>` : ''}</div>`).join('') || '<div class="empty">No environment needs attention.</div>';
    $$('[data-en]').forEach(x => x.onclick = async () => { const { ask } = await import('../lib.js'); const r = await ask(`Enable ${x.dataset.en}`, 'Reason', { textarea: true }); if (r && await act(() => api(`/environments/${x.dataset.en}/enable`, { method: 'POST', body: { reason: r } }), 'Enabled')) ctx.reload(); });
  };
  $$('.tabs span').forEach(s => s.onclick = () => { tab = s.dataset.t; draw(); });
  $('#bHelp').onclick = () => ctx.go('#/help/review');
  draw();
}
