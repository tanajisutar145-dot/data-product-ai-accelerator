// Build > Deployment bundle: what differs between dev, test and prod in the Databricks Asset Bundle. Validate, deploy and run call the Databricks CLI on the server; runs are followed in Databricks.
import { api, esc, $, $$, act, toast, confirmBox, modal, download, working } from '../../lib.js';
import { treePanel } from '../../files-dialog.js';

const ENVS = ['dev', 'test', 'prod'];
const last = {};          // the output of the last command, kept while the page redraws
let target = 'dev';
const files = st => st.content.pipelines.files.map(f => f.name);
const rootFile = st => files(st).find(n => n === 'bundle/databricks.yml' || n === 'dbt/databricks.yml');

// the run's page on Databricks: given by Check result, printed in the output by Run job
const link = done => [done.url, (/Run URL:\s*(\S+)/.exec(done.output || '') || [])[1]].find(u => /^(https:\/\/|\/demo-files\/)/.test(u || '')) || '';

export function view(st) {
  const root = rootFile(st);
  if (!root) return '<div class="empty"><h3>No Databricks Asset Bundle yet</h3><p>On <b>Design input</b>, choose the package <b>Databricks Asset Bundle</b> or <b>dbt with Databricks</b>, then Apply.</p></div>';
  const b = st.content.pipelines.settings.bundle || {};
  const env = e => (b.environments || {})[e] || {};
  const short = url => url.replace('https://', '').split('.')[0];
  const folder = root.split('/')[0], done = last[st.pid];
  const inside = files(st).filter(n => n.startsWith(folder + '/'));
  return `<div class="ds-steps">
    <div class="db-top">
    <div class="ds-step"><b class="ds-head">Configuration</b>
      <div class="ds-line" style="flex-wrap:wrap">${ENVS.map(e => `<span class="pill ${env(e).host ? 'ok' : 'neutral'}" title="${esc(env(e).host || 'No workspace URL')}">${e}: ${env(e).host ? esc(short(env(e).host)) : 'not set'}</span>`).join('')}
        <button type="button" class="btn sm" id="dbEnvs">Environments</button><button type="button" class="btn sm" id="dbJob" title="Optional: emails, retries, timeout, tags, access">Job settings</button></div></div>
    <div class="ds-step"><b class="ds-head">Bundle</b><div class="ds-line"><span class="small muted">${inside.length} files in <span class="mono">${folder}/</span></span><button type="button" class="btn sm" id="dbView">View bundle</button></div></div>
    </div>
    <div class="ds-step"><b class="ds-head">Run</b>
      <div class="ds-line" style="flex-wrap:wrap"><label class="small">Environment <select id="dbEnv">${ENVS.map(e => `<option ${e === target ? 'selected' : ''}>${e}</option>`).join('')}</select></label>
        ${st.editor ? '<button type="button" class="btn sm" data-cmd="signin" title="Opens the Databricks sign-in page in a browser on this machine">Sign in</button><button type="button" class="btn sm" data-cmd="validate">Validate</button><button type="button" class="btn p sm" data-cmd="deploy">Deploy</button><button type="button" class="btn sm" data-cmd="run">Run job</button><button type="button" class="btn sm" data-cmd="result" title="How the latest run ended">Check result</button>' : '<span class="small muted">Only Architects and Admins can run commands.</span>'}
        <span class="small muted" id="dbCli">Checking the Databricks CLI...</span></div>
      ${done ? `<div class="small" style="margin-top:8px"><span class="pill ${done.ok ? 'ok' : 'failed'}">${esc(done.state || (!done.ok ? 'failed' : done.cmd === 'run' ? 'started' : 'succeeded'))}</span> <span class="mono">${esc(done.command)}</span>${done.recorded ? ' <span class="pill neutral" title="Saved from an earlier real run. Nothing was sent to Databricks.">recorded</span>' : ''}${done.demo ? ' <span class="pill neutral" title="Demo mode: a sample message. Nothing was sent to Databricks.">demo</span>' : ''}${done.cmd === 'run' && done.ok ? ' <span class="muted">The job is running on Databricks: click Check result to see how it ends.</span>' : ''}</div>${link(done) ? `<div class="ds-line" style="margin-top:6px"><a class="btn sm" href="${esc(link(done))}" target="_blank" rel="noopener">Open in browser &#8599;</a><button type="button" class="btn sm" id="dbCopy">Copy link</button></div>` : ''}<pre class="mono small db-out">${esc(done.output)}</pre>` : ''}</div>
  </div>`;
}

