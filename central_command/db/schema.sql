-- Central Command spine schema (Phase 1).
-- Minimal but real — the shape the domain model grows into. DBOS manages its own
-- tables alongside these. Actions/evidence are jsonb on the proposal for now
-- (normalize later). See the Phase-1 plan §3.

create table if not exists agent (
    id          text primary key,
    name        text not null,
    model       text not null,            -- e.g. 'anthropic:claude-sonnet-5'
    charter     text not null,            -- system prompt (v1: static)
    created_at  timestamptz not null default now()
);

-- Roster as data (Phase 4, D24). The agent row IS the roster entry: membership,
-- taskability/consultability/conversational lanes, recorded deviations from
-- uniform management, and the lifecycle status. Hire/retire is a DIRECT
-- operator action with an event-log record (The operator, 2026-07-22) — internal
-- state, not a world write, so no proposal gate. History (sessions, charters,
-- events, grants) is keyed by agent_id and never deleted; retire is a status
-- flip with a recorded reason.
alter table agent add column if not exists role text not null default '';
alter table agent add column if not exists status text not null default 'ACTIVE';  -- ACTIVE | RETIRED
alter table agent add column if not exists taskable boolean not null default false;
alter table agent add column if not exists consultable boolean not null default false;
alter table agent add column if not exists conversational boolean not null default false;
alter table agent add column if not exists deviations text not null default '';
alter table agent add column if not exists template text;                          -- hire template id (null = founding roster)
alter table agent add column if not exists hired_by text;                          -- operator (recorded at hire)
alter table agent add column if not exists retired_reason text;
alter table agent add column if not exists retired_at timestamptz;
-- Per-agent model + thinking level (2026-08-19). `model` finally MEANS something:
-- it used to be a placeholder (`hire_agent` stored the agent's own id and the
-- seeds below stored the id too) that nothing read. '' is the UNSET sentinel in
-- both columns — the run then falls through to CC_MODEL_<AGENT_ID>, then to the
-- global default. `thinking` is a THINKING_LEVELS value (off|low|medium|xhigh).
alter table agent add column if not exists thinking text not null default '';
-- Domain graph stewardship (2026-08-22): an expert's steward group lives
-- INSIDE the shared read set (all agents read it) but is that agent's
-- primary write target. Underscore, never colon — see private_group's note
-- on graphiti_core's group_id charset.
alter table agent add column if not exists steward_group text not null default '';

-- The founding roster, seeded as data (formerly runtime/roster.py's frozen
-- tuple). `on conflict do nothing` + the role=''-guarded updates below make
-- this idempotent without ever overwriting operator edits: the updates only
-- fire while the row still carries the pre-D24 empty defaults.
--
-- `role` is DELIBERATELY not in the column list: it must land as the column's
-- '' default so the guarded updates below can fire and set the taskable /
-- consultable / conversational lanes. Seeding role here instead (as this did
-- until 2026-07-25) satisfied the guard on the FIRST insert and skipped every
-- update, so a freshly-created database booted the whole founding roster with
-- taskable = consultable = false — jira-expert and litellm-manager were not
-- taskable and no agent was consultable. The desktop never showed it: its rows
-- predate the change, so the updates had already run there. It surfaced on the
-- migration to the anchor node, where the test database was built from scratch.
insert into agent (id, name, model, charter) values
    ('inbox-triage',    'Inbox Triage',    '', 'triage email into gated Jira + knowledge-graph proposals'),
    ('jira-expert',     'Jira Expert',     '', 'Jira hygiene: advisory consultation + operator-tasked changes'),
    ('auditor',         'Auditor',         '', 'independently re-derive no-action claims before they close'),
    ('orchestrator',    'Orchestrator',    '', 'orchestrate multi-agent projects; route unassigned tasks (D7)'),
    ('litellm-manager', 'LiteLLM Manager', '', 'manage the self-hosted LiteLLM proxy: models + provider mappings (spend read-only)'),
    ('coach',           'Coach',           '', 'draft governed charter edits from the operator''s coaching signals'),
    ('confluence-expert', 'Confluence Expert', '', 'Confluence practice: advisory consultation + operator-tasked changes'),
    ('wiki-agent',      'Wiki Agent',      '', 'authors Confluence pages from team knowledge: org charts, contacts, project overviews, diagrams')
on conflict (id) do nothing;

-- Clear the vestigial placeholder on databases seeded before `model` meant
-- anything: every row (seeded or hired) carried its own id there. Idempotent,
-- and it can never touch an operator's real choice — no model alias is its
-- agent's id.
update agent set model = '' where model = id;

update agent set role = 'triage email into gated Jira + knowledge-graph proposals',
    taskable = false, consultable = true, conversational = false,
    deviations = 'not taskable: its work arrives through the ledger''s atomic claims — direct tasking would bypass thread locks (the gap M9 closed). consultable since 2026-08-05 (operator decision: the whole active roster is consultable ahead of coaching-driven usage; auditor excepted for gate independence)'
    where id = 'inbox-triage' and role = '';
update agent set role = 'Jira hygiene: advisory consultation + operator-tasked changes',
    taskable = true, consultable = true, conversational = false, deviations = '',
    steward_group = 'domain_jira'
    where id = 'jira-expert' and role = '';
update agent set role = 'independently re-derive no-action claims before they close',
    taskable = false, consultable = false, conversational = false,
    deviations = 'not taskable/consultable: the auditor is part of the GATE — its value is independence from the agents it audits; the purpose-shaped equivalent is POST /api/dismissals/audit'
    where id = 'auditor' and role = '';
update agent set role = 'orchestrate multi-agent projects; route unassigned tasks (D7)',
    taskable = true, consultable = true, conversational = false,
    deviations = 'consultable since 2026-08-05 (operator decision: the whole active roster is consultable ahead of coaching-driven usage; auditor excepted for gate independence). Holds NO propose tools and no write path — it assigns work (internal state) and reports; every world change rides a granted agent''s gated proposal.'
    where id = 'orchestrator' and role = '';
update agent set role = 'manage the self-hosted LiteLLM proxy: models + provider mappings (spend read-only)',
    taskable = true, consultable = true, conversational = true,
    deviations = 'consultable since 2026-08-05 (operator decision: the whole active roster is consultable ahead of coaching-driven usage; auditor excepted for gate independence — the earlier reason, no agent-to-agent advisory use for proxy administration, was superseded by enable-ahead-of-coaching)'
    where id = 'litellm-manager' and role = '';
update agent set role = 'draft governed charter edits from the operator''s coaching signals',
    taskable = false, consultable = true, conversational = true,
    deviations = 'consultable since 2026-08-05 (operator decision: the whole active roster is consultable ahead of coaching-driven usage; auditor excepted for gate independence). A consult can only ASK it things — an agent wanting another agent''s charter edited is still a request to the operator, not a consult. not directly taskable: a coach run is not a free-text task — it carries the operator''s CURATED signals and re-checks the coach''s citations against them, and a plain task instruction can express neither, so tasking it would run the coach with the governance removed. It is still tasked, from the Coach dialog, and still lands on the board as a task'
    where id = 'coach' and role = '';
update agent set role = 'Confluence practice: advisory consultation + operator-tasked changes',
    taskable = true, consultable = true, conversational = false, deviations = '',
    steward_group = 'domain_confluence'
    where id = 'confluence-expert' and role = '';
update agent set role = 'authors Confluence pages from team knowledge: org charts, contacts, project overviews, diagrams',
    taskable = true, consultable = true, conversational = false, deviations = ''
    where id = 'wiki-agent' and role = '';

