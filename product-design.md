# ProductForge: AI Accelerator for Data Products

From requirement document to deployed, contracted data product in six approval-gated stages.

| | |
|---|---|
| Status | Draft v0.1 design (no code yet) |
| Date | 2026-12-09 |
| Type | Standalone web app, one instance per client engagement |
| Users | Delivery architects, modellers, reviewers and approvers in a services team |
| Demo domain | Life Sciences and Healthcare |

This file is the single source for the product design. Infographics live in `docs/img`.

---

## 1. Summary

![ProductForge at a glance](docs/img/00_overview.png)

ProductForge is a delivery accelerator for a data services company. A team uploads the requirement document for a data product, and the app guides them through six stages: profile the relevant source systems, map the raw datasets needed, design the data model, generate the physical model (DDL), push it to the data platform, and draft a data contract. AI produces a first draft at every stage; people edit, review and approve it before the next stage unlocks.

It is deliberately **standalone**. It does not replace the client's platform, catalog or pipelines. It reads from them, produces reviewed artifacts, and deploys only DDL after explicit approval.

![Pipeline](docs/img/01_pipeline.png)

**Why it speeds up delivery**

- **Discovery:** AI proposes which source tables satisfy each requirement, backed by deterministic profiling statistics.
- **Modelling:** drafts start from reference templates (OMOP, CDISC, FHIR, patterns) and from tables that already exist in the target.
- **Documentation:** diagrams, design docs, mappings, DDL and contracts are generated from one canonical model, so they stay consistent.
- **Governance:** every change and approval is versioned and auditable and ships in an engagement pack.

## 2. Goals, scope and principles

### Goals

1. Cut elapsed time from requirement to first approved model and deployable DDL.
2. Make outputs consistent and reviewable, not one-off documents.
3. Work alongside any existing platform without changing it.
4. Be reusable across engagements through templates and approved models.

### In scope (MVP)

| Area | Capability |
|---|---|
| Input | Free-form Word / PDF requirement documents; AI extraction, user confirmation |
| Profiling | Live read-only connectors and offline metadata/sample upload; PHI/PII auto-tagging |
| Mapping | Requirement spec to required datasets and table names (YAML / JSON) |
| Reuse check | Scored comparison with existing tables; reuse, extend or create |
| Data model | Kimball first; Data Vault 2.0, 3NF, medallion in phase 2; template panel |
| Physical model | DDL for Databricks first; Snowflake, Fabric/Synapse, BigQuery/Redshift/Postgres in phase 2 |
| Build | Dry-run, diff, deploy, rollback script; Approver enables deploy per environment |
| Contract | ODCS and Data Contract Specification YAML with quality rules, SLAs, PII tags, consumers |
| Packaging | Engagement pack zip with design doc, mapping, DDL, contracts, approval trail |

### Out of scope (first release)

- Column-level lineage and transformation logic (stage 2 stops at dataset and table names).
- Pipeline, orchestration or dbt generation (later phase).
- Git export (catalog sync and pack download are the integration paths).
- Replacing or reconfiguring the client's catalog, governance tools or CI/CD.
- Data quality rule recommendation or enforcement. A separate rule recommendation engine covers this; the data contract's quality section is filled from its output or by hand.

### Principles

| Principle | Meaning |
|---|---|
| Complement, never replace | Read client systems; write only approved DDL; keep state in the app's own store |
| Human in the loop | AI drafts, people decide; nothing advances without approval |
| One source of truth | A canonical model drives every output |
| Deterministic where it matters | Stats, DDL and contracts come from code; AI proposes, explains and edits |
| Safe by default | Metadata-only to the LLM, dry-run before deploy, per-environment approval |
| Easy to install | Per-engagement instance, Windows friendly, no heavy infrastructure |

## 3. Users and roles

| Role | Typical person | Can do |
|---|---|---|
| Admin | Engagement lead | Users, connections, environments, LLM provider, templates |
| Architect | Data architect / modeller | Create products, upload requirements, run AI drafts, edit artifacts, use copilot |
| Reviewer | Peer, client SME | Read, comment, request changes |
| Approver | Delivery manager / client owner | Approve gates, enable deploy per environment, lock versions |

With "separation of duties" on, approvers must differ from editors.

![Approval and roles](docs/img/05_approval_roles.png)

## 4. End-to-end workflow

If an upstream artifact changes after approval, downstream artifacts are flagged stale and must be regenerated and re-approved.

### Clarification loop (every stage)

At every stage the AI checks for gaps, ambiguities and conflicts before and during drafting, and **asks the user questions back** instead of guessing silently.

**How it works**

1. **Gap check:** each AI run first compares what it has with what the stage needs, and lists missing, vague or contradictory points.
2. **Question batch:** the AI presents a short, prioritised batch (not one at a time), each with the reason it matters and a recommended default.
3. **Ask or assume:** a **blocking** question must be answered before that part is drafted. A **non-blocking** question lets the AI draft with a clearly marked assumption that the user can confirm later.
4. **Answer and apply:** answers update the structured spec or canonical model, and only the affected parts are regenerated.
5. **Remember:** answers are stored and reused in later stages and later data products in the workspace, so the same thing is not asked twice.

**Question record**

