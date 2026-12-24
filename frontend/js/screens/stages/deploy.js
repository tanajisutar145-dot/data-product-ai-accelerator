// Build, Deploy and test tab. Gets the whole Build content. Four steps: dry-run, deploy, load and test, result.
import { api, esc, $, $$, act, toast, modal, ask, confirmBox, pill, ago, roleIs } from '../../lib.js';
import { showLog } from './history.js';

let env = 'dev';

const last = (d, mode) => d.deployments.find(x => x.environment === env && x.mode === mode);
const isCur = (d, r) => !!r && r.log && r.log.hash === d.build_hash;

const logBtn = r => r ? `<button class="btn sm" data-steplog="${r.id}" style="margin-left:6px${r.status === 'ok' ? '' : ';color:var(--red);border-color:var(--red)'}">${r.status === 'ok' ? 'View log' : 'View errors'}</button>` : '';

// runs a step; when it fails, a window with the reason opens instead of a message that disappears
async function run(st, what, body) {
  try {
    const r = await api(`/products/${st.pid}/build/${what}`, { method: 'POST', body });
    await st.reload();
    if (r.result.status === 'ok') toast('Passed');
    else { const rec = (r.deployments || []).find(x => x.environment === body.env && x.mode === what); if (rec) showLog(rec); else toast('Failed. Open View errors.', 'err'); }
  } catch (e) {
    await st.reload();
    modal({ title: `${what === 'test' ? 'Load and test' : what === 'deploy' ? 'Deploy' : 'Dry-run'} on ${body.env}: failed`, wide: true, body: `<div class="small mono" style="color:var(--red);white-space:pre-wrap">${esc(e.message)}</div>`, buttons: [{ label: 'Close', value: true }] });
  }
}

function step(n, title, tone, status, body, buttons = '') {
  return `<div class="card" style="margin-bottom:10px"><h3><span>${n}. ${esc(title)} ${pill(tone, status)}</span><span>${buttons}</span></h3><div class="pad">${body}</div></div>`;
}

export function checksTable(checks) {
  return `<table class="tbl"><thead><tr><th>Check</th><th>Kind</th><th>What it checks</th><th>Result</th></tr></thead><tbody>${checks.map(c => `<tr><td class="mono bold">${esc(c.id)}</td><td>${c.kind === 'quality' ? 'Quality rule' : 'Test'}</td><td>${esc(c.description)}${c.error ? `<div class="small mono" style="color:var(--red)">${esc(c.error)}</div>` : ''}</td><td>${c.ok ? pill('ok', 'pass') : pill(c.severity === 'warn' ? 'in_review' : 'failed', c.violations == null ? 'error' : `${c.violations} violation${c.violations === 1 ? '' : 's'}`)}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">No checks.</td></tr>'}</tbody></table>`;
}