create table if not exists session (
    id          text primary key,
    agent_id    text not null references agent (id),
    -- Free text, no CHECK: a new wait needs awareness in the surfaces that read
    -- it, never a migration. RUNNING | AWAITING_HUMAN (a deferred call owes a
    -- result) | AWAITING_OPERATOR (a conversation between turns) |
    -- AWAITING_AGENTS (an orchestrator waiting on children) | AWAITING_RESUME
    -- (a resume leg that failed transiently — the sweep auto-retries this one) |
    -- AWAITING_CONTINUE (the run spent its request window and asked for
    -- another; NEVER auto-driven — that is the loop the limit exists to stop) |
    -- STOPPED (the OPERATOR stopped it at a node boundary; also never
    -- auto-driven — stopped stays stopped until they resume it) |
    -- DONE | FAILED
    status      text not null,
    run_state   jsonb,                    -- serialized Pydantic AI run state (for resume)
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);
-- Conversational sessions (Phase 3): 'conversation' sessions survive a text
-- reply into AWAITING_OPERATOR (the resting state between the operator's turns)
-- instead of going terminal; 'oneshot' is every email/task/coach run.
alter table session add column if not exists mode text not null default 'oneshot';
-- Per-session model override, set from the cockpit's model dropdown. NULL means
-- "the agent's configured default" (CC_MODEL_<AGENT_ID> then CC_DEFAULT_MODEL);
-- a value is a LiteLLM model id, validated against the proxy's /v1/models at
-- patch time and fed to resolve_model() as its explicit `model` argument.
alter table session add column if not exists model_override text;
-- Per-session thinking override (cockpit effort dropdown): null = deployment
-- default, else 'off' | 'low' | 'medium' | 'xhigh' (the set Qwen3.8's chat
-- template accepts — validated at the gateway, delivered as
-- chat_template_kwargs via extra_body in runtime/models.py).
alter table session add column if not exists thinking_override text;

create table if not exists proposal (
    id               text primary key,
    session_id       text not null references session (id),
    agent_id         text not null references agent (id),
    intent           text not null,
    actions          jsonb not null,      -- [Action, ...]
    evidence         jsonb not null,      -- [Evidence, ...]
    expected_effect  text,
    status           text not null,       -- PROPOSED | AWAITING_HUMAN | APPROVED |
                                          -- REJECTED | EXECUTING | EXECUTED | FAILED |
                                          -- WITHDRAWN (its task was cancelled for good;
                                          -- never decided, never deleted)
    idempotency_key  text not null unique,
    decision         jsonb,               -- {verdict, decider, rationale, at}
    provenance       jsonb,               -- {approver, source_refs, executed_at}
    created_at       timestamptz not null default now(),
    decided_at       timestamptz
);

create index if not exists proposal_status_idx on proposal (status);
create index if not exists proposal_session_idx on proposal (session_id);
create index if not exists proposal_created_at_idx on proposal (created_at desc);

-- Uncertainty triage (2026-07-29): the agent's OWN confidence in a proposal,
-- {level: high|medium|low, rationale}, validated by contract.Confidence before
-- it lands here. Nullable — most paths do not state one, and an absent
-- confidence is NOT the same as a low one.
alter table proposal add column if not exists confidence jsonb;

-- Consultation provenance (2026-07-30, doctrine Decision 2): when a consulted
-- specialist drafts the proposal itself, the consult chain lives here —
-- {consulted_by: <the asking agent>, caller_session_id: <its session>}. The
-- row's agent_id stays the DRAFTER; this records who asked. Null on every
-- other path.
alter table proposal add column if not exists origin jsonb;

-- The redraft link (epic-world-changed-redraft, 2026-10-28): a proposal the
-- drafter produced after its parent was Rejected or FAILED execution carries
-- {of: <parent id>, root: <first proposal of the chain>, cause: world_moved |
-- failed | rejected, world_moved_count}. Written only by park_proposal, null
-- on a first draft; the count rises only for a world-moved failure.
alter table proposal add column if not exists redraft jsonb;

-- Outage equivalence slice 3 (2026-07-31): the replay cursor for an APPROVED
-- proposal whose execution hit a TRANSIENT dependency failure. Status
-- RETRY_PENDING (never terminal FAILED — the operator's decision stands, the
-- world-change is what queues) and this row carries what a retry needs:
-- {completed_results, next_action_index, approver, attempts, last_error,
-- failed_capability, parked_at}. Null on every proposal that never outaged.
alter table proposal add column if not exists retry_state jsonb;

-- Gate overrides (epic-gate-overrides story 1, 2026-10-25): the durable,
-- once-only record of the override evaluation a parked proposal received —
-- {override_id, outcome: decided | shadow | parked, reason, at}. Written by a
-- compare-and-set where null (`repo.record_override_eval`), so a proposal is
-- evaluated exactly once whatever calls the hook. Null = no override was in
-- play when it parked (or the hook never reached it).
alter table proposal add column if not exists override_eval jsonb;

-- Work Ledger (Phase 2, M6). Durable per-email work item; the source of truth for
-- "what still needs doing". Enrollment is idempotent on message_id; the claim is
-- atomic; a row only goes terminal on a committed outcome. See DESIGN.md §4.
create table if not exists work_item (
    id           text primary key,
    message_id   text not null unique,     -- idempotent enrollment key
    thread_id    text,                     -- per-thread serialization (M9)
    feed         text not null,            -- live | backlog
    source       text not null,            -- fixture | api | gmail | exchange
    subject      text,
    payload      jsonb not null,           -- the raw email as fed to the agent
    received_at  timestamptz,              -- from the source; drives oldest-first
    state        text not null default 'UNPROCESSED',
                                           -- UNPROCESSED | CLAIMED | FOLD_PENDING |
                                           -- DISMISS_PENDING | PROCESSED | FOLDED | FAILED
                                           -- Terminal: PROCESSED, FOLDED, FAILED.
                                           -- FOLD_PENDING = covered by a proposal that
                                           -- has not been approved yet (M9).
                                           -- DISMISS_PENDING = agent claims no action
                                           -- needed; operator confirms or reopens (M14).
    session_id   text,                     -- set on claim-to-session
    attempts     int not null default 0,
    last_error   text,
    enrolled_at  timestamptz not null default now(),
    claimed_at   timestamptz,
    terminal_at  timestamptz
);

create index if not exists work_item_state_idx on work_item (state);
create index if not exists work_item_thread_idx on work_item (thread_id);
-- sessions.list's work_subject subselect (2026-08-12): without this, that
-- lookup seq-scans a table of full email bodies once PER LISTED SESSION —
-- measured 5042 cost x 200 loops = 10-24s per sessions.list call, which
-- presented as cockpit-wide timeouts. With it: ~300ms.
create index if not exists work_item_session_idx on work_item (session_id, enrolled_at);

-- M9: which proposal claims to cover this item. A fold is only *committed* when
-- that proposal is approved; if it is rejected the item returns to UNPROCESSED,
-- so folding can never silently drop an email.
alter table work_item add column if not exists folded_into text;
create index if not exists work_item_folded_into_idx on work_item (folded_into);
-- The dispatcher's pick order: live feed first, then oldest-first within feed.
create index if not exists work_item_pick_idx
    on work_item (state, feed, received_at, enrolled_at);

-- Source generalization (2026-07-29): WHAT a work item is, as distinct from
-- `source`, which is the TRANSPORT it arrived on (fixture | api | gmail). The
-- dispatcher's handler registry routes on `kind` — 'email' -> inbox-triage,
-- 'document' -> the knowledge-steward — and an unknown kind fails the item
-- loudly rather than defaulting to triage. Default 'email' so every existing
-- row keeps its meaning without a backfill.
alter table work_item add column if not exists kind text not null default 'email';
create index if not exists work_item_kind_idx on work_item (kind, state);

-- Recurrence lookups for triage context (2026-08-17): how many prior
-- individual dismissals came from this sender.
create index if not exists work_item_sender_idx on work_item ((payload->>'from'));

-- Relatedness lock, second key (2026-08-19): the normalized subject. A GENERATED
-- column so every enroll/hydrate path — email, document, provider refs, future
-- sources — gets it with no Python call site to forget. Must stay in step with
-- `ledger.normalized_subject` (a parity test in tests/test_ledger.py pins it).
-- Empty/absent subjects normalize to NULL, so subjectless items never lock each
-- other. The claim queries in repo.py skip any item sharing a thread_id OR a
-- subject_key with one that is in flight or awaiting an operator verdict.
alter table work_item add column if not exists subject_key text
    generated always as (
        nullif(lower(btrim(regexp_replace(subject, '^\s*((re|fwd|fw)\s*:\s*)+', '', 'i'))), '')
    ) stored;
create index if not exists work_item_subject_key_idx on work_item (subject_key);

-- Relatedness lock, third key (2026-08-19): the sender's registrable domain,
-- so healthplan mail from no-reply@, member-services@ and pharmacy@ all lock as one
-- family. Generic mailbox providers fall back to the FULL address — two
-- strangers on gmail.com are not related. GENERATED for the same reason as
-- subject_key: hydration updates payload and the key follows automatically.
-- ponytail: two-label registrable domain plus a short second-level ccTLD list,
-- not a full public-suffix table. The bare two-label rule keyed 222 real items
-- as one 'co.uk' family (measured 2026-08-19), so common ccTLD pairs take three
-- labels; an exotic suffix outside the list still over-freezes its pair, which
-- is near-free under the cost model — upgrade to a suffix table if it bites.
alter table work_item add column if not exists sender_key text
    generated always as (
        case
          when substring(lower(payload->>'from') from '@([a-z0-9.-]+)') is null then null
          when substring(substring(lower(payload->>'from') from '@([a-z0-9.-]+)') from '[^.]+\.[^.]+$')
               in ('gmail.com','googlemail.com','yahoo.com','hotmail.com','outlook.com',
                   'live.com','msn.com','icloud.com','me.com','aol.com','proton.me',
                   'protonmail.com','pm.me','comcast.net','att.net','verizon.net','sbcglobal.net')
              then substring(lower(payload->>'from') from '([a-z0-9._%+-]+@[a-z0-9.-]+)')
          when substring(substring(lower(payload->>'from') from '@([a-z0-9.-]+)') from '[^.]+\.[^.]+$')
               in ('co.uk','org.uk','ac.uk','gov.uk','co.nz','com.au','net.au','org.au',
                   'co.jp','ne.jp','or.jp','com.br','co.in','co.za','com.mx','com.sg',
                   'com.hk','co.kr','com.tw','com.cn')
              then coalesce(
                     substring(substring(lower(payload->>'from') from '@([a-z0-9.-]+)') from '[^.]+\.[^.]+\.[^.]+$'),
                     substring(substring(lower(payload->>'from') from '@([a-z0-9.-]+)') from '[^.]+\.[^.]+$'))
          else substring(substring(lower(payload->>'from') from '@([a-z0-9.-]+)') from '[^.]+\.[^.]+$')
        end
    ) stored;
create index if not exists work_item_sender_key_idx on work_item (sender_key);

-- Semantic freeze (2026-08-19): the item's embedding, computed once at claim
-- time by the dispatcher (the one seam every path and every source passes
-- through) and compared against in-flight items' vectors before a run starts.
-- NOT generated — it costs an embedder call, so it is written, not derived.
alter table work_item add column if not exists embedding jsonb;

-- Relatedness lock, fourth key (epic relatedness-hold, 2026-11-02): the ENTITIES
-- the item is about — "porsche", "usaa", an order number — extracted once at
-- claim time by the triage model (`ingest/entities.py`) from the hydrated text,
-- normalized to lowercase names with the operator, places and mail providers
-- dropped (those are hubs that would relate everything to everything). Two
-- items sharing one key are related whatever their thread, subject or sender:
-- a quote from one insurer and a service mail from a dealer about the same car
-- never run as two sessions. NOT generated — it costs a model call — and it is
-- TEXT, so `graph_reembed`'s clearing of every ledger vector cannot erase it.
-- NULL means "not extracted yet" (a refs-only stub, or an item claimed before
-- this column existed); the dispatcher fills it after hydration and re-asks the
-- lock, exactly as it does for the subject and sender keys.
alter table work_item add column if not exists entity_keys text[];
create index if not exists work_item_entity_keys_idx on work_item using gin (entity_keys);

-- Outage equivalence slice 4 (2026-07-31). A run that died because the PROVIDER
-- was down is not the item's fault, so a transient release hands the attempt
-- back (see `repo.release_work_item`) and there is NO exhaustion on that path —
-- an email queued during a week-long outage must still process afterwards.
-- What stops it hot-looping is `not_before`: the claim query skips a row whose
-- backoff has not elapsed. `transient_releases` is the backoff's exponent, kept
-- separate from `attempts` precisely because the two count different things
-- (the item's own failures vs. the dependency's).
alter table work_item add column if not exists not_before timestamptz;
alter table work_item add column if not exists transient_releases int not null default 0;

-- The event log (Phase 2, M8). One durable append-only log serving all four jobs
-- from DESIGN.md: proactivity, collaboration, audit, observability. Append-only by
-- convention — nothing in the codebase updates or deletes a row here.
--
-- `id` is the total order AND the SSE resume cursor: a browser reconnects with
-- Last-Event-ID and gets everything it missed, so a refresh never loses updates.
create table if not exists audit_event (
    id          bigserial primary key,
    kind        text not null,            -- dotted namespace: work.claimed | proposal.decided | ...
    ref_id      text,                     -- the subject: proposal_id, item_id, session_id
    actor       text,                     -- operator | dispatcher | agent:<id> | system
    payload     jsonb,
    created_at  timestamptz not null default now()
);

create index if not exists audit_event_ref_idx on audit_event (ref_id);
create index if not exists audit_event_kind_idx on audit_event (kind, id);

-- Pre-M8 databases have the table without `actor`; add it in place.
alter table audit_event add column if not exists actor text;

-- Governed charters (Phase 3, M11). An agent's charter is versioned guidance:
-- exactly one CURRENT version per agent (partial unique index below), history
-- immutable, and a revert is a NEW version carrying an old version's content —
-- the story stays append-only. Agents never write here: versions come from the
-- operator API (Phase 4 adds agent-PROPOSED edits through the approval gate).
-- No version rows = the agent runs on its built-in code charter ("v0").
create table if not exists guidance_version (
    id          bigserial primary key,
    agent_id    text not null references agent (id),
    version     int  not null,            -- monotonic per agent, 1..n
    content     text not null,            -- the charter text
    status      text not null,            -- CURRENT | SUPERSEDED
    rationale   text,                     -- why this version exists (audit + coaching)
    created_by  text not null,            -- operator | agent:<id> (Phase 4)
    created_at  timestamptz not null default now(),
    unique (agent_id, version)
);

create unique index if not exists guidance_one_current_idx
    on guidance_version (agent_id) where status = 'CURRENT';

-- A charter version links back to the proposal that produced it (coached
-- edits only — operator-typed saves leave this null, never backfilled).
alter table guidance_version add column if not exists proposal_id text;

-- First-class Tasks (Phase 4, SC-2 groundwork). An operator-created unit of
-- work for the team — distinct from email work_items, which arrive via the
-- ledger. An unassigned task (agent_id null) parks in NEW, visibly awaiting
-- the orchestrator (D7 — not built; this is its slot). An assigned task runs
-- the agent over the same durable spine as everything else: any proposal it
-- makes parks in the Decisions Inbox, and the task resolves when its session
-- does.
create table if not exists task (
    id           text primary key,
    title        text not null,
    instructions text not null,            -- the operator's ask, verbatim (trusted input)
    agent_id     text,                     -- null = unassigned, awaiting orchestrator (D7)
    status       text not null default 'NEW',
                                           -- NEW | ASSIGNED | IN_PROGRESS | REVIEW |
                                           -- DONE | FAILED | CANCELLED
                                           -- Terminal: DONE, FAILED, CANCELLED.
                                           -- REVIEW = a proposal from this task is
                                           -- awaiting the operator.
    session_id   text,                     -- links the run's transcript once one starts
    outcome      text,                     -- the agent's text answer or terminal note
    created_at   timestamptz not null default now(),
    started_at   timestamptz,
    terminal_at  timestamptz
);

create index if not exists task_status_idx on task (status);
create index if not exists task_session_idx on task (session_id);

-- D7 orchestrator (shadow-first): the routing recommendation for an unassigned
-- task — {agent_id|null, rationale, session_id}. Advisory only; assignment
-- stays the operator's click until auto-assign graduates on the override record.
alter table task add column if not exists recommendation jsonb;

-- Outage equivalence slice 4 (2026-07-31): a task whose RUN died transiently
-- goes back to ASSIGNED — its pre-run status, still the same agent with the
-- same instructions — carrying the retry bookkeeping here:
--   {attempts, last_error, parked_at, not_before, kind: "run" | "answer",
--    item_id?}
-- `kind` names the entry the original run used, so the retry driver re-enters
-- through THAT one (a plain run vs. an answered question's resume) instead of
-- guessing. Null on every task that has never outaged; cleared when a retry is
-- claimed. The dead run's session stays FAILED with its partial transcript —
-- sessions are never rewritten; the TASK is what retries.
alter table task add column if not exists retry_state jsonb;

-- Capability-pack grants (Phase 4, D25). Which named packs (runtime/packs.py —
-- the executable catalog, parity-tested against the capability registry) each
-- agent holds. Run start assembles the agent's toolsets FROM these rows, and
-- the charter's capability list is GENERATED from them — the structural fix for
-- charter-vs-capability drift (the 2026-07-22 challenged-dismissal incident).
-- A revoke keeps the row (revoked_at set) so the idempotent seeds below can
-- never silently resurrect a pack the operator took away.
create table if not exists agent_grant (
    agent_id       text not null references agent (id),
    pack           text not null,
    granted_by     text not null default 'operator',
    granted_at     timestamptz not null default now(),
    revoked_at     timestamptz,
    revoked_reason text,
    primary key (agent_id, pack)
);

-- Pack rename, 2026-07-29: `jira-consult` (one hardcoded consult tool) became
-- the generic `consult` pack when consultation generalized to
-- consult_agent(agent_id, question). Grants reference pack ids, so the rows
-- must follow the rename — and this statement exists ONLY so a live database
-- converges with a fresh one, since schema.sql is applied on FRESH databases
-- only and nothing runs it at runtime (apply it by hand to cc-postgres in the
-- same change, like every other additive statement here). On a fresh database
-- it matches nothing and does nothing.
--
-- It must run BEFORE the seed insert below, or the insert would add a second
-- ('inbox-triage','consult') row and this update would then collide with it on
-- the primary key. REVOKED rows are renamed too, on purpose: a revoked
-- 'jira-consult' left under its old name would let the seed insert hand back a
-- capability the operator took away — revocation is a timestamp we keep, never
-- a row we abandon. The `not exists` guard makes it idempotent and keeps it
-- from ever colliding with a grant that is already correct.
update agent_grant set pack = 'consult'
 where pack = 'jira-consult'
   and not exists (
       select 1 from agent_grant other
        where other.agent_id = agent_grant.agent_id
          and other.pack = 'consult'
   );

-- Founding-roster grants, matching each agent's pre-D25 tool surface (plus the
-- full jira-propose set — the drift fix). `on conflict do nothing` = a revoked
-- or operator-edited row is never overwritten.
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage',    'jira-propose',          'seed:d25'),
    ('inbox-triage',    'graph-read',            'seed:d25'),
    ('inbox-triage',    'graph-propose',         'seed:d25'),
    ('inbox-triage',    'consult',               'seed:d25'),
    ('jira-expert',     'jira-read',             'seed:d25'),
    ('jira-expert',     'jira-propose',          'seed:d25'),
    ('jira-expert',     'graph-read',            'seed:d25'),
    ('jira-expert',     'graph-propose',         'seed:d25'),
    ('litellm-manager', 'litellm-read',          'seed:d25'),
    ('litellm-manager', 'litellm-admin-propose', 'seed:d25')
on conflict (agent_id, pack) do nothing;

-- Feed state (M13): durable cursors for resumable sweeps. One row per concern
-- (e.g. 'backlog_sweep'). Correctness never depends on this table — enrollment
-- is idempotent — it only records progress so a restart resumes instead of
-- re-listing from the top.
create table if not exists feed_state (
    key         text primary key,
    value       jsonb not null,
    updated_at  timestamptz not null default now()
);

-- Heartbeat schedules (Phase 4, D27). Recurring team work as governed DATA:
-- each row names a time rule and an action from the closed registry
-- (heartbeat/actions.py — the executable truth; an action kind not in the
-- registry cannot fire). Approval attaches to what the fired work DOES, never
-- to the trigger: the registry only invokes levers the operator already has.
-- Run history is the event log (heartbeat.* events), not a second table.
create table if not exists heartbeat_schedule (
    id            text primary key,          -- operator-facing slug
    name          text not null,
    schedule_kind text not null,             -- cron | every | at
    schedule      jsonb not null,            -- {expr, tz} | {every_seconds} | {at}
    action_kind   text not null,             -- must exist in heartbeat/actions.py
    action_params jsonb not null default '{}',
    enabled       boolean not null default false,
    created_by    text not null default 'operator',
    last_fired_at timestamptz,
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);

-- The founding schedules, seeded DISABLED — the never-starts-by-surprise rule
-- applied to data: each one's first enable is an operator click in the crons
-- tab, recorded on the event log. `on conflict do nothing` = an operator edit
-- (or delete) is never overwritten or resurrected by a re-seed.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('mail-poll', 'Mail poll', 'every',
     '{"every_seconds": 300}', 'feed.poll', '{}', 'seed:heartbeat'),
    ('drain-window', 'Dispatcher drain window', 'cron',
     '{"expr": "0 * * * *", "tz": "America/Denver"}', 'dispatch.window',
     '{"minutes": 10}', 'seed:heartbeat'),
    -- jira-hygiene's instructions gained the planning-field enrichment
    -- checklist on 2026-11-19 (DL-221 step 4b). A FRESH database gets it; a
    -- running deployment keeps its own row (`on conflict do nothing`, never an
    -- UPDATE), and docs/QUEUE.md "The nightly Jira hygiene sweep" carries the
    -- text for the operator to paste into the schedule in the cockpit.
    ('jira-hygiene', 'Nightly Jira hygiene sweep', 'cron',
     '{"expr": "0 2 * * *", "tz": "America/Denver"}', 'task.create',
     '{"agent_id": "jira-expert", "title": "Nightly Jira hygiene sweep",
       "instructions": "Nightly hygiene sweep: search the project for issues with past-due or missing due dates, stale in-progress issues, and obvious duplicates or missing links. Propose the fix where the issue itself gives you grounds for one (a due date, a transition, a link), and REPORT everything else in your closing text, by issue key, with what each needs. Never propose a comment that only records what the sweep found (that an issue is past due, stale or missing a date): the issue''s fields already say it, and the finding belongs in your report. Then enrich the planning fields: (1) call jira_planning_gaps; (2) for each issue it returns, and only those, propose the planning fields it lists as missing with jira.set_planning_fields: where the issue has stakes text, propose value and lateness loss from that text on the unit the tool reports (for points only 1, 2, 3, 5 or 8) and a deadline type, plus an estimate and a due date where the issue gives grounds for them; where it has no stakes at all, also propose a stakes sentence that begins Agent''s reading: (your own reading of the issue, for the operator to correct); leave out any field you cannot reason to, and never propose a field the tool lists under cannot_write; (3) batch the night''s issues into ONE proposal with one jira.set_planning_fields action per issue, never more issues than the tool returned. If the board is clean and nothing needs enriching, say so plainly."}',
     'seed:heartbeat'),
    ('audit-agreement', 'Auditor agreement report', 'cron',
     '{"expr": "0 7 * * *", "tz": "America/Denver"}', 'report.audit_agreement',
     '{}', 'seed:heartbeat'),
    -- Tier-3 stall escalation: hourly, off the hour so it does not pile onto
    -- drain-window. A sweep that finds nothing writes nothing, so hourly costs
    -- no history; the stall threshold itself is CC_DISCUSSION_STALL_HOURS.
    ('discussion-sweep', 'Clarification discussion stall sweep', 'cron',
     '{"expr": "20 * * * *", "tz": "America/Denver"}', 'discussion.sweep',
     '{}', 'seed:heartbeat'),
    -- The EA's attention loop (2026-07-30). Four FIRINGS a day (07:30, 11:00,
    -- 15:00, 17:00). A firing only spends contact budget if the EA actually
    -- opens a conversation, and a quiet check-in is meant to report in plain
    -- text and cost nothing. The budget (CC_EA_CONTACT_BUDGET_PER_DAY, default
    -- 20 since 2026-11-18) no longer shapes the EA's behaviour; it remains only
    -- as a mechanical stop on a schedule that misfires.
    -- Born disabled like every seed: the EA contacts nobody until the operator clicks
    -- enable.
    ('ea-morning-report', 'EA morning report', 'cron',
     '{"expr": "30 7 * * *", "tz": "America/Denver"}', 'ea.contact',
     '{"kind": "morning_report"}', 'seed:heartbeat'),
    ('ea-checkin', 'EA check-in', 'cron',
     '{"expr": "0 11,15 * * *", "tz": "America/Denver"}', 'ea.contact',
     '{"kind": "check_in"}', 'seed:heartbeat'),
    ('ea-digest', 'EA daily digest', 'cron',
     '{"expr": "0 17 * * *", "tz": "America/Denver"}', 'ea.contact',
     '{"kind": "digest"}', 'seed:heartbeat')
