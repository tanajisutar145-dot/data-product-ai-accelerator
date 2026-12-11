import { S, api, esc, $, $$, act, toast, modal, confirmBox, pill, roleIs, ago } from '../lib.js';

let tab = 'users';
export default async function render(ctx) {
  if (!roleIs('admin')) { ctx.main.innerHTML = '<div class="crumb" id="crumb"></div><div class="empty"><h3>Admin only</h3><p>Ask an Admin for access.</p></div>'; ctx.crumb([{ label: 'Admin' }]); return; }
  const [users, conns, settings] = await Promise.all([api('/users'), api('/connections'), api('/settings')]);
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Admin</h1><span class="sp"></span><button class="btn" id="bHelp">? About this page</button></div>
  <div class="card"><div class="tabs">${[['users', 'Users and roles'], ['conns', 'Connections'], ['settings', 'Settings and AI']].map(([i, l]) => `<span data-t="${i}" class="${tab === i ? 'on' : ''}">${l}</span>`).join('')}</div><div class="pad" id="ab"></div></div>`;
  ctx.crumb([{ label: 'Admin' }]);
  $('#bHelp').onclick = () => ctx.go('#/help/admin');
  const draw = () => {
    $$('.tabs span').forEach(s => s.classList.toggle('on', s.dataset.t === tab));
    const b = $('#ab');
    if (tab === 'users') {
      b.innerHTML = `<div class="row" style="margin-bottom:8px"><span class="muted small">Roles: admin (everything), architect (edit), reviewer (comment, answer assigned questions), approver (approve, lock, enable environments).</span><span class="sp"></span><button class="btn p" id="uAdd">Add user</button></div>
      <table class="tbl"><thead><tr><th>Username</th><th>Name</th><th>Role</th><th>Active</th><th></th></tr></thead><tbody>${users.map(u => `<tr><td class="bold">${esc(u.username)}</td><td>${esc(u.display_name)}</td><td>${pill('neutral', u.role)}</td><td>${u.active ? pill('ok', 'active') : pill('neutral', 'disabled')}</td><td><button class="btn sm" data-u="${u.id}">Edit</button></td></tr>`).join('')}</tbody></table>`;
      const form = u => `<label class="f"><span>Username</span><input id="fu" value="${esc(u.username || '')}" ${u.id ? 'disabled' : ''}></label><label class="f"><span>Display name</span><input id="fd" value="${esc(u.display_name || '')}"></label><label class="f"><span>Role</span><select id="fr">${['admin', 'architect', 'reviewer', 'approver'].map(r => `<option ${r === u.role ? 'selected' : ''}>${r}</option>`).join('')}</select></label><label class="f"><span>Password ${u.id ? '(leave empty to keep)' : ''}</span><input id="fp" type="password" autocomplete="new-password"></label>${u.id ? `<label class="f"><span><input type="checkbox" id="fa" ${u.active ? 'checked' : ''}> Active</span></label>` : ''}`;
      const save = async u => { const r = await modal({ title: u.id ? 'Edit user' : 'Add user', body: form(u), buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ username: $('#fu', o).value.trim(), display_name: $('#fd', o).value.trim(), role: $('#fr', o).value, password: $('#fp', o).value, active: $('#fa', o) ? $('#fa', o).checked : true }) }] }); if (!r) return; if (await act(() => u.id ? api('/users/' + u.id, { method: 'PUT', body: r }) : api('/users', { method: 'POST', body: r }), 'Saved')) ctx.reload(); };
      $('#uAdd').onclick = () => save({});
      $$('[data-u]').forEach(x => x.onclick = () => save(users.find(u => u.id === +x.dataset.u)));
    } else if (tab === 'conns') {
      b.innerHTML = `<div class="row" style="margin-bottom:8px"><span class="muted small">Source connections are read-only. Credentials are never shown again after saving.</span><span class="sp"></span><button class="btn p" id="cAdd">Add connection</button></div>
      <table class="tbl"><thead><tr><th>Name</th><th>Kind</th><th>Role</th><th>Location</th><th></th></tr></thead><tbody>${conns.map(c => `<tr><td class="bold">${esc(c.name)}</td><td>${esc(c.kind)}</td><td>${pill(c.role === 'source' ? 'create' : 'extend', c.role)}</td><td class="mono small">${esc(c.config.path || c.config.host || '')}</td><td class="nowrap"><button class="btn sm" data-t="${c.id}">Test</button> <button class="btn sm ghost" data-d="${c.id}">Delete</button></td></tr>`).join('')}</tbody></table>`;
      $('#cAdd').onclick = async () => { const r = await modal({ title: 'Add connection', body: `<label class="f"><span>Name</span><input id="cn"></label><label class="f"><span>Kind</span><select id="ck"><option>sqlite</option><option>csv</option></select></label><label class="f"><span>Role</span><select id="cr"><option>source</option><option>target</option></select></label><label class="f"><span>File or folder path</span><input id="cp"></label><p class="muted small">Other platforms (Databricks, Snowflake, Postgres) need their connector installed. They are not part of this build.</p>`, buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ name: $('#cn', o).value.trim(), kind: $('#ck', o).value, role: $('#cr', o).value, config: { path: $('#cp', o).value.trim() } }) }] }); if (r && await act(() => api('/connections', { method: 'POST', body: r }), 'Connection added')) ctx.reload(); };
      $$('[data-t]').forEach(x => x.onclick = async () => { const r = await act(() => api(`/connections/${x.dataset.t}/test`, { method: 'POST' })); if (r) toast(r.ok ? `Connected. ${r.detail || ''}` : 'Failed: ' + r.detail, r.ok ? '' : 'err'); });
      $$('[data-d]').forEach(x => x.onclick = async () => { if (await confirmBox('Delete connection?', 'Existing profiles keep their data.', 'Delete', true) && await act(() => api('/connections/' + x.dataset.d, { method: 'DELETE' }), 'Deleted')) ctx.reload(); });
    } else {
      const ai = S.me.ai;
      b.innerHTML = `<div class="banner info">AI mode: <b>${esc(ai.mode)}</b>. ${ai.mode === 'offline' ? 'The offline mode uses rules and heuristics only and sends nothing anywhere.' : 'Only metadata is sent unless you enable sample values below.'}</div>
      <div style="max-width:560px">${[['reuse_threshold', 'Reuse threshold (score at or above = reuse)'], ['extend_threshold', 'Extend threshold (at or above = extend, else create)'], ['sample_rows', 'Sample rows read when profiling']].map(([k, l]) => `<label class="f"><span>${l}</span><input data-s="${k}" type="number" value="${esc(settings[k])}"></label>`).join('')}
      <label class="f"><span>AI provider (offline, claude, azure, ollama)</span><select data-s="ai_provider">${['offline', 'claude', 'azure', 'ollama'].map(o => `<option ${settings.ai_provider === o ? 'selected' : ''}>${o}</option>`).join('')}</select></label>
      <label class="f"><span><input type="checkbox" data-s="ai_send_samples" ${settings.ai_send_samples ? 'checked' : ''}> Allow sending sample values to the AI (off by default; metadata only)</span></label><button class="btn p" id="sSave">Save settings</button></div>`;
      $('#sSave').onclick = async () => { const o = {}; $$('[data-s]').forEach(i => { o[i.dataset.s] = i.type === 'checkbox' ? i.checked : i.type === 'number' ? +i.value : i.value; }); if (await act(() => api('/settings', { method: 'PUT', body: o }), 'Settings saved')) ctx.reload(); };
    }
    $$('.tabs span').forEach(s => s.onclick = () => { tab = s.dataset.t; draw(); });
  };
  draw();
}
