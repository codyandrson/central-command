# Central Command — Architecture (the living map)

> **What this is.** How Central Command is built, **as built**: the tiers, the
> packages and what each holds, the lifecycles, the spine mechanics, the cockpit
> and the deploy surfaces. *Why* the product exists and what it must do is the
> [PRD](PRD.md) (its §3 is the glossary, its §4 the requirements); this file
> states only how, and cites the PRD for the rest. [`DESIGN.md`](archive/DESIGN.md) is
> the *founding* design, frozen; where it and this file disagree, the code and
> this file win.
>
> **What this is not.** A rulebook. The rules, the decision log, the design
> records and the unfinished work are each routed in §8; this file links to
> them rather than restating them.
>
> **Keeping it true.** Every row below names a path. When you move or rename a
> seam, **fix the row in the same change.** That is enforced, not hoped for:
> `tests/test_architecture_doc.py` fails when a package or module is missing
> from the package map, when a named path does not exist, or when a recomputable
> count (capabilities, heartbeat action kinds, event types, state sets, cockpit
> routes, k3s manifests) no longer matches the tree. There is no version stamp
> on purpose — the guard is the verification. Anything that could not be
> verified is marked *(unverified)*, never guessed. A row about something
> deleted says "deleted in vX.Y.Z" in the same line; history is a record, not a
> claim about the tree.

## 1. The paradigm in one screen

A **modular monolith in four tiers** built around one idea: **agents propose,
a gate approves, a credentialed Executor performs** (PRD §1, §4.1). The trust
boundary is not a network hop or a permission table — it is the **Python import
graph**: `central_command/runtime/` may never import `central_command/gateway/`
(guard: `tests/test_governance.py::test_runtime_never_imports_the_gateway_tier`,
an AST walk over every runtime module).

The same ground as pictures, one topic a page: [`diagrams/`](diagrams/README.md).

```mermaid
flowchart TB
    subgraph T1["① Control-plane UI — web/ (React + Hono)"]
        UI[cockpit]
    end
    subgraph T2["② Control-plane API & services — one FastAPI process"]
        API[api/]
        GW[gateway/ — Gateway · Executor · auditors · capability registry]
        ING[ingest/ — ledger · dispatcher · watchers · mail rules]
        HB[heartbeat/ — scheduler]
        EV[events/ — append-only log]
        REP[reports/]
    end
    subgraph T3["③ Agent runtime — Pydantic AI + Claude"]
        RT[runtime/ — agents · packs · propose_* and read tools]
    end
    subgraph T4["④ Stores & clients"]
        DB[(db/ — Postgres spine)]
        INT[integrations/ — Jira · Confluence · Exchange · Google · LiteLLM · graphiti-core/Neo4j · n8n façades]
    end
    subgraph OOP["Out-of-process, credential-free services"]
        SBX[sandbox/runner]
        CRW[crawler/service]
    end
    CT[contract/ — shared vocabulary, imports no tier]

    UI -->|HTTP /api/* and WebSocket /ws| API
    API --> GW
    API --> RT
    ING --> RT
    HB --> API
    GW -->|every gated write, after approval| INT
    API -.->|"two ungated writes (§3)"| INT
    RT -->|reads only| INT
    RT -.->|"NEVER (import-graph guard)"| GW
    RT -->|HTTP| SBX
    INT -->|HTTP| CRW
    T2 --> DB
    RT --> DB
    EV --> DB
    GW --> CT
    RT --> CT
```

### What each tier holds

"Holds" means code in the tier reads a credential of that kind from `config.py`
(`settings`) or the environment. The sentence the table exists to keep true:
**the runtime holds read credentials and no write path; no credential an agent
can reach changes anything.**