on conflict (id) do nothing;

-- The retry sweep (outage equivalence slice 5, 2026-07-31) — seeded ENABLED,
-- a DELIBERATE deviation from the born-disabled rule above, recorded here
-- because a deviation nobody wrote down is indistinguishable from a mistake:
--   * it IS the convergence half of the doctrine ("once the underlying issue
--     is resolved, the eventual performance is identical as though no outage
--     had occurred, BY ITSELF"). Disabled by default would mean every outage
--     recovery waits for an operator click, which contradicts the property the
--     action exists to deliver;
--   * it is the one INTERNAL sweep, not new work aimed at the operator or the
--     world: `mail-poll` and the other seeds above contact the operator or
--     the world, so they are born disabled and this is the only one seeded
--     enabled (AGENTS.md lists it);
--   * it is a strict no-op when nothing is parked — no probes fire, nothing is
--     written, the tick is one indexed query per worklist. The cost of it
--     running unnoticed is nil; the cost of it NOT running is a parked unit
--     that never converges.
-- Every unit it re-drives was authorised before it parked; it opens no gate and
-- creates no work. The operator can still disable it in the crons tab like any
-- other schedule, and `on conflict do nothing` means that choice is never
-- overwritten by a re-seed.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, enabled,
     created_by) values
    ('retry-sweep', 'Retry sweep (outage recovery)', 'every',
     '{"every_seconds": 300}', 'retry.sweep', '{}', true, 'seed:heartbeat')
on conflict (id) do nothing;

-- Added 2026-08-23: two schedules that existed only in the live database since
-- 2026-08-21 — a fresh install silently lacked them, which for
-- litellm-discovery meant the documented "add a credential in the LiteLLM UI
-- and autodiscovery takes it from there" flow never fired at all (the
-- fresh-database-must-reproduce rule, again). Both born DISABLED like the
-- founding block above; enabling litellm-discovery is an onboarding step (the
-- /setup skill names it). The four loe-*-checkin schedules are deliberately
-- NOT here: they reference the operator's lines of effort — instance data a
-- fresh install doesn't have.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('litellm-discovery', 'LiteLLM model autodiscovery', 'cron',
     '{"expr": "30 6 * * *"}', 'litellm.discovery', '{}', 'seed:heartbeat'),
    ('ea-week-ahead', 'EA week-ahead look', 'cron',
     '{"expr": "0 16 * * 0", "tz": "America/Denver"}', 'ea.contact',
     '{"kind": "week_ahead"}', 'seed:heartbeat')
on conflict (id) do nothing;

-- The EA's quarterly review (the EA planning design, D9; DL-221 step 5): the
-- contact that audits the last quarter from the record and resets the
-- priorities, at 09:00 on the first day of each quarter. Born DISABLED like
-- every seed that contacts the operator: nothing fires until the operator
-- clicks enable, and `on conflict do nothing` never overwrites their choice.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('ea-quarter-review', 'EA quarterly review', 'cron',
     '{"expr": "0 9 1 1,4,7,10 *", "tz": "America/Denver"}', 'ea.contact',
     '{"kind": "quarter_ahead"}', 'seed:heartbeat')
on conflict (id) do nothing;

-- ---------------------------------------------------------------------------
-- D7 phase 2 (orchestration, 2026-07-24): the orchestrator runs projects — a
-- stateful assign→receive→decide loop over roster agents, parked on the same
-- durable-pause machinery as approval waits. Design artifact: "D7 Phase 2 —
-- The orchestration runtime" (all decisions the operator's, 2026-07-24).

