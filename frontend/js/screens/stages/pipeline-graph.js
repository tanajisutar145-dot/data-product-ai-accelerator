// Build > Data pipeline > Graph: the run order as a diagram, left to right, with the code of the selected task beside it.
// The dependencies are the ones in pipeline-manifest.yaml: facts, links and satellites wait for the other loads; checks wait for every load.
import { esc, $, $$, toast, codeBlock, modal } from '../../lib.js';

const LATE = ['fact', 'link', 'satellite'];
const W = 148, H = 26, GAPX = 36, GAPY = 18, TOP = 22;
let lang = 'sql';

function graph(c) {
  const late = c.mappings.filter(m => LATE.includes(m.type)), early = c.mappings.filter(m => !LATE.includes(m.type));
  const srcs = [...new Set(c.mappings.flatMap(m => m.sources.map(s => `${s.system}.${s.table}`)))];
  const made = c.silver || [], of = stage => made.filter(x => x.stage === stage);
  const via = new Map(made.map(x => [`${x.system}.${x.table}`, x]));          // the last layer built for each source
  of('silver').forEach(x => via.set(`${x.system}.${x.table}`, x));
  const column = stage => of(stage).map(x => ({ id: x.id, label: x.name || `${x.table}_${stage}`, kind: stage, s: x }));
  const cols = [['Sources', srcs.map(s => ({ id: 'src:' + s, label: s, kind: 'src' }))],
    ['Bronze', column('bronze')],
    ['Silver', column('silver')],
    [made.length ? 'Gold: dimensions' : 'Dimensions', early.map(m => ({ id: m.target, label: m.target, kind: 'load', m }))],
    [made.length ? 'Gold: facts' : 'Facts', late.map(m => ({ id: m.target, label: m.target, kind: 'load', m }))],
    ].filter(x => x[1].length);
  const rows = Math.max(...cols.map(x => x[1].length)), height = TOP + rows * (H + GAPY) + 20;       // room for the button under the last box
  const nodes = {};
  cols.forEach(([, list], i) => {
    const top = TOP + (height - TOP - list.length * (H + GAPY)) / 2;
    list.forEach((n, k) => { nodes[n.id] = { ...n, x: i * (W + GAPX) + 2, y: top + k * (H + GAPY) }; });
  });
  const edges = [];
  made.forEach(x => { const before = x.stage === 'silver' && of('bronze').find(b => b.system === x.system && b.table === x.table); edges.push([before ? before.id : `src:${x.system}.${x.table}`, x.id]); });
  c.mappings.forEach(m => m.sources.forEach(s => { const k = `${s.system}.${s.table}`; edges.push([via.get(k)?.id || 'src:' + k, m.target]); }));
  late.forEach(f => early.forEach(d => edges.push([d.target, f.target])));
  return { cols, nodes, edges, width: cols.length * (W + GAPX) - GAPX + 4, height };
}

// everything that runs before or after the selected box
function chain(edges, id) {
  const on = new Set([id]);
  for (const [from, to] of [[1, 0], [0, 1]]) {
    const todo = [id];
    while (todo.length) { const n = todo.pop(); edges.forEach(e => { if (e[from] === n && !on.has(e[to])) { on.add(e[to]); todo.push(e[to]); } }); }
  }
  return on;
}

// one function out of the generated Python file
function pyFunction(text, name) {
  const lines = text.split('\n'), i = lines.findIndex(l => l.startsWith(`def ${name}(`));
  if (i < 0) return '';
  let j = i + 1;
  while (j < lines.length && (!lines[j].trim() || /^\s/.test(lines[j]))) j++;
  return lines.slice(i, j).join('\n').trimEnd();
}