| Tier | Holds | Does not hold |
|---|---|---|
| ① cockpit (`web/`) | The API's address (`GATEWAY_URL`); no external credential | Anything for Jira, Confluence, mail, the graph or the model proxy |
| ② `gateway/` (Executor) | Every **write** credential: Jira, Confluence, the git forge, the n8n façades (mail, calendar), Exchange, the native Google client when selected (DL-234), the LiteLLM administration database and its salt key, the scoped kubeconfigs for model and MCP changes | — (this is the only tier that writes after a decision) |
| ② `api/` | The Postgres DSN; the **Neo4j bolt password** (operator graph curation through `integrations/neo4j_writer.py`, and the Graph panel's reads through `integrations/neo4j_reader.py`); the **LiteLLM proxy key** for speech (`api/speech.py`) and the same scoped key for the curation writer's embedding request (`integrations/neo4j_writer.py`; never the admin key) | A credential an agent can reach: agents never call the API tier's code |
| ② `ingest/`, `heartbeat/`, `events/`, `reports/` | The Postgres DSN; `ingest/` reads mail and files through the façades; `ingest/wiki_freshness.py` holds the Confluence write used by the config-gated stale-page annotation (default off) | Any agent-directed write |
| ③ `runtime/` | **Read credentials only**: Jira, Confluence, forge, graph reads over bolt (`integrations/graphiti.py`, `neo4j_reader.py`), mail façade reads, Exchange reads, native Google reads (only through the façades; `runtime/` never imports `integrations/google.py`), the LiteLLM proxy key for model calls and `/model/info`, the credential-store listing; the sandbox client (a mutating client against a credential-free sandbox) | A write path: no module under `runtime/` may reach a write method of a credentialed client, nor the graph write modules. Guards: `tests/test_runtime_integration_reads.py` (frozen per-client allowlist, DL-103) and `tests/test_governance.py` |
| ④ `db/`, `integrations/` | `db/`: the DSN. `integrations/`: the client for each external system, each holding its own credential | — |
| `sandbox/`, `crawler/` | **Nothing, by design** | Credentials of any kind |

**What the runtime can reach.** `runtime/` imports `integrations/` clients, and
every call it makes against a credentialed system is a *read* (Jira,
Confluence, the git forge, Graphiti, LiteLLM `/model/info`, the mail façade's
`list_refs`/`get_message`, Exchange `configured`, the credential store's
provider listing, web fetch). The one mutating client it uses is
`integrations/sandbox_client.py`, against the sandbox — which holds no
credentials by design (containment, not restriction; see AGENTS.md). Every
**gated** write method on a credentialed client is called from
`gateway/executor.py`; the two writes that are not gated are listed under
"Who may approve what" in section 3, with their callers. The read-only property
is a guard test, not an inspection: `tests/test_runtime_integration_reads.py`
walks every module under `runtime/`, resolves every name bound to an
`integrations` submodule, and checks each attribute reached through it against a
frozen per-client allowlist of confirmed reads — so a write that appears in the
runtime tier fails the suite in the commit that adds it (DL-103).

**Two intentional package cycles**, both broken with function-scoped imports
and neither crossing the forbidden edge: `api ⇄ gateway` (`api/routes.py`
imports the gateway at module level; `gateway/gateway.py` reaches back into
`api.orchestration` lazily) and `api ⇄ runtime` (`runtime/questions.py`
and `runtime/converse.py` lazily import resume callbacks from
`api/orchestration.py`, and `runtime/tools.py`'s `create_task` lazily calls
`api.routes.create_and_run_task`). `heartbeat/` reaches `api/` the same lazy way but may
never import the gate. `contract/` imports nothing from `api`, `gateway` or
`runtime`; `sandbox/` and `crawler/` import nothing from `central_command` at all.

## 2. Package map

Every package and module under `central_command/`; a module that is not in its
package's rows fails the guard. "Creds" is defined in the tier table above.
Rows for the same package are grouped by what the modules are for.

| Package | Tier | Creds | What it is | Modules and key seams | Rules |
|---|---|---|---|---|---|
| `api/` | ② | DSN, bolt, speech key | The FastAPI app: JSON API, SSE stream, the cockpit's WebSocket gateway, the orchestration driver, updates, systems launchpad, attachments, speech, the readiness self-check | `app.py` (assembly), `routes.py`, `nerve_gateway.py` (`/ws`), `orchestration.py`, `backstops.py`, `hold.py`, `update.py`, `systems.py`, `attachments.py` (the cap is `settings.attachment_max_bytes`, `CC_ATTACHMENT_MAX_BYTES`, default 50 MiB, read at call time; a validator refuses a cap whose base64 size would pass the transport ceiling `config.WS_MAX_SIZE_BYTES`, the `--ws-max-size` both API launchers, the k3s unit and the single-node `boot.sh`, pass uvicorn), `speech.py`, `selfcheck.py` (`GET /api/selfcheck`, `POST /api/selfcheck/run`) | [cockpit](../.claude/rules/cockpit.md), [runtime-resilience](../.claude/rules/runtime-resilience.md) |
| `gateway/` | ② | **write** (via Executor) | The trust boundary: the one approval seam, the Executor, the capability registry (112 capabilities, each declaring its `default_gate` — `human`, `auditor` (only `work.bulk_dismiss`, the class a graduated auditor may confirm; no behaviour change) or `none` — as a column in code, never a table), the dismissal auditor, the graph auditor, deterministic policy checks, agreement records, wiki-claims capture | `gateway.py` (`approve_and_execute`, `reject_with_feedback`, `dismiss_proposal`, `retry_execution`), `executor.py` (`execute`), `capabilities.py` (`REGISTRY`), `auditor.py` (`audit_dismissal`), `graph_auditor.py`, `overrides.py` (`author`, `revoke`, `resolve`, `decide_on_park`, `decide_landed`, `override_sweep`, `PARK_SITES`, `scope_covers`, `validate_scope`, `scope_text`), `policy.py`, `rerun.py` (`rerun_session`, `eligibility`), `steward_agreement.py`, `wiki_claims.py` | [AGENTS.md](../AGENTS.md) |
| `runtime/` | ③ | **read only** | The seams every run passes through: model resolution, tool surface, durable pause/resume, proposals, questions | `models.py` (`resolve_model`), `packs.py` (`toolset_for`), `tools.py` (the `propose_*` and read tools, and `create_task` — the one direct trigger tool, holding no credential: it reaches `routes.create_and_run_task` by a function-scoped import), `durable.py` (`proposal_from_call`), `session_recall.py` (the episodic-recall index and `search_my_sessions`' four shapes), `notes.py` (the note store's one rendering seam `standing_sections` and the `propose_note` / `propose_note_retire` builders, DL-217), `proposals.py` (`park_proposal`), `run.py` (`run_task`, `run_coach`), `agent.py` (`build_agent_for`, resume only), `deps.py`, `questions.py`, `resume_park.py`, `skills.py`, `spike_model.py` (the deterministic per-agent doubles `resolve_model` swaps in under `settings.test_model`, which only the test suite sets; first built for the M2 spike) | [runtime-resilience](../.claude/rules/runtime-resilience.md), [models](../.claude/rules/models.md) |
| `runtime/` | ③ | **read only** | Conversations and teamwork: operator conversations, consults, discussions, reflection, the attention budget, accountability check-ins, first-run tour | `converse.py`, `consult.py`, `discussions.py`, `reflection.py`, `attention.py`, `accountability.py`, `tour.py`, `context.py` (context-window pressure) | [runtime-resilience](../.claude/rules/runtime-resilience.md) |
| `runtime/` | ③ | **read only** | The roster as data: how an agent joins the team, hire templates, the update hold flag | `roster.py`, `hiring.py`, `templates.py`, `hold.py` | [AGENTS.md](../AGENTS.md) |
| `runtime/` | ③ | **read only** | The agents, one module per entry point and one per built-in charter ("v0"). Several agents have no run path of their own: they are tasked (`run_task`), conversed with or consulted. Agents: EA, knowledge steward, editor, Jira expert, Confluence expert, LiteLLM manager, MCP manager, wiki agent, coach, orchestrator (a router; holds no `propose_*` tools), and the two auditors and the graph curator (charters only), and the staffing agent (a charter only: a hire-menu template, `TEMPLATES["staffing"]`, hired by the operator in the cockpit, never seeded) | `ea.py`, `ea_profile.py`, `steward.py`, `steward_profile.py`, `editor.py`, `editor_profile.py`, `jira_expert.py`, `confluence_expert.py`, `litellm_manager.py`, `litellm_manager_profile.py`, `mcp_manager.py`, `mcp_manager_profile.py`, `wiki_agent.py`, `coach_profile.py`, `orchestrator.py`, `orchestrator_profile.py`, `auditor_profile.py`, `graph_auditor_profile.py`, `graph_curator_profile.py`, `staffing_profile.py` | [models](../.claude/rules/models.md) |
| `contract/` | shared | none | The vocabulary both tiers speak: proposal models, status enums, `ARG_SPECS` argument shapes, `claim_supported`, the failure taxonomy (DOWN vs NO), the dependencies each live read waits on (`TOOL_DEPENDENCY`), one-click-unsubscribe eligibility | `args.py` (`ARG_SPECS`, `validate_action_args`), `models.py` (`claim_supported`, `quote_supported`), `enums.py`, `failures.py` (`is_transient`), `dependencies.py` (`DEPENDENCIES`, `TOOL_DEPENDENCY`, `CAPABILITY_DEPENDENCY`), `embedding_text.py` (`embedding_text`, `TEXT_RECIPE`, `CANARY_TEXTS`), `mail.py` | [AGENTS.md](../AGENTS.md), [integrations](../.claude/rules/integrations.md) |
| `db/` | ④ | DSN | The Postgres spine: one asyncpg access layer and the schema | `repo.py` (the access layer — nearly all SQL), `schema.sql` (auto-loaded on a **fresh** database only). SQL outside it: three advisory-lock leases (`heartbeat/engine.py`, `ingest/dispatcher.py`, `integrations/graphiti_ingest.py`), the readiness queries in `selfcheck.py`, and `integrations/litellm_credstore.py`, which reads LiteLLM's own database | [AGENTS.md](../AGENTS.md) |
| `events/` | ② | none | The append-only event log: write to Postgres, then fan out; WARNING+ log records bridged into events | `log.py` (`events.emit`, the only publish path), `bridge.py` | [AGENTS.md](../AGENTS.md) |
| `ingest/` | ② | read (mail, files); Confluence write for the gated-by-config annotation | Feeds and the dispatcher: the Work Ledger, the live mail feed, backlog enrollment, the backpressure dispatcher, standing mail rules applied before any model call | `ledger.py` (`enroll_*`, `hydrate_work_item`), `feed.py` (`poll_once`), `dispatcher.py` (`process_claimed`, the one path every item takes), `mail_rules.py` (rules applied before the model; `mail.create_rule` is gated), `mailtext.py` (the one mail-body converter) | [integrations](../.claude/rules/integrations.md), [`QUEUE.md`](QUEUE.md) |
| `ingest/` | ② | as above | The sources catalog and bulk actions: filesystem watcher, text extraction (one seam shared by chat attachments, the catalog and mail attachments: a reader per file type, markitdown for the rest, DL-216), mail attachments read at claim time in an isolated child process and named to the agent as read or not read, catalog enrollment, bulk dismissal, the wiki freshness sweep | `watcher.py`, `extract.py`, `readers.py`, `extract_worker.py`, `mail_attachments.py`, `catalog_enroll.py`, `bulk_dismiss.py`, `wiki_freshness.py` | [integrations](../.claude/rules/integrations.md) |
| `heartbeat/` | ② | none | The scheduler for recurring team work: tick loop, action registry, dependency-health probes | `engine.py` (`fire`, one firing path for tick and run-now), `actions.py` (`ActionSpec`, 12 action kinds), `probes.py` | [runtime-resilience](../.claude/rules/runtime-resilience.md) |
| `integrations/` | ④ | each client holds its own | **Native clients**: Jira, Confluence, the git forge, LiteLLM (proxy) and its credential store, the Exchange (EWS) mail client, the Google (Gmail and Calendar REST) client behind the mail and calendar façades when `CC_GOOGLE_PROVIDER=native` (DL-234) and the Google MCP client when it is `mcp` (DL-237), Neo4j (reads and the closed curation write set) | `jira.py`, `confluence.py`, `forge.py`, `litellm.py`, `litellm_credstore.py`, `google.py`, `google_mcp.py`, `speech_gate.py` (the first-in-first-out line in front of each speech alias; the proxy rejects at the alias limit, so the wait is here), `exchange.py`, `neo4j_reader.py`, `neo4j_writer.py` | [integrations](../.claude/rules/integrations.md) |
| `integrations/` | ④ | as above | **graphiti-core, in-process** (no server): `graphiti.py` reads (the one graph module `runtime/` may import; it imports graphiti-core search modules function-locally, after the client has prepared the environment), `graphiti_client.py` is the one place the library is built and configured, `graphiti_ingest.py` is the durable ingest queue's worker, `graph_ontology.py` holds the ten entity types (field-less but for `Person`'s three Optional values), `embedder_record.py` holds the record of the graph's embedder and the one check that closes every embedding read on a mismatch, `graphiti_patches.py` applies the five carried graphiti-core fixes | `graphiti.py`, `graphiti_client.py`, `graphiti_ingest.py`, `graph_ontology.py`, `graphiti_patches.py` | [graph](../.claude/rules/graph.md), [models](../.claude/rules/models.md) |
| `integrations/` | ④ | n8n holds the OAuth | **n8n façades** for mail and calendar (n8n holds the OAuth; the Jira façade fallback was removed in v2.50.0). **Uncredentialed**: web fetch, the crawler client, the sandbox client. `http.py` is the pluggable-trust httpx factory and the ONE TLS surface: every client built from `client_kwargs()` (the native clients, the agents' web fetch, the Systems probes, the self-check) honours `CC_CA_BUNDLE`, `CC_CLIENT_CERT`/`CC_CLIENT_KEY` and `CC_TLS_INSECURE`, which turns verification off for all of them and wins over the bundle. A façade is `configured()` when its URL and its token are both set; an unconfigured one fails "not configured" as a NO, it never parks; `calendar_facade.provider_configured()` also counts an Exchange-only site, and a selected native Google client with its three settings, as configured | `email_facade.py`, `calendar_facade.py`, `webfetch.py`, `crawler.py`, `sandbox_client.py`, `http.py` | [integrations](../.claude/rules/integrations.md) |
| `reports/` | ② | none | Deterministic, judgment-free reads composed from the spine: the EA's snapshot (pure Postgres, including `lines_of_effort`, each active line of effort with its cadence and last check-in), the operator's calendar day (fail-closed: see "Work-site safety defaults"; an available day also carries `free_time` and `free_minutes`, the free stretches inside the `plan_day_start`–`plan_day_end` working window after every timed commitment, computed in a pure `free_time()`; the plan ledger is joined to it by `_annotate_plan_kinds` in `heartbeat/actions.py`, never inside the report), the EA's open follow-ups, and the operator's backlog ranked in code (`ea_backlog.py`: a pure `rank()` into `past_hard` (a hard deadline already passed: unranked, a close-or-re-date decision for the operator), `must_start`, `standard` and `unscored` tiers, plus the Jira read by the `plan_backlog_jql` setting with the four planning fields resolved by display name, the estimates padded by `ea_plan.padding()`, and `planning_gaps()`, the same read filtered by a pure `gaps()` to the issues missing a planning input, for the `jira_planning_gaps` tool; PRD FR-54, DL-221), and the stored day plan read back (`ea_plan.py`: `brief()`, today's plan in brief form; `review()`, the stored plan against each planned issue's tracker status category, the plan ledger's work blocks as the calendar holds them now and the recorded outcomes, plus the issues completed that day off the plan by one search derived from `plan_backlog_jql`; a pure `padding_ratio()`, actual over planned estimate hours, and `planning_numbers()`, the Executor's per-issue re-read for `plan.record_day`; for the weekly plan and the quarterly review, a pure `deadline_coverage()` with its read `deadlines()`, each issue due in the coming days against the minutes of the ledger's work blocks serving it and its padded estimate, and a pure `audit_from()` with its Postgres read `audit()`, the time audit from the stored plans, the recorded outcomes and the ledger); `ea_calendar.week()` is the coming week, one line per day read in turn through `day()`, an unknown day never counted free and a day under `plan_overbooked_free_minutes` overbooked. The outside reads are siblings of the snapshot so an outage degrades one key of the EA's brief (`calendar`, `tracked_follow_ups`, `backlog`, `delegated`, `plan_review`, `week`, `deadlines`), never the contact, and each key is left out when its integration is not configured; and the team's tracker reads (`ea_team.py`: a pure `team_load()`, per assignee the open, in-progress, overdue and due-soon counts, the estimates and the oldest overdue issue, with its read `load()` by the `plan_team_jql` setting plus the unassigned count from the same JQL turned round by a pure `unassigned_jql()`, for the `jira_team_load` tool; a pure `delegated_rows()` with its read `delegated()` by `plan_delegated_jql`, the brief's `delegated` block, left out when the tracker is not configured, the setting is empty or nothing is delegated; PRD FR-55, DL-221 step 6); called only from `runtime/tools.py`, `heartbeat/actions.py` and, for `planning_numbers`, the Executor | `ea_report.py`, `ea_calendar.py`, `ea_followups.py`, `ea_backlog.py`, `ea_plan.py`, `ea_team.py` | — |
| `sandbox/` | out-of-process | **none, by design** | A standalone FastAPI service giving agents a disposable workspace. Two backends behind one API: `kubectl` (a gVisor Job+Pod per session) or `podman` (a container per session). Never imported; reached only through `integrations/sandbox_client.py`. Its single exit is the gated `mcp.sync_source`, content captured at propose time | `runner.py` | [AGENTS.md](../AGENTS.md) |
| `crawler/` | out-of-process | none | A standalone browser-rendering crawl service for whole-site documentation import. Never imported; reached through `integrations/crawler.py`, whose only caller is `skills/site_import.py` | `service.py` | — |
| `skills/` | ②/③ | none | The skills library's import side: `SKILL.md` + references → DB rows and a chunked search index (`chunking.py`); whole-site import; the instance overlay rendered into each body at import (`overlay.py`: `<!-- overlay: <field> -->` markers, files under `CC_SKILL_OVERLAY_DIR`, outside the checkout); the review of a target release against the library and its apply (`refresh.py`, also a command line for the updaters) | `importer.py`, `site_import.py`, `ids.py`, `chunking.py`, `overlay.py`, `refresh.py` | — |

Top-level modules of `central_command/`: `config.py` holds every `CC_*` setting
(`settings`), with its comment as documentation; `graph_reembed.py` is the operator's
command line that re-embeds the graph offline under a closed gate; `google_consent.py` is the
operator's one-time consent command for the native Google client (DL-234: google-auth-oauthlib's
`InstalledAppFlow` on a loopback port, the refresh token written into `.env`, never printed); `google_mcp_grant.py` is the
operator's one-time command for answering the approvals Google's MCP servers ask for (DL-237: needs a terminal, never chooses by itself); `selfcheck.py` is the
application self-check — the install proved as the app, one implementation run
from the command line (`python -m central_command.selfcheck`) and from
`api/selfcheck.py`; it reads the spine directly and reports readiness only. The k3s `deploy/k3s/verify.sh` runs it as its last section on every run (two small model requests, the venv's interpreter under a minimal environment, skipped with a stated reason under `--clean-install`), and never from the updater's health poll or a timer.
`run_modes.py` is the run-mode guard (`central_command/run_modes.py`, stdlib
only): any of `CC_TEST_MODEL`, `CC_DEMO_MODE`, `CC_EXECUTOR_MODE` present, whatever
its value, refuses — the API's lifespan applies it to its own environment
before anything opens, and `deploy/k3s/verify.sh` runs it over the running
process's environ.
`background.py` (stdlib only) holds a strong reference to each fire-and-forget
`asyncio` task until it finishes, the asyncio docs' remedy for a task collected
mid-run; any tier may import it.

### The parts `DESIGN.md` does not describe

- **`api/backstops.py` is the task-create seam's provenance and loop breaker.**
  `routes.create_and_run_task` is the one task-create path; the `task` row
  records `created_by` (`operator` | `heartbeat:<schedule>` | `agent:<id>`;
  NULL on older rows, read as operator), `approved_by` (the approver, on a task
  created while `task.create` was gated; NULL since it left the gate),
  `parent_task_id`
  and `creator_chain` (agent ids, root first, including the immediate creator).
  All are derived server-side from `parent_session_id` — the creator from the
  session row, the parent task from `repo.task_for_session` — never from tool
  arguments; a creating session with no task of its own (chat, a consult
  specialist) inherits the chain, and takes as its parent task the task, of its
  nearest task-bearing ancestor session (`parent_session_id` — a mid-chain
  consult session is minted with its asker as parent — or the asking session
  on a consult proposal's `origin`). A creation is refused, with reason `self` (the assignee is the
  creator), `cycle` (the assignee is already in the chain, the orchestrator
  included), `depth` (the chain would exceed `task_max_depth`, default 3:
  agent-created tasks in the lineage including the new one) or `no-assignee`
  (an agent-created task must name one) or `fan-out` (the creating task has
  already made `task_fanout_limit` tasks, default 25, counted by
  `parent_task_id` so a retry-parked re-run in a new session continues the
  count; a creator with no task is counted by its session; the orchestration
  driver's `assign_work` lands on the same seam, counted against its project
  task, beside its own `orch_fanout_limit` park): it writes no row, emits
  `task.refused` (`ref_id` the parent task, else the creating session; payload
  `reason`, `chain`, `creator`, `agent_id`; plus `limit`, `created` on a
  fan-out) and returns a 422 naming the
  reason; `self` and `cycle` refusals also name the taskable teammates (the
  roster's `taskable_agent_ids()`, minus the chain) the creator may use
  instead. Operator and heartbeat creations are roots and never trip these.
  The three founding guards that kept the orchestrator out of agent-created work are gone: an agent-created task may be
  assigned to the orchestrator and runs as a project (its plan parks for the
  operator before round one); its children carry the project task as parent
  and the chain plus the orchestrator, so depth, cycle and fan-out hold. The
  driver pre-checks a whole `assign_work` batch against these (the i-th
  assignment judged with the i before it counted toward fan-out) before any
  child is created; a refusal is a problem line in the batch's tool result
  and one `task.refused`, and the orchestrator assigning to itself is
  refused early as a cycle. **The fan-out count and the task insert are one
  critical section:** for an agent creator `create_and_run_task` holds a
  transaction-scoped Postgres advisory lock (`repo.fanout_lock`, on a dedicated
  connection, keyed `hashtextextended('task-fanout:' || ref, 0)` where `ref` is
  the creating task, else the creating session — the key `count_child_tasks`
  counts by) from the backstop check to the insert, so N+1 simultaneous
  creations from one creator leave exactly N rows and one `task.refused`; the
  `create_task` tool is also `sequential`, so one run cannot race itself.
  **A creator may wait on the task it created** (`create_task(await_result=
  true)`): the tool creates and launches the task, then ends the run with a
  deferral carrying the task id; the driver parks the session `AWAITING_AGENTS`
  with `run_state.task_wait` through `consult.park_task_wait_deferred` (no
  gateway in the path). The task going terminal wakes it (`child_resolved`
  → `resume_task_wait`, the task's distilled outcome as the tool result), and
  so does the restart sweep; a task already terminal when the park commits is
  woken by the park itself. A refused creation (cycle, depth, fan-out) never
  parks, and a consulted specialist neither holds the tool nor parks.
- **`api/orchestration.py` is a driver; `runtime/orchestrator.py` is an agent.**
  The agent holds no `propose_*` tools — it recommends routing and changes
  nothing. The driver (tier ②) runs multi-agent *projects* as a durable plan →
  assign → receive → decide loop: it parks on deferred tool batches, creates
  child tasks, and resumes after decisions (`run_project`, `maybe_resume`,
  `resume_sweep`, `resume_parked_session`, `resume_consult_wait`,
  `resume_task_wait`, `retry_parked_task`, `continue_session`). It is also where
  the retry sweep lives (`retry_sweep`), because that sweep must reach
  `gateway.retry_execution`. **A stall of NO PROGRESS re-plans.** A stall that
  fires on `orch_stall_limit` consecutive rounds without progress records
  `no_progress` on its pending entry (`_park_stalled`); when the operator answers
  it, `maybe_resume` withdraws plan approval and zeroes the stall count, so the
  orchestrator submits a plan and parks for review again before its next
  `assign_work`. The round and fan-out backstop stalls and a `continue` window
  never withdraw it. **The restart sweep isolates its rows.** `resume_sweep`
  drives every unit of every worklist under its own guard: a row that raises is
  logged, listed in the result's `errors` list and, for a session, recorded as
  `session.resume_failed` (`after: "sweep"`); the sweep goes on. A parked
  orchestration whose state names no task lands FAILED with that reason (before
  it is claimed) and counts as such a row.
- **`api/nerve_gateway.py`** answers the cockpit's gateway wire protocol
  (request/response/event frames over WebSocket at `/ws`). It is a
  read-and-plumbing surface; writes go through the same gateway functions the
  HTTP routes call.
- **`api/hold.py`** is the update hold: pause the team, wait for in-flight
  agent work to land, then trigger the updater. The flag the runtime reads is
  `runtime/hold.py`, in memory on purpose. The hold has a `kind`: `update`
  (events `update.hold`, `update.triggered`, `update.hold_released`) or `restart`
  (Settings > Connection; the trigger carries `"action": "restart"`, and the
  events are `restart.hold`, `restart.triggered`, `restart.hold_released`). The
  kinds exclude each other (a 409), and both park runs under the stored reason
  `update_hold`, so the next process resumes either's.
- **`api/update.py`** serves the single-node profile's version check and
  upload/apply/status routes; the k3s profile's updater is driven from the
  cockpit server (`web/server/routes/cc-update.ts`) through systemd path units.
- **`gateway/capabilities.py`** is "executable truth": each `Capability` row
  carries `kind`, `gate`, `risk` (free text — what a wrong use costs),
  `holder`, `route` and `arguments`, plus `default_gate` that gate overrides
  resolve against, and, on every write, the server-held `reversibility`
  (`reversible | irreversible`), `target_args` (the arguments naming the write's
  world target, empty when it has none) and `acknowledge` (an override on it needs the
  operator's recorded acknowledgement and a shadow period of at least 1). The
  mark informs an override and forbids none, the Decisions Inbox shows it per
  action, and it bars auditor graduation (see "Who may approve what"); it is
  never read from the proposing agent's own `Action.reversibility`. Agent charters' capability sections are
  *generated* from pack grants over this registry at run start.
- **A bundled skill names a fact only one deployment has through an overlay
  marker, resolved at import in the API tier** (`skills/overlay.py`;
  `docs/decisions/process.md` DL-197). The marker is `<!-- overlay: <field> -->`,
  short form only, with `<field>` in `[a-z0-9_]+` and named in `FIELDS`, the one
  public index of the 19 fields (a line on what each holds, never a value; the
  field list is that dict, and `tests/test_skill_overlay.py` pins it to the
  markers under `skills/` in both directions). A marker never carries a value:
  the public tree holds field names, and the operator's overlay holds the text.
  The overlay is a directory of one `<field>.md` file per field, **outside the
  checkout** at `CC_SKILL_OVERLAY_DIR` (default `<state dir>/skill-overlay`,
  `settings.resolved_skill_overlay_dir()`), so it cannot be committed and the
  updater's `reset --hard` never touches it; the personal deployment points the
  key at a directory in its private repo, one copy. The importer renders each
  body when it imports (`importer.py`, in the decode-first phase), so the library
  holds the text agents read and the agent tier stays file-free; an overlay
  edit reaches the library only through a re-import of that skill. A field with
  no file, or no overlay directory at all, is not an error: the marker is
  removed (an agent never reads one), the generic text stands and the field is
  reported unresolved. Failures raise: `POST /api/skills/import` answers 422,
  naming file and line, for a malformed marker (anything opening
  `<!-- overlay` that is not the grammar) and for any marker in the
  frontmatter (which becomes the skill's id, title and summary, shown
  everywhere), and a non-UTF-8 or unreadable field file raises naming it. The
  import result and the `skill.imported` event carry the resolved and the
  unresolved field NAMES, never their values.
  `python -m central_command.skills.overlay check [--dir DIR] [--skills skills/]`
  is the read-only check: it lists each field resolved or not (and files that
  name no field, and markers outside `FIELDS`), prints no value, opens no
  database, and exits non-zero when any field is unresolved. Neither installer
  nor the updater seeds or copies the overlay. `runtime/` never imports the
  module (a test walks the source).
- **A version posted from a bundled file records where it came from.** When
  `import_skill_folder` reads a folder under the checkout's `skills/` tree, each
  version it posts carries `skill_doc.bundled_release` (the checkout's `VERSION`
  `version=` line), `bundled_path` (relative to the checkout) and `bundled_hash`
  (sha256 of the text as STORED, i.e. after the frontmatter strip and the
  overlay render, both done by `importer.normalise_doc_text`), and the library
  keeps that text in `skill_bundled_text`, keyed by the hash. A folder from
  anywhere else, and every hand post (`POST /api/skills/{id}/docs`), stamps
  nothing. An unreadable `VERSION` refuses the import (422) before any write.
  The `skill.imported` payload and the import result carry `bundled_release`.
- **A bundled doc follows the release unless the operator changed it; a doc they
  changed is kept and flagged for them, never overwritten** (DL-198, amended by
  DL-232; amending DL-119: the import at install stays create-only).
  `skills/refresh.py sync` runs at the start of a release (the updaters' step after
  the merge, below) and compares, per bundled doc, three texts as the library stores
  them: the stored BASE (the newest version's `skill_bundled_text` row: what the last
  release shipped to this library), the LIBRARY's current text, and the DISK text
  (the release's file under the checkout's `skills/`, through
  `importer.normalise_doc_text` with the overlay exactly as an import renders it). No
  git is read. Library equal to base: nobody edited it, so it takes the disk text with
  the release's provenance (`added_by` `updater`); a new doc or skill is added (a new
  skill's `default_agents` seeded create-only), and a doc the release removed is
  retired. Disk equal to base: the release did not change it, nothing happens.
  Otherwise the doc was edited here (a doc retired here, or one with no base, counts)
  AND changed by the release: the library's text is KEPT, a new version carrying it
  with the release's provenance records the new base, and a `skill_doc_flag` row
  flags it for the operator. A removed or retired doc has no version to carry the
  base, so its flag row alone records it. A flag is written once per (doc, change,
  base, release text), so neither the next start nor a later release that leaves the
  doc alone raises it again. Every write is one transaction that re-checks the
  library's text under a row lock (`repo.apply_bundled_skill_doc`), so an edit that
  lands meanwhile is never overwritten; that doc fails and the rest go on. A skill the
  operator retired is left alone. Reading the disk or the library fails the run before
  any write, and a tree with no bundled skills refuses rather than retiring every doc.

  ```
  python -m central_command.skills.refresh sync      # 0 done, 1 a doc failed, 2 could not run
  ```

  It opens the database directly, from the checkout's `.env` (`CC_REPO_ROOT`
  overrides the root it reads, blank in every deployment). The pre-update review's
  `review`, `check` and `apply --target --ref [--actor]` remain for one release
  (`refresh._LEGACY`): v2.126.0's updater calls `apply` after the merge, which runs
  the comparison, and `review`/`check` answer "nothing to review".
  `skill_doc_review` is unused and stays in `schema.sql`, which is additive only.

  The cockpit: the Skills page shows a banner while flags are open; each card puts the
  library's text beside the release's and offers take the release (retire, for a doc
  the release removed; reactivate, for one retired here), keep mine, or edit.
  `GET /api/skills/release-flags` lists the newest open flag per doc with both texts,
  and `POST /api/skills/release-flags/{skill_id}/{doc_key}/resolve {decision, content?,
  ours_hash}` decides it: 404 when nothing is open, 409 when the library text moved
  or the disk no longer renders to the flagged release text (take-release re-reads
  the file), 422 for a bad shape. RPC: `skills.release_flags`,
  `skills.release_flag_resolve`. Events: `skill.review_computed` per run (counts and
  doc names, never text), `skill.review_resolved` per decision, and the usual
  `skill.doc_added` / `skill.doc_retired` / `skill.created`. Nothing about the bundled
  docs gates an update.
- **Agents correct the skills they use, through the gate** (DL-215). The
  `skill-propose` pack (`propose_skill_create`, `propose_skill_doc`,
  `propose_skill_correction`; capabilities `skill.create`, `skill.doc_add`) is
  held by every roster agent but the auditor, the graph auditor and the editor:
  seeded by the widening at the end of `schema.sql` (the story 4.9 precedent; a
  revoked grant is never resurrected) and carried by every hiring loadout but
  the editor's. A project run of the orchestrator drops it, as it drops
  `task-create`. `skill.doc_add` on an existing `doc_key` appends a new version
  (`is_current` moves, the old version stays readable), and the Inbox diffs the
  proposed content against the current version (`skill_diff`). A correction
  (`runtime/skill_corrections.py`, `build_correction`, shared by the tool and
  reflection) is one span of the document's CURRENT text that must occur
  exactly once, and its replacement, applied at propose time: the proposal is
  an ordinary `skill.doc_add` carrying the whole corrected document as
  `content`, the span as `correction`, the unified diff in `expected_effect`
  and `base_version`, the version the span was applied to; `describes`,
  `source_url` and `captured_at` are carried over from that version, so a
  corrected capture keeps its source and its capture time. Before any span is
  matched the tool checks, in order, that the agent holds an active grant for
  the skill (one refusal sentence whether or not the skill exists: skill grants
  are a read boundary) and that the run loaded the skill's guidance (a
  `load_capability` call and its return in `ctx.messages`, the
  `reflection.loaded_skills` rule; a reference `doc_key` needs the guidance
  load too). A span found zero or several times returns a refusal the model
  can act on and proposes nothing; a document stored with CRLF throughout is
  matched on its LF view and written back with CRLF. `park_proposal` keeps `base_version` only on a tool-built proposal
  (one the model wrote is stripped), and the Executor re-checks it
  (`WORLD_CHECKS["skill.doc_add"]`, target `skill_doc:<skill>/<doc_key>`, and
  again inside the write's transaction with the current row locked,
  `repo.StaleSkillDoc`, whose loser of a race names the version it lost to): a moved document is `world_moved`, nothing is written,
  and the drafter is resumed to redraft. An unstamped `skill.doc_add` is not
  re-checked.
- **Work is recorded in the tracker, lasting facts in the graph (DL-222).**
  Each thing has one home: an issue's state and every decision about it live
  in the tracker and the stored plan (the reason as a comment on the issue),
  and the graph holds what is still true once the work is closed, including
  the outcome of finished work. The rule is stated where an episode can
  start: the `graph-propose` pack (DL-213), the session-close distill prompt
  (`reflection.LESSON_ROUTING`; a lane closed `concluded` distills no episode,
  because the run that asked records what it settled) and the assistant's
  charter, which also asks what finished work left. An issue's comments are a
  read on request: `jira_get_issue` carries a count-and-newest pointer and
  `jira_get_comments` returns a bounded page, newest first.
  `jira-comment-propose` is `jira.add_comment` alone, for an agent that may
  say something on an issue and change nothing else about it.
- **Session-close reflection proposes at most one skill correction**
  (`runtime/reflection.py`, beside its three lessons and one self-nomination,
  `CC_REFLECTION_SKILL_CORRECTIONS`, default on). The distill prompt carries
  the current guidance text of each skill the session loaded (a
  `load_capability` call AND its return, read off the persisted record), the
  preference ladder and the do-not-capture list. A returned correction is
  checked in code before any proposal: the skill was loaded and is granted;
  the quote clears a floor (at least 20 characters and 4 words after
  `claim_supported`'s normalisation) and is one verbatim span of a single
  operator prompt or tool return of the session, never the agent's own text,
  thinking or tool-call arguments, and never a `load_capability`,
  `search_*_reference` or `search_my_sessions` return; and the span applies
  to the current text exactly once. The drafted proposal must equal the one
  computed at close in every argument, its intent and its evidence claims (a
  reworded `why` is dropped and recorded); the drafting sub-run's
  `TriageDeps.loaded_skills_from` names the closed session, so the tool's read
  check reads the load from there. A failure is recorded as `reflection.skill_correction_dropped`
  `{agent_id, skill_id, doc_key, reason}` and nothing parks. A passing one is
  drafted in its own session by `_propose_skill_correction` (packs narrowed to
  `skill-propose`), parked through `park_proposal` with the drafter as
  `agent_id` only if the drafted content equals the content computed at close,
  and carries the quote as a `record` evidence entry with
  `claim_matches_source: true`. Reflection runs for a `graph-propose` holder as
  before; a `skill-propose` holder without it reflects only when its session
  loaded a skill, and then only for the correction. The grant check is the
  same as the episodes': reflection reads the agent's grants first, and the
  parked capability is one the agent holds, so the Inbox raises no
  outside-the-grants flag.
- **The note store: a few approved notes in every fresh prompt** (DL-217, FR-53).
  The graph is query-driven, so a standing fact nobody queries is never seen,
  and the operator is never its subject (FR-31); the note store is the small,
  always-loaded complement. One table, `agent_note` (`note_` + hex id; `agent_id`
  the DRAFTER and, for `private`, the only reader; `scope` `private` |
  `operator`, a check constraint; `text`; server-set `origin`, `agent` today;
  `proposal_id`, `source_session_id`, `source_quote`; `created_at`; `retired_at`
  and `retired_by`, the retiring proposal). Append-only: no update of `text`, no
  delete; retirement is a timestamp, so the class is reversible and an override
  or a graduated auditor may later decide it like any other.
  - **Two capabilities, both `human`, both reversible:** `memory.note_add`
    (`scope`, `text`, optional `retire_ids`, plus the stamp below) and
    `memory.note_retire` (`note_id`, `reason`), with `ARG_SPECS` rows, `local`
    dependencies and Executor handlers that are the store's only writers
    (`repo.add_agent_note`, `repo.retire_agent_note`; a source walk pins it).
    The owner is the gateway's `proposer`, never an argument. `note_add` retires
    the named notes and inserts the new one in ONE transaction under one
    advisory lock, and refuses, nothing written, when the scope's usage would
    pass its budget — the Executor is the authority, because the store can
    change between propose and approve. The refusal is a plain `ExecutorError`
    (semantic: FAILED, the drafter redrafts); counts are written `<n>chars` so
    the text classifier can never read a 429. A `retire_id` must be an ACTIVE
    note the proposer may retire: its own private note or any operator note.
  - **Budgets** are two keys of the `context_settings` app setting, beside
    compaction: `note_budget_private_chars` (2,000, per agent) and
    `note_budget_operator_chars` (1,500, all operator notes together),
    accepted by `PUT /api/context/settings` only as strict positive integers.
  - **The tools** (`note-propose`: `propose_note(scope, text, source_quote,
    retire_ids)`, `propose_note_retire(note_id, reason)`) build the proposal in
    code (`runtime/notes.py`). `source_quote` is one contiguous span, checked
    with `claim_supported` per part of THIS session's record (persisted plus
    `ctx.messages`), excluding the system prompt, a compaction summary and the
    agent's own words (text, thinking, tool-call arguments — the `propose_note`
    call itself included). An ellipsis is refused outright. A failure is handed
    back in-run and nothing parks. The tool stamps `source_quote`,
    `source_session_id` and `quote_source` on the action and checks the budget
    for the reviewer's arithmetic in `expected_effect`; `park_proposal` keeps
    the stamp only on a tool-built proposal and records the quote's verdict
    (`_note_quote_verdicts`, a redraft included), `propose_action` hands a
    hand-built `memory.*` action back, and the Executor refuses an unstamped
    note.
  - **Operator authorship is read from the record and fails closed.** An
    operator-scope quote must be found in ONE text that
    `repo.operator_words_for_session` attributes to the operator in this
    session: a `chat.operator_message` event (actor `operator`, emitted by
    `nerve_gateway._chat_send` with the TYPED words only, before attachment
    text is appended, and only once `_turn_will_be_accepted` has run the
    callee's own refusal checks), counted only when its words are also in a
    user prompt of that session's transcript; an `orchestration.item_answered`
    answer of an ask of this session, or that ask's discussion-lane chat
    messages (same transcript rule, against the lane); the feedback of a
    `proposal.decided` rejection of this session's proposal; or the note of a
    `work.reopened` on a work item this session handled. A message role proves
    nothing (a triage prompt IS the email; a chat part can carry
    `<operator-attachment>` text; a heartbeat nudge and a re-run's copied
    opening are user prompts too), and neither does `task.created_by =
    'operator'`, which records who called the create, not who wrote the text
    (graph remediation creates operator tasks from mail-derived episode text;
    the Task Board appends attachment text). So everything else — mail,
    documents, attachments, tool results, any task's instructions, the agent's
    own words — is refused with a sentence that says to use `private` or ask
    the operator. Retiring an operator-scope note needs the same proof
    (`propose_note_retire(note_id, reason, source_quote)`, stamped, the
    Executor refusing an unstamped one); a private retirement needs none, and
    an add's `retire_ids` may name only notes of its own scope (tool and
    `repo._active_retirable`). On both scopes a quote must clear the note
    path's floor: at least four words and twenty characters after
    `claim_supported`'s own normalisation (`notes.QUOTE_MIN_*`).
  - **Review fixes (2026-11-15).** A note is ONE line: `notes.one_line`
    collapses every whitespace, control and format character at build time (so
    the operator reviews the stored bytes), `repo.add_agent_note` refuses text
    that still carries one or a note id / block header
    (`repo.note_text_problem`), and rendering collapses again. A reflection
    drafting session carries `quote_session_id` and `reflection_drafting` in
    its `run_state`, written before it runs, so a redraft resumed with plain
    deps stays grounded in the closed session (`notes.resolve_grounding`) and
    a drafting run never grounds in itself. Both handlers are idempotent on the
    proposal: a re-executed add returns the note it wrote, a re-executed
    retirement succeeds.
  - **Second review round.** The characters a note may not hold are ONE
    predicate, `contract.note_forbidden_char` (category C*, every whitespace
    but the space, the line and paragraph separators, and an explicit set of
    visible-as-nothing characters: the braille blank, the Hangul fillers, the
    combining grapheme joiner, two Khmer vowels and every variation selector);
    `notes.one_line` removes them at build time and `repo.note_text_problem`
    refuses them. Every draft of a reflection drafting run, redrafts included,
    stays private and retires nothing (`notes.resolve_grounding` reports the
    run; the tools refuse otherwise); the drafting session is created only
    after its builder ran. `contract.models._normalize`, the one quote
    checker's normalisation, is Unicode-aware (NFKC, casefold, runs of
    `[\W_]` to a space) and byte-identical to the old ASCII rule on ASCII; the
    note floor holds a quote with no ASCII word character to its character
    count only.
  - **Rendering: one seam.** `notes.standing_sections(agent_id)` returns the
    roster (`roster.team_section`) followed by the notes block, and every
    fresh-run path passes it as `build_charter`'s `team_section`, so the block
    lands after the generated capability list: the operator notes (oldest
    first), then the agent's own private notes, each line `- [note_id] text`,
    each group headed with its usage (`[1,474 of 1,500 chars]`), under one
    framing line (approved facts and preferences that do not override the
    operator's current request, the charter, or any gate). An empty store
    renders nothing; the auditors get no block (`NO_NOTES_AGENTS`); a resume
    keeps the prompt its session was started under. The routing classifier
    (`orchestrator.build_orchestrator`) and the reflection distiller are not
    agent sessions and build no charter. `tests/test_agent_notes.py` walks the
    source: nothing but `runtime/notes.py` may reach `roster.team_section`,
    and every call to a prompt builder must pass the standing sections unless
    it is the resume factory `build_agent_for`.
  - **Review flags** (`policy.check_note_content`, in the Inbox review and
    `overrides.review_flags`, advisory): a note naming a capability the
    registry does not have, and a note that starts with or consists mostly of
    "always", "never", "you must", "do not" ("a note is a fact, not an
    instruction").
  - **Who holds the pack:** every roster agent but the auditor, the graph
    auditor and the editor (the skill-propose widening's shape, at the end of
    `schema.sql`; never resurrects a revoked grant), and every hiring loadout
    but the editor's. The orchestrator's project rounds drop it and a consult
    sub-run never offers it (`NON_ADVISORY_TOOLS`).
  - **Reflection** asks a `note-propose` holder for at most
    `CC_REFLECTION_MAX_NOTES` (default 1; 0 is off) PRIVATE notes inside the
    distill call it already makes — notes never buy one. A lesson is a world
    fact (an episode) or a standing convention (a note), never both: a note
    whose text repeats an episode of the same reflection is dropped. Each note
    goes through `build_note_proposal` grounded in the closed session
    (`TriageDeps.quote_session_id`, server-set), and a failure is recorded as
    `reflection.note_dropped` `{agent_id, text, reason}`; a passing one is
    drafted by `_propose_note` in its own session and parked only if it is the
    note distilled at close.
  - **Read API:** `GET /api/agents/{agent_id}/notes` — the agent's private
    notes and every operator note, active and retired, with `proposal_id`,
    `retired_by` and timestamps, plus both budgets and the usage. No write
    route exists. Events: `note.added`, `note.retired` (actor the approver).
    The cockpit shows the store, with the agent's other learned things, in the
    workspace Memory tab (§5); `GET /api/agents/{agent_id}/learned` is the
    companion read for that view (approved skill documents the agent proposed,
    and its pending learning proposals).
- **The calendar plan ledger: which events are the EA's own** (DL-221 step 3,
  FR-54). One table, `calendar_plan_event` (`event_id` as the provider returned
  it, `calendar_id`, `kind` `placeholder` | `work_block`, `issue_key` and the
  local `plan_date` for a work block only, `issue_snapshot` (jsonb: the issue as
  the tracker held it when the block was recorded or last shown, see below),
  `proposal_id`, `created_at`, `retired_at`, `retired_by`), one ACTIVE row per (calendar, event) by a
  partial unique index; never deleted, retirement is a timestamp. Every event
  not in it is a commitment. Its only writers are `repo.record_calendar_plan_event`
  and `repo.retire_calendar_plan_event`, called only by the Executor (a source
  walk in `tests/test_calendar_plan_ledger.py` pins it):
  - `calendar.create_event` with the optional `plan` argument (`{kind:
    placeholder}` or `{kind: work_block, issue_key, date}`, shape-checked from
    `ARG_SPECS` in both tiers, never sent to the provider) writes the row after
    the create, from the event id in the RESULT. A failed ledger write fails the
    action; on Google the retry asks for the same derived id, reads its own event
    back and writes the row then, and the unique index makes a repeat a no-op.
  - `calendar.adopt_event` (`event_id`, `kind` fixed to `placeholder`,
    optional `calendar_id`; `human`, reversible, dependency `calendar`, in
    `calendar-propose`) reads the event through the façade first (a missing
    event is a semantic NO, an outage parks) and writes the row; it changes
    nothing on the calendar. A re-execution by the same proposal is a no-op;
    an event that already has an active row is refused.
  - `calendar.delete_event` retires a known event's row after the delete
    succeeds; `calendar.update_event` keeps the row, and when it moves a work
    block's start it sets the row's `plan_date` to the local date of the new
    start (step 4a; `repo.move_calendar_plan_event_date`).
  - `calendar.release_event` (`event_id`, optional `calendar_id`; `human`,
    reversible, dependency `local`, in `calendar-propose`; step 4a) retires the
    event's active row and changes nothing on the calendar, so a wrong adoption
    or a block kept as an ordinary event is undone without deleting it; no
    active row is a refusal, a re-run by the same proposal a no-op.
  Each ledger write is stated in the action's result line, so the log's
  `proposal.executed` records it; no event kind was added. The EA's brief marks
  every calendar event `plan_kind` (`work_block` with `issue_key` and
  `plan_date`, `placeholder`, or `commitment`), lists `work_blocks_not_listed`
  (the day's ledger work blocks the window does not show), and explains the
  kinds, the ledger and `free_time`, the only place a work block may be
  proposed. The morning contact proposes the day's blocks as one proposal (one
  create per block); the mid-day check-in proposes moving the EA's own blocks
  only on a slip.
  **Blocks are checked against the tracker at every planning run** (DL-221).
  `issue_snapshot` is `ea_plan.snapshot_of()`: `summary`, `status`,
  `status_category`, `due_date`, `priority`, `estimate_hours`, `assignee`,
  `labels` (sorted), the planning fields by name (`stakes`, `value`,
  `lateness_loss`, `deadline_type`), `description_hash` (never the text),
  `updated` (the tracker's stamp) and `comments` (`count`, `latest_id`,
  `latest_created`). The Executor writes it from a tracker read made BEFORE a
  work block's `calendar.create_event` (an outage parks the action on `jira`
  with nothing created, the capability's table entry staying `calendar` and the
  error carrying the `jira` stamp as `plan.record_day`'s does; a 404 refuses the
  block; no tracker stores null) and refreshes it when `calendar.update_event`
  moves an active work block (the same rules); it is never an argument.
  `ea_plan.blocks_to_review()` is pure and returns `finished` (status category
  Done, or the tracker says the issue does not exist: fact), `changed` (for the
  other blocks, `snapshot_changes` field by field and the comments newer than
  the snapshot's marker, capped and quoted as data; a null snapshot is a
  baseline and reports nothing) and `advance`. Its read `block_review()` takes
  the ledger and ONE `key in (...)` search bounded by `plan_backlog_limit`,
  reads an issue in full (`get_issue`, `list_comments`) only when the search's
  `updated` differs from a block's snapshot or the snapshot is null, asks alone
  any key the search did not return (only that read can say "deleted"), and fails
  closed: an outage raises (the brief's `blocks_to_review` key degrades to
  `available: false`) and is never "missing", and issues it could not answer
  for are named in `issues_not_read` with `complete: false`. All four planning
  briefs (`morning_report`, `check_in`, `week_ahead`, `digest`) carry the key,
  with one shared framing: a `finished` block is removed with
  `plan.remove_finished_block` straight away (with a suggested replacement for
  the freed time, proposed only once the operator agrees), every `changed`
  entry is reviewed and judged by the assistant, a move or a removal of an open
  issue's block is proposed only after the operator answers, and the message
  ends with the changes judged not relevant. `plan.remove_finished_block` (the
  `plan-propose` pack; dependencies `jira` and `calendar`; irreversible like
  `calendar.delete_event`, of which it reuses the delete, the restore record
  and the ledger retirement) refuses, deleting nothing, unless the Executor
  reads at execution that the ledger holds an active work block for the event,
  that its creating proposal's `agent_id` is the `proposer` the gateway
  passes, and that the issue is closed or gone (an open issue is a refusal; an
  outage parks); `calendar.release_event`, by contrast, only retires the row.
  **Shown once:** after `_ea_contact`'s run returns (it is awaited) and did not
  park, stop or fail to start, the contact calls
  `repo.advance_calendar_plan_event_snapshots`, which moves each block's
  snapshot to the state the brief SHOWED (compare-and-set on the snapshot it
  read, so a refresh by the Executor in between is kept); a run that raised
  advances nothing. A finished block is never advanced: it stays listed until
  retired.