| Field | Meaning |
|---|---|
| Stage and target | Stage plus the element it concerns (requirement item, source table, dataset, entity, attribute, contract field) |
| Question and why | Plain-language question and the impact of leaving it open |
| Type | Choice, free text, yes/no confirm, or request for a file or sample |
| Recommended default | AI's suggested answer with its rationale and confidence |
| Severity | Blocking or non-blocking |
| Asked of | Role or named person (for example client SME, architect, approver) |
| Status | Open, answered, assumed, deferred, or withdrawn |
| Answer | Value, who answered, when, and the version it changed |

**Rules**

- **Gate:** a stage cannot be submitted for approval while blocking questions are open. Assumed and deferred items are listed in the approval summary so the approver sees them.
- **Limits:** questions are batched and de-duplicated; low-value questions are suppressed when a confident default exists; the user can switch the AI to "assume and note" mode for a stage.
- **Routing:** a question can be assigned to someone else, such as a client SME, who answers from the approval inbox.
- **Traceability:** every question and answer appears in the audit log and the engagement pack.

**Example questions by stage**

| Stage | Typical questions the AI asks |
|---|---|
| 0 Intake | What is the grain (per patient, per encounter, per day)? Who are the consumers and what latency do they need? Which KPI definition applies when two are given? How long must data be retained? Is a stated measure net or gross? |
| 1 Profiling | Which source is the system of record for this entity? Can you provide read access or a sample for table X? Column Y looks like a patient identifier; is it PHI? Two tables look like duplicates; which is current? |
| 2 Mapping | The requirement mentions "readmissions" but no source holds discharge dates; use table A or request a new extract? An existing table covers 75% of the need; extend it or create a new one? |
| 3 Model | Slowly changing history for patient address: keep history (SCD2) or overwrite? Is provider a conformed dimension shared with another data product? Which modelling style should apply? |
| 4 Physical | Which catalog and schema should the objects go in? Partition or cluster on which column? Required naming prefix or mandatory audit columns? |
| 5 Build | Which environment is this for? Is a maintenance window required? Who approves this deployment? |
| 6 Contract | Who is the data owner and steward? What freshness SLA should be promised? What are the permitted uses and access terms? |

### Stage 0: Intake

- **Input:** requirement document (Word, PDF, text), optional guided form.
- **AI draft:** purpose, entities, KPIs, grain, consumers, refresh/latency, retention, sensitivity, assumptions, open questions.
- **Clarifying questions:** after extraction the AI lists every gap and ambiguity (missing grain, undefined KPIs, conflicting statements, unstated retention or SLA) as a question batch with recommended defaults, and asks them back before the spec is baselined (see the clarification loop above).
- **Output:** structured requirement spec (JSON), each item linked to its source paragraph, with answered questions and recorded assumptions.

### Stage 1: Source profiling

- **Connectors (pluggable):** MVP Databricks SQL, Postgres/SQL Server, CSV/Parquet upload. Offline mode takes schema exports and samples.
- **Deterministic profiling:** row counts, null/distinct ratios, min/max, patterns, candidate keys, FK candidates, freshness; sampling and pushdown for large tables.
- **PHI/PII tagging:** rules plus AI (names, DOB, MRN, SSN, address, phone, email, diagnosis codes); tags flow to model and contract.
- **Relevance (AI):** embeddings plus LLM rank candidate tables/columns per requirement entity with confidence and rationale.
- **Output:** source inventory and profile report (JSON, Excel).

### Stage 2: Raw dataset mapping

Scope is the requirement specification to datasets and table names only.

- **AI draft:** per required entity, the raw datasets and tables needed, source system and why.
- **Reuse check:** reuse / extend / create per dataset (section 6).
- **Output:** dataset list as YAML or JSON, plus Excel view.

### Stage 3: Data model

- **Styles:** Kimball (MVP), Data Vault 2.0, medallion, 3NF.
- **AI draft:** entities, attributes, keys, relationships, grain, SCD types, conformed dimensions; applies pattern templates and naming rules.
- **Editing:** diagram canvas, table grid, text (PlantUML / DBML), chat copilot; all edits change the canonical model.
- **Outputs:** UML class and ER (PlantUML, Mermaid), DBML + SQL, ERwin / Sparx EA / PowerDesigner import (XMI, XML), Excel and Word design doc.

### Stage 4: Physical data model

- Platform adapter maps types, keys, constraints, partitioning/clustering, comments; PHI tags become column tags or comments where supported.
- "Extend" decisions generate ALTER statements; existing tables are never dropped or recreated.
- **Output:** DDL per object, deployment manifest, rollback script.

### Stage 5: Build (push to data platform)

- **Dry-run (default):** validate against the target and show a diff.
- **Deploy:** execute in dependency order, only after the Approver enables the environment (dev / test / prod).
- Credentials come from environment variables or the client vault.
- **Result:** deployment log, objects changed, rollback reference, verification results.

### Stage 6: Data contract

- **Formats:** ODCS YAML and Data Contract Specification YAML, from the canonical model.
- **Content:** schema, quality rules seeded from profiling, SLAs and ownership, PII tags, consumers and terms.
- **Validation:** lint against the standards; optional test against deployed tables.
- **Publish:** download, or sync to Unity Catalog, Purview, Collibra or DataHub.

## 5. Canonical model

