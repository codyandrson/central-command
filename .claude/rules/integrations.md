---
paths:
  - "deploy/n8n/**"
  - "central_command/integrations/jira.py"
  - "central_command/integrations/exchange.py"
  - "central_command/integrations/calendar_facade.py"
  - "central_command/integrations/email_facade.py"
  - "central_command/integrations/google.py"
  - "central_command/google_consent.py"
  - "central_command/integrations/google_mcp.py"
  - "central_command/google_mcp_grant.py"
  - "central_command/reports/ea_calendar.py"
  - "central_command/contract/mail.py"
  - "central_command/ingest/**"
---

# Mail, ingest, n8n and Jira bite marks

Moved from the root instructions; loads when a matching file is read. How a rule is held: `AGENTS.md`, "Conventions & gotchas (bite marks)".

- **An n8n façade never reports a refusal as an outage.** n8n answers any
  thrown sub-workflow error as HTTP 500 "Error in workflow", and the failure
  taxonomy parks every 5xx as "dependency down". A refusal the provider
  states in words (the mail list's page cap, an unparseable query, a bad
  mode) is the caller's to act on: the façade routes the provider call's
  error output through a classifier to a Respond node — 422 with the
  provider's sentence, 503 for everything it does not recognise (fail-safe
  is "outage"). A new refusal the provider learns to state needs a line in
  that classifier, or it is an outage again (DL-205, 2026-11-04).
- **The native Google client answers exactly what the n8n façade answered**
  (DL-234). `CC_GOOGLE_PROVIDER=native` routes `email_facade._call` and
  `calendar_facade._call` to `integrations/google.py`, which takes the same
  payload and returns the envelope the shipped workflow's last node returns, or
  the status the n8n path's caller saw: mail 422 only for a sentence on the
  classifier's list, 503 otherwise; calendar 500 for every failure, `{ok:false}`
  for a NO. So a change to one path's behaviour is a change to both or a parity
  break: `tests/test_google_parity.py` runs the SHIPPED workflow JavaScript
  against the same Google stub as the native path, and a workflow edit that is
  not mirrored in `google.py` (or the reverse) fails it. The façade stamps
  `google` on the error so an outage parks on the Google probe, never on the n8n
  host. Why: the callers (ledger, attachments, rules, the mail tools, the
  Executor, the EA's calendar reads, the heartbeat) and the outage machinery
  were built against the n8n answers, and the cutover must change nothing they
  can see. `runtime/` never imports the module or the consent command
  (`tests/test_governance.py`).
- **`CC_GOOGLE_PROVIDER=mcp` answers google.py's envelopes through Google's own
  MCP servers, and an approval Google asks for is never answered by code**
  (DL-237). `integrations/google_mcp.py` reuses google.py's validators,
  normaliser, event flags, errors and token; an `input_required` result is a
  refusal (mail 422, calendar `{ok:false}`) naming
  `python -m central_command.google_mcp_grant`, the interactive command where
  the operator answers, and no second request is sent. A mode the MCP tools
  cannot serve is refused (attachment bytes), and a field they cannot give is
  left empty the way the normaliser writes "absent", never fetched over REST:
  a fallback to REST is the access path the switch exists to leave. The gaps
  (headers of a non-RAW message, the DL-219 client event id, thread-wise
  listing, withheld threads) are listed in DL-237; `tests/test_google_mcp.py`
  pins each one.
- **Every request to Google's MCP servers spends a DAILY quota, so a poll must
  not repeat a request whose answer cannot have changed.** The Standard Tier is
  5,000 requests a day per server, one `search_threads` or `list_drafts` counts
  as 10, a failed call counts too, and a spent quota stops mail until Google's
  reset at midnight Pacific (live 2026-11-27 to 29: a list a minute spent it in
  seven hours). So `feed.poll_once` holds a floor between two lists on this
  provider only (`email_facade.min_list_interval_seconds`,
  `CC_GOOGLE_MCP_POLL_SECONDS`, default 600), for both pollers; never give
  another provider a floor to match. `_mail_list` keeps a long thread's full
  message list keyed by what the search shows of it (`_EXPANDED`). A new
  per-poll or per-item call on this path is priced against the quota first,
  from Google's quota page. A 429 carries the quota's name and this process's
  request count by tool (`calls_made`).
- **Agents do not send mail on Gmail; they propose a DRAFT the operator sends**
  (DL-238). `mail.draft` (pack `mail-draft-propose`) is offered only where Gmail
  is reached through Google's MCP server (`packs._offered`; Exchange keeps
  `mail.send`), and its Executor handler creates one plain-text draft with
  `create_draft` through `google_mcp._gmail` and its refusal of an approval
  question. Google's send tools (`send_message`, `reply`) are never called
  anywhere: `tests/test_google_mcp.py` walks the source for their names. The draft
  is reversible (the operator deletes it), takes no attachment, HTML body or
  signature flag, and `create_draft` takes no client id, so a retried create can
  leave two drafts; nothing looks for a similar one (the DL-219 rule).