// the optional job fields, shown in a popup
function jobForm(b, dis) {
  const field = (label, id, value, placeholder) => `<label class="small">${label}<input id="${id}" value="${esc(value || '')}" placeholder="${placeholder}" ${dis}></label>`;
  const pick = (label, id, options, value) => `<label class="small">${label}<select id="${id}" ${dis}>${options.map(o => `<option ${String(o) === String(value) ? 'selected' : ''}>${o}</option>`).join('')}</select></label>`;
  return `<div class="ds-form"><div class="small muted" style="margin-bottom:8px">All optional. They are written into the job file of the bundle.</div><div class="ds-row">
      ${field('Email on failure', 'dbMail', b.email, 'team@example.com')}
      ${field('Email on success', 'dbOk', b.success_email, 'optional')}
      ${pick('Retries per task', 'dbRetry', [0, 1, 2, 3, 4, 5], b.retries || 0)}
      ${field('Timeout (minutes)', 'dbTimeout', b.timeout_min || '', 'no limit')}
      ${pick('Runs at the same time', 'dbRuns', [1, 2, 3, 5, 10], b.max_runs || 1)}
      ${field('Tags', 'dbTags', b.tags, 'team=care, cost=p360')}
      ${field('Group with access', 'dbGroup', b.group, 'data-engineers')}
      ${pick('Group permission', 'dbLevel', ['CAN_VIEW', 'CAN_MANAGE_RUN', 'CAN_MANAGE'], b.level || 'CAN_VIEW')}</div>
    <details class="ds-more" ${b.extra ? 'open' : ''}><summary class="small"><b>More job settings (YAML)</b></summary>
      <textarea id="dbExtra" rows="4" class="mono small" style="width:100%" placeholder="health:&#10;  rules:&#10;    - metric: RUN_DURATION_SECONDS&#10;      op: GREATER_THAN&#10;      value: 3600" ${dis}>${esc(b.extra || '')}</textarea></details></div>`;
}

// the popup: one column for each environment
function envTable(envs, folder, dis) {
  const val = (e, key) => (envs[e] || {})[key];
  const text = (e, key, placeholder) => `<input data-env="${e}" data-key="${key}" value="${esc(val(e, key) || '')}" placeholder="${placeholder}" aria-label="${e} ${key}" ${dis}>`;
  const row = (label, cell) => `<tr><th scope="row">${label}</th>${ENVS.map(e => `<td>${cell(e)}</td>`).join('')}</tr>`;
  return `<div style="overflow-x:auto"><table class="tbl env-tbl"><thead><tr><th></th>${ENVS.map(e => `<th>${e}</th>`).join('')}</tr></thead><tbody>
      ${row('Workspace URL', e => text(e, 'host', 'https://adb-...azuredatabricks.net'))}
      ${row('Schedule (Quartz cron)', e => text(e, 'schedule', 'none'))}
      ${row('Schedule state', e => `<label class="small"><input type="checkbox" data-env="${e}" data-key="active" ${val(e, 'active') ? 'checked' : ''} ${dis}> Active (otherwise paused)</label>`)}
      ${row('Run as (service principal ID)', e => text(e, 'run_as', 'the person who deploys'))}
      ${row('CLI profile', e => text(e, 'profile', 'productforge-' + e))}
      ${folder === 'dbt' ? row('SQL warehouse ID', e => text(e, 'warehouse_id', 'required for dbt')) : ''}
    </tbody></table></div>
    <div class="small muted" style="margin-top:8px">Catalog and schema are written into the code and are the same in all three; change them on Design input. Development mode keeps dev schedules paused.</div>`;
}

