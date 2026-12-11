# ProductForge UI specification

Editable specification of every screen, derived from [product-design.md](../../product-design.md). Section numbers below (`req`) refer to that document.

## Why this format

The spec is **YAML files in Git, with ASCII wireframes inside them**, plus this README.

| Need | How this format meets it |
|---|---|
| Easy to edit by anyone | Plain text in any editor; no design tool licence |
| Review and history | Normal pull requests and diffs; every change is traceable |
| Stays in step with the design | Same repo as `product-design.md`; each screen lists the `req` sections it implements |
| Usable by developers and AI | Structured fields (regions, actions, API calls, rules, states) can be read by people and by code generators; React components map one-to-one to `regions` and `components` |
| Layout still visible | Each screen has a `wireframe` block that renders anywhere, with no image to regenerate |

Alternatives considered: Figma (good visuals, but not diffable, needs licences, drifts from the design doc), Word (hard to diff, not machine-readable), plain Markdown (readable but loosely structured). Pixel-level visual design can be added later in Figma and linked from a screen with a `figma:` field; this spec stays the source for behaviour.

## Layout

```
docs/ui-spec/
  README.md                 this file: conventions, index, coverage
  00-foundations.yaml       shell, navigation, roles, states, shared components, tokens
  01-enterprise-ui-standards.yaml  what makes it feel like an enterprise product: chrome, command palette,
                            data grid, widgets, shortcuts, personalisation, performance targets
  prototype/home.html       clickable HTML prototype of the home screen (open in a browser)
  screens/
    01-login.yaml ... 16-audit-and-pack.yaml
```

## Enterprise look and feel

[01-enterprise-ui-standards.yaml](01-enterprise-ui-standards.yaml) is the rich-UI standard that applies to every screen: breadcrumbs and status bar, command palette (Ctrl+K), a full data grid (saved views, bulk actions, inline edit, density, pinned columns, export), KPI tiles with trends, timelines, split panes, diff viewer, diagram canvas tools, keyboard shortcuts, autosave and undo, AI affordances (confidence, Why, accept-all-high-confidence), dark theme and performance targets.

[prototype/home.html](prototype/home.html) shows it for the home screen. Open it in a browser: select rows to see the bulk bar, click a row for the detail drawer, press Ctrl+K for the command palette, use Density and Theme to switch.

## How to edit

1. Change the YAML file for the screen (or `00-foundations.yaml` for anything shared).
2. Keep ids stable (`S05`, `QuestionsPanel`); other files refer to them.
3. If behaviour changes the design, update `product-design.md` too, then adjust `req`.
4. Check it parses:

```powershell
python -c "import yaml,glob; [yaml.safe_load(open(f,encoding='utf-8')) for f in glob.glob('docs/ui-spec/**/*.yaml',recursive=True)]; print('ok')"
```

## Screen file keys

| Key | Meaning |
|---|---|
| `id`, `title`, `route` | Identity and URL |
| `req` | Design-doc sections implemented |
| `purpose`, `roles` | Why it exists; who can view, edit, comment, approve |
| `wireframe` | ASCII layout |
| `regions` | Areas of the screen and the components in them |
| `actions` | Buttons and commands: label, role, effect, API call, confirm, disabled rules |
| `states` | Empty, loading, error and special states |
| `rules` | Behaviour that must hold |
| `open_decisions` | Choices still to be made |

## Screen index

| Id | Screen | Route | Design sections |
|---|---|---|---|
| S01 | [Sign in](screens/01-login.yaml) | `/login` | 3, 15 |
| S02 | [Workspace home](screens/02-home-products.yaml) | `/` | 8, 14 |
| S03 | [Asset catalog](screens/03-asset-catalog.yaml) | `/catalog` | 6, 8 |
| S04 | [Product overview](screens/04-product-overview.yaml) | `/products/{id}` | 4, 9, 14 |
| S05 | [Stage 0 Intake](screens/05-stage0-intake.yaml) | `/products/{id}/intake` | 4 |
| S06 | [Stage 1 Profiling](screens/06-stage1-profiling.yaml) | `/products/{id}/profiling` | 4, 10, 11 |
| S07 | [Stage 2 Mapping](screens/07-stage2-mapping.yaml) | `/products/{id}/mapping` | 4, 6 |
| S08 | [Stage 3 Model](screens/08-stage3-model.yaml) | `/products/{id}/model` | 4, 5, 7, 10 |
| S09 | [Stage 4 Physical (DDL)](screens/09-stage4-physical.yaml) | `/products/{id}/physical` | 4, 11 |
| S10 | [Stage 5 Build](screens/10-stage5-build.yaml) | `/products/{id}/build` | 4, 15 |
| S11 | [Stage 6 Contract](screens/11-stage6-contract.yaml) | `/products/{id}/contract` | 4, 5 |
| S12 | [Approval inbox](screens/12-approval-inbox.yaml) | `/inbox` | 9, 14 |
| S13 | [Diff and versions](screens/13-diff-view.yaml) | `/artifacts/{id}/diff` | 9, 14 |
| S14 | [Template packs](screens/14-templates.yaml) | `/templates` | 7, 7.1 |
| S15 | [Admin](screens/15-admin.yaml) | `/admin` | 3, 6, 10, 11, 15 |
| S16 | [Audit log and engagement pack](screens/16-audit-and-pack.yaml) | `/audit`, `/products/{id}/pack` | 9, 15, 17 |

## Coverage of the design requirements

| Design requirement | Where in the UI |
|---|---|
| Six gated stages with approval | Stage screens S05 to S11, stepper, `artifact_states` and approval rules in foundations, S12 |
| Requirement doc in (Word, PDF, text) | S05 upload, document viewer, citations |
| Source profiling, PHI/PII tagging, relevance | S06 |
| Raw dataset mapping as YAML or JSON | S07 grid, YAML and JSON views |
| Existing-table reuse / extend / create | S07 decision column, S03 catalog, ReuseBadge |
| Data model with UML, DBML, XMI and other formats | S08 tabs and Export menu |
| Edit, review, approve | Inline editing, CommentThread, S12, S13 |
| Physical model DDL | S09 |
| Push to data platform, dry-run, approval per environment, rollback | S10 |
| Data contract in open format plus YAML | S11 |
| AI asks questions at every phase | QuestionsPanel on S05 to S11, routed questions in S12, question mode in S15 |
| Copilot chat with diff and accept / reject | CopilotPanel on S08 |
| Configurable template packs (folders of YAML) | S14, TemplateBrowser on S08 |
| Workspace with many products, shared assets, impact | S02, S03, S04 |
| Roles and separation of duties | Foundations `roles`, `permissions`; S12 and S15 |
| LLM provider choice and privacy policy | S15 AI tab, "AI sees metadata only" badge on S06 |
| Connections and environments | S15 |
| Audit and engagement pack | S16 |
| Stale-artifact handling | StaleBanner, S04 |
| Demo kit | Demo banner in foundations, empty-state hooks in S02 |
| Data quality rules | Out of scope; S11 only references rules from the separate rule engine |

## Open points

- Data Contract Specification export on S11 depends on the pending ODCS-only decision (design 21.5).
- The demo kit is not yet written into the design doc; the UI only has a banner and an empty-state link.
