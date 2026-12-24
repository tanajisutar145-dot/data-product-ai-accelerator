import { drawPlatforms, drawLlm } from '../admin-platforms.js';
import { drawGit } from '../admin-git.js';
import { S, api, esc, $, $$, act, toast, modal, confirmBox, pill, roleIs, ago } from '../lib.js';

let tab = 'users';
// the menu, grouped by what an admin comes to do
const MENU = [['People', [['users', 'Users and roles']]], ['Data', [['platforms', 'Platforms']]],
  ['Integrations', [['llm', 'AI and LLM keys'], ['git', 'Git']]], ['System', [['settings', 'Settings'], ['audit', 'Audit log']]]];
const ROLES = [['admin', 'Everything, including users and settings'], ['architect', 'Creates and edits products'], ['reviewer', 'Comments and answers assigned questions'], ['approver', 'Approves and locks stages']];
// what still needs setting up shows in the menu, without opening each page
const dot = (ok, why) => `<i class="adm-dot ${ok ? 'ok' : ''}" title="${why}"></i>`;
export default async function render(ctx) {
  const isAdmin = roleIs('admin');
  if (!isAdmin && !roleIs('approver')) { ctx.main.innerHTML = '<div class="crumb" id="crumb"></div><div class="empty"><h3>Admin only</h3><p>Ask an Admin for access.</p></div>'; ctx.crumb([{ label: 'Admin' }]); return; }
  if (/^#\/audit/.test(location.hash)) tab = 'audit';
  if (!isAdmin) tab = 'audit';                  // approvers see the audit log only
  const [users, settings] = isAdmin ? await Promise.all([api('/users'), api('/settings')]) : [[], {}];
  const git = isAdmin ? await api('/git').catch(() => null) : null;
  const gitOk = !!(git && git.repo && (git.has_token || git.env_token)), aiOk = !S.me.ai.mode.startsWith('offline');
  const mark = { llm: dot(aiOk, aiOk ? 'A provider is in use' : 'Offline: rules only'), git: dot(gitOk, gitOk ? 'Repository and token set' : 'Not set up') };
  const menu = isAdmin ? MENU : [['System', [['audit', 'Audit log']]]];
  ctx.main.innerHTML = `<div class="crumb" id="crumb"></div><div class="head"><h1>Admin</h1><span class="sp"></span><button class="btn" id="pHelp">? About this page</button></div>
  <div class="card adm"><nav class="adm-nav" aria-label="Admin pages">${menu.map(([g, items]) => `<small>${g}</small>${items.map(([i, l]) => `<button type="button" data-go="${i}"><span>${l}</span>${mark[i] || ''}</button>`).join('')}`).join('')}</nav><div class="pad" id="ab"></div></div>`;
  ctx.crumb([{ label: 'Admin' }]);
  $('#pHelp').onclick = () => ctx.go('#/help/admin');
  const draw = () => {
    $$('.adm-nav [data-go]').forEach(s => s.classList.toggle('on', s.dataset.go === tab));
    const b = $('#ab');
    if (tab === 'audit') {
      b.innerHTML = '';
      import('./audit.js').then(m => m.default({ ...ctx, main: b, crumb: () => {} })).then(() => { const d = b.querySelector('.crumb'); if (d) d.remove(); });
      return;
    }
    if (tab === 'users') {
      b.innerHTML = `<div class="row" style="margin-bottom:8px;gap:8px"><input id="uFind" placeholder="Search users" aria-label="Search users" style="max-width:260px"><span class="sp"></span><button class="btn p" id="uAdd">Add user</button></div>
      <table class="tbl"><thead><tr><th>Name</th><th>Username</th><th>Role <a id="uRoles" title="What each role can do">(?)</a></th><th></th></tr></thead><tbody>${users.map(u => `<tr data-find="${esc(`${u.display_name} ${u.username} ${u.role}`.toLowerCase())}"><td class="bold">${esc(u.display_name)} ${u.active ? '' : pill('neutral', 'inactive')}</td><td class="mono small">${esc(u.username)}</td><td>${pill('neutral', u.role)}</td><td style="text-align:right"><button class="btn sm" data-u="${u.id}">Edit</button></td></tr>`).join('')}</tbody></table>`;
      $('#uFind').oninput = e => { const q = e.target.value.trim().toLowerCase(); $$('tr[data-find]', b).forEach(tr => { tr.hidden = !tr.dataset.find.includes(q); }); };
      $('#uRoles').onclick = () => modal({ title: 'Roles', body: `<table class="tbl"><tbody>${ROLES.map(([r, what]) => `<tr><td class="bold">${r}</td><td>${what}</td></tr>`).join('')}</tbody></table>`, buttons: [{ label: 'Close', value: true }] });
      const form = u => `<label class="f"><span>Username</span><input id="fu" value="${esc(u.username || '')}" ${u.id ? 'disabled' : ''}></label><label class="f"><span>Display name</span><input id="fd" value="${esc(u.display_name || '')}"></label><label class="f"><span>Role</span><select id="fr">${['admin', 'architect', 'reviewer', 'approver'].map(r => `<option ${r === u.role ? 'selected' : ''}>${r}</option>`).join('')}</select></label><label class="f"><span>Password ${u.id ? '(leave empty to keep)' : ''}</span><input id="fp" type="password" autocomplete="new-password"></label>${u.id ? `<label class="f"><span><input type="checkbox" id="fa" ${u.active ? 'checked' : ''}> Active</span></label>` : ''}`;
      const save = async u => { const r = await modal({ title: u.id ? 'Edit user' : 'Add user', body: form(u), buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => ({ username: $('#fu', o).value.trim(), display_name: $('#fd', o).value.trim(), role: $('#fr', o).value, password: $('#fp', o).value, active: $('#fa', o) ? $('#fa', o).checked : true }) }] }); if (!r) return; if (await act(() => u.id ? api('/users/' + u.id, { method: 'PUT', body: r }) : api('/users', { method: 'POST', body: r }), 'Saved')) ctx.reload(); };
      $('#uAdd').onclick = () => save({});
      $$('[data-u]', b).forEach(x => x.onclick = () => save(users.find(u => u.id === +x.dataset.u)));
    } else if (tab === 'platforms') {
      drawPlatforms(b, ctx);
    } else if (tab === 'llm') {
      drawLlm(b, ctx);
    } else if (tab === 'git') {
      drawGit(b);
    } else {
      const ai = S.me.ai;
      b.innerHTML = `<div class="banner info">AI mode: <b>${esc(ai.mode)}</b>. ${ai.mode === 'offline' ? 'The offline mode uses rules and heuristics only and sends nothing anywhere.' : 'Only metadata is sent unless you enable sample values below.'}</div>
      <div style="max-width:560px">${[['sample_rows', 'Sample rows read when profiling']].map(([k, l]) => `<label class="f"><span>${l}</span><input data-s="${k}" type="number" value="${esc(settings[k])}"></label>`).join('')}
      <label class="f"><span><input type="checkbox" data-s="ai_send_samples" ${settings.ai_send_samples ? 'checked' : ''}> Allow sending sample values to the AI (off by default; metadata only)</span></label><button class="btn p" id="sSave">Save settings</button></div>`;
      $('#sSave').onclick = async () => { const o = {}; $$('[data-s]').forEach(i => { o[i.dataset.s] = i.type === 'checkbox' ? i.checked : i.type === 'number' ? +i.value : i.value; }); if (await act(() => api('/settings', { method: 'PUT', body: o }), 'Settings saved')) ctx.reload(); };
    }
  };
  $$('.adm-nav [data-go]').forEach(s => s.onclick = () => { tab = s.dataset.go; draw(); });
  draw();
}