- **Jira Cloud and Jira Data Center are two products, not two logins.** DC
  (and the retired Server line) never exposed REST v3 — it answers 404 to
  every `/rest/api/3/...` path — and beyond the version segment rich text is
  wiki-markup STRING there, not an ADF document; JQL search is an offset
  (`POST /search`, startAt/total), not a cursor; `GET /project` is the whole
  list, unpaginated; the project lead is a username, not an account id; and
  filter search, dashboard create and the gadget catalog have no equivalent
  at all. So: every path goes through `_api()` (a guard test in
  `test_jira_flavor.py` walks the source for a literal version segment),
  `CC_JIRA_API_FLAVOR` also picks the DEFAULT auth mode, and it WITHHOLDS
  the Cloud-only pack members — `jira_list_filters`/`_dashboards`/`_gadgets`
  and `jira.create_dashboard` — from the toolset, the generated charter and
  the granted-capability check alike, because an agent handed a guaranteed
  404 reasons about "no filters exist" instead of "this cannot work here".
  `_verify_auth_once` cross-checks the switch against the instance's own
  `serverInfo.deploymentType` (a missing one is NOT a failure — the check
  catches a wrong switch, it is not a new way to be down), and
  `scripts/atlassian_probe.py` is the on-site verification: nothing about DC
  can be proven from this deployment, so the DC shapes are coded to
  Atlassian's published reference until that probe has run.
- **On Exchange the EWS ItemId is a HANDLE, never the identity.** An `ItemId`
  CHANGES when a message moves folder — filing a mail mints a new one — so it
  cannot be the ledger's idempotency key the way Gmail's immutable message id
  is. `integrations/exchange.py` returns BOTH: `uuid` is the ItemId (what
  `get_message` and `move` need right now) and `message_id` is the RFC 822
  `InternetMessageId`, kept byte-for-byte as the server gave it.
  `ledger.ref_message_id` prefers the supplied one and only synthesises the
  `<gmail-msg-…>` form when the provider has none, so a message filed
  mid-sweep is still the same work item instead of a second enrollment. In
  exchangelib the header is spelled `Message.message_id`, not
  `internet_message_id` (`items/message.py`) — the two names are one letter of
  carelessness apart and the wrong one silently yields `None`.
- **Trust for an integration client comes from the GLOBAL knobs, never a
  per-integration one.** `CC_CA_BUNDLE`, `CC_CLIENT_CERT`/`CC_CLIENT_KEY` and
  `CC_TLS_INSECURE` are one surface an operator configures once
  (`integrations/http.py:client_kwargs()` carries all of them: `CC_TLS_INSECURE`
  is `settings.tls_insecure`, turns verification off for EVERY client that
  splats `client_kwargs()` — the agents' web fetch and the Systems probes
  included — and WINS over `CC_CA_BUNDLE`, ruled 2026-10-29, with one warning
  per process; nothing reads it from `os.environ`, a source walk pins that);
  the Exchange client injects them
  into exchangelib through an `HTTPAdapter` subclass rather than growing
  `CC_EXCHANGE_CERT_PATH`/`CC_EXCHANGE_VERIFY_TLS` of its own, which is what
  a deployment's own notes proposed. A second knob for the same fact is a second
  place to be wrong about it, and the operator decided (2026-09-23) there is
  exactly one.