export function bind(st) {
  const root = rootFile(st);
  if (!root) return;
  $('#dbView').onclick = () => {
    const folder = root.split('/')[0];
    const inside = Object.fromEntries(st.content.pipelines.files.filter(f => f.name.startsWith(folder + '/')).map(f => [f.name.slice(folder.length + 1), f.content]));
    modal({ title: 'Deployment bundle', xl: true, buttons: [{ label: 'Close', value: true }], body: '<div id="dbTree" class="rs-root"></div>',
      onMount: o => {
        treePanel($('#dbTree', o), { title: 'Bundle', base: folder, paths: Object.keys(inside), load: path => inside[path], first: 'databricks.yml',
          opened: () => true, extra: '<button class="btn sm" id="dbZip">Download (ZIP)</button>' });
        $('#dbZip', o).onclick = () => act(() => download(`/products/${st.pid}/export?stage=build&format=zip&version=${st.a.version}`));
      } });
  };
  const saved = st.content.pipelines.settings.bundle || {};
  const save = bundle => act(() => api(`/products/${st.pid}/pipeline/settings`, { method: 'PUT', body: { bundle } }), 'Saved. The bundle files are updated.');
  const off = st.editable ? '' : 'disabled';
  // a popup with Save; a refused value opens it again with what was typed
  const edit = async (title, value, body, read) => {
    for (;;) {
      const next = await modal({ title, xl: true, body: body(value),
        buttons: st.editable ? [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: read }] : [{ label: 'Close', value: null }] });
      if (!next) return;
      value = next;
      if (await save({ ...saved, ...value })) return st.reload();
    }
  };
  $('#dbEnvs').onclick = () => edit('Environments', { environments: saved.environments || {} }, v => envTable(v.environments, root.split('/')[0], off), o => {
    const environments = { dev: {}, test: {}, prod: {} };
    $$('[data-env]', o).forEach(i => { environments[i.dataset.env][i.dataset.key] = i.type === 'checkbox' ? i.checked : i.value.trim(); });
    return { environments };
  });
  $('#dbJob').onclick = () => edit('Job settings', saved, v => jobForm(v, off), o => {
    const v = id => $('#' + id, o).value.trim();
    return { email: v('dbMail'), success_email: v('dbOk'), retries: +v('dbRetry'), timeout_min: +v('dbTimeout') || 0, max_runs: +v('dbRuns'),
      tags: v('dbTags'), group: v('dbGroup'), level: v('dbLevel'), extra: v('dbExtra') };
  });
  if ($('#dbCopy')) $('#dbCopy').onclick = () => navigator.clipboard.writeText(new URL(link(last[st.pid]), location.origin).href).then(() => toast('Link copied'), () => toast('Could not copy. Select the link in the output.', 'err'));
  $('#dbEnv').onchange = e => { target = e.target.value; };
  api(`/products/${st.pid}/bundle/status`).then(s => {
    const c = $('#dbCli');
    if (!c) return;
    c.textContent = s.cli ? `${s.cli}${s.approved ? '' : ' · test and prod need Build approved'}` : 'Databricks CLI not found on this machine';
    $$('[data-cmd]').forEach(x => { x.disabled = !s.cli; });
  }).catch(() => {});
  $$('[data-cmd]').forEach(x => x.onclick = async () => {
    const cmd = x.dataset.cmd, env = target;
    if ((cmd === 'deploy' || cmd === 'run') && !(await confirmBox(`${cmd === 'deploy' ? 'Deploy to' : 'Run the job in'} ${env}?`, cmd === 'deploy'
      ? `The bundle is copied to the <b>${env}</b> workspace and its job is created or updated.` : `The job starts in <b>${env}</b> and changes tables there. Follow it in Databricks.`, cmd === 'deploy' ? 'Deploy' : 'Run'))) return;
    const title = { signin: 'Sign in: finish in the browser window', validate: 'Validate the bundle', deploy: `Deploy to ${env}`, run: `Start the job in ${env}`, result: `Check the latest run in ${env}` }[cmd];
    const res = await working(title, 'bundle', () => act(() => api(`/products/${st.pid}/bundle/${cmd}`, { method: 'POST', body: { env } })));
    if (res) { last[st.pid] = { ...res, cmd }; toast(res.ok ? (cmd === 'run' ? 'Job started' : cmd === 'result' ? `Latest run: ${res.state}` : 'Command succeeded') : 'Failed: see the output', res.ok ? '' : 'err'); st.reload(); }
  });
}
