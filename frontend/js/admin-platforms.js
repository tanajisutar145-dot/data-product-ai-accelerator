// Admin tabs: Platforms (connections and target types) and AI and LLM keys.
import { api, esc, $, $$, act, toast, modal, confirmBox, pill } from './lib.js';

// One list: the systems you have connected, and the platforms a product can be built for that have no connection yet.
const KINDS = { databricks: 'Databricks', snowflake: 'Snowflake', sqlite: 'SQLite file', csv: 'CSV folder' };
const OTHER = 'other';

async function connForm(c) {
  const kinds = await api('/connection-kinds');
  const kind0 = c.kind || 'databricks';
  const fieldsHtml = k => (kinds[k] || []).map(f => `<label class="f"><span>${esc(f.label)}${f.required ? ' *' : ''}</span><input data-cf="${f.key}" type="${f.secret ? 'password' : 'text'}" autocomplete="off" value="${esc((c.kind === k && c.config && c.config[f.key]) || '')}"></label>`).join('');
  const options = [...Object.entries(KINDS), ...(c.id || c.kind ? [] : [[OTHER, 'Other (code only, no connection)']])];
  return modal({ title: c.id ? `Edit platform: ${c.name}` : 'Add platform', wide: true,
    body: `<div class="grid g2"><label class="f"><span>Name *</span><input id="cn" value="${esc(c.name || '')}"></label>
      <label class="f"><span>Type</span><select id="ck" ${c.id ? 'disabled' : ''}>${options.map(([k, l]) => `<option value="${k}" ${k === kind0 ? 'selected' : ''}>${l}</option>`).join('')}</select></label></div>
      <div id="cbox">
      <div id="cfields">${fieldsHtml(kind0)}</div></div><div class="banner info small" id="cnote"></div>`,
    onMount: o => {
      const note = () => {
        const k = $('#ck', o).value;
        $('#cbox', o).hidden = k === OTHER;
        $('#cnote', o).innerHTML = k === OTHER ? 'For a system ProductForge cannot connect to. Save, then choose which SQL it uses.'
          : k === 'snowflake' || k === 'databricks' ? 'Needs the optional driver (start the app with <span class="mono">-Warehouses</span>). The app only reads, unless you deploy to it from Build. Secrets are stored in the app database and are never shown again.' : 'Local files on the machine running ProductForge.';
      };
      note(); $('#ck', o).onchange = () => { $('#cfields', o).innerHTML = fieldsHtml($('#ck', o).value); note(); };
    },
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => {
      const name = $('#cn', o).value.trim(), kind = $('#ck', o).value;
      if (!name) { $('#cn', o).focus(); return undefined; }
      if (kind === OTHER) return { name, kind };
      const cfg = {}; $$('[data-cf]', o).forEach(i => { cfg[i.dataset.cf] = i.value.trim(); });
      return { name, kind, role: 'any', read_only: true, config: cfg }; } }] });
}