export function center(st) {
  const b = st.content.deploy, d = st.d;
  const dry = d.dry_run && d.dry_run.environment === env ? d.dry_run : null;
  const plan = (dry && dry.current && dry.plan) || (b.plan && b.plan.environment === env ? b.plan : null);
  const dep = last(d, 'deploy'), tst = last(d, 'test');
  const depOk = dep && dep.status === 'ok' && isCur(d, dep), tstCur = tst && isCur(d, tst);
  const ed = st.editor && !st.viewingOld;            // running is not editing: it stays open while the stage is in review or locked
  const approved = env === 'dev' || st.state === 'approved' || st.state === 'locked';       // dev needs no approval
  const canRun = st.content.tables.deployable;       // only a SQLite target can be deployed to and tested from here
  const envTable = `<table class="tbl"><thead><tr><th>Environment</th><th>Target</th><th>Enabled by</th><th>Status</th><th></th></tr></thead><tbody>${d.environments.map(e => `<tr class="${e.name === env ? 'sel' : ''}"><td class="bold"><label><input type="radio" name="env" value="${e.name}" ${e.name === env ? 'checked' : ''}> ${esc(e.name)}</label></td><td>${esc(e.connection_name || 'not configured')}</td><td>${e.name === 'dev' ? '<span class="muted small">No approval needed</span>' : e.enabled ? `${esc(e.enabled_by)} <span class="muted small">${ago(e.enabled_at)}: ${esc(e.reason || '')}</span>` : '<span class="muted">not enabled</span>'}</td><td>${e.enabled || e.name === 'dev' ? pill('ok', 'Enabled') : pill('neutral', 'Disabled')}</td><td class="nowrap">${e.name === 'dev' ? '' : roleIs('approver') ? (e.enabled ? `<button class="btn sm" data-dis="${e.name}">Disable</button>` : (e.connection_id ? `<button class="btn sm p" data-en="${e.name}">Enable</button>` : '')) : (!e.enabled && e.connection_id && ed ? '<span class="muted small">Ask an Approver to enable</span>' : '')}</td></tr>`).join('')}</tbody></table>`;

  const planHtml = plan ? `<table class="tbl"><thead><tr><th>Object</th><th>Plan</th><th>Detail</th></tr></thead><tbody>${plan.items.map(i => `<tr><td class="bold">${esc(i.name)}</td><td>${pill(i.plan === 'create' ? 'create' : i.plan === 'alter' ? 'extend' : i.plan === 'unchanged' ? 'reuse' : 'failed', i.plan)}</td><td class="muted">${esc(i.detail)}</td></tr>`).join('')}</tbody></table><p class="muted small">Target: ${esc(plan.target)} &middot; ${plan.counts.create} to create, ${plan.counts.alter} to alter, ${plan.counts.unchanged} unchanged, 0 drops.</p>` : (b.plan_error ? `<div class="banner warn"><div>${esc(b.plan_error)}</div></div>` : '');
  const dryHtml = dry ? `<div class="banner ${dry.status === 'ok' ? 'ok' : 'err'}"><div><b>Dry-run ${dry.status === 'ok' ? 'passed' : 'failed'}</b> ${ago(dry.at)}. ${dry.kind === 'preflight' ? 'Pre-flight check only: connection, schema and existing objects were checked. Warehouse DDL cannot be rolled back, so nothing was executed.' : 'The DDL was executed inside a transaction and rolled back.'}${dry.current ? '' : ' The DDL has changed since, so run it again.'}</div></div>${dry.results.filter(r => !r.ok).map(r => `<div class="small mono" style="color:var(--red)">${esc(r.sql.slice(0, 120))}: ${esc(r.error)}</div>`).join('')}` : '<p class="muted">No dry-run yet for this environment.</p>';

  const s1 = step(1, 'Dry-run', dry ? (dry.status === 'ok' && dry.current ? 'ok' : 'failed') : 'neutral', dry ? (dry.status === 'ok' && dry.current ? 'passed' : dry.current ? 'failed' : 'out of date') : 'not run', dryHtml + planHtml,
    logBtn(d.deployments.find(x => x.environment === env && x.mode === 'dry-run')) + (ed ? ' <button class="btn" id="bDry">Run dry-run</button>' + ((d.deployments || []).some(x => x.mode === 'dry-run') ? ' <button class="btn" id="bDryClear">Clear dry-run history</button>' : '') : ''));
  const s2 = step(2, 'Deploy', depOk ? 'ok' : dep && dep.status === 'failed' ? 'failed' : 'neutral', depOk ? 'deployed' : dep ? (dep.status === 'ok' ? 'older version' : 'failed') : 'not deployed',
    (approved ? '' : `<div class="banner warn" style="margin-bottom:8px"><div>Deploying to ${esc(env)} needs this stage approved. Dry-run and deploys to dev need no approval.</div></div>`) +
    (dep ? `<p class="small muted">Last deployment ${ago(dep.at)} by ${esc(dep.created_by)}: ${esc(dep.status)}${depOk ? '' : '. It was not this version of the DDL.'}</p>` : '<p class="muted">Nothing has been deployed to this environment yet. Deploy creates the tables only. Nothing is dropped.</p>'),
    logBtn(dep) + (ed ? ` <button class="btn o" id="bDeploy" ${approved ? '' : 'disabled title="Approve this stage first"'}>Deploy to ${esc(env)}</button>` : ''));
  const s3 = step(3, 'Load and test', tstCur ? (tst.status === 'ok' ? 'ok' : 'failed') : 'neutral', tstCur ? (tst.status === 'ok' ? 'all passed' : 'failed') : tst ? 'out of date' : 'not run',
    tst ? `<p class="small muted">Last run ${ago(tst.at)} by ${esc(tst.created_by)}.${tstCur ? '' : ' It was for an older version, so run it again.'}</p>` : '<p class="muted">Runs the generated load code against the deployed tables, then the quality rules and the model tests. Only SQLite targets can run here. Other platforms: export the build stack and run it yourself.</p>',
    logBtn(tst) + (ed ? ` <button class="btn p" id="bTest" ${depOk ? '' : 'disabled title="Deploy this version first"'}>Run load and tests</button>` : ''));
  const bad = tstCur ? tst.log.load.filter(l => !l.ok) : [];
  const s4 = tstCur ? step(4, 'Result', tst.status === 'ok' ? 'ok' : 'failed', `${tst.log.checks.filter(c => c.ok).length} of ${tst.log.checks.length} checks passed`,
    (bad.length ? `<div class="banner err"><div><b>The load failed and was rolled back.</b> ${esc(bad[0].file)}: ${esc(bad[0].error)}</div></div>` : '') + checksTable(tst.log.checks),
    tst.status !== 'ok' && ed && dep ? `<button class="btn" data-rb="${dep.id}">Roll back the deployment</button>` : '') : '';

  const note = `<div class="banner" style="margin-bottom:10px"><div><b>Dry-run only for ${esc(st.content.tables.platform_name)}.</b> ProductForge checks the DDL against your environment. Deploying and scheduling happen in your platform: export the build stack (ZIP) from Run history below and follow the pipeline's How to run panel.</div></div>`;
  return `<div class="row wrap" style="margin-bottom:10px"><h2 style="margin:0">${canRun ? 'Deploy and test' : 'Dry-run'}</h2><span class="muted small">Pick an environment${canRun ? ', then work down the steps' : ''}. Each run is kept in the run history.</span></div>${canRun ? '' : note}${envTable}<div style="margin-top:12px">${canRun ? s1 + s2 + s3 + s4 : s1}</div>`;
}