- **The stored day plan and its review** (DL-221 step 4a, FR-54; design record
  D6). Two tables, both written only by the Executor after approval (a source
  walk in `tests/test_day_plan.py` pins `repo.record_day_plan` and
  `repo.record_day_plan_outcomes` to it), neither ever deleted from:
  - `day_plan` (`plan_date` local, `proposal_id`, `action_key`, `items` JSON,
    `created_at`, `superseded_at`): at most one ACTIVE plan per date by a
    partial unique index; a later plan supersedes by timestamp. Written by
    `plan.record_day` (`date`, `items` of one to ten `{issue_key, reason}`,
    each key once, shape in `ARG_SPECS`): the handler re-reads each issue's
    planning numbers from the tracker at execution (`ea_plan.planning_numbers`,
    `jira.get_issue` per key, ranked by `ea_backlog.rank()`) and stores those,
    never the agent's; an issue the tracker answers it cannot read is stored
    with the numbers null and named in the result line, and a DOWN tracker parks
    the action (the error is stamped `jira`). A retry under the same
    `action_key()` returns the stored plan before any read.
  - `day_plan_outcome` (`plan_date`, `issue_key`, `done`, `actual_hours`,
    `note`, `planned`, `proposal_id`, `action_key`, `created_at`,
    `superseded_at`): one ACTIVE row per (date, issue); a later record replaces
    by timestamp. Written by `plan.record_review` (`date`, `outcomes` of
    `{issue_key, done, actual_hours?, note?}`); `planned` is computed from the
    date's active plan, so an outcome for unplanned work is accepted and marked.
  Both capabilities are `human`, reversible (a later record supersedes),
  dependency `local`, in the new `plan-propose` pack, which `EA_TEMPLATE`
  carries (not seeded in `schema.sql`). The morning plan's proposal carries
  `plan.record_day` FIRST and the `calendar.create_event` blocks after it. The
  brief gains `plan` (morning and check-in: today's stored plan in brief form
  or `no plan stored`) and `plan_review` (the evening contact: `ea_plan.review`
  of today, degraded on an outage); the evening framing is the REVIEW and
  records the outcomes as one `plan.record_review` proposal. The backlog's
  latest start pads each estimate by `ea_plan.padding()`: sum of actual over
  sum of planned estimate hours across the outcomes of the last
  `plan_padding_window_days` (30) days that carry both, 1.0 below
  `plan_padding_min_samples` (5), clamped to 1.0-3.0; the block reports
  `padding` and `padding_samples`.
- **Enrichment: the planning fields are proposed** (DL-221 step 4b, FR-54;
  design record D3's write side and D8). One gated capability,
  `jira.set_planning_fields` (`issue_key` and at least one of `stakes`,
  `value`, `lateness_loss`, `deadline_type`, `estimate_hours`, `due_date`;
  shape in `ARG_SPECS`, an unknown argument or a null refused; `human`,
  reversible, target `issue_key`, dependency `jira`), handled by
  `executor._jira_set_planning_fields` → `jira.set_planning_fields`: the four
  custom fields resolved by the `plan_field_*` NAMES the ranking reads (a name
  the tracker does not declare is refused by name, nothing written), the due
  date as `fields.duedate` and the estimate as
  `update.timetracking[{edit: {originalEstimate: "<minutes>m"}}]`, in ONE
  `PUT /issue/{key}` on both flavours. It sits in TWO packs, the same object
  in each: `plan-propose` (the EA, whose one tracker write it is) and
  `jira-propose` (the tracker's owner); capabilities are a set in every grant
  view and the charter section lists each once. `jira.create_issue` takes
  `estimate_hours` too (`fields.timetracking.originalEstimate` in the create
  POST), and its pack notes say a new issue carries its planning fields in the
  same action. The read is `jira_planning_gaps` (`jira-read`; `@parkable_read`,
  `TOOL_DEPENDENCY` `jira`; registry row `jira.planning_gaps`):
  `ea_backlog.planning_gaps()`, the backlog's own read (`ea_backlog._read`,
  shared with `backlog()`) and `rank()`'s `missing`, filtered by a pure
  `gaps()` to the rows missing a planning input, soonest due first, at most
  `plan_enrich_per_run` (10), with the totals, the unit (and the points
  scale), the map from each missing input to its argument, and the arguments
  the tracker cannot take (`planning_fields.cannot_write`). The seeded
  `jira-hygiene` schedule's instructions carry the nightly checklist (a fresh
  database only; the text to paste is in `docs/QUEUE.md`), and the evening
  framing and the built-in EA charter propose an unscored issue's numbers from
  its stakes as one proposal after the review's record.
- **The weekly plan and the quarterly review** (DL-221 step 5, FR-54; design
  record D9). The EA's contact kinds are `morning_report` (the plan),
  `check_in` (the replan), `digest` (the evening review), `week_ahead` (the
  WEEKLY PLAN), `quarter_ahead` (the QUARTERLY REVIEW, new) and
  `onboarding_tour` (`EA_CONTACT_KINDS` in `heartbeat/actions.py`, enforced by the
  `ea.contact` row's `choices`). The weekly plan's brief carries `week`
  (`ea_calendar.week(1, 7)`: per day `available` or its reason, and for a known
  day the timed events split by the plan ledger into `commitments`,
  `work_blocks` and `placeholders` by `_annotate_week`, `conflicts`,
  `free_minutes`, `free_time` and `overbooked`; the days read one after
  another, an outage raising), `deadlines` (`ea_plan.deadlines(7)`: every
  backlog issue due from today through seven days on, against the minutes of
  the ledger's active work blocks planned for it from today through its due
  date, read from the calendar one event at a time, and its estimate times the
  padding: `covered`, `partly`, `none` or `unestimated`) and `audit`
  (`ea_plan.audit(7)`: over the days ending yesterday, from the record only,
  the days with a stored plan, items planned, done, not done and unknown, the
  estimated against the reported hours and their ratio, the hours by tier, the
  issues that slipped most often, the work blocks created, moved off the date
  their creating proposal gave them and retired, and the unplanned outcomes;
  a window with no stored plan carries `no_record` instead of the counts). The
  weekly plan proposes blocks for uncovered deadlines as one proposal of
  `calendar.create_event` actions with `plan: {kind: work_block, ...}` and no
  `plan.record_day`. The quarterly review's brief carries `audit` and
  `deadlines` over `plan_quarter_days` (90), the backlog and the lines of
  effort, and the calendar block for tomorrow only, no `week`. Each block is
  degraded on failure; `week` and `deadlines` are left out when their
  integration is not configured. The EA's seeded schedules are
  `ea-morning-report`, `ea-checkin`, `ea-digest`, `ea-week-ahead` and
  `ea-quarter-review` (09:00 on the first day of each quarter), all born
  disabled, plus the disabled one-shot `team-tour`.
- **The staffing agent and the delegated block** (DL-221 step 6, FR-55;
  design record D10 and D2's `delegated`, on the 2026-08-21 staffing record,
  DL-176). The staffing agent is a hire-menu template, `TEMPLATES["staffing"]`
  in `runtime/templates.py`, never a founding member and never seeded or
  registered at start: its charter is a finished document
  (`runtime/staffing_profile.py`, filled with the operator's name for the hire
  and their words for it), its roster role is the template's fixed line, it is
  hired taskable and consultable, and the hire route refuses a second while
  one is ACTIVE (`HireTemplate.role`, `consultable`, `one_per_team`). Its packs
  are `graph-read`, `jira-read`, `jira-propose`, `ask-operator`, `record-read`,
  `task-create`, `session-recall`, `skill-propose` and `note-propose`; an
  assignment is a gated `jira.assign_issue` proposal. Its load read is
  `jira_team_load` (`jira-read`; `@parkable_read`, `TOOL_DEPENDENCY` `jira`;
  registry row `jira.team_load`): `ea_team.load()`, one search by
  `plan_team_jql` (default `statusCategory != Done AND assignee is not EMPTY`)
  up to `plan_team_limit` (500), computed per assignee by the pure
  `team_load()`, the unassigned count from a second search with the one
  `assignee is not EMPTY` clause turned round (`unassigned_omitted` with the
  reason when the JQL has none, several, or an ORDER BY), `truncated`, and
  `cannot_show`, the line saying work outside the tracker is invisible. Its
  weekly load report is a `task.create` schedule the operator creates after
  the hire (the text is in `docs/QUEUE.md`); nothing seeds it. Every EA contact
  that carries `backlog` also carries `delegated` (`ea_team.delegated()`, by
  `plan_delegated_jql`, default `reporter = currentUser() AND assignee !=
  currentUser() AND statusCategory != Done`, bounded by `plan_backlog_limit`
  and `plan_brief_items`): each issue with its assignee, status, due date,
  `overdue` and `days_since_update`, ordered by due date (overdue first), no
  due date last; degraded on failure, and left out when the tracker is not
  configured, the setting is empty or the search finds nothing. The weekly
  plan's brief also names `staffing_agent` (its id and name, found by the
  template id) when one is ACTIVE, and the weekly framing and the built-in EA
  charter send every assignment question to it through `consult_agent`; the
  assistant recommends no assignee and proposes no assignment itself.
- **The Executor replays by cursor.** The completed-actions list is the
  cursor, and the Executor writes it into `proposal.retry_state` around every
  action of every execution, a first one included (DL-218): the action in
  flight (`in_flight_index`, `in_flight_capability`) before it starts, its
  result and `next_action_index` after it returns, guarded on `EXECUTING`. A
  completed action therefore never re-runs, whatever stopped the execution,
  and an execution stopped with no verdict after an action may have landed
  parks `interrupted` instead of going back for a fresh approval. A finished
  proposal keeps its cursor (every result, nothing in flight). The ONE action
  in flight — failed on a timeout, or cut off by a stop — is run again by a
  retry, under the same per-action key (`executor.action_key()`: proposal id
  and absolute action index, control-plane, never an argument; DL-219). Four
  creates use it so the re-run lands on what the first attempt made:
  `calendar.create_event` on Google sends a client event id derived from it
  (Google's 409 on a second insert is read back as "already created"; an
  event cancelled since is refused, not recreated), `graph.create_node` and
  `graph.create_edge` stamp it and look it up under a lock in the creating
  transaction, and `loe.record_checkin` writes it to a unique column. Every
  other capability (Exchange mail and calendar, Jira, Confluence, LiteLLM,
  MCP tool calls, mail send and the rest) may still apply twice; that is open
  (PRD §6.2).

## 3. Lifecycles, as built

### Wake sources

