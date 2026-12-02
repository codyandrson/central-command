# Repo, release and test policy — decisions

Governs secrets handling, branching, releases, vendored content, schema
hygiene, and how the test suite itself must be written. See
`docs/decisions/README.md` for the entry format and how to add one.

### DL-092 — Secrets live only in .env

- **Status:** active
- **Date:** undated
- **Rule:** [AGENTS.md](../../AGENTS.md) — "Secrets live only in `.env`"
- **Why:** Not recorded beyond the stated policy itself: nothing sensitive
  or personal belongs in tracked files — no real operator identity, no real
  mail/issue content, no deployment facts. The rule covers every gitignored
  env file, not only the root one (`deploy/k3s/.env` and `web/.env` are
  ignored too; PRD FR-47, review ruling PROCESS-004).
- **Enforced:** script: `scripts/prepush-scan.sh` (pre-push hook, confirmed present); it scans the added lines of every commit a push publishes, per commit, for a new branch or tag as well as an existing one (an annotated tag is scanned by its message only; epic small-fixes story 11.19, review ruling PROCESS-030). test: `tests/test_prepush_scan.py::test_new_branch_carrying_a_shape_is_refused`
- **Source:** AGENTS.md Policy

### DL-093 — master is the only branch

- **Status:** active
- **Date:** undated
- **Rule:** [AGENTS.md](../../AGENTS.md) — "`master` is the only branch — no `main`"
- **Why:** Not recorded beyond the stated policy itself: a feature branch is
  a deliberate choice to raise with the operator, not a default.
- **Enforced:** discipline only
- **Source:** AGENTS.md Policy

### DL-094 — A release is three things: a CHANGELOG entry, a VERSION bump, and a tag

- **Status:** active
- **Date:** 2026-08-30
- **Rule:** [AGENTS.md](../../AGENTS.md) — "A release is three things: a CHANGELOG entry, a `VERSION` bump, a tag."
- **Why:** `tests/test_version_file.py` (module docstring) records the
  incident directly: v2.3.0 (2026-08-30) shipped a CHANGELOG entry and a tag
  but no VERSION bump, so every install reported 2.2.0 after a successful
  update and the cockpit re-offered 2.3.0 forever — four full
  stop/merge/restart cycles against an already-updated tree before anyone
  noticed. The updaters read `VERSION`, not git and not the tag.
- **Enforced:** test: `tests/test_version_file.py::test_version_file_matches_the_newest_changelog_release`
- **Source:** code comment `tests/test_version_file.py:1-8`

### DL-095 — Never change LITELLM_SALT_KEY or N8N_ENCRYPTION_KEY

- **Status:** active
- **Date:** undated
- **Rule:** [AGENTS.md](../../AGENTS.md) — "Never change `LITELLM_SALT_KEY` or `N8N_ENCRYPTION_KEY`"
- **Why:** They encrypt the stored LiteLLM virtual keys and the Gmail OAuth
  credential; a restore under a different key leaves the rows present but
  undecryptable.
- **Enforced:** discipline only
- **Source:** AGENTS.md Policy

### DL-096 — Never edit docs/vendor/ or hand-create anything in servers/

- **Status:** active
- **Date:** undated
- **Rule:** [AGENTS.md](../../AGENTS.md) — "Never edit `docs/vendor/`"
- **Why:** Not recorded beyond the stated policy itself: `docs/vendor/`
  refreshes only via `scripts/vendor_docs_fetch.sh`, and `servers/` arrives
  through an approved `mcp.sync_source` proposal (see DL-006). The one
  exception is `servers/echo-demo/`, hand-committed as the worked example
  (review ruling GATE-001, 2026-10-21); nothing else is hand-created there.
- **Enforced:** script: `scripts/vendor_docs_fetch.sh` for vendor docs; `servers/` is populated only via the `mcp.sync_source` executor path (code structure)
- **Source:** AGENTS.md Policy

### DL-097 — A fresh database must reproduce the roster

- **Status:** active
- **Date:** undated
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**A fresh database must reproduce the roster.**"
- **Why:** The founding INSERT seeded `role` until 2026-07-25; that
  satisfied the `role = ''` guard on the first insert and skipped every
  guarded UPDATE, so a freshly created database booted the whole founding
  roster with taskable and consultable false. Older databases never showed
  it (their updates had already run); it surfaced on the 2026-07-26 move to
  a database built from scratch. So a seeded column is judged against a
  brand-new database, not the dev box.
- **Enforced:** sql: `central_command/db/schema.sql:77,81,85,89,93,97,101,104` (`where id = '...' and role = ''` guards, confirmed present); test: `tests/test_coach_agent.py::test_the_coach_is_seeded_in_schema_sql`
- **Source:** code comment `central_command/db/schema.sql` (above the founding-roster INSERT); docstring of `tests/test_coach_agent.py::test_the_coach_is_seeded_in_schema_sql` ("the 2026-07-26 clean-database failure")

### DL-098 — schema.sql is applied on a fresh database and by the updater at release, never at process start

- **Status:** active
- **Date:** undated
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**`schema.sql` is applied on a FRESH database and by the updater at release — never at process start.**"
- **Why:** The updater applies the schema at release, after its database
  backup and rollback checkpoint; an apply at process start would change a
  live database on any restart, rollbacks included, with no rollback point.
  The updater re-runs the whole file on every update, which is why every
  statement must stay additive and idempotent (`add column if not exists`).
  Separately, the test DB re-executes the file on every run, so a new column
  passes the whole suite and then breaks a dev or hand-run database with an
  undefined-column error that reads like a code bug.
- **Enforced:** code structure only — `tests/conftest.py` re-executes `central_command/db/schema.sql` every test run, and the updater applies it (`deploy/k3s/cc-update.sh`, `deploy/single/update.sh`); no guard checks that a new statement is idempotent
- **Source:** `docs/PRD.md` FR-48(c) and (d) (schema applied by the updater, never at process start; backup and rollback point first); `deploy/k3s/cc-update.sh` (`checkpoint`, `db-backup`, then `schema` phases)

### DL-099 — Tests must pin test_model=True when they hit resolve_model()

- **Status:** active
- **Date:** undated
- **Rule:** [.claude/rules/tests.md](../../.claude/rules/tests.md) — "**Tests must pin `test_model=True` if they hit code that calls `resolve_model()` itself**"
- **Why:** With a real key in `.env` the "offline" suite would otherwise call
  the model for real and spend money. Since epic small-fixes story 11.1
  (2026-10-29, review ruling PROCESS-048) the convention is also a guard: the
  session-scoped `no_live_model` fixture refuses an unpinned test's request at
  the spend point, and `CC_LIVE_MODEL_TESTS=1` is the opt-in.
- **Enforced:** test: `tests/test_no_live_model.py::test_a_built_live_models_request_is_refused_and_opens_no_socket`
- **Source:** .claude/rules/tests.md

### DL-100 — Assert on rows your test created, never on global counts

- **Status:** active
- **Date:** undated
- **Rule:** [.claude/rules/tests.md](../../.claude/rules/tests.md) — "**Assert on rows your test created, never on global counts.**"
- **Why:** The dev DB may be shared; `tests/conftest.py` parks foreign
  `UNPROCESSED` rows so queue-order tests are deterministic, but count
  assertions still need scoping to rows the test itself created.
- **Enforced:** code structure only — enforced by `tests/conftest.py` itself, not a separate test
- **Source:** .claude/rules/tests.md

- **DL-101** — One name everywhere: the historical identifiers are gone — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-101)

- **DL-102** — The great scrub: a whole-repo audit is itself a periodic decision — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-102)

### DL-103 — The runtime's use of credentialed integrations clients is read-only

- **Status:** active
- **Date:** 2026-09-20
- **Rule:** (recorded here) `runtime/` may call READ functions on the
  credentialed clients in `central_command/integrations/`, and nothing else.
  Every write method on a credentialed client is reachable only from
  `gateway/executor.py` (or other tier-2 code), after the approval gate.
  `integrations/sandbox_client.py` is exempt — the sandbox holds no
  credentials, so writing into it changes nothing in the world — and
  `integrations/neo4j_writer.py` is banned outright, being the operator's own
  ungated hand on the graph.
- **Why:** The import ban (DL-004) stops `runtime/` reaching `gateway/`, but
  says nothing about the clients the runtime legitimately imports for its
  reads — and every one of those modules exposes its reads and its writes side
  by side. `jira.get_issue` and `jira.transition_issue` are one import apart;
  so are `confluence.get_page`/`trash_page`, `email_facade.get_message`/
  `report_spam` and `litellm.list_models`/`delete_model`. (The graph was
  another such pair until the 2026-10-04 library migration split it:
  `graphiti.search_facts` is now read-only and `add_episode` lives in
  `graphiti_client`, which DL-134 bans from `runtime/`.) A `propose_*` tool
  "simplified" into the write it was drafting would pass the import ban (the module is already
  imported) and never reach the approval gate, leaving the operator clicking
  approve on something that had already happened.
  `docs/ARCHITECTURE.md` once recorded the property as verified by call-site
  enumeration rather than by a guard test; this entry records the decision to
  freeze the enumeration as an allowlist instead, and ARCHITECTURE now cites
  the guard.
- **Enforced:** test: `tests/test_runtime_integration_reads.py::test_runtime_reaches_only_read_functions_on_credentialed_clients`, with test: `tests/test_runtime_integration_reads.py::test_the_raw_litellm_transport_is_only_ever_asked_to_GET`, test: `tests/test_runtime_integration_reads.py::test_runtime_never_imports_a_write_only_integration` and test: `tests/test_runtime_integration_reads.py::test_a_write_function_imported_by_name_is_caught_too` closing the three bypasses
- **Source:** `docs/ARCHITECTURE.md` section 1 (what each tier holds)

### DL-104 — Graphiti's LLM client is upstream's; graphiti-llm is a plain alias and the built-in docstrings are the guidance

- **Status:** active
- **Date:** 2026-09-21
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**The LLM client is graphiti-core's `OpenAIGenericClient`, built by us, and `graphiti-llm` is a PLAIN `openai/<model>` alias.**"
- **Why:** v2.38.4's fix for the unbounded attribute replaced MCP 1.1.0's
  built-in entity-type models with field-less models built from config.yaml's
  one-line descriptions — and the extraction prompt's entity-types block is
  built from docstrings alone, so the per-type guidance vanished. With
  thinking off, the local model answered `{"extracted_entities": []}` for
  short episodes (0/4 with the one-liners vs 4/4 with the built-in
  docstrings, logprobs 2026-09-21). The Responses-client pin was circular (it
  preserved an alias that only existed for the old client); the stock chat
  client with a plain alias was verified through the proxy. Since the
  library migration (2026-10-04) the client class is constructed by
  `integrations/graphiti_client.py` (DL-129) and the docstrings live in
  `integrations/graph_ontology.py` (DL-133); the rule — plain alias, built-in
  docstrings — is unchanged. The image patches and their pinning tests left
  with `deploy/pi/graphiti/` in v2.61.0, one release after the server did;
  the tests below carry the rule forward.
- **Enforced:** test: `tests/test_graph_ontology.py::test_each_docstring_is_byte_identical_to_the_upstream_builtin`, test: `tests/test_single_models_declaration.py::test_k3s_declaration_is_the_role_aliases_only`, test: `tests/test_graphiti_client.py::test_the_client_is_built_explicitly_and_issues_no_ddl` (the stock OpenAIGenericClient), test: `tests/test_single_models_declaration.py` (plain prefix), script: `deploy/single/discover-llm.sh` (structured probe)
- **Source:** CHANGELOG v2.39.0
- **Supersedes:** DL-055

### DL-105 — `setup.sh check` executes nothing, and it is the gate