- **A façade is `configured()` only when its URL AND its token are set, and
  an unconfigured one FAILS — it never parks** (epic small-fixes, ruled
  2026-10-29). The default URLs are never empty, so the token is the signal (the
  self-check reads it the same way; the EA calendar report asks
  `calendar_facade.provider_configured()`, which also counts an Exchange-only
  site). `email_facade`
  and `calendar_facade` check `configured()` on the n8n path before any socket
  and raise "…not configured — set CC_…_URL and CC_…_TOKEN", which classifies
  SEMANTIC (the wording carries no transient marker word on purpose) and lands
  FAILED at once: a retry cannot succeed, so parking it would wait for nothing.
  A configured façade whose host is down stays transient and parks. Guarded by
  `tests/test_facade_configured.py`.
- **A Jira issue type comes from the instance, never a constant** (epic
  work-site-safety, DL-201). `jira_list_issue_types(project_key)` reads a
  project's types (`id`, `name`, `subtask`) from the createmeta endpoint on both
  flavours; `issue_type` is required in `ARG_SPECS`; `create_issue` posts what
  it is given and Jira's own 400 is the only validator (loud, so no guard).
  Never add a list of type names, a `Task` default, or a name-based sub-task
  check: `tests/test_jira_issue_types.py` walks the source for them.
- **An availability read fails closed.** `reports/ea_calendar.day()` is `free`
  only on a complete successful list; a truncated window, a missing `events`
  list, a provider answer without `items`, a semantic failure and no provider
  are `available: false` with a reason, and an outage re-raises so the read
  parks. Tell an outage from a NO with `contract.failures.is_down`, not
  `classify_failure` alone (a `ConnectTimeout` stringifies to nothing).
- **An Exchange calendar delete is never a hard delete, and a NO from an n8n
  Code node must be `ok:false`.** `exchange.delete_event` is
  `move_to_trash(send_meeting_cancellations=…)` (cancellations only for the
  organiser; an undecidable organiser raises); `item.delete()` and `cancel()`
  are pinned absent by a source walk. A Code node's `fail()` reaches Python as
  an HTTP 500, which classifies TRANSIENT and parks, so a read that finds
  nothing (`get_event` on a gone event) answers `ok:false` and lands FAILED.
- **A Jira gadget's config keys are declared BY THE GADGET — read its XML,
  never a table.** A gadget silently ignores any pref it does not declare, so
  a wrong key is a 200 with no binding and no error.
  `_prepare_gadget_configs` fetches each gadget's own `<UserPref>` list and
  refuses undeclared keys; that same fetch is the URI check.
- **`n8n import:workflow` never activates outside queue mode, and the canvas
  is not the source of truth.** The CLI refuses `--activeState=fromJson` in
  regular mode and always lands `active=false`; `deploy/n8n/apply-workflows.sh`
  activates by SQL (`active=true`, `activeVersionId=versionId`) and restarts
  n8n, which is where webhooks get registered. n8n executes the
  `workflow_history` row `activeVersionId` names, never `workflow_entity.nodes`.
  Credentials in the shipped JSON carry `"id": null` so the importer resolves
  them BY NAME (`Gmail account`) — an instance id would silently bind nothing
  elsewhere. Edit `deploy/n8n/workflows/*.json`; a canvas edit is overwritten
  by the next release.
