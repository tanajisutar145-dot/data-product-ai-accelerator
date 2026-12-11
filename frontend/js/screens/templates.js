import { S, api, esc, $, $$, act, toast, pill, roleIs } from '../lib.js';

let sel = null;
export default async function render(ctx) {
  const packs = await api('/templates');
  if (!sel || !packs.find(p => p.id === sel)) sel = packs[0]?.id;
  const p = packs.find(x => x.id === sel);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Template packs</h1><span class="muted">Folders of YAML. Drop a folder in to add an industry.</span><span class="sp"></span><button class="btn" id="bHelp">? How packs work</button>${roleIs('admin') ? '<button class="btn p" id="bRel">Reload packs</button>' : ''}</div>
  <div class="stage" style="--lw:260px;--rw:1px;grid-template-columns:260px minmax(0,1fr)"><div class="pane"><div class="ph">Packs</div><div class="pb tree">${packs.map(x => `<div class="t2 ${x.id === sel ? 'on' : ''}" data-p="${esc(x.id)}"><span>${esc(x.name || x.id)}</span>${x.valid ? pill('ok', 'valid') : pill('failed', 'invalid')}</div>`).join('') || '<p class="muted">No packs found.</p>'}
  <p class="small muted" style="margin-top:12px">Expected layout:<br><span class="mono">templates/industries/&lt;pack&gt;/pack.yaml</span></p></div></div>
  <div class="pane"><div class="pb">${p ? `<div class="row wrap"><h2 style="margin:0">${esc(p.name)} <span class="muted small">v${esc(p.version)}</span></h2>${p.valid ? pill('ok', 'valid') : pill('failed', 'invalid')}<span class="pill neutral">${esc(p.source)}</span>${p.standards.map(s => `<span class="pill teal">${esc(s)}</span>`).join('')}</div><p class="muted">${esc(p.description)}</p><p class="mono small muted">${esc(p.path)}</p>
    ${p.errors.length ? `<div class="banner err"><div><b>Validation errors</b>${p.errors.map(e => `<div class="mono small">${esc(e)}</div>`).join('')}</div></div>` : '<div class="banner ok">Validation: 0 errors. Files are read from disk; edit the YAML and press Reload.</div>'}
    <div class="tabs" id="tt">${[['entities', `Glossary (${Object.keys(p.entities).length})`], ['models', `Models (${p.models.length})`], ['patterns', `Patterns (${p.patterns.length})`], ['class', `Classification (${p.classification_rules.length})`], ['naming', 'Naming and defaults']].map(([i, l]) => `<span data-t="${i}" class="${(ctx._tt || 'entities') === i ? 'on' : ''}">${l}</span>`).join('')}</div><div style="padding-top:8px" id="tb"></div>` : '<div class="empty"><h3>No pack selected</h3></div>'}</div></div></div>`;
  ctx.crumb([{ label: 'Templates' }]);
  const draw = () => {
    if (!p) return;
    const t = ctx._tt || 'entities';
    $$('#tt span').forEach(s => s.classList.toggle('on', s.dataset.t === t));
    $('#tb').innerHTML = { entities: `<table class="tbl"><thead><tr><th>Entity</th><th>Synonyms</th><th>Description</th></tr></thead><tbody>${Object.entries(p.entities).map(([k, v]) => `<tr><td class="bold">${esc(k)}</td><td class="small">${esc((v.synonyms || []).join(', '))}</td><td class="muted">${esc(v.description || '')}</td></tr>`).join('')}</tbody></table>`,
      models: p.models.map(m => `<div class="card"><h3>${esc(m.name)} <small>${m.entities.length} entities</small></h3><div class="pad small">${esc(m.description)}<br>${m.entities.map(e => `<span class="pill ${e.type === 'fact' ? 'in_review' : 'locked'}">${esc(e.name)}</span>`).join(' ')}</div></div>`).join('') || '<p class="muted">No models.</p>',
      patterns: p.patterns.map(x => `<div class="card"><h3>${esc(x.name)} <small>applies to ${esc(x.applies_to)}</small></h3><div class="pad small">${esc(x.description)}<br>Adds: ${x.adds_columns.map(c => `<span class="mono">${esc(c.name)}</span>`).join(', ')}</div></div>`).join('') || '<p class="muted">No patterns.</p>',
      class: `<table class="tbl"><thead><tr><th>Pattern (regex on column name)</th><th>Class</th><th>Reason</th></tr></thead><tbody>${p.classification_rules.map(r => `<tr><td class="mono small">${esc(r.pattern)}</td><td><span class="cls ${esc(r.cls)}">${esc(r.cls)}</span></td><td class="muted">${esc(r.reason || '')}</td></tr>`).join('')}</tbody></table>`,
      naming: `<pre class="code">${esc(JSON.stringify({ naming: p.naming, contract_defaults: p.contract_defaults }, null, 2))}</pre>` }[t];
  };
  draw();
  $$('#tt span').forEach(s => s.onclick = () => { ctx._tt = s.dataset.t; draw(); });
  $$('.tree .t2').forEach(e => e.onclick = () => { sel = e.dataset.p; ctx.reload(); });
  $('#bHelp').onclick = () => ctx.go('#/help/templates');
  if ($('#bRel')) $('#bRel').onclick = async () => { const r = await act(() => api('/templates/reload', { method: 'POST' })); if (r) { toast(`Reloaded ${r.length} pack(s). Valid: ${r.filter(x => x.valid).length}`); ctx.reload(); } };
}
