// Ask Forge AI: a read-only chat in a side panel, available from every screen. It knows which product and stage you are looking at.
import { api, esc, $, $$ } from './lib.js';

const chat = [];                       // kept for the browser session
let busy = false;

function where() {
  const m = /^#\/products\/(\d+)(?:\/([a-z]+))?/.exec(location.hash);
  return m ? { product_id: +m[1], stage: m[2] && m[2] !== 'pack' ? m[2] : null } : { product_id: null, stage: null };
}

export function openChat(ctx, closeOthers) {
  const d = $('#drawer');
  const draw = () => {
    d.innerHTML = `<div class="chx-head"><span class="chx-mark">&#10022;</span><div><h2>Ask Forge AI</h2><small>Read-only: it never changes anything</small></div><span class="sp"></span><a id="chClear">Clear</a><a id="chClose" title="Close" aria-label="Close">&#10005;</a></div>
      <div id="chLog" style="flex:1;overflow:auto;display:flex;flex-direction:column;gap:8px">${chat.length ? chat.map(bubble).join('') : intro()}</div>
      <div class="row chx-input" style="margin-top:8px;gap:8px;align-items:flex-end"><textarea id="chIn" rows="2" placeholder="Ask a question... (Enter to send)" style="flex:1"></textarea><button class="chx-send" id="chSend">Send &#10148;</button></div>`;
    d.style.display = 'flex'; d.style.flexDirection = 'column';
    d.classList.add('open');
    $('#chClose').onclick = () => { d.classList.remove('open'); d.style.display = ''; };
    $('#chClear').onclick = () => { chat.length = 0; draw(); };
    const send = async text => {
      const t = (text ?? $('#chIn').value).trim();
      if (!t || busy) return;
      chat.push({ who: 'u', text: t }); busy = true; draw();
      try { const r = await api('/chat', { method: 'POST', body: { message: t, ...where(), history: chat.slice(0, -1) } }); chat.push({ who: 'a', ...r }); }
      catch (e) { chat.push({ who: 'a', text: 'Sorry, that failed: ' + (e.message || e), links: [], lines: [] }); }
      busy = false; draw();
    };
    $('#chSend').onclick = () => send();
    $('#chIn').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } };
    $$('[data-q]', d).forEach(b => b.onclick = () => send(b.dataset.q));
    $$('[data-go]', d).forEach(a => a.onclick = () => { ctx.go(a.dataset.go); });
    const log = $('#chLog'); log.scrollTop = log.scrollHeight;
    $('#chIn').focus();
  };
  draw();
}

const intro = () => `<div class="chx-a">Hi, I am Forge AI. Try one of these:</div>${['What is waiting for me?', 'What is stale?', 'Status of this product', 'Which questions are open?'].map(s => `<button class="chx-chip" data-q="${esc(s)}">${esc(s)}</button>`).join('')}`;

function bubble(m) {
  if (m.who === 'u') return `<div class="chx-u">${esc(m.text)}</div>`;
  return `<div class="chx-a"><div style="white-space:pre-wrap">${esc(m.text)}</div>
    ${(m.lines || []).length ? `<ul style="margin:6px 0 0;padding-left:18px" class="small">${m.lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}
    ${(m.links || []).length ? `<div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:4px">${m.links.map(l => `<a class="btn sm" data-go="${esc(l.href)}">${esc(l.label)}</a>`).join('')}</div>` : ''}
    ${m.source ? `<div class="small muted" style="margin-top:4px">Answered by ${esc(m.source)}</div>` : ''}</div>`;
}