All artifacts are views of one dialect-neutral JSON model. Humans and the copilot edit this model; renderers regenerate every export, so diagram, DDL and contract cannot drift.

![Canonical model](docs/img/03_canonical_model.png)

| Element | Key fields |
|---|---|
| Entity | id, logical/physical name, layer, type (fact, dimension, hub, link, satellite, table), grain, description, owner |
| Attribute | id, name, logical type, nullability, key role, default, classification (PHI/PII/none), description |
| Relationship | from, to, cardinality, identifying flag, join columns |
| Pattern application | pattern id, parameters (e.g. SCD2 dates, audit columns) |
| Decision | reuse / extend / create, target reference, coverage score, rationale |
| Source reference | source system, table, column, confidence |
| Quality rule | attribute or entity, rule type, threshold, severity |

## 6. Existing-table reuse check

Before proposing new tables, ProductForge inventories existing tables in the target platform and workspace catalog and compares them with the required datasets.

![Reuse check](docs/img/04_reuse_check.png)

| Signal | Scoring |
|---|---|
| Column coverage | Share of required attributes found (name, type, semantic match) |
| Grain and keys | Same business key and grain; mismatches reduce score and are listed as gaps |
| Naming | Fuzzy and semantic similarity against naming rules |
| Classification | PHI tags present and consistent; blocks reuse if a sensitive column lacks tags |
| Freshness / ownership | Last update and owner from the catalog, shown to the reviewer |

Suggested thresholds (configurable): 90% or more proposes **reuse**, 40-89% **extend**, below 40% **create**. The reviewer decides; the decision is stored with the model.

## 7. Template library

A panel in the data model stage lets the architect use a template as a base or extend it. Templates are versioned like any artifact.

| Group | MVP content |
|---|---|
| Industry reference models | Life Sciences and Healthcare: OMOP CDM, CDISC SDTM/ADaM subsets, HL7 FHIR resources, claims, pharmacy, patient 360 |
| Pattern templates | SCD2 dimension, date dimension, audit columns, soft delete, Data Vault hub/link/satellite, naming conventions |
| Past approved models | Save any approved model as a template, subject to client confidentiality settings |

A client standards pack (automatic naming, mandatory columns, type rules) is planned for phase 3; in the MVP, naming rules are set once per workspace.

### 7.1 Configurable template packs (folder + YAML)

Domains and industries are **not hard-coded**. Each one is a **template pack**: a folder of YAML files. Adding a new industry means dropping a new folder into the templates directory. No code change, no rebuild, no database migration.

```
templates/                         <- root folder, path set in the config file
  industries/
    healthcare-lifesciences/       <- one pack = one folder (shipped with the demo)
      pack.yaml                    <- manifest
      models/
        omop_cdm.yaml
        patient_360.yaml
      patterns/
        scd2_dimension.yaml
      glossary.yaml                <- business terms and synonyms (helps source matching)
      classification.yaml          <- PHI / PII dictionary: column-name patterns, regexes
      naming.yaml                  <- naming conventions, mandatory columns
      questions.yaml               <- domain question library for the clarification loop
      contract-defaults.yaml       <- default owners, SLAs, terms of use
    banking/                       <- drop in another folder to add an industry
      pack.yaml
      models/...
  patterns/                        <- shared patterns available to every pack
  workspaces/<workspace-id>/       <- per-engagement overrides and saved templates
```

**What a pack can configure**

| File | Purpose |
|---|---|
| `pack.yaml` | Name, version, description, industry tags, supported modelling styles, dependencies on other packs |
| `models/*.yaml` | Reference models written in the canonical model format (entities, attributes, keys, relationships, classification) |
| `patterns/*.yaml` | Parameterised patterns such as SCD2, audit columns, Data Vault hub, link or satellite |
| `glossary.yaml` | Terms and synonyms used to match requirements to entities and source columns |
| `classification.yaml` | Domain sensitivity rules, for example PHI patterns for patient identifiers or card-number patterns for banking |
| `naming.yaml` | Naming conventions, prefixes, mandatory audit columns, type rules |
| `questions.yaml` | Domain-specific questions the AI asks at each stage (clarification loop) |
| `contract-defaults.yaml` | Default ownership roles, SLAs and terms for the data contract |

**Manifest example (`pack.yaml`)**

```yaml
id: healthcare-lifesciences
name: Healthcare and Life Sciences
version: 1.0.0
description: OMOP, CDISC and FHIR based reference models and PHI rules
tags: [healthcare, clinical, claims, pharmacy]
modelling_styles: [kimball, data_vault, third_normal_form]
requires: []                      # other packs this one depends on
models:
  - models/omop_cdm.yaml
  - models/patient_360.yaml
patterns:
  - patterns/scd2_dimension.yaml
```

**Model example (`models/patient_360.yaml`)**

```yaml
id: patient_360
version: 1.0.0
extends: healthcare-lifesciences/omop_cdm@1     # optional: start from another template
style: kimball
entities:
  - name: dim_patient
    type: dimension
    grain: one row per patient version
    pattern: scd2_dimension
    attributes:
      - { name: patient_id,    type: string, key: business_key, classification: PHI }
      - { name: date_of_birth, type: date,   classification: PHI }
      - { name: gender,        type: string }
  - name: fact_encounter
    type: fact
    grain: one row per encounter
    attributes:
      - { name: encounter_id,  type: string, key: business_key }
      - { name: patient_key,   type: bigint, references: dim_patient.patient_key }
```

