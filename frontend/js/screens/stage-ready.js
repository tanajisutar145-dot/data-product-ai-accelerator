// The "not started" screen of a phase: what you will get, what it is built from, and what happens next.
import { esc } from '../lib.js';

const NAME = { intake: 'Intake', sources: 'Source Discovery', model: 'Data model', quality: 'Data quality', contract: 'Data contract', build: 'Build' };
const PHASE = {
  intake: { title: 'Start with the requirement document', lead: 'The AI Agent reads your document and drafts the requirements for', from: [],
    cards: [['Smart extraction', 'Objective, user stories, entities and measures'], ['Gap detection', 'Questions about anything missing'], ['Traceability', 'Each item links to its source paragraph']] },
  sources: { title: 'Ready for AI source discovery', lead: 'The AI Agent explores your sources and matches them to', from: ['intake'],
    cards: [['Smart profiling', 'Columns, data types and links between tables'], ['Auto-tagging', 'PII and PHI columns detected and tagged'], ['Suggested mapping', 'Extend, reuse or create a table for each entity']] },
  model: { title: 'Ready for AI model design', lead: 'The AI Agent designs the data model for', from: ['intake', 'sources'],
    cards: [['Suggested entities', 'Tables, columns and keys'], ['History', 'Which changes are kept over time'], ['Diagrams', 'Entity diagrams and design decisions']] },
  quality: { title: 'Ready for AI quality rules', lead: 'The AI Agent recommends quality rules for', from: ['sources', 'model'],
    cards: [['Recommended rules', 'Keys, mandatory columns, ranges and codes'], ['Severity', 'What warns and what stops a load'], ['Your review', 'Accept, edit or reject each rule']] },
  contract: { title: 'Ready for AI contract drafting', lead: 'The AI Agent drafts the data contract for', from: ['model', 'quality'],
    cards: [['Terms', 'Owner, freshness, access and usage'], ['Schema', 'Every table and column, with sensitive data tags'], ['Standard format', 'ODCS contract file']] },
  build: { title: 'Ready for AI-assisted build', lead: 'The AI Agent generates the code for', from: ['model', 'quality', 'contract'],
    cards: [['Generated tables', 'Create scripts and a rollback script'], ['Generated pipelines', 'Load code for each table'], ['Quality', 'Checks and tests inside the pipelines']] },
  publish: { title: 'Ready for AI release preparation', lead: 'The AI Agent assembles the release of', from: ['contract', 'build'],
    cards: [['Release pack', 'Listing, contract and release notes'], ['Checklist', 'What to do to take it live'], ['Catalog', 'Listed in Product Catalog once approved']] },
};

// actions: the buttons of this phase (HTML); '' when the screen already shows them elsewhere
export function ready(st, actions) {
  const p = PHASE[st.stage], prod = st.prod;
  const approved = k => (prod.stages || []).some(x => x.stage === k && (x.status === 'approved' || x.status === 'locked') && (x.version || x.approved_version));
  const platform = st.stage === 'build' ? (prod.platforms || {})[prod.target_platform] || prod.target_platform : '';
  return `<div class="ready">
    <span class="ready-ai">&#10022; ProductForge AI Agent</span>
    <h3>${p.title}</h3>
    <p class="muted">${p.lead} <b>${esc(prod.name)}</b>${platform ? ` on <b>${esc(platform)}</b>` : ''}</p>
    <div class="ready-cards">${p.cards.map(([h, t]) => `<div><b>${h}</b><span>${t}</span></div>`).join('')}</div>
    ${p.from.length ? `<div class="ready-from"><span class="muted">Built from:</span>${p.from.map(k => `<span class="pill ${approved(k) ? 'ok' : 'neutral'}" title="${approved(k) ? 'Approved' : 'Not approved yet'}">${approved(k) ? '&#10003; ' : ''}${NAME[k]}</span>`).join('')}</div>` : ''}
    ${actions ? `<div class="ready-actions">${actions}</div>` : ''}
    <div class="ready-next"><span>1 ${st.stage === 'intake' ? 'Answer questions' : 'Review'}</span><i>&rarr;</i><span>2 You approve</span><i>&rarr;</i><span>3 ${st.stage === 'publish' ? 'Published' : st.stage === 'build' ? 'Sync to Git' : 'Next phase opens'}</span></div>
  </div>`;
}