An agent run starts from exactly **three** sources: the **heartbeat** scheduler
(`heartbeat/engine.py` firing a governed schedule row), the **ledger
dispatcher** (`ingest/dispatcher.py` claiming a work item), and **direct
tasking** (the operator, a heartbeat action, the orchestration driver, or an
agent's own `create_task` call, all through `create_and_run_task`). An agent
creating a task is a trigger, not a gated write and not a gate exemption: no
proposal and no inbox item; any active agent but the auditor may create and
assign one to any agent, the orchestrator included, bounded by depth 3, self/
cycle and fan-out 25, with a refusal returned as text and recorded loudly as
`task.refused`; the run it starts gates its own world changes like any other. There is no event-subscription wake and no
agent-to-agent request event: collaboration is a **consult** (the asker parks
`AWAITING_AGENTS`) or a **task**.

### Proposal

```mermaid
stateDiagram-v2
    [*] --> AWAITING_HUMAN: runtime/proposals.park_proposal — persist, then emit proposal.created
    AWAITING_HUMAN --> EXECUTING: gateway.approve_and_execute → repo.claim_proposal_for_execution
    EXECUTING --> EXECUTED: repo.set_proposal_executed (provenance stamped)
    EXECUTING --> RETRY_PENDING: dependency DOWN → repo.park_proposal_retry
    RETRY_PENDING --> EXECUTING: retry sweep or the operator's retry-now → gateway.retry_execution (an interrupted one: only the operator's flag); the Executor re-checks the world before the first remaining action
    RETRY_PENDING --> WITHDRAWN: gateway.dismiss_proposal — one SQL-guarded transition; the execution is withdrawn, the task FAILED
    EXECUTING --> FAILED: the dependency said NO, or the world moved (proposal.failed carries world_moved) — drafter RESUMES; every redraft parks, linked by proposal.redraft; at CC_WORLD_MOVED_REDRAFT_LIMIT the drafter is NOT resumed (proposal.redraft_limit_reached)
    AWAITING_HUMAN --> REJECTED: gateway.reject_with_feedback — drafter RESUMES and may redraft a new proposal
    AWAITING_HUMAN --> WITHDRAWN: gateway.dismiss_proposal — folds released, session closed, drafter NEVER resumed
    EXECUTED --> [*]
    FAILED --> [*]
    REJECTED --> [*]
    WITHDRAWN --> [*]
```

- **Before the gate.** A `propose_*` tool validates argument shape against
  `contract.ARG_SPECS` (a malformed draft goes back to the model as a
  `ModelRetry`, up to `max_retries=10`), then the run pauses at a deferred call
  and `park_proposal` is the one path into the queue. **A draft states its
  confidence** — in the runtime tier only. For the four tools whose `proposal`
  argument the model writes (`packs.AGENT_AUTHORED_PROPOSE_TOOLS`),
  `runtime/tools._validate_proposal(agent_authored=True)` hands back a draft with
  no `confidence` or an empty `confidence.rationale` through
  `contract.validate_proposal_shape`; the other propose tools build their
  proposal from plain arguments, carry no confidence and are exempt, and the
  Executor never sees the proposal around its actions, so the check cannot live
  there. `charter.update`'s `rationale` is in `contract.ARG_SPECS`, so both tiers
  check it. The generated propose guidance says to state a confidence.
- **The claim check (DL-016, DL-230).** A quote of a mail (`kind='email'`) or
  of the operator (`kind='operator'`) is re-checked against the recorded source
  and the verdict stored on the evidence as `claim_matches_source` (`true`,
  `false`, or absent = NOT CHECKED); `false` is the Inbox's "unverified quote"
  badge and parks an override (`overrides.review_flags`). The rule is
  `contract.quote_supported`: after `claim_supported`'s normalisation, one
  contiguous passage of the source (any length), or ordered, non-overlapping
  verbatim segments of at least four words each, joined in the claim by an
  ellipsis or run together; framing words, paraphrase, reordering and shorter
  pieces fail. Each source is tried on its own. The sources: the claimed mail's
  stored text and read attachments, its surveyed siblings (first draft), and
  every mail the run's OWN record shows `mail_read` returned or a `mail_search`
  snippet of a mail outside the queue, read from the `tool-return` part's
  METADATA (`tools.MAIL_TEXT_METADATA_KEY`: the tool returns a pydantic-ai
  `ToolReturn` whose metadata is exactly the mail text it showed; the model is
  never sent it and cannot write it, the record keeps it through a resume and
  the working window's clearing, and the window's size estimate leaves it out),
  never the agent's `source_ref` (`proposals.read_mail_sources`; a session
  recorded before the metadata is read by its old text marker, a labelled
  legacy fallback); for an operator quote, every word
  `repo.operator_words_for_session` attributes to the operator in the session
  (the current rejection first), and a match repoints the entry at the event it
  matched. The first draft checks in `run.ingest_and_propose`; every later leg —
  a redraft, a follow-on, a proposal parked after an operator answer
  (`questions._settle`) — through `proposals.session_source_evidence`, in the
  runtime tier so both tiers reach it. A description a tool builds from
  headers (`mail.report_spam`, `mail.move`, `mail.unsubscribe`, `mail.send`, a
  bulk dismissal's count) is recorded as `kind='mailbox'` and never judged.
  Recorded verdicts are never backfilled.
- **At the gate.** `proposal.decided` is emitted inside
  `approve_and_execute` *before* `executor.execute()` runs. The Executor
  re-runs the same shape validation over every action before the first one
  runs, then the override backstop, then **the world re-check**, then the
  handlers; `proposer` comes from the gateway, never from the agent's
  arguments. The re-check (`executor.WORLD_CHECKS`) is a fresh read of each
  stateful target through the very function its handler calls first
  (`confluence.update_page`: the page version, and a page gone at the check (a 404 on a draft made against a page that existed) is world-moved too; `jira.transition_issue`: the
  transition list, judged against the issue's `updated` and the proposal's
  `created_at`; `graph.delete_episode`: the recomputed preview;
  `charter.update`: the target's CURRENT charter version against the
  `base_version` `park_proposal` stamped from the version the drafting session
  was SHOWN, recorded in its `run_state.charter_shown` — an unstamped action
  is not checked, and the write compares again inside its transaction), run for each
  target's FIRST action among the actions being executed (a later action on a
  target an earlier one changes is checked by its handler at its turn), on
  every execution alike: the first, a sweep's retry and the operator's
  retry-now of an interrupted one. A mismatch fails with `world_moved` before
  anything new runs (for an interrupted proposal the report adds that the
  action in flight at the restart may itself be the change); a DOWN read parks the proposal like any DOWN. Creates,
  sends and the other capabilities are not re-checked.
- **After the gate: a NO, and the world moved.** A semantic failure lands the
  proposal FAILED, releases its folds, emits `proposal.failed`
  (`failed_capability`, `error`, `transient`, `completed_actions`,
  `world_moved`) and resumes the drafter with the honest partial report.
  `world_moved` is set when the handler raised the typed verdict
  `contract.failures.WorldMoved` (decided by type, never by text; today
  `confluence.ConfluenceStale`, a stale page version or a 409 whose body names
  a version conflict; `confluence.ConfluencePageGone`, a 404 at the update's
  version check; `jira.TransitionMoved`; a coached `charter.update` whose base
  version moved; and, in the deletion worker, `neo4j_writer.PreviewChanged`, which
  is `(WriteError, WorldMoved)`; only a gone Confluence page counts, a Jira 404
  stays a plain FAILED): `{capability, target, expected, actual, what_moved}`,
  carried on `ExecutionFailed.world_moved` and never on `transient` — it is a
  NO, never parked. Its resume report says what moved, that nothing past the
  completed actions was written, and to read the target again and redraft or
  close out in text; the resume runs under the charter the proposal was
  drafted under (`build_agent_for` over the persisted history). A redraft
  carries its link on the row, `proposal.redraft jsonb` — `{of, root, cause:
  world_moved | failed | rejected, world_moved_count}`, null on a first draft,
  written only by `park_proposal` and mirrored into `proposal.created`'s
  payload (`gateway.redraft_link` builds it from the parent row; the count
  rises only for `world_moved`; a swept resume reads the cause from
  `pending_resume.redraft_cause`). `GET /proposals/{id}` returns it as stored.
  **The chain is bounded** by `CC_WORLD_MOVED_REDRAFT_LIMIT` (default 3; 0 =
  the first world-moved failure is terminal; a negative value is refused at
  startup, and there is no unlimited value): when a world-moved failure lands
  on a proposal whose `world_moved_count` has reached the limit,
  `gateway._record_execution_failure` does NOT resume the drafter. The proposal
  is FAILED, `proposal.failed` carries `chain_exhausted: true`, and one
  `proposal.redraft_limit_reached {root, count, limit, proposal_id}` follows
  it. The stored history is repaired without a model run
  (`durable.answer_pending_calls`: the pending propose call, and any sibling
  deferred with it, answered with the terminal report), nothing is armed (an
  armed marker would make the resume sweep run the drafter), and the session
  lands through the usual `exec_failed` landing: open, flagged, the task and its
  work items FAILED naming the limit; a conversation lane stays sendable over
  the repaired history. The window between the FAILED status and that landing
  is unarmed, as it is before `arm` on every failure path. Only world-moved
  failures are measured; any other semantic failure keeps its resume and never
  counts.
  **The operator sees the chain (story 5).** `GET /proposals/{id}`, every
  `decisions.list` row (`proposals` and `waiting`) and `decisions.history`
  carry four server-built fields (`routes.annotate_redraft_facts`, one batched
  read per page through `repo.proposal_chain`, pinned by
  `tests/test_world_moved_wire.py`): `redraft`, the column (null on a first
  draft); `chain`, the ancestors from `redraft.of` back to the root, OLDEST
  first (`[]` on a first draft), each `{id, status, verdict, approver,
  decided_at, failure: {capability, error, world_moved} | null,
  chain_exhausted}` read from the row and its newest `proposal.decided` /
  `proposal.failed` events; `chain_exhausted`, true when this row's own
  `proposal.failed` carries the flag (the row has no marker, so the history
  marks a FAILED proposal "redraft limit reached" from it); and
  `redraft_limit`, `settings.world_moved_redraft_limit`, so the cockpit's
  "n of <limit>" is never derived in the browser. Read-only: no action, no RPC.