- **A mail body reaches a model through `ingest/mailtext.py`, and nowhere
  else.** A tag regex keeps everything that is not a tag — the `<style>`
  sheet, entity padding, the indentation of nested layout tables — and one
  itinerary became 313k characters, 96% whitespace (2026-09-19, ten dead
  runs). Measured, not guessed: markdown converters cost 5-8x MORE than plain
  text on mail, article extractors (trafilatura, readability) delete
  receipts, and the text/plain part of marketing mail is mostly tracking URLs
  — so HTML wins when both exist. `test_mailtext.py` walks the source for any
  other reader of `body_html`/`body_text`. Web pages are a different problem
  (`integrations/webfetch.py`, where dropping boilerplate IS the job). And
  **the first prompt sits outside every window guard** — `clip_tool_results`
  only cuts tool returns — so a fresh-run path that puts unbounded content
  in its prompt must bound it itself (`dispatcher._bound_prompt`).
- **A mail attachment reaches the agent as text, or is NAMED with the reason
  it was not read. There is no third state** (DL-216, `ingest/mail_attachments.py`).
  Until v2.88.0 the attachment list was dropped before the agent, and a
  calendar invite arrived as a subject line over an empty body (2026-11-14: the
  agent asked the operator what a "subject-line-only email" meant). The claim
  reads attachments AFTER the standing rules and the relatedness freezes
  (`ledger.hydrate_attachments`), so a mail that folds or waits costs no fetch.
  Attachment ids go stale (Gmail mints new ones on a message read, an Exchange
  item id changes when the mail is filed): the ids stored at enrollment are
  tried first, a NO triggers ONE re-read of the message for fresh ids, and a
  re-read that fails right after the mailbox answered the attachment call is a
  GONE message, not an outage — the façade answers an unknown message 503 by
  design, and raising there would release and re-claim the mail forever. A
  stranger's file is parsed only in the child process
  (`ingest/extract_worker.py`: CPU and address-space limits set before any
  parser loads, a minimal environment with none of the API's credentials, its
  own output cut before it crosses the pipe); a child that dies is "not read",
  never an exception in the API process. A DOWN mailbox raises and the claim
  retries — judged with `is_down`, never `is_transient` alone, because a façade
  error around a timeout stringifies to nothing. A mailbox NO (the façade's
  422) and an unreadable file are records. The block's markers carry a tag
  minted per mail, so a file whose text imitates a marker cannot close its own
  block. A thread sibling's files are NAMED in the bundle, not read: they are
  read when the sibling gets its own turn. After the
  read `payload.text` is the body plus the attachment block, `payload.text_body`
  is the body alone, and the standing rules and the entity extraction match on
  the body alone (the SQL twin `repo._RULE_BODY` too). A quote is checked against the whole stored attachment text
  (`mail_attachments.source_texts`), not the prompt's cut of it. The façade's
  bulk `include_attachments` flag stays refused; mode `attachment` returns one
  file. Pictures, scans, archives and media are named, not read.
- **Which reader reads which file is `ingest/extract.py`'s table, and it was
  measured** (DL-216, bake-off 2026-11-14, 42 files on a Pi 5). markitdown lost
  PDF (two-column prose interleaved into junk tables, receipt prices split from
  their items, watermark letters inside amounts: "E1,134.50"), spreadsheets (no
  size limit: one 84,000-row sheet became 2.5 million tokens) and calendar,
  attached-mail and RTF files (the raw file passed through). It keeps Word,
  PowerPoint, HTML, CSV and EPUB, where nothing measured against it. PDFium's
  text layer keeps a table row on one line but an empty cell leaves no gap, so
  a statement row does not say which column an amount sits in: that is the
  known cost, and the reason a layout model is a later, optional pass. Don't
  route a type back to markitdown, or to a new library, without a measurement.
- **An unsubscribe URL is derived from the MAILBOX, never from the
  proposal.** `mail.unsubscribe` pins the URL at propose time for review, and
  the Executor re-reads the message's `List-Unsubscribe` headers and refuses
  any URL that is not the message's own — a proposal can arrive by API with
  any `url`, and the Executor is the tier with egress. Only RFC 8058
  one-click is offered (https URI + `List-Unsubscribe-Post`, DKIM passed at
  Gmail under the `mx.google.com` verdict, signature covering both headers);
  `contract/mail.py` is the one rule both tiers run. Mailto and web-page
  unsubscribes are the operator's, by design.
