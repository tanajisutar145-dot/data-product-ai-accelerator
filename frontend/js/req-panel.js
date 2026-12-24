// A slim strip on every stage after Intake and on the Overview: what the input documents say (AI summary) and a button that opens them all.
import { api, esc, $, ago } from './lib.js';
import { openDocs } from './docs-dialog.js';

export async function mountReqPanel(el, pid) {
  if (!el) return;
  let r;
  try { r = await api(`/products/${pid}/requirement`); } catch (e) { el.innerHTML = ''; return; }
  if (!r.has_doc) {
    el.innerHTML = `<div class="card reqp" style="margin-bottom:12px"><div class="pad row"><span class="muted">No input documents yet.</span><span class="sp"></span><a class="btn sm" href="#/products/${pid}/intake">Add them in Intake</a></div></div>`;
    return;
  }
  const s = r.summary;
  el.innerHTML = `<div class="card reqp" style="margin-bottom:12px"><div class="pad row" style="gap:12px;align-items:flex-start">
    <span style="font-size:18px">&#128196;</span>
    <div style="flex:1;min-width:0"><b>Input documents: ${esc(r.name)}</b> <span class="muted small">v${r.version} &middot; ${esc(r.state)} &middot; ${ago(r.uploaded_at)}</span>
      <div class="small" style="margin-top:3px;line-height:1.5;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden" title="${esc(s.text)}">${esc(s.text)}</div></div>
    <button class="btn sm" id="rqOpenDocs">View input documents</button></div></div>`;
  $('#rqOpenDocs', el).onclick = () => openDocs({ pid, editable: false });
}