**How packs behave**

- **Discovery:** the app scans the templates folder at startup. An Admin can also press **Reload templates** without restarting.
- **Validation:** each file is checked against a published JSON Schema. A pack with errors is skipped and shown in an Admin list with file and line, so one bad file never stops the app.
- **Precedence:** workspace overrides win over custom packs, which win over built-in packs, which win over shared patterns. The template panel shows where each item comes from.
- **Extend and override:** a model can `extends` another template and change only what differs; naming, classification and question files can be overridden per workspace.
- **Enable per workspace or product:** an Admin chooses which packs are active; a data product can pin a pack version.
- **Save as template:** "Save approved model as template" writes a YAML file into the workspace folder, so templates are plain files that can be copied, zipped, diffed and kept in the client's source control.
- **Sharing between engagements:** copy the folder (or a zip of it) to another instance. Packs marked confidential are excluded from export unless an Admin allows it.
- **Editing:** edit YAML in any editor, or in the built-in YAML editor with live validation and preview in the template panel.
- **Source of truth:** the files. The `template` table in SQLite is only an index and cache that is rebuilt on reload.

## 8. Workspace and asset catalog

An engagement is a **workspace** holding many data products. Sources, profiles, existing target tables, approved models and templates are shared assets, so each new product starts from what earlier ones learned.

![Workspace](docs/img/06_workspace.png)

- **Search:** keyword plus embedding search across assets.
- **Linking:** products reference assets (pinned versions) instead of copying.
- **Impact:** an asset change flags every product using it and marks affected stages stale.

## 9. Review, approval and audit

- Artifact states: draft, edited, in review, approved, locked (locked is immutable).
- Submission is blocked while blocking AI questions are open; assumed and deferred questions are shown in the approval summary.
- Comments on artifacts and on elements (entity, attribute, mapping row).
- Approvals record user, time, version, reason and content hash.
- Append-only audit log of edits, accepted/rejected copilot proposals, approvals, deployments.
- Healthcare: designed so it can be hardened toward 21 CFR Part 11 style e-signatures in phase 3.

## 10. AI design

| Capability | AI role | Deterministic part |
|---|---|---|
| Requirement extraction | Proposes structured spec with citations | Document parsing |
| Source relevance | Ranks tables/columns, writes rationale | Statistics, key detection, type inference |
| PHI/PII classification | Suggests classes for ambiguous columns | Pattern and dictionary rules |
| Dataset mapping | Drafts required dataset list | Validation against inventory |
| Data model | Drafts entities, relationships, grain, patterns | Pattern application, key/constraint rules |
| Copilot chat | Proposes canonical-model patches | Patch validation, diff, apply |
| Contract | Writes descriptions, suggests quality rules | Schema and format generation |

**Provider layer:** one provider per engagement (Claude API, Azure OpenAI or local Ollama) behind a common interface.

| Policy | Default | Effect |
|---|---|---|
| Metadata only | On | Names, types and aggregate stats go to the LLM; never row values |
| Sample values | Off | If enabled, a small masked sample may be sent |
| Prompt/response logging | On (local) | Stored in the audit DB; can be disabled |

**Copilot:** proposes a patch with a visible diff; the user accepts, rejects or edits. Proposals are validated (e.g. no orphan FKs). It never approves a gate and never deploys.

**Proactive questioning:** the AI does not wait to be asked. Each stage run starts with a gap check and raises questions (see the clarification loop in section 4). The copilot chat can also raise a question mid-conversation when a request is ambiguous, for example "add a facility dimension" without saying which facility attribute is the key.

## 11. Architecture

![Architecture](docs/img/02_architecture.png)

| Layer | Technology |
|---|---|
| Web UI | React + TypeScript |
| API | Python FastAPI (REST + WebSocket for jobs) |
| Jobs | In-process worker queue |
| State | SQLite |
| Vector index | In-process (e.g. sqlite-vec) |
| Document parsing | python-docx, PDF text extraction |
| Diagrams | PlantUML / Mermaid |
| Packaging | Python venv + prebuilt frontend; no Docker required |

### Platform adapters

Each platform implements the same interface: type mapping, DDL generation, naming rules, deploy, verify.

| Platform | Features | Deploy path | Phase |
|---|---|---|---|
| Databricks | Delta, Unity Catalog names, column tags/comments, informational constraints | SQL warehouse (REST / SQL connector) | MVP |
| Snowflake | Schemas, tables, tags, masking hooks | Snowflake connector | 2 |
| Azure Synapse / Fabric | T-SQL warehouse and lakehouse | ODBC / TDS | 2 |
| BigQuery | Datasets, partitioning, clustering | BigQuery client | 2 |
| Redshift / Postgres | Standard SQL, dist/sort keys | Driver | 2 |

### Source connectors

- Interface: list schemas/tables, column metadata, profiling queries with sampling, constraints.
- Offline mode: schema exports (CSV, JSON, DDL) and samples profiled locally.
- Read-only credentials from env vars or client secret store; never stored in plain text.

## 12. Application data model (SQLite)

