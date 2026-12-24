// Input documents of a product: list, read, search, add (upload or paste), remove, download. One popup, used from every stage.
import { api, esc, $, $$, act, toast, modal, confirmBox, ask, ago, download, working, S } from './lib.js';

const TYPE = { requirement: 'Requirement', dictionary: 'Data dictionary', sample: 'Sample data or report', policy: 'Policy or compliance', other: 'Other' };
const flat = v => (v && typeof v === 'object' ? Object.values(v).flat() : [v]);

// what was parsed out of the documents, in the order a reader expects it
const FIELDS = [['objective', 'Business objective'], ['purpose', 'Purpose'], ['stories', 'User stories'], ['entities', 'Entities'], ['kpis', 'KPIs'], ['grain', 'Grain'],
  ['consumers', 'Consumers'], ['latency', 'Latency'], ['retention', 'Retention'], ['sensitivity', 'Sensitivity'], ['nfr', 'Non-functional requirements'], ['acceptance', 'Acceptance criteria'], ['assumptions', 'Assumptions']];
const item = x => (typeof x !== 'object' || !x ? String(x) : x.goal ? `${x.role ? `As a ${x.role}: ` : ''}${x.goal}` : x.name ? `${x.name}${x.definition ? `: ${x.definition}` : ''}` : Object.values(x).filter(v => typeof v === 'string').join(' - '));
const shown = v => {
  const list = Array.isArray(v) ? v.map(item) : v && typeof v === 'object' ? Object.entries(v).filter(([, t]) => t).map(([k, t]) => `${k}: ${item(t)}`) : null;
  if (list) return list.length ? `<ul style="margin:2px 0 0;padding-left:18px">${list.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '';
  return v ? `<div style="white-space:pre-wrap">${esc(v)}</div>` : '';
};

// the file as it was submitted: PDF in a frame, Word and text as converted by the server
const originals = new Map();
async function original(pid, d) {
  if (!originals.has(d.id)) {
    if (/\.pdf$/i.test(d.name)) {
      const blob = await (await api(`/products/${pid}/documents/${d.id}/file`, { raw: true })).blob();
      originals.set(d.id, { url: URL.createObjectURL(blob) });
    } else originals.set(d.id, await api(`/products/${pid}/documents/${d.id}/preview`));
  }
  return originals.get(d.id);
}

// st needs { pid, editable, reload }. focusId is a paragraph id such as p2 or d2-p5; the popup opens on it.
export async function openDocs(st, focusId) {
  let data = await api(`/products/${st.pid}/documents`);
  let sel = null, q = '', onlyCited = false, changed = false, view = focusId && !focusId.startsWith('doc:') ? 'text' : 'file';
  originals.clear();
  const full = (d, k, p) => (k === 0 ? p.id : `${d.id}-${p.id}`);
  const cited = () => new Set(Object.values(data.cites || {}).flatMap(flat).filter(Boolean));
  if (focusId) { const k = data.documents.findIndex((d, i) => d.paragraphs.some(p => full(d, i, p) === focusId)); if (k >= 0) sel = data.documents[k].id; }
  if (focusId && focusId.startsWith('doc:')) { sel = focusId.slice(4); focusId = null; }
  sel = sel || data.documents[0]?.id;

  await modal({ title: 'Input documents', xl: true, buttons: [{ label: 'Close', value: true }], body: '<div id="idRoot"></div>',
    onMount: ov => {
      const root = $('#idRoot', ov);
      const reqs = (d, k) => {
        const spec = data.spec || {}, mine = new Set((d ? d.paragraphs : []).map(p => full(d, k, p)));
        const rows = FIELDS.map(([f, label]) => {
          const body = shown(spec[f]);
          if (!body) return '';
          const from = [...new Set(flat((data.cites || {})[f]).filter(id => mine.has(id)))];
          return `<div class="id-f"><span class="muted small">${label}</span> ${from.slice(0, 4).map(id => `<a class="pill ok" data-go="${esc(id)}" title="Show in the parsed text">${esc(id)}</a>`).join(' ')}${body}</div>`;
        }).join('');
        return rows || '<div class="muted small">Nothing parsed yet.</div>';
      };
      const showFile = async d => {
        const box = $('#idFile', root), text = $('#idDoc', root);
        const on = !!(d && d.has_file && view === 'file');
        box.hidden = !on; text.hidden = on;
        if (!on) return;
        box.innerHTML = '<span class="muted">Opening the document...</span>';
        const o = await act(() => original(st.pid, d));
        if (!box.isConnected || d.id !== sel) return;
        box.innerHTML = !o ? '<span class="muted">The original could not be opened. Use Parsed text.</span>' : o.url ? `<iframe src="${o.url}" title="${esc(d.name)}"></iframe>` : o.html;
      };
      const draw = () => {
        const k = Math.max(0, data.documents.findIndex(d => d.id === sel)), d = data.documents[k];
        const used = cited();
        const paras = d ? d.paragraphs.filter(p => (!q || p.text.toLowerCase().includes(q.toLowerCase())) && (!onlyCited || used.has(full(d, k, p)))) : [];
        root.innerHTML = `<div class="fd" style="height:66vh"><div class="fd-list" style="display:flex;flex-direction:column">
            <div style="flex:1;overflow:auto">${data.documents.map(x => `<div class="fd-item ${x.id === sel ? 'on' : ''}" data-d="${x.id}"><span>${esc(x.name)}</span><small>${esc(TYPE[x.type] || x.type)} &middot; ${x.paragraphs.length} paragraphs${x.added_at ? ' &middot; ' + ago(x.added_at) : ''}</small></div>`).join('')}</div>
            ${st.editable ? '<div style="padding:8px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:6px"><button class="btn sm p" id="idAdd">Add document</button>' + (S.me.session ? '' : '<button class="btn sm" id="idPaste">Paste text</button>') + '</div>' : ''}</div>
          <div class="fd-main"><div class="row wrap" style="margin-bottom:6px"><b>${esc(d ? d.name : '')}</b>${d ? `<span class="pill neutral">${esc(TYPE[d.type] || d.type)}</span>` : ''}<span class="sp"></span>
            ${d && d.has_file ? `<div class="vmode seg" id="idView"><span data-v="file" class="${view === 'file' ? 'on' : ''}">Original</span><span data-v="text" class="${view === 'text' ? 'on' : ''}">Parsed text</span></div>` : ''}
            <span id="idFind" ${d && d.has_file && view === 'file' ? 'hidden' : ''}><input id="idQ" placeholder="Search" value="${esc(q)}" style="width:150px"> <label class="small"><input type="checkbox" id="idCited" ${onlyCited ? 'checked' : ''}> used by the AI only</label></span>
            ${d && d.has_file ? '<button class="btn sm" id="idDl">Download original</button>' : ''}<button class="btn sm" id="idCopy">Copy text</button>${st.editable && data.documents.length > 1 ? '<button class="btn sm ghost" id="idDel">Remove</button>' : ''}</div>
            <div class="id-split ${d && d.has_file && view === 'file' ? 'one' : ''}"><div class="id-left"><div class="doc" id="idFile" hidden></div><div class="doc" id="idDoc" style="flex:1;overflow:auto;border:1px solid var(--border);border-radius:8px;padding:8px 12px">${paras.map(p => `<p id="dp-${esc(full(d, k, p))}" class="${used.has(full(d, k, p)) ? 'cited' : ''}"><span class="muted small">${esc(full(d, k, p))}</span><br>${esc(p.text).replace(/\n/g, '<br>')}</p>`).join('') || '<div class="muted">Nothing matches.</div>'}</div></div></div>${d && d.has_file && view === 'file' ? '' : `<aside class="id-req"><b>Parsed requirements</b>${reqs(d, k)}</aside>`}</div></div></div>`;
        sel = d ? d.id : sel;
        showFile(d);
        $$('#idView [data-v]', root).forEach(e => e.onclick = () => { view = e.dataset.v; draw(); });
        $$('[data-go]', root).forEach(e => e.onclick = () => { view = 'text'; q = ''; onlyCited = false; focusId = e.dataset.go; draw(); });
        $$('[data-d]', root).forEach(e => e.onclick = () => { sel = e.dataset.d; draw(); });
        $('#idQ', root).oninput = e => { q = e.target.value; const pos = e.target.selectionStart; draw(); const i = $('#idQ', root); i.focus(); i.setSelectionRange(pos, pos); };
        $('#idCited', root).onchange = e => { onlyCited = e.target.checked; draw(); };
        $('#idCopy', root).onclick = async () => { await navigator.clipboard.writeText(d.paragraphs.map(p => p.text).join('\n\n')); toast('Copied'); };
        if ($('#idDl', root)) $('#idDl', root).onclick = () => act(() => download(`/products/${st.pid}/documents/${d.id}/file`, d.name));
        if ($('#idDel', root)) $('#idDel', root).onclick = async () => {
          if (!(await confirmBox('Remove this document?', `Remove <b>${esc(d.name)}</b>? The product is re-read from the remaining documents. Your own edits are kept.`, 'Remove', true))) return;
          const r = await act(() => api(`/products/${st.pid}/documents/${d.id}`, { method: 'DELETE' }), 'Document removed');
          if (r) { data = r; changed = true; sel = data.documents[0].id; draw(); }
        };
        const took = res => { if (res) { data = res; changed = true; sel = data.documents[data.documents.length - 1].id; draw(); } };
        if ($('#idAdd', root)) $('#idAdd', root).onclick = async () => took(await addDocument(st.pid));
        if ($('#idPaste', root)) $('#idPaste', root).onclick = async () => took(await pasteDocument(st.pid));
        if (focusId) { const el = document.getElementById('dp-' + focusId); if (el) { el.classList.add('hl'); el.scrollIntoView({ block: 'center' }); } focusId = null; }
      };
      draw();
    } });
  originals.forEach(o => o.url && URL.revokeObjectURL(o.url));
  if (changed && st.reload) st.reload();
}

const typeSel = () => `<label class="f"><span>What kind of document is it?</span><select id="dtype">${Object.entries(TYPE).map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select></label>`;

// Both return the new document list, or null when cancelled or refused.
export async function addDocument(pid) {
  const r = await modal({ title: 'Add an input document', body: `${typeSel()}<label class="f"><span>File (.docx, .pdf, .txt, .md; up to 10 MB)</span><input type="file" id="dfile" accept=".docx,.pdf,.txt,.md"></label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, collect: o => ($('#dfile', o).files[0] ? { f: $('#dfile', o).files[0], t: $('#dtype', o).value } : undefined) }] });
  if (!r) return null;
  const fd = new FormData(); fd.append('file', r.f); fd.append('doc_type', r.t);
  return (await working('Read the document', 'intake', () => act(() => api(`/products/${pid}/documents`, { method: 'POST', form: fd }), 'Document added and read'))) || null;
}

export async function pasteDocument(pid) {
  const r = await modal({ title: 'Paste a document', wide: true, body: `${typeSel()}<label class="f"><span>Name</span><input id="dname" value="Requirement brief"></label><label class="f"><span>Text</span><textarea id="dtext" rows="14"></textarea></label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, collect: o => ($('#dtext', o).value.trim() ? { name: $('#dname', o).value.trim() || 'pasted.txt', text: $('#dtext', o).value, doc_type: $('#dtype', o).value } : undefined) }] });
  if (!r) return null;
  return (await working('Read the document', 'intake', () => act(() => api(`/products/${pid}/documents/text`, { method: 'POST', body: r }), 'Document added and read'))) || null;
}
