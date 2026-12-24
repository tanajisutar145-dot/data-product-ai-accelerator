// Intake > Input documents, laid out like a file manager: filter, upload, sortable columns, row actions and a totals line.
import { api, esc, $, $$, act, toast, confirmBox, when, download } from './lib.js';
import { openDocs, addDocument, pasteDocument } from './docs-dialog.js';

const TYPE = { requirement: 'Requirement', dictionary: 'Data dictionary', sample: 'Sample data or report', policy: 'Policy or compliance', other: 'Other' };
let picked = new Set(), filter = '', sort = { key: 'added_at', dir: -1 };

const ext = n => (/\.([a-z0-9]{1,5})$/i.exec(n) || [, 'txt'])[1].toLowerCase();
const size = b => (b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(2)} KB` : `${(b / 1048576).toFixed(2)} MB`);

// o: { pid, editable, documents, summary, reload, rescan }
export function drawDocsTable(o) {
  const { pid, editable } = o, all = o.documents, st = { pid, editable, reload: o.reload };
  picked = new Set([...picked].filter(id => all.some(x => x.id === id)));

  $('#docsActions').innerHTML = `<input id="fmFilter" class="fm-filter" placeholder="Filter" value="${esc(filter)}" aria-label="Filter documents">`
    + (editable ? '<button class="btn sm p" id="fmUpload">&#8613; Upload</button><button class="btn sm" id="fmPaste">+ Paste text</button><button class="btn sm" id="fmScan" title="Read all documents again and refresh the sections and questions. Your own edits are kept.">&#8635; Rescan</button>' : '');
  $('#docsBody').innerHTML = '<div id="fmHost"></div>' + (o.summary ? `<div class="fm-sum"><b>AI summary</b> ${esc(o.summary)}</div>` : '');

  const remove = async ids => {
    const names = ids.map(id => esc(all.find(x => x.id === id).name)).join(', ');
    if (!(await confirmBox(ids.length > 1 ? `Delete ${ids.length} documents?` : 'Delete this document?', `Remove <b>${names}</b>? The specification is re-read from the remaining documents. Your own edits are kept.`, 'Delete', true))) return;
    for (const id of ids) if (!(await act(() => api(`/products/${pid}/documents/${id}`, { method: 'DELETE' }), 'Document removed'))) break;
    picked = new Set(); o.reload();
  };
  const get = d => act(() => download(`/products/${pid}/documents/${d.id}/file`, d.name));

  const draw = () => {
    const q = filter.toLowerCase();
    const val = d => (sort.key === 'name' ? d.name.toLowerCase() : sort.key === 'size' ? d.size || 0 : d.added_at || '');
    const rows = all.filter(d => !q || `${d.name} ${TYPE[d.type] || d.type} ${d.added_by || ''}`.toLowerCase().includes(q))
      .sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * sort.dir);
    const th = (k, l) => `<th class="srt" data-sort="${k}">${l}<span>${sort.key === k ? (sort.dir > 0 ? '&#9650;' : '&#9660;') : '&#8693;'}</span></th>`;
    const can = editable && all.length > 1;
    $('#fmHost').innerHTML = `${picked.size ? `<div class="fm-sel"><span>${picked.size} selected</span><button class="btn sm" id="fmDlSel">Download</button>${can ? `<button class="btn sm d" id="fmDelSel" ${picked.size >= all.length ? 'disabled title="At least one document must stay"' : ''}>Delete</button>` : ''}</div>` : ''}
    <div class="fm-wrap"><table class="fm-tbl"><thead><tr><th class="ck"><input type="checkbox" id="fmAll" ${rows.length && rows.every(d => picked.has(d.id)) ? 'checked' : ''} aria-label="Select all"></th>${th('name', 'Name')}${th('size', 'Size')}${th('added_at', 'Modified')}<th>Type</th><th>Owner</th><th>Actions</th></tr></thead>
    <tbody>${rows.map(d => `<tr class="${picked.has(d.id) ? 'on' : ''}"><td class="ck"><input type="checkbox" data-pick="${esc(d.id)}" ${picked.has(d.id) ? 'checked' : ''} aria-label="Select ${esc(d.name)}"></td>
      <td><span class="fm-ic ${esc(ext(d.name))}">${esc(ext(d.name).slice(0, 4))}</span><a class="fm-name" data-view="${esc(d.id)}">${esc(d.name)}</a></td>
      <td class="nowrap">${size(d.size || 0)}</td><td class="nowrap">${d.added_at ? when(d.added_at) : '-'}</td><td>${esc(TYPE[d.type] || d.type)}</td><td>${esc(d.added_by || '-')}</td>
      <td class="nowrap"><button class="fm-btn" data-view="${esc(d.id)}" title="View">&#128065;</button><button class="fm-btn" data-copy="${esc(d.id)}" title="Copy text">&#10697;</button>${d.has_file ? `<button class="fm-btn" data-dl="${esc(d.id)}" title="Download">&#8615;</button>` : ''}${can ? `<button class="fm-btn del" data-del="${esc(d.id)}" title="Delete">&#128465;</button>` : ''}</td></tr>`).join('')
      || `<tr><td colspan="7" class="muted">${all.length ? 'No document matches the filter.' : 'No documents yet. Upload one or paste text.'}</td></tr>`}</tbody></table></div>
    <div class="fm-foot">Full size: <b>${size(all.reduce((a, d) => a + (d.size || 0), 0))}</b> Files: <b>${all.length}</b></div>`;

    $$('[data-sort]').forEach(e => e.onclick = () => { sort = { key: e.dataset.sort, dir: sort.key === e.dataset.sort ? -sort.dir : 1 }; draw(); });
    $$('[data-pick]').forEach(e => e.onchange = () => { e.checked ? picked.add(e.dataset.pick) : picked.delete(e.dataset.pick); draw(); });
    $('#fmAll').onchange = e => { rows.forEach(d => (e.target.checked ? picked.add(d.id) : picked.delete(d.id))); draw(); };
    $$('#fmHost [data-view]').forEach(e => e.onclick = () => openDocs(st, 'doc:' + e.dataset.view));
    $$('[data-copy]').forEach(e => e.onclick = async () => { await navigator.clipboard.writeText(all.find(d => d.id === e.dataset.copy).paragraphs.map(p => p.text).join('\n\n')); toast('Copied'); });
    $$('#fmHost [data-dl]').forEach(e => e.onclick = () => get(all.find(d => d.id === e.dataset.dl)));
    $$('[data-del]').forEach(e => e.onclick = () => remove([e.dataset.del]));
    if ($('#fmDlSel')) $('#fmDlSel').onclick = async () => { for (const d of all.filter(x => picked.has(x.id) && x.has_file)) await get(d); };
    if ($('#fmDelSel')) $('#fmDelSel').onclick = () => remove([...picked]);
  };

  $('#fmFilter').oninput = e => { filter = e.target.value; draw(); };
  if ($('#fmUpload')) $('#fmUpload').onclick = async () => { if (await addDocument(pid)) o.reload(); };
  if ($('#fmPaste')) $('#fmPaste').onclick = async () => { if (await pasteDocument(pid)) o.reload(); };
  if ($('#fmScan')) $('#fmScan').onclick = () => o.rescan();
  draw();
}
