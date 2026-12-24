// Asset library: the shared things every data product draws on. One page, three tabs.
import { $, $$ } from '../lib.js';

const TABS = [['catalog', 'Asset catalog', () => import('./catalog.js')], ['templates', 'Templates', () => import('./templates.js')], ['domains', 'Domain packs', () => import('./domain-packs.js')]];

export default async function render(ctx) {
  const tab = /\/templates/.test(location.hash) ? 'templates' : /\/domains/.test(location.hash) ? 'domains' : 'catalog';
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="tabs" id="libtabs" style="margin-bottom:10px">${TABS.map(([k, l]) => `<span data-t="${k}" class="${tab === k ? 'on' : ''}">${l}</span>`).join('')}</div><div id="libBody"></div>`;
  ctx.crumb([{ label: 'Asset library' }, { label: TABS.find(t => t[0] === tab)[1] }]);
  $$('#libtabs span').forEach(s => s.onclick = () => ctx.go(s.dataset.t === 'catalog' ? '#/library' : `#/library/${s.dataset.t}`));
  const body = $('#libBody');
  const mod = await TABS.find(t => t[0] === tab)[2]();
  await mod.default({ ...ctx, main: body, crumb: () => {} });
  const dup = body.querySelector('.crumb');
  if (dup) dup.remove();
}
