import { api, esc, $, act, pill, download } from '../lib.js';
import { stepper, stepNav } from './stage.js';

export default async function render(ctx) {
  const pid = +ctx.params[0];
  const [p, items] = await Promise.all([api('/products/' + pid), api(`/products/${pid}/pack-preview`)]);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Engagement pack</h1><span class="muted">${esc(p.name)}</span><span class="sp"></span><button class="btn" id="pHelp">? About this page</button><button class="btn p" id="bBuild">Download engagement pack (zip)</button></div>${stepper(p, 'pack')}
  <div class="card"><h3>What goes in the pack</h3><table class="tbl"><thead><tr><th>Artifact</th><th>Included</th><th>Version</th><th>Files</th></tr></thead><tbody>${items.map(i => `<tr><td class="bold">${esc(i.title)}</td><td>${i.included ? pill('ok', 'Approved version') : pill('neutral', 'Not approved: excluded')}</td><td>${i.version ? 'v' + i.version : '-'}</td><td class="small muted">${{ intake: 'JSON', sources: 'JSON, YAML, Excel, profile', model: 'JSON, PlantUML, Mermaid, DBML, XMI, Excel, Word, model document, decision records', quality: 'JSON, quality rules (YAML)', contract: 'JSON, ODCS YAML, DCS YAML', build: 'JSON, the whole build stack: DDL and rollback, pipeline code, manifest, orchestration, quality checks, tests, run history', publish: 'JSON, listing, release notes, files for catalogs' }[i.stage]}</td></tr>`).join('')}<tr><td class="bold">Governance</td><td>${pill('ok', 'Always')}</td><td>-</td><td class="small muted">Question and answer log, approvals with content hashes, audit extract, release history</td></tr></tbody></table></div>
  <p class="muted small">Only approved or locked versions are included, so what you hand over is what was reviewed.</p>`;
  ctx.crumb([{ label: 'Products', href: '#/' }, { label: p.name, href: '#/products/' + pid }, { label: 'Engagement pack' }]);
  $('#bBuild').onclick = () => act(() => download(`/products/${pid}/engagement-pack`), 'Pack downloaded');
  $('#pHelp').onclick = () => ctx.go('#/help/pack');
}
