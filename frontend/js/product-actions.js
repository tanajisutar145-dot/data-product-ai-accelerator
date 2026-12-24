// Edit and delete a data product (shared by Home and the product Overview).
import { api, esc, $, act, modal } from './lib.js';

export async function editProduct(p) {
  const [packs, d] = await Promise.all([api('/templates'), api('/products/' + p.id)]);
  const r = await modal({
    title: `Edit product: ${p.name}`, wide: true,
    body: `<label class="f"><span>Name *</span><input id="pn" value="${esc(p.name)}"></label>
      <label class="f"><span>Description</span><textarea id="pd" rows="3">${esc(p.description || '')}</textarea></label>
      <div class="grid g2"><label class="f"><span>Target platform</span><select id="pp">${Object.entries(d.platforms).map(([k, v]) => `<option value="${k}" ${k === p.target_platform ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>
      <label class="f"><span>Template pack</span><select id="pk">${packs.map(x => `<option value="${esc(x.id)}" ${x.id === p.template_pack ? 'selected' : ''}>${esc(x.name || x.id)}</option>`).join('')}</select></label></div>
      <div class="banner warn small">Changing the platform or template pack does not change approved work. Open the Physical stage and regenerate the DDL for a new platform.</div>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, collect: o => { const n = $('#pn', o).value.trim(); if (!n) { $('#pn', o).focus(); return undefined; } return { name: n, description: $('#pd', o).value, target_platform: $('#pp', o).value, template_pack: $('#pk', o).value }; } }],
  });
  if (!r) return false;
  return !!(await act(() => api('/products/' + p.id, { method: 'PUT', body: r }), 'Product updated'));
}

export async function deleteProduct(p) {
  const r = await modal({
    title: `Delete product: ${p.name}`,
    body: `<div class="banner err"><div><b>This cannot be undone.</b> All stage versions, answers, comments, approvals and deployment records of this product are removed. The audit log keeps a record that it was deleted.</div></div>
      <p class="small muted">Tables already deployed to a target system are <b>not</b> dropped. Remove them there if you no longer need them.</p>
      <label class="f"><span>Type the product name (<b>${esc(p.name)}</b>) to confirm</span><input id="pc" autocomplete="off"></label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Delete product', danger: true, collect: o => ($('#pc', o).value.trim() === p.name ? { ok: true } : undefined) }],
  });
  if (!r) return false;
  return !!(await act(() => api('/products/' + p.id, { method: 'DELETE' }), 'Product deleted'));
}

export async function createProduct(go) {
  const packs = await api('/templates');
  const pls = (await api('/platforms')).platforms.filter(x => x.enabled);
  const r = await modal({
    title: 'New data product', body: `<label class="f"><span>Name</span><input id="npn" placeholder="e.g. Patient 360"></label><label class="f"><span>Description</span><textarea id="npd" rows="2"></textarea></label>
      <div class="grid g2" style="grid-template-columns:1fr 1fr"><label class="f"><span>Target platform</span><select id="npp">${pls.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select></label>
      <label class="f"><span>Model style</span><select id="nps"><option value="kimball">Kimball (dimensional)</option></select></label></div>
      <label class="f"><span>Template pack</span><select id="npk">${packs.filter(p => p.valid).map(p => `<option value="${esc(p.id)}">${esc(p.name)} v${esc(p.version)}</option>`).join('')}</select></label>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, collect: o => { const n = $('#npn', o).value.trim(); if (!n) { $('#npn', o).focus(); return undefined; } return { name: n, description: $('#npd', o).value, target_platform: $('#npp', o).value, model_style: $('#nps', o).value, template_pack: $('#npk', o).value }; } }],
  });
  if (!r) return;
  const p = await act(() => api('/products', { method: 'POST', body: r }), 'Product created');
  if (p) go('#/products/' + p.id + '/intake');
}
