// One data product in the Product Catalog: listing, health, lifecycle, releases, timeline, release notes, tables and columns.
import { api, esc, $, $$, act, pill, ago, when, download } from '../lib.js';
import { healthPill, lifeStrip, productMenu, openCompare } from '../portfolio-ui.js';

const SAY = { approve: 'approved', submit: 'submitted for review', request_changes: 'changes requested', lock: 'locked', edit: 'edited', stale: 'became out of date', reset: 'was reset' };
function say(t) {
  const [head, tail] = t.action.split('.');
  if (head === 'release') return { check: 'Confirmed', uncheck: 'Unticked', note: 'Comment on', publish: 'Released', retire: 'Retired', reinstate: 'Reinstated' }[tail] + ' ' + (t.object_ref || '');
  if (head === 'build' && tail !== 'edit' && tail !== 'approve' && tail !== 'submit' && tail !== 'lock') return { deploy: 'Deployed to', test: 'Load and tests run on', dry_run: 'Dry-run on', rollback: 'Rolled back' }[tail] + ' ' + (t.object_ref || '');
  if (head === 'stage') return `${t.object_ref} ${SAY[tail] || tail}`;
  return `${head} ${SAY[tail] || tail}${t.object_ref ? ' (' + t.object_ref + ')' : ''}`;
}

export default async function render(ctx) {
  const pid = +ctx.params[0];
  const d = await api('/portfolio/' + pid);
  const r = d.release, l = d.listing, live = r.state === 'published';
  const p = { id: pid, release_no: r.release_no, state: live ? (d.newer_in_progress ? 'Updating' : 'Published') : 'Retired' };
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head"><h1>${esc(l.name || d.product.name)}</h1>${pill(live ? 'approved' : 'neutral', live ? 'release ' + r.release_no : 'retired')}${live ? pill(d.live ? 'ok' : 'in_review', d.live ? 'live' : 'released, not yet live') : ''}${healthPill(d.health)}<span class="pill neutral">${esc(l.platform || '')}</span><span class="sp"></span>
    <button class="btn p" id="bZip">Download package (ZIP)</button><a class="btn" href="#/products/${pid}/open">Open in Product Builder</a><button class="btn" id="bAct">Actions &#9662;</button></div>
  <p class="muted" style="margin-top:-4px">${esc(l.description || 'No description.')}${d.newer_in_progress ? ' <span class="pill draft">a newer version is in progress</span>' : ''}</p>
  <div class="grid g2" style="align-items:start;margin-bottom:12px">
    <div class="card"><h3>Listing</h3><div class="pad small"><table class="tbl"><tbody>
      <tr><td class="muted">Owner</td><td>${esc(l.owner || 'not set')}</td></tr><tr><td class="muted">Sensitivity</td><td>${esc(l.sensitivity || 'none')}</td></tr>
      <tr><td class="muted">Refresh</td><td>${esc(l.sla || 'not stated')}</td></tr><tr><td class="muted">Consumers</td><td>${esc(l.consumers || 'not stated')}</td></tr>
      <tr><td class="muted">Tags</td><td>${esc((l.tags || []).join(', ') || 'none')}</td></tr><tr><td class="muted">Access</td><td>${esc(l.access || '')}</td></tr>
      <tr><td class="muted">Published</td><td>${ago(r.published_at)} by ${esc(r.published_by)}</td></tr>${live ? '' : `<tr><td class="muted">Retired</td><td>${ago(r.retired_at)} by ${esc(r.retired_by)}</td></tr>`}</tbody></table></div></div>
    <div class="card"><h3>Health ${healthPill(d.health)}</h3><div class="pad">
      ${d.health ? (d.health.reasons.length ? d.health.reasons.map(x => `<div class="small" style="margin:4px 0">&bull; ${esc(x)}</div>`).join('') : '<div class="small">Nothing is out of date or waiting.</div>') : '<div class="muted small">Health is shown for live releases.</div>'}
      <p class="small muted" style="margin-top:8px">Health is read from ProductForge's own records: approvals and open questions. It does not look at the data itself or at who uses it.</p>
      <div style="margin-top:10px"><div class="small muted" style="margin-bottom:4px">Lifecycle</div>${d.lifecycle.map(s => `<span style="display:inline-block;margin:0 6px 4px 0">${pill(s.status === 'stale' ? 'stale' : s.status, s.title)}</span>`).join('')}</div></div></div></div>
  <div class="grid g2" style="align-items:start;margin-bottom:12px">
    <div class="card"><h3>Releases<span><button class="btn sm" id="bCmp">Compare</button></span></h3><table class="tbl"><thead><tr><th>Release</th><th>State</th><th>Published</th><th>By</th></tr></thead><tbody>${d.releases.map(x => `<tr><td class="bold">${x.release_no}</td><td>${pill(x.state === 'published' ? 'approved' : 'neutral', x.state)}</td><td class="muted">${when(x.published_at)}</td><td>${esc(x.published_by)}</td></tr>`).join('')}</tbody></table></div>
    <div class="card"><h3>Timeline</h3><div class="pad" style="max-height:260px;overflow:auto">${d.timeline.map(t => `<div class="small" style="margin:5px 0"><span class="muted">${when(t.at)}</span> ${esc(say(t))} <span class="muted">by ${esc(t.actor)}</span></div>`).join('') || '<span class="muted">No events yet.</span>'}</div></div></div>
  <div class="card" style="margin-bottom:12px"><h3>Release notes (release ${r.release_no})</h3><div class="pad"><pre style="white-space:pre-wrap;margin:0;font-family:inherit;font-size:13px">${esc(d.notes)}</pre></div></div>
  <h2>Tables and columns</h2>
  ${d.tables.map(t => `<details class="card" style="margin-bottom:8px"><summary style="padding:10px 14px;cursor:pointer"><b>${esc(t.name)}</b> <span class="muted small">${esc(t.type)} &middot; ${t.columns.length} columns &middot; ${esc(t.description || '')}</span></summary>
    <div class="pad"><table class="tbl"><thead><tr><th>Column</th><th>Type</th><th>Key</th><th>Sensitivity</th><th>Description</th></tr></thead><tbody>${t.columns.map(c => `<tr><td class="mono bold">${esc(c.name)}</td><td class="mono small">${esc(c.type)}</td><td>${esc(c.key)}</td><td>${c.classification ? pill('in_review', c.classification) : ''}</td><td class="small">${esc(c.description)}</td></tr>`).join('')}</tbody></table></div></details>`).join('')}`;
  ctx.crumb([{ label: 'Product Catalog', href: '#/portfolio' }, { label: l.name || d.product.name }]);
  $('#bZip').onclick = () => download(`/products/${pid}/export?stage=publish&format=zip`);
  $('#bAct').onclick = e => productMenu(e.currentTarget, p, () => ctx.reload(), true);
  $('#bCmp').onclick = () => openCompare(pid);
}
