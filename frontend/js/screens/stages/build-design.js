// Build > Design input: every setting the tables, the load code and the orchestration files are generated from.
import { api, esc, $, $$, act, toast, confirmBox, modal, working } from '../../lib.js';

export function view(st) {
  const t = st.content.tables, p = st.content.pipelines, ts = t.settings, s = p.settings, dis = st.editable ? '' : 'disabled';
  const on = s.orchestration || (p.platform === 'databricks' || p.platform === 'snowflake' ? [p.platform] : []);
  const input = (id, label, v, hint = '', only = '') => `<label class="small" ${only}>${label}<input id="${id}" value="${esc(v || '')}" placeholder="${hint}" ${dis}></label>`;
  const check = (attr, label, checked, only = '') => `<label class="small" ${only}><input type="checkbox" ${attr} ${checked ? 'checked' : ''} ${dis}> ${label}</label>`;
  const only = (...pf) => `data-for="${pf.join(' ')}"`;          // shown for these target platforms only
  const step = (no, title, body) => `<div class="ds-step ds-form"><b class="ds-head"><i>${no}</i>${title}</b><div class="ds-row">${body}</div></div>`;
  const med = String(s.architecture || '').startsWith('medallion');
  return `<div class="ds"><div class="ds-steps">
    ${step(1, 'Target', `<label class="small">Platform<select id="bdPlat" ${dis}>${Object.entries(st.d.platforms).map(([k, v]) => `<option value="${k}" ${k === t.platform ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>`
      + input('bdCat', 'Catalog', ts.catalog, '', only('databricks')) + input('bdSch', 'Schema', ts.schema))}
    ${step(2, 'How to build', `<label class="small">Layers<select id="bdArch" ${dis}>${[['direct', 'Direct load (source to gold)'], ['medallion', 'Medallion (bronze, silver, gold)']].map(([k, l]) => `<option value="${k}" ${(med ? 'medallion' : 'direct') === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label>`
      + `<div id="bdMed" ${med ? '' : 'hidden'} class="ds-line"><input type="hidden" id="bdBronze" value="${esc(s.bronze_schema || 'bronze')}"><input type="hidden" id="bdSilver" value="${esc(s.silver_schema || 'silver')}"><button type="button" class="btn sm" id="bdSchemas">Layer schemas</button><span class="small muted mono" id="bdSchemaText">${esc(`${s.bronze_schema || 'bronze'} · ${s.silver_schema || 'silver'} · ${ts.schema || ''}`)}</span></div>`
      + input('bdSrc', 'Schema of the source tables', s.source_schema)
      + `<label class="small" ${only('databricks', 'snowflake')}>Quality checks<select id="bdMode" ${dis}><option value="inline" ${s.check_mode !== 'files' ? 'selected' : ''}>Inside the pipeline scripts</option><option value="files" ${s.check_mode === 'files' ? 'selected' : ''}>Separate rule files, run by a tool</option></select></label>`
      + `<label class="small" id="bdToolBox">Tool<select id="bdTool" ${dis} data-saved="${esc(s.check_tool || '')}"></select></label>`)}
    ${step(3, 'What to deliver', `<label class="small">Package<select id="bdPack" ${dis}>${[['', '', 'Scripts only'], ['dab', 'databricks', 'Databricks Asset Bundle'], ['dbt', 'snowflake', 'dbt with Snowflake'], ['dbt', 'databricks', 'dbt with Databricks']].map(([k, pf, l]) => `<option value="${k}" data-pf="${pf}" ${(k ? s.package === k && p.platform === pf : !['dab', 'dbt'].includes(s.package)) ? 'selected' : ''}>${l}</option>`).join('')}</select></label>`
      + `<div class="ds-line"><span class="small muted">Orchestration</span>${check('data-orch="airflow"', 'Airflow DAG', on.includes('airflow'))}${check('data-orch="databricks"', 'Databricks job', on.includes('databricks'), only('databricks'))}${check('data-orch="snowflake"', 'Snowflake task graph', on.includes('snowflake'), only('snowflake'))}</div>`
      + input('bdCron', 'Schedule (cron)', s.schedule, 'from the refresh rate')
      + '<span class="small muted" id="bdWhere"></span>')}
    <details class="ds-step ds-form ds-more"><summary class="small"><b>Advanced</b></summary><div class="ds-row">
      ${input('bdSrcCat', 'Catalog of the source tables (optional)', s.source_catalog, '', only('databricks', 'snowflake'))}
      ${input('bdWh', 'Snowflake warehouse for tasks', s.warehouse, '', only('snowflake'))}
      ${input('bdCluster', 'Databricks cluster id', s.databricks_cluster_id, '', only('databricks'))}
      ${input('bdConn', 'Airflow connection id', s.airflow_conn_id, '', 'id="bdConnBox"')}
      ${check('id="bdTags"', 'Apply PHI/PII tags (Snowflake Enterprise or Unity Catalog)', ts.emit_tags, only('databricks', 'snowflake'))}
      ${check('id="bdCons"', 'Declare primary keys', ts.emit_constraints, only('databricks'))}
    </div></details></div>
    ${st.editable ? '<div class="ds-foot ds-apply"><span class="small muted">Apply rewrites the tables and the generated files. Files you edited by hand are kept. An approved build starts a new version.</span><button class="btn p sm" id="bdApply">Apply</button></div>' : ''}</div>`;
}

// Show only what applies to the chosen platform, and say where the files will go
function sync(st) {
  const pf = $('#bdPlat').value;
  $$('.ds [data-for]').forEach(e => { e.hidden = !e.dataset.for.split(' ').includes(pf); });
  const tools = [['dqx', 'DQX', ['databricks']], ['soda', 'Soda', ['databricks', 'snowflake']]].filter(x => x[2].includes(pf));
  const tool = $('#bdTool'), was = tool.value || tool.dataset.saved;
  tool.innerHTML = tools.map(([k, l]) => `<option value="${k}" ${was === k ? 'selected' : ''}>${l}</option>`).join('');
  $('#bdToolBox').hidden = !(tools.length && $('#bdMode').value === 'files');
  $('#bdConnBox').hidden = !$('[data-orch="airflow"]').checked;
  const pack = $('#bdPack').value;
  $('#bdWhere').textContent = `Files go to deploy/${pack === 'dab' ? 'databricks-dab' : pack === 'dbt' ? 'dbt-' + pf : pf + '-scripts'}/`;
}

export function bind(st) {
  if ($('#bdArch')) $('#bdArch').onchange = e => { $('#bdMed').hidden = e.target.value === 'direct'; };
  if ($('#bdSchemas')) $('#bdSchemas').onclick = async () => {
    const dis = st.editable ? '' : 'disabled';
    const field = (id, label, v) => `<label class="f"><span>${label}</span><input id="${id}" value="${esc(v)}" ${dis}></label>`;
    const r = await modal({ title: 'Layer schemas',
      body: field('lsBronze', 'Bronze schema', $('#bdBronze').value) + field('lsSilver', 'Silver schema', $('#bdSilver').value) + field('lsGold', 'Gold schema (facts and dimensions)', $('#bdSch').value)
        + '<div class="small muted">Schema names are used on Databricks, Snowflake and PostgreSQL. SQLite has no schemas, so table names carry the layer instead. Click Apply on Design input to rewrite the code.</div>',
      buttons: [{ label: 'Cancel', value: null }, ...(st.editable ? [{ label: 'Save', primary: true, collect: o => {
        const v = { bronze: $('#lsBronze', o).value.trim(), silver: $('#lsSilver', o).value.trim(), gold: $('#lsGold', o).value.trim() };
        if ([v.bronze, v.silver, v.gold].some(x => !/^[A-Za-z_]\w*$/.test(x))) { toast('Use letters, numbers and underscores only.', 'warn'); return undefined; }
        return v; } }] : [])] });
    if (!r) return;
    $('#bdBronze').value = r.bronze; $('#bdSilver').value = r.silver; $('#bdSch').value = r.gold;
    $('#bdSchemaText').textContent = `${r.bronze} · ${r.silver} · ${r.gold}`;
  };
  if (!$('#bdPlat')) return;
  // a platform's own scheduler is ticked by default, until someone has chosen
  const schedulers = () => { if (!st.content.pipelines.settings.orchestration) $$('[data-orch="databricks"],[data-orch="snowflake"]').forEach(x => { x.checked = x.dataset.orch === $('#bdPlat').value; }); };
  $('#bdPack').onchange = e => { const pf = e.target.selectedOptions[0].dataset.pf; if (pf) { $('#bdPlat').value = pf; schedulers(); } sync(st); };
  $('#bdPlat').onchange = e => { const o = $('#bdPack').selectedOptions[0]; if (o.dataset.pf && o.dataset.pf !== e.target.value) $('#bdPack').value = ''; schedulers(); sync(st); };
  $('#bdMode').onchange = () => sync(st);
  $('[data-orch="airflow"]').onchange = () => sync(st);
  $('#bdSch').oninput = () => { $('#bdSchemaText').textContent = `${$('#bdBronze').value} · ${$('#bdSilver').value} · ${$('#bdSch').value}`; };
  sync(st);
  if (!$('#bdApply')) return;
  $('#bdApply').onclick = async () => {
    const t = st.content.tables, v = id => $('#' + id).value.trim(), platform = $('#bdPlat').value, base = `/products/${st.pid}`;
    if (platform !== t.platform) {
      if (!(await confirmBox('Change target platform?', 'The DDL and code are generated again for the new platform. The model does not change. This stage needs approval again.', 'Change platform'))) return;
      if (!(await working('Generate for the new platform', 'build', () => act(() => api(`${base}/stage/build/generate`, { method: 'POST', body: { platform } }), 'Platform changed')))) return;
    }
    const settings = { catalog: v('bdCat'), schema: v('bdSch'), emit_tags: $('#bdTags').checked, emit_constraints: $('#bdCons').checked };
    if (!(await act(() => api(`${base}/physical/settings`, { method: 'PUT', body: { settings } })))) return st.reload();
    const body = { source_schema: v('bdSrc'), source_catalog: v('bdSrcCat'), schedule: v('bdCron'), warehouse: v('bdWh'), airflow_conn_id: v('bdConn'), databricks_cluster_id: v('bdCluster'),
      orchestration: $$('[data-orch]:checked').filter(x => !x.closest('[hidden]')).map(x => x.dataset.orch),
      architecture: $('#bdArch').value, silver_schema: v('bdSilver'), bronze_schema: v('bdBronze'),
      package: $('#bdPack').value, check_mode: $('#bdMode').closest('[hidden]') ? 'inline' : $('#bdMode').value, check_tool: $('#bdTool').value || 'dqx' };
    if (await act(() => api(`${base}/pipeline/settings`, { method: 'PUT', body }))) toast('Applied');
    st.reload();
  };
}
