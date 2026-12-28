// One data product in the Product Catalog: listing, health, lifecycle, releases, timeline, release notes, tables and columns.
import { api, esc, $, $$, pill, ago, when, download, avatar } from '../lib.js';
import { healthPill, productMenu, openCompare } from '../portfolio-ui.js';

const SAY = { approve: 'approved', submit: 'submitted for review', request_changes: 'changes requested', lock: 'locked', edit: 'edited', stale: 'became out of date', reset: 'was reset' };
function say(t) {
  const [head, tail] = t.action.split('.');
  if (head === 'release') return { check: 'Confirmed', uncheck: 'Unticked', note: 'Comment on', publish: 'Released', retire: 'Retired', reinstate: 'Reinstated' }[tail] + ' ' + (t.object_ref || '');
  if (head === 'build' && tail !== 'edit' && tail !== 'approve' && tail !== 'submit' && tail !== 'lock') return { deploy: 'Deployed to', test: 'Load and tests run on', dry_run: 'Dry-run on', rollback: 'Rolled back' }[tail] + ' ' + (t.object_ref || '');
  if (head === 'stage') return `${t.object_ref} ${SAY[tail] || tail}`;
  return `${head} ${SAY[tail] || tail}${t.object_ref ? ' (' + t.object_ref + ')' : ''}`;
}

const TABS = [['overview', 'Overview'], ['tables', 'Tables and columns'], ['notes', 'Release notes'], ['history', 'Releases and history']];
let tab = 'overview', shown = null;
const DONE = { approved: ['done', '&#10003;', 'Approved'], stale: ['warn', '!', 'Out of date'], in_review: ['wait', '&#8987;', 'Waiting for approval'] };

