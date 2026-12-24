// Build, History tab: every dry-run, deployment, load and test run and rollback, with its log, and the button for the whole build stack.
import { api, esc, $$, act, modal, confirmBox, pill, when, download } from '../../lib.js';
import { checksTable } from './deploy.js';

const KIND = { 'dry-run': 'Dry-run', deploy: 'Deploy', test: 'Load and test', rollback: 'Roll back' };

function detail(r) {
  const l = r.log || {};
  if (r.mode === 'test') return l.load && l.load.some(x => !x.ok) ? 'Load failed' : `${(l.checks || []).filter(c => c.ok).length} of ${(l.checks || []).length} checks passed`;
  if (r.mode === 'dry-run') return l.kind === 'preflight' ? 'Pre-flight only' : `${(l.results || []).length} statement(s), rolled back`;
  return `${(l.results || []).length} statement(s)`;
}

// the failed statements in full, above everything else
function errors(list) {
  return list.filter(x => !x.ok).map(x => `<div class="card" style="margin-bottom:8px"><div class="pad">${x.file ? `<div class="small bold mono">${esc(x.file)}</div>` : ''}<div class="small mono" style="color:var(--red)">${esc(x.error || 'failed')}</div>${x.sql ? `<pre class="small mono" style="max-height:220px;overflow:auto;white-space:pre-wrap;margin:6px 0 0">${esc(x.sql)}</pre>` : ''}</div></div>`).join('');
}

export function showLog(r) {
  modal({ title: `${KIND[r.mode] || r.mode} on ${r.environment}: ${r.status === 'ok' ? 'passed' : 'failed'}`, xl: true, body: logBody(r), buttons: [{ label: 'Close', value: true }] });
}

function logBody(r) {
  const l = r.log || {};
  if (r.mode === 'test') {
    const bad = (l.load || []).filter(x => !x.ok);
    return (bad.length ? `<div class="banner err" style="margin-bottom:8px"><div><b>The load failed and was rolled back.</b></div></div>${errors(bad)}` : `<p class="small muted">The load ran ${(l.load || []).length} statement group(s) without error.</p>`) + `<div class="logscroll">${checksTable([...(l.checks || [])].sort((a, b) => a.ok - b.ok))}</div>`;
  }
  return `<div class="logscroll"><table class="tbl"><thead><tr><th>Statement</th><th>Result</th></tr></thead><tbody>${[...(l.results || [])].sort((a, b) => a.ok - b.ok).map(x => `<tr><td class="mono small" style="white-space:pre-wrap">${esc(x.ok ? (x.sql || '').slice(0, 160) : x.sql || '')}</td><td>${x.ok ? pill('ok', 'ok') : pill('failed', esc(x.error || 'failed'))}</td></tr>`).join('') || '<tr><td colspan="2" class="muted">No statements recorded.</td></tr>'}</tbody></table></div>`;
}

export function left(st) {
  const n = k => st.d.deployments.filter(x => x.mode === k).length;
  return `<div class="small muted" style="margin:0 8px 6px">Runs on this product</div>${Object.entries(KIND).map(([k, l]) => `<div class="row" style="margin:6px 8px"><span class="small">${l}</span><span class="sp"></span><b>${n(k)}</b></div>`).join('')}`;
}

export function center(st) {
  const d = st.d;
  return `<div class="row wrap" style="margin-bottom:10px"><h2 style="margin:0">Run history</h2><span class="muted small">Every run on every environment, newest first.</span><span class="sp"></span><button class="btn p" id="bZip">Export build stack (ZIP)</button></div>
  <table class="tbl"><thead><tr><th>When</th><th>Environment</th><th>Kind</th><th>Result</th><th>Detail</th><th>By</th><th>Version</th><th></th></tr></thead><tbody>${d.deployments.map(x => `<tr><td class="muted">${when(x.at)}</td><td>${esc(x.environment)}</td><td>${esc(KIND[x.mode] || x.mode)}</td><td>${pill(x.status === 'ok' ? 'ok' : 'failed', x.status === 'ok' ? 'passed' : 'failed')}</td><td class="small">${esc(detail(x))}</td><td>${esc(x.created_by)}</td><td>${x.log && x.log.hash ? (x.log.hash === d.build_hash ? pill('ok', 'current') : pill('neutral', 'older')) : ''}</td><td class="nowrap"><button class="btn sm" data-log="${x.id}">View log</button>${x.mode === 'deploy' && x.status === 'ok' && st.editable ? ` <button class="btn sm" data-rb="${x.id}">Roll back</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="8" class="muted">No runs yet. Dry-run, deploy and test above.</td></tr>'}</tbody></table>
  <p class="small muted" style="margin-top:8px">The ZIP holds the DDL and rollback, the pipeline and load code, the quality checks and tests, the rules, the contract, this history as a CSV and a manifest with a hash of every file.</p>`;
}

export function bind(st) {
  $$('#bZip').forEach(b => b.onclick = () => download(`/products/${st.pid}/export?stage=build&format=zip&version=${st.a.version}`));
  $$('[data-log]').forEach(b => b.onclick = () => { const r = st.d.deployments.find(x => String(x.id) === b.dataset.log); showLog(r); });
  // the Roll back buttons are bound by the Deploy and test section above this one
}