| Table | Purpose | Key columns |
|---|---|---|
| workspace | Engagement container | id, name, client, settings_json |
| user_account, role_assignment | Local users and roles | id, username, password_hash, role, workspace_id |
| connection | Source/target connections | id, workspace_id, kind, platform, config_ref, read_only |
| asset | Shared catalog entries | id, workspace_id, type, name, version, payload_json, embedding_id |
| data_product | Data product | id, workspace_id, name, status, target_platform, model_style |
| requirement | Uploaded doc + spec | id, product_id, file_ref, spec_json, version |
| stage_artifact | Versioned stage output | id, product_id, stage, version, state, content_json, content_hash, parent_version |
| decision | Reuse/extend/create | id, artifact_id, dataset, decision, target_ref, score |
| comment | Review comments | id, artifact_id, element_ref, author, text, resolved |
| question | AI clarifying questions and answers | id, product_id, stage, element_ref, text, why, type, options_json, default_json, severity, status, asked_of, answer_json, answered_by, answered_at |
| approval | Gate approvals | id, artifact_id, approver, reason, signed_hash, at |
| deployment | Dry-run and deploy runs | id, product_id, environment, mode, status, log_ref, rollback_ref |
| template | Index and cache of YAML template packs (files are the source of truth) | id, pack_id, kind, name, version, source_path, file_hash, valid, error |
| audit_log | Append-only events | id, at, actor, action, object_ref, detail_json |
| llm_call | AI call log | id, at, purpose, provider, tokens, payload_ref |

## 13. API outline

| Area | Examples |
|---|---|
| Workspaces | `POST /workspaces`, `GET /workspaces/{id}/assets?q=` |
| Products | `POST /workspaces/{id}/products`, `GET /products/{id}` |
| Requirement | `POST /products/{id}/requirement`, `POST /products/{id}/requirement/extract` |
| Profiling | `POST /products/{id}/profile` (job), `GET /jobs/{id}`, `GET /products/{id}/profile` |
| Mapping | `POST .../mapping/generate`, `PUT .../mapping`, `POST .../mapping/reuse-check` |
| Model | `POST .../model/generate`, `PATCH .../model`, `POST .../model/copilot` |
| Exports | `GET /artifacts/{id}/export?format=plantuml\|mermaid\|dbml\|xmi\|xlsx\|docx\|ddl\|odcs\|dcs` |
| Physical / build | `POST .../ddl/generate`, `POST .../deploy?env=dev&mode=dry-run` |
| Questions | `GET /products/{id}/questions?stage=&status=`, `POST /questions/{id}/answer`, `POST /questions/{id}/assume`, `POST /questions/{id}/assign` |
| Approvals | `POST /artifacts/{id}/submit`, `.../approve`, `.../request-changes` |
| Pack | `GET /products/{id}/engagement-pack` |

## 14. User experience

![UI sketch](docs/img/08_ui_sketch.png)

The full, editable screen-by-screen specification is in [docs/ui-spec](docs/ui-spec/README.md) (YAML per screen, kept in Git).

- **Home:** products, stage progress, items awaiting review.
- **Stage view:** templates or sources left, artifact centre, copilot and comments right.
- **Diff view:** compare any change with the last approved version.
- **Questions panel:** at every stage the AI's open questions appear beside the artifact, with the reason, a recommended default and one-click answer, assume or assign.
- **Approval inbox:** artifacts awaiting review with change summaries.
- **Exports:** one-click download of each format and the engagement pack.

## 15. Security, privacy and compliance

| Topic | Approach |
|---|---|
| Authentication | Local users and roles (MVP); OIDC/SSO in phase 3 |
| Secrets | Env vars or vault references; never plain text in the DB |
| Data minimisation | Metadata-only to LLM by default; samples optional and masked |
| PHI/PII | Auto-tagging in profiling; tags flow into model, DDL and contract |
| Read-only sources | Read-only credentials; no writes to sources |
| Deploy control | Dry-run default, per-environment approval, rollback script per deployment |
| Audit | Append-only log of edits, approvals, deployments, AI calls |
| Demo data | Use synthetic healthcare data so no real patient data enters demos |

## 16. Installation and deployment

- One instance per client engagement, in the client's or the services company's environment.
- Windows friendly: Python venv, a single start script, prebuilt frontend served by the API. No Docker required (optional image later).
- A data directory holds the SQLite file, uploads and generated artifacts; back it up as a folder.
- One config file for LLM provider, connections, workspace policies and the **templates folder path** (see section 7.1).
- Template packs live in a plain folder next to the data directory; adding an industry means adding a folder of YAML files.
- Workspace export as zip; the engagement pack is the client-facing deliverable.

## 17. Engagement pack

| Folder | Contents |
|---|---|
| 01_requirements | Requirement document and approved structured spec |
| 02_profiling | Source inventory, profile report, PHI/PII tag report |
| 03_mapping | Dataset mapping (YAML, JSON, Excel), reuse decisions |
| 04_model | Diagrams (PNG, PlantUML, Mermaid), DBML, XMI, Excel and Word design doc |
| 05_ddl | DDL scripts, deployment manifest, rollback script |
| 06_contract | ODCS and Data Contract Specification YAML |
| 07_governance | Approval trail, versions, comment log, question and answer log, deployment log |

## 18. Roadmap

![Roadmap](docs/img/07_roadmap.png)