- **Status:** active
- **Date:** 2026-09-23
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "**`check` EXECUTES nothing, and it is the GATE**"
- **Why:** The operator's air-gapped installs failed halfway through, on values
  nobody could check in advance (a tag the mirror lacked, a model id the
  endpoint did not serve). The asked-for experience was a pre-deployment check
  that prints what it checked and what failed, triage with the agent, re-run
  until green with nothing changed but `.env`, then install. That only works if
  the check is trustworthy about changing nothing — so dryness is a guard test,
  not an intention — and if it actually blocks (KOTS's hard preflight gate);
  a WARN-only run needs an explicit yes, and with no TTY it refuses to decide
  (rustup's fail-closed rule).
- **Enforced:** test: `tests/test_single_check_is_dry.py::test_nothing_check_can_reach_mutates_anything`, `::test_check_reaches_the_phases_it_composes`
- **Source:** CHANGELOG v2.44.0; docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md D5

### DL-106 — The LLM catalog is entered in the LiteLLM UI; `.env` may declare it; register-models.py stays create-only

- **Status:** active
- **Date:** 2026-09-24
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "**The LLM catalog is ENTERED IN THE LiteLLM UI, and `.env` may declare it
  instead**"
- **Why:** The catalog lives in LiteLLM's database, and the operator's practice
  on both profiles is to enter the provider in the proxy's own UI: LiteLLM
  expresses provider nuance — credentials, per-provider parameters, routing,
  fallbacks — that a flat answer file cannot, and one method across both
  profiles beats two that drift. **So the `llm` phase's exit-3 pause is a
  deliberate exception to "a full run does not stop", not a defect**, and a
  blank catalog is a PASS in `check` rather than a USERACTION the gate would
  refuse to pass. Declaring the upstream in `.env` stays as an OPTIONAL
  shortcut, and its real value is that the endpoint can then be probed from the
  HOST before a container exists — which on an air-gapped install is much
  earlier than the UI pause. Create-only survives because the row the
  operator filled in is the one they can see and change; `.env` may fill a
  skeleton, never overrule a decision. The key stays out of every log line and
  out of every comparison — LiteLLM masks it, so comparing it would report
  permanent drift.
- **Enforced:** test: `tests/test_register_models_upstream.py::test_a_row_the_operator_edited_is_never_touched`, `::test_declared_keys_create_real_rows`, `::test_no_keys_creates_placeholder_skeletons`
- **Source:** CHANGELOG v2.44.0; docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md D3

### DL-107 — Every `.env` writer is a row in steps.tsv, and a phase's probe is what "done" means

- **Status:** active
- **Date:** 2026-10-01
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "A new `.env` writer is a ROW, not a line of bash, and a phase's `probe` is what "done" MEANS"
- **Why:** `phase_app` has 14 steps; a mid-function `return 1` at its
  mint-key step silently skipped nine `.env` writes and the cockpit build,
  and nothing recorded that the phase had not finished — `./setup.sh boot`
  was accepted anyway, which is the 2026-10-01 work-site state the design
  record measures (empty `CC_LLM_API_KEY`, eight blank Systems links, a
  green `verify`).
- **Enforced:** test: `tests/test_single_steps_schema.py`; script: `deploy/single/steps.tsv`, `<state>/ledger.tsv`
- **Source:** CHANGELOG v2.55.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-108 — One exit-code rule, FAIL over USERACTION over WARN, everywhere

- **Status:** active
- **Date:** 2026-10-01
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "One exit-code rule, everywhere"
- **Why:** `phase_fetch` could never return 1 — its only FAIL path was
  always followed by a USERACTION, and the exit-code precedence ranked
  USERACTION above FAIL — so a hard failure in the one network phase
  reported as "stopped for your action" instead of "broken." The precedence
  also differed between the phase runner, the `machine` subcommand and
  `update.sh` before this release.
- **Enforced:** script: `deploy/env-lib.sh` (`cc_exit_code`)
- **Source:** CHANGELOG v2.55.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-109 — A deployment carries no local patches; a defect travels back as a report

- **Status:** active
- **Date:** 2026-10-01
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The tree is pristine, or the driver refuses — there is no flag past it"
- **Why:** The operator's rule, 2026-10-01: an install configures through
  `.env` and the environment and never rewrites any part of Central
  Command; a prior work-site session regenerated the npm lock, hand-edited
  `images.txt` and commented out lock pins anyway, each later blamed on
  something else. `update.sh apply` is fast-forward only now — the
  three-way merge of local commits is retired — and `./setup.sh report`
  (`diagnose` is an alias) is the one way a finding travels back to a
  development session instead of being patched on the box.
- **Enforced:** test: `tests/test_single_report_redacts.py`; script: `deploy/single/update.sh`, `deploy/single/setup.sh` (`tree-pristine`)
- **Source:** CHANGELOG v2.55.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-110 — A PreToolUse hook, not a sentence, holds a session to `.env`

- **Status:** active
- **Date:** 2026-10-01
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The hook holds the agent to `.env`, not the prompt"
- **Why:** The skill's "never a script, a Dockerfile, `images.txt`"
  instruction was prose a session could and did ignore. `.claude/settings.json`'s
  `PreToolUse` hooks make the same rule mechanical — active only on a
  deployment tree (one whose state dir already holds `ledger.tsv`) — and
  bypassed deliberately with `CC_DEV_SESSION=1` rather than accidentally.
- **Enforced:** test: `tests/test_install_tree_hook.py`; script: `.claude/hooks/guard-install-tree.sh`
- **Source:** CHANGELOG v2.55.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-111 — A step that printed FAIL is never recorded done, and a phase that began reads `started`

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "A step that printed FAIL is never `done`, and a phase that began reads `started`"
- **Why:** Found while building P2: the v2.55.0 ledger recorded a row `done`
  whenever its probe passed, so a `verify-live` that FAILED with the stack
  still up was written `done` and the next `./setup.sh` skipped the verify
  phase — the ledger reproducing the very class it exists to end ("a phase
  passed green but had not done its job"). And a run killed mid-phase left
  rows that read as never tried. dpkg's `half-configured` is the precedent
  for the second half (design record D11).
- **Enforced:** test: `tests/test_single_driver_ledger.py::test_a_step_that_failed_is_never_recorded_done_even_when_its_probe_holds`, `::test_a_phase_killed_mid_run_leaves_its_rows_started_and_the_next_run_resumes`
- **Source:** CHANGELOG v2.56.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-112 — One run at a time, and the resume command is what clears a stale lock

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "One run at a time, and `./setup.sh` is what clears a stale lock"
- **Why:** The ledger is read-modify-write, so two concurrent runs lose each
  other's rows; Kamal's lock directory is the precedent (design record D11).
  The record first said a stale lock "names the pid and the command that
  releases it". As built it is RECLAIMED by the next run instead, because a
  separate release command contradicts two earlier decisions — the agent's
  contract is three verbs (D10.4) and the recovery is one command (D3) — and
  because a logon-time `./setup.sh` after a power cut would otherwise sit
  behind a lock no process holds. A lock held by a live run is still a hard
  FAIL.
- **Enforced:** test: `tests/test_single_run_lock.py::test_a_live_holder_refuses_and_names_pid_command_and_start`, `::test_a_dead_holder_is_reclaimed_with_the_warning_text`, `::test_the_child_of_the_holder_proceeds_and_does_not_release`
- **Source:** CHANGELOG v2.56.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-113 — The self-check proves the install as the app; it is readiness, never liveness, and its result is cached

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "`verify/selfcheck` is the application proving itself, and it is READINESS, never liveness"
- **Why:** `verify.sh` proves the deployment under the admin key and never
  read the spine key, the default model, the app's base URL or database URL;
  the spine key went missing three times by three mechanisms behind a green
  verify. The self-check asks with the app's own settings and credential and
  `boot` requires it. It gates use and restarts nothing — the Kubernetes
  documentation's warning about conflating readiness with liveness is quoted
  in the module. The operator decided on 2026-10-02 that the API serves a
  CACHED result (a run at start and on request): two checks spend a model
  request each and queue behind running sessions on a single-slot backend.
- **Enforced:** test: `tests/test_single_selfcheck_row.py::test_an_empty_spine_key_cannot_reach_boot`, `::test_boot_and_demo_require_the_selfcheck_row`; test: `tests/test_selfcheck.py`; test: `tests/test_selfcheck_api.py`
- **Source:** CHANGELOG v2.56.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-114 — A report redacts as it collects, from a declared list, and the scan stays as the guard

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The report redacts as it collects, from `redact.tsv`, and the scan stays"
- **Why:** v2.55.0's report scanned its finished output and REFUSED to write
  if a credential value appeared — safe, but one key echoed into a container
  log cost the operator the whole report, exactly when it was needed.
  Replicated's troubleshoot redactors are the precedent (design record D11):
  redact in process from a declared default list. The scan stays because it
  is the one check that does not trust the redactor.
- **Enforced:** test: `tests/test_single_report_redacts.py`; script: `deploy/single/redact.tsv`
- **Source:** CHANGELOG v2.56.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-115 — `boot` supervises three host processes, and a free port is the only proof of `stop`

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "`boot` starts three host processes, `stop` stops three, and the PORT is the proof"
- **Why:** The sandbox runner was a process the operator started by hand and
  nothing restarted; on Linux nothing brought the API or the cockpit back
  after a reboot either. And `stop` reported green twice (2026-09-18,
  2026-09-25) with the servers still listening — traced while building this
  to the detached start itself: `( cd X && nohup cmd & echo $! )` records a
  wrapper shell's pid, so `stop` signalled the shell. One supervisor per
  platform (systemd user units on Linux), the server's own pid, and a port
  with no listener as the proof.
- **Enforced:** test: `tests/test_single_boot_supervision.py::test_boot_writes_three_units_and_starts_them_through_systemd_then_stop_and_boot_again`, `::test_stop_fails_when_a_port_still_answers`, `::test_stop_fails_loudly_when_the_answer_file_cannot_be_loaded`, `::test_lingering_off_is_a_fail_naming_loginctl_enable_linger`
- **Source:** CHANGELOG v2.57.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-116 — The Windows logon entry runs the resume command, in a retry loop

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The Windows logon entry runs `./setup.sh`, in a retry loop — never `boot` alone"
- **Why:** The logon task re-ran `boot` alone, so an install that never
  finished came back from a reboot half-built and silent. The record (D6)
  makes it the resume command. Two things the record did not spell out were
  decided while building: with no terminal a WARN-only `check` stops the run,
  so the wrapper passes `--accept-warnings`; and at logon the podman machine
  may not be up yet, so a failed attempt is retried (ten times, a minute
  apart) rather than left as the day's result.
- **Enforced:** test: `tests/test_single_boot_supervision.py::test_the_retry_script_runs_the_resume_command_until_it_can_stop`, `::test_the_windows_wrapper_is_tiny_and_hands_one_path_to_bash`
- **Source:** CHANGELOG v2.57.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-117 — The updater acquires before it merges, from a staged copy of the new release

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The updater ACQUIRES before it merges, from a staged copy of the new release"
- **Why:** `update.sh apply` merged the new code and THEN ran `fetch`, under a
  comment that said "acquire BEFORE mutating": a mirror lacking one image
  left a merged tree over the old venv and containers, reported as exit 3,
  and a fetch or catalog pause `return 0`ed past `app` and `verify`. The new
  release's own fetch now runs from a sparse worktree before anything moves.
  Found alongside: the cockpit runner rolled back on ANY exit 1, including a
  stop before the merge, which reset the tree to an earlier update's tag.
- **Enforced:** test: `tests/test_single_update_acquire.py::test_a_mirror_missing_one_tag_stops_before_the_merge_with_nothing_changed`, `::test_a_pause_after_the_merge_stops_there_and_app_and_verify_do_not_run`, `::test_update_run_does_not_roll_back_a_stop_before_the_merge`
- **Source:** CHANGELOG v2.57.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-118 — A deployment that predates the ledger is adopted by `./setup.sh`, never failed into a rollback

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "A deployment that predates the ledger is ADOPTED by `./setup.sh`, and an update never fails it into a rollback"
- **Why:** Every deployment in the field was installed before v2.55.0 and has
  an empty ledger. The first ledgered phase an update calls would be refused,
  and the cockpit's runner answers a refusal with a rollback to a tree that
  can never write a ledger — such an install could never update. Adoption is
  the full run: every phase is idempotent, so `./setup.sh` walks the running
  deployment and records it.
- **Enforced:** test: `tests/test_single_update_acquire.py::test_a_pre_ledger_install_is_asked_to_run_setup_once`, `::test_update_run_does_not_roll_back_the_adoption_pause`; test: `tests/test_single_driver_ledger.py::test_an_older_updater_on_a_pre_ledger_install_gets_a_pause_not_a_failure`
- **Source:** CHANGELOG v2.57.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-119 — Importing the bundled skills at install is a create-only step; an update refreshes and reviews them (DL-198)

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "Importing the bundled skills is a step, and it is CREATE-ONLY"
- **Why:** The seven agent skills ship in `skills/` and nothing imported
  them: a fresh install's Skills page was empty by design and the operator
  was expected to know to import seven folders by hand (2026-10-01 work-site
  report). Create-only, like `register-models.py`: the library is the
  operator's and the coach's to edit, so a bundled copy never overwrites a
  skill that exists, and a retired one is never resurrected.
  **Amended 2026-10-31 (DL-198):** this stays the rule for the install step. An update
  now refreshes a doc the operator did not change and asks about one they did, because
  create-only left the library stale whenever a release changed a bundled doc.
  **Amended 2026-11-22 (DL-232):** an update no longer asks first: a doc the operator
  changed is kept and flagged for them after the update.
- **Enforced:** test: `tests/test_single_boot_supervision.py::test_skills_are_create_only_and_a_new_bundled_folder_is_imported`, `::test_a_tree_input_moves_the_fingerprint_only_when_the_tree_moves`
- **Source:** CHANGELOG v2.57.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-120 — An update deploys what it acquired: images carry their inputs' hash, and a container runs the image its ref resolves to

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "A container must be running the image its ref resolves to NOW"
- **Why:** Found while building acquire-before-merge: the local image tags
  are fixed and `fetch` skipped a build whenever the tag existed, so a
  release that changed a Dockerfile never rebuilt; and the updater never ran
  `stack`, while podman-compose 1.6.0 recreates a container only on a config
  hash that holds the image ref, not its ID — so even a rebuilt image would
  not have run. A release was "applied" and verified over the old
  containers. The same pass found the resolver turning a once-failed or
  switched-off image into a permanent "operator pin".
- **Enforced:** test: `tests/test_single_local_image_label.py`; test: `tests/test_single_stack_catch_up.py`; test: `tests/test_single_resolve_carry_forward.py`
- **Source:** CHANGELOG v2.57.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-121 — The operator's procedure is generated from the manifest, and documents link to it

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The operator's procedure is GENERATED, and documents link to it"
- **Why:** The process was defined in code once and described in prose six
  times, one of them wrongly; no operator-facing document was a numbered
  checklist, and fourteen required steps were commands in no sequence at all
  (2026-10-01 investigation). The prose copies drifted again during this very
  record's build — the READMEs still said `fetch` ends in exit 3 and that the
  operator starts the sandbox runner by hand. One data file, one render, and
  a test that fails when they differ.
- **Enforced:** test: `tests/test_single_checklist.py`; test: `tests/test_setup_phase_docs.py`; script: `scripts/render_checklist.py`
- **Source:** CHANGELOG v2.58.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-122 — One file per manifest phase, and one helper that defines "the installer's source"

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "One file per phase, and the tests read the installer through ONE helper"
- **Why:** The driver had grown to 5,900 lines in one file. Sentry's
  self-hosted installer is the precedent (design record D11): a thin
  orchestrator sourcing step files in order. The risk in such a move is not
  the code but the guards — a dozen tests read `setup.sh`'s SOURCE, and one
  that keeps globbing the old file passes while checking nothing — so the
  split shipped with one shared definition of the source and a planted
  violation per guard.
- **Enforced:** test: `tests/test_single_phase_files.py`; script: `tests/installer_source.py`
- **Source:** CHANGELOG v2.58.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-123 — No operator-facing line names a phase to run

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "No operator-facing line names a phase to run"
- **Why:** The skill pins the agent to three verbs and the record promises
  one recovery command, but some twenty FAIL and USERACTION lines still said
  `run: ./setup.sh app` or `./setup.sh diagnose`. An agent follows the line
  it is given: the messages were the last place the old phase-by-phase
  procedure survived.
- **Enforced:** test: `tests/test_single_no_phase_hints.py`
- **Source:** CHANGELOG v2.58.0 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-124 — The self-check's mail row asks what the app does, not what the installer generated

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The mail self-check applies when something in the app READS mail — never on the n8n flag or the façade token"
- **Why:** The first laptop acceptance run stopped here: with n8n off — the
  default — `verify/selfcheck` FAILed `mail` on every install, because the
  check read a set façade token as "configured" and `make-secrets.sh` always
  generates it; `boot` requires the row, so nothing after `verify` was
  reachable. The n8n flag could not be the signal either: the k3s profile
  leaves it at 0 while its façade is in use. What the app does with mail
  (the feed, the heartbeat poll, Exchange) is true on both profiles.
- **Enforced:** test: `tests/test_selfcheck.py`
- **Source:** CHANGELOG v2.58.2 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-125 — A row the phase never reached is pending, a pause is a gate, and every reporter line names a row

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "A row the phase never reached is `pending`, and a pause is `gate`"
- **Why:** The laptop run's ledger said two things at once: after `FAIL
  mint-key` some later rows read `done` and some `failed` with no reason, and
  after the llm pause the gate row read `done` and the status `gate` appeared
  nowhere — the probes were judging rows the phase had never reached, and the
  pause was printed under a name that was no row. The operator reviews an
  install from the ledger alone (D9), so the ledger has to say what happened.
- **Enforced:** test: `tests/test_single_driver_ledger.py::test_a_failed_mint_key_leaves_every_later_app_row_pending`, `::test_the_llm_catalog_pause_is_a_gate_and_the_rows_after_it_are_pending`; test: `tests/test_single_reporter_rows.py`
- **Source:** CHANGELOG v2.58.2 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-126 — The import unpacks with the install's own Python, never `unzip`

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The import unpacks with Python, never `unzip`"
- **Why:** Git for Windows' UnZip 6.00 does not let `*` cross `/`: the
  `docs/vendor/*` skip excluded 3 of 49,809 entries, the vendor tree was
  unpacked anyway, and its four symlink members failed the import of every
  release zip on Windows, GitHub's own included. No update could be applied
  on the platform the work site runs. A tool whose wildcard semantics differ
  by build is not one a deterministic import can stand on.
- **Enforced:** test: `tests/test_single_release_zip.py`; test: `tests/test_update_runner.py::test_the_skip_covers_a_nested_vendor_tree_and_its_symlinks_with_no_unzip`
- **Source:** CHANGELOG v2.58.2 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-127 — The driver's hot paths start no program

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/deploy-single.md](../../.claude/rules/deploy-single.md) — "The driver's hot paths start no program"
- **Why:** Measured on the laptop: ~21 s before any `./setup.sh` command
  printed a line, ~60 s for the plan, 64 minutes for a suite that takes ten
  on Linux. The cause was process creation — a thousand forks of `cut`,
  `sha256sum` and `date` per invocation, each 10–50 ms under MSYS. The logon
  entry runs the resume command at every boot, so that cost was paid before
  the API came back. 424 → 20 execs for `stop`, 571 → 26 for the plan, with
  every fingerprint value unchanged.
- **Enforced:** test: `tests/test_single_driver_forks.py`
- **Source:** CHANGELOG v2.58.2 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-128 — A test that drives the real installer has its own ceiling and cannot end the session

- **Status:** active
- **Date:** 2026-10-02
- **Rule:** [.claude/rules/tests.md](../../.claude/rules/tests.md) — "A test that runs the real installer is marked `@drives_installer` and calls `run_driver`"
- **Why:** On Windows pytest-timeout has only the thread method, which ends
  the whole session with no summary when ONE test passes the ceiling. The
  `test` phase is the on-site gate, and on the laptop it died at 79 % on a
  `setup.sh`-driving test — a gate that cannot finish is not a gate.
- **Enforced:** script: `tests/installer_source.py`; script: `tests/conftest.py`
- **Source:** CHANGELOG v2.58.2 / `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`

### DL-129 — graphiti-core runs in the application process; its client is built explicitly and imported lazily

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**graphiti-core is imported lazily, and only by the two `integrations/` modules that need it: `graphiti_client.py` and the read module `graphiti.py`.**"
- **Why:** The stock Graphiti MCP server acknowledged an episode before it was
  extracted and logged-and-dropped failures after the acknowledgement, offered
  no curation, and shipped as a locally built image per architecture; the
  library's `add_episode` is awaitable, raises, and returns what it wrote.
  Three constraints follow and are why the client is one module: a client left
  as `None` makes `Graphiti.__init__` quietly build an OpenAI client that wants
  an OpenAI key, so every client is passed in and a missing setting fails by
  name; importing the package reads `SEMAPHORE_LIMIT` and arms telemetry, so
  the environment is set before the first import and nothing loaded at
  application start may import it; and no `OPENAI_*` variable is ever exported
  into the process, so base URL and key are constructor arguments.
- **Enforced:** test: `tests/test_graphiti_client.py::test_missing_configuration_is_refused_by_name`, test: `tests/test_graphiti_client.py::test_the_client_is_built_explicitly_and_issues_no_ddl`, test: `tests/test_governance.py::test_importing_the_app_does_not_import_graphiti_core`, and test: `tests/test_graphiti_client.py::test_the_pyproject_pin_is_the_patches_version` (the exact pin)
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D1, D2); code comment `central_command/integrations/graphiti_client.py`

### DL-130 — Graph ingestion is a durable queue in Postgres, strictly ordered per group, with no global cap

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "An episode that is not in the graph yet is a `graph_ingest_job` row, not an absence to infer"
- **Why:** The MCP server's queue lived in memory, exposed no depth and no
  completion signal, and lost a restart's worth of episodes; the verification
  sweep's absence deadline, queue-depth estimate and one-shot re-submission
  existed only to infer from outside what the server never reported. The
  `graph_ingest_job` table puts "afterwards" on the record: jobs in one group
  run strictly in order (upstream requires sequential adds per group, and the
  database refuses a second RUNNING job in a group), different groups run side
  by side, and a crash is recovered by the `proposal=<id>` marker on the
  Episodic node (an episode is written whole in one transaction, so the marker
  proves it landed). There is deliberately NO global concurrency cap and no
  setting for one: an extraction already issues several model calls at once,
  the model backend queues what it cannot serve, and a limit belongs to the
  model it protects, not to this queue. A transient failure re-queues with
  backoff and a permanent one fails the job and parks its Verify row — nothing
  is acknowledged and then dropped, and nothing is re-submitted.
- **Enforced:** test: `tests/test_graph_ingest.py::test_one_group_runs_in_order_and_groups_run_side_by_side`, test: `tests/test_graph_ingest.py::test_the_database_refuses_two_running_jobs_in_one_group`, test: `tests/test_graph_ingest.py::test_a_transient_failure_requeues_with_backoff`, test: `tests/test_graph_ingest.py::test_a_permanent_failure_fails_the_job_and_parks_its_row` and test: `tests/test_graph_ingest.py::test_recovery_marks_a_landed_orphan_done` and test: `tests/test_graph_ingest_no_cap.py::test_the_only_ingest_setting_is_the_on_off_switch` (no setting for a cap; the side-by-side test above proves one job per group is claimed in one tick)
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D5); code comment `central_command/integrations/graphiti_ingest.py`

### DL-131 — Graphiti.search() is never called; every search copies its recipe

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**Never call `Graphiti.search()`**"
- **Why:** `Graphiti.search()` assigns `limit` on a module-level recipe object
  that `add_episode` also reads for its dedupe and invalidation candidates, so
  one search call changes extraction for the life of the process. Every search
  therefore goes through `search_()` with a deep copy of the recipe and the
  limit set on the copy, which also fixes the retired server's own bug (it
  sliced a ten-result recipe, so asking for 25 facts returned ten).
- **Enforced:** test: `tests/test_graphiti_search_never_called.py::test_no_graphiti_search_call_anywhere_in_the_package` (a source walk: no `.search(` on the Graphiti client in `central_command/`) and test: `tests/test_graphiti_client.py::test_search_uses_a_deep_copy_with_the_requested_limit` (the module-level recipes are untouched and the requested limit is honoured)
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D2, D6); code comment `central_command/integrations/graphiti.py`

### DL-132 — The two graphiti-core fixes are patch files applied to the installed package, and the worker refuses to extract without them

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "We carry upstream #1729 (invalidation scope) and #1666 (reasoning-first dedupe) as patch files in `deploy/graphiti-patches/`"
- **Why:** The invalidation scope (#1729) and the reasoning-first dedupe
  schema (#1666) are upstream bugs we hit and submitted, both still open. A
  fork was rejected because an air-gapped site cannot be assumed to reach it.
  The applier is stdlib-only (`patch` is not on every substrate), exact-context
  with no fuzz (the version is pinned, so a mismatch is a finding),
  idempotent, all-or-nothing, and writes through a temp file and `os.replace`
  because `uv` hardlinks installed files from its cache and an in-place write
  would patch the cache and every environment sharing it. A hand step can be
  forgotten, so the running system checks too: the ingest worker starts no
  extraction while the patch sentinels are absent from the installed package
  (jobs stay QUEUED; reads are unaffected) and the self-check's `graph-patches`
  row says why.
- **Enforced:** test: `tests/test_graphiti_patches.py::test_each_real_patch_applies_cleanly_or_is_already_applied_to_a_copy`, test: `tests/test_graphiti_patches.py::test_a_mismatch_fails_loudly_and_writes_nothing_anywhere`, test: `tests/test_graphiti_patches.py::test_write_is_atomic_hardlink_safe_and_keeps_the_mode`, test: `tests/test_graph_ingest.py::test_without_the_carried_patches_nothing_is_extracted`, and test: `tests/test_graphiti_server_boundary.py::test_the_patch_step_follows_every_install_and_tolerates_an_old_tree`; script: `scripts/apply_graphiti_patches.py`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D7); code comment `central_command/integrations/graphiti_patches.py`
- **Supersedes:** (the mechanism of DL-056 only — DL-056 stays active; its patches no longer ride in an image)

### DL-133 — The ontology is ten models whose docstrings are pinned by hash; only Person carries fields, all Optional

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**The docstrings are the guidance**"
- **Why:** A required string attribute on an entity type is rewritten longer on
  every episode (the hub Person reached 4378 characters and generations of
  41-52k into the output cap), and the extraction prompt's type block is built
  from `__doc__` alone — replacing the docstrings with one-line descriptions
  made the local model extract nothing from short episodes (0/4 vs 4/4,
  2026-09-21). `integrations/graph_ontology.py` therefore defines the ten
  models with no fields and the stock built-ins' docstrings verbatim, assigned
  as explicit strings (so the bytes do not depend on the interpreter's
  docstring handling) and pinned by SHA-256. The same alias serves a second
  workload, so a change to one is a change to what the model is told:
  measure against both.
  **Amended 2026-11-18:** `Person` carries three fields — `birth_date` and
  `phone` (both `max_length`) and `aliases` (a list) — all Optional with
  default None, measured on the live extraction model (9 of 9) with the
  docstrings unchanged. The failure above was a REQUIRED attribute, which
  graphiti's 250-character cap exempts; an Optional one over the cap is
  dropped, so it cannot grow across episodes. Every other type stays
  field-less, and no type may carry a required field.
- **Enforced:** test: `tests/test_graph_ontology.py::test_each_docstring_is_byte_identical_to_the_upstream_builtin`, test: `tests/test_graph_ontology.py::test_only_person_has_fields_and_they_are_the_measured_three`, test: `tests/test_graph_ontology.py::test_no_type_has_a_required_field` and test: `tests/test_graph_ontology.py::test_the_writer_allowlist_names_the_same_types`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D4); code comment `central_command/integrations/graph_ontology.py`

### DL-134 — runtime/ may import the graph's reads and none of its write modules

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** [AGENTS.md](../../AGENTS.md) — "`runtime/` may import `integrations/graphiti` (reads) and nothing that writes"
- **Why:** With graphiti-core in the application process, agents' graph reads
  run over bolt, so the older statement "the runtime tier holds no bolt" is
  retired and replaced by the rule that is actually enforced: the runtime tier
  holds no WRITE path. `graphiti_client` builds an object that carries
  `add_episode` and `remove_episode`, `graphiti_ingest` is the queue's worker,
  and `neo4j_writer` is the operator's ungated curation hand — none may be
  imported from `runtime/`. The read module reaches its client only through a
  function-local import and calls no write method, which keeps the ban
  checkable: importing it loads no write path.
- **Enforced:** test: `tests/test_governance.py::test_the_graph_write_modules_are_banned_in_every_import_spelling`, test: `tests/test_governance.py::test_runtime_never_imports_the_gateway_tier`, test: `tests/test_governance.py::test_the_graph_read_module_reaches_its_client_only_lazily` and test: `tests/test_runtime_integration_reads.py::test_runtime_never_imports_a_write_only_integration`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D6); code comment `central_command/integrations/neo4j_reader.py`
- **Supersedes:** (refines DL-103's list of banned modules; DL-103 stays active)

### DL-135 — Deleting an episode is upstream's pinned rule, in one transaction of ours, through the group's queue

- **Status:** active
- **Date:** 2026-10-05
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**Deleting an episode is upstream's rule, in ONE transaction of ours, through the group's queue, against the set the operator approved**"
- **Why:** `Graphiti.remove_episode` runs three separate auto-commit deletes
  (facts, then entities in `CALL … IN TRANSACTIONS` batches, then the
  episode), so a crash between them leaves half a deletion whose re-run reads
  a different set; for a destructive operation atomicity is worth more than
  reusing upstream's code, and the hash pin on the installed source keeps the
  hand-written rule honest across upgrades. Running it as a `remove_episode`
  job on the episode's group queue means it can never race an extraction in
  that group, and a re-run of a committed deletion finishes DONE and repeats
  only the idempotent provenance cleanup (which upstream omits).
- **Enforced:** test: `tests/test_graph_delete_episode.py::test_our_deletion_rule_is_pinned_to_the_installed_remove_episode`, test: `tests/test_graph_delete_episode.py::test_the_deletion_removes_the_set_and_cleans_provenance`, test: `tests/test_graph_delete_episode.py::test_a_deletion_waits_behind_an_extraction_in_its_group` and test: `tests/test_graph_delete_episode.py::test_recovery_reruns_a_running_deletion_without_a_marker_lookup`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D9); CHANGELOG v2.61.0

### DL-136 — A deletion's preview is captured at propose time and compared, never executed from

- **Status:** active
- **Date:** 2026-10-05
- **Rule:** (recorded here) A `graph.delete_episode` proposal carries the
  preview of what it deletes, captured by `propose_delete_episode`; the
  Executor recomputes the preview and refuses (ExecutorError) when the set of
  episode, fact and entity uuids differs, refuses a proposal that carries no
  preview, and the deleting transaction compares a third time. The cockpit's
  direct path confirms the preview's digest and gets a 409 when it is stale.
- **Why:** The operator approves the LIST of what goes, not the agent's
  description of it, and the world can change between propose and approve —
  a world-state check, so it is Executor-only (the shape stays in
  `contract.ARG_SPECS`, DL-010). Executing from the embedded copy would let a
  graph that moved delete something nobody saw; deleting a smaller set
  silently would mis-report what the approval did.
- **Enforced:** test: `tests/test_graph_delete_episode.py::test_the_executor_refuses_when_the_set_changed`, test: `tests/test_graph_delete_episode.py::test_the_executor_refuses_a_proposal_that_carries_no_preview`, test: `tests/test_graph_delete_episode.py::test_a_changed_set_is_refused_and_nothing_is_deleted` and test: `tests/test_graph_delete_episode.py::test_a_stale_digest_is_refused_before_anything_is_queued`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D9); CHANGELOG v2.61.0

### DL-137 — Hand-made writes have the installed bulk path's shape, guarded against the package

- **Status:** active
- **Date:** 2026-10-05
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**The bulk path's shape is canonical; a model's `save()` writes a different one.**"
- **Why:** Every extracted object in the graph has the bulk shape, and our
  curation Cypher has no upstream equivalent to lean on for update, merge or
  move; deriving upstream's property sets from the installed package at test
  time makes an upgrade that adds, renames or drops a property a failing test
  instead of a second shape in the graph. The same release stopped writing
  the `embedding_model`/`embedding_dimensions` stamp, which upstream's readers
  surfaced as an attribute in agents' fact results.
- **Enforced:** test: `tests/test_graph_write_shape.py::test_hand_made_writes_have_the_installed_bulk_shape`, test: `tests/test_graph_write_shape.py::test_vectors_are_stored_with_the_bulk_paths_procedures`, test: `tests/test_graph_write_shape.py::test_reads_take_the_relationship_as_truth` and test: `tests/test_graph_search_filters.py::test_fact_attributes_no_longer_carry_the_embedding_stamps`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D8); CHANGELOG v2.61.0

### DL-138 — A date filter carries at most one parameter-bearing OR group per field

- **Status:** active
- **Date:** 2026-10-05
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**A Graphiti date filter takes at most ONE parameter-carrying OR group per field.**"
- **Why:** graphiti-core names a date filter's query parameter by its
  position inside its AND group only, so a second OR group with a compared
  date overwrites the first group's value and the search silently filters on
  the wrong instant. The parameterless `IS NULL` alternative is the only other
  group allowed, because an open validity bound is how a still-current fact
  is stored.
- **Enforced:** test: `tests/test_graph_search_filters.py::test_a_date_field_never_has_two_parameter_carrying_or_groups` and test: `tests/test_graph_search_filters.py::test_two_parameter_groups_would_collide_which_is_why_we_never_build_them`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D6); CHANGELOG v2.61.0

### DL-139 — Graph search reranks through one optional alias, the best kind the environment has, and the installers probe which

- **Status:** active
- **Date:** 2026-10-05
- **Rule:** [.claude/rules/models.md](../../.claude/rules/models.md) — "**Graph search's reranker is ONE optional alias with three tiers, best
  first — and a chat reranker needs logprobs and a NON-thinking alias; the
  probe is the judge**"
- **Why:** The post-cutover benchmark (2026-10-05, synthetic corpus, 72
  questions at 8 results) measured top-1 37.5% with no reranker, 66.7% with a
  chat model as reranker and 75.0% with a dedicated one — and found that the
  single-node profile had no reranking at all: it required, registered and
  probed a `gpt-4.1-nano` alias for a client search never called. The operator
  decided every deployment gets the best reranking its environment provides
  through one alias. A thinking model answers the one-token question with a
  reasoning token, which is why the alias must have thinking off and why the
  kind is decided by a probe rather than declared.
- **Enforced:** test: `tests/test_graphiti_client.py::test_search_uses_a_deep_copy_with_the_requested_limit`, test: `tests/test_graph_rerank.py::test_the_chat_question_is_upstreams_verbatim`, test: `tests/test_graph_rerank.py::test_the_kind_follows_the_setting_and_empty_means_rerank`, test: `tests/test_graph_rerank.py::test_a_reasoning_token_is_an_error_naming_the_causes_never_a_neutral_score` and test: `tests/test_single_rerank_probe.py::test_a_mapped_alias_is_probed_rerank_first_and_the_kind_written`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D3, rewritten); CHANGELOG v2.62.0

### DL-140 — A reranker that fails raises; there is no fallback order and no time budget

- **Status:** active
- **Date:** 2026-10-05
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**A reranker that fails RAISES out of `search_()`; nothing is skipped and
  nothing waits on a budget**"
- **Why:** The operator's rule (2026-10-05): routing and retries belong to
  LiteLLM and the existing retry seams, and anything that fails should try
  again or throw an error rather than be silently abandoned. The release-1
  `RerankClient` returned the input order with placeholder scores on any
  error, so a reranker outage degraded ordering with nothing on record;
  raising lets the one failure taxonomy decide what the read path retries and
  puts the error in front of the agent and on the Systems row.
- **Enforced:** test: `tests/test_graph_rerank.py::test_an_http_failure_raises_and_is_classified_by_its_status`, test: `tests/test_graph_rerank.py::test_a_malformed_rerank_answer_is_a_semantic_error_not_placeholder_scores`, test: `tests/test_graph_rerank.py::test_a_transient_reranker_failure_is_retried_once_then_reported`, test: `tests/test_graph_rerank.py::test_no_reranker_refuses_to_be_called` and test: `tests/test_graphiti_client.py::test_rerank_raises_instead_of_falling_back_to_input_order`
- **Source:** `docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md` (D3, rewritten); CHANGELOG v2.62.0

### DL-141 — The deterministic model is test-only and the dry-run executor mode is removed

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**The test model is test-only, and there is no executor mode.** The deterministic model is `settings.test_model`, set only in-process by the test suite"
- **Why:** A dry-run executor that logs a write instead of performing it is a
  silent-success trap: the proposal reads EXECUTED and nothing happened.
  The deterministic stand-in model was only ever meant for plumbing tests,
  and a deployment that boots on it answers without judgment (the reason
  DL-021 kept the two switches separate). Rejected alternative recorded in
  the PRD addendum §B (dry-run executor mode).
- **Enforced:** test: `tests/test_run_modes.py`, `tests/test_test_model.py`, `tests/test_no_live_world.py`, `tests/test_install_starts_live.py`, `tests/test_simulated_history.py`, `tests/test_run_modes_e2e.py`
- **Source:** docs/PRD.md FR-42; PRD addendum §B and §E (GATE-125..128); DL-021

### DL-142 — The read-version stale bounce at propose time is retired; world-state checks at execution replace it

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) A proposal is not bounced at propose time for a stale read-version.
  World-state checks happen at execution, and a world that changed between
  propose and approve produces the world-moved redraft (PRD FR-9; built,
  DL-190).
- **Why:** The design contract's rule 4 had a proposal carry the version of what it
  read, to be compared at propose time. In practice the field was written
  "unknown" and nothing read it, while the checks that matter (the ticket is
  still in the state the draft assumed) can only run at execution because
  the world can change between propose and approve. Review ruling GATE-006
  retired the bounce. Built: the field is gone from every drafting
  instruction (the tool docstrings, the charter-update and reflection prompts;
  commit 3a7d8150), stored rows keep it and still load, and the cockpit's
  display fallback stays. The world-moved redraft (INGEST-045; DL-190) is the
  mechanism that replaces it. This is also why `contract.ARG_SPECS` checks
  SHAPE only (AGENTS.md).
- **Enforced:** test: `tests/test_read_version_retired.py`
- **Source:** docs/PRD.md FR-5, FR-9; PRD addendum §B (GATE-006, INGEST-045); docs/archive/DESIGN.md §2 contract rule 4

### DL-143 — A policy registry as a governed table was never built

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) There is no policy registry table. Advisory flags and charter text
  carry what a registry would; the concrete form of the idea is the scoped
  gate override on a grant (PRD FR-4).
- **Why:** The founding design imagined policy as governed data. It was never built
  because advisory flags and charter text sufficed in practice, and a table
  nothing consults would be exactly the unverified claim AGENTS.md warns
  against. Review ruling GATE-010 retired the claim and put the real need,
  per-grant overrides with an operator-authored scope, into the
  requirements as FR-4 (PRD §6.1 item 3; built, DL-187).
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/PRD.md FR-4; PRD addendum §B (GATE-010)
- **Note (2026-10-26):** The default gate is a registry column (`Capability.default_gate`), the override a per-grant row; there is still no policy-registry table. See DL-187.

### DL-144 — Not every write produces a proposal: an ungated write stamps an override instead of auto-approving as system

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) An ungated write (the two deliberate exceptions
  of DL-003) creates no proposal. A write an operator-authored override
  decides is a proposal decided by the gateway and stamped with the override
  (DL-187). The design where every write produces a proposal and ungated ones
  auto-approve as "system" is rejected.
- **Why:** "Every write produces a proposal; ungated classes auto-approve as
  system" would give a gate-shaped record to writes that no gate decided,
  and it conflicts with DL-003 (ungated by design, no agent judgment in the
  path) and with the overrides requirement (FR-4), whose record is the
  stamp, not a fake approval. Review ruling GATE-060 retired the idea.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/PRD.md FR-2, FR-4; PRD addendum §B (GATE-060); DL-003
- **Note (2026-10-26):** "Creates no proposal" holds for the exemption list; an override-decided write is a proposal (PRD FR-2), and this entry's rejection of auto-approving as `system` stands. See DL-187.

### DL-145 — Event-subscription agent wakes and agent.request/response events were never built

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) Agents wake from three sources only: the heartbeat scheduler, the
  ledger dispatcher and direct tasking. There is no event-subscription wake
  and no agent.request/agent.response event; collaboration is consults (the
  asker parked awaiting agents) and tasks.
- **Why:** The founding eventing design had agents subscribing to log events.
  It was never built, and the three real wake sources are each traceable to
  a row or an operator click, which keeps "why did this agent run" an
  answerable question. Review rulings RUNTIME-003/004 confirmed the
  three-source doctrine.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/PRD.md FR-13, FR-19, FR-24, FR-41; docs/ARCHITECTURE.md section 3 (Wake sources); PRD addendum §A and §B (RUNTIME-003/004)

### DL-146 — DBOS was never adopted; durability is the deferred-tool pattern plus the persisted message history

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) Durable pause and resume is pydantic-ai's deferred tool call plus the
  project's own persisted message history. DBOS (named in the founding
  runtime decision D22) was never adopted and is not a dependency.
- **Why:** D22 chose Pydantic AI 2.0 with DBOS for durable execution (a library
  over Postgres, no separate cluster, as against Temporal). The build found
  the deferred-tool primitive and the Postgres spine already gave the
  durability the design needed, so the extra layer never arrived. Review
  rulings RUNTIME-013/014 recorded the divergence; see DL-161 for the
  founding runtime comparison this narrows.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/PRD.md FR-17; docs/ARCHITECTURE.md section 7 (D22) and `runtime/durable.py`; PRD addendum §A and §B (RUNTIME-013/014)

### DL-147 — Classifier-driven model routing and the LiteLLM adaptive router are rejected; routing is the operator's, inside LiteLLM

- **Status:** active
- **Date:** 2026-07-26
- **Rule:** (recorded here) No routing logic (quality router, complexity classifier, Auto Router)
  is built into Central Command. Per-agent pinning (`CC_MODEL_<AGENT_ID>`)
  is the primary routing lever. The withdrawn quality-router design's
  `keywords` override was never built.
- **Why:** Measured, not assumed. On 283 real emails the complexity classifier sent
  75% to COMPLEX and its correlation with difficulty was inverted (dismissed
  mail 79% COMPLEX, acted-on mail 7%), so tier assignment cannot come from
  it. The adaptive bandit's only positive signal is a regex over human
  thanks, so agent runs decay every model, and in the deployed LiteLLM
  version the adaptive router is config-file-only (DB-created routers are
  absent from state and return HTTP 400). The default alias is a deployment
  row rather than a `model_group_alias`, so an Auto Router can later replace
  it with one API call if the operator chooses. Review rulings MODELS-013/015
  confirmed the rejection.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/superpowers/specs/2026-07-26-adaptive-routing-that-learns-design.md; docs/archive/superpowers/specs/2026-07-26-quality-router-migration-design.md; docs/superpowers/specs/2026-07-27-default-alias-seam-design.md; PRD addendum §B (MODELS-013/015)

### DL-148 — The dispatch token-budget valve and the enterprise LiteLLM features are not adopted

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) Dispatch carries no token-budget valve (removed in v2.75.0;
  `CC_DISPATCH_TOKEN_BUDGET` is a retired key that warns once at start),
  and no enterprise-licensed LiteLLM feature is used.
- **Why:** The valve was judged unnecessary (review ruling MODELS-018) and was
  removed with epic small-fixes story 11.5, in v2.75.0. The enterprise features are unlicensed here and, checked
  against LiteLLM's current documentation, give one operator nothing the
  open features do not (MODELS-024).
- **Enforced:** test: `tests/test_token_budget_retired.py::test_no_token_budget_setting_remains_under_central_command` (the valve half; the enterprise-features half is a design position with nothing to enforce)
- **Source:** PRD addendum §B and §E (MODELS-018, MODELS-024)

### DL-149 — Embedding changes: per-vector stamps, a keyword-only freeze, a Postgres embedder record, a heartbeat re-embed, an in-place rewrite visible to live search and a second graph are rejected

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) The embedding model changes only through the FR-33
  migration (PRD §6.1 item 6; built as `python -m
  central_command.graph_reembed`, DL-202), and an
  embedding never falls back to a model with different weights. Rejected,
  each with its reason: per-vector embedding stamps; a keyword-only read
  mode during a freeze; an embedder record in Postgres; re-embedding as a
  heartbeat action; an in-place vector rewrite that live search can see; a
  second graph built and cut over.
- **Why:** From the embedding-model-change research (PRD addendum §B). Stamps
  leaked into agent results and extraction never wrote them, so they were a
  claim, not a measurement. A keyword-only mode is a fail-soft fallback,
  which a standing ruling forbids (see DL-140). The embedder record belongs
  with the graph, because separate stores restore separately and a graph
  restore would contradict a Postgres record. A heartbeat re-embed is a
  one-shot that needs its own state. An in-place rewrite
  leaves mixed vectors visible to live search for the whole run, which is what
  was rejected: the module rewrites in place only under a closed gate (DL-202),
  where nothing can read a mixed state. A second graph doubles storage for one
  operator. The local-serving record adds that
  vectors from different weights are incompatible, so a failed embedding
  write fails and retries; a second embedding host is legitimate only if it
  passes the same-weights checklist (model and revision, pooling, L2
  normalisation, output dimensions, instruction prefix, precision); the
  re-embed is the operator-run module `central_command.graph_reembed`, redone
  whole after a kill rather than resumed by stamps, and the graph write path
  accepting a workstation dependency was the operator's explicit availability
  trade.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce (the mechanism that replaced the script is pinned under DL-202)
- **Source:** docs/superpowers/specs/2026-07-26-local-serving-and-embedding-migration-design.md; docs/PRD.md FR-33, FR-34; PRD addendum §B (embedding rows)

### DL-150 — Provisional write-now-veto-later memory and Letta-style agent self-editing are rejected

- **Status:** active
- **Date:** 2026-08-01
- **Rule:** (recorded here) Every write to any memory scope is a gated `graph.add_episode`
  proposal. Rejected: provisional or expiry-based memory ("write now, veto
  within N days") and agent self-editing of memory outside the gate.
- **Why:** Revised D11 (D11-r1): agents get a private graph partition, but a lesson
  the operator never saw would shape later behaviour unreviewed, which is
  the failure the gate exists to prevent. Provisional writes would put
  unreviewed content in the memory every agent reads, and self-editing
  outside the gate removes the review altogether. The target scope is a
  visible field on each episode proposal and the Executor writes the
  operator-approved scope, never the agent's own arguments; session-close
  reflection yields at most one coaching self-nomination per closed session,
  as a signal, never a charter edit.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-08-01-self-directed-learning-design.md; PRD addendum §B (GRAPH-028/029)

- **DL-151** — Graphiti communities, sagas, triplet writes and bulk ingest are not adopted; no fork of graphiti-core — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-151)

### DL-152 — The D16 guaranteed backlog trickle was never built; bulk dismissal drains a backlog by pattern

- **Status:** active
- **Date:** 2026-10-19
- **Rule:** (recorded here) No guaranteed-trickle mechanism exists for a large backlog. A backlog
  is drained by bulk dismissal over a pinned set resolved at propose time.
- **Why:** The founding D16 trickle was never built. Bulk dismissal does the job
  with a human decision in the path: a pinned set resolved to ids at propose
  or claim time, never a standing rule, with a preview-then-execute step that
  refuses if the set drifted. Review ruling INGEST-003.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-08-17-bulk-dismissal-design.md; PRD addendum §B (INGEST-003)

### DL-153 — The surveyed Exchange feature set and a provider abstraction are cut; Exchange is a native client at the seam

- **Status:** active
- **Date:** 2026-09-25
- **Rule:** (recorded here) The mail and calendar façades route to Exchange when configured, else
  to n8n, with signatures and callers unchanged. Not adopted: a provider
  interface class, autodiscover, Kerberos/SSPI, attachments, classification
  filtering before real fixtures exist. New gated writes `mail.send` and
  `mail.move` pin recipients and body at propose time.
- **Why:** The surveyed feature list was a wishlist never revised; the design cut
  the native client to the seam. The client uses `exchangelib` (synchronous,
  run through `asyncio.to_thread`, a core dependency) rather than hand-rolled
  SOAP, one query language per provider is translated at the seam, and
  `mail.unsubscribe` is withheld on Exchange until its DKIM verdict can be
  verified (and send and move on Gmail) using provider membership, the Jira
  flavour mechanism generalised. Data Center epic structure, rate limiting
  and `X-Atlassian-Token` stay out of scope until a probe reports.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-09-25-exchange-native-client-design.md; docs/superpowers/specs/2026-09-23-jira-data-center-flavor-design.md; PRD addendum §B (INGEST-006..030)
- **Note (2026-11-23):** Amended by DL-235: `exchangelib` is no longer a core
  dependency but the `exchange` extra, installed where the root `.env`
  configures Exchange; the API refuses to start, naming the extra, when
  Exchange is configured and the package is missing.

### DL-154 — Ready-made installers and air-gap tools are not adopted; the per-step ledger and one answer file won

- **Status:** active
- **Date:** 2026-09-23
- **Rule:** (recorded here) The installer is a deterministic driver over a per-step ledger
  (`steps.tsv`) and one answer file. Not adopted: Zarf, Hauler, KOTS, goss,
  Replicated troubleshoot, Ansible, bats, regctl/crane/skopeo, gum/whiptail,
  bundles, a TUI or a Python installer.
- **Why:** None has an installer precedent for this shape, and each needs an
  interpreter, a Windows support level or a vendor/customer split the target
  site does not guarantee: Zarf and Hauler are k8s-only transport tools
  solving a problem the site lacks, and KOTS's embedded-database appliance
  conflicts with Postgres and Neo4j. The agent-conducted loop and per-step
  ledger are kept despite having no precedent (2026-09-23 design record,
  D8). Digest pinning is a preference, not a requirement, and a tag
  substituted from an enterprise mirror is trusted.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md; docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md; PRD addendum §B (DEPLOY-SINGLE-029)

### DL-155 — Flux GitOps for k3s is not adopted; the deployment is numbered manifests with a trigger-file updater

- **Status:** active
- **Date:** 2026-09-03
- **Rule:** (recorded here) The k3s deployment is applied by the release updater, not by an
  auto-syncing GitOps controller.
- **Why:** Flux was assessed and deferred (DEPLOY-K3S-020): auto-sync clashes with
  the approval-gate culture, where nothing changes a running system without
  an operator deciding. The phase-3 design proposed a Helm umbrella with
  `values.yaml` as the configuration surface instead; it is not built (no
  chart in `deploy/k3s/`; roadmap, PRD §6.2).
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-09-03-deploy-refactor-design.md; PRD addendum §B (DEPLOY-K3S-020)

- **DL-156** — Out-of-cockpit notification (email, push) is out of scope — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-156)

### DL-157 — Build the control plane, adopt the runtime, buy nothing: why not OpenClaw, LangGraph, CrewAI and the rest

- **Status:** active
- **Date:** 2026-07-18
- **Rule:** (recorded here) The control plane is built here; the agent runtime is adopted. Scored
  against five requirements (R1 per-agent supervision with mid-task
  redirect; R2 approval gates and agent-initiated questions; R3 a feedback
  loop that durably tunes standing guidance; R4 agent-to-agent delegation;
  R5 fully self-hosted, open source, modifiable), thirteen candidates were
  assessed and none was adopted as the platform.
- **Why:** "Owning it is the point": the supervision experience is the part no
  off-the-shelf tool gets right for a single self-hosting operator. Per
  candidate, as recorded at the time (first-party READMEs, none functionally
  tested): OpenClaw+Nerve is the UX reference only: a 2026 CVE record, an
  unfenced marketplace, approvals that lean post-hoc rather than blocking,
  no durable feedback-to-guidance loop, and a very large foreign codebase
  (Nerve is vendored under `web/` as the cockpit's base; OpenClaw was not
  adopted). LangGraph as a library is the documented fallback because its
  Studio/inbox server is not open source. CrewAI's open-source human input
  blocks on stdin, with async approval a paid product. AutoGen/AG2 is
  maintenance-mode and superseded. Microsoft Agent Framework's centre of
  gravity is Azure/OpenAI with a non-production dev UI. HumanLayer's SDK is
  deprecated with a closed successor (the `require_approval` idea was kept).
  Archon pivoted to a CI/CD harness for AI coding with no agent-to-agent
  delegation. FleetQ has all five requirements verified in source but is
  AGPL, Laravel and single-maintainer, so its design was mined, not its code.
  Mission Control is alpha (re-check later). Langfuse was noted for tracing.
  Patterns taken: control plane as proxy, a proposal inbox, a thinker/executor
  credential split, session trees, durable serialisable interrupts, and
  LLM-proposed human-approved guidance evolution.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/DESIGN.md §0 and §6; founding research and recommendation (2026-07-18, no longer in the repo; summarised in the PRD review record)

### DL-158 — The operator's earlier n8n project could not host the vision; n8n stays a façade, not the platform

- **Status:** active
- **Date:** 2026-07-18
- **Rule:** (recorded here) n8n holds the Gmail credential and the `lib-*` provider façades;
  agent-shaped work is not built in n8n.
- **Why:** The earlier n8n-based pipeline was finished and disciplined but opaque to
  steer: the AI-agent node is one opaque invocation whose only intervention
  is kill, prompts are string literals in workflow JSON, and session memory
  is unreliable in queue mode. "Pipeline-shaped workloads fit n8n;
  agent-shaped workloads don't." What carried over: Graphiti/Neo4j and
  Postgres, the facade idea (reads free, mutations only after approval,
  credentials staying in n8n) and the security patterns (credential split,
  idempotency, provenance, a poisoning boundary). The 60-node approval bridge
  was retired but its behaviour (quiet-period re-ping, free text routes to
  clarification and never a silent reject, outcome postback) was kept as
  requirements. The "lost" feeling traced to process-artifact weight and a
  fenced reactive-only assistant.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/DESIGN.md §0 and §6; founding research and recommendation (2026-07-18, no longer in the repo; summarised in the PRD review record)
- **Note (2026-11-22):** Amended by DL-234: n8n is no longer the only holder of the
  Google credential. A native Google client in the API process
  (`CC_GOOGLE_PROVIDER=native`) answers behind the same façade functions; n8n stays
  the default until the operator switches, and "agent-shaped work is not built in
  n8n" stands.

### DL-159 — The nine-row failure-mode catalogue: assume the agent is wrong before assuming it is attacked

- **Status:** active
- **Date:** 2026-07-18
- **Rule:** (recorded here) Treat every agent conclusion as unverified until independently
  checked, and design so that a wrong agent cannot corrupt anything without
  the error being caught at the gate. Each failure mode below is mapped to
  the controls that catch it.
- **Why:** The founding trust record catalogued nine failure modes, ranked by
  expected frequency: (1) a hallucinated claim (the top concern, for example
  a quoted date the email does not contain), (2) misreading or
  misattribution, (3) a wrong-target mutation, (4) compounding memory
  corruption, (5) content misdirection taken as benign error (a forwarded
  thread's "please close the old tickets" is data, not a command), (6)
  duplicate or skipped work, (7) runaway cost, (8) a bad skill or bad update
  (curated, versioned skills; no auto-install; review on update; revert) and
  (9) the malicious cases, out of scope by construction. The framing wins
  because it contains the blast radius of error rather than trying to make
  the model infallible, which is impossible; the boundary also neutralising
  the malicious case is a bonus, not the driver. The honest trade in the
  first release was to lean on propose-only tools, the gateway chokepoint and
  total human approval so the auditor and isolation could wait, sound only
  while human approval stays meaningful; the named mitigations for approval
  fatigue are backpressure paced to review capacity, proposals that say what
  will happen, irreversible actions made visually distinct, and the auditor
  in shadow mode first. The non-negotiable minimum before real mail: curated
  skills only and internal services bound to loopback. Host security (disk
  encryption, hardening, backups of trusted stores) was assumed, not solved.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/DESIGN.md §0 and §6; founding research and recommendation (2026-07-18, no longer in the repo; summarised in the PRD review record); docs/PRD.md §1

### DL-160 — The threat model is error, not malice, for a single operator; sandboxes, egress allowlists, a vault and anomaly detection were cut

- **Status:** active
- **Date:** 2026-07-19
- **Rule:** (recorded here) The recalibration to error-not-malice was the operator's call, resting
  on a single operator, no exfiltration-capable tools, sole access to the
  work systems and an air-gapped work target. It stands only while the tool
  surface stays as designed or the system stays single-user. Sandboxing,
  egress allowlists, a secrets vault and anomaly detection (D19-D21) were
  cut, to be revisited if the tool surface gains exfiltration ability.
- **Why:** The prior draft's adversarial framing was judged overweight. D19 chose
  process isolation and a credential split over containers or OS-user
  separation, D20 no egress-allowlist infrastructure, D21 reuse of n8n's
  credential isolation through the façade with no vault. Several premises
  have since moved and the review recorded it: mail send is now a gated step
  (FR-27), outward gates can be overridden by the operator (FR-4, built; DL-187), and sandbox
  egress is open to the internet by decision (DL-005, narrowed by DL-236); the founding "no exfiltration-capable
  tools" premise is NARROWED, not wrong: the gate, not tool absence,
  contains the error. The MVP defence in depth (propose-only tools, a gateway
  chokepoint, human approval of everything, data-not-commands, least-privilege
  grants, executor-held secrets, a memory write-gate with trust levels,
  budgets) stands; the later controls (an independent auditor starting with
  low-risk graph writes, capability stripping by delegation depth) arrived as
  DL-002 and the consult bounds.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/DESIGN.md §0 and §6; founding research and recommendation (2026-07-18, no longer in the repo; summarised in the PRD review record); docs/PRD.md §1; PRD addendum §C (founding premise NARROWED); review rulings GATE-017..019

### DL-161 — Pydantic AI plus Claude was chosen over the Claude Agent SDK, Temporal and microservices; the runtime stays swappable

- **Status:** active
- **Date:** 2026-07-19
- **Rule:** (recorded here) The runtime is Pydantic AI with Claude models behind one seam
  (`runtime/models.py:resolve_model()`); the system is a modular monolith.
- **Why:** D22 was framed as the one decision to make explicit before code. The
  Claude Agent SDK was the live alternative for Claude-nativeness at the cost
  of building durability by hand; Pydantic AI's deferred-tool protocol
  (typed, serialisable pauses that can park for days) met the two settling
  requirements, durability everywhere and proposals as typed objects.
  "Pydantic AI is not 'not Claude'". Temporal needs a cluster to run, so
  DBOS (a library over Postgres) was named, then never needed (DL-146).
  Microservices were rejected for a single homelab: module boundaries are
  splittable later. Python was chosen for one language across runtime,
  gateway, dispatcher and API (a TypeScript choice would reopen the runtime
  question). A thin runtime interface keeps the choice from being a one-way
  door. Phase 1 existed to prove the spine end to end: read an email, propose
  a Jira change with evidence, restart the server while it waits, approve,
  and see the ticket updated once with provenance.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/DESIGN.md §0 and §6; founding research and recommendation (2026-07-18, no longer in the repo; summarised in the PRD review record)

### DL-162 — Approval attaches to what work does, never to how it was started; scheduled work is born disabled

- **Status:** active
- **Date:** 2026-07-23
- **Rule:** (recorded here) The heartbeat neither bypasses a gate that exists nor adds one that
  does not. A schedule changes when work runs, not its permission level.
  Schedules are governed rows with `cron | every | at`; one heartbeat runs
  per database behind an advisory lock; missed fires are skipped and
  recorded, never replayed; run history is the event log, not a second
  table.
- **Why:** Everything proactive had been operator-initiated; recurring work should
  be visible data with an on/off switch, not shell scripts or hidden loops.
  Whether a scheduled agent ever touches approval is decided at creation by
  the packs it holds (a read-only analyst completes a nightly schedule with
  zero approvals; granting a propose pack makes its writes park). Six
  decision points were answered: in-process timers over external ones,
  `croniter` over `every`/`at` only, seeded schedules DISABLED so nothing
  quietly burns tokens (amended since: internal housekeeping such as
  `mail-poll` may seed enabled and is listed, PRD FR-41), skip rather than
  replay (a box that was off overnight must not burst stale sweeps at boot),
  keep the feed poller, and run history in the event log. The same principle
  shut the coach out of the heartbeat: coaching is triggered only by the
  operator.
- **Enforced:** test: `tests/test_heartbeat.py::test_action_registry_parity_with_the_lever_allowlist` pins the registry's levers
- **Source:** docs/PRD.md FR-41; heartbeat design proposal (founding artifact, 2026-07-23; D27); docs/ARCHITECTURE.md section 4 (Heartbeat)

### DL-163 — The orchestrator orchestrates: plan review on, stall detection not budgets, questions parked for the operator, capability gaps are answers

- **Status:** active
- **Date:** 2026-07-24
- **Rule:** (recorded here) The orchestrator is a role that runs a durable plan, assign, receive,
  decide loop; the gate applies only where the work changes the world.
  Decisions of 2026-07-24: D7-P plan review ON before round one; D7-B stall
  detection, not budgets; D7-Q `ask_operator` parks a question whose answer
  is trusted operator evidence; D7-E a cockpit entry point to assign a
  project. Capability gaps are first-class answers.
- **Why:** The operator's scope correction: v1 was a fire-and-visible fan-out; the
  orchestrator "must orchestrate", and an agent answering a question or
  reviewing makes no external change, so its response flows back ungated.
  Plan review parks the plan (sub-tasks, assignees, order, what it will NOT
  do) for approve or revise, and a stall-triggered replan re-parks. Time is
  not the constraint, stuck-ness is: two stalls park with `ask_operator` and
  the ledger attached, and the round and fan-out limits are runaway
  safety nets, not pacing. Agents may say they lack knowledge, tools or
  current reference material and request the remedy instead of guessing: a
  declared gap is reviewable, a guessed-past gap is buried until it surfaces
  as mistakes. Rejected: one long run calling children in-tool (dies with
  the process and blocks for days at a gate), handoff or mesh orchestration
  (dissolves the single accountable context the operator supervises),
  pydantic-graph (no self-persistence in v2) and Temporal/DBOS. Amended
  2026-10-19: FR-19 reverses the founding star shape so any agent may create
  and assign tasks (the `task.create` gate is still in place until PRD §6.1
  item 2 drops it); the orchestrator's plan-assign loop and the operator
  checkpoint stand. Note 2026-10-24: the gate is off and the star shape is
  replaced by the task backstops; see DL-186.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** D7 phase 2 design v2 (founding artifact, 2026-07-24); docs/PRD.md FR-19; PRD addendum §C (D7 REVERSED)

### DL-164 — Model facts live in one tracked file, applied by script; an absent cost is not zero; routing preferences and cost have fixed homes

- **Status:** superseded
- **Date:** 2026-07-26
- **Rule:** (recorded here) Declared model facts (tiers, costs; `fallbacks: {}` while DL-067 holds) live in one tracked file
  applied idempotently by a script, with `verify.sh` failing if the live
  state drifts. Every model declares an explicit cost. Routing preferences
  live in `model_info` and cost in `litellm_params`. Policy writes go through
  `PATCH /model/{id}/update` with `model_info.id` explicit.
- **Why:** Putting either preference or cost in the wrong home fails silently (a
  coin flip with no error), and `POST /model/update` silently drops
  `model_info`. An undeclared cost read as zero is the same silent failure
  DL-064 records for capability flags. Retired models (`qwen3.6-35b`,
  `north-mini-code`) must not be re-registered. Background health checks stay
  off until the empty-messages probe is verified. The default-alias seam
  work was scoped to the seam only: the operator cut it with "I don't want
  to redesign anything at all".
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/archive/superpowers/specs/2026-07-26-adaptive-routing-that-learns-design.md; docs/superpowers/specs/2026-07-27-default-alias-seam-design.md
- **Superseded-by:** DL-226

### DL-165 — The default alias is a deployment row; a verified fallback is not exercised; self-hosted-as-policy is retired

- **Status:** active
- **Date:** 2026-07-27
- **Rule:** (recorded here) The default alias is a deployment row. The seam
  spec's constraint 2, "no Central Command request may use a non-self-hosted
  model unless a fallback triggers", is retired (see below); its enforcing
  test was explicitly rejected. A fallback verified present in configuration
  is deliberately not exercised with a dead-port test: the first real outage
  is the first test.
- **Why:** The seam spec recorded a `cc-default` to hosted-model fallback, which
  DL-067 later removed (2026-07-31); the spec still reads "implemented", so
  treat DL-067 as the in-force position. The related founding position that
  agents run self-hosted, including the graduated auditor, as standing
  policy is RETIRED (PRD FR-36): placement is the operator's choice.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-07-27-default-alias-seam-design.md; docs/PRD.md FR-36; DL-067

### DL-166 — A skill is subject knowledge only; skills are database rows; every agent capability must be declared in the registry

- **Status:** active
- **Date:** 2026-07-26
- **Rule:** (recorded here) Vocabulary is fixed: a capability is a gated write, a pack is a bundle
  of tool grants, a skill is subject knowledge. Tool grants stay in packs.
  Skills are database rows delivered through the framework's capability
  loading, not a file-read tool. Anything an agent can do must be declared
  in the registry ("no undeclared surface", which is not "everything is
  gated").
- **Why:** The runtime tier has no filesystem access, because an agent that can
  read files can read `.env`. Only current skill versions are searchable;
  superseded versions stay in history and never reach an agent as fact.
  Reference search is Postgres full-text, not embeddings, because the target
  is air-gapped and no extra model dependency is wanted (an embeddings
  backend can sit behind the same seam). Freshness metadata (`describes`,
  `captured_at`, `source_url`) reaches the agent with every loaded skill;
  `stale_knowledge` is rejected unless it cites `doc_id`, `doc_says` and
  `observed`, replacing a substring match on "CAPABILITY GAP"; the catalog
  lists ungranted skills by title so a gap reads "needs access to X". Skill
  authoring and grants are direct operator actions that each emit an event,
  and a run that does not use a skill carries none of its guidance text.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-07-26-skills-library-design.md

### DL-167 — The coach has full read access, runs through the normal build path, and is triggered only by the operator

- **Status:** active
- **Date:** 2026-07-27
- **Rule:** (recorded here) The coach's selection is foregrounded context, not a fence; a
  discovered citation is verified as real (not as representative) and
  marked `discovered`, and `claim_matches_source: None` still means not
  checked. The governed charter is the system prompt. The coach holds no
  Jira, graph or LiteLLM grant. There is no team-wide coaching page.
  Self-coaching is ordinary. The heartbeat may not start a coach session.
- **Why:** Approval attaches to what work does, not to its trigger (DL-162), so a
  scheduled coach would need no more approval than a typed one, yet
  coaching changes standing guidance and stays with the operator. Positive
  signal is needed to avoid a timid-drift failure, so thumbs must be able to
  record good work as well as failures (not built). This predates and
  narrows AGENTS.md's "Nothing feeds coaching automatically; the operator
  curates signals case by case" (see the spec's Decision 2).
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-07-27-coaching-experiences-design.md

- **DL-168** — A discussion stall is typed by who spoke last; nothing auto-concludes a discussion — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-168)

- **DL-169** — Knowledge layers: packs permit, skills instruct, the graph holds what is true, MCP is transport — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-169)

### DL-170 — Teaming doctrine: consult bounds are enforced by the runtime, handoffs go through task proposals, the roster grows on observed failure

- **Status:** active
- **Date:** 2026-07-29
- **Rule:** (recorded here) Consult bounds are enforced by the runtime, not charter wording: depth
  cap of 2, cycle refusal, budget propagation and size-capped distillation.
  The specialist drafts and parks its own proposal with the consult chain in
  provenance. Consult when you need an answer; hand off a task when the work
  belongs to the other agent, through `task-create`, never peer to peer. A
  `create_task` call may declare await-result, parking the creator
  `AWAITING_AGENTS`. Consulted specialists run read-only by construction.
- **Why:** Free-form peer messaging stays struck, and the supervised star shape of
  the founding doctrine was reversed by FR-19 (any agent may create and
  assign tasks once PRD §6.1 item 2 drops the `task.create` gate), with the
  consult and await-result machinery kept (note 2026-10-24: handoffs are now
  a direct `create_task` rather than a proposal; see DL-186). Agents
  may contact the operator on an attention budget (passive capture first,
  about two to three contacts a day, digest by default, the dial the
  operator's). The roster grows with the work: agents are hired only at the
  operator's origination on observed failure, there is no fixed target size,
  and a roster change never requires recoaching. Consults stay single-shot
  with continuity caller-carried; chained consult waits nest and persist in
  `run_state` (2026-08-23). Capability stripping for consults is deferred.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-07-29-teaming-consultation-doctrine-design.md; docs/superpowers/specs/2026-08-22-expert-team-scaling-design.md; docs/PRD.md FR-19

### DL-171 — The graduation ladder: typed judgments, a pure pairing function, nothing tunes itself, and post-graduation starvation is a known blind spot

- **Status:** active
- **Date:** 2026-07-30
- **Rule:** (recorded here) Rung 0 judgments are typed, stated before the operator decides, and
  independently derived from the raw source; an absent judgment is counted
  separately and never defaulted to low. Rung 1 is a pure pairing function
  over event rows with four quadrants, per agent and per class, the last
  decision winning, reports computed fresh on every call. Disagreements are
  coaching inputs with event-id-backed citations. Nothing tunes a threshold
  on its own.
- **Why:** Auto-handled cases are tallied separately and never counted as
  agreement, and graduation is not retroactive. After graduation the
  evidence dries up (post-graduation starvation), so before any class whose
  blast radius is a world change graduates, sampled human spot-checks must
  exist (see DL-020; PRD FR-10). The three pairing functions are not
  generalised into a framework at n=3; only the ladder's conventions are
  shared. The dangerous quadrant is listed case by case, not as a rate.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-07-30-trust-tier-graduation-design.md; DL-002; DL-020

### DL-172 — Outage equivalence: an outage delays but never loses, degrades or requires re-creation

- **Status:** active
- **Date:** 2026-07-31
- **Rule:** (recorded here) A transient failure never produces a terminal state: it produces a
  retryable one (`AWAITING_RESUME`, `RETRY_PENDING`, or `UNPROCESSED`).
  Retries are health-gated: the dependency is probed cheaply and the sweep is
  skipped while it is down, so the attempt budget is never spent against a
  dead provider. The operator's own approvals never retry silently: an
  approved-but-pending execution shows in the Inbox with no re-approval.
- **Why:** Fail fast beats degrade: the full-size context bound was chosen over a
  servable smaller-model fallback so the failure lands retryable at full
  quality ("degrade never, delay freely, converge always"; see DL-067).
  Executor replay is cursor-based (the `completed` list), so a half-landed
  non-idempotent write may be applied twice; the residual risk is recorded
  and façade idempotency keys are the owed fix. Heartbeat windowing is house
  style: prefer designs where the next natural occurrence absorbs a gap over
  explicit retry machinery. Attempt-exhaustion promotion to FAILED for a
  DOWN dependency was RETIRED by FR-40: nothing terminal comes from DOWN (build
  owed, PRD §6.1 item 4).
- **Amended 2026-10-27 (epic-outage-doctrine story 4):** the build is done, and
  the rung-3 promotion this rule's "Why" calls retired is retired AS BUILT. The
  three attempt limits (resume, execution, task) and their exhaustion
  promotions are removed outright, by the operator's ruling of 2026-10-27:
  DOWN never promotes anything to FAILED, and a parked unit retries for as
  long as the outage lasts. Every surface backs off on one curve, 60 s
  doubling to `retry_backoff_cap_seconds` (default 3600). The "attempt
  budget" this rule protected from a dead provider no longer exists; the
  probe gate still spends no attempt, because attempts now drive the curve.
  What replaced the budget's loudness: a unit failing
  `retry_loud_after_attempts` times while its probes pass is reported once
  (`retry.failing_despite_probe`). A semantic failure still lands FAILED at
  once. The text above is kept as it was decided.
- **Enforced:** test: `tests/test_outage_backoff.py`
- **Source:** docs/superpowers/specs/2026-07-31-outage-equivalence-design.md; docs/PRD.md FR-40

### DL-173 — No ungoverned private agent memory: private graph partitions, every write gated, the scope visible on the proposal

- **Status:** active
- **Date:** 2026-08-01
- **Rule:** (recorded here) Revised D11 (D11-r1): agents get a private graph partition, but every
  write to any scope is a gated `graph.add_episode` proposal; a `private`
  episode may name `for_agent` (DL-061). Private and shared episode writes
  are separate action classes, private graduating first, the operator
  flipping each. Demo mode: reflection produces nothing.
- **Why:** Role-specific lessons should persist without the operator noticing every
  mistake, which does not scale, yet unreviewed memory is the compounding
  corruption failure (DL-159). So the target scope is a visible field on the
  proposal and the Executor writes the operator-approved scope. The
  rejected alternatives are DL-150. A later cross-session reviewer slice is
  a heartbeat action seeded disabled that emits the same proposal
  vocabulary.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-08-01-self-directed-learning-design.md; DL-061

- **DL-174** — Graph inspection, activity coverage and bulk dismissal: read-only browser, session as the unit, pinned sets — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-174)

- **DL-175** — The graph auditor is read-only and judges from the raw rows; remediation is a separate agent and never re-ingests — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-175)

### DL-176 — Staffing, onboarding and scaling: the human roster is graph data, capacity is read live, experts are hired only by the operator

- **Status:** active
- **Date:** 2026-08-21
- **Rule:** (recorded here) The human roster is graph data (`Person` entities, reports-to edges)
  with no parallel table; capacity is read live from Jira at decision time,
  never tracked as graph facts; assignment is one staffing agent proposing
  through the gate; the onboarding flow seeds the org chart and competency
  map as episodes. LiteLLM is mandatory (detect an existing proxy or
  provision one). The catalog is enumerated from the pack registry, never
  hard-coded. Draft-first defaults map to propose, the explicit send is its
  own gated capability, and deletions default soft.
- **Why:** Outlook COM is an optional adapter, never a dependency. Central Command is
  a client of forges, never a host (GitHub and GitLab as named instances with
  one token each). Experts are hired by the operator only, on observed
  evidence, and the "~9-10 agents" target was deleted; the YOUR TEAM
  discovery section is generated from the live roster. Expert knowledge
  lives in per-domain graph groups within the shared read set, carrying a
  steward attribution stamp and governed by visibility, not read
  restriction. The giftable target is the single-node profile; the two-node
  deployment is the operator's instance, not the profile (amended by PRD §2:
  giftable is a consequence, not a goal). The operator's name is asked in
  the cockpit, and the assistant-hosted tour records team and environment
  facts as gated episodes.
- **Note (2026-11-19):** The staffing agent this entry decided is built, as
  step 6 of the EA planning design (DL-221; PRD FR-55): a hire-menu template the
  operator hires in the cockpit (`TEMPLATES["staffing"]` in
  `central_command/runtime/templates.py`, charter in
  `central_command/runtime/staffing_profile.py`; never seeded, one at a time),
  reading capability from the graph's `Person` entities, load live from the
  tracker through `jira_team_load` (`central_command/reports/ea_team.py`), and
  proposing assignments as gated `jira.assign_issue` proposals; the executive
  assistant consults it about who takes what. The onboarding seed of the org
  chart and competency map is the existing team tour; nothing new seeds it.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-08-21-human-team-staffing-design.md; docs/archive/superpowers/specs/2026-08-21-setup-onboarding-design.md; docs/superpowers/specs/2026-08-21-work-transition-compatibility-design.md; docs/superpowers/specs/2026-08-22-expert-team-scaling-design.md

### DL-177 — The onboarding tour is product machinery: each agent introduces itself through a real task and calibration goes through the gate

- **Status:** active
- **Date:** 2026-08-23
- **Rule:** (recorded here) The tour is an `ea.contact` kind `onboarding_tour`, re-runnable and
  independent of Claude Code. The assistant brokers the arc; each agent
  introduces itself in its own lane through a real intro task ending in
  `ask_operator`. Calibration is proposed by the intro agent and approved by
  the operator; charter-worthy items go to the coach loop and are never
  written by the intro agent. A guard test checks every toured agent holds
  the episode-propose capability before its prompt promises one.
- **Why:** Introductions are generated from charter, grants and skills, so a weak
  intro is a finding about the charter. The arc is the core five, then the
  rest on demand, and it is resumable because tour state is the set of intro
  tasks that exist. Three of the core five are non-taskable, so their intros
  route through the cockpit chat lane; making the arc purely task-based
  needs granting them `taskable`, an operator governance call. Deferred with
  triggers: a full-roster tour mode, re-tour diffing and tour analytics.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-08-23-ea-hosted-team-tour-design.md

- **DL-178** — The sources catalog is a Postgres table; claims carry versioned evidence pointers; staleness is a deterministic comparison — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-178)

### DL-179 — No deployment profile ships less than another: single-node gets the sandbox and crawler, with disclosed weaker isolation

- **Status:** active
- **Date:** 2026-08-21
- **Rule:** (recorded here) No deployment profile ships less capability than another unless
  literally impossible; the single-node exclusion of sandbox and crawler was
  an undisclosed scope cut and ended. The single-node sandbox is rootless
  podman, not gVisor, and the weaker isolation is disclosed in the
  capability manifest and README. `CC_SANDBOX_BACKEND` selects kubectl
  (default) or podman, and the podman backend holds no kubeconfig.
- **Why:** Crawler parity: enabled by default on single node with a loopback host
  port, and the verifier skips it when disabled and fails when enabled and
  dead. The log console is deferred on single node (the log shipper's CRI
  input does not fit podman); `podman logs` plus the diagnose output
  substitute. The compose service for the removed Graphiti server and its
  base-image row are gone, and the stack phase removes a leftover container
  by name.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-08-21-work-transition-compatibility-design.md; docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md

- **DL-180** — One tool installs and updates; a running process never replaces its own code; backups track reversibility — archived: [docs/archive/decisions-archived.md](../archive/decisions-archived.md#dl-180)

### DL-181 — Setup design details: the k3s driver shares the single-node output protocol, mirror mismatch is WARN or FAIL by host, `check` has an honest ceiling

- **Status:** active
- **Date:** 2026-09-23
- **Rule:** (recorded here) `deploy/k3s/setup.sh` runs its own phases under the same output
  protocol and exit codes as single node (there is no per-step ledger on k3s
  yet; PRD §6.2), with targets and paths from the answer file, not inline
  literals. A locked-mirror digest mismatch is a WARN on a configured mirror
  and a FAIL on the public host (a mirror re-serialises manifests). The
  fetch phase returns 1 on FAIL and USERACTION is reserved for the seam the
  operator must fill. `diagnose` leads with the ledger and then the whole
  last-run log.
- **Why:** `check` cannot prove a local image build succeeds, and cannot measure the
  embedding dimension without the embedder, so the target is "no
  configuration failure", not "no failure". The Windows/Podman Desktop
  target is a design input, not a port: loopback addressing and no reliance
  on POSIX file modes for secrets. The operator name, install directory and
  feature flags are configure questions with the cockpit's first-run prompt
  as the fallback. Acceptance is execution tests on Linux and a real Windows
  laptop on the tagged tree before the tag. The original record kept k3s out
  of scope with a follow-on owed.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md; docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md

### DL-182 — The graphiti-core migration: one LiteLLM key, failure classes without exhaustion, verification by recorded episode, benchmarked reranker

- **Status:** active
- **Date:** 2026-10-04
- **Rule:** (recorded here) The application uses one LiteLLM virtual key; the three Graphiti-only
  keys and their minting are retired. `add_episode` never calls the
  cross-encoder; only agent search does. Transient failures re-queue with
  backoff and no exhaustion; permanent failures become FAILED with the error
  parked for the operator; nothing is acknowledged and then dropped.
  Verification audits DONE jobs by their recorded episode uuid.
- **Why:** The absence deadline, the queue-depth estimate and resubmission are
  retired. The reranker decision is measured on the operator's own models
  with `scripts/graph_rerank_bench.py` because latency is one model's
  (DL-139). Release gating is the suite plus one live episode through
  approval, extraction, verification and search before the cutover tag, in
  a two-release sequence accepted by a prompt-parity test and a live episode
  on a non-production graph.
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/superpowers/specs/2026-10-04-graphiti-library-migration-design.md; DL-129; DL-130

### DL-183 — The design-record index is generated from each record's own Status header, never hand-maintained

- **Status:** active
- **Date:** 2026-09-20
- **Rule:** (recorded here) The index of design records under `docs/superpowers/` is generated
  by `scripts/gen_records_index.py` from the `Status` / `As-built` header each
  record carries; no hand-maintained table of records lives anywhere else.
- **Why:** The hand-maintained table in `docs/archive/DESIGN.md` drifted from the code
  it summarised (two wrong cells and one missing row, found in the 2026-09-20
  consistency audit) because nothing tied its claims back to the records or
  the code they described. A header on each record, checked by a test, does.
- **Enforced:** test: `tests/test_design_record_headers.py::test_readme_matches_the_generator`
- **Source:** CHANGELOG v2.38.3; scripts/gen_records_index.py; docs/archive/DESIGN.md (the inline note moved here on 2026-10-21)

### DL-184 — Jira is a native client; an unconfigured client fails loudly and never routes to a webhook

- **Status:** active
- **Date:** 2026-09-26
- **Rule:** (recorded here) Jira is reached through the native client in `integrations/jira.py`
  (D23: a native client unless n8n had already solved a hard integration
  problem). The n8n Jira façade fallback is removed; an unconfigured client
  raises before any request.
- **Why:** Every Jira function was wrapped to route to the n8n webhook when the
  native credentials were absent. No deployment had used that path since the
  cutover, its n8n half hard-coded one Cloud site, and its one live effect
  was a 2026-09-23 incident where a Data Center install was silently sent to
  a webhook that did not exist.
- **Enforced:** test: `tests/test_jira_client.py::test_unconfigured_client_fails_loudly_instead_of_routing_anywhere`
- **Source:** CHANGELOG v2.50.0; docs/archive/DESIGN.md (the inline correction of 2026-09-20 moved here on 2026-10-21)

### DL-185 — docs/archive/DESIGN.md is the frozen founding record; its vision, as-built facts and reasons each live in one other layer

- **Status:** active
- **Date:** 2026-10-21
- **Rule:** (recorded here) `docs/archive/DESIGN.md` is frozen as the founding record: nothing in it is
  edited except dated superseded notes and pointers. The vision lives in
  `docs/PRD.md`, the system as built in `docs/ARCHITECTURE.md`, and the reasons
  behind rules in `docs/decisions/`. Dated history (the changelog, the
  journal, design records) is likewise cited and never revised.
- **Why:** The file claimed to be frozen while carrying inline corrections
  dated 2026-08-01, 2026-09-20 and 2026-10-04 and two different freeze dates,
  so a reader could not tell founding intent from later fact. The
  documentation review sharpened "old documents become pointers" to "every
  document is revised or removed on its content; dated history is the only
  exemption".
- **Enforced:** discipline only — a rejection or a design position; there is nothing to enforce
- **Source:** docs/PRD.md FR-49; PRD addendum §C (SHARPENED) and §D (founding record)
- **Note (2026-11-22):** the file moved to `docs/archive/` with the superseded design records; the rule is unchanged.

### DL-186 — Task creation is a trigger, not a write and not a gate exemption; the star shape is reversed and every created task is bounded

- **Status:** active
- **Date:** 2026-10-24
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**Task creation is a trigger, not a write and not a gate exemption.**"
- **Why:** The operator's ruling GATE-032 (2026-10-19) and PRD FR-19 reverse the
  founding star shape: any agent may create a task and assign it to any agent,
  the orchestrator included, without approval, because approval attaches to what
  work does, never to how it was started — the run a task starts parks every
  gated change it reaches. A free trigger needs a bound, so the precondition
  ran in two releases: the backstops first (depth 3, self and cycle, fan-out
  25, an assignee required, loud `task.refused` events and board marks, no
  inbox item — release A, applied before anything was ungated), then the
  ungating (release B: the direct `create_task` tool, `await_result`, the
  `task-create` grants for every active agent except the auditor). An
  agent-created project still parks its plan for the operator before round one,
  and the orchestrator's project runs keep `assign_work`. It is not a third
  exemption on FR-4's closed list and has no row in the default-gate table.
  Supersedes the star-shape wording of DL-163 and DL-170, which keep their
  dated text.
- **Enforced:** test: `tests/test_task_propose.py::test_task_create_is_no_longer_a_gated_write`, `tests/test_task_backstops.py::test_a_chain_of_agent_created_tasks_stops_at_the_cap`
- **Source:** docs/PRD.md FR-19, FR-13, FR-4; the epic-task-backstops epic (rulings of 2026-10-22); GATE-032

### DL-187 — A gate override is the operator's standing rule: an override-decided write is a proposal the gateway decides, never operator agreement

- **Status:** active
- **Date:** 2026-10-26
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**A gate override is the operator's standing decision, not an exemption.**"
- **Why:** FR-4 relaxes a capability's default gate for one agent by an operator-authored, scoped override, and the sources disagreed on what such a write is. DL-144 and the old AGENTS.md Policy read "creates no proposal, carries an override stamp"; PRD FR-2 reads "the gateway decides the proposal". The operator's ruling (2026-10-25) follows FR-2: an override-decided write stays a proposal, decided at the one seam (`gateway.approve_and_execute`) with approver `override:<id>`, run by the same Executor, with the decision event naming the override before the write; for a proposal covered by several overrides, `override:<a>+<b>` (sorted, unique) with a per-action map and a per-action stamp (ruling 2026-10-26: a proposal 100% covered by overrides needs no review, decided only when every involved override is past its shadow period). DL-144's "creates no proposal" holds for the exemption list (DL-003) and its rejection of auto-approving as `system` stands: the approver names the operator-authored rule, not a fake operator. An override approval is never operator agreement for graduation (FR-10), so the agreement and coaching readers skip it. Three safeguards: the gateway pre-checks and the Executor re-checks the scope; writes carry `trust=override:<id>`; a shadow period counts the operator's own approvals of matching proposals created after the grant (`gate_override_shadow_runs`, default 5, copied onto the override at authoring). Never decided by an override: anything a reviewer would have seen flagged (`claim_matches_source` false parks, `None` does not), a redraft after Reject, a follow-on, a proposal whose work item carries the operator's reopen note (the auditor's own rule, mirrored). The auditor never authors one. FR-4 is amended (operator, 2026-10-25): the irreversible-class exclusion becomes an explicit acknowledgement at authoring plus a non-zero shadow period, and the same for the LIVE / highest-blast-radius class (17 acknowledgement rows: 11 irreversible incl. `mcp.tool_call`, 6 LiteLLM); the reversibility mark informs, never forbids. `mcp.tool_call` stays overridable under that tick and floor (operator, 2026-10-26); the MCP direct-call gate (`agent_mcp_gate_override`) is a separate form and is unchanged. The default gate is a registry column, not a table (DL-143).
- **Enforced:** test: `tests/test_gate_overrides.py::test_the_executor_backstop_refuses_with_nothing_written`, `tests/test_gate_overrides.py::test_the_override_writer_has_one_caller_and_it_is_the_operators`, `tests/test_gate_overrides.py::test_pair_confidence_counts_an_override_approval_nowhere`, `tests/test_gate_overrides.py::test_a_row_naming_the_auditor_is_never_honoured`, `tests/test_gate_overrides.py::test_a_covered_proposal_on_a_reopened_work_item_parks_with_its_reason`, `tests/test_governance.py::test_every_enforced_policy_names_its_guard_test`
- **Source:** docs/PRD.md FR-2, FR-4 (amended 2026-10-25), docs/ARCHITECTURE.md section 3 (Who may approve what; Gate overrides); PRD addendum §C (the FR-4 amendment row), §B (GATE-060); the epic-gate-overrides epic (rulings of 2026-10-25 and 2026-10-26); DL-001, DL-002, DL-003, DL-143, DL-144
- **Supersedes:** (the wording of DL-143 and DL-144 for overrides; their dated text is kept, with a note each)

### DL-188 — A restart lands nothing FAILED; the startup landing re-parks what each orphan owes

- **Status:** active
- **Date:** 2026-10-27
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "**A restart lands nothing FAILED: the startup landing re-parks what each
  orphan owes, and it lands the TASK, not just the session.**"
- **Why:** The operator's ruling of 2026-10-27 (epic-outage-doctrine story 5):
  a restart is not the work's fault, so a killed resume is owed again, a
  killed task run is re-run fresh whatever its age (the operator issued it
  and can cancel it), and the dead transcript is kept, closed STOPPED and
  linked to the re-run. An interrupted execution is held for the operator,
  and that hold is INTERIM by the operator's own words: "this is not the
  desired end state; it is simply a functional interim solution" — the end
  state is reconciliation, where the Executor's record of the in-flight
  action is enough to query the service (was the Jira issue created?) and
  resume past it or re-run it with no operator click; not built yet.
- **Enforced:** test: `tests/test_restart_landing.py::test_a_restart_lands_nothing_failed`, `tests/test_outage_requeue.py::test_the_orphan_sweep_lands_the_task_not_just_the_session`
- **Source:** code comment `central_command/db/repo.py` (`park_orphaned_sessions`, `park_interrupted_executions`); _bmad-output/initiative-central-command/deferred-work.md (reconciliation, kept privately)
- **Supersedes:** DL-031

### DL-189 — Outage doctrine: nothing is terminal from DOWN; the operator sees a banner, not a failure

- **Status:** active
- **Date:** 2026-10-27
- **Rule:** (recorded here) A DOWN dependency never lands anything terminal: reads, model turns, approved executions, tasks, mail items and graph ingest jobs park where they stopped and retry on one backoff curve, with no attempt limit, until the dependency is back; a NO (the dependency answered and refused) still lands FAILED at once. The operator sees a banner per down dependency with its count of waiting work and a retry-now, never a failed run. Only a unit failing against a healthy probe is reported (after `retry_loud_after_attempts`), and it keeps retrying.
- **Why:** PRD FR-40 (the outage doctrine) and FR-34 (an embedder outage is a graph-write outage; embeddings never fall back to another model, and writes park rather than fail open). They retire the RUNTIME-047 reading that a live read degrades ("proceed without it", never wedge), the attempt-exhaustion promotion of DL-172, and the semantic-freeze fail-open. The operator's standard for every park (2026-10-27), in his words: "I expect these processes to resume once the service is available again, with no long term evidence of this outage (other than the immediate existence of the banner, and any logs). Once completed, the session/run should result in the same results as if the service was never offline." That is why a parked turn re-sends its unsent request rather than re-running (no duplicated operator turn, no re-spent tool batch), why a restart lands nothing FAILED (DL-188), and why the one concession, an interrupted execution held for the operator, is recorded as an INTERIM with reconciliation as the end state. The ruling record is kept privately (PRD §0); this entry stands on its own.
- **Enforced:** test: `tests/test_outage_doctrine.py::test_a_down_graph_search_parks_the_task_run_mid_turn`, `tests/test_turn_parking.py::test_a_chat_turn_whose_model_is_down_parks_and_lands_the_reply`, `tests/test_outage_backoff.py::test_a_task_backs_off_and_never_exhausts`, `tests/test_embedder_outage.py::test_a_create_node_proposal_parks_retry_pending_and_writes_nothing`
- **Source:** docs/PRD.md FR-34, FR-40; docs/ARCHITECTURE.md "The outage doctrine"; docs/superpowers/specs/2026-07-31-outage-equivalence-design.md (as-built note)

### DL-190 — A moved world is a NO that redrafts: typed, re-checked on a fresh read, bounded, and every redraft parks

- **Status:** active
- **Date:** 2026-10-28
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "The world moved is a NO: typed, never transient and never parked."
- **Why:** An approved proposal replayed against a target that changed since the draft overwrites what nobody reviewed (a Confluence page edited by someone else, a Jira issue already transitioned, an episode preview that no longer matches). So the Executor re-reads each stateful target before its first action (`executor.WORLD_CHECKS`, on every execution: the first, a sweep's retry and the operator's retry-now of an interrupted one), and a handler or check that finds the world moved raises the typed `WorldMoved`; `classify_failure` makes it SEMANTIC by type, ahead of the status branch, so it is never transient and never parked. It lands FAILED, `proposal.failed` carries `world_moved`, and the drafter resumes with what moved and redrafts; the redraft is linked on the row (`proposal.redraft {of, root, cause, world_moved_count}`) and always parks for the operator, never decided by an override. The chain is bounded by `CC_WORLD_MOVED_REDRAFT_LIMIT` (default 3, 0 allowed, no unlimited value): at the limit the drafter is not resumed, the proposal is FAILED with `chain_exhausted` and `proposal.redraft_limit_reached` is emitted, so a target that keeps moving surfaces to the operator instead of looping; other semantic failures never count. 5xx and 403 stay DOWN (the operator's ruling in story 11), so a provider outage is parked and never mistaken for a moved world.
- **Enforced:** test: `tests/test_world_moved.py`, `tests/test_world_moved_limit.py`, `tests/test_world_moved_wire.py`, `tests/test_world_moved_e2e.py`
- **Source:** docs/ARCHITECTURE.md "Proposal" and "The outage doctrine"; docs/PRD.md FR-9; CHANGELOG (release entry owed from story 10)

### DL-191 — A proposal the agent writes must state its confidence; the check lives in the runtime tier only

- **Status:** active
- **Date:** 2026-10-29
- **Rule:** (recorded here) A draft from one of the four propose tools whose `proposal` argument the model writes (`packs.AGENT_AUTHORED_PROPOSE_TOOLS`) is handed back to the model as a `ModelRetry` when it states no `confidence` (a level and one sentence of why); `charter.update`'s `rationale` is in `contract.ARG_SPECS`, so both tiers check it. A proposal a tool builds from plain arguments carries no confidence and is exempt.
- **Why:** PRD FR-5 and review ruling GATE-067 asked for both values to be rejected when missing, not merely discouraged. Confidence is a field of the `Proposal` the agent writes, and the Executor receives the actions, never the proposal around them, so a check in both tiers is impossible as worded; the operator ruled (2026-10-29, epic small-fixes, kept privately) that it is enforced in the runtime only. An invented confidence on a server-built proposal would be a false record of what the agent assessed, which is why those stay exempt. Every propose guidance is generated with a line saying to state it, because an agent that was never told loops on the retry and lands FAILED.
- **Enforced:** test: `tests/test_confidence.py::test_an_agent_authored_draft_without_confidence_is_handed_back`, `tests/test_confidence.py::test_every_test_double_proposal_states_a_confidence`
- **Source:** code comment `central_command/contract/args.py` (`validate_proposal_shape`); `central_command/runtime/packs.py` (`AGENT_AUTHORED_PROPOSE_TOOLS`, `CONFIDENCE_GUIDANCE`); docs/ARCHITECTURE.md "Proposal"; docs/PRD.md FR-5

### DL-192 — A coached charter edit is checked against the version its drafter was shown, and a gone Confluence page is world-moved

- **Status:** active
- **Date:** 2026-10-29
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "The world moved is a NO: typed, never transient and never parked."
- **Why:** An approved coached `charter.update` replayed over a charter the operator edited meanwhile overwrites that edit unreviewed (DL-190 covered only Confluence, Jira and the deletion preview). So `park_proposal` stamps the action with the charter version the drafting session was SHOWN, server-side from `run_state.charter_shown` and never as an agent argument (an agent-written base would be an agent-authored claim about provenance), the Executor re-checks it before the first action (`WORLD_CHECKS`), and the write compares again inside its transaction; a mismatch is the typed world-moved NO and the coach redrafts. Of the 404s, only a Confluence page gone at the update's version check (`ConfluencePageGone`, from a draft made against a page that existed) joins the set and counts toward the redraft limit; a Jira 404 stays a plain FAILED, as does every other 404 (the operator's rulings 6 and 7 of 2026-10-29, epic small-fixes, kept privately). The deletion worker's refusal (`PreviewChanged`) is typed world-moved too.
- **Enforced:** test: `tests/test_world_moved.py::test_a_charter_moved_since_the_draft_lands_failed_world_moved_and_the_coach_redrafts`, `tests/test_world_moved.py::test_a_page_deleted_before_execution_is_world_moved_with_actual_none`, `tests/test_world_moved.py::test_a_jira_404_stays_a_plain_failure`
- **Source:** code comment `central_command/gateway/executor.py` (`_check_charter_update`), `central_command/integrations/confluence.py` (`check_version`); docs/ARCHITECTURE.md "Proposal"; supplements DL-190

### DL-193 — Only an answered no-progress stall withdraws plan approval

- **Status:** active
- **Date:** 2026-10-29
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "An answered no-progress stall makes the plan park again:"
- **Why:** An orchestrator whose rounds stopped making progress kept its plan approval after the operator answered the stall, so it assigned more work without a new plan review (review ruling D7-P, FR-21b). The stall that fired on consecutive rounds without progress records `no_progress` on its pending entry; once answered, `maybe_resume` withdraws plan approval and zeroes the count so the orchestrator submits a plan and parks again. The round and fan-out backstops and a `continue` window are different escalations whose counters never reset, so a new plan review could not help them and they never withdraw it (the operator's ruling 3 of 2026-10-29, epic small-fixes, kept privately).
- **Enforced:** test: `tests/test_orchestration.py::test_an_answered_no_progress_stall_withdraws_plan_approval`, `tests/test_orchestration.py::test_an_answered_fan_out_stall_leaves_plan_approval_alone`
- **Source:** code comment `central_command/api/orchestration.py` (`_park_stalled`, `maybe_resume`); docs/ARCHITECTURE.md "The parts `DESIGN.md` does not describe"

### DL-194 — The resume sweep drives every row under its own guard

- **Status:** active
- **Date:** 2026-10-29
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "The resume sweep drives every row under its own guard"
- **Why:** The sweep runs at every startup and is the guarantee behind the wake-up hooks, so one row that raised ended the sweep and stranded every row behind it, again at every restart (an orchestrated session whose state named no task claimed itself RUNNING and then raised a `KeyError`). Each unit of each worklist is driven under `guarded()`: a failure is logged, listed in the result's `errors`, and for a session recorded as `session.resume_failed` with `after: "sweep"`; the sweep continues, and a cancellation is never swallowed. A parked orchestration with no `task_id` lands FAILED with that reason before it is claimed (the operator's ruling 9 of 2026-10-29, epic small-fixes, kept privately).
- **Enforced:** test: `tests/test_resume_sweep_isolation.py::test_a_raising_unit_in_any_worklist_is_recorded_and_the_rest_run`, `tests/test_resume_sweep_isolation.py::test_a_task_less_row_is_failed_loudly_and_the_good_row_still_resumes`
- **Source:** code comment `central_command/api/orchestration.py` (`resume_sweep`, `maybe_resume`); docs/ARCHITECTURE.md "The parts `DESIGN.md` does not describe"

### DL-195 — propose_delete_episode parks on a graph outage like any live read

- **Status:** active
- **Date:** 2026-10-29
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "`propose_delete_episode` is the one propose tool that parks"
- **Why:** The deletion preview a `propose_delete_episode` draft embeds is a live graph read, and DL-189 says a read on a DOWN dependency parks and never degrades; the tool instead answered "nothing proposed", which an agent reasons about as an absence. So it is a `@parkable_read` with `TOOL_DEPENDENCY` `graph`, and on resume the proposal it drafts parks through the run's own tail (`orchestration._land_tail`, shared with the drive tail: a task lands through `run._land`, a chat lane through `converse._land_turn`; an orchestrator round rejects it as a call it cannot drive; any other tail is refused loudly). A NO, an episode that is not found, keeps its `ModelRetry`; by name alone a propose tool is never a read, so a decided deletion proposal is not re-executed (the operator's ruling 10 of 2026-10-29, epic small-fixes, kept privately).
- **Enforced:** test: `tests/test_graph_delete_episode.py::test_a_down_graph_parks_the_propose_tool_as_a_read`, `tests/test_outage_doctrine.py::test_a_down_graph_parks_a_deletion_task_and_the_resume_parks_the_proposal`
- **Source:** code comment `central_command/runtime/tools.py` (`propose_delete_episode`); docs/ARCHITECTURE.md "The outage doctrine"; supplements DL-189

### DL-196 — The nightly k3s backup also keeps the root and cockpit environment files

- **Status:** active
- **Date:** 2026-10-29
- **Rule:** [.claude/rules/deploy-k3s.md](../../.claude/rules/deploy-k3s.md) — "`verify.sh` ends with the application self-check, and the nightly backup keeps the three environment files"
- **Why:** The backup captured the databases and the two never-rotate keys, but the files that say how the application and the cockpit are configured (the root `.env`, `web/.env`) and the containers' own file lived nowhere else, so a rebuilt host had dumps but not the configuration that made them a running system; `web/.env` had already once been missing from the minimum install. The operator ruled (2026-10-29, epic small-fixes ruling 5, kept privately) that `backup.sh` also copies the root `.env` and `web/.env`, superseding the earlier decision that scoped it to `deploy/k3s/.env`. The copies are byte for byte, 0600, under their own prefixes (`env_`, `env-app_`, `env-web_`, never `keys_*`, because the reset phase's keep loop globs by label), pruned keep-the-last-good, and a missing or empty source fails the run by name and never prints a value. The same bullet records the self-check (ruling 4): `verify.sh` runs it on every run and skips it under `--clean-install`.
- **Enforced:** test: `tests/test_k3s_backup_env.py::test_each_env_file_is_copied_byte_for_byte_at_0600_in_a_0700_directory`, `tests/test_k3s_backup_env.py::test_a_missing_or_empty_env_file_fails_the_run_naming_it_and_no_value`
- **Source:** code comment `deploy/k3s/backup.sh` (header, RESTORE section); deploy/k3s/README.md §8; PRD FR-51

### DL-197 — A fact is an answer only when it cannot be derived; what only one deployment knows lives in the operator's overlay, never in the public tree

- **Status:** active
- **Date:** 2026-10-30
- **Rule:** [.claude/rules/deploy-k3s.md](../../.claude/rules/deploy-k3s.md) — "`CC_COMPUTE_SSH` has no default; scripts find nodes by `cc-role` labels, never by name"
- **Why:** The public tree had come to carry one deployment's hosts, addresses, account and home paths: a default ssh target in the k3s scripts, hand-installed unit files naming the checkout and its owner, and bundled skills stating that deployment's model fleet, Confluence profile and Jira field names as if every install shared them (PRD FR-47, register INSTANCE-001/008/009). Epic instance-facts-relocation (kept privately) removed them by one rule: **a fact is an answer only when it cannot be derived.** What the machine can say about itself is derived, never asked and never written into a script: the checkout from where the script lives, its owner and primary group, the owner's home and the backup directory (`deploy/k3s/instance-lib.sh`). What it cannot say is an *answer* the operator gives once, with no default: `CC_COMPUTE_SSH`, whose absence stops a run naming the key before anything changes, and the text of each skill field. The operator ruled the sixteen assumptions of the epic as recommended (2026-10-30); the ones that shaped this entry: (1) the skill overlay is a directory outside the checkout, `CC_SKILL_OVERLAY_DIR`, default `<state dir>/skill-overlay`, so it cannot be committed and the updater's `reset --hard` never touches it, and the personal deployment points the key at its private repo (one copy); (2) one `<field>.md` per field, the marker is `<!-- overlay: <field> -->` and the public `FIELDS` index lists the 19 field names with no value; (3) it is applied at import in the API tier, so agents read stored text and the agent tier stays file-free, and an overlay edit reaches the library only through a re-import; (4) an absent overlay or field removes the marker and the import still succeeds, listing the field unresolved, while a malformed marker, or one in the frontmatter, refuses the import naming file and line (failures raise); (5) neither installer nor updater seeds or copies the overlay, and a read-only `python -m central_command.skills.overlay check` says which fields resolve; (6) three history and live-state markers were dropped from the skills to the private journal and status, since an overlay feeds what an agent acts on, not what happened; (7) the two session-skill facts that Claude Code reads from disk go to the operator's private session guidance; (8) `CC_COMPUTE_SSH` is required while checkout, owner, home and backup directory are derived, byte-identical for the personal layout; (9) the scope is every tracked file outside vendored content, not the ten files the register named, because a guard that exempts comments and tests guards nothing; (10) hostnames, addresses, accounts, paths and the private repo's name are facts, while architecture words that explain a measurement and "homelab" as a class are not; (11) the dated design records are redacted to placeholders with a dated line and the superseded desktop units are deleted; (12) git history is not rewritten, since every install's updater fast-forwards `master` and a rewrite would break each of them, and rotating what can rotate is the operator's separate call; (13) the public test checks only the SHAPES of facts and the names are checked by `scripts/prepush-scan.sh --tree` against the operator's list kept outside the repo; (14) the live library is not re-imported by the release, because that would supersede versions the operator may have edited. The k3s units became `<name>.in` templates for a reason the update path imposes: the update into a release is run by the previous release's `cc-update.sh`, which installs anything named like a unit verbatim, so the templates take a name it ignores and the plain files were deleted, and the release that introduced them installed no unit at its own apply.
- **Enforced:** test: `tests/test_no_instance_facts.py`, `tests/test_skill_overlay.py::test_every_field_has_a_marker_and_the_count_matches_the_tree`, `tests/test_skill_overlay.py::test_nothing_in_the_runtime_tier_imports_the_overlay`, `tests/test_k3s_compute_ssh.py::test_unset_fails_with_the_one_message_and_no_address`, `tests/test_k3s_unit_templates.py::test_the_release_that_introduces_the_templates_installs_nothing`
- **Source:** code comment `deploy/k3s/instance-lib.sh` (header and `cc_k3s_render_unit`); `central_command/skills/overlay.py` (module docstring); docs/ARCHITECTURE.md §2 and §6; deploy/k3s/README.md §6 and §7; epic-instance-facts-relocation (kept privately)

### DL-198 — A bundled doc follows the release when the operator did not change it; one they changed is decided, never auto-resolved

- **Status:** active
- **Date:** 2026-10-31
- **Rule:** [.claude/rules/deploy-k3s.md](../../.claude/rules/deploy-k3s.md) — "A bundled doc follows the release when the operator did not change it; one they changed is decided, never auto-resolved"
- **Why:** Bundled docs were imported create-only (DL-119, which this amends: create-only stays true at install, and updates now refresh and review), so a release that changed a reference doc left the live library stale: v2.66.0 changed three that the library kept reading in their old form. Overwriting would destroy what the operator and the coach wrote, and a default that picks for them would too, so the rule is dpkg's conffile rule: ask only when both sides changed, and never resolve it automatically. "Modified" is decided against the last bundled text the library received, kept content-addressed so the three-way base never depends on a git ref, and over the text as stored, after the overlay render, so an overlay edit alone is never a release conflict. The steps ship one release ahead because the update into a release runs the previous release's updater; the operator confirmed the direct-database command line on 2026-10-31, because it runs inside the updater's rollback window with the API stopped and leaves no moment where a run reads a stale library.
- **Enforced:** test: `tests/test_skills_refresh_boundary.py`, `tests/test_skills_release_sync.py`, `tests/test_k3s_skills_refresh.py`, `tests/test_single_update_skills_refresh.py`
- **Source:** `central_command/skills/refresh.py` (module docstring); docs/ARCHITECTURE.md §2 and §6; deploy/k3s/README.md §7; `docs/PRD.md` FR-23; epic-skills-refresh-on-update (kept privately)
- **Note (2026-11-22):** Amended by DL-232: an edited doc a release changed is no
  longer decided before the update. The comparison runs at the start of the release
  against the files on disk, keeps the library's text, records the new base and flags
  the doc for the operator in the Skills page. The pre-update gate, the stage step,
  the three-way merge and every git read are gone; "an edit is never overwritten" and
  "nothing merges automatically" stand.

### DL-199 — Reversibility is the server-held mark; the inbox shows it and the auditor never graduates an irreversible class

- **Status:** active
- **Date:** 2026-11-01
- **Rule:** [AGENTS.md](../../AGENTS.md) — "An irreversible class never graduates to the auditor"
- **Why:** The founding design made reversibility first-class, then the field was recorded per action and read by nothing (PRD FR-15, register GATE-007): the inbox did not show it and it barred no class from graduation. The agent writes that field, so it is a claim, and a claim cannot honestly bar anything; the mark is the registry's own, per capability (gate overrides added it, and there it informs and never forbids). The Decisions Inbox now shows that mark per action, and whether the capability requires an acknowledgement, joined at read time on `proposals.get`; the agent's word stays in the stored record and is never shown or read. An irreversible capability is never graduated to the auditor. The bar reads exactly the registry's server-held `reversibility == "irreversible"` mark, never the proposing agent's own claim; the six LIVE litellm rows are reversible with an acknowledgement and stay graduatable in principle. It is enforced twice: the registry refuses `default_gate="auditor"` on an irreversible row when it loads, and `gateway.approve_and_execute(approver="auditor")` over an action whose capability is irreversible decides nothing: no `proposal.decided`, no write, the proposal stays AWAITING_HUMAN for the operator, and a `proposal.graduation_barred` event carries a `policy_flags` entry naming the bar. The check runs after the claim and hands the claim back, because a check on a status read earlier could be overtaken. `GET /audit` lists the barred classes as `barred_classes`. The one auditor-gated class, `work.bulk_dismiss`, is reversible and is unaffected. The dismissal and graph classes are not capabilities and are outside the check. It adds to the rule that the auditor never graduates outward-facing writes and replaces nothing.
- **Enforced:** test: `tests/test_graduation_bar.py::test_auditor_approval_of_an_irreversible_capability_parks_for_the_operator`, `tests/test_overrides_wire.py::test_the_proposal_detail_shows_the_registry_mark_never_the_agents_claim`
- **Source:** `central_command/gateway/capabilities.py` (policy "An irreversible class never graduates", `barred_classes`, `action_marks`); docs/ARCHITECTURE.md "Who may approve what"; `docs/PRD.md` FR-15; epic-cockpit-rerun-reversibility-macros (kept privately)

### DL-200 — Re-run under current charter is a fresh session linked to the closed one

- **Status:** active
- **Date:** 2026-11-01
- **Rule:** [docs/ARCHITECTURE.md](../ARCHITECTURE.md) — "A re-run is a fresh session linked to the closed one"
- **Why:** A session resumes under the charter it was proposed under (`system_prompt=` is persisted on purpose), so a charter edit could reach old work only by starting it again by hand, with the record of the first attempt unconnected (PRD FR-17, register RUNTIME-082). Rewriting the persisted prompt would falsify what the agent was told, so a re-run is never a resume: sessions are never destroyed, the old row flips DONE with `closed_reason='rerun'` and its transcript kept, and the same inputs run in a new session through the kind's ordinary fresh entry, which loads the charter current then. Which sessions qualify is decided by the record in one table, because a kind whose inputs are not stored has nothing honest to run again. A conversation re-runs from the operator's opening message only: the agent's answers shaped the later turns, so replaying them would not be the same conversation. The same task row returns rather than a new one, so its history is one chain, and it carries no `retry_state`, so the sweep never sees it and there is one starter. The close, the withdrawals and the return of the inputs are one transaction, because an approval or a parked resume landing between them would run against work already handed to the new run. The old session keeps its task and its email by reading through the chain, with no second link column to drift. A start whose task moved while it waited on its agent's lane is void, for every task: a cancelled task queued there once ran anyway. The new id is pre-minted so the old row can name it and the `session.rerun` event can precede the start.
- **Enforced:** test: `tests/test_session_rerun.py::test_a_rerun_closes_the_old_session_and_runs_under_the_current_charter`, `tests/test_session_rerun.py::test_every_row_says_where_its_inputs_live_and_what_starts_it_or_why_not`, `tests/test_session_rerun.py::test_nothing_can_land_on_the_old_session_once_claimed`, `tests/test_session_rerun.py::test_a_cancel_while_queued_voids_the_start`
- **Source:** `central_command/gateway/rerun.py` (module docstring); `central_command/db/repo.py` (`claim_rerun`); docs/ARCHITECTURE.md "Session"; `docs/PRD.md` FR-17; epic-cockpit-rerun-reversibility-macros (kept privately)

### DL-201 — The approval gate is the second step for mail and meetings; availability fails closed, a calendar delete is recoverable, and Jira issue types come from the instance

- **Status:** active
- **Date:** 2026-11-01
- **Rule:** (recorded here) Sending mail and inviting attendees stay gated proposals that show the full mail or the attendee list, with no separate draft or invitation step; the availability read fails closed; a calendar delete is never a hard delete; and a Jira issue type is read from the instance, never a constant, with Jira's own 400 as the only validator.
- **Why:** FR-27 was distilled from the work-environment survey of 2026-08-21, a description of the toolset the work site already uses, not a request of the operator's; its draft-first mail and no-invitation meeting lines asked for a second step that the approval gate already is (a `mail.send` or `calendar.create_event` proposal shows every recipient or attendee, and nothing edits it between approval and execution). The operator ruled on 2026-11-01 ("I don't specifically care about draft at all"; "I also never requested anything for meetings") that `mail.send` and `mail.move` stay as built, dormant and granted to no agent, and that the EA's calendar writes stay as built. What the survey did expose were three real defects, fixed instead: Jira's hard-coded issue types and `Task` default fail on a site whose types include Feature, Risk and Test (a read tool and a required `issue_type` replace them); the availability read called a truncated window, a missing event list or a 2xx without `items` a free day (it now answers unknown, in data and in words, and an Exchange-only site counts as configured); the Exchange calendar delete fell back from `cancel()` to `item.delete()`, a hard delete behind a swallowed exception (every delete is `move_to_trash`, cancellations only when the account is the organiser, and the result line is the restore record). Rejected: draft-first mail with a digest check; Gmail draft, send and trash modes; a separate `calendar.send_invitations`; `mail.trash`; removing `mail.send`; and an execution-time or propose-time issue-type check, because Jira's 400 is already loud (FAILED, redraft) and a guard exists only for a failure that returns 200 and binds nothing. Open, outside this decision: Google's list mode emits no `event_id`, so on Google an agent has no readable id for an update or delete (pre-existing).
- **Enforced:** test: `tests/test_jira_issue_types.py::test_no_collection_of_issue_type_names_remains_in_the_package`, `tests/test_jira_issue_types.py::test_arg_specs_require_an_issue_type`, `tests/test_ea_calendar.py::test_a_truncated_window_is_unknown_not_a_short_day`, `tests/test_exchange.py::test_no_path_in_the_client_reaches_a_hard_delete_or_a_cancel`
- **Source:** CHANGELOG (the release after v2.78.0); docs/ARCHITECTURE.md "Work-site safety defaults"; `.claude/rules/integrations.md`; `docs/PRD.md` FR-27; epic-work-site-safety (kept privately)

### DL-202 — An embedder change is an accepted outage: the graph records its embedder and closes on a mismatch, the model changes in LiteLLM only, and the operator re-embeds offline behind a fresh dump

- **Status:** active
- **Date:** 2026-11-01
- **Rule:** (recorded here) The graph declares its embedder in a record of its own (`(:CCGraphMeta {key: 'embedder'})`), and one cached check closes every embedding read and write when the alias, the width, the model behind the alias (three canary vectors) or a migration in progress disagree with it; a graph with vectors and no record is closed, an empty one is open. The model changes in LiteLLM only (`cc-embedding` is the one alias the application addresses), and a change is an outage the operator accepts: `python -m central_command.graph_reembed check`, then `run`, re-embeds every vector in place under a closed gate behind a fresh dump the module requires and never takes. Rollback is that dump, or re-pointing the alias back and running `run` again.
- **Why:** The operator ruled on 2026-11-01 ("we don't need the running app to work while this is done, we will take everything down, do the migration, and come back online. I don't care that this incurs an outage"), and that the model changes in LiteLLM, never in Central Command. That ruling superseded two answers the operator gave on 2026-10-19 to the research on embedding-model change: a new alias per model, and seven days of retained previous vectors for rollback. Nothing looked at what the graph held: the width guards compared configuration with configuration, the only migration was a script that wrote in place and skipped community nodes, and a same-width model swap behind the alias was undetectable, so search degraded with no error anywhere. With the app allowed to be down, the in-place rewrite that DL-149 rejected is safe, because the gate is closed for the whole pass and a kill is redone whole; what stays rejected is a rewrite live search can see. A mismatch is the `embedder` dependency DOWN, so every existing park path holds the work, spends no attempt and resumes by itself (DL-189); nothing falls back and there is no keyword-only mode (DL-140). The record lives in the graph, because separate stores restore separately. Rejected, each with its reason: a staged live migration (staging labels, a second alias, a cutover) — the complexity buys availability the operator declined; `adopt` of an unrecorded graph as it stands — it would bless vectors nobody measured, so a graph with vectors and no record is closed until the first `run`; a cockpit button or a heartbeat action — a migration is a command the operator runs deliberately, with a dump, watching; an embedder record in Postgres (DL-149); a rollback window of retained vectors — the dump is the rollback; a recall quality gate — what the model is worth is the operator's judgement when choosing it, and the checks measure that the vectors are consistent; gating bolt-only reads — they embed nothing, and curation deletions must stay possible while the graph is closed. The first use after the release closes the live graph until the operator runs `check` and `run` once, which also re-embeds every entity under the single text recipe (name, newline, summary; a fact is its text) that the writer, the module and the third carried graphiti-core patch now share.
- **Enforced:** test: `tests/test_embedder_record.py::test_each_code_closes_the_read_with_its_reason`, `tests/test_embedder_record.py::test_the_gate_sits_after_the_embedding`, `tests/test_embedder_mismatch_outage.py::test_the_sweep_never_clears_a_recorded_mismatch_and_says_up_once_when_it_ends`, `tests/test_graph_reembed.py::test_a_kill_after_batch_one_leaves_it_closed_and_a_re_run_ends_stable`, `tests/test_graph_reembed_boundary.py::test_nothing_under_runtime_or_gateway_names_the_module`
- **Source:** docs/ARCHITECTURE.md "The graph declares its embedder"; `central_command/integrations/embedder_record.py`; `central_command/graph_reembed.py`; `skills/graphiti/references/operations.md`; `docs/PRD.md` FR-33; epic-embedder-integrity (kept privately)

### DL-203 — The relatedness lock holds while anything related is short of complete, and "related" includes the things a mail is about

- **Status:** active
- **Date:** 2026-11-02
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "**The relatedness lock reads BUSY from the tables, and busy is anything short of fully complete.**"
- **Why:** The lock existed to keep two sessions off one thing, and it decided
  "busy" from the proposal table: in flight, or processed with a proposal not
  yet executed. Three states had no proposal to key on and each produced a
  duplicate session on the record — a question parked for the operator left
  the item PROCESSED and the lock open (a same-thread sibling was claimed one
  second later and both sessions wrote the graph, 2026-10-27); a Reject
  decided the proposal before the redraft parked; a FAILED item was terminal
  while the operator could still requeue it. The operator's rule (2026-11-02):
  "if something is in any state other than 100% completed, anything that is
  related is skipped … I don't care what of these incomplete states it's in",
  because a held item costs nothing (it runs later with the earlier session's
  graph, Jira and Confluence writes in front of it) and a duplicate session
  costs the work twice. So busy is read from the session row, the proposal
  rows and the item's own failure acknowledgement, never from the event log
  (the withdraw and dismiss closes emit no completion event). The same rule
  named relatedness by the THING ("anything cayenne related, regardless of
  sender, subject, date"), which no header key and not the 0.70 embedding
  catches (same-entity mail measured 0.67–0.69); a read-only replay chose the
  triage model's typed entity extraction over text heuristics (28% of all
  pairs related), dictionary filters (drop the brands that are words) and
  graph-name matching (miss short forms): it paired exactly the right
  families on the sample with no false positive, at about 5% of a triage
  turn. Keys are text on the row so the offline re-embed cannot clear them;
  places, the operator and mail providers are hubs and never keys. A DOWN
  extractor parks the item on `llm`; an unparseable answer is loud, never an
  empty list. The hold is visible: `held` on the dispatch status and a
  `dispatch.held` event whenever the holders change.
- **Enforced:** test: `tests/test_relatedness_hold.py` (the three holes, the fourth key, the outage release, the hub rules); `tests/test_ledger.py::test_parked_proposal_holds_related_items` (executed is not landed)
- **Source:** `central_command/db/repo.py` (`_BUSY_ITEM`, `_RELATED_BUSY`, `held_work_items`); `central_command/ingest/entities.py`; `central_command/ingest/dispatcher.py` (`_entity_keys_for`, the loop's hold report); `docs/QUEUE.md` "What holds an item"

### DL-204 — The app holds no clock on a model call shorter than LiteLLM's and never re-sends; a resume is an orphan only if armed before this process started

- **Status:** active
- **Date:** 2026-11-03
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "**No client of the model holds a read timeout or a retry of its own.**"
- **Why:** The operator decided on 2026-08-20 that a request to the single
  FIFO model slot waits behind the whole queue rather than fail for waiting
  (`cc-default` declared at 6000 s in LiteLLM), and on 2026-10-05 that
  "anything that fails should try again or throw an error … we are using
  LiteLLM for our routing and retry logic". Neither reached the app's own
  clients, which carried library defaults: the OpenAI SDK's 600 s read timeout
  and two automatic retries on the agents' provider and the graph client, and
  a hand-written 180 s on the v2.81.0 claim-time extractor. On 2026-11-02 a
  burst of six operator decisions resumed four triage sessions (26-37k-token
  prompts, 400-870 s each in the queue); the SDK re-sent every turn over 600 s
  at exactly 600 s as a NEW request behind its still-running original (ten
  pairs in the spend log), the extractor timed out and the dispatcher claimed
  the next copy of the same mail into the same queue (nine extraction calls,
  all `success` upstream at 195-862 s), and the retry sweep's 900 s orphan age
  re-drove four queued resumes as "died with its process" — one session
  answered the operator twice and a duplicate proposal reached the Inbox.
  LiteLLM meanwhile did its job: its timeout is 408, which it retries by
  `num_retries` and the failure taxonomy parks as transient. A read timeout is
  "no bytes for N seconds", and a non-streamed completion sends nothing until
  it is done, so every client clock was a cap on queue time. Measured on the
  deployed proxy image (1.98.0) that same night: with
  `general_settings.cancel_on_disconnect: true`, llama.cpp stops within 2 s of
  the caller disconnecting; without it the slot runs on to the token cap.
- **Decision:** (1) One clock, `integrations/http.llm_timeout()` (connect
  only), and one SDK client, `integrations/http.openai_client()`
  (`max_retries=0`, the trust settings), taken by the agents' provider
  (`OpenAIProvider(openai_client=...)`), the graph client and the extractor;
  the only timeout on a completion is LiteLLM's per-model one. (2) A resume
  marker is an orphan only if armed before `orchestration.PROCESS_STARTED_AT`
  — a resume dies only with its process, and `arm` stamps the row — so the
  startup sweep lands the previous process's orphans at once and the
  recurring sweep can never re-drive a queued one. (3) In LiteLLM:
  `cancel_on_disconnect: true` (read at proxy start; the updater's ConfigMap
  refresh rolls the pod) and `graphiti-llm` declared at 6000 like
  `cc-default` (the operator's 2026-11-02 decision; the existing row is set in
  the UI, `register-models.py` being create-only). Declined by the operator
  the same day: a cache-bypassing LLM probe (its cached "healthy" is cosmetic
  once nothing times out).
- **Enforced:** test: `tests/test_llm_client_clock.py` (the clock, the client, the three call sites, the orphan predicate both ways); `tests/test_resume_parking.py` and `tests/test_retry_sweep.py` stand in for a restart by moving `PROCESS_STARTED_AT`.
- **Source:** `central_command/integrations/http.py` (`llm_timeout`, `openai_client`); `central_command/runtime/models.py`; `central_command/integrations/graphiti_client.py` (`_openai_client`); `central_command/ingest/entities.py` (`_complete`); `central_command/api/orchestration.py` (`PROCESS_STARTED_AT`, `park_orphaned_resumes`); `central_command/db/repo.py` (`sessions_with_orphaned_resume`); `deploy/shared/litellm/config.yaml`; `deploy/shared/litellm/model-preferences.yaml`.

### DL-205 — A façade answers a provider's refusal with 4xx and its own sentence; only a failure is 5xx

- **Status:** active
- **Date:** 2026-11-04
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "**An n8n façade never reports a refusal as an outage.**"
- **Why:** The failure taxonomy reads every 5xx as transient — the provider
  was down, nothing about the request was judged — and parks the unit to
  retry when the dependency is up. n8n reports ANY thrown sub-workflow error
  as HTTP 500 `{"message":"Error in workflow"}`, so a refusal the provider
  states in words arrived indistinguishable from an outage. On 2026-11-03
  (evening MST) a triage session's `mail_search("from:myprotein")` hit the
  list workflow's deliberate page cap (5 × 500 ids, "refusing to silently
  truncate; narrow scope_query"); the read parked as "n8n down", the session
  failed, the item retried on its backoff with the same search, and the
  cockpit toasted a façade 500 twice in two minutes. The day before,
  `from:USAA` did the same once. `mail_search` had carried the right answer
  since 2026-09-02 — "If the query matched too many messages, narrow it with
  an explicit after:/before: window" — behind a `_raise_if_down` that a 500
  always took first. Reproduced from the host: `from:myprotein` refuses in
  1.5 s; the same sender over 365 and 730 days answers 437 and 827 refs in
  under a second; `from:USAA newer_than:365d` answers 189. Not a rate limit,
  not an outage: a refusal.
- **Decision:** The façade webhook answers through Respond nodes. The
  provider call carries `onError: continueErrorOutput`; a classifier reads
  the error item's sentence and answers **422** for the refusals the
  provider states (page cap hit, query rejected 400, bad or missing mode, a
  missing or mistyped field) and **503** for everything else (auth, rate
  limit, transport, an unreadable page, any sentence it does not know) —
  fail-safe is "outage", exactly what the caller saw before. The body is
  `{"message": <the provider's sentence>}`. The 200 envelope stays the first
  item's JSON. A failure before the provider is called (wrong token, missing
  mode) stays n8n's generic 500. No app change: `ProviderStatusError`
  already carries the status, 422 is SEMANTIC, and the tool's own text
  reaches the agent. The calendar façade is unchanged for now: its reads
  fail closed by DL-201 and no refusal of this shape has been seen there.
- **Enforced:** test: `tests/test_n8n_workflows.py` (the routing; the classifier run under node for four refusals, six outages and an error object); `tests/test_mail_read.py` (422 is text, 503 still parks).
- **Source:** `deploy/n8n/workflows/cc-email-facade.json` (nodes `Classify provider error`, `Respond (envelope)`, `Respond (refusal or outage)`); `deploy/n8n/README.md`; `central_command/runtime/tools.py` (`mail_search`, `_raise_if_down`); `central_command/contract/failures.py` (`TRANSIENT_STATUS`).

### DL-206 — Every bolt pool tests an idle connection before reusing it

- **Status:** active
- **Date:** 2026-11-04
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**A bolt driver is built with `neo4j_reader.bolt_driver_kwargs()`, never with the defaults.**"
- **Why:** The app reaches Neo4j through a loopback socat relay
  (`cc-graph-bolt.service`, 127.0.0.1:7687 → the `neo4j` ClusterIP on the
  compute node), and the nightly backup scales Neo4j to zero for its offline
  dump. An idle pooled bolt socket therefore dies routinely, and the Python
  driver's default is to trust it until the first read fails: `neo4j.io`
  logs "Failed to read from defunct connection … OSError('No data')" at
  ERROR, the managed transaction retries, and the cockpit shows the error.
  Read 2026-11-04: dozens since 2026-10-26, one most days at 10:02Z (two
  minutes into the 03:00 MST backup, the relay logging "Connection refused"
  while Neo4j is scaled down), three in one minute at 03:46-03:47Z with the
  server still listing the client's older connections as open — the socket
  died in the middle, not at either end — and not one failed graph job,
  session or ingest in any of them. The driver's documentation: "No
  connection liveliness check is done by default … you may receive sessions
  that are backed by no longer live connections, which will lead to
  exceptions … these exceptions will go away if you retry"; the option that
  prevents them is `liveness_check_timeout`: "Pooled connections that have
  been idle in the pool for longer than this timeout will be tested before
  they are used again."
- **Decision:** One set of pool options, `neo4j_reader.bolt_driver_kwargs()`
  (`liveness_check_timeout` = 60 s), taken by every bolt driver the process
  builds: the reader/writer pool, and graphiti-core's client, whose
  constructor accepts no driver option — `graphiti_client._give_bolt_liveness_check`
  swaps the default client for one built with the options, in the one place
  that is safe (right after the constructor's scheduled DDL task is
  cancelled, before any connection is acquired; the unused default is closed
  on the running loop). The relay and the backup are unchanged: a dropped
  socket is now found by a probe, not by the first query. Not a setting: the
  number is a property of this topology, and tuning it is a release.
- **Enforced:** test: `tests/test_bolt_liveness.py` (the options, a driver's pool config, the swap on graphiti's client, and a source walk over every `AsyncGraphDatabase.driver(` in the app).
- **Source:** `central_command/integrations/neo4j_reader.py` (`BOLT_LIVENESS_CHECK_SECONDS`, `bolt_driver_kwargs`, `_get_driver`); `central_command/integrations/graphiti_client.py` (`_give_bolt_liveness_check`, `_build`).

### DL-207 — A queued model completion is a busy slot, not an outage

- **Status:** active
- **Date:** 2026-11-05
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "**A queued model completion is a busy slot, not an outage.**"
- **Why:** The retry sweep's model probe (`heartbeat.probes.probe_llm`) is a
  one-token completion against the default alias with the probe's five-second
  clock, "exactly the route a retried agent run would take". The model server
  behind that alias serves one slot, queued first-in-first-out, and the same
  slot answers graph extraction; a triage turn over a long prompt holds it for
  minutes. The ping waits its turn like every other call, the clock runs out
  (`httpx.ReadTimeout`), and the cache reads the raise as down. Read
  2026-11-05 from the event log: twenty `dependency.down` rows for `llm`
  since 2026-10-29, nearly all since 2026-11-01, lasting 5 to 68 minutes,
  every one carrying `ReadTimeout`; eighteen with triage steps or claims in
  the minutes before, the other two during graph extraction. The sweep
  probes the model whenever any unprocessed item carries a backoff set within
  the last day (the relatedness hold's frozen items qualify, eleven a day),
  so the cockpit's "0 items waiting" and the probe set disagree by design.
  The operator's Retry now ran the same probe and failed the same way (5.1 s).
  Cost: parked resumes and retries skipped for the length of each false
  outage, a banner, and one more request on the busy slot per probe; the
  dispatcher and the ingest worker (which gates on `graph` and `embedder`
  only) were never held.
- **Decision:** A completion the proxy ACCEPTED and had not answered within
  the timeout is a queue, not a verdict. `probe_llm` catches the read timeout
  and asks the proxy's admin plane whether it is there (`probe_litellm`, the
  liveliness question the proxy answers without a model): yes is up (busy —
  a retried run queues behind the slot exactly as it would have anyway), no
  is down. A connect failure still raises (down, with its error); a 429 or
  5xx is still down. The cache's backstop allows the second round trip.
  Rejected: a longer probe clock — the wait is the turn in front, which can
  be minutes, not a number to tune; probing a different, idle route — the
  probe's point is the route a retried run takes. Accepted limit: a backend
  that accepts connections and never answers reads as busy until the proxy's
  own clock fails the run, which the failure taxonomy then parks as before.
- **Enforced:** test: `tests/test_dependency_probes.py` (`test_a_queued_completion_is_busy_not_down_when_the_proxy_answers`: queued + proxy up is up, queued + proxy down is down, an answered completion never asks, a refused connection raises).
- **Source:** `central_command/heartbeat/probes.py` (`probe_llm`, `ProbeCache._probe_one`).

### DL-208 — The agent is told a mail's age, and the operator's confirmation is never a fact's time

- **Status:** active
- **Date:** 2026-11-06
- **Rule:** [.claude/rules/graph.md](../../.claude/rules/graph.md) — "**The operator confirming a fact is when it was LEARNED, never when it became true**"
- **Why:** Working the backlog, inbox-triage read months-old mail as if it
  were current: in ten days it proposed 27 tasks from mail older than six
  months and the operator dismissed 22 (a January "confirm within 30 days",
  a December RMA, a verification long expired); of 78 graph episodes, 57
  carried the mail's date as `reference_time` but 18 carried the proposal's
  own date, and the graph now says a December registration "was completed as
  of 2026-11-05". The date was never missing: the charter builder stamps
  "Today's date is …" on every system prompt, the mail's ISO Date header is
  in the prompt, `current_time` exists, and every session searched the graph
  first. Nothing did the subtraction (the header and the stamp sit 10k
  characters apart, and the default model runs at low thinking), and the
  graph pack listed "the moment the operator said it" as a valid source
  instant — so a confirmation of an old fact dated it to the answer. The
  operator's words on a rejection, 2026-11-06: "I am not confirming the
  currency of any of this information, it is current as of the email." Not
  a charter rule: the operator wants the agent to weigh the mail's age
  against the graph and decide, asking when it cannot place a fact in time
  (the charter already sends an uncertain fact to a question, never an
  episode).
- **Decision:** Three things, none a rule for the agent. (1) The dispatcher
  states the age as a fact beside the recurrence note — "This email was
  received on 2026-01-20, 290 days before today (2026-11-06)." — computed in
  code in the host's zone (the stamp's zone), absent when no date is known;
  the claim rows return `received_at` for it. (2) The graph-propose pack's
  `reference_time` guidance names the source's time and the date the
  operator GIVES; the operator confirming is when the agent learned it, never
  when it became true, and a claim true as of the source says "as of". (3)
  `policy.check_actions` takes `source_time` (the earliest `received_at` of
  the session's mail, from `gateway.source_time_for_session`) and flags
  `reference-time-is-the-source-time` when an episode from mail at least
  `SOURCE_AGE_FLAG_DAYS` (30) old carries a reference time within a day of
  today — the review surface and the decision record both pass it; the
  override evaluator does not (a standing rule never decides an episode from
  old mail without the operator seeing the flag). Why reference time is the
  whole game: Graphiti anchors validity to it, so an old fact with its real
  date lands in the past and leaves newer facts alone, while the same fact
  stamped today supersedes them.
- **Enforced:** test: `tests/test_email_age_context.py` (the line's wording, the day arithmetic, the honest cases, and the claim row carrying `received_at`); `tests/test_policy.py` (the flag, a source-dated episode clean, recent mail and an unknown source time silent).
- **Source:** `central_command/ingest/dispatcher.py` (`_with_age_context`, `_today_local`); `central_command/db/repo.py` (both claim `returning` lists); `central_command/runtime/packs.py` (`graph-propose`, `graph.add_episode`); `central_command/gateway/policy.py` (`SOURCE_AGE_FLAG_DAYS`, `_as_date`, `check_actions`); `central_command/gateway/gateway.py` (`source_time_for_session`); `central_command/api/routes.py` (the review surface).

### DL-209 — A verification row is judged against its own episode's text, never its proposal's first

- **Status:** active
- **Date:** 2026-11-06
- **Rule:** `central_command/gateway/graph_auditor.py` (`_approved_episode`, `_episode_for_row`)
- **Why:** The Verify tab parked "Rivers is a close friend of Doe" flagged for
  inventing exactly that fact, under the approved text of a different
  episode. The proposal carried two `graph.add_episode` actions and the
  Executor had written one verification row and one ingest job per action,
  each job landing its own text faithfully; but the auditor's lookup of "the
  approved text" went by proposal id and returned the first episode action
  whatever the row, so the second row's delta was compared, shown and
  remediated against its sibling's claim. Every row's `episode_name` matched
  an action of its proposal (93 of 93 originals, 10 of 10 re-checks, no
  proposal naming two episodes alike), so the record always knew which was
  which; the lookup did not ask. Eight executed proposals bundled two
  episodes since 2026-10-14; in each the first row came back aligned and the
  second flagged for "dropping the central claim" and "inventing" facts. Six
  the operator confirmed by hand. One (a specialist referral for Rivers, from a
  January mail) the operator marked PROBLEM on the auditor's word; the
  graph-curator, briefed with the same wrong text, proposed deleting the
  "invented" facts, the operator approved, and four correct facts and three
  entities left the graph (2026-11-06 05:20Z). The re-check row then flagged
  the same episode again for the same wrong reason.
- **Decision:** The row is matched to ITS action, from the proposal row (the
  control plane's record, as before): one episode action needs no matching;
  several are told apart by `episode_name` (the action's `name`, stamped on
  the row at execute time); two of one name by the body the row's ingest
  job carried, which is byte-identical to the action's. A row naming none of
  its proposal's episodes is a record inconsistency and gets NO text — the
  sweep parks it `no_approved_text`, loudly — never a judgment against a
  sibling. The remediation walk (`remediation_of`) ends at the original row
  and matches by that row's name; the pre-queue enqueue and the curator's
  brief take the same function, as does the cockpit's "approved text".
  Decided verdicts are not rewritten: the record says what the auditor was
  shown, and the operator's own confirmations stand. The deleted facts come
  back through the gated path (a new episode or curation), by the operator.
- **Enforced:** test: `tests/test_graph_verification.py` (each row of a bundled proposal gets its own text; a re-check of the second episode inherits that episode's; two of one name are told apart by the job body and a jobless one gets none; a row naming none parks without text and without a verdict; the cockpit shows each row its own).
- **Source:** `central_command/gateway/graph_auditor.py` (`_approved_episode`, `_episode_for_row`); readers unchanged: `central_command/api/routes.py` (`graph_verifications`), `graph_auditor.remediation_instructions`, `graph_auditor._enqueue_from_proposal`.

### DL-210 — An episode is drafted about the thing learned; the message that taught it is its source

- **Status:** active
- **Date:** 2026-11-12
- **Rule:** `central_command/runtime/packs.py` (`_EPISODE_SHAPE_RULE`, the `graph.add_episode` notes); `skills/graphiti/references/what-belongs.md` ("The source is not the fact")
- **Why:** A bank's transfer confirmation produced "Doe holds an account
  ending 7731. As of 2026-08-07, she transferred $2,500 from her other
  account to this account", and the redraft after the operator named the
  institution kept the second sentence. It was not one draft. Of the triage
  agent's episode proposals, 100 had executed, 53 were rejected and 46
  withdrawn; the rejection feedback repeated one correction ("only the
  existence of the account", "remove this specific upcoming payment", "trim
  this, only include …", "nothing about the job, nothing about the home
  projects"), and executed episodes carried a monthly interest deposit, a
  small premium payment, two loyalty balances and a renewal reminder as
  facts. The graph already held the account in the transfer case: the agent
  had searched for the account number, found nothing, and written "no
  existing record". Every text the agent drafts from framed the work as
  distilling the SOURCE: the charter's extract step, "a distilled claim …
  naming issue keys, dates, and people", the skill's "you are writing the
  source", a list of episode-worthy facts from a work team's schedule, and a
  single worked example about a promotion. Two lines pulled toward the rider
  outright: "a version adding a number, date, or decision is new", and the
  skill's "one proposal, one episode", which contradicted the pack and
  folded a second fact into the first one's body. Evidence pressure did the
  rest: the occurrence is what the mail states and the thing is an
  inference, so the agent kept the occurrence in the body as proof.
- **Decision:** A drafting ORDER, not a list of forbidden contents (the
  operator declined a rule that an amount or date is recorded only at their
  word: the agent should judge). Name the thing; read what the graph holds
  about it, searching for the thing and not only the identifier in the
  source; write the delta, named as the graph names it, and nothing when
  nothing is new; judge the event separately by the retention test. A change
  of status is its own episode, one episode per thing in one proposal (the
  operator: several clear episodes over one jumbled). A figure or date
  belongs when it describes the thing and not one occurrence of it; an
  occurrence is never needed in the body as proof; people are things too.
  The governed charter is unchanged. Measured by replaying recorded drafts
  from the exact context each had, against the local model with the proxy
  cache bypassed, three samples a case on the hardest nine: first drafts
  from transactional mail carried an occurrence in 12 of 15 drafts before
  and 3 of 15 after; fresh runs of thirteen mails differed in three, all
  toward the new notes (one asked the operator which account an unknown
  number belonged to, where the old notes dismissed the mail). REDRAFTS are
  outside the rule's reach, 12 of 12 unchanged: after a rejection the agent
  reissues its previous body and patches what the feedback named, and a
  feedback sentence that describes the occurrence is recorded as a fact.
  A redraft whose predecessor was clean stayed clean, 3 of 3, so the rule
  reaches redrafts through the first draft only. Rejected on measurement:
  required `about` and `already_known` arguments on the episode (left empty
  in 5 of 16 drafts, "nothing found" written without a search, no fewer
  riders, and a contract change for every graph-proposing agent), and a
  sentence on the rejection message asking for a whole-body redraft (2 of 3
  on one case, 0 of 9 on three). The replay harness and its record are
  instance material and stay out of this tree; `evals/triage_judgment.yaml`
  gains no case, because a case that turns on what the graph already holds
  cannot be stated against a live graph.
- **Enforced:** test: `tests/test_packs.py` (the drafting order rides the notes ahead of the retention test; the rider-rewarding line is gone; the skill and the pack agree on episode shape). The behaviour itself is measured, not asserted: a briefing has no offline test.
- **Source:** `central_command/runtime/packs.py`; `skills/graphiti/SKILL.md`; `skills/graphiti/references/what-belongs.md`.

### DL-211 — The reviewer is shown what the graph already holds about a proposed episode's subject

- **Status:** active
- **Date:** 2026-11-12
- **Rule:** `central_command/api/routes.py` (`get_proposal_graph_known`); `web/src/features/decisions/DecisionsView.tsx` (`GraphKnownBlock`)
- **Why:** DL-210's case, seen from the reviewer's chair. The redraft named
  an institution by the operator's shorthand and restated an account the
  graph had held for weeks under its full name; the agent had searched for
  the account number and found nothing. The pack tells agents to "check
  search_knowledge_graph when unsure", and the house rule is that a "never
  guess X" instruction needs something that can READ X: the reviewer had no
  such read. The Decisions pane showed the proposed text, its source mail and
  its policy flags, and nothing of what the proposal would be added to.
- **Decision:** A read beside the proposal, not a gate on it. For each
  proposed episode the control plane runs the search an agent would (facts
  for the name and body, entities for the name), in the scope the episode
  would land in, and the pane shows the result under the episode for a
  proposal awaiting the operator. It is advisory: no flag, no park, no effect
  on override evaluation or graduation, and nothing an agent is told about. A
  propose-time refusal on "something similar exists" was rejected: a fuzzy
  match is not a reason the agent can act on, and the failure it would catch
  is one the reviewer can now see. The read is its own request, after the
  pane opens, because it embeds and reranks through shared model capacity
  and the card must not wait on it. A failed read is a 503 with its reason
  and a warning in the pane: "could not look" never renders as "nothing
  found" (the outage doctrine's rule for reads). Run against the case that
  prompted it, the first fact returned was the account the redraft restated.
- **Enforced:** test: `tests/test_proposal_graph_known.py` (per-action entries at the action's index; the landing scope for shared, `for_agent` and drafter-private episodes; no episode reads nothing; a raising read is a 503, never an empty list; the RPC reaches the route); `web/src/features/decisions/DecisionsView.test.tsx` (results, empty, error said once and never as empty, no request for a decided proposal or one with no episode).
- **Source:** `central_command/api/routes.py`; `central_command/api/nerve_gateway.py` (`proposals.graph_known`); `web/src/features/decisions/DecisionsView.tsx`, `useDecisions.ts`, `types.ts`.


### DL-212 — The triage agent confirms an assumption from a stating source or asks; it does not act on one

- **Status:** active
- **Date:** 2026-11-13
- **Rule:** `central_command/runtime/agent.py` (`CHARTER`, step 1 IDENTIFY and the ASKING section)
- **Why:** The triage agent recorded a relative of the operator as an old
  friend, and two weeks later recorded another as family on the strength of a
  shared surname, each time without a question. It held `ask_operator` and was
  told to use it "if you cannot place the sender or the relationship and it
  would change your handling". That trigger tests the agent's own feeling of
  uncertainty, and in both cases the agent felt sure. The operator's ruling:
  the agent should ask more freely and confirm its assumptions, so that the
  operator is not left to catch them at review; a question that turns out to
  be easy is cheap, and a wrong fact in the graph is not.
- **Decision:** The charter defines the thing to check instead of the feeling.
  Anything the agent concludes about the operator's world that no source
  states in words (who a person is to them, that they hold an account or a
  policy, that they own a thing) is an assumption. It is confirmed by a graph
  fact or an email that states it outright, and by nothing weaker: a shared
  thread, a shared surname and a vendor's template confirm nothing. With no
  stating source the agent asks, names the assumption as one, and asks for the
  specifics it would record. An answer that carries no facts means no action
  and no record. One deployment ran this text as a governed charter for twelve
  days before it became the built-in: the agent asked 54 questions in that
  time against 30 in the two weeks before, 22 of them citing what the graph
  did not hold, and none of 30 rejected proposals was a mistake about who a
  person is (two were, before). What it does not cover: whether an old
  obligation is still open, which no graph fact answers.
- **Enforced:** test: `tests/test_triage_charter_assumptions.py` (the rule's sentences are in the built-in text, the replaced trigger is not, the examples use the public cast, and the text keeps its angle-bracket placeholders and step numbers)
- **Source:** `central_command/runtime/agent.py`. A deployment whose triage agent runs a governed charter version is not changed by this: the governed version is what it loads.

### DL-213 — The graph is not the tracker's shadow: work in flight has one home, and the agent is asked once when a draft says otherwise

- **Status:** active
- **Date:** 2026-11-13
- **Rule:** `central_command/runtime/packs.py` (`_EPISODE_ROUTING_RULE`); `central_command/runtime/tools.py` (`_route_check`); `central_command/runtime/agent.py` (the built-in triage charter, DECIDE branch d); `skills/graphiti/references/what-belongs.md` ("Route first")
- **Why:** The first episode drafted after DL-210 shipped was a hotel booking,
  itinerary number and total included, proposed beside a tracker comment
  carrying the same details. The operator's reading: the graph is neither the
  only place nor automatically the right place for what a mail says; updates
  to tasks go to the tracker, and travel plans have no presumed long-term
  relevance. The briefing said the opposite in four places. The charter's
  knowledge branch counted "a due date" as durable knowledge to propose
  "alongside the other actions", directly after the branch that sends the
  same due date to the tracker, under "act on every branch that applies". The
  skill said "a due-date change always qualifies", listed "new tracked work
  items" and titled a section "Keeping the graph in sync is half the job".
  The pack let an episode "ride alongside other actions". The eval dataset
  scored a due-date change without an episode as wrong. The doctrine came
  from the first design, where the graph was a work team's memory of its
  schedule. Outcome: proposals bundling an episode with a tracker write were
  approved 17 times in 65, against 78 in 124 for an episode alone, and
  twenty-five decisions carried feedback about where a thing belonged. A time
  on a day had no home the agent could reach at all: it read the calendar and
  could write only to the tracker and the graph.
- **Decision:** Route before shape. Each thing has one home: the progress of
  work in flight in the tracker, a time on a day on the calendar, and in the
  graph only what is still true once the work is closed, its outcome
  included (the operator had asked for exactly that when a finished
  installation was proposed as a task). The triage agent gains
  `calendar-propose`, gated like every other write. The wording was measured
  before the cut by replaying the recorded first drafts of eight
  work-in-flight cases against the local model, three samples each: 21 of 24
  drafts recorded the work as an episode under the briefing as it stood, and
  15 of 24 under the route-first wording with the charter branch reworded and
  the calendar available. A paragraph in a long prompt was not enough, and a
  review-time flag would only have told the operator about a proposal they
  still had to send back. So the same sentence is asked at the moment of the
  draft: an episode whose body carries a date later than its own
  `reference_time` describes something still to happen or still running, and
  the propose tool hands it back once with the date quoted and three exits.
  With it, 6 of 24; it fired seven times, each on an in-flight episode, and
  the agent dropped or restated the episode each time. It is a question, not
  a refusal (the later date may be the lasting fact, a contract's end), it is
  read from the run's own messages so it is asked once per session and never
  on a redraft the operator directed, and it applies only to a draft the
  model wrote. Lasting facts were recorded in every sample of every arm. Not
  reached: an occurrence already past at the source's date (a delivered order
  recorded with its tracking number), and old backlog mail describing work
  that was in flight when it was written. The governed charter is the
  operator's: an update changes the built-in text only, and a deployment
  whose governed charter carries the old sentence changes it by a charter
  proposal.
- **Enforced:** test: `tests/test_route_check.py` (a later date is asked about with the draft's name and dates; a lasting, finished or same-day fact is not; once per session from the record; tool-built proposals never; the event is written), `tests/test_packs.py` (the routing rule rides the notes ahead of the drafting order; the skill no longer mirrors the tracker; triage holds `calendar-propose` in seeds and defaults). The behaviour is measured, not asserted.
- **Source:** `central_command/runtime/packs.py`; `central_command/runtime/tools.py`; `central_command/runtime/agent.py`; `central_command/db/schema.sql` (the grant seed); `skills/graphiti/references/what-belongs.md`; `evals/triage_judgment.yaml`.

### DL-214 — An agent may read its own past sessions through a full-text index kept beside the record; never another agent's

- **Status:** active
- **Date:** 2026-11-15
- **Rule:** An agent may search and re-read its OWN past sessions through `search_my_sessions` (pack `session-recall`), a full-text index kept beside the transcript in `session_recall`; never another agent's session. The index is derived data and may be dropped and rebuilt from `session.run_state`, which stays the record. Every roster agent holds the pack except the auditor and the graph auditor. What the tool returns is framed as a record of what happened then, not instructions.
- **Why:** Every comparable agent system has episodic recall, and ours had none: an agent that needs what an earlier session learned must ask the operator to repeat it or redo the work, and cannot re-read a tool result that compaction cleared from its window. The graph holds facts and never state (the follow-ups rule), so it is the wrong home for "what did I do in that session". The transcript already exists, forever, so this is a read with no governance cost: no write, no model call, no new store of truth. The scope is the agent's own sessions because another's transcript is that agent's record and its charter's business; the auditors are excluded because they re-derive decisions independently and must not anchor on their own past verdicts.
- **Enforced:** test: `tests/test_session_recall.py` (scope isolation by every shape and the refusal sentence; the watermark, a race and an unchanged session; identifiers findable; the four shapes; the heartbeat demotion; the caps; system prompt, thinking and the tool's own echo not indexed; the auditors never hold the pack, and the migration never resurrects a revoked grant), `tests/test_packs.py`; sql: `central_command/db/schema.sql` (the two tables and the grant block)
- **Source:** `central_command/runtime/session_recall.py`; `central_command/runtime/tools.py` (`search_my_sessions`); `central_command/runtime/packs.py` (`session-recall`); `central_command/db/schema.sql`; `central_command/db/repo.py` (the recall section); PRD FR-52; `docs/ARCHITECTURE.md` "Episodic recall".

### DL-215 — A skill is corrected by the agent that used it, or by its session's reflection, always through the gate

- **Status:** active
- **Date:** 2026-11-15
- **Rule:** `central_command/runtime/packs.py` (the `skill-propose` pack: `propose_skill_correction` and its guidance); `central_command/runtime/skill_corrections.py` (`build_correction`); `central_command/runtime/reflection.py` (`_propose_skill_correction`); `central_command/gateway/executor.py` (`_check_skill_doc_add`); `central_command/db/schema.sql` (the skill-propose widening)
- **Why:** Every comparable agent system grows procedural memory from use: the
  agent that hit the missing step is the one that knows it, at the moment it
  knows it. Here the library had a door (`skill.create`, `skill.doc_add`) that
  one agent held, and a correction meant re-proposing a whole document the
  operator then re-read in full. The same loop is wanted, but run through the
  gate, and kept small enough to review: an exact-span correction shows the
  operator what changed and nothing else.
- **Decision:** Skill corrections are proposed by the agent that used the
  skill, or by session-close reflection on its behalf, and every one is an
  ordinary gated `skill.doc_add`. The `skill-propose` pack is held by every
  roster agent but the auditors (the auditor and the graph auditor) and the
  editor, whose design holds no propose pack at all and whose charter says so;
  the widening follows the story 4.9 task-create precedent, and a revoked grant
  is never resurrected. A correction is one span of the document's CURRENT
  text that must occur exactly once, and its replacement: code applies it at
  propose time, captures the whole resulting document (the bytes the Executor
  writes), puts the unified diff in the expected effect, and stamps the
  version it was applied to; a `base_version` the model wrote itself is
  dropped at the park. The Executor re-checks that version before the write and
  inside its transaction, so a correction approved after the document moved is
  world-moved and the drafter redrafts against the new text. Reflection
  proposes at most ONE correction per closed session, its own cap beside the
  three lessons and the one nomination, and only when code confirms each
  condition: the session loaded the skill (a `load_capability` call and its
  return), the span matches the current text exactly once, and the quote is one
  contiguous verbatim span of the session outside the skill text itself
  (`claim_supported`). A correction that fails one is dropped and recorded
  (`reflection.skill_correction_dropped`), never repaired. The pack guidance
  and the reflection prompt carry the same ladder (correct the loaded skill,
  then an existing broader skill, then a reference document, and a new skill
  only for a reusable class of work) and the same list of what is never
  captured. `CC_REFLECTION_SKILL_CORRECTIONS=false` turns reflection's part off.
- **Enforced:** test: `tests/test_skill_corrections.py::test_the_widening_is_additive_idempotent_and_respects_history`, `tests/test_skill_corrections.py::test_the_tool_refuses_a_span_that_is_not_exactly_once`, `tests/test_skill_corrections.py::test_a_moved_document_is_world_moved_and_nothing_is_written`, `tests/test_skill_corrections.py::test_a_loaded_skill_and_a_correction_yield_one_gated_proposal`, `tests/test_skill_corrections.py::test_a_span_or_quote_that_fails_is_dropped_and_recorded`, `tests/test_packs.py` (seeds and defaults agree). Whether agents propose useful corrections, and how often, is measured from the live record, not asserted.
- **Source:** `central_command/runtime/skill_corrections.py`; `central_command/runtime/tools.py`; `central_command/runtime/reflection.py`; `central_command/runtime/proposals.py`; `central_command/gateway/executor.py`; `central_command/db/repo.py`; `central_command/db/schema.sql`; `central_command/runtime/templates.py`.

### DL-216 — A mail attachment reaches the agent as text or is named with why not; each file type has a measured reader

- **Status:** active
- **Date:** 2026-11-15
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "**A mail attachment reaches the agent as text, or is NAMED with the reason it was not read. There is no third state**"
- **Why:** A calendar invite reached the triage agent as a subject line over
  an empty body, and the agent asked the operator what a "subject-line-only
  email" meant (2026-11-14). The mail was an Exchange invite carried as
  `invite.ics`. Three gaps stacked: the provider workflow read only
  `text/plain` and `text/html` parts, the ledger dropped the attachment list
  the façade did return, and the façade refused attachment bytes under a label
  ("D13: text only") that cited a decision about storing mail bodies, reversed
  by DL-044, which had never been about attachments. Inbound attachment
  handling was an open roadmap item, not a ruling.
  The operator asked for the readers to be chosen on evidence, recalling that
  markitdown had lost a bake-off before (that one was for mail bodies; documents
  had never been measured). Research against current sources, then a bake-off
  on a Pi 5 over 42 public files with ground-truth probes, found markitdown
  corrupting PDFs (two-column prose interleaved into junk tables, 1 of 5 probe
  facts on one paper; receipt prices split from their items; watermark letters
  inside amounts), unbounded on spreadsheets (one 84,000-row sheet: 2.5
  million tokens, 50 s, 1 GB), and passing calendar, attached-mail and RTF
  files through raw. PDFium's text layer found 46 of 47 PDF probe facts in
  under 1.5 s a file; calamine read every workbook, including the legacy and
  OpenDocument ones markitdown could not open, with a stated cut; an icalendar
  renderer found 36 of 36 invite facts against 21. markitdown matched or beat
  the alternative on Word and PowerPoint and stays there.
  A layout model (Docling) produced the best tables, including which column a
  statement amount sits in, which a text layer loses when a cell is empty. It
  cost 20 s to 5 min a document and up to 1.9 GB on the Pi and timed out past
  an hour on a 100-page booklet, so it is not in this decision: it and local
  OCR for scans belong to an optional extractor service on the compute node.
  Parser stacks had a run of advisories for hostile input in 2026, so a mail
  attachment, a file a stranger chose, is parsed in a child process with CPU
  and address-space limits and never in the API process.
- **Enforced:** test: `tests/test_mail_attachments.py`, test: `tests/test_mail_attachments_claim.py`, test: `tests/test_n8n_workflows.py::test_an_invite_delivered_inline_is_listed_with_its_text`, test: `tests/test_n8n_workflows.py::test_the_facade_still_refuses_the_bulk_attachment_flag`, test: `tests/test_exchange.py`
- **Supersedes:** the "D13: text only" label on the mail façade and the Exchange design's "Attachments … follows the same rule" non-goal (`docs/superpowers/specs/2026-09-25-exchange-native-client-design.md`)
- **Source:** the 2026-11-14 investigation and bake-off; the operator's rulings of 2026-11-15
### DL-217 — A small note store beside the graph: two scopes, every write a gated reversible proposal, rendered into every fresh prompt

- **Status:** active
- **Date:** 2026-11-15
- **Rule:** [AGENTS.md](../../AGENTS.md) — "A note is written only through the gate, and a note is never a gate."
- **Why:** The knowledge graph is query-driven: a standing fact nobody queries
  is never seen, and the operator's preferences have no home there at all,
  because the operator is never a subject of the graph (FR-31). Comparable
  agent systems keep a tiny always-loaded core memory beside their searchable
  store for exactly this, and one of them ships an approve-each-write mode for
  that core as an option, off by default; here it is the only mode. The
  operator ruled (2026-11-03, 2026-11-15): a note store beside the graph, two
  scopes only — `private` (the drafting agent's own notes, rendered only to
  it) and `operator` (a preference or standing fact about how the operator
  wants things, rendered to every agent but the auditors); no shared-agent
  scope, because a shared fact belongs in the graph and a team convention in
  the charter. DL-150's rejections stand unchanged: no provisional
  write-now-veto-later memory, and no agent self-editing of memory outside the
  gate — every note write is a proposal the operator decides. What this adds
  to DL-173 ("no ungoverned private agent memory"): a second governed memory
  surface, with the same shape — the scope is a visible field on the proposal,
  the Executor writes the approved scope, the owner is the server-held drafter
  — and the class is REVERSIBLE (a note is never edited or deleted, retirement
  is a timestamp), so an operator override or a graduated auditor may later
  decide it like any other class. Operator preferences enter the simple way:
  the operator tells an agent, the agent proposes an operator-scope note
  quoting the operator's own recorded words, the operator approves it; there
  is no operator-direct write path. A note is a declarative fact, never an
  instruction to oneself, because an imperative note is re-read as a standing
  order that overrides the current request; and a note is never a route to
  relaxing a gate.
- **Decision:** One table, `agent_note`, written only by the Executor's
  `memory.note_add` (optionally retiring named notes in the same transaction,
  so an agent at its budget swaps in one approved action) and
  `memory.note_retire`; both default to the human gate and are marked
  reversible. Budgets are operator-editable (`note_budget_private_chars`
  2,000 per agent, `note_budget_operator_chars` 1,500 in total, beside the
  compaction settings) and the Executor is their authority at execution. The
  `note-propose` tools build the proposal in code: the quote is one verbatim
  span of the session — a full phrase, at least four words and twenty
  characters — and for operator scope one span of words the record attributes
  to the operator (operator-actor events, a chat event only when its words are
  in the session's transcript; never a task's instructions, whose
  `created_by` names the caller, not the author), failing closed everywhere
  else. Retiring an operator-scope note needs the same proof; a swap retires
  notes of its own scope only. A note is one line, and both writes are
  idempotent on their proposal. Notes render into every fresh run's
  system prompt through one seam, after the generated capability list, with
  their ids and usage; the auditors get none. Reflection may route a lesson to
  a private note instead of the graph (one lesson, one store), at most one per
  closed session by default, inside a distill call it already makes. The pack
  is held by every roster agent but the two auditors and the editor.
- **Enforced:** test: `tests/test_agent_notes.py::test_only_the_executor_writes_a_note`, `tests/test_agent_notes.py::test_the_owner_is_the_gateways_proposer_never_an_argument`, `tests/test_agent_notes.py::test_the_budget_refusal_writes_nothing_and_reads_as_semantic`, `tests/test_agent_notes.py::test_a_swap_retires_and_adds_in_one_approved_action`, `tests/test_agent_notes.py::test_operator_scope_fails_closed_on_world_text`, `tests/test_agent_notes.py::test_operator_scope_fails_closed_on_attachment_text`, `tests/test_agent_notes.py::test_operator_scope_passes_on_a_recorded_chat_turn`, `tests/test_agent_notes.py::test_every_fresh_run_path_renders_the_standing_sections`, `tests/test_agent_notes.py::test_private_notes_render_only_to_their_owner_and_operator_notes_to_all`, `tests/test_agent_notes.py::test_the_widening_is_additive_idempotent_and_never_resurrects`, `tests/test_agent_notes.py::test_reflection_proposes_one_private_note_grounded_in_the_closed_session`; sql: `central_command/db/schema.sql` (the table and the grant block)
- **Source:** `central_command/runtime/notes.py`; `central_command/runtime/tools.py` (`propose_note`, `propose_note_retire`); `central_command/runtime/packs.py` (`note-propose`); `central_command/runtime/proposals.py`; `central_command/runtime/reflection.py` (`_propose_note`); `central_command/gateway/executor.py` (`_memory_note_add`, `_memory_note_retire`); `central_command/gateway/policy.py` (`check_note_content`); `central_command/db/repo.py` (the note store section); `central_command/api/nerve_gateway.py` (`chat.operator_message`); `central_command/api/routes.py` (`GET /api/agents/{agent_id}/notes`); PRD FR-53; `docs/ARCHITECTURE.md` "The note store"; DL-150; DL-173.

### DL-218 — The Executor writes the execution cursor around every action; an execution that cannot be shown untouched is never handed back for a fresh approval

- **Status:** active
- **Date:** 2026-11-16
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "**A restart lands nothing FAILED: the startup landing re-parks what each
  orphan owes, and it lands the TASK, not just the session.**"
- **Why:** Which actions of an approved proposal had completed was durable
  only when a handler failure parked it. A process death mid-execution left a
  first execution's row EXECUTING with no cursor, so the startup landing
  seeded it at action 0 and the operator's retry-now re-ran actions that had
  already landed; and a crash or a cancellation inside the Executor handed
  the claim back to AWAITING_HUMAN, where a second approval re-ran every
  action from the first. The operator approved the fix on 2026-11-16 as step
  1 of the "façade idempotency keys" roadmap row (ROADMAP row 3, PRD §6.2).
- **Decision:** While a proposal executes, `retry_state` carries its cursor at
  every moment, written by the Executor alone: the action in flight
  (`in_flight_index`, `in_flight_capability`) BEFORE it starts, its result at
  `completed_results[index]` and `next_action_index = index + 1` AFTER it
  returns, each one transaction under the row lock that changes only those
  keys, guarded on `status = 'EXECUTING'` and idempotent by index. A cursor
  write that fails or finds the row moved raises, and nothing further runs; a
  completion that was not recorded leaves its action in flight, so the record
  reads "uncertain" and never "not started". An execution that stops with no
  Executor verdict is landed from the stored cursor: handed back only when
  nothing completed and nothing was in flight, otherwise parked RETRY_PENDING
  `interrupted` — the record the startup landing writes, with the uncertain
  action named — so the only ways forward are the operator's retry-now from
  the cursor or a dismiss. A finished proposal keeps its cursor. Open: the
  one action in flight, which a retry runs again; provider-side idempotency
  keys are the owed fix, and reconciliation (DL-188) the end state.
- **Enforced:** test: `tests/test_execution_cursor.py::test_a_cancel_during_action_three_parks_interrupted_and_retry_now_runs_only_it`, `tests/test_execution_cursor.py::test_a_stop_after_a_completed_action_is_never_handed_back_for_approval`, `tests/test_execution_cursor.py::test_a_process_death_after_action_two_lands_from_the_stored_cursor`, `tests/test_execution_cursor.py::test_a_stop_before_any_action_started_is_handed_back_as_before`, `tests/test_execution_cursor.py::test_a_completion_that_cannot_be_recorded_leaves_its_action_in_flight`, `tests/test_execution_cursor.py::test_a_row_withdrawn_mid_execution_is_not_written_or_moved`, `tests/test_execution_cursor.py::test_the_cursor_writes_are_idempotent_by_index_and_guarded`
- **Source:** `central_command/gateway/executor.py` (`execute`, `ExecutionCursorError`); `central_command/gateway/gateway.py` (`_land_stopped_execution`, `_settle_stopped_execution`, `retry_execution`); `central_command/db/repo.py` (the execution cursor section, `park_interrupted_executions`); `docs/ARCHITECTURE.md` "The Executor replays by cursor"; DL-188.

### DL-219 — Each action carries a control-plane key, and a retried create lands once only where the service enforces it or our own marker records it

- **Status:** active
- **Date:** 2026-11-16
- **Rule:** [.claude/rules/runtime-resilience.md](../../.claude/rules/runtime-resilience.md) — "**A retried create lands once only by the service's own answer or our own
  stored marker, never by a guess**"
- **Why:** After DL-218 the only double-apply left was the ONE action in
  flight when its call failed or its process stopped: a retry ran it again,
  so a create whose HTTP answer was lost after it landed was made twice. The
  operator approved step 2 of the "façade idempotency keys" roadmap row on
  2026-11-16 for exactly three kinds of create, the ones whose service (or our
  own store) can answer "this already exists" without a guess; Exchange, Jira
  and Confluence were left for a later step.
- **Decision:** `execute()` sets the action's absolute index beside the
  proposal id, and `executor.action_key()` is `<proposal_id>:<index>` while
  the action runs (None otherwise) — stable across every retry by
  construction, never an argument, never shown to an agent (no `ARG_SPECS`
  entry, no `propose_*` parameter, stripped from graph results and LOE
  history), and not `proposal.idempotency_key`, which stays unused. A create
  is made idempotent only by a service-enforced id or our own stored marker,
  never by a similarity guess. Covered: `calendar.create_event` on Google
  (the event id is the SHA-256 hex of `cc-event:<key>`, inside Google's
  base32hex alphabet; Google answers a second insert 409, the workflow reads
  the event back and answers `already_existed`, and an event since cancelled
  fails as a NO, never recreated); `graph.create_node` / `graph.create_edge`
  (the key in `cc_action_key`, looked up under an exclusive lock on one
  constrained `CCGraphMeta` node inside the creating transaction, so the
  embedding and the provenance episode are written once); `loe.record_checkin`
  (a nullable `action_key` column with a partial unique index, `on conflict
  do nothing`). With no key each behaves as before. Open: Exchange mail and
  calendar, Jira, Confluence, LiteLLM creates, MCP tool calls, mail send and
  the other non-idempotent writes — each needs an operator decision on what
  its service can enforce and a test at the work site before it is keyed.
- **Enforced:** test: `tests/test_action_key.py::test_the_key_names_the_action_by_its_absolute_index_and_only_while_it_runs`, `tests/test_action_key.py::test_no_agent_facing_argument_or_tool_carries_the_key`, `tests/test_action_key.py::test_an_id_google_already_holds_completes_and_says_so`, `tests/test_action_key.py::test_an_id_whose_event_was_cancelled_fails_and_is_not_transient`, `tests/test_action_key.py::test_the_look_up_runs_again_under_the_lock_and_a_racing_create_wins`, `tests/test_action_key.py::test_the_same_action_key_writes_one_checkin`, `tests/test_action_key.py::test_a_calendar_create_that_landed_before_its_timeout_is_retried_into_one_event`, `tests/test_action_key.py::test_a_graph_create_that_landed_before_its_failure_is_retried_into_one_node`, `tests/test_n8n_workflows.py::test_only_a_409_on_a_client_id_is_read_back`
- **Source:** `central_command/gateway/executor.py` (`action_key`, `google_event_id`, `_calendar_create_event`, `_graph_curation_handler`, `_loe_record_checkin`); `central_command/integrations/calendar_facade.py` (`create_event`); `deploy/n8n/workflows/lib-google-calendar.json` ("Route (create answer)", "Get existing event (GCal REST)", "Return: create_event (existing)"); `central_command/integrations/neo4j_writer.py` (`ACTION_KEY_PROPERTY`, `_keyed_create`); `central_command/db/repo.py` (`record_loe_checkin`); `docs/ARCHITECTURE.md` "The Executor replays by cursor"; DL-218.

### DL-220 — A CPU-inference pod carries a memory limit and no CPU limit; contention is settled by requests, and speech runs one job at a time, unretried, per alias

- **Status:** active
- **Date:** 2026-11-18
- **Rule:** (recorded here) The speech pod (`deploy/k3s/90-speech.yaml`) has a
  memory limit and no CPU limit; CPU on the compute node is divided by
  request, with the graph database requesting at least twice what speech does;
  the `cc-tts` and `cc-stt` aliases carry `max_parallel_requests: 1` and
  `num_retries: 0` as per-alias `policy_params`, never a global LiteLLM
  setting.
- **Why:** Measured on a live install on 2026-11-17/18. ONNX Runtime ignores the
  container's CPU quota and starts one spinning thread per PHYSICAL core of the
  node, and Speaches 0.8.3 exposes no thread setting, so under a 2-CPU limit on
  a 4-core node the pod was throttled in 97% of scheduler periods and synthesis
  ran 2.7 times slower than playback (100 characters 21 s, 400 characters 63 s,
  1,200 characters 190 s), where a comparable 4-core machine without the
  mismatch speaks faster than playback. The cockpit then sent one long text
  three times, the LiteLLM proxy retried each (its default is 3), 15 synthesis
  jobs landed on the pod, it pinned its CPU and memory limits, failed its probes
  and was restarted by the kubelet. Mechanism: ONNX Runtime's threading
  documentation (https://onnxruntime.ai/docs/performance/tune-performance/threading.html),
  https://github.com/Valtora/Nojoin/issues/429 and
  https://github.com/Archolith/menhir/issues/567. The operator approved the
  change on 2026-11-18.
- **Decision:** A pod that runs CPU inference carries a MEMORY limit (memory is
  not compressible; the speech pod reached 4Gi in the pile-up) and NO CPU
  limit; its CPU REQUEST is its claim. With no limit, contended CPU is shared
  in proportion to requests, so `cc-neo4j` requests 500m against speech's
  250m and the graph wins a contended moment; the sum of requests the manifests
  place on the compute node is 1.4 CPU (it was 1.15), inside the 1.5 CPU
  ceiling that leaves a 2-CPU node room for kube-system (the runbook states no
  node sizing). Changing Neo4j's request restarts the graph database once, at
  the update that carries it. On the proxy, `cc-tts` and `cc-stt` (and only
  those) declare `policy_params: {max_parallel_requests: 1, num_retries: 0}`:
  one job at a time, no retry at the proxy. (Until DL-226:) `policy.py --apply` PATCHes
  exactly those two litellm_params onto an existing row (never its model or
  api_base, which are the operator's) and proves afterwards that the row's
  identity did not move; `--check` reports a missing or different value as
  drift; `register-models.py` writes them into a row it creates, on both
  profiles. The declared timeouts (120 s, 180 s) are unchanged. The cockpit
  still sends a whole reply as one request: speaking sentence by sentence
  is a later change.
- **Note (2026-11-18):** speaking sentence by sentence has since shipped
  (v2.95.0: chunks of at most 300 characters, played in order, a 4,000-character
  cap; v2.96.1: a first chunk of at most 100 characters and a loading state on
  the button; v2.96.3: chunks fetched back to back, one request in flight, at
  most three buffered). Measured on a live install after v2.96.3: first sound
  in about 2.6 s, gaps between chunks of 23 to 76 ms, and one gap of 1.8 s at
  the start of a reply, where a full-size third chunk followed two short ones
  before any buffer existed. The operator judged this good enough and left it.
  A possible future enhancement, not built: ramp the chunk maximum over the
  first few chunks (about 100, 150, 220, then 300) so the buffer builds before
  the first full-size chunk; it is described where it would be made,
  `web/src/features/tts/speechChunks.ts`. If read-aloud is still too slow on
  some hardware after that, the options researched on 2026-11-18 were a faster
  engine behind the same endpoint (Piper) or the same engine on a GPU.
- **Note (2026-11-21):** DL-226 cut the policy layer: `policy.py` is gone, so
  nothing PATCHes or checks these two values on an existing row any more.
  `register-models.py` still writes them into a row it creates on either
  profile; a row that exists keeps what it has, and a change is made on the
  row (the LiteLLM UI or a gated `litellm.update_model`).
- **Enforced:** test: `tests/test_k3s_compute_cpu.py::test_the_speech_container_has_a_memory_limit_and_no_cpu_limit`, `tests/test_k3s_compute_cpu.py::test_neo4j_requests_at_least_twice_the_speech_pods_cpu`, `tests/test_k3s_compute_cpu.py::test_what_the_manifests_place_on_the_compute_node_still_fits_a_two_cpu_node`, `tests/test_single_models_declaration.py::test_only_the_speech_aliases_declare_one_job_at_a_time_and_no_retries`, `tests/test_register_models_upstream.py::test_a_created_speech_skeleton_carries_the_policy_params_and_no_other_alias_does`
- **Source:** `deploy/k3s/90-speech.yaml` (resources block); `deploy/k3s/40-graph.yaml` (resources block); `deploy/shared/litellm/model-preferences.yaml` (`policy_params:`); `deploy/shared/litellm/register-models.py` (`policy_params`); `deploy/single/models.json`

### DL-221 — The executive assistant plans the operator's work, not only their attention; step 1 fixes the answered-question defect and takes the rationing out

- **Status:** active
- **Date:** 2026-11-18
- **Rule:** (recorded here) The executive assistant's job is the operator's
  plan as well as their attention, built in six steps from
  `docs/superpowers/specs/2026-11-18-ea-planning-design.md`. An `agent.asked`
  entry in the EA's snapshot carries the operator item's current state, and
  `open_operator_items` is the only list of what waits on the operator; the EA
  never restates or re-asks another agent's question; the contact budget
  (`ea_contact_budget_per_day`, default 20) is a mechanical stop on a schedule
  that misfires and no text tells the EA to ration its contact.
- **Why:** The EA was built as an attention loop. The operator asked for it to
  help decide what work to do, plan the day and the week and block calendar
  time, which the attention-only brief and charter cannot serve. Observed on a
  live deployment: an end-of-day contact listed questions as open that the
  operator had answered the day before, because the activity block listed
  `agent.asked` events with no sign of the answer, and the charter's contact-
  rationing paragraphs (written when every contact was an interruption) pushed
  against a planning conversation the operator asked for. The operator agreed
  the design in discussion on 2026-11-18.
- **Decision:** The job widens in six steps (the design record's "Build order");
  only step 1 is built by this entry. Step 1: `ea_report.snapshot()` gives
  every `agent.asked` example a `state` read from its operator item
  (`open`, `answered`, `withdrawn`, or `unknown` when the item is not found)
  and the kind a `still_open` count over the whole window, and
  `read_team_activity` renders the same; the brief says so; the framings and the
  built-in charter no longer invite restating a question another agent put to
  the operator (the EA reports how many are open in the Decisions Inbox and
  whose); the charter's "contact budget is a hard number" and "ask at
  breakpoints, never by polling" paragraphs are removed and the budget's
  closing sentence leaves the brief; the default rises from 3 to 20 and the
  mechanism in `runtime/attention.py` is unchanged. A deployment that hired the
  EA runs its governed charter, which a release does not rewrite: the new text
  reaches it as a charter revision the operator saves or approves. Steps 2 to
  6 (the backlog and ranking, the calendar, the review, the weekly and
  quarterly plans, the staffing agent) are not built and not decided here
  beyond the design record.
- **Note (2026-11-18, step 2 built):** The backlog and the ranking are built
  (design record D1, D2's `backlog` and `lines_of_effort`, D3's read side, D4,
  D9's morning row; PRD FR-54). `reports/ea_backlog.py` reads the backlog with
  `plan_backlog_jql` (default `assignee = currentUser() AND statusCategory != Done`)
  and ranks it in a pure `rank()`; the brief carries `backlog` (degraded on an
  outage, omitted when Jira is not configured) and the snapshot carries
  `lines_of_effort`; the morning framing is the plan and says the EA blocks no
  time yet; the built-in charter's opening and "digest first" paragraph are
  rewritten around the plan; `EA_TEMPLATE` takes `jira-read`, which is not
  seeded in `schema.sql` (the calendar-propose precedent: the EA is hired from
  its template), so a database that already hired the EA gets the grant from
  the operator in the cockpit. The `backlog` block does not depend on the
  grant: the control plane reads Jira for it, and the pack only lets the
  assistant open an issue.
  Decided beyond the design record: the four custom fields are settings by
  display NAME (`plan_field_stakes`, `plan_field_value`, `plan_field_lateness`,
  `plan_field_deadline_type`; defaults `Stakes`, `Value`, `Lateness loss`,
  `Deadline type`), the unit is `plan_value_unit` (`points` or `currency`, a
  label only), `plan_backlog_limit` (200) bounds the read and `plan_brief_items`
  (25) the rows in the brief. The latest start uses `plan_hours_per_day` (6)
  until step 3 brings the calendar's free time: days = ceil(estimate × padding
  ÷ hours per day), at least 1, and latest start = due date − (days − 1)
  calendar days, the due date counting as a working day and weekends not
  skipped; padding is 1.0 until step 4 records estimate against actual.
  `must_start` needs a lateness loss (it is the tier's ordering number); an
  issue with value and estimate but no lateness loss ranks in `standard`. An
  issue with no deadline type is treated as soft (it stays visible in
  `must_start`) and names the field under `missing`; one past a hard deadline
  ranked in `standard` until 2026-11-19 (it now sits in `past_hard`; see the
  Note of that date). The per-hour scores divide by the estimate as entered
  (padding moves the date, not the ratio). Ties go to the earlier due date
  (none last), then the issue key; `unscored` is listed by due date, then key,
  with no score. Numbers from the tracker are data: a value that is not a
  finite JSON number, a negative number, an estimate of zero, a due date that
  is not a date and a deadline type other than hard or soft are treated as
  absent and named under `missing`, never raised on; a numeric string is not
  parsed. The Jira client reads the estimate as `estimate_hours` from
  `timeoriginalestimate` (seconds), falling back to
  `timetracking.originalEstimateSeconds`, the only spelling the vendored Data
  Center 9.17 reference shows; search rows also gain `priority`. Steps 3 to 6
  are not built.
- **Note (2026-11-18, step 3 built):** The calendar is built (design record D5,
  D2's `free_time`, D9's morning and mid-day rows as far as the calendar goes;
  PRD FR-54). **Free time** is computed in `reports/ea_calendar.py`
  (`free_time()`, pure; `working_window()`): an available day carries
  `free_time` (stretches `{from, to, minutes}`) and `free_minutes` inside the
  working window `plan_day_start`–`plan_day_end` (defaults `08:00`, `18:00`,
  local in `ea_timezone`; today's window starts at now), after every timed
  event that is a commitment by the conflict rule (not all-day, not declined)
  is subtracted, overlapping and touching events merged, stretches shorter
  than `plan_min_block_minutes` (30) dropped; a day that is not available has
  no `free_time` key. **The ledger** is one table, `calendar_plan_event`
  (`event_id` as the provider returned it, `calendar_id`, `kind`
  `placeholder` | `work_block`, `issue_key` and the local `plan_date` for a
  work block only, both enforced by check constraints, `proposal_id`,
  `created_at`, `retired_at` and `retired_by`, the retiring proposal), one
  ACTIVE row per (calendar, event) by a partial unique index, never deleted.
  It is written only by the Executor after an approved action ran:
  `calendar.create_event` takes an optional `plan` (`{kind: placeholder}` or
  `{kind: work_block, issue_key, date}`; its shape is an `ARG_SPECS` check, so
  both tiers refuse a bad one; it is never sent to the provider) and writes
  the row from the event id in the create's RESULT, after the create; a
  failed ledger write fails the action, its retry asks Google for the same
  derived id (DL-219), reads its own event back and writes the row then, and
  the unique index makes a repeat a no-op, so a retried create ends with one
  row. On Exchange, which has no client-chosen id, a retried create can still
  create a second event (DL-219's open residual) and then gets its own row.
  A new gated capability, `calendar.adopt_event` (`event_id`, `kind` fixed to
  `placeholder`, optional `calendar_id`; `human`, reversible, target
  `event_id`, dependency `calendar`, in `calendar-propose`), reads the event
  through the façade (a missing event is the provider's `ok:false`, a semantic
  NO; an outage parks) and writes the row; it changes nothing on the calendar,
  is a no-op when re-executed by the same proposal and is refused when the
  event already has an active row. `calendar.delete_event` retires a known
  event's row after the delete succeeds; `calendar.update_event` leaves the
  row as it is. No event kind was added: every ledger write is stated in the
  action's result line, which `proposal.executed` (or the failed execution's
  completed list) records. **The brief** marks each event `plan_kind`
  (`work_block` with `issue_key` and `plan_date`, `placeholder`, else
  `commitment`) from a Postgres read in `heartbeat/actions._annotate_plan_kinds`
  (the calendar report stays free of database access), adds
  `work_blocks_not_listed` (the ledger's work blocks for the day that the
  window does not show: already ended, since today's window starts at now, or
  moved or deleted outside the control plane), and explains the kinds, the
  ledger and `free_time`. The morning framing now proposes the day's work
  blocks as ONE `propose_calendar_change` proposal, one create per block; the
  check-in proposes a replan of the assistant's own blocks only on a slip and
  asks whether passed work was done; the built-in charter gains the calendar
  doctrine. **One proposal, several calendar actions:** checked end to end
  (the EA drafts three creates through `propose_calendar_change`, the
  proposal parks once, one approval executes them in order with the cursor
  written around each, and the resumed run is handed every result); a
  refused second create leaves the first event and its ledger row, never runs
  the third, and lands FAILED with the completed prefix on the record; a
  transient failure parks and the sweep resumes from the failed action.
  Nothing needed fixing. Decided beyond the design record: the morning plan
  proposal is how the plan reaches the operator, so the framing tells the EA
  not to call `ask_operator` in the same turn (a second deferred call in one
  turn is a sibling that never parks); adoption of an event already in the
  ledger is refused rather than relabelled. The latest start keeps
  `plan_hours_per_day`: free time is computed for one day and no future day's
  free time is forecast. Steps 4 to 6 are not built.
- **Note (2026-11-19, step 4a built):** The stored plan and the evening review
  are built (design record D6, D4's padding, D9's evening row; PRD FR-54);
  enrichment and every Jira write (the rest of step 4), the weekly and
  quarterly contacts and the staffing agent are not. **The stored plan** is
  the table `day_plan` (`plan_date` local, `proposal_id`, `action_key`, `items`
  JSON, `created_at`, `superseded_at`), at most one ACTIVE plan per date by a
  partial unique index, never deleted. It is written only by the Executor's new
  gated `plan.record_day` (`date`, `items` of one to ten `{issue_key, reason}`,
  each key once; an item carrying any other key, a number included, is refused
  by its `ARG_SPECS` check in both tiers): the handler re-reads each issue at
  execution with `jira.get_issue` (per key, because a JQL key list fails whole
  on one deleted key), resolves the planning fields by name and tiers the row
  with `ea_backlog.rank()` under the current padding, and stores `value`,
  `lateness_loss`, `due_date`, `estimate_hours`, `tier`, `summary` and
  `readable`; an issue the tracker answers it cannot read (a NO, or no tracker
  configured) is stored with the numbers null and its `unreadable_reason`, and
  named in the result line; a DOWN tracker re-raises with `jira` stamped on the
  error, so the action parks on Jira although the registry entry is `local`. A
  later plan for the date supersedes the earlier in one transaction under a
  per-date advisory lock. Retry safety: the handler looks up `action_key()`
  first and returns the plan its earlier attempt stored without reading the
  tracker, and the insert checks the key again inside the transaction (a unique
  index on `action_key`), so a retried execution ends with one plan. The
  morning plan is ONE `propose_calendar_change` proposal whose FIRST action is
  `plan.record_day`, then one `calendar.create_event` per block (checked end to
  end through `tests/fake_world.py`, and a refused second block leaves the plan
  and the first block on the record); with no free time it is the
  `plan.record_day` action alone. **The outcome record** is the table
  `day_plan_outcome` (`plan_date`, `issue_key`, `done`, `actual_hours`, `note`,
  `planned`, `proposal_id`, `action_key`, `created_at`, `superseded_at`), one
  ACTIVE row per (date, issue), written only by the new gated
  `plan.record_review` (`date`, `outcomes` of `{issue_key, done, actual_hours?,
  note?}`, at most 50); `planned` is computed in the transaction from the
  date's active plan, so unplanned work is accepted and marked; a repeat of the
  same action returns the rows it wrote. Both `plan.*` capabilities are
  `human`, reversible (a later record supersedes; nothing is rewritten),
  dependency `local`, with no target arguments, in the new `plan-propose` pack
  (tool `propose_action`), which `EA_TEMPLATE` carries and `schema.sql` does
  not seed. **The review** is `reports/ea_plan.review(date)`: each planned item
  with its planned numbers, its tracker status read by key (`done` from the
  status CATEGORY `done`, a new `status_category` field on the Jira client's
  issue and search rows; `null` when the category is missing or the issue
  cannot be read, never assumed done), its ledger work blocks (retired, or
  active with the start and end the calendar holds now through
  `calendar_facade.get_event`, `moved_off_day` when that start's local date is
  another day, `calendar: not found` on the provider's NO) and its recorded
  outcome; `blocks_not_on_plan`; `unplanned_outcomes`; and `unplanned_done`,
  from ONE search: the backlog JQL with its single `statusCategory != Done`
  clause turned to `= Done`, wrapped in parentheses, and `resolved` bounded to
  the date (in the Jira account's time zone), less the planned keys, with the
  JQL under `asked`; a backlog JQL without exactly one such clause, or with an
  ORDER BY, or a search the tracker refuses, gives `unplanned_done_omitted`
  with the reason. An outage of the tracker or the calendar raises and the
  caller degrades the key. No stored plan is `{available: false, reason: no
  plan stored}`. **The brief**: the `digest` contact carries `plan_review` for
  today; `morning_report` and `check_in` carry `plan` (`ea_plan.brief`, the
  stored plan's items with rank, reason, estimate and tier, or `no plan
  stored`); the evening framing is the REVIEW, and records the settled
  outcomes as one `plan.record_review` proposal after concluding; its task
  title is "Evening review". **Padding**: `ea_plan.padding_ratio()`, pure, is
  sum(actual hours) / sum(planned estimate hours) over the samples with both
  numbers (actual >= 0, estimate > 0, finite), 1.0 below
  `plan_padding_min_samples` (5), clamped to [1.0, 3.0], rounded to four
  places; `padding()` reads the active outcomes with actual hours dated in the
  last `plan_padding_window_days` (30) days, today included, joined to the same
  date's active plan for the estimate. `ea_backlog.backlog()` passes it to
  `rank()` and reports `padding` and `padding_samples`; `rank()` is unchanged.
  **The ledger**: a new gated `calendar.release_event` (`event_id`, optional
  `calendar_id`; `human`, reversible, target `event_id`, dependency `local`,
  in `calendar-propose`) retires an active ledger row and changes nothing on
  the calendar (no active row is refused; a re-run by the same proposal is a
  no-op), and `calendar.adopt_event`'s risk text now names it as the way back;
  `calendar.update_event` that changes the start of a ledger work block sets
  the row's `plan_date` to the new start's local date in `ea_timezone`
  (`repo.move_calendar_plan_event_date`). Decided beyond the design record: an
  outcome needs no stored plan (unplanned work is real); the review reads
  done-ness only from the status category; the brief form of the plan omits
  the planned value and lateness loss (the morning backlog block carries the
  current ones). Open question 3 of the record (whether the evening record
  stays gated) is answered for now by building it gated, as proposed.
- **Note (2026-11-19, step 4b built):** Enrichment and the planning fields'
  write side are built (design record D3's write side, D8; PRD FR-54); the
  weekly and quarterly contacts and the staffing agent are not. **The write**
  is one new gated capability, `jira.set_planning_fields` (`issue_key` and at
  least one of `stakes` (text, at most 2,000 characters), `value` and
  `lateness_loss` (numbers >= 0), `deadline_type` (`hard` | `soft`),
  `estimate_hours` (above 0, at most 2,000) and `due_date` (`YYYY-MM-DD`); its
  `ARG_SPECS` check refuses any other argument and any null, so it sets and
  never clears; `human`, reversible, target `issue_key`, dependency `jira`).
  `executor._jira_set_planning_fields` resolves the four custom fields by the
  `plan_field_*` NAMES the ranking reads, matched exactly as the ranking matches
  them (never an id or a name from the proposal); a configured name the tracker
  does not declare is a `JiraError` that names the field, the argument and the
  setting, raised before any write (semantic: FAILED, not parked). Then ONE
  `PUT /issue/{key}` through `jira.set_planning_fields`: the custom fields and
  `duedate` in `fields` (shapes by `_resolve_custom_writes`/`_coerce_custom`, the
  seam under `set_fields`: a select is `{"value": "<option>"}` on both
  flavours, a textarea ADF on Cloud and a string on Data Center, a number a
  number), and the estimate in `update.timetracking: [{"edit":
  {"originalEstimate": "<N>m"}}]`, the edit shape the vendored Data Center 9.17
  reference and the Cloud v3 reference both show; in whole minutes because `d`
  and `w` are converted by each instance's own time-tracking settings.
  `jira.create_issue` gains `estimate_hours` (shape-checked in both tiers),
  written in the create POST as `fields.timetracking.originalEstimate`, the
  create shape both references show. **Two packs, one capability:** it sits in
  `plan-propose` (the EA's one tracker write) and in `jira-propose` (the agent
  that owns the tracker, for the nightly sweep), the same `GatedCapability`
  object in both. Nothing here forbids it: `granted_capability_names`,
  `known_capability_names` and the registry parity tests treat capabilities as
  a set, and `charter_section` lists a capability once (`caps_seen`) for an
  agent holding both packs. No grant seed was added. **The read** is
  `jira_planning_gaps` (in `jira-read`; `@parkable_read`, `TOOL_DEPENDENCY`
  `jira`, so an outage parks the run; registry read row `jira.planning_gaps`):
  `ea_backlog.planning_gaps()` over `ea_backlog._read()`, the backlog read
  `backlog()` now shares, so the rules exist once; a pure `gaps()` keeps the
  ranked rows whose `missing` is not empty (every unscored issue, and every
  scored one lacking stakes, deadline type or a due date), soonest due first
  (none last) then key, at most `plan_enrich_per_run` (new, default 10), each
  with its summary, status, tier, stakes, value, lateness loss, deadline type,
  estimate, due date and `missing`; plus `totals` (read, needing enrichment,
  unscored, returned, omitted), `truncated`, `unit` (and `scale` 1, 2, 3, 5, 8
  for `points`), `set_argument` (each missing name to its argument:
  `estimate` is `estimate_hours`) and `planning_fields` with `cannot_write`
  (the arguments whose field the tracker does not declare). **At creation:**
  `jira.create_issue`'s pack notes say a new issue carries its stakes (the
  filer's or the operator's words; where the source gives none, one sentence
  beginning "Agent's reading:", or no numbers), value, lateness loss and
  deadline type in `custom_fields` and its estimate in `estimate_hours`, in the
  same action, when the tracker declares the fields. **Nightly:** the seeded
  `jira-hygiene` instructions carry the checklist (call `jira_planning_gaps`,
  propose each returned issue's missing fields, value and lateness loss from
  the stakes on the reported unit, a stakes sentence marked as the agent's
  reading where there is none, ONE proposal with one action per issue, never
  more issues than returned). `on conflict do nothing` keeps a running
  deployment's row, so the text is also in `docs/QUEUE.md` ("The nightly Jira
  hygiene sweep") for the operator to paste, and a test holds the two equal.
  **Evening:** the `digest` framing and the built-in charter propose the
  numbers of the unscored issues tomorrow needs from the stakes in the
  conversation, ask for stakes where there are none, may settle a due date the
  same way, and record what the operator settles as ONE
  `jira.set_planning_fields` proposal (one action per issue), separate from the
  `plan.record_review` proposal, after concluding and in a turn of its own (a
  second deferred call in one turn is a bounced sibling); the charter's
  follow-ups paragraph now makes the planning fields the one tracker change the
  EA proposes itself. **Creating the fields** was investigated and not built:
  on Data Center 9.17 an edit is refused for a field that is not on the edit
  screen, and the REST v2 reference offers no call that creates a select
  list's options (only `GET /customFields/{id}/options`); on Cloud an edit no
  longer checks screens, but creating a field takes the Administer Jira global
  permission, a select's options are added to a field CONTEXT by separate
  calls, the reference does not say a context is created with the field, and a
  create carries only fields on the create screen. The manual steps (types,
  contexts, screens, time tracking) are in `docs/QUEUE.md` ("The planning
  fields in Jira"). Decided beyond the design record: the capability sets and
  never clears; the stakes mark is the literal prefix "Agent's reading:"; an
  issue counts as needing enrichment when ANY planning input is missing, the
  due date included; the minutes unit for the estimate.
- **Note (2026-11-19, step 5 built):** The weekly plan and the quarterly
  review are built, with the time audit (design record D9's weekly and
  quarterly rows; PRD FR-54); the staffing agent and the `delegated` block are
  not. **The week** is `ea_calendar.week(start_offset=1, days=7)`: each day
  read through `day()` in turn (never in parallel), so the free-time and
  conflict rules exist once; a day `day()` answers `available: false` keeps its
  reason and counts no free time; an outage raises. A known day carries its
  timed events (split by `heartbeat/actions._annotate_week` against the plan
  ledger into commitments, work blocks and placeholders), its conflict count,
  `free_minutes`, its `free_time` stretches and `overbooked` (an available day
  with less free time than `plan_overbooked_free_minutes`, new, default 120).
  **Deadlines** are `ea_plan.deadline_coverage()`, pure: each ranked backlog
  row (any tier) due from today through `days` days on, against the minutes of
  the ledger's ACTIVE work blocks for it planned from today through its due
  date (a block before today, after the due date or retired does not count),
  needed minutes = ceil(estimate × padding × 60): `covered`, `partly`, `none`,
  or `unestimated` when the issue has no estimate; soonest due first, then
  key. `ea_plan.deadlines()` is its read: the backlog's whole ranked read
  (`ea_backlog._read`, not the brief's cut), the ledger from today, and each
  relevant block's length from the calendar by `get_event`, one at a time; a
  block the calendar cannot read counts as no time and is named. **The audit**
  is `ea_plan.audit_from()`, pure, over `ea_plan.audit(days_back)`'s Postgres
  read of the `days_back` local days ending YESTERDAY (today's review is not in
  yet): days with a stored plan; items planned, done, not done and unknown (no
  outcome); estimated against reported hours, their unclamped ratio and the
  padding rule applied to them; the same by tier; the issues planned on a day
  without a done outcome that day, most often first (at most 10); work blocks
  created in the window, moved off their day (the row's `plan_date` against
  the `plan.date` its creating proposal's `calendar.create_event` gave it,
  read from the proposal's own actions, since a move rewrites the row's date),
  retired, and of unknown origin; unplanned outcomes. Every part names what it
  counts (`what`), and a window with no stored plan carries `no_record` and
  none of the item, hour, tier or slip counts. No calendar listing of the past
  is made. **The contacts:** `week_ahead` is framed as the WEEKLY PLAN and
  carries `week`, `deadlines` (7 days) and `audit` (7 days); it proposes
  blocks for uncovered deadlines as one `calendar.create_event` proposal with
  `plan: {kind: work_block, date: <the block's day>}` and no
  `plan.record_day`, and no longer reads days two to seven with
  `read_calendar`. A new kind, `quarter_ahead`, the QUARTERLY REVIEW, carries
  `audit` and `deadlines` over `plan_quarter_days` (new, default 90), the
  backlog and the lines of effort, and the calendar block for tomorrow only;
  it records decisions as a graph episode and planning-field proposals and
  proposes no calendar change the operator did not ask for. Each block is
  degraded on failure; `week` and `deadlines` are omitted when their
  integration is not configured. The kind is in `EA_CONTACT_KINDS` (and so in
  the `ea.contact` row's `choices`), its parameter description, `_CALENDAR_DAY`
  and the title map ("Quarterly review"). `schema.sql` seeds
  `ea-quarter-review`, born disabled, cron `0 9 1 1,4,7,10 *` in
  `America/Denver` like its neighbours, `on conflict do nothing`. The built-in
  charter gains one paragraph on the rhythm. Open question 6 of the record is
  answered for now: the review fires at 09:00 on the first day of each
  quarter, and its categories are the record's own (planned and done, planned
  and not done, unrecorded, unplanned, and the tier each item held), since
  issues carry no line of effort to group by. Decided beyond the design
  record: the audit's window ends yesterday; a block after its issue's due
  date does not serve it; an unscored issue that has an estimate is measured,
  one without is `unestimated`; the test suite holds `ea_plan.deadlines`
  unconfigured like the backlog read.
- **Note (2026-11-19, step 6 built):** The staffing agent and the `delegated`
  block are built (design record D10, D2's `delegated`; PRD FR-55, and FR-54's
  six steps are now all built); DL-176's staffing doctrine holds unchanged.
  **The agent** is a hire-menu template, `TEMPLATES["staffing"]`
  (`runtime/templates.py`), not a purpose-built loadout: the operator hires it
  from the cockpit and nothing else does, so it is not seeded in `schema.sql`
  and no startup path registers it, and a fresh database has none. Its charter
  is a finished document all the same (`runtime/staffing_profile.py`, filled
  with the operator's name for the hire and their words for it). Three new
  `HireTemplate` fields carry what the menu's general skeletons did not need:
  `role` (a fixed roster line, "the team's staffing agent: ...", which every
  teammate's YOUR TEAM section shows), `consultable` (the hire route passes it;
  every other menu entry stays not consultable as before) and `one_per_team`
  (the hire route answers 409 while an ACTIVE agent holds the template; a
  retired one does not count). Packs: `graph-read`, `jira-read`, `jira-propose`,
  `ask-operator`, `record-read`, `task-create`, `session-recall`,
  `skill-propose`, `note-propose`; no `consult` (it is asked, not asking) and no
  `graph-propose`. **The load read** is `jira_team_load` (`jira-read`;
  `@parkable_read`, `TOOL_DEPENDENCY` `jira`; registry row `jira.team_load`,
  `CAPABILITY_DEPENDENCY` `jira`): `reports/ea_team.load()`, one search by the
  new `plan_team_jql` (default `statusCategory != Done AND assignee is not
  EMPTY`) up to the new `plan_team_limit` (500), turned per assignee by the pure
  `team_load()` into `open`, `in_progress` (status category `indeterminate`),
  `overdue` (due before today; due today is not), `due_next_7` and
  `due_next_14` (today <= due <= today + N, the `deadline_coverage` window,
  cumulative), `estimate_hours` over the `estimated` issues (an estimate above
  zero, the ranking's rule) and `unestimated`, and `oldest_overdue` (earliest
  due, then key); people by open issues, most first, then name; `totals`, with
  `unassigned_in_read` and `done_in_read` for rows of the read with no assignee
  or a done category, counted apart; the unassigned count from a second search,
  the team JQL with its one `assignee is not EMPTY` clause (any case) turned to
  `assignee is EMPTY` by the pure `unassigned_jql()`, or `unassigned_omitted`
  with the reason when the JQL has none, several or an ORDER BY; `truncated`;
  and `cannot_show`, the line that work outside the tracker is invisible. People
  are keyed by the tracker's display name; the assignee's id comes from
  `jira_find_users`. **The delegated block**: every EA contact kind that
  carries `backlog` (all but the tour) carries `delegated`, from
  `ea_team.delegated()` by the new `plan_delegated_jql` (default `reporter =
  currentUser() AND assignee != currentUser() AND statusCategory != Done`; empty
  turns it off), read up to `plan_backlog_limit` and shown up to
  `plan_brief_items` with `items_omitted` and `truncated`: each issue with
  `assignee`, `status`, `due_date`, `overdue` (and `days_overdue`) and
  `days_since_update` (the update's day in `ea_timezone`), ordered by due date,
  no due date last, then key, with `count` and `overdue` totals. Degraded on
  failure; omitted when the tracker is not configured, the setting is empty or
  the search returns nothing, and its explanation is in the brief only when it
  is. **The assistant meets the staffing agent**: the weekly plan's brief names
  `staffing_agent` (id and name, the ACTIVE agent hired from the template) when
  there is one; the weekly framing and the built-in charter send every
  assignment question to it through `consult_agent`, carry its recommendation
  and evidence into the conversation, recommend no assignee and propose no
  assignment (once the operator decides, a second consult tells the staffing
  agent, which proposes), and say so when no staffing agent is on the roster;
  `delegated` is read back as what is overdue and what has gone quiet. **The
  weekly load report** is not seeded (the agent may not exist): `docs/QUEUE.md`
  carries a ready-to-paste `task.create` schedule with a placeholder for the
  hired agent's id. Checked end to end against fakes: the assistant consults a
  hired staffing agent, whose advisory run holds `jira_team_load`, reads the
  load and answers. Decided beyond the design record: the template's fields
  above; the unassigned count's derivation; the brief's `staffing_agent` key on
  the weekly plan only; the staffing agent recommends in a consult and drafts
  the assignment only when told the operator's decision. The one-to-one
  preparation D10 mentions is left to the charter's weekly report and the
  operator's asking; nothing schedules it.
- **Note (2026-11-19, a passed hard deadline is a decision):** The operator
  ruled that lowering an issue's priority because its hard deadline has passed
  is not a response: it must be evaluated, closed if it can no longer be done,
  or given a new due date. `rank()` gains a first tier, `past_hard` (a due date
  before today and the deadline type `hard`, whatever else the issue has or
  lacks), unranked with no score, ordered by oldest due date then key, each row
  carrying `needs_decision: "close_or_redate"`; a passed soft deadline is
  unchanged. The morning and weekly framings and the built-in charter name each
  one first and ask the one question, and propose a new date with
  `jira.set_planning_fields` (the EA holds no transition, so closing is said,
  not done); `plan.record_day` refuses a plan naming one (an `ExecutorError`
  that says to decide it first, the tier read from the tracker at execution),
  and `jira_planning_gaps` leaves it out. An already-hired EA gets the charter
  paragraph only as a revision the operator saves. Source: the design record's
  D4, "As built, changed 2026-11-19".
- **Note (2026-11-20, planned blocks are checked against the tracker at every
  planning run):** The operator moved two issues' due dates to the following
  week and their work blocks stayed on the calendar and in the ledger, with
  nothing to put them to him. His ruling: the assistant behaves like an assistant
  on a cadence. Every planning run (`morning_report`, `check_in`, `week_ahead`,
  and the evening `digest`) re-checks each planned work block against the
  tracker. `calendar_plan_event.issue_snapshot` holds the issue as the tracker
  reported it when the block was recorded (written by the Executor from a read
  made before the event is created, an outage parking on `jira` and a 404
  refusing the block, and refreshed when `calendar.update_event` moves the
  block; never an argument). `ea_plan.blocks_to_review()` returns `finished`
  (closed or deleted issue: fact) and `changed` (field differences and newer
  comments; a null snapshot is a baseline) from one batched search, fail-closed.
  A finished block is removed by `plan.remove_finished_block` (irreversible, the
  `plan-propose` pack), proposed straight away: the Executor refuses unless it
  reads that the ledger has an active work block, that the proposal which created
  it was drafted by the same agent, and that the issue is closed or gone;
  `calendar.release_event` still only retires the ledger row. The assistant
  judges every `changed` entry from what it knows of the plan, raises only the
  relevant ones, and ends with one line naming those it judged not relevant. A
  change is shown once: the contact advances the snapshots after the run that was
  handed them returned without failing, parking or stopping.
- **Enforced:** test: `tests/test_block_review.py`, `tests/test_ea_report.py`, `tests/test_charter_templates.py`, `tests/test_heartbeat.py`, `tests/test_attention.py`, `tests/test_ea_backlog.py`, `tests/test_calendar_plan_ledger.py`, `tests/test_day_plan.py`, `tests/test_planning_fields.py`, `tests/test_ea_week_quarter.py`, `tests/test_staffing.py`
- **Source:** `docs/superpowers/specs/2026-11-18-ea-planning-design.md` (D1, D2, D3, D4, D5, D6, D8, D9, D10, "Build order" 1 to 6); `central_command/reports/ea_report.py`; `central_command/reports/ea_backlog.py`; `central_command/reports/ea_calendar.py`; `central_command/heartbeat/actions.py` (`_EA_FRAMING`, `_ea_contact`, `_annotate_plan_kinds`); `central_command/runtime/ea_profile.py`; `central_command/gateway/executor.py` (`_calendar_create_event`, `_calendar_adopt_event`, `_calendar_delete_event`, `_calendar_update_event`, `_calendar_release_event`, `_plan_record_day`, `_plan_record_review`, `_jira_set_planning_fields`); `central_command/integrations/jira.py` (`set_planning_fields`, `create_issue`); `central_command/runtime/packs.py` (`_SET_PLANNING_FIELDS`); `central_command/runtime/tools.py` (`jira_planning_gaps`); `central_command/reports/ea_plan.py`; `central_command/db/schema.sql` (`calendar_plan_event`, `day_plan`, `day_plan_outcome`, the `jira-hygiene` seed); `central_command/config.py` (`ea_contact_budget_per_day`, `plan_*`); `central_command/reports/ea_team.py`; `central_command/runtime/staffing_profile.py`; `central_command/runtime/templates.py` (`TEMPLATES["staffing"]`); `central_command/api/routes.py` (`hire_agent`)

### DL-222 — Work is recorded in the tracker and the stored plan; the graph holds what remains when the work is closed

- **Status:** active
- **Date:** 2026-11-20
- **Rule:** (recorded here) Each thing an agent learns or the operator decides
  has ONE home. Work in flight (an issue's status, dates, stakes and
  estimate; a decision to close, slip, defer, drop or re-scope it; who takes
  it; a day's or a quarter's plan) is recorded in the tracker and the stored
  plan, and the REASON behind a decision about an issue is a comment on that
  issue. The graph holds what will still be true after the work is closed,
  including the OUTCOME of finished work with its dates. A decision about work
  is never a graph episode, in a proposal or as a session-close lesson; a
  sentence that needs an issue key to make sense is about the work.
- **Why:** On a live deployment the executive assistant proposed ten graph
  episodes in one day that were decisions about issues, each beside or instead
  of the tracker change that records it (the same issue's closing was
  transitioned in the tracker AND proposed to the graph three times). The
  operator rejected or dismissed all ten and stated the rule: updates to work
  belong in the tracker; persistent facts belong in the graph; when work
  completes, the graph gains its outcome (a delivery's date; the old version
  ends, the new one starts). DL-213 had put this rule in the `graph-propose`
  pack for an agent drafting an episode; three other instructions still
  contradicted it: session-close reflection ("durable lessons", named by issue
  key), the assistant's charter ("what the operator DECIDED ... a priority
  call, a deadline, who owns what", left in place when follow-ups left the
  graph on 2026-10-03) and the quarterly review's framing.
- **Decision:** (1) `reflection.LESSON_ROUTING` states the rule in the distill
  prompt, and a lane closed `concluded` distills no episode (the run that
  asked records what it settled). (2) The assistant's charter replaces its
  work-log paragraph with the one-home rule, adds a completion step (when a
  review shows work done, ask what lasting fact it left; most leaves none) and
  names a comment as its second tracker write beside the planning fields. (3)
  The quarterly and evening framings follow. (4) Comments become readable on
  request: `jira_get_comments`, a bounded newest-first page, and a count-and-
  newest pointer on `jira_get_issue`; never the text with the issue, the mail
  pattern (`mail_search` lists, `mail_read` opens one, attachments page). (5)
  `jira-comment-propose` carries `jira.add_comment` alone, in the assistant's
  hire template and not seeded (the `calendar-propose` precedent). (6) The
  nightly sweep reports what it finds and proposes no comment that restates a
  field. Not decided here: how a DEFERRAL reaches the ranking. A far-off due
  date takes an issue out of `must_start` but `standard` still ranks it on
  value, so today the comment records the deferral and the ranking does not
  act on it.
- **Enforced:** test: `tests/test_tracker_vs_graph.py`, `tests/test_planning_fields.py`, `tests/test_ea.py`, `tests/test_packs.py`
- **Source:** the operator's rulings in session, 2026-11-20; `central_command/runtime/reflection.py` (`LESSON_ROUTING`, `_reflect`); `central_command/runtime/ea_profile.py`; `central_command/heartbeat/actions.py` (the `digest` and `quarter_ahead` framings); `central_command/integrations/jira.py` (`list_comments`); `central_command/runtime/tools.py` (`jira_get_comments`, `_comment_pointer`); `central_command/runtime/packs.py` (`_ADD_COMMENT`, `jira-comment-propose`); `central_command/db/schema.sql` (the `jira-hygiene` seed); DL-213 (route first), DL-221 (the planner)

### DL-223 — The LiteLLM config file is not an agent's write; the config-change capability is removed

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** (recorded here) No capability writes `deploy/shared/litellm/config.yaml`
  or `model-preferences.yaml`: `litellm.apply_config_change` is removed from the
  registry, the Executor and the litellm-manager's packs, with its write
  kubeconfig (`CC_LITELLM_KUBECONFIG`, now a retired setting) and the
  `cc-litellm-operator` ServiceAccount, Role, RoleBinding and token Secret
  (tombstoned in `deploy/k3s/removed.txt`). The read tools `litellm_read_config`
  and `litellm_read_logs` and the read-only log kubeconfig stay. The release
  lists the capability in `deploy/k3s/removed-capabilities.txt`, so the updater
  refuses the apply while a proposal of it is undecided.
- **Why:** The capability was never used. LiteLLM (since v1.103) lets any
  setting the config file does not name be changed through its admin API with no
  restart. The handler tied the application to running from a writable git
  checkout and committed and pushed on that checkout's branch. The operator ruled the cut in the system review on
  2026-11-21.
- **Enforced:** test: `tests/test_governance.py`, `tests/test_update_precondition.py`, `tests/test_k3s_removed.py`
- **Source:** the operator's ruling in the system review, 2026-11-21; `docs/archive/superpowers/research/2026-08-06-litellm-config-change-design.md` (the removed design); `deploy/k3s/removed-capabilities.txt`; `deploy/k3s/removed.txt`; `central_command/config.py` (`RETIRED_ENV_KEYS`)

### DL-224 — The cockpit is owned code; dead inherited code is removed, not quarantined

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** [AGENTS.md](../../AGENTS.md) — "Dead inherited code is removed, not quarantined"
- **Why:** The fork of openclaw-nerve v1.5.3 brought a working cockpit, but
  after the divergence that followed, tracking upstream is not feasible, and
  upstream is heading elsewhere. Quarantined and unreachable upstream code read
  as coverage (its tests passed over code the server never loads) or as
  documentation (upstream's manual, installer and self-updater) while
  describing a different product. The operator ruled in the system review on
  2026-11-21 that the project owns the code outright: `web/vendor-unused/`,
  `web/docs/`, upstream's installer and self-updater, its project files, the
  modules nothing reachable imported, the gateway restart route and the
  sub-agent spawn route are removed, and an inherited feature stays only where
  the operator chose to keep or adapt it. The chat-marker reference agents rely
  on moved to `docs/CHAT_MARKERS.md`; what of upstream is still present is
  listed in `web/VENDORED.md` for a later release.
- **Enforced:** code structure only (`web/server/app.ts`; what it does not import does not run, and `npm run build` typechecks what remains)
- **Source:** the operator's ruling in the system review, 2026-11-21; `web/VENDORED.md`; PRD FR-44 (amended 2026-11-21); `docs/CHAT_MARKERS.md`

### DL-225 — LiteLLM caches in its own memory; the Redis that held the cache is removed

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** (recorded here) Both profiles' proxy configs set
  `cache_params.type: local` (the proxy's built-in in-memory cache) and keep
  `supported_call_types: ["completion", "acompletion"]` (DL-062: embeddings are
  never cached). The Redis Deployment, Service and volume claim leave the k3s
  profile (tombstoned in `deploy/k3s/removed.txt`), and the `litellm-redis`
  service, its volume and its image row leave the single-node profile, whose
  `llm` phase removes an older install's container and volume by name. The
  application's `no-cache` rider and the re-embed tool's `/cache/ping` check are
  unchanged: the in-memory cache keys requests the same way.
- **Why:** The Redis existed for nothing but the response cache, and over 30
  days 1,302 of 187,692 requests were cache hits, nearly all on `cc-default` and
  very probably the health probe's identical one-token request, which the
  operator had chosen to let answer from the cache. The proxy runs one replica
  with one worker in both profiles, so an in-memory cache serves that probe as
  well; removing Redis is one fewer service, image and volume to install,
  mirror, back up and upgrade at every site. What is given up: cached answers
  do not survive a proxy restart, and they are not shared if the proxy ever
  runs more than one worker or replica; at that point Redis is the documented
  choice again. A rehearsal at the pinned proxy version confirmed the local
  cache starts without Redis, serves and logs a repeated request as a hit,
  honours `no-cache`, answers `/cache/ping` with `cache_type: local`, and keys
  requests as before. The operator ruled the removal in the system review on
  2026-11-21.
- **Enforced:** test: `tests/test_litellm_cache_call_types.py::test_the_response_cache_is_in_the_proxys_memory`
- **Source:** the operator's ruling in the system review, 2026-11-21; `deploy/shared/litellm/config.yaml` and `deploy/single/litellm-config.yaml` (the cache comment); `deploy/k3s/removed.txt`; `deploy/single/phases/llm.sh` (`retire_litellm_redis`); DL-062

### DL-226 — Per-model LiteLLM values live on the proxy's rows; the k3s policy layer is cut

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** (recorded here) A model's timeout, cost and capability flags are set
  once, on its row in the proxy's database, the same way at every site: through
  the litellm-manager's gated proposals (`litellm_probe_model` measures,
  `litellm.update_model` declares) or the LiteLLM UI. No tracked file declares
  a specific model and no installer or updater writes one.
  `deploy/shared/litellm/policy.py` is removed with every call to it (k3s
  `setup.sh`'s apply, restart and check; `cc-update.sh`'s post-health apply;
  `verify.sh`'s parity check; `checks.sh`'s fourth check).
  `deploy/shared/litellm/model-preferences.yaml` keeps its name and holds only
  the k3s profile's role aliases for `register-models.py`, the twin of
  `deploy/single/models.json`.
- **Why:** The layer was a second, k3s-only way to do what the manager's
  register, probe and declare flow does at both sites; the single-node profile
  never had it. Its `--check` still demanded `quality_tier` and `strengths` for
  an adaptive router deleted on 2026-07-27 (DL-147), and a check against a live
  proxy during the system review reported no drift, so the proxy's database already held
  every value the file declared. What is given up: the fleet as a reviewable
  diff in the repository; self-repair of declared values at each k3s update;
  and a from-scratch k3s rebuild no longer re-creates per-model values — the
  proxy database is restored from backup or the values are entered again. The
  operator ruled the cut in the system review on 2026-11-21.
- **Enforced:** test: `tests/test_single_models_declaration.py::test_k3s_declaration_is_the_role_aliases_only`, `tests/test_register_models_upstream.py::test_a_fresh_k3s_catalog_requires_exactly_the_role_aliases`, `tests/test_deploy_pi_boundary.py::test_the_other_k3s_scripts_name_the_shared_litellm_files_and_the_moved_unit`
- **Source:** the operator's ruling in the system review, 2026-11-21; `deploy/shared/litellm/model-preferences.yaml`; `deploy/shared/litellm/register-models.py`; `central_command/runtime/litellm_manager_profile.py`
- **Supersedes:** DL-164

### DL-227 — The model admission gate is pydantic-ai's limiter; the alias-pool spec stays ours

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** `.claude/rules/runtime-resilience.md` — "The model admission gate is pydantic-ai's limiter; only the alias-pool spec is ours"
- **Why:** The gate DL-070 records was a hand-built `asyncio.Semaphore`
  registry (`model_turn_slot`) held around each request inside
  `WindowedModel`. pydantic-ai ships the same mechanism as
  `ConcurrencyLimitedModel` with a shareable `ConcurrencyLimiter`, and the
  operator ruled in the system review that a framework feature replaces custom
  code that does the same job. Compared before the change: both admit one
  model request at a time (a stream until it closes), not a turn, so tool
  execution and consults run outside the slot; both share one gate across every
  alias of a pool; both wait first-in first-out (the framework's semaphore
  hands a released slot to the oldest waiter) with no timeout and, with
  `max_queued` unset, no rejection; both release on an exception and on
  cancellation. What changes: the spec is read when a model is built (once per
  run) rather than per request; the framework also gates `count_tokens` and
  `compact_messages`, which nothing here calls; a wait opens an OpenTelemetry
  span, a no-op with no tracer configured; and a request nested inside a
  request through the same limiter raises `UserError` where the old gate would
  have waited on itself. The parser, `CC_MODEL_CONCURRENCY` and its meaning for
  the operator are unchanged, and the test model stays ungated.
- **Enforced:** test: `tests/test_model_concurrency.py::test_the_live_seam_puts_the_gate_inside_the_window_wrapper`, `::test_aliases_in_one_pool_share_its_single_slot`, `::test_waiting_is_first_in_first_out_with_no_rejection`, `::test_a_cancelled_request_releases_its_slot_and_its_place`, `::test_a_streamed_request_holds_its_slot_until_the_stream_closes`, `::test_the_test_model_path_stays_ungated`
- **Source:** the operator's ruling in the system review, 2026-11-21; `central_command/runtime/context.py` (`limit_concurrency`); `central_command/runtime/models.py` (`_live_model`); pydantic-ai 2.66 `pydantic_ai/models/concurrency.py` and `pydantic_ai/concurrency.py`

### DL-228 — pgweb is on every deployment: the single-node profile ships it, on by default, optional by switch

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** `.claude/rules/deploy-single.md` — "pgweb ships here too, ON by default, and its switch is the way out of a mirror that lacks it"
- **Why:** No deployment profile ships less than another (DL-179), and the
  single-node profile listed pgweb under what it does not install with no
  reason recorded. The operator ruled in the system review that pgweb is
  essential for insight into the database and belongs on every deployment:
  it is the operator's window into the spine at every site. So the Compose
  profile gains a `pgweb` service mirroring the k3s manifest (same image and
  version, the image's own entrypoint with no added flags, so it is not
  read-only; the spine's URL in an environment variable; loopback only), the
  `app` phase derives `CC_DB_UI_URL` as its loopback URL, and the Systems
  page probes that URL where the k3s profile's fixed hostPort does not apply.
  It is optional by `CC_ENABLE_PGWEB` because a registry mirror may not carry
  the image, and defaults on because the operator wants it everywhere; an
  image the mirror lacks names that switch on its own line beside the mirror
  seam, so an install is never stuck on an optional image. An existing install
  gains it on its next update with nothing to run, because the switch's
  default is read wherever the key is absent.
- **Enforced:** test: `tests/test_single_resolve_carry_forward.py::test_a_mirror_without_pgweb_names_the_image_and_the_switch`, `::test_pgweb_is_resolved_by_default`, `::test_pgweb_switched_off_is_not_asked_for`, `tests/test_single_stack_catch_up.py::test_pgweb_switched_on_is_a_service_the_stack_must_run`, `tests/test_systems.py::test_the_db_ui_row_probes_where_pgweb_listens_on_each_profile`, `tests/test_systems_links_derived.py::test_single_driver_derives_every_link_it_deploys`
- **Source:** the operator's ruling in the system review, 2026-11-21; `deploy/k3s/85-pgweb.yaml`; `deploy/single/compose.yaml`; `deploy/single/images.txt`
- **Note (2026-11-23):** Amended by DL-235: pgweb logs in as `cc_pgweb`, a role
  holding only `pg_read_all_data`, and runs `--lock-session --no-ssh` on both
  profiles; pgweb's own `--readonly` flag (added in v2.122.0 and v2.123.0) is
  dropped.

### DL-229 — A conversation can be renamed; the name is a display label on its own column, never the record

- **Status:** active
- **Date:** 2026-11-21
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**Sessions are never destroyed.**"
- **Why:** The sessions panel carried rename controls that nothing wired, so a
  conversation could only be told apart by its agent and start time. The
  operator ruled in the system review that renaming a conversation should
  work. The name is the operator's own label, so it lives in its own nullable
  column (`session.operator_title`) and is the only thing the rename writes:
  the transcript, the proposals and the recorded events keep what they said,
  and `updated_at` is untouched because a rename is not activity. It applies to
  conversations only: an agent's root row is labelled with the roster's name
  (changed on the Agents page) and a run is named by its task, so both are
  refused loudly rather than accepted and ignored. The rename is recorded as
  `session.renamed` with the old and new name, actor operator, like the other
  operator levers on a session.
- **Enforced:** test: `tests/test_session_rename.py::test_a_rename_leaves_the_transcript_untouched`, `::test_renaming_a_conversation_stores_the_name_and_records_it`, `::test_an_agents_root_row_cannot_be_renamed_here`, `::test_a_renamed_conversation_is_labelled_with_the_operators_name`
- **Source:** the operator's ruling in the system review, 2026-11-21; `central_command/api/nerve_gateway.py` (`_patch_session_label`); `central_command/db/schema.sql`

### DL-230 — A quote is a copied passage, contiguous or with marked omissions, checked against every source the record shows the session was given

- **Status:** active
- **Date:** 2026-11-22
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**No agent claim is trusted unverified — on every path that makes one.**"
- **Why:** Amends DL-016. A read of the live record on 2026-11-22 found the
  "unverified quote" flag wrong far more often than right, and every miss a
  content difference no text clean-up clears: of 118 mail claims flagged false,
  33 were verbatim passages joined by an ellipsis or run together, 7 a verbatim
  span with a few framing words, 70 reworded or summarised (the `claim` field
  was described as "what the agent asserts the source shows"), 5 descriptions a
  tool built from headers (`mail.report_spam`'s "from X: subject") and 3 real
  quotes from a mail the agent opened with `mail_read` or `mail_search`, which
  the source set never held; of 31 operator quotes flagged false, 17 were the
  operator's own words from an earlier answer or rejection in the same session,
  checked against the current feedback only; and 35 proposals parked after an
  operator answer were never checked. A false flag shows the reviewer a red
  badge and stops a standing override, so each false one costs the operator a
  look for nothing and teaches them to ignore the badge. The operator ruled:
  fix the check, keep it. So a quote may be ordered verbatim segments of at
  least four words each (one contiguous passage of any length is still
  supported as before), searched exactly rather than greedily so the verdict
  never depends on which split is tried first, and bounded so a pathological
  input fails closed; framing words, paraphrase and reordering still fail,
  which is what the check exists to catch. The source set grows only by what
  the session's own record proves it was given — a `tool-return` part the
  framework wrote, never the agent's `source_ref` — and, for the operator,
  every word `repo.operator_words_for_session` attributes to them, the entry
  repointed at the event it matched. The field description and the triage
  charter now ask for one copied passage per entry and no words of the agent's
  own. A tool-built description is recorded as `kind='mailbox'`, the
  `propose_bulk_dismiss` precedent, so it is never judged as a quote. Recorded
  verdicts are not backfilled: the record says what was checked then.
- **Enforced:** test: `tests/test_claim_check_sources.py::test_passages_joined_by_an_ellipsis_are_supported`, `::test_segments_out_of_order_fail`, `::test_a_three_word_segment_fails`, `::test_invented_words_between_real_segments_fail`, `::test_a_phrase_twice_in_the_source_is_two_occurrences_never_one_used_twice`, `::test_only_a_recorded_tool_return_counts_never_the_agents_own_words`, `::test_a_quote_from_a_mail_the_agent_read_verifies_on_the_first_draft`, `::test_a_redraft_quoting_an_earlier_answer_verifies_against_that_answer`, `::test_a_proposal_parked_after_an_operator_answer_is_checked`, `::test_tool_built_mail_descriptions_are_not_recorded_as_quotes`
- **Source:** the operator's ruling on the review-mechanisms analysis, 2026-11-22; `central_command/contract/models.py` (`quote_supported`); `central_command/runtime/proposals.py` (`read_mail_sources`, `verified_operator_evidence`, `session_source_evidence`); DL-016

### DL-231 — The dismissal auditor is given triage's time context, and the drafter's reason is a claim to test, never evidence

- **Status:** active
- **Date:** 2026-11-22
- **Rule:** (recorded here) The dismissal auditor's input carries the reference day and the mail's age, computed by the same function that writes triage's age line (`dispatcher.email_age_line`), and labels the triage agent's stated reason as an unverified claim. A concur rests on what the mail shows plus that time context; a dismissal that depends on a fact the mail does not contain is challenged, the rationale naming the fact, so the item reaches the operator. The rule rides the input as well as the built-in charter, and the auditor stays tool-less with its verdict shape unchanged.
- **Why:** Amends DL-002 (what the graduated auditor is given, not who may
  decide). A sample of its concurrences on 2026-11-22 found two reasoning
  defects. On old mail it read the mail's own date as today and "corrected" a
  triage agent that had the age right: triage got an explicit age line and a
  reference time in v2.82.6 and v2.82.9 (DL-208), the auditor never did. And it
  concurred on facts no mail contained and a tool-less agent cannot check
  ("claim closed", "already tracked under a ticket", "renewal already
  decided"), taken from the drafter's reason — an independent re-derivation
  that leans on the drafter's assertions is not independent. The operator
  ruled: fix it, keep it. One age calculation, so the two agents can never be
  told different ages; the rule in the input, because an operator-saved
  charter replaces the built-in text. The expected consequence, accepted
  without a setting to tune it: more challenges reach the operator for old
  backlog mail whose dismissal rests on facts outside the mail.
- **Enforced:** test: `tests/test_auditor_time_context.py::test_an_old_mails_audit_input_carries_the_reference_time_and_age`, `::test_the_age_comes_from_the_shared_helper`, `::test_the_input_labels_the_reason_as_a_claim`, `::test_the_charter_states_the_claim_not_fact_rule_and_the_time_rule`
- **Source:** the operator's ruling on the review-mechanisms analysis, 2026-11-22; `central_command/gateway/auditor.py` (`time_context`, `audit_prompt`); `central_command/runtime/auditor_profile.py`; `central_command/ingest/dispatcher.py` (`email_age_line`); CHANGELOG v2.82.6, v2.82.9; DL-002

### DL-232 — A bundled doc is compared with the files on disk at the start of a release; an edited one the release changed keeps its text and is flagged, and nothing gates the update

- **Status:** active
- **Date:** 2026-11-22
- **Rule:** [.claude/rules/deploy-k3s.md](../../.claude/rules/deploy-k3s.md) — "A bundled doc follows the release when the operator did not change it; one they changed keeps their text and is flagged for them after the update, never overwritten"
- **Why:** Amends DL-198. The update-time review compared installed, target and
  library text per doc with `git show` on two refs and `git merge-file`, stored a
  review per target version and blocked the update at four places (the cockpit
  proxy, the API route and both updaters) until every doc changed on both sides had
  a verdict. In five weeks no library doc ever differed from its bundled text: 39
  review rows, all "unchanged upstream". The base it needed was already stored
  (`skill_bundled_text`), and the git reads tie the application to being a git
  checkout, which a planned container image removes. The operator ruled: simplify.
  At the start of a new release (the updaters' step after the merge, with the API
  stopped) the stored base is compared with the library and with the file on disk,
  rendered through the overlay exactly as an import renders it. A doc nobody edited
  (library equal to base) follows the release: library and base become the disk
  text, a new doc is added and a removed one retired. A doc the release did not
  change (disk equal to base) is left alone. A doc edited here and changed by the
  release keeps the library's text; the new base is recorded (a version carrying
  the library's text with the release's provenance) so the comparison does not
  repeat, and a `skill_doc_flag` row flags it for the operator, who sees it in the
  Skills page after the update beside what the release now ships and takes the
  release's text, keeps theirs, or edits. A doc retired here, or removed by the
  release while edited here, has no version to carry a base, so its flag row records
  it and the same (base, release text) is never flagged twice. KEPT: an edit is never
  overwritten (every write re-checks the library text under a row lock), nothing
  merges automatically, a retired skill is left alone, the import at install stays
  create-only (DL-119). DROPPED: the pre-update gate at all four points, the stage
  step, the three-way merge and its conflict-marker checks, every git read in this
  feature, the per-target review storage (`skill_doc_review` is left in `schema.sql`
  unused, because the file is additive only) and the Update dialog's review. The
  flags take a table of their own rather than `skill_doc_review`: the previous
  release's stage step, which drives the update into this one and still runs after
  a rollback, deletes every row of that table whenever it computes a review. The
  update into this release is driven by v2.126.0's updater, whose stage and gate run
  its own installed module and whose post-merge step calls `refresh apply --target
  --ref --actor updater`, so that command line runs the comparison here and `review`
  and `check` answer "nothing to review", for one release.
- **Enforced:** test: `tests/test_skills_release_sync.py::test_a_doc_nobody_edited_follows_the_release`, `::test_an_edited_doc_the_release_did_not_change_is_left_alone`, `::test_an_edited_doc_the_release_changed_is_kept_based_anew_and_flagged`, `::test_the_new_base_stops_the_comparison_flagging_it_again`, `::test_an_edit_landing_while_it_runs_is_never_overwritten`, `::test_the_old_updaters_apply_command_runs_the_comparison`; test: `tests/test_skills_refresh_boundary.py::test_nothing_refuses_an_update_over_the_bundled_docs`, `::test_no_git_is_read_by_the_module`, `::test_the_old_updaters_apply_runs_the_comparison`
- **Source:** the operator's ruling of 2026-11-22 ("Simplify. On start of a new release compare the stored base with the files on disk"); `central_command/skills/refresh.py` (module docstring, `decide`, `_LEGACY`); `central_command/db/repo.py` (`apply_bundled_skill_doc`); `central_command/db/schema.sql` (`skill_doc_flag`); docs/ARCHITECTURE.md §2 and §6; DL-198

### DL-233 — Every MCP server is its own container, registered on LiteLLM by URL; registering one is a gated proposal

- **Status:** active
- **Date:** 2026-11-22
- **Rule:** (recorded here) An MCP server, packaged (for example a PyPI server) or custom, runs in its own container and is registered on the LiteLLM proxy by its URL; Central Command never has the proxy launch one as a stdio subprocess. Registering an existing server is the gated capability `mcp.server_register` (`server_id`, `display_name`, `description`, `url`, `transport` `http` or `sse`), and taking it off is `mcp.server_unregister`; both are proposals of the `mcp-propose` pack, decided by the operator, performed by the Executor, and need only the proxy, so they work on both install profiles. A registered-by-URL server is recorded in `mcp_server` with `source='url'` and then follows the pipeline server's registration path: tools discovered into `mcp_tool` at `human approval`, the shared key's permission, `mcp:<id>` grants, the per-tool gate and `mcp.tool_call`, unchanged. An id names one server for good (any existing row, retired included, is refused, as is a name the proxy already has), and no secret rides the arguments: only a server needing no upstream credential is registered this way.
- **Why:** The operator's ruling in the 2026-11-21 system review: one hosting rule for every MCP server, own container, registered by URL. LiteLLM can also run a server as a stdio subprocess of the proxy (`transport: stdio` with a `command`, per the vendored `docs/vendor/litellm/docs/mcp_config_reference.md`), and that was considered and not chosen: a stuck server can stall the proxy every agent's model traffic passes through, the server's package has to be baked into the proxy image (an image change per server), and the subprocess runs beside the proxy's keys with no isolation from them. Until this change only a pipeline-built server could be registered, so a packaged server had no way in. The operator reviews the URL in the proposal, and that review is the control: the shape check refuses a non-http(s) URL and one carrying credentials, the Executor reads whether the id is free at execution (the world can change between propose and approve), and a server that does not answer fails loudly at registration or at discovery, so no allowlist or reachability guard is added. Upstream credentials are left out because the proxy's `auth_value` is a secret and an agent-authored argument is no place for one; registering an authenticated server is a follow-up. The old build and deploy pipeline stays as it is until a later change replaces it.
- **Enforced:** test: `tests/test_mcp_register_by_url.py::test_both_capabilities_are_gated_dispatched_and_wait_on_the_proxy_only`, `::test_a_malformed_registration_is_refused_by_shape`, `::test_register_records_a_url_row_discovers_tools_at_the_default_gate_and_grants_the_key`, `::test_register_refuses_an_id_already_known_whatever_its_status`, `::test_register_refuses_a_name_the_proxy_already_has`, `::test_a_url_server_is_listed_grantable_and_its_gated_tool_is_called`, `::test_unregister_takes_it_off_the_proxy_and_the_key_and_retires_it`, `::test_unregister_refuses_a_pipeline_server`, `::test_remove_and_sync_refuse_a_url_server`
- **Source:** the operator's ruling in the 2026-11-21 system review (MCP hosting); `central_command/gateway/executor.py` (`_mcp_server_register`, `_mcp_server_unregister`, `_after_proxy_registration`, `_deregister_from_proxy`); `central_command/contract/args.py` (`ARG_SPECS`); `central_command/runtime/tools.py` (`mcp_list_servers`, `propose_mcp_server_register`, `propose_mcp_server_unregister`); `central_command/db/schema.sql` (`mcp_server.source`); `docs/vendor/litellm/docs/mcp_config_reference.md`; docs/ARCHITECTURE.md §3 "Who may approve what"

### DL-234 — Gmail and Google Calendar have a native client behind the same façades; n8n is an option until the operator switches

- **Status:** active
- **Date:** 2026-11-22
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "The native Google client answers exactly what the n8n façade answered"
- **Why:** Amends DL-158. The operator's ruling in the 2026-11-21 system review (register row N1): n8n served only this path, two webhook workflows over two provider workflows making raw REST calls to about ten Gmail and Calendar endpoints, so it is replaced by a direct client behind the SAME façade functions with a one-time consent command for the refresh token, and (the operator, the same day) built on Google's official libraries rather than a hand-written request layer: google-api-python-client for the calls (from its bundled discovery documents, one `httplib2.Http` per call because httplib2 is not thread-safe, run in `asyncio.to_thread` as exchangelib is), google-auth for the token and google-auth-oauthlib's `InstalledAppFlow` for the consent, and the cutover and the removal of n8n happen later with the operator present. The credential separation n8n gave is process separation, and the credential-free rule is about the agent runtime's imports, not about the API process: the Exchange credential already sits in the API's settings and reaches the runtime only through the façades' reads, and the Google credential takes the same shape (`runtime/` may not import `integrations/google.py` or the consent command, `tests/test_governance.py`). It removes two services (n8n and its database) once the operator switches and retires them. Parity first: the client takes the payload `email_facade._call` / `calendar_facade._call` post and answers the envelope the shipped workflow's last node answered, or the status the n8n path's caller saw (mail 422 for a refusal the provider states, 503 for everything else; calendar 500 for every failure, `{ok: false}` for a NO), so every caller and the outage machinery see what they saw; a new dependency name, `google`, is stamped on the façade's error so a Google outage parks on the Google probe and never on the n8n host. Quirks are kept, including the ones that look like bugs, because fixing them is a separate decision: an unknown message is an outage (503, which the attachment re-read relies on), a calendar validation error and a 404 on update or delete park as outages (n8n answered every `fail()` 500), the Gmail list stops at five pages of 500, the calendar list at 250 events without paging, and charset labels follow WHATWG (iso-8859-1 decodes as windows-1252). Accepted losses: the credential no longer sits in a separate process, and n8n's consent screen is replaced by the operator's own Desktop-app OAuth client and the consent command; a token refresh inside google-auth retries a 5xx up to three times on its own (its `_token_endpoint_request` backoff) before it raises, while API calls run with `num_retries=0` as the n8n nodes did; eight packages join the install (google-api-python-client, google-api-core, google-auth-httplib2, google-auth-oauthlib, httplib2, proto-plus, pyparsing, uritemplate; all pure-Python wheels), about 115 MB, almost all of it the client's bundled discovery documents. Google's rules shape the setup: the out-of-band copy/paste flow is gone, so the command listens on a loopback port the operator forwards over ssh; a project whose consent screen is External in "Testing" status gets refresh tokens that expire after 7 days, so the client is made in Personal mode (no verification, no 7-day expiry) or published In production; `gmail.modify` is a restricted scope and `calendar.events` is listed on Calendar's scope page.
- **Enforced:** test: `tests/test_google_parity.py::test_email_parity`, `::test_calendar_parity`, `tests/test_google_native.py::test_the_default_is_n8n_and_no_google_code_runs`, `::test_the_default_does_not_import_the_module`, `::test_a_parked_mail_read_waits_on_google_not_on_n8n`, `::test_every_calendar_failure_is_the_500_n8n_answered`, `tests/test_google_consent.py::test_first_run_writes_the_token_keeps_every_other_line_and_the_mode`, `::test_a_rerun_replaces_the_one_key_and_nothing_else`, `tests/test_governance.py::test_runtime_never_imports_the_gateway_tier`
- **Source:** the operator's ruling in the 2026-11-21 system review (register row N1, kept privately); `central_command/integrations/google.py` (module docstring); `central_command/google_consent.py`; `central_command/integrations/email_facade.py` and `calendar_facade.py` (`_call`); `central_command/contract/dependencies.py` (`GOOGLE`); `deploy/n8n/workflows/lib-email-provider.json`, `lib-google-calendar.json`; docs/ARCHITECTURE.md §3; DL-158, DL-205, DL-219
- **Note (2026-11-23):** Amended by DL-235: the three Google libraries (with
  `httplib2` and `google-auth-httplib2`, now declared) are the `google` extra,
  installed where the root `.env` sets `CC_GOOGLE_PROVIDER=native`.

### DL-235 — The mail and calendar clients' packages are extras the `.env` selects; pgweb logs in as a read-only role

- **Status:** active
- **Date:** 2026-11-23
- **Rule:** (recorded here) The Exchange client's package (`exchangelib`) and the native Google client's (`google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `httplib2`, `google-auth-httplib2`) are the pyproject extras `exchange` and `google`, imported only inside their provider's modules and lazily. Both profiles' installers add an extra when the root `.env` selects that provider, through the one reader `deploy/env-lib.sh:cc_python_extras` (Exchange: `CC_EXCHANGE_URL`, `_USERNAME` and `_PASSWORD` all set, the app's `exchange.configured()`; Google: `CC_GOOGLE_PROVIDER=native`, `google.selected()`), and the API refuses to start, naming the extra, when a selected provider's packages are missing (`integrations/provider_extras.py`). A development install takes both. pgweb connects as `cc_pgweb`, a login role that holds nothing but membership of `pg_read_all_data`, created by `schema.sql` (so a fresh database and every release's schema phase get it); it keeps `--lock-session` and `--no-ssh` and does not use pgweb's `--readonly`.
- **Why:** Amends DL-153, DL-228 and DL-234. The operator's ruling that an existing library, the standard library or a framework feature is used wherever appropriate instead of a hand-written equivalent, applied in the 2026-11-22 review. A deployment runs one mail provider or neither, so every install carried the other provider's client (about 115 MB for Google alone, DL-234) and a mirror had to hold it; the extras make the install follow the provider choice, and the start-up refusal keeps a missing package loud instead of the feed failing on its first mail with an ImportError (`requests` stays core: inscriptis needs it on every install, and its security floor must reach every install). pgweb's `--readonly` is a keyword blacklist that let ALTER, REVOKE, DO, CALL and SET through, while Postgres's own predefined role is enforced by the server for every statement; its password is an in-tree default like the spine's own `central_command` credential, because the gate is reachability (loopback only) and the role can change nothing. Roles are cluster-wide and `schema.sql` runs per database, on every release and in four test databases at once under `pytest -n 4`, so the create tolerates a role that exists or is being created and WARNs rather than failing a release where it lacks the privilege.
- **Enforced:** test: `tests/test_provider_extras.py::test_the_table_names_exactly_what_each_extra_declares`, `::test_a_selected_provider_missing_its_package_stops_the_api_naming_the_extra`, `::test_the_application_imports_without_the_provider_packages`, `::test_the_installers_reader_agrees_with_the_api`, `::test_every_installer_takes_its_extras_from_the_one_reader`, `tests/test_single_pgweb_hardening.py::test_both_profiles_log_in_as_the_read_only_role_not_the_owner`, `::test_the_role_cannot_write`, `::test_the_role_cannot_change_a_grant`, `::test_the_role_reads_and_holds_nothing_else`
- **Source:** the operator's ruling on existing libraries (2026-11-22, kept privately); `pyproject.toml` (`[project.optional-dependencies]`); `central_command/integrations/provider_extras.py`; `central_command/api/app.py` (`_refuse_missing_provider_extras`); `deploy/env-lib.sh` (`cc_python_extras`); `deploy/k3s/cc-update.sh` (`python_extras`); `central_command/db/schema.sql` (the `cc_pgweb` block); `deploy/k3s/85-pgweb.yaml`; `deploy/single/compose.yaml`; `deploy/AIRGAP.md`; DL-153, DL-228, DL-234

### DL-236 — The sandbox reaches the internet and no private address range

- **Status:** active
- **Date:** 2026-11-25
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**The agent sandbox is CONTAINMENT, not restriction.**" On the multi-node profile a sandbox pod's egress is the internet only: RFC 1918, the RFC 6598 shared range and link-local are excluded, and the cluster's DNS pods are allowed on port 53. The previous allow-everything policy is tombstoned, because NetworkPolicies add up.
- **Why:** Amends DL-005, which left the deployment's own services reachable on the reasoning that the sandbox holds no credentials. A reach test on 2026-11-25 opened a connection from a sandbox pod to the cluster's Postgres, whose password is a literal in a public manifest, so the missing credential did not protect that store. The operator ruled that the sandbox exists so an agent can work freely without breaking things, that it is not a defence against a malicious actor, and that the posture should be an established one, not a design of our own. A survey of sandbox projects found none that fits both profiles better than the existing runner; the default of kubernetes-sigs/agent-sandbox (public internet allowed, private ranges and the metadata address blocked) was borrowed as a policy change. What is lost is reading the deployment's services from inside a sandbox; no shipped tool did that. The single-node profile is unchanged: its sandbox containers run under rootless Podman with no NetworkPolicy, and its services listen on the host's loopback.
- **Enforced:** test: `tests/test_sandbox_isolation.py::test_the_sandbox_reaches_the_internet_and_no_private_range`, `tests/test_k3s_removed.py::test_no_tombstone_still_has_a_manifest`; the live network is the README's sandbox reach drill
- **Source:** the operator's ruling (2026-11-25); `deploy/k3s/60-sandbox.yaml` (the `internet-egress` policy); `deploy/k3s/removed.txt`; `deploy/k3s/README.md` ("Sandbox reach drill"); DL-005

### DL-237 — Gmail and Google Calendar can be reached through Google's own MCP servers; Google's approval questions are the operator's to answer

- **Status:** active
- **Date:** 2026-11-26
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "`CC_GOOGLE_PROVIDER=mcp` answers google.py's envelopes through Google's own MCP servers, and an approval Google asks for is never answered by code"
- **Why:** Amends DL-234 and DL-235. Google's Workspace AI Tools Addendum (effective 2027-02-01) requires access that an AI agent drives to go through Google's MCP servers rather than the REST APIs, so the operator approved (2026-11-26) a third value of the one switch, built now and switched by the operator later: `mcp` routes `email_facade._call` and `calendar_facade._call` to `integrations/google_mcp.py`, which answers the REST client's envelopes and error classes (mail 422/503, calendar 500 and `{ok:false}`) through google.py's own validators, normaliser and event flags, with the same three settings, the same cached google-auth credentials and the same `google` extra; `n8n` stays the default and `native` is unchanged. The servers' wire facts were verified against the live servers and Google's docs on 2026-11-26: stateless JSON-RPC over POST, protocol 2026-07-28, `Mcp-Method`/`Mcp-Name` headers (Google answers -32020 without them), the form-elicitation capability in `params._meta`, JSON or SSE answers. Library first: the pinned `mcp` 1.30.0 speaks protocol 2025-11-25 and has neither the headers nor `input_required`; `mcp` 2.3.0 has both but needs `httpx2` and `mcp-types` and a major move of a package pydantic-ai's MCP client uses, which means regenerating `requirements.lock`, so the client is a small httpx module. Approval is the operator's act: an `input_required` answer is never answered in the request path (refused naming `python -m central_command.google_mcp_grant`, no second request), and the grant command shows Google's question and choices at a terminal, sends only the typed choice, refuses without a TTY and prints nothing a mail holds; a write tool is asked about only by name, with a call aimed at a target that does not exist, because a write made to trigger a prompt is a write. What the MCP tools cannot give is refused or left empty, never fetched over REST (that is the access the switch exists to leave): no attachment-bytes tool (mode `attachment` is a 422, the file is named "not read"); mail send already refuses on every Gmail path; Google refuses RAW MIME for a message with attachments or non-body parts, and the FULL_CONTENT read used then has no headers, so `list_unsubscribe`, `list_unsubscribe_post`, `authentication_results` and `dkim_signatures` are empty (not eligible for one-click unsubscribe), `from`/`to`/`cc` are rebuilt from Google's address lists and display names, an attachment's `size` is None and `is_inline` False, an inline calendar part has no `inline_text`, and `body_truncated` is False; `mark_message_spam` answers no labels (`label_ids` is []); search is by thread, so `list` returns every message of every matching thread (a superset of `messages.list`: re-read, never skipped, but a thread's non-matching messages, the operator's own replies included, are new references), bulk dismiss refuses a match in which a conversation holds more than one listed message, because nothing says which matched, and a page from which Google withheld threads (`omittedContent`) is a 422 only when the reason is a missing approval; Google's own filtering (a suspicious sender, suspected prompt injection) is logged at warning level and the rest listed, because anyone can send such a mail and a refusal would stop every poll; `create_event` takes no client-chosen id, so DL-219's duplicate check is lost here (the id is validated and not sent, and a create retried after a lost answer can land twice; a read before the create would be the similarity guess DL-219 forbids); `update_event` adds and removes attendees, so a replacement list is sent as the difference against a read of the event (two calls, not one PATCH); the list asks for every event type, as REST's unset `eventTypes` returned them. Unverified until the live site is switched: whether `list_events` expands recurring events as REST's `singleEvents=true` did, whether it returns cancelled events, whether Google asks about a write aimed at a target that does not exist, and the exact header values Gmail would have given for a RAW message (they are rebuilt by the standard library's `email` parser).
- **Enforced:** test: `tests/test_google_mcp.py::test_every_call_sends_the_headers_and_meta_google_requires`, `::test_a_json_and_an_event_stream_answer_read_the_same`, `::test_a_raw_message_normalises_exactly_as_the_rest_client_does`, `::test_raw_refused_for_attachments_falls_back_to_full_content`, `::test_input_required_is_refused_naming_the_grant_command_and_never_answered`, `::test_a_calendar_write_google_wants_approved_is_a_no_not_an_outage`, `::test_attachment_bytes_are_refused_without_a_request`, `::test_send_is_refused_on_the_mcp_path_and_reaches_no_server`, `::test_a_thread_google_filters_does_not_stop_the_list_and_is_logged`, `::test_list_follows_pages_reads_long_threads_and_dedupes`, `::test_a_revoked_refresh_token_is_the_re_consent_message`, `::test_list_events_matches_the_rest_client_and_asks_for_every_event_type`, `::test_create_event_sends_no_client_id_and_answers_the_rest_envelope`, `::test_update_event_sends_the_attendee_difference_against_the_event_now`, `::test_the_probe_asks_the_mcp_hosts_unauthenticated`, `tests/test_google_mcp_grant.py::test_it_refuses_to_run_without_a_terminal_and_sends_nothing`, `::test_googles_question_is_shown_and_only_the_typed_choice_is_sent`, `::test_cancel_or_end_of_input_sends_nothing`, `::test_a_write_tool_is_asked_about_only_by_name_and_aimed_at_nothing`, `tests/test_provider_extras.py::test_the_installers_reader_agrees_with_the_api`, `tests/test_governance.py::test_the_graph_write_modules_are_banned_in_every_import_spelling`, `tests/test_bulk_dismiss.py::test_a_conversation_search_refuses_a_match_it_cannot_pin`
- **Source:** the operator's approval of 2026-11-26; Google's Workspace MCP docs (https://developers.google.com/workspace/guides/mcp-elicitation, https://developers.google.com/workspace/gmail/api/reference/mcp, https://developers.google.com/workspace/calendar/api/v3/reference/mcp), fetched 2026-11-26; `central_command/integrations/google_mcp.py` (module docstring); `central_command/google_mcp_grant.py`; `central_command/integrations/email_facade.py` and `calendar_facade.py` (`_google`); `central_command/heartbeat/probes.py` (`GOOGLE_MCP_HOSTS`, `google_hosts`); `central_command/selfcheck.py` (`_check_google_mail`); `central_command/integrations/provider_extras.py`; `deploy/env-lib.sh` (`cc_python_extras`); `central_command/config.py` (`google_provider`); docs/ARCHITECTURE.md §3; DL-219, DL-234, DL-235

### DL-238 — On Gmail an agent proposes a draft and the operator sends it; the draft is created through Google's MCP server

- **Status:** active
- **Date:** 2026-11-27
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "**Agents do not send mail on Gmail; they propose a DRAFT the operator sends**"
- **Why:** Amends DL-237 and DL-201. The operator ruled on 2026-11-26 that agents do not send mail on Gmail, and that a draft the operator sends personally is the replacement. `mail.draft` is a new gated capability (pack `mail-draft-propose`, tool `propose_mail_draft`, default gate human approval) whose Executor handler creates one draft in the operator's Gmail with Google's Gmail MCP `create_draft`; the operator opens it (the result records the draft id, thread id and view URL Google returns) and sends it or deletes it. It is offered only when Gmail is reached through Google's MCP server (`CC_GOOGLE_PROVIDER=mcp` and no Exchange): `packs._offered` withholds it everywhere else, through a "google-mcp" provider name that refines "gmail" so every other capability's offer is unchanged, and `email_facade.draft` refuses on the other providers before any socket opens, because neither the n8n façade nor the REST client has a draft mode and the shipped workflow's validator must keep matching it (the `draft` mode is served by `integrations/google_mcp.py` alone, through the same `_gmail` call and the same refusal of an approval question: the request path never answers Google's). `mail.send` stays exactly as it was (Exchange only). The arguments are `to`, `cc`, `bcc` (plain addresses, no display name), `subject`, `body` (plain text), and `reply_to` (the provider uuid of the mail being answered, which the tool resolves as `propose_mail_send` does and the client passes as `replyToMessageId`); a `to` or a `reply_to` is required; no attachment, no HTML body and no signature flag, so Google's default for the signature stands, and any other argument is refused. The shape rules are one `ARG_SPECS` entry both tiers run (the client runs it again before its request). The mark is reversible with no acknowledgement, unlike `mail.send`: the draft sits in the operator's own Drafts, nobody else sees it, and a wrong one is deleted; this is the mark `calendar.create_event` carries, and for the same reason. The drafted body is agent-written text that goes to a third party if the operator sends it, so the proposal takes the checks `mail.send` takes and no new ones: the capability name and the shape are validated in the run (`_validate_proposal`), the evidence is a `mailbox` description built from the headers and never a quote, the tool builds the proposal itself and so carries no confidence, and the tool is kept out of consults. The accepted gap: Google's `create_draft` takes no client-supplied id, so a create whose answer was lost and is retried can leave two drafts. Handled as the MCP provider's calendar create handles the same gap (DL-237, DL-219): the Executor does not use the action key, and nothing reads the Drafts folder for a similar draft first, because that would be the similarity guess DL-219 forbids; the second draft is the operator's to delete. A create that is answered without a draft id is a refusal, not an outage (it lands FAILED naming the Drafts folder), because a retry there would make a second draft. The grant command (`python -m central_command.google_mcp_grant --tool create_draft`) can ask Google about the tool: its probe passes a `replyToMessageId` no mailbox holds and no recipient, and because it is unverified whether Google rejects that before it creates anything, the command prints, before it sends the probe, that an empty draft may appear in Drafts and can be deleted. Unverified until a live site is switched: whether Google asks for an approval of `create_draft`, whether it creates a draft for an unknown `replyToMessageId` and what a reply with no `to` is addressed to, whether the subject of a reply is kept or replaced, and whether `viewUrl` is always present (an absent one is left out of the result line).
- **Enforced:** test: `tests/test_mail_draft.py::test_a_draft_is_proposed_reversible_with_what_the_operator_reads`, `::test_a_reply_pins_the_provider_uuid_the_mailbox_answered`, `::test_the_draft_tool_is_classified_everywhere_mail_send_is`, `::test_a_malformed_draft_is_refused_with_the_reason`, `::test_the_executor_creates_the_draft_and_records_how_to_open_it`, `::test_the_facade_refuses_a_draft_outside_google_mcp_before_any_socket`, `::test_an_approved_draft_reaches_google_as_one_create_draft_and_nothing_else`, `tests/test_google_mcp.py::test_a_draft_is_created_with_plain_text_arguments_only_and_never_sent`, `::test_no_code_path_names_a_send_tool`, `::test_a_draft_google_wants_approved_is_refused_naming_the_grant_command`, `::test_a_draft_answered_without_an_id_is_a_refusal_not_a_retry`, `::test_a_create_retried_after_a_lost_answer_can_land_twice_and_nothing_looks_for_the_first`, `::test_a_draft_is_refused_clearly_on_the_other_google_providers`, `tests/test_google_mcp_grant.py::test_the_draft_probe_warns_before_it_is_sent_and_never_names_a_send_tool`, `::test_every_write_probe_targets_something_that_cannot_exist`, `tests/test_exchange_cutover.py::test_the_draft_is_withheld_on_the_n8n_default_and_the_rest_client`, `::test_the_draft_is_offered_on_google_mcp_beside_everything_gmail_offers`, `::test_a_configured_exchange_still_wins_over_the_mcp_switch`, `::test_mail_draft_is_reversible_and_says_that_nothing_is_sent`, `tests/test_no_live_world.py::test_an_unfaked_facade_approval_lands_failed_never_retry_pending`
- **Source:** the operator's ruling of 2026-11-26 (kept privately); Google's Gmail MCP reference (https://developers.google.com/workspace/gmail/api/reference/mcp), the `create_draft` schema as the server listed it; `central_command/runtime/tools.py` (`propose_mail_draft`); `central_command/runtime/packs.py` (`mail-draft-propose`, `_provider_names`, `_offered`); `central_command/gateway/capabilities.py` and `central_command/gateway/executor.py` (`mail.draft`, `_mail_draft`); `central_command/contract/args.py` (`ARG_SPECS`, `_mail_draft_shape`); `central_command/integrations/email_facade.py` (`draft`); `central_command/integrations/google_mcp.py` (`_mail_draft`); `central_command/google_mcp_grant.py`; docs/ARCHITECTURE.md; docs/PRD.md FR-27; DL-201, DL-219, DL-237

### DL-239 — The dismissal auditor verifies a claim against the source with read-only packs it is granted; no grant can give it anything but a read

- **Status:** active
- **Date:** 2026-12-02
- **Rule:** [AGENTS.md](../../AGENTS.md) — "**The dismissal auditor holds reads and nothing else, whatever its grants say.**"
- **Why:** Amends DL-231 (what the auditor is given; not who may decide, DL-002). DL-231 kept the auditor tool-less and made it challenge any dismissal resting on a fact the mail does not contain, accepting more challenges as the cost. In use that meant the operator did the check: a boilerplate acknowledgement dismissed as "already tracked as a ticket" was challenged because the auditor could not see the ticket. The operator ruled on 2026-12-02, three times the same day. First: the auditor validates a proposal's claims by retrieving the referenced source or querying for others (a ticket that exists or does not, a sender who did or did not write), and holds every read-only permission presumptively. Second: not the web. An agent that reads untrusted mail beside every private reader holds no outbound channel by default, because a fetched URL or a search query can carry private data out and no gate covers a read; the claims it verifies need no open web. Third: through grants, the mechanism every other agent uses, not a second one in code. So it is granted every pure-read pack over the deployment's own sources as ordinary `agent_grant` rows, seeded once (`seed:auditor-read-packs`; a revoked pack is never handed back), visible and revocable in the cockpit; the operator may grant a web pack. What stays in code is the floor, because the auditor is part of the gate: `packs.auditor_packs` assembles only a granted pack with no gated capability whose tools are all reads, and never `session-recall` (its own past verdicts are not source material, DL-214), `consult` (another agent's answer is an account, not a source) or `sandbox` (not a read). A grant cannot widen that. A new read pack does not reach it by itself: a test fails until the pack is added to the default set and the seed or named with its reason. It concurs on what the mail shows plus what it read; a check that contradicts the claim, or one it could not make, is a challenge naming the fact. No audit parks: a read whose dependency is down fails the run into the existing auditor-error path, so the item stays with the operator. The calls it made are recorded (`checks`) on the audit record and on `audit.verdict`, so a verdict can be read beside what it rests on. Independence is unchanged in kind: the drafter's reason is still a claim, and the auditor reads the sources, never the drafter's summary of them. Cost, accepted: an audit is now a multi-request run on the auditor's model instead of one request, bounded by `run_request_limit`. The roster-widening seeds read "holds an active grant" as "takes toolsets"; each already names the auditor as excluded and a new one must. The graph auditor is unchanged (DL-175: it judges from the raw rows it is handed).
- **Enforced:** test: `tests/test_auditor_reads.py::test_the_default_grant_is_every_pure_read_pack_and_each_exception_is_named`, `::test_the_schema_seed_grants_exactly_the_default_set_once`, `::test_the_auditor_holds_its_read_grants_in_the_database`, `::test_a_grant_can_never_give_the_auditor_anything_but_a_read`, `::test_the_built_agent_carries_the_tools_and_the_section_under_any_charter`, `::test_the_charter_and_input_tell_it_to_check_and_when_to_challenge`, `::test_a_claim_the_source_confirms_is_concurred_and_the_check_is_recorded`, `::test_a_claim_the_source_contradicts_is_challenged`, `::test_a_down_source_fails_the_audit_to_the_human_gate_and_never_parks`; sql: `central_command/db/schema.sql` (the `seed:auditor-read-packs` block)
- **Source:** the operator's rulings of 2026-12-02; `central_command/gateway/auditor.py` (`build_auditor`, `_run_audit`, `_checks`, `audit_prompt`); `central_command/runtime/packs.py` (`AUDITOR_DEFAULT_PACKS`, `auditor_packs`, `auditor_granted_packs`, `AUDITOR_NEVER_PACKS`, `AUDITOR_NOT_SEEDED_PACKS`, `auditor_charter_section`); `central_command/runtime/auditor_profile.py`; DL-002, DL-214, DL-231

### DL-240 — Every email is considered: the feed and the backlog list every place but drafts, and sent mail is told as the operator's own

- **Status:** active
- **Date:** 2026-12-02
- **Rule:** [.claude/rules/integrations.md](../../.claude/rules/integrations.md) — "The sender key never relates mail the operator SENT"
- **Why:** The feed listed `in:inbox newer_than:1d` and the backlog `in:inbox`, so the operator's sent mail, anything filed out of the inbox, spam and trash were never considered. The operator ruled on 2026-12-02: every email is considered, sent and received, every folder and label, for both the live feed and the backlog sweep; "skipped" means "never considered", and mail rules that dismiss mail are fine and stay. Sent mail is valuable even when it ends up dismissed: it may close a tracked task, commit the operator to something or record a fact. So the defaults are `in:anywhere -in:drafts newer_than:1d` and `in:anywhere -in:drafts` (Google's search-operator help: `in:anywhere` "includes emails in Spam and Trash"; a leading `-` excludes). Drafts stay out on purpose: a draft is mail nobody sent or received, and it changes under edit. Each provider record carries `labels` (lowercase: `inbox`, `sent`, `spam`, `trash`, `drafts`, else the label or folder name as the provider gives it), `to` and `cc`; the work item stores them with a `direction` (`sent` when the labels hold `sent` and not `inbox`, `received` otherwise, and no key when the labels are unknown: absent, never guessed). The prompt tells the truth about direction in the INPUT, not only the charter, because the live triage charter is an operator-saved version code cannot change: a sent mail's age line says the operator SENT it and asks what it closes, commits them to and records, and a mail in spam or trash is said to sit there as a fact, not a verdict; received mail keeps its pinned sentence. Three sender-based mechanisms skip sent mail, because its sender is always the operator: the relatedness lock's sender key (it would serialise all sent mail and, on a corporate domain, hold it against every colleague's mail; thread, subject and entity keys still relate it), the standing mail rules (Python and the SQL twin), and the recurrence count. The providers honour the query: Gmail REST and the n8n façade pass it through; Gmail over MCP searches by thread, so `_in_scope` drops a message a negated place names (`-in:drafts`) and treats `in:anywhere` as no filter, and the search's labels ride each reference because the message read may not carry them; Exchange lists every mail folder for `in:anywhere` minus each `-in:` folder, deduplicated by message id, and filters and sorts Sent Items on the sent time (coded to the exchangelib field reference, unverified against a real server). A backlog sweep is progress through one query, so a changed `CC_BACKLOG_QUERY` starts it again from the top and a sweep completed under the old query no longer reads as done. Cost, accepted: the first sweep after the change re-lists the whole mailbox and enrols everything not yet known, sent mail included.
- **Enforced:** test: `tests/test_relatedness_hold.py::test_the_sender_key_never_relates_mail_the_operator_sent`, `tests/test_mail_rules.py::test_matching_semantics`, `tests/test_email_age_context.py::test_mail_the_operator_sent_is_told_as_their_own_outgoing_mail`, `tests/test_email_age_context.py::test_received_and_unknown_direction_keep_the_pinned_sentence`, `tests/test_backlog.py::test_a_changed_backlog_query_starts_the_sweep_again_from_the_top`, `tests/test_google_mcp.py::test_an_inbox_query_leaves_out_a_threads_messages_that_are_not_in_the_inbox`, `tests/test_exchange.py::test_anywhere_lists_every_mail_folder_but_the_negated_ones`
- **Source:** the operator's ruling of 2026-12-02; `central_command/config.py` (`feed_query`, `backlog_query`); `central_command/ingest/ledger.py` (`mail_direction`, `_direction_fields`); `central_command/ingest/dispatcher.py` (`email_age_line`, `email_folder_line`); `central_command/ingest/feed.py` (`backlog_view`); `central_command/db/repo.py` (`_same_sender`); `central_command/integrations/google_mcp.py` (`_in_scope`); `central_command/integrations/exchange.py` (`list_refs`, `_labels`); DL-203, DL-208, DL-237
