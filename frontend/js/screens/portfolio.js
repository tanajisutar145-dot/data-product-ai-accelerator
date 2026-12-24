// Product Catalog: every data product with its progress, what needs attention and the next step, plus insights across all of them.
import { api, esc, $, $$, pill, ago, S, isEditor, roleIs } from '../lib.js';
import { createProduct, editProduct, deleteProduct } from '../product-actions.js';
import { healthPill, productMenu } from '../portfolio-ui.js';

const F = { chip: 'all', q: '', state: '', health: '', platform: '', owner: '', open: false };
const BUILDING = p => p.stage_key && p.state !== 'Retired';
const CHIPS = [['all', 'All', () => true], ['attention', 'Needs attention', p => p.pending > 0], ['building', 'Being built', BUILDING],
  ['published', 'Published', p => p.state === 'Published' || p.state === 'Updating'], ['retired', 'Retired', p => p.state === 'Retired']];

const bar = (label, n, max, color = 'var(--blue)') => `<div class="row" style="gap:8px;margin:4px 0"><span class="small" style="width:118px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(label)}">${esc(label)}</span><div style="flex:1;background:var(--border);height:8px;border-radius:4px"><div style="width:${max ? Math.round(100 * n / max) : 0}%;background:${color};height:8px;border-radius:4px"></div></div><b class="small" style="width:28px;text-align:right">${n}</b></div>`;
const panel = (title, body) => `<div class="card"><h3>${title}</h3><div class="pad">${body}</div></div>`;

function insights(i) {
  const fmax = Math.max(1, ...i.funnel.map(f => f.count));
  const ai = i.ai, aimax = Math.max(1, ai.accepted, ai.changed, ai.assumed), rmax = Math.max(1, i.reuse.reuse, i.reuse.extend, i.reuse.create);
  const chips = o => Object.entries(o).map(([k, v]) => `<span class="pill neutral">${esc(k)} ${v}</span>`).join(' ') || '<span class="muted small">none yet</span>';
  return `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;margin-bottom:16px">
    ${panel('Where products are now', i.funnel.map(f => bar(f.title, f.count, fmax, f.stage === 'done' ? 'var(--green)' : 'var(--blue)')).join(''))}
    ${panel('Time to publish', `<div style="font-size:26px;font-weight:700">${i.avg_days_to_publish == null ? '-' : i.avg_days_to_publish + ' days'}</div><div class="small muted">average from creation to first release${i.published_n ? ` (${i.published_n} product${i.published_n === 1 ? '' : 's'})` : ''}</div>${i.slowest ? `<div class="small" style="margin:8px 0 4px">Slowest stage: <b>${esc(i.slowest.title)}</b>, ${i.slowest.days} days on average</div>` : '<div class="small muted" style="margin-top:8px">Needs a few approved stages to compute.</div>'}`)}
    ${panel('AI suggestions', `<div style="font-size:26px;font-weight:700">${ai.rate == null ? '-' : ai.rate + '%'}</div><div class="small muted">of answered questions kept the AI suggestion</div><div style="margin-top:6px">${bar('Kept', ai.accepted, aimax, 'var(--green)')}${bar('Changed', ai.changed, aimax, 'var(--orange)')}${bar('Assumed', ai.assumed, aimax, 'var(--blue)')}</div>`)}
    ${panel('Reuse', `<div style="font-size:26px;font-weight:700">${i.reuse.rate == null ? '-' : i.reuse.rate + '%'}</div><div class="small muted">of datasets reused or extended instead of created</div><div style="margin-top:6px">${bar('Reuse', i.reuse.reuse, rmax, 'var(--green)')}${bar('Extend', i.reuse.extend, rmax)}${bar('Create', i.reuse.create, rmax, 'var(--orange)')}</div>`)}
  </div>
  <div class="row wrap" style="gap:14px;margin:-6px 0 16px"><span class="small muted">Published by platform</span>${chips(i.by_platform)}<span class="small muted" style="margin-left:10px">by sensitivity</span>${chips(i.by_sensitivity)}</div>`;
}

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const tag = (kind, text, title = '') => `<span class="pill ${kind}" title="${esc(title)}">${esc(text)}</span>`;