-- Session lineage: a child run's session points at the orchestrator session
-- that assigned it (the cockpit's spawnedBy tree renders from this).
alter table session add column if not exists parent_session_id text;
create index if not exists session_parent_idx on session (parent_session_id);

-- Which orchestrator session an agent-created task reports back to. Set only
-- by the orchestration driver at assign_work time; the resume hooks look
-- parked orchestrations up by it. Also the mechanical DEPTH-1 guard: a task
-- carrying a parent_session_id is itself a child and is refused orchestration.
alter table task add column if not exists parent_session_id text;
create index if not exists task_parent_session_idx on task (parent_session_id);

-- Task provenance and backstops (epic-task-backstops). Written ONCE at the one
-- create path (routes.create_and_run_task) from server-side facts, never from an
-- agent-supplied argument: created_by is 'operator' | 'heartbeat:<schedule>' |
-- 'agent:<id>' (NULL on rows that predate it, which read as operator-created);
-- approved_by is the approver of an approved task.create while that capability
-- is gated; parent_task_id is the creating session's own task; creator_chain is
-- the agents that created each hop, root first, INCLUDING the immediate creator
-- (empty for an operator or heartbeat task). Stored on the row so it survives
-- retry-park and resume.
alter table task add column if not exists created_by text;
alter table task add column if not exists approved_by text;
alter table task add column if not exists parent_task_id text;
alter table task add column if not exists creator_chain text[] not null default '{}';
create index if not exists task_parent_task_idx on task (parent_task_id);

-- Operator items: the orchestrator's asks OF the operator — plan reviews and
-- questions — reviewed in the Decisions Inbox next to proposals and dismissal
-- claims. The ANSWER is trusted operator input (recorded here AND on the event
-- log; the parked run resumes with it verbatim). kind='stall' items are
-- driver-forced: the progress ledger showed a stuck loop, so the requested
-- assignments were NOT executed and the operator decides what happens next.
create table if not exists operator_item (
    id           text primary key,
    -- Free text, no CHECK (same reasoning as session.status).
    -- plan_review | question | stall | continue (the run spent its request
    -- window and asks for another: verdict approved | declined, no answer text)
    kind         text not null,
    session_id   text not null references session (id),
    agent_id     text not null,
    task_id      text,                          -- the project task it belongs to
    body         text not null,                 -- the plan text / the question
    status       text not null default 'OPEN',  -- OPEN | ANSWERED | WITHDRAWN
                                                -- (the work it blocks was cancelled
                                                -- for good — never deleted)
    verdict      text,                          -- plan_review: approved | revise
                                                -- continue: approved | declined
    answer       text,
    tool_call_id text,                          -- the deferred call awaiting this
    -- Tier 3: a question the agent judged needed real back-and-forth opened a
    -- clarification CONVERSATION; the parked task resumes when it concludes.
    discussion_session_id text references session (id),
    created_at   timestamptz not null default now(),
    answered_at  timestamptz
);
create index if not exists operator_item_status_idx on operator_item (status);

-- Migration (fires once): the orchestrator becomes TASKABLE — it performs
-- exactly one kind of work, decomposition/coordination. Still no propose
-- tools and no write path: it assigns work (internal state) and reports;
-- every world change rides a granted agent's gated proposal. Guarded on the
-- phase-1 deviations text so it never overwrites a later operator edit.
update agent set taskable = true,
    role = 'orchestrate multi-agent projects; route unassigned tasks (D7)',
    deviations = 'not consultable: coordination is operator-facing, not a mid-run knowledge source other agents query. Holds NO propose tools and no write path — it assigns work (internal state) and reports; every world change rides a granted agent''s gated proposal.'
    where id = 'orchestrator'
      and (deviations like 'not taskable/consultable: it routes tasks%'
           or (deviations = '' and taskable = false));

insert into agent_grant (agent_id, pack, granted_by) values
    ('orchestrator', 'orchestrate', 'seed:d7p2'),
    ('orchestrator', 'graph-read',  'seed:d7p2')
on conflict (agent_id, pack) do nothing;

-- Stage 4 (2026-07-25, the operator): every agent may PROPOSE a task for a teammate,
-- created only after the operator approves it in the Decisions Inbox.
--
-- "Every agent" as far as it is TRUE. Two are deliberately excluded, and their
-- reasons are recorded on the agent row below rather than left to be
-- rediscovered — a grant an agent cannot use is a lie on its profile:
--   * auditor      — it is an output_type=AuditVerdict agent whose only
--                    packs are read-only (DL-239; packs.auditor_packs()
--                    drops anything else), so a propose tool would never be
--                    assembled into its run.
--   * orchestrator — already creates work through assign_work (ungated, after
--                    an approved plan). A second, differently-governed path to
--                    the same act is a governance trap, not a capability.
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage',    'task-propose', 'seed:stage4'),
    ('jira-expert',     'task-propose', 'seed:stage4'),
    ('litellm-manager', 'task-propose', 'seed:stage4')
on conflict (agent_id, pack) do nothing;

-- Tier 2 of the ask_operator design (2026-07-25, the operator: "all agents should be
-- able to ask"). Until now `ask_operator` lived only in the `orchestrate` pack,
-- so only the orchestrator could ask and only inside a project loop — every
-- other agent's only options on an ambiguous task were to guess or to give up.
-- The orchestrator already holds it via `orchestrate`; the auditor takes no
-- toolsets at all, which is why its exclusion is on its row and not an
-- oversight.
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage',    'ask-operator', 'seed:ask'),
    ('jira-expert',     'ask-operator', 'seed:ask'),
    ('litellm-manager', 'ask-operator', 'seed:ask')
on conflict (agent_id, pack) do nothing;

-- Deviation texts after story 4.9 (GATE-032 / FR-19): the pack they name is
-- gone. The auditor's stays in substance (it holds neither pack: FR-11 — it
-- takes no toolsets); the orchestrator's "no task-propose grant" is replaced by
-- a note that it HOLDS task-create like every active agent but the auditor and
-- that its assignment loop is unchanged. The replace() statements rewrite a
-- live row carrying the old wording; on a fresh database they match nothing
-- and the guarded appends below add the new wording. Idempotent.
update agent set deviations = replace(deviations,
        'no task-propose grant: output_type=AuditVerdict, takes no toolsets',
        'no task-create grant: output_type=AuditVerdict, takes no toolsets')
 where id = 'auditor'
   and deviations like '%no task-propose grant: output_type=AuditVerdict%';

update agent set deviations = replace(deviations,
        'no task-propose grant: creates work via assign_work after an approved plan',
        'holds task-create like every active agent but the auditor; its assignment loop (assign_work, plan review) is unchanged')
 where id = 'orchestrator'
   and deviations like '%no task-propose grant: creates work via assign_work%';

update agent set deviations = trim(both ' ; ' from
        coalesce(nullif(deviations, ''), '') || '; ' ||
        'no task-create grant: output_type=AuditVerdict, holds read-only packs only (DL-239)')
 where id = 'auditor'
   and deviations not like '%no task-create grant%'
   and deviations not like '%no task-propose grant%';

-- DL-239: the auditor holds read tools (derived, never granted), so "takes no
-- toolsets" on a row written before it is no longer true. Idempotent.
update agent set deviations = replace(deviations,
        'no task-create grant: output_type=AuditVerdict, takes no toolsets',
        'no task-create grant: output_type=AuditVerdict, holds read-only packs only (DL-239)')
 where id = 'auditor'
   and deviations like '%no task-create grant: output_type=AuditVerdict, takes no toolsets%';

update agent set deviations = trim(both ' ; ' from
        coalesce(nullif(deviations, ''), '') || '; ' ||
        'holds task-create like every active agent but the auditor; its assignment loop (assign_work, plan review) is unchanged')
 where id = 'orchestrator'
   and deviations not like '%holds task-create%'
   and deviations not like '%no task-propose grant%';

-- Tier 3 (2026-07-25): existing deployments get the column too.
alter table operator_item add column if not exists discussion_session_id text
    references session (id);

-- Goals drive work (2026-08-18, the operator: "accountability as driver"). The
-- operator's lines of effort are shared context: jira-expert and the
-- orchestrator read them so board work and project breakdowns can be
-- goal-aware. The EA and accountability are ensure_hired agents — their
-- loadouts (EA: loe-read; accountability: task-propose + consult) live in
-- runtime/templates.py, not here.
insert into agent_grant (agent_id, pack, granted_by) values
    ('jira-expert',  'loe-read', 'seed:loe-read'),
    ('orchestrator', 'loe-read', 'seed:loe-read')
on conflict (agent_id, pack) do nothing;

-- The Skills Library. Curated subject knowledge as governed data, granted per
-- agent and loaded on demand (spec: docs/superpowers/specs/2026-07-26-skills-library-design.md).
--
-- Storage is the DATABASE, not the repo, for the same reason charters are:
-- M11's principle is coaching without deploys. Knowledge as files would make
-- "teach an agent something" a git commit and a restart.
create table if not exists skill (
    id         text primary key,                 -- 'jira', 'litellm', 'pydantic-ai'
    title      text not null,
    summary    text not null,                    -- the routing line; always in the catalog
    status     text not null default 'ACTIVE',   -- ACTIVE | RETIRED
    retired_reason text,
    retired_at timestamptz,
    created_at timestamptz not null default now()
);

-- One document version. Guidance is NOT a special case — it is doc_key='guidance',
-- so one rule (and one index) covers both kinds. A correction is a new version;
-- the old one stays readable forever; a revert is a new version carrying old
-- content, so the story stays append-only exactly like `charter`.
create table if not exists skill_doc (
    id          text primary key,
    skill_id    text not null references skill (id) on delete cascade,
    doc_key     text not null,                   -- 'guidance', or a reference doc's slug
    kind        text not null,                   -- 'guidance' | 'reference'
    title       text not null,
    content     text not null,
    version     int  not null,
    is_current  boolean not null default true,
    source_url  text,                            -- where it came from
    describes   text,                            -- what it documents: 'Jira Cloud REST v3'
    captured_at timestamptz,                     -- when this copy was taken from source
    added_by    text not null default 'operator',
    created_at  timestamptz not null default now()
);
-- Retirement is a timestamp, never a delete (same rule as grants): set on the
-- version that WAS current when the operator ended the doc_key. A key whose
-- newest row carries retired_at and no current row is retired; a plain
-- superseded version has is_current=false and retired_at null.
alter table skill_doc add column if not exists retired_at timestamptz;
alter table skill_doc add column if not exists retired_reason text;

-- Provenance of a version posted from a bundled file (epic-skills-refresh-on-
-- update R1): the release that shipped it, its path relative to the checkout,
-- and the sha256 of the text AS THE LIBRARY STORES IT (after the frontmatter
-- strip and the overlay render). All three are null for a version nobody
-- posted from a bundled file (an operator's or an agent's hand post, and every
-- version imported before this column existed). "Modified" later means "the
-- current content differs from the last bundled text this library received".
alter table skill_doc add column if not exists bundled_release text;
alter table skill_doc add column if not exists bundled_path    text;
alter table skill_doc add column if not exists bundled_hash    text;

-- The bundled texts the library has received, content-addressed by the hash
-- above, so the three-way base never depends on a git ref still existing. A
-- row is written with the version that first carried its hash and never
-- changed: the same text arriving again is the same row.
create table if not exists skill_bundled_text (
    hash               text primary key,
    content            text not null,
    first_seen_release text not null,
    first_seen_at      timestamptz not null default now()
);

-- UNUSED since DL-232 (the pre-update review it stored, and the gate that read
-- it, are gone). Kept because this file is additive only: dropping a table is
-- not, and v2.126.0's updater, which drives the update into the release that
-- retired it, still writes and reads it from its own tree at stage and resolve.
-- Nothing in the current tree reads or writes it; a later release may drop it
-- deliberately.
create table if not exists skill_doc_review (
    target           text not null,          -- '2.68.0'
    ref              text not null,          -- 'v2.68.0' | 'upstream'
    skill_id         text not null,
    doc_key          text not null,
    status           text not null,          -- unchanged-upstream | unmodified | modified | retired-upstream | retired-locally | new | local-only | skill-retired
    bundled_path     text not null,          -- '' when no bundled file ever named this doc
    base_hash        text,                   -- null when no provenance and no installed copy
    base_origin      text not null,          -- 'library' | 'installed-tree'
    ours_hash        text,                   -- null when the library has no current version
    theirs_hash      text,                   -- null when the target has no such file
    merged           text,                   -- git merge-file --diff3 output, markers kept
    conflicts        int  not null default 0,
    verdict          text,                   -- null | 'take_release' | 'keep_mine' | 'edit'
    resolved_content text,                   -- the bytes to post for 'edit'
    resolved_at      timestamptz,
    computed_at      timestamptz not null default now(),
    applied_at       timestamptz,
    apply_error      text,
    primary key (target, skill_id, doc_key)
);

-- A bundled doc the operator edited that a release changed or removed (DL-232):
-- the release comparison at the start of a release (`skills/refresh.py sync`)
-- kept the library's text and wrote this row for the operator to decide in the
-- Skills page. One row per doc and release; an open row has no decision. The
-- release's text is `skill_bundled_text` under `release_hash` (null when the
-- release removed the doc). A decided row stays: it is also what stops the
-- comparison flagging the same release text over the same base again.
create table if not exists skill_doc_flag (
    skill_id     text not null references skill (id) on delete cascade,
    doc_key      text not null,
    release      text not null,          -- the release whose change met the edit: '2.130.0'
    change       text not null,          -- 'changed' | 'removed'
    bundled_path text not null,          -- the file under the checkout: 'skills/jira/references/api.md'
    base_hash    text,                   -- the base the edit was made over; null when none was recorded
    release_hash text,                   -- what the release ships; null when it removed the doc
    flagged_at   timestamptz not null default now(),
    decision     text,                   -- null while open | 'take_release' | 'keep_mine' | 'edit'
    decided_at   timestamptz,
    primary key (skill_id, doc_key, release)
);

-- Exactly one CURRENT version per document. The invariant is the index, not a
-- convention someone has to remember in application code.
create unique index if not exists skill_doc_current_uq
    on skill_doc (skill_id, doc_key) where is_current;

-- Reference docs, chunked for search. Rebuilt whenever a version becomes
-- current; only current versions are ever inserted here, which is what keeps a
-- superseded doc from coming back to an agent as fact.
create table if not exists skill_chunk (
    id      bigserial primary key,
    doc_id  text not null references skill_doc (id) on delete cascade,
    ord     int  not null,
    content text not null,
    tsv     tsvector generated always as (to_tsvector('english', content)) stored
);
create index if not exists skill_chunk_tsv_idx on skill_chunk using gin (tsv);
create index if not exists skill_chunk_doc_idx on skill_chunk (doc_id);

-- Grants mirror agent_grant's shape, including revocation-as-timestamp — but
-- NOT its reason. agent_grant keeps the row so an idempotent pack seed can
-- never resurrect a grant the operator took away; there are no skill-grant
-- seeds, so that rationale does not transfer and this comment used to claim it
-- did. Here the row is kept because the history IS the record: the agent page
-- renders it under "Revoked — kept on the record, never deleted", reading
-- `list_agent_skills(..., include_revoked=True)`.
create table if not exists agent_skill_grant (
    agent_id       text not null references agent (id),
    skill_id       text not null references skill (id) on delete cascade,
    granted_by     text not null default 'operator',
    granted_at     timestamptz not null default now(),
    revoked_at     timestamptz,
    revoked_reason text,
    primary key (agent_id, skill_id)
);

-- Tier-3 stall escalation (2026-07-27). Current state, not history: each stamp
-- says "this lane was already flagged during THIS quiet window". The sweep
-- re-flags when the stamp is older than the session's updated_at, so a
-- discussion that goes quiet, moves, then goes quiet again is not silently
-- ignored forever.
alter table operator_item add column if not exists stalled_at timestamptz;
alter table operator_item add column if not exists nudged_at  timestamptz;
-- Why a conversation closed: 'operator' (closed from the cockpit) or
-- 'concluded' (the agent ended its own clarification lane). Drives the lock
-- rule in why_not_sendable, the terminal divider text, and the event payload.
alter table session add column if not exists closed_reason text;
-- The re-run pair (epic-cockpit-rerun R1, R2). `rerun_by` on the old row names the
-- new one and is written first, as the claim; `rerun_of` is set when the new row
-- is created. Plain text: the new row does not exist yet when the old one names it.
alter table session add column if not exists rerun_of text;
alter table session add column if not exists rerun_by text;
-- The charter version this session started under, stamped at creation; 0 is the
-- built-in code charter. NULL is a row from before the stamp: it stays unknown, and
-- nothing derives it from timestamps. Not `run_state.charter_shown`, which is the
-- coach's record of its target's charter.
alter table session add column if not exists charter_version integer;

-- A FINAL execution failure (approved proposal, write blew up, no redraft)
-- rests its session OPEN and flagged instead of closing it — operator's rule
-- (2026-08-20): the failure stays loud in the sidebar until the operator closes the
-- lane by hand. A plain column, not a run_state key, so the sidebar list
-- never touches the jsonb (the 2026-08-12 detoast lesson). Kept after the
-- manual close: it is the WHY on the session.failed record.
alter table session add column if not exists exec_failure text;

-- The operator's name for a conversation, set from the cockpit's sessions panel
-- (`sessions.patch` with `label`, DL-229). NULL = never renamed: the sidebar
-- falls back to the task title, then "<agent> · <mode>" with the start time.
-- A display label only: the transcript, the proposals and every event keep what
-- they recorded, and an agent's root row is the roster's name, never this.
alter table session add column if not exists operator_title text;

-- Operator stop (2026-08-02). A cooperative flag, not a kill: `_run_live` reads
-- it at each NODE BOUNDARY (the snapshot's UPDATE returns it, so the check costs
-- no extra query) and parks the session STOPPED with its transcript intact.
-- Cleared by the park. Known accepted race: a run that parks naturally first
-- (on a proposal, a question, a window) leaves the flag set, and the NEXT
-- resume stops at its first boundary — acceptable, arguably what was asked for.
alter table session add column if not exists stop_requested boolean not null default false;