**MVP:** all six stages end to end on Databricks with Kimball, demonstrated with a healthcare scenario (patient 360 or clinical trial analytics), including reuse check, template panel, copilot and engagement pack.

## 19. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| AI proposes wrong sources or models | Rework, lost trust | Show evidence and confidence; deterministic stats; mandatory human gates |
| Client restricts source access | Cannot profile | Offline metadata and sample upload mode |
| Sensitive data leaves the environment | Compliance breach | Metadata-only default; configurable provider including local models |
| Platform dialect differences | Wrong DDL | Adapter per platform, golden-file tests, dry-run validation |
| Vague requirement documents | Poor extraction | Confirmation step, open-questions list, guided intake form |
| SQLite limits under concurrency | Contention | Small per-engagement scale; WAL mode; storage layer abstracted for a later Postgres move |
| Scope creep into a full platform | Overlap with client tools | Stay within six stages; integrate via catalog sync only |

## 20. Open items

1. Confirm reuse thresholds (90 / 40 percent) and whether they differ per modelling style.
2. Confirm MVP source connectors and the first client's source systems.
3. Pick the ODCS and Data Contract Specification versions to target.
4. Decide whether Part 11 style e-signatures are required for the first healthcare client.
5. Choose which enterprise modelling tool export (ERwin, Sparx EA, PowerDesigner) to build first.
6. Choose the synthetic healthcare demo data set and who builds it.
7. Decide how the rule recommendation engine's output reaches the data contract's quality section (file import or API), and whether profiling statistics should feed it.

---

## 21. Market, competition and fit (research as of 2026-12-09)

Method: web searches of vendor pages, standards bodies and analyst summaries. Most sources are vendor-authored, so capability claims are self-reported and not independently verified. This is a directional view, not an exhaustive survey. Items marked "unverified" need checking before they are used with a client.

### 21.1 Competitive landscape

