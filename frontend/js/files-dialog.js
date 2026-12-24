// Generated files of a stage: one table with the actions on each row. Viewing and editing happen in a popup.
import { api, esc, $, $$, act, toast, modal, confirmBox, when, working } from './lib.js';

const LANG = { yaml: 'YAML', sql: 'SQL', python: 'Python', json: 'JSON', markdown: 'Markdown', text: 'Text', plantuml: 'PlantUML', mermaid: 'Mermaid', dbml: 'DBML' };
const fsize = b => (b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(2)} KB` : `${(b / 1048576).toFixed(2)} MB`);
const save = (name, text) => {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
  a.download = name.split('/').pop(); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1500);
};

// A read only file tree with the selected file beside it, used by Publish's Release pack and by View structure.
// paths: [full path]; load(path) gives its text; opened(path of a folder) says whether it starts open; extra: more buttons for the header
export function treePanel(root, { title, base, paths, load, note = '', opened = null, extra = '', first = '' }) {
  const tree = paths.reduce((t, path) => { const parts = path.split('/'); let at = t; parts.forEach((p, i) => { if (i === parts.length - 1) at[p] = path; else at = (at[p] = at[p] || {}); }); return t; }, {});
  const isFile = v => typeof v === 'string', count = t => Object.values(t).reduce((n, v) => n + (isFile(v) ? 1 : count(v)), 0);
  const list = (t, depth, at) => Object.keys(t).sort((a, b) => (isFile(t[a]) - isFile(t[b])) || a.localeCompare(b)).map(k => {
    const v = t[k], pad = `margin-left:${depth ? 18 : 0}px`, dir = `${at}${k}/`;
    if (isFile(v)) return `<div class="mono small" data-file="${esc(v)}" style="margin-left:${depth ? 34 : 16}px;padding:2px 0"><a title="View this file">${esc(k)}</a></div>`;
    return `<details ${(opened ? opened(dir) : !depth) ? 'open' : ''} style="${pad}"><summary class="mono small" style="cursor:pointer;padding:2px 0">&#128193; ${esc(k)}/ <span class="muted">${count(v)}</span></summary>${list(v, depth + 1, dir)}</details>`;
  }).join('');
  root.innerHTML = `<div class="fm"><div class="fm-head"><h3>${esc(title)} <span>(${paths.length})</span></h3><span class="fm-path" title="Where these files go in the Git repository">&#8962; ${esc(base)}</span><span class="sp"></span>
    <input id="rtFind" class="fm-filter" placeholder="Filter" aria-label="Filter files"><button class="btn sm" id="rtAll">Expand all</button>${extra}</div>
    ${note ? `<div class="small muted" style="padding:6px 12px">${esc(note)}</div>` : ''}<div id="rtSplit"><div id="rtTree"></div><div id="rtView"><div class="rt-path mono small" id="rtPath"></div><pre class="mono small" id="rtText"></pre></div></div></div>`;
  let shown = paths.includes(first) ? first : paths.includes('README.md') ? 'README.md' : paths[0];
  const show = async path => {
    shown = path;
    $('#rtPath', root).textContent = path || '';
    $$('[data-file]', root).forEach(x => x.classList.toggle('on', x.dataset.file === path));
    const pre = $('#rtText', root), text = path ? await load(path) : 'Select a file to read it.';
    if (shown !== path) return;                          // another file was clicked while this one loaded
    pre.textContent = text ?? 'This file could not be read.';
    pre.scrollTop = 0;
  };
  const draw = q => {
    const box = $('#rtTree', root);
    box.innerHTML = list(tree, 0, '');
    if (q) {
      $$('[data-file]', box).forEach(x => { if (!x.dataset.file.toLowerCase().includes(q)) x.remove(); });
      $$('details', box).reverse().forEach(x => { if ($('[data-file]', x)) x.open = true; else x.remove(); });
    }
    $$('[data-file] a', box).forEach(a => a.onclick = () => show(a.parentElement.dataset.file));
    $$('[data-file]', box).forEach(x => x.classList.toggle('on', x.dataset.file === shown));
  };
  $('#rtFind', root).oninput = e => draw(e.target.value.trim().toLowerCase());
  $('#rtAll', root).onclick = () => { const all = $$('details', root), open = all.some(x => !x.open); all.forEach(x => { x.open = open; }); $('#rtAll', root).textContent = open ? 'Collapse all' : 'Expand all'; };
  draw('');
  show(shown);
}

