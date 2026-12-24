// Admin > Git: the one GitHub repository approved releases are pushed to.
import { api, esc, $, act, toast } from './lib.js';

export async function drawGit(box) {
  const c = await api('/git');
  box.innerHTML = `<p class="muted small">Approved releases and synced files are pushed on their own branch and opened as a pull request. Nothing is written to the base branch. Use a fine-grained token limited to this repository, with read and write access to Contents and Pull requests.</p>
    <div style="max-width:460px"><label class="f"><span>GitHub repository (owner/name)</span><input id="gRepo" value="${esc(c.repo)}" placeholder="my-org/data-products"></label>
    <label class="f"><span>Base branch</span><input id="gBase" value="${esc(c.base)}"></label>
    <label class="f"><span>Access token ${c.has_token ? '(saved; leave empty to keep)' : c.env_token ? '(empty uses the GITHUB_TOKEN environment variable)' : ''}</span><input id="gTok" type="password" autocomplete="new-password"></label>
    <div class="row"><button class="btn p" id="gSave">Save</button><button class="btn" id="gTest">Test</button></div></div>`;
  $('#gSave', box).onclick = async () => { if (await act(() => api('/git', { method: 'PUT', body: { repo: $('#gRepo', box).value, base: $('#gBase', box).value, token: $('#gTok', box).value } }), 'Saved')) drawGit(box); };
  $('#gTest', box).onclick = async () => { const r = await act(() => api('/git/test', { method: 'POST' })); if (r) toast(`Connected to ${r.repo}. The token can write.`); };
}