export async function drawPlatforms(b, ctx) {
  b.innerHTML = '<div class="muted">Loading...</div>';
  const [d, conns] = await Promise.all([api('/platforms'), api('/connections')]);
  const dn = d.dialects, again = () => drawPlatforms(b, ctx);
  const typeForm = async p => {
    const base = p.dialect || 'postgres';
    const baseTypes = dialect => (d.platforms.find(x => x.id === dialect) || d.platforms[0]).types;
    const typeRows = (types, dialect) => d.logical_types.map(t => `<label class="f" style="margin:0"><span class="small">${t}</span><input data-ty="${t}" value="${esc(types[t] || '')}" placeholder="${esc(baseTypes(dialect)[t] || '')}"></label>`).join('');
    return modal({ title: p.id ? `Edit platform: ${p.name}` : 'Add platform (code only)', wide: true,
      body: `<div class="grid g2"><label class="f"><span>Name *</span><input id="pn" value="${esc(p.name || '')}"></label>
        <label class="f"><span>Id ${p.id ? '' : '(optional, made from the name)'}</span><input id="pi" value="${esc(p.id || '')}" ${p.id ? 'disabled' : ''} placeholder="e.g. synapse"></label></div>
        <div class="grid g2"><label class="f"><span>SQL dialect</span><select id="pd" ${p.builtin ? 'disabled' : ''}>${Object.entries(dn).map(([k, l]) => `<option value="${k}" ${k === base ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
        <div><label class="row" style="margin-top:26px"><input type="checkbox" id="pe" ${p.enabled !== false ? 'checked' : ''}> Enabled (offered when creating products)</label></div></div>
        <h4 style="margin:10px 0 4px">Column types</h4><div class="small muted" style="margin-bottom:4px">Leave a box empty to use the dialect's default shown in grey.</div>
        <div class="grid" style="grid-template-columns:repeat(4,1fr);gap:6px" id="tyg">${typeRows(p.types && p.id && !p.builtin ? p.types : (p.builtin ? p.types : {}), base)}</div>`,
      onMount: o => { const pd = $('#pd', o); if (pd) pd.onchange = () => { $$('[data-ty]', o).forEach(i => { i.placeholder = baseTypes(pd.value)[i.dataset.ty] || ''; }); }; },
      buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => {
        if (!$('#pn', o).value.trim()) { $('#pn', o).focus(); return undefined; }
        const types = {}; $$('[data-ty]', o).forEach(i => { if (i.value.trim()) types[i.dataset.ty] = i.value.trim(); });
        return { name: $('#pn', o).value.trim(), id: p.id || $('#pi', o).value.trim() || null, dialect: p.builtin ? p.dialect : $('#pd', o).value, enabled: $('#pe', o).checked, deploy: !!p.deploy, types }; } }] });
  };
  const where = c => String(c.config.path || c.config.account || c.config.server_hostname || '');
  const typeButtons = p => `<button class="btn sm ghost" data-e="${esc(p.id)}" title="Name, column types and whether products can choose it">Edit</button>${p.builtin ? '' : `<button class="btn sm ghost" data-d="${esc(p.id)}">Delete</button>`}`;
  const state = on => pill(on ? 'ok' : 'neutral', on ? 'enabled' : 'disabled');
  const connected = conns.map(c => `<tr><td class="bold"><i class="adm-dot" data-state="${c.id}" title="Not tested yet"></i> ${esc(c.name)}</td><td>${esc(KINDS[c.kind] || c.kind)}</td>
    <td class="mono small" title="${esc(where(c))}">${esc(where(c).split(/[\\/]/).pop())}</td>
    <td>${state(c.enabled)}</td>
    <td class="nowrap"><button class="btn sm" data-ct="${c.id}">${c.enabled ? 'Disable' : 'Enable'}</button> <button class="btn sm" data-test="${c.id}">Test</button> <button class="btn sm" data-ce="${c.id}">Edit</button> <button class="btn sm ghost" data-cd="${c.id}">Delete</button></td></tr>`);
  const unconnected = d.platforms.filter(p => !conns.some(c => c.kind === p.id)).map(p => `<tr><td class="bold">${esc(p.name)}</td><td>${esc(dn[p.dialect] || p.dialect)}</td>
    <td class="muted small">Not connected</td><td>${state(p.enabled)}</td>
    <td class="nowrap"><button class="btn sm" data-pt="${esc(p.id)}">${p.enabled ? 'Disable' : 'Enable'}</button> ${KINDS[p.id] ? `<button class="btn sm" data-connect="${esc(p.id)}">Connect</button> ` : ''}${typeButtons(p)}</td></tr>`);
  b.innerHTML = `<div class="row" style="margin-bottom:8px"><span class="muted small">Add each system once. A product picks its target platform when you create it; connected systems can be read in Source Discovery.</span><span class="sp"></span><button class="btn p" id="plAdd">Add platform</button></div>
    <table class="tbl"><thead><tr><th>Name</th><th>Type</th><th>Connection</th><th>Status</th><th></th></tr></thead><tbody>${connected.join('')}${unconnected.join('')}</tbody></table>
    ${d.platforms.some(p => conns.some(c => c.kind === p.id)) ? `<details style="margin-top:12px"><summary class="small muted" style="cursor:pointer">Advanced: column types of connected platforms</summary><div class="row wrap" style="gap:6px;margin-top:6px">${d.platforms.filter(p => conns.some(c => c.kind === p.id)).map(p => `<button class="btn sm" data-e="${esc(p.id)}">${esc(p.name)}</button>`).join('')}</div></details>` : ''}`;

  const addType = async seed => { const r = await typeForm(seed); if (r && await act(() => api('/platforms', { method: 'POST', body: r }), 'Platform added')) again(); };
  const addConn = async seed => {
    const r = await connForm(seed);
    if (!r) return;
    if (r.kind === OTHER) return addType({ name: r.name });
    if (await act(() => api('/connections', { method: 'POST', body: r }), 'Platform added. Use Test to check it.')) again();
  };
  $('#plAdd').onclick = () => addConn({});
  $$('[data-ct]', b).forEach(x => x.onclick = async () => {
    const c = conns.find(k => k.id === +x.dataset.ct), body = { name: c.name, kind: c.kind, platform: c.platform, role: c.role, config: c.config, read_only: !!c.read_only, enabled: !c.enabled };
    if (await act(() => api('/connections/' + c.id, { method: 'PUT', body }), c.enabled ? 'Disabled' : 'Enabled')) again();
  });
  $$('[data-pt]', b).forEach(x => x.onclick = async () => {
    const p = d.platforms.find(k => k.id === x.dataset.pt), body = { name: p.name, id: p.id, dialect: p.dialect, deploy: p.deploy, types: p.types, enabled: !p.enabled };
    if (await act(() => api('/platforms/' + p.id, { method: 'PUT', body }), p.enabled ? 'Disabled' : 'Enabled')) again();
  });
  $$('[data-connect]', b).forEach(x => x.onclick = () => { const p = d.platforms.find(k => k.id === x.dataset.connect); addConn({ kind: p.id, name: p.name }); });
  $$('[data-ce]', b).forEach(x => x.onclick = async () => { const c = conns.find(k => k.id === +x.dataset.ce); const r = await connForm(c); if (r && await act(() => api('/connections/' + c.id, { method: 'PUT', body: { ...r, enabled: !!c.enabled } }), 'Platform updated')) again(); });
  $$('[data-test]', b).forEach(x => x.onclick = async () => { x.disabled = true; x.textContent = 'Testing...'; const r = await act(() => api(`/connections/${x.dataset.test}/test`, { method: 'POST' })); x.disabled = false; x.textContent = 'Test'; if (r) { const s = $(`[data-state="${x.dataset.test}"]`, b); s.className = `adm-dot ${r.ok ? 'ok' : 'bad'}`; s.title = r.message; toast(r.message, r.ok ? '' : 'err'); } });
  $$('[data-cd]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Delete this connection?', 'Existing profiles keep their data.', 'Delete', true) && await act(() => api('/connections/' + x.dataset.cd, { method: 'DELETE' }), 'Deleted')) again(); });
  $$('[data-e]', b).forEach(x => x.onclick = async () => { const p = d.platforms.find(k => k.id === x.dataset.e); const r = await typeForm(p); if (r && await act(() => api('/platforms/' + p.id, { method: 'PUT', body: r }), 'Platform updated')) again(); });
  $$('[data-d]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Delete platform?', `Delete <b>${esc(x.dataset.d)}</b>? Products that use it must be moved first.`, 'Delete', true) && await act(() => api('/platforms/' + x.dataset.d, { method: 'DELETE' }), 'Platform deleted')) again(); });
}

export async function drawLlm(b, ctx) {
  b.innerHTML = '<div class="muted">Loading...</div>';
  const d = await api('/llm-providers');
  b.innerHTML = `<div class="banner ${d.active === 'offline' ? 'info' : 'ok'}">AI mode now: <b>${esc(d.mode)}</b>. ${d.active === 'offline' ? 'Rules and heuristics only. Nothing leaves this machine.' : 'Only metadata (names and types) is sent unless sample values are allowed in Settings.'}</div>
    <div class="row" style="margin:10px 0"><span class="muted small">Keys are masked once saved. A key is stored in the app database as text, so prefer the environment variable option on shared servers.</span><span class="sp"></span>
    ${d.active !== 'offline' ? '<button class="btn" id="lOff">Use offline (rules only)</button>' : ''}<button class="btn p" id="lAdd">Add provider</button></div>
    <table class="tbl"><thead><tr><th>Name</th><th>Kind</th><th>Model</th><th>Endpoint</th><th>Key</th><th>Status</th><th></th></tr></thead><tbody>
    ${d.providers.map(p => `<tr><td class="bold">${esc(p.name)} ${d.active === p.id ? '<span class="pill ok">in use</span>' : ''}</td><td>${esc(d.kinds[p.kind] || p.kind)}</td><td>${esc(p.model || '-')}</td><td class="mono small" style="max-width:200px;overflow-wrap:anywhere">${esc(p.endpoint || 'default')}</td>
      <td>${p.has_key ? 'saved (hidden)' : p.api_key_env ? `env ${esc(p.api_key_env)}` : '<span class="muted">none</span>'}</td><td>${p.enabled ? pill('ok', 'enabled') : pill('neutral', 'disabled')}</td>
      <td style="white-space:nowrap">${d.active !== p.id && p.enabled ? `<button class="btn sm p" data-u="${esc(p.id)}">Use</button> ` : ''}<button class="btn sm" data-test="${esc(p.id)}">Test</button> <button class="btn sm" data-e="${esc(p.id)}">Edit</button> <button class="btn sm ghost" data-d="${esc(p.id)}">Delete</button></td></tr>`).join('')
      || '<tr><td colspan="7" class="muted">No providers yet. Add one to let the AI summarise requirements, describe columns and suggest extra quality rules.</td></tr>'}</tbody></table>`;
  const form = p => modal({ title: p.id ? `Edit provider: ${p.name}` : 'Add LLM provider', wide: true,
    body: `<div class="grid g2"><label class="f"><span>Name *</span><input id="ln" value="${esc(p.name || '')}" placeholder="e.g. Claude production"></label>
      <label class="f"><span>Kind</span><select id="lk">${Object.entries(d.kinds).map(([k, l]) => `<option value="${k}" ${k === (p.kind || 'claude') ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></label></div>
      <div class="grid g2"><label class="f"><span>Model</span><input id="lm" value="${esc(p.model || '')}" placeholder="claude-sonnet-5-5, gpt-4o, llama3"></label>
      <label class="f"><span>Endpoint (empty = the provider's default; required for Azure)</span><input id="le" value="${esc(p.endpoint || '')}"></label></div>
      <div class="grid g2"><label class="f"><span>API key ${p.has_key ? '(saved; leave as is to keep it)' : ''}</span><input id="lkey" type="password" autocomplete="off" value="${p.has_key ? '********' : ''}"></label>
      <label class="f"><span>Or the name of an environment variable that holds the key</span><input id="lenv" value="${esc(p.api_key_env || '')}" placeholder="ANTHROPIC_API_KEY"></label></div>
      <label class="row"><input type="checkbox" id="len" ${p.enabled !== false ? 'checked' : ''}> Enabled</label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => {
      if (!$('#ln', o).value.trim()) { $('#ln', o).focus(); return undefined; }
      return { name: $('#ln', o).value.trim(), kind: $('#lk', o).value, model: $('#lm', o).value.trim(), endpoint: $('#le', o).value.trim(), api_key: $('#lkey', o).value, api_key_env: $('#lenv', o).value.trim(), enabled: $('#len', o).checked }; } }] });
  const again = () => drawLlm(b, ctx);
  $('#lAdd').onclick = async () => { const r = await form({}); if (r && await act(() => api('/llm-providers', { method: 'POST', body: r }), 'Provider added. Use Test to check the key.')) again(); };
  if ($('#lOff')) $('#lOff').onclick = async () => { if (await act(() => api('/llm-active', { method: 'PUT', body: { id: 'offline' } }), 'Now offline (rules only)')) { again(); } };
  $$('[data-e]', b).forEach(x => x.onclick = async () => { const p = d.providers.find(k => k.id === x.dataset.e); const r = await form(p); if (r && await act(() => api('/llm-providers/' + p.id, { method: 'PUT', body: r }), 'Provider updated')) again(); });
  $$('[data-d]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Delete provider?', 'Its saved key is removed. If it was in use the app goes back to offline.', 'Delete', true) && await act(() => api('/llm-providers/' + x.dataset.d, { method: 'DELETE' }), 'Deleted')) again(); });
  $$('[data-u]', b).forEach(x => x.onclick = async () => { if (await act(() => api('/llm-active', { method: 'PUT', body: { id: x.dataset.u } }), 'Provider in use')) again(); });
  $$('[data-test]', b).forEach(x => x.onclick = async () => { x.disabled = true; x.textContent = 'Testing...'; const r = await act(() => api(`/llm-providers/${x.dataset.test}/test`, { method: 'POST' })); x.disabled = false; x.textContent = 'Test'; if (r) toast(r.message, r.ok ? '' : 'err'); });
}
