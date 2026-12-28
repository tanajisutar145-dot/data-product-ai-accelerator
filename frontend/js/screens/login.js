import { S, api, esc, $, toast } from '../lib.js';

export default async function render(ctx) {
  let demo = { users: [] };
  try { demo = await api('/demo-users'); } catch (e) { /* ignore */ }
  ctx.main.innerHTML = `<div class="login"><img src="/static/img/productforge-icon.svg" alt="" width="64" height="64"><h1>ProductForge</h1><p class="muted" style="margin-top:0">AI accelerator for data products</p>
  <form id="lf"><label class="f"><span>Username</span><input id="u" autocomplete="username" autofocus></label>
  <label class="f"><span>Password</span><input id="p" type="password" autocomplete="current-password"></label>
  <div id="le" class="banner err hide"></div>
  <button class="btn p" style="width:100%;padding:9px" type="submit">Sign in</button></form>
  ${demo.users.length ? `<div class="demo"><b>Demo workspace.</b> Click a role to fill the form (password: <span class="mono">${esc(demo.password)}</span>).<br>${demo.users.map(u => `<a data-u="${esc(u.username)}">${esc(u.username)} <span class="muted">(${esc(u.role)})</span></a>`).join('')}</div>` : ''}
  <p class="muted small" style="margin-top:14px">Need help? <a href="#/help">Open the UI guide</a> after signing in, or press F1.</p></div>`;
  ctx.main.querySelectorAll('[data-u]').forEach(a => a.onclick = () => { $('#u').value = a.dataset.u; $('#p').value = demo.password; $('#p').focus(); });
  if (demo.users.some(u => u.username === 'demo')) {          // demo workspace: ready to sign in
    $('#u').value = 'demo'; $('#p').value = demo.password;
    $('#lf button').focus();
  }
  $('#lf').onsubmit = async e => {
    e.preventDefault();
    try {
      const r = await api('/auth/login', { method: 'POST', body: { username: $('#u').value.trim(), password: $('#p').value } });
      S.token = r.token; localStorage.setItem('pf_token', r.token); S.user = r.user; S.me = null;
      location.hash = '#/';
      setTimeout(() => location.reload(), 30);
    } catch (err) { const b = $('#le'); b.textContent = err.message; b.classList.remove('hide'); }
  };
}