// What is wrong with a product, and the one thing to do next
function todo(p, items) {
  const of = k => items.filter(a => a.kind === k), stale = of('stale'), review = of('review'), failed = of('test');
  const blocking = Math.max(0, p.pending - items.length), why = l => l.map(a => a.text).join('. ');
  const tags = [];
  if (failed.length) tags.push(tag('failed', 'Test failed', why(failed)));
  if (stale.length) tags.push(tag('stale', `${plural(stale.length, 'step', 'steps')} out of date`, why(stale)));
  if (review.length) tags.push(tag('in_review', 'Waiting for approval', why(review)));
  if (blocking) tags.push(tag('failed', plural(blocking, 'blocking question', 'blocking questions'), 'Answer them before the step can be submitted'));
  const at = stage => `#/products/${p.id}/${stage}`;
  const next = failed.length ? ['Fix', at(failed[0].stage)] : stale.length ? ['Fix', at(stale[0].stage)] : review.length ? ['Review', at(review[0].stage)]
    : blocking ? ['Answer', at(p.stage_key || 'intake')] : p.state === 'Retired' || !p.stage_key ? ['View', p.release_no ? `#/portfolio/${p.id}` : at('intake')]
      : [p.stage_key === 'publish' ? 'Publish' : 'Continue', at(p.stage_key)];
  if (!tags.length) tags.push(p.state === 'Retired' ? tag('neutral', 'Retired') : p.stage_key === 'publish' ? tag('ok', 'Ready to publish') : '<span class="muted small">Nothing</span>');
  return { tags: tags.join(' '), next };
}

function progress(p) {
  const life = p.lifecycle, i = life.findIndex(x => x.stage === p.stage_key);
  const seg = x => `<i class="${x.status === 'locked' || x.status === 'ready' ? '' : esc(x.status)}" title="${esc(x.title)}: ${esc(x.status === 'stale' ? 'out of date' : x.status === 'locked' || x.status === 'ready' ? 'not done' : x.status.replace('_', ' '))}"></i>`;
  return `<div class="small">${i < 0 ? 'All steps approved' : `Step ${i + 1} of ${life.length} &middot; ${esc(p.stage)}`}</div><div class="pc-bar">${life.map(seg).join('')}</div>`;
}

const row = (p, items, cols) => {
  const t = todo(p, items);
  const facts = [p.release_no ? `release ${p.release_no}${p.live === false ? ', not yet live' : p.live ? ', live' : ''}` : '', `updated ${ago(p.updated_at)}`].filter(Boolean).join(' &middot; ');
  return `<tr class="r" data-open="${p.id}"><td><div class="bold">${esc(p.name)}</div><div class="small muted pc-desc" title="${esc(p.description || '')}">${esc(p.description || '')}</div><div class="small muted">${facts}</div></td>
  <td>${progress(p)}</td><td>${t.tags}</td><td>${esc(p.owner || '-')}</td>
  ${cols.health ? `<td>${p.health ? healthPill(p.health) : '<span class="muted small">after publish</span>'}</td>` : ''}${cols.platform ? `<td class="small">${esc(p.platform || '')}</td>` : ''}
  <td class="nowrap"><a class="btn sm pc-next" href="${t.next[1]}">${t.next[0]}</a> <button class="btn sm" data-menu="${p.id}" title="Actions">&#8943;</button></td></tr>`;
};