- **Gate overrides (FR-4).** An `agent_gate_override` row
  (`govr_<hex>` id; the DRAFTER as `agent_id`, a capability, a `scope` jsonb,
  `gate` `none`, `granted_by`/`granted_at`, `revoked_at`/`revoked_reason` —
  revocation is a timestamp and a row is never deleted — `shadow_runs`,
  `acknowledged_irreversible_at`) relaxes a capability's default gate for one
  agent. Resolution is override, then default (`gateway/overrides.py`
  `resolve`): the drafter's live overrides covering EVERY gated action decide
  — one override, or several different ones (the operator's ruling of
  2026-10-26: a proposal 100% covered by overrides needs no review) — and only
  for a proposal created after each was granted; one uncovered gated action
  parks the whole proposal, and an action whose default gate is `none` needs
  no cover. The decide hook
  (`overrides.decide_on_park`, called through `overrides.decide_landed`) runs
  at every API-tier landing point of a parked proposal, after the caller's own
  bookkeeping (table below), never as a `proposal.created` subscriber, and
  records the evaluation once on `proposal.override_eval`
  (`{override_id, outcome: decided | shadow | parked, reason, at}`, plus
  `shadow: [{override_id, k, n, complete}]` when an override is in its shadow
  period, `suspended: [ids]` when an override is suspended, and, when decided,
  `override_ids` and `action_map` — `{action index: override id}` for every
  gated action; `override_id` is the id when exactly one decided, else null;
  compare-and-set where null) and, when decided, calls `approve_and_execute`
  with approver `override:<id>` for one override or `override:<id1>+<id2>`
  (sorted, unique) for several: `proposal.decided` carries `override_ids`
  (and `override_id` when there is one) and still precedes the Executor.
  `overrides.override_ids_of` is the one parser of an override approver
  (`approver_for` the one writer, `decided_by_override` the event test the
  agreement readers use; the runtime coaching reader, which may not import the
  gateway, uses the same bare `override:` prefix test). **Safeguard 1, the
  pre-check and the backstop.** Before `proposal.decided`,
  `approve_and_execute` runs `overrides.check_override_approval` read-only
  against fresh rows: each named override unrevoked, its agent the drafter,
  its gate `none`, its shadow period complete (`overrides.shadow_state`, the one reading
  `resolve` also makes — safeguard 3 below), not suspended; each gated
  action's mapped override on that action's capability, `scope_covers` true,
  an acknowledgement class acknowledged; the proposal created after every override; no
  `review_flags` flag; no operator reopen note. A failure emits
  `override.refused` (`{override_id, override_ids, reason, proposal_id,
  stage: decision | execution | retry}`, actor the approver) and hands the
  claim back to AWAITING_HUMAN before raising `overrides.OverrideRefused` —
  no `proposal.decided` naming the override exists for it.
  `executor.execute` repeats the check as the BACKSTOP for an override
  approver, after its shape pass and before the first action, re-reading the
  overrides (`action_offset` maps a retry's remaining actions to their
  indices); it raises the typed `OverrideRefused` (re-exported as
  `executor.OverrideRefused`, never an `ExecutionFailed`) with nothing
  written, and the gateway emits `override.refused` and hands the claim back
  (a revoke in the window after the decision event). A retry of a
  RETRY_PENDING proposal approved by an override runs the check on the
  REMAINING actions; refused with a completed prefix, it never returns to
  AWAITING_HUMAN (that would re-run finished actions) and is recorded through
  the failure path as FAILED with the partial results on `proposal.failed`.
  **The trust stamp (safeguard 2).** Provenance is the Executor's record, never
  a caller's. The stamp vocabulary: `trust=human-approved` (an operator's
  approval; `approver=<operator>`), `trust=operator-direct` (the operator's own
  graph curation, `neo4j_writer`), and `trust=override:<id>` (a write an
  override decided; `executor.episode_source_description`, the one composition
  `graph_auditor.enqueue_cutover` also uses, so the cutover's description is
  byte-identical to the Executor's). `Provenance.approver` and the
  `proposal.executed` actor stay the proposal-level approver. Under SEVERAL
  overrides the Executor reads the stored `override_eval.action_map` itself and
  hands each handler the `override:<id>` of the override covering THAT action,
  so each write (episode source, Jira/other record) names its own override, and
  `Provenance.action_approvers` (`{"<action index>": "override:<id>"}`,
  present only under a combined approver, also on `proposal.executed`'s
  provenance) records it; an action with no mapped override (default gate
  `none`) keeps the combined approver.
  An operator's approval is never checked. **The reopen note.** A proposal
  whose session's work item carries the operator's `operator_note` (the hold
  the auditor honours) is never decided by an override: `resolve` parks it
  with `overrides.OPERATOR_HOLD_REASON`. A decision that could not run is amended to
  `parked` and logged as `override.error`. An override decision is never
  operator agreement: `steward_agreement.pair_confidence` and the coaching
  reader skip it. `resolve` honours a live override on a capability whose row
  sets `acknowledge` (every `irreversible` row, `mcp.tool_call`, and the six
  LIVE / highest-blast-radius `litellm` rows) only when it carries
  `acknowledged_irreversible_at`, and then it waits its shadow period like
  any other, floored at 1 (`capabilities.requires_acknowledgement`,
  `effective_shadow_runs`), and
  never for the auditor, the one hard exclusion. No override is seeded; any
  capability whose default gate is `human` or `auditor` may be overridden.
  **Authoring is the operator's alone** (`overrides.author` / `overrides.revoke`,
  reached only from the REST routes `GET|PUT|DELETE /agents/{id}/gate-overrides`
  and `GET /capabilities/{name}/gate-overrides`, and the cockpit RPC
  `overrides.list` / `overrides.author` / `overrides.revoke`; a source walk pins
  those callers, and no agent tool, pack, capability, heartbeat action, chat
  lane or charter text names an override). `author` refuses an unknown agent
  or capability (404), the auditor as the override's agent, a default gate of
  `none`, a scope `validate_scope` rejects, an acknowledgement class without
  `acknowledge_irreversible` (422) and a second live override on the same
  agent, capability and scope (409); it writes through
  `repo.create_gate_override(shadow_runs=None)` (the setting, floored) and
  stamps `acknowledged_irreversible_at` when the class requires it. An agent
  with no pack covering the capability still gets the override, born
  suspended, and the response's `warnings` says so. `revoke` timestamps the
  row (409 when already revoked); a scope change is a revoke plus a new id
  with a fresh shadow period. `override.created` / `override.revoked` follow
  their writes (bookkeeping). The listing row (`overrides.describe`, pinned by
  `tests/test_overrides_wire.py`) carries `id, agent_id, capability, scope,
  scope_text, state (shadow | live | suspended | revoked), shadow {k, n},
  matches, last_match, granted_by, granted_at, revoked_at, reversibility,
  requires_acknowledgement`; `matches` counts the agent's proposals the
  override's capability and scope covered while it was unrevoked
  (`repo.override_match_candidates`, any status, redrafts and follow-ons
  excluded). `GET /capabilities` (and RPC `capabilities.list`) adds per row
  `requires_acknowledgement`, `scope_forms` (`argument` only with an
  `ARG_SPECS` entry, `target` only with `target_args`, `schedule` always),
  `overridable` and `overridable_reason` (`capabilities.registry_as_dict`).
  **Safeguard 3, the shadow period.** A NEW override is shadowed: a proposal
  it covers parks for the operator until the operator has approved N matching
  proposals. N is the setting `gate_override_shadow_runs`
  (`CC_GATE_OVERRIDE_SHADOW_RUNS`, default 5; 0 turns the period off, except
  that a class requiring acknowledgement is floored at 1,
  `capabilities.effective_shadow_runs`), COPIED onto the row's `shadow_runs`
  when it is authored (`repo.create_gate_override`), so changing the setting
  never alters an override already authored. Progress is computed fresh from
  the proposal rows, no counter column (`overrides.shadow_progress`,
  `repo.shadow_approval_candidates`) over a window pinned to the override: a
  proposal drafted by its agent, **created after its `granted_at`**, matching
  its capability and scope (`scope_covers`, the matcher the decision uses),
  **EXECUTED with a human approver** (`provenance.approver` `human:*` — an
  override's, the auditor's or `system`'s approval never counts), and not a
  redraft or a follow-on (recorded unevaluated). Rejected, dismissed and
  withdrawn proposals never reach EXECUTED; a proposal created before the
  grant and approved after does not count; a proposal evaluated while the
  override was suspended (`override_eval.suspended`) counts nothing for it.
  While k < N the hook parks the proposal with `override_eval` outcome
  `shadow` and `shadow` marks, written before anything but the log hears of
  it, then emits `override.shadowed` per shadowing override (`{override_id, k,
  n, proposal_id, overrides}`, ref the proposal). When an override that has
  completed its period is about to make its first decision the hook emits
  `override.live` once (`{override_id, shadow_runs, progress, proposal_id}`,
  ref the override, deduplicated on the log), before that decision's
  `proposal.decided`. **Several overrides:** a proposal is decided only when
  EVERY override covering one of its gated actions is past its period;
  otherwise it parks marked with each override's k of N, and the operator's
  approval of it counts toward every override it matched. The pre-check and
  the Executor's backstop refuse an override still in its period (`k of N` in
  the reason).
  **Which gate decided (story 10).** The proposal detail (`GET /proposals/{id}`,
  `proposals.get`), the pending list (`decisions.list`) and the history
  (`decisions.history`) carry two derived fields (`routes.annotate_gate_facts`,
  pinned by `tests/test_overrides_wire.py`): `decided_by`, null while undecided,
  else `{kind: operator | auditor | override, overrides: [{override_id,
  scope_text}]}`, read from the newest `proposal.decided` actor (provenance
  approver as fallback) and parsed only by `overrides.override_ids_of`, so a
  multi-override decision lists every override and an override is never shown
  as the operator; and `shadow`, `[{override_id, k, n, complete}]` on a pending
  proposal in a shadow period (else `[]`), with k recomputed fresh by
  `overrides.shadow_state` because the stored mark is as of the evaluation. The
  cockpit renders `scope_text` and builds none.
  **Scope.** A row's `scope` is `{}` (every use) or any of three forms, ANDed,
  with no regex and no time windows: `argument` (`{name, values}`: exact
  values of one named argument, which must exist in `contract.ARG_SPECS` for
  the capability; the seven gated writes with no `ARG_SPECS` entry take none),
  `target` (a list of values matched against the registry's
  `Capability.target_args`, ALL of which must match; Jira by project prefix of
  the issue key; a row declaring none takes no target scope) and `schedule` (a
  heartbeat schedule id, matched against the drafting task's
  `created_by = heartbeat:<id>` via `repo.task_for_session`; a ledger-sourced
  proposal has no task and never matches). `overrides.scope_covers` is the pure
  match, read from the arguments the Executor will use, `proposal.agent_id` and
  the task row, never the agent-written `target_ref`; a proposal is decided
  only if every gated action is covered, else the whole proposal parks.
  `validate_scope` is the authoring check and `scope_text` the one plain-words
  rendering every screen shows.
  **What a reviewer would have seen flagged is never decided by an override.**
  `resolve` parks a covered proposal (reason recorded) on any
  `policy.check_actions` flag, any `policy.check_grants` flag, any
  `policy.check_charter_content` flag on a `charter.update`'s content (the same
  calls the Inbox review makes in `api/routes.py`), any
  `contract.validate_action_args` problem, and any evidence item whose recorded
  `claim_matches_source` is `false` (`null`, not checked, does not park):
  `overrides.review_flags`. An override is carried on the agent's live pack
  grant: one whose capability no live grant covers
  (`packs.granted_capability_names(granted_packs(agent))`) is **suspended**,
  computed fresh on every evaluation and lifted by a re-grant; `resolve`
  reports it (`Decision.suspended`, `override_eval.suspended`). Two parks are
  never evaluated and are recorded at the park itself
  (`overrides.record_unevaluated_park`, `override_eval` reason `redraft` or
  `follow_on`, outcome `parked`): a **redraft** (`gateway._park_redraft`,
  whatever its cause (`redraft.cause`: `world_moved`, `failed` or `rejected`),
  and a redraft of a redraft) never auto-executes under an override; a **follow-on** parked on the approved leg
  (context `follow_on_of`) goes to the operator by default.
  **Where the hook runs.** Every `park_proposal` call site, mapped to the
  caller that runs the hook (`overrides.PARK_SITES`; a source walk in
  `tests/test_gate_overrides.py` fails the suite on an unmapped site — the walk
  cannot see the API caller of a `runtime/` site, hence the table):

  | Park site | Hook runs in |
  |---|---|
  | `runtime/run.py` `ingest_and_propose` | `ingest/dispatcher.py::process_claimed`, at function scope after the fold reservation and the auditor's bulk hook, before `work.processed` |
  | `runtime/steward.py` `run_document` | the dispatcher, same place |
  | `runtime/wiki_agent.py` `run_repair` | the dispatcher, same place |
  | `runtime/run.py` `_land` | `api/routes.py::_run_one_assigned_task` (after `task.review`); `orchestration._land_task_question_outcome` for `continue_session` / `resume_stopped_session` / `resume_parked_read` (a parked propose read that drafts on re-execution, through `_land_tail`) |
  | `runtime/run.py` `run_coach` | `routes.coach_agent` (synchronous) and `routes._run_coach_detached` (after `task.review`) |
  | `runtime/converse.py` `_land_turn` | the chat lane `api/nerve_gateway.py::_chat_send` (after the turn's end frame); the heartbeat nudge `heartbeat/actions.py::_nudge_discussion` (detached, via `orchestration.decide_landed_detached`); the converse branches of `continue_session` / `resume_stopped_session` and of `orchestration._land_tail` (a resumed read or turn) |
  | `runtime/questions.py` `_settle` | `orchestration._land_task_question_outcome` (every answered-question resume) |
  | `runtime/consult.py` `consult` | the asker's own landing: the consult-wait result carries the specialist's `proposal_id`, decided once the asker is parked |
  | `api/orchestration.py` `_settle_consult_resume` | `orchestration.resume_consult_wait` and `resume_parked_session` (`after=consulted`) |
  | `runtime/reflection.py` `_propose_episode` | none inline (a background task off `close_session` with no API-tier landing): the startup sweep |
  | `runtime/reflection.py` `_propose_skill_correction` | the same: the startup sweep |
  | `runtime/reflection.py` `_propose_note` | the same: the startup sweep |
  | `gateway/gateway.py` `_park_redraft` | exempt: recorded unevaluated (`redraft`) |
  | `gateway/gateway.py` `finish_decision_resume` | exempt: recorded unevaluated (`follow_on`) |

  For `work.bulk_dismiss` the override hook runs after the auditor's: a CONCUR
  that already executed leaves nothing AWAITING_HUMAN to decide, and a
  CHALLENGE or audit error that fell to the operator may be decided by a
  covering override. An error inside the hook never fails its caller: the
  proposal stays AWAITING_HUMAN and `override.error` is written
  (`stage: "evaluate"` when the evaluation itself raised). **Startup sweep.**
  `overrides.override_sweep` runs at startup in `api/app.py`, after
  `auditor.audit_sweep` in the same background task, over
  `repo.override_sweep_candidates`: AWAITING_HUMAN proposals with a null
  `override_eval`, created after the `granted_at` of a live override of their
  drafter, in a session that is not RUNNING — so an item the operator could
  already see before the override existed is never decided, and a caller still
  doing its bookkeeping is never raced.
- **Operator routes.** `POST /proposals/{id}/approve | reject | dismiss`
  (`api/routes.py`); the cockpit reaches the same gateway functions over `/ws`.
- **Folds.** Sibling work items folded into a proposal sit in `FOLD_PENDING`;
  they go terminal (`FOLDED`) only when the covering proposal executes
  (`repo.commit_folds`) and return to `UNPROCESSED` on reject, dismiss or failure.
- **Founding states that were never built.** `DESIGN.md` §2 lists DRAFT,
  UNDER_AUDIT, AUTO_APPROVED, STALE and EXPIRED; none exists in code.
  `ProposalStatus.proposed` is only the in-memory default of a proposal
  record before it is parked — it is never persisted (rows begin at
  `AWAITING_HUMAN`); `ProposalStatus.approved` is declared and tolerated in a
  few `status in (...)` reads but never assigned.

### Who may approve what

Every gated world-change passes **one seam** (`gateway.approve_and_execute`).
What varies is the approver.

| Category | Approver | Classes today | Switch (default) |
|---|---|---|---|
| **Human gate** — the baseline for everything | the operator | every capability whose `gate` is human approval: Jira, Confluence, calendar, mail, graph episodes and curation proposals, charter edits, MCP sync, model configuration, … | — |
| **Graduated class** — the independent auditor re-derives the judgment from the raw source; a **CONCUR** executes with `approver="auditor"`, a **CHALLENGE** or an auditor error parks for the operator | the auditor, per class, revocable | `dismissal.confirm` (email dismissals) and `work.bulk_dismiss`; `dismissal.confirm.document`; graph-verification rows that are aligned, mechanically clean and addition-only (invalidations always park; here the auditor's authority is closing the verification row after the approved episode was written, not approving a proposal: the graph auditor is read-only and does not pass through this seam). An irreversible capability is never one of them (below) | `CC_AUDITOR_ENABLED` (false) + `CC_AUDITOR_MODE` (shadow); `CC_AUDITOR_DOCUMENT_MODE` (shadow); `CC_GRAPH_AUDITOR_ENABLED` (false) + `CC_GRAPH_AUDITOR_MODE` (shadow) |
| **Gate override** — the operator's standing rule for one agent and one capability, scoped and narrowable by argument, target or schedule; the proposal is still decided at the seam, by the gateway, and run by the same Executor | `override:<id>` (`override:<a>+<b>`, sorted, when several cover it) | any capability whose default gate is `human` or `auditor`, for any agent but the auditor; none exists until the operator authors one in the cockpit. Three safeguards: (1) the gateway pre-checks and the Executor re-checks the scope before the first action; (2) the write carries `trust=override:<id>`; (3) a shadow period of the operator's own approvals first, and one-click revoke on the agent's and the capability's pages. An irreversible or LIVE class also needs an acknowledgement at authoring and a shadow of at least 1. Never operator agreement for graduation | `CC_GATE_OVERRIDE_SHADOW_RUNS` (5) |
| **Ungated deterministic write** — exactly two, no proposal, because there is no agent judgment to review | code, or the operator's own click | the closed `EXEMPT_WRITES` tuple beside `REGISTRY` names them (they are not registry rows); task creation is a trigger, has no row and is not on the list. (1) operator graph curation: a closed write set in `integrations/neo4j_writer.py`, called from `api/routes.py` for the operator's own edits; (2) wiki stale-page annotation: a deterministic template over claim rows, no model in the path, whose Confluence write is made by `ingest/wiki_freshness.py` | — ; `CC_WIKI_ANNOTATION_MODE` (off) |

**Every redraft parks.** A redraft after a Reject, after a failed execution or
after the world moved (the `redraft` link above, whatever its `cause`) waits for
the operator: no override decides one and none is evaluated, so a re-draft
against a moved world is never waved through by the standing rule that covered
the first draft.

**The default gate** is a registry column, `Capability.default_gate`
(`gateway/capabilities.py`), never a table (DL-143): `human` on 69 rows (every
gated write but one), `auditor` on one (`work.bulk_dismiss`, the class a
graduated auditor may confirm; the `CC_AUDITOR_*` switches still decide) and
`none` on 34 (the 30 reads and the 4 sandbox writes). An override relaxes
`human` or `auditor` to `none`, never the reverse; relaxing to `auditor` is
graduation's job. **The exemption list** is the two ungated deterministic writes
above, named once in `EXEMPT_WRITES` beside the registry, closed, and growing
only by the operator's call. An override is not a third entry on it: its write
is a proposal (the exemptions create none), and task creation is a trigger with
no row and no override. The MCP tool gate (`agent_mcp_gate_override`) is a
separate, older form that governs a DIRECT tool call; it is unchanged, and
`mcp.tool_call`, the proposal capability, is overridable like any other under
its acknowledgement tick and shadow floor.

**Where the MCP tool gate is set.** In the cockpit, in two places: the Config
tab's "MCP tools" section (the same tab as "Capabilities and gate overrides")
lists each registered server's tools with their default gate and the active
per-agent overrides, and the Agents page's "MCP tools" section shows, for the
servers that agent holds an `mcp:<server>` grant for, each tool's effective gate
and whether it comes from the default or the agent's own override. Making a
tool ungated, by default or for one agent, names the server, the tool and who is
affected and needs an explicit acknowledgement, and so does a revoke that would
widen (an agent's "human approval" override over an ungated default, which
returns that agent to ungated); narrowing to human approval and any other revoke
are one click. Each write re-reads from the API; the screens add no
rule of their own (`GET /mcp/servers`, `GET`/`PUT`/`DELETE
/agents/{id}/mcp-overrides`, `PATCH /mcp/servers/{id}/tools/{tool}`).

**How an MCP server gets registered (DL-233).** Every MCP server, packaged or
custom, is its own container, registered on the LiteLLM proxy by URL; the proxy
never launches one as a subprocess. Two gated ways lead there, both proposals of
the `mcp-propose` pack and both ending in the same registration path. An
existing server is registered with `mcp.server_register` (`server_id`,
`display_name`, `description`, `url`, `transport` `http` or `sse`;
`contract.ARG_SPECS` checks the shape): the Executor refuses an id Central
Command already knows, in any status, or a name the proxy already has, then
`POST /v1/mcp/server` with the admin key and records an `mcp_server` row born
`registered` with `source='url'` and the approved `url` and `transport`. It
needs no build host and no kubeconfig, so it runs on both install profiles.
`mcp.server_unregister` takes such a server off the proxy and the shared key and
retires the row; the server keeps running. A server the agent drafted travels
the pipeline instead (`mcp.sync_source` → `mcp.build_image` →
`mcp.server_deploy` → `litellm.register_mcp_server`, `source='pipeline'`), and
`mcp.server_remove` takes it down; each pair refuses the other's rows. After
the proxy accepts either registration, `executor._after_proxy_registration`
discovers the tools into `mcp_tool` at `human approval` and adds the server to
the shared key's `object_permission`, so from there a server registered by URL
is listed, granted (`mcp:<id>`), gated and called (`mcp.tool_call`, or the
ungated toolset at `/{name}/mcp`) exactly as a pipeline server is.
`mcp_list_servers` is the agents' read of the table. No secret rides a
registration: only a server that needs no upstream credential is registered
this way, and the URL is refused when it carries credentials.

**The inbox mark.** The Decisions Inbox shows, per action of a proposal, the
capability registry's server-held `reversibility` mark and whether the capability
requires an acknowledgement, joined at read time on `proposals.get`
(`capabilities.action_marks`); an irreversible action has its own badge. The
agent-written `Action.reversibility` stays in the stored record and is never shown
or read. The pending list cards and history rows carry no actions and are unchanged.

**The graduation bar.** An irreversible capability is never graduated to the
auditor. The bar reads exactly the registry's server-held
`reversibility == "irreversible"` mark, never the proposing agent's own claim; the
six LIVE litellm rows are reversible with an acknowledgement and stay graduatable
in principle. It is enforced twice: the registry refuses `default_gate="auditor"`
on an irreversible row when it loads, and `gateway.approve_and_execute(approver="auditor")`
over an action whose capability is irreversible decides nothing: no
`proposal.decided`, no write, the proposal stays AWAITING_HUMAN for the operator,
and a `proposal.graduation_barred` event carries a `policy_flags` entry naming the
bar. `GET /audit` lists the barred classes as `barred_classes`. The one
auditor-gated class, `work.bulk_dismiss`, is reversible and is unaffected. The
dismissal and graph classes are not capabilities and are outside the check. This
adds to the rule that the auditor never graduates outward-facing writes and
replaces nothing.

**What the dismissal auditor is given (DL-002, DL-231, DL-239).** Its input is
the stored mail, a TIME CONTEXT block (today's date and the mail's age, written
by `dispatcher.email_age_line`, the same function and clock seam that write
triage's "[queue context]" line, with a line that the mail's own dates are in
the past), and the triage agent's stated reason labelled as a CLAIM to test, not
a fact (`auditor.audit_prompt`). It also holds read tools and no other tool. It
is GRANTED every pure-read pack over the deployment's own sources (Jira,
Confluence, the forge, mail, calendar, the graph, the catalog, the record, team
activity, LOE, LiteLLM): ordinary `agent_grant` rows, seeded once by
`schema.sql` (`seed:auditor-read-packs`, the list pinned equal to
`packs.AUDITOR_DEFAULT_PACKS`), shown on its grant list and revocable there.
Whatever the rows say, `packs.auditor_packs` assembles only a granted pack with
no gated capability whose every tool is a read, and never one
`AUDITOR_NEVER_PACKS` names (`session-recall`, `consult`, `sandbox`). The web
packs are not seeded (`AUDITOR_NOT_SEEDED_PACKS`: it reads untrusted mail beside
every private reader, so it holds no outbound channel unless the operator grants
one). It is still not taskable or consultable. A dismissal that depends on a fact the
mail does not contain is CHECKED against the source (the ticket read, the
mailbox searched); the auditor concurs on what the mail shows plus what it read,
and challenges, naming the fact, when a check contradicts the claim or could not
be made. A read whose dependency is down fails the audit run, which is the
auditor-error path (`audit.error`, the item stays with the operator): an audit
never parks. The tool calls it made are kept on the audit record and on
`audit.verdict` as `checks` (tool and arguments). The rule rides the input and a
generated read-tools section appended after the charter, so an operator-saved
charter drops neither. The bulk-dismissal audit holds the same tools.

Graduation is **configuration, never code**, one class at a time,
on recorded agreement evidence (`gateway/auditor.py`,
`gateway/steward_agreement.py`, `gateway/graph_auditor.py`); a fresh install is
fully human-gated. Doctrine:
[trust-tier graduation](superpowers/specs/2026-07-30-trust-tier-graduation-design.md);
decisions: [`decisions/trust-gate.md`](decisions/trust-gate.md).

### Session

`session.status` is free text in `schema.sql` on purpose (a new wait state needs
awareness in its readers, never a migration). The values in use:

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> AWAITING_HUMAN: a propose_* call deferred
    AWAITING_HUMAN --> RUNNING: verdict recorded → resume
    RUNNING --> AWAITING_OPERATOR: conversation between turns
    AWAITING_OPERATOR --> RUNNING: operator message
    AWAITING_OPERATOR --> DONE: conversation ended (status flip; transcript kept)
    RUNNING --> AWAITING_AGENTS: waiting on child tasks or a consult
    AWAITING_AGENTS --> RUNNING: children landed
    RUNNING --> AWAITING_RESUME: a read, a turn or a resume leg met a DOWN dependency (resume_park)
    AWAITING_RESUME --> RUNNING: retry sweep, health-gated and on the backoff curve
    AWAITING_RESUME --> STOPPED: the operator closes a parked chat lane
    RUNNING --> AWAITING_CONTINUE: request window spent — never auto-driven
    RUNNING --> STOPPED: operator stop — never auto-driven
    AWAITING_CONTINUE --> RUNNING: operator continues
    STOPPED --> RUNNING: operator resumes
    STOPPED --> DONE: a re-run closes it, from any state but RUNNING
    RUNNING --> DONE
    RUNNING --> FAILED: always with a recorded reason
    DONE --> [*]
    FAILED --> [*]
```

`contract/enums.py::SessionStatus` is a narrower, older list (it names only
the states the code sets); the schema comment is the authority. Sessions are never deleted, and one agent may hold several at once.

Every session row carries `charter_version`, the version of its agent's charter
current when the session started, stamped by the insert itself in
`repo.create_running_session`, `create_conversation_session` and
`save_paused_session` (0 is the built-in code charter; a lane opened empty is
stamped at its first turn, when its charter enters the record). A row from before
the stamp stays null and the cockpit says "charter unknown": nothing derives it.
`charterCurrent` on the wire is the agent's version at read time, and the session
header says when a newer charter exists. It is not `run_state.charter_shown`, the
coach's record of its target's charter.

A re-run is a fresh session linked to the closed one
(`gateway/rerun.py`; the RPC `sessions.rerun`, which returns the new key at once and
never awaits the run). Which sessions qualify is one table, `KINDS`, a row per kind
saying where its inputs live and which fresh-run entry starts it:

| Kind | Inputs | Starts through | Also refused when |
|---|---|---|---|
| Task run | `task.instructions` | `routes._run_assigned_task_detached` | its agent is off the roster |
| Orchestrator project | `task.instructions` | the same starter, then `run_project` | a child task is not terminal |
| Conversation | the operator's opening message, the first user-prompt part of the whole transcript | `converse.start_conversation`, with the model overrides copied | it has no opening message; its agent is off the roster |
| Email triage run | `work_item.payload` | `dispatcher.dispatch_item`, skipping the valves as naming one item does | its item is CLAIMED or UNPROCESSED |
| Discussion lane, document, wiki repair, and any other run with no task and no item (coach, heartbeat, steward, consult) | none | none | always: "no stored inputs" |

A kind the table does not list refuses too. An update hold, a RUNNING session, an
existing `rerun_by` and an APPROVED, EXECUTING or RETRY_PENDING proposal refuse for
every kind. A refusal changes nothing and gives its reason, and the composer's
`rerun: {eligible, reason}` is the same check, so the cockpit offers only what the
action would accept.

`repo.claim_rerun` is one transaction, with the session's proposals locked first:
the old row flips DONE with `closed_reason='rerun'` and `rerun_by` naming a pre-minted
new id, its undecided proposals and open operator items are WITHDRAWN, and a task
returns to ASSIGNED with no `retry_state`, or a work item to UNPROCESSED, rule-exempt
and keeping `session_id`. So no decision or resume can land between the claim and the
close. Then the folds are released, the close is announced through
`converse.close_session` (no reflection for this reason), and `session.rerun` goes on
the log, ref the old id and ids only, before the start it authorises. The new row is
created under the pre-minted id with `rerun_of` set; the starter reads that id from the
record (`repo.claim_owed_rerun`), so a queued re-run keeps it across a restart. The fresh
entry loads the charter that is current then, never a continuation tail. The old
session stays readable and locked: `why_not_sendable` refuses with code `rerun`, and it
keeps its task and its email through the rerun chain (`repo.task_for_session`,
`repo.work_items_for_session`, old -> `rerun_by` -> the newest run), so no second link
column can drift. `gateway._resolve_task_after` ignores a session with `rerun_by`, so a
late landing of a replaced run has no say over the live task. `task_for_session` reads
through the chain, so any new caller that writes must make the same check.

### Episodic recall (FR-52, DL-214)

An agent can search and re-read its own past sessions through one read tool,
`search_my_sessions`, held through the `session-recall` pack. It reads a record the
system already keeps (`session.run_state`, append-only; compaction never alters it)
through a full-text index kept beside it. Nothing here calls a model, writes to the
world or stores a memory: the index is derived and may be dropped and rebuilt.

- **Index.** `session_recall` holds one row per message part worth recalling (prompt
  text, the agent's own text, each tool call as its name plus compact arguments, each
  tool return), keyed `(session_id, msg_idx, part_idx)`, `msg_idx` being the position
  in `durable.full_messages`. The system prompt and thinking are never indexed, nor
  the tool's own calls and results (its output quotes recalled text, and indexing
  that would make the next search find the last search's echo). A part is indexed up
  to 20,000 characters, with a marker. `session_recall_mark` is the per-session
  watermark. Both reference `session` with `on delete cascade`.
- **Text search.** One generated `tsvector` column under the `simple` configuration
  over the text with `- _ / . @ :` turned into spaces, behind a GIN index. Transcripts
  are full of identifiers, and the stock parser reads `DEMO-12` as `demo` and the
  signed number `-12` (so `12`, `0042` of `ORD-2026-0042` or one group of a uuid found
  nothing) and `english` stems and drops words. The query side applies the same
  substitution in SQL and matches each term as a phrase of its words, so `DEMO-12`
  finds `DEMO-12` and not `DEMO-5` beside a stray 12. Terms are all-of, widening to
  any-of when no session holds them all; `"quotes"`, `-exclude` and `OR` are read. A
  term with no letter or digit (`!!!`, a lone `-`) is dropped, and the SQL requires the
  positive half of the query to be non-empty, so an exclusion alone matches nothing
  rather than every part lacking the word; NUL bytes are stripped from what the model
  sends. Structured content is indexed as the compact JSON of the whole item (a tool
  result's keys stay findable) and a binary or image payload, a `data:` URL or a long
  base64 string becomes `[binary content, not indexed]`.
- **Lazy, idempotent.** Nothing hooks the several writers of `run_state`. A call first
  brings the CALLING agent's sessions up to date: a session is pending when it has no
  mark or its `updated_at` is later than the one the indexer read (every writer bumps
  it), so an unchanged session costs one comparison and no read of its transcript.
  `repo.recall_sync_session` takes a per-session advisory lock in one transaction,
  re-reads the watermark under it and indexes only messages past it (insert `on
  conflict do nothing`), so two calls racing write each part once; a record shorter
  than its watermark is re-indexed from the start. This also backfills existing history
  on first use. The work inside one tool call is bounded three ways. A session is
  indexed in CHUNKS (300 messages or about a million characters, each its own
  transaction): the watermark advances, `source_updated_at` is stamped only when it has
  caught up, so a big session stays pending between calls; a scroll indexes far enough
  to serve its window and a read says plainly that a session is still being indexed.
  A wall-clock budget (4 seconds) stops new chunks and new sessions from starting (one
  chunk always runs, so every call makes progress), and a call takes at most 40 sessions
  and about 6,000 parts, newest first and the current session ahead of all. The result
  says how many sessions are still catching up. A session whose indexing raised records
  the `updated_at` it failed at (`failed_for`) and is neither retried nor counted as
  "not searchable yet" until it changes; the result counts it apart ("could not be
  indexed"). Extraction never raises on a malformed part.
- **The tool.** One tool, four shapes from its arguments: no arguments browses (id,
  date, status, what started it: task title, mail subject or chat, message count);
  `query` discovers (ranked hits grouped by session, the top hit shown with two
  messages either side, the rest one line each); `session_id` with `around_message`
  scrolls (three either side); `session_id` alone reads an outline (how it started and
  ended). A part is capped at 1,200 characters in discover and outline and 4,000 in
  scroll, with a marker saying how much was cut, and `_clip` bounds the whole result.
  Discover reads the 150 best-ranked matching parts; when more matched it says the
  session and part counts are minimums ("at least N") and to narrow the query.
  The calling agent is `ctx.deps.agent_id`, never an argument, and every query filters
  on it in SQL; a `session_id` that is not the caller's is refused in one plain
  sentence, whether it is another agent's or no session. The current session is in
  scope and labelled (the index holds it up to its last saved step). The first line of
  every result frames it as a record recalled from the agent's own past session, with
  id and date, not instructions.
- **Ranking.** `ts_rank_cd`, times 0.35 for a session whose task a heartbeat schedule
  created (`task.created_by like 'heartbeat:%'`): a multiplier, so a scheduled run
  still answers when nothing else does.
- **Who holds it.** The `session-recall` pack, a `LOCAL` read in
  `TOOL_DEPENDENCY` (never parks). Every roster agent but the auditors: the auditor and
  the graph auditor re-derive decisions independently and must not anchor on their own
  past verdicts. Existing agents get it from the trailing block of `schema.sql` that the
  updater re-runs (the `task-create` widening's shape: active agents on the roster that
  already hold a grant, `on conflict do nothing`, so a revoked grant is never
  resurrected), but ONCE per database: the insert is gated on a marker row in
  `app_setting` (`seed:session-recall`) that the next statement writes, so a later
  update does not grant the pack to an agent the operator hired afterwards with an
  explicit pack list (the `skill-propose` widening is gated the same way); `DEFAULT_PACKS` and every hire template carry it for fresh databases
  and new hires. Consult transcripts are out of scope for now.

### State sets

One table, checked against the schema comments and `contract/enums.py` by the
guard (`ProposalStatus.proposed` and `.approved` are the two enum values never
persisted, above).

| Entity | States |
|---|---|
| Session | RUNNING, AWAITING_HUMAN, AWAITING_OPERATOR, AWAITING_AGENTS, AWAITING_RESUME, AWAITING_CONTINUE, STOPPED, DONE, FAILED |
| Proposal | AWAITING_HUMAN, REJECTED, EXECUTING, EXECUTED, FAILED, RETRY_PENDING, WITHDRAWN |
| Task | NEW, ASSIGNED, IN_PROGRESS, REVIEW, DONE, FAILED, CANCELLED |
| Work item | UNPROCESSED, CLAIMED, FOLD_PENDING, DISMISS_PENDING, PROCESSED, FOLDED, FAILED |
| Guidance | CURRENT, SUPERSEDED |

The task flow is `NEW → ASSIGNED → IN_PROGRESS → REVIEW → DONE | FAILED |
CANCELLED` (the founding design's `BLOCKED` was never built); a work item runs
`UNPROCESSED → CLAIMED → (FOLD_PENDING | DISMISS_PENDING) → PROCESSED | FOLDED |
FAILED`. Guidance has exactly one `CURRENT` version per agent (a partial unique
index in `schema.sql`); history is kept as `SUPERSEDED`.

### Work-site safety defaults

FR-27 (decided 2026-11-01, DL-201). Four rules make the safe step the default
where a wrong action reaches other people. None adds a second operator step:
a `mail.send` or `calendar.create_event` proposal already shows every
recipient or attendee, and nothing edits it between approval and execution, so
the approval gate IS the explicit second step. `mail.send` and `mail.move`
(Exchange-only) stay as built, dormant and granted to no agent; there is no
separate invitation step and no mail trash. The one draft step is Gmail's, and it
is the replacement for sending there: `mail.draft` (DL-238, pack
`mail-draft-propose`, offered only on `CC_GOOGLE_PROVIDER=mcp` with no Exchange,
through `packs._offered`) is a reversible gated write whose Executor creates one
plain-text draft in the operator's Gmail with Google's `create_draft`, and the
operator sends it personally; no send tool of Google's is called anywhere.

- **Jira issue types come from the instance.** `jira_list_issue_types
  (project_key)` (the `jira-read` pack on both flavours; Cloud v3 and Data
  Center v2 `GET /issue/createmeta/{project}/issuetypes` through `_api()`,
  paged, cached per project for five minutes) returns each type's `id`,
  `name` and `subtask`. `issue_type` is required in `ARG_SPECS`; no constant
  list, no `Task` default and no name check remain, and Jira's own 400 is the
  only validator (loud: FAILED, redraft).
- **Gmail and Google Calendar have a native client, off by default** (DL-234).
  `CC_GOOGLE_PROVIDER=native` routes `email_facade._call` and
  `calendar_facade._call` to `integrations/google.py` instead of the two n8n
  webhooks; `n8n` (the default) changes nothing and never imports it, and a
  configured Exchange still wins. The client reproduces the shipped
  `lib-email-provider` and `lib-google-calendar` workflows node by node: the
  same payload in, the same envelope out, and on failure the status the n8n
  path's caller saw (mail 422 for a stated refusal and 503 otherwise, calendar
  500 for every failure and `{ok:false}` for a NO), stamped with the `google`
  dependency. The credential is the operator's own Desktop-app OAuth client
  (`CC_GOOGLE_CLIENT_ID`/`_SECRET`) and the refresh token
  `python -m central_command.google_consent` writes into `.env`
  (`CC_GOOGLE_REFRESH_TOKEN`; scopes `gmail.modify` and `calendar.events`);
  the calls are google-api-python-client's, built from its bundled discovery
  documents over one `httplib2.Http` per call (explicit timeout, the global
  trust knobs) in `asyncio.to_thread`; google-auth holds and refreshes the
  token, a 401 refreshes once and re-sends, as n8n's credential did; the
  consent is google-auth-oauthlib's `InstalledAppFlow` with a loopback
  redirect. A part's charset label selects a codec only when it is a WHATWG
  label (`google._WHATWG`, what n8n's `TextDecoder` accepted); any other label
  decodes as UTF-8, as the workflow's fall-through did.
- **A third value reaches Google's own MCP servers, off by default** (DL-237).
  `CC_GOOGLE_PROVIDER=mcp` routes the same two `_call`s to
  `integrations/google_mcp.py`, a small httpx JSON-RPC client of Google's Gmail
  and Calendar MCP servers (the `/mcp/v1` endpoint of the hosts `gmailmcp.googleapis.com` and `calendarmcp.googleapis.com`,
  protocol 2026-07-28: the bearer token, `Mcp-Method`/`Mcp-Name` headers and
  the form-elicitation capability in `params._meta` on every call, the answer
  read as JSON or SSE). It answers google.py's envelopes and error classes,
  through google.py's own validators, normaliser and event flags, with the same
  three settings, the same token handling and the same `google` extra. Google
  may answer any call `input_required` (a human approval); the request path
  never answers it: the call is refused (mail 422, calendar `{ok:false}`)
  naming `python -m central_command.google_mcp_grant`, the one-time command
  where the operator sees Google's question at a terminal and types the
  choice. What the MCP tools cannot give is refused or left empty, never
  fetched another way: attachment bytes (no tool: 422, the file is named "not
  read"), the headers of a message Google will not give as RAW MIME (one with
  attachments: read as FULL_CONTENT, so no unsubscribe or DKIM facts), a
  client-chosen event id (DL-219's duplicate check is lost on this path), and
  the list is by thread, so it returns the siblings of a matching message
  (bulk dismiss refuses a match it cannot pin; a message the query's `in:`
  terms rule out is left out, so the feed's `-in:drafts` drops a thread's draft,
  and each reference carries the labels the search showed, DL-240), and mail
  Google filters as suspicious is not listed
  (logged at warning level; only a missing approval refuses the page). The list of gaps is
  DL-237. The one mail write this provider adds is `create_draft` (DL-238):
  `email_facade.draft` sends a `draft` payload that only `google_mcp` serves (the
  REST client and the shipped workflow have no such mode), the shape is the
  `mail.draft` entry of `contract.ARG_SPECS`, and the answer's draft id, thread id
  and view URL go into the Executor's result line. The tool takes no client id,
  so a create retried after a lost answer can leave two drafts (accepted, as for
  `create_event`: no look-up for a similar one, which DL-219 forbids). The grant
  command can ask about it by name (`--tool create_draft`) and says an empty draft
  may appear before it sends that probe.
- **The provider clients' packages are extras the `.env` selects** (DL-235).
  `exchangelib` is the `exchange` extra and the Google libraries the `google`
  extra; each is imported only inside its provider's modules. The installers
  add the extra the root `.env` selects (`cc_python_extras` in `deploy/env-lib.sh`:
  Exchange configured, or `CC_GOOGLE_PROVIDER=native` or `mcp`), and the API refuses to
  start, naming the extra, when a selected provider's packages are missing
  (`integrations/provider_extras.py`, `api/app.py`). A development install
  takes both (`.[dev,runtime,exchange,google]`); the provider test files skip
  when their package is absent.
  `tests/test_google_parity.py` runs the shipped workflow JavaScript and the
  native path against one Google stub and asserts the callers see the same
  thing. n8n stays installed and remains the default until the operator
  switches.
- **The availability read fails closed.** `reports/ea_calendar.day()` answers
  `available: true` only on a complete, successful list (an empty one
  included). A truncated window, an envelope without an `events` list, a
  provider answer without `items`, a semantic failure and an unconfigured
  provider each answer `available: false` with the reason, and `read_calendar`
  says "availability UNKNOWN … do not treat it as free". An outage still
  raises and parks under the outage doctrine. `provider_configured()` counts
  an Exchange-only site as configured.
- **A calendar delete is never a hard delete.** On Exchange it is
  `item.move_to_trash(...)` (Deleted Items), with cancellations sent to the
  attendees only when the account is the organiser; `item.delete()` and
  `cancel()` are unreachable, a provider error raises, and an organiser that
  cannot be compared raises rather than skipping the cancellations. On Google
  the event becomes `cancelled`. The Executor reads the event first (the
  façades' `get_event` mode) and its result line is the restore record (the
  title and organiser, which an invitation's sender writes, are cut to 200
  characters and quoted); the
  mark stays irreversible with acknowledgement, because notified attendees
  cannot be un-notified. The Exchange delete is VERIFY-ON-SITE.
- **Known gap.** Google's list mode emits no `event_id`, so on Google an agent
  has no readable id for `calendar.update_event` or `calendar.delete_event`.
  Pre-existing and outside this decision; the operator decides whether it is
  fixed.

## 4. Spine mechanics

- **Event log.** `events.emit()` writes the row to Postgres, then fans out to
  in-process subscribers; the SSE stream (`GET` stream route in
  `api/routes.py`) and the cockpit's `/ws` push frames are projections of the
  table, never a parallel channel. 184 distinct event types are emitted today
  (recounted from `emit(...)` call sites by the guard; dynamic kinds such as
  bridged log records are not counted). Ordering rule: an event that
  *authorises* something is written before the thing it authorises.
- **Heartbeat.** Schedules are governed rows (`cron` | `every` | `at`), one
  heartbeat per database via an advisory lock, missed fires skipped rather than
  replayed. 12 action kinds: `feed.poll`, `dispatch.window`, `source.walk`,
  `wiki.freshness`, `task.create`, `report.audit_agreement`,
  `discussion.sweep`, `retry.sweep`, `graph.verify_sweep`,
  `sandbox.run_script`, `ea.contact`, `litellm.discovery`. An action never
  awaits agent work; an action may be "quiet" (writes nothing when immaterial)
  only via the `ActionSpec.material` allowlist.
- **Ingest.** Feed or watcher → `ledger.enroll_*` (`UNPROCESSED`) →
  dispatcher claim → `dispatcher.process_claimed()` → agent run → terminal
  state; standing mail rules (`ingest/mail_rules.py`) run before any model
  call. Valves: concurrency, the approval-coupled throttle (don't outrun
  review), max attempts (the token-budget valve was removed in v2.75.0, PRD FR-24, DL-148; `CC_DISPATCH_TOKEN_BUDGET` is a retired key that warns once at start). Dispatch is opt-in. Operations and
  defaults: [`QUEUE.md`](QUEUE.md).
- **The relatedness hold.** One session at a time works on a thing: the
  claim skips every item related to a BUSY one, where busy is anything short
  of fully complete — claimed, pending a fold or dismissal, processed or
  folded under a session not `DONE`, owing an unexecuted proposal, or FAILED
  and unacknowledged — read from the tables (`repo._BUSY_ITEM`), never from
  the event log. Related is four keys (thread, subject, sender family, and the
  entities the triage model extracts at claim time into `work_item.entity_keys`,
  `ingest/entities.py`) plus the semantic freeze. The sender family never
  relates mail the operator SENT (`payload.direction = 'sent'`, DL-240): its
  sender is always the operator, and standing mail rules skip it too. A refs-only stub gets its
  keys at hydration and the lock is asked again before anything costs; a DOWN
  extractor releases the item on `llm`. The hold is on the dispatch status
  (`held`) and in `dispatch.held` (DL-203; [`QUEUE.md`](QUEUE.md) "What holds
  an item").
- **Outage equivalence.** A dependency that is DOWN costs latency, never work
  (PRD FR-34 and FR-40): the sweep, the parks, the backoff, the banner and
  their rules are one section, [The outage doctrine](#the-outage-doctrine),
  at the end of this chapter.
- **Durability.** A paused run is the deferred-tool pattern plus the project's
  own persisted message history (`runtime/durable.py`); DBOS was never adopted.
  `system_prompt=` is persisted into that history on purpose (AGENTS.md).
- **Models.** Everything addresses a `cc-*` role alias through the LiteLLM
  proxy on a configured deployment; `runtime/models.resolve_model()` is the one
  seam that builds a live model; under `settings.test_model` (set only by the
  test suite, never by a deployment) the per-agent deterministic doubles are
  chosen beside it, at the same seam. A live model is
  `WindowedModel(ConcurrencyLimitedModel(OpenAIChatModel))`: the inner wrapper,
  present only when `CC_MODEL_CONCURRENCY` names the alias's pool, is
  pydantic-ai's admission gate, one shared `ConcurrencyLimiter` per pool that
  holds a slot per model request and queues the rest first-in first-out
  (`limit_concurrency` in `runtime/context.py`, DL-070, DL-227). The alias
  is a deployment fact, not a code default. See
  [models rules](../.claude/rules/models.md).
- **Knowledge graph.** graphiti-core runs inside the API process, imported only
  after `graphiti_client.py` has prepared the environment. Agents read the graph
  in-process (searches and episode listings, over bolt) and write only by gated
  `graph.add_episode` proposals into scoped partitions: approval queues a
  durable `graph_ingest_job`, and the worker extracts it afterwards, strictly in
  order per group, behind one worker lease per database. The cockpit's Graph
  panel reads Neo4j directly over bolt through the API tier. The rule `runtime/`
  lives under is that it holds no WRITE path — not that it holds no bolt
  (DL-134). See [graph rules](../.claude/rules/graph.md).

### The outage doctrine

*PRD FR-34 and FR-40; DL-172 (as amended) and DL-189; the founding design is
[the outage-equivalence spec](superpowers/specs/2026-07-31-outage-equivalence-design.md)
with the as-built note at its head.* The rule: **nothing is terminal from a
DOWN dependency, and the operator sees a banner, not a failure.** The standard
every park is held to (the operator, 2026-10-27): resume once the service is
back, leave no evidence of the outage beyond the banner and the logs, and end
with the same result as if the service had never been offline.

**DOWN versus NO.** `contract/failures.py` is the one classifier
(`classify_failure`; unknown is NO). A DOWN failure — a transport error, a
status in the closed set `TRANSIENT_STATUS` (403, 408, 429, 500, 502, 503, 504
and 529; 403 stays DOWN: an edge firewall denies with it; any other 5xx, a 501
or a 505 say, is not DOWN by its status), a neo4j `ServiceUnavailable` — parks the unit and
retries. A NO — the dependency
answered and refused — keeps today's behaviour: the semantic branch of every
landing still lands FAILED at once with its reason, and `dispatch_max_attempts`
still caps a ledger item's semantic attempts. Two typed errors carry their
dependencies: `DependencyDown` (a read, raised once, where the read ran) and
`EmbedderDown` (a subclass, on `graph` and `embedder`).
An integration error built from an HTTP response carries the status TYPED:
`contract.failures.ProviderStatusError` (`status_code`) is the base of
`ConfluenceError`, `JiraError`, `ForgeError`, `LiteLLMError` and the two façade
errors, and `classify_failure` reads it before it sniffs text — a status in the
DOWN set is DOWN whatever the body says, a 4xx outside it reads its text as
before, no status falls through. The text sniff is the last resort. A third
typed error is a NO by type: `WorldMoved` (the world changed between approval
and execution) is SEMANTIC ahead of the status branch and the sniff, so neither
a 409 nor a `what_moved` that says "timeout" can park it. **The world-moved NO
is therefore never parked and never retried as-is**: replaying an approved
proposal against a world that moved would overwrite what nobody reviewed, so it
lands FAILED and the drafter reads the target again and redrafts (bounded by
`CC_WORLD_MOVED_REDRAFT_LIMIT`; see "Proposal"). The DOWN side meets it from the
other direction: a proposal parked `RETRY_PENDING` (or interrupted by a restart)
waits an arbitrary time, so every execution of it, the sweep's retry and the
operator's retry-now included, runs the Executor's world re-check first
(`executor.WORLD_CHECKS`) and a mismatch there takes the same redraft path
instead of finishing the remaining actions on a stale premise. The set of world checks is `confluence.update_page` (version, or page gone), `jira.transition_issue`, `graph.delete_episode` (the recomputed preview, and again in the deletion worker as the typed `PreviewChanged`) and a coached `charter.update` (its drafter's shown version).

**Names, probes and maps.** `DEPENDENCIES` in `contract/dependencies.py` is the
one closed vocabulary a park, a probe or an outage row uses; the probe
functions live in `heartbeat/probes.py` (config, httpx and the standard library
only). Every probe is capped at 5 s and unauthenticated, with two exceptions:
the `llm` and `embedder` probes are one real request each through the model
proxy and send the scoped model key it requires. The sweep runs them
concurrently, once per name per sweep:

| Name | What it is | Probe |
|---|---|---|
| `llm` | the agent model chain | a 1-token completion on the default alias |
| `embedder` | the embedding alias, and the graph's record of its embedder | one embedding of one word on `CC_EMBED_ALIAS`; once that answers, the sweep also consults the record's check (see [The graph declares its embedder](#the-graph-declares-its-embedder)), and a mismatch is held DOWN with its reason as the error |
| `graph` | Neo4j (graphiti-core runs in-process) | a TCP connect to the bolt port |
| `litellm` | the proxy's admin plane | `GET /health/liveliness` |
| `n8n` | the mail façade host | `GET /healthz` |
| `calendar` | the calendar façade | the n8n host's health (also when the native Exchange client is configured: a stated limit) |
| `google` | the native Google client (DL-234), when `CC_GOOGLE_PROVIDER=native`, or the Google MCP client (DL-237), when it is `mcp` | an unauthenticated `GET /` of `oauth2.googleapis.com`, `gmail.googleapis.com` and `www.googleapis.com` (native), or of `oauth2.googleapis.com` and the two MCP hosts `gmailmcp.googleapis.com` and `calendarmcp.googleapis.com`, derived from the endpoint settings the client posts to (mcp); any non-transient answer from all three is up; not selected, it probes up without a socket. The mail and calendar maps keep `n8n` and `calendar`: an error from the native path carries `google` itself, and a park records what the error carries |
| `jira`, `confluence` | the configured instance | a bare `GET <base>/status`; any non-transient answer is up |
| `forge` | every `CC_FORGE_INSTANCES` entry | the same GET on each; up when any answers |
| `sandbox` | the sandbox runner | a bare `GET` of the runner (it has no health route) |
| `local` | Postgres | never probed, never gated, never parks |

A service that is not configured probes up (nothing to wait for). `TOOL_DEPENDENCY`
maps every read tool to a tuple of these and `CAPABILITY_DEPENDENCY` maps every
row of the Executor's registry the same way (graph writes need `graph` and
`embedder`; `jira.*`, `confluence.*`, `calendar.*`; `mail.*` and `email.*` on
`n8n`; `litellm.*`, `autodiscovery.*` and the two MCP writes by URL (`mcp.server_register`, `mcp.server_unregister`) on `litellm`; `sandbox.*` and the other `mcp.*`; `catalog`,
`charter`, `skill`, `loe`, `work` on `local`; `web.*` on none). A read tool
without a map entry fails at import, and a parity test pins both maps against
the tool packs, the registry, the handler table and the probe table. The sweep
persists what the probes said in `dependency_probe` (name, `state` up|down,
`checked_at`, `error`, `down_since`), writing a row and emitting
`dependency.down` or `dependency.up` only on a state CHANGE (no debounce; a
steady state writes nothing), and re-probes every dependency recorded down on
every sweep, even with no waiting work, so a banner never sticks. **`checked_at`
is when the dependency last changed state, not when it was last probed**; a
name with no row has never been seen down (up, `checked_at` null).

**What parks, and the record it keeps.** Every park records what it waited on;
a record with none (or an empty list) reads as `['llm']`, and `local` is
recorded but never gated.

| Park | Where | Dependencies recorded in |
|---|---|---|
| a live read, a model turn, a decision resume | session `AWAITING_RESUME`, `run_state.pending_resume` of kind `read`, `turn` or a decision kind | `pending_resume.dependencies` |
| an approved execution | proposal `RETRY_PENDING`, `retry_state` | `retry_state.dependencies` (the typed error's own tuple, else the failed capability's) |
| a task run | task `ASSIGNED` with `retry_state` | `task.retry_state.dependencies` |
| a mail item released transient | `work_item` `UNPROCESSED` with `not_before` | `work_item.dependencies` (new column) |
| a graph ingest job deferred | `graph_ingest_job` `QUEUED` with `not_before` | `graph_ingest_job.dependencies` (new column; `embedder`, `graph` or `llm` by the failing call) |

**Reads park under a landing tail.** A DOWN live read raises the deferred-call
pause (`CallDeferred`, the one way a tool may pause a run) when the run's entry
set `TriageDeps.park_reads`, which means "this entry has a landing tail to
re-enter": the task run, the chat turn, the orchestrator round and every
continuation of them. The session parks with a `pending_resume` of kind `read`
(tool call id, tool, arguments, dependencies, `after` = the landing tail,
`attempts`, `not_before`, `last_error`, `parked_at`); the sweep re-executes the
read in the runtime (`tools.run_read_by_name`) and resumes the run through that
tail with the real result. A consult whose specialist is DOWN parks the ASKER
(the whole consult re-runs on resume). `propose_delete_episode` is the one
propose tool in `TOOL_DEPENDENCY` (`graph`): the deletion preview it embeds is a
live read, so a graph outage parks it as a read instead of answering "nothing
proposed", and on resume the proposal it drafts parks through the run's own
tail (`orchestration._land_tail`: `run._land` for a task, `converse._land_turn`
for a chat lane; an orchestrator round rejects it as a call it cannot drive, as
it would with no outage); any other tail is refused loudly. By name alone a
propose tool is never a read (`durable._NAMED_READS`). A Postgres-only read (`local`) never
parks and a web page is not a dependency; a read the dependency *answered* with
a no still returns honest text; a run with no tail re-raises into its unit's
own DOWN path.

**A model DOWN mid-turn parks the turn.** The same entries park when the model
(or another dependency) is DOWN mid-turn: `run._run_live` parks the session
with `pending_resume.kind = 'turn'` (the tail in `after`, the orchestrator's
loop counters in `state`, `dependencies` `['llm']` or the typed error's own)
and raises `RunParked`, which each tail RETURNS as the same parked outcome a
parked read has (`run.parked_outcome`), so the chat's END frame still clears
the spinner. A turn parks **only when its persisted record ends in the unsent
request**, the one shape `agent.iter(None, message_history=…)` re-sends; a
transient error out of a non-read TOOL leaves a response whose calls were
executing, which cannot be re-entered without re-running them, so it keeps the
FAILED landing. `orchestration._drive_tail` is the one tail driver for read and
turn resumes: the request is re-sent, nothing is copied (no duplicated
operator turn, no re-spent earlier turn), and a second outage on a resumed run
parks in place again. A parked chat lane disables the composer
(`awaiting_resume`), its notice reads `paused — <dependency> is down since
<t>; retrying` (no time when `dependency_probe` has no down row), and closing
the lane cancels the wait (`STOPPED`, park cleared, transcript kept).

Runs with no landing tail keep their unit-level DOWN path:

| Run (no landing tail) | Entry | Its DOWN path |
|---|---|---|
| Inbox triage | `run.ingest_and_propose` | the dispatcher's transient release of the work item (`work_item.not_before`) |
| Coach | `run.run_coach` | the heartbeat's next occurrence |
| Steward | `steward.run_document` | the heartbeat's next occurrence |
| Wiki repair | `wiki_agent.run_repair` | the heartbeat's next occurrence |
| Reflection | `reflection._reflect` | the next closed conversation reflects again |
| Reflection episode | `reflection._propose_episode` | the startup audit/reflection sweep |
| Reflection skill correction | `reflection._propose_skill_correction` | the startup audit/reflection sweep |
| Reflection standing note | `reflection._propose_note` | the startup audit/reflection sweep |
| Routing recommendation | `orchestrator.recommend` | the operator asks again; nothing is lost |
| Consult sub-run | `tools.consult_agent` | not a `_run_live` run: the outage re-raises and the ASKER parks |

Every other `land_session(failed=True)` site is a semantic landing, reached
only after the transient branch parked: `run._run_live` (a no-tail run, or a
record that cannot be re-entered), `orchestration._fail`,
`orchestration.resume_parked_session`, `orchestration.resume_parked_read`,
`orchestration.resume_consult_wait`, `orchestration.resume_task_wait`,
`orchestration._finish_answered_resume`, `orchestration._decline_continue`
(the operator declined), `orchestration.maybe_resume` (a parked orchestration
whose state names no task, landed before it is claimed), and `nerve_gateway._close_conversation_for_key` (the
operator closed a failed execution). `tests/test_turn_parking.py` walks the
source against both lists.

**One curve, no limits, and the loud rule.** Every parked surface waits
`min(60 s * 2^n, cap)` after its n-th transient failure
(`contract.retry_backoff_seconds`; `contract.retry_not_before` is the one place a
`not_before` is computed from it), the cap being
`CC_RETRY_BACKOFF_CAP_SECONDS` (default 3600): a session resume
(`pending_resume.not_before`, every kind), an approved execution
(`retry_state.not_before`), a task re-run, a ledger item (`work_item.not_before`)
and an ingest job. The recurring sweep offers only DUE units, in SQL, on all
three of its worklists. There is **no attempt limit**: a unit parked on a DOWN
dependency retries for as long as the outage lasts, and DOWN never promotes
anything to FAILED (the operator's ruling, 2026-10-27). The three limits
(`CC_RESUME_RETRY_LIMIT`, `CC_EXECUTION_RETRY_LIMIT`, `CC_TASK_RETRY_LIMIT`)
and the events `session.resume_exhausted`, `proposal.execution_exhausted` and
`task.run_exhausted`, with the operator items they raised, are gone; a stale
key left in a deployment's `.env` is ignored with one warning at startup. **A
probe-gated skip spends nothing**: the sweep gates each unit on every
dependency it recorded, plus `llm` where its re-drive is a model turn, and a
skip changes neither `attempts` nor `not_before`. The loudness the limits used
to give comes from `CC_RETRY_LOUD_AFTER_ATTEMPTS` (default 3): a unit that has
failed that many times while every dependency it recorded probes up (a revoked
key answering 403, a firewall deny) is listed by
`repo.units_failing_despite_probe` and reported once per failure episode by the
sweep as `retry.failing_despite_probe` (the payload's `episode` is when the
unit's current streak began, recorded by its park; a unit that clears and fails
again is reported again, and a ledger item's freeze is not a failure); it keeps
retrying. Agent work is dispatched
detached and never awaited, so a tick returns at once.

**A restart lands nothing FAILED.** The lifespan in `api/app.py` runs, before
anything new runs: (1) `orchestration.land_orphans_at_startup`, which lands
each RUNNING session by what it owes (`repo.park_orphaned_sessions`): a killed
resume back to `AWAITING_RESUME` due now (recognised only when its
`pending_resume` call is still the record's unanswered tail); a killed task
run's task back to `ASSIGNED` with `retry_state.kind = 'restart'`, due now and
re-run fresh whatever its age, its transcript closed `STOPPED` with the reason
`process restarted; re-run queued as a new session of task <id>` (never a
mid-turn resume: a kill during tool execution may have fired the tool); a chat
lane by its record's tail (a finished turn → `AWAITING_OPERATOR`, an unsent
request → `AWAITING_RESUME` kind `turn` due now, unanswered calls → `DONE` with
`session.turn_lost`); anything else `STOPPED`. A restart-closed run that cannot
be re-entered is refused by the Resume lever and counts as finished for whoever
waits on it. (2) `routes.startup_task_sweep` re-parks a sessionless
`IN_PROGRESS` task the same way and relaunches a never-started `ASSIGNED` one.
(3) the ledger reclaim (`CLAIMED` → `UNPROCESSED`); then the loops; then the
background `resume_sweep`. `Dispatcher.start` no longer sweeps sessions at all
(a run in a live process is alive). Every `EXECUTING` proposal parks
`RETRY_PENDING` with `retry_state.interrupted` (merged into the cursor the
Executor wrote, so the known-complete prefix is kept for a first execution and
a retry alike and the uncertain action is named in `in_flight_*` and
`interrupted_action`; only a row killed before its first cursor write is seeded
at action 0) and `proposal.execution_interrupted`; no sweep moves it, only the
operator's retry or a dismiss. A live process writes the same record when an
execution stops with no verdict after an action may have run (a cancellation
at shutdown, a cursor write that failed): the handback arms of
`approve_and_execute` and `retry_execution` read the stored cursor and park it
`interrupted`, handing the claim back only when nothing completed and nothing
was in flight (DL-218). **That hold is an INTERIM, not the desired end state** (the
operator, 2026-10-27): the end state is reconciliation, where the Executor's
record of the in-flight action is enough to ask the service whether it landed
(was the Jira issue created?) and resume past it or re-run it with no operator
click. Not built; it is in the epic's deferred work (DL-188).

**An embedder outage parks graph writes.** Nothing lands without its vector.
`neo4j_writer.embed` embeds through `request_embedding`, which posts to `<CC_LLM_BASE_URL>/v1/embeddings` with the SCOPED key `CC_LLM_API_KEY` (the key graphiti-core's embedder uses; never the admin key) through the `neo4j_writer._embedding_client` seam, and raises `contract.EmbedderDown` before anything is written;
it returns `None` only for empty text, a wrong-width vector is a loud semantic
`EmbedWidthError`, and there is no second embedder to fall back on. A gated
curation write parks `RETRY_PENDING` on `['graph', 'embedder']` through the
Executor's typed classification (`ExecutionFailed.transient` and
`.dependencies`, read before the text classifier). The operator's direct write
(`routes._curate`, behind the Graph panel) is refused `503 {error: 'embedder
down', dependency: 'embedder'}` and writes nothing; the panel shows the
refusal and keeps the unsaved form filled, so the write is one click once the
embedder is back. The dispatcher's embedder calls (the semantic freeze, the
item and intent vectors behind the pending-proposals context) no longer fail
open: an outage releases the claimed item transient with
`work_item.dependencies = ['embedder']` and it is not run unguarded. The ingest
worker reads `dependency_probe` before claiming: `graph` down takes nothing,
`embedder` down takes only the bolt-only deletions.

**What the operator sees.** *The waiting section.* `decisions.list` carries a
second list, `waiting`: the `RETRY_PENDING` proposals, oldest first. It is not
part of `proposals`, and the "needs your decision" badge does not count it (the
decision is made). Each waiting row, and `GET /proposals/{id}`, carries a
`waiting` block from `routes.annotate_gate_facts` (null for every other
status): `dependencies`, `down_since` (the earliest recorded down among them),
`attempts`, `next_retry`, `interrupted`, `completed_actions`,
`failing_despite_probe` and `last_error`. The cockpit renders three states:
*approved — waiting on <dependencies> (down since <t>), retry <k> at <t>*,
*interrupted by a restart; retry or dismiss*, and *failing despite a healthy
<dependency>: <last_error>*. **Dismiss accepts `RETRY_PENDING` as well as
`AWAITING_HUMAN`** and withdraws the EXECUTION, not the decision: one
SQL-guarded transition (`repo.withdraw_proposal_if_open`, a conditional update
returning the prior status, the way the two claims are), so a dismiss racing
`claim_proposal_retry` cannot both withdraw and execute. The proposal goes
`WITHDRAWN` with its `retry_state` kept, folds are released, the drafter's
session is closed and never resumed, and the event is a distinct
`proposal.execution_dismissed {proposal, completed_actions, actions_total}`
(the approval stands on the log, so there is no second `proposal.decided`),
emitted before the task resolution it authorises. The task resolves **FAILED**,
never DONE: *operator withdrew the waiting execution; <k> of <n> actions had
landed*. The `AWAITING_HUMAN` dismiss keeps its DONE "no action needed".

*The outages API.* `GET /api/outages` (`api/outages.py`; no auth dependency,
access is the private network) returns `{dependencies: [...]}` for every name
in `DEPENDENCIES`, each `{name, state, checked_at, down_since, error (only while down; the probe's own error, scrubbed of URL credentials and key shapes and clipped; an embedder mismatch carries its reason and the command to run), waiting:
{sessions, proposals, tasks, work_items, ingest_jobs}, interrupted, failing:
[{kind, id, attempts, last_error}], total}`; `state` is `up`, `down` or n/a for
`local`. One SQL statement (`repo.parked_unit_counts`, built by
`_parked_units_sql`, also behind the sweep's probe of the queues) counts the
parked units: a unit recorded on two dependencies counts once under each, a
record with none counts under `llm`, an interrupted proposal counts under
`interrupted` and not under `waiting`, a ledger item or ingest job counts only
while its `not_before` is ahead. `failing` is
`repo.units_failing_despite_probe(retry_loud_after_attempts)` bucketed under
each unit's dependencies; `total` is every waiting unit plus the interrupted.
`POST /api/outages/{name}/retry` (body `{include_interrupted: false}`) is the
operator's retry-now: (1) `outage.retry_requested {dependency,
include_interrupted, actor}` is written FIRST, because it authorises a
re-drive; (2) that one dependency is probed and persisted through the sweep's
own `orchestration.probe_and_record`; (3) only if it is up,
`retry_sweep(only=name, ignore_not_before=True, include_interrupted=…)` drives
the units whose park recorded it (backoff ignored; agent work detached), and
the ledger items and ingest jobs, which the sweep never drives itself, are
brought due (`repo.pull_queued_units_due`) for their own loops. **Interrupted
proposals are driven only on the explicit flag** and resume from their kept
cursor. The answer is `{probe: 'up'|'down', driven: {...}}`, all zero when
down; an unknown name is 404 and `local` is 400. The same two operations are
the `/ws` RPC methods `outages.list` and `outages.retry` (`{dependency,
includeInterrupted}`). The event is emitted by the route, not by a heartbeat
action, so it is not in the heartbeat material allowlist.

*The banner.* `web/src/features/outages/` (`useOutages`, `OutageBanners`)
mounts in `App.tsx` beside the other persistent banners: one banner per DOWN
dependency (its name, how long, the items waiting with the per-kind breakdown
and the interrupted count on expand, and **Retry now**) and one per dependency
with work failing against a healthy one. The relay pushes every durable event
as `cc.<kind>`; the list refreshes on load, every 30 s, and on thirteen pushes:
`cc.dependency.down`, `cc.dependency.up`, `cc.session.resume_parked`,
`cc.proposal.execution_parked`, `cc.proposal.execution_interrupted`,
`cc.task.run_parked`, `cc.work.released`, `cc.retry.failing_despite_probe`, and
the five that take work back out (`cc.session.resume_retried`,
`cc.proposal.execution_retried`, `cc.proposal.execution_dismissed`,
`cc.task.run_retried`, `cc.outage.retry_requested`). The waiting pane's button
is scoped honestly, because the RPC retries the whole dependency: **Retry
waiting work on <dependency>**, and for an interrupted proposal **Retry
interrupted work on <dependency>**, which sends `includeInterrupted` only after
a confirm that a prefix of its actions may already have landed.

**Schema, events and settings.** Additive in `schema.sql` (applied by the
updater's schema phase at release, never at process start): the table
`dependency_probe` and the columns `work_item.dependencies` and
`graph_ingest_job.dependencies`. Events: `dependency.down`, `dependency.up`,
`proposal.execution_interrupted`, `proposal.execution_dismissed`,
`retry.failing_despite_probe`, `outage.retry_requested`, `session.turn_lost`.
Settings: `CC_RETRY_BACKOFF_CAP_SECONDS` (default 3600) and
`CC_RETRY_LOUD_AFTER_ATTEMPTS` (default 3); the three limits are gone. The
world-moved redraft (a NO, not an outage) adds its own: the `proposal.redraft`
column, the event `proposal.redraft_limit_reached` and the setting
`CC_WORLD_MOVED_REDRAFT_LIMIT` (default 3), all described under "Proposal".

### The graph declares its embedder

*PRD FR-33 and FR-34; DL-149 (as amended) and DL-202; the operator's ruling of
2026-11-01: a migration is an accepted outage, and the model changes in LiteLLM
only.* Vectors from two models are not comparable even at the same width, and
nothing in Neo4j enforces the width, so the graph states its own embedder and
refuses to be used when the configuration or the model behind the alias
disagrees.

**The record.** One node, `(:CCGraphMeta {key: 'embedder'})` (a uniqueness
constraint on `key`; no `group_id`, so every graphiti-core and `neo4j_reader`
query, which filter on a label, cannot see it). Fields: `alias`, `dimensions`,
`epoch` (+1 per completed migration), `text_recipe`, `state` (`stable`,
`migrating`, `awaiting_config`), three `canary_texts` with their
`canary_vectors`, `upstream_model` (LiteLLM's name for the model, information
only), `updated_at`, `history` (one line per completed run), `committed_at` and
the run's counters. The record lives in the graph, not in Postgres, because
separate stores restore separately. A record with no `alias` (the interim record
`run` writes on an undeclared graph so it has somewhere to keep its state)
counts as absent. `integrations/embedder_record.py` is the only reader and
writer; `contract/embedding_text.py` holds the text recipe and the canary texts.

**The check.** `embedder_record.check()` is the one function, cached for
`CC_EMBEDDER_CHECK_TTL_SECONDS` (30 s). It answers ok, absent-and-empty (no
vectors and no record: open), or a mismatch with a plain reason ending in the
remedy, `run: python -m central_command.graph_reembed status`: (i) vectors and no
record, (ii) the record's alias or width differs from the settings, (iii) a
census width differs from the record's, (iv) the three canaries, embedded now,
fall below cosine `CC_EMBEDDER_CANARY_THRESHOLD` (0.999) against the stored ones,
which is how a same-width model swap is caught, (v) `state` is `migrating` or
`awaiting_config`. Reason (v) is tested first and embeds nothing, so a down
embedder cannot turn a migration into an outage. A check that cannot answer (the
embedder or the graph unreachable) is not a verdict: the error propagates as the
DOWN it is and nothing is cached. A mismatch is raised as
`EmbedderMismatch(DependencyDown)` on `('graph', 'embedder')`, so every existing
park path treats it as DOWN and never as a NO the agent may proceed without.

**Five gates, each calling the check.** (1) The ingest worker's first tick,
beside the index DDL, and (2) its claim, which takes only bolt-only deletions
while the graph is closed (jobs stay QUEUED, no attempt is spent; on an empty
graph the first claim writes the record through `bootstrap_if_empty()`). (3) The
curation writer's four embedding writes (`create_node`, `update_node`,
`create_edge`, `update_edge`), after `embed()` returns and before the write, never
inside `embed()` (the dispatcher shares it); the Graph panel's direct write is
refused `503 {error: 'embedder mismatch', dependency: 'embedder', detail: <reason>}`
and a gated write parks. (4) The embedding reads, in `graphiti._search`, so every
agent search parks its session; bolt-only reads, `get_status` and bolt-only
deletions are unaffected. (5) The self-check row `graph-embedder` (system
`graphiti`), whose FAIL carries the reason and the remedy and whose PASS covers an
empty graph, and the Systems page's Graphiti card, which prints the record and any
mismatch.

**A mismatch is a held outage.** `orchestration.probe_and_record` consults the
check once the embedder and graph probes answer UP and marks `embedder` DOWN with
the reason as the probe error, even when nothing is parked, within one 300-second
sweep of the verdict first being cached. The sweep never clears it and the retry
sweep skips the parked unit before calling its driver (DL-189), so no attempt is
spent and `retry.failing_despite_probe` never fires for the graph. The banner
reads the reason and the remedy; Retry-now re-runs the check. It clears by itself
within one tick of the record and the configuration agreeing again, with one
`dependency.up`.

**The module.** `central_command/graph_reembed.py` is operator-run and
command-line only (`python -m central_command.graph_reembed status | check | run
[--finish]`; exit 0 ok, 1 a problem, 2 could not run, 3 the operator must act).
It reads the checkout's `.env`, talks to Neo4j and Postgres directly, and is
never imported by `runtime/` or `gateway/`, never a `propose_*`, a route, a
cockpit button or a heartbeat action. `check` changes nothing: the census, the
alias's measured width, an alignment probe (a batch with repeated texts, each
position equal to its single-call vector, which reproduces the 2026-09-01 cache
incident), LiteLLM's cache configuration (embeddings must not be cached; the
response cache is in the proxy's own memory in both profiles, per process and
emptied by a restart, DL-225), the
backup, and the vector and token counts. `run` emits `graph.reembed.run` first
(the only new event), refuses on anything `check` refuses, writes
`state=migrating`, waits the check's cache plus 5 seconds so no process still
holds an open verdict, waits for any running ingest job, re-embeds every entity,
fact and community in place through `cc-embedding` in batches of 32 (through
`db.create.setNodeVectorProperty` / `setRelationshipVectorProperty` only),
writes the record with `epoch` + 1, verifies (the census, no lost vector, the
canaries, no identical vectors for different texts, three real searches under
`operator_session()`, a sample against fresh single embeddings) and sets
`stable`. A failed verification leaves the record `migrating` and the graph
closed; a kill is redone whole by running `run` again (nothing is half-visible,
because the gate is closed throughout). The rewrite in place is safe only under
that closed gate, which is what DL-149's rejection was about. A width change
ends `awaiting_config`, closed, exit 3, naming `CC_EMBED_DIM`; the operator sets
it and restarts the units, and `run --finish` checks the two agree. A fresh
`neo4j_<stamp>.dump.gz` (younger than `CC_GRAPH_REEMBED_BACKUP_MAX_AGE_SECONDS`,
3600) is required and never taken by the module; the rollback is that dump, or
re-pointing the alias back and running `run` again. Operator procedure:
`deploy/k3s/README.md` §9a and `skills/graphiti/references/operations.md`.

**One text recipe.** An entity's vector is its name, a newline and its summary,
stripped; a fact's is its text. The curation writer, the module and the third
carried graphiti-core patch (one hunk at `create_entity_node_embeddings`) share
`embedding_text`, and a parity test pins the patched input to it. Changing the
recipe changes what the vectors mean, so it needs a re-embed; the record's
`text_recipe` names it.

**A Person's single-person values.** A fact is an edge between two entities, so a
value about one person had nowhere to land. `graph_ontology.Person` alone carries
three Optional fields, default None — `birth_date` (`max_length=10`), `phone`
(`max_length=40`) and `aliases` (a list, uncapped per upstream #2067) — measured on
the extraction model before shipping; every other type stays field-less. Optional
is what keeps them bounded: graphiti's 250-character cap applies to an Optional
value (it exempts only required ones), and its overlay merge keeps a prior value
when an episode omits it. graphiti stores each as a plain node property, and so
does the curation writer: `update_node` takes the three (validated, refused on a
non-Person, an empty value clears; a rename adds the old name to `aliases` unless
the call passes `aliases`), `merge_nodes` folds the duplicate's name and aliases
into a Person survivor's (`aliases_added`) and fills `birth_date`/`phone` only
where the survivor has none, and none of the three is embedded text. The fifth
carried patch lets entity dedupe find a candidate by an alias as well as by name;
graphiti's exact step resolves on the name only, so an alias-matched candidate
reaches the dedupe prompt, whose candidate context already carries `attributes`.
Every cockpit entity payload returns the three (`neo4j_reader`); the Graph panel
search also matches an alias, and the agents' entity search
(`graphiti.search_nodes`) unions exact name-or-alias matches from the same groups
ahead of its hybrid hits. The verification delta lists each entity's values, and
the graph-auditor's prompt says a single-person value is recorded when it is in
that entity's attributes.

**The first use after the release that introduced this.** The live graph holds
vectors and no record, so applying that release closes it (reason (i)) until the
operator, with a fresh dump, runs `check` and `run` once under the same alias and
width. That run re-embeds every entity under the single recipe and writes the
first record at epoch 1. Until then graph reads and curation writes park and
extraction waits; nothing is lost.

## 5. The cockpit (`web/`)

Central Command's own code (React client, Hono server), originally a fork of
openclaw-nerve v1.5.3; provenance, what was removed and what inherited code is
still present are in [`web/VENDORED.md`](../web/VENDORED.md) (DL-224).

- **Written here:** `web/server/routes/cc-*.ts`, the `/ws` relay and the
  Central Command screens under `web/src/features/`. `web/server/app.ts` is the
  authority on which routes are live; the inherited routes it also mounts
  (auth, files, workspace, TTS and transcription, and others) came from upstream.
- **Feature directories** under `web/src/features/`: `activity`, `agents`,
  `attention`, `auth`, `charts`, `chat`, `command-palette`,
  `dashboard`, `decisions`, `file-browser`, `gates` (the gate-override hooks and
  the capabilities view), `graph`, `graph-verifications`,
  `kanban`, `loe`, `markdown`, `notifications`, `outages` (the
  outage banners, see [The outage doctrine](#the-outage-doctrine)), `sessions`,
  `settings`, `skills`, `sources`, `systems`, `tts`, `voice`, `workspace`.
- **The workspace Memory tab is "what this agent has learned", read-only.** On
  the chat page each agent's workspace panel has Memory, Tasks and Config tabs;
  Memory (`web/src/features/workspace/tabs/MemoryTab.tsx`) replaced upstream's
  MEMORY.md editor and has no write control, because every note, skill document,
  graph episode and charter version arrives through a proposal decided in the
  Decisions Inbox. Five sections, each from its own read so one failing shows
  its own error and leaves the rest: **waiting for your decision** (this agent's
  open proposals of `memory.note_add`, `memory.note_retire`, `skill.create`,
  `skill.doc_add`, `graph.add_episode`), **notes** (operator preferences, then
  the agent's own, each with a usage meter against its budget; retired notes
  collapsed; the auditors are shown none, `rendered: false`), **private graph
  episodes** (`GET /api/graph/episodes?agent_id=…&scope=private`, paged with
  the real total), **skill documents it proposed** and **charter versions**
  (`GET /api/agents/{id}/charter`). The one read that exists for this view,
  `GET /api/agents/{agent_id}/learned` (404 for an unknown agent, read-only),
  returns the two sections nothing else returns per agent: `skill_docs` (every
  `skill_doc` version written under `added_by = agent:<id>`, which the Executor
  stamps from the proposal row, content left out) and `pending` (the agent's
  `AWAITING_HUMAN`/`PROPOSED` proposals carrying one of those capabilities,
  each with a one-line `label` per matching action). The note budgets are two
  fields in Settings › Context (`note_budget_private_chars`,
  `note_budget_operator_chars`).
- **Two channels to the API.** (1) Every `cc-*` route is a thin HTTP proxy:
  `fetch(config.gatewayUrl + "/api" + path)`. (2) Chat, sessions and all live
  push ride a WebSocket: the browser connects to the cockpit server's `/ws`
  (`web/server/lib/ws-proxy.ts`), which relays to the `/ws` that **FastAPI
  serves** (`api/nerve_gateway.py`) by answering the wire protocol the upstream
  client already speaks. The cockpit server has no event stream of its own
  (its SSE endpoint and file watcher were removed, DL-224): the file tree
  loads when opened and has a Refresh button. The relay checks the upgrade
  request (Origin, the cockpit session cookie) before it dials anything, and
  the only thing it dials is the `/ws` of `GATEWAY_URL` (a client cannot name
  another target), then hands it to the
  `http-proxy-3` package, which pipes the two sockets together: frames, close
  codes, keepalive pings (uvicorn's) and the message-size limit
  (`--ws-max-size`) are end to end between the browser and the API. The
  cockpit server holds no other connection to the API's `/ws`.
- **Speech.** Read-aloud and voice input have one engine: the deployment's
  speech service behind the LiteLLM aliases `cc-tts` and `cc-stt`. On k3s the
  cockpit server's `POST /api/tts` and `POST /api/transcribe` call it as an
  OpenAI-shaped endpoint (`OPENAI_BASE_URL`, `OPENAI_TTS_MODEL`,
  `OPENAI_STT_MODEL` and the scoped `OPENAI_API_KEY` in the cockpit server's env
  file, written by setup); on the single-node profile the API's own `api/speech.py` answers the
  same routes. The language setting (`PUT /api/language`) writes
  `NERVE_LANGUAGE` to that env file. Settings › Audio chooses the read-aloud and
  dictation models from what LiteLLM serves: `GET /api/speech/models` lists the
  `/v1/model/info` rows whose declared `mode` is `audio_speech` or
  `audio_transcription` (`speech_model_ids()` in `integrations/litellm.py`, read with the
  spine's key) and `PUT` saves a choice that must be in the list for its mode.
  On k3s the cockpit server answers both (`routes/cc-speech-models.ts`): it reads
  the lists from the API and keeps the choice in its own config file (written by
  `web/server/lib/tts-config.ts`; a runtime file, not tracked)
  (`openai.deploymentModel`, `transcribe.deploymentModel`); on the single-node
  profile `api/speech.py` keeps it in `app_setting` (`speech_models`). With no
  choice saved the aliases are used; the voice setting is unchanged.
- **Sessions panel.** A conversation row can be renamed (`sessions.patch` with
  `label`, stored in `session.operator_title` and recorded as
  `session.renamed`, DL-229); an agent's root row carries the roster name and a
  run is named by its task, so neither is renamed there.
- **Fonts.** Instrument Sans, Space Grotesk and JetBrains Mono come from their
  `@fontsource` npm packages (SIL Open Font License), imported per weight by
  `web/src/lib/fonts.ts`; the build bundles the CSS and font files and they are
  served from the cockpit's own origin, so the built cockpit requests nothing
  from an outside host for them.
- **Defaults.** Cockpit server on 3080 (`web/server/lib/constants.ts`); API on
  8080. The vendored default gateway URL does **not** point at the API —
  `GATEWAY_URL` in the cockpit server's env file must, or every `cc-*` route
  returns 502.
- **Build.** `npm run build` → client bundle plus the compiled cockpit server (`server-dist`); its
  `build:server` step starts with `rm -rf server-dist`, so a removed source
  cannot linger there (a bare `tsc` would leave it).
  Tests: `npm test` (vitest).

| Cockpit route | Proxies to (FastAPI) |
|---|---|
| `cc-kanban` | tasks (`/api/kanban/*`); each card carries `createdBy` (operator, `heartbeat:<schedule>` or the creating agent), `approvedBy`, `parentTaskId`/`parentTaskTitle` and `refusals` (count, latest reason and time of the `task.refused` events on that task) |
| `cc-crons` | heartbeat schedules (`/api/crons*`) |
| `cc-learned` | the workspace Memory tab's reads: the note store (`/api/cc/notes/:agentId` → `/api/agents/{id}/notes`) and the learned aggregate (`/api/cc/learned/:agentId` → `/api/agents/{id}/learned`); read-only, no write route |
| `cc-tokens` | usage |
| `cc-activity` | activity overview, sessions, events, work-item requeue |
| `cc-charter` | agent charters |
| `cc-graph` | graph search / neighbourhood / provenance / status, and the episode page (`/api/graph/episodes`) |
| `cc-loe` | level-of-effort |
| `cc-skills` | skills import (doc, file, site) |
| `cc-decisions` | bulk dismissal preview and submit |
| `cc-sources` | sources and the catalog |
| `cc-systems` | systems launchpad, API docs, the self-check (`/api/selfcheck`) |
| `cc-mail-rules` | standing mail rules and their preview (`/api/cc/mail-rules`) |
| `cc-mcp` | the MCP tool gates (`/api/cc/mcp/servers`, `/api/cc/mcp-overrides/:agentId`): the server list with default gates, active overrides and holders; the default-gate change; one agent's effective gates and override history; setting and revoking an override |
| `cc-update`, `cc-update-proxy` | update status / stage / apply / hold |
| `cc-context` | context-window settings, including the two note budgets |
| `cc-speech-models` | the speech model pickers: reads the lists from `/api/speech/models`; the choice is kept by the cockpit server itself (`web/server/lib/tts-config.ts`) |
| `cc-file-browser-guard` | not a proxy: middleware inside the inherited file browser; its mutations (write, rename, move, trash, restore) answer 403 unless `FILE_BROWSER_WRITABLE=1` |

## 6. Deploy surfaces

| Surface | What it is | Entry points | Read first |
|---|---|---|---|
| `deploy/single/` | Single-node profile on Compose (`compose.yaml`). Unconditional services: postgres, litellm with its db, neo4j; behind profiles: n8n (with its db), the crawler, speech and pgweb (the database UI over the spine, on by default with `CC_ENABLE_PGWEB` and loopback-only like the k3s profile's `85-pgweb`, DL-228; on both profiles it logs in as `cc_pgweb`, the role `schema.sql` creates holding only `pg_read_all_data`, so Postgres refuses its writes, DL-235). Deterministic driver: its phases and steps are declared once, in `steps.tsv` (run order), and recorded in a ledger as each completes; the operator's procedure is the generated [`CHECKLIST.md`](../deploy/single/CHECKLIST.md); exit codes 0/1/2/3 (3 = stopped for the operator) | `setup.sh`, `update.sh` (`init` · `import` · `stage` · `plan` · `apply` · `rollback`), `resolve-images.sh` + `images.txt` (constraint / locked tag / locked digest) | [`deploy/single/README.md`](../deploy/single/README.md), [deploy-single rules](../.claude/rules/deploy-single.md) |
| `deploy/k3s/` | Multi-node profile: numbered manifests `00-namespace`, `20-postgres`, `30-litellm`, `31-litellm-rbac`, `40-graph`, `50-n8n`, `60-sandbox`, `61-mcp`, `70-crawler`, `80-vlogs`, `85-pgweb`, `90-speech`; placement split by state (stateful pinned, stateless floats), pinned services exposed on a loopback-only `hostPort` and floating ones (LiteLLM, the crawler, speech, VictoriaLogs) through a `LoadBalancer` Service that k3s's ServiceLB binds on every node (the `CC_*` endpoints the application uses still resolve to loopback), the API / cockpit / sandbox-runner as systemd units outside the cluster. Same driver contract, six phases: validate · preflight · llm · stack · app · verify | `setup.sh`, `verify.sh` (sections A-E under the admin key, then F, the application self-check, on every run), `cc-update.sh`, `backup.sh` (besides the databases and the keys file it copies the containers' env file, the application's root env file and the cockpit's env file byte for byte, 0600, as `env_`, `env-app_` and `env-web_` copies; one that is missing or empty fails loudly by store name), `make-secrets.sh`, `mint-keys.sh`, `build-*-image.sh` | [`deploy/k3s/README.md`](../deploy/k3s/README.md), [deploy-k3s rules](../.claude/rules/deploy-k3s.md) |
| `deploy/shared/` | Assets both deployment substrates read: `litellm/` — `register-models.py` (run by both installers), `checks.sh` (run by hand) and the k3s profile's proxy config and role-alias declaration (`config.yaml`, `model-preferences.yaml`; the single profile's equivalents are `deploy/single/litellm-config.yaml` and `deploy/single/models.json`). `runtime/tools.py` names these files by path (`litellm_read_config`, read-only) | — | [`deploy/shared/README.md`](../deploy/shared/README.md) |
| `deploy/n8n/` | The mail and calendar façade workflows as code; applied by both updaters | `apply-workflows.sh` | [`deploy/n8n/README.md`](../deploy/n8n/README.md) |
| `deploy/discover.sh`, `deploy/AIRGAP.md` | Environment discovery and the mirror / CA / proxy seams for restricted networks (`deploy/env-lib.sh` maps the answers to settings). Registry mirrors are per-upstream: `CC_REGISTRY_DOCKERIO`, `CC_REGISTRY_GHCR`, `CC_REGISTRY_MCR` | `discover.sh` | [`deploy/AIRGAP.md`](../deploy/AIRGAP.md) — **first**, for any mirrored or no-egress install |
| `deploy/graphiti-patches/` | The five graphiti-core fixes the project carries (two upstream, a local one that makes an entity's vector its name plus summary, shared with the curation writer through `embedding_text`, a local one that also offers the entity dedupe step existing entities by name, and a local fifth that extends that name lane to an entity's aliases, stacked on the fourth so both stay recognisable to the applier), as patch files; applied to the installed package by `integrations/graphiti_patches.py` (`scripts/apply_graphiti_patches.py` at install time), pinned and checked at ingest | — | [graph rules](../.claude/rules/graph.md) |
| `docker-compose.yml` (root) | The dev database only: `cc-postgres` on 127.0.0.1:**5442** with the schema auto-loaded | `docker compose up -d postgres` | [AGENTS.md](../AGENTS.md) |

**The k3s updater** (`cc-update.sh`), in order: resolve → version gate
(`min_upgrade_from`) → busy check → removed-capability check
(undecided work on a capability the release removes) → rollback checkpoint →
prebuild changed images (services stay up) → database dumps → busy and
removed-capability checks again → stop → merge → containers' env-file path →
additive schema → rebuild venv and cockpit → manifests (with the configmap
refresh and the `removed.txt` tombstone deletes) and units → n8n workflows →
bundled skill docs → reconcile app config → start services → health, done on
a healthy result, or roll back on an unhealthy one. No update step writes a
LiteLLM model row: per-model timeouts, costs and capabilities are the rows'
own, in the proxy's database (DL-226). Only a failed
health check rolls back; an earlier failure stops the run, restarts the services
if they were stopped and records the update as failed. It
reads `VERSION` for the installed version, not git. `kubectl apply` never deletes,
so a removed manifest must be tombstoned in `deploy/k3s/removed.txt`; a changed
updater unit takes effect on the *next* run.

**Bundled skill docs in the updaters** (DL-232). Both updaters run one step,
`refresh_bundled_skills` → `skills/refresh.py sync`, after the merge with the API
stopped: on k3s as the `skills` phase after the n8n phase, on single-node right after
the schema in `deploy_current_tree` (guarded by `merged_already`, so a rollback onto
the restored older tree compares nothing). A failure only warns, because a die there
would stop a merged tree, and a doc not written is left as it was. Nothing reviews at
stage and nothing gates the apply. The k3s updater runs the module under `env -i`
from the checkout, because it has sourced the containers' env file and a variable
already set would beat the root `.env`. The step is keyed on the tree holding the
module, never on a version. A fresh install never runs it: the create-only import
step (`skills-imported`) stamps every doc with its base.

**What a unit may hold, and what the install is asked.** A k3s unit that names
the checkout or the account is a template, `deploy/k3s/<name>.in` (seven today:
the uvicorn, nerve, sandbox-runner, backup, update and update-stage services and
the update tmpfiles config; a unit with no instance value stays a plain file).
A template holds four tokens and no other, `@CC_CHECKOUT@`, `@CC_OWNER@`,
`@CC_OWNER_GROUP@` and `@CC_OWNER_HOME@`; `cc_k3s_render_unit`
(`deploy/k3s/instance-lib.sh`) fills them literally, refuses an unknown or a
leftover `@CC_` token and prints nothing, and both installers go through it:
`setup.sh` (`install_unit`, in the `app` phase) and `cc-update.sh`
(`install_changed_unit`, through a temp file, so a refused render leaves the
installed unit alone). The group handed in is the owner's *primary* group, not
the checkout's, because the same value gives the updater's trigger directory
its group (`/run/cc-update`, mode 0770) and a shared checkout group must not be
able to start the root updater. Nothing is asked for these values: the
checkout is where the script lives (no git; the updater runs as root on a
checkout another account owns), the owner and group come from `stat`, the home
from the account database, and the backup directory is `CC_BACKUP_DIR` when
set, else `<owner home>/cc-backups`, all through `instance-lib.sh`. What
cannot be derived is an *answer*: `CC_COMPUTE_SSH`, the compute node's ssh
target in the k3s env file, has no default in any script. `cc_k3s_compute_ssh`
takes it from the environment, else from that checkout's env file, and an unset
key stops the run naming the key before anything changes (`setup.sh` in the
phases that use it, `cc-update.sh` as the first statement of `main` and
`stage_main`). Nodes are found by their `cc-role` label, never by name. The
rule is DL-197, and `tests/test_no_instance_facts.py` is the guard that refuses
the shapes of instance facts in the public tree (a tailnet address, a
`/home/<name>` path, an ssh-target default, a literal node name, an account or
home path in a unit template); `scripts/prepush-scan.sh --tree` checks names
against the operator's private list.

**Why the templates are `.in` files, and why a new token waits a release.** The
update INTO release N is run by release N-1's `cc-update.sh` (systemd runs the
copy on disk; the merge replaces it only for the next run), and that script
installs any changed `deploy/k3s/*.service|*.path|*.timer|*-tmpfiles.conf`
verbatim and skips a plain unit the release deleted. Naming a template
`*.service` would have been installed raw, tokens and all, and broken the API at
the restart. So the release that introduced the templates renamed them to
`.in` and deleted the plain files: its own apply matched no unit and installed
none, `/etc/systemd/system` kept the files it had (which the render reproduces
byte for byte on the layout they were written for), and the update after it
installed rendered units. The same reasoning is why a release that needs a
FIFTH token ships it in the updater one release ahead: the update into it runs
the previous `cc-update.sh`, whose copy of `cc_k3s_render_unit` would refuse the
unknown token. The runbook's manual install (README §6) renders through the
same helper and never copies a template.
A capability a release removes is named in `deploy/k3s/removed-capabilities.txt`
(read from the *target* tag); the busy-check phase, repeated just before the
stop, refuses the apply while a proposal of that capability is undecided
(`PROPOSED`/`AWAITING_HUMAN`) or a session is parked on `task_wait`
(`scripts/removed_capability_check.py`). It decides nothing, and "Update anyway"
does not bypass it; the operator clears the list by the normal verdicts.

Other top-level directories: `scripts/` (pre-push guard, vendored-docs and
model-library fetchers, `render_checklist.py`, the M2
spike and M5 live acceptance, evals runner, `oneoff/`), `skills/` (the shipped
skill packs), `servers/` (MCP servers — arrive only through an approved
`mcp.sync_source`), `evals/`, `fixtures/`, `docs/vendor/` (fetched, never
hand-edited).

## 7. Id index — what M- and D-numbers mean

Code comments cite these; this is where they resolve.

### Milestones (the founding build order)

| Id | Meaning | Lives in |
|---|---|---|
| M0 | Scaffolding: package, schema, contract models, API health check | `central_command/`, `db/schema.sql` |
| M1 | The Proposal/Action contract round-trips cleanly | `contract/`, `tests/test_contract.py` |
| M2 | Durable pause: a deferred proposal survives a full process restart (deferred tool call + persisted message history — not DBOS) | `runtime/durable.py`, `scripts/m2_spike.py` |
| M3 | The Executor: first real write against a reversible target | `gateway/executor.py` |
| M4 | The control-plane API and dashboard | `api/routes.py` |
| M5 | Live end-to-end acceptance (real model, real write; spends money) | `scripts/m5_acceptance.py` |
| M6 | The Work Ledger | `ingest/ledger.py`, `db/schema.sql` |
| M7 | The backpressure dispatcher | `ingest/dispatcher.py` |
| M8 | The event log | `events/log.py` |
| M9 | Run context (`deps`) and the thread-lock/fold gap closed | `runtime/deps.py` |
| M10 | The knowledge-graph write path | `integrations/graphiti_ingest.py` (originally `integrations/graphiti.py`), `tests/test_graph.py` |
| M11 | Coaching without deploys: governed charter versions; skills as rows | `runtime/skills.py`, `db/schema.sql` |
| M12 | The live email feed | `ingest/feed.py` |
| M13 | Backlog sweep: refs-only enrollment, content at claim time | `ingest/ledger.py` |
| M14 | Dismissal review | `tests/test_dismissal.py` |
| M15 | Sessions are never destroyed | `runtime/converse.py`, `db/repo.py` |
| M16 | The capability registry and packs that cannot drift from it | `gateway/capabilities.py`, `tests/test_packs.py` |

### Founding decisions (`DESIGN.md` D1–D22, extended in code to D27)

| Id | Meaning | Status |
|---|---|---|
| D1 | Employment models: EA / standing-guidance / direct-tasked | standing |
| D5 | The coaching loop: charter edits are proposed and gated | standing, built (stage 5a) |
| D7 | Orchestration is a role, not the EA | the role stands and is built; the founding rule that only the operator delegates is reversed by PRD FR-19 (DL-186) — the three founding guards are replaced by the task backstops (an agent-created task may run the orchestrator); `task.create` left the gate (story 4.7): agents create tasks directly with `create_task` (the `task-create` pack), bounded by the backstops; every active agent except the auditor holds the pack (story 4.9, the orchestrator included — its project runs drop it and keep `assign_work` after an approved plan, its chat lane uses `create_task`) |
| D8 | The independent auditor | standing, built |
| D9 | Jira and Confluence stay the systems of record | standing |
| D11 → D11-r1 | No ungoverned private agent memory; revised 2026-08-01 to allow a *gated* per-agent graph partition | revised |
| D12 | Auditor rollout: shadow first, graduate per action class | standing, built |
| D13 | Mail bodies referenced and re-fetched, never stored | **reversed** — converted once and persisted ([decision log](decisions/ingest-integrations.md)) |
| D15–D16 | Dispatcher valves | D15 standing, built; D16's guaranteed backlog trickle was never built (DL-152) and the token-budget valve was removed in v2.75.0 (PRD FR-24; DL-148) |
| D17 | Thread-aware batching and folds | standing, built |
| D18 | Agent-version lifecycle and replay | deferred, not built |
| D19–D21 | Sandboxing / egress allowlists / vault / anomaly detection cut from the MVP | cut — though an agent sandbox was later built as *containment* |
| D22 | Runtime = Pydantic AI + Claude (+ DBOS) | standing; DBOS never adopted (the M2 finding) |
| D23 | Native client unless n8n already solved the integration | standing |
| D24 | The roster is data (`agent` rows; hire/retire are operator actions) | standing |
| D25 | The tool surface and charter capability list are generated from pack grants | standing |
| D26 | `packs.toolset_for()` is the one tool-surface assembly seam | standing (cited once) |
| D27 | The heartbeat scheduler | standing |

D2–D4, D6, D10 and D14 were entries in the founding *open-decisions register*
rather than architecture decisions, which is why no code cites a definition:
D2 the starting agent roster · D3 v1 scope = the walking skeleton (done,
Phase 1) · D4 how proactive the EA is on day one · D6 next-step fidelity ·
D10 heartbeat cadence and EA scope (now schedule rows, D27) · D14 the
document-retrieval vector store choice. D19–D21 were recorded there as
*process isolation + credential split*, *no egress policy* and *reuse the
integration tool's credential isolation*.

### Local namespaces — same numbers, different meanings

| Where you see it | It means | Owner |
|---|---|---|
| "D1"–"D5" in `deploy/single/` and deploy docs | Compose substrate / version pins / update pipeline / Helm / Zarf-not-adopted | [deploy-refactor spec](superpowers/specs/2026-09-03-deploy-refactor-design.md) |
| "Decision 9" in `gateway/wiki_claims.py`, `ingest/wiki_freshness.py`, `schema.sql` | Wiki claims: the wiki forgets deterministically | [sources-catalog spec](superpowers/specs/2026-08-23-sources-catalog-design.md) |
| "Decision 1–6", "Decision 1–5" | Local to the [expert-team-scaling](superpowers/specs/2026-08-22-expert-team-scaling-design.md) and [teaming doctrine](superpowers/specs/2026-07-29-teaming-consultation-doctrine-design.md) specs; not cited elsewhere | those specs |
| "D9 / Story 2.1 / AR-9" in the retired Graphiti image's files (`deploy/pi/graphiti/`, deleted in v2.61.0; the whole `deploy/pi/` tree went in v2.67.0) | A pre-public numbering for the Graphiti LLM-client choice — **not** founding D9 *(origin lost: no surviving document defines that Story/AR scheme)* | — |
| `D-sandbox`, `D-web-read`, `D-confluence`, `D-graph-inspect` | Named, unnumbered decisions; each resolves to the design record of the same topic | [`superpowers/README.md`](superpowers/README.md) |
| "D1–D12" with 2026-09-19/20 dates | The 2026-09 consistency audit's operator decisions; the durable ones are in the [decision log](decisions/README.md) | — |

New work should cite a decision-log id (`DL-nnn`) or a record path, not mint
another D-number.


## 8. Where to read next

| You want | Read |
|---|---|
| To see the system before reading about it: the tiers, a mail's path, the verdicts, who approves, outages, the data model, deployment | [`diagrams/README.md`](diagrams/README.md) |
| Why the product exists, who it is for, what it must do, the glossary | [`PRD.md`](PRD.md) |
| The rules you must not break | [`AGENTS.md`](../AGENTS.md), then the [`.claude/rules/`](../.claude/rules/) file for the area |
| Why a rule exists, and what guards it | [`decisions/README.md`](decisions/README.md) |
| What a design record became | [`superpowers/README.md`](superpowers/README.md) |
| What is unfinished | [`ROADMAP.md`](ROADMAP.md) |
| Queue operations | [`QUEUE.md`](QUEUE.md) |
| What changed, release by release | [`CHANGELOG.md`](../CHANGELOG.md) |
| The founding intent | [`archive/DESIGN.md`](archive/DESIGN.md) |