-- The Activity/sidebar list's token estimate, computed BY THE ROW WRITE
-- (2026-08-12). The list query used to detoast every run_state to render this
-- number; at 668 sessions that was ~1.5s per call — and the cockpit's
-- reconnect burst runs several concurrently, which measured 22-26s EACH on
-- the anchor node and presented as "websocket disconnected"/client timeouts. A STORED
-- generated column moves the cost to the write, which already carries the
-- full jsonb through its merge; the read becomes a plain column. Same
-- chars/4 heuristic as runtime/context.estimate_tokens (± jsonb whitespace).
alter table session add column if not exists token_estimate int
    generated always as (coalesce(length(run_state #>> '{messages}'), 0) / 4) stored;

-- Stage 5a (2026-07-27, the operator): the coach is a rostered agent, hired. Coaching
-- previously ran on an ephemeral per-target Agent(...) with a hardcoded prompt
-- — no roster row, no governed charter, nothing to coach. Its surface is the
-- whole job and no more: read the team's record, propose a charter edit, ask
-- the operator when a request is ambiguous. No Jira, no graph, no LiteLLM —
-- a grant an agent cannot use is a lie on its profile.
insert into agent_grant (agent_id, pack, granted_by) values
    ('coach', 'record-read',     'seed:stage5a'),
    ('coach', 'charter-propose', 'seed:stage5a'),
    ('coach', 'ask-operator',    'seed:stage5a')
on conflict (agent_id, pack) do nothing;

-- Sandbox slice 1 (2026-08-03, docs/superpowers/research/2026-08-03-mcp-
-- sandbox-creation-design.md §6). Which copy-in sources an agent may pull
-- into its ephemeral sandbox — same shape as agent_grant on purpose
-- (revoke-as-timestamp, operator-attributed): this is what makes copy-in
-- "operator-granted", not "agent-chosen path". The sandbox-runner never
-- reads this table (it has no DB access at all, by design); runtime/tools.py
-- checks it before calling sandbox_copy_in.
create table if not exists agent_sandbox_source (
    agent_id        text not null references agent (id),
    source_path     text not null,          -- relative to repo root
    granted_by      text not null default 'operator',
    granted_at      timestamptz not null default now(),
    revoked_at      timestamptz,
    primary key (agent_id, source_path)
);

-- Sandbox slice 2 (2026-08-04, same design doc §6). One row per MCP server the
-- system knows about. `mcp_tool` and `agent_mcp_gate_override` (also in §6)
-- are LATER slices (tool-grant flow) — not created yet, on purpose: this
-- table's shape (state-machine `status`, `created_by` as drafter not owner)
-- is what they slot into, not something this slice needs to use.
create table if not exists mcp_server (
    id              text primary key,      -- server slug, matches servers/<id>/
    status          text not null default 'proposed',
        -- 'proposed' | 'synced' | 'built' | 'deployed' | 'registered' | 'retired'
        -- (a source='url' row is only ever 'registered' or 'retired')
    image_ref       text,
    digest          text,
    namespace       text,
    litellm_alias   text,
    created_by      text not null,         -- agent_id of the proposer (drafter, not necessarily owner)
    created_at      timestamptz not null default now(),
    retired_at      timestamptz
);

-- How a server came to be registered (DL-233, 2026-11-22). Every MCP server is
-- its own container registered on the proxy by URL; `mcp.server_register`
-- records one that already runs somewhere ('url'), beside the agent-drafted
-- servers the sync/build/deploy/register pipeline carries ('pipeline', which
-- every row written before this is). `url` and `transport` are what the
-- operator approved for a 'url' row; a pipeline row leaves them null (its URL
-- is derived from its namespace). Additive and idempotent: the updater re-runs
-- this file against the live database.
alter table mcp_server add column if not exists source text not null default 'pipeline';
alter table mcp_server add column if not exists url text;
alter table mcp_server add column if not exists transport text;
alter table mcp_server add column if not exists display_name text;
alter table mcp_server add column if not exists description text not null default '';

-- Sandbox slice 5 (2026-08-04, design doc §6-§7): a REGISTERED server's tools
-- become grantable. `mcp_tool` carries the per-tool DEFAULT gate, discovered
-- from LiteLLM at registration time (litellm.register_mcp_server, extended);
-- `agent_mcp_gate_override` is the operator's per-agent widen/narrow — its
-- EXISTENCE is the explicit buy-in the governance doctrine requires, and it is
-- written ONLY by the operator API routes below, never by a propose path.
create table if not exists mcp_tool (
    server_id       text not null references mcp_server (id),
    tool_name       text not null,
    default_gate    text not null default 'human approval',  -- 'human approval' | 'ungated'
    description     text not null default '',
    primary key (server_id, tool_name)
);

create table if not exists agent_mcp_gate_override (
    agent_id        text not null references agent (id),
    server_id       text not null references mcp_server (id),
    tool_name       text not null,
    gate            text not null,          -- 'human approval' | 'ungated'
    granted_by      text not null default 'operator',
    granted_at      timestamptz not null default now(),
    revoked_at      timestamptz,
    primary key (agent_id, server_id, tool_name)
);

-- Gate overrides (epic-gate-overrides, FR-4; story 1, 2026-10-25): the
-- operator's per-agent relaxation of a capability's default gate to 'none'.
-- `agent_id` is the DRAFTER whose proposals it decides (proposal.agent_id,
-- never the subject). A different mechanism from agent_mcp_gate_override
-- above (that one is a direct call with no proposal): an override-decided
-- write is still a proposal, decided at the gateway with approver
-- 'override:<id>'. Revocation is a timestamp and a row is never deleted or
-- edited — a scope change is a revoke plus a new row, so an id names exactly
-- one scope. No row is seeded: a fresh database holds none.
create table if not exists agent_gate_override (
    id                            text primary key,           -- govr_<hex>
    agent_id                      text not null references agent (id),
    capability                    text not null,
    scope                         jsonb not null default '{}'::jsonb,
    gate                          text not null default 'none',
    granted_by                    text not null default 'operator',
    granted_at                    timestamptz not null default now(),
    revoked_at                    timestamptz,
    revoked_reason                text,
    shadow_runs                   integer not null default 0,
    acknowledged_irreversible_at  timestamptz
);

create index if not exists agent_gate_override_agent_cap_idx
    on agent_gate_override (agent_id, capability);

-- Roster review (2026-08-06, operator decision): jira-expert and
-- litellm-manager were consult TARGETS but held no `consult` pack themselves
-- — an asymmetry, fixed by granting both the ability to consult teammates
-- too. inbox-triage gains `jira-read` (it already holds jira-propose but
-- could not read an issue before proposing a change to it). litellm-manager
-- gains `graph-read`/`graph-propose` so it can record durable proxy lessons
-- the same way jira-expert already does. `on conflict do nothing` = a
-- revoked or operator-edited row is never overwritten.
insert into agent_grant (agent_id, pack, granted_by) values
    ('jira-expert',      'consult',       'seed:2026-08-06'),
    ('litellm-manager',  'consult',       'seed:2026-08-06'),
    ('inbox-triage',     'jira-read',     'seed:2026-08-06'),
    ('litellm-manager',  'graph-read',    'seed:2026-08-06'),
    ('litellm-manager',  'graph-propose', 'seed:2026-08-06')
on conflict (agent_id, pack) do nothing;

-- web-read sweep (2026-08-06, operator-approved): the three agents whose
-- charters have real fetch needs — jira-expert (external/Confluence links in
-- issues and mail), litellm-manager (upstream LiteLLM docs/changelogs),
-- knowledge-steward (corroborate URLs cited by ingested documents).
-- DELIBERATELY NOT inbox-triage: fetching arbitrary links out of untrusted
-- email at the team's highest-volume trust boundary is its largest
-- prompt-injection surface — it consults jira-expert when a link matters.
-- knowledge-steward got the same grant LIVE, but it is HIRED, not seeded —
-- its fresh-DB path is STEWARD_TEMPLATE.default_packs, never a row here
-- (test_the_steward_is_not_seeded_in_the_schema guards exactly this).
insert into agent_grant (agent_id, pack, granted_by) values
    ('jira-expert',       'web-read', 'seed:2026-08-06'),
    ('litellm-manager',   'web-read', 'seed:2026-08-06')
on conflict (agent_id, pack) do nothing;

-- skill-propose for litellm-manager (2026-08-30): a probed model's measured
-- capabilities and a workload comparison are standing knowledge — the
-- "library of model performance" the operator asked for lives in the skills
-- library (versioned, searchable, air-gap-shippable), and the manager is the
-- agent that produces those facts. It proposes; the operator approves the
-- document; nothing is written to the library by an agent alone.
insert into agent_grant (agent_id, pack, granted_by) values
    ('litellm-manager',   'skill-propose', 'seed:2026-08-30')
on conflict (agent_id, pack) do nothing;

-- jira.create_project (2026-08-13, operator decision): the operator's Jira
-- has one real project (TASKS); agents were inventing keys (SUPPORT, CS,
-- PERSONAL) that failed at execution because jira-expert — the agent OTHERS
-- consult about where work belongs — had no way to propose a new one. Held
-- ONLY by jira-expert: a separate pack from jira-propose so inbox-triage,
-- which also holds jira-propose, does not gain project creation.
-- `on conflict do nothing` = a revoked or operator-edited row is never
-- overwritten.
insert into agent_grant (agent_id, pack, granted_by) values
    ('jira-expert', 'jira-project-propose', 'seed:2026-08-13')
on conflict (agent_id, pack) do nothing;

-- jira.delete_issue (2026-09-29, gap #170): the operator asked for obsolete
-- issues to be deleted and jira-expert could only transition them to Done.
-- Deletion is one-way on Cloud and Data Center alike, so it is its own pack —
-- inbox-triage holds jira-propose and must not gain it. Held ONLY by
-- jira-expert. An existing deployment grants it by hand AFTER the release
-- that defines the pack is running (a grant naming a pack the process has
-- never heard of fails the agent's next run).
insert into agent_grant (agent_id, pack, granted_by) values
    ('jira-expert', 'jira-delete-propose', 'seed:2026-09-29')
on conflict (agent_id, pack) do nothing;

-- work.bulk_dismiss (2026-08-17 design, slice 2): the 105k-ref backlog is
-- mostly bulk mail that deserves one decision per PATTERN, not per message, so
-- inbox-triage — the only agent that reads the queue — gains
-- `bulk-dismiss-propose`. Its own pack rather than a widening of jira-propose
-- (the web-search precedent): clearing a hundred emails on one approval is a
-- decision someone makes, never a side effect of an existing grant. Held ONLY
-- by inbox-triage. `on conflict do nothing` = a revoked or operator-edited row
-- is never overwritten. Applied to the LIVE database by hand in the same
-- change, AFTER the restart that makes the pack exist (b689e24: a grant
-- naming a pack the running process has never heard of fails the agent's next
-- run).
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage', 'bulk-dismiss-propose', 'seed:2026-08-17')
on conflict (agent_id, pack) do nothing;

-- mail actions (2026-09-12): inbox-triage gains `mail-spam-propose` and
-- `mail-unsubscribe-propose` — the first grants whose capabilities touch the
-- MAILBOX (bulk dismissal deliberately changed only the queue). Two packs
-- because the blast radii differ: a spam report is undone from Gmail, an
-- unsubscribe is not. Same rules as the bulk-dismiss seed: `on conflict do
-- nothing`, and the LIVE grant is made from the cockpit after the release
-- that makes the packs exist AND after the n8n façade serves `report_spam`
-- (deploy/n8n/README.md — the façade ships as code and the updater applies it).
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage', 'mail-spam-propose', 'seed:2026-09-12'),
    ('inbox-triage', 'mail-unsubscribe-propose', 'seed:2026-09-12')
on conflict (agent_id, pack) do nothing;

-- EA widening slice A (2026-08-06, operator-approved, delete included by
-- operator override of the design doc's no-delete-in-v1): the EA gains
-- `calendar-propose` — it already reads the operator's calendar and can now
-- PROPOSE a gated create/update/delete on it, still Executor-only and still
-- waiting on the operator. NOT SEEDED HERE, deliberately: the EA is not a
-- founding-roster row, it is HIRED (runtime/ea_profile.py) from EA_TEMPLATE,
-- so a fresh database reproduces this grant from `default_packs` and an insert
-- here would only violate agent_grant's foreign key. The LIVE row was added by
-- hand in the same change (tests/test_ea.py::test_the_ea_is_not_seeded_in_the_schema).

-- Cockpit Graph panel settings (2026-08-09): operator input is trusted (a
-- settings flip is an operator action like a schedule toggle, no proposal
-- gate needed) but the BACKEND must act on graphistry_enabled/graphistry_url
-- (the /graph/status probe), so the cockpit's usual localStorage-only
-- settings can't carry it — hence a real table. Small key/value store,
-- reused for future operator-facing settings rather than growing one column
-- per flag. Rows are absent until first PUT; defaults live in
-- central_command/db/repo.py (graphistry_enabled=false, graphistry_url="").
create table if not exists app_setting (
    key         text primary key,
    value       jsonb not null,
    updated_at  timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Lines of effort (LOE, 2026-08-12) — the operator's own goal-tracking
-- substrate, checked in on by the accountability agent through the ordinary
-- gate (propose -> approve -> Executor writes).
--
-- THREE LAYERS, deliberately separated because they change at different rates
-- and for different reasons:
--   * `loe_checkin` rows are DATA — append-only, never updated. A check-in
--     records what was true at a moment; rewriting one would falsify the
--     record the recalibration decision is made from.
--   * `semantic` is MEANING — the questions asked and the thresholds a light
--     is judged against. Changing it changes what a score MEANS, so it is
--     VERSIONED: every check-in stamps the version it was scored under, and a
--     past green stays a green under the targets that were live then. Silent
--     target drift (edit the targets, keep the history) is exactly the
--     dishonesty this substrate exists to prevent.
--   * `presentation` is DISPLAY — colours, ordering, whatever the cockpit
--     wants. Free-form and UNVERSIONED, because changing it changes nothing
--     about what a past score meant.
--
-- No rows are seeded. Lines of effort are the operator's own data, like
-- heartbeat schedules' content — the system ships the mechanism, not the goals.
create table if not exists line_of_effort (
    id               text primary key,          -- operator-facing slug
    name             text not null,
    cadence          text not null default 'weekly',
    agent_id         text not null,             -- the check-in agent
    semantic         jsonb not null,            -- {questions: [...], thresholds: "..."}
    semantic_version int  not null default 1,
    presentation     jsonb not null default '{}',
    status           text not null default 'ACTIVE',   -- ACTIVE | RETIRED
    retired_at       timestamptz,
    retired_reason   text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);

create table if not exists loe_checkin (
    id               bigserial primary key,
    loe_id           text not null references line_of_effort (id),
    semantic_version int  not null,             -- stamped from the LOE at write time
    light            text not null,             -- green | yellow | red
    confidence       int  not null,             -- 0..100
    summary          text not null,
    proposal_id      text,                      -- provenance: the approved proposal
    created_at       timestamptz not null default now()
);

create index if not exists loe_checkin_loe_idx
    on loe_checkin (loe_id, created_at desc);

-- The Executor's per-action key (DL-219, `executor.action_key()`: the proposal
-- id and the action's absolute index, the same on every retry of that action).
-- A retry of a check-in whose first attempt landed finds its row here instead
-- of appending a twin. Null for a check-in written with no action key; the
-- partial unique index ignores those, so they append exactly as before.
-- Control-plane: never an argument, and not part of the rows agents read.
alter table loe_checkin add column if not exists action_key text;
create unique index if not exists loe_checkin_action_key_uq
    on loe_checkin (action_key) where action_key is not null;

-- Superseded semantic versions (2026-08-18, the Goals detail panel). The
-- current `semantic` lives on the LOE row and a recalibration overwrote the
-- old one IN PLACE — so the version a past check-in's stamp points at had no
-- readable content anywhere. `repo.update_loe` archives the outgoing version
-- here on every bump; full history = these rows + the current row.
create table if not exists loe_semantic (
    loe_id        text not null references line_of_effort (id),
    version       int  not null,
    semantic      jsonb not null,
    superseded_at timestamptz not null default now(),
    primary key (loe_id, version)
);

-- The orchestrator reads the roster (2026-08-18). It only ever saw the team as
-- generated AGENT CARDS in the project briefing, so on every other surface —
-- a chat, a non-project task — it had no way to learn who exists and had to
-- ask the operator for agent ids. `record-read` is all reads, and knowing the
-- team is the job.
insert into agent_grant (agent_id, pack, granted_by) values
    ('orchestrator', 'record-read', 'seed:orch-roster')
on conflict (agent_id, pack) do nothing;

-- 2026-09-10 (v2.23.1): the orchestrator may CONSULT. In a conversation it
-- holds no assign_work, so a read-only question for a specialist had only a
-- gated task.create as its vehicle — the operator rightly asked why a read
-- needs a task. consult is advice, never work; gated changes still park.
insert into agent_grant (agent_id, pack, granted_by) values
    ('orchestrator', 'consult', 'seed:orch-consult')
on conflict (agent_id, pack) do nothing;

-- Graph verification worklist (2026-08-19 spec). The approval gate reviews
-- the EPISODE; Graphiti's queued extraction runs after it, unreviewed — the
-- ack is not graph state (25 approved episodes once dropped silently AFTER
-- acking). One row per approved `graph.add_episode`, written by the Executor
-- at execute time; the `graph.verify_sweep` heartbeat action audits rows past
-- a settle delay: mechanical checks in code, judgment by the graph-auditor.
-- Statuses:
--   PENDING           -> written at execute time, waiting out the settle delay
--   AWAITING_OPERATOR -> parked for the operator (shadow mode: every row;
--                        active mode: mechanical failure, a flag verdict, or
--                        any invalidation — that class graduates separately)
--   VERIFIED          -> closed clean; `closed_by` says by whom. Auto-closes
--                        (closed_by = 'graph-auditor') are tallied separately
--                        in the agreement record, never counted as agreement
--   PROBLEM           -> operator confirmed a real issue; remediation goes
--                        through the gated curation path, never this table
create table if not exists graph_verification (
    id                 text primary key,
    proposal_id        text not null,
    episode_name       text not null,
    group_id           text not null,
    scope              text not null default 'shared',
    marker             text not null,   -- the proposal=<id> token stamped into source_description
    status             text not null default 'PENDING',
    episode_uuid       text,            -- filled when the sweep finds the episode
    mechanical         jsonb,           -- the code-level checks' report
    delta              jsonb,           -- entities/edges/invalidated, as audited
    verdict            text,            -- aligned | flag (null = judgment not run)
    verdict_rationale  text,
    has_invalidations  boolean not null default false,
    problem_note       text,
    created_at         timestamptz not null default now(),
    closed_at          timestamptz,
    closed_by          text
);

create index if not exists graph_verification_status_idx
    on graph_verification (status, created_at);

-- Born disabled like every operator-facing seed: verification parks items for
-- the operator (shadow mode parks EVERY audited episode), so it starts only
-- when the operator clicks enable.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('graph-verify-sweep', 'Graph verification sweep', 'every',
     '{"every_seconds": 600}', 'graph.verify_sweep', '{}', 'seed:heartbeat')
on conflict (id) do nothing;

-- Remediation loop (2026-08-20): a PROBLEM verdict can task the graph-curator,
-- whose approved curation proposal triggers a fresh read-back of the same
-- episode — `remediation_of` points that re-check row at the PROBLEM row it
-- re-verifies (and its proposal_id is the curation proposal that fixed it).
alter table graph_verification add column if not exists remediation_of text;
-- v2.34.0: an absent episode is RE-SUBMITTED once before it is a finding.
-- Graphiti's ingestion queue is in memory; a restart (the nightly Neo4j
-- dump scales it to zero) drops whatever it had acked but not extracted.
-- HISTORICAL since the durable ingest queue below (2026-10-04): nothing sets
-- or reads it any more. Kept, not dropped — schema changes are additive-only,
-- and the column records what happened to the rows it was set on.
alter table graph_verification add column if not exists resubmitted_at timestamptz;

-- The durable ingest queue (design record 2026-10-04, D5). One row per
-- approved episode, written by the Executor in the SAME transaction as its
-- graph_verification row; the ingest worker (integrations/graphiti_ingest.py)
-- runs graphiti-core's add_episode for it. `payload` is exactly what is sent:
-- name, episode_body, source_description (provenance-stamped, carrying the
-- `proposal=<id>` marker — the crash-recovery idempotency key) and
-- reference_time. Statuses:
--   QUEUED   waiting (not_before set = backing off after a transient failure)
--   RUNNING  claimed by the worker; at most ONE per group (the index below)
--   DONE     landed — episode_uuid and result {nodes, edges} recorded
--   FAILED   permanent failure; the linked verification row is parked for the
--            operator with the error. Terminal: it never blocks its group.
-- Jobs in one group run strictly in id order (upstream requires episodes in
-- a group to be added sequentially); different groups run side by side.
-- `kind` (v2.61.0, design record D9): 'add_episode' (above) or
-- 'remove_episode' — an approved episode deletion, run on the SAME per-group
-- queue so it never races an extraction. Its payload is {episode_uuid,
-- episode_name, expected: the uuid sets the operator approved, digest,
-- requested_by}; it has no verification row, and on DONE `result` lists
-- every uuid it removed.
create table if not exists graph_ingest_job (
    id               bigserial primary key,
    verification_id  text,
    proposal_id      text,
    group_id         text not null,
    payload          jsonb not null,
    kind             text not null default 'add_episode',
    status           text not null default 'QUEUED',
    attempts         int not null default 0,
    not_before       timestamptz,
    last_error       text,
    episode_uuid     text,
    result           jsonb,
    created_at       timestamptz not null default now(),
    started_at       timestamptz,
    finished_at      timestamptz
);

-- The claim query reads the head (oldest non-terminal job) of every group.
create index if not exists graph_ingest_job_open_idx
    on graph_ingest_job (group_id, id) where status in ('QUEUED', 'RUNNING');
-- Never two RUNNING jobs in one group, enforced by the database itself.
create unique index if not exists graph_ingest_job_one_running_idx
    on graph_ingest_job (group_id) where status = 'RUNNING';
create index if not exists graph_ingest_job_verification_idx
    on graph_ingest_job (verification_id);
-- "Was this episode deleted on purpose?" — the verification sweep and the
-- Verify tab ask it by episode uuid.
create index if not exists graph_ingest_job_removed_episode_idx
    on graph_ingest_job ((payload->>'episode_uuid')) where kind = 'remove_episode';

-- Confluence founders (2026-08-21, operator decision): confluence-expert is
-- jira-expert's twin (practice knowledge + the narrow space-creation grant —
-- `confluence-space-propose` is its own pack so wiki-agent, which also holds
-- confluence-propose, does not gain space creation: the jira-project-propose
-- precedent). wiki-agent is the content PRODUCER: it composes pages from the
-- knowledge graph and Jira state, and consults the expert for macro/structure
-- questions. Both consultable per the 2026-08-05 roster-wide decision.
-- `on conflict do nothing` = a revoked or operator-edited row is never
-- overwritten.
insert into agent_grant (agent_id, pack, granted_by) values
    ('confluence-expert', 'confluence-read',          'seed:2026-08-21'),
    ('confluence-expert', 'confluence-propose',       'seed:2026-08-21'),
    ('confluence-expert', 'confluence-space-propose', 'seed:2026-08-21'),
    ('confluence-expert', 'graph-read',               'seed:2026-08-21'),
    ('confluence-expert', 'graph-propose',            'seed:2026-08-21'),
    ('confluence-expert', 'task-propose',             'seed:2026-08-21'),
    ('confluence-expert', 'ask-operator',             'seed:2026-08-21'),
    ('confluence-expert', 'consult',                  'seed:2026-08-21'),
    ('confluence-expert', 'web-read',                 'seed:2026-08-21'),
    ('wiki-agent',        'confluence-read',          'seed:2026-08-21'),
    ('wiki-agent',        'confluence-propose',       'seed:2026-08-21'),
    ('wiki-agent',        'jira-read',                'seed:2026-08-21'),
    ('wiki-agent',        'graph-read',               'seed:2026-08-21'),
    ('wiki-agent',        'graph-propose',            'seed:2026-08-21'),
    ('wiki-agent',        'task-propose',             'seed:2026-08-21'),
    ('wiki-agent',        'ask-operator',             'seed:2026-08-21'),
    ('wiki-agent',        'consult',                  'seed:2026-08-21')
on conflict (agent_id, pack) do nothing;

-- Sources catalog slice 1 (2026-08-30), spec 2026-08-23 + Decision 9. Three
-- layers per Decision 1/3: a source is governed data (kind, config, cursor,
-- enable switch — never-starts-by-surprise, like `heartbeat_schedule`); a
-- catalog_document is stable LINEAGE identity across locations and versions;
-- wiki_claim is Decision 9's evidence ledger, created now so slice 7 needs no
-- migration (nothing populates it in slice 1).

create table if not exists source (
    id         text primary key,               -- operator slug
    kind       text not null,                  -- 'filesystem' today; a new kind is
                                                -- code awareness (the watcher
                                                -- registry), never a migration —
                                                -- no CHECK here on purpose
    name       text not null,
    config     jsonb not null default '{}',    -- filesystem: {"root": <abs path>,
                                                -- "include": [globs], "exclude": [globs]}
    enabled    boolean not null default false, -- never-starts-by-surprise
    cursor     jsonb,                          -- walk progress; correctness never
                                                -- depends on it, like feed_state
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Stable identity across versions and locations (Decision 3). `lineage_key` is
-- the source's own notion of "the same document" — for filesystem, the path
-- relative to root.
create table if not exists catalog_document (
    id               text primary key,                -- 'doc_' + hex
    source_id        text not null references source (id),
    lineage_key      text not null,
    title            text,
    status           text not null default 'ACTIVE',  -- ACTIVE | RESCINDED — a tag,
                                                        -- never a delete (Decision 9):
                                                        -- the library records what
                                                        -- WAS trusted
    rescinded_reason text,
    rescinded_by     text,
    rescinded_at     timestamptz,
    tags             jsonb not null default '[]',
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    unique (source_id, lineage_key)
);

-- One row per observed version of a lineage (Decision 4/5). Content-hash
-- dedupe lives here: a re-walk that hashes the same extracted text writes no
-- new row.
create table if not exists catalog_version (
    id             text primary key,           -- 'ver_' + hex
    document_id    text not null references catalog_document (id),
    version_no     int not null,                -- monotonic per lineage, starts 1
    content_hash   text not null,               -- sha256 hex of extracted text, or
                                                 -- of the RAW bytes when extraction
                                                 -- is empty/failed
    extracted_text text not null,               -- may be ''
    extractor      text not null,               -- e.g. 'markitdown'
    meta           jsonb not null default '{}', -- size_bytes, mtime, raw_sha256,
                                                 -- extraction: ok|empty|failed, error
    seen_at        timestamptz not null default now(),
    unique (document_id, version_no)
);

create index if not exists catalog_version_document_idx
    on catalog_version (document_id, version_no desc);

-- Every place a lineage is FOUND — many locations per document (Decision 3).
-- `missing_at` is set when a walk no longer finds the uri and cleared if it
-- reappears; never deleted, same "record what was" posture as rescission.
create table if not exists catalog_location (
    id          text primary key,   -- 'loc_' + hex
    source_id   text not null references source (id),
    document_id text not null references catalog_document (id),
    uri         text not null,      -- filesystem: 'file://' + abs path
    first_seen  timestamptz not null default now(),
    last_seen   timestamptz not null default now(),
    missing_at  timestamptz,
    unique (source_id, uri)
);

-- Decision 9 (amended 2026-08-30): every proposal citation mechanically
-- becomes a claim row carrying the evidence VERSION recorded at write time.
-- Created now, empty, so slice 7 (publication) needs no migration — nothing
-- populates it in slice 1. Deliberately NO stored stale/unsupported flag:
-- those are computed by joining the recorded evidence version against
-- catalog_version / catalog_document.status at read time — the recorded
-- version IS the check.
create table if not exists wiki_claim (
    id          text primary key,       -- 'clm_' + hex
    page_ref    text,                   -- Confluence page id; null before the
                                         -- page exists (a create proposal has
                                         -- none yet)
    proposal_id text references proposal (id),
    statement   text not null,
    evidence    jsonb not null,         -- [{kind, source_ref, version}, ...]
    created_at  timestamptz not null default now(),
    retired_at  timestamptz             -- set when a later page edit
                                         -- replaces/removes this claim
);

-- Sources-catalog slices 3+4 (2026-08-30): walk every enabled source and
-- enroll its catalog backlog. Born disabled like every seed — a walk that
-- discovers a 5,000-file drive must be the operator's decision, not a surprise
-- the first time the heartbeat ticks. Per-source pacing (config.pace_per_walk)
-- governs how much of it enrolls per sweep.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('source-walk', 'Source walk & catalog enrollment', 'every',
     '{"every_seconds": 1800}', 'source.walk', '{}', 'seed:heartbeat')
on conflict (id) do nothing;

-- Sources-catalog slice 7 (2026-08-30), Decision 9: the wiki agent renders
-- index pages FROM the catalog, so it must be able to READ the catalog. The
-- pack is read-only — curation tags stay the steward's (catalog-propose).
insert into agent_grant (agent_id, pack, granted_by) values
    ('wiki-agent',        'catalog-read',             'seed:2026-08-30')
on conflict (agent_id, pack) do nothing;

-- Sources-catalog slice 7 (2026-08-30), Decision 9: sweep the claims ledger,
-- flag pages whose evidence moved on, and enroll ONE repair item per page.
-- Born disabled like every seed, and daily rather than hourly on purpose:
-- repair is SCHEDULED and paced, never event-triggered churn.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('wiki-freshness', 'Wiki claim freshness sweep', 'every',
     '{"every_seconds": 86400}', 'wiki.freshness', '{}', 'seed:heartbeat')
on conflict (id) do nothing;

-- mail-read (2026-09-02, declared gap): inbox-triage reviews a set BEFORE it
-- proposes a bulk dismissal of it. Read-only over the ledger and the façade's
-- Gmail search. The EA's grant is NOT seeded here (the calendar-propose
-- precedent: the EA is hired from EA_TEMPLATE, whose default_packs carry it;
-- the live row is added by hand AFTER the release is running).
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage', 'mail-read', 'seed:2026-09-02')
on conflict (agent_id, pack) do nothing;

-- Mail rules (2026-09-22, v2.40.0): standing inbox rules — "auto-dismiss mail
-- matching these criteria" — the shape Gmail filters and Outlook rules take.
-- Until now a sender disposition had no home: the triage agent wrote "X sends
-- expected no-action mail" into the SHARED knowledge graph, one approval per
-- sender (~266 such episodes in the fortnight before this), and nothing read
-- them back at claim time. A rule is POLICY, not knowledge: it lives here,
-- the dispatcher matches it BEFORE any model call, and a matched row folds
-- without a run. Criteria are AND-combined; exceptions (same fields) exempt
-- on any match; rules apply in `position` order, first match wins
-- (Outlook's "stop processing more rules", on by default). Revocation is a
-- timestamp, never a delete — the grant precedent — so the record of what
-- was auto-dismissed, by which rule, stays reconstructible. `matched_count`
-- counts rows this rule folded (sweep + claim time); reopens are counted from
-- the event log (`work.reopened` carrying `rule_id`), the wrongness signal.
create table if not exists mail_rule (
    id              text primary key,
    position        int not null,
    action          text not null default 'dismiss',   -- v1: dismiss only
    criteria        jsonb not null,                    -- {from_address?, from_domain?, subject_contains?, body_contains?}
    exceptions      jsonb not null default '{}'::jsonb,
    description     text not null,                     -- plain words, server-generated from the criteria
    reason          text not null,                     -- why, in the proposer's words
    created_by      text not null,                     -- 'operator' | 'proposal:<id>' (+ proposer agent)
    created_at      timestamptz not null default now(),
    revoked_at      timestamptz,
    revoked_reason  text,
    matched_count   int not null default 0,
    last_matched_at timestamptz
);
create index if not exists mail_rule_active_idx on mail_rule (position) where revoked_at is null;

-- The agent-side pack for proposing a rule (mail-rule-propose): inbox-triage
-- is the one agent that meets the same sender a hundred times. Seeded like
-- mail-read; a live database gets the same row from this idempotent insert
-- at the updater's schema phase.
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage', 'mail-rule-propose', 'seed:2026-09-22')
on conflict (agent_id, pack) do nothing;

-- The rest of inbox-triage's working set (2026-09-26, v2.51.0). Six packs the
-- reference deployment had granted by hand over two months and its charter v2
-- assumes: `web-read`/`web-search` (verify a sender or a claim before deciding),
-- `calendar-read` (an invitation against the real calendar), `catalog-read`/
-- `catalog-propose` (documents that arrive as attachments), `confluence-read`
-- (the wiki a mail cites). Found by the 2026-09-26 clean re-deploy: a fresh
-- database gave the agent a narrower tool surface than the one its charter was
-- written against. Seeds and DEFAULT_PACKS move together (test_packs pins it).
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage', 'web-read',         'seed:2026-09-26'),
    ('inbox-triage', 'web-search',       'seed:2026-09-26'),
    ('inbox-triage', 'calendar-read',    'seed:2026-09-26'),
    ('inbox-triage', 'catalog-read',     'seed:2026-09-26'),
    ('inbox-triage', 'catalog-propose',  'seed:2026-09-26'),
    ('inbox-triage', 'confluence-read',  'seed:2026-09-26')
on conflict (agent_id, pack) do nothing;

-- calendar-propose for inbox-triage (2026-11-13, operator-approved; DL-213).
-- A time on a day (a flight, a stay, an appointment) had no home the triage
-- agent could reach: it read the calendar and could write only to the tracker
-- and the graph, so trips were proposed as graph episodes. Still gated: every
-- event is a proposal the operator approves. Seeds and DEFAULT_PACKS move
-- together (test_packs pins it).
insert into agent_grant (agent_id, pack, granted_by) values
    ('inbox-triage', 'calendar-propose', 'seed:2026-11-13')
on conflict (agent_id, pack) do nothing;

-- The team tour (2026-09-26, v2.51.0). The onboarding design (2026-08-23) said
-- "setup's last act creates a DISABLED schedule and fires it once through the
-- run-now button" — and no installer ever did; the reference deployment's row
-- was created by hand on 2026-08-29 and a fresh install had no tour and no EA
-- (the EA is hired by this contact's first run). Seeded like every founding
-- schedule: disabled, `at` a date in the past so the engine never fires it on
-- its own, one-shot through "Run now" in the Crons tab. Re-runnable, giftable.
insert into heartbeat_schedule
    (id, name, schedule_kind, schedule, action_kind, action_params, created_by) values
    ('team-tour', 'Team tour (onboarding)', 'at',
     '{"at": "2000-01-01T00:00:00+00:00"}', 'ea.contact',
     '{"kind": "onboarding_tour"}', 'seed:heartbeat')
on conflict (id) do nothing;

-- task.create comes off the gate (story 4.7, GATE-032 / FR-19, the operator's
-- ruling of 2026-10-19): task creation is a trigger, not a gated write. The
-- `task-propose` pack (propose a gated task.create) is replaced by `task-create`
-- (the direct `create_task` tool, through the one create seam and its
-- backstops), for exactly the agents holding `task-propose` when this runs —
-- the founding seeds above and any hired agent alike. The old grant is REVOKED
-- by timestamp, never deleted: the seeds above stay as written, so a re-run
-- inserts nothing new for them (`on conflict do nothing` meets the revoked
-- row) and this block, reading only ACTIVE `task-propose` rows, finds none.
-- Additive and idempotent; a fresh database runs the seeds, then this.
insert into agent_grant (agent_id, pack, granted_by)
select agent_id, 'task-create', 'seed:task-create'
  from agent_grant
 where pack = 'task-propose' and revoked_at is null
on conflict (agent_id, pack) do nothing;

update agent_grant
   set revoked_at = now(),
       revoked_reason = 'superseded by task-create: task.create is no longer a gated proposal'
 where pack = 'task-propose' and revoked_at is null;

-- task-create for every active agent but the auditor (story 4.9, the operator's
-- ruling of 2026-10-22): the 4.7 block above moved the task-propose holders
-- over; this one widens the grant to the rest of the roster that takes
-- toolsets — the orchestrator and the coach among them, and any hired agent
-- (the steward, the curator, the editor...) whose row already exists. "Takes
-- toolsets" = holds at least one ACTIVE grant, so the auditor (output_type=
-- AuditVerdict, no grants) is skipped by construction and by name. The role
-- guard is respected: this reads only rows the seeds above produced and
-- touches no agent column, and `role <> ''` admits exactly the roster. A
-- revoked task-create row is never resurrected (`on conflict do nothing`
-- meets it), a later re-run finds nothing new, and a hired agent born after
-- this runs gets the pack from its template. Applied by the updater's schema
-- phase at release; nothing in the app process runs it.
insert into agent_grant (agent_id, pack, granted_by)
select distinct g.agent_id, 'task-create', 'seed:task-create-all'
  from agent_grant g
  join agent a on a.id = g.agent_id
 where g.revoked_at is null
   and a.status = 'ACTIVE'
   and a.role <> ''
   and a.id <> 'auditor'
on conflict (agent_id, pack) do nothing;

-- Outage doctrine story 3 (epic-outage-doctrine, 2026-10-27). The persisted
-- result of the retry sweep's per-dependency probes: one row per dependency
-- name (`contract/dependencies.DEPENDENCIES`), written ONLY when the state
-- CHANGES (a steady state writes nothing, no debounce). `down_since` is the
-- first sweep that saw it down in this stretch and is cleared on recovery.
-- A missing row reads as up. Additive and idempotent, like everything here.
create table if not exists dependency_probe (
    name        text primary key,
    state       text not null check (state in ('up', 'down')),
    checked_at  timestamptz not null default now(),
    error       text,
    down_since  timestamptz
);

-- What a parked unit waits on, where the park lives in a column (the other
-- park records carry `dependencies` inside their own jsonb). A row with none
-- reads as ['llm'], the dependency every park waited on before this column.
alter table work_item add column if not exists dependencies jsonb;
alter table graph_ingest_job add column if not exists dependencies jsonb;

-- Outage follow-ups (epic-small-fixes story 11.8, R33/R36). A ledger item's
-- FAILURE STREAK, kept apart from `transient_releases`, which is the backoff
-- exponent and also grows on a freeze or a shutdown cancel (neither is a
-- failure). `transient_failures` counts the releases that RECORDED a dependency
-- (a genuine transient failure); `failing_since` is when the current streak
-- began, the identity `retry.failing_despite_probe` reports once per. A freeze
-- clears both with the dependency record. The backfill adopts what an item
-- already waiting carried before these columns existed; it matches only rows
-- with a dependency record and no streak stamp, so a re-run is a no-op.
alter table work_item add column if not exists transient_failures int not null default 0;
alter table work_item add column if not exists failing_since timestamptz;
update work_item
   set failing_since = now(), transient_failures = transient_releases
 where dependencies is not null and failing_since is null;

-- When a no-action claim was PARKED for the operator (v2.82.8). The Decisions
-- inbox ages a dismissal by how long it has waited on the operator, and
-- `enrolled_at` is not that: every backlog row enrolls on the same day, so an
-- item parked minutes ago read "8d" and the section label sat red for good.
-- Set by `mark_dismiss_pending`, cleared by a reopen (the next park stamps it
-- again), never by a confirm — `terminal_at` is the other end. The backfill
-- adopts what is already waiting from the claim that parked it and matches
-- only unstamped DISMISS_PENDING rows, so a re-run is a no-op.
alter table work_item add column if not exists parked_at timestamptz;
update work_item
   set parked_at = coalesce(claimed_at, enrolled_at)
 where state = 'DISMISS_PENDING' and parked_at is null;

-- Episodic recall (FR-52, DL-214, 2026-11-15): a full-text index over an agent's
-- OWN past sessions, kept beside the record and DERIVED from it. The transcript
-- stays in `session.run_state` (append-only, never altered); these two tables
-- are a rebuildable projection of it, so dropping both loses nothing — the
-- next `search_my_sessions` call re-indexes lazily from `run_state`.
--
-- `session_recall` holds one row per message PART worth recalling: prompt text,
-- the agent's own text, tool calls (name + compact arguments) and tool returns.
-- The system prompt and thinking parts are never indexed. `msg_idx` is the
-- message's position in `durable.full_messages` (archived + live window), so
-- it names the same message for as long as the record is append-only.
--
-- The text-search configuration is `simple` on purpose, over text whose
-- identifier separators (- _ / . @ :) are turned into spaces: transcripts are
-- full of issue keys (DEMO-12), uuids, order numbers and e-mail addresses, and
-- the `english` configuration stems and drops words while the stock parser
-- reads `DEMO-12` as `demo` and `-12` (a signed number), so a search for `12`
-- or `0042` of `ORD-2026-0042` found nothing. The tool applies the same
-- substitution to a query and phrase-matches the pieces. Change the expression
-- here and `recall_sep` in runtime/session_recall.py together: the table is
-- derived, so a change means dropping `session_recall` and
-- `session_recall_mark` (the next call re-indexes). A generated column is
-- never altered in place by `create table if not exists`.
create table if not exists session_recall (
    session_id  text not null references session (id) on delete cascade,
    msg_idx     int  not null,
    part_idx    int  not null,
    agent_id    text not null,
    -- prompt | agent | tool_call | tool_return
    kind        text not null,
    tool_name   text,
    body        text not null,
    at          timestamptz,
    tsv         tsvector generated always as
                  (to_tsvector('simple', regexp_replace(body, '[-_/.@:]+', ' ', 'g'))) stored,
    primary key (session_id, msg_idx, part_idx)
);
create index if not exists session_recall_tsv_idx on session_recall using gin (tsv);
create index if not exists session_recall_agent_idx on session_recall (agent_id, session_id);

-- The per-session watermark: how many messages of the record are indexed, and
-- the `session.updated_at` the indexer last read, so a session that has not
-- changed since costs one comparison and no read of its transcript.
create table if not exists session_recall_mark (
    session_id          text primary key references session (id) on delete cascade,
    agent_id            text not null,
    indexed_messages    int  not null default 0,
    source_updated_at   timestamptz,
    indexed_at          timestamptz not null default now()
);
create index if not exists session_recall_mark_agent_idx on session_recall_mark (agent_id);
-- A big session is indexed in chunks: `indexed_messages` is the watermark,
-- `total_messages` the record's length when it was last read, and
-- `source_updated_at` is stamped only once the watermark has caught up (a null
-- one keeps the session pending). A session whose indexing raised records the
-- `updated_at` it failed at in `failed_for`, and is not retried until the
-- session changes (`updated_at` moves past it).
alter table session_recall_mark add column if not exists total_messages int;
alter table session_recall_mark add column if not exists failed_for timestamptz;
alter table session_recall_mark add column if not exists failed_error text;

-- session-recall for every active agent but the auditors (FR-52, DL-214). The
-- shape is the task-create block above (story 4.9): it reads only rows the
-- seeds above produced — "takes toolsets" = holds at least one ACTIVE grant,
-- so an agent with none is skipped by construction — and `role <> ''` admits
-- exactly the roster. The auditor and the graph auditor are named anyway: they
-- re-derive a decision independently and must not anchor on their own past
-- verdicts. A revoked row is never resurrected (`on conflict do nothing` meets
-- it), and a hired agent born after this runs gets the pack from its template
-- (and `runtime/packs.DEFAULT_PACKS` mirrors the founding seeds).
--
-- ONCE PER DATABASE: the schema is re-run on every release, so an unguarded
-- insert would grant the pack, at the next update, to an agent the operator
-- hired LATER with an explicit pack list that leaves it out. The insert is
-- therefore gated on a marker row in `app_setting` that the next statement
-- writes: a fresh database and the first update after this release seed the
-- roster, and every later run leaves later hires alone. Applied by the
-- updater's schema phase at release.
insert into agent_grant (agent_id, pack, granted_by)
select distinct g.agent_id, 'session-recall', 'seed:session-recall'
  from agent_grant g
  join agent a on a.id = g.agent_id
 where g.revoked_at is null
   and a.status = 'ACTIVE'
   and a.role <> ''
   and a.id not in ('auditor', 'graph-auditor')
   and not exists (select 1 from app_setting where key = 'seed:session-recall')
on conflict (agent_id, pack) do nothing;
insert into app_setting (key, value)
values ('seed:session-recall', '{"seeded": true}'::jsonb)
on conflict (key) do nothing;

-- skill-propose for every roster agent but the auditors and the editor (DL-215,
-- the operator's ruling of 2026-11-15): the agent that used a skill proposes
-- the correction it learned, and session-close reflection may propose one on
-- its behalf, always through the human gate. Follows the story 4.9 task-create
-- widening exactly: "the roster" = ACTIVE, `role <> ''`, holding at least one
-- ACTIVE grant (an agent that takes toolsets); the auditor and the graph
-- auditor are excluded by name (gate independence: neither takes toolsets),
-- and so is the editor, whose design holds no propose packs at all (a critic
-- that could propose could become the drafter it reviews; its charter says it
-- holds none). A revoked skill-propose row is never resurrected (`on conflict
-- do nothing` meets it), once-only (see the marker below), and an agent hired after
-- this runs gets the pack from its template. Every member of the pack is a
-- gated proposal (skill.create, skill.doc_add); its URL capture is a read at
-- propose time whose text the operator reviews. Applied by the updater's schema
-- phase at release; nothing in the app process runs it.
insert into agent_grant (agent_id, pack, granted_by)
select distinct g.agent_id, 'skill-propose', 'seed:skill-propose-all'
  from agent_grant g
  join agent a on a.id = g.agent_id
 where g.revoked_at is null
   and a.status = 'ACTIVE'
   and a.role <> ''
   and a.id not in ('auditor', 'graph-auditor', 'editor')
   and not exists (select 1 from app_setting where key = 'seed:skill-propose-all')
on conflict (agent_id, pack) do nothing;
-- Once per database, like the session-recall seed above: the marker keeps a
-- re-run on a later release from granting the pack to an agent hired since
-- with an explicit pack list that leaves it out.
insert into app_setting (key, value)
values ('seed:skill-propose-all', '{"seeded": true}'::jsonb)
on conflict (key) do nothing;

-- The orchestrator's deviation text said it holds NO propose tools; since the
-- widening above it holds one pack of them. Rewritten in place on a row that
-- carries the old wording (both seeded wordings share the phrase); a re-run
-- matches nothing.
update agent set deviations = replace(deviations,
        'Holds NO propose tools and no write path',
        'Holds no propose tools but skill-propose (DL-215: a gated correction to a skill it used) and no write path')
 where id = 'orchestrator'
   and deviations like '%Holds NO propose tools and no write path%';

-- The note store (DL-217, FR-53; the operator's rulings of 2026-11-03 and
-- 2026-11-15): a small, always-in-context store beside the knowledge graph,
-- rendered into every fresh run's system prompt (`runtime/notes.py`). Two scopes
-- only: `private` (the drafting agent's own notes, rendered only to it) and
-- `operator` (a preference or standing fact about how the operator wants things,
-- rendered to every agent but the auditors). EVERY write is a gated proposal
-- (`memory.note_add`, `memory.note_retire`) executed by the Executor after
-- approval, so the class is REVERSIBLE by construction: a note is never edited
-- and never deleted — retirement is a timestamp plus the retiring proposal.
-- `agent_id` is the DRAFTER (the gateway's proposer, never an argument); for
-- `private` it is also the only reader. `origin` is server-set: `agent` today;
-- a later operator-direct origin needs no migration (no check constraint).
create table if not exists agent_note (
    id                text primary key,              -- note_ + hex
    agent_id          text not null,
    scope             text not null check (scope in ('private', 'operator')),
    text              text not null,
    origin            text not null default 'agent',
    proposal_id       text,
    source_session_id text,
    source_quote      text,
    created_at        timestamptz not null default now(),
    retired_at        timestamptz,
    retired_by        text                           -- the retiring proposal
);
create index if not exists agent_note_owner_idx on agent_note (agent_id, scope)
    where retired_at is null;
create index if not exists agent_note_scope_idx on agent_note (scope)
    where retired_at is null;

-- note-propose for every roster agent but the auditors and the editor (DL-217,
-- the operator's ruling of 2026-11-15). The skill-propose widening's shape
-- exactly (DL-215, after the story 4.9 task-create block): "the roster" =
-- ACTIVE, `role <> ''`, holding at least one ACTIVE grant; the auditor and the
-- graph auditor are excluded by name (they re-derive decisions independently
-- and must not anchor on standing notes), and so is the editor (its charter
-- says it holds no propose capability of any kind). A revoked note-propose row
-- is never resurrected (`on conflict do nothing` meets it), a re-run finds
-- nothing new, and an agent hired after this runs gets the pack from its
-- template. Both members of the pack are gated proposals. Applied by the
-- updater's schema phase at release; nothing in the app process runs it.
-- ONCE per database (the `seed:note-propose` app_setting marker): the schema
-- re-runs at every release, and a re-run would grant the pack to an agent the
-- operator hired LATER with an explicit pack list that leaves it out,
-- overriding that choice. A fresh database and the first update seed the
-- roster; later updates leave new hires alone.
insert into agent_grant (agent_id, pack, granted_by)
select distinct g.agent_id, 'note-propose', 'seed:note-propose-all'
  from agent_grant g
  join agent a on a.id = g.agent_id
 where g.revoked_at is null
   and a.status = 'ACTIVE'
   and a.role <> ''
   and a.id not in ('auditor', 'graph-auditor', 'editor')
   and not exists (select 1 from app_setting where key = 'seed:note-propose')
on conflict (agent_id, pack) do nothing;
insert into app_setting (key, value)
values ('seed:note-propose', '{"seeded": true}'::jsonb)
on conflict (key) do nothing;

-- The orchestrator's deviation text names the propose packs it holds since
-- DL-215; it holds one more since DL-217. Rewritten in place on a row that
-- carries the DL-215 wording; a re-run matches nothing.
update agent set deviations = replace(deviations,
        'but skill-propose (DL-215: a gated correction to a skill it used) and no write path',
        'but skill-propose (DL-215: a gated correction to a skill it used) and note-propose (DL-217: a gated standing note) and no write path')
 where id = 'orchestrator'
   and deviations like '%a skill it used) and no write path%';

-- The calendar plan ledger (the EA planning design, D5; DL-221 step 3): the
-- control plane's record of which calendar events the assistant CREATED or
-- ADOPTED, and as what. Every event not here is a real commitment. `kind` is
-- `placeholder` (a recurring shape of the operator's week) or `work_block`
-- (time for one issue: `issue_key` and the local `plan_date` it was planned
-- for). Written ONLY by the Executor after an approved action executes:
-- `calendar.create_event` with a `plan` argument writes the row from the event
-- id IN THE CREATE RESULT (never an agent-supplied id), `calendar.adopt_event`
-- after reading the event back, and `calendar.delete_event` retires a known
-- event's row. Nothing is hidden in the event's text or colour, so the scheme
-- is the same on both providers. A row is never deleted: retirement is a
-- timestamp plus the retiring proposal. One ACTIVE row per (calendar, event):
-- the partial unique index is what makes a retried create (DL-219: the same
-- derived Google id, read back `already_existed`) end with exactly one row.
create table if not exists calendar_plan_event (
    id           bigserial primary key,
    event_id     text not null,                 -- as the provider returned it
    calendar_id  text not null default 'primary',
    kind         text not null check (kind in ('placeholder', 'work_block')),
    issue_key    text,
    plan_date    date,                          -- local, in CC_EA_TIMEZONE
    proposal_id  text,                          -- the proposal that created or adopted it
    created_at   timestamptz not null default now(),
    retired_at   timestamptz,
    retired_by   text,                          -- the retiring proposal
    check ((kind = 'work_block') = (issue_key is not null and plan_date is not null)),
    check (kind = 'work_block' or (issue_key is null and plan_date is null))
);
create unique index if not exists calendar_plan_event_active_uq
    on calendar_plan_event (calendar_id, event_id) where retired_at is null;
create index if not exists calendar_plan_event_date_idx
    on calendar_plan_event (plan_date) where retired_at is null;

-- What the tracker held about the block's issue when the block was recorded (or
-- last shown to the operator), so a later read can be diffed against it (DL-221,
-- the review of blocks when their issue changes). A work block only. Written by
-- the Executor from a tracker read made before the event is created (and again
-- when it moves the block) and, after a planning run has shown the changes, by
-- the heartbeat's advance step; never from an agent argument. Fields:
-- `summary`, `status`, `status_category`, `due_date`, `priority`,
-- `estimate_hours`, `assignee`, `labels` (sorted), the planning fields by their
-- names (`stakes`, `value`, `lateness_loss`, `deadline_type`), `description_hash`
-- (a hash, never the text), `updated` (the tracker's own stamp) and `comments`
-- (`count`, `latest_id`, `latest_created`). Null on a placeholder, with no
-- tracker configured, and on rows made before this column existed: a null is a
-- baseline to fill, never a change.
alter table calendar_plan_event add column if not exists issue_snapshot jsonb;

-- The stored day plan (the EA planning design, D6; DL-221 step 4a): what the
-- operator approved as the day's ranked list, so the evening review compares a
-- RECORD with what happened instead of the model's memory of the morning.
-- Written ONLY by the Executor's `plan.record_day` after approval. `items` is
-- the ranked list as JSON, one object per issue: `issue_key`, `rank` (its place
-- on the list), `reason` (the assistant's words), and the planning numbers AS
-- THE TRACKER HELD THEM AT EXECUTION (`value`, `lateness_loss`, `due_date`,
-- `estimate_hours`, `tier`; null when the issue could not be read, with
-- `readable: false`), never numbers the agent wrote. A later plan for the same
-- local date supersedes the earlier one by timestamp; a row is never deleted.
-- At most one ACTIVE plan per date (the partial unique index). `action_key` is
-- the Executor's (DL-219): a retried execution of the same action returns the
-- plan its first attempt stored instead of storing a second one.
create table if not exists day_plan (
    id             bigserial primary key,
    plan_date      date not null,               -- local, in CC_EA_TIMEZONE
    proposal_id    text,                        -- the proposal that stored it
    action_key     text,
    items          jsonb not null default '[]'::jsonb,
    created_at     timestamptz not null default now(),
    superseded_at  timestamptz
);
create unique index if not exists day_plan_active_uq
    on day_plan (plan_date) where superseded_at is null;
create unique index if not exists day_plan_action_key_uq
    on day_plan (action_key) where action_key is not null;

-- The outcome record (D6): per date and issue, whether the work was done and
-- how long it actually took, AS THE OPERATOR REPORTED IT in the evening review
-- and confirmed by approving one `plan.record_review` proposal. Written ONLY by
-- the Executor. `planned` is false for work that was not on that date's stored
-- plan (unplanned work is real). The estimate-against-actual padding of D4 reads
-- `actual_hours` against the plan's `estimate_hours`. One ACTIVE row per (date,
-- issue): a later record supersedes the earlier by timestamp, never a delete.
create table if not exists day_plan_outcome (
    id             bigserial primary key,
    plan_date      date not null,
    issue_key      text not null,
    done           boolean not null,
    actual_hours   double precision check (actual_hours is null or actual_hours >= 0),
    note           text,
    planned        boolean not null,
    proposal_id    text,                        -- the proposal that recorded it
    action_key     text,
    created_at     timestamptz not null default now(),
    superseded_at  timestamptz
);
create unique index if not exists day_plan_outcome_active_uq
    on day_plan_outcome (plan_date, issue_key) where superseded_at is null;
create index if not exists day_plan_outcome_action_key_idx
    on day_plan_outcome (action_key) where action_key is not null;

-- The database UI's login (DL-235): pgweb connects as `cc_pgweb`, a login role
-- whose ONLY privilege is membership of the predefined `pg_read_all_data`, so
-- the server itself refuses every write, DDL, grant, DO block or procedure call
-- pgweb is sent (pgweb's own --readonly flag was a keyword blacklist that let
-- ALTER, REVOKE, DO, CALL and SET through). The password is an in-tree default
-- exactly like the spine's own `central_command` one: the gate is reachability
-- (loopback only), and deploy/k3s/85-pgweb.yaml and deploy/single/compose.yaml
-- carry the same string.
-- Roles are CLUSTER-wide while this file runs per database, and it runs on
-- every release and, under `pytest -n 4`, in four databases of one cluster at
-- once: so the create tolerates a role that already exists or that a
-- concurrent run is creating (a concurrent CREATE ROLE or GRANT loses with a
-- unique violation on the catalogue), and an existing role's password is left
-- as the operator may have changed it. A database where this file is applied
-- without the privilege to create roles WARNs rather than failing the release;
-- pgweb then cannot log in, which is where it shows.
do $$
begin
    begin
        create role cc_pgweb login password 'cc_pgweb'
            nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
    exception when duplicate_object or unique_violation then
        null;
    end;
    begin
        grant pg_read_all_data to cc_pgweb;
    exception when unique_violation then
        null;
    end;
exception when insufficient_privilege then
    raise warning 'cc_pgweb: could not create the read-only database UI role (%); pgweb will not log in until a superuser applies schema.sql', sqlerrm;
end
$$;

-- The dismissal auditor's read packs (DL-239, the operator's rulings of
-- 2026-12-02): it verifies a drafter's claim against the source, so it is
-- granted every pure-read pack over the deployment's own sources. Ordinary
-- grants: listed in the cockpit, revocable there. The web packs are left out
-- on purpose (an outbound channel beside untrusted mail and private readers);
-- the operator may grant one. Once per database (the marker below): a pack the
-- operator revoked is never handed back by a later update. The list is pinned
-- equal to `packs.AUDITOR_DEFAULT_PACKS` by tests/test_auditor_reads.py.
-- Placed after every roster-widening seed above: those read "holds an active
-- grant" as "takes toolsets" and name the auditor as excluded.
insert into agent_grant (agent_id, pack, granted_by)
select 'auditor', p, 'seed:auditor-read-packs'
  from unnest(array[
        'jira-read', 'forge-read', 'confluence-read', 'graph-read',
        'catalog-read', 'record-read', 'activity-read', 'calendar-read',
        'loe-read', 'mail-read', 'litellm-read']) as p
 where exists (select 1 from agent where id = 'auditor')
   and not exists (select 1 from app_setting where key = 'seed:auditor-read-packs')
on conflict (agent_id, pack) do nothing;
insert into app_setting (key, value)
values ('seed:auditor-read-packs', '{"seeded": true}'::jsonb)
on conflict (key) do nothing;
