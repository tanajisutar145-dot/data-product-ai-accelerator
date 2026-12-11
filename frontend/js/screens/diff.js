import { api, esc, $, $$, pill, stateChip } from '../lib.js';

export default async function render(ctx) {
  const pid = +ctx.params[0], stage = ctx.query.stage || 'model';
  const [p, vs] = await Promise.all([api('/products/' + pid), api(`/products/${pid}/stage/${stage}`)]);
  const versions = vs.versions;
  const from = ctx.query.from, to = ctx.query.to;
  let d = null, err = '';
  try { d = await api(`/products/${pid}/diff?stage=${stage}${from ? '&from_version=' + from : ''}${to ? '&to_version=' + to : ''}`); } catch (e) { err = e.message; }
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Compare versions</h1><span class="muted">${esc(p.name)} / ${esc(stage)}</span><span class="sp"></span><a class="btn" href="#/products/${pid}/${stage}">Back to stage</a></div>
  <div class="card"><div class="tools"><label class="small">From <select id="df">${versions.map(v => `<option value="${v.version}" ${d && d.from === v.version ? 'selected' : ''}>v${v.version} (${v.state})</option>`).join('')}</select></label><label class="small">To <select id="dt">${versions.map(v => `<option value="${v.version}" ${d && d.to === v.version ? 'selected' : ''}>v${v.version} (${v.state})</option>`).join('')}</select></label><button class="btn" id="dgo">Compare</button><span class="sp"></span>${d ? `<span class="muted small">${d.kind === 'structural' ? `${d.summary.added} added, ${d.summary.changed} changed, ${d.summary.removed} removed` : `${d.summary.added} line(s) added, ${d.summary.removed} removed`}</span>` : ''}</div>
  <div style="padding:12px">${err ? `<div class="banner info">${esc(err)}</div>` : d.kind === 'structural' ? (d.items.length ? `<div class="diffbox">${d.items.map(i => `<span class="${i.kind === 'removed' ? 'diff-del' : i.kind === 'added' ? 'diff-add' : 'diff-h'}">${esc(i.text)}</span>`).join('')}</div>` : '<div class="empty">No differences between these versions.</div>') : (d.lines.length ? `<pre class="code">${d.lines.map(l => `<span class="${l.startsWith('+') ? 'diff-add' : l.startsWith('-') ? 'diff-del' : l.startsWith('@@') ? 'diff-h' : ''}">${esc(l)}</span>`).join('')}</pre>` : '<div class="empty">No differences between these versions.</div>')}</div></div>`;
  ctx.crumb([{ label: 'Products', href: '#/' }, { label: p.name, href: '#/products/' + pid }, { label: 'Diff: ' + stage }]);
  $('#dgo').onclick = () => ctx.go(`#/products/${pid}/diff?stage=${stage}&from=${$('#df').value}&to=${$('#dt').value}`);
}