export function bind(st) {
  $$('input[name=env]').forEach(r => r.onchange = () => { env = r.value; st.reload(); });
  $$('[data-en]').forEach(b => b.onclick = async () => { const r = await ask(`Enable ${b.dataset.en}`, 'Reason (recorded in the audit log)', { textarea: true, okLabel: 'Enable', help: 'Enabling lets Architects deploy DDL to this environment.' }); if (r && await act(() => api(`/environments/${b.dataset.en}/enable`, { method: 'POST', body: { reason: r } }), 'Environment enabled')) st.reload(); });
  $$('[data-dis]').forEach(b => b.onclick = async () => { if (await act(() => api(`/environments/${b.dataset.dis}/disable`, { method: 'POST' }), 'Environment disabled')) st.reload(); });
  $$('[data-steplog]').forEach(b => b.onclick = () => showLog(st.d.deployments.find(x => String(x.id) === b.dataset.steplog)));
  if ($('#bDry')) $('#bDry').onclick = () => { toast('Running dry-run...'); run(st, 'dry-run', { env }); };
  if ($('#bDryClear')) $('#bDryClear').onclick = async () => {
    if (await confirmBox('Clear the dry-run history?', 'Removes every dry-run record of this product, in all environments. Deployments, load runs and roll backs are kept. You will need a new dry-run before you can deploy.', 'Clear', true)
      && await act(() => api(`/products/${st.pid}/build/dry-runs`, { method: 'DELETE' }), 'Dry-run history cleared')) st.reload();
  };
  if ($('#bDeploy')) $('#bDeploy').onclick = async () => {
    const pl = (st.d.dry_run && st.d.dry_run.environment === env && st.d.dry_run.plan) || st.content.deploy.plan;
    const c = pl ? pl.counts : { create: 0, alter: 0 };
    const ok = await modal({ title: `Deploy to ${env}?`, body: `<p>This runs DDL on <b>${esc(pl?.target || env)}</b>: ${c.create} table(s) created, ${c.alter} altered, no drops.</p><p>A rollback script is saved with the deployment.</p><label class="f"><span>Type the environment name (<b>${esc(env)}</b>) to confirm</span><input id="cf"></label>`, buttons: [{ label: 'Cancel', value: false }, { label: 'Deploy', danger: true, collect: o => $('#cf', o).value.trim() === env ? true : undefined }] });
    if (!ok) return;
    toast('Deploying...');
    run(st, 'deploy', { env });
  };
  if ($('#bTest')) $('#bTest').onclick = async () => {
    if (!await confirmBox(`Load and test on ${env}?`, 'This runs the generated load code, which writes rows into the deployed tables, then runs every quality rule and test. Failed loads are rolled back.', 'Run')) return;
    toast('Loading and testing...');
    run(st, 'test', { env });
  };
  $$('[data-rb]').forEach(b => b.onclick = async () => { if (await confirmBox('Roll back this deployment?', 'Runs the saved rollback script against the target.', 'Roll back', true) && await act(() => api(`/deployments/${b.dataset.rb}/rollback`, { method: 'POST' }), 'Rolled back')) st.reload(); });
}