export async function showStructure(st) {
  const d = await act(() => api(`/products/${st.pid}/structure`));
  if (!d) return;
  const byPath = Object.fromEntries(d.files.map(f => [f.path, f]));
  const paths = d.files.map(f => f.path);
  await modal({ title: 'Repository structure', xl: true, buttons: [{ label: 'Close', value: true }], body: '<div id="rsRoot" class="rs-root"></div>',
    onMount: o => {
      treePanel($('#rsRoot', o), { title: 'All phases', base: d.root, paths,
        opened: dir => d.files.some(f => f.stage === st.stage && f.path.startsWith(dir)),   // this phase's folders start open
        note: d.missing.length ? `Not generated yet: ${d.missing.join(', ')}.` : '', extra: '<button class="btn sm" id="rsCopy">Copy as text</button>',
        load: async path => { const f = byPath[path]; const r = await api(`/products/${st.pid}/stage/${f.stage}/file?name=${encodeURIComponent(f.name)}`).catch(() => null); return r?.text; } });
      $('#rsCopy', o).onclick = async () => { await navigator.clipboard.writeText([`${d.root}/`, ...paths.map(p => `  ${p}`)].join('\n')); toast('Copied'); };
    } });
}

// Used inline on the stage screen and in the dialog. Returns { dirty(), changed(), open(name) }.
export async function mountFiles(root, st, startName, height, filter = null, about = {}) {
  about = { 'input-documents-text.txt': 'Full text of your input documents, word for word', 'extracted-requirements.yaml': 'Requirements picked from that text; editable', 'source-tables-profile.yaml': 'Columns, sensitive data and relationships found in your sources', 'entity-table-mapping.yaml': 'Which source table feeds each entity', 'data-model.yaml': 'Entities, columns, keys and history rules; editable', 'data-model-diagram.puml': 'Entity diagram for PlantUML', 'data-model-diagram.mmd': 'The same diagram for Mermaid', 'data-model-schema.dbml': 'Table definitions for dbdiagram.io', 'data-model-decisions.md': 'Why the model was designed this way', 'data-quality-rules.yaml': 'The checks on each table, with severity and threshold; editable', 'data-contract-terms.yaml': 'Owner, freshness, access and usage terms; editable', 'data-contract-odcs.yaml': 'Full contract in Open Data Contract Standard', 'data-contract-dcs.yaml': 'Same contract in Data Contract Specification format', ...about };
  const base = `/products/${st.pid}/stage/${st.stage}`;
  let ver = st.a ? `version=${st.a.version}` : '', changed = false, query = '', sort = { key: '', dir: 1 };
  const picked = new Set(), keep = f => !filter || filter(f.name);
  let folder = '', groups = null;
  const load = async () => { const r = await api(`${base}/files${ver ? '?' + ver : ''}`); folder = r.folder || ''; groups = r.groups || null; return r.files.filter(keep); };
  let files = await load();
  if (!files.length) { root.innerHTML = '<div class="empty small">There are no files for this stage yet. Generate it first.</div>'; return { dirty: () => false, changed: () => false, open: () => {} }; }
  const canEdit = st.editable, inDialog = !!root.closest('.overlay');
  // Git sync sends the saved files of an approved stage; an older version on screen cannot be synced
  const approved = st.a && ['approved', 'locked'].includes(st.a.state) && !st.viewingOld;
  const syncOff = !st.editor ? 'Your role cannot push.' : !approved ? 'Approve this stage to sync its files to Git.' : '';

  root.innerHTML = `<div class="fm"><div class="fm-head"><h3>Generated files <span id="fdCount"></span></h3><span class="fm-path" title="Where these files go in the Git repository">&#8962; ${esc(folder || st.stage)}</span><button class="btn sm" id="fdTree" title="See the whole repository structure, read only">&#128193; View structure</button><span class="sp"></span>
    <input id="fdFilter" class="fm-filter" placeholder="Filter" aria-label="Filter files"><button class="btn sm" id="fdSync" ${syncOff ? `disabled title="${syncOff}"` : 'title="Send all files of this stage to Git"'}>&#8682; Sync to Git</button></div><div id="fdList"></div></div>`;

  const status = f => (f.kind === 'removed' ? 'deleted' : !f.editable ? 'read only' : f.edited ? 'edited by hand' : f.kind === 'content' ? 'editable' : 'generated');
  const can = {
    edit: f => canEdit && f.editable,
    // generated build code needs an editable build; any other file only leaves the list
    del: f => f.kind !== 'removed' && (st.stage === 'build' && f.kind === 'generated' ? canEdit : st.editor),
    regen: f => !f.hidden && canEdit && (f.kind === 'content' || (st.stage === 'build' && (f.kind === 'generated' || f.kind === 'removed'))),
  };
  const sync = async names => {
    const g = await act(() => api(`/products/${st.pid}/git`));
    if (!g) return;
    if (!g.ready) return toast('An Admin sets the repository and token under Admin, Git.', 'warn');
    const what = names.length === 1 ? `<b>${esc(names[0])}</b>` : names.length ? `${names.length} selected files` : 'All files of this stage';
    if (!(await confirmBox('Sync to Git?', `${what} will be sent to <b>${esc(g.repo)}</b>, on a sync branch with a pull request into ${esc(g.base)}.`, 'Sync'))) return;
    toast('Syncing...');
    const r = await act(() => api(`${base}/files/push`, { method: 'POST', body: { names } }));
    if (r) modal({ title: 'Synced to Git', body: `<p>${r.files} file(s) are on branch <b>${esc(r.branch)}</b>.</p><p><a href="${esc(r.url)}" target="_blank" rel="noopener">Open the pull request</a></p>`, buttons: [{ label: 'Close', value: true }] });
  };
  const textOf = async name => ((await act(() => api(`${base}/file?name=${encodeURIComponent(name)}${ver ? '&' + ver : ''}`))) || {}).text;
  const download = async names => { for (const n of names) { const t = await textOf(n); if (t !== undefined) save(n, t); } };

  // after a change the list shows the newest version; on a stage screen the whole screen is redrawn too
  const after = async () => {
    changed = true; ver = '';
    if (!inDialog) { st.reload(); return; }
    files = await load(); draw();
  };

  const remove = async names => {
    const list = names.length > 1 ? `${names.length} files` : `<b>${esc(names[0])}</b>`;
    const code = names.some(n => st.stage === 'build' && (files.find(f => f.name === n) || {}).kind === 'generated');
    const effect = code ? 'Generated code is also left out of the ZIP and Git sync, and stays deleted when you regenerate; press Regenerate on its row to bring it back.'
      : 'It only leaves this list: the stage and its exports do not change. Press Restore on its row to bring it back.';
    if (!(await confirmBox(names.length > 1 ? 'Delete these files?' : 'Delete this file?', `Delete ${list}? ${effect}`, 'Delete', true))) return;
    for (const n of names) if (!(await act(() => api(`${base}/file?name=${encodeURIComponent(n)}`, { method: 'DELETE' }), 'File deleted'))) break;
    picked.clear(); await after();
  };

  const regen = async f => {
    if (st.stage !== 'build') {
      if (!st.doGen) return toast('Use Regenerate at the top of the stage.');
      if (await confirmBox('Regenerate?', `${esc(f.name)} is the stage itself, so this regenerates the whole stage. Fields you changed by hand are kept where possible.`, 'Regenerate')) await st.doGen();
      return;
    }
    const text = f.kind === 'content' ? `The part of the build behind <b>${esc(f.name)}</b> is rebuilt from the model.` : `<b>${esc(f.name)}</b> is written again from the model and the settings.${f.edited ? ' Your hand edits to it are lost.' : ''}`;
    if (!(await confirmBox('Regenerate this file?', `${text} If this stage was approved, a new version starts.`, 'Regenerate'))) return;
    if (await working(`Regenerate ${f.name}`, st.stage, () => act(() => api(`${base}/file/regenerate`, { method: 'POST', body: { name: f.name, text: '' } }), 'File regenerated'))) await after();
  };

  // ---- the popup: view, and edit when the file and the stage allow it
  const openOne = async (name, edit = false) => {
    const f = await act(() => api(`${base}/file?name=${encodeURIComponent(name)}${ver ? '&' + ver : ''}`));
    if (!f) return;
    const meta = files.find(x => x.name === name) || {}, writable = canEdit && f.editable;
    let orig = f.text, saved = false, ov = null;
    const el = id => $('#' + id, ov);
    const why = !canEdit && f.editable ? ' Read only now: ' + (st.a && st.a.state === 'in_review' ? 'the stage is in review.' : 'you cannot edit this version.') : '';
    const issues = (r, label) => {
      const iss = r.issues || [];
      el('fdIssues').innerHTML = iss.length ? iss.map(i => `<div class="fd-iss ${i.level}" data-w="${esc(i.where)}"><b>${i.level === 'error' ? 'Error' : 'Warning'}</b> ${esc(i.where)}: ${esc(i.message)}</div>`).join('')
        : `<div class="fd-iss ok">${label || 'Valid.'} No problems found.</div>`;
      $$('.fd-iss[data-w]', ov).forEach(x => x.onclick = () => {
        const m = /line (\d+)/.exec(x.dataset.w); if (!m) return;
        const t = el('fdText'), lines = t.value.split('\n'), line = +m[1];
        const start = lines.slice(0, line - 1).join('\n').length + (line > 1 ? 1 : 0);
        t.focus(); t.setSelectionRange(start, start + (lines[line - 1] || '').length); t.scrollTop = Math.max(0, (line - 4) * 18);
      });
    };
    const check = async () => { const r = await act(() => api(`${base}/file/validate`, { method: 'POST', body: { name, text: el('fdText').value } })); if (r) issues(r); };
    await modal({
      title: name, xl: true, buttons: [{ label: 'Close', value: true }],
      body: `<div class="fd-main" style="height:66vh"><div class="row wrap" style="margin-bottom:6px"><span class="pill neutral">${esc(LANG[f.language] || f.language)}</span><span class="small muted">${esc((meta.note || '') + why)}</span><span class="sp"></span>
        ${f.editable ? '<button class="btn sm" id="fdVal">Validate</button>' : ''}${st.stage === 'model' && name === 'data-model.yaml' ? '<button class="btn sm" id="fdVis">Visualise</button>' : ''}<button class="btn sm" id="fdDl">Download</button><button class="btn sm" id="fdCopy">Copy</button>
        ${writable ? '<button class="btn sm ghost" id="fdRev">Undo changes</button><button class="btn sm p" id="fdSave">Save</button>' : ''}</div>
        <textarea id="fdText" class="fd-text" spellcheck="false" wrap="off" ${writable ? '' : 'readonly'}></textarea><div id="fdIssues" class="fd-issues"></div></div>`,
      beforeClose: async () => !writable || el('fdText').value === orig || confirmBox('Discard your changes?', `${esc(name)} has changes that are not saved.`, 'Discard', true),
      onMount: o => {
        ov = o; el('fdText').value = f.text;
        if (edit && writable) setTimeout(() => el('fdText').focus(), 0);
        el('fdDl').onclick = () => save(name, el('fdText').value);
        el('fdCopy').onclick = async () => { await navigator.clipboard.writeText(el('fdText').value); toast('Copied'); };
        if (el('fdVal')) el('fdVal').onclick = check;
        if (el('fdRev')) el('fdRev').onclick = () => { el('fdText').value = orig; el('fdIssues').innerHTML = ''; };
        if (el('fdSave')) el('fdSave').onclick = async () => {
          const text = el('fdText').value;
          if (!(await act(() => api(`${base}/file`, { method: 'PUT', body: { name, text } }), 'Saved'))) return check();
          orig = text; saved = true; ver = ''; issues({ issues: [] }, 'Saved.');
        };
        if (el('fdVis')) el('fdVis').onclick = async () => {
          const r = await act(() => api(`/products/${st.pid}/model/visualise`, { method: 'POST', body: { text: el('fdText').value } }));
          if (!r) return;
          issues(r, 'This YAML is a valid model.');
          if (r.ok) { const { showDiagram } = await import('./screens/stages/model.js'); showDiagram(r.model, 'Model drawn from the YAML in the editor (not saved)'); }
        };
      },
    });
    if (saved) await after();
  };

  // Build: design files, then the deployment package, then what is only shown here
  const grouped = rows => {
    if (!groups) return rows;
    const part = f => (f.repo === null ? 2 : f.repo && f.repo.startsWith('deploy/') ? 1 : 0);
    const heads = [['Design files', groups.design], ['Deployment package', groups.deploy], ['Not synced', 'for reading here: the package holds its own copy']];
    return heads.flatMap(([head, path], i) => { const mine = rows.filter(f => part(f) === i); return mine.length ? [{ head, path }, ...mine] : []; });
  };

  function draw() {
    const q = query.toLowerCase();
    const val = f => (sort.key === 'size' ? f.size || 0 : f.name.toLowerCase());
    const rows = files.filter(f => !q || `${f.name} ${LANG[f.language] || f.language} ${status(f)}`.toLowerCase().includes(q));
    if (sort.key) rows.sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * sort.dir);
    const th = (k, l) => `<th class="srt" data-sort="${k}">${l}<span>${sort.key === k ? (sort.dir > 0 ? '&#9650;' : '&#9660;') : '&#8693;'}</span></th>`;
    const made = st.a && st.a.created_at ? when(st.a.created_at) : '-';
    const btn = (attr, name, title, icon, cls = '') => `<button class="fm-btn ${cls}" data-${attr}="${esc(name)}" title="${title}">${icon}</button>`;
    const here = files.filter(f => f.kind !== 'removed'), pickDel = files.filter(f => picked.has(f.name) && can.del(f));
    $('#fdCount', root).textContent = here.length;
    $('#fdList', root).innerHTML = `${picked.size ? `<div class="fm-sel"><span>${picked.size} selected</span><button class="btn sm" id="fdDlSel">Download</button><button class="btn sm" id="fdSyncSel" ${syncOff ? `disabled title="${syncOff}"` : ''}>Sync to Git</button>${pickDel.length ? `<button class="btn sm d" id="fdDelSel">Delete ${pickDel.length}</button>` : ''}</div>` : ''}
      <div class="fm-wrap fm-scroll"><table class="fm-tbl"><thead><tr><th class="ck"><input type="checkbox" id="fdAll" ${rows.length && rows.every(f => picked.has(f.name)) ? 'checked' : ''} aria-label="Select all"></th>${th('name', 'Name')}${th('size', 'Size')}<th>Modified</th><th>Type</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>${grouped(rows).map(f => {
        if (f.head) return `<tr><td></td><td colspan="6" class="small" style="background:var(--hover)"><b>${f.head}</b> <span class="mono muted">${esc(f.path)}</span></td></tr>`;
        const x = (/\.([a-z0-9]+)$/i.exec(f.name) || [, 'txt'])[1].toLowerCase(), gone = f.kind === 'removed';
        return `<tr><td class="ck">${gone ? '' : `<input type="checkbox" data-pick="${esc(f.name)}" ${picked.has(f.name) ? 'checked' : ''} aria-label="Select ${esc(f.name)}">`}</td>
          <td><span class="fm-ic ${esc(x)}">${esc(x.slice(0, 4))}</span>${gone ? `<s class="mono muted">${esc(f.name)}</s>` : `<a class="fm-name mono" data-view="${esc(f.name)}">${esc(f.name)}</a>`}${about[f.name] ? `<div class="small muted">${esc(about[f.name])}</div>` : ''}</td>
          <td class="nowrap">${gone ? '-' : fsize(f.size || 0)}</td><td class="nowrap">${gone ? '-' : made}</td><td>${gone ? '-' : esc(LANG[f.language] || f.language)}</td><td class="nowrap">${status(f)}</td>
          <td class="nowrap">${gone ? '' : btn('view', f.name, 'View', '&#128065;')}${!gone && can.edit(f) ? btn('edit', f.name, 'Edit', '&#9998;') : ''}${can.regen(f) ? btn('regen', f.name, 'Regenerate', '&#8635;') : ''}${f.hidden && st.editor ? btn('restore', f.name, 'Restore', '&#8634;') : ''}${gone ? '' : btn('copy', f.name, 'Copy', '&#10697;') + btn('dl', f.name, 'Download', '&#8615;') + (syncOff || f.repo === null ? '' : btn('sync', f.name, 'Sync to Git', '&#8682;'))}${can.del(f) ? btn('del', f.name, 'Delete', '&#128465;', 'del') : ''}</td></tr>`;
      }).join('') || '<tr><td colspan="7" class="muted">No file matches the filter.</td></tr>'}</tbody></table></div>
      <div class="fm-foot">Full size: <b>${fsize(here.reduce((a, f) => a + (f.size || 0), 0))}</b> Files: <b>${here.length}</b></div>`;
    $$('[data-sort]', root).forEach(e => e.onclick = () => { sort = { key: e.dataset.sort, dir: sort.key === e.dataset.sort ? -sort.dir : 1 }; draw(); });
    $$('[data-view]', root).forEach(e => e.onclick = () => openOne(e.dataset.view));
    $$('[data-edit]', root).forEach(e => e.onclick = () => openOne(e.dataset.edit, true));
    $$('[data-regen]', root).forEach(e => e.onclick = () => regen(files.find(f => f.name === e.dataset.regen)));
    $$('[data-del]', root).forEach(e => e.onclick = () => remove([e.dataset.del]));
    $$('[data-restore]', root).forEach(e => e.onclick = async () => { if (await act(() => api(`${base}/file/restore`, { method: 'POST', body: { name: e.dataset.restore, text: '' } }), 'File restored')) await after(); });
    $$('[data-copy]', root).forEach(e => e.onclick = async () => { const t = await textOf(e.dataset.copy); if (t !== undefined) { await navigator.clipboard.writeText(t); toast('Copied'); } });
    $$('[data-dl]', root).forEach(e => e.onclick = () => download([e.dataset.dl]));
    $$('[data-sync]', root).forEach(e => e.onclick = () => sync([e.dataset.sync]));
    if ($('#fdSyncSel', root)) $('#fdSyncSel', root).onclick = () => sync([...picked]);
    $$('[data-pick]', root).forEach(e => e.onchange = () => { e.checked ? picked.add(e.dataset.pick) : picked.delete(e.dataset.pick); draw(); });
    $('#fdAll', root).onchange = e => { rows.filter(f => f.kind !== 'removed').forEach(f => (e.target.checked ? picked.add(f.name) : picked.delete(f.name))); draw(); };
    if ($('#fdDlSel', root)) $('#fdDlSel', root).onclick = () => download([...picked]);
    if ($('#fdDelSel', root)) $('#fdDelSel', root).onclick = () => remove(pickDel.map(f => f.name));
  }

  $('#fdSync', root).onclick = () => sync([]);
  $('#fdTree', root).onclick = () => showStructure(st);
  $('#fdFilter', root).oninput = e => { query = e.target.value; draw(); };
  draw();
  const open = name => { if (files.find(f => f.name === name && f.kind !== 'removed')) return openOne(name, true); };
  if (startName) open(startName);
  return { dirty: () => false, changed: () => changed, open };
}

export async function openFiles(st, startName) {
  // one named file opens on its own, without the list behind it
  if (startName) {
    const h = await mountFiles(document.createElement('div'), st);
    return h.open(startName) || toast('That file is not there. Generate the stage first.', 'warn');
  }
  let h = null;
  await modal({ title: `Files: ${st.stage}`, xl: true, body: '<div id="fdRoot"></div>', buttons: [{ label: 'Close', value: true }],
    onMount: async ov => { h = await mountFiles($('#fdRoot', ov), st, startName); } });
  if (h && h.changed()) st.reload();
}
