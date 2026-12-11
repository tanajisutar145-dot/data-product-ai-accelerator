import { S, api, esc, $, $$, act, toast, modal, ask, confirmBox, pill, ago, when, roleIs } from '../../lib.js';

export const exportFormats = [['Build plan (JSON)', 'json']];
export const generateLabel = 'Create deployment plan';
export const emptyText = 'Create a deployment plan from the approved DDL. The plan shows what would be created or altered in the target. Nothing is changed until an Approver enables the environment and you deploy.';
let env = 'dev';

export function center(st) {
  const b = st.content, d = st.d;
  const dry = b.dry_run;
  const envRow = d.environments.find(e => e.name === env);
  const physOK = true;
  return `<div class="row wrap" style="margin-bottom:10px"><h2 style="margin:0">Environments</h2><span class="muted small">Dry-run is the default. Deploy needs: approved DDL, approved build plan, a passing dry-run of this exact DDL, and an environment enabled by an Approver.</span></div>
  <table class="tbl"><thead><tr><th>Environment</th><th>Target</th><th>Enabled by</th><th>Status</th><th></th></tr></thead><tbody>${d.environments.map(e => `<tr class="${e.name === env ? 'sel' : ''}"><td class="bold"><label><input type="radio" name="env" value="${e.name}" ${e.name === env ? 'checked' : ''}> ${esc(e.name)}</label></td><td>${esc(e.connection_name || 'not configured')}</td><td>${e.enabled ? `${esc(e.enabled_by)} <span class="muted small">${ago(e.enabled_at)}: ${esc(e.reason || '')}</span>` : '<span class="muted">not enabled</span>'}</td><td>${e.enabled ? pill('ok', 'Enabled') : pill('neutral', 'Disabled')}</td><td class="nowrap">${roleIs('approver') ? (e.enabled ? `<button class="btn sm" data-dis="${e.name}">Disable</button>` : (e.connection_id ? `<button class="btn sm p" data-en="${e.name}">Enable</button>` : '')) : (!e.enabled && e.connection_id && st.editable ? '<span class="muted small">Ask an Approver to enable</span>' : '')}</td></tr>`).join('')}</tbody></table>
  <div class="card" style="margin-top:12px"><h3>Plan for ${esc(env)} ${pill('neutral', b.plan && b.plan.environment === env ? 'current' : 'run dry-run to refresh')}<span>${st.editable ? `<button class="btn" id="bDry">Run dry-run</button> <button class="btn o" id="bDeploy">Deploy to ${esc(env)}</button>` : ''}</span></h3><div class="pad">
    ${b.plan ? `<table class="tbl"><thead><tr><th>Object</th><th>Plan</th><th>Detail</th></tr></thead><tbody>${b.plan.items.map(i => `<tr><td class="bold">${esc(i.name)}</td><td>${pill(i.plan === 'create' ? 'create' : i.plan === 'alter' ? 'extend' : i.plan === 'unchanged' ? 'reuse' : 'failed', i.plan)}</td><td class="muted">${esc(i.detail)}</td></tr>`).join('')}</tbody></table><p class="muted small">Target: ${esc(b.plan.target)} &middot; ${b.plan.counts.create} to create, ${b.plan.counts.alter} to alter, ${b.plan.counts.unchanged} unchanged, 0 drops.</p>` : ''}
    ${dry ? `<div class="banner ${dry.status === 'ok' ? 'ok' : 'err'}"><b>Dry-run ${dry.status === 'ok' ? 'passed' : 'failed'}</b> ${ago(dry.at)}. The DDL was executed inside a transaction and rolled back.</div>${dry.results.filter(r => !r.ok).map(r => `<div class="small mono" style="color:var(--red)">${esc(r.sql.slice(0, 120))}: ${esc(r.error)}</div>`).join('')}` : '<p class="muted">No dry-run yet for this version.</p>'}</div></div>
  <div class="card"><h3>Deployments</h3><table class="tbl"><thead><tr><th>When</th><th>Env</th><th>Mode</th><th>Status</th><th>By</th><th></th></tr></thead><tbody>${d.deployments.map(x => `<tr><td class="muted">${when(x.at)}</td><td>${esc(x.environment)}</td><td>${esc(x.mode)}</td><td>${pill(x.status === 'ok' ? 'ok' : 'failed', x.status)}</td><td>${esc(x.created_by)}</td><td>${x.mode === 'deploy' && st.editable ? `<button class="btn sm" data-rb="${x.id}">Roll back</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">No runs yet.</td></tr>'}</tbody></table></div>`;
}

export function bind(st) {
  $$('input[name=env]').forEach(r => r.onchange = () => { env = r.value; st.ctx.reload(); });
  $$('[data-en]').forEach(b => b.onclick = async () => { const r = await ask(`Enable ${b.dataset.en}`, 'Reason (recorded in the audit log)', { textarea: true, okLabel: 'Enable', help: 'Enabling lets Architects deploy DDL to this environment.' }); if (r && await act(() => api(`/environments/${b.dataset.en}/enable`, { method: 'POST', body: { reason: r } }), 'Environment enabled')) st.reload(); });
  $$('[data-dis]').forEach(b => b.onclick = async () => { if (await act(() => api(`/environments/${b.dataset.dis}/disable`, { method: 'POST' }), 'Environment disabled')) st.reload(); });
  if ($('#bDry')) $('#bDry').onclick = async () => { toast('Running dry-run...'); const r = await act(() => api(`/products/${st.pid}/build/dry-run`, { method: 'POST', body: { env } })); if (r) { toast(r.result.status === 'ok' ? 'Dry-run passed' : 'Dry-run failed', r.result.status === 'ok' ? '' : 'err'); st.reload(); } };
  if ($('#bDeploy')) $('#bDeploy').onclick = async () => {
    const c = st.content.plan ? st.content.plan.counts : { create: 0, alter: 0 };
    const ok = await modal({ title: `Deploy to ${env}?`, body: `<p>This runs DDL on <b>${esc(st.content.plan?.target || env)}</b>: ${c.create} table(s) created, ${c.alter} altered, no drops.</p><p>A rollback script is saved with the deployment.</p><label class="f"><span>Type the environment name (<b>${esc(env)}</b>) to confirm</span><input id="cf"></label>`, buttons: [{ label: 'Cancel', value: false }, { label: 'Deploy', danger: true, collect: o => $('#cf', o).value.trim() === env ? true : undefined }] });
    if (!ok) return;
    toast('Deploying...');
    const r = await act(() => api(`/products/${st.pid}/build/deploy`, { method: 'POST', body: { env } }), 'Deployed. Objects verified in the target.');
    if (r) st.reload();
  };
  $$('[data-rb]').forEach(b => b.onclick = async () => { if (await confirmBox('Roll back this deployment?', 'Runs the saved rollback script against the target.', 'Roll back', true) && await act(() => api(`/deployments/${b.dataset.rb}/rollback`, { method: 'POST' }), 'Rolled back')) st.reload(); });
}
