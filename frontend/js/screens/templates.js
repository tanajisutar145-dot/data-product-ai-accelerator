import { S, api, esc, $, $$, act, toast, pill, roleIs, modal, confirmBox, download } from '../lib.js';

let sel = null;
export default async function render(ctx) {
  const packs = await api('/templates');
  if (!sel || !packs.find(p => p.id === sel)) sel = packs[0]?.id;
  const p = packs.find(x => x.id === sel);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Template packs</h1><span class="muted">Folders of YAML. Drop a folder in to add an industry.</span><span class="sp"></span><button class="btn" id="pHelp">? How packs work</button>${roleIs('admin') ? '<button class="btn p" id="bRel">Reload packs</button>' : ''}</div>
  <div class="stage" style="--lw:260px;--rw:1px;grid-template-columns:260px minmax(0,1fr)"><div class="pane"><div class="ph">Packs</div><div class="pb tree">${packs.map(x => `<div class="t2 ${x.id === sel ? 'on' : ''}" data-p="${esc(x.id)}"><span>${esc(x.name || x.id)}</span>${x.valid ? pill('ok', 'valid') : pill('failed', 'invalid')}</div>`).join('') || '<p class="muted">No packs found.</p>'}
  <p class="small muted" style="margin-top:12px">Expected layout:<br><span class="mono">templates/industries/&lt;pack&gt;/pack.yaml</span></p></div></div>
  <div class="pane"><div class="pb">${p ? `<div class="row wrap"><h2 style="margin:0">${esc(p.name)} <span class="muted small">v${esc(p.version)}</span></h2>${p.valid ? pill('ok', 'valid') : pill('failed', 'invalid')}<span class="pill neutral">${esc(p.source)}</span>${p.standards.map(s => `<span class="pill teal">${esc(s)}</span>`).join('')}</div><p class="muted">${esc(p.description)}</p><p class="mono small muted">${esc(p.path)}</p>
    ${p.errors.length ? `<div class="banner err"><div><b>Validation errors</b>${p.errors.map(e => `<div class="mono small">${esc(e)}</div>`).join('')}</div></div>` : '<div class="banner ok">Validation: 0 errors. Files are read from disk; edit the YAML and press Reload.</div>'}
    <div class="tabs" id="tt">${[['entities', `Glossary (${Object.keys(p.entities).length})`], ['models', `Models (${p.models.length})`], ['patterns', `Patterns (${p.patterns.length})`], ['class', `Classification (${p.classification_rules.length})`], ['naming', 'Naming and defaults']].map(([i, l]) => `<span data-t="${i}" class="${(ctx._tt || 'entities') === i ? 'on' : ''}">${l}</span>`).join('')}</div><div style="padding-top:8px" id="tb"></div>` : '<div class="empty"><h3>No pack selected</h3></div>'}</div></div></div>`;
  ctx.crumb([{ label: 'Templates' }]);
  let draw = () => {
    if (!p) return;
    const t = ctx._tt || 'entities';
    $$('#tt span').forEach(s => s.classList.toggle('on', s.dataset.t === t));
    const adm = roleIs('admin'), own = new Set(p.own_entities || []);
    $('#tb').innerHTML = { entities: `<div class="row wrap" style="margin-bottom:8px"><span class="muted small">Words that signal a business entity in requirement text and source names. Saved to this pack's glossary.yaml.</span><span class="sp"></span><button class="btn sm" id="gExp">Export YAML</button>${adm ? '<button class="btn sm" id="gImp">Import YAML</button><button class="btn sm p" id="gAdd">+ Add entry</button>' : ''}</div><table class="tbl"><thead><tr><th>Entity</th><th>Synonyms</th><th>Description</th>${adm ? '<th></th>' : ''}</tr></thead><tbody>${Object.entries(p.entities).map(([k, v]) => `<tr><td class="bold">${esc(k)}</td><td class="small">${esc((v.synonyms || []).join(', '))}</td><td class="muted">${esc(v.description || '')}</td>${adm ? `<td style="white-space:nowrap">${own.has(k) ? `<button class="btn sm" data-ge="${esc(k)}">Edit</button> <button class="btn sm ghost" data-gd="${esc(k)}">Delete</button>` : '<span class="muted small" title="Defined in a parent pack">inherited</span>'}</td>` : ''}</tr>`).join('')}</tbody></table>`,
      models: p.models.map(m => `<div class="card"><h3>${esc(m.name)} <small>${m.entities.length} entities</small></h3><div class="pad small">${esc(m.description)}<br>${m.entities.map(e => `<span class="pill ${e.type === 'fact' ? 'in_review' : 'locked'}">${esc(e.name)}</span>`).join(' ')}</div></div>`).join('') || '<p class="muted">No models.</p>',
      patterns: p.patterns.map(x => `<div class="card"><h3>${esc(x.name)} <small>applies to ${esc(x.applies_to)}</small></h3><div class="pad small">${esc(x.description)}<br>Adds: ${x.adds_columns.map(c => `<span class="mono">${esc(c.name)}</span>`).join(', ')}</div></div>`).join('') || '<p class="muted">No patterns.</p>',
      class: `<table class="tbl"><thead><tr><th>Pattern (regex on column name)</th><th>Class</th><th>Reason</th></tr></thead><tbody>${p.classification_rules.map(r => `<tr><td class="mono small">${esc(r.pattern)}</td><td><span class="cls ${esc(r.cls)}">${esc(r.cls)}</span></td><td class="muted">${esc(r.reason || '')}</td></tr>`).join('')}</tbody></table>`,
      naming: `<pre class="code">${esc(JSON.stringify({ naming: p.naming, contract_defaults: p.contract_defaults }, null, 2))}</pre>` }[t];
  };
  const wire = () => {
    const done = np => { if (np) { toast('Glossary saved.'); ctx.reload(); } };
    if ($('#gAdd')) $('#gAdd').onclick = async () => done(await entryDialog(p));
    $$('[data-ge]').forEach(b => b.onclick = async () => done(await entryDialog(p, b.dataset.ge)));
    $$('[data-gd]').forEach(b => b.onclick = async () => {
      if (!(await confirmBox('Delete glossary entry', `Delete <b>${esc(b.dataset.gd)}</b> from ${esc(p.name)}? A backup of the previous glossary.yaml is kept.`, 'Delete', true))) return;
      done(await act(() => api(`/templates/${p.id}/glossary/${encodeURIComponent(b.dataset.gd)}`, { method: 'DELETE' })));
    });
    if ($('#gImp')) $('#gImp').onclick = async () => done(await importDialog(p));
    if ($('#gExp')) $('#gExp').onclick = () => act(() => download(`/templates/${p.id}/glossary/export`, `${p.id}-glossary.yaml`));
  };
  const draw0 = draw;
  draw = () => { draw0(); wire(); };
  draw();
  $$('#tt span').forEach(s => s.onclick = () => { ctx._tt = s.dataset.t; draw(); });
  $$('.tree .t2').forEach(e => e.onclick = () => { sel = e.dataset.p; ctx.reload(); });
  $('#pHelp').onclick = () => ctx.go('#/help/templates');
  if ($('#bRel')) $('#bRel').onclick = async () => { const r = await act(() => api('/templates/reload', { method: 'POST' })); if (r) { toast(`Reloaded ${r.length} pack(s). Valid: ${r.filter(x => x.valid).length}`); ctx.reload(); } };
}