// release notes are Markdown: headings, bullets and bold are enough here
function notes(text) {
  const out = [];
  let list = false;
  for (const raw of String(text || '').split('\n')) {
    const line = raw.trim(), bullet = /^[-*] /.test(line);
    if (list && !bullet) { out.push('</ul>'); list = false; }
    if (!line) continue;
    const t = esc(line.replace(/^(#+|[-*]) /, '')).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
    if (bullet) { if (!list) { out.push('<ul>'); list = true; } out.push(`<li>${t}</li>`); }
    else out.push(line.startsWith('#') ? `<h4>${t}</h4>` : `<p>${t}</p>`);
  }
  return out.join('') + (list ? '</ul>' : '') || '<p class="muted">No release notes.</p>';
}

const events = list => list.map(t => `<li><span>${esc(say(t))}</span><small>${esc(t.actor)} &middot; <span title="${esc(when(t.at))}">${ago(t.at)}</span></small></li>`).join('') || '<li class="muted">No events yet.</li>';

export default async function render(ctx) {
  const pid = +ctx.params[0];
  const d = await api('/portfolio/' + pid);
  const r = d.release, l = d.listing, live = r.state === 'published';
  const p = { id: pid, release_no: r.release_no, state: live ? (d.newer_in_progress ? 'Updating' : 'Published') : 'Retired' };
  if (shown !== pid) { tab = 'overview'; shown = pid; }
  const cols = d.tables.flatMap(t => t.columns), sensitive = cols.filter(c => c.classification && c.classification !== 'none').length;
  const fact = (label, value, hint) => `<div class="pi-fact"><small>${label}</small><b>${value}</b>${hint ? `<span>${hint}</span>` : ''}</div>`;
  const health = d.health ? (d.health.reasons.length ? d.health.reasons : ['Nothing is out of date or waiting.']) : ['Health is shown for live releases.'];
  const tone = !d.health ? 'idle' : d.health.reasons.length ? 'warn' : 'done';

  const overview = () => `<div class="pi-two">
    <div class="card"><h3>About this product</h3><div class="pad"><dl class="pi-dl">
      <dt>Access</dt><dd>${esc(l.access || 'not stated')}</dd>
      <dt>Platform</dt><dd>${esc(l.platform || 'not stated')}</dd>
      <dt>Tags</dt><dd>${(l.tags || []).map(t => `<span class="pi-chip">${esc(t)}</span>`).join('') || 'none'}</dd>
      <dt>Released by</dt><dd>${esc(r.published_by)}, ${esc(when(r.published_at))}</dd>
      ${live ? '' : `<dt>Retired</dt><dd>${esc(r.retired_by)}, ${esc(when(r.retired_at))}</dd>`}</dl></div></div>
    <div class="card"><h3>Recent activity<span><a data-go="history">See all</a></span></h3><div class="pad"><ul class="pi-time">${events(d.timeline.slice(0, 5))}</ul></div></div></div>`;

  const tables = () => `<input id="piQ" class="pi-search" placeholder="Search tables and columns" aria-label="Search tables and columns">
    ${d.tables.map((t, i) => { const s = t.columns.filter(c => c.classification && c.classification !== 'none').length; return `<details class="card pi-table" ${i ? '' : 'open'} data-text="${esc([t.name, ...t.columns.map(c => c.name)].join(' ').toLowerCase())}">
      <summary><b class="mono">${esc(t.name)}</b><span class="pi-chip">${esc(t.type)}</span><span class="muted small">${t.columns.length} columns</span>${s ? `<span class="pill failed">${s} sensitive</span>` : ''}<span class="muted small pi-desc">${esc(t.description || '')}</span></summary>
      <div class="pi-scroll"><table class="tbl"><thead><tr><th>Column</th><th>Type</th><th>Key</th><th>Sensitivity</th><th>Description</th></tr></thead><tbody>${t.columns.map(c => `<tr><td class="mono bold">${esc(c.name)}</td><td class="mono small">${esc(c.type)}</td><td class="small">${esc(c.key)}</td><td>${c.classification && c.classification !== 'none' ? pill('in_review', c.classification) : ''}</td><td class="small">${esc(c.description)}</td></tr>`).join('')}</tbody></table></div></details>`; }).join('') || '<p class="muted">No tables.</p>'}`;

  const history = () => `<div class="pi-two">
    <div class="card"><h3>Releases<span><button class="btn sm" id="bCmp">Compare</button></span></h3><div class="pi-scroll"><table class="tbl"><thead><tr><th>Release</th><th>State</th><th>Published</th><th>By</th></tr></thead><tbody>${d.releases.map(x => `<tr><td class="bold">${x.release_no}</td><td>${pill(x.state === 'published' ? 'approved' : 'neutral', x.state)}</td><td class="muted">${when(x.published_at)}</td><td>${esc(x.published_by)}</td></tr>`).join('')}</tbody></table></div></div>
    <div class="card"><h3>Timeline</h3><div class="pad pi-long"><ul class="pi-time">${events(d.timeline)}</ul></div></div></div>`;

  const BODY = { overview, tables, notes: () => `<div class="card"><h3>Release ${r.release_no}</h3><div class="pad pi-notes">${notes(d.notes)}</div></div>`, history };

  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <section class="card pi-hero">
    <div class="pi-top"><div class="pi-title"><h1>${esc(l.name || d.product.name)}</h1>
        <div class="pi-pills">${pill(live ? 'approved' : 'neutral', live ? 'release ' + r.release_no : 'retired')}${live ? pill(d.live ? 'ok' : 'in_review', d.live ? 'live' : 'released, not yet live') : ''}${healthPill(d.health)}${d.newer_in_progress ? ' <span class="pill draft">a newer version is in progress</span>' : ''}</div>
        <p>${esc((l.description || '').trim() || 'No description.')}</p></div>
      <div class="pi-actions"><button class="btn p" id="bZip">Download package (ZIP)</button><a class="btn" href="#/products/${pid}/open">Open in Product Builder</a><button class="btn" id="bAct">Actions &#9662;</button></div></div>
    <div class="pi-facts">
      ${fact('Owner', `${avatar(l.owner || '?')} ${esc(l.owner || 'not set')}`)}
      ${fact('Sensitivity', `<span class="${/phi|pii/i.test(l.sensitivity || '') ? 'pi-red' : ''}">${esc(l.sensitivity || 'none')}</span>`, sensitive ? `${sensitive} sensitive columns` : '')}
      ${fact('Refresh', esc(l.sla || 'not stated'))}
      ${fact('Consumers', esc(l.consumers || 'not stated'))}
      ${fact('Contents', `${d.tables.length} tables`, `${cols.length} columns`)}
      ${fact('Published', ago(r.published_at), `by ${esc(r.published_by)}`)}</div>
  </section>
  <section class="card pi-life ${tone}">
    <div class="pi-health"><b>${tone === 'done' ? '&#10003; ' : tone === 'warn' ? '! ' : ''}${health.map(esc).join('<br>')}</b><small title="It does not look at the data itself or at who uses it">Read from approvals and open questions</small></div>
    <ol class="pi-steps">${d.lifecycle.map(s => { const [cls, mark, say_] = DONE[s.status] || ['idle', '&#9675;', 'Not approved']; return `<li class="${cls}" title="${esc(s.title)}: ${say_}"><i>${mark}</i><span>${esc(s.title)}</span></li>`; }).join('')}</ol>
  </section>
  <div class="tabs pi-tabs" role="tablist">${TABS.map(([k, v]) => `<span data-t="${k}" role="tab" tabindex="0">${v}${k === 'tables' ? ` (${d.tables.length})` : ''}</span>`).join('')}</div>
  <div id="piBody"></div>`;

  const draw = () => {
    $$('[data-t]').forEach(b => { b.classList.toggle('on', b.dataset.t === tab); b.setAttribute('aria-selected', b.dataset.t === tab); });
    $('#piBody').innerHTML = BODY[tab]();
    $$('[data-go]').forEach(a => a.onclick = () => { tab = a.dataset.go; draw(); });
    if ($('#bCmp')) $('#bCmp').onclick = () => openCompare(pid);
    if ($('#piQ')) $('#piQ').oninput = e => { const q = e.target.value.toLowerCase(); $$('.pi-table').forEach(t => { t.style.display = t.dataset.text.includes(q) ? '' : 'none'; if (q) t.open = true; }); };
  };
  $$('[data-t]').forEach(b => { b.onclick = () => { tab = b.dataset.t; draw(); }; b.onkeydown = e => { if (e.key === 'Enter') b.click(); }; });
  draw();
  ctx.crumb([{ label: 'Product Catalog', href: '#/portfolio' }, { label: l.name || d.product.name }]);
  $('#bZip').onclick = () => download(`/products/${pid}/export?stage=publish&format=zip`);
  $('#bAct').onclick = e => productMenu(e.currentTarget, p, () => ctx.reload(), true);
}
