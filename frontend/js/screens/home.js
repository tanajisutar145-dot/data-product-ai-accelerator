import { editProduct, deleteProduct } from '../product-actions.js';
import { S, api, esc, $, $$, act, toast, modal, ago, pill, avatar, isEditor, roleIs, popMenu } from '../lib.js';

let view = localStorage.pf_homeview || 'all';
let mode = localStorage.pf_homemode || 'table';
let plat = '';
let text = '';

export default async function render(ctx) {
  const [prods, inbox, notes] = await Promise.all([api('/products'), api('/inbox'), api('/notifications')]);
  const blocking = prods.reduce((a, p) => a + p.blocking, 0);
  const phi = prods.reduce((a, p) => a + p.phi_count, 0);
  const VIEWS = [['all', 'All', () => true], ['mine', 'Mine', p => p.owner === S.user.username], ['attention', 'Needs attention', p => p.blocking || p.stale || p.state === 'In review'], ['complete', 'Complete', p => p.state === 'Complete']];
  const platforms = [...new Set(prods.map(p => p.target_platform))].sort();
  if (plat && !platforms.includes(plat)) plat = '';
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head"><h1>Product Builder</h1><span class="muted">${esc(S.me.workspace.name)} &middot; ${prods.length} data product(s) &middot; ${blocking} blocking question(s) &middot; ${phi} PHI column(s)</span><span class="sp"></span>
    <button class="btn" id="pHelp" title="About this page" aria-label="About this page">?</button>
    ${isEditor() ? '<button class="btn p" id="bNew">+ New product</button>' : ''}</div>
  <div class="card" style="margin-bottom:14px"><h3>Needs action <small><a href="#/inbox">Open inbox</a></small></h3><div id="await"></div></div>
  <div class="row wrap pc-chips" id="views">${VIEWS.map(([k, l, f]) => `<button type="button" class="pc-chip" data-v="${k}"><b>${prods.filter(f).length}</b> ${l}</button>`).join('')}</div>
  <div class="card"><div class="tools">
    <input class="fi" id="flt" placeholder="Search name, owner or platform" aria-label="Search products" value="${esc(text)}" style="flex:1">
    <select id="fPlat" aria-label="Platform"><option value="">All platforms</option>${platforms.map(x => `<option ${x === plat ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>
    <button class="btn" id="bMode">${mode === 'table' ? 'Board view' : 'Table view'}</button><button class="btn" id="bExp">Export CSV</button></div>
    <div class="bulk" id="bulk"><b id="bc">0 selected</b><button class="btn sm" id="bPin">Pin / unpin</button><button class="btn sm" id="bCsv">Export selected</button>${isEditor() ? '<button class="btn sm" id="bDelSel">Delete selected</button>' : ''}<span class="sp"></span><a id="bClr" style="color:#fff">Clear</a></div>
    <div id="list"></div><div class="foot2"><span id="cnt"></span><span>Click a row for details.</span></div></div>
  <details style="margin-top:14px"><summary class="bold" style="cursor:pointer">Recent activity</summary><div class="card" style="margin-top:8px"><div class="tl" style="padding:6px 12px" id="act"></div></div></details>`;
  ctx.crumb([{ label: 'Product Builder' }]);

  // one row per product: its first action is the button, the other steps are links
  const items = [
    ...inbox.reviews.map(r => ({ id: r.product_id, name: r.product, step: r.title, kind: 'waiting for approval', b: roleIs('approver') ? 'Approve' : 'Review', h: `#/products/${r.product_id}/${r.stage}`, tip: `Submitted by ${r.submitted_by} ${ago(r.at)}` })),
    ...inbox.questions.map(r => ({ id: r.product_id, name: r.product, step: r.stage, kind: 'question to answer', b: 'Answer', h: `#/products/${r.product_id}/${r.stage}`, tip: r.text })),
    ...inbox.stale.map(r => ({ id: r.product_id, name: r.product, step: r.title, kind: 'out of date', b: 'Regenerate', h: `#/products/${r.product_id}/${r.stage}`, tip: 'An earlier step changed after approval. Regenerate and approve again.' })),
  ];
  const groups = [...items.reduce((m, i) => m.set(i.id, [...(m.get(i.id) || []), i]), new Map()).values()];
  const summary = g => [...new Set(g.map(i => i.kind))].map(k => {
    const list = g.filter(i => i.kind === k), links = [...new Map(list.map(i => [i.h, i])).values()];
    return `${list.length} ${k === 'question to answer' && list.length > 1 ? 'questions to answer' : k}: ${links.map(i => `<a href="${i.h}" title="${esc(i.tip)}">${esc(i.step)}</a>`).join(', ')}`;
  }).join(' &middot; ');
  $('#await').innerHTML = groups.map(g => `<div class="act">${avatar(g[0].name)}<div class="t"><b>${esc(g[0].name)} <span class="muted small" title="Owner">&middot; ${esc(prods.find(x => x.id === g[0].id)?.owner || 'no owner')}</span></b><span>${summary(g)}</span></div><a class="btn sm p pc-next" href="${g[0].h}" title="${esc(g[0].tip)}">${g[0].b}</a></div>`)
    .join('') || '<div class="empty">Nothing needs action.</div>';
  $('#act').innerHTML = notes.slice(0, 8).map(n => `<div>${esc(n.actor)}: ${esc(n.action.replace(/[._]/g, ' '))} ${esc(n.object_ref || '')}<small>${ago(n.at)}</small></div>`).join('') || '<p class="muted">No recent activity.</p>';

  const sel = new Set();
  const filtered = () => prods.filter(p => VIEWS.find(v => v[0] === view)[2](p) && (!plat || p.target_platform === plat)
    && (!text || (p.name + ' ' + p.owner + ' ' + p.target_platform).toLowerCase().includes(text.toLowerCase())));
  const done = x => x.status === 'approved' || (x.status === 'locked' && !!x.approved_version);   // a frozen approved version also reads "locked"
  const current = p => p.stages.findIndex(x => !done(x));
  const progress = p => {
    const i = current(p), seg = x => { const k = done(x) ? 'approved' : x.status === 'locked' || x.status === 'ready' ? '' : x.status; return `<i class="${esc(k)}" title="${esc(x.title)}: ${esc(k === 'stale' ? 'out of date' : k.replace('_', ' ') || 'not done')}"></i>`; };
    return `<div class="small">${i < 0 ? 'All steps approved' : `Step ${i + 1} of ${p.stages.length} &middot; ${esc(p.stages[i].title)}`}</div><div class="pc-bar">${p.stages.map(seg).join('')}</div>`;
  };
  const rowMenu = (b, p) => popMenu(b, [{ label: 'Open product', run: () => ctx.go(`#/products/${p.id}/open`) }, { label: 'Engagement pack', run: () => ctx.go(`#/products/${p.id}/pack`) },
    ...(isEditor() ? [{ label: 'Edit', run: async () => { if (await editProduct(p)) ctx.reload(); } }, { label: 'Delete', run: async () => { if (await deleteProduct(p)) ctx.reload(); } }] : [])]);
  const draw = () => {
    $$('[data-v]').forEach(b => { b.classList.toggle('on', b.dataset.v === view); b.setAttribute('aria-pressed', b.dataset.v === view); });
    const rows = filtered();
    $('#cnt').textContent = `${rows.length} of ${prods.length} products`;
    if (!rows.length) { $('#list').innerHTML = `<div class="empty"><h3>${prods.length ? 'No products match this view' : 'No data products yet'}</h3><p>${prods.length ? 'Clear the search or choose another view.' : 'Create your first data product to start building.'}</p>${isEditor() && !prods.length ? '<button class="btn p" id="bNew2">Create your first data product</button>' : ''}</div>`; $('#bNew2') && ($('#bNew2').onclick = newProduct); return; }
    if (mode === 'board') {
      const titles = [...prods[0].stages.map(x => x.title), 'Done'];
      const col = x => { const i = current(x); return i < 0 ? titles.length - 1 : i; };
      $('#list').innerHTML = `<div style="display:grid;grid-template-columns:repeat(${titles.length},minmax(130px,1fr));gap:8px;padding:10px;overflow:auto">${titles.map((t, i) => `<div style="background:var(--bg);border-radius:8px;padding:6px;min-height:200px"><div class="bold small" style="padding:4px 6px">${esc(t)} <span class="muted">${rows.filter(x => col(x) === i).length}</span></div>${rows.filter(x => col(x) === i).map(x => `<div class="card" style="padding:8px;margin:0 0 6px;cursor:pointer" data-open="${x.id}"><b>${esc(x.name)}</b><div class="small muted">${esc(x.target_platform)} / ${esc(x.model_style)}</div>${pill(x.state.replace(' ', '-'), x.state)}${x.blocking ? `<div class="small" style="color:var(--red)">${x.blocking} blocking Q</div>` : ''}</div>`).join('')}</div>`).join('')}</div>`;
      $$('[data-open]').forEach(c => c.onclick = () => ctx.go(`#/products/${c.dataset.open}/open`));
      return;
    }
    $('#list').innerHTML = `<div style="overflow-x:auto"><table class="tbl pc-tbl"><thead><tr><th style="width:30px"><input type="checkbox" id="all" aria-label="Select all"></th><th>Data product</th><th>Progress</th><th>State</th><th>Questions</th><th>Owner</th><th>Updated</th><th></th></tr></thead><tbody>${rows.map(p => `<tr class="r" data-id="${p.id}"><td data-stop><input type="checkbox" class="cb" data-id="${p.id}" aria-label="Select ${esc(p.name)}" ${sel.has(p.id) ? 'checked' : ''}></td><td><a class="n" href="#/products/${p.id}/open">${esc(p.name)}</a><div class="small muted">${esc(p.target_platform)} &middot; ${esc(p.model_style)}</div></td><td>${progress(p)}</td><td>${pill(p.state.replace(' ', '-'), p.state)}</td><td class="small" style="color:${p.blocking ? 'var(--red)' : 'inherit'}">${p.blocking ? p.blocking + ' blocking' : p.open_questions ? p.open_questions + ' open' : '<span class="muted">None</span>'}</td><td>${avatar(p.owner)}</td><td class="muted small">${ago(p.updated_at)}</td><td data-stop class="nowrap"><a class="btn sm pc-next" href="#/products/${p.id}/open">Open</a> <button class="btn sm" data-menu="${p.id}" title="Actions">&#8943;</button></td></tr>`).join('')}</tbody></table></div>`;
    $$('[data-menu]').forEach(b => b.onclick = e => { e.stopPropagation(); rowMenu(b, prods.find(x => x.id === +b.dataset.menu)); });
    $$('#list tr.r').forEach(tr => tr.onclick = e => { if (e.target.closest('[data-stop],a')) return; ctx.go(`#/products/${tr.dataset.id}/open`); });
    $$('.cb').forEach(c => c.onchange = () => { c.checked ? sel.add(+c.dataset.id) : sel.delete(+c.dataset.id); bulk(); });
    $('#all').onchange = e => { rows.forEach(p => e.target.checked ? sel.add(p.id) : sel.delete(p.id)); draw(); bulk(); };
  };
  const bulk = () => { $('#bulk').classList.toggle('show', sel.size > 0); $('#bc').textContent = sel.size + ' selected'; };
  const detail = id => {
    const p = prods.find(x => x.id === id);
    const d = $('#drawer');
    d.innerHTML = `<div class="row"><h2 style="margin:0">${esc(p.name)}</h2><span class="sp"></span><a id="dc">Close</a></div><div class="muted" style="margin-bottom:8px">${esc(p.target_platform)} / ${esc(p.model_style)}</div>
      ${[['State', pill(p.state.replace(' ', '-'), p.state)], ['Open questions', `${p.open_questions} (${p.blocking} blocking)`], ['Tables', esc(p.reuse || '-')], ['PHI columns', p.phi_count], ['Owner', esc(p.owner)], ['Updated', ago(p.updated_at)]].map(([a, b]) => `<div class="dr-row"><span>${a}</span><span>${b}</span></div>`).join('')}
      <p style="margin:12px 0 6px" class="bold">Stages</p>${p.stages.map((s, i) => `<div class="dr-row"><span>${i} ${esc(s.title)}</span><span>${pill(s.status === 'ready' ? 'ready' : s.status, s.status === 'locked' ? 'Locked' : undefined)}</span></div>`).join('')}
      <div style="margin-top:12px" class="row"><button class="btn p" id="dOpen">Open product</button><button class="btn" id="dPack">Engagement pack</button>${isEditor() ? '<button class="btn" id="dEdit">Edit</button><button class="btn" id="dDel">Delete</button>' : ''}</div>`;
    d.classList.add('open');
    $('#dc').onclick = () => d.classList.remove('open');
    $('#dOpen').onclick = () => { d.classList.remove('open'); ctx.go('#/products/' + id); };
    if ($('#dEdit')) $('#dEdit').onclick = async () => { d.classList.remove('open'); if (await editProduct(p)) ctx.reload(); };
    if ($('#dDel')) $('#dDel').onclick = async () => { d.classList.remove('open'); if (await deleteProduct(p)) ctx.reload(); };
    $('#dPack').onclick = () => { d.classList.remove('open'); ctx.go(`#/products/${id}/pack`); };
  };
  $$('[data-v]').forEach(b => b.onclick = () => { view = b.dataset.v; localStorage.pf_homeview = view; draw(); });
  $('#fPlat').onchange = e => { plat = e.target.value; draw(); };
  $('#flt').oninput = e => { text = e.target.value; draw(); $('#flt').focus(); };
  $('#bMode').onclick = () => { mode = mode === 'table' ? 'board' : 'table'; localStorage.pf_homemode = mode; ctx.reload(); };
  $('#pHelp').onclick = () => ctx.go('#/help/home');
  $('#bClr').onclick = () => { sel.clear(); draw(); bulk(); };
  $('#bPin').onclick = async () => { for (const id of sel) { const p = prods.find(x => x.id === id); await act(() => api('/products/' + id, { method: 'PUT', body: { pinned: !p.pinned } })); } ctx.reload(); };
  const csv = rows => { const head = ['name', 'platform', 'style', 'state', 'reuse', 'phi_columns', 'open_questions', 'owner', 'updated']; const lines = [head.join(',')].concat(rows.map(p => [p.name, p.target_platform, p.model_style, p.state, p.reuse, p.phi_count, p.open_questions, p.owner, p.updated_at].map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))); const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv' })); a.download = 'products.csv'; a.click(); };
  $('#bExp').onclick = () => csv(filtered());
  $('#bCsv').onclick = () => csv(prods.filter(p => sel.has(p.id)));
  if ($('#bDelSel')) $('#bDelSel').onclick = async () => { for (const id of [...sel]) { if (!(await deleteProduct(prods.find(x => x.id === id)))) break; sel.delete(id); } ctx.reload(); };
  async function newProduct() {
    const packs = await api('/templates');
    const pls = (await api('/platforms')).platforms.filter(x => x.enabled);
    const d = S.me.demo_new && !prods.some(x => x.name.toLowerCase() === S.me.demo_new.name.toLowerCase()) ? S.me.demo_new : {};   // demo: filled in ready
    const chosen = (v, want) => (v === want ? ' selected' : '');
    const r = await modal({
      title: 'New data product', body: `<label class="f"><span>Name</span><input id="npn" placeholder="e.g. Patient 360" value="${esc(d.name || '')}"></label><label class="f"><span>Description</span><textarea id="npd" rows="2">${esc((d.description || '').trim())}</textarea></label>
      <div class="grid g2" style="grid-template-columns:1fr 1fr"><label class="f"><span>Target platform</span><select id="npp">${pls.map(x => `<option value="${esc(x.id)}"${chosen(x.id, d.target_platform)}>${esc(x.name)}</option>`).join('')}</select></label>
      <label class="f"><span>Model style</span><select id="nps"><option value="kimball">Kimball (dimensional)</option></select></label></div>
      <label class="f"><span>Template pack</span><select id="npk">${packs.filter(p => p.valid).map(p => `<option value="${esc(p.id)}"${chosen(p.id, d.template_pack)}>${esc(p.name)} v${esc(p.version)}</option>`).join('')}</select></label>
      <p class="muted small">Data Vault 2.0, medallion and 3NF styles arrive in phase 2. See Help: Roadmap.</p>`,
      buttons: [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, collect: o => { const n = $('#npn', o).value.trim(); if (!n) { $('#npn', o).focus(); return undefined; } return { name: n, description: $('#npd', o).value, target_platform: $('#npp', o).value, model_style: $('#nps', o).value, template_pack: $('#npk', o).value }; } }],
    });
    if (!r) return;
    const p = await act(() => api('/products', { method: 'POST', body: r }), 'Product created');
    if (p) ctx.go('#/products/' + p.id + '/intake');
  }
  if ($('#bNew')) $('#bNew').onclick = newProduct;
  window.addEventListener('pf-new-product', newProduct, { once: true });
  draw();
}
