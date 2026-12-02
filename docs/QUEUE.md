# QUEUE.md — operating the inbox queue

The operator's guide to the Work Ledger: how to read it, tune it, reach
further back into mailbox history, and choose the email provider. For how the
ingest path is built see [`ARCHITECTURE.md`](ARCHITECTURE.md) §4 and the
requirements FR-24 to FR-27 in [`PRD.md`](PRD.md); for why the rules are what
they are, the [decision log](decisions/README.md). Nothing here duplicates live
numbers — the commands below read them from the running system.

## How it works (one paragraph)

Every email (and document) becomes one row in the `work_item` table,
enrolled idempotently on its Message-ID — re-running any sweep adds nothing
twice. A single drain loop (the dispatcher) pulls one item at a time: it
asks the valves "may I take one more?", claims the row atomically
(`FOR UPDATE SKIP LOCKED`, skipping anything related to a busy item — see
"What holds an item" below), runs the agent, and lands the row terminal
(PROCESSED / FOLDED / FAILED) or releases it for retry. A DOWN dependency (the model, the embedder, anything the
item needs) costs nothing: the item is released with its attempt handed back,
backs off, and waits for as long as the outage lasts; semantic failures spend
attempts and park FAILED at the cap for a human to look at (see "When a
dependency is down" below). Everything emits events, so the Activity screen and
`/api/events` are the audit trail.

## Reading the queue

```bash
curl localhost:8080/api/dispatch            # valves, in-flight, ledger counts
curl 'localhost:8080/api/events?since=0&kind=work'   # the work.* audit trail
```

`may_dispatch: false` with a `reason` is the queue telling you which valve is
shut — most often the approval throttle, which means the Decisions Inbox is
waiting on you, not the system on itself.

`held` on the same status is the relatedness hold: how many claimable rows are
waiting behind busy ones, and which items hold them (`holders`, each with its
state, its session's status, its open proposals and how many rows it holds). A
`reason` of "N related item(s) held behind M busy item(s)" with nothing in
flight is not a stall: the queue is waiting for YOU to land those sessions.

## What holds an item

One session at a time works on a thing. While an item is busy, the dispatcher
skips every item related to it, and "busy" is anything short of fully complete
(the operator's rule, 2026-11-02): claimed, pending a fold or a dismissal,
processed or folded under a session that is not `DONE` (running, awaiting your
answer to a question, awaiting a decision, redrafting after a Reject, stopped,
failed), owing a proposal not yet executed, or `FAILED` and not yet
acknowledged. The hold ends by itself when the session lands `DONE`, the
proposal executes, or you acknowledge the failure (`POST /api/work/{id}/ack_failure`)
— there is nothing to unlock by hand. Related means any of four keys:

| Key | What it is | Where it comes from |
|---|---|---|
| thread | the mail thread | headers, at enrollment |
| subject | the subject with Re/Fwd stripped | generated column |
| sender | the sender's registrable domain (full address on gmail.com and the like) | generated column |
| entities | the things the mail is about — "porsche", "usaa", an order number | the triage model, once, at claim time, after hydration (`work_item.entity_keys`) |

plus the semantic freeze: an item whose embedding sits within
`CC_SEMANTIC_FREEZE_THRESHOLD` (0.70) of a busy item's is released with a
backoff and `work.frozen` says which. A refs-only backlog stub has no subject,
sender or entities when the claim's SQL runs; they appear at hydration and the
lock is asked again before anything costs.

A held item costs nothing: it is processed later, with whatever the earlier
session recorded in the graph, Jira and Confluence in front of the agent. A
hold lasts as long as your review of the busy item — the same cadence the
approval throttle already pauses the whole queue on. `CC_ENTITY_KEYS_ENABLED=false`
switches the entity layer off (rows already keyed keep locking).

## Mail rules (standing dismissals)

A mail rule is operator-approved policy that mail matching stated criteria
never needs action. The dispatcher checks the active rules the moment a
claimed item has content — before sibling hydration, before any model call —
and a match folds the row (`FOLDED`, reopenable) at zero model cost. Rules
are AND-combined, case-insensitive criteria (`from_address` exact,
`from_domain` or a subdomain, `subject_contains`, `body_contains`) with
optional exceptions on the same fields; a rule must identify the sender.
They apply in creation order, first match wins.

Agents propose rules (`propose_mail_rule` → `mail.create_rule`, through the
Decisions Inbox like any write); the operator creates them directly from the
cockpit's Mail rules settings or the API, previewing first:

```bash
curl localhost:8080/api/mail/rules                       # active rules, with match and reopen counts
curl -X POST localhost:8080/api/mail/rules/preview -H 'content-type: application/json' \
     -d '{"criteria": {"from_domain": "shop.example", "subject_contains": "weekly digest"}}'
curl -X POST localhost:8080/api/mail/rules/<id>/revoke -d '{"reason": "took real mail"}'
```

Reopening a rule-folded item (`POST /api/work/{id}/reopen` with a note) puts
it back in the queue rule-exempt, so no rule takes it again, and counts
against the rule — a rising `reopened_count` is the signal to revoke.

## Changing settings

All knobs are `CC_*` environment variables read at process start from the
**repo-root `.env`** (cc-uvicorn's WorkingDirectory; defaults in
`central_command/config.py`). `deploy/k3s/.env` is a different file — it feeds
`make-secrets.sh` for the k8s pods, not the app. There is deliberately
no runtime API to change them — one process's config governs the whole queue
(that's what the dispatcher's advisory lease enforces). The cycle is always:

```bash
$EDITOR .env                                # repo root
# restart the API — the operator's act (see below)
curl localhost:8080/api/dispatch            # confirm the new values took
```

The restart is the operator's: on the k3s profile that is a `systemctl restart`
of the `cc-uvicorn` unit, on the single-node profile `./setup.sh` (it resumes
at `boot`). A coding agent's session never restarts a live `cc-*` unit —
releases go live through the updater (`deploy/k3s/README.md` §6).

### When a dependency is down

A failure that classifies as the dependency being DOWN never spends an attempt
and never fails the row (the outage doctrine, [ARCHITECTURE](ARCHITECTURE.md#the-outage-doctrine)):

- the row goes back to `UNPROCESSED` with `work_item.not_before` set on the one
  backoff curve (60 s, doubling per release, up to `CC_RETRY_BACKOFF_CAP_SECONDS`,
  default 3600) and `work_item.dependencies` recording what it waited on
  (`embedder` when the semantic freeze or the pending-proposals context could not
  embed; `llm` for a model failure). The claim query skips it until `not_before`.
  **There is no attempt ceiling on this path** — mail queued during a long
  outage is processed afterwards, however long.
- the retry sweep does not drive these rows (the dispatcher's own loop does);
  it only PROBES what they wait on, so the banner and the ingest worker's gate
  learn of the outage. `POST /api/outages/{name}/retry` brings the rows waiting
  on a dependency due now when the operator asks.
- a row that keeps failing while everything it waits on probes UP (a revoked
  key, a firewall deny) is reported once after `CC_RETRY_LOUD_AFTER_ATTEMPTS`
  failures (`retry.failing_despite_probe`) and appears under `failing` in
  `GET /api/outages`; it keeps retrying.

A SEMANTIC failure — the dependency answered and refused — still spends an
attempt and parks `FAILED` at `CC_DISPATCH_MAX_ATTEMPTS`.

### The backpressure valves

| Env var | Default | What it does |
|---|---|---|
| `CC_DISPATCH_ENABLED` | false | autostart the drain loop with the API |
| `CC_DISPATCH_CONCURRENCY` | 1 | max work items in flight at once |
| `CC_DISPATCH_APPROVAL_LIMIT` | 3 | pause dispatch while this many proposals + unconfirmed dismissals await review — the "agents can't outrun the human" valve |
| `CC_DISPATCH_MAX_ATTEMPTS` | 3 | semantic failures before a row parks FAILED |
| `CC_DISPATCH_POLL_SECONDS` | 2.0 | drain-loop poll interval |
| `CC_ENTITY_KEYS_ENABLED` | true | extract entity keys at claim time for the relatedness hold |

Raising `CC_DISPATCH_APPROVAL_LIMIT` is how you let the queue run further
ahead of your review; raising `CC_DISPATCH_CONCURRENCY` above 1 is safe by
construction (the claim SQL and thread lock were built for it) but means more
parallel token spend.

## How far back history goes

Two intake loops, two knobs:

- **Live feed** — `CC_FEED_QUERY` (default `in:anywhere -in:drafts
  newer_than:1d`) is the provider search the poll loop (`CC_FEED_POLL_SECONDS`,
  default 60s) runs. This one string decides what new mail is ingested at all.
  The default considers EVERY email (DL-240): sent and received, every folder
  and label, spam and trash included; drafts are left out (nobody sent or
  received them yet, and they change under edit). Each work item records the
  mail's `labels`, `to`, `cc` and, when the labels are known, its `direction`
  (`sent` or `received`); the triage prompt tells the agent when the operator
  sent the mail, and when it sits in spam or the trash. Mail rules and the
  sender half of the relatedness lock never apply to sent mail.
- **Backlog sweep** — the historical walk, run on demand:

  ```bash
  # 1. Set the line in .env — a DATE, deliberately not a duration: an
  #    auditable "mail older than this is never processed" per deployment.
  #    The sweep refuses to start without one.
  CC_BACKLOG_CUTOFF_DATE=2026-04-20

  # 2. Restart the API (the operator's act, as above), then trigger the sweep:
  curl -XPOST localhost:8080/api/feed/backlog/start -H 'content-type: application/json' -d '{}'

  # Watch it walk (one backlog.window event per 30-day window). NOTE: this
  # returns 200 events per page — cursor forward with since=<latest_id> from
  # the response, or the last page-1 row will masquerade as "current".
  curl 'localhost:8080/api/events?since=0&kind=backlog'

  # The sweep's own summary (done / windows / enrolled_total):
  curl localhost:8080/api/feed
  ```

  (`POST /api/ingest/backlog` is a different thing — it enrolls the demo
  fixture corpus from `fixtures/emails/`, not your mailbox:

  ```bash
  curl -XPOST localhost:8080/api/ingest/backlog -H 'content-type: application/json' -d '{}'
  curl -XPOST localhost:8080/api/dispatch/step   # one pull, valves respected
  ```

  One `dispatch/step` per item is the hand-cranked drain — the same claim
  path the continuous loop uses, minus the loop.)

  The sweep walks ONE query, `CC_BACKLOG_QUERY` (default `in:anywhere
  -in:drafts`, the feed's places without its time bound). Change it and the
  next start walks again from the top with the new query, and a sweep that
  finished under the old one no longer reads as done (`query_changed` in its
  state): enrollment dedupes on message id, so the walk re-lists known mail
  without enrolling it twice.

  To reach further back later: set an earlier date and re-run. This is safe —
  the sweep walks backwards in `CC_BACKLOG_WINDOW_DAYS` windows enrolling
  *references only* (bodies are fetched at claim time, so 10,000 old emails
  never means 10,000 upfront fetches), it resumes after interruption, and
  enrollment dedupes on message id, so extending the cutoff only adds the
  older mail.

## The mail provider: two behind one seam

Central Command has no mail-provider code in the app beyond one seam,
`central_command/integrations/email_facade.py`. Its two read functions are:

- `list_refs(query)` → `[{uuid, conversation_id}]` (the Exchange provider adds
  `message_id`) — references matching a search
- `get_message(uuid)` → one normalized envelope: `from / subject / date /
  body_text / body_html / snippet`

Each function first asks `integrations/exchange.py:configured()` and routes to
the native Exchange client when it is true, else to the n8n façade; callers
never know which. **Which provider is configuration, not code:**

| | n8n Gmail façade (default) | Native Exchange client |
|---|---|---|
| Selected by | `CC_EXCHANGE_*` unset | `CC_EXCHANGE_URL`, `CC_EXCHANGE_USERNAME` and `CC_EXCHANGE_PASSWORD` all set (`CC_EXCHANGE_EMAIL` optional) |
| Where it runs | an n8n workflow holding the Gmail OAuth | `integrations/exchange.py` — EWS over NTLM, no Graph, no OAuth |
| Credentials | only inside the façade; the app authenticates with `CC_EMAIL_FACADE_URL` + `CC_EMAIL_FACADE_TOKEN` and never sees the mailbox credential | held by the app itself in the root `.env` (`CC_EXCHANGE_*`); trust rides `CC_CA_BUNDLE`, `CC_CLIENT_CERT`/`CC_CLIENT_KEY` or `CC_TLS_INSECURE` |
| Ledger id | `<gmail-msg-{uuid}@central_command.feed>`, source `gmail` | the RFC 822 `InternetMessageId`, source `exchange` |
| Query dialect | Gmail search, passed through | the same Gmail-shaped string, translated by `translate_query` to EWS filters or AQS |

Nothing in the app is Gmail- or Exchange-specific beyond that. The read
boundary is read-only in both cases: the seam's write functions (`report_spam`,
`send`, `move`) and the calendar writes are called by the Executor alone, after
approval.

Two rules follow from the table:

1. **The two query strings** — `CC_FEED_QUERY` and `CC_BACKLOG_QUERY` — are
   written in Gmail dialect on both providers; the Exchange client translates
   them. `in:anywhere` lists every mail folder under the message folder root on
   Exchange, `-in:<folder>` leaves one out, and Sent Items is filtered and
   sorted on the sent time (unverified against a real server).
2. **The ledger id is not a cosmetic choice.** Gmail's message id is immutable,
   so enrollment keys on it. EWS's `ItemId` CHANGES when a message moves
   folder, so on Exchange the idempotency key is the RFC 822
   `InternetMessageId` (`ledger.ref_message_id` is the one place that picks).
   Changing provider on a live database therefore does not dedupe against the
   old provider's rows: start the new provider on a fresh ledger, or accept the
   re-enrollment.

Everything downstream — the ledger, dispatcher, valves, retry machinery,
thread folding, provenance — never knew the provider existed and carries over
untouched. Prove an Exchange configuration with `python scripts/exchange_smoke.py`.


## The nightly Jira hygiene sweep

The seeded schedule `jira-hygiene` (born disabled, 02:00 in the seed) creates a
task for the agent that owns the tracker. Since the EA planning design's step 4b
(DL-221) its instructions also ENRICH the planning fields: the agent reads
`jira_planning_gaps` (the backlog issues the ranking cannot score or that lack a
planning input, soonest due first, at most `CC_PLAN_ENRICH_PER_RUN`, default 10)
and proposes the missing fields for those issues as one
`jira.set_planning_fields` proposal, one action per issue. Every number is a
proposal you approve or correct.

A release changes the seed for a FRESH database only (`on conflict do
nothing`). A running deployment keeps the schedule row it has: to give it the
enrichment, edit the `jira-hygiene` schedule in the cockpit and replace its
instructions with the text below (the same text `central_command/db/schema.sql`
seeds, which a test holds equal to this block):

```text
Nightly hygiene sweep: search the project for issues with past-due or missing due dates, stale in-progress issues, and obvious duplicates or missing links. Propose the fix where the issue itself gives you grounds for one (a due date, a transition, a link), and REPORT everything else in your closing text, by issue key, with what each needs. Never propose a comment that only records what the sweep found (that an issue is past due, stale or missing a date): the issue's fields already say it, and the finding belongs in your report. Then enrich the planning fields: (1) call jira_planning_gaps; (2) for each issue it returns, and only those, propose the planning fields it lists as missing with jira.set_planning_fields: where the issue has stakes text, propose value and lateness loss from that text on the unit the tool reports (for points only 1, 2, 3, 5 or 8) and a deadline type, plus an estimate and a due date where the issue gives grounds for them; where it has no stakes at all, also propose a stakes sentence that begins Agent's reading: (your own reading of the issue, for the operator to correct); leave out any field you cannot reason to, and never propose a field the tool lists under cannot_write; (3) batch the night's issues into ONE proposal with one jira.set_planning_fields action per issue, never more issues than the tool returned. If the board is clean and nothing needs enriching, say so plainly.
```

Since v2.107.0 (DL-222) the text also tells the sweep to REPORT what it finds
and never to propose a comment that only restates a field (an issue past due
already says so in its due date); paste it again to pick that up.

The agent needs the `jira-read` pack (for `jira_planning_gaps`) and
`jira-propose` (which carries `jira.set_planning_fields`); the founding
tracker agent holds both.

## The staffing agent's weekly load report

The staffing agent (the EA planning design's step 6, DL-221; DL-176) is a hire
template, `Staffing agent` in the cockpit's hire menu, and nothing seeds it or
its schedule: a deployment with no team never has one. Once you have hired it,
give it its weekly load report as a `task.create` schedule in the cockpit (born
disabled like every schedule; enabling it is your click). Its parameters, with
`<staffing-agent-id>` replaced by the id the hire gave it (on the Agents page)
and the cron and time zone yours to choose:

```json
{"agent_id": "<staffing-agent-id>", "title": "Weekly team load report", "instructions": "Weekly team load report: (1) call jira_team_load; (2) report who is overloaded and who has room, what is overdue and with whom (each person's oldest overdue issue), and what has no owner (the unassigned count), with the numbers the tool returned and what it says they cannot show; (3) propose nothing unless a reassignment is clearly warranted, and then as ONE proposal with one jira.assign_issue action per issue, each with its reason in the intent and the assignee's user id read from jira_find_users. If the tool says the tracker is not configured or the load could not be read, say so plainly and propose nothing."}
```

with a cron trigger such as `{"expr": "0 8 * * 1", "tz": "America/Denver"}`
(08:00 on Mondays). The instructions alone, for pasting into the schedule's
instructions field:

```text
Weekly team load report: (1) call jira_team_load; (2) report who is overloaded and who has room, what is overdue and with whom (each person's oldest overdue issue), and what has no owner (the unassigned count), with the numbers the tool returned and what it says they cannot show; (3) propose nothing unless a reassignment is clearly warranted, and then as ONE proposal with one jira.assign_issue action per issue, each with its reason in the intent and the assignee's user id read from jira_find_users. If the tool says the tracker is not configured or the load could not be read, say so plainly and propose nothing.
```

`jira_team_load` reads `CC_PLAN_TEAM_JQL` (default `statusCategory != Done AND
assignee is not EMPTY`) up to `CC_PLAN_TEAM_LIMIT` (default 500) issues, and
counts the unassigned by the same JQL with its `assignee is not EMPTY` clause
turned round. The template grants the packs the report needs (`jira-read`,
`jira-propose`).

## The planning fields in Jira

The EA's ranking reads four custom fields by their display NAMES
(`CC_PLAN_FIELD_STAKES`, `CC_PLAN_FIELD_VALUE`, `CC_PLAN_FIELD_LATENESS`,
`CC_PLAN_FIELD_DEADLINE_TYPE`; defaults `Stakes`, `Value`, `Lateness loss`,
`Deadline type`) plus Jira's own due date and original estimate.
`jira_planning_gaps` reports, under `planning_fields.missing`, which of the four
your Jira does not declare, and `jira.set_planning_fields` refuses a field that
is not there. Central Command does not create them: a Jira administrator does,
once, in the Jira UI (on Data Center there is no REST call that adds the options
of a select list, and a field must be on a screen before an edit may set it).

1. Create the fields (Jira settings → Issues → Custom fields → Create custom
   field), named as the settings say (a name is matched without regard to
   case, so "Deadline Type" serves the setting `Deadline type`):
   - **Stakes**: multi-line text ("Paragraph" on Cloud, "Text Field
     (multi-line)" on Data Center). Jira reports such a field under the type
     key `textarea` (rich text) or, for a plain-text paragraph field on Cloud,
     `longtext`; both are read and written. A single-line text field works
     too, but holds less.
   - **Value** and **Lateness loss**: Number Field (type key `float`).
   - **Deadline type**: Select List (single choice; type key `select`) with
     exactly two options, `hard` and `soft`, spelled in lower case.
2. Give each field a context that covers the projects and issue types of your
   backlog (a global context, all projects and all issue types, is simplest).
3. Put the four fields on the screens of those projects (in a team-managed
   Cloud project there are no screens: add each field to each work type under
   Project settings, or Jira neither lists the field to the API nor accepts an
   edit of it; `GET /rest/api/3/issue/<key>/editmeta` shows what an issue will
   take): the EDIT screen (on
   Data Center an edit that names a field missing from the edit screen is
   refused) and the CREATE screen (on both Cloud and Data Center a new issue can
   carry only fields on its create screen, so an issue filed with its planning
   fields needs them there).
4. Turn on time tracking (Jira settings → Issues → Time tracking) so the
   original estimate can be written, and keep the due date on the same
   screens.

Within five minutes (the custom-field cache) `jira_planning_gaps` stops listing
the fields under `missing`; no restart is needed.
