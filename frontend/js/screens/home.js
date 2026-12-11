import { S, api, esc, $, $$, act, toast, modal, ago, seg, pill, avatar, isEditor, roleIs, ask, download } from '../lib.js';

let view = localStorage.pf_homeview || 'all';
let mode = localStorage.pf_homemode || 'table';
let plat = '';
let text = '';

export default async function render(ctx) {
  const [prods, inbox, notes] = await Promise.all([api('/products'), api('/inbox'), api('/notifications')]);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div>
  <div class="head"><h1>Products</h1><span class="muted">${prods.length} data product(s) &middot; workspace ${esc(S.me.workspace.name)}</span><span class="sp"></span>
    <button class="btn" id="bHelp" title="What is on this page?">? About this page</button>
    ${isEditor() ? '<button class="btn p" id="bNew">+ New product</button>' : ''}</div>
  <div class="grid g5" style="margin-bottom:12px" id="kpis"></div>
  <div class="grid g2" style="margin-bottom:12px">
    <div class="card" style="margin:0"><h3>Awaiting my action <small><a href="#/inbox">Open inbox</a></small></h3><div id="await"></div></div>
    <div class="card" style="margin:0"><h3>Recent activity</h3><div class="tl" style="padding:6px 12px" id="act"></div></div>
  </div>
  <div class="card"><div class="tools">
    <div class="views" id="views"><span data-v="all">All products</span><span data-v="mine">My products</span><span data-v="attention">Needs attention</span><span data-v="complete">Complete</span></div>
    <span class="sp"></span><input class="fi" id="flt" placeholder="Filter by name, owner, platform..." aria-label="Filter products" value="${esc(text)}">
    <span class="chip" data-p="databricks">Databricks</span><span class="chip" data-p="sqlite">Local demo</span><span class="chip" data-p="snowflake">Snowflake</span>
    <button class="btn" id="bMode">${mode === 'table' ? 'Board view' : 'Table view'}</button><button class="btn" id="bExp">Export CSV</button></div>
    <div class="bulk" id="bulk"><b id="bc">0 selected</b><button class="btn sm" id="bPin">Pin / unpin</button><button class="btn sm" id="bCsv">Export selected</button><span class="sp"></span><a id="bClr" style="color:#fff">Clear</a></div>
    <div id="list"></div><div class="foot2"><span id="cnt"></span><span>Click a row for details. Right side: open the product.</span></div></div>`;
  ctx.crumb([{ label: 'Products' }]);
  const awaiting = inbox.reviews.length + inbox.questions.length + inbox.stale.length;
  const blocking = prods.reduce((a, p) => a + p.blocking, 0);
  const complete = prods.filter(p => p.state === 'Complete').length;
  const phi = prods.reduce((a, p) => a + p.phi_count, 0);
  $('#kpis').innerHTML = [['Data products', prods.length, 'var(--navy)', '#/'], ['Awaiting my action', awaiting, 'var(--orange)', '#/inbox'], ['Blocking questions', blocking, 'var(--red)', null],
    ['Complete products', complete, 'var(--green)', null], ['PHI columns tagged', phi, 'var(--purple)', null]]
    .map(([l, n, c, h]) => `<div class="kpi" ${h ? `data-h="${h}"` : ''}><div class="n" style="color:${c}">${n}</div><div class="l">${l}</div></div>`).join('');
  $$('.kpi[data-h]').forEach(k => k.onclick = () => ctx.go(k.dataset.h));
  const items = [
    ...inbox.reviews.map(r => ({ who: r.submitted_by, t: `${r.product} / ${r.title} v${r.version}`, s: `Submitted for review ${ago(r.at)}${r.assumptions ? ` - ${r.assumptions} assumption(s)` : ''}`, b: roleIs('approver') ? 'Approve' : 'Review', c: 'in_review', h: `#/products/${r.product_id}/${r.stage}` })),
    ...inbox.questions.slice(0, 4).map(r => ({ who: 'AI', t: `${r.product} / ${r.stage}`, s: r.text, b: 'Answer', c: 'open', h: `#/products/${r.product_id}/${r.stage}` })),
    ...inbox.stale.map(r => ({ who: '!', t: `${r.product} / ${r.title}`, s: 'Stale: upstream changed after approval. Regenerate and re-approve.', b: 'Regenerate', c: 'stale', h: `#/products/${r.product_id}/${r.stage}` })),
  ];
  $('#await').innerHTML = items.slice(0, 5).map(i => `<div class="act">${avatar(i.who)}<div class="t"><b>${esc(i.t)}</b><span>${esc(i.s)}</span></div>${pill(i.c, i.b)}<button class="btn sm" data-h="${i.h}">Open</button></div>`).join('') || '<div class="empty">Nothing is waiting for you.</div>';
  $$('#await [data-h]').forEach(b => b.onclick = () => ctx.go(b.dataset.h));
  $('#act').innerHTML = notes.slice(0, 5).map(n => `<div>${esc(n.actor)}: ${esc(n.action.replace(/[._]/g, ' '))} ${esc(n.object_ref || '')}<small>${ago(n.at)}</small></div>`).join('') || '<p class="muted">No recent activity.</p>';

  const sel = new Set();
  const filtered = () => prods.filter(p => {
    if (view === 'mine' && p.owner !== S.user.username) return false;
    if (view === 'attention' && !(p.blocking || p.stale || p.state === 'In review')) return false;
    if (view === 'complete' && p.state !== 'Complete') return false;
    if (plat && p.target_platform !== plat) return false;
    return !text || (p.name + ' ' + p.owner + ' ' + p.target_platform).toLowerCase().includes(text.toLowerCase());
  });
  const draw = () => {
    $$('#views span').forEach(s => s.classList.toggle('on', s.dataset.v === view));
    $$('.chip[data-p]').forEach(c => c.classList.toggle('on', c.dataset.p === plat));
    const rows = filtered();
    $('#cnt').textContent = `${rows.length} of ${prods.length} products`;
    if (!rows.length) { $('#list').innerHTML = `<div class="empty"><h3>${prods.length ? 'No products match this view' : 'No data products yet'}</h3><p>${prods.length ? 'Clear the filter or choose another view.' : 'Create your first data product to start the six-stage workflow.'}</p>${isEditor() && !prods.length ? '<button class="btn p" id="bNew2">Create your first data product</button>' : ''}</div>`; $('#bNew2') && ($('#bNew2').onclick = newProduct); return; }
    if (mode === 'board') {
      const stages = ['intake', 'profiling', 'mapping', 'model', 'physical', 'build', 'contract'];
      const col = p => { const i = p.stages.findIndex(s => s.status !== 'approved' && s.status !== 'locked'); return i < 0 ? 6 : i; };
      $('#list').innerHTML = `<div style="display:grid;grid-template-columns:repeat(7,minmax(130px,1fr));gap:8px;padding:10px;overflow:auto">${stages.map((s, i) => `<div style="background:var(--bg);border-radius:8px;padding:6px;min-height:200px"><div class="bold small" style="padding:4px 6px">${i} ${esc(p0(s))}</div>${rows.filter(p => col(p) === i).map(p => `<div class="card" style="padding:8px;margin:0 0 6px;cursor:pointer" data-open="${p.id}"><b>${esc(p.name)}</b><div class="small muted">${esc(p.target_platform)} / ${esc(p.model_style)}</div>${pill(p.state.replace(' ', '-'), p.state)}${p.blocking ? `<div class="small" style="color:var(--red)">${p.blocking} blocking Q</div>` : ''}</div>`).join('')}</div>`).join('')}</div>`;
      $$('[data-open]').forEach(c => c.onclick = () => ctx.go('#/products/' + c.dataset.open));
      return;
    }
    $('#list').innerHTML = `<table class="tbl"><thead><tr><th style="width:30px"><input type="checkbox" id="all" aria-label="Select all"></th><th>Name</th><th>Platform</th><th>Style</th><th>Stage progress (0-6)</th><th>State</th><th>Reuse</th><th>PHI cols</th><th>Questions</th><th>Owner</th><th>Updated</th></tr></thead><tbody>${rows.map(p => `<tr class="r" data-id="${p.id}"><td data-stop><input type="checkbox" class="cb" data-id="${p.id}" ${sel.has(p.id) ? 'checked' : ''}></td><td><a class="n" href="#/products/${p.id}">${esc(p.name)}</a></td><td>${esc(p.target_platform)}</td><td>${esc(p.model_style)}</td><td>${seg(p.progress)}</td><td>${pill(p.state.replace(' ', '-'), p.state)}</td><td>${esc(p.reuse || '-')}</td><td>${p.phi_count || '-'}</td><td style="color:${p.blocking ? 'var(--red)' : 'inherit'}">${p.blocking ? p.blocking + ' blocking' : p.open_questions ? p.open_questions + ' open' : '-'}</td><td>${avatar(p.owner)}</td><td class="muted">${ago(p.updated_at)}</td></tr>`).join('')}</tbody></table>`;
    $$('#list tr.r').forEach(tr => tr.onclick = e => { if (e.target.closest('[data-stop],a')) return; detail(+tr.dataset.id); });
    $$('.cb').forEach(c => c.onchange = () => { c.checked ? sel.add(+c.dataset.id) : sel.delete(+c.dataset.id); bulk(); });
    $('#all').onchange = e => { rows.forEach(p => e.target.checked ? sel.add(p.id) : sel.delete(p.id)); draw(); bulk(); };
  };
  const p0 = s => ({ intake: 'Intake', profiling: 'Profiling', mapping: 'Mapping', model: 'Model', physical: 'Physical', build: 'Build', contract: 'Contract' }[s]);
  const bulk = () => { $('#bulk').classList.toggle('show', sel.size > 0); $('#bc').textContent = sel.size + ' selected'; };
  const detail = id => {
    const p = prods.find(x => x.id === id);
    const d = $('#drawer');
    d.innerHTML = `<div class="row"><h2 style="margin:0">${esc(p.name)}</h2><span class="sp"></span><a id="dc">Close</a></div><div class="muted" style="margin-bottom:8px">${esc(p.target_platform)} / ${esc(p.model_style)}</div>
      ${[['State', pill(p.state.replace(' ', '-'), p.state)], ['Open questions', `${p.open_questions} (${p.blocking} blocking)`], ['Tables', esc(p.reuse || '-')], ['PHI columns', p.phi_count], ['Owner', esc(p.owner)], ['Updated', ago(p.updated_at)]].map(([a, b]) => `<div class="dr-row"><span>${a}</span><span>${b}</span></div>`).join('')}
      <p style="margin:12px 0 6px" class="bold">Stages</p>${p.stages.map((s, i) => `<div class="dr-row"><span>${i} ${esc(s.title)}</span><span>${pill(s.status === 'ready' ? 'ready' : s.status, s.status === 'locked' ? 'Locked' : undefined)}</span></div>`).join('')}
      <div style="margin-top:12px" class="row"><button class="btn p" id="dOpen">Open product</button><button class="btn" id="dPack">Engagement pack</button></div>`;
    d.classList.add('open');
    $('#dc').onclick = () => d.classList.remove('open');
    $('#dOpen').onclick = () => { d.classList.remove('open'); ctx.go('#/products/' + id); };
    $('#dPack').onclick = () => { d.classList.remove('open'); ctx.go(`#/products/${id}/pack`); };
  };
  $$('#views span').forEach(s => s.onclick = () => { view = s.dataset.v; localStorage.pf_homeview = view; draw(); });
  $$('.chip[data-p]').forEach(c => c.onclick = () => { plat = plat === c.dataset.p ? '' : c.dataset.p; draw(); });
  $('#flt').oninput = e => { text = e.target.value; draw(); $('#flt').focus(); };
  $('#bMode').onclick = () => { mode = mode === 'table' ? 'board' : 'table'; localStorage.pf_homemode = mode; ctx.reload(); };
  $('#bHelp').onclick = () => ctx.go('#/help/home');
  $('#bClr').onclick = () => { sel.clear(); draw(); bulk(); };
  $('#bPin').onclick = async () => { for (const id of sel) { const p = prods.find(x => x.id === id); await act(() => api('/products/' + id, { method: 'PUT', body: { pinned: !p.pinned } })); } ctx.reload(); };
  const csv = rows => { const head = ['name', 'platform', 'style', 'state', 'reuse', 'phi_columns', 'open_questions', 'owner', 'updated']; const lines = [head.join(',')].concat(rows.map(p => [p.name, p.target_platform, p.model_style, p.state, p.reuse, p.phi_count, p.open_questions, p.owner, p.updated_at].map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))); const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv' })); a.download = 'products.csv'; a.click(); };
  $('#bExp').onclick = () => csv(filtered());
  $('#bCsv').onclick = () => csv(prods.filter(p => sel.has(p.id)));
  async function newProduct() {
    const packs = await api('/templates');
    const r = await modal({
      title: 'New data product', body: `<label class="f"><span>Name</span><input id="npn" placeholder="e.g. Readmissions"></label><label class="f"><span>Description</span><textarea id="npd" rows="2"></textarea></label>
      <div class="grid g2" style="grid-template-columns:1fr 1fr"><label class="f"><span>Target platform</span><select id="npp"><option value="databricks">Databricks</option><option value="snowflake">Snowflake</option><option value="postgres">PostgreSQL / Redshift</option><option value="sqlite">Local demo (SQLite)</option></select></label>
      <label class="f"><span>Model style</span><select id="nps"><option value="kimball">Kimball (dimensional)</option></select></label></div>
      <label class="f"><span>Template pack</span><select id="npk">${packs.filter(p => p.valid).map(p => `<option value="${esc(p.id)}">${esc(p.name)} v${esc(p.version)}</option>`).join('')}</select></label>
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