export default async function render(ctx) {
  const [d, ins] = await Promise.all([api('/portfolio'), api('/portfolio/insights')]);
  const all = d.products;
  const uniq = k => [...new Set(all.map(p => p[k]).filter(Boolean))].sort();
  const sel = (id, k, label, vals) => `<select id="${id}" title="${label}"><option value="">${label}: all</option>${vals.map(v => `<option ${F[k] === v ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>`;
  const items = id => d.attention.filter(a => a.id === id);
  const cols = { health: all.some(p => p.health), platform: uniq('platform').length > 1 };
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head"><h1>Product Catalog</h1><span class="muted">${esc(S.me.workspace.name)} &middot; ${plural(all.length, 'data product', 'data products')}</span><span class="sp"></span>${isEditor() ? '<button class="btn p" id="bNew">+ New product</button>' : ''}</div>
  <div style="width:fit-content;max-width:100%">
  <div class="row wrap pc-chips">${CHIPS.map(([k, l, f]) => `<button type="button" class="pc-chip" data-chip="${k}"><b>${all.filter(f).length}</b> ${l}</button>`).join('')}</div>
  <div class="row" style="gap:8px;margin-bottom:8px"><input id="fQ" placeholder="Search name, owner or description" value="${esc(F.q)}" style="flex:1;width:0;min-width:0"><button class="btn" id="bFilters" type="button">Filters</button></div>
  </div>
  <div class="row wrap" id="pcFilters" style="gap:8px;margin-bottom:8px">${sel('fState', 'state', 'Status', ['Not started', 'In progress', 'In review', 'Published', 'Updating', 'Retired'])}${sel('fHealth', 'health', 'Health', ['healthy', 'watch', 'risk'])}${sel('fPlatform', 'platform', 'Platform', uniq('platform'))}${sel('fOwner', 'owner', 'Owner', uniq('owner'))}</div>
  <div id="plist"></div>
  <details style="margin-top:18px"><summary class="bold" style="cursor:pointer">Catalog insights</summary><div style="margin-top:10px">${insights(ins)}</div></details>`;
  ctx.crumb([{ label: 'Product Catalog' }]);

  const draw = () => {
    const q = F.q.toLowerCase();
    const chip = CHIPS.find(c => c[0] === F.chip)[2];
    const rows = all.filter(p => chip(p) && (!F.state || p.state === F.state) && (!F.health || (p.health && p.health.level === F.health)) && (!F.platform || p.platform === F.platform) && (!F.owner || p.owner === F.owner)
      && (!q || (p.name + ' ' + (p.owner || '') + ' ' + (p.description || '')).toLowerCase().includes(q)));
    $('#plist').innerHTML = !all.length ? `<div class="card"><div class="pad muted">No data products yet.${isEditor() ? ' Press <b>+ New product</b> to start one.' : ''}</div></div>`
      : !rows.length ? '<div class="card"><div class="pad muted">No data product matches these filters.</div></div>'
      : `<div class="card" style="overflow-x:auto"><table class="tbl pc-tbl"><thead><tr><th>Data product</th><th>Progress</th><th>Needs attention</th><th>Owner</th>${cols.health ? '<th>Health</th>' : ''}${cols.platform ? '<th>Platform</th>' : ''}<th>Next step</th></tr></thead><tbody>${rows.map(p => row(p, items(p.id), cols)).join('')}</tbody></table></div>`;
    $$('[data-chip]').forEach(b => { b.classList.toggle('on', b.dataset.chip === F.chip); b.setAttribute('aria-pressed', b.dataset.chip === F.chip); });
    const n = ['state', 'health', 'platform', 'owner'].filter(k => F[k]).length;
    $('#bFilters').textContent = n ? `Filters (${n})` : 'Filters';
    $('#pcFilters').classList.toggle('hide', !F.open);
    $$('[data-open]').forEach(e => e.onclick = ev => { if (ev.target.closest('[data-menu]') || ev.target.closest('a')) return; const p = all.find(x => String(x.id) === e.dataset.open); ctx.go(`#/products/${p.id}/open`); });
    $$('[data-menu]').forEach(b => b.onclick = ev => {
      ev.stopPropagation();
      const p = all.find(x => String(x.id) === b.dataset.menu), full = async () => (await api('/products')).find(x => x.id === p.id);
      const extra = isEditor() ? [{ label: 'Edit details', run: async () => { if (await editProduct(await full())) ctx.reload(); } }] : [];
      if (roleIs('admin') && p.state !== 'Published' && p.state !== 'Updating') extra.push({ label: 'Delete product', run: async () => { if (await deleteProduct(await full())) ctx.reload(); } });
      productMenu(b, p, () => ctx.reload(), false, extra);
    });
  };
  const bindF = (id, k) => { $(id).oninput = e => { F[k] = e.target.value; draw(); }; };
  bindF('#fQ', 'q'); bindF('#fState', 'state'); bindF('#fHealth', 'health'); bindF('#fPlatform', 'platform'); bindF('#fOwner', 'owner');
  $$('[data-chip]').forEach(b => { b.onclick = () => { F.chip = b.dataset.chip; draw(); }; });
  $('#bFilters').onclick = () => { F.open = !F.open; draw(); };
  if ($('#bNew')) $('#bNew').onclick = () => createProduct(h => ctx.go(h));
  draw();
}
