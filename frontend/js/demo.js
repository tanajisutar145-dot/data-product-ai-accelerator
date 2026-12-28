// Demo mode. The screens are unchanged. Two things happen while it is on:
//  1. A small "Click here" pointer sits on the next button to press.
//  2. Forms that open (new product, pasted requirement, answers, approval, deploy) are already filled in.
// Needs the demo role (it can approve its own work).
import { S, api } from './lib.js';

const KEY = 'pf_guide_me';      // a new name, so an "off" saved before it became the default no longer applies
// only in a demo session (Demo mode on), so sample text never lands in real data
export const demoAvailable = () => !!(S.user && S.user.role === 'demo' && S.me && S.me.session);
export const demoOn = () => demoAvailable() && localStorage.getItem(KEY) !== '0';     // on unless turned off in this browser
export const setDemo = on => localStorage.setItem(KEY, on ? '1' : '0');

let sample = null;       // ready-made inputs from the server

async function load() {
  if (sample) return;
  try { sample = await api('/demo/guide'); } catch (e) { sample = { product: {}, requirement: { text: '' } }; }
}
async function productName() {
  let names = new Set();
  try { names = new Set((await api('/products')).map(p => p.name.toLowerCase())); } catch (e) { /* keep empty */ }
  const base = sample.product.name || 'Patient 360';
  let n = base, i = 2;
  while (names.has(n.toLowerCase())) n = `${base} ${i++}`;
  return n;
}

const setVal = (el, v) => { if (el && !el.value) { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); } };

// ---- 2. pre-filled forms -----------------------------------------------------------------------------------------
async function fillDialog(modal) {
  await load();
  const title = (modal.querySelector('h3') || {}).textContent || '';
  if (modal.querySelector('#npn')) {                                   // new product
    setVal(modal.querySelector('#npn'), await productName());
    setVal(modal.querySelector('#npd'), sample.product.description || '');
    const pf = modal.querySelector('#npp');
    if (pf && [...pf.options].some(o => o.value === sample.product.target_platform)) pf.value = sample.product.target_platform;
  } else if (/Paste requirement text/i.test(title)) {
    setVal(modal.querySelector('#askv'), sample.requirement.text);
  } else if (modal.querySelector('#apr')) {                            // approval reason
    setVal(modal.querySelector('#apr'), 'Approved in demo mode');
  } else if (modal.querySelector('#cf')) {                             // deploy confirmation: type the environment name
    const m = /Deploy to (\w+)/i.exec(title);
    setVal(modal.querySelector('#cf'), m ? m[1] : 'dev');
  }
}
function fillAnswers() {
  document.querySelectorAll('[data-ans]').forEach(el => {
    const sug = el.dataset.sug;
    if (!sug || el.dataset.filled) return;
    el.dataset.filled = '1';
    if (el.tagName === 'SELECT') { const o = [...el.options].find(x => x.value === sug || x.textContent === sug); if (o) el.value = o.value; } else el.value = sug;
  });
}

// ---- 1. the "Click here" pointer ---------------------------------------------------------------------------------
const css = document.createElement('style');
css.textContent = `#demoPtr{position:fixed;z-index:9999;pointer-events:none;background:#0a8f8f;color:#fff;font:600 12px/1 system-ui,sans-serif;padding:6px 9px;border-radius:6px;white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,.25)}
#demoPtr:after{content:"";position:absolute;left:14px;bottom:-5px;border:5px solid transparent;border-top-color:#0a8f8f;border-bottom:0}
.demo-pulse{outline:3px solid #0a8f8f !important;outline-offset:2px;animation:demoPulse 1.2s infinite}
@keyframes demoPulse{50%{outline-color:rgba(10,143,143,.25)}}`;
document.head.appendChild(css);
const ptr = document.createElement('div');
ptr.id = 'demoPtr';
ptr.style.display = 'none';
document.body.appendChild(ptr);

const visible = el => !!el && el.offsetParent !== null && !el.disabled;
const first = (...list) => { for (const [s, text] of list) { const el = document.querySelector(s); if (visible(el)) return [el, text]; } return null; };

function target() {
  const dlg = document.querySelector('.overlay .mf button.p, .overlay .mf button.danger');
  if (dlg) return [dlg, 'Click here'];
  if (document.querySelector('.overlay')) return null;
  const h = location.hash;
  if (h === '' || h === '#' || h === '#/') return first(['#bNew', 'Click here to add a product']);
  if (/^#\/products\/\d+$/.test(h)) return first(['.phasebar [data-nav=n]', 'Click here to start']);
  const st = /^#\/products\/\d+\/(\w+)$/.exec(h);
  if (!st || st[1] === 'pack') return null;
  return first(
    ['label:has(#fUp)', 'Click here to upload the requirement'],
    ['.qcard:not(.done) [data-a=answer]', 'Click here to use the suggested answer'],
    ['#bGen.p', 'Click here to generate'],
    ['#bDry', 'Click here to run the dry run'],
    ['#bSubmit', 'Click here to submit'],
    ['#bApprove', 'Click here to approve'],
    ['#bDeploy', 'Click here to deploy'],
    ['.phasebar [data-nav=n]', 'Click here for the next step'],
  );
}

let lastTarget = null;
function tick() {
  if (!demoOn()) { ptr.style.display = 'none'; if (lastTarget) lastTarget.classList.remove('demo-pulse'); lastTarget = null; return; }
  const m = document.querySelector('.overlay .modal');
  if (m && !m.dataset.demoFilled) { m.dataset.demoFilled = '1'; fillDialog(m); }
  fillAnswers();
  const t = target();
  if (lastTarget && (!t || t[0] !== lastTarget)) lastTarget.classList.remove('demo-pulse');
  if (!t) { ptr.style.display = 'none'; lastTarget = null; return; }
  const [el, text] = t;
  lastTarget = el;
  el.classList.add('demo-pulse');
  const r = el.getBoundingClientRect();
  ptr.textContent = text;
  ptr.style.display = 'block';
  ptr.style.left = Math.max(6, Math.min(r.left, innerWidth - ptr.offsetWidth - 6)) + 'px';
  ptr.style.top = (r.top > 40 ? r.top - 36 : r.bottom + 10) + 'px';
}
setInterval(tick, 500);