async function entryDialog(p, name) {
  const cur = name ? p.entities[name] : null;
  const v = await modal({ title: name ? `Edit glossary entry: ${name}` : 'Add glossary entry', body: `
    <label class="small bold">Entity name</label><input class="fi" id="gn" value="${esc(name || '')}" placeholder="e.g. pharmacy" style="width:100%">
    <div class="small muted" style="margin:2px 0 8px">Lower case letters, digits and underscores.</div>
    <label class="small bold">Synonyms</label><input class="fi" id="gs" value="${esc((cur?.synonyms || []).join(', '))}" placeholder="pharmacy, rx, dispensary" style="width:100%">
    <div class="small muted" style="margin:2px 0 8px">Comma separated. These words are matched in requirement text and source table or column names.</div>
    <label class="small bold">Description</label><input class="fi" id="gd" value="${esc(cur?.description || '')}" placeholder="A dispensing location" style="width:100%">`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: ov => {
      const n = ov.querySelector('#gn').value.trim();
      if (!n) { toast('Enter an entity name.', 'err'); return undefined; }
      return { name: n, synonyms: ov.querySelector('#gs').value.split(',').map(x => x.trim()).filter(Boolean), description: ov.querySelector('#gd').value.trim() };
    } }] });
  if (!v) return null;
  return act(() => api(`/templates/${p.id}/glossary`, { method: 'POST', body: { ...v, original: name || null } }));
}

async function importDialog(p) {
  const v = await modal({ wide: true, title: 'Import glossary from YAML', body: `
    <p class="small muted" style="margin-top:0">Paste YAML or choose a .yaml file. Accepted shapes: <span class="mono">entities: { name: { synonyms: [..], description: ".." } }</span>, a plain <span class="mono">name: [synonyms]</span> map, or a list of items with <span class="mono">name</span>.</p>
    <input type="file" id="gf" accept=".yaml,.yml,.txt" style="margin-bottom:6px">
    <textarea class="fi mono" id="gy" rows="10" style="width:100%" placeholder="entities:\n  pharmacy: { synonyms: [pharmacy, rx], description: A dispensing location }"></textarea>
    <div style="margin-top:8px"><label><input type="radio" name="gm" value="merge" checked> <b>Merge</b>: add new entries and update matching ones, keep the rest</label><br>
    <label><input type="radio" name="gm" value="replace"> <b>Replace</b>: the file becomes this pack's whole glossary (entries not in the file are removed)</label></div>`,
    onMount: ov => { ov.querySelector('#gf').onchange = async e => { const f = e.target.files[0]; if (f) ov.querySelector('#gy').value = await f.text(); }; },
    buttons: [{ label: 'Cancel', value: null }, { label: 'Preview', primary: true, collect: ov => {
      const y = ov.querySelector('#gy').value;
      if (!y.trim()) { toast('Paste YAML or choose a file first.', 'err'); return undefined; }
      return { yaml: y, mode: ov.querySelector('input[name=gm]:checked').value };
    } }] });
  if (!v) return null;
  const pre = await act(() => api(`/templates/${p.id}/glossary/import`, { method: 'POST', body: { ...v, preview: true } }));
  if (!pre) return null;
  const list = (t, a) => a.length ? `<div><b>${t} (${a.length}):</b> ${a.slice(0, 15).map(esc).join(', ')}${a.length > 15 ? ' ...' : ''}</div>` : '';
  const ok = await confirmBox('Apply this import?', `${list('Added', pre.added)}${list('Updated', pre.updated)}${list('Removed', pre.removed)}${pre.unchanged.length ? `<div class="muted">${pre.unchanged.length} unchanged</div>` : ''}<div style="margin-top:6px">Glossary will have <b>${pre.total_after}</b> own entries. A backup of the current glossary.yaml is kept.</div>`, 'Import', pre.removed.length > 0);
  if (!ok) return null;
  return act(() => api(`/templates/${p.id}/glossary/import`, { method: 'POST', body: { ...v, preview: false } }));
}
