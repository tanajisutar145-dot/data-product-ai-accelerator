// Stage 5: Build. One approval. Tabs: Design input, Physical data model, Data pipeline, Generated files, Deployment bundle. Deploying and running happen on the platform.
// All generated files are listed on Overview; a button on another tab opens its file in a popup.
import { esc, $, $$, confirmBox } from '../../lib.js';
import { mountFiles, openFiles } from '../../files-dialog.js';
import * as T from './tables.js';
import * as P from './pipelines.js';
import * as BD from './build-design.js';
import * as DB from './deploy-bundle.js';

export const exportFormats = [['Whole build stack (ZIP)', 'zip'], ['DDL script (.sql)', 'ddl'], ['Build (JSON)', 'json']];
export const generateLabel = 'Generate build';
export const emptyText = 'The AI creates the tables for your platform (DDL with a rollback script), maps every source column to them and writes the load code, the quality checks and the tests. You review all of it together, approve once, then sync the files to Git.';
export const sections = [['design', 'Design input'], ['tables', 'Physical data model'], ['pipelines', 'Data pipeline'], ['overview', 'Generated files'], ['bundle', 'Deployment bundle']];
export const noFilesTab = true;                       // files live inside each tab
let sec = sessionStorage.getItem('pf_build_tab');
if (!sections.some(s => s[0] === sec)) sec = 'design';
export const section = () => sec;
export const setSection = k => { sec = k; sessionStorage.setItem('pf_build_tab', k); };

// The groups offered on Overview.
const TABLE_FILES = ['tables.yaml', 'ddl.sql', 'rollback.sql', 'deploy.sql'];
const isOrch = n => n === 'pipeline-manifest.yaml' || n.startsWith('orchestration/') || n === 'schedule.txt';
const GROUPS = [['all', 'All files', () => true], ['tables', 'Tables', n => TABLE_FILES.includes(n)], ['pipelines', 'Pipeline code', n => !TABLE_FILES.includes(n) && n !== 'plan.json' && !isOrch(n)],
  ['orch', 'Orchestration', isOrch]];
let group = 'all';

// The Tables and Pipelines screens were written for stages of their own, so they get their part of the content as if it were the whole.
const sub = st => ({ ...st, content: sec === 'tables' || sec === 'pipelines' ? st.content[sec] : st.content });

// One line that says what the build holds.
function status(st) {
  const c = st.content, todo = c.pipelines.mappings.reduce((a, x) => a + x.todo, 0);
  const bit = (t, tone) => `<span class="small" ${tone ? `style="color:var(--${tone})"` : ''}>${t}</span>`;
  const parts = [bit(`${c.tables.objects.length} tables`), bit(`${c.pipelines.files.length} files`)];
  if (todo) parts.push(bit(`${todo} TODO`, 'orange'));
  return `<div class="row wrap" style="gap:6px 10px;margin:2px 0 10px">${parts.join('<span class="muted">&middot;</span>')}</div>`;
}

const filesHost = (title, hint) => `<div class="row" style="margin:18px 0 6px"><h3 style="margin:0">${title}</h3><span class="muted small">${hint}</span></div><div id="bfHost"></div>`;

function overview(st) {
  const c = st.content, names = c.pipelines.files.map(f => f.name).concat(['tables.yaml', 'ddl.sql', 'rollback.sql', 'deploy.sql', 'plan.json', 'source-to-target.yaml']);
  const n = f => names.filter(f).length;
  return `<div class="row wrap" style="gap:8px;margin-bottom:4px">${GROUPS.map(([k, l, f]) => `<span class="chip ${group === k ? 'on' : ''}" data-g="${k}">${l} <span class="muted">${n(f)}</span></span>`).join('')}</div>`
    + filesHost('Generated files', 'Pick a file to read it. You can edit, validate and save it here, or press Export for the whole stack as a ZIP.');
}

export function center(st) {
  if (sec === 'design') return BD.view(st);
  if (sec === 'bundle') return DB.view(st);
  const head = status(st);
  if (sec === 'overview') return head + overview(st);
  return head + ({ tables: T, pipelines: P })[sec].center(sub(st));
}

let onOpen = null;
export async function bind(st) {
  if (sec === 'design') return BD.bind(st);
  if (sec === 'bundle') return DB.bind(st);
  if (sec !== 'overview') await ({ tables: T, pipelines: P })[sec].bind(sub(st));
  if (sec === 'overview') {
    const mount = async () => { st.files = await mountFiles($('#bfHost'), st, null, '64vh', (GROUPS.find(g => g[0] === group) || GROUPS[0])[2]); };
    await mount();
    $$('[data-g]').forEach(e => e.onclick = async () => {
      if (st.files && st.files.dirty() && !(await confirmBox('Discard your changes?', 'The open file has changes that are not saved.', 'Discard', true))) return;
      group = e.dataset.g; $$('[data-g]').forEach(x => x.classList.toggle('on', x === e)); await mount();
    });
  }
  // buttons on the tabs ask for a file: show it in a popup, or go to the list on Overview
  if (onOpen) window.removeEventListener('pf-open-file', onOpen);
  onOpen = ev => {
    if (ev.detail) openFiles(st, ev.detail);
    else { setSection('overview'); st.ctx.reload(); }
  };
  window.addEventListener('pf-open-file', onOpen);
}

// Problems for the To do box. A file named by a problem opens; anything else is fixed in the mapping.
export const todos = st => (st.content.pipelines.validation || []).map(v => ({ level: v.level, ref: v.where, msg: v.message }));
export function openTodo(ref, st) {
  openFiles(st, st.content.pipelines.files.some(f => f.name === ref) ? ref : 'source-to-target.yaml');
  return true;
}