| Category | Players found | What they do | Overlap with ProductForge |
|---|---|---|---|
| AI-assisted data modelling | [Ellie.ai](https://www.g2.com/products/ellie-ai), [SqlDBM](https://sqldbm.com/data-modeling-tools-comparison/), erwin (incl. [Automated Data Product Factory](https://bookshelf.erwin.com/bookshelf/QTDMP/Content/ADPF-User%20Guides/About%20Automated%20Data%20Product%20Factory.htm)), ER/Studio, Hackolade, [Astera](https://www.astera.com/type/blog/ai-powered-data-modeling/) | Collaborative or chat-driven modelling; Ellie targets requirements to model, has an MCP server and pushes to GitHub, Azure DevOps and dbt; Astera generates star, vault and OLTP models and provider-specific DDL | Stage 3 and 4. Strong on modelling, but no profiling, reuse check against the target, deploy gate or contract in one flow |
| Catalog / governance vendors with data product agents | [Collibra Data Product Agent](https://www.collibra.com/blog/data-product-agent-turn-a-cataloged-table-into-a-governed-data-product) (table to product, port and contract; preview), [Alation Data Products Builder](https://www.alation.com/blog/data-products-builder/), [Actian Data Contract Builder](https://www.actian.com/data-intelligence/data-products-and-contracts/) (ODCS 3.1.0), Informatica agents and MCP servers | Wrap tables that already exist in the catalog into governed data products and contracts | Stage 6. They start from existing cataloged tables; none was found that starts from a requirement document |
| Platform-native AI agents | [Databricks Genie Code](https://databricks.com/blog/introducing-genie-code) (March 2026), Snowflake Cortex Code (GA February 2026) | Agentic pipeline and code generation inside one platform | Stage 4 and 5 on one platform. Not cross-platform, no approval workflow or engagement pack |
| Warehouse automation / transformation | Qlik, dbt AI features, WhereScape, Coalesce | Model-driven pipeline and warehouse generation | Later phase (transformation scaffolding). WhereScape, Datavault Builder and Coalesce were not verified |
| Open standards and tools | [ODCS (Bitol, Linux Foundation)](https://bitol-io.github.io/open-data-contract-standard/latest/home), [datacontract-cli](https://docs.datacontract.com/migrate-dcs-to-odcs), OpenMetadata, DataHub | Contract format, lint and test; open catalogs | Building blocks to reuse, not competitors |
| Domain accelerators | Databricks OMOP / real-world-evidence accelerators, AWS ADOP (agentic build-time generation), vendor OMOP-mapping claims | Starter code for healthcare data models and pipelines | Source of template content; no end-to-end governance flow |

### 21.2 Gap and positioning

No product found in this search covers the whole chain ProductForge targets: requirement document, source profiling, dataset mapping, reuse check against existing tables, gated model approval, multi-platform DDL, and contract, packaged as a client deliverable. Competitors cover one or two stages well.

Suggested positioning: a **design-time orchestrator for service delivery**. It sits upstream of Genie Code, Cortex Code, dbt and the catalog, and hands them approved models, DDL and contracts. It does not compete with them for pipeline generation.

Differentiators to protect:
1. Requirement-document-first intake with traceability to source paragraphs.
2. Reuse / extend / create check against what already exists in the target.
3. Approval gates, versioning and an audit trail that the client can inspect.
4. Cross-platform output from one canonical model.
5. Healthcare and life-sciences templates and PHI-aware tagging.
6. Engagement pack as a ready-made deliverable.

### 21.3 Threats

| Threat | Why it matters | Response |
|---|---|---|
| Platform vendors add data modelling and data product agents | Could commoditise DDL generation and make a standalone tool look redundant | Stay cross-platform and process-focused; consume their agents through MCP rather than replace them |
| Catalog vendors add requirement-to-product flows | Collibra and Alation already generate products and contracts from cataloged tables | Emphasise pre-catalog design and the services workflow; sync to their catalogs |
| Ellie.ai or erwin extend into profiling and deploy | They already own requirements-to-model | Differentiate on reuse check, gates, contract and engagement pack |
| AI output quality is questioned | Vendor claims of large time savings are unverified | Measure hours saved on pilot engagements and keep human gates |

### 21.4 Integration and plugin opportunities

| Opportunity | Evidence | Use in ProductForge |
|---|---|---|
| MCP servers | Managed MCP servers for Databricks and Snowflake, dbt MCP server, OpenMetadata built-in MCP server, Ellie MCP server (all vendor-reported) | Use MCP as a connector option for catalog and metadata reads; also publish ProductForge as an MCP server so other agents can read approved models and contracts |
| ODCS ecosystem | datacontract-cli lints, tests and exports ODCS; DataHub has an ODCS ingestion source | Run datacontract-cli lint in the contract stage; publish ODCS to catalogs |
| OpenMetadata and DataHub | Large connector libraries and open APIs | Reference catalog integration for phase 2 catalog sync |
| Unity Catalog | Primary Databricks metadata source | Existing-table inventory for the MVP target |
| dbt | Generates models and tests from model descriptions | Phase 3 hand-off of approved models for transformation scaffolding |
| Rule recommendation engine (your product) | Already exists | Import its output into the contract quality section |

### 21.5 Standards check: effect on earlier decisions

- **Data Contract Specification is deprecated.** The datacontract-cli maintainers recommend moving to ODCS, and the CLI converts older files in memory. ODCS is a Linux Foundation (Bitol) project and is rated Adopt on the Thoughtworks Radar. Decision 9 asked for both formats. **Recommendation:** make ODCS the primary and only default output, and offer Data Contract Specification only as an optional legacy export for clients that still need it.
- **ODCS version:** sources disagree on the latest version (3.0.x to 3.2.0). Pin the version in configuration and confirm against the official repository before building.
- **ODPS:** Alation and Bitol reference the Open Data Product Specification. It is worth an optional data product descriptor export in phase 2.

### 21.6 Market size and fit

- Analyst estimates for adjacent categories are small to mid-sized and not directly comparable: data product marketplace hubs about $3.4B in 2026 (about 19% CAGR), data marketplace platforms about $1.8B to $1.9B in 2026, and data management platforms about $2.9B in 2026. Definitions differ and these are paid forecasts; treat them as directional.
- ProductForge is a services accelerator, not a licensed product, so market size matters less than delivery economics. The relevant measure is hours saved per data product and win-rate or margin improvement on engagements.
- Fit assessment:

| Factor | Assessment |
|---|---|
| Problem is real | Strong. Discovery, modelling and documentation are manual in most engagements; vendors are all investing in AI for these steps |
| Timing | Strong. Data contracts and data products are mainstream, MCP is widespread, and AI modelling tools are maturing |
| Differentiation | Medium to strong if the end-to-end chain and reuse check are delivered; weak if reduced to model generation alone |
| Defensibility | Medium. Templates, healthcare content and the services workflow are defensible; DDL generation alone is not |
| Risk | Platform vendors closing the gap; unproven time-saving claims |

### 21.7 Recommended changes to this design

1. Make ODCS the primary contract format; demote Data Contract Specification to an optional export (revisit decision 9).
2. Add MCP as a first-class integration: consume catalog and platform MCP servers, and expose ProductForge as an MCP server.
3. Add a pilot success metric to the roadmap: hours saved per data product against a baseline.
4. Add a short competitor and positioning slide to the engagement kit for sales conversations.
5. Verify the unverified items (WhereScape, Datavault Builder, Coalesce, Atlan, Informatica data product features, current ODCS version) before external use.

Sources: [Alation](https://www.alation.com/blog/data-products-builder/), [Actian](https://www.actian.com/data-intelligence/data-products-and-contracts/), [Collibra](https://www.collibra.com/blog/data-product-agent-turn-a-cataloged-table-into-a-governed-data-product), [erwin](https://bookshelf.erwin.com/bookshelf/QTDMP/Content/ADPF-User%20Guides/About%20Automated%20Data%20Product%20Factory.htm), [Thoughtworks Radar on ODCS](https://www.thoughtworks.com/radar/languages-and-frameworks/open-data-contract-standard-odcs), [Bitol ODCS](https://bitol-io.github.io/open-data-contract-standard/latest/home), [datacontract-cli migration guide](https://docs.datacontract.com/migrate-dcs-to-odcs), [Databricks Genie Code](https://databricks.com/blog/introducing-genie-code), [TechTarget on Snowflake](https://www.techtarget.com/searchdatamanagement/news/366642015/Snowflake-updates-further-goal-of-being-control-pane-for-AI), [Ellie.ai on G2](https://www.g2.com/products/ellie-ai), [SqlDBM](https://sqldbm.com/data-modeling-tools-comparison/), [Astera](https://www.astera.com/type/blog/ai-powered-data-modeling/), [dbt on AI data modeling](https://www.getdbt.com/blog/ai-data-modeling), [AWS ADOP](https://aws.amazon.com/blogs/machine-learning/agentic-data-operations-platform-adop-data-engineering-into-hours/), [Databricks RWE accelerator](https://www.databricks.com/solutions/accelerators/real-world-evidence), [OpenMetadata connectors](https://docs.open-metadata.org/latest/connectors), [dbt MCP with Databricks](https://www.getdbt.com/blog/mcp-dbt-databricks), [Business Research Company](https://www.thebusinessresearchcompany.com/report/data-product-marketplace-hubs-market-report), [Grand View Research](https://grandviewresearch.com/industry-analysis/data-marketplace-market-report), [Mordor Intelligence](https://www.mordorintelligence.com/industry-reports/data-management-platform-market).

---

## Appendix A. Decision log

| # | Topic | Decision |
|---|---|---|
| 1 | Target platforms | Databricks, Snowflake, Azure Synapse/Fabric, BigQuery/Redshift/Postgres; Databricks first |
| 2 | Source access | Live connectors plus offline upload, pluggable |
| 3 | LLM hosting | Configurable provider per engagement; metadata only by default |
| 4 | Deployment | Per-engagement instance; Windows friendly |
| 5 | Input | Free-form Word / PDF requirement documents |
| 6 | Modelling styles | Kimball, Data Vault 2.0, medallion, 3NF; Kimball first |
| 7 | Model outputs | PlantUML/Mermaid, DBML+SQL, ERwin/EA/PowerDesigner import, Excel and Word |
| 8 | Approval | Gate per stage; versioned, editable, commented |
| 9 | Contract | ODCS and Data Contract Specification |
| 10 | Build depth | DDL only in v1; dry-run default; approval per environment |
| 11 | Integration | Catalog sync and standalone download; no Git export in v1 |
| 12 | Stack | Python FastAPI, React, SQLite, local users and roles |
| 13 | MVP | Thin end-to-end on Databricks and Kimball |
| 14 | Source matching | Hybrid embeddings plus LLM, human confirms |
| 15 | Existing tables | Scored reuse check; reuse, extend or create |
| 16 | Stage 2 scope | Dataset and table names only |
| 17 | Templates | Industry models, patterns, past approved models |
| 18 | Workspace | Many data products with shared asset catalog |
| 19 | Compliance in MVP | PHI/PII auto-tagging |
| 20 | AI interaction | Generate then chat-refine with visible diff |
| 21 | Name and demo | ProductForge; Life Sciences and Healthcare |
| 22 | Clarification | AI asks clarifying questions back at every stage; blocking questions gate approval; non-blocking ones become marked assumptions |
| 23 | Templates configurable | Industry and domain content ships as folder-based YAML template packs; adding a folder adds an industry, no code change |

## Appendix B. Sample raw dataset mapping (YAML)

```yaml
data_product: patient_360
version: 1
datasets:
  - name: raw_patient
    source_system: ehr_postgres
    source_table: public.patients
    purpose: Patient demographics for DIM_PATIENT
    classification: PHI
    decision: create
    confidence: 0.94
  - name: raw_encounter
    source_system: ehr_postgres
    source_table: public.encounters
    purpose: Encounter facts
    decision: extend
    target_ref: main.clinical.encounter
    coverage: 0.72
  - name: ref_icd10
    source_system: reference_files
    source_table: icd10_codes.csv
    purpose: Diagnosis dimension
    decision: reuse
    target_ref: main.reference.icd10
    coverage: 0.97
```

## Appendix C. Sample data contract (ODCS style, abbreviated)

```yaml
apiVersion: v3.0.0
kind: DataContract
id: patient-360
name: Patient 360
version: 1.0.0
status: draft
domain: clinical
owner: data-product-owner@client.example
schema:
  - name: dim_patient
    physicalType: table
    properties:
      - name: patient_key
        logicalType: integer
        primaryKey: true
      - name: date_of_birth
        logicalType: date
        classification: PHI
        quality:
          - rule: not_null
slaProperties:
  - property: frequency
    value: 1
    unit: d
```

## Appendix D. Sample DDL (Databricks)

```sql
CREATE TABLE IF NOT EXISTS main.clinical.dim_patient (
  patient_key BIGINT GENERATED ALWAYS AS IDENTITY,
  patient_id STRING NOT NULL COMMENT 'Business key from EHR',
  date_of_birth DATE COMMENT 'PHI',
  effective_from TIMESTAMP,
  effective_to TIMESTAMP,
  is_current BOOLEAN,
  CONSTRAINT pk_dim_patient PRIMARY KEY (patient_key)
) USING DELTA
COMMENT 'Patient dimension, SCD2';
ALTER TABLE main.clinical.dim_patient ALTER COLUMN date_of_birth SET TAGS ('classification' = 'PHI');
```

## Regenerating the infographics

```powershell
$py = "C:\Users\3214178\AppData\Local\Programs\Python\Python312\python.exe"
& $py docs\build\make_images.py   # writes the PNGs to docs/img
```

`python` on PATH is the Microsoft Store stub on this machine, so use the full path above.