function codeFor(c, id) {
  const file = n => c.files.find(f => f.name === n);
  const sv = (c.silver || []).find(x => x.id === id);
  if (sv && sv.owner) return codeFor(c, sv.owner);         // its section is in that table's file
  if (sv) {
    const out = file(sv.file) ? [{ key: 'sql', label: 'SQL', file: sv.file, text: file(sv.file).content }] : [];
    for (const [n, label] of [['pipeline_pyspark.py', 'PySpark'], ['pipeline_snowpark.py', 'Snowpark']]) { const f = file(n), body = f && pyFunction(f.content, id); if (body) out.push({ key: n, label, file: n, text: body }); }
    return out;
  }
  const out = [], sql = c.files.find(f => f.name.startsWith('sql/') && f.name.endsWith(`_${id}.sql`) && /^sql\/\d+_/.test(f.name) && f.name.replace(/^sql\/\d+_/, '') === `${id}.sql`);
  if (sql) out.push({ key: 'sql', label: 'SQL', file: sql.name, text: sql.content });
  for (const [n, label] of [['pipeline_pyspark.py', 'PySpark'], ['pipeline_snowpark.py', 'Snowpark']]) {
    const f = file(n), body = f && pyFunction(f.content, `load_${id}`);
    if (body) out.push({ key: n, label, file: n, text: body });
  }
  return out;
}

export function draw(box, st, selected, select) {
  const c = st.content, g = graph(c), sel = g.nodes[selected] ? selected : c.mappings[0]?.target, on = chain(g.edges, sel), node = g.nodes[sel];
  const edited = new Set(c.edited_files || []);
  const paths = g.edges.map(([a, b]) => {
    const p = g.nodes[a], q = g.nodes[b]; if (!p || !q) return '';
    const x1 = p.x + W, y1 = p.y + H / 2, x2 = q.x, y2 = q.y + H / 2;
    return `<path class="dag-edge ${on.has(a) && on.has(b) ? 'on' : ''}" d="M${x1},${y1} C${x1 + GAPX / 2},${y1} ${x2 - GAPX / 2},${y2} ${x2},${y2}"/>`;
  }).join('');
  const boxes = Object.values(g.nodes).map(n => {
    const todo = n.m?.todo || 0, hand = n.kind === 'load' && codeFor(c, n.id).some(x => edited.has(x.file));
    const label = n.label.length > 22 ? n.label.slice(0, 21) + '…' : n.label;
    return `<g class="dag-node ${n.kind} ${(c.gold_used || []).includes(n.id) ? 'asis' : ''} ${n.m && LATE.includes(n.m.type) ? 'late' : ''} ${n.id === sel ? 'sel' : ''} ${on.has(n.id) ? '' : 'dim'}" data-n="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.label)}${todo ? `, ${todo} TODO` : ''}">
      <title>${esc(n.label)}${hand ? ' (edited by hand)' : ''}</title><rect x="${n.x}" y="${n.y}" width="${W}" height="${H}" rx="6"/><text x="${n.x + 8}" y="${n.y + 17}">${esc(label)}${hand ? ' ✎' : ''}</text>
      ${todo ? `<circle cx="${n.x + W - 12}" cy="${n.y + 6}" r="8" class="dag-todo"/><text class="dag-n" x="${n.x + W - 12}" y="${n.y + 10}">${todo}</text>` : ''}</g>`;
  }).join('');
  const hasCode = node.kind !== 'src' && codeFor(c, sel).length > 0;
  const chip = hasCode ? (() => {
    const n = g.nodes[sel], w = 96, x = n.x + (W - w) / 2, y = n.y + H + 1;
    return `<g class="dag-chip" id="dagChip" tabindex="0" role="button" aria-label="View code of ${esc(n.label)}"><rect x="${x}" y="${y}" width="${w}" height="18" rx="9"/><text x="${x + w / 2}" y="${y + 13}">&lt;/&gt; View code</text></g>`;
  })() : '';
  const heads = g.cols.map(([t], i) => `<text class="dag-head" x="${i * (W + GAPX) + 4}" y="14">${t}</text>`).join('');

  const waits = g.edges.filter(e => e[1] === sel && !e[0].startsWith('src:')).map(e => e[0]).join(', ') || 'nothing';
  const about = node.kind === 'src' ? 'Source table'
    : node.kind === 'bronze' ? 'Copy of the source as it is'
    : node.kind === 'silver' ? `Cleaned copy &middot; ${node.s.rules?.length ? `${node.s.rules.length} rule(s) set rows aside` : 'duplicates removed only'}`
    : (c.gold_used || []).includes(sel) ? 'Already gold: used as it is, no load code'
    : `${node.m ? `${esc(node.m.action || '')} &middot; merge on ${esc(node.m.key || '-')} &middot; ` : ''}Waits for: ${esc(waits)}`;
  const keep = $('.dag-svg', box)?.scrollLeft || 0;
  box.innerHTML = `<div class="row wrap dag-bar"><button class="btn p" id="dagAll">&#10530; View pipeline</button><button class="btn p" id="dagView" ${hasCode ? '' : 'disabled title="No code for this box. Select a load or the checks box."'}>&lt;/&gt; View code</button>
    <span><b>${esc(node.label)}</b> <span class="small muted">${about}</span></span></div>
    <div class="dag"><div class="dag-svg"><svg width="${g.width}" height="${g.height}" viewBox="0 0 ${g.width} ${g.height}" role="group" aria-label="Pipeline run order">${heads}${paths}${boxes}${chip}</svg></div></div>`;
  $('.dag-svg', box).scrollLeft = keep;
  const pick = id => { select(id); draw(box, st, id, select); };
  $$('[data-n]', box).forEach(e => { e.onclick = () => pick(e.dataset.n); e.onkeydown = k => { if (k.key === 'Enter' || k.key === ' ') { k.preventDefault(); pick(e.dataset.n); $(`[data-n="${CSS.escape(e.dataset.n)}"]`, box)?.focus(); } }; });
  const open = () => viewCode(st, sel, node.label);
  $('#dagView', box).onclick = open;
  $('#dagAll', box).onclick = () => viewAll($('.dag-svg svg', box));
  const c2 = $('#dagChip', box);
  if (c2) { c2.onclick = open; c2.onkeydown = k => { if (k.key === 'Enter' || k.key === ' ') { k.preventDefault(); open(); } }; }
}