- **Ledger invariants live in SQL, not Python.** Idempotent enrollment is
  `unique (message_id)` + `on conflict do nothing`; the atomic claim is
  `for update skip locked`. Don't reimplement either in application code —
  and don't mock them in tests (`tests/test_ledger.py` skips without a real
  Postgres by design).
- **Header-less email still needs a stable key:** `parse_email()` synthesises
  a Message-ID from the content hash, so the hand-fed path stays idempotent.
- **Dispatch is opt-in.** `CC_DISPATCH_ENABLED` defaults false — the drain
  loop should never start by surprise and quietly burn tokens.
- **A fold is a claim of coverage, not an outcome.** Folded siblings sit in
  `FOLD_PENDING` and only go terminal (`FOLDED`) when the covering proposal
  is approved; rejection releases them to `UNPROCESSED`. Never mark a folded
  email terminal at fold time — that's how you silently drop mail.
- **The relatedness lock reads BUSY from the tables, and busy is anything
  short of fully complete.** `repo._BUSY_ITEM` is the one definition (claimed;
  pending a fold or dismissal; PROCESSED/FOLDED under a session not `DONE`;
  owing an unexecuted proposal; FAILED and unacknowledged) and the claim
  predicate, the post-hydration re-check and the semantic gate's comparison
  set all interpolate it. Why: keyed on the proposal table alone, a question
  parked for the operator (`agent.asked`, no proposal) and a Reject (decided,
  redraft not yet parked) both opened the lock, and two sessions wrote the
  graph for one ChargePoint thread (2026-10-27). Never key busy on an event:
  the withdraw and dismiss close paths emit no `session.completed`. Related
  means thread, subject, sender OR one shared `entity_keys` entry (the triage
  model's extraction at claim time, `ingest/entities.py`, stored as TEXT so a
  graph re-embed cannot clear it); a DOWN extractor releases the item on `llm`
  like a DOWN embedder does, never runs it. The sender key never relates mail
  the operator SENT (`payload.direction = 'sent'`, `repo._same_sender`, DL-240),
  and no mail rule takes it: every sent mail's sender is the operator, so the key
  would serialise all of it and, on a corporate domain, hold it against every
  colleague's mail. Guarded by `tests/test_relatedness_hold.py`.
- **Every email takes one path:** `dispatcher.process_claimed()`. Queued work
  arrives via `dispatch_once`, hand-fed work via `dispatch_item` — both claim
  from the ledger first. Don't add a route that calls `ingest_and_propose()`
  directly.
- **A rule fold is the one terminal fold at claim time, and only because the
  approval already happened.** `dispatcher._fold_under_rule` lands a row
  `FOLDED` before any run because the operator approved the RULE (or wrote
  it themselves); the fold-is-a-claim doctrine above is about an AGENT's
  claim of coverage, which a rule is not. Keep the two apart: never let a
  rule be created without the gate, and never let an agent fold terminal on
  its own say-so. A reopened rule fold is `rule_exempt` for good — a rule
  that re-takes what the operator pulled back is a loop they cannot escape.
- **A moved target is a subclass of the integration's OWN error that also
  mixes in `WorldMoved`, and its provider error carries `status_code`.**
  `confluence.ConfluenceStale(ConfluenceError, WorldMoved)` is raised by the
  integration itself; `jira.TransitionMoved(TransitionUnavailable, WorldMoved)`
  is a `JiraError` through `TransitionUnavailable` and is raised by the
  Executor, which alone can tell a moved world from a drafting error (the
  integration reports the plain `TransitionUnavailable` and knows no proposal).
  `contract.failures.WorldMoved(target, expected, actual, what_moved)` is the
  mixin, so the Executor and the classifier read the verdict from the type,
  never from the message. Pair it with a fresh-read check registered in
  `executor.WORLD_CHECKS` that goes through the same function the handler calls
  first. Every error built from an HTTP response subclasses
  `ProviderStatusError` and passes `status_code=`, so a 5xx inside a vague
  message still classifies as DOWN.