// The whole pipeline in one large popup, scaled to fit. A picture only: the boxes do nothing here.
function viewAll(svg) {
  const copy = svg.cloneNode(true);
  copy.querySelector('#dagChip')?.remove();
  copy.querySelectorAll('[data-n]').forEach(e => ['data-n', 'tabindex', 'role'].forEach(a => e.removeAttribute(a)));
  copy.setAttribute('width', '100%');
  copy.setAttribute('height', '100%');
  modal({
    title: 'Pipeline run order', xl: true,
    body: '<div class="dag-svg dag-full"></div>',
    buttons: [{ label: 'Close', value: null }],
    onMount: o => $('.dag-full', o).appendChild(copy),
  });
}

// The code of one task in a popup, with a switch when it exists in more than one language.
function viewCode(st, id, title) {
  const all = codeFor(st.content, id);
  let edit = null;
  modal({
    title, wide: true,
    body: `${all.length > 1 ? `<div class="views" id="dagLang" style="margin-bottom:8px">${all.map(x => `<span data-l="${esc(x.key)}">${esc(x.label)}</span>`).join('')}</div>` : ''}<div class="small mono muted" id="dagFile"></div><div id="dagCode" style="max-height:60vh;overflow:auto"></div>
      <div class="row" style="gap:6px;margin-top:8px"><button class="btn sm" id="dagCopy">Copy</button><button class="btn sm" id="dagEdit">${st.editable ? 'Edit file' : 'Open file'}</button></div>`,
    buttons: [{ label: 'Close', value: null }],
    onMount: o => {
      const show = () => {
        const cur = all.find(x => x.key === lang) || all[0];
        $('#dagFile', o).textContent = cur.file;
        $('#dagCode', o).innerHTML = codeBlock(cur.text);
        $$('[data-l]', o).forEach(x => x.classList.toggle('on', x.dataset.l === cur.key));
        $('#dagCopy', o).onclick = async () => { await navigator.clipboard.writeText(cur.text); toast('Copied'); };
        edit = cur.file;
      };
      $$('[data-l]', o).forEach(x => x.onclick = () => { lang = x.dataset.l; show(); });
      $('#dagEdit', o).onclick = () => { $$('button', o).find(b => b.textContent.trim() === 'Close').click(); window.dispatchEvent(new CustomEvent('pf-open-file', { detail: edit })); };
      show();
    },
  });
}
