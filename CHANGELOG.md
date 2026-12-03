# Changelog

Public what-changed record for Central Command. One entry per release or
notable landing, newest first. The development journal behind these entries
(incidents, milestone write-ups) is a private instance document.

## 2026-12-02 — v2.145.0: the LiteLLM proxy moves from 1.110.2 to 1.112.1, on upstream's one image

- **Why.** 1.112.1 is the newest stable release. It is the first pin past GHSA-w5h5-479w-p5hx (a
  JWT or SSO sign-in by email fallback, fixed in 1.111.0; a deployment that signs in with the UI
  password or the master key was not exposed), and it carries the 1.110.3 to 1.112.1 fixes. No
  advisory published to date names 1.112.1.
- **The image has a new name.** From 1.111 upstream publishes one image, `ghcr.io/berriai/litellm`,
  and `litellm-database` is not published for 1.111 or later. The k3s manifest pins `berriai/litellm:v1.112.1` by
  digest; `deploy/single/images.txt` locks it with constraint `v1.112`, and the single-node key is
  `CC_IMG_BERRIAI_LITELLM` (step `fetch/image-berriai_litellm`). **A site that mirrors images needs
  `berriai/litellm:v1.112.1` in its ghcr mirror before it updates.** The image is 3.2 GB (1.8 GB
  before). `CC_IMG_BERRIAI_LITELLM_DATABASE` is no longer read: `check` prints a WARN when it is
  still set, because a pin set by hand under it (a mirror that renames paths) has to be set again
  under the new key. The installer's own value under the old key is dead and can be deleted.
- **The image runs as uid 65532, not root.** The same arguments start it (`--config`, `--port`), the
  config mount is read-only as before and nothing here writes into the container. One consequence:
  on a single-node host with no podman machine the proxy reads `CC_CA_BUNDLE` straight from the
  operator's file, and a file only its owner can read (0600) is refused ("Permission denied",
  measured). `check` now says so (`ca-bundle-mode`, a WARN with the `chmod o+r` remedy). With a
  podman machine the mounted copy is the one the machine phase installs, which any user can read.
- **Rehearsed on a copy of a deployment's proxy database (5.7 GB, 274,000 request-log rows), on a
  network with no egress.** 32 migrations ran and the proxy answered 49 seconds after the container
  started. Every model row, virtual key, stored credential and settings row was byte-identical
  afterwards, no table was dropped (14 added), a real virtual key still verified, and the stored
  provider credential and one written by 1.112.1 both decrypt through
  `integrations/litellm_credstore.py` with the unchanged salt key. A new database starts in 58
  seconds, or 125 with no egress (the cost-map fetch has to time out first), so the k3s start-up
  probe now allows 360 seconds (was 210).
- **Compared call for call with 1.110.2 on the same data, with a stand-in model server.** The same
  on both: HTTP 429 with no `Retry-After` at a deployment's `max_parallel_requests` (the audio routes
  still retry it for about five seconds first), so the first-in-first-out lines of v2.110.0 stay
  as they are; cooldown off; `cancel_on_disconnect` (the upstream request closed two seconds after
  the client left); the cache answering chat and leaving embeddings out; the config file owning the
  keys it names (400 from the settings API); `chat_template_kwargs` reaching the model server on
  every request; the request and the answer for streaming with usage, tool calls, a JSON schema
  response format, `logprobs`, `/rerank` on a `cohere/` row and transcription; every call
  `integrations/litellm.py` makes (models, keys, teams, fallbacks, credentials, health, the model
  probe, usage, and the MCP register, grant, list, call and revoke chain with a virtual key).
- **Memory.** The proxy idles at about 1.1 GiB on that database (1.110.2: about 0.6 GiB) and stayed
  flat over 3,000 requests. The 6 GiB limit is unchanged.
- **Rolling back.** The 1.110.2 image started on the migrated database in 30 seconds, served, and
  changed nothing in it (it logs that the database holds newer migrations), so the k3s updater's
  image-only rollback holds. The clean way back is the pre-update proxy database dump with the old
  image.
- **Found on the way, not changed here.** `GET /spend/logs` with no filter (what
  `litellm.get_spend` asks for) returns the 10,000 newest rows with their stored prompts: 400 MB on
  that database, about 75 seconds, and enough memory to reach the 6 GiB limit. Both versions were
  killed by it in the rehearsal (1.110.2 on its second call; on 1.112.1 the kill took the database
  engine process, which restarted). The cockpit's usage page does not use it.
- **Not verified here:** a real model server or provider behind the new proxy (the rehearsal had no
  egress), the single-node profile on podman, the admin UI in a browser, and the `/anthropic`
  pass-through. The note in `docs/vendor/litellm` still names v1.110.2 and changes at the next refetch.
- No schema or unit change.

## 2026-12-02 — v2.144.0: every email is considered, sent mail included

- **The feed and the backlog sweep list every place but drafts** (DL-240). They listed the inbox
  only, so the operator's sent mail, mail filed out of the inbox, spam and trash were never
  considered. The defaults are now `CC_FEED_QUERY="in:anywhere -in:drafts newer_than:1d"` and
  `CC_BACKLOG_QUERY="in:anywhere -in:drafts"`. Drafts are left out on purpose: nobody sent or
  received them yet, and they change under edit. Standing mail rules still dismiss what they match.
- **A work item knows which way the mail went.** Every provider record carries `labels`, `to` and
  `cc` (Exchange: the folder the message is in and its recipients); the item stores them with a
  `direction`, `sent` or `received`, and none when the provider gave no labels. The prompt shows
  `To:` and `Cc:` lines.
- **Sent mail is told as the operator's own.** Its age line says the operator SENT it and asks what
  it closes or changes in tracked work, what it commits them to and what lasting fact it records,
  and to dismiss it when it does none of those; the dismissal auditor reads the same line. A mail
  in spam or the trash is said to sit there, as a fact and not a verdict. Received mail keeps its
  sentence word for word. The built-in triage charter has a matching paragraph.
- **Sent mail is not judged by its sender.** Every sent mail's sender is the operator, so the
  relatedness lock no longer relates two items by sender when either was sent (thread, subject and
  entities still relate them), no mail rule takes a sent mail, and the "earlier emails from this
  sender were dismissed" note is not added to one.
- **Each provider honours the query.** Gmail (REST and the n8n façade) passes it through. Gmail over
  MCP searches by thread, so a thread's draft is dropped under `-in:drafts`, and each reference
  carries the labels the search showed. Exchange lists every mail folder for `in:anywhere`, minus a
  folder `-in:` names (a negation, no longer free text), once per message, and filters and sorts
  Sent Items on the sent time; this path has not met a real Exchange server
  (`scripts/exchange_smoke.py` now runs the default query and reads a sent item's dates).
- **A sweep finished under the old query is not done for the new one.** The sweep walks one query;
  when the configured one differs from the stored one, the next start walks again from the top, and
  the cockpit's cursor and `/api/feed` read `done: false` with `query_changed` until then.
- **To know before applying:** an install whose `.env` sets `CC_FEED_QUERY` or `CC_BACKLOG_QUERY`
  keeps its own value until the operator changes it, and an `.env` made from an earlier
  `.env.example` sets `CC_FEED_QUERY` to the old inbox query, so check it. The first backlog sweep
  after the change re-lists the whole mailbox back to `CC_BACKLOG_CUTOFF_DATE` and enrols every
  mail not yet known, sent mail, spam and trash included: expect the queue to grow. Mail enrolled
  before this release has no direction and is told as received. An operator-saved triage charter
  keeps its own text; the prompt carries the sent-mail wording either way, and the paragraph to
  paste is the built-in charter's `MAIL THE OPERATOR SENT` paragraph (`runtime/agent.py`). The n8n
  façade's workflow changed (it returns `labels`); the updater applies it as before.

## 2026-12-02 — v2.143.0: the dismissal auditor checks a claim against the source

- **The auditor reads the sources a dismissal rests on, instead of challenging what it cannot
  see** (DL-239, amends DL-231). It held no tools, so a dismissal whose reason named a fact outside
  the mail ("already tracked as a ticket", "they never wrote again") was challenged on sight and the
  operator made the check. It now holds every read-only tool over the deployment's own sources:
  Jira, Confluence, the forge, mail, calendar, the graph, the catalog, the record, team activity,
  LOE and LiteLLM. It reads the ticket or searches the mailbox itself, concurs on what the mail shows plus
  what it read, and challenges, naming the fact, when a check contradicts the claim or cannot be
  made. The bulk-dismissal audit holds the same tools.
- **Granted like any other agent's tools, and never more than reads.** The read packs are ordinary
  grants, seeded once at the update: they show on the auditor's grant list and you can revoke one
  there. Web fetch and web search are not granted (it reads untrusted mail beside every private
  reader, so it gets no outbound channel unless you grant one). Whatever is granted, only read-only
  packs are assembled into its run: a mistaken grant cannot give it a propose tool, a trigger, the
  sandbox, a consult or its own past sessions. It is still not taskable or consultable.
- **An audit never waits on an outage.** A read whose service is down fails the audit, and the item
  stays with the operator, as with any other auditor error.
- **The Decisions panel shows what the auditor checked**: one line per read, with its arguments,
  under the verdict; a verdict that checked nothing says so. The same list is on the audit record
  and on the `audit.verdict` event (`checks`).
- **To know before applying:** an audit is now several model requests instead of one. An
  operator-saved auditor charter keeps its own text; the check rule and the tool list are added in
  code either way. Where the auditor is `active`, a concur it reaches after checking closes the
  dismissal as before; set `CC_AUDITOR_MODE=shadow` first to watch its checks without that.

## 2026-12-02 — v2.142.1: the install demo passes when triage asks a question

- **A demo run where triage asked the operator a question never finished.** The single-node
  install's `demo` phase counted only a parked proposal. Triage may ask instead of drafting (its
  charter tells it to when it is unsure), and on that run the demo waited ten minutes and failed,
  although the model had answered, the tools had run and the run had parked on the operator. A
  parked question (`agent.asked` on the event log) now passes the phase without stopping: the
  question waits in the cockpit, and the remaining rows say that approve-and-execute was not
  exercised. A proposal that is waiting still takes the approval gate, and outranks an earlier
  question. `demo_judge` names a question as a question instead of "parked its proposal".
- No application change; `deploy/single/phases/demo.sh`, `steps.tsv` and the rendered checklist.

## 2026-12-02 — v2.142.0: chat attachments reach the agent; an install with no mail provider says so; the Windows test gate passes

Four defects found while installing v2.141.2 on a Windows single-node testbed. None is specific to
Windows except the last two.

- **A file attached in the chat never reached the agent.** A file picked, pasted or dropped was
  copied to the cockpit host's workspace and sent as a file reference, so the agent saw only a
  path it could not open and answered that it could not read the attachment; the API's
  attachment pipeline never received the file. This was in the cockpit on every platform, at
  least since the first public commit. Browser uploads are now sent inline, so the gateway
  extracts their text as for any attachment, and the paperclip picker offers every file type
  instead of only images. Anything that would reach the agent as a bare path is refused in the
  composer before the message is sent. Seen in a real browser: a `.txt` and a text PDF were
  answered from their content, with `chat.attachment_delivered` recorded for each.
- **A send the API refused lost the draft and showed no reason.** When the API refused a
  message before any turn started (an image on a model that cannot read images, for example),
  the cockpit had already posted the message, cleared the composer and shown an empty "System"
  row. A refusal the API answers is now taken back: the message is removed from the chat, the
  draft and the attached files stay in the composer, and the API's own reason is shown above
  the input. A timeout or dropped connection still leaves a failed message, because the turn
  may have started; its System row now says what went wrong.
- **An install with no mail provider treated every mail read as an n8n outage.** On a
  single-node install without n8n and without Exchange (the default `configure` answers) the
  app still pointed at the n8n address it would have had and held the token every install
  generates, so it believed a provider was configured. The demo's triage search read "nothing
  listening" as n8n being down: the run parked and retried for ever, and the cockpit warned
  that an item kept failing against a "healthy n8n". With n8n off, setup now leaves the two n8n
  façade addresses empty (new row `app/app-n8n-facades`), which is how the app knows there is
  no mail or calendar provider. A mail read then tells the agent that no mail provider is
  configured, and the n8n and calendar probes have nothing to wait for. A provider that is
  configured and unreachable still parks and retries exactly as before. An address that is
  neither empty nor this profile's own is the operator's and is never touched.
- **Two demo steps printed PASS on a failed answer.** `demo-feed` and `demo-dispatch` judged
  only that the API replied. Both now read the answer and FAIL at the step, naming the error.
- **Windows: `boot-at-logon` accepted any scheduled task named `cc-boot`.** A disabled task
  left by an older install, pointing at another state directory, counted as registered. Setup
  now reads the task and accepts it only if it is enabled and runs this install's own wrapper;
  anything else under the name is replaced. Where setup lacks the rights to replace it, the row
  fails with the task's details and the command that removes it, and adds no second logon
  entry.
- **Windows: the test gate passes again**, by hand (6284 passed, 285 skipped) and through
  `./setup.sh test`. A Unix-only import no longer stops collection; tests that assumed Unix now
  find Git Bash rather than WSL's bash, use Windows-safe paths, and read and write UTF-8 with LF
  endings. One product fix: the run-mode check prints UTF-8 on every console (it runs with the
  interpreter's isolated mode, which ignores the UTF-8 environment switch). A test that could
  hang the whole Windows run now hands its database pool over cleanly.
- **Tests that drive the installer no longer reach a LiteLLM running on the machine.** Two of
  them sent their dummy keys to whatever answered on the default proxy port; both now point at
  a port where nothing listens.
- **`test_the_installed_dev_set_passes` skips when a provider extra is absent** from the
  virtualenv instead of failing, as the rest of the suite does for an absent extra.
- **Not changed, known.** After a reload, the operator's own message for a delivered attachment
  shows the raw upload manifest and the extracted text. `./setup.sh demo` skips itself once any
  proposal has been decided on the install, and it counts only a parked proposal as its
  stopping point: a triage run that asks the operator a question instead does not satisfy it.
  A configured n8n that is down, with a queued mail item waiting on it, still reads as "failing
  against a healthy n8n", because a queued item's dependency is never probed.

## 2026-12-01 — v2.141.2: setup accepts a `cc-default` model on an Anthropic-style endpoint

- **Why.** `register-models.py` held a filled-in `cc-default` row to its skeleton's `openai/`
  prefix. A row the operator filled in as `anthropic/<id>` (an endpoint that speaks Anthropic's
  Messages API) read as drift, the script exited 3, and both setup drivers paused for operator
  action on every run.
- **The fix.** `cc-default` is marked `any_provider` in both declarations
  (`deploy/single/models.json`, `deploy/shared/litellm/model-preferences.yaml`): once filled in,
  its model may name any provider LiteLLM serves over chat completions. The skeleton still
  starts at `openai/`, a `PLACEHOLDER` left in the row still pauses setup, and the row's other
  declared values (the k3s timeout) are still checked. Such a row may also carry no `api_base`
  at all, which is how a hosted provider's default endpoint is written; an absent `api_base`
  read as drift too, found by installing on Windows with `anthropic/<id>` and a key only. The
  probe through the alias is what proves the row answers.
- **No application change was needed.** Central Command calls the proxy in chat-completions
  format whatever the row names, and LiteLLM translates. Measured on LiteLLM v1.110.2 against
  the Anthropic API with one current and one older Claude model, through the real model seam:
  tool calls work, every thinking level (`off`, `low`, `medium`, `xhigh`) is honoured on a row
  that declares `thinking_mechanism: anthropic`, including on the request after a tool result,
  and `max_tokens` is clamped to the model's own limit because `/model/info` reports
  `max_output_tokens` for a model id LiteLLM's model map knows.
- **Installed and operated on a Windows single-node testbed** with `cc-default` on
  `anthropic/claude-haiku-5-5` and the graph and embedding aliases on an OpenAI-style server:
  the llm phase and all 14 self-checks passed, cockpit chat ran two tools in one turn, a
  proposal was approved, rejected (the drafter redrafted) and dismissed, the four thinking
  levels were offered and `off` and `medium` behaved as set, and every request carried the
  128000 cap. A cap declared above the model's limit fails the turn with the provider's
  sentence naming the limit, in the cockpit and in `session.failed`.
- **The capability probe no longer calls a reasoning model non-reasoning.**
  `litellm.probe_model` asked a one-word question at low effort and read a reply with no
  `reasoning_content` as `supports_reasoning: false`. A model that decides for itself how much
  to think spends nothing on that question (measured: 0 reasoning tokens there, 190 on a harder
  prompt), so an accepted request with no visible reasoning is now inconclusive and suggests
  nothing. A reply that does show reasoning is still a yes; a refused request is still a no.
- **What the operator still declares.** A row whose model id LiteLLM's map does not know (a
  gateway's own name for a model) reports no `max_output_tokens`, and an Anthropic-style
  endpoint rejects the deployment ceiling instead of clamping to its limit. The refusal names
  the limit; declare `max_output_tokens` on the row. `thinking_mechanism: anthropic` is declared
  on the row as before.
- **Also fixed: a test that passed only where the cockpit had run.**
  `tests/test_architecture_doc.py::test_every_documented_path_exists` failed in a fresh checkout:
  `docs/ARCHITECTURE.md` named the cockpit's speech-choice file as a path, and that file is
  written at run time and ignored by git. The two mentions now name the module that writes it
  (`web/server/lib/tts-config.ts`).
- **`.env.example` said the wrong thing about the wire.** Its comment still described the
  proxy's Anthropic `/v1/messages` passthrough as the default path, which the application left
  on 2026-08-19. It now says what the code does: chat completions to the proxy for every model.
- **Not changed.** `graphiti-llm` keeps its plain `openai/` rule, `cc-embedding` has no
  Anthropic-style form (that API has no embeddings), and a chat reranker needs logprobs, which
  it does not return. The `.env` upstream shortcut still creates `openai/` rows only; an
  Anthropic-style row is entered in the LiteLLM UI.

## 2026-12-01 — v2.141.1: a fresh install can build its model client again

- **Why.** A virtualenv resolved from `pyproject.toml` on 2026-12-01 failed 40 tests with
  `TypeError: Invalid timeout: expected a number, None, a tuple or httpx2.Timeout, got
  <class 'httpx.Timeout'>`. The OpenAI SDK runs on `httpx2`, and `openai_client()` handed it an
  `httpx.Timeout` from the other library. `httpx2` up to 2.16 took the object without a word
  and stored it whole in each field of the transport's default timeout; 2.17.0 refuses it, so
  no agent run and no graph write could build a client. Found with `openai` 3.31.0 and 3.61.0
  alike; the SDK version is not the cause.
- **Who is affected.** A new install or a rebuilt virtualenv. An existing deployment keeps the
  `httpx2` it has, because the updaters install without an upgrade flag. Its timeouts were
  correct all along: the SDK sends the right one (connect 5 s, no read limit) with each
  request, and the malformed default was never used.
- **The fix.** `integrations/http.py openai_client()` builds the SDK's own `openai.Timeout`
  from `llm_timeout()`. `llm_timeout()` still returns `httpx.Timeout`, which the entity
  extractor's plain `httpx` client needs. No new dependency and no version cap.
- **Tested** on the locked set (`httpx2` 2.12.0) and on a fresh resolve (`httpx2` 2.17.0,
  `openai` 3.61.0). A new test reads the transport's default timeout back by field and fails
  on the old code under either set.
- **Not changed.** `requirements.lock`. It records `ruff` 0.16.4 where `pyproject.toml` now
  requires 0.17.6 or newer; regenerating it is a separate, deliberate act. pydantic-ai warns
  that `httpx.AsyncClient` support for OpenAI-compatible providers ends in its v3.

## 2026-12-01 — v2.141.0: a day plan in the Decisions screen names each issue by its title

- **Why.** A morning plan reached the operator as a list of bare issue keys beside the
  agent's reasons, shown as the action's raw arguments. To know what was ranked, the operator
  had to look each key up in the tracker. The screen already draws a live issue card (key,
  summary, status, due date, link), but the server collected keys only from an action's Jira
  target and its top-level `issue_key`, `from_key` and `to_key`. A plan action targets the
  stored plan and holds its keys in a list, so no card was read. The agent cannot send the
  title: a plan item carries the key and the reason only, by design.
- **The keys.** `proposals.get` now also reads `items[].issue_key` (`plan.record_day`),
  `outcomes[].issue_key` (`plan.record_review`) and `plan.issue_key` (a calendar work block),
  and the cockpit reads the same places. The live reads run eight at a time inside the one
  15-second limit, since a review may name up to fifty issues.
- **The list.** `plan.record_day` is shown as a numbered list in rank order: each issue's
  card with the agent's reason under it. `plan.record_review` is shown per issue with done or
  not done, the actual hours and the note. A list that is missing or malformed, or an entry
  with a key the shape does not name, is still shown as raw JSON. A work block's action shows
  its issue's card above the event arguments.
- **Not changed.** What the agent sends, what the Executor stores, and the argument check.

## 2026-11-29 — v2.140.0: on Google's MCP provider the mail feed lists at most every ten minutes

- **Why.** v2.139.1 named the wrong cause. Its own request count showed no thread reads at
  all: the daily allowance was spent by the search. Google's Gmail quota page says one
  `search_threads` call counts as 10 of the 5,000 requests a day the Standard Tier allows, so a
  deployment has 500 mail searches a day, and a list a minute spent them in seven hours on
  three days running. Mail then stopped until Google's reset at midnight Pacific.
- **The floor.** New setting `CC_GOOGLE_MCP_POLL_SECONDS` (default 600): on the MCP provider
  `feed.poll_once` sends no list sooner than that after the last one, whichever poller asks
  (the feed loop or the heartbeat's `feed.poll`), and returns zero counts with `not_due`. At
  the default the feed spends 1,440 of the 5,000 requests. The operator's ruling, 2026-11-29:
  Gmail only. Exchange, the REST client and n8n have no floor and keep `CC_FEED_POLL_SECONDS`.
- **Not built.** A one-request check for new mail (`list_labels` reports the inbox's message
  counts) that would let the feed search only on a change; it was not tried against Google.

## 2026-11-27 — v2.139.1: the mail poll on Google's MCP server stops re-reading long threads every minute; a rate limit names its quota

- **Why.** Google's free tier for its Gmail MCP server is a daily request count. Seven hours
  after a deployment switched to it, every poll answered 429 ("Daily Free Requests") and mail
  stopped until Google's daily reset. The error said only "provider rate limit hit".
- **Thread reads.** A thread whose search page shows fewer messages than the thread holds was
  read in full (`get_thread`) on every poll. The full list is now kept per process and reused
  until the thread gains a message or a shown message changes, so an unchanged day of mail
  costs the search alone.
- **The error.** A 429 now carries Google's quota name and limit, and how many requests this
  process has sent, by tool. The project Google names is left out.
- **Not measured.** The quota was already spent when this was found, so the requests each poll
  made were not counted against Google; the per-tool count in the next 429, if there is one,
  is the measurement. A deployment whose mail and agent reads still exceed the daily count
  needs a longer `CC_FEED_POLL_SECONDS` or a paid quota.

## 2026-11-27 — v2.139.0: an agent can propose a Gmail draft the operator sends; one blocked message never stops the mail poll (DL-238)

- **Why.** The operator ruled on 2026-11-26 that agents do not send mail on Gmail and that a
  draft the operator sends personally is the replacement, and on 2026-11-27 that mail Gmail
  blocks must never break the feed.
- **Drafts.** New capability `mail.draft` (pack `mail-draft-propose`, tool `propose_mail_draft`),
  offered only where Gmail is reached through Google's MCP server (`CC_GOOGLE_PROVIDER=mcp`).
  The agent proposes recipients, a subject and a plain-text body, optionally as a reply to a
  mail; after approval the Executor calls Google's `create_draft` and records the draft id,
  thread and link. Nothing is sent, and Google's send tools are never called. Human approval
  by default; reversible (the operator deletes the draft). No agent holds the pack until the
  operator grants it.
- **Accepted gap.** Google's tool takes no client id, so a create retried after a lost answer
  can leave two drafts.
- **Approval.** Google may ask the operator to approve `create_draft` at first use:
  `python -m central_command.google_mcp_grant --tool create_draft`. That check may leave one
  empty draft in Drafts, and says so before it runs.
- **The poll.** `feed.poll_once` used to stop at the first message it could not read, so every
  later poll stopped at the same message and nothing after it was enrolled. It now skips that
  message (one warning per message), enrols the rest, and still fails the poll when nothing got
  through and a failure was outage-shaped, or after three such failures in a row. On the MCP
  provider, a thread Google refuses to expand lists the messages the search showed.
- **Not tested against Google.** Whether Google asks about `create_draft`, what a reply with no
  `to` is addressed to, and what Google answers for a message it blocks at read.

## 2026-11-27 — v2.138.1: the Google approval command asks about the calendar read the provider really makes

- **Why.** On the first day on `CC_GOOGLE_PROVIDER=mcp` every 7-day calendar list was refused as
  needing the operator's approval, and `python -m central_command.google_mcp_grant` reported that
  Google had answered and never showed a question. Its `list_events` check asked for one event;
  Google asks by what the answer would hold, and a one-event answer needed no approval. The
  command's `get_message` check also read as `RAW`, which Google refuses for a message with an
  attachment, so it printed an error for a tool that works.
- **What.** The calendar check is now the provider's widest list (30 days, 250 events), so the
  question the provider would be refused on is put to the operator. The message check reads
  `FULL_CONTENT`. Nothing else changes: the command still never chooses and prints nothing read.

## 2026-11-26 — v2.138.0: Gmail and Google Calendar through Google's own MCP servers, as a third provider (DL-237)

- **Why.** Google's Workspace AI Tools Addendum (effective 2027-02-01) requires access that an AI
  agent drives to go through Google's MCP servers, not the REST APIs. Both existing Google paths
  (the n8n workflows and the `native` REST client) are REST.
- **What.** `CC_GOOGLE_PROVIDER=mcp` routes the mail and calendar façades to
  `integrations/google_mcp.py`, which calls `gmailmcp.googleapis.com` and
  `calendarmcp.googleapis.com` and answers the same envelopes as the REST client. `n8n` stays the
  default and `native` is unchanged; nothing switches until the operator sets the value. It uses
  the same three settings and the `google` extra. The client is a small httpx one: the `mcp`
  library that speaks Google's protocol version (2.x) does not fit the current pin.
- **Google's approvals are the operator's.** Google asks a person to approve some tools. The request
  path never answers: the call is refused and names
  `python -m central_command.google_mcp_grant`, the one-time interactive command where the operator
  answers Google. It needs a terminal, never chooses by itself, and prints no mail content.
- **What differs from the REST client.**
  - No attachment contents: Google offers no tool for them, so the read is refused and the
    attachment is known by filename and type only.
  - Mail send is refused, as on every Gmail path.
  - A message with attachments is read without its raw headers (Google refuses the raw format for
    those), so it has no one-click unsubscribe and no authentication results.
  - A listing is built from Google's thread search; under an inbox query, a thread's messages that
    are not in the inbox are left out.
  - Google's search answers with whole conversations, so a listing can hold messages the query did
    not match. Bulk dismiss therefore refuses, on this provider, a match in which a conversation
    holds more than one listed message: it cannot say which of them matched.
  - Mail Google filters from agents (a suspicious sender, suspected prompt injection) is not
    listed; the count is logged at warning level. Only a missing approval refuses the listing.
    Refusing for a filtered thread would have let any sender stop the mail poll.
  - Calendar create cannot carry our own event id, so a create retried after a lost answer can
    land twice on this path (DL-219's guarantee holds on the other two).
  - An attendee change reads the event first and sends the difference.
- **Checked against a live account, read-only, before release:** an inbox listing, four message
  reads, a seven-day calendar listing and the reachability probe. Not checked live: any write, and
  the approval command's questions for write tools.

## 2026-11-25 — v2.137.0: The sandbox reaches the internet and no private address range (DL-236)

- **What changed.** On the multi-node profile a sandbox pod's egress is now the internet only. The
  `cc-sandbox` namespace's `internet-egress` policy excludes RFC 1918, the RFC 6598 shared range
  and link-local, and allows the cluster's DNS pods on port 53. The previous `allow-all-egress`
  policy is tombstoned in `deploy/k3s/removed.txt`, because NetworkPolicies add up and a leftover
  one would re-open everything.
- **Why.** A reach test from a sandbox pod opened a connection to the cluster's Postgres. The
  sandbox holds no credential, but that store's password is a literal in a public manifest, so the
  missing credential did not protect it. The operator ruled that the sandbox exists so an agent can
  work freely without breaking things, and asked for an established posture, not our own design. A
  survey of sandbox projects found none that fits both profiles better than the existing runner;
  the network default of kubernetes-sigs/agent-sandbox was borrowed. This reverses the 2026-08-04
  ruling that a sandbox may reach the operator's internal services (DL-005, amended).
- **What an agent loses.** Reading the deployment's own services, or anything on a private address,
  from inside its sandbox. No shipped tool did that. The sandbox tools' descriptions now say so.
- **A site with a package mirror on a private address** adds an egress rule naming it; the manifest
  says where.
- **Not changed.** The single-node profile: its sandbox containers run under rootless Podman, where
  no NetworkPolicy exists. What a sandbox container can reach there was not measured in this release.
- **Not proven by the suite.** That the cluster enforces the policy, and that names still resolve.
  The runbook's sandbox reach drill now checks both (a public address must answer, Postgres must
  not); run it once after applying. A rollback restores the previous reach.

## 2026-11-25 — v2.136.0: A type checker in the gate, and the quality tools leave the `dev` extra

- **Type check.** `scripts/check` now runs mypy (`>=2.4,<3`, with pydantic's own plugin) over
  `central_command/`, non-strict. 52 of 153 modules fail today (298 errors) and are listed under
  one `ignore_errors` override in `pyproject.toml`: a ratchet, a module leaves the list when it is
  clean and none is added. Each listed module was checked to fail without its entry. Third-party
  packages without type information are named one by one. Package 1.12, last of three releases.
- **A new `check` extra holds ruff, mypy and four stub packages.** The installers put `dev` on
  every deployment, so v2.134.0 and v2.135.0, which pinned `ruff>=0.17.6` in `dev`, made a site's
  package mirror need that ruff. From this release a deployment installs no linter at all; only a
  development checkout adds `check` (`pip install -e ".[dev,runtime,exchange,google,check]"`).
  `scripts/check` uses the checkout's own `.venv` and says what to install when a tool is missing.
- **Not changed.** No code. `requirements.lock` still records ruff 0.16.4 from the last
  regeneration; regenerating it stays a deliberate act.
- **Operator action.** A mirrored site should update straight to this release rather than stop at
  v2.134.0 or v2.135.0. A checkout that pushes installs the `check` extra once.

## 2026-11-25 — v2.135.0: The one-time reformat

- **What.** `ruff format .` over the whole tree (470 Python files), in one commit that holds
  nothing else, listed in `.git-blame-ignore-revs` (`git config blame.ignoreRevsFile
  .git-blame-ignore-revs` makes `git blame` skip it). Package 1.12, second of three releases.
- **In the gate.** `scripts/check` now also runs `ruff format --check`, so the pre-push hook
  refuses an unformatted file.
- **Around it, in separate commits.** Two test files that build shell scripts line by line exempt
  the join rule in the config instead of per line (the formatter moves a trailing `noqa`); one
  test that matched a source line by its exact layout now ignores whitespace.
- **Operator action.** None. No behaviour change.

## 2026-11-25 — v2.134.0: The linter is clean and in the gate

- **Why.** System-review package 1.12, first of three releases. Ruff was a dev dependency nothing
  enforced (about 1,040 findings). The tools and practice follow what FastAPI, httpx, Pydantic and
  Pydantic AI do: ruff for lint and format, a pinned version range, one check command.
- **What is in the gate now.** `scripts/check` runs `ruff check` (ruff `>=0.17.6,<0.18`, its default
  rule set plus `E402` and `RUF006`; `docs/vendor`, `servers/`, `docs/experiments/` and Markdown are
  excluded). The pre-push hook runs it after the sensitivity scan and refuses the push when it
  fails; the scan itself is unchanged. `AGENTS.md` names it beside the pytest line.
- **Fixed as bugs, not style.**
  - Sixteen `asyncio.create_task` calls dropped the task reference, so the task could be collected
    before it finished. `central_command/background.py` (`keep()`, the asyncio docs' remedy: a set
    and a done callback) now holds each one. Start time and error behaviour are unchanged.
  - `integrations/exchange.py` matched folders with `.lstrip("root")`, which strips characters, not
    a prefix; it is `removeprefix` now. The exact-name match beside it hid the fault.
- **`raise ... from`.** API routes chain the cause (`from e`); everywhere a reader walks
  `__cause__` to tell an outage from a refusal, the raise is `from None`, which keeps the cause
  empty exactly as before.
- **Everything else is mechanical**: about 840 auto-fixes (import order, `datetime.UTC`,
  `TimeoutError`, merged conditions), each unsafe one read; seven were reverted and marked. What
  remains carries a `noqa` with its reason.
- **Not in this release.** No reformat (the next release, alone) and no type checker (the one
  after).
- **Operator action.** None. A checkout that pushes needs ruff from the dev extra.

## 2026-11-24 — v2.133.0: The cockpit's relay dials one gateway; a client cannot name another

- **Removed.** The relay's `?target=` parameter, the `WS_ALLOWED_HOSTS` list that guarded it, and
  the page-URL `?gateway=` override that fed it (all inherited). The cockpit has one API, fixed at
  install as `GATEWAY_URL`; the override was the only reason the relay accepted a client-named
  target, and that target was what made the v2.132.0 gap reachable. The operator's decision.
- **What it is now.** `web/server/lib/ws-proxy.ts` checks Origin and the session cookie and dials
  the `/ws` of `GATEWAY_URL`, whatever the client's query or path says. `connect()` in the browser
  takes no arguments; the connect frame the API receives is unchanged.
- **Kept.** The v2.132.1 guard (an upstream that answers with ordinary HTTP is never relayed) and
  its test, now pointed at the configured gateway.
- **Operator action.** None beyond applying. A `WS_ALLOWED_HOSTS` line in `web/.env` is now
  ignored and can be deleted; a bookmark carrying `?gateway=` connects to the configured API.

## 2026-11-23 — v2.132.1: The relay never hands a client an ordinary HTTP response

- **What was wrong in v2.132.0.** `http-proxy-3` copies an upstream's non-WebSocket HTTP response
  back to the client. With the inherited `?target=` parameter (any port and any path on an allowed
  host, loopback by default) a client that reached the cockpit port could read an HTTP service on
  the cockpit's own host through the relay. The hand-written relay before v2.132.0 spoke only
  WebSocket, so this was new in that release. Found by review before v2.132.0 was applied anywhere.
- **Fix.** An upstream that answers with anything but the WebSocket handshake gets the client
  socket destroyed and nothing relayed. A client-supplied target now names a host only: the path
  is always `/ws`, and its query and credentials are dropped. The client's `Authorization` header
  is no longer forwarded. A test sends a raw upgrade at a plain HTTP server through the relay and
  asserts the body never arrives; it fails without the fix.
- **Operator action.** Apply this instead of v2.132.0.

## 2026-11-23 — v2.132.0: The cockpit's `/ws` relay runs on http-proxy-3

- **Why.** The last item of the existing-libraries review. The relay was 258 hand-written lines on
  the `ws` package: a second WebSocket to the API, a buffer, a ping, close-code mapping. After
  v2.126.0 and v2.131.0 it only copied frames, which is what a proxy library does.
- **What it is now.** `web/server/lib/ws-proxy.ts` is our checks (Origin, the session cookie, the
  target) followed by one call into `http-proxy-3` (2.0.2, MIT), which joins the browser's
  connection to the API's. The checks run before any connection to the API is opened; a refused
  upgrade is now an HTTP 401, 403, 400 or 502 instead of an accepted socket closed with 1008.
- **Dropped, and why it is safe.** The pre-open buffer (the browser cannot send until the API's own
  handshake reply arrives); the relay's 30-second ping (uvicorn pings every 20 seconds through the
  pipe); the buffer caps (the message limit is uvicorn's `--ws-max-size`); close-code mapping (the
  API's codes reach the browser unchanged, and the browser reads none). The cockpit's session
  cookie is stripped before the request reaches the API. On a cockpit-server shutdown the browser
  sees an abrupt close instead of code 1001 and reconnects as before.
- **One difference to know.** If `GATEWAY_URL` pointed at another host and that host vanished
  without resetting the connection, the browser would no longer learn of it from the relay's own
  ping. Shipped configurations point at loopback.
- **Tests.** The mock-based tests are replaced by 14 tests over real sockets on loopback ports,
  including that a refused upgrade opens no connection upstream. `ws` moves to `devDependencies`.
- **Operator action.** After applying, reload open cockpit tabs and confirm chat connects. Not
  verified: the relay in front of the real API (the tests use a stand-in WebSocket server).

## 2026-11-23 — v2.131.0: The cockpit half of the existing-libraries review: the shared diff view, packaged fonts, zod validation, and the last inherited gateway client removed

- **Why.** Same ruling and review as v2.130.0; this is the cockpit half.
- **Skills release flags use the cockpit's diff view.** The banner's hand-written comparison is
  gone; it renders through the `DiffView` the chat, kanban and sessions screens already use (which
  gained optional column labels). Changed lines show as red and green rows with line numbers.
- **Fonts are npm packages.** `@fontsource/instrument-sans`, `@fontsource/space-grotesk` and
  `@fontsource/jetbrains-mono` replace the 41 hand-copied files in `web/public/fonts/`. Same
  families, weights and subsets, still bundled and served from the cockpit's own origin. **A site
  that builds the cockpit from an npm mirror needs these three packages on it.**
- **Request and response shapes are zod schemas.** The speech-model route's PUT body, the list it
  reads from the API, the release-flag list and the speech-model hook's answer. Status codes the
  Settings screen reads are unchanged; a body that is not JSON now answers 400 with different words.
- **The relay really is a relay.** `ws-proxy.ts` still intercepted four session methods for any
  client that was not the cockpit's own, and the cockpit is the only client; that code is removed.
  With it go `server/lib/gateway-rpc.ts` (its last callers were workspace and file-browser
  fallbacks that called methods the API does not serve) and the `NERVE_WORKSPACE_REMOTE` and
  `NERVE_PUBLIC_ORIGIN` settings, which nothing else read. `web/VENDORED.md` lists the removals.
- **Left as it is.** The speech-model picker exists in the API and in the cockpit server because
  each install profile serves speech from a different process; the model lists are already shared.
- **`web/package-lock.json`** gains the three packages and loses 148 entries left behind by
  packages removed in earlier releases.
- **Operator action.** After applying, reload open cockpit tabs. Not verified in a browser: the
  banner's diff and the fonts' appearance.

## 2026-11-23 — v2.130.0: Mail and calendar packages follow the provider choice; the database UI logs in as a read-only role; mail text is tool-return metadata; four fixes

- **Why.** The operator ruled on 2026-11-22 that an existing library or framework feature is used
  wherever appropriate, and had this session's work reviewed against that rule. This release is the
  Python and deploy half of what the review found, with the bugs it turned up on the way (DL-235).
- **Provider packages are extras.** `exchangelib` is the `exchange` extra; Google's libraries
  (now with `httplib2` and `google-auth-httplib2` declared, since the client imports them) are the
  `google` extra. Both installers read the root `.env` through one function
  (`deploy/env-lib.sh:cc_python_extras`) and install the extra only where the provider is selected:
  Exchange when its URL, username and password are set, Google when `CC_GOOGLE_PROVIDER=native`.
  The API refuses to start, naming the extra, when the selected provider's packages are missing.
  An existing install keeps what it has (nothing is uninstalled). The developer install is now
  `pip install -e ".[dev,runtime,exchange,google]"`; without the extras the four provider test
  files skip. `requests` stays a core dependency.
- **The database UI is read-only at the server.** pgweb's `--readonly` flag is a keyword list that
  lets `ALTER`, `REVOKE`, `DO`, `CALL` and `SET` through. pgweb now logs in as `cc_pgweb`, a role
  whose only privilege is `pg_read_all_data`, on both profiles; `schema.sql` creates it. The role
  can still create temporary tables and large objects.
- **Mail text is metadata, not a marker.** `mail_read` and `mail_search` return Pydantic AI's
  `ToolReturn` with the mail's words in its metadata, and the quote check reads that. This fixes a
  search snippet containing " — " being cut before it was compared. Sessions stored before this
  release are read by the old marker rules. The agent no longer sees the `----- mail text -----`
  line, and context-size estimates leave the metadata out because the model never receives it.
- **Fixes.** An MCP server id with a trailing newline passed validation (one exported check in
  `contract/` replaces three copies of the pattern). A malformed MCP URL raised instead of being
  handed back to the agent as a problem. A proxy registration answered without a server id was
  recorded anyway, so a later unregister retired the row and left the server on the proxy; it now
  fails. The native Google client decoded any charset label Python knows, including `utf-7`; it now
  accepts the WHATWG labels and reads anything else as UTF-8, as the n8n path does.
- **Smaller.** Two request bodies are validated by Pydantic models instead of by hand (status codes
  unchanged, wording differs); the decision-index script takes its flag through `argparse`, so an
  unknown argument is an error; the image-name derivation in the single-node scripts has one copy.
- **Not done.** The skill frontmatter parser stays hand-written: PyYAML rejects two fixtures whose
  values contain `: `.
- **Operator action.** None at apply. Not verified: a fresh install without the extras.

## 2026-11-22 — v2.129.0: A native Google mail and calendar client on Google's own libraries, selectable in place of n8n; the default is unchanged

- **Why.** n8n, its database and four workflows serve one path: Gmail and Calendar for a Google
  account. The operator ruled in the 2026-11-21 system review to replace it with a direct client
  behind the same façade functions, and on 2026-11-22 that the client use Google's own libraries
  rather than a hand-written request layer (DL-234 amends DL-158). This release adds the client as an
  option. The cutover and the removal of n8n are later steps.
- **Nothing changes until it is selected.** `CC_GOOGLE_PROVIDER` is `n8n` by default; with the
  default, the new module is never imported. `native` selects the new client; any other value refuses
  to start. Exchange, where configured, still wins.
- **The client.** `integrations/google.py` on `google-api-python-client` (Gmail and Calendar calls
  built from the library's bundled discovery documents, so nothing is fetched at run time; one HTTP
  object per call, run in a worker thread like the Exchange client) and `google-auth` (token refresh).
  It serves the nine operations the n8n workflows serve: mail list, message, attachment and
  report-spam; calendar list, get, create, update and delete. A parity test drives every façade
  operation through both paths and asserts the caller sees the same result and Google receives the
  same request.
- **Quirks of the n8n path are kept on purpose**, so the cutover changes one thing at a time: an
  unknown Gmail message is a 503, every calendar failure is a 500, the mail list stops at five pages
  of 500, the calendar list at 250 events. Fixing them is a separate decision.
- **Outage and retry.** Errors from the native path carry a new dependency name, `google`, with its
  own probe; work parks and retries on it as it does on n8n today.
- **The consent command.** `python -m central_command.google_consent --port <port>` runs Google's
  installed-application flow (`google-auth-oauthlib`, loopback redirect, PKCE) and writes
  `CC_GOOGLE_REFRESH_TOKEN` into the env file. It prints no token, secret or code. `--help` has the
  steps for a server reached over ssh. Scopes: `gmail.modify` and `calendar.events`.
- **Read before the cutover.** An OAuth client left in Google's "Testing" status issues refresh
  tokens that expire after seven days, which would stop mail and calendar; the client must be
  published or of a kind Google exempts. A password change or revocation also ends the token.
- **Dependencies.** `google-api-python-client`, `google-auth-oauthlib` and `google-auth` (already
  installed, now declared) are core dependencies; `requirements.lock` is regenerated and gains eight
  pure-Python pins. They add about 115 MB, almost all of it the client's bundled discovery
  documents. A site that installs from a package mirror needs them there, whether or not it uses
  Google.
- **Not exercised.** No real Google account was contacted: the Google side is stubbed at the
  library's HTTP layer and the consent flow ran against a local stub. The self-check's Google branch
  has no test. The first real run is the cutover.

## 2026-11-22 — v2.128.0: An MCP server that already runs can be registered by its URL, through the gate, on both install profiles

- **Why.** Only a server built and deployed by the pipeline could be registered and used, and that
  pipeline works on the multi-node profile alone. The operator ruled in the 2026-11-21 system review:
  every MCP server, packaged or custom, runs as its own container and is registered on the LiteLLM
  proxy by URL; the `mcp-manager` agent stays as the MCP expert (DL-233). This release is the first
  part: registration by URL. The old build and deploy steps are unchanged until a one-click deploy
  replaces them, so no ability is lost in between.
- **Two capabilities, both gated by default.** `mcp.server_register` takes `server_id`,
  `display_name`, `description`, `url` and `transport` (`http` for streamable HTTP, or `sse`);
  `mcp.server_unregister` takes `server_id`. The Executor registers the server on the proxy, records
  it (`mcp_server.source = 'url'`, five additive columns), discovers its tools and adds it to the
  shared key, through the same code the pipeline's registration uses. From there it is listed,
  granted, gated and called exactly like a pipeline-built server; its tools start at
  `human approval`.
- **Checks.** Shape in `ARG_SPECS`: the id is a slug that does not start with `cc-`, the URL is http
  or https with a host and no credentials in it. At execution: the id is free in our table (retired
  ids included: an id names one server for good) and on the proxy. `mcp.sync_source` and
  `mcp.server_remove` refuse a server registered by URL, and unregister refuses a pipeline server.
- **Unauthenticated servers only.** A secret never rides a proposal, and the proxy's management API
  documents no way to name a provisioned secret, so a server that needs an auth header cannot be
  registered this way yet.
- **Agents can read what is registered.** A new read tool, `mcp_list_servers`, in the `mcp-propose`
  pack: id, status, how the server was registered, URL, tools and their default gates.
- **Cockpit.** A registration proposal shows the URL in full with the transport, name and id; the MCP
  tools view marks a server registered by URL and shows its URL.
- **The `mcp-manager` charter is rewritten** for the role. An installed database keeps its saved
  charter (nothing overwrites one); the new tools and their guidance reach an installed agent
  through the pack on its next run. The built-in text is `runtime/mcp_manager_profile.py`.
- **Bundled skill docs changed** (`skills/mcp/`), so this is the first update to use v2.127.0's
  comparison: an unedited library follows the release.
- **Not exercised.** The whole path ran end to end (agent run, gateway, Executor, a real throwaway MCP
  server, a tool call through the gate and one ungated) against a stub proxy that recorded each
  request; the requests were compared with the vendored LiteLLM docs. A real LiteLLM v1.110.2 proxy
  was not called, so its acceptance of the request (transport `sse` in particular) is unproven until
  the first real registration.

## 2026-11-22 — v2.127.0: Bundled skill docs are compared after an update, not reviewed before it; nothing about them blocks an update

- **Why.** Since v2.77.0 (DL-198) an update that changed bundled skill docs was reviewed before it ran:
  the installed, target and library text of each doc were read with `git show` on two refs and merged
  with `git merge-file`, a review was stored per target, and the update was refused at three points
  until every doc changed on both sides had a verdict. In five weeks no library doc ever differed from
  its bundled text, and the git reads tied the app to being a git checkout. The operator ruled in the
  2026-11-21 system review: simplify, and keep "an edit is never overwritten" (DL-232 amends DL-198).
- **The rule now.** After the update, each bundled doc on disk is compared with the stored base and the
  library. A doc nobody edited follows the release. An edited doc the release did not change is left
  alone. An edited doc the release also changed keeps the library's text, records the new base so it
  is not flagged twice, and is flagged for the operator.
- **Where the operator decides.** The Skills page shows a banner when something is flagged; each card
  shows the library's text beside the release's, with Take the release text (or Retire / Reactivate),
  Keep mine, and Edit. New routes `GET /api/skills/release-flags` and
  `POST /api/skills/release-flags/{skill_id}/{doc_key}/resolve`; a new additive table
  `skill_doc_flag`.
- **What went.** The pre-update gate in the cockpit proxy, the API and both updaters; the stage step;
  every git read in this feature; the review section of the Update dialog; the `update-review` routes
  and RPCs. `skill_doc_review` stays in the schema, unused (the schema is additive only, and the
  v2.126.0 updater still touches it during the update into this release).
- **Updating from an older release.** The update into this release is driven by the installed
  release's updater, which still calls `review`, `check` and `apply` on the refresh module. Those
  three command lines are kept for one release: `review` and `check` report nothing to review, and
  `apply` runs the new comparison. This release changes nothing under `skills/`, so the old gate has
  nothing to ask and nothing is flagged. `min_upgrade_from` is unchanged.
- **On apply.** The update journal gains one line, `bundled skills for <release>: follow=… retire=…
  keep=… flag=… failed=… unchanged=…`. A failed comparison is a warning that names the command to
  re-run; it does not fail the update.
- **Not checked.** `shellcheck` is not installed on the build host; both updaters pass `bash -n` and
  the tests that read them.

## 2026-11-22 — v2.126.0: The cockpit's device pairing handshake is removed; the `/ws` relay forwards frames unchanged

- **Why.** The cockpit server still carried the device identity and pairing handshake of the project
  it was forked from: an Ed25519 key in `~/.nerve/device-identity.json`, a signed `device` block added
  to the connect frame, a wait for the challenge nonce, and a retry without identity on a pairing
  rejection. The API's `/ws` reads no connect parameter (it answers `connect` with its protocol and
  version and checks no device, signature, token or scope), so all of it was inert. The operator ruled
  it cut in the 2026-11-21 system review, with the relay kept.
- **What went.** `web/server/lib/device-identity.ts` and `trust-utils.ts` with their tests; in
  `ws-proxy.ts` the held connect frame, the challenge deadline, the retry and the injection of
  `GATEWAY_TOKEN` into the connect frame; the `device` block `gateway-rpc.ts` sent; the
  `operator.pairing` scope the browser asked for. About 1,350 lines removed, no dependency changed.
- **What stays.** The relay: origin and session-cookie checks, the target allowlist, buffering of
  client frames until the API socket opens, the keepalive and the connection logs. The API still
  sends `connect.challenge`, which the browser waits for before it connects. `GATEWAY_TOKEN` is still
  read by the gateway RPC client and as the login password fallback; leave it in the env.
- **On apply.** Reload open cockpit tabs. The key file `~/.nerve/device-identity.json` is no longer
  read or written and may be deleted. The start-up line `[device-identity] Loaded existing identity`
  and the "Challenge nonce timeout" lines stop appearing.
- **Checked.** Cockpit type-check, build and tests; a connect and a `sessions.list` round trip through
  the built cockpit server against an API on the dev database.

## 2026-11-22 — v2.125.0: The quote check accepts real passages and looks in the right places; the dismissal auditor knows the date and tests the drafter's reason

- **Why.** A read-only analysis of the record on 2026-11-22 looked at two review aids. Most checked
  mail quotes were flagged "unverified", and the operator approved most flagged proposals anyway: of
  118 false flags none was a formatting artefact, 33 were real passages joined together, 3 were real
  quotes from mail the agent had opened with a tool, and 70 were paraphrase, which the evidence
  field's own description invited. Of 31 flagged operator quotes, 17 were the operator's real words
  from earlier in the same session. A sample of the dismissal auditor's concurrences found it reading
  an old mail's own date as today, and concurring on facts the mail did not contain. The operator
  ruled: fix both (DL-230 amending DL-016, DL-231 amending DL-002).
- **A quote may be passages joined.** A mail or operator quote is supported if it is one contiguous
  passage, as before, or a sequence of passages of at least four words each that appear in the source
  in order, joined by an ellipsis or run together. Framing words, paraphrase, reordering and shorter
  fragments are still flagged.
- **The check looks where the words can be.** A mail quote is also checked against every mail the run
  opened with `mail_read` or found with `mail_search`, proven from the tool returns in the run's own
  record, never from what the agent says it read. An operator quote is checked against all the
  operator's words in the session, and its evidence points at the event it matched. A proposal parked
  after the operator answers a question is now checked; it was not before.
- **Tool-built descriptions are not quotes.** The "from X: subject" evidence that the mail report,
  move, unsubscribe and send tools build is no longer judged as a quote.
- **Agents are told what a quote is.** The evidence field and the built-in charters say: one passage
  copied exactly, omissions marked with an ellipsis, one entry per passage, no summary. An
  operator-saved charter is not changed by a release. The sentence to add to a saved triage charter's
  evidence step: "When you cite an email, set claim to ONE passage copied exactly from the email, word
  for word: contiguous, or with omitted words marked by an ellipsis (...). Use one evidence entry per
  passage you rely on; never a summary, a paraphrase or words of your own."
- **The auditor gets the date.** Its input carries today's date and the mail's age, from the same
  function mail triage uses.
- **The auditor tests the reason instead of trusting it.** The triage agent's stated reason is
  presented to it as a claim. A concurrence must rest on what the mail shows; a dismissal that depends
  on a fact the mail does not contain (already closed, tracked, paid, decided) is challenged, and the
  challenge says which fact could not be verified. Expect more old backlog mail to reach the operator.
- **Not changed.** Flags already recorded on decided proposals are never rewritten.

## 2026-11-22 — v2.124.0: Every rule states its reason; the decision-log index is generated; prose guards and unread records go

- **Why.** The process layer (the instructions, rules, records and guard tests that govern how
  sessions work on this repository) was reviewed with the rest of the system. The operator ruled on
  2026-11-21 and 2026-11-22. No application code changes in this release.
- **How a rule is held.** `AGENTS.md` said to trust each rule "even where the story is gone". It now
  says: every rule states its reason; a session never drops, weakens or works around a rule on its
  own; a rule whose reason is missing or no longer holds is raised with the operator, who decides. The
  eight rule files lose their repeated preamble.
- **Five rules get their reasons.** DL-005 (the sandbox is containment), DL-023 (`system_prompt=` is
  load-bearing), DL-025 (sessions are never destroyed), DL-097 (a fresh database reproduces the
  roster) and DL-098 (the schema is applied on a fresh database and by the updater, never at start)
  had circular or missing sources. Each now cites the code, test or record that carries its reason;
  two origin stories that no record holds are marked unrecorded.
- **The decision-log index is generated.** `scripts/gen_decision_index.py` writes the table in
  `docs/decisions/README.md` from the area files and has a `--check` mode the suite runs. Three index
  rows had drifted from their entries and are corrected by it.
- **The log's test checks structure, not wording.** `tests/test_decision_log.py` no longer compares
  each entry's quoted rule text word for word with the instruction files, which made rewording any
  rule break about 1,370 test cases. It checks that ids are unique and ascend, fields and statuses are
  valid, a superseded entry names a successor that exists, every cited test and file exists, and the
  index is current.
- **Prose guards removed.** `tests/test_small_fixes_ledger.py` (docstring bookkeeping for a closed
  epic) is deleted; two tests that required an exact sentence in a document now require its substance.
- **Archived.** `docs/DESIGN.md` (the frozen founding design) and five superseded design records move
  to `docs/archive/`. Fifteen decision-log entries that were enforced by discipline only and cited
  nowhere move to `docs/archive/decisions-archived.md` under a new `archived` status, each leaving a
  one-line stub so ids stay findable. `docs/ROADMAP.md` stays where it is: it is a live document.
- **The suite.** About 1,400 fewer test cases, all from the removed word-for-word comparison and the
  deleted ledger test.

## 2026-11-22 — v2.123.0: pgweb runs read-only on the k3s profile too

- **Why.** pgweb has no login. The tailnet and the loopback bind decide who can reach it, but neither
  stops a page open in the operator's own browser from sending it a request, and pgweb cannot tell
  that request from a click. v2.122.0 made the single-node service read-only; the operator ruled the
  same for k3s on 2026-11-22.
- **What changes.** `deploy/k3s/85-pgweb.yaml` runs pgweb with `--readonly --lock-session --no-ssh`:
  every query is forced read-only and write keywords are refused, the session cannot be pointed at
  another database, and SSH tunnelling is off. The updater applies the manifest and the pod restarts.
- **What this gives up.** Changing a row from the browser. Writes go through `psql`.

## 2026-11-22 — v2.122.0: Rename a conversation; "Central Command" in the UI; fonts served locally; speech model pickers; pgweb read-only on single-node

- **Rename a conversation.** The sessions panel's rename control now works on conversation rows. The
  name is stored in a new column, `session.operator_title`, and is the only thing a rename writes: the
  transcript, the proposals and the waiting clocks are untouched. An agent's root row cannot be
  renamed (its name is the roster's), nor a task run. Each rename is recorded as a `session.renamed`
  event (DL-229). The updater adds the column at this release.
- **The product name.** The page title, the top-bar wordmark and the login page say "Central Command".
  Internal names (`NERVE_*` settings, stored preference keys, the package name) are unchanged, so
  saved preferences keep working.
- **Fonts.** The three UI fonts (Instrument Sans, Space Grotesk, JetBrains Mono) are served by the
  cockpit itself, with their Open Font License files, in place of a fetch from Google at startup that
  a network with no egress could not make. The Content-Security-Policy no longer names Google's font
  hosts. A built cockpit makes no request to any outside host on load.
- **Sandbox writes show in chat.** A `sandbox_write_file` tool call renders as a new-file block with
  its path and content. A file whose content holds a code fence no longer makes the block vanish.
- **Speech model pickers.** Settings > Audio has a read-aloud model and a dictation model dropdown,
  listing the models LiteLLM has in the `audio_speech` and `audio_transcription` modes
  (`GET`/`PUT /api/speech/models`, on both profiles). The defaults are the `cc-tts` and `cc-stt`
  aliases, so an install with nothing chosen behaves as before. A model not in the list cannot be
  chosen; if the list cannot be read the current model is shown with a note.
- **pgweb on the single-node profile runs read-only.** v2.121.0 added it there with no login and the
  application's full database account. A loopback bind does not stop a page open in the operator's
  browser from sending it a query, so it now runs with `--readonly --lock-session --no-ssh`: a window
  into the database that cannot change it. The k3s manifest is unchanged in this release.

## 2026-11-22 — v2.121.0: pgweb on the single-node profile; six imported libraries are declared

- **pgweb everywhere.** The k3s profile has shipped pgweb, a web view of the application's database
  linked from the Systems page, and the single-node profile did not, for no recorded reason. The
  operator ruled in the system review of 2026-11-21 that it is available on every deployment
  (DL-228; no profile ships less than another, DL-179). The single-node profile gains it as an
  optional service, on by default: `CC_ENABLE_PGWEB` (default 1) and `CC_PGWEB_PORT` (default 8092,
  loopback only), the same image and behaviour as the k3s manifest, the database address passed in the
  environment, never on a command line. The `app` phase writes `CC_DB_UI_URL` so the Systems page
  links to it.
- **A mirror that does not carry the image.** The install or update stops before anything changes and
  the message names the image and the way out: mirror `sosedoff/pgweb` 0.17.0, or set
  `CC_ENABLE_PGWEB=0`. Every optional image's failure message now names its switch the same way.
- **At a single-node update.** With no `CC_ENABLE_PGWEB` in an older `.env` the default applies: the
  update fetches the image and starts the service. Set `CC_ENABLE_PGWEB=0` before `./update.sh apply`
  to leave it out.
- **Declared dependencies.** `openai`, `starlette`, `python-multipart`, `lxml`, `requests` and
  `beautifulsoup4` were imported by the application but arrived only as other packages' dependencies;
  `python-multipart`, which two upload routes need, came only through `mcp`. Each is declared as a
  range whose floor is at or below the tested version. The resolved set is unchanged.
- **Systems page.** The pgweb health dot follows the configured port on the single-node profile.

## 2026-11-21 — v2.120.0: The limit on concurrent model turns uses the framework's limiter

- **Why.** The application kept its own registry of semaphores to limit how many model requests run at
  once per backend pool (`CC_MODEL_CONCURRENCY`, DL-070). Pydantic AI ships a limiter that does the
  same job at the pinned version. The operator ruled in the system review of 2026-11-21 to use it, and
  to prefer a framework feature over custom code wherever it does the same job (DL-227).
- **What changed.** `_live_model` wraps the model in the framework's `ConcurrencyLimitedModel`, with
  one shared limiter per pool, inside the existing context-window wrapper. The bespoke semaphore
  registry and `model_turn_slot` are gone. The spec parser, the setting and what it means are
  unchanged: no spec means no gate, and aliases named in one pool share one limit.
- **Checked equal before the change.** One slot per model request, held until a stream closes and not
  across tool execution; waiting is first-in first-out with no timeout and no rejection when busy; a
  cancelled waiter or holder releases cleanly. The tests cover each of these, and six of the eleven
  fail when the wrapper is disabled.
- **Two differences, neither reachable today.** A request made inside another request on the same
  pool now raises instead of waiting on itself forever. The setting is read when a model is built
  (once per run) instead of at every request.

## 2026-11-21 — v2.119.0: The k3s model policy layer is cut; a model's values live on its row in the proxy

- **Why.** The k3s profile declared specific models, with their timeouts, costs and capability flags,
  in `deploy/shared/litellm/model-preferences.yaml`, and `policy.py` pushed those values to the proxy
  at every update and failed verification on drift. The single-node profile never had it, so it was a
  second, k3s-only way to do what the LiteLLM manager's register, probe, declare flow does at every
  site; its check still demanded fields for an adaptive router deleted on 2026-07-27. The operator
  ruled the cut in the system review of 2026-11-21 (DL-226, superseding DL-164). A drift check run
  against a live proxy during the review reported none, so the database already held every declared
  value.
- **Removed.** `policy.py` and its calls in k3s `setup.sh` (with the proxy restart that existed only
  for it), `cc-update.sh` and `verify.sh`; the fourth step of `checks.sh`; the `models:`, `aliases:`
  and `fallbacks:` sections of `model-preferences.yaml`.
- **What `model-preferences.yaml` is now.** The k3s profile's role-alias declaration for
  `register-models.py`, the twin of `deploy/single/models.json`: `cc-default`, `graphiti-llm`,
  `cc-embedding`, `cc-tts`, `cc-stt` and the optional `cc-rerank`, each with the registration fields
  and timeout it had. A k3s install no longer requires any specific model's row.
- **Where a model's timeout, cost and capabilities are set.** On the model's row in the proxy:
  measured with `litellm_probe_model` and proposed with `litellm.update_model`, or entered in the
  LiteLLM UI. The manager's charter and the bundled skill docs say so; the charter's stale proxy
  version line now points at the recorded pin, and its sentence on router settings matches DL-223.
- **What this gives up.** The fleet as a reviewable diff; self-repair of declared values at each k3s
  update; and a from-scratch k3s rebuild no longer re-creating per-model values (restore the proxy
  database from backup, or enter them again).
- **At the update.** The installed updater still tries to run `policy.py --apply` after the health
  check; the file is gone, so it prints a warning and the update succeeds. Existing rows are not
  touched.

## 2026-11-21 — v2.118.0: Redis is removed; the proxy caches in its own memory

- **Why.** Redis existed for one job, the LiteLLM proxy's response cache. Measured over 30 days, 1,302
  of 187,692 requests were cache hits, and 1,298 of those were one alias answering what is very
  probably the health probe's identical one-token request. The proxy runs as one process in both
  profiles, and LiteLLM has a built-in in-memory cache that needs no service. The operator ruled the
  cut in the system review of 2026-11-21 (DL-225).
- **What changes.** Both profiles' proxy config sets `cache_params: {type: local}`; the call-type list
  and its warning about never caching embeddings are unchanged, and so is the `no-cache` rider the
  application sends. The cache holds 200 entries for 600 seconds, per process, and is empty after a
  proxy restart. Rehearsed on a scratch proxy at the pinned version before the change: a repeated
  request is served from the cache and logged as a hit, `no-cache` bypasses it, and `/cache/ping`
  answers 200.
- **Removed.** k3s: the `cc-litellm-redis` Deployment, its Service and its volume claim (tombstoned, so
  the updater deletes them) and the proxy's `REDIS_HOST`/`REDIS_PORT`. Single-node: the Compose
  service, its volume and image row, and its fetch step; the `llm` phase removes the container and
  volume an older install left behind, by name. A mirror no longer has to carry the Redis image.
- **What this gives up.** Cached answers do not survive a proxy restart, and would not be shared
  between workers or replicas. If the proxy ever runs more than one, Redis is the documented choice
  again.
- **Left behind on an existing install, harmless.** The Redis image in local storage (kept for a
  rollback) and, on single-node, the `CC_IMG_REDIS` line in `.env`. Remove them by hand when a
  rollback no longer matters.

## 2026-11-21 — v2.117.0: The last inert inherited cockpit features are removed; agent names come from the roster

- **Why.** The third removal release under DL-224, covering inherited features with no server-side
  product behind them. The operator ruled on each in the system review of 2026-11-21.
- **The Log and Events dropdowns** in the top bar, their two Appearance toggles and palette entries,
  and `/api/agentlog` with the `agent-log.json` file it wrote. The Activity screen shows both.
- **The connect dialog** and `/api/connect-defaults`. The connection is fixed at install, and nothing
  could open the dialog any more. Settings > Connection keeps its status, Reconnect and the restart
  card.
- **The slash-command autocomplete** in the chat input. Its list had been empty since no command was
  ever wired to anything here. The command palette, input history and Tab-completion stay.
- **The `<relevant-memories>` block** in chat. Nothing in the application emits it; an agent's
  lookups already show as tool calls.
- **Agent names.** The sessions panel no longer asks the server to read an `IDENTITY.md` file per
  agent. The name it shows was already the roster's (the `label` on the agent's row in the session
  list), with the agent id when there is none; the file lookup and the code that created a default
  file are gone.
- **Checked before release.** The built cockpit was loaded in a headless browser against a running
  API: all roster agents listed by name, no Log or Events button, no menu on "/", no console error and
  no failed request.

## 2026-11-21 — v2.116.0: Inert inherited cockpit features with server code behind them are removed

- **Why.** The second removal release under DL-224. Each feature below came with the cockpit's origin
  and did nothing in Central Command; the operator ruled on each in the system review of 2026-11-21.
  About 8,800 lines go.
- **Beads.** The `bead:ID` links, the viewer tab and `/api/beads` shelled out to a `bd` command no
  deployment has. Work is tracked in Jira and on the Task Board.
- **Codex and Claude Code usage limits.** The two blocks in the Usage panel never rendered (their rows
  never matched a LiteLLM model), and one route spawned a local CLI to ask it. Gone with their routes
  and `node-pty`. Per-model spend in the Usage panel is unchanged.
- **Schedule delivery to a channel.** The control was greyed out and its route read another product's
  configuration. A schedule's result lands where it always has: its run history, the Activity screen,
  and whatever its action creates.
- **Other speech engines.** The Replicate, Microsoft Edge and Xiaomi text-to-speech providers, the
  local Whisper engine with its model download and `@fugood/whisper.node`, and the browser form that
  wrote API keys into the cockpit's settings file. Read-aloud and voice input go through the
  deployment's speech service, as the UI already offered; the wake word, voice phrases, live preview
  and language setting are unchanged. The single-node installer no longer asks for
  `WHISPER_MODELS_BASE_URL`.
- **Session-file routes.** `GET /api/sessions/hidden`, `/media`, `/runtime` and `/:id/model` read
  another product's files and always answered empty. The model and thinking pickers use the gateway
  relay, as before.
- **The file watcher and `/api/events`.** It watched leftover folders. The file browser and editor
  stay (off by default, as before) and refresh on open or with their refresh button. Chat, sessions,
  the attention pill and the update badge never used it.
- **Checked before release.** The built cockpit was loaded in a headless browser against a running
  API: the shell, the Usage panel, the audio settings and the schedule dialog opened with no console
  error and no failed request.

## 2026-11-21 — v2.115.0: The cockpit is owned code; dead inherited code is removed

- **Why.** `web/` began as a wholesale fork of openclaw-nerve v1.5.3. About 170 of its files have been
  changed since and upstream is not tracked, so "vendored" no longer described it, and the tree still
  carried upstream code that nothing loads beside documentation for a different product. The operator
  ruled in the system review of 2026-11-21 that the cockpit is Central Command's own code: dead
  inherited code is removed, and an inherited feature stays only where he chose to keep or adapt it
  (DL-224; PRD FR-44 amended). This is the first of two removal releases; about 27,800 lines go.
- **Removed.** `web/vendor-unused/` (the quarantined upstream kanban, cron, memory and token routes);
  `web/docs/` (upstream's manual); upstream's installer and self-updater (`install.sh`,
  `scripts/setup.ts`, `bin/nerve-update.ts`, `server/lib/updater/`, the `setup` and `update` package
  scripts, `@inquirer/prompts`); upstream's `.github/`, changelog and contributing guide; server
  modules nothing imported (`usage-tracker`, `token-usage`, the kanban chat-marker parsers);
  `POST /api/gateway/restart` with `openclaw-bin.ts` (the restart card in Settings uses its own
  route); `POST /api/sessions/spawn-subagent` with `subagent-spawn.ts` (agents are started through
  tasks, consults and the new-conversation dialog).
- **Kept.** The upstream MIT notice in `web/LICENSE`. `server/lib/release-source.ts`, which the update
  badge uses. The file browser and editor, by the operator's choice.
- **Moved.** The chat-marker reference that every charter relies on is now `docs/CHAT_MARKERS.md`: the
  `[chart:{...}]` types the cockpit parses and `[goal-preview:{...}]`. The `tv` chart type loads a
  script from the internet and cannot render on a network with no egress.
- **Documents.** `web/VENDORED.md` is rewritten as the present state, with the list of inherited
  features still present and due to be removed or adapted. `AGENTS.md`, the cockpit rules file and
  `docs/ARCHITECTURE.md` describe owned code.
- **At the update.** The cockpit is rebuilt once: its build inputs changed. Four startup messages that
  said to run `npm run setup` now name the `.env` setting to change.

## 2026-11-21 — v2.114.0: The LiteLLM config-change capability is removed

- **Why.** `litellm.apply_config_change` let an approved proposal overwrite the proxy's config files in
  the application's own checkout, commit and push them, re-render the ConfigMap, restart the proxy and
  roll back on a failed check. It was built when the proxy had no write route for router settings. It
  has never been used, LiteLLM since v1.103 accepts any setting the config file does not name through
  its admin API with no restart, and the handler tied the application to running from a writable git
  checkout. The operator ruled the cut in the system review of 2026-11-21 (DL-223).
- **Removed.** The capability, its policy entry, its Executor handler and the three
  `litellm.config_*` events; the `CC_LITELLM_KUBECONFIG` setting (now a retired key: an environment
  that still sets it gets a startup warning and nothing else); the write identity in the cluster
  (`cc-litellm-operator` ServiceAccount, Role, RoleBinding and token Secret, tombstoned in
  `deploy/k3s/removed.txt`); the half of `make-litellm-kubeconfig.sh` that minted its kubeconfig. The
  LiteLLM manager's charter and the bundled skill docs no longer describe it.
- **Kept.** The two read tools, `litellm_read_config` and `litellm_read_logs`, and the read-only log
  identity they use. `deploy/shared/litellm/checks.sh` stays as a by-hand check; nothing calls it now.
- **At the update.** The capability is listed in `deploy/k3s/removed-capabilities.txt`, so the updater
  refuses the apply while a proposal of it is still undecided. A leftover
  `~/.cc-litellm-operator.kubeconfig` on an existing install is unused and can be deleted.
- **Also removed.** `scripts/graph_inspect.py` (the cockpit's graph panel and Neo4j Browser cover it);
  two spent scripts under `scripts/oneoff/` (`repair_spend_prices.py` stays: it is not spent until
  every deployment that booked the bad prices has run it); the per-file sha256 lines that
  `scripts/model_library_fetch.sh` wrote into the model-library manifest, which nothing verified.

## 2026-11-21 — v2.113.0: Installs resolve from declared version ranges, not exact pins

- **Why.** An install tied to one exact version fails when a mirror does not carry that version, and a
  site that installs through internal mirrors cannot always get it (v2.105.2 was cut for one such
  version). Every install path now asks its package manager for a version inside a declared minimum and
  maximum, using that tool's own behaviour and nothing added on top.
- **Python.** Every profile and mode runs `uv pip install -e ".[dev,runtime]"`, which resolves
  `pyproject.toml`'s ranges against the configured index; `CC_AIRGAP=1` no longer installs
  `requirements.lock`'s 175 exact pins. Each direct dependency that had only a floor has a ceiling now,
  at the next major (`fastapi>=0.111,<1`, `pydantic>=2.7,<3`, `certifi>=2026.10.19,<2027` and 26 more).
  Two stay tight on purpose: `graphiti-core==0.30.2`, because the carried patches refuse any other
  version, and `pydantic-ai>=2.66,<2.67`. A Python mirror must carry a version inside each range, and
  that one exact graphiti-core.
- **The cockpit.** Every install path runs `npm install --no-package-lock` in place of `npm ci`, so npm
  resolves `web/package.json`'s ranges and never reads or writes the lockfile. **This needs npm 11**:
  npm 10.9, the one Node 22 ships, crashes in its own resolver on this dependency tree (`Cannot read
  properties of null (reading 'edgesOut')`). Setup reports an older npm the way it reports an older Node
  (the cockpit is not built; fix: `npm install -g npm@11`, run for the system Node, not one a version
  manager supplies), and the k3s updater refuses the update before anything is stopped. The
  record that lets a later run skip the install now keys on `package.json`, the Node major and the npm
  major. `CC_COCKPIT_NPM_PREINSTALLED=1` still works for an operator who builds the tree by hand.
- **Image builds.** The crawler image's Python packages are ranges (`crawl4ai>=0.9.5,<0.10`,
  `brotli>=1.2.1,<2`, `playwright>=1.64,<1.65` to match its base image's browsers, and FastAPI, uvicorn
  and httpx as in `pyproject.toml`); the sandbox image installs `@anthropic-ai/sandbox-runtime` at
  `>=0.0.74 <0.0.79`, the versions that run on the Node 20 its Debian base packages. Container image
  tags are unchanged: the single-node profile already accepts a tag of the same series from a mirror,
  and the k3s manifests keep their tags.
- **The lock files stay, as the record of what was tested.** `requirements.lock` and
  `web/package-lock.json` are the exact sets the test suites ran against; no install reads them.
- **What this gives up.** An install takes the newest version inside each range on the day it runs, so
  what runs can differ from what was tested, and two installs on different days can differ from each
  other. Resolved today, a fresh Python install differs from the lock in most packages (FastAPI 0.165.0
  against a tested 0.162.2) and the cockpit in 26 of its 46 production dependencies (React 19.3.1
  against 19.2.4); both built and the cockpit's tests pass on that tree. An existing environment keeps
  any installed version that still satisfies its range, so a fix arrives there only through a raised
  floor.
- **One test only passed by accident.** A read-aloud test built a `Response` from the test environment's
  `Blob`, which newer jsdom (28.1.0) exposes differently; it now builds it from bytes. Read-aloud itself
  never does this.
- **Updating to this release (k3s).** The update is run by the installed release's own updater, which
  still uses `npm ci`; the lockfile matches this release, so that step works as before. Updates after
  this one use the new path.
- No schema, unit or manifest change.

## 2026-11-21 — v2.112.2: The crawler reads a page whatever its certificate says, as it did before v2.112.0

- **v2.112.0 made the crawler refuse a certificate it could not verify; that is reversed** at the
  operator's ruling. A deployment behind a TLS-inspecting proxy, or one that crawls internal sites signed
  by a private CA, presents Chromium with an unverifiable certificate on every request, and the k3s
  crawler build takes no CA at all, so a strict crawler would have read nothing there. The service now
  sets `ignore_https_errors=True` outright instead of relying on crawl4ai's default. The rest of
  v2.112.0's crawler change stands: crawl4ai 0.9.5 on the Playwright 1.64.1 base, with `brotli` 1.2.1.
  Checked in the built image: a page served with a self-signed certificate is returned in full.
- A deployment that never applied v2.112.0 sees no change in this behaviour.
- No schema, unit or manifest change.

## 2026-11-21 — v2.112.1: The vendored documentation matches the versions now pinned

- **Fifteen vendored documentation sets were refetched** for the dependencies the releases since v2.108.1
  moved, so an agent on a network with no route out reads the manual for the version it is running:
  pydantic-ai v2.66.0, fastapi 0.162.2, hono v4.13.17 and its node server v2.1.6, asyncpg v0.32.0, the
  neo4j Python driver 6.4.1, zod v4.6.7, dompurify 3.4.17, vite v7.3.7 and VictoriaLogs v1.54.0 at their
  release tags; and LiteLLM, n8n, Fluent Bit and the two Neo4j 5 manuals from their documentation
  repositories' branches, which carry no release tags (each set's `MANIFEST.yaml` names the release the
  project pins). Each set was cleared before the refetch, so files upstream removed are gone.
  `docs/vendor/MANIFEST` is regenerated; `docs/vendor` grows by about 17.6 MB.
- The LiteLLM set's note no longer says the proxy follows a rolling tag: it is pinned to v1.110.2.
- No code, schema, unit or manifest change.

## 2026-11-21 — v2.112.0: Security floors that reach every install, a crawler that checks certificates, the sandbox image on Debian 13, and the cockpit server's static-path fix

- **A security pin in the lock alone did not reach a networked deployment.** Outside an air gap, setup and
  the updaters install with `uv pip install -e ".[dev,runtime]"`, which resolves from `pyproject.toml` and
  leaves alone any installed version that still satisfies its bounds; only `CC_AIRGAP=1` installs from
  `requirements.lock`. So of v2.108.2's fixes only inscriptis, which got a floor, arrived on a k3s
  deployment updated through it: that deployment was still running certifi 2026.7.22, Pillow 12.3.0,
  pyyaml 6.0.3 and urllib3 2.7.0. `pyproject.toml` now states the fixed versions as floors: certifi
  2026.10.19 (GHSA-6q48-6c7w-9gw2), urllib3 2.8.0, pyyaml 6.0.4, Pillow 13.0.0, pypdfium2 5.15.2,
  markitdown 0.1.9, mcp 1.30 (below 2), pyjwt 2.15, authlib 1.9.1, neo4j driver 6.4.1 and asyncpg 0.32.
  The next update installs them. A networked install takes the NEWEST version above each floor, which
  is not necessarily the lock's.
- **The framework pins of v2.111.1 are lock-only** for the same reason: they move an air-gapped install,
  and a networked one keeps its FastAPI until something requires a newer one.
- **The crawler no longer accepts a certificate it cannot verify.** crawl4ai 0.9.2 launched Chromium with
  `--ignore-certificate-errors`, so a crawled page could be served by anyone able to intercept the
  connection. The crawler image moves to crawl4ai 0.9.5 on the Playwright 1.64.1 base
  (`mcr.microsoft.com/playwright/python:v1.64.1-noble`), with `brotli` pinned to 1.2.1. 0.9.5 drops the
  hard-coded flag but still ignores HTTPS errors by default, so the service sets
  `ignore_https_errors=False` itself. Built and run on arm64 against the old image: a plain page returns
  byte-identical markdown, the same request and response keys, LLM extraction still uses the provider it
  is given, and a self-signed page that the old image returned in full now fails with
  `net::ERR_CERT_AUTHORITY_INVALID`.
- **What that changes for an operator.** A fetch or crawl of a site whose certificate does not verify now
  fails, including an internal site signed by a private CA. The single-node build installs
  `CC_CA_BUNDLE` into the image's system trust (whether Chromium honours it there was not tested); the
  k3s crawler build takes no CA at all, so such sites fail there until one is wired in. The image is rebuilt by the update before anything stops; the amd64 build on a compute node
  was not run here.
- **The sandbox image moves from Debian 12 to Debian 13** (`python:3.12-slim-bookworm` →
  `python:3.12-slim-trixie`, the same Python 3.12 line). Bookworm left regular support in July and ships
  Node 18, below what the installed sandbox runtime declares; trixie ships Node 20.19, and the build's
  engine warning is gone. Run the way the runner runs a command (`bash -lc` as the unprivileged user in
  `/workspace`), every step answered the same on both images: shell, Python with a venv and pip, Node
  and npm, git, HTTP and TLS with and without the CA, writes inside the workspace, and refused writes
  outside it. An agent will notice newer tools (git 2.47, curl 8.14, OpenSSL 3.5; `/usr/bin/python3` is
  3.13, while `python` stays 3.12). Not tested here: gVisor, and the build on a compute node; run the
  sandbox drill after applying.
- **A mirrored install must now carry Debian trixie.** The sandbox build's apt sources, the `index-apt`
  check and `deploy/AIRGAP.md` name `trixie`, `trixie-updates` and `trixie-security`; a mirror holding
  only bookworm fails the check. `servers/echo-demo` still builds on bookworm.
- **The cockpit's static-file server moves to `@hono/node-server` 2.1.6**, the only line with the fix for
  the double-decoded static path (GHSA-rmxm-3fg6-px4f). No source changed: its public API is the same,
  and the cockpit's own `/ws` relay still owns the upgrade. Old and new builds were run side by side and
  answered the same for the page, hashed assets (type, cache headers, gzip, ranges), deep links, some
  thirty encoded path-traversal attempts, the authenticated API without a session, and the WebSocket
  relay open, refused and upstream-closed; a client disconnect still aborts the request, which the
  read-aloud queue relies on. Static files now also carry `Last-Modified`.
- **The unused `shadcn` code generator moves to 4.23.0**, with one `overrides` entry in `web/package.json`
  pinning `minimatch` 11.0.5 beneath it (4.23.0 alone leaves that advisory). Nothing in the repository
  runs the tool. `npm audit` now reports 2, both in the lint chain and waiting on a typescript-eslint
  release too recent for a mirror. No pinned npm version is newer than 2026-11-07; a mirror must carry
  eight packages the lockfile did not name before (`@shadcn/registry`, `@modelcontextprotocol/core` and
  `server`, `cn`, `socks`, `smart-buffer`, `@isaacs/nonrecursive-glob-match`, `type-fest`).
- No schema or unit change.

## 2026-11-21 — v2.111.1: The web framework pins move forward

- **The lock moves** fastapi 0.141.1 → 0.162.2, starlette 1.6.0 → 1.10.0, uvicorn 0.52.4 → 0.54.0, pydantic
  2.13.4 → 2.14.3 (pydantic-core 2.50.4) and pydantic-settings 2.15.0 → 2.16.2. No advisory applied to the
  old pins; the point is not to fall further behind a framework that made eleven breaking changes between
  these two versions. Each new version was published on or before 2026-11-07.
- **FastAPI's breaking changes, read against this code.** They concern form fields (omitted booleans,
  empty values, unselected files), individual `Body` parameters given a JSON `null`, parameter models'
  `extra` setting, `root_path` and `openapi_prefix`. The API takes its JSON bodies as models, declares no
  individual `Body` parameter and no boolean form field, and sets none of the removed options, so no
  route changes behaviour.
- **Left where they are:** trafilatura (2.3.1 needs an lxml newer than exchangelib 5.6.0 allows), croniter
  (7.0.0 is a major twelve days old with no fix we need), pytest (9.2.0 breaks the current pytest-xdist).
- No code, schema, unit or manifest change.

## 2026-11-21 — v2.111.0: The agent runtime moves from pydantic-ai 2.18 to 2.66

- **Why.** 2.18 was 48 releases behind, and 2.66.0 is the first release with the fix for
  GHSA-4cj4-hgwf-4hc4: a tool result holding JSON shaped like one of the library's file types was rebuilt
  as that file when a stored history was reloaded, and this runtime reloads histories that hold mail
  bodies and fetched pages. The pin is `>=2.66,<2.67`; `openai` moves to 3.31.0 with it.
- **Two things would have broken without an error, and both are fixed here.** From 2.59 the trimmed
  context window stopped reaching the model for any agent that holds a skill (the full record went out
  instead, with no clearing, clipping or summary); the window is now applied in the library's own
  `prepare_model_request` hook, and the stored record stays the raw one. From 2.60 a retry is no longer a
  `retry-prompt` part, so the route check could not find its own earlier question and would have asked
  again on every redraft until the run failed; one reader (`durable.retry_text`) now recognises the old
  stored shape and both new ones, and every reader of a transcript uses it (the route check, session
  recall, the summary renderer, the cockpit chat, notes, reflection and the test model).
- **A summary keeps a loaded skill loaded.** A summary now carries forward the skill-load exchange and the
  latest guidance and tool availability of the region it replaces, bounded to the latest per skill.
- **One system message, first, on every model.** 2.66 delivers a loaded skill's guidance as a system
  message in the middle of the conversation, and a local model's chat template may refuse that outright
  (measured on a llama.cpp model: HTTP 500, "System message must be at the beginning"). The one model
  seam now sets the library's own switches so the charter, the skill catalog and one fixed sentence are
  merged into a single leading system message, and later guidance arrives as a user turn wrapped in
  `<system>` tags. The persisted system prompt is unchanged, and a resumed session is still sent the
  charter it was started under (tested with a session written by 2.18 and one written by 2.66).
- **What an agent sees differently.** A skill's tools are offered only after `load_capability`, never on
  the first request, and `search_tools` is never offered (the `ToolSearch` capability was dead and is
  removed). A refused tool call comes back as `{"error": ...}` in the tool message, and an
  output-validator retry as a user message fenced in `<retry_feedback>`. A skill tool called before its
  skill is loaded is handed back instead of run; skill tools take a retry budget of 10 so that is not
  fatal. The prompt prefix changes once, so a local model's prompt cache starts cold after the update.
- **What the operator sees differently.** A skill load's row in the Workspace and the cockpit chat reads
  "Capability 'X' loaded" followed by that skill's guidance. The library's bookkeeping parts are no one's
  turn: they no longer appear as rows, and the discussion-stall check no longer reads one as the agent
  having spoken last.
- **A missed window is loud.** If a windowed agent's request reaches the model without the hook having
  run, the run logs an error, records `session.context_window_unapplied` and sends a clipped request,
  never the raw record.
- **Rolling back strands sessions the new version has written.** A session started, resumed or continued
  under 2.66 holds parts the 2.18 schema rejects, so it cannot be loaded or resumed after a rollback
  until 2.66 is back. Sessions untouched since before the update load under either.
- **Checked:** a session written by 2.18 (a charter, a loaded skill, two retries and a parked proposal)
  loads, renders and resumes; the requests the new version sends after a skill load, a tool retry and an
  output retry were replayed against a local llama.cpp model and accepted; two independent review passes
  of the change. **Not measured:** how the changed prompt wording affects a local model's choices over
  real work. Read the first skill load and the first long session after applying.
- No schema, unit or manifest change.

## 2026-11-21 — v2.110.0: The LiteLLM proxy moves from 1.98.0 to 1.110.2, and speech requests queue in the application

- **Why now.** 1.98.0 is twelve release lines behind and inside the affected range of GHSA-7hp6-4w63-5g45
  (an internal user escalating to proxy admin and code execution through the MCP stdio endpoint, fixed
  from 1.100.4) and GHSA-4xm2-x5g5-wc8q (`/key/info` letting a userless key read other userless keys). The
  proxy is pinned to `v1.110.2` by digest in the k3s manifest, and the single-node profile no longer
  floats `main-stable`: `deploy/single/images.txt` locks `v1.110.2` with constraint `v1.110`, so a mirror
  may substitute a newer 1.110 patch and nothing else. 1.110.0 and 1.110.1 must not be used (memory growth
  on every finished request).
- **Rehearsed on a copy of a deployment's proxy database (3.5 GB).** 82 migrations ran in about two
  seconds and two request-log indexes built in about five; the proxy answered ready 55 to 68 seconds
  after the container started. Every model row kept its parameters (`chat_template_kwargs`,
  `max_parallel_requests`, `num_retries`, timeouts), the virtual keys verified, and the stored provider
  credential stayed byte-identical and still decrypts through `integrations/litellm_credstore.py` with
  the unchanged salt key. The migrations add 35 tables and drop none.
- **The proxy now rejects where it used to wait.** At a deployment's `max_parallel_requests`, 1.98.0 held
  the next request until a slot freed; 1.110.2 answers HTTP 429 (`Deployment has all
  max_parallel_requests slots in use`, no `Retry-After`), and on the audio routes it retries that 429 for
  several seconds first whatever the deployment's `num_retries`. `cc-tts` and `cc-stt` carry that limit
  (one job at a time, the speech pod's protection), so a second read-aloud or dictation would have
  failed. The wait now lives in the process that calls the proxy: a first-in-first-out line per alias,
  with no time limit and no retry, in the cockpit server (`web/server/lib/fifo-gate.ts`, which serves
  `/api/tts` and `/api/transcribe` on the k3s profile) and in the API (`integrations/speech_gate.py`,
  which serves them on the single-node profile). A caller that disconnects while waiting leaves the line
  and nothing is sent for it. The limit stays on the aliases. A 429 that still arrives is surfaced as
  the error it is: the cockpit server and the API keep separate lines, so the API's model probe of a
  speech alias, or a setup script, can meet one while a read-aloud is running.
- **The config file now owns the keys it names.** 1.110 lets `config.yaml` win over the database copy of
  any key the file sets, and the proxy's settings API answers 400 for those keys:
  `router_settings.allowed_fails`, `cooldown_time` and `disable_cooldowns`, and every `general_settings`
  key in the file. Change them in the file. At start the proxy logs that the stored `database_url`,
  `master_key` and `cache_params` are ignored in favour of the file; that is expected.
- **Cooldown stays off, now stated outright.** `cooldown_time: 0` was measured to disable cooldown on both
  versions, and 1.110 never cools down an alias with a single deployment. `disable_cooldowns: true` is
  added as the explicit switch; the 1.98.0 image starts cleanly with it, so the file does not get in the
  way of a rollback.
- **A start-up probe on the proxy pod.** Migrations run before the port opens, so the pod gets a
  `startupProbe` (`/health/liveliness`, 21 tries 10 seconds apart, about three times the slowest start
  measured) and the liveness probe drops its flat 60-second delay.
- **Checked against a 1.110.2 proxy with a stand-in model server:** `policy.py --check` and `--apply`,
  `register-models.py` (create, update, the mode patch, the kept `chat_template_kwargs`, the capability
  probes), `checks.sh`, every call `integrations/litellm.py` makes (keys, models, fallbacks, usage, the
  MCP register/grant/list/call chain), the heartbeat probes, `cancel_on_disconnect` (the upstream request
  closed the moment the client left) and the cache still leaving embeddings out. Statuses matched 1.98.0
  on every call; the response differences are added fields the client does not read.
- **Rolling back.** On the rehearsed data the 1.98.0 image started and served on the migrated database
  and changed nothing in it, so the k3s updater's image-only rollback holds. The clean way back is the
  pre-update proxy database dump with the old image. An old image started with
  `DISABLE_SCHEMA_UPDATE=true` logs a list of SQL statements, 35 of them `DROP TABLE`: do not run them.
- **Not verified here:** the `/anthropic` pass-through with a local `claude` client (1.103 changed which
  credential it forwards), and usage totals on real traffic. `docs/vendor/litellm` still documents
  1.98.0 and is owed a refetch. The comments that cited 1.94.1 now state what was read in 1.110.2.
- No schema or unit change.

## 2026-11-21 — v2.109.0: Container images move to patched versions, and Postgres and Redis are pinned to exact tags

- **n8n 2.29.0 → 2.48.7.** 2.29 stopped receiving fixes in July; the releases since fix sandbox escapes in
  Code nodes and expressions (GHSA-m3hg-p5r9-fg9h, GHSA-9x83-43r8-5hwc, CVE-2026-86083, CVE-2026-86076,
  GHSA-9p7v-45m2-wxgj, GHSA-gx3v-3x3v-f8r5), an unauthenticated cross-project webhook execution
  (GHSA-4c7j-qff5-r9cx) and credential forwarding on cross-origin redirects (GHSA-prmc-fg87-r4gh).
  Rehearsed on a copy of a deployment's n8n database with no network egress: 141 migrations in under 15
  seconds, every workflow still active with its body unchanged, the same webhook paths registered, every
  credential decrypted with the unchanged `N8N_ENCRYPTION_KEY`, and `deploy/n8n/apply-workflows.sh`
  (import, SQL activation, restart) working as it is. Not proven without egress: a live Gmail or Calendar
  call and an OAuth token refresh; read one through the façade after applying. n8n's database moves
  forward at first start, and the updaters' rollback does not restore it: going back to 2.29.0 means
  restoring the pre-update n8n dump.
- **What changes around n8n.** The container now gets the webhook address as `N8N_WEBHOOK_URL` (n8n
  deprecated `WEBHOOK_URL` in 2.35) and no longer sets `N8N_RUNNERS_ENABLED` (n8n says to remove it); the
  secret key and the `.env` key the address comes from are unchanged. n8n 2.48 logs that Postgres 16 has
  compatibility support only; its database stays on 16. A no-token POST to the mail façade now answers 500
  where 2.29 answered an empty 200; the scripts accept any answer but 404.
- **Neo4j 5.26.2 → 5.26.33**, the same long-term-support line: about thirty patch releases, among them a
  fix for `neo4j-admin database dump --overwrite-destination` writing a dump that fails to load (the path
  `backup.sh` uses) and one for an index query returning a deleted entity. Neo4j does not support going
  back to an older patch over a store a newer one has opened, and the k3s updater takes no graph dump: run
  `deploy/k3s/backup.sh` before applying this release.
- **VictoriaLogs v1.52.0 → v1.54.0** (the log viewer now sanitises HTML and Markdown in log messages; a
  panic on duplicate stream-field names is fixed), **Fluent Bit 5.1.1 → 5.1.5**, **pgweb 0.16.2 → 0.17.0**.
- **Postgres and Redis no longer float.** `postgres:16` and `redis:7-alpine` were series tags: each node ran
  whatever it last pulled, and upstream moved `postgres:16` from a Debian bookworm base to trixie, which
  changes the C library under an existing data directory on the next pull. The three databases are now
  `postgres:16.16-trixie` and the cache is `redis:7.4.12-alpine`, in the k3s manifests, the Compose
  profiles and `deploy/single/images.txt` (constraint `16` and `7`; a mirror may substitute a tag of the
  same series and flavour, with a WARN). 16.16 carries the November security fixes. The two rows carry no
  digest, because docker-library re-pushes an exact tag whenever its base image is rebuilt.
- **Check a database created under the old bookworm base before or after applying.** Run `select datname,
  datcollversion, pg_database_collation_actual_version(oid) from pg_database;` in each Postgres. Equal
  values (2.41 on trixie) need nothing. A database still recording 2.36 will warn of a collation version
  mismatch under the new image, and its text indexes may no longer match the library's sort order: with
  the application stopped, run `REINDEX DATABASE <name>;` then `ALTER DATABASE <name> REFRESH COLLATION
  VERSION;` in each affected database.
- **Applying it (k3s).** The updater pulls each new image inside that workload's rollout wait (300 seconds
  each, with the application stopped). If a slow pull times one out, the update reports `failed` at the
  manifests phase with the services restarted on the new tree and the pod still rolling; it is not rolled
  back, and the pod finishes on its own. The single-node profile pulls every image before anything moves.
- No schema or unit change.

## 2026-11-21 — v2.108.2: Security fixes in the mail-HTML reader, the TLS trust store and the cockpit's server packages

- **Hostile mail HTML could exhaust memory or CPU in the text converter.** `inscriptis` turns a mail's HTML
  into the text an agent reads (`ingest/mailtext.py`), so anyone who can send mail reaches it. 2.7.4 had
  three denial-of-service defects (GHSA-q87h-c5m7-659j, GHSA-4wxf-43cv-cfxx, GHSA-r39g-x868-w7r7); the lock
  moves to 2.7.7 and `pyproject.toml` now requires at least that.
- **The bundled CA store trusted roots whose intermediate keys were compromised.** `certifi` 2026.7.22 is
  the trust store for web fetch, Exchange and every outbound HTTPS call (GHSA-6q48-6c7w-9gw2); the lock
  moves to 2026.10.23.
- **Other Python pins moved, all inside their existing major lines:** pillow 13.0.0, pypdfium2 5.15.2 (its
  PDFium carries CVE fixes; 5.15.1 was withdrawn upstream), pyyaml 6.0.4 (merge-key expansion on crafted
  YAML), urllib3 2.8.0, mcp 1.30.0, fastmcp-slim 3.4.11, pyjwt 2.15.1, authlib 1.9.5, joserfc 1.8.0, pyasn1
  0.6.5, dnspython 2.9.2, soupsieve 2.10, cryptography 50.0.2, neo4j driver 6.4.1 (a result/connection
  desync fixed in 6.3.1; 6.4.0 is skipped for its pool race), asyncpg 0.32.0 (two pool-release deadlocks),
  markitdown 0.1.9 with mammoth 1.13.0, python-dotenv 1.2.4. Every version except inscriptis, pyyaml and
  pypdfium2 was published at least two weeks ago, so a lagging package mirror should carry it.
- **The cockpit lockfile clears 27 of 34 `npm audit` advisories, with no change to `web/package.json`.**
  The ones a running cockpit can reach: hono 4.13.17 (static-file access, SSE and cookie injection),
  @hono/node-server 1.19.18 (static-path bypasses), ws 8.22.1 (memory disclosure, fragment exhaustion),
  dompurify 3.4.17 (sanitiser bypasses) and zod 4.6.7. Build and test tooling moved too (vite 7.3.7,
  vitest 4.1.12, rollup, postcss and their dependencies). hono's newer typing makes a route parameter
  `string | undefined`, so 22 call sites in `web/server/routes/` now read it with `?? ''` (the form
  `cc-learned.ts` already used; a matched route always has the parameter, so nothing behaves differently),
  and one test's `node:child_process` mock takes the form vitest 4.1 requires.
- **A mirrored install needs these npm versions.** `npm ci` installs exactly the lockfile's pins, and no
  pinned version here is newer than 2026-11-07; `lightweight-charts` stays at 5.2.1. A mirror that lacks
  one is the case `CC_COCKPIT_NPM_PREINSTALLED=1` exists for (v2.106.0).
- **Still reported by `npm audit`, and why:** @hono/node-server's double-decoded static path
  (GHSA-rmxm-3fg6-px4f) is fixed only in its 2.x line; the `shadcn` tool's chain needs shadcn 4; and the
  lint chain's minimatch needs a typescript-eslint release published five days ago, held back for mirrors.
- No schema, unit or manifest change.

## 2026-11-20 — v2.108.1: A run a restart closed no longer sits in the sessions panel as stopped work

- **A triage run killed by a restart stayed in the sidebar marked STOPPED, with no lever.** A restart
  closes a run it killed mid-turn STOPPED and unresumable, and the work is run again fresh; Resume
  refuses that session and a run cannot be closed by hand. The sidebar's list dropped finished one-shot
  runs only when they were DONE, FAILED or CANCELLED, so this one stayed listed and read as paused work
  nobody could act on. The list now also drops a STOPPED one-shot run whose stop marker says a restart
  closed it with no way back in (the test `_finished_for_waiters` already applies). A run the operator
  stopped stays listed, and so does a restart stop that can be resumed. The Activity browser still lists
  every session. No schema, unit or manifest change.

## 2026-11-20 — v2.108.0: The assistant checks its planned work blocks against the tracker at every planning run, removes finished ones and judges the rest

- **Blocks stayed on the calendar after their issue moved.** On a live deployment the operator moved two
  issues' due dates to the following week; their work blocks stayed on the calendar and in the plan
  ledger, and nothing put them to him. His ruling (DL-221): the assistant behaves like an assistant on a
  cadence. Every planning run (the morning plan, the check-in, the weekly plan and the evening review)
  re-checks each planned work block against the tracker.
- **The ledger keeps what the issue looked like.** `calendar_plan_event.issue_snapshot` (jsonb, additive
  and idempotent in `schema.sql`) holds the issue as the tracker reported it when the block was recorded:
  summary, status, due date, priority, estimate, assignee, labels, the planning fields, a hash of the
  description (never the text), the tracker's `updated` stamp and a marker for the comments. The Executor
  reads it before a work block's event is created (a tracker outage parks the action on Jira with nothing
  created; an issue the tracker does not have refuses the block; no tracker configured stores null) and
  refreshes it when `calendar.update_event` moves the block. It is never taken from the proposal.
- **Two lists, computed by the control plane.** `blocks_to_review` in the briefs carries `finished`
  (the issue is closed, or the tracker says it does not exist: fact) and `changed` (for the other blocks,
  each field that differs from the snapshot, and comments newer than it, quoted as data and capped).
  One batched search by key reads the issues; an issue is read in full only when the tracker's `updated`
  stamp differs from the block's snapshot. A null snapshot is a baseline to fill, never a change. An outage
  is never read as "missing": the key degrades to `available: false`, and an issue it could not answer for
  is named under `issues_not_read`.
- **Finished blocks are removed, narrowly.** The new gated `plan.remove_finished_block` (`event_id`,
  optional `calendar_id`; the assistant's `plan-propose` pack) deletes a work block's event, as
  `calendar.delete_event` does, and retires its ledger row. The Executor refuses, writing and deleting
  nothing, unless it reads at execution that the ledger has an active work block for the event, that the
  proposal which created it was drafted by the same agent, and that the issue is closed or gone in the
  tracker. It is not `calendar.release_event`, which only drops the ledger row and leaves the event on the
  calendar. The assistant proposes the removal straight away and names a replacement for the freed time;
  the replacement block is proposed once the operator agrees.
- **Every other change is the assistant's to judge.** For each `changed` entry it decides, from what it
  knows of the plan, whether the change affects the block, raises only the relevant ones, and ends its
  message with one line listing what it reviewed and judged not relevant. A move is
  `calendar.update_event`, a removal `calendar.delete_event`, each after the operator answers.
- **Shown once.** After the run that was handed `changed` entries finishes its turn, the contact advances
  those blocks' snapshots to the state it showed; a run that failed, parked, was stopped or never started
  advances nothing, so the change is shown again. A finished block stays listed until it is retired.

 A deferral moves the due date, and the comment records the move

- **The assistant's charter listed the due date and the reason as two separate records and never said
  a deferral needs both.** At its first quarterly review after v2.107.0's rule was drafted, the
  assistant deferred four issues and proposed no date change ("nothing was re-scored"). The charter's
  "WHAT TO RECORD, AND WHERE" paragraph now says a deferral, a slip or a new date is BOTH: the due
  date changes in the planning-fields proposal, and a comment on the issue records what the date was,
  what it is now and why; the comment is never a substitute for the change. When the operator moves
  an issue without naming a date, the assistant asks for it and never picks one.
- The ranking is unchanged: an issue with a later due date leaves `must_start` and still ranks in
  `standard` on its value. Left as it is on purpose, to be revisited from observed behaviour.
- Built-in charter text only; an assistant on a saved charter gets it when the operator saves a
  revision. No schema, unit or manifest change.

## 2026-11-20 — v2.107.0: Work is recorded in the tracker, lasting facts in the graph, and an issue's comments can be read

- **Decisions about work were being proposed as graph episodes.** On a live deployment the executive
  assistant proposed ten episodes in one day that were decisions about issues (one to close, six
  slipped a week, a quarter's deferrals, an issue's stakes), each beside or instead of the tracker
  change that records it; the operator rejected or dismissed all ten. Three instructions pointed
  there: session-close reflection asked for any "durable lesson" named by issue key, the assistant's
  charter said to record "what the operator DECIDED" (a priority call, a deadline, who owns what) as
  an episode, and the quarterly review's framing asked for one outright. The rule now, in all three
  (DL-222): each thing has ONE home. Work in flight (status, dates, stakes, a decision to close,
  slip, defer or re-scope) lives in the tracker and the stored plan; the graph holds what is still
  true after the work is closed, including the OUTCOME of finished work.
- **Reflection.** The distill prompt carries that rule (`reflection.LESSON_ROUTING`) and no longer
  asks for issue keys. A discussion lane closed as `concluded` distills no episode: the run that
  asked records what the conversation settled, and distilling the lane too proposed the same thing
  twice.
- **When work finishes, the assistant asks what it left.** The charter and the evening review's
  framing add a completion step: for an issue the review shows done, whether finishing it changed
  something lasting (delivered, installed, bought, sold, replaced, cancelled, with its date and the
  date the thing it replaced ended) and, only then, one episode. Most finished work leaves none.
- **An issue's comments can be read, on request.** `jira_get_comments` (`jira-read`; both flavours)
  returns one page, newest first, each comment clipped at 1,500 characters, with the total and where
  the next page starts; `jira_get_issue` gains a `comments` pointer (the count and the newest
  comment's author and time) and never the text. The page's order is checked, and a server that
  ignored `orderBy=-created` is re-read from the tail.
- **`jira-comment-propose`: a comment and no other tracker write.** `jira.add_comment` now sits in
  two packs, the same object in each. The assistant's hire template carries the new pack, so the
  reason behind a decision about an issue goes on the issue as a comment (one proposal, one action
  per issue). It is NOT seeded: an assistant already hired gets it from the operator in the cockpit
  (Agents, the assistant, grants).
- **The nightly sweep reports what it finds instead of commenting it.** A comment saying an issue is
  past due restated the due-date field. The seeded instructions now say to propose a fix the issue
  gives grounds for and report the rest. A running deployment keeps its schedule row:
  `docs/QUEUE.md` has the text to paste.
- **For an assistant that runs a saved charter:** the built-in charter changed (the "WHAT TO RECORD,
  AND WHERE", "WHEN WORK FINISHES" and "COMMENTS ARE READ ON REQUEST" paragraphs, and the two
  tracker exceptions); a saved charter keeps its text until the operator saves a revision.
- No schema, unit or manifest change.

## 2026-11-20 — v2.106.0: Setup can accept a cockpit npm tree the operator installed

- **A mirror lacking one pinned npm version left no way to finish an install.** `npm ci` installs
  exactly `web/package-lock.json`'s pins, so `CC_NPM_REGISTRY` cannot route around a version a mirror
  does not carry, and every deployment-side route was closed: an edited lockfile fails the
  pristine-tree check, a tree installed by hand was emptied by the next `npm ci` before it failed, and
  the record that lets `npm ci` be skipped was written only after `npm ci` itself had succeeded.
  `CC_COCKPIT_NPM_PREINSTALLED=1` (single-node profile; off by default, asked by `./setup.sh
  configure` among the mirrors) is the route: with it, `fetch` and `app` never run `npm ci`. They
  accept `web/node_modules` when `npm ls --all --offline` finds every dependency `web/package.json`
  declares, inside its declared range and with nothing extraneous, and record it so later runs skip
  the check until the lockfile changes. A tree that does not fit, or no tree at all, is a FAIL naming
  npm's own findings, and the tree is left exactly as it was. Install it in `web/` with `npm install
  --no-package-lock`, which leaves the lockfile as released.
- **What the key gives up, and how it says so.** An accepted tree satisfies version RANGES, not the
  lockfile's pins, so the deployment's cockpit dependencies are then the operator's choice rather than
  the release's. Acceptance is a WARN each time it is decided (once per lockfile), not a PASS. During
  `./update.sh apply` the staged acquisition cannot check the deployment's tree against the new
  release's `package.json`; it WARNs and the check runs after the merge. The intended use is short: a
  missing version is still a finding to report, fixed by a release that pins a version the mirror
  carries (v2.105.2 was one), after which the key goes back to 0. `deploy/AIRGAP.md` has the procedure.
- No schema, unit or manifest change. The k3s profile is unchanged.

## 2026-11-20 — v2.105.2: The cockpit lockfile pins a chart library version a mirror carries

- **`npm ci` failed with a 404 on a mirrored network.** `web/package-lock.json` pinned
  `lightweight-charts` to 5.1.0, a patch release an internal npm mirror may not carry, and `npm ci`
  installs exactly the pinned version: `CC_NPM_REGISTRY` changes the host a tarball is asked from, never
  the version. Setup stopped in its fetch phase (`FAIL cockpit: npm ci failed`) with no way round it on
  the deployment side, because an edited lockfile fails the pristine-tree check. The lock entry now pins
  5.2.1 (inside `package.json`'s unchanged `^5.1.0` range; same single dependency, `fancy-canvas` 2.1.0,
  so nothing else in the lockfile moves). The chart screen's imports are unchanged in 5.2.1 and the
  cockpit builds as before. No schema, unit or manifest change.
- **A ledger test asked the checkout's real model for entities.** The related-busy freeze test left
  entity extraction on, so it passed while the model server was idle and timed out behind a busy one.
  It now switches the layer off, as the other freeze tests do. No product change.

## 2026-11-20 — v2.105.1: A stop request no longer outlives the run it was pressed on

- **A stop that arrived during a run's last model call stopped the session's NEXT run.** A run parks
  STOPPED only at a boundary where a model request is about to be sent. A stop request (the operator's
  Stop, or the one the update hold sets on every running conversation and task) that arrived while the
  run was on its final model call found no such boundary: the run finished normally and the flag stayed
  set. The next run on the same session read it at its first step and parked STOPPED at once, recorded
  as stopped by the operator. Seen live: an update was started while an agent was writing a reply in a
  conversation; after the update the operator's next message in that conversation was parked unanswered.
  A run that saw the flag and finished now clears it (`repo.clear_stop_request`), and every flip of a
  session to RUNNING clears it too (`mark_session_running` and the three parked-run claims, as the
  stopped-run claim already did). A session left STOPPED this way before the fix resumes with the
  cockpit's Resume lever; nothing was lost, the message is the record's unsent tail.
- **Two staffing tests ran on the real clock.** `ea_team` imports `_today` by name, and the tests pinned
  only `ea_backlog._today`, so they passed on the day they were written and failed from the next day on.
  The fixture pins the name the module calls. No product change.

## 2026-11-19 — v2.105.0: A missed hard deadline is put to the operator as a decision, and the calendar list carries each event's id

Two changes from the first live run of the EA-planning releases.

- **An issue past a hard deadline is no longer ranked; it is a decision.** The first build treated such an
  issue as having "already taken its loss" and ranked it on value in the `standard` tier. The operator's
  ruling: a passed hard deadline means the issue must be evaluated; either it can no longer be done and
  should be closed, or it still can and needs a new due date. The ranking has a new first tier,
  `past_hard`, unranked, each row marked `needs_decision: "close_or_redate"`. The morning plan, the weekly
  plan and the quarterly review name every such issue first and ask the one question; it is never on a
  day's ranked list, never gets a calendar block, and `plan.record_day` refuses a plan that names one.
  The nightly enrichment does not offer it for scoring. A passed SOFT deadline is unchanged and stays in
  `must_start`. The built-in EA charter gains a paragraph; a hired EA's governed charter is not rewritten
  by a release, so the operator adds it by hand.
- **The Google calendar list returns each event's id.** The n8n list mapping left the id out, while the
  test doubles carried one, so on a Google deployment every event read as a commitment, the assistant's
  own work blocks were reported as not on the calendar, and it had no id with which to move or release a
  block. `deploy/n8n/workflows/lib-google-calendar.json` now returns `event_id`; a guard test runs the
  shipped node on a provider-shaped body.
- A test that compared a fresh `Settings()` with the code defaults now reads the defaults from the fields,
  so a checkout whose environment sets the working day does not fail it.

## 2026-11-19 — v2.104.0: An agent's mail search shows the mail it finds outside the queue, and a question says what was checked first

A replay of 23 triage sessions showed the agent asking the operator things the mailbox already
answered: its searches named only the sender, and a reply the operator had sent was a number in a
count line it could not read.

- **`mail_search` lists matches that are not in the queue.** A match the queue never enrolled (the
  operator's sent mail above all) used to appear only as "N never enrolled". The first eight are now
  listed from the mailbox with date, sender, recipient, subject, a snippet and the id `mail_read`
  opens; a narrower query shows the rest. Each listed match costs one mailbox call. A fetch the
  provider refuses is a line; an outage still parks the read.
- **The tool's description says to look for what happened after a mail**: the identifiers it gives,
  the subject with `after:` set to the mail's own date, and the operator's replies (`in:sent`).
- **`ask_operator` takes a required `searched` argument**: the searches the agent ran to answer the
  question itself and what each returned, or one line on why no tool could answer it. The operator
  sees it under the question ("Checked first: …") and the `agent.asked` event carries it as
  `searched`. An empty one is handed back to the agent once; the second call goes through, so a
  question can always reach the operator. The tool's retry budget is 10, as for the propose tools,
  so a call that leaves the argument out does not fail the session. This applies to every agent
  that holds the tool, the orchestrator and the executive assistant's contacts included.

No schema change. A deployment that runs a governed charter keeps its own text: the built-in triage
charter is unchanged by this release.

## 2026-11-19 — v2.103.1: A plain-text paragraph field is readable, and a planning field's name is matched without regard to case

Two defects found by reading a real tracker after the first apply of the EA-planning releases.

- **Jira Cloud's plain-text paragraph field can be read and written.** Jira reports such a field under
  the type key `longtext`; the client knew only `textarea`, so a Stakes field of that type was listed as
  unreadable and could not be written. It is written as a plain string, per Atlassian's reference ("longtext
  for plain text paragraph fields"). No live write of that type has run yet.
- **A planning field is found whatever the case of its name.** The four planning fields were matched to
  the `CC_PLAN_FIELD_*` settings exactly, so a field created as "Deadline Type" was reported missing for
  the setting `Deadline type`. An exact match still wins; otherwise the one field whose name differs only
  by case and surrounding space is used, in the ranking read, the stored plan's numbers and the gated
  write. Two fields that differ from the setting only by case, and neither exactly, are not guessed
  between: the field stays missing.
- **The runbook says what a team-managed project needs.** `docs/QUEUE.md` now names both type keys and
  says that in a team-managed Cloud project each field is added to each work type, or Jira neither lists
  it to the API nor accepts an edit of it.

## 2026-11-19 — v2.103.0: A staffing agent recommends who takes work, and the executive assistant carries its recommendation into the plan

Step 6, the last, of the EA-planning design (DL-221, FR-54, FR-55; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`). It builds the agent the 2026-08-21 staffing
record decided on (DL-176): people are `Person` entities in the graph, load is read live from the
tracker, and one agent proposes assignments through the gate.

- **A staffing agent, as a hire template.** It is hired in the cockpit and seeded nowhere, so a
  deployment with no team never has one; at most one can be active. For every recommendation it says
  what it found on three things: capability (from the graph, cited), current load (from the tracker,
  treated as a prompt for a question and never a measurement), and development value. Its charter names
  the trap of loading the strongest people. It proposes `jira.assign_issue` for the operator to approve
  and never assigns on its own word.
- **A team-load read tool.** `jira_team_load` (in `jira-read`) returns, per assignee and computed in
  code, open, in-progress and overdue issues, what is due in the next 7 and 14 days, estimate totals and
  the oldest overdue issue, with the unassigned count and a line saying what the numbers cannot show.
  The search is `CC_PLAN_TEAM_JQL`, bounded by `CC_PLAN_TEAM_LIMIT` (default 500).
- **What the operator is waiting on.** The executive assistant's brief carries `delegated`: issues the
  operator is waiting on from other people (`CC_PLAN_DELEGATED_JQL`), overdue first, with days since the
  last update. It is absent when there is nothing, so a deployment with no team sees no mention of it.
- **One planning conversation.** In the weekly plan the executive assistant consults the staffing agent
  about who should take work and carries its recommendation, with its evidence, to the operator; it
  never recommends an assignee from its own judgment. With no staffing agent on the roster it says so
  and leaves assignment to the operator.
- Hire templates can now fix the roster role line, make the hire consultable, and allow one per team.

For an operator: nothing changes on a deployment with no team. On a deployment with one, hire the
staffing agent from the cockpit; a ready-to-paste weekly load-report schedule is in `docs/QUEUE.md`, "The
staffing agent's weekly load report" (no schedule is seeded, since the agent may not exist). 107
capabilities. Proven against faked trackers and a deterministic model only: the quality of its
recommendations, the default JQL on a real tracker and the consult round trip on a real model can only
be proven at a deployment with a real team.

## 2026-11-19 — v2.102.0: The executive assistant plans the week and reviews the quarter, from blocks the control plane computes

Step 5 of the EA-planning design (DL-221, FR-54; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`).

- **The weekly contact is the weekly plan.** Its brief now carries three computed blocks. `week`: each of
  the next seven days with its free time, conflicts, and whether it is overbooked (less than
  `CC_PLAN_OVERBOOKED_FREE_MINUTES`, default 120, free inside the working window); a day that cannot be
  read is unknown, never free. `deadlines`: every issue due in the window against the work-block time
  already on the calendar for it (`covered`, `partly`, `none`, or `unestimated`). `audit`: the last seven
  days from the record. The assistant proposes the week's top priorities, names every deadline with no
  or partial time serving it and proposes blocks for those as one proposal, says whether anything serves
  each line of effort, and reads the audit back. It no longer reads the week's days itself.
- **The time audit comes from the record, not from the calendar's past.** Days with a stored plan; items
  planned, done, not done and unknown; hours estimated against hours reported; the issues that slipped
  most often; work blocks created, moved off their day and retired; unplanned outcomes. A window with no
  stored plans says so, and is never presented as a clean one.
- **A quarterly review.** A new contact kind, `quarter_ahead`, carries the audit of the last
  `CC_PLAN_QUARTER_DAYS` (default 90) and the deadlines of the next: what was finished, what kept
  slipping and whether to drop, delegate or re-scope it, what the hours say about the estimates, and the
  priorities for the coming quarter, asked of the operator. A schedule for it, `ea-quarter-review` (09:00
  on the first day of each quarter), is seeded disabled like every operator-facing schedule.
- **The charter gains the rhythm:** morning plan, mid-day replan, evening review, weekly plan, quarterly
  review, each from blocks computed for it.

For an operator: the update's schema phase adds the disabled `ea-quarter-review` schedule; enabling it is
a click in the Crons tab. The audit has nothing to report until day plans have been stored and reviewed.
The weekly and quarterly contacts read the tracker twice (once for the backlog, once for the deadlines).
Not exercised against a live model, tracker or calendar.

## 2026-11-19 — v2.101.0: Issues get their planning fields when they are filed, in the nightly sweep and in the evening review

The second half of step 4 of the EA-planning design (DL-221, FR-54; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`). A backlog with no value or estimate cannot be
ranked; this release is how the fields get filled. People state the stakes in words and the numbers are
proposed from them, and every score is a proposal the operator approves.

- **One gated capability sets an issue's planning fields.** `jira.set_planning_fields` takes any of
  stakes, value, lateness loss, deadline type, estimate hours and due date, resolves the four custom
  fields by their configured names, and writes them in one tracker call. A field the tracker does not
  have is refused by name. It is in the `jira-propose` and `plan-propose` packs, so the tracker agent and
  the executive assistant both hold it.
- **A read tool says what needs scoring.** `jira_planning_gaps` (in `jira-read`) lists the issues with
  planning inputs missing, soonest due first, with exactly what each lacks, at most
  `CC_PLAN_ENRICH_PER_RUN` (default 10) per call.
- **At creation.** `jira.create_issue` accepts `estimate_hours`, and its guidance tells a filing agent to
  carry the planning fields in the same action. A filer never invents stakes: with none in the source it
  writes a sentence that begins "Agent's reading:" for the operator to correct, or leaves the numbers out.
- **Nightly.** The seeded Jira hygiene sweep gains the enrichment checklist: read the gaps, propose the
  missing fields, one proposal a night with one action per issue.
- **In the evening review.** The executive assistant proposes values for the unscored issues tomorrow's
  plan needs, asks for the stakes where there are none, and records what the operator settles as one
  proposal. The planning fields are the one tracker change it proposes itself; everything else still goes
  to the tracker agent as a task.

For an operator: the system does NOT create the four custom fields. Creating them through Jira's API is
not clean on either product (screens and select options need separate configuration, and on Cloud an
administrator permission), so the steps are written in `docs/QUEUE.md`, "The planning fields in Jira":
the field types, a context, the create and edit screens, and time tracking turned on. The select's
options must be spelled `hard` and `soft`. A running deployment's hygiene schedule keeps its existing
instructions; the new text is in `docs/QUEUE.md`, "The nightly Jira hygiene sweep", to paste into the
schedule. 106 capabilities. Not exercised against a live model or tracker; whether an agent scores from
stakes as the operator would is still unmeasured.

## 2026-11-19 — v2.100.0: The day's plan is stored when it is approved, and the evening contact reviews the day against it

The first half of step 4 of the EA-planning design (DL-221, FR-54; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`).

- **The plan is a stored object.** The morning proposal's first action is the new gated capability
  `plan.record_day`: the date and the ranked list, each issue with its reason. On approval the Executor
  stores the plan in a new table, `day_plan`, with the planning numbers it re-reads from the tracker at
  that moment; the assistant supplies no numbers. The calendar blocks follow in the same proposal, so one
  decision stores the plan and blocks the time. A later plan for the same date supersedes the earlier one
  by timestamp.
- **The evening contact is the review.** Its brief carries `plan_review`: each planned item against what
  the tracker says now (done, not done, or could not be read, which is never treated as done), what
  became of its work blocks, and issues completed today that were not on the plan. The assistant asks why
  work slipped instead of guessing, asks how long done work took, and drafts tomorrow in words. It makes
  no calendar change in the evening.
- **Outcomes are recorded once.** The new gated capability `plan.record_review` writes what was done and
  the hours the operator reported to a new table, `day_plan_outcome`. Unplanned work is accepted and
  marked as such.
- **Estimates are corrected from the record.** The ratio of actual to estimated hours over recent
  outcomes (`CC_PLAN_PADDING_WINDOW_DAYS`, default 30; at least `CC_PLAN_PADDING_MIN_SAMPLES`, default 5;
  held between 1.0 and 3.0) pads estimates when the ranking computes an issue's latest start.
- **A placeholder can be released.** The new gated capability `calendar.release_event` retires an
  event's ledger row and changes nothing on the calendar. A work block moved to another day now carries
  its new date in the ledger.
- A new pack, `plan-propose`, carries the two `plan.*` capabilities, and the executive-assistant hire
  template gains it. 104 capabilities. The morning and mid-day briefs carry `plan`, today's stored plan
  or its absence.

For an operator: the update's schema phase creates `day_plan` and `day_plan_outcome`. A deployment that
already hired the assistant grants it `plan-propose` in the cockpit. The unplanned-completions search
relies on Jira's `resolved` date, so a workflow that sets no resolution is not found; it is left out,
with the reason, when `CC_PLAN_BACKLOG_JQL` is not of the default shape. Not exercised against a live
model, tracker or calendar.

## 2026-11-19 — v2.99.0: The executive assistant blocks time for the day's plan, and the control plane records which calendar events are its own

Step 3 of the EA-planning design (DL-221, FR-54; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`).

- **Free time is computed in code.** The calendar block in the assistant's brief now carries `free_time`:
  the free stretches of the day inside a working window (`CC_PLAN_DAY_START`, default 08:00, to
  `CC_PLAN_DAY_END`, default 18:00, in the assistant's timezone), with stretches shorter than
  `CC_PLAN_MIN_BLOCK_MINUTES` (default 30) dropped. A day whose calendar could not be read has none.
- **Three kinds of calendar event, told apart by a ledger.** A new table, `calendar_plan_event`, records
  which events are WORK BLOCKS (time for one issue) and which are STRUCTURE PLACEHOLDERS (a shape of the
  operator's week); every other event is a commitment. The Executor writes a row only after an approved
  action runs, from the event id the calendar returned. Nothing is hidden in an event's text or colour.
  `calendar.create_event` takes an optional `plan` argument for this; deleting an event the ledger knows
  retires its row.
- **A new gated capability, `calendar.adopt_event`,** records an event the operator already keeps as a
  placeholder. It changes nothing on the calendar. (101 capabilities.)
- **The morning plan blocks time.** The assistant proposes the day's work blocks as ONE proposal, one
  calendar action per block, each inside a free stretch and no longer than its issue's estimate. The
  operator corrects the plan on the proposal: approve, reject with feedback, or dismiss. Nothing is on
  the calendar until it is approved. An unscored issue gets no block.
- **The mid-day check-in is a replan,** and only when the day has slipped: a work block whose time has
  passed or which now overlaps a commitment. It proposes moving its own blocks into free time, asks
  whether passed work was done rather than assuming, and never proposes a change to a commitment unless
  the operator asked.
- **The charter gains the calendar doctrine,** including that what counts as an emergency for moving a
  protected block is the operator's rule, and that the assistant asks until one is stated.

For an operator: the update's schema phase creates the new table. The morning plan now arrives as a
proposal in the Decisions Inbox, not as a conversation. There is no capability yet to release an adopted
placeholder short of deleting the event. As before, a hired assistant's governed charter is not rewritten
by a release. Not exercised against a live model or a live calendar; an Exchange calendar has no
client-chosen event id, so a retried create there can still make a second event (the existing limit).

## 2026-11-18 — v2.98.0: The executive assistant sees the operator's backlog, ranked in code, and the morning contact proposes a plan

Step 2 of the EA-planning design (DL-221, FR-54; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`). The assistant's job is now the operator's
attention and plan. It makes no calendar change yet; that is the next step.

- **The backlog is in the brief.** Every scheduled contact now carries the operator's open Jira issues,
  read with `CC_PLAN_BACKLOG_JQL` (default: assigned to the configured account and not done) and ranked by
  the control plane, never by the model. Each issue is in one tier: `must_start` (its latest start has
  arrived; ordered by lateness loss per estimated hour), `standard` (ordered by value per estimated
  hour), or `unscored` (no value or no estimate; listed with what it is missing and never guessed into
  the order). An issue past a hard deadline has already taken its loss and ranks on its value.
- **Four planning fields, read by name.** Stakes (text), Value and Lateness loss (numbers) and Deadline
  type (hard or soft) are Jira custom fields whose NAMES are settings (`CC_PLAN_FIELD_STAKES`,
  `CC_PLAN_FIELD_VALUE`, `CC_PLAN_FIELD_LATENESS`, `CC_PLAN_FIELD_DEADLINE_TYPE`), so a deployment can point
  them at fields it already has. The estimate is Jira's own original estimate, now read as
  `estimate_hours`. `CC_PLAN_VALUE_UNIT` labels the numbers as `points` or `currency`. A field the tracker
  does not have at all is reported in the brief as a setup gap.
- **The morning contact is the plan.** The assistant proposes a ranked short list of three to five items
  with the reason for each, shows stakes, value, lateness loss, due date and estimate together on every
  line, says what could not be ranked, and asks the operator to correct the plan instead of supplying one.
- **The charter says so.** The built-in charter's opening and its "digest first" paragraph are replaced
  by the planning doctrine: arrive with a proposal, explain the computed ranking, argue for a different
  order only with a reason, never invent a number.
- **Lines of effort are in the brief**, each with its cadence and last check-in.
- The executive-assistant hire template gains the `jira-read` pack.

For an operator: until the four planning fields exist in Jira and issues carry values and estimates,
every issue ranks as `unscored`. A deployment that already hired the assistant grants it `jira-read` in
the cockpit (the schema does not seed grants for it); the backlog block in the brief does not depend on
that grant. The governed charter of a hired assistant is not rewritten by a release; the new text
reaches it when the operator saves or approves a charter revision. Other settings:
`CC_PLAN_HOURS_PER_DAY` (default 6), `CC_PLAN_BACKLOG_LIMIT` (200), `CC_PLAN_BRIEF_ITEMS` (25).

## 2026-11-18 — v2.97.0: The executive assistant stops re-asking answered questions, and is no longer told to ration its contact

The first of six steps that turn the executive assistant from a reporter on the team's record into a
planner of the operator's work (DL-221; design record
`docs/superpowers/specs/2026-11-18-ea-planning-design.md`). Nothing about planning is built yet; this
step removes two things that worked against it.

- **Answered questions no longer read as open.** The assistant's brief listed every question a teammate
  had put to the operator in the window, with no sign of whether it had been answered, so an end-of-day
  contact could present answered questions as gaps. Each such entry now carries the question's current
  state (`open`, `answered`, `withdrawn`, or `unknown`) and the kind carries a `still_open` count over the
  whole window. `read_team_activity` shows the same. The brief says that `open_operator_items` is the only
  list of what is waiting on the operator.
- **The assistant never restates another agent's question.** The built-in charter and the contact
  framings now say so: it reports how many questions are open in the Decisions Inbox and whose they are,
  and asks only its own.
- **The contact budget is a backstop.** `CC_EA_CONTACT_BUDGET_PER_DAY` now defaults to 20 (was 3). The
  two charter paragraphs that told the assistant to ration its contact are gone, and the brief no longer
  reports the budget. The mechanism is unchanged: it remains as a stop on a schedule that misfires.

For an operator: a deployment that sets `CC_EA_CONTACT_BUDGET_PER_DAY` in its `.env` keeps its own value.
A deployment that has hired the assistant runs its governed charter, which a release does not rewrite;
the charter change reaches it when the operator saves or approves a charter revision. The brief and
activity changes apply at once.

Also in this release: the `heartbeat/probes.py` module docstring now says which probes send a key (the
`llm` and `embedder` probes send the scoped model key; the service probes are unauthenticated). Comment
only.

## 2026-11-18 — v2.96.4: A possible read-aloud refinement is written down where it would be made

Documentation only; nothing an operator uses changes. Read-aloud was measured after v2.96.3 and left as
it is: about 2.6 seconds to first sound, gaps between sentences under 80 ms, and one gap of about 1.8
seconds at the start of a long reply when a full-size third chunk follows two short ones. Ramping the
chunk size over the first few chunks would close that gap. It is not built; the measurement, the idea and
what it would touch are recorded in a comment in `web/src/features/tts/speechChunks.ts` and in a dated
note on DL-220, which also now says that speaking sentence by sentence has shipped.

## 2026-11-18 — v2.96.3: Read-aloud keeps a few sentences ready, so a long one no longer leaves a gap

Measured on a live cockpit after v2.96.1: the gaps between sentences were 40 to 125 ms, except where a
short sentence was followed by a long one (3.2 s of silence). The cockpit asked for the next chunk only
when the current one started playing, so the speech engine sat idle while audio played.

Fetching is now its own loop: the next chunk is requested as soon as the previous request finishes,
still never more than one request in flight, and it pauses once three chunks are fetched and not yet
played out (the one playing included). Playback, order, stopping, the length cap and the loading state
are unchanged; a failed chunk still lets the ones before it play out, then ends the read-aloud with one
notice. Buffered audio is held without an object URL until it plays, so stopping leaves nothing to
release.

Cockpit only.

## 2026-11-18 — v2.96.2: The system has a set of diagram pages, and the architecture document is corrected where it had drifted

Documentation only: no application code changes. `docs/ARCHITECTURE.md` held three diagrams in
about 2,000 lines of prose, and nothing showed a flow through time, the data model or a deployment.

- **`docs/diagrams/` is a set of seven pages**, one topic each: the system overview, the life of a
  mail, the three verdicts, who approves, outage handling, the data model, and deployment (both
  profiles and what an update does). Each page is a Mermaid diagram that GitHub renders, a table
  mapping it to the code, and a list of what it leaves out. Every step was traced against the code.
  `docs/diagrams/README.md` is the index, and `ARCHITECTURE.md` links to it.
- **The data model page is generated** from `central_command/db/schema.sql` by
  `scripts/gen_data_model_diagram.py` (38 tables in 11 areas; only declared foreign keys are drawn).
  `tests/test_data_model_diagram.py` runs the script's `--check`, so the suite fails when the page is
  stale or when the schema gains a table the script's area and purpose lists do not know.
- **`ARCHITECTURE.md` is corrected in six places** where tracing the diagrams showed it had drifted
  from the code: the default-gate counts (65 human, 1 auditor, 34 ungated); the transient statuses
  (the closed set in `TRANSIENT_STATUS`, not every 5xx); the dependency probes (the `llm` and
  `embedder` probes send the scoped model key, the rest are unauthenticated); the graph auditor
  (it closes a verification row after the write and approves no proposal); k3s exposure (pinned
  services on a loopback-only `hostPort`, floating ones through a `LoadBalancer` bound on every
  node); and the updater's order (six steps were missing, and only a failed health check rolls back).

## 2026-11-18 — v2.96.1: Read-aloud starts sooner, and the button shows when audio is being prepared

Two things the operator found on first hearing sentence-by-sentence read-aloud (v2.95.0).

- **A short first sentence.** The first chunk was filled to the 300-character maximum, which the speech
  engine takes about 9 seconds to produce. The first chunk is now at most 100 characters (the first
  sentence if it fits, else cut at a comma, colon, dash or space), about 3 seconds at the measured rate;
  later chunks are unchanged and are fetched while the one before plays. The engine synthesises a request
  as a whole, so streaming its answer would not bring the first sound any sooner.
- **Loading is not playing.** The speaker button turned straight into a stop button while nothing was
  audible. Until audio is actually playing it now shows a spinner ("Preparing audio — press to stop"),
  and again if a later sentence is more than a quarter of a second late; it stays pressable to cancel.

Cockpit only.

## 2026-11-18 — v2.96.0: A person's other names, birth date and phone number have a place in the graph

A fact in the graph joins two entities, so a value about one person (a birth date, a phone number)
was dropped by extraction, and a person who appears under several names was not reliably one entity.
Both were found on a live graph: an approved "born on" episode left no trace of the date, and two
phone numbers had gone the same way.

- **`Person` carries three optional values**: `birth_date` (an ISO date as text, capped at 10
  characters), `phone` (40) and `aliases` (other names for the same person). Every other entity type
  stays field-less. graphiti-core fills them with one extra model call per person per episode (about a
  second on the measured local model), keeps a stored value when the text gives none, and drops an
  over-long value. Measured before building, 13 cases on the live extraction model: every value went
  to the right person, none to the other person in the sentence, stored values were kept, a role word
  ("Mom") was not taken as a name; one new spelling beside stored aliases was not added.
- **Entity dedupe matches aliases** (a fifth carried patch, `0005-dedupe-alias-candidates`, on top
  of the fourth): an existing entity is offered when the extracted name equals or shares every word
  with its name or one of its aliases. A name that EQUALS an alias resolves the way an exact name
  does, with no model call (two entities holding the same alias go to the dedupe prompt): shown the
  aliases, the model still declined two of three listed names. So an alias means what a name means,
  and a bare first name as an alias claims every bearer of that name in the group.
- **Aliases keep themselves.** Merging a duplicate into a Person adds the duplicate's name and aliases
  to the survivor (and its birth date or phone where the survivor has none); renaming a Person keeps
  the old name as an alias.
- **Curation.** `graph.update_node` and the Graph panel's entity form edit the three values on a
  Person (validated; an empty value clears); the entity card shows them, and the panel search matches
  an alias.
- **Agents find a person by any stored name.** The entity search lists an exact name-or-alias match
  first. The episode-writing rule now says: name each person the way the graph does, put other forms
  in parentheses on first mention, and resolve a role word to the named person or ask.
- **The graph auditor is shown the values**, and told that a single-person value is correctly
  recorded when it is in that entity's attributes, so a birth date is no longer flagged as dropped.

One value, no date: an attribute holds a single undated value, so an older mail ingested later can
overwrite a newer phone number. "As of" dates stay in the episode text. DL-133 is amended (the
ontology is no longer wholly field-less). The updater applies the fifth patch with the others; the
ingest worker refuses to extract until all five are in the installed package. No schema, unit or
manifest change. Existing entities gain values only as new episodes or the operator supply them.
## 2026-11-18 — v2.95.0: Read-aloud speaks sentence by sentence

With the speech engine no longer throttled (v2.94.0) it synthesises faster than playback, but the cockpit
still sent a whole reply as one request and waited for the whole file: a 1,500-character reply meant 54
seconds of silence first, and a long enough one would outlast the speech alias's timeout.

- **One sentence at a time.** A reply is split at sentence ends and line breaks into chunks of at most
  300 characters (never inside a number, a version or a URL; short fragments are merged). The first chunk
  is requested alone and played the moment it arrives; while a chunk plays, the next one is already being
  fetched, never more than one ahead, because the engine takes one job at a time. Chunks play strictly in
  order; if the next is not ready, playback waits for it.
- **Stopping stops everything.** Stop, a new read-aloud, the sound setting turning off, and leaving the
  page abort the request in flight and drop what was queued; a late answer never starts playing.
- **A bounded reply.** Read-aloud speaks at most 4,000 characters of a reply, ends on a sentence, and says
  so once: "Read-aloud stopped after the first N characters of a longer reply."
- **A failed sentence ends the utterance** with the existing "Read-aloud failed" notice; no sentence is
  skipped in the middle of a reply.
- **Duplicate requests share one job.** The cockpit server collapses identical speech requests that are
  in flight at the same moment (several open tabs speaking the same notification), in front of its
  existing cache of finished audio.
- The cockpit server's speech rate limit rises from 10 to 60 requests a minute: a reply is now one request
  per sentence.

Cockpit only. Not heard by anyone before release: playback order and timing are covered by tests with a
fake audio element; the gaps between sentences on a real engine are not.

## 2026-11-18 — v2.94.0: The speech pod is no longer CPU-capped, and speech requests are taken one at a time

Read-aloud was unusably slow on a live install: 100 characters took 21 s and 1,200 characters 190 s,
about 2.7 times slower than playback. The cause was the pod's own CPU limit. ONNX Runtime, which runs the
voice model, ignores a container's CPU quota and starts one spinning thread per physical core of the
node; under a 2-CPU limit on a 4-core node the pod was throttled in 97% of scheduler periods. When the
cockpit then sent one long text three times and the proxy retried each, fifteen jobs landed on the pod,
which pinned its limits, failed its probes and was restarted (DL-220).

- **No CPU limit on the speech pod** (`deploy/k3s/90-speech.yaml`). Its memory limit stays: memory is not
  compressible, and the pod reached it during the pile-up. The single-node profile carried no CPU cap.
- **The graph keeps priority.** Without a limit, contended CPU on the compute node is divided by request,
  so the graph database's CPU request rises from 250m to 500m, twice the speech pod's. This restarts the
  graph database once, at the update that carries it; the updater waits for the rollout. Requests on the
  compute node total 1.4 CPU, so a 2-CPU node still schedules everything.
- **One speech job at a time, never retried, per alias.** `cc-tts` and `cc-stt` declare
  `max_parallel_requests: 1` and `num_retries: 0`; no global LiteLLM setting changed. The updater's policy
  step adds the two parameters to the existing rows and re-reads them to prove the operator's model and
  `api_base` did not move. A fresh install on either profile is created with them.

Not established from documentation, to be read on a live proxy: that the audio routes honour the
per-deployment concurrency limit and retry count. Not changed here: the cockpit still sends a whole reply
as one request (speaking sentence by sentence is a later change), and the speech timeouts.

No schema or unit change. Manifests: `40-graph.yaml`, `90-speech.yaml`.

## 2026-11-18 — v2.93.3: A short name finds the entity it belongs to, and a merge keeps the episode links

Found on a live graph: five separate entities with the same one-word name were created in three days
beside the well-known entity they all meant, each holding one to three facts.

- **Entity dedupe is offered candidates by name** (a fourth carried graphiti-core patch,
  `0004-dedupe-name-candidates`). graphiti-core finds dedupe candidates by embedding the bare extracted
  name and taking the 15 nearest stored vectors. Since v2.80.0's one text recipe a stored vector is the
  name plus the summary, so a short name sat far from an entity with a long summary: on a 300-entity
  graph the right entity ranked 19th and was never offered. The patch also offers the entities of the
  same group whose name shares every word with the extracted one (ten at most, closest first), ahead of
  the vector hits. It decides nothing, embeds nothing and writes nothing: the exact-name rule and the
  dedupe prompt still choose. Measured against the live extraction model with the new candidate list:
  three of four episode texts that say only the short name resolved to the full-name entity; the fourth
  was still kept as new, so the patch narrows the failure and does not end it.
- **Merging a duplicate keeps its episode links.** `merge_nodes` moved the facts and then deleted the
  duplicate with its `MENTIONS` links, so the survivor's provenance stopped listing every episode that
  had only named the duplicate. Each such episode is now linked to the survivor (once), and the result
  carries `mentions_moved`.

The updater applies the new patch with the others (`scripts/apply_graphiti_patches.py`); the ingest
worker refuses to extract until all four are in the installed package, and the `graph-patches`
self-check row lists them. No schema, unit or manifest change. Existing duplicates are not merged by
the update: that stays the operator's curation.
## 2026-11-17 — v2.93.2: The Voice field in Audio settings is laid out for the drawer it sits in

The Voice row added in v2.93.1 put a fixed-width field beside its hint. In the settings drawer on a
desktop-width window that left the hint no room: it wrapped one word per line, under the field. The hint
now sits above a full-width field. The provider line no longer says "choose the voice engine first" when
there is only one. Seen in a browser at the drawer's width before release, which v2.93.1 was not.

Cockpit only.

## 2026-11-17 — v2.93.1: Read-aloud works on a deployment that serves its own speech

Found while verifying v2.93.0 on a live install: read-aloud had been failing there, silently, for
weeks. Setup points the cockpit at the deployment's speech service (`OPENAI_TTS_MODEL`), but the cockpit
treated that as a first-run default only, so an install whose `web/tts-config.json` predated the speech
service kept asking the proxy for an OpenAI model (refused: the cockpit's key reaches only the speech
aliases) with an OpenAI voice name (which the bundled engine answers with an error).

- **The deployment owns the model.** When `OPENAI_TTS_MODEL` is set, that alias is always the model: a
  stored value and a model sent by a browser no longer override it.
- **A voice the engine provides.** In that mode the voice is `OPENAI_TTS_VOICE` if set, else one the
  operator saved in Audio settings, else `af_heart`, the bundled engine's first voice and the API's own
  default. The stored OpenAI voice name is never sent and is not destroyed. k3s setup writes
  `OPENAI_TTS_VOICE` from `CC_TTS_VOICE` when that is set.
- **Audio settings say what is used.** The model is a label showing the alias; the OpenAI voice list is
  replaced by one "Voice" field (read-only when the environment sets it); "Voice Instructions" is hidden.
  Without `OPENAI_TTS_MODEL` the screen and the provider behave as before.
- **A failed read-aloud is no longer silent.** The cockpit raises one "Read-aloud failed" notice per
  failure streak, with the server's reason.
- **No requests for a placeholder agent.** Before sessions load, the workspace panel asked for the notes,
  learned items and charter of an agent called `main` and drew three 404s on every cockpit load. Those
  panels now wait for the real agent.

Cockpit only. No schema, unit or manifest change.

## 2026-11-17 — v2.93.0: A retried create lands once for Google Calendar events, graph nodes and facts, and LOE check-ins

After v2.91.0 one double-apply was left: the single action that was in flight when its call failed or its
process stopped is run again on a retry. For four creates the service, or our own store, can now answer
"did it land?", so the re-run is safe (DL-219). Nothing is guessed: a create is made idempotent only by a
service-enforced id or by a marker we stored ourselves, never by matching on similar content.

- **A per-action key.** While an action runs, the Executor exposes `<proposal id>:<action index>`, the
  same on every retry. It is control-plane only: no agent can supply or read it, and no `ARG_SPECS` entry
  changed.
- **Google Calendar.** `calendar.create_event` sends an event id derived from the key (Google enforces
  uniqueness per calendar). If the insert answers 409, the façade reads that event back and returns it as
  already created. If the event has since been cancelled, or cannot be read, the action fails for the
  operator to decide; it is never created a second time. The Exchange path is unchanged.
- **Graph.** `graph.create_node` and `graph.create_edge` stamp the key on what they create and look for
  it first, in the creating transaction and under a lock, so a retry returns the first attempt's element
  and writes no second vector or provenance episode. The property is stripped from every agent-facing
  read and is not copied onto a split or rescoped twin.
- **LOE.** `loe.record_checkin` stores the key (a new nullable column with a partial unique index) and a
  repeat returns the existing row.
- **The record says so.** A result that came from an earlier attempt reads "(already created by an
  earlier attempt)".

Still able to double-apply on a retried in-flight action: Exchange mail and calendar creates, Jira,
Confluence and LiteLLM creates, and MCP tool calls. Not seen against live services: the calendar
workflow's new 409 branch (the tests parse the workflow; the first calendar proposal after the update is
the first real run). Schema: one additive column and one index on `loe_checkin`, applied by the updater.

## 2026-11-16 — v2.92.0: MCP tool gates are set in the cockpit, and ungating takes an acknowledgement

The operator's per-tool default gate and per-agent override for MCP tools had API routes and no screen,
so a standing decision the policy says is made in the cockpit could only be made by a raw API call.

- **A server view.** Workspace panel, Config tab, the "MCP tools" button beneath "Capabilities and gate
  overrides": one block per MCP server with each tool's description and default gate, a control to change
  the default, and under each tool the agents whose own override deviates from it, each with Revoke. With
  no server registered it says so in one sentence.
- **An agent block.** On the Agents page, below "Gate overrides": for each server the agent holds, every
  tool with its effective gate and whether that comes from the default or from the agent's override;
  set or revoke an override there. An override on a server the agent no longer holds is listed too, so a
  dormant standing decision is not hidden. Revoked overrides are a collapsed count; rows are never deleted.
- **Every move to ungated is acknowledged.** Changing a default to ungated, setting an ungated override,
  and revoking a "human approval" override over an ungated default all open a dialog that names the
  server, the tool and the agents affected, states that ungated means the agent calls the tool directly
  with no proposal and no approval, and keeps its confirm button disabled until a box is ticked.
  Narrowing, and any other revoke, is one click. Every write is followed by a re-read from the server.
- **Read routes only.** `GET /agents/{id}/mcp-overrides` (override rows, held servers, effective gate per
  tool with its source) and two additive keys on `GET /mcp/servers` (`holders` per server, active
  `overrides` per tool). The two write routes, their events and how the runtime resolves a gate are
  unchanged. The cockpit reaches them through a new proxy, `cc-mcp`.

Not seen against a registered server: the tests seed rows named after the bundled demo server. No schema
change.

## 2026-11-16 — v2.91.0: An execution's progress is saved after every action, and a stopped one is never re-run from the start

An approved proposal's actions run in order. Which of them had completed was recorded only when a
handler failure parked the proposal, so two paths lost it: a process stopped mid-execution was parked at
action 0, and a crash or a cancellation inside the Executor handed the proposal back for a fresh
approval. Either way a retry re-ran actions that had already landed. This is step 1 of the "façade
idempotency keys" roadmap row (DL-218).

- **The Executor writes its cursor around every action.** Before an action starts it is recorded as in
  flight; after it returns, its result is recorded and the cursor advances. Each write is one
  transaction that touches only the cursor keys of `retry_state`, only while the row is EXECUTING, and
  is idempotent by index. A write that fails stops the execution: an action that returned but could not
  be recorded stays marked in flight (uncertain), never "not started".
- **A stopped execution is landed from the stored cursor.** If nothing completed and nothing was in
  flight, the claim goes back where it came from, as before. Otherwise the proposal parks RETRY_PENDING
  `interrupted` with its progress kept and the uncertain action named: the operator's retry runs only
  what is left, and no fresh approval can re-run a completed action. A retry that stops without a
  verdict is landed the same way; it used to stay EXECUTING until the next restart.
- **The startup landing keeps the prefix of a first execution too.** `park_interrupted_executions` seeds
  at action 0 only for a row stopped before its first cursor write.
- **What the cockpit is told.** A waiting proposal's facts gain `in_flight_capability`; the
  `proposal.execution_interrupted` event gains `in_flight_index`, `in_flight_capability` and `error`.

Still open, and stated where it lives: the one action that was in flight is run again on a retry and
may double-apply for a non-idempotent capability. The interrupted hold itself is unchanged: only the
operator's retry or dismiss moves such a proposal. A finished proposal now keeps its cursor in
`retry_state`. No schema change.

## 2026-11-16 — v2.90.0: The cockpit's Restart button restarts the API, through the updater's own seam

Settings > Connection carried a "Restart the local gateway" card marked under construction: the vendored
route behind it shells out to an upstream binary this deployment does not have. On the k3s profile it now
works, and it adds no new privileged surface.

- **One seam, one more word.** The cockpit still asks root for exactly one thing: the trigger file
  `cc-update.path` watches. A request may now carry `"action": "restart"`; `cc-update.sh` then runs
  only its busy gate, `systemctl restart cc-uvicorn` and its health poll, before any update-only step
  (no compute-node ssh, fetch, checkpoint, dump or build). No new unit, sudoers or polkit rule. An absent
  action is an update, unchanged; any other value dies and changes nothing.
- **The team pauses as it does for an update.** The API hold gains a kind. A restart hold stops the
  loops, asks every run to pause at its next step, waits until nothing is running and then writes the
  trigger; the next process resumes what was parked. "Restart now" forces it, as "Update anyway" does.
  The two kinds exclude each other at every tier: the API answers 409, the cockpit route refuses, and the
  script yields to an update in flight. New event kinds: `restart.hold`, `restart.triggered`,
  `restart.hold_released`.
- **Its own record.** The outcome goes to `/var/lib/cc-update/restart.json` (running, restarted, failed
  or refused), never to `status.json`, which stays the last update's result. There is nothing to roll
  back: an API that does not answer `/health` in two minutes is reported, with the pointer to
  `journalctl -u cc-uvicorn`.
- **The card.** Confirm, a wait panel listing the runs still landing with "Restart now" and "Cancel", then
  the outcome with its time. It polls the cockpit's own server, which stays up while the API is down, and
  picks up a restart hold started in another tab. Where no root updater exists (the single-node profile)
  the card stays disabled and says why.

The first restart is possible only after this release is applied: the installed copy of `cc-update.sh`
serves the request. Nothing in the test suite can exercise real systemd; the script's restart branch is
tested with `systemctl` and `curl` stubbed. No schema, unit or manifest change.

## 2026-11-16 — v2.89.2: The cockpit stops offering speech providers and a cron delivery it cannot serve

Two controls came with the vendored cockpit and never worked in a Central Command deployment. Both now
say so, or are gone from view.

- **Scheduled tasks: Delivery is under construction.** The cron dialog offered "Send result to a channel".
  No messaging channel exists here, the server never read the delivery field, and the dialog's workaround
  appended an instruction to use a message tool no agent holds. The section stays visible, marked 🚧 and
  disabled; a saved job always keeps its result in the session, and the prompt is never amended. The
  channel picker and the delivery code remain behind one constant (`DELIVERY_ENABLED` in `CronDialog.tsx`)
  for a future messaging integration.
- **Audio: one provider, named for what it is.** Settings and the command palette offered Replicate, Edge
  and Xiaomi text-to-speech, which send the spoken text to third-party internet services, and a local
  Whisper engine whose model files nothing installs. They are hidden. The remaining provider is the
  deployment's own speech service behind the `cc-tts` / `cc-stt` aliases, shown as a label instead of a
  one-button toggle. A browser that had stored one of the hidden providers, or a fresh browser that used
  to start on Edge, now resolves to the deployment's service. The server code for the hidden providers is
  untouched and unreachable from the cockpit.

No schema, unit, manifest or skill-doc change.

## 2026-11-16 — v2.89.1: Dead cockpit code and stale statements removed after a review of unfinished features

A review of features that were started and never finished found a set of leftovers with one sensible
fix each. This release removes them and corrects the documents that described something the code no
longer does. Nothing an operator uses changes.

- **Cockpit.** The vendored session-spawn path is gone: `spawnSession`, its App handler and the `onSpawn`
  prop reached no control (the "+" dialog opens a conversation through `sessions.new`), and the path called
  gateway methods this deployment never had. The Cmd+B shortcut toggled a file browser that is switched
  off, and the `tokens.updated` listener waited for an event nothing emits; both are removed, with the
  type that documented the deleted `GET /api/memories` route.
- **Contract.** `SessionStatus.awaiting_input` and `SessionStatus.aborted` are removed: no code ever set
  either, and no stored row can hold one.
- **Deployment.** `OLLAMA_BASE_URL` leaves `deploy/k3s/.env.example` (nothing read it). The single-node
  README now names all three things that profile does not install: the log console, the pgweb database
  UI, and the MCP server deploy/remove pipeline, which refuses without the k3s-only kubeconfig.
- **Documents.** PRD FR-43 and DL-033 say the compaction fallback was fixed and name its test; ROADMAP
  row 10 is narrowed to what mail attachments still lack since v2.88.0 (image bytes, OCR for scans,
  table layout); the `docker-compose.yml` header, a `config.py` comment and the `context.py` docstring
  describe the tree as it is.

No schema, unit, manifest or skill-doc change.

## 2026-11-15 — v2.89.0: A small note store beside the graph, written only through the gate, and a Memory tab that shows what an agent has learned

The knowledge graph is query-driven: a standing fact nobody queries is never seen, and the operator's
preferences had no home at all, because the operator is never a subject of the graph. Comparable agent
frameworks keep a tiny always-loaded core beside retrieval and let the agent write it freely. This one
keeps the core and keeps the gate (DL-217, FR-53). The earlier rejections stand: no memory write outside
the gate, no write-now-veto-later memory (DL-150, DL-173).

- **Two scopes, one table.** A `private` note is rendered only into its drafter's system prompt; an
  `operator` note, a preference or standing fact about how the operator wants things, is rendered into
  every agent's. A note is one line, never edited or deleted: retirement is a timestamp. Each scope has a
  character budget (2,000 per agent for private notes, 1,500 in total for operator notes), set beside the
  compaction settings. The auditors are shown no notes.
- **Every write is a proposal.** `memory.note_add` and `memory.note_retire` are gated, reversible
  capabilities. Only `propose_note` and `propose_note_retire` can build one: a hand-built action is handed
  back in the run, loses its provenance stamp at the park seam, and is refused by the Executor. The owner
  is the proposer the gateway passes; the budget is enforced at execution under one lock, the swap of a
  retired note for a new one is one transaction, and a re-executed proposal writes nothing twice.
- **A quote grounds every note, and operator words are proven from the record.** The quote must be one
  full phrase copied from the session (20 characters and four words once normalised), checked in code
  before anything parks. For an operator-scope note, and for retiring one, the phrase must be found in
  words the record attributes to the operator: a chat turn (a new `chat.operator_message` event holds the
  typed words, written before attachment text is appended, and counts only if the turn also ran), an
  answer to an agent's question, rejection feedback, or a reopen note. Mail, documents, attachment text,
  tool output, task instructions, another agent's words and the agent's own never qualify.
- **How a preference gets in.** The operator tells an agent ("remember that I always…"); the agent
  proposes an operator-scope note quoting those words; the operator approves it in the Inbox. "Forget
  that…" retires one the same way. There is no direct write from the cockpit.
- **Reflection routes one lesson to one store.** Inside the distill call it already makes, session-close
  reflection may propose at most one private note per closed session (`reflection_max_notes`, 0 turns it
  off) when the lesson is a standing convention rather than a fact about the world; never an operator
  note, never a retirement, on a redraft either.
- **The quote checker reads every script.** `contract.claim_supported` normalised text to ASCII letters
  and digits, so a Cyrillic or CJK quote could never verify and a mixed quote verified on its ASCII
  residue alone. It now casefolds under NFKC and treats every non-word character as a separator; for pure
  ASCII text the result is unchanged. `café` no longer verifies against `cafe`.
- **Review flags.** A note that names a capability the registry does not have, or that reads as a standing
  order ("always…", "never…"), is flagged in the Inbox and parks any override.
- **The Memory tab** of an agent's workspace is now a read-only view of what that agent has learned:
  pending proposals, the operator's preferences and the agent's notes with their budgets, private graph
  episodes, the skill documents it wrote, and its charter versions. The old MEMORY.md editor and its
  refused write stubs are gone. The context settings gain the two note budgets.

Enforced by `tests/test_agent_notes.py`, `tests/test_agent_learned.py` and the cockpit suite.

## 2026-11-15 — v2.88.1: Review fixes for episodic recall and the skill loop: a code-built proposal parks on every run path

v2.86.0 and v2.87.0 were pushed before an independent review had read them. The reviews, run afterwards
by fresh readers given the code and no conclusions, found no way for one agent to reach another's
sessions and no way around the gate, and they found the defects below. The first is a crash.

- **A code-built proposal crashed three run paths.** The steward, the wiki agent and the coach parsed a
  deferred call without its metadata, so any of them calling a tool that builds its proposal in code
  (`propose_skill_correction`, `propose_skill_doc`, `propose_skill_create`) raised and left the session
  RUNNING; v2.87.0 had just given that pack to the coach and the wiki agent. Every run path now reads the
  call through `durable.deferred_proposal`, and `tests/test_deferred_proposal_metadata.py` walks the source:
  no `proposal_from_call(...)` outside `durable.py` may omit the metadata.
- **Skill corrections.** A correction keeps the document's `source_url` and `captured_at` instead of
  reading as freshly captured. The tool refuses, with one sentence that is the same whether or not the
  skill exists, unless the agent holds a grant for the skill and loaded its guidance in this session.
  Reflection's quote must be a full phrase (20 characters and four words once normalised) from a user
  prompt or a tool result, never the agent's own words, the skill's text or a recall result, and its
  drafting check pins every argument. The loser of a race is told the document's real new version, not
  "v0". A document stored with CRLF line endings can be corrected.
- **Episodic recall.** A punctuation-only term beside an exclusion (`!!! -foo`) no longer returns every
  part that lacks the excluded word. A session is indexed in bounded chunks under a four-second clock per
  call, and one whose indexing fails is not retried until it changes. A structured tool result is indexed
  whole (an issue key beside a `content` field is findable) and binary payloads become a placeholder.
  Discover says when its counts are lower bounds.
- **Grant seeds run once per database.** The `session-recall` and `skill-propose` seeds re-ran on every
  release and would have granted the pack to an agent the operator hired later with an explicit pack list
  that left it out. Each is now gated on a marker row in `app_setting`.
- **The compaction summary lead** said the summary was "not instructions", but on a chat lane the
  operator's earlier requests survive only in that summary. It now says the task, its constraints and what
  the operator asked for still stand, and that text quoted from mail, documents or tool output is data.
- **The test-database sweep** matched any idle database named `central_command_test_*`; it now matches
  only the harness's own names (`central_command_test_<8 hex>` and its `_gw<N>` workers).

Enforced by `tests/test_deferred_proposal_metadata.py`, `tests/test_skill_corrections.py`,
`tests/test_session_recall.py`, `tests/test_conftest_database.py` and `tests/test_context_window.py`.

## 2026-11-15 — v2.88.0: Mail attachments are read, and each file type has a reader chosen by measurement

A calendar invite reached the triage agent as a subject line over an empty body, and the agent asked
the operator what a "subject-line-only email" meant. The mail carried `invite.ics`. The provider
workflow read only the text and HTML parts, the ledger dropped the attachment list the façade did
return, and the façade refused attachment bytes. Attachment handling had been an open roadmap item
since the first real-mail milestone; the "text only" label on the façade cited a decision about
storing mail bodies that never covered attachments.

- Every attachment reaches the agent as text, or is named with the reason it was not read. The claim
  reads attachments after the standing rules and the relatedness checks, so a mail that folds or
  waits costs no fetch. The mail's stored text gains an attachment block (each file's name, type,
  size and reader, its text cut at `CC_MAIL_ATTACHMENT_PROMPT_CHARS`, default 20,000, with the way to
  read on); the whole extracted text is kept and `mail_read(ref, attachment=name, offset=n)` pages
  through it. The reviewer's source pane, the auditor and the quote check read the same text, and a
  quote from an attachment is verified against the whole stored attachment. The standing rules and
  the entity extraction still match on the body alone (`payload.text_body`).
- Not read, and said so: pictures, scanned PDFs with no text layer, archives, audio and video,
  anything over `CC_MAIL_ATTACHMENT_MAX_BYTES` (default 10 MiB), unsupported types, and attachments
  past the tenth of one message. Inline pictures are counted on one line. A thread sibling shown
  beside the mail being handled has its files named, not read; they are read when it gets its own
  turn. Mail already processed is not re-read, a row enrolled before this release is processed from
  its body as before, and the hand-fed path reads no attachments.
- Attachment ids go stale, so the ids stored at enrollment are tried first and a refusal triggers
  one re-read of the message. A message deleted or filed before its turn costs its attachments,
  which are named as no longer readable, and the mail is still processed from its stored body.
- A stranger's file is parsed in a child process (`ingest/extract_worker.py`) with CPU and
  address-space limits set before any parser loads, a minimal environment that holds none of the
  API's credentials, and its own output cut before it reaches the parent. A child that dies is an
  attachment "not read"; the API process never parses a mail attachment. The attachment block's
  markers carry a tag minted per mail, so text inside a file cannot pose as a marker. Native Windows has no such limits, so there the
  child is isolation only.
- The extraction seam (`ingest/extract.py`) now picks a reader per type, for chat uploads and the
  catalog as well as mail: PDFium's text layer for PDF, calamine for xlsx/xlsm/xlsb/xls/ods (every
  sheet named with its size and visibility, merged cells filled, the cut stated in the heading),
  icalendar for calendar files (what it is, title, time in its own zone and UTC, recurrence stated
  not expanded, place, people), the standard library for attached mail and striprtf for RTF.
  markitdown keeps Word, PowerPoint, HTML, CSV and EPUB. Measured on a Pi 5 over 42 public files:
  markitdown interleaved two-column PDFs into junk tables, split receipt prices from their items,
  put watermark letters inside amounts, turned one 84,000-row sheet into 2.5 million tokens, and
  passed calendar, mail and RTF files through raw. A scanned PDF still yields no text from the
  reader, and a chat upload still goes to the vision-model transcription as before.
- Known cost of the PDF text layer: a table row stays on one line, but an empty cell leaves no gap,
  so a statement row does not say which column an amount sits in. A layout model that keeps columns,
  and local OCR for scans and pictures, are a later optional extractor service.
- The mail façade: `lib-email-provider` gains mode `attachment` (one file's bytes by the id a
  message read listed; a stale id is answered 422, never an outage) and lists a calendar invite that
  Gmail delivers inline, with its text. `cc-email-facade` still refuses the bulk
  `include_attachments` flag. The update applies both workflows.
- Exchange offers the same contract (`attachments[]` on every record, `get_attachment`, and an
  `invite.ics` synthesised from a meeting request's own fields). It is coded to exchangelib's source
  and has not met a real server: verify on site. A meeting cancellation or response carries no start
  time in EWS and yields no invite.
- Three dependencies, all with wheels for the supported platforms: `icalendar`, `python-calamine`,
  `striprtf`. `requirements.lock` gains exactly those three pins and moves no other.
- Why and the measurements: DL-216.
## 2026-11-15 — v2.87.0: The agent that used a skill proposes its correction, and so may its session's reflection, always through the gate

The skills library grew only when the operator imported a document: the gated skill proposals existed,
but one agent held the pack, and a correction meant re-submitting a whole document. Comparable agent
frameworks grow procedural memory from use; here the same loop runs through the gate (DL-215, FR-23).

- `skill-propose` is held by every roster agent but the auditor, the graph auditor and the editor (its
  charter holds no propose capability of any kind). Existing agents get it from an idempotent schema
  seed that never resurrects a revoked grant, new hires from their template. The orchestrator's project
  rounds drop it, as they drop `task-create`: a round lands only its own calls.
- `propose_skill_correction(skill_id, find, replace, why)` is a correction the operator can read: code
  applies the exact span to the document's CURRENT text at propose time and refuses, in words the agent
  can act on, when the span occurs zero or several times (read-before-write, mechanically). The proposal
  is an ordinary `skill.doc_add` holding the full corrected document, which the Executor writes byte for
  byte, a unified diff in its expected effect, and the version the span was applied to.
- A correction is re-checked against a moved world: the Executor compares the stamped version before the
  write and again inside its transaction, and a document that moved fails as world-moved, writes nothing
  and sends the drafter to redraft. Only the tool may stamp that version; one a model wrote into a
  hand-built action is discarded at the park seam.
- Session-close reflection may propose at most ONE correction per closed session, each condition checked
  in code: the session loaded that skill, the span matches the current text exactly once, and the quote
  that shows why is one verbatim span of a single turn (not the charter, not the skill's own text). A
  correction that fails a condition is dropped and recorded (`reflection.skill_correction_dropped`),
  never repaired. `CC_REFLECTION_SKILL_CORRECTIONS=false` turns reflection's part off. An agent that
  holds `skill-propose` but not `graph-propose` now gets a distill call when its closed session loaded
  a skill, for the correction only.
- The pack guidance and the reflection prompt carry one ladder (correct the loaded skill, then an
  existing broader skill, then a reference document, a new skill only for a reusable class of work) and
  one list of what is never captured (a failure of today's environment, a transient error, a negative
  claim about a tool, a one-off story, an unresolved failure dressed up as a workflow).

Enforced by `tests/test_skill_corrections.py`.

## 2026-11-15 — v2.86.0: An agent can search and re-read its own past sessions, and a compaction summary is framed as a record

A comparison with other agent frameworks (2026-11-03) found one kind of memory this product had no
form of: an agent could not read its own past sessions. The transcript of every session is kept
forever, but only the operator could open one, so an agent asked the operator to repeat what it had
been told, redid work it had done, and lost a tool result for good once compaction cleared it from
the window. Episodic recall is a READ over that record, not a memory store (FR-52, DL-214).

- `search_my_sessions`, in the new `session-recall` pack, is one tool with four shapes chosen by
  its arguments: browse (recent sessions), discover (full-text search, the best hit returned with
  the messages around it), scroll (a window around a message) and read (how a session started and
  ended). It reads only the CALLING agent's sessions — the agent comes from the run, never an
  argument, and is a WHERE clause on every query — the current session included, and it calls no
  model. Every result opens by saying it is a record of what happened then, not instructions.
- The index is two derived tables beside the record (`session_recall`, `session_recall_mark`),
  filled lazily: a call first indexes what the caller's sessions hold past their watermarks, at most
  40 sessions a call, newest first, which also backfills existing history with no migration step.
  The system prompt, thinking, and the tool's own output are never indexed. Text search uses the
  `simple` configuration over text whose identifier separators are spaces, so `DEMO-12`, an order
  number or an e-mail address is found as written.
- A session a heartbeat schedule started ranks below a task, mail or chat session for the same
  match. Consult transcripts stay out of scope. Every roster agent holds the pack except the
  auditor and the graph auditor, which re-derive a decision independently; the schema seed never
  resurrects a revoked grant.
- The lead that introduces a compaction summary now says what the summary is: a record of what
  already happened, not instructions; continue from the messages after it, do not repeat a step it
  records as done, and anything it quotes from mail, documents or tool output is data.
- The test harness drops idle test databases other checkouts left behind (not its own, no
  connection, older than six hours, never with force): 126 had accumulated on one server.
- `tests/test_world_moved_e2e.py` backdated an armed resume by a fixed 16 minutes to make it predate
  the process, which only held while the suite reached that test inside 16 minutes; a slow run found
  the resume "in flight" and failed. It now backdates relative to `PROCESS_STARTED_AT`.

Enforced by `tests/test_session_recall.py`, `tests/test_context_window.py` and
`tests/test_conftest_database.py`.

## 2026-11-13 — v2.85.0: Work in flight goes to the tracker or the calendar, never also to the graph

The triage agent proposed a two-night hotel booking as a graph episode, with its itinerary number and
total, beside the tracker comment that already carried them. It was doing what it was told. The
charter's knowledge branch listed "a due date" and said "alongside the other actions"; the Graphiti
skill said "a due-date change always qualifies" and "keeping the graph in sync is half the job"; the
pack let an episode "ride alongside other actions"; the eval dataset failed a due-date change that
came without an episode. Of the agent's proposals that bundled an episode with a tracker write, 17
of 65 were approved, the worst rate of any kind, and the graph held a trip's flights, a device "in
transit" and an order's tracking number.

- ROUTE FIRST, in the `graph.add_episode` notes ahead of the drafting order
  (`packs._EPISODE_ROUTING_RULE`): each thing a source tells you has one home. The progress of work in
  flight belongs in the tracker, a time on a day on the calendar, and neither is repeated in the
  graph, which keeps what is still true after the work is closed, including its outcome.
- The route check: when an agent proposes an episode whose own words carry a date later than its
  `reference_time`, the propose tool hands the draft back once per session with that date quoted and
  three exits (drop the episode and keep the tracker or calendar action; restate the lasting fact
  alone; keep it and say why). It is a question, recorded as `proposal.route_checked`, and it never
  repeats, so a redraft the operator asked for is not second-guessed.
- The built-in triage charter's knowledge branch asks what will still be true after the work is
  closed and sends progress to the tracker. A governed charter is the operator's and is not touched
  by an update; a deployment carrying the old sentence changes it through a charter proposal.
- inbox-triage holds `calendar-propose` (seeded, and in its default packs): a flight or a stay now
  has a home the agent can reach. Every event is still a proposal.
- The Graphiti skill's `what-belongs` lists the tracker and the calendar as layers, drops "a
  due-date change always qualifies", "new tracked work items" and "keeping the graph in sync is half
  the job", and gains "Route first". The eval dataset no longer expects an episode beside a due-date
  change.
- Measured by replaying recorded drafts, three samples a case: of 24 drafts over eight work-in-flight
  cases, 21 recorded the work as an episode under the old briefing, 15 under the new wording alone
  and 6 with the route check, which fired seven times and never on a lasting fact. The six are two
  cases whose occurrence was already past at the source's own date. Durable facts were recorded in
  every sample of every arm (DL-213).
## 2026-11-13 — v2.84.0: The triage agent confirms its assumptions instead of acting on them

The triage agent recorded a relative of the operator as an old friend, and later another as family
because of a shared surname, without asking either time. It could ask; its charter told it to ask "if
you cannot place the sender or the relationship and it would change your handling", and it felt sure.

The built-in inbox-triage charter now names what to check. Anything the agent concludes about the
operator's world that no source states in words is an assumption: who a person is to them, that they
hold an account or a policy, that they own a thing. A graph fact or an email that states it outright
confirms it; a shared thread, a shared surname or a vendor's template does not. With no stating source
the agent asks, and says what it is assuming: "It looks like Jane Rivers is a family member. Can you
confirm, and how is she related to you?" The asking section says to ask "whenever you are about to rely
on something nobody stated, not only when you feel unsure", and that an answer with no facts in it means
no action and no record.

- **Measured before it shipped.** One deployment ran this text as a governed charter version for twelve
  days: 54 questions against 30 in the two weeks before, 22 of them citing what the graph did not hold,
  and no rejected proposal was a mistake about who a person is (two were, before).
- **Who gets it.** An agent on the built-in charter (no governed version saved) gets the new text on
  its next fresh run. A deployment whose triage agent runs a governed version is unchanged: that version
  is what it loads, and its operator edits it in the cockpit.
- **Not covered.** Whether an old obligation is still open. No graph fact answers that, and the charter
  has no trigger for it yet.
- **A trap worth knowing.** A charter pasted from a rendered markdown view loses every `<placeholder>`
  that parses as a tag, and its step numbers; the text still reads plausibly. Paste from the raw text.
  `tests/test_triage_charter_assumptions.py` holds the built-in to its placeholders and numbering.

Decision log: DL-212. No schema, unit, manifest or skill-doc change.

## 2026-11-13 — v2.83.1: The agent instructions say what the code does

`AGENTS.md` is loaded into every coding session, and the sessions follow it closely. Every rule in it
was checked against the code at v2.83.0. No rule was wrong in what it forbids, and none is removed or
weakened. Several described the code as it was some releases ago, or stated a rule more absolutely
than the code it guards:

- **The suite's time.** The file said the sequential gate takes about 4 minutes. It takes about 11
  (some 6,500 tests on a Pi 5), which is long enough to outlive a default command timeout. The
  `pyproject.toml` comment carried the same figure and is corrected with it.
- **The runtime tier.** It was described as "Pydantic AI 2.0 + Claude" that can "only propose + read".
  The runtime drives whatever model the LiteLLM proxy serves, and it holds more than proposals and
  reads: triggers that touch only Central Command's own state, sandbox work, and MCP tools the
  operator marked ungated. The rule is now stated as what it protects: the runtime holds no
  credential, and every tool that changes an outside service is a `propose_*`.
- **The import boundary.** The ban on `runtime/` importing the gateway is a ban on imports, and a
  guard test walks them. The file now also says that the runtime reaches `central_command.api`
  lazily, and that this is the shape as built, not a route for new writes.
- **Fresh runs and the charter.** "If you add a third fresh-run path" dated from when there were two.
  There are eight; the rule now says every fresh-run path loads the charter.
- **`system_prompt=` and skills.** The rule is about the charter. Skill guidance travels through
  `Capability(instructions=…)` and is read live on every run; the file now says so.
- **Dismiss.** Dismissing an approved proposal that is waiting on an outage resolves its task
  FAILED, never DONE. The file described only the first form.
- **Smaller corrections:** the seeded schedules that are born disabled are all of them but
  `retry-sweep` (the list named five); the task-creation limits are settings with defaults; agents
  that hold no tools take no `deps`; sandbox egress excludes link-local addresses; the shape check
  of `ARG_SPECS` is not the kind of propose-time guard the next rule warns against;
  `scripts/m5_acceptance.py` performs a real Jira write; the single-node profile spells the LiteLLM
  salt key `CC_LITELLM_SALT_KEY`; n8n hosts the calendar façade as well as the mail one.

Documentation only: no code, schema, unit, manifest or skill-doc change. Not changed here, and still
carrying the older wording: the runtime's description in `docs/ARCHITECTURE.md`.

## 2026-11-12 — v2.83.0: The reviewer sees what the graph already holds beside a proposed episode

An episode proposal read "holds a checking account at CU Example ending in 7731" while the graph
already held "has held a checking account at Example Credit Union since 2025-10-01". Nothing at
review showed the second sentence: the operator approved a restatement, or an institution under a
second name, without a way to know. The agent is now briefed to look the thing up before it drafts
(v2.82.10); this is the same lookup for the person deciding.

- `GET /proposals/{id}/graph-known` (cockpit RPC `proposals.graph_known`): for each
  `graph.add_episode` action, the facts the graph returns for the episode's name and body (six) and
  the entities for its name (three), read in the scope the episode would land in: the shared read
  set for a `shared` episode, the owning agent's partition plus its reads for a `private` one
  (`for_agent`, else the drafter, as the Executor routes the write).
- The Decisions pane shows a "Graph already holds" block under each proposed episode of a proposal
  awaiting the operator, loaded after the pane opens so the card never waits on the search: each
  fact with its window, each entity with its summary, "nothing found" when the graph holds nothing.
- Advisory only: it blocks, flags and changes nothing. A failed read is the graph read routes' 503
  with its reason and renders as a warning, never as "nothing found"; no retry, no time budget.

## 2026-11-12 — v2.82.10: An episode is written about the thing learned, not the message that taught it

A transfer confirmation taught the triage agent that an account exists, and the episode it proposed
recorded the account and the transfer: "holds an account ending 7731. As of 2026-08-07, transferred
$2,500 …". The operator had been trimming the same rider out by rejection for weeks (a payment, a
points balance, a renewal reminder, the news in a relative's letter), and half of the agent's episode
proposals came back. The briefing was source-shaped throughout: "a distilled claim … naming issue
keys, dates, and people", "you are writing the source, and the graph derives the rest", a list of
episode-worthy facts from a work team's schedule, one worked example (a promo mail), and a line that
made a new number or date the thing that qualified an episode as new. The skill also said "one
proposal, one episode", against the pack, which pushed a second fact into the first one's body.

- The `graph.add_episode` notes (every graph-proposing agent's capability section) gain a drafting
  order, `packs._EPISODE_SHAPE_RULE`: name the thing, read what the graph already holds about it
  (searching for the thing, not only the identifier in the source), write the delta under the name
  the graph already uses, and judge the event that revealed it separately with the retention test.
  A change of status is its own episode in the same proposal, one episode per thing; a routine
  occurrence leaves no trace in the body, and is never needed there as proof. A figure belongs when
  it describes the thing (a plan's price) and not one occurrence of it (one payment). A second
  worked example covers the transfer case. "A version adding a number, date, or decision is new"
  is replaced by "a fact is new when it adds an attribute of the thing".
- The Graphiti skill agrees with the pack: `what-belongs` gains "The source is not the fact", the
  operator's-world facts the list lacked, "one episode per thing" in place of "one proposal, one
  episode", and a receipt-versus-account example; the guidance says every sentence becomes facts.
- Measured before the cut by replaying recorded triage drafts against the local model from the
  context each had, three samples a case: first drafts from transactional mail carried an occurrence
  in 12 of 15 drafts under the old notes and 3 of 15 under the new. A REDRAFT after a rejection is
  not changed by any briefing (12 of 12 both ways): the agent reissues its previous body and patches
  what the feedback named. A redraft whose predecessor was clean stayed clean (3 of 3). Two
  alternatives measured no better and are not shipped: required "about" and "already known"
  arguments, and a sentence on the rejection message (DL-210).

## 2026-11-07 — v2.82.9: The mail's age reaches the backlog mail it was written for

v2.82.6 added the "[queue context] This email was received on …, N days before today" line to the
triage prompt, for months-old backlog mail being read as current. Read the next evening: 65 of the
76 backlog sessions after the v2.82.7 restart had no line; the 11 that did were rows a failed earlier
attempt had already hydrated, and the 4 live-feed sessions. A backlog row is a refs-only stub when
the claim's SQL runs — `received_at` NULL — and `ledger.hydrate_work_item` fetched the message
afterwards, persisted the date to the row and set the text and subject on the in-memory item, but
not the date; the dispatcher frames the prompt from that item, so `_with_age_context` saw None and
left the prompt alone. The age test handed the function a pre-filled item and never walked the path.

- `hydrate_work_item` fills `received_at` on the in-memory item the way it already fills the row:
  the enrollment-time date when there is one, the provider's otherwise.
- A test drives a refs-only stub through the hydration with a stubbed façade and asserts the line.

## 2026-11-06 — v2.82.8: A dismissal's age is how long it has waited on the operator, not when it was enrolled

A no-action claim parked minutes ago sat in the Decisions inbox reading "8d ago", with the section
label red at "oldest: 8d", for a mail sent a year earlier. The dismissals list aged, sorted and
labelled each row by the work item's `enrolled_at`, which for every backlog row is the day of the
backlog import: the one visible time matched neither the mail nor the wait, and the "oldest" label
could never go quiet. Proposals and operator asks already aged from the moment the ask was made;
dismissals were the only section aged from queue entry. The parking write recorded no time of its own.

- `work_item.parked_at` (additive): set by `mark_dismiss_pending`, cleared by a reopen so the next
  park starts the wait again, left alone by a confirm (`terminal_at` is the other end). The schema
  backfills unstamped DISMISS_PENDING rows from the claim that parked them, once.
- `decisions.list` orders dismissals by `parked_at` and sends `received_at`; the cockpit ages the row,
  the chip, the "oldest" label and the detail header from the park, and the detail header names the
  mail's own date beside it as context ("mail from 30 Sep 2025"). A backend that has not sent
  `parked_at` yet falls back to `enrolled_at`.

## 2026-11-06 — v2.82.7: A verification row is judged against its own episode's text, not its proposal's first

The Verify tab showed "Rivers is a close friend of Doe" flagged for inventing exactly that fact, with
the approved text of a different episode above it. The proposal carried two `graph.add_episode`
actions (inbox-triage bundles two routinely) and the Executor wrote one verification row per action,
but `graph_auditor._approved_episode` looked the approved text up by proposal id and returned the
FIRST episode action whatever the row — so every second episode was judged, displayed and remediated
against its sibling's text. Eight live proposals since 2026-10-14, every second row flagged for
"dropping the central claim" and "inventing" facts that were its own text; six confirmed by hand,
one marked PROBLEM, and that remediation deleted four correct facts from a January mail (DL-209).

- `_approved_episode` matches the row to ITS action: by `episode_name` (the action's `name`, stamped
  on the row at execute time), and, should a proposal name two episodes alike, by the body the row's
  ingest job sent; a row naming none of its proposal's episodes gets no text and parks
  `no_approved_text`, loudly, instead of a judgment against a sibling. The remediation walk and the
  pre-queue enqueue take the same path. The cockpit's "approved text" and the curator's brief read
  the same function.
- Past verdicts are not rewritten: the record says what the auditor was shown.

Enforced by `tests/test_graph_verification.py` (a bundled proposal's rows each get their own text; a
re-check of the second episode inherits that episode's; two of one name are told apart by the job
body; a row naming none parks without text; the cockpit shows each row its own).

## 2026-11-06 — v2.82.6: The triage agent is told how old the mail is, a confirmation is never a fact's time, and the reviewer sees an episode dated to the proposal instead of its source

Working the backlog, inbox-triage read months-old mail as current: in ten days it proposed 27 tasks
from mail older than six months and the operator dismissed 22 of them, and 18 of its 78 graph
episodes carried the proposal's own date as `reference_time` — the graph said a December registration
"was completed as of 2026-11-05". The date was never missing (the charter stamps today's date, the
mail's Date header is in the prompt, `current_time` exists, every session searched the graph first);
nothing did the subtraction, and the graph pack called "the moment the operator said it" a valid
source instant (DL-208). None of the three changes is a rule for the agent.

- The dispatcher states the mail's age as a fact beside the recurrence note — "This email was
  received on 2026-01-20, 290 days before today (2026-11-06)." — computed in code, absent when no date
  is known. The claim rows now return `received_at`.
- The graph-propose pack's `reference_time` guidance names the source's time and the date the
  operator gives; the operator confirming a fact is when the agent learned it, never when it became
  true, and a claim true as of the source says "as of".
- `policy.check_actions` takes the session's source time and flags
  `reference-time-is-the-source-time` when an episode from mail at least 30 days old is dated within a
  day of today; the Decisions card and the decision record carry it.

Enforced by `tests/test_email_age_context.py` and `tests/test_policy.py`.

## 2026-11-05 — v2.82.5: A queued model probe is a busy slot, not an outage, and a toast can be swiped away

The cockpit showed "llm down for 3m … ReadTimeout" while triage was running normally. The retry
sweep's model probe is a one-token completion with a five-second clock; the model server queues
requests first-in-first-out behind whatever is generating, and a triage turn over a long prompt holds
the slot for minutes, so the ping waited its turn, timed out, and the sweep wrote an outage. Twenty
such "outages" of 5 to 68 minutes in five days, every one carrying ReadTimeout, every one with a
session or a graph extraction mid-generation (DL-207). Parked resumes and retries waited them out;
the dispatcher and the ingest worker, which do not gate on the model probe, kept going.

- `probe_llm` reads a completion the proxy accepted and had not answered within the probe timeout
  as a queue, not a verdict: it asks the proxy's admin plane whether it is there (the existing
  liveliness probe), and that answer is the probe's. A refused connection still raises, a 429 or
  5xx is still down. The cache's backstop allows the second round trip.
- A toast can be swiped away, either direction, with a mouse or a finger (one Pointer Events
  handler); a swipe is an explicit act, so it dismisses an error toast too. The hover pause that
  keeps a toast from vanishing mid-read now listens to mouse pointers only — a finger "enters" on
  every tap and never leaves, which parked a tapped toast on a phone until it was closed by hand.
  Vertical scrolling over a toast is untouched (`touch-action: pan-y`).

Enforced by `tests/test_dependency_probes.py` (the queued-completion probe) and
`web/src/features/notifications/ToastHost.test.tsx` (the swipe, the click it ends with, and the
pause that is mouse-only).

## 2026-11-04 — v2.82.4: An email quote is re-checked against the mail the session was fed, on the first draft and on every later leg

The triage charter has asked for a verbatim email quote since v0 (`kind='email'`, `claim=<the exact
thing the email states>`), and AGENTS.md says no agent claim is trusted unverified on every path that
makes one — but the mechanism was narrower than the rule. The redraft path re-checked operator quotes
against the rejection feedback, the coach checked its citations against the record, the steward checked
document quotes against the stored document, and the most common proposal in the system, a triage
proposal citing the email it was handling, reached the Inbox with `claim_matches_source` ABSENT (not
checked), rendering as unremarkable. Found by a code read on 2026-11-03.

- `runtime/proposals.verified_email_evidence` judges every `kind='email'` entry that carries no verdict
  yet against each source message ON ITS OWN (the claimed mail, then each surveyed sibling — a folded
  sibling's words are a legitimate source), never against the framed prompt or a serialized item.
  Other kinds, an entry already judged, and a session with no mail keep the flag ABSENT.
- The first draft is checked where the source is in hand, in `run.ingest_and_propose`, because the
  work item is linked to its session only after the run returns; the dispatcher passes each message's
  stored text (whole, where `_bound_prompt` may have cut the prompt). The seam is handed a list only
  when a verdict was recorded, so `park_proposal`'s own `charter.update` check keeps its door. Every
  later leg — a redraft after a Reject or a failed execution, a follow-on after an Approve — is checked
  through the session→work-item link in `gateway._recheck_against_session_sources`, which now also
  carries the steward's document check for follow-ons.
- A `false` verdict shows as "unverified quote" in the Inbox and parks any override that would have
  decided the proposal (`overrides.review_flags`, unchanged). The deterministic test model's triage
  quote is now verbatim from the fixture email it is fed, so the suite exercises a live pairing.
- `propose_bulk_dismiss` built its evidence in code as `kind='email'` with a computed count as the
  claim ("N message(s) match this query…"), which is not a quote from any mail; it is now
  `kind='mailbox'` (the mail-rule tool's `queue` is the same shape), so a bulk dismissal an override
  decides is not parked over a count nobody could have quoted. No consumer keys on an evidence kind.

Enforced by `tests/test_email_evidence_check.py`.

## 2026-11-04 — v2.82.3: Every bolt pool tests an idle connection before reusing it, so a connection the relay or the backup dropped is replaced quietly instead of failing at ERROR and retrying

Three "Failed to read from defunct connection IPv4Address(('127.0.0.1', 7687)) … OSError('No data')"
errors reached the cockpit in one minute, and one a day had since 2026-10-26, most at 10:02Z, two
minutes into the nightly backup. None cost anything: the driver's managed transactions retried and
no graph job or session failed. The app reaches Neo4j through a loopback socat relay to a ClusterIP
on the other node, and the backup scales Neo4j to zero for its dump, so an idle pooled socket dies
routinely; the driver's default is to trust it until the first read fails (DL-206).

- `neo4j_reader.bolt_driver_kwargs()` is the one set of pool options, `liveness_check_timeout` 60 s:
  a connection idle longer than that is tested with one round trip before it is handed out. The
  reader/writer pool takes it, and graphiti-core's client — built by its constructor with the
  defaults, no option reaches it — is swapped for one that carries it, right after the constructor's
  DDL task is cancelled and before any connection is acquired.
- Nothing else changes: no setting, no relay change, no backup change.

Enforced by `tests/test_bolt_liveness.py`.

## 2026-11-04 — v2.82.2: The mail façade answers a provider refusal with 422, so a search that matches too many messages is advice to the agent, not an n8n outage

A triage session searched the mailbox with a bare `from:` query; the provider workflow fetched its
five pages of 500 ids, found more remaining, and refused ("pagination cap hit … narrow
scope_query") — by design. n8n reports any thrown sub-workflow error as HTTP 500 `{"message":
"Error in workflow"}`, and every 5xx is an outage to the failure taxonomy, so the read parked as
"n8n down", the session failed, and the item retried on its backoff with the same search. The
`mail_search` tool had carried the right sentence since 2026-09-02 ("narrow it with an explicit
after:/before: window") and could never reach it. Reproduced from the host: `from:myprotein`
refuses in 1.5 s, the same sender over 730 days answers 827 refs in 0.7 s, so no rate limit and no
outage (DL-205).

- `cc-email-facade` answers through Respond nodes: the provider call routes a thrown error to its
  error output, a classifier maps the refusals the provider states in words (page cap, unparseable
  query, bad mode, missing field) to **422** and everything else — auth, rate limit, transport, an
  unreadable page, any sentence it does not know — to **503**, fail-safe toward "outage", and the
  body carries the provider's own sentence instead of "Error in workflow". A 200 envelope is still
  the first item's JSON, byte for byte. A failure before the provider is called (wrong token,
  missing mode) is unchanged.
- No app code change: `ProviderStatusError` already carries the status, 422 is semantic, and
  `mail_search` hands the agent its narrowing advice. The updater's n8n import applies the workflow.

Enforced by `tests/test_n8n_workflows.py` (the routing, and the classifier run under node) and
`tests/test_mail_read.py`.

## 2026-11-03 — v2.82.1: Compaction counts the prompt once, and the summary never thinks

A review of twelve inbox-triage sessions put about a third of their wall time inside context
compaction calls that the sessions did not need. Two defects, one release:

- **The density calibration counted cached tokens twice.** Every live model speaks chat-completions
  to the proxy, and on that wire `prompt_tokens` is the whole prompt; the cached part is reported
  again under `prompt_tokens_details.cached_tokens`, which pydantic-ai surfaces as
  `cache_read_tokens`. `context.record_density` summed the two, so with half a prompt cached the
  measured chars-per-token fell ~1.5x, every estimate rose ~1.5x, and the summariser fired near 60%
  of the real window (ten compactions in eight sessions whose real peak never passed 60%). It now
  calibrates on `input_tokens` alone. Nothing else about the window changes: the overflow clip,
  the pressure note and the operator's thresholds read the corrected estimate.
- **The summary runs with thinking off.** The summariser inherits the session's model, and with
  it the session's thinking level; at the deployment's default it deliberated for 9-21k tokens
  before writing a 3-6k-token summary — the largest generations in the proxy's log, 160-360 s
  each. A summary is transcription, not judgment: `context.summarize` now asks for `off` through
  the model's declared thinking mechanism (`models._thinking_body`), keeps every other pinned
  setting, and sends no control at all when the model declares none, so an undeclared model is
  unchanged.

Not in this release, recorded for the operator: the deployment-level default thinking for the
local alias is a LiteLLM row setting, not code — set it deliberately and resend every extra key
when editing the row, because the proxy's update endpoint rebuilds the parameter block from what
it is given.

## 2026-11-03 — v2.82.0: The app holds no clock on a model call shorter than LiteLLM's, never re-sends on its own, and a queued resume is never mistaken for a dead one

On the first busy evening after v2.81.0 the single FIFO model slot built a fifteen-minute queue and
the cockpit reported timeouts against a "healthy" model. Every one of those calls had succeeded
upstream. The queue was manufactured by client defaults nobody had chosen: the OpenAI SDK's 600 s
timeout and two automatic retries re-sent ten 26-37k-token agent turns as fresh requests behind
their still-running originals; the new claim-time entity extractor gave up at 180 s and the
dispatcher claimed the next copy of the same mail into the same queue; and the retry sweep's
orphan rule, a 900 s age, judged four merely-queued resumes "died with its process" and re-drove
them, so one session answered the operator twice and a duplicate proposal reached the Inbox.
LiteLLM already declared the operator's 6000 s per-model timeout and owns the retry (DL-204):

- One clock, one client: `integrations/http.llm_timeout()` (connect only) and
  `integrations/http.openai_client()` (`max_retries=0`, the trust settings). The agents' provider
  (`OpenAIProvider(openai_client=...)`), the graph client and the extractor all take them, so the
  only timeout on a completion is LiteLLM's per-model one, whose 408 the failure taxonomy already
  parks as transient. The agent path now honours `CC_CA_BUNDLE` / `CC_CLIENT_CERT` too.
- The orphan test is "armed before this process started" (`orchestration.PROCESS_STARTED_AT`),
  not an age: a resume dies only with its process, and arming stamps the row. The startup sweep
  now lands the previous process's orphans at once; the recurring sweep can never re-drive a queued
  one. `CC_DISPATCH_STALE_CLAIM_SECONDS` keeps its one job, stale CLAIMED items.
- LiteLLM declarations: `general_settings.cancel_on_disconnect: true` (a caller that goes away
  takes its upstream request with it; measured on the deployed image: generation stops within 2 s
  of the disconnect, versus running to the token cap without it; read at proxy start, so the
  updater's ConfigMap refresh rolls `cc-litellm`), and `graphiti-llm`'s registration timeout 300 ->
  6000 to match `cc-default` on the shared slot. `register-models.py` is create-only, so the EXISTING
  `graphiti-llm` row keeps 300 until the operator sets it in the LiteLLM UI (it reads as drift
  until then).
- Not changed: the LLM probe still answers from LiteLLM's response cache (the operator's call,
  2026-11-02); the queue itself is as long as the slot makes it, it just costs nothing extra now.

Enforced by `tests/test_llm_client_clock.py`.

## 2026-11-02 — v2.81.0: The dispatcher holds everything related to a busy item until it is fully complete, and "related" includes the things a mail is about

The relatedness lock decided "busy" from the proposal table, so three states with no proposal to key
on each let a related item start a second session: a question parked for the operator, a rejected
draft being redrafted, and a failed item the operator could still requeue. At the operator's ruling the
lock now reads busy from the tables — the item's own state, its session's status, its session's open
proposals and an unacknowledged failure — and holds while any of them is short of complete (DL-203).

- **Busy is anything short of fully complete.** Claimed, pending a fold or a dismissal, processed or
  folded under a session that is not `DONE`, owing a proposal not yet executed, or `FAILED` and not yet
  acknowledged. The hold ends by itself when the session lands, the proposal executes, or the operator
  acknowledges the failure; nothing is unlocked by hand. One definition (`repo._BUSY_ITEM`) feeds the
  claim, the post-hydration re-check and the semantic freeze's comparison set.
- **A fourth key: the entities.** At claim time, after hydration, the triage model extracts the things
  the mail is about ("porsche", "usaa", an order number) and the dispatcher stores them as text on the row
  (`work_item.entity_keys`, additive schema). Two items sharing one entity are related whatever their
  thread, subject or sender. Places, the operator and mail providers are hubs and never keys. A model that
  is DOWN releases the item transient on `llm`, attempt handed back, exactly as an embedder outage does; an
  unparseable answer is retried once and then loud. `CC_ENTITY_KEYS_ENABLED=false` switches the layer off.
- **The hold is visible.** `GET /api/dispatch` carries `held` (the count of claimable rows waiting and the
  items holding them, each with its session status and open proposals), the loop's `reason` says so
  instead of "queue empty", and `dispatch.held` is emitted whenever the holders change.
- Docs: `QUEUE.md` "What holds an item"; PRD FR-24; the integrations bite mark; DL-203.

## 2026-11-02 — v2.80.2: The self-check's redaction exemption is exactly a dotted module path's head

v2.80.1's exemption was wider than the defect needed: a short or lowercase secret inside a longer
token went unmasked. Every occurrence of every secret is masked again, whatever its length or shape,
except the head of a dotted module path (`central_command.graph_reembed`), which is all the dev-default
database password needed. No other behaviour changes.

## 2026-11-02 — v2.80.1: The re-embed check tells an unreadable dump from a corrupt one, and the self-check stops masking the package name

Two message fixes found on the first use of v2.80.0; no behaviour changes beyond what is printed.

- `graph_reembed check` no longer reports a dump the current user cannot open as "fails gzip -t". It
  now says the dump cannot be read by the current user and names the fix (`sudo chown <user> <dump>`,
  or run the module as a user that can read it); "fails gzip -t" is kept for a dump that opens and
  then fails to read through. The nightly backup writes dumps root-owned 0600, so a venv run needs the
  chown first (the runbook says so).
- The application self-check no longer prints `python -m ***.graph_reembed status` when the database
  password is the dev default `central_command`: a generic secret value is masked where it stands as
  a credential (a DSN password, a standalone value), not inside a module path. Rotating a
  dev-default Postgres password is the operator's separate fix.
- The patch drift test assumed an unpatched install and went red after the first apply of v2.80.0; it
  now derives the upstream seam from the patch itself.

## 2026-11-02 — v2.80.0: The graph declares its embedder, refuses a wrong one, and is re-embedded offline by one command

epic-embedder-integrity. Ten commits since v2.79.0 (`v2.79.0..4f786415`), from seven stories.
No value, host or account appears here.

The graph now records the embedder it was built with, and refuses to answer through a different
one. Changing the model is a LiteLLM re-point followed by one offline command behind a fresh dump.

**Applying this release closes the live graph until the first use.** Within one sweep (300 s) of
the apply, the outage banner shows `embedder` down with "graph has vectors but no embedder record ;
run: python -m central_command.graph_reembed status". Graph reads and curation writes park,
extraction waits, and the self-check row `graph-embedder` FAILs with that remedy. Nothing is lost,
and the first use below opens it.

**`min_upgrade_from` stays `2.77.0`, and this is a reviewed update** because the bundled graphiti
skill docs change. No verdict is due: the library is current, so the updater posts the changed
`operations` doc itself. The `graphiti-patches` step applies the third carried patch, and
`graph-patches` then reads "carries all 3 fixes". The `n8n` phase re-imports nothing new.

### The record and the gate

- **The graph holds a record of its embedder:** alias, width, epoch, state, text recipe and three
  canary vectors, on one `CCGraphMeta` node. An empty graph declares it on its first write.
- **One cached check closes every graph read and write on a mismatch:** vectors with no record, a
  different alias or width, a stored vector of another width, a different model behind the alias
  (a same-width swap included, by the canaries), or a migration in progress. New settings:
  `CC_EMBEDDER_CHECK_TTL_SECONDS` (30) and `CC_EMBEDDER_CANARY_THRESHOLD` (0.999).
- **The write gates hold too.** The curation writer refuses a mismatch, and the ingest worker
  claims only deletions, which need no embedding, while the graph is closed.

### The held outage

- **A mismatch is the `embedder` dependency DOWN, with its reason on the banner.** Work parks,
  spends no attempt and resumes by itself. The sweep records it within one tick and clears it with
  one `dependency.up` once the record and the configuration agree.
- **`GET /api/outages` gains `error` while a dependency is down.** A probe error shown there carries
  no URL userinfo or key. The Systems page's Graphiti card names the embedder, its epoch and state.

### One text recipe and the third patch

- **An entity's vector is its name, a newline and its summary, everywhere.** The curation writer,
  the re-embed and a third carried graphiti-core patch share `embedding_text`. The patch is local
  with no upstream number, and goes only if graphiti-core embeds the summary itself.
- **Extraction holds between the app update and the patch step,** and its jobs stay queued. Reads
  are not affected by that hold.

### The module

- **`python -m central_command.graph_reembed status|check|run` is the operator's command line, and
  nothing else's:** no agent tool, route or heartbeat action reaches it. `check` is read-only: the
  alias preflight, the alignment probe and the backup interlock. `run` re-embeds every entity, fact
  and community in place under a closed gate, rewrites the record and verifies. A killed run leaves
  the graph closed, and a re-run finishes it.
- **A fresh dump is required and never taken for you.** `run` refuses one older than
  `CC_GRAPH_REEMBED_BACKUP_MAX_AGE_SECONDS` (3600) by its name stamp, and refuses to start within 15
  minutes of the nightly backup. Rollback is the dump, or re-pointing the alias back and running
  `run` again.
- **A width change ends `awaiting_config`** and names the `CC_EMBED_DIM` to set before
  `run --finish`. The three `CC_EMBED_DIM` refusals in the installers stay refusals and name the
  module. Runbook: `deploy/k3s/README.md` section 9a.
- **Rehearsed end to end on a copy of the live graph:** two cycles, a kill mid-pass, two epochs. It
  found two defects, both fixed here: the deployed proxy string-encodes `litellm_cache_params` on
  `/cache/ping`, which the vendored document shows as an object, and the driver warned on every read
  of a record that did not exist yet. One new event: `graph.reembed.run`.

### First use

Straight after the apply, from the live checkout's venv:

```
sudo systemctl start cc-backup.service
python -m central_command.graph_reembed check
python -m central_command.graph_reembed run
```

It runs under the same alias and width, so nothing is restarted. It re-embeds every entity under
the one text recipe and writes the first record. A few hundred vectors take about a minute plus the
35-second wait. The banner clears within one sweep.

### The record

- **Removed:** `scripts/oneoff/reembed_graph.py`.
- **Decisions.** DL-149 amended, DL-202 added. PRD FR-33 (c) is amended to the offline shape on the
  operator's authority.

### Operator notes

- **`run` uses the checkout's `.env` for Postgres as well as Neo4j.** On a model or width change it
  clears `work_item.embedding` in that database. A rehearsal against a scratch graph needs a scratch
  database too.
- **Not guarded.** Nothing locks against two `run`s at once.

## 2026-11-01 — v2.79.0: Work-site safety: Jira issue types come from the instance, the availability read fails closed, and a calendar delete is never a hard delete

epic-work-site-safety. Seven commits since v2.78.0 (`v2.78.0..7196aba1`), from four stories.
No value, host or account appears here.

An agent now reads a project's issue types instead of guessing them. The EA never calls a day
free unless it saw the whole day. An Exchange calendar delete goes to Deleted Items, and nothing
is hard-deleted.

**`min_upgrade_from` stays `2.77.0`, and this is a reviewed update** because the bundled Jira
skill docs change. No verdict is due: the library is current. The updater's `n8n` phase
re-imports `lib-google-calendar.json` and `cc-calendar-facade.json`, which carry the new
`get_event` mode and the list node's empty-day rule.

### Work-site safety

- **Jira issue types come from the instance.** A new read, `jira_list_issue_types(project_key)`
  (both flavours; each type's id, name and whether it is a sub-task; cached per project for five
  minutes), is what an agent reads before `jira.create_issue`. `issue_type` is now required and the
  constant list, the `Task` default and the type-name check are gone; Jira's own 400 is the only
  validator and a bad type lands FAILED for a redraft.
- **The availability read fails closed.** The EA's day is free only on a complete, successful list.
  A truncated window, a missing event list, a provider answer that is not a calendar list, a failed
  read or an unconfigured provider reads "availability unknown" in data and in words, never an empty
  day; an outage still parks the read. An Exchange-only site now counts as configured. A complete
  empty day is still free: the Google calendar workflow's list node treats `kind: calendar#events`
  without `items` as an empty list, and answers `ok:false` on a 2xx with neither.
- **A calendar delete is recoverable.** On Exchange it moves the event to Deleted Items
  (cancellations go to the attendees only when the account is the organiser; an organiser that
  cannot be compared raises); the hard-delete fallback and the swallowed error are gone. On Google
  the event becomes `cancelled`. The Executor reads the event first and its result line is the
  restore record, with the title and organiser quoted and capped at 200 characters. A new
  `get_event` mode joins both calendar workflows.

### The record

- **FR-27 now says what holds, and DL-201 records the operator's rulings.** Mail and meetings keep
  the approval gate as their explicit second step: `mail.send` and `mail.move` stay dormant and
  ungranted, with no draft step, invitation step or mail trash.
- **Skills.** The Jira skill's references point the agent at `jira_list_issue_types`.
- **Internal.** The registry gains one read row, `jira.list_issue_types` (97 capabilities).

### Operator notes

- **Known gap, by the operator's decision.** Google's list mode emits no `event_id`, so on Google
  an agent cannot take an event id from a read. `docs/ARCHITECTURE.md` records it, and this release
  does not fix it.
- **Until the `n8n` phase has run,** a Google delete fails loudly, because the old workflow refuses
  `get_event`. Code and workflows land together only through the updater.
- **Not yet met live.** The Exchange delete is proven by tests that construct the call and has not
  met a real server. An organiser address that is an alias of the primary address reads as a
  non-organiser and sends no cancellations. Which shape Google sends for an empty day is also
  unobserved; the list node accepts both.

## 2026-11-01 — v2.78.0: re-run a session under the current charter, see what cannot be undone, and inventory the Confluence macros

epic-cockpit-rerun-reversibility-macros. Twenty-two commits since v2.77.0
(`v2.77.0..a56e8e2f`): eight stories in fourteen commits, seven from the release rehearsal
(six fixes and one test) and the refactor sweep, plus the floor's test pin moved at the
release gate. No value, host or account appears here.

**This is the first reviewed update, and it sets `min_upgrade_from=2.77.0`.** It is the
first release after the v2.77.0 steps to change a bundled doc, so an install older than
v2.77.0 is refused at resolve: its updater would merge these docs with no review and no
refresh. This closes epic-skills-refresh-on-update story 12.

### Re-run under the current charter

- **A cockpit action closes a finished run and runs its inputs again.** A task run, an
  orchestrator project run, a conversation or an email triage run closes with its record
  kept (`closed_reason='rerun'`), the same inputs run in a fresh session under the charter
  current now, and both sessions show the link, on the sidebar row and in the header, with
  a jump. Sessions are never destroyed and a re-run is never a resume (DL-200).
- **The record decides which sessions qualify.** `gateway/rerun.py` holds one table, a row
  per kind saying where its inputs live and which fresh-run entry starts it. A conversation
  re-runs from the operator's opening message only, with its model settings copied. An email
  keeps its link to the old session until the new run's terminal mark. Coach, heartbeat,
  steward, consult, document, wiki-repair and discussion sessions refuse with "no stored
  inputs"; a kind the table does not list refuses. A RUNNING session, an existing re-run,
  an update hold and a decided proposal still landing refuse for every kind, and a project
  with a child not terminal refuses too. A refusal changes nothing and shows its reason.
- **One transaction.** The close, the withdrawal of undecided proposals and open items, and
  the return of the task or work item are one claim, so no approval or parked resume can land
  between them. `session.rerun` goes on the log before the start it authorises.
- **Every session records its charter.** `session.rerun_of`, `session.rerun_by` and
  `session.charter_version` are new columns. The stamp is taken at creation (a lane opened
  empty, at its first turn); 0 is the built-in charter. The header says "charter v3", says "a
  newer charter (v5) exists" when stale, and reloads on a charter edit. Re-run names the two
  versions. Sessions from before this release read "charter unknown": nothing derives it.
- **A start the task moved past is void, for every task.** A task start that waited on its
  agent's lane now stands down if the task moved meanwhile, so a cancelled queued task stays
  cancelled. It used to run anyway and return to IN_PROGRESS.
- **A re-run attempt that died keeps the chain.** A retry after a DOWN dependency or a process
  restart links to the attempt before it, so the old session keeps its task, its email and its
  subject. A re-run queued behind a busy agent says it is queued, and fills in when it starts.

### A finished run stays on screen

An older bug the rehearsal found: a finished run opened from Tasks or Activity disappeared at
the next refresh, because the cockpit fell back to the default agent when the current session
was not in the sidebar's list. It now stays. A finished re-run pair is also on the list, under
the closed-sessions toggle.

### The inbox mark and the graduation bar

- **The inbox shows each action's server-held reversibility mark** and whether the capability
  needs an acknowledgement, joined from the registry when a proposal is opened; an irreversible
  action has its own badge. The agent-written field stays in the record and is shown and read
  by nothing.
- **An irreversible class never graduates to the auditor** (DL-199). The registry refuses
  `default_gate="auditor"` on an irreversible row at load, and an auditor approval of an
  irreversible capability decides nothing: the proposal stays with the operator, and
  `proposal.graduation_barred` carries the reason. `GET /audit` lists `barred_classes`.

### The macro inventory

- **`scripts/confluence_macro_inventory.py`** inventories the Confluence instance's macros from
  an operator-built sampler page and CQL usage, and writes a dated, version-stamped inventory
  in the profile field's shape to the skill overlay, never inside the checkout. Verbatim macro
  blocks come only from the sampler page; other pages contribute a count and a reduced pointer.
- **`docs/CONFLUENCE_MACROS.md`** is the operator runbook: the three moments, the sampler page,
  the command and its exit codes, the re-import. `scripts/atlassian_probe.py` prints the
  Confluence version to compare with the inventory's stamp.

### The documents

`docs/ARCHITECTURE.md`, `docs/DESIGN.md`, `docs/PRD.md`, `AGENTS.md` and the decision log say
what is built. Six bundled docs change, deliberately: `skills/confluence/SKILL.md`, its
references `cql.md`, `instance-profiles.md`, `macro-discovery.md` and `storage-format.md`, and
`skills/central-command-conventions/references/proposal-and-gate.md`. Internally, the re-run
chain's reads share one SQL helper.

### Operator notes

- **What the Update dialog should show:** a review of the six bundled docs, none needing a
  verdict, with Apply enabled. The library was re-imported on 2026-10-31, so the base is the
  current text. A doc listed as needing a verdict means the library changed since then: decide
  it in the dialog. The update's log shows the `skills` phase for the first time, and each
  changed doc's history gains a version added by the updater.
- **The upgrade floor:** `min_upgrade_from=2.77.0`. Apply v2.77.0 first.
- **After the Apply, read:**
  1. `verify.sh` and the schema phase: `session` has `rerun_of`, `rerun_by`, `charter_version`.
  2. Existing sessions read "charter unknown"; a new one reads "charter vN".
  3. Open any finished run from Tasks or Activity and leave it for a minute: it stays on screen.
  4. Re-run one finished task from the notice: both versions named in the confirmation, the old
     lane locked with the link, the pair under the closed-sessions toggle, the new session's
     chip current.
  5. A proposal on an irreversible capability, if one is parked: the red badge. No need to
     create one on purpose.
  6. `GET /audit` lists `barred_classes`.
  7. Build the sampler page, then run the inventory. Until the page exists it exits 1 with "no
     sampler page", which is the expected result.

## 2026-10-31 — v2.77.0: the bridge — bundled skill docs follow the release, and the operator decides the ones they changed

epic-skills-refresh-on-update. Fourteen commits since v2.76.0 (`v2.76.0..3266cdbd`, ten
stories and three test follow-ups, plus one route fix the release rehearsal found) end
the stale library. Bundled docs were imported create-only, so a release that changed a
reference doc never reached the library. Now a doc the operator did not change follows
the release, and one they changed is decided in the Update dialog and never resolved
automatically. Behaviour comes first, then the test suite, then the documents. No value,
host or account appears here.

**This is a bridge: its updater steps take effect from the NEXT update.** The update INTO
v2.77.0 is run by the installed v2.76.0 `cc-update.sh` (single-node: the pre-merge
`update.sh apply`), which has none of them, so this apply reviews nothing, gates nothing
and has no `skills` phase. Its schema phase lands the new columns and tables, and
everything the running API and cockpit serve is live once it is applied. The first update
after this one runs the steps for the first time. **This release changes nothing under
`skills/`**: its updater would merge such a change with no refresh, and the doc would read
as `modified` at the next update against a base the library never received.
**The first later release that changes a bundled doc must set `min_upgrade_from` to
2.77.0.** `min_upgrade_from` is unchanged here. Apply v2.76.0 first: going from v2.75.0
straight to this release would merge v2.76.0's marker edits with neither review nor
refresh.

- **A version posted from a bundled file records where it came from.** `skill_doc` gains
  `bundled_release`, `bundled_path` and `bundled_hash` (sha256 of the text as stored, after
  the frontmatter strip and the overlay render), and the new content-addressed
  `skill_bundled_text` keeps each text the library received, so the three-way base never
  depends on a git ref. A hand post stamps nothing. A doc imported before this release has
  no provenance, and its base is the installed tree's file, which is exact for the first
  reviewed update because this release changes no doc.
- **One module computes the review: `central_command/skills/refresh.py`.** Per bundled doc
  it compares ours, theirs and base as the library stores them: `unchanged-upstream`,
  `unmodified`, `modified`, `retired-upstream`, `retired-locally`, `new`, `local-only`, and
  one `skill-retired` row per retired skill. "Modified" is decided only against base, and a
  `modified` doc carries `git merge-file --diff3`'s output with its markers; a clean merge
  still needs a verdict. It computes everything and then writes one transaction to
  `skill_doc_review`, keyed to the target: another target's rows go, and a verdict survives a
  recompute only where `ours_hash` and `theirs_hash` are unchanged. A review that cannot be
  computed stores nothing and leaves the gate closed.
- **The command line opens the database directly**, so it answers with the API up or
  stopped, from the checkout's `.env`: `python -m central_command.skills.refresh review`
  (exit 0 stored, 2 could not), `check` (0 clear, 3 unresolved, each doc named, 2 could not;
  it recomputes, so the gate answers for the library as it is now) and `apply [--actor
  updater]` (0 done or nothing due, 1 a row failed, 2 could not run, 3 unresolved), each with
  `--target` and `--ref`. New optional setting `CC_REPO_ROOT`, the one root seam; blank means
  this checkout, which is what every deployment wants.
- **The apply posts the stored review, row by row, and never edits in place.** One
  transaction per doc, re-verifying `ours_hash` under a row lock and `theirs_hash` against
  the target; a mismatch records `apply_error` and the run goes on, and a row with `applied_at`
  is skipped, so a re-run posts only what is missing. `added_by` says who decided the bytes:
  `updater` for `unmodified`, `new` and an untouched `retired-upstream` doc, `operator` for a
  verdict. Keep-mine posts a new version of ours with the target's provenance, so the base
  moves. Title and summary follow the guidance doc only when its text is the release's. A
  whole new skill is created from the target's frontmatter with its `default_agents` seeded
  create-only; an existing skill's grants and a skill the operator retired are left alone.
- **Routes and RPC.** `POST /api/skills/update-review` computes; `GET .../{target}` serves
  the texts, each hash-checked (409 means recompute, except on a row an apply has touched);
  `POST .../{target}/items/{skill_id}/{doc_key}/resolve` takes one verdict bound to the
  hashes the operator saw (409 stale, 422 an edit still holding a conflict marker);
  `POST .../{target}/apply` (409 unresolved); `GET /api/skills/update-review` is the light
  read of the one stored review, with no texts and no git. RPC: `skills.update_review`,
  `skills.update_review_get`, `skills.update_review_resolve`, `skills.update_review_apply`,
  `skills.update_review_latest`. The `cc-skills` proxy forwards them.
- **The Update dialog holds Apply until every doc is decided.** A section lists the staged
  release's items with a colour-coded diff, amber conflict regions and three verdicts (take
  the release, keep mine, edit the merged text), says how many docs follow silently, and
  renders Apply disabled with the reason while anything is unresolved.
- **The Skills page says when a refresh did not fully apply**: a banner naming the count,
  with the reasons and a Retry. A row whose text moved says a plain retry cannot fix it and
  points at the dialog.
- **Both apply routes refuse over an unresolved review**: `POST /api/update/apply` answers
  409 `skills-unresolved` when docs are unresolved or no review is stored, before the hold is
  engaged, a trigger written or the runner started (k3s: `cc-update.ts`, forced or not;
  single-node: `api/update.py`). On k3s a forced apply with the API down goes on to the
  updater, whose gate reads the database directly.
- **Both updaters gain three steps, each keyed on the tree holding the module, never on a
  version:** `skills_review_stage` (a failure only warns; the cockpit computes on open);
  `skills_review_gate`, before anything changes (k3s: at resolve, ahead of the busy gate and
  the checkpoint; single-node: after the version gate, ahead of the acquire), where exit 3
  names the cockpit, anything else "cannot be proven", and "Update anyway" does not bypass it;
  `refresh_bundled_skills` after the merge (k3s: a new `skills` phase after n8n; single-node:
  right after the schema), which only warns, because a stop there would strand a merged tree.
  On k3s the module runs under `env -i` from the checkout. On single-node a rollback refreshes
  nothing and a resume skips the gate. An older tree finds no module and skips all three.
- **The create-only import at install is unchanged.** `setup.sh app` and
  `boot/skills-imported` still import only the skills the library lacks.
- **Fixed by the release rehearsal: `GET /api/skills/update-review` was unreachable over
  HTTP.** `GET /api/skills/{skill_id}` was registered first and answered 404 for a skill named
  `update-review`. The Skills banner reads over the RPC and was unaffected; handler-level tests
  could not see it, so a test now checks real route matching for every review route.

**Tests.** `tests/test_skills_update_review.py` walks every status and apply-table row against
a temp git repo, with the command line's exit codes as named nodes through the real
`python -m`. `tests/test_k3s_skills_refresh.py` and `tests/test_single_update_skills_refresh.py`
lift each updater's functions under a stub interpreter and pin their source order.
`tests/test_skills_refresh_boundary.py` pins the module's tier, the schema's shapes, the gate
strings, route matching, and the bridge rule: a release whose CHANGELOG title names it a
bridge changes nothing under `skills/` since the release before it. `deploy/k3s/verify.sh`
gains one row asserting the three columns and two tables exist. The release rehearsal ran the
whole path off the cluster against a scratch database and a fixture repo, including the real
dialog and banner in a browser.

**Documents.** DL-198 records the decision and amends DL-119 (create-only stays true at
install; updates refresh and review). `docs/ARCHITECTURE.md`, `deploy/k3s/README.md` §7, both
deploy rule files and PRD FR-23 say it as built.

## 2026-10-30 — v2.76.0: instance facts leave the public tree — a skill overlay, unit templates, a required compute key, and a guard that keeps them out

epic-instance-facts-relocation. Fifteen commits since v2.75.0 (`v2.75.0..c77c0319`,
eleven stories) move everything only one deployment knows out of the public tree: into
an operator-kept skill overlay, into values the scripts derive from the machine, and
into one required answer. Behaviour changes come first, then the test suite, then what
the operator does. No value, host, address or account appears here or in the tree; the
text names roles and placeholders.

**Before applying, the operator** does three things, each an edit of their own:
(1) adds `CC_COMPUTE_SSH=<user>@<compute-address>` to `deploy/k3s/.env`. This apply is
safe without it, because the installed v2.75.0 updater still carries its old default;
the update after this one stops at its precondition without the key (below).
(2) Adds `CC_SKILL_OVERLAY_DIR=<the overlay directory, outside the checkout>` to the
root `.env`. (3) Extends the private identifier list the pre-push guard reads (kept
outside every repo) with the values this release relocates.

- **A skill overlay carries what only one deployment knows.** A bundled skill marks such
  a place with `<!-- overlay: <field> -->`. The overlay is a directory, outside the
  checkout, named by `CC_SKILL_OVERLAY_DIR` (default `<CC_STATE_DIR>/skill-overlay`),
  holding one `<field>.md` per field. At import, in the API tier, each marker in a
  skill's body is replaced by that file's text. An absent overlay or field removes the
  marker, leaves the generic text, and the import succeeds, reporting the field
  unresolved. A malformed marker, or a marker in a skill's frontmatter, refuses the
  import (422), naming the file and line. The `skill.imported` event and the import
  result carry the resolved and unresolved field NAMES, never a value. Every marker names
  one of the 19 fields of the public `FIELDS` index in `central_command/skills/overlay.py`
  (one grammar; the long form is now malformed). `python -m central_command.skills.overlay
  check [--dir <overlay>]` lists each field RESOLVED or UNRESOLVED (and unused files)
  without printing a value; it exits 1 on an unresolved or unknown field. The runtime tier
  never imports the overlay. The overlay reaches the library only when a skill is imported
  again; the apply does not re-import anything.
- **The seven k3s units that name the checkout or the account are templates.**
  `cc-backup.service`, `cc-nerve.service`, `cc-sandbox-runner.service`,
  `cc-update-stage.service`, `cc-update.service`, `cc-uvicorn.service` and
  `cc-update-tmpfiles.conf` are now `<name>.in`; the four units with no instance value
  stay plain. Four tokens (`@CC_CHECKOUT@`, `@CC_OWNER@`, `@CC_OWNER_GROUP@`,
  `@CC_OWNER_HOME@`) are rendered by `setup.sh` and `cc-update.sh` through the new
  `deploy/k3s/instance-lib.sh`, which refuses an unknown or leftover token. The group is
  the owner's PRIMARY group, not the checkout's, so a member of a shared group cannot
  write the root updater's trigger directory. **This apply installs no unit:** the
  installed v2.75.0 updater's unit pathspec matches no `.in` file and skips deleted ones.
  The update AFTER this one is the first run of the derived updater: it installs the
  rendered units (on the reference layout six render byte-identical to what is installed
  and one, `cc-sandbox-runner`, differs by a single comment line). Watch that update.
- **The checkout, its owner, the owner's primary group, the owner's home and the backup
  directory are derived, never asked.** `cc-update.sh`, `backup.sh`, the three
  `make-*-kubeconfig.sh` scripts and `setup.sh` each resolve them once from the script's
  own location through `instance-lib.sh` (no git, no `$USER`/`$HOME`); a value the
  machine cannot answer stops the script before anything is touched. `CC_BACKUP_DIR` set
  in `deploy/k3s/.env` now counts (it used to be read before the file was sourced).
  Unusual layouts: `setup.sh reset` derives the backup directory and stops on a
  root-owned checkout; with `CC_BACKUP_DIR` unset, reset uses the checkout owner's home;
  the LiteLLM kubeconfigs are always chowned to the checkout owner.
- **`CC_COMPUTE_SSH` is required, with no default anywhere.** Unset, `setup.sh`,
  `verify.sh`, the two image build scripts, `install-gvisor.sh` and the updater stop by
  naming the key before anything changes; the updater does so as a phase precondition and
  reports it on both status channels. Nodes are found by their `cc-role` label, never by
  name, and `install-gvisor.sh` refuses anything but exactly one compute node.
  `.env.example` now ships `CC_MCP_BUILD_HOST` empty, with the placeholder in a comment.
- **An agent's MCP server Deployment lands on the compute node by label.** Its required
  node affinity is `cc-role/compute`, like the sandbox Job, not a hostname. It takes
  effect at the next `mcp.server_deploy`; a server already deployed keeps its old pin
  until redeployed.
- **Words.** Comments, docstrings, messages and tests in `central_command/`, `tests/`,
  `scripts/`, `deploy/`, both example env files and the LiteLLM config name roles
  ("the compute node", "the anchor node", "the model host") and example values, never a
  host, address, account or home path of any deployment. The crawler's unavailable
  message reads "the compute node". The v2.0.0 one-shot `deploy/k3s/migrate-to-cc.sh` is deleted (it stays in git
  history at v2.75.0), and so is `deploy/desktop-superseded/` (six files of pre-move
  desktop units). Ten dated records under `docs/superpowers/` carry placeholders instead
  of fact tokens, each with one dated redaction line under its title.
- **A guard keeps the facts out.** `tests/test_no_instance_facts.py` walks the tracked tree
  (minus `docs/vendor/` and the vendored upstream `web/`) for five shapes: a tailnet-range
  address outside the example block, a `/home/<name>` path outside the example names, an
  ssh-target default with a literal (`${CC_..._SSH:-literal}`), a `kubernetes.io/hostname`
  selector with a literal node, and, in a unit template, a `User=`, `Group=`,
  `WorkingDirectory=`, `ExecStart=`, `EnvironmentFile=` or `Environment=` value that holds
  an absolute `/home` path (or a `User=`/`Group=` that is not a token). The shrinking baseline the guard started with reached empty and is deleted, so the guard is the plain shape test. `scripts/prepush-scan.sh --tree [rev]` scans
  a whole commit's tree against the operator's private identifier list and prints
  `path:line` and a pattern NUMBER, never the text; the guard's added-lines scan on push is
  unchanged. No history is rewritten: values already published stay in earlier commits.
- **The refactor sweep.** One resolver per value across the k3s scripts (the idioms live
  only in `instance-lib.sh`); a duplicate `require_compute_ssh` call is gone.
- **Documents.** DL-197 (a fact is an answer only when it cannot be derived; what one
  deployment knows lives in the operator's overlay), `docs/ARCHITECTURE.md` (the overlay
  and the unit templates), `deploy/k3s/README.md` (answer file, install loop, required
  key), the `deploy-k3s` rule and `AGENTS.md` say what the stories built.

**The test suite.**

- New: `test_no_instance_facts`, `test_skill_overlay` (480 lines: render, refusal, the
  field count against the tree, the runtime tier never importing the overlay),
  `test_k3s_instance_lib`, `test_k3s_unit_templates` (including that this release
  installs no unit), `test_k3s_compute_ssh`, and the shared `tests/k3s_units.py`, through
  which every test reads a unit as shipped (rendered).
- 5651 passed, 11 skipped, sequential `pytest -q`, 596 s at 175ff6dc's tree.

- **Schema:** none. `schema.sql` carries comment edits only; the updater's schema phase
  runs as it always does and changes nothing.
- **Settings:** added `CC_SKILL_OVERLAY_DIR`; `CC_COMPUTE_SSH` (deploy/k3s/.env) is now
  required; `CC_MCP_BUILD_HOST` ships empty in `.env.example`.
- **Events:** no new type; `skill.imported` gains the resolved and unresolved field names.
- **What the apply does.** The comment edits are real input changes to the updater, so it
  does more than a code-only release: (1) it rebuilds BOTH locally-built images (sandbox
  and crawler) over ssh on the compute node, which must be reachable during the apply,
  and restarts `cc-crawler`; (2) it re-applies the manifests `00-namespace`, `20-postgres`,
  `30-litellm`, `40-graph`, `50-n8n`, `60-sandbox`, `70-crawler` and `80-vlogs` and so
  restarts their Deployments; (3) it refreshes the `cc-litellm-config` configmap and
  restarts `cc-litellm`; (4) it refreshes `cc-schema-sql` with no schema change. Every
  step is inside the updater's normal path, with its rollback. No capability, image or
  configmap is removed, so there is no bridge and `deploy/k3s/removed-capabilities.txt`
  gets no entry; `min_upgrade_from` stays 2.69.0.
- **After the apply, the operator checks (read-only):** the cockpit shows v2.76.0; `/health`
  and `GET /api/heartbeat` are healthy; `deploy/k3s/verify.sh` passes; the overlay check
  (`python -m central_command.skills.overlay check --dir "$CC_SKILL_OVERLAY_DIR"`) shows
  every field RESOLVED; and no tracked file matches the private list
  (`scripts/prepush-scan.sh --tree HEAD`). Separately, from the cockpit, re-import the
  bundled skills that carry markers so the library holds the overlay text; the apply does
  not do this, and a re-import supersedes any version the operator edited by hand, so
  re-import only the set with no operator-posted version.

## 2026-10-29 — v2.75.0: the small fixes — gates that refuse a thin draft, one TLS switch, a retired token budget, and a suite that cannot spend money

epic-small-fixes. Twenty commits since v2.74.0 (`5e6ee0bc..aaf09748`, eighteen
stories) close the register's small items. Behaviour changes come first, then the
test suite, then what the operator does.

**Before applying, the operator:** (1) deletes the `CC_DISPATCH_TOKEN_BUDGET` line
from `.env`; the key is retired, and until the line is gone the API logs one warning
at start (it does not refuse the start). (2) Checks that the scoped LiteLLM key in
`CC_LLM_API_KEY` includes the embedding alias; the curation writer now embeds with
that key (below), and the application self-check's embedding row names the base URL,
key and alias when it cannot.

- **A thin draft is handed back.** A proposal whose action carries no rationale is
  refused in both tiers: `charter.update` now has `rationale` in
  `contract.ARG_SPECS`, so the runtime and the Executor reject it from the same
  list. An agent's proposal that carries no confidence is handed back to the model
  in the runtime only, and only for the four agent-authored propose tools; the
  three server-built ones (`delete_episode`, `mail_send`, `mail_move`) are exempt.
  The generated charter guidance states the rule.
- **The attachment cap is `CC_ATTACHMENT_MAX_BYTES`.** Default 50 MiB. A value whose
  base64 form would not fit the API's websocket frame limit is refused at start
  rather than closing the socket mid-upload; the single-node API now starts with
  `--ws-max-size`, as the k3s unit already did.
- **`CC_DISPATCH_TOKEN_BUDGET` is retired.** The dispatcher's token-budget valve
  (setting, counter, status keys, cockpit types) is deleted; LiteLLM's per-key
  budgets own spend limits. Per-run token totals stay as telemetry.
- **`CC_TLS_INSECURE` is one setting.** It turns certificate verification off for
  every integration client built through `http.client_kwargs()` (Exchange, Jira,
  Confluence, LiteLLM, web fetch, the Systems probes and the rest), warns once per
  process, and wins over `CC_CA_BUNDLE` when both are set. The Exchange client's
  private copy of the switch is gone.
- **The curation writer embeds with the scoped key.** It posts to
  `CC_LLM_BASE_URL` with `CC_LLM_API_KEY` instead of a separate credential, so that
  key must include the embedding alias. The self-check's embedding row names the
  three settings that decide it.
- **An unconfigured mail or calendar façade fails.** With the n8n façade's URL or
  token missing, mail and calendar actions land FAILED with a "not configured"
  reason instead of parking as if a dependency were down. A transport error to a
  configured calendar façade still parks.
- **An answered no-progress stall makes the orchestrator's plan park again.** The
  operator's answer to a no-progress stall withdraws the plan's approval, so the
  next round starts from a plan the operator reviews. Backstop stalls and continue
  windows are unchanged.
- **World-moved covers two more cases.** A coached charter edit is checked against
  the charter version its drafter was shown (stamped server-side, never by the
  agent); if the charter changed since, the edit fails as world-moved and the
  drafter redrafts. An update to a Confluence page that has been deleted fails as
  world-moved and redrafts; a Jira 404 stays an ordinary failure.
- **The red exec-failed chip clears.** A later successful conversation turn on the
  lane clears its exec-failed mark; no event is emitted.
- **A failed context step sends the clip.** When the window-preparation step fails,
  the model gets the clipped history, never the raw one.
- **The startup resume sweep survives a bad row.** One unreadable row is skipped
  loudly and the sweep goes on; a parked orchestration row with no task lands
  FAILED. A consult wait no longer fails its task.
- **A graph outage parks a deletion request.** `propose_delete_episode` is a
  parkable read like any live graph read: an outage parks the run and its resume
  lands the deletion proposal through the run's own tail. A "no" from the graph
  still goes back to the model as a retry.
- **A freeze is not a failure.** Releasing a frozen item clears its failure streak;
  a retried resume names the dependencies it waited on; the failing-despite-probe
  report fires once per failure episode, not once per sweep.
- **`discover` refuses a credentialed `CC_PROXY`.** Any `@` in the value stops the
  prober before it probes, naming the key. Keep `CC_PROXY` credential-free and put
  `proxy-user` in `~/.curlrc` (0600); a `~/.netrc` does not authenticate to a proxy.
- **The pre-push guard scans new tags and branches.** Every commit a push publishes
  is scanned, including a new ref's whole history, and an annotated tag's message is
  scanned too. The old net diff is kept, so nothing refused before passes now. This
  release's own tag is the first push through it.
- **Installers ask four more optional questions:** `CC_NETRC`, `CC_CLIENT_CERT`,
  `CC_CLIENT_KEY` and `WHISPER_MODELS_BASE_URL`. A test walks `deploy/AIRGAP.md`'s
  seam table so a documented seam without a question fails the suite. The update
  runner now sources `env-lib.sh` unconditionally and exits through one function.
- **`deploy/k3s/verify.sh` runs the application self-check every run** (section F),
  as two small model requests; it is skipped, with a line, under `--clean-install`.
- **The nightly k3s backup also keeps the root `.env` and `web/.env`**, byte-identical
  and mode 0600, alongside `deploy/k3s/.env`, for the retention period; a missing or
  empty file is a loud failure by name and a value is never printed.
  `setup.sh reset` labels the three as kept.
- **The cockpit file browser's write routes are read-only** (403) until
  `FILE_BROWSER_WRITABLE=1`, and a `FILE_BROWSER_ROOT` that holds `.env*`, `.git` or
  certificates is refused at load. The override panels refresh on override events.
- **A sandbox-isolation test and a runbook drill.** `tests/test_sandbox_isolation.py`
  pins the API's loopback binds, the Job manifest and the sandbox ingress policy;
  `deploy/k3s/README.md` carries the live reach drill the operator runs once.
- **Words.** Stale comments, docstrings and fail messages now say what is true;
  no behaviour change. The documents, rules and decision log (DL-191..196) say what
  the stories built.

**The test suite.**

- The test model cannot spend money: an unpinned live model request refuses unless
  `CC_LIVE_MODEL_TESTS=1`, and a real embedding send is refused unless the test
  fakes it (`CC_LIVE_GRAPH_TESTS=1` opts a live graph run in).
- The sequential suite is about 24% faster on the reference hardware with nothing
  skipped (measured 735 s before, 559 s after, in the story that changed it).
- A small-fixes ledger test maps every ruling and follow-up row to its proving test
  and fails if a row is dropped.

- **Schema:** two additive columns on `work_item`, `transient_failures` and
  `failing_since`, with an idempotent backfill, through the updater's schema phase.
  The per-episode stamp (`episode_at`) lives inside existing JSON state and needs no
  column.
- **Settings:** added `CC_ATTACHMENT_MAX_BYTES` and `CC_TLS_INSECURE`; retired
  `CC_DISPATCH_TOKEN_BUDGET`.
- **Events:** unchanged (176 distinct event types).
- **What the apply does.** Nothing to do by hand beyond the two items above. No
  image, configmap or capability is removed, so there is no bridge and
  `deploy/k3s/removed-capabilities.txt` gets no entry; `min_upgrade_from` stays 2.69.0.
- **After the apply, the operator checks:** the cockpit shows v2.75.0; `/health` and
  `GET /api/heartbeat` are healthy; `deploy/k3s/verify.sh` passes, section F (the
  self-check) included; and the next nightly backup directory holds the 0600 `.env`
  copies (`ls -l`, values never shown).

## 2026-10-29 — v2.74.0: the deterministic model is test-only and the dry-run executor is gone — any run-mode key refuses the start

epic-run-modes. Thirteen commits since v2.73.0 (`96d43816..741b692b`, thirteen
stories) remove the two run modes. The deterministic model is a test double and
nothing else: only the test suite sets it, in-process, and no `.env` line, drop-in or
shell variable can turn it on. The dry-run executor is deleted, so every approval
performs its write. A deployment that still carries a run-mode key is refused at
start instead of silently running in a mode that no longer exists.

**PRECONDITION: do this BEFORE applying.** The API REFUSES TO START when
`CC_TEST_MODEL`, `CC_DEMO_MODE` or `CC_EXECUTOR_MODE` is present anywhere in its
environment, whatever the value (`false` and `live` included). Remove each such line
from `.env` and from any `cc-uvicorn.service.d/` drop-in before the apply. On k3s a
missed key fails the update's health poll and `cc-update.sh` rolls back
automatically. On a single node `update.sh` has NO automatic rollback: the API stays
down until the line is removed; `./setup.sh check` names the offending key and
`./update.sh rollback` returns to the previous release.

- **The test model is test-only.** It is `settings.test_model`, a private attribute
  with a setter that only in-process code reaches (the test suite). It is not a
  settings field, so the environment, `.env` and constructor arguments cannot set it.
  `resolve_model()` stays the one seam.
- **The dry-run executor is gone.** `executor_mode` and `demo_mode` no longer exist;
  `_execute_action` and the world re-check have no mode branch, so every approval
  performs its write. The offline quickstart that depended on the modes went with
  them; a fresh install starts live.
- **One rule, three callers.** `central_command/run_modes.py` holds the rule: a key
  PRESENT is a finding, whatever its value. The API applies it at startup over its
  own process environment and raises; `deploy/k3s/verify.sh` applies it on every run
  over the running process's environment (the root `.env` when that is not
  readable); the single-node `check` applies it to the root `.env`. `web/.env` and
  `deploy/k3s/.env` are not scanned.
- **What the release removes itself.** The tracked unit's `Environment=CC_DEMO_MODE=false`
  line and `.env.example`'s two keys. A fresh install's `.env` is seeded without
  them. A drop-in or a hand-written `.env` line is the operator's to remove, hence
  the precondition.
- **What the operator sees.** The cockpit's DRY RUN banner is gone, and the `status`
  RPC no longer carries `demoMode` or `executorMode`. Proposals that ran under the
  retired mode keep their "simulated" badge: it is history, derived from each
  proposal's own log, and was not rewritten.
- **The developer bypass is deleted.** `CC_SETUP_UNLEDGERED` no longer exists on the
  single-node installer: an out-of-order phase is refused, and no variable gets past
  it.
- **The test suite holds no live world.** A session guard points every write-capable
  integration at nothing (Jira, Confluence, Exchange, the sandbox, the MCP build
  host, the email and calendar façades, the git and subprocess seams), and a test
  that executes an approval installs `tests/fake_world.py`, which fakes every
  handler and world check and records what it saw. The guard found one real leak: a
  feed test used to contact the live email façade at collection, on every suite run.
  It is now opt-in (`CC_LIVE_FACADE_TESTS=1`).
- **A string guard.** `tests/test_run_modes_e2e.py` fails the suite on any run-mode
  token outside a named allowlist (the rule module, the history read, the lines that
  state the guard, the run-mode tests). Its other cases boot the API against each
  forbidden key and value, run the first proposal of a fresh database to a live
  execution against a fake, and probe six write families with no fake installed: each
  lands FAILED, none reaches a non-loopback address.
- **Documents.** AGENTS has one bite mark, "The test model is test-only, and there
  is no executor mode"; ARCHITECTURE, the tests rule, the setup skill and both
  deploy READMEs say the modes as built. DL-021 is superseded by DL-141, and DL-141
  is enforced by the tests above. `evals/triage_judgment.yaml`'s header says "test
  model" where it said "demo mode".
- **Schema:** none.
- **Settings:** `demo_mode` and `executor_mode` are removed, with no replacement
  key.
- **Events:** unchanged (176 distinct event types).
- **What the apply does.** Nothing to do by hand beyond the precondition. No image,
  configmap or capability is removed, so there is no bridge and
  `deploy/k3s/removed-capabilities.txt` gets no entry; `min_upgrade_from` stays 2.69.0.
- **After the apply, the operator checks:** the cockpit shows v2.74.0; `/health` and
  `GET /api/heartbeat` are healthy; `deploy/k3s/verify.sh` passes, its run-modes
  check included; and the API log carries no run-modes refusal line.

## 2026-10-28 — v2.73.0: the world moved is a NO that redrafts — typed, re-checked, bounded, and every redraft parks

epic-world-changed-redraft. Eleven commits since v2.72.0 (`8a25d25c..9bf792d2`, ten
stories and one test-isolation fix) make "the world moved between the draft and the
write" one typed NO that redrafts, instead of a write replayed over what nobody
reviewed. A target that changed
since the draft is a `WorldMoved` failure: never transient, never parked for an outage,
because replaying the draft as-is would overwrite a change the operator never saw
(DL-190). It lands FAILED and loud, the drafter is resumed with what moved, and its
redraft parks for the operator like any other proposal.

- **A typed NO.** `contract.failures.WorldMoved` (target, expected, actual, what
  moved) classifies semantic ahead of every other branch. Raised today by a stale
  Confluence page version (`ConfluenceStale`), a Jira transition that vanished since
  the draft (`TransitionMoved`; a transition that was never available stays a plain
  drafting error) and a changed or vanished `graph.delete_episode` preview.
- **The Executor re-checks before it writes.** `executor.WORLD_CHECKS` maps the three
  stateful capabilities to read-only checks that are the very functions their handlers
  run first. `execute()` runs them before the first action on each target, after the
  shape pass and the override backstop, and skips them on a dry run. A proposal that
  waited out an outage, was interrupted by a restart, or was approved late redrafts
  instead of half-landing. A DOWN read during the check parks the proposal as before.
- **What a world-moved failure does.** The proposal lands FAILED;
  `proposal.failed` carries `world_moved` (capability, target, expected, actual, what
  moved); the drafter resumes with a report of what moved. An interrupted-by-a-restart
  proposal says so in the report and names the action that was in flight.
- **Redrafts are linked and always park.** New additive column `proposal.redraft`
  `{of, root, cause, world_moved_count}`, written only through `park_proposal`. Every
  redraft parks for the operator: a redraft is never decided by a gate override, and
  it counts as a redraft after the world moved, a failed execution or a Reject.
- **A bound.** `CC_WORLD_MOVED_REDRAFT_LIMIT` (setting `world_moved_redraft_limit`,
  default 3, 0 allowed = the first world-moved failure is terminal). At the limit the
  drafter is not resumed: `proposal.failed` carries `chain_exhausted`, one
  `proposal.redraft_limit_reached` event follows, the session rests open flagged
  `exec_failed`, and the task and its work items land FAILED naming the limit. Other
  semantic failures keep their resume and never count toward it.
- **What the operator sees.** The Decisions inbox (pending and waiting) and the
  history show a redraft's link, cause and count, the chain behind it (oldest first)
  and a "redraft limit reached" mark on an exhausted chain. `GET /proposals/{id}`
  returns the redraft link.
- **A provider status is typed.** `ProviderStatusError.status_code` is carried by the
  Confluence, Jira, forge, LiteLLM and the two facade errors, and the classifier reads
  it before the text sniff: 5xx, 403, 408, 429 and 529 classify DOWN. This closes a
  gap from the outage epic, where a 503 inside an untyped message read as semantic and
  landed FAILED.
- **The read-version field is retired.** The stale-bounce `read_version` is gone from
  every drafting instruction (the tool docstrings, the pack notes, the coach and
  reflection prompts, the graphiti skill reference, the demo fixtures);
  `target_ref` is `{system, id}`. Stored rows keep it and still load and execute, and
  the cockpit's display fallback stays.
- **Documents and proof.** ARCHITECTURE gains the world-moved redraft at the gate and
  in the RETRY_PENDING -> EXECUTING line (176 distinct event types, was 175); DL-190
  is new, DL-142 is marked built, and the rules say what the moved-target types are.
  `tests/test_world_moved.py`, `test_world_moved_limit.py`, `test_world_moved_wire.py`,
  `test_read_version_retired.py` and `tests/test_world_moved_e2e.py` (the chain, an
  outage-parked approval, an interrupted retry, an override-decided redraft, a Jira
  400, a Dismiss and a death between FAILED and the resume, through the public seams)
  pin it.
- **Schema** (additive, applied by the updater's schema phase): column
  `proposal.redraft jsonb`.
- **Settings:** `world_moved_redraft_limit` (`CC_WORLD_MOVED_REDRAFT_LIMIT`, 3).
- **Events:** `proposal.redraft_limit_reached`; `proposal.failed` now carries
  `world_moved` and `chain_exhausted`; `proposal.created` carries `redraft`.
- **What the apply does.** Nothing to do by hand. The schema phase adds the column
  (existing proposals read as having no redraft link), and the cockpit is rebuilt.
  No image, manifest or unit changes, and no capability is removed, so
  `deploy/k3s/removed-capabilities.txt` gets no entry. `min_upgrade_from` stays 2.69.0:
  the column is additive, nothing is removed, and nothing here needs a newer installed
  updater than v2.69.0's.
- **After the apply, the operator checks:** the cockpit shows v2.73.0;
  `GET /api/heartbeat` is healthy; a proposal's detail carries no redraft chip until a
  write meets a moved world. `CC_WORLD_MOVED_REDRAFT_LIMIT` is optional in `.env`.

## 2026-10-27 — v2.72.0: outage doctrine — nothing is terminal from DOWN; the operator sees a banner, not a failure

epic-outage-doctrine. Fourteen commits since v2.71.0 (`2b03b63a..ba8ecddb`, thirteen
stories and one completion commit) replace the old per-surface retry limits with one
doctrine. A DOWN dependency (a transient failure) parks work and retries with
exponential backoff for as long as the outage lasts; a NO failure (semantic) is
terminal at once; nothing is terminal from DOWN. The operator sees a banner, not a
failure. The standard for every park is that the work resumes once the service is
back, with no long-term evidence beyond the banner and the logs, and the same result
as if the service had never been offline (DL-189).

- **Reads and turns park in place.** A live read or a model turn that meets a DOWN
  dependency no longer fails the run: it parks where it stopped and resumes in
  place when the dependency is back. A read parks only under a run with a landing
  tail (a task run, a chat turn, an orchestrator round); a consulted specialist's
  outage parks the asker. A transient error from a non-read tool mid-record still
  lands FAILED, because that record cannot be re-entered safely.
- **One backoff curve.** Every parked surface (sessions, proposals, tasks, mail
  ledger items, graph ingest jobs) backs off on the same curve: 60 s doubling to
  `CC_RETRY_BACKOFF_CAP_SECONDS` (default 3600), retrying for as long as the outage
  lasts. A probe-gated skip spends no attempt.
- **Every dependency has one name and one probe.** `llm`, `embedder`, `graph`,
  `litellm`, `n8n`, `calendar`, `jira`, `confluence`, `forge`, `sandbox`, `local`
  (Postgres-only work, never probed, never gated). Each has one cheap unauthenticated
  probe; a 403 counts as down. Probe state is persisted, and `dependency.down` /
  `dependency.up` fire on the edge only.
- **Work failing against a healthy dependency is reported once.** A revoked key or
  a firewall deny is not an outage: after `CC_RETRY_LOUD_AFTER_ATTEMPTS` (default 3)
  failures against a dependency recorded up, the unit is reported once with
  `retry.failing_despite_probe` and shown in the cockpit.
- **A restart lands nothing FAILED** (DL-188). An owed resume is kept; a killed task
  run re-runs fresh, its old transcript closed STOPPED and linked; a killed chat turn
  is re-sent; an execution cut off mid-way is held as interrupted until the operator
  retries or dismisses it. That hold is an INTERIM: the end state is reconciliation
  from the Executor's own record of the in-flight action, deferred.
- **An embedder outage is a graph-write outage.** Curation proposals park, nothing
  lands without its vector, the operator's direct Graph-panel write is refused with a
  503 and the form keeps the entry, mail items wait instead of running unguarded, and
  the ingest worker spends no attempt while the embedder or graph is down.
- **The Decisions Inbox gains a Waiting section** for approved proposals waiting on an
  outage; it is not counted toward the badge. Dismiss withdraws the execution under one
  SQL-guarded transition, emits `proposal.execution_dismissed`, never resumes the
  drafter, and resolves the task FAILED, naming how many actions had landed.
- **The cockpit and API.** `GET /api/outages` and `POST /api/outages/{name}/retry`
  (and the `outages.list` / `outages.retry` cockpit RPC): one banner per down
  dependency with its count and a Retry now, a banner for work failing against a
  healthy dependency, and Retry now on waiting proposals, with a separate confirm for
  an interrupted one.
- **Documents and proof.** ARCHITECTURE gains one "The outage doctrine" section (175
  distinct event types, was 173); DL-189 (the doctrine) and DL-188 (the interim hold)
  are new, DL-031 is superseded, DL-172 and DL-052 are amended;
  `tests/test_outage_doctrine_e2e.py` runs the doctrine end to end.
- **Removed:** the settings `resume_retry_limit`, `execution_retry_limit` and
  `task_retry_limit` (`CC_RESUME_RETRY_LIMIT`, `CC_EXECUTION_RETRY_LIMIT`,
  `CC_TASK_RETRY_LIMIT`; a stale key in `.env` is ignored with one startup warning),
  the exhaustion promotions and their operator items, and the events
  `session.resume_exhausted`, `proposal.execution_exhausted` and `task.run_exhausted`.
- **Schema** (additive, applied by the updater's schema phase): table
  `dependency_probe` (name, state, checked_at, error, down_since); columns
  `work_item.dependencies jsonb` and `graph_ingest_job.dependencies jsonb`.
- **Settings:** `retry_backoff_cap_seconds` (`CC_RETRY_BACKOFF_CAP_SECONDS`, 3600) and
  `retry_loud_after_attempts` (`CC_RETRY_LOUD_AFTER_ATTEMPTS`, 3).
- **Events:** `dependency.down`, `dependency.up`, `proposal.execution_interrupted`,
  `proposal.execution_dismissed`, `outage.retry_requested`,
  `retry.failing_despite_probe`, `session.turn_lost`; `task.run_parked` now carries
  `restart: true` for a restart re-park.
- **What the apply does.** Nothing to do by hand. The schema phase adds the table and
  the two columns; existing parked work is re-read as waiting on `llm`. No image,
  manifest or unit changes, and no capability is removed, so
  `deploy/k3s/removed-capabilities.txt` gets no entry. `min_upgrade_from` stays 2.69.0:
  nothing here needs a newer installed updater than v2.69.0's.
- **After the apply, the operator checks:** the cockpit shows v2.72.0;
  `GET /api/heartbeat` is healthy; `GET /api/outages` lists every dependency with no
  banner. Remove any retired `CC_*_RETRY_LIMIT` key from `.env` to silence the one
  startup warning.

## 2026-10-26 — v2.71.0: gate overrides — the operator relaxes a capability's default gate for one agent, scoped, stamped and shadowed

epic-gate-overrides. Seventeen commits since v2.70.0 (`4ef24f32..bfc154de`) build
FR-4: every capability declares a default gate, and the operator may relax it to
none for ONE agent and ONE capability, narrowed by argument, target or schedule.
**No override ships and none is seeded.** The first override on a deployment is the
operator's own act, authored in the cockpit after the apply. A write an override
decides is still a proposal: the gateway decides it, `proposal.decided` names the
override and lands before the Executor writes, and the write carries the override's
trust stamp (DL-187). Nothing that was gated stops being gated until the operator
authors an override.

- **Default gates.** Every registry row declares `default_gate` from a closed
  vocabulary, served on `GET /capabilities`. `EXEMPT_WRITES` names the two writes
  with no agent in the path (the operator's graph curation and the deterministic
  wiki annotation) as a closed list, not rows; task creation has no row. A
  server-held reversibility mark per write replaces reading the agent's own claim;
  an irreversible or LIVE class requires the operator's recorded acknowledgement and
  a shadow floor of one.
- **Scoped overrides, checked twice.** A scope is argument, target or schedule,
  matched only against server-held facts (a forged `target_ref` never widens one;
  `graph.update_edge` also requires the edge being edited). The gateway pre-checks
  before `proposal.decided` and the Executor checks again before the first action;
  a failed check hands the proposal back to the inbox with `override.refused`. The
  auditor never holds one: a row naming it is never honoured and the Executor
  refuses a forced approval.
- **Never decided by an override.** A proposal a reviewer would have seen flagged,
  one with an unverified claim (`claim_matches_source` false; unchecked is decided),
  a redraft after Reject, a follow-on, one outside the agent's live pack grants (the
  override reads as suspended), one created before the override, and a proposal
  whose work item carries the operator's reopen note all park.
- **Shadow period.** A new override parks its first N matching proposals marked
  `shadow` while the operator decides them; N counts only the operator's own
  approvals and defaults to the new setting `CC_GATE_OVERRIDE_SHADOW_RUNS` (5),
  copied onto the override at authoring so a later change alters nothing already
  authored. `override.live` is emitted once, before the first decision.
- **Several overrides may decide one proposal** (operator ruling, 2026-10-26). The
  approver is `override:<a>+<b>` (sorted, parsed only by `override_ids_of`),
  `proposal.decided` carries `override_ids`, and each write is stamped with its own
  covering override (`Provenance.action_approvers`). The proposal waits until every
  covering override is past its shadow period.
- **Trust stamp and the pairing.** An override write's episode source description
  reads `trust=override:<id> | approver=override:<id>`; a human-approved one is
  byte-identical to before. The steward's agreement pairing and the coaching record
  never count an override-decided write as operator agreement.
- **Operator-only authoring.** `PUT/DELETE /agents/{id}/gate-overrides`,
  `GET /capabilities/{name}/gate-overrides` and the RPCs `overrides.list|author|revoke`
  and `capabilities.list` are the only writers; a source walk pins one caller, and
  `runtime/` imports neither the authoring path nor the writer. Revocation is a
  timestamp. `mcp.tool_call` stays overridable with the acknowledgement and shadow
  floor; the MCP direct-call gate is separate and unchanged (operator ruling,
  2026-10-26).
- **The decide hook runs at every landing point** a parked proposal can reach
  (task run, ingest dispatch, coach, chat lane, orchestration resumes, consult
  settle), mapped site by site in `overrides.PARK_SITES` and pinned to a source walk;
  a startup sweep decides what a restart interrupted. An evaluation error leaves the
  proposal for the operator with `override.error`.
- **The cockpit.** The agent page lists the agent's overrides (shadow k of n, live,
  suspended, revoked) and the operator authors one from a dialog; the capability
  page shows each default gate, whether an override may relax it, and the overrides
  on it; the inbox and Decisions history say which gate decided a write (you, the
  auditor, or override `<id>`) and badge a pending proposal's shadow progress.
- **New events.** `override.created`, `override.revoked`, `override.refused`,
  `override.shadowed`, `override.live`, `override.error`.
- **Documents.** ARCHITECTURE "Who may approve what", the `AGENTS.md` Policy text
  and PRD FR-4 (dated amendment) say overrides are built; DL-187 is the successor to
  DL-143/144 (an override-decided write is a proposal the gateway decides, never
  operator agreement).
- **End-to-end proof.** `tests/test_gate_overrides_e2e.py` (17 tests on the demo
  model through the real RPC and gateway): five shadow approvals, the sixth decided
  by the override with no inbox item and decision before write, the pairing counting
  five, every park case above, revocation and pack revocation, auditor and
  acknowledgement refusals, two overrides on one proposal, and the chat-lane landing.
- **What the apply does.** The schema phase adds the `agent_gate_override` table and
  its `(agent_id, capability)` index and the `proposal.override_eval` column: additive,
  idempotent, no seed rows. The new setting has a default; no image, manifest or unit
  changes. No capability is removed, so `deploy/k3s/removed-capabilities.txt` gets no
  entry and the pre-apply check has nothing to stop on. `min_upgrade_from` stays 2.69.0:
  nothing here needs a newer installed updater than v2.70.0's predecessor.
- **After the apply, the operator checks:** the cockpit shows v2.71.0;
  `GET /api/heartbeat` is healthy; `GET /capabilities` returns `default_gate` on every
  row; the overrides list is empty. The first override is the operator's own act, in
  the cockpit.

## 2026-10-24 — v2.70.0: task.create comes off the gate; agent-created tasks are a bounded trigger

epic-task-backstops, release B. Six commits since v2.69.0 (`0a00d160..25f595fb`)
remove `task.create` from the gated capabilities: an agent now creates a task and
assigns it directly, with no proposal and no inbox item, inside the depth, cycle
and fan-out backstops v2.69.0 shipped. Task creation is a trigger, not a write and
not a third exemption on the approval-gate list: the run it starts is governed like
any other, so every gated capability that run reaches still parks for the operator.
**Requires v2.69.0** (`min_upgrade_from` is raised from 2.66.0): the update into
this release is run by the installed updater, and only v2.69.0's carries the
pre-apply check below. An install on an earlier release takes v2.69.0 first.
Release A (v2.69.0) was applied before this cut: its tag precedes this one on
origin, and the private JOURNAL records the apply on 2026-10-24.

- **Operator checklist BEFORE apply.** Decide every pending `task.create` proposal
  (approve, reject or dismiss) and let every session parked on `task_wait` finish
  or dismiss it, by the normal verdicts. This release lists `task.create` in
  `deploy/k3s/removed-capabilities.txt`; v2.69.0's updater reads that list from this
  tag and refuses the apply, listing the proposal and session ids, while any
  proposal of that capability is `PROPOSED` or `AWAITING_HUMAN` or any session is
  parked on `task_wait`. "Update anyway" does not bypass it, and nothing decides or
  withdraws anything for you. No deprecated handler is kept: a proposal stranded
  under a removed name could never be decided.
- **The gate is off, the registry row and handler are gone.** The `task.create`
  registry row, its Executor handler and the gateway's approve-tail park are
  removed together (the governance parity test holds), as is the `task-propose`
  pack. `ARG_SPECS['task.create']` stays: the new tool validates through it.
- **`create_task`, a direct tool in the new `task-create` pack.**
  `create_task(agent_id, instructions, title)` creates and assigns a task through
  the one create seam (`routes.create_and_run_task`, background), with actor
  `agent:<creator>` derived from the running session, never from arguments. A
  refused creation comes back to the agent as text. The pack is granted to every
  active roster agent except the auditor, the orchestrator's chat lane included; its
  project runs keep `assign_work` and plan review unchanged and do not get the tool.
  A consulted specialist (advisory) cannot start work.
- **`await_result`.** `create_task(await_result=True)` parks the creating session
  on the new task (`task_wait`, via `CallDeferred`) and resumes it when the task
  reaches a terminal state; a child already terminal wakes the park at once.
- **The fan-out count is exact.** The fan-out count and the task insert run under a
  transaction-scoped advisory lock per creating task, and `create_task` is
  sequential, so parallel creations can no longer overshoot `task_fanout_limit`.
- **Grants migrate in the schema phase.** `schema.sql`'s trailing blocks seed
  `task-create` for every active roster agent with a role except the auditor
  (`on conflict do nothing`) and revoke `task-propose` by timestamp, never deleted.
  Idempotent; a fresh database reproduces the roster. The updater's schema phase
  applies it to the live database.
- **Guidance and documents.** New `AGENTS.md` bite mark "Task creation is a
  trigger, not a write and not a gate exemption"; DL-186 in
  `docs/decisions/process.md` reverses the star shape, with dated notes on DL-163
  and DL-170; ARCHITECTURE (wake sources, the cockpit kanban row, the capability and
  pack rows), the policy registry, and the pack, charter, tour, EA and accountability
  text no longer tell agents to "propose a task.create". The board's wording covers
  tasks created either way.
- **End-to-end proof.** `tests/test_task_backstops_e2e.py` (seven scenarios, scripted
  models that fail on any real-model request): a self-perpetuating chain stops at
  depth 3 with four rows and one refusal; an A↔B cycle; fan-out limit with a
  surplus; ten concurrent creations against limit 4 give exactly 4 rows; an inherited
  chain refused on the ancestor task; an agent-created project parks on plan review;
  an over-limit batch creates no children.
- **What the apply does.** The schema phase applies the grant blocks above; the
  cockpit is rebuilt (comment and wording changes only). No image, manifest, unit or
  setting changes: `git diff --stat 0a00d160..HEAD -- deploy/` shows only the list
  entry and a comment/doc line, and no new setting is introduced.
- **Rollback caveat.** If the post-update health check fails, `cc-update.sh` rolls
  back by `git reset --hard` to its checkpoint tag, a rebuild, and restoring images
  and manifests it changed; it does **not** restore the database dumps it took
  (`central_command_pre-update_<stamp>.sql.gz` in the backup directory), and keeps
  additive schema changes. A rollback to 2.69.0 after the schema phase therefore
  leaves `task-create` grants (and revoked `task-propose` grants) that the 2.69.0
  code does not know: its agents lose the task tools and its gated `task.create`
  has no holder. Restoring that stamp's `central_command_pre-update_<stamp>.sql.gz`
  (via `backup.sh`'s restore procedure) returns the grants to the 2.69.0 state, at
  the cost of anything written to the database since the dump.
- **After the apply, the operator checks:** the cockpit shows v2.70.0;
  `GET /api/heartbeat` is healthy; an agent-created task shows its creator on the
  live board; and on the deployed tree
  `pytest -q tests/test_task_backstops.py tests/test_update_precondition.py` passes.

## 2026-10-24 — v2.69.0: agent-created tasks are bounded by backstops; task.create stays gated

epic-task-backstops, release A. Six commits since v2.68.1 (`761ce0eb..5b6a3750`)
make every task record who created it and put hard limits on chains of
agent-created tasks, so a runaway stops loudly instead of spinning. **`task.create`
is unchanged: it is still a gated capability (`gate="human approval"`, an
Executor handler, a proposal the operator approves), and nothing in this release
changes who may create a task.** The ungating is the next release (release B); it
needs this one applied first, because the updater that applies B is the one this
release installs. **Still requires v2.66.0** (`min_upgrade_from` unchanged; release
B raises it).

- **Provenance, derived on the server.** `task` gains four columns: `created_by`
  (`operator`, `heartbeat:<schedule>` or `agent:<id>`; NULL on older rows, which
  read as operator-created), `approved_by` (the approver of a gated `task.create`;
  the event `actor` stays the approver), `parent_task_id` and `creator_chain`
  (agent ids, root first, including the immediate creator). All four are written
  once at `routes.create_and_run_task` from the creating session
  (`parent_session_id`), never from tool arguments. A creating session with no
  task of its own (chat, triage, a consulted specialist) inherits the chain and
  parent task of its nearest task-bearing ancestor session, through
  `parent_session_id` or the consult proposal's origin; a mid-chain consult
  session is now minted under its asker, so a specialist consulted inside a chain
  cannot reset the depth count.
- **Five refusals, all loud.** A creation is refused, writing no task row, when the
  assignee is the creator (`self`), is already in the creator chain, the
  orchestrator included (`cycle`), when the chain would exceed `task_max_depth`
  (`depth`), when the creating task already made `task_fanout_limit` tasks
  (`fan-out`), or when an agent-created task names no assignee (`no-assignee`).
  Each emits a **`task.refused`** event (`ref_id` the parent task, else the
  creating session; payload `reason`, `chain`, `creator`, `agent_id`, plus `limit`
  and `created` on a fan-out) before anything runs, returns a 422 `task refused
  (<reason>): …` to the caller, and for `self` and `cycle` names the taskable
  teammates the creator may use instead. No inbox item. Operator and heartbeat
  creations are roots and never trip these.
- **Two settings.** `task_max_depth` (env `CC_TASK_MAX_DEPTH`, default 3: agent-
  created tasks in the lineage including the new one, so operator task → T1 → T2
  → T3 is allowed and T4 is refused) and `task_fanout_limit`
  (`CC_TASK_FANOUT_LIMIT`, default 25, counted per creating task by
  `parent_task_id`, so a retry-parked re-run in a new session continues the count;
  a creator with no task is counted by its session). Both are commented in
  `.env.example`. The count is check-then-insert, so parallel creations may
  overshoot by a few.
- **The star-shape guards are replaced.** The three founding guards (the
  orchestrator refused as the target of any agent-created task, `run_project`
  refusing to orchestrate one, and the orchestrator dropped from batch targets) are
  gone. An agent-created task, created through an approved `task.create`, may now
  be assigned to the orchestrator and run as a project; its plan still parks for
  the operator before round one, and its children count toward the depth cap and
  the project task's fan-out. The orchestration driver pre-checks a whole
  `assign_work` batch against the backstops, all-or-nothing, before creating any
  child: a refusal is a problem line in the batch's tool result and one
  `task.refused` per refused assignment. The orchestrator assigning to itself is
  refused early as a cycle. The policy is renamed "Orchestration is plan-gated,
  backstop-bounded, and stall-escalating"; the orchestrator's own round, stall and
  fan-out limits are unchanged.
- **The board shows it.** Each card shows its creator and, for a task approved
  while the gate was on, the approver beside it (replacing the hard-coded
  "operator"), links an agent-created task to its parent task, and carries an
  orange mark when a creation from that task was refused. `TaskActor` admits
  heartbeat creators. A refusal whose reference is a session with no task shows
  only in the Activity feed.
- **The updater refuses to remove a capability under undecided work.**
  `deploy/k3s/cc-update.sh` gains a pre-apply check, phase `capabilities`, run
  after the busy gate and again after the database dumps, before anything stops.
  It reads `deploy/k3s/removed-capabilities.txt` from the TARGET tag and, for each
  name listed, refuses the apply while a proposal of that capability is still
  before a verdict (`PROPOSED` or `AWAITING_HUMAN`) or a session is parked on
  `task_wait` (`task.create`), naming the proposal and session ids. It decides
  nothing: the operator clears them with approve, reject or dismiss. "Update
  anyway" does not bypass it, and a check that cannot run refuses (fails closed).
  **The list ships empty in this release**, so the check does nothing yet. It is in
  force only once this release is installed, because an update runs the INSTALLED
  tree's updater: this release must be applied before the one that removes
  `task.create`.
- **What the apply does.** The updater's schema phase adds the four `task` columns
  and `task_parent_task_idx` (additive, idempotent; `ADD COLUMN IF NOT EXISTS`, no
  data rewritten), the cockpit is rebuilt for the board changes, and the new
  settings take their defaults. No image, manifest or unit changes. Existing task
  rows have `created_by` NULL, an empty chain and no parent, and read as
  operator-created.
- **After the apply, the operator checks:** `GET /api/heartbeat` is healthy; the
  cockpit shows v2.69.0; and on the deployed tree
  `pytest -q tests/test_task_propose.py tests/test_task_backstops.py` passes
  (`tests/test_task_propose.py` pins `task.create` as a gated write).

## 2026-10-22 — v2.68.1: close-out of the documentation rewrite

docs: three close-out items from the v2.68.0 documentation rewrite. Two
documents, one template, one generated file and one test; no runtime, schema,
image, configmap or unit input changes, so the apply is the updater's normal
merge. **Still requires v2.66.0** (`min_upgrade_from` unchanged).

- **Checklist wording.** `scripts/checklist_template.md` said the `check`
  phase's nine sections were what "the ledger records its rows below", which
  conflated the nine dry sections with ledger rows. It now reads "it runs nine
  sections that change nothing (`./setup.sh check --list` names them); its
  three ledger rows appear below" (the rows are tree-pristine, ca-bundle and
  linger in `deploy/single/steps.tsv`). `deploy/single/CHECKLIST.md` is
  regenerated with `scripts/render_checklist.py`, not hand-edited.
- **Charter-authoring figures.** Three claims in
  `skills/central-command-conventions/references/charter-authoring.md` were
  checked against their sources. "Falls to 20-60% by twenty" is now "falls to as
  low as 20% by twenty": the abstract of arXiv 2608.02639 says the follow rate
  falls from ~96% to as low as 20% at up to twenty stacked instructions. The
  sentence that negative constraints degrade independently beyond about five
  per prompt is deleted: neither arXiv 2608.02639 nor 2607.19257 contains that
  finding in its full text. The "over 80% of a system prompt cut" precedent is
  kept and now cites its source, Anthropic's "The new rules of context
  engineering for Claude 5 generation models" (2026-07-24), which states that
  over 80% of Claude Code's system prompt was removed with no measurable loss
  on its coding evaluations.
- **Test flake.** `tests/test_tasks.py::test_unassigned_task_parks_awaiting_orchestrator`
  let the route's detached `orchestrator.recommend(...)` task run for real, so
  it sometimes outlived the event loop and tripped the 120 s timeout at
  teardown. The test now replaces `recommend` with a recording no-op, yields
  once, and asserts it was scheduled once with the task row; its other
  assertions are unchanged.

## 2026-10-22 — v2.68.0: the documentation set is layered, true and guarded

docs: the documentation-rewrite epic lands. Nine commits since v2.67.2
(`84346d68..2cbdc13b`) revise the documentation set so each layer owns its
content and points to the others for the rest, every surviving document says
only what is true, and a guard fails when the architecture document and the
tree disagree. Documents and the tests that guard them only; no runtime,
schema, image, configmap or unit input changes, so the apply is the updater's
normal merge. **Still requires v2.66.0** (`min_upgrade_from` unchanged).

- **Product requirements.** `docs/PRD.md` (the why, the who and the
  capabilities) already shipped in v2.67.2; it is the top layer the rest cite.
- **Architecture, and the drift guard.** `docs/ARCHITECTURE.md` is rewritten
  to the current version: package map, state sets, capabilities, events,
  heartbeat actions, `cc-*` routes and k3s manifests, with the rule that a
  change which invalidates a row fixes the row in the same change, and a
  closing "Where to read next" that names the other layers.
  `tests/test_architecture_doc.py` (new) ties the document to the tree: a
  renamed module, a missing path or a changed count fails it.
- **Rules.** `AGENTS.md` and the six `.claude/rules/*.md` files are corrected
  per the documentation rulings; lead sentences that overclaimed (schema
  loading, graphiti imports, the model-policy apply, exit codes) are
  reworded, one dead path glob dropped, and one bite mark added for the
  retry sweep.
- **Decision log.** Stale cites in `docs/decisions/` are corrected (DL-002,
  003, 005, 007, 011, 021, 025, 036, 037, 038, 047, 051, 065, 067, 079, 088,
  096, and the DL-098/DL-129 rule quotes) and **DL-141..DL-185** are added:
  the unabsorbed design-record decisions, the founding rejected alternatives
  and the failure-mode catalogue, so every rejected alternative has a home.
  `tests/test_decision_log.py` passes against the revised rules.
- **Founding record.** `docs/DESIGN.md` is frozen as the founding record:
  a frozen marker and dated superseded notes point at the decisions that
  replaced its inline text. `README.md`'s purpose section cites the PRD and
  its stale "status at a glance" prose is gone.
- **Runbooks.** `deploy/k3s/README.md`, `deploy/single/README.md`,
  `deploy/AIRGAP.md` and `docs/QUEUE.md` are corrected, with deployment
  specifics (hosts, addresses, users, paths) replaced by placeholders that
  each deployment resolves in its own private guidance;
  `docs/reference/work-environment-compatibility.md` is marked a record.
- **Roadmap.** `docs/ROADMAP.md` is regenerated from the PRD's roadmap:
  eleven items, each traceable to its PRD item; the older items were dropped
  with a dated reason apiece.
- **Skills.** The conventions skill cites the PRD glossary, and 21 skill
  files (`setup`, `discover`, `cc-test-sweep` and the bundled `confluence`,
  `graphiti`, `litellm`, `mcp`, `model-evaluation` skills) are corrected;
  deployment-specific facts in them carry `<!-- overlay: -->` markers for
  the instance-facts overlay to take over.
- **Fresh-context review.** Seven reviewers with no prior context read every
  tracked document outside `docs/vendor/` and `web/` (85 files, plus the 58
  design records' Status and As-built headers) against the PRD,
  `docs/ARCHITECTURE.md` and the code each names: about 150 stale claims
  fixed in place across 65 files, 8 findings on dated history answered with
  a dated note rather than a rewrite.
- **Sweep.** Duplicated layer pointers, a repeated heading and dead
  allowlist entries in two guard tests removed.
- **No document was deleted.** Every one kept live content; the deletion
  inventory (each path a test, script or hook names, with its guard) held,
  and no pinning test needed to change.
- **Private repo.** The private instance repo's status record and session
  guidance were rewritten in the same epic; nothing from it crosses into the
  public tree.

After applying through the cockpit updater, the operator runs
`pytest -q tests/test_architecture_doc.py tests/test_decision_log.py` on the
deployed tree: both guards pass there.

## 2026-10-21 — v2.67.2: the PRD lands in the public tree as docs/PRD.md

docs: the product requirements document (status final, 2026-10-21) is now
`docs/PRD.md`, the top layer of the master documentation set: the why, the
who and the capabilities, as decided by the operator. Documentation only;
nothing the updater rebuilds or re-applies. **Still requires v2.66.0**
(`min_upgrade_from` unchanged).

## 2026-10-18 — v2.67.1: the split's retrospective closes its open items

The deploy/pi split's retrospective, written after v2.67.0 was applied, found
five small verification gaps — none a defect in what shipped, each a check
or a sentence the two releases should have carried. This patch closes them:
two tests and two runbook sentences, nothing the updater rebuilds or
re-applies (no image, configmap, unit or schema input changes). **Still
requires v2.66.0** (`min_upgrade_from` unchanged).

- **The Python resolver mirrors' order is pinned again.** Release B's first
  story deleted the test that held `deploy/shared/litellm/policy.py` and
  `register-models.py` to the resolver's order — `deploy/k3s/.env` first,
  taken when it exists or is a symlink, the old path only after — and only
  `scripts/graph_inspect.py` was pinned afterwards. The Executor runs both
  files without `LITELLM_MASTER_KEY` in the environment, so that fallback is
  load-bearing: flipping the order would have passed the suite.
  `tests/test_deploy_pi_boundary.py` now holds all three mirrors to it.
- **The guard sees the segment-built form.** The tree-wide guard greps the
  literal `deploy/pi`, which is how `graph_inspect.py`'s `"deploy" / "pi" /
  ".env"` slipped past release A's move table. A second guard greps every
  tracked `.py` and `.sh` for the forms the languages build the path from
  (`"deploy" / "pi"`, `"deploy", "pi"`, either quote style) against its own
  enumerated allowlist — the three `_env_path` blocks and the tests that lay
  the old tree out under `tmp_path` or assert it is gone — so the shape
  planted anywhere else fails naming its file and line.
- **The runbook's whole-stack fallback says where its `.env` comes from.**
  `deploy/k3s/README.md` §10: the v2.65.3 archive carries only
  `.env.example` and the compose file `:?`-requires six variables from the
  `.env` beside it, so `deploy/k3s/.env` is copied to `deploy/pi/.env` before
  the first `docker compose up` (unless §0b's symlink is still there and
  already serves it). And §0b's leftover-removal one-liner states
  its precondition: only when `ls -la deploy/pi/.env` shows a symlink; a
  regular file there means the migrate step refused and must be settled
  first.
- **The floor test pins only the floor.** `test_the_floor_is_release_a`
  asserted `version=2.67.x` as well as `min_upgrade_from=2.66.0`, so the
  first 2.68.0 bump would have failed it at the gate; the version line is
  `tests/test_version_file.py`'s to check, and the test now keeps only the
  floor.

## 2026-10-18 — v2.67.0: deploy/pi/ is gone

Second of the two releases splitting `deploy/pi/` (v2.66.0 was the first;
spec: the deploy/pi split, 2026-10-17; audit ledger D8 step 2). The directory
is deleted whole — sixteen tracked files — and nothing in the tree reads it
any more. **Requires v2.66.0** (`min_upgrade_from`): the update INTO a release
is run by the installed updater, and only v2.66.x's names the new paths. A
v2.65.x updater's configmap row would die on `deploy/pi/litellm/config.yaml`
against the merged tree — after the merge, with no rollback — so an install
still on v2.65.x takes v2.66.0 first.

- **What left the tree.** The duplicate live set v2.66.0 kept for one release
  (`litellm/config.yaml`, `model-preferences.yaml`, `policy.py`,
  `register-models.py`, `checks.sh`, `cc-nerve.service`, `.env.example`),
  whose homes since v2.66.0 are `deploy/shared/litellm/`,
  `deploy/k3s/cc-nerve.service` and `deploy/k3s/.env.example`. The retired
  Docker Compose stack (`docker-compose.yml`, `cc-uvicorn.service`,
  `backup.sh`, `cc-backup.service`, `cc-backup.timer`, `verify.sh`,
  `migrate-from-desktop.sh`, `n8n/calendar-facade-writes.md`), superseded by
  the k3s deployment and drifted dead long before — it ran postgres, LiteLLM,
  Neo4j and n8n only. And the directory's README. `.gitignore` no longer
  lists `deploy/pi/migration/`.
- **The whole-stack fallback is reached through history.** Runbook
  `deploy/k3s/README.md` §10: `git show v2.65.3:deploy/pi/docker-compose.yml`
  reads the compose file and `git archive v2.65.3 deploy/pi | tar -x` restores
  the directory. The retired stack's bytes are identical at every tag from
  v2.65.3 through v2.66.2; the runbook pins v2.65.3 because a fallback should
  point at neither a bridge release nor a patch cut while the split was under
  way.
- **The one reader v2.66.0 missed.** `deploy/n8n/apply-workflows.sh --k3s`
  opened `deploy/pi/.env` by its literal path and worked only through the
  symlink `cc_k3s_env_migrate` leaves at the old path — which the post-apply
  checklist removes. It now resolves the env through `cc_k3s_env_file` like
  every other reader, and the guard that let it through scans every tracked
  shell script, not just `deploy/k3s/`. `scripts/graph_inspect.py`, which
  built the old path from segments where no literal-string guard sees it,
  prefers `deploy/k3s/.env` too.
- **Guarded.** `tests/test_deploy_pi_boundary.py` pins the deleted state:
  `git ls-files deploy/pi` is empty, every reader names the new paths, the
  floor is 2.66.0, and no tracked file names `deploy/pi` outside an
  enumerated allowlist — release history, dated design records, the
  resolver's fallback, operator-facing messages and comment lines — so the
  next reference anywhere else fails naming its file and line.
- **Kept on purpose.** The resolver's `deploy/pi/.env` fallback
  (`deploy/k3s/env-path.sh` and its Python mirrors) stays through this
  release and is dropped later, once the deployment is known to work without
  it. `deploy/shared/litellm/config.yaml` is untouched although two of its
  comments still say "gone in v2.67.0": any byte change to that file diffs
  the configmap row and restarts `cc-litellm`.
- **After applying:** `deploy/pi/` on a deployment holds only the untracked
  `.env` symlink (and a `litellm/__pycache__/`). The updater's `containers'
  env path` phase performs the move itself if `init-env.sh` was not run after
  v2.66.0; it refuses — WARN only — when both paths are regular files, so
  settle that before applying. Remove the leftovers by hand afterwards —
  `rm -r deploy/pi/litellm/__pycache__ && rmdir deploy/pi/litellm && rm
  deploy/pi/.env && rmdir deploy/pi`, two `rmdir`s so anything else left
  there stops the command instead of being swept: nothing automated needs the
  symlink now that v2.66.0 is the rollback floor. Runbook:
  `deploy/k3s/README.md` §0b and §10.

## 2026-10-18 — v2.66.2: default grants are opt-in per import

`POST /api/skills/import` honours a folder's `default_agents` only when the
body carries `apply_default_grants: true` (default false); both installers send
it for the bundled skills. A folder the operator imports by hand can no longer
grant itself to agents. v2.66.1 below applied them on every import.

## 2026-10-18 — v2.66.1: bundled skills arrive granted, not just imported

Found on a real deployment: after a reset every agent ran nine days with zero
skill grants, because the installers imported the seven bundled skills and
nothing told the operator that granting is a separate step.

- **`default_agents:` front-matter** in `skills/<id>/SKILL.md` — a comma list
  (bracketed or bare) of the agents that should hold the skill. All seven
  bundled skills now declare theirs.
- **`POST /api/skills/import` applies them create-only.** Via
  `repo.seed_skill_grants`: a grant is written only when NO `agent_skill_grant`
  row exists for that (agent, skill) — an active row is already done and a
  revoked one is the operator's decision, never undone. Ids that are not an
  active roster member are reported under `default_grants.unknown`, not an
  error. The response gains `default_grants {applied, skipped, unknown}`, and
  each applied grant emits `skill.granted` with actor `seed:skill`.
- **Both installers' `skills-imported` step print the count** ("applied N
  default skill grant(s)"); the single-node CHECKLIST row and
  `deploy/k3s/README.md` name the Agents view for further grants. The step
  still imports only skills the library lacks, so an existing library gains no
  grants on update.

## 2026-10-17 — v2.66.0: the live half of deploy/pi/ has a home named for what it is

First of two releases splitting `deploy/pi/` (spec: the deploy/pi split,
2026-10-17; audit ledger D8 step 2). The directory had been "part live, part
retired" since the k3s cutover: three things in it were read by name from both
tiers of the app and every k3s script, the rest was the retired Compose stack,
and every reader carried a "never delete it as a whole" warning. Now:

- **`deploy/shared/litellm/`** holds the five LiteLLM files (`config.yaml`,
  `model-preferences.yaml`, `policy.py`, `register-models.py`, `checks.sh`) —
  shared because the single-node installer runs `register-models.py` too. The
  Executor, the runtime's read tool, the packs, the k3s scripts and the
  single-node `llm` phase all name the new path. `config.yaml` and
  `model-preferences.yaml` are the k3s profile's declared policy; the single
  profile's equivalents stay `deploy/single/{litellm-config.yaml,models.json}`
  (`deploy/shared/README.md`).
- **`deploy/k3s/.env`** is the k3s containers' env (template
  `deploy/k3s/.env.example`), and **`deploy/k3s/env-path.sh`** is the one
  resolver every k3s script and `checks.sh` use: the new path when it exists,
  else `deploy/pi/.env`. The file is untracked, so the move is a filesystem
  act by one function, `cc_k3s_env_migrate`: `mv` with mode kept and a
  relative symlink left at the old path, refused when both paths are regular
  files. `init-env.sh` runs it first (the operator's step after this update);
  `cc-update.sh` runs it right after the merge of the next release, WARN-only.
  The two keys inside are never touched (`tests/test_k3s_env_path.py`).
- **`deploy/k3s/cc-nerve.service`** joins the other units.
- **Nothing is deleted.** The old copies stay byte-identical under
  `deploy/pi/` for one release, because the update INTO this release is run by
  the installed v2.65.x updater, whose configmap row, units glob and
  policy-apply still name those paths (`.claude/rules/deploy-k3s.md`, "the
  update ACROSS a removal"; `tests/test_deploy_pi_boundary.py` pins the
  duplicate set and that the retired files are still present). v2.67.0 deletes
  `deploy/pi/` whole once this release is validated and raises
  `min_upgrade_from` to 2.66.0. Runbook: `deploy/k3s/README.md` §0b.
## 2026-10-17 — v2.65.4: a declared `mode` reaches the row LiteLLM health-checks

`register-models.py` wrote a declared `mode` (`rerank`, `audio_speech`,
`audio_transcription`) only into `litellm_params`, but LiteLLM's `/health`
chooses its probe from `model_info.mode`. `cc-tts` and `cc-stt` were therefore
probed with a chat completion and reported "unhealthy" for weeks although real
speech calls worked. The script now writes `mode` to `model_info` as well:
on `POST /model/new` (create), and on update by a follow-up
`PATCH /model/{id}/update` — `POST /model/update` silently drops
`model_info.mode` (verified on the live proxy; LiteLLM's docs call it the
legacy route). `--shape` treats a row whose `model_info.mode` is missing as
setup's own earlier write and repairs it; hand-filled rows stay untouched.

## 2026-10-17 — v2.65.3: the decision log records what the operator remembers

Docs only — no runtime behavior changes. Two decision-log entries gain the
story behind the rule from the operator's own account, since no in-repo record
carried it: autodiscovery memory (DL-066) exists because the pre-v2.25.0 sweep
re-examined the whole provider catalog daily and tripped a provider's usage
limits before any of its models were used; the MCP server-name translation
(DL-065) exists because a `-` in a server name was rejected by the proxy in
practice. The six entries whose origin nobody remembers (DL-008, 051, 054, 063,
064, 088) keep "not recorded" on purpose — a rule's story being lost is a fact
worth stating, not a gap to fill with a guess.

## 2026-10-14 — v2.65.2: a rescope leaves nothing behind

The first live run of the curation round-trips (`CC_LIVE_GRAPH_TESTS=1`)
since the library migration failed on `rescope_episode`: a node the moved
episode had exclusively produced came back SPLIT instead of moved — a copy
in the target group, the original stranded in the old one with nothing but
its own provenance record pointing at it. The test's expectation had been
wrong since v2.20.0 and had never been run against a real graph.

- **Bookkeeping is not content.** Every hand-made write records an
  "operator manual entry" episode for provenance, and a node's own record
  mentions that one node and carries no fact. The move-or-split rule counted
  it as "another episode still mentions this node", so every curated node
  split on rescope. The operator's ruling (2026-10-14): a rescope is judged
  by its end state — the moved content exists in the target and nowhere
  else. The rule now ignores single-mention, fact-less operator records when
  deciding, and moves them WITH the node; an operator record that carries a
  fact (`create_edge`'s) mentions two nodes and is content, so it still
  counts. An entity that other content in the old group still mentions is
  still split, because that content was not asked to move. The result gains
  `provenance_moved`. No new property, no migration: the rule keys on the
  record's shape, so it covers every record already on a graph.
- **The round-trip states the rule.** Its "staying" episode is now an
  extraction-shaped content episode (an operator record mentioning one node
  IS bookkeeping under the new rule), and it asserts the end state: the moved
  node's provenance is in the target group and nothing in the old group
  mentions the node any more. Verified against a live Neo4j, 10 of 10.

## 2026-10-14 — v2.65.1: a conversation that consulted a teammate carries on

The EA's onboarding tour asked accountability to register the operator's
lines of effort; accountability drafted, the lane parked ("I'm holding here
until you've decided it"), the operator approved, and the EA's resumed turn
answered in text. The consult-resume tail then landed the lane DONE: the
answer went into `run_state.consult_answer`, which no pane renders, the
transcript never got the resumed turn, and the `agent:<id>:main` alias
resolved to nothing. The cockpit showed the lane frozen at "holding here"
with the tour unfinished.

- **A conversation asker rests, it does not land.** `_settle_consult_resume`
  now runs the same `_continue_if_conversation` tail a proposal made inside a
  conversation gets: the resumed turn is persisted, the session returns to
  AWAITING_OPERATOR, `conversation.continued` is pushed, and the
  `consult_wait` block is removed (`repo.drop_session_run_state_keys` — the
  merge writers cannot delete a key). One-shot and orchestration askers land
  exactly as before. `tests/test_consult_wait.py` pins it against the
  database.
- **Operator note:** the lane this was found on (the EA's tour) is already
  closed and cannot be reopened; start a new EA session and ask it to
  continue the tour. The cockpit update's hold stops the heartbeat and the
  restart only starts it again when `CC_HEARTBEAT_ENABLED=true`; set it, or
  every schedule stays off after an apply until `POST /api/heartbeat/start`.

## 2026-10-14 — v2.65.0: the extraction model is told to answer in JSON, and rules are entities

The first episode approved on the in-process library (v2.60.0) landed with no
entities and no facts: the local model answered the entity-extraction prompt
`{"extracted_entities": []}` in eight tokens, and the job finished DONE with
empty lists. Three later episodes extracted 14, 1 and 3 entities. Replaying
all four requests byte for byte, with first-token log-probabilities, showed
one mechanism behind all four outcomes.

- **The prompt never said "JSON", so every extraction was a coin flip.**
  graphiti-core 0.30's extraction prompt is a long "NEVER extract … when in
  doubt, do NOT extract" and, in the client's default `json_schema` mode, the
  schema travels only in `response_format` — the grammar is meant to do the
  rest. With thinking off the model's preferred first token was prose (`I`,
  grammar-illegal) on all four texts, and the two legal openers it fell back
  to sat 0.2–0.6 nats apart: the pretty-printed `{` goes on to list the
  entities, the compact `{"` closes the list empty. The v2.39.0 knife edge,
  flipped by the stricter upstream prompt. The client now appends upstream's
  own `json_object`-mode line — "Respond with a JSON object in the following
  format" plus the schema — to every structured call while `response_format`
  stays `json_schema`, so the server still enforces the shape. Measured on
  the four live texts with the prompt cache off: `{` moves to ~95 % on each,
  with the same entity sets the lucky runs produced. Thinking on is not the
  fix: the 4096-token budget goes entirely to reasoning (empty content), and
  at 16k it took five minutes to find one entity.
- **A standing rule is an entity.** Two of the four texts were rules the
  operator set (a contact cadence, a communication standard) and yielded one
  Person and no fact even when the JSON opener won — the Preference,
  Requirement and Procedure types exist for exactly those, and upstream's
  "abstract concepts … generic nouns" ban swallowed them. The ingest worker
  now passes `graph_ontology.EXTRACTION_INSTRUCTIONS` as
  `custom_extraction_instructions`: the three briefs become Procedures, the
  preferences Preferences, every named person, place and system stays, and
  nothing generic was added on the two concrete texts. One constant; changing
  it changes what every extraction is told, so measure before shipping.
- **Why nobody was told.** A DONE job with empty lists is a success to the
  library and to the worker, and the Verify tab — the designed door for
  "extraction produced nothing" (v2.59.0's *Nothing expected*) — was off on
  the deployment that hit this (the sweep schedule disabled, the auditor
  unset since the clean slate). Enable `graph-verify-sweep` and set
  `CC_GRAPH_AUDITOR_ENABLED`; the row this release was written for parks
  there and can be re-submitted once the update is applied.
- Guards: `tests/test_graphiti_client.py` (the appended line and the kept
  `json_schema` mode), `tests/test_graph_ingest.py` (the worker passes the
  instructions), `tests/test_graph_ontology.py` (the text, pinned).

## 2026-10-07 — v2.64.2: reset removes dead pods before it deletes a claim

v2.64.1's reset got one line further and stopped at `reset-wipe-cc-pgdata`.
The dead pod that had stalled the drain wait was still there, and the
pvc-protection controller counts every scheduled pod that mounts a claim as
its user — a pod in a terminal phase included; only a pod already shut down
(a deletion timestamp with zero grace) is ignored. So the claim's deletion
waited on a pod that was never going to leave.

- **Dead pods are deleted before the claim.** Once no live pod is left,
  everything still carrying the store's label is dead and is removed with
  `kubectl delete pods -l app=<store>`; then the claim goes.
- **A re-run finishes a half-deleted claim.** A claim a previous run asked to
  delete and that is still waiting can host no pod, so it cannot be dumped.
  The phase removes its dead pods, waits for it to go, recreates the store on
  an empty volume, and says so in a WARN: the backup that follows dumps that
  empty store, and the dump worth keeping is the previous run's
  `keep-pre-reset-*` folder. The run then proceeds to the wipe proper.
- `tests/test_k3s_reset_phase.py` covers both orders.

## 2026-10-07 — v2.64.1: reset waits for live pods only, and a re-run can take its backup

The first real run of `setup.sh reset` (v2.63.0) stopped twice at the same
line: `cc-postgres` scaled to 0, and "a pod is still terminating after 180s".
It was not terminating. The wait listed every pod carrying `app=cc-postgres`,
and a pod in a terminal phase — one the cluster's GC never collected — keeps
the label and never leaves on a scale-down, so the wait could not end. The
backup a few seconds earlier had dumped the same database without trouble.

- **The drain wait counts live pods only** (`--field-selector
  status.phase!=Succeeded,status.phase!=Failed`). A dead pod holds no volume
  — PVC protection ignores it too — so it is not waited for. The FAIL line
  now prints what is listed instead of guessing why.
- **A re-run after a partial failure starts with a backup it can take.** The
  phase scales a store to 0 before it deletes its volume; a failure between
  the two left the spine stopped, and the next run's `backup.sh` had nothing
  to dump and refused to proceed. A store found at 0 replicas is scaled back
  to 1 and rolled out before the backup.
- `tests/test_k3s_reset_phase.py` covers both: a dead pod in the listing, and
  a store left at zero.

## 2026-10-06 — v2.64.0: a k3s install comes up with its skills

The single-node installer has imported the bundled `skills/` folders at boot
since v2.57.0. The k3s driver never did: a fresh spine there had an empty
skill library until the operator imported each folder by hand, and agents
whose charters lean on a skill ran without it. **Requires v2.60.0**, as before.

- **`./deploy/k3s/setup.sh app` imports the bundled skills.** After the units
  start it waits for the API to answer, then posts every `skills/<id>/SKILL.md`
  folder to `POST /api/skills/import` with the folder name as the id — the same
  step, with the same rules, as the single-node `boot/skills-imported` row.
- **Create-only.** A skill the library already holds is left as it is, retired
  ones included, even when this release changed the bundled copy. On an
  existing install the phase adds only what the library lacks.
- **A failure says which skill.** An import the API refuses, or an API that
  does not answer within 180 seconds, is a FAIL line naming the skill and the
  route, not a silent skip.
- The updater does not run this step. After an update that adds a bundled
  skill, run `./deploy/k3s/setup.sh app`. `deploy/k3s/README.md` §7;
  `tests/test_k3s_skills_import.py`.

## 2026-10-06 — v2.63.0: start over on the same k3s cluster with one command

Testing the install as a new operator sees it — the name prompt, the team tour,
the first mail, an empty graph — meant deleting volumes and moving files by
hand from the runbook. `deploy/k3s/setup.sh` gains a `reset` phase that does
it. Nothing changes for a running deployment that never calls it. **Requires
v2.60.0**, as before.

- **`./deploy/k3s/setup.sh reset --confirm-wipe`** deletes the spine database
  and the knowledge graph and recreates both empty, removes what agents
  deployed (MCP servers, sandbox jobs, synced `servers/` folders), and moves the
  app's `.env` and `web/.env` aside so the next run starts from `.env.example`.
  It keeps the cluster, the images, the LiteLLM database, the n8n database
  (the mail and calendar OAuth) and `deploy/pi/.env`. `--keep-env` leaves the
  two env files in place.
- **A bare `reset` changes nothing.** It prints the plan and stops with a
  USERACTION line (exit 3). The phase is never part of the no-argument run.
- **No complete backup, no wipe.** `backup.sh` runs first. Unless it exits 0
  and leaves all four dumps and the key file, nothing is stopped or deleted.
  The set is hard-linked into `keep-pre-reset-<stamp>/` under the backup
  directory, which the nightly retention never prunes; the moved env files
  land beside it.
- **It proves the result.** The phase fails unless the spine answers with a
  seeded roster and an empty mail ledger and the graph answers with zero
  nodes. It leaves the app stopped; `./deploy/k3s/setup.sh --clean-install`
  installs on the empty stores.
- Runbook: `deploy/k3s/README.md` §8a, including what a reset does not reach
  (mail and issues already changed outside, a systemd drop-in, skills).
  `tests/test_k3s_reset_phase.py` runs the phase under stubs.

## 2026-10-06 — v2.62.1: one answer is enough for a dedicated reranker, and k3s can run without one

v2.62.0 let a single-node operator name the reranker with one answer,
`CC_LLM_UPSTREAM_MODEL_CC_RERANK`, but registered it as `openai/<id>`. LiteLLM's
`openai/` provider cannot answer `/rerank` (measured on a real proxy: HTTP 500
"Unsupported provider: openai"), so that answer could only ever produce the chat
tier, never the dedicated one the question names first. On k3s, a site with no
reranker could not finish the install at all: `cc-rerank` and
`qwen3-rerank-local` were required rows. **Requires v2.60.0**, as before.

- **The answer is tried as both kinds, dedicated first.** When `.env` declares
  the upstream and `CC_LLM_UPSTREAM_MODEL_CC_RERANK`, the llm phase registers
  the row and probes it, then tries the next shape, keeping the one that
  answers:
  - a dedicated reranker: `cohere/<id>`, `api_base` = the declared base ending
    `/v1/rerank` (a base ending `/v1` or `/v1/` is not doubled), `mode: rerank`.
    This is the shape a llama.cpp `--rerank` server answers.
  - a chat model: `openai/<id>` on the declared base.
  If neither answers, the chat row stays — the plain mapping of what you typed
  — and the WARN says both were tried and lists the rerank providers LiteLLM
  documents, for a row you fill by hand.
- **You can name the provider.** An answer starting `cohere/`,
  `hosted_vllm/` or `infinity/` is registered verbatim as a dedicated reranker
  and probed only that way. Any other text is the model id, `org/model`
  included.
- **Setup only reshapes rows it made.** A row is rewritten only when it is
  absent, a skeleton, or one of the shapes the current answer derives. A row
  filled in the LiteLLM UI is never rewritten; it is probed as it is. A kind
  that is set registers and probes only its own shape. A re-run with nothing
  changed writes nothing.
- **k3s can finish with no reranker.** `cc-rerank` and `qwen3-rerank-local` are
  optional in the declaration. Left unfilled, the catalog step does not pause
  for them; the probe passes with "no reranker" and writes
  `CC_GRAPH_RERANK_ALIAS=` (empty) to the app's `.env`, so neither the
  installer's default nor the updater's turns reranking on later. An unfilled
  row that the app's `.env` names is a gate whose message gives that exact line
  and how to map a chat model instead. A filled row is probed exactly as before.
- **What each install does:**
  - **k3s, updating from 2.62.0:** nothing. The update changes code and the
    LiteLLM declaration file, which only setup reads; nothing is rebuilt and
    the proxy is not restarted. The updater's routing-policy apply runs as on
    every update and reads none of what changed.
  - **Single node, updating:** nothing changes unless you answered
    `CC_LLM_UPSTREAM_MODEL_CC_RERANK` and setup left `CC_GRAPH_RERANK_KIND`
    empty. To have a dedicated reranker at that base tried now, empty
    `CC_GRAPH_RERANK_KIND` (if v2.62.0 wrote `chat`) and run `./setup.sh`.

## 2026-10-05 — v2.62.0: graph search reranks with the best model a site has, and a reranker that fails says so

Graph search orders the facts it finds before an agent sees them, and a
reranker does that ordering far better than rank fusion alone. A benchmark run
after the move to graphiti-core (a synthetic corpus, 72 known-answer questions,
8 results) put the right fact first 37.5% of the time with no reranker, 66.7%
with an ordinary chat model doing the reranking, and 75.0% with a dedicated
reranker; the last two were not distinguishable on that corpus. It also showed
that a single-node install had no reranking at all: it built a reranker on a
`gpt-4.1-nano` alias that search never called. Now every install reranks with
the best thing it has, through one alias. **Requires v2.60.0**, as before.

- **One optional alias, three tiers.** `cc-rerank` mapped to a dedicated
  reranker (LiteLLM `/rerank`), otherwise to a chat model asked True/False per
  candidate and scored from its logprobs, otherwise nothing.
  `CC_GRAPH_RERANK_KIND` (`rerank` or `chat`) says which; empty with an alias
  set means `rerank`, which is what the k3s profile has always run.
  - A chat model used as a reranker must return logprobs and must not think
    first: a model that reasons answers with a reasoning token and every score
    is noise. Thinking is switched off on the alias — for a llama.cpp backend,
    `chat_template_kwargs: {"enable_thinking": false}` on the row, as
    `graphiti-llm` carries it.
  - The question is graphiti-core's own, word for word; a test holds it to the
    installed library so the benchmark keeps describing what we send. We do not
    send upstream's `logit_bias`, which names two OpenAI-tokenizer token ids.
  - A chat reranker costs up to twice the search limit in one-token calls per
    search — up to 50 for an agent's fact search.
- **Setup probes the kind.** On both substrates the llm phase asks the alias
  LiteLLM's `/rerank` first, then the chat shape, and writes
  `CC_GRAPH_RERANK_ALIAS` and `CC_GRAPH_RERANK_KIND` only where `.env` has
  none. A kind that is set is proven on every run, never re-detected; empty it
  to re-detect. On single node `cc-rerank` is optional: its skeleton is created
  and the run never pauses for it, unmapped is a PASS line, and mapped but
  answering neither shape is a WARN that leaves it unused. The app's key gains
  the alias once it is in use. On k3s the alias is required, as before, so a
  failing probe is the same stop as the other aliases'. The LiteLLM row is no
  longer held to the dedicated shape: setup's probe judges it.
- **A reranker that fails raises.** Before, a reranker error quietly fell
  back to the unranked order. The operator's rule now applies: routing and
  retries are LiteLLM's, and anything that fails retries or reports an error.
  There is no fallback order and no time budget. An agent's graph search
  retries a transient failure (unreachable, 429, 5xx, timeout) once and then
  reports the graph unavailable; a malformed answer is reported at once.
  **This changes behaviour for a k3s deployment with a dedicated reranker:**
  a reranker outage used to make search ordering silently worse; now graph fact
  search fails, after that retry, until the reranker is back. Running without
  a reranker is still a choice: empty `CC_GRAPH_RERANK_ALIAS`.
- **You can see it.** The self-check gains `graph-rerank`: no reranker is a
  PASS line saying search uses rank fusion; with one, it ranks a relevant and
  an irrelevant passage as the app and fails, naming the usual causes, if it
  cannot. The Systems page's Graphiti row shows the reranker in use, its call
  count and median time, and its last error.
- **`gpt-4.1-nano` is retired.** It is no longer a required alias, a question,
  a probe or a declared row on either substrate. An existing row and its
  `CC_LLM_UPSTREAM_MODEL_GPT_4_1_NANO` key are left alone and do nothing;
  delete them whenever convenient.
- **Measure your own.** `scripts/graph_rerank_bench.py` ingests the synthetic
  corpus into a scratch group, compares no reranker, the configured one, and
  any aliases you name, and deletes the group again. It refuses to run without
  `--i-understand-this-writes-to-the-graph`. Ingestion takes about 25 s per
  episode on a single local model slot.
- **What each install does:**
  - **k3s, updating from 2.61.0:** nothing. `CC_GRAPH_RERANK_ALIAS=cc-rerank`
    with no kind keeps using `/rerank`. The update changes code only, with no
    image rebuild and no proxy restart. A setup re-run later probes and
    writes `CC_GRAPH_RERANK_KIND=rerank`.
  - **Single node, updating:** the update's llm phase creates the `cc-rerank`
    skeleton and finds it unmapped, so search runs as it did, with no
    reranker. **To turn reranking on,** do one of these, then run
    `./setup.sh`:
    - answer `CC_LLM_UPSTREAM_MODEL_CC_RERANK` in `./setup.sh configure`. The
      same model id as `graphiti-llm` is the one-line answer when no
      dedicated reranker exists. On a hybrid-thinking llama.cpp model, also
      switch thinking off on the `cc-rerank` row.
    - fill the `cc-rerank` row in the LiteLLM UI and set
      `CC_GRAPH_RERANK_ALIAS=cc-rerank` in `.env`.
  - **Single node that had set `CC_GRAPH_RERANK_ALIAS` by hand:** the update
    probes it and writes the kind. If it answers neither shape, the update
    stops and says why; fix the row or empty the key.

## 2026-10-05 — v2.61.0: an episode can be deleted, and agents can search by time, type and neighbourhood

The second half of the move onto graphiti-core. An approved episode could be
added to the graph and never taken back out: a wrong claim stayed, and its
facts with it. Now the operator can delete an episode — from the episode walk
or from an entity's source list — or approve a deletion the curator proposes,
and in both cases sees exactly what will go before anything does. **Requires
v2.60.0** (`min_upgrade_from`): an install must now step through each release
tag in order (2.59.1 → 2.60.0 → 2.61.0).

- **Deleting an episode, with a preview.** The rule is graphiti-core's own
  `remove_episode`: the episode, the facts it was the first to create, the
  entities no other episode mentions. Because those entities are deleted with
  everything attached, other episodes' facts on them go too; the preview
  lists them separately as collateral. It also lists the surviving facts that
  will stop citing the episode — a cleanup upstream skips and we do. The
  deletion runs as a job on the episode's group queue, so it never races an
  extraction, and in a single transaction, so it happens whole or not at all.
  If the graph changes between the preview and the deletion, nothing is
  deleted: the Executor refuses, the job refuses, and the cockpit re-reads
  the preview. It is irreversible; to restore an episode, propose it again.
  - In the cockpit: "Delete episode" in the walk and beside each source
    episode in the detail drawer. The dialog lists the counts, the facts and
    entities, the collateral (flagged) and the facts that only lose the
    citation, and asks for an explicit acknowledgement. After a deletion the
    walk moves to the neighbouring episode. A deletion still waiting behind
    earlier work in its group reads "queued".
  - For agents: a gated `graph.delete_episode` in the curator's `graph-curate`
    pack, proposed through `propose_delete_episode`, which puts the preview
    in the proposal for the operator to approve.
  - **Reworking an episode is a deletion plus a fresh episode** with the
    corrected text. An episode is never edited in place, because its text is
    what the operator approved. A wrong extraction of a right text is still
    fixed with the curator's surgical edits.
  - The record: `graph.curated` when the operator confirms, the proposal's
    decision when one is approved, and `graph.episode.deleted` with every uuid
    removed when the job finishes. A refused or failed deletion is
    `graph.ingest.failed`. Verification rows that audited a deleted episode
    are kept as they are; the Verify tab marks them "episode deleted", and
    the sweep no longer reads a deleted episode as an extraction that
    produced nothing.
  - The graph audit gains two findings: facts whose source list is empty or
    names an episode that no longer exists, and episodes whose fact list
    names a fact that is gone. The deletion rule trusts each fact's first
    source, so look at these before deleting around them.
- **Agents can narrow a graph search.**
  - **By time:** `as_of` (what was true at an instant), or `after`/`before`
    (true at some point in a window). A fact with no recorded end counts as
    still true.
  - **By type:** entity search takes types from the ten ontology types; a
    wrong name comes back with the list.
  - **By neighbourhood:** both searches, and the curator's group search, can
    rank by distance from one entity.
  - With no filter, every search makes exactly the call it made before.
- **Hand-made graph writes have the shape extraction writes, and a test
  holds them to it.** The test derives the property sets from the installed
  graphiti-core, so an upgrade that changes them fails the suite instead of
  forking the graph. Facts made in the cockpit or by curation now carry
  `expired_at` and `reference_time` like extracted ones. Vectors are stored
  the way the library stores them. The `embedding_model`/
  `embedding_dimensions` stamp is no longer written: graphiti-core reports
  unknown properties as attributes, so it had been showing up in agents' fact
  results; existing stamps are stripped from results.
- **The cockpit reads a relationship's real endpoints.** Before, it read the
  copy kept in the edge's properties. Both are still written, and the audit
  still compares them.
- **Fixed: moving an episode to another group could lose facts.** When an
  episode moved and an entity it mentioned stayed behind as a split copy, the
  facts on that entity were deleted instead of moved. Found while testing
  this release on a scratch graph.
- **The Graphiti server's leftovers are gone.** Its frozen image files and
  build script are deleted, and its configmap and Secret are removed from the
  cluster at the update. v2.60.0's updater, which applies this release, has
  no row for any of them. Comments inside image build inputs and the LiteLLM
  config that still name the server are left alone, because editing one
  would rebuild an image or restart the proxy during the update.
- **What an existing deployment does by hand:**
  - **Grants:** nothing. `graph.delete_episode` is in the `graph-curate` pack
    the curator already holds.
  - **Curator charter:** an already-hired curator keeps the charter it has.
    The new delete-and-rework guidance reaches it through the pack's text at
    every run; for the charter itself, update it in the cockpit if you want
    the new paragraph there too.
  - **Skill text:** the graphiti skill's reference text in the tree describes
    the filters and deletion. A deployment whose skills were imported earlier
    keeps its imported copy until it is updated.
  - **Before the first deletion:** run Graph → Audit and look at "Facts with
    broken provenance".
  - **Updating:** the ordinary one-click update from 2.60.0. On single node,
    `./update.sh apply`.

## 2026-10-05 — v2.60.0: the knowledge graph runs in the application

Extraction and search used to go through the stock Graphiti MCP server, a
separate service that acknowledged an episode as "queued", kept the queue in
memory, logged a failure after the acknowledgement and dropped it. A restart
lost whatever it held, and nothing said whether an approved episode had
landed: the verification sweep inferred it from outside, with an absence
deadline, a queue-depth estimate and a one-shot re-submission. The library
the server wrapped, graphiti-core, now runs inside the control plane, and the
server is gone. **Requires v2.59.1** (`min_upgrade_from`): on k3s that
bridge's updater is the one that applies this release, and it does the steps
below that an existing install needs. Anything older is refused before
anything changes.

- **No Graphiti server, on either profile.** The `cc-graphiti` deployment and
  service (k3s), the compose service (single node), the image and its build,
  its config file, its port, and its three LiteLLM keys are retired. The app's
  own key now reaches `graphiti-llm`, `cc-embedding` and, on k3s, `cc-rerank`.
  An existing k3s key is widened in place, with the same value and no
  re-mint. One fewer image to build and mirror; graphiti-core arrives with
  the rest of the Python dependencies.
- **Ingestion is a durable queue in Postgres.** An approval writes a job, and
  extraction runs after it, strictly in order within a group and side by
  side across groups, with no global cap. A transient failure (the graph
  down for its nightly dump, a model outage, a 429) waits and runs again. A
  permanent one fails the job.
- **What the operator sees differently.**
  - A failed extraction now appears in the Verify tab with its error, instead
    of disappearing.
  - The Systems page's graph row shows the queue: queued, running and failed.
  - There are no re-submissions; the verification sweep audits an episode by
    the id its job recorded.
- **Two server bugs are gone with it.** Asking a graph search for more than
  ten results returns more than ten. "The latest episodes" are the latest by
  time, not an arbitrary slice.
- **The two upstream fixes we carry are patch files applied to the installed
  package**, after every dependency install: the k3s installer and updater
  (rollbacks included), and a new single-node step after `app/install`.
  Without them graph reads still work, but the ingest worker refuses to
  extract: jobs stay queued and the self-check's `graph-patches` line says
  why.
- **Deliberately unchanged:** each profile's search reranking (the
  cross-encoder on k3s through `CC_GRAPH_RERANK_ALIAS`, which the updater
  adds; the RRF recipes on single node, as before), every model alias, the
  ontology, and what an agent can call.
- **Left for the next release.** On k3s the old image's build files stay in
  the tree, frozen and unused, for this one release, because the updater that
  applies it still carries a row for them. The old configmap and Secret are
  removed one release later, so a rollback still finds them. A few comments
  that sit inside image build inputs still name the server; editing them now
  would rebuild those images during the update.
- **Applying it:**
  - Apply v2.59.1 first, then this release, by the ordinary one-click update.
  - On single node, `./update.sh apply`, then `./setup.sh` to start the API;
    the stack phase removes the old container.
  - Once rollback to 2.59.x is no longer wanted, the old Graphiti image and
    its three LiteLLM key aliases (`graphiti-llm`, `graphiti-embeddings`,
    `graphiti-reranker`) can be removed.

## 2026-10-05 — v2.59.1: the updater learns the steps the next release needs

A bridge release: nothing changes for a running deployment. The next release
moves the knowledge graph's extraction and search into the application
(graphiti-core as a library, no Graphiti server), and on the k3s profile the
update INTO a release is run by the updater of the release it replaces —
systemd runs the copy on disk, and the merge only replaces it for the next
run. So what that update needs has to be in the updater one release earlier.
v2.60.0 requires v2.59.1 (`min_upgrade_from`); the updater refuses the jump
from anything older, before it changes anything.

- **The patch step follows every dependency install.** When the release being
  applied ships `scripts/apply_graphiti_patches.py`, `cc-update.sh` runs it
  with the venv's Python right after `uv pip install` — in the forward pass
  and in a rollback's rebuild. No script, no step: this release ships none,
  and a rollback onto it finds none. A failure is a warning, never a stop.
- **The app's configuration is reconciled before the services start.** A new
  `reconcile` phase, after the units and the n8n workflows: each setting in
  `APP_ENV_DEFAULTS` is appended to the app's `.env` when the key is absent
  AND the release being applied declares it in `.env.example` (today one
  row, `CC_GRAPH_RERANK_ALIAS=cc-rerank`, which no current release declares,
  so nothing is written yet; an operator's own value, an empty one included,
  is never touched); and the app key's LiteLLM scope is widened by the
  release's own `mint-keys.sh --scope-only` when it has that flag (this
  release's does not). Warnings only — a gap here holds graph work, it does
  not stop an update half-way.
- **Applying it:** the ordinary one-click update. On k3s it takes effect for
  the update AFTER this one, which is the point. The single-node profile is
  unchanged: its updater already runs the new release's own `setup.sh`.

## 2026-10-03 — v2.59.0: follow-ups leave the graph

The executive assistant kept its follow-ups — commitments and open questions
— as private graph episodes, and read them back into every brief. A follow-up
is state: it opens, it has an owner, it closes. The graph holds facts and
cannot close anything; a "closing episode" retires the old fact only if the
extractor happens to invalidate it. On a live instance the first thing the
mechanism recorded was the agent's own run state ("the next resumed run
should continue the tour"), which extraction rightly turned into nothing,
which the verification worklist flagged as a failure, which the curator then
"fixed" by building entities and relationships for it by hand.

- **Follow-ups are routed by kind, to stores that can close them.** The EA's
  built-in charter no longer says to record them as episodes. A question only
  the operator can settle is an `ask_operator` item; work a teammate owes is
  a task; a dated commitment is an issue in the tracker, labelled
  `follow-up`, filed by the teammate who holds the tracker (the EA proposes
  the task, it is granted nothing new). With no such teammate the commitment
  is stated in the report and not tracked.
- **An agent's own run state is not recorded separately at all.** The
  transcript, the open ask and the tasks that exist already hold it; the
  charter says to put "where I am" in the ask or conclusion being written
  anyway, and never in a graph episode, a task or an issue of its own.
- **The `graph.add_episode` retention test refuses process state for every
  agent, in any scope** — where a run got to, what the next run should do, a
  commitment or question still open.
- **The EA's brief reads what replaced the graph block.** `follow_ups` (a
  semantic search of the EA's private partition) is gone. `open_tasks` lists
  every unfinished task; `tracked_follow_ups` lists the tracker's open
  `follow-up` issues, soonest due first, and is omitted when Jira is not
  configured. A tracker outage degrades that one key and never the contact.
  `graphiti.search_private_facts` had no other caller and is removed.
- **An empty extraction has a door that is not the curator.** In the Verify
  tab a row whose extraction produced nothing now says that this can be the
  right result and offers **Nothing expected** (the existing confirm, closing
  the row without a task). And the curator's remediation brief names no
  change as a valid outcome: for a text with no durable fact in it, say so
  and propose nothing.
- **Applying it:** the code half needs nothing by hand. Two things do, on a
  deployment that has run the EA: its STORED charter is a governed version
  and keeps the old paragraph until it is revised (the built-in is only the
  fallback), and episodes already written to the EA's private partition stay
  there until curated out.

## 2026-10-03 — v2.58.3: a late k3s no longer leaves the control plane dead

- **The three long-running k3s host units `Want` k3s instead of `Require`
  it.** `cc-uvicorn`, `cc-sandbox-runner` and `cc-graph-bolt` declared
  `Requires=k3s.service`. On a boot where k3s failed its first start attempt
  (its network was not up yet), systemd cancelled their start jobs with
  "Dependency failed"; k3s's own retry had the cluster up ninety seconds
  later, and nothing re-queued them — `Restart=always` only applies to a
  unit that has run. Every pod was healthy and the control plane stayed down
  until the operator ran `systemctl start` by hand. With `Wants=` + `After=`
  the units still start k3s and still order after it, but start either way
  and retry on their own until the cluster answers (cc-uvicorn's readiness
  wait on 5442, cc-graph-bolt's ClusterIP lookup, each under
  `Restart=always`).
- **Behaviour change:** an explicit `systemctl stop k3s` or `restart k3s` no
  longer stops or restarts these three units with it. They keep running and
  reconnect when the cluster is back. The updater never relied on that — it
  stops and starts the app units by name. `cc-backup.service` keeps
  `Requires=`: a timer-fired one-shot should fail when k3s is down.
- **Applying it:** the updater installs the changed unit files and reloads
  systemd; nothing to do by hand. `tests/test_k3s_units_boot.py` pins the
  three units (and fails if a new always-on unit ordered after k3s is not
  added to its list).

## 2026-10-02 — v2.58.2: what the first laptop run found

The design record's P5 is a fresh install on a Windows laptop, driven from
the checklist alone. The first pass (ledger in the private instance repo)
stopped on three blocking findings and recorded a dozen more; this release
is those fixes, and the ones from the second pass that followed. The third
pass, on this release's tree, was clean: a fresh install to every ledger row
done, an interrupted and resumed `app`, a killed run, the demo, a reboot with
nobody at the keyboard, an update that could not be acquired, a clean
update, a rollback, and the adoption of a deployment that predates the
ledger. **This is the release the design record's P5 gates: the work site
can update to it** — a deployment installed before v2.55.0 is asked, once,
to run `./setup.sh`, which adopts it. What the run did not cover (a Linux
host, n8n on this profile, a CA/proxy/mirror on this release) is listed in
the design record.

- **Fixed (blocked every default install): the mail self-check.** It read a
  set `CC_EMAIL_FACADE_TOKEN` as "the n8n façade is configured" — and
  `make-secrets.sh` generates that token on every install — so with n8n off
  it dialled a façade that was not there, `verify/selfcheck` FAILed and
  `boot` was unreachable. The check now asks what the app does: Exchange
  configured → checked; otherwise only when something reads mail
  (`CC_FEED_ENABLED=1`, or an enabled heartbeat `feed.poll` schedule); else
  not applicable. `CC_ENABLE_N8N` is not the signal — the k3s profile does
  not set it.
- **Fixed (blocked every update on Windows): the import's unzip.** Git for
  Windows' UnZip does not let `*` cross `/`, so the `docs/vendor/*` skip
  excluded 3 of 49,809 entries and the vendor tree's four symlinks made every
  release zip — GitHub's own included — fail to import. The import now
  unpacks with the Python the install already uses (`release-zip.py`): the
  vendor skip is a path prefix, modes are restored from the archive, a name
  that escapes is refused, and a symlink is recorded into the import commit
  rather than written to disk. `unzip` is no longer needed on any host.
- **Fixed (blocked the test gate on Windows): one slow test killed the
  suite.** pytest-timeout on Windows can only end the whole session when a
  test passes the 120 s ceiling, with no summary. Every test that runs the
  real installer is marked with its own ceiling and runs the driver through
  a helper that kills the process tree and fails that one test. The 18 tests
  that failed on Windows were harness defects (Git Bash's launcher prepends
  `/mingw64/bin` to `PATH`, so a stub `curl` was shadowed; CRLF in stub data;
  MSYS re-splitting a multi-line argument; brace expansion of an unquoted
  sed program; MSYS vs Windows spellings of `$PWD`) and are fixed; the one
  product defect among them is below. Twelve driver invocations were trimmed
  from the slowest tests, and the trust-step tests remove the images they
  build.
- **Fixed: `v_path` let a URL through on Windows.** The validator normalised
  the answer with `cygpath` before testing for `://`, which collapses the
  `//`; `configure` then stored a mangled path that surfaced later as "no
  such file".
- **Fixed: the ledger misrecorded a stop.** Rows after a failed step were
  judged by their probes (some `done`, some `failed` with no reason); the
  llm pause recorded `catalog-filled` as `done` because its probe counted a
  placeholder skeleton as registered and its USERACTION was printed under a
  name that is no row. Now a row the phase never reached is `pending`, a
  pause is `gate`, every reporter line in a phase file names a row of that
  phase (guarded), and `catalog-filled` means filled.
- **Fixed: `./update.sh apply` with nothing imported redeployed the installed
  release** (eight minutes, every phase by name). It now resumes only an
  update that merged and stopped, and otherwise says there is nothing to
  apply.
- **Fixed: the cockpit rebuilt on every re-run.** `npm ci` (~70 s) and
  `npm run build` (~66 s) ran whenever the `fetch` or `app` phase did, with
  nothing in `web/` changed. Both record their inputs' hash in the state dir
  and skip when it matches.
- **The driver starts a tenth of the processes.** On Windows every
  `./setup.sh` command spent ~21 s before its first line and ~60 s on the
  plan: the ledger code forked `cut` per manifest field, `sha256sum` per row
  and `date` per log line, and a fork under MSYS costs 10–50 ms. Those paths
  now run in-process (measured on Linux: `stop` 424 → 20 processes, the plan
  571 → 26, a refused command 410 → 7), each probe is asked once per run
  instead of twice, and every fingerprint value is unchanged, so an existing
  ledger is judged exactly as before. The Windows figures are measured on the
  repeat run.
- **`stop` no longer kills a listener it has no record of.** The Windows
  fallback that kills the process `netstat` names on the port now runs only
  when a unit or a pid file says this install started it.
- **Fixed: `llm` re-ran on every `./setup.sh` with the speech engine off.**
  The plan asks the probes before `.env` is exported, and the list of
  required aliases read `CC_ENABLE_SPEECH` from the environment only, so it
  demanded `cc-tts`/`cc-stt` and read a filled catalog as unfilled. Probes
  read flags from `.env` now. Found beside it and fixed: multi-line captures
  of the interpreter's output kept a `\r` on Windows (the bundled skills
  would have been re-imported on every boot; a registry tag never matched its
  constraint), and a line-ending strip written inside a command substitution
  did nothing on Git Bash, so a CRLF-only change moved a tree hash.
- **Fixed: `check` WARNed that the package indexes were unreachable while
  they answered.** It downloaded the whole PyPI simple index (46.7 MB) under
  a 10 s limit; it asks with HEAD now. The indexes section and
  `deploy/discover.sh` had the same shape (25.8 MB of npm metadata, where a
  timeout was a FAIL): each now asks for one small project the install
  itself resolves (`h11`, `picocolors` — taken from the lockfiles, so a
  mirror seeded from them holds both, which the old `pip`/`npm` probes did
  not guarantee).
- **A path answer written with backslashes is refused by `check`.**
  `setup.sh` sources `.env`, so bash drops the backslashes, while `update.sh`
  reads the text as written — the two disagreed about the state dir. The
  FAIL names the key and the forward-slash spelling.
- The second laptop pass ran the fixes for real: the suite finishes there in
  26–36 minutes (it was killed at 79 % before, and took 64 minutes by hand),
  the first output line comes at about one second (it was 21), and the
  installer tests that were skipped on Windows for PATH reasons now run and
  pass there (779 passed, 58 skipped for POSIX-only mechanisms).
- **Fixed: an unattended reboot hung at "What should the agents call you?"**
  The logon entry runs in a console, so the resume run prompted and waited in
  a locked session whenever the operator's name had been given in the
  cockpit rather than in `.env`. The logon run takes its stdin from
  `/dev/null` now. It also no longer trusts an exit code alone (a driver
  killed from outside can return 0 on Windows): an attempt is finished only
  when the driver logged its own `run end` line. And exactly one logon entry
  is registered — a scheduled task created by an elevated run and a
  Startup-folder copy from a later non-elevated run used to both fire.
- **Fixed: `./setup.sh` refused to start the installed release while an
  imported update was waiting** — after an acquisition that stopped, the
  update flow had already stopped the API, so the install stayed down. It
  runs the installed release and names `./update.sh apply`.
- **`boot` starts the sandbox runner before the API**, so the API's start-up
  self-check finds it; the Systems page no longer shows a stale failure after
  every boot. `./update.sh apply` with nothing to apply says only what it
  checked.
- Known and left open: after `./update.sh rollback` the release rolled back
  from is still imported, so the next run reports it as waiting and
  `./update.sh apply` would install it again (import a fixed release
  instead), and the rollback's last line still says "update applied"; the
  suite takes about 44 minutes on a Windows laptop and, after an update,
  runs before `boot`.
- **A tag the mirror lacks is the operator's seam again** — USERACTION and
  exit 3, so the logon runner stops instead of retrying; a registry that is
  unreachable, a pin that does not exist, a public tag whose digest differs
  from the lock, or a failed build stay FAIL.
- The llm pause no longer tells the operator to edit `compose.yaml` for a
  proxy (a deployment carries no local patches); it says plainly that this
  release cannot reach an upstream that is only reachable through a proxy,
  and a guard refuses any message that sends the reader to a tracked file.
  `configure`'s last line and check's registries line no longer name a phase
  to run. The checklist now says that `.env` declares ONE upstream (an
  embedder on another host goes through the LiteLLM UI), that a keyless
  upstream still needs a placeholder key (`none`), and how a headless
  `./update.sh <zip>` proceeds. The self-check's by-hand output is UTF-8, and
  a spine connect that times out says so and whether the port accepted.
## 2026-10-02 — v2.58.1: a ServiceLB port is linked in plain http, never through `tailscale serve`

Found by v2.56.0's `links` self-check on its first run against the k3s
reference deployment: two Systems-page links had been dead since they were
derived.

- **The k3s installer derives the VictoriaLogs and crawler links as plain
  `http://<tailnet name>:<port>`, like LiteLLM's.** Both are
  `type: LoadBalancer` Services (they float, and ServiceLB is what keeps
  their endpoints loopback on the anchor node), so ServiceLB binds 9428 and
  8091 on every interface. `derive_systems_links` had them in the
  tailscale-serve-fronted table instead, and its hint told the operator to
  add `tailscale serve --https=8091` — an entry that can never answer:
  ServiceLB's hostPort DNAT takes the connection ahead of tailscaled and
  replies to the TLS handshake in plain http (`SSL wrong version number`),
  from every tailnet client. It is the Traefik-on-443 collision on another
  port. Serve now fronts only what is loopback-only on the host (n8n, the
  sandbox runner, pgweb, the Neo4j relay).
- **A guard test reads the manifests.** `tests/test_systems_links_derived.py`
  collects every port a `type: LoadBalancer` Service under `deploy/k3s/`
  declares and fails if a serve-fronted link row uses one, or if a
  plain-http row names a port no such Service declares — so the next floated
  service cannot repeat this.
- **An existing install is not rewritten** (a set link is the operator's).
  If `CC_VLOGS_UI_URL` or `CC_CRAWLER_DOCS_URL` is `https://…`, the `links`
  self-check row fails and names it: change the scheme to `http://` (or
  blank it and re-run `./deploy/k3s/setup.sh app`), and remove the two
  serve entries (`tailscale serve --https=8091 off`, `--https=9428 off`).
  `deploy/k3s/README.md` §6 and the k3s rules file carry the rule.

## 2026-10-02 — v2.58.0: one definition of the install, and every document follows it

P4 of `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`
(D8, the remaining `human` rows of D1, D11's driver split). No change to what
a completed install does; this release is about the process having one
definition. **The work site still holds at its current release until P5 —
the acceptance run on a rebuilt Windows laptop — tags.**

- **`deploy/single/CHECKLIST.md` is THE install procedure, and it is
  generated.** `scripts/render_checklist.py` renders it from `steps.tsv`:
  what the host must have before you start (including `./update.sh init` for
  a zip download, and accepting the workspace-trust dialog when a Claude Code
  session conducts the install), every step in order, the rows that are the
  operator's in bold with WHERE to act, what a stop means and the one
  recovery, what happens after a reboot, and how an update goes. A test fails
  when the committed file differs from a fresh render.
- **The documents link to it instead of restating it.** `README.md`,
  `deploy/single/README.md`, `deploy/AIRGAP.md` and `docs/ARCHITECTURE.md`
  no longer carry a phase list of their own; the pin that used to REQUIRE
  four copies of the list now requires there be none. Stale statements the
  copies had accumulated went with them (that `fetch` ends in exit 3, that
  the operator starts the sandbox runner by hand, that `stop` stops two
  processes).
- **The `/setup` skill is three verbs.** On the single-node profile an agent
  may change `.env` and run `./setup.sh`, `./setup.sh status` and
  `./setup.sh report`; everything else is a finding. The skill no longer
  hand-conducts phases, and it leaves `configure`, `update.sh` and `stop` to
  the operator.
- **No message names a phase to run.** Some twenty FAIL and USERACTION lines
  still said `run: ./setup.sh app` or `./setup.sh diagnose`. They say
  `./setup.sh` (and where it will resume) and `report`; a guard test keeps it
  that way.
- **The driver is one file per phase.** `setup.sh` (5,900 lines) is now an
  orchestrator plus `deploy/single/phases/<phase>.sh` for each of the ten
  manifest phases — a move with no behaviour change, verified line for line.
  The tests that read the installer's source do so through one helper, and
  each was proven against a planted violation after the move.
- **Two more steps that are the operator's are on the list.** `check/ca-bundle`:
  when `CC_CA_BUNDLE` is set, the file must be on disk — `check` stops there
  (exit 3, naming the path) instead of failing every later section against a
  missing trust file. `stack/n8n-credential`: with `CC_ENABLE_N8N=1`, the
  credentials the façade workflows bind by name must exist in the n8n UI
  before the run goes on.
- **Fixed: a fresh install with n8n enabled had no façade workflows** until
  its first update — only `update.sh` applied them. `stack/n8n-workflows`
  applies them after the credential gate, and the updater's separate step is
  gone (the post-merge order is schema → fetch → llm → stack → app → verify).
- **Fixed: `./setup.sh` could not repair a venv that had `central_command`
  but no `uvicorn`** — the `app` phase read as done and `boot` then failed.
- `./setup.sh report` states its bound: the log section is the whole last
  run, capped at that run, and says which line it starts at.

## 2026-10-02 — v2.57.0: everything the install starts it supervises, and an update acquires before it merges

P3 of `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`
(D6, D7, the rest of D5), plus four defects the build exposed in what an
update actually deploys. **The work site still holds at its current release
until P5 tags.**

- **`boot` starts three host processes and `stop` stops three.** The API, the
  cockpit server and — new — the sandbox runner, which the operator used to
  start by hand and nothing restarted. Each has a pid file and a log in the
  state dir. `stop` proves each PORT has no listener rather than trusting a
  pid, and FAILS when it cannot read `.env` instead of reporting green.
  Root cause of the two earlier "stop left uvicorn listening" findings, fixed
  here: the detached start recorded a wrapper shell's pid, not the server's.
- **Linux: `systemd --user` units.** `boot` renders
  `cc-<install-id>-{api,sandbox,cockpit}.service` into `<state>/systemd/`,
  enables them and starts the processes through them, so they come back
  after a reboot or a crash; with no user manager it falls back to a detached
  start and says nothing will restart them. `loginctl enable-linger` being off
  is now a FAIL naming the command (a new `check/linger` row). Proven by
  stub-driven execution tests and `systemd-analyze` on the rendered units —
  not yet by a real Linux install.
- **Windows: the logon entry runs `./setup.sh`, not `boot`.** A reboot and an
  install that never finished are one code path now. The wrapper passes
  `--accept-warnings` (a headless WARN-only check otherwise stops) and
  retries a failed attempt up to ten times a minute apart, because at logon
  the podman machine may not be up yet; every attempt is in
  `<state>/boot-at-logon.log`.
- **The sandbox runner's token is generated.** `make-secrets.sh` writes
  `CC_SANDBOX_RUNNER_TOKEN` with the other credentials; the shipped posture
  until now was an unauthenticated runner.
- **The bundled skills are imported.** A new step, `boot/skills-imported`:
  each `skills/<id>/` folder is imported when the library does not already
  hold that id. Create-only — a skill that exists is never overwritten, a
  retired one never resurrected. The row re-runs when the folders change
  (`@skills`, a tree input: the manifest's `reads` can now name a directory).
- **`update.sh apply` acquires before it merges.** The new release is checked
  out sparsely into the state dir and its own `setup.sh acquire` runs from
  there — its fetch phase, and a probe that the running catalog answers the
  aliases it requires — before the backup, the checkpoint or the merge. A
  mirror missing one tag now stops the update with the tree, the branch,
  `.env`, the ledger, the database and the containers untouched. After the
  merge the order is schema → fetch → llm → stack → app → n8n workflows →
  verify, and a pause in any of them stops the update there instead of being
  reported past.
- **An install older than the ledger can be updated.** Its ledger is empty,
  so the update stops after the merge with one instruction: run `./setup.sh`
  once, which adopts the running deployment phase by phase. The cockpit's
  runner treats that as "needs the operator", not a failure.
- **Fixed: the cockpit updater "rolled back" a stop that happened before the
  merge** — to an EARLIER update's tag, i.e. a downgrade. It rolls back only
  when the tree actually moved. A post-merge phase that merely WARNed (node
  older than 22) no longer rolls the update back either.
- **Fixed: an update did not deploy what it acquired.** Three parts. Local
  image builds were skipped whenever the tag existed, and the tags are fixed,
  so a changed Dockerfile never rebuilt: images now carry a `cc.build-inputs`
  label and rebuild when it differs. The updater never ran `stack`, and
  podman-compose leaves a container alone when only the image behind its tag
  changed: `stack` is in the post-merge order and it (and `llm`) recreate a
  service whose container is not running the image its ref resolves to — a
  stateful service only while its data is on a named volume. And the staged
  acquisition builds under an aside tag, so it cannot hand the running
  deployment a new image before the merge.
- **Fixed: an image whose registry failed once, or whose component was
  switched off and back on, became a permanent "operator pin"** at its old
  tag. The resolver keeps the manifest row of an image it did not resolve.
- **The suite runs once per release, by the ledger.** `test` no longer skips
  itself when the API is up. A failed `npm ci` now fails the cockpit step
  (its exit status was hidden behind the build's); the podman machine's
  stderr is kept in the log.

Known and left open: after an update, the next `./setup.sh` (the logon run
included) re-runs `machine` and the test suite before `boot`, because the
update records only the phases it ran. Not yet run on a real host: the Linux
units, the Windows logon loop, and the `podman` calls behind the image
catch-up (checked read-only against podman 4.9) — P5's laptop run is where
they are measured.

## 2026-10-02 — v2.56.0: the install proves itself as the app, and the ledger learns its precedents

P2 of `docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md`
(D4, and five of D11's seven adoptions). v2.55.0 gave the install a memory;
this release gives it a check that acts as the application, and closes a hole
in that memory found while building it. **The work site still holds at its
current release until P5 tags.**

- **A self-check that is the application.** `central_command/selfcheck.py`,
  one implementation run two ways: `python -m central_command.selfcheck` from
  the install's venv, and `GET /api/selfcheck` inside the running API. Eleven
  checks, each with the setting the app actually uses and the credential it
  actually holds — `spine`, `proxy-as-app` (the agents' own key against
  `/v1/models`), `completion-as-app` (one request through
  `runtime.models.resolve_model`, the seam a real run takes),
  `embedding-as-app` (the graph writer's own request, dimension checked
  against `CC_EMBED_DIM`), `graph`, `sandbox`, `crawler`, `mail`,
  `integrations`, `cockpit`, `links`. Every FAIL names the `.env` key or the
  command; no message carries a value. `verify.sh` stays: it proves the
  deployment under the admin key, which is a different question.
- **`boot` requires it.** A new manifest row, `verify/selfcheck`, runs the
  module after `verify.sh` (with `--pre-boot`: the cockpit and the sandbox
  runner are not started yet) and `boot/boot-api` and `demo/demo-feed`
  require it — an `.env` with an empty `CC_LLM_API_KEY` can no longer reach
  `boot`, which is the 2026-10-01 work-site state. `./setup.sh status` runs
  the whole table; `./setup.sh report` carries its lines.
- **Readiness, never liveness — and cached.** The self-check gates use and
  restarts nothing; the module's docstring quotes the Kubernetes
  documentation on why the two must not be conflated. Two of its checks
  spend one model request each, so the API serves the LAST result: a run
  happens once at start (`CC_SELFCHECK_ON_START`, default on; never under
  the test suite or in demo mode) and when asked (`POST /api/selfcheck/run`).
  The Systems page shows each check beside the system it belongs to, the
  time of the last run in local time, and a "Run self-check" button; opening
  the page spends nothing. `CC_SELFCHECK_COMPLETION_TIMEOUT` (default 300 s)
  is how long the completion check waits on a busy single-slot backend.
- **Fixed: a step that FAILED could be recorded `done`.** v2.55.0's ledger
  trusted a row's probe over the phase's own verdict, so a `verify-live` that
  failed with the stack still up was written `done` and the next
  `./setup.sh` skipped the verify phase. A step that printed FAIL is now
  `failed`, and one that printed USERACTION is `gate`, whatever its probe
  reads.
- **`started`.** Every row of a phase is written `started` before the phase
  runs (dpkg's half-configured), so a run that is killed leaves "started, not
  finished" rather than rows that look untried; the refusal and the plan say
  the earlier run was interrupted.
- **One run at a time.** `<state>/run.lock/`, taken by every command that
  writes the ledger or changes the host and by `update.sh`. A second run
  while one is live is `FAIL run-lock:` naming the pid, the command and when
  it started. A lock whose holder is gone is reclaimed by the next
  `./setup.sh` with a `WARN run-lock:` naming the dead run — there is no
  separate unlock command, because the recovery is one command.
- **A plan before every run.** `PLAN <phase>: WILL RUN | WILL SKIP — <why>`
  for each phase before anything executes: never run, failed (with the
  recorded reason), interrupted, waiting on the operator, version changed,
  inputs changed (naming the keys the row reads), or the effect is absent.
  The plan and the run share one decision function.
- **The report redacts as it collects.** `deploy/single/redact.tsv` declares
  what a secret is (key-name globs whose values are replaced with
  `[REDACTED:<KEY>]`, and credential shapes — URL userinfo, `Bearer` tokens,
  `sk-` keys); every section passes through it. A credential echoed into a
  log no longer costs the whole report. The final scan stays and still
  refuses a report a value survived into.
- **The spine key is scoped from the one alias list.** The mint used a
  hard-coded `cc-default`/`cc-tts`/`cc-stt`; it now uses
  `cc_required_aliases`. A key that is already set is never re-minted or
  narrowed: a scope missing a required alias gains exactly the missing ones.
  (Measured while doing this: the graph writer embeds with the admin key, so
  the narrow scope was drift, not the cause of an embedding failure — the
  design record's guess is corrected.)
- `tests/test_install_tree_hook.py` no longer fails when run from a session
  that exports `CC_DEV_SESSION=1`, which the hook's own rule tells every
  development session to do.

Not yet proven on a real host: the `/key/update` call that widens an
existing key (exercised against a stub only; the vendored LiteLLM docs do
not show `models` on that endpoint), and everything Windows — P5's laptop
run is where both are measured.

## 2026-10-01 — v2.55.0: the install remembers what it did, and the tree stays pristine

On 2026-10-01 the operator asked why every deployment "comes off the rails,
some step was missed, something wasn't done in order" and why it is not
deterministic. The investigation read the installer in full and catalogued
49 journal incidents, 68 testbed-ledger findings and 52 install-related
releases since 2026-08-31: platform differences (22), a phase that passed
green without having done its job (11), `.env` drift (9), a missing
checklist or doc (5), and steps run out of order or skipped and never
re-run (7). The measured case: the 2026-10-01 work site's own `.env` carried
an empty `CC_LLM_API_KEY` and eight blank Systems-page links behind a green
`verify` — traced to the `app` phase aborting at its mint-key step with
nothing anywhere recording that the phase had not finished. Full counts and
the class table are in the design record this release starts,
`docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md` — this
is its first phase, P1 (manifest, ledger, one command, pristine tree); P2–P5
(the self-check, supervision and skills, one definition, the laptop
acceptance run) follow as their own releases. **Until P5 tags, the work
site should hold at this release rather than chase each phase in.**

- **The process is one data file.** `deploy/single/steps.tsv` declares every
  step of the install once, in run order — phase, step, kind
  (`run`/`gate`/`human`), `requires`, the `.env` keys it `reads` and
  `writes`, its `probe`, a doc sentence. A phase's function still runs as it
  does today, but the phase is DONE only when every one of its rows' probes
  passes afterward — a mid-function `return` that used to abandon later
  steps silently is now a FAIL naming the row. A new `.env` writer is a row
  in `writes` or `tests/test_single_steps_schema.py` fails the suite.
- **`<state>/ledger.tsv` is the record of what completed.** One row per
  step — status, version, timestamp, a fingerprint over the `reads` keys'
  values, and the last FAIL/USERACTION reason — rewritten atomically after
  every step. An `.env` edit re-runs exactly the steps whose inputs changed;
  a release bump re-runs every step; a failed step leaves everything
  downstream of it `pending`.
- **One command.** `./setup.sh` with no argument runs the dry `check`, then
  resumes the nine ledgered phases from wherever they stopped, and prints
  the ledger table at the end. `./setup.sh status` prints the ledger and
  changes nothing. `./setup.sh <phase>` is now a DEVELOPER form only — it
  REFUSES (exit 1) when that phase's prerequisites are not recorded done,
  with no operator override; the developer bypass is
  `CC_SETUP_UNLEDGERED=1`, itself refused when `.env` carries
  `CC_EXECUTOR_MODE=live`. `tests/test_single_driver_ledger.py` runs the real
  `./setup.sh` in a temporary copy of the tree and proves both the resume
  and the refusal.
- **One exit-code rule.** `cc_exit_code` in `deploy/env-lib.sh` ranks
  `FAIL` over `USERACTION` over `WARN` everywhere a phase, `update.sh`, and
  the `machine` subcommand report an outcome — a FAIL can no longer be
  reported as "stopped for your action." `phase_fetch` now returns 1 on a
  FAIL instead of always falling through to a USERACTION ahead of it.
- **A deployment carries no local patches.** A `check` row,
  `tree-pristine`, in the host section — repeated at the top of every
  mutating phase and of `update.sh apply`: the tracked tree is clean and
  `HEAD` is an ancestor of `upstream` when that ref exists. A difference is
  a FAIL naming the files; no git is a USERACTION naming `./update.sh
  init` — so on a tree unpacked from a zip, the first `./setup.sh` stops
  once at the check gate until that command has recorded the release
  baseline; one extra step, named by the line. `update.sh apply` is fast-forward only now — the three-way merge
  of local commits, and the advice to commit local file tweaks to `local`,
  are retired.
- **The agent is held to `.env` by a hook, not a sentence.** `.claude/settings.json`
  ships `PreToolUse` hooks (`Edit`/`Write`/`NotebookEdit` and `Bash`)
  running `.claude/hooks/guard-install-tree.sh`: active only on a
  deployment tree (one whose state dir already holds `ledger.tsv`), it
  denies an edit to a tracked file and a shell command that writes into the
  tree, naming this record and `./setup.sh report` in its own denial text.
  A session that must edit the tree sets `CC_DEV_SESSION=1` and the hook
  stands aside for it — on a development machine, set it in
  `~/.claude/settings.json`'s `env` once, because a dev checkout that has
  ever run `./setup.sh` holds a ledger too. `tests/test_install_tree_hook.py` is the
  allow/deny table.
- **`./setup.sh report` is how a defect travels.** One file,
  `<state>/report-<stamp>.txt` — the ledger, every failed row's `reason`
  and its `reads` keys' NAMES, the whole last run's log, `.env` key NAMES
  only (never values), tool versions, the image manifest — built to paste into a
  development session. `diagnose` is now an alias of it, and
  `setup-diagnostics.txt` is no longer written.
  `tests/test_single_report_redacts.py` feeds it an `.env` of marker
  secrets and greps the output for them.

## 2026-09-29 — v2.54.0: Jira writes that say what they do — on Cloud and Data Center

Three Jira faults found on the reference deployment in one morning, and three
capability gaps the jira-expert had declared. Every change below is coded and
tested for BOTH Jira flavors (`CC_JIRA_API_FLAVOR=cloud` and `server`).

- **`jira.update_attributes` is a partial edit.** A proposal to move two
  issues' due date and set their labels was approved and died on a bare
  `KeyError: 'priority'` — AFTER its three `create_issue` actions had run.
  `priority` was required and all three attributes were always sent, so the
  agent's redraft had to GUESS a priority (it happened to match). Now only the
  attributes a proposal names are sent; at least one is required; `due_date:
  null` and `labels: []` clear.
- **`jira.link_issues` built every link backwards.** The create call names its
  sides the opposite way round from the read — Data Center's REST reference:
  the link runs "from the first issue [`inwardIssue`] … using the outward
  description" — and the client sent `from_key` as `outwardIssue`, so
  "TASKS-85 blocks TASKS-88" was stored as "TASKS-88 blocks TASKS-85". The
  unit test pinned the request body, so it pinned the bug. Fixed, and the
  Executor now READS THE LINK BACK: if Jira ever stores it inverted, the new
  link is removed and the action fails rather than reporting a wrong
  dependency as done. **Links created before this release are inverted** —
  correct them with the new `jira.delete_link` plus `jira.link_issues`.
- **Argument specs for every handler that subscripts one.** No Jira,
  Confluence, calendar, mcp, charter or task capability had an `ARG_SPECS`
  entry — 35 handlers could crash mid-proposal on a missing key. All have one
  now, and `tests/test_proposal_args.py` walks the Executor so a new
  subscripted key without a spec fails the suite. `ArgSpec.any_present` is the
  new "must be named, may be empty" rule partial edits need.
- **`jira.delete_issue`** (gap: the operator asked for obsolete issues to be
  deleted and the agent could only close them). Irreversible on both products,
  so it is its own pack, `jira-delete-propose`, held by jira-expert alone
  (seeded on fresh databases). A `reason` is required; the Executor reads the
  issue first and records a snapshot in the result, because nothing can read it
  afterwards; an issue with subtasks is refused — each subtask is deleted by
  its own named action.
- **`jira.delete_link`** — addressed by `from_key`/`to_key`/`link_type` exactly
  as the issue read shows it, never by id; only a link stored in that direction
  matches.
- **`jira.assign_issue`, an `assignee` on `jira.create_issue`, and the
  `jira_find_users` read.** Cloud identifies users only by `accountId` and
  searches with `query`; Data Center only by username (`name`) and searches
  with `username`. `jira_find_users` returns whichever this deployment uses as
  `user_id`, and the writes send it in the matching shape; `-1` (project
  default) is refused, `null` unassigns.
- **`scripts/atlassian_probe.py`** now checks what these writes depend on per
  instance: the Blocks/Relates/Duplicate link types exist, the token's account
  holds link/assign/delete permissions, and the assignable-user search answers
  in the flavor's shape — run it on a Data Center instance before relying on
  them.

**Upgrading:** grant `jira-delete-propose` to jira-expert AFTER this release is
running (a grant naming a pack the process does not know fails the agent's next
run); a fresh database seeds it.

## 2026-09-27 — v2.53.1: `/health` reports the installed version

`GET /health` answered `"version": "0.1.0"` on a v2.53.0 install. The package's
`__version__` was a literal in `central_command/__init__.py` that no release had
touched since the first commit, and it fed three surfaces: `/health`, the
OpenAPI document's version, and the cockpit gateway's `server.version`. Now
`__version__` is read from the `VERSION` file at import — the same line the
updater reads for "current" — so a version check against any of those means
what the updater means. `tests/test_version_file.py` pins the package and the
health route to the file. (`pyproject.toml`'s `version` is still the static
`0.1.0` packaging metadata; nothing reads it as the product version.)

## 2026-09-27 — v2.53.0: Jira and Confluence are asked for and probed at setup, not discovered in the tour

Found mid-tour on the reference deployment, the day after its clean-slate
rebuild: the EA was asking the operator about "their Jira" while the deployment
had none configured — and the Confluence token in the old `.env` had never been
exercised by anything. Nothing in either installer, and nothing in onboarding,
had ever ASKED for `CC_JIRA_BASE_URL`/`CC_JIRA_EMAIL`/`CC_JIRA_API_TOKEN` or the
`CC_CONFLUENCE_*` set, and nothing had ever tested them; they were lines in
`.env.example` and a hand-run probe. So a whole capability surface — the
jira-expert, the confluence-expert, every `jira` and `confluence` grant — could
be dead on arrival and the only report was an agent failing at execution with
"Jira is not configured".

- **The credentials are QUESTIONS now** (`deploy/single/questions.tsv`):
  `CC_JIRA_BASE_URL` in the `features` group, with `CC_JIRA_EMAIL`,
  `CC_JIRA_API_TOKEN` (secret), `CC_CONFLUENCE_BASE_URL` and — under that —
  `CC_CONFLUENCE_EMAIL` and `CC_CONFLUENCE_API_TOKEN` (secret) asked only when
  the URL above them is answered, plus `CC_JIRA_API_FLAVOR` and
  `CC_CONFLUENCE_API_FLAVOR` under `advanced` (default `cloud`, validated by the
  new `v_atlassian_flavor` — the flavor selects the REST PATHS, so anything else
  404s every read rather than degrading). **Blank stays a valid answer** and the
  prompts say what it costs; a blank `CC_CONFLUENCE_BASE_URL` means NO
  Confluence, never "the same site as Jira", because that is what
  `confluence.configured()` actually does. The Confluence token's prompt names
  the footgun the stale token came from: an Atlassian **Cloud** API token is
  ACCOUNT-scoped, not per-product, so the Jira token serves Confluence on the
  same account.
- **`./setup.sh check` gained a ninth section, `integrations`** — the answers'
  shape, then `scripts/atlassian_probe.py --quiet` from this host, its FAIL lines
  reprinted verbatim (the probe scrubs every token and email address itself) and
  its output kept in the state dir. A blank `CC_JIRA_BASE_URL` is a PASS stating
  the consequence, never a USERACTION: no Jira is a deployment's choice, and the
  full run's gate would refuse to continue past it. Before the `app` phase has
  built `.venv` there is no interpreter that can import `httpx`, so the live
  probe is a WARN deferring to the verify phase rather than a failure.
- **Both profiles' `verify.sh` probe the same credentials** (`deploy/single`,
  `deploy/k3s`) — one check, "jira/confluence reachable with the configured
  credentials", skipped with its reason when the base URL is blank. On k3s it is
  the only off-box dependency the script asserts, and it runs against the app's
  `.env` from the repo root with the checkout's own `.venv`.
- **`deploy/k3s/setup.sh validate` reports the answers' shape** before anything
  is deployed: a blank base URL is a PASS stating the consequence (no Jira is
  a valid answer, and validate is the first phase of the `all` chain — an exit 3
  there would make a deliberately Jira-less install impossible to finish in one
  command), an incomplete credential set is a FAIL, and a complete one passes
  with "probed in the verify phase". The phase still mutates nothing.
- **The probe stopped failing on an empty page.** `scripts/atlassian_probe.py`
  tested the storage body for TRUTHINESS, so a page whose body is legitimately
  empty (`body.storage.value == ""`, HTTP 200) printed "NO body.storage in the
  response" and failed the run — measured against the reference deployment's own
  empty test page. The question is presence, so it is `is not None`, with "empty
  body" in the note. It also gained `--quiet` (FAIL lines and the counts line
  only, same exit code) and `--jira-only`/`--confluence-only`.
- **The tour's step 1b states the live answer** instead of assuming one
  (`central_command/runtime/tour.py`): with Jira configured it names the Jira
  host and whether Confluence is configured, and with no Jira it tells the EA to
  say so plainly and NOT to propose the jira-expert's or confluence-expert's
  introductions until the keys are filled and the API restarted — an introduction
  that fails at execution is worse than one deferred.

## 2026-09-27 — v2.52.0: the Systems page's links are derived, not typed

Found the morning after the reference deployment's clean-slate rebuild: the
Systems page listed every service as up and offered no "Open →" link for any
of them. The eight link settings (`CC_LLM_PROXY_UI_URL`, `CC_N8N_UI_URL`,
`CC_VLOGS_UI_URL`, `CC_NEO4J_BROWSER_URL`, `CC_SANDBOX_DOCS_URL`,
`CC_CRAWLER_DOCS_URL`, `CC_DB_UI_URL`, `CC_LLAMA_SWAP_UI_URL`) are
display-only, so no installer phase had ever filled them; a `.env` recreated
from `.env.example` simply carried eight blanks, and nothing warned.

- **Both drivers now derive them in the `app` phase** (`deploy/k3s/setup.sh`,
  `deploy/single/setup.sh`), through `set_kv_if_unset` like every other
  composed value — a URL the operator typed (a reverse proxy, another
  tailnet name) survives every re-run.
  - **k3s:** the browser host is the node's tailnet DNS name (`tailscale
    status --self`), and each port is whatever `tailscale serve status`
    already maps onto the service's loopback port (n8n 5678, VictoriaLogs
    9428, sandbox 8090, crawler 8091, pgweb 8092, Neo4j Browser 7474 with a
    `?dbms=bolt+s://…` when the 7687 TCP forward is served too). LiteLLM
    needs no serve entry (ServiceLB binds :4000 on every interface). A
    service with no serve entry is a WARN naming the exact `tailscale serve`
    command, and a re-run of `app` fills it. On the reference node the
    derivation reproduces the pre-rebuild values byte for byte.
  - **single (Linux and Windows):** the cockpit is browsed on the same
    machine, so the link IS the loopback port this profile already answers
    (`CC_LITELLM_PORT`, `CC_NEO4J_HTTP_PORT`/`_BOLT_PORT`, `CC_N8N_PORT`,
    `CC_CRAWLER_PORT`, `CC_SANDBOX_RUNNER_URL`). Services switched off by
    their `CC_ENABLE_*` flag get no link — an absent link means "not
    installed", not "misconfigured". VictoriaLogs, pgweb and llama-swap are
    not part of this profile and stay blank.
  - `CC_LLAMA_SWAP_UI_URL` is the one hand-typed value on every profile:
    llama-swap runs on a compute host neither installer can see. The k3s
    driver says so in a PASS line with the shape to type.
- **Guard:** `tests/test_systems_links_derived.py` reads the link settings
  out of `api/systems.py` itself and fails if either driver stops deriving
  one, if `.env.example` lacks its line, or if any link is written with a
  bare `set_kv`.
- `.env.example`, `deploy/k3s/README.md` and `deploy/single/README.md` say
  where the values come from.

## 2026-09-26 — v2.51.1: a minted key is a key, and a slow image pull is not a failed sandbox

Found by the first phases of the reference deployment's clean-slate rebuild
(LiteLLM and n8n databases kept, everything else fresh — README §8 item 4's
documented case).

- **`mint-keys.sh` wrote an empty `CC_LLM_API_KEY` and setup called the step
  green.** The fresh `.env` had an empty slot; LiteLLM refused `/key/generate`
  because the `cc-spine` alias already existed in the kept database; the
  script's `exit 1` ran inside a command substitution, so it killed only the
  subshell and `set_var` wrote the empty result. The API could not start. Now
  the key is captured before anything is written, a value that is not
  `sk-…` is fatal, and an alias that exists on the proxy while no file holds
  its key is treated as what it is — a key nothing can use — revoked by alias
  (`/key/delete {"key_aliases": […]}`) and minted again. A held key is still
  "kept", untouched.
- **The gVisor end-to-end proof waited 120 s** and, on a namespace that had
  just been recreated, the busybox pull alone took longer: the proof pod
  Succeeded with the gVisor banner a few seconds after the check had failed
  the `stack` phase. 300 s now, and a timeout prints the pod's phase and
  events.

`tests/test_mint_keys_script.py` pins both.

## 2026-09-26 — v2.51.0: a fresh database carries the whole first run

Re-deploying the reference deployment as a stranger would (2026-09-26) found
that a fresh install stalls before onboarding starts. Three seeds and one
generation step close that; all four are idempotent on an existing database.

- **The team tour is seeded.** The onboarding design (2026-08-23) said
  "setup's last act creates a DISABLED schedule and fires it once through the
  run-now button", and no installer ever created it — the reference
  deployment's row was made by hand on 2026-08-29. A fresh install therefore
  had no tour and no EA (the tour's first run is what hires the EA).
  `schema.sql` now seeds `team-tour` like every founding schedule: disabled,
  `at` a date in the past, one-shot through **Crons → Run now**. The k3s
  runbook's §9 and the app phase's closing note describe the two-step
  onboarding: the cockpit's name prompt, then the tour.
- **The façade tokens are generated.** `CC_EMAIL_FACADE_TOKEN` and
  `CC_CALENDAR_FACADE_TOKEN` were blank in a fresh `.env` and nothing filled
  them, so `apply-workflows.sh` died on the first. The k3s `app` phase now
  generates both (hex, inside the render alphabet; never over an existing
  value) and then runs `apply-workflows.sh --k3s` itself — a missing Gmail or
  Google Calendar credential is the script's own USERACTION line, not a
  reason to skip the import (WARN, never FAIL). The single-node
  `make-secrets.sh` generates the same two.
- **inbox-triage's working set is seeded.** Six packs the reference
  deployment had granted by hand and its charter assumes — `web-read`,
  `web-search`, `calendar-read`, `catalog-read`, `catalog-propose`,
  `confluence-read` — join the schema seeds and `DEFAULT_PACKS` together
  (`test_packs` pins the two to each other). A fresh database gave the agent
  a narrower tool surface than the one its charter was written against.

`tests/test_onboarding_seeds.py` reads the schema and the k3s driver and pins
all three.

## 2026-09-26 — v2.50.0: Jira is a native client, with no webhook to fall back to

The n8n Jira façade (`cc-jira-facade` → `lib-jira`) predates the native
client (D23, 2026-07): every Jira function in `integrations/jira.py` was
wrapped in `_or_facade`, which routed the call to the webhook whenever the
native credentials were absent. No deployment had used that path since the
cutover; its n8n half hard-coded one Cloud site (so it could never ship in
this repo); and its one live effect in two months was the 2026-09-23
incident, where a PAT-configured Data Center install — no email, so
`configured()` was false — was silently sent to a webhook that did not exist.

Removed. An unconfigured client now raises `JiraError("Jira is not
configured — set CC_JIRA_BASE_URL and CC_JIRA_API_TOKEN …")` before any
request, from the same seam (`_requires_native`). Gone with it:
`integrations/n8n_facade.py`, the `CC_N8N_JIRA_URL` / `CC_JIRA_FACADE_TOKEN`
settings (a stale line in an existing `.env` is ignored), the live-facade
test module, and the `.env.example` lines that called the fallback "still
live". The n8n liveness probe now reads the email façade's host — the same
n8n, named for the thing that still rides it. Operators who kept the two
workflows on their canvas can delete them; nothing calls them.

## 2026-09-26 — v2.49.0: what a clean re-deploy could not rebuild from the repo

The reference deployment was torn down and re-deployed fresh at v2.48.0 on
2026-09-26 — namespaces deleted, `deploy/k3s/setup.sh` end to end, LiteLLM
and n8n restored from dumps, the graph and ledger deliberately scrapped. Four
things the repo did not carry came out of that run.

- **The speech aliases were documented on the wrong port.** `setup.sh`'s
  catalog pause, the declaration's comment and `90-speech.yaml`'s own header
  all told the operator to enter `http://cc-speech:8000/v1` — the CONTAINER
  port. The Service maps **8093** to it, LiteLLM cannot reach `cc-speech:8000`,
  and the TTS probe timed out for 300 s twice (the first time it read like
  the first-boot model download racing the probe). All three now say 8093,
  and `tests/test_speech_service_port.py` checks every `cc-speech:<port>`
  mention against the manifest's Service port.
- **`extra_params:` in the model declaration** (`register-models.py`). Some
  litellm_params are neither provider identity nor policy but the alias does
  not work without them; the one that made this exist is `graphiti-llm`'s
  `chat_template_kwargs: {enable_thinking: false}` (thinking off for a
  hybrid-thinking local model on every structured extraction call). It had
  been hand-set on the row since 2026-09-20, was lost on every re-creation,
  and a partial `/model/update` dropped it again during the rebuild. Declared,
  it is written into the skeleton at CREATE and a filled row that lacks it is
  reported as DRIFT with the value to enter (an existing row is still never
  overwritten). `deploy/pi/litellm/model-preferences.yaml` declares it for
  `graphiti-llm`, with the note that a cloud model behind that alias rejects
  the field and must delete the block.
- **The calendar façade is now in the repo.** `cc-calendar-facade` and
  `lib-google-calendar` (the EA's `list` and the Executor's
  `create_event` / `update_event` / `delete_event`) had lived only on the
  live canvas since 2026-08-07; a rebuild from the repo would have had no
  calendar path. Shipped under `deploy/n8n/workflows/` in the email pair's
  idiom — stable ids, `__CC_CALENDAR_FACADE_TOKEN__` placeholder, the
  `Google Calendar account` credential resolved by name — and OPTIONAL:
  `apply-workflows.sh` renders and imports them only when
  `CC_CALENDAR_FACADE_TOKEN` is set, so an Exchange-calendar deployment ships
  no dead webhook. The credential report now names any unresolved credential,
  not just Gmail's. Tests pin the modes (validated == routed == the four),
  the three gated writes, and that no shipped file binds a credential by id.
- **`policy.py --apply` refuses a row that is not the local fleet.** Policy
  is keyed by alias NAME, and on 2026-09-17 autodiscovery registered Kilo.ai
  models under the names of two retired local aliases; for four days every
  updater run wrote the local declaration (cost 0, 6000 s timeouts) onto the
  paid rows. `row_is_ours` now refuses a credential-backed row, a row with no
  `api_base`, and — when `CC_LLM_UPSTREAM_BASE_URL` is declared — a row
  dialing another host; the run continues for the other aliases and exits
  non-zero naming the refused ones.

Also: `verify.sh` §D exempts `CC_DB_UI_URL`, `CC_SANDBOX_DOCS_URL` and
`CC_CRAWLER_DOCS_URL` (v2.18.3 browser links in the same class as the
`*_UI_URL` exemptions — the one FAIL that had kept a healthy k3s stack off
zero-failure since); and an optional k3s server drop-in,
`deploy/k3s/host/20-disable-traefik.yaml`, for the deployment whose cockpit is
`tailscale serve`d on 443 — k3s's bundled Traefik takes hostPorts 80/443 on
every node through ServiceLB, ahead of tailscaled, and the cockpit URL answers
"404 page not found" under a `TRAEFIK DEFAULT CERT` (nothing here uses an
Ingress). Runbook §6 documents the symptom and the drop-in.
## 2026-09-26 — v2.48.1: a negative catalog price is an absence, not a price

Three LiteLLM deployments carried `input_cost_per_token: -1.0` and
`output_cost_per_token: -1.0`, and 42 capability-probe calls against them
booked -$5,036 of spend — visible as a negative user total and negative rows in
every daily spend table. The price came from the credential's catalog: a
gateway publishes `-1` for a router whose cost depends on the model it picks
(the `kilo-auto/*` routers), and `pricing_from_catalog()` copied any
parseable number verbatim. The v2.33.0 ceiling guard only looked upward, at
the per-million-typed-as-per-token mistake.

- `integrations/litellm.pricing_from_catalog()` drops a negative price and
  leaves that field undeclared — an unknown price is an absence LiteLLM's
  cost map may fill, never a sentinel to multiply by tokens. A zero is still
  kept (a free model's price is 0).
- The contract's cost-field check refuses a negative value on a hand-written
  `litellm.add_model` / `litellm.update_model` draft with the same message
  shape the ceiling uses, so the model gets the problem back in one retry.
- `tests/test_catalog_pricing.py` pins both layers.

Repairing the rows already booked is operator data work, not code: zero the
negative `LiteLLM_SpendLogs` and `LiteLLM_Daily{User,Team,Tag}Spend` rows and
recompute the user total from the logs. No schema change.

## 2026-09-25 — v2.48.0: a native Exchange mailbox, behind the seams that already exist

The second Central Command deployment lives on an air-gapped Windows network
whose mail is on-premises Microsoft Exchange: EWS SOAP at
`https://<host>/ews/exchange.asmx`, a PKI client certificate for the TLS
handshake and NTLM at the application layer, a server certificate signed by an
internal CA, and no Microsoft Graph and no OAuth to fall back on. Until this
release the only mail path was the n8n façade holding a Gmail OAuth credential
— `integrations/email_facade.py` was a Gmail-shaped client, `mail_search` and
`mail_read` spoke Gmail query syntax, and the feed's default `CC_FEED_QUERY` was
`in:inbox newer_than:1d`. There was no provider abstraction and no Exchange,
EWS, NTLM or IMAP code anywhere. The site's own working tooling established the
facts a client has to meet, and each was checked against Microsoft's
documentation and the library sources before any of this was written; the design
record is `docs/superpowers/specs/2026-09-25-exchange-native-client-design.md`.

- **A native client, cut over by configuration** (D1). `integrations/exchange.py`
  is new and `integrations/email_facade.py` / `integrations/calendar_facade.py`
  keep their signatures and every one of their callers: each function asks
  `exchange.configured()` — all of `CC_EXCHANGE_URL`, `CC_EXCHANGE_USERNAME`,
  `CC_EXCHANGE_PASSWORD` — and routes, else calls the n8n webhook exactly as
  before. Unset the three keys and the Gmail path is back; that is the whole
  rollback, and no code path is lost either way. `ExchangeError` is mapped to
  `EmailFacadeError` / `CalendarFacadeError` at the seam, so every existing
  `except` in the tree covers both providers, and the routing lives INSIDE each
  function so tests that patch `email_facade.list_refs` still patch the whole
  thing. This is the Jira rule applied a second time: n8n earns its place where
  it already solved a hard integration problem, and a plain credentialed API is
  better served by a native client that lives in git.
- **exchangelib, not hand-rolled SOAP** (D2). `exchangelib>=5.6,<6` joins the
  CORE dependencies in `pyproject.toml` — the feed and the Executor both reach
  it on a site whose only mailbox is Exchange. It already implements every
  mechanism the site's notes describe: NTLM, certificate auth, automatic
  `ErrorServerBusy` back-off honouring `BackOffMilliseconds` (the site's
  throttling arrives inside the SOAP body, never as HTTP 429), AQS query
  strings, indexed paging, `CalendarView`, and the Windows-to-IANA time-zone map
  this codebase lacks. It is synchronous, so every call runs in
  `asyncio.to_thread`, and one `Account` is built lazily per process under a
  lock and rebuilt when its settings change.
- **Three keys, and trust from the global knobs** (D3). `config.py` and
  `.env.example` gain `CC_EXCHANGE_URL`, `CC_EXCHANGE_USERNAME`,
  `CC_EXCHANGE_PASSWORD` and the optional `CC_EXCHANGE_EMAIL`, with four rows in
  `deploy/single/questions.tsv` (the password `secret=y`) and one row in
  `deploy/AIRGAP.md`'s source table. Nothing about TLS is configured there, on
  purpose: the site's notes proposed `CC_EXCHANGE_CERT_PATH` and
  `CC_EXCHANGE_VERIFY_TLS`, and the operator's recorded decision is ONE trust
  surface. The client reads `integrations/http.py:client_kwargs()` —
  `CC_CA_BUNDLE`, `CC_CLIENT_CERT`, `CC_CLIENT_KEY` — through an `HTTPAdapter`
  subclass installed as `BaseProtocol.HTTP_ADAPTER_CLS`, and honours
  `CC_TLS_INSECURE=1` with the same single WARN every other consumer prints.
- **The EWS ItemId is a handle, never the identity** (D4). An `ItemId` CHANGES
  when a message moves folder, so it cannot be the ledger's idempotency key the
  way Gmail's immutable message id is. The client returns both — `uuid` is the
  ItemId, `message_id` is the RFC 822 `InternetMessageId` kept byte-for-byte —
  and `ingest/ledger.py` grows `ref_message_id()` (prefers the provider's own
  id, synthesises the `<gmail-msg-…>` form only when there is none),
  `provider_source()` and `provider_thread_id()`. `ingest/feed.py` and
  `ingest/bulk_dismiss.py` key on the new helper, so a message filed mid-sweep
  is still the same work item instead of a second enrollment; `work_item.source`
  takes the value `exchange` (`db/schema.sql`).
- **One query language, translated at the seam** (D5). `exchange.translate_query`
  is a pure function turning the tokens agents are taught — `from:`, `to:`,
  `subject:`, `after:`/`before:` as YYYY/MM/DD *or* the backlog sweeper's epoch
  seconds, `newer_than:Nd`, `older_than:Nd`, `in:<folder>` — into exchangelib
  filters, and handing the leftover free text to EWS as an AQS query string. An
  unrecognised token becomes free text rather than vanishing: a dropped token
  widens the set a bulk dismissal pins, a search term narrows it, and narrowing
  is the safe direction. The default feed query works unchanged. `mail_list_folders`
  is a new read tool because a folder name is an argument and the "never guess X"
  rule wants something that can answer it; on Gmail it says that folders are
  labels and lists the scoping vocabulary `list_refs` actually accepts.
- **Two new capabilities, three routed, two withheld** (D6). `mail.send`
  (`to[]`, `subject`, `body`, `cc[]?`, `reply_to_ref?`) and `mail.move`
  (`provider_uuid`, `folder`) are `kind="write"`, `gate="human approval"`,
  Executor-only, with `ARG_SPECS` rows in `contract/args.py`, handlers in
  `gateway/executor.py`, registry rows in `gateway/capabilities.py`, the
  `propose_mail_send` / `propose_mail_move` tools in `runtime/tools.py` and the
  `mail-send-propose` / `mail-file-propose` packs. Sending is external and
  irreversible, so the proposal pins every recipient and the whole body and the
  Executor sends exactly that; `reply_to_ref` makes the Executor take
  In-Reply-To and References from the referenced message's OWN headers, never
  from the proposal — the same rule `mail.unsubscribe`'s URL follows. The three
  calendar writes, `calendar.list_events` and `mail.report_spam` (a move to Junk)
  route through the façade cutover. Withholding generalises the Jira-flavor
  mechanism: `GatedCapability.providers` and `TOOL_PROVIDERS` join `flavors` in
  `packs._offered()`, so `mail.unsubscribe`/`propose_unsubscribe` are Gmail-only
  (its safety rule reads Gmail's DKIM verdict, which nothing verifies on
  Exchange yet) and `mail.send`/`mail.move` are Exchange-only — and the toolset,
  the generated charter and the gateway's granted-capability check agree, while
  `known_capability_names()` still tells "withheld" apart from "invented".
- **Also from the same testbed run: the llm phase paused for aliases the
  install did not need.** With `CC_ENABLE_SPEECH=0` and the four core rows
  filled in through the LiteLLM UI, `./setup.sh all` still stopped at the llm
  gate — `register-models.py` counted the cc-tts/cc-stt skeletons as
  operator action, and the phase treated any alias not ALSO declared in
  `.env` as a reason to pause. `register-models.py` takes `--require` (the
  single-node profile passes `cc_required_aliases`, which drops the speech
  pair when speech is off); a placeholder in an alias that is not required is
  reported `optional` and never counts toward exit 3, every declared alias is
  still created as a skeleton (k3s parity, and a later flag flip), and the
  phase's exit 3 now means exactly "a required alias is not filled in".
  The same phase then probed cc-tts/cc-stt unconditionally and gated on the
  answer; with speech off the two probes are now skipped PASS lines.
- **A configure-born `.env` had no `CC_LLM_BASE_URL`, so the API could not
  resolve any live model.** `.env.example` carries the default, but since
  v2.45.0 `configure` writes only what it asks and a preseed stays
  byte-identical — so the first demo feed on the testbed was a 500
  (`LLMProviderNotConfigured … missing: CC_LLM_BASE_URL`) on an install every
  earlier phase had passed. The app phase now composes it from the port
  answer (`http://127.0.0.1:${CC_LITELLM_PORT}`) beside `CC_EMBED_ALIAS` and
  `CC_LITELLM_DB_URL`, and `status` checks it.
  The same gap hid `CC_DEFAULT_MODEL`: with `.env.example`'s
  `openai:cc-default` never written, the roster ran on the code default (an
  Anthropic model id) and the first live triage was a 403 from the minted
  key, which reaches only the proxy's aliases. The app phase derives that too,
  and `tests/test_single_configure_preseed.py` now walks `.env.example`: every
  value the code does not default to must be asked, derived or generated.
- **Seven more Windows test failures were the tests' own isolation:** the
  dry-run staging assertion looked at the real state directory an install had
  already populated (it now snapshots before and after); the trust-step build
  test crashed when `docker` was absent instead of skipping, and then asserted
  BuildKit's zero-match-glob no-op against podman/buildah, where that is an
  error by design (it now builds the empty-file case production stages); the two stubbed
  `cygpath` tests are skipped on Windows, where the real one shadows the stub.
- **The Windows `test` phase failed 26 tests that shell out to bare `bash`.**
  On Windows that name is System32's WSL launcher ("The RPC call contains a
  handle that differs from the declared handle type"), not Git Bash. The four
  test files that still used it now resolve the shell through
  `api/update._bash()`, as the rest of the suite already did.
- **Classification filtering is deferred** (D7), by operator decision, until
  real fixtures exist. It belongs in the ingest path ahead of `mailtext.body_text`
  — the one seam a body reaches a model through — and nothing here forecloses it.
- **Proven by fixtures here, by a smoke script there** (D8). `tests/test_exchange.py`
  and `tests/test_exchange_cutover.py` drive the client and the switch through a
  fake exchangelib — the translator, the id rules, the record shape, the folder
  resolution, the reply threading, the adapter's cert/verify injection, the
  per-provider withholding — with no network path imported at all.
  `scripts/exchange_smoke.py` is what the site runs: read-only, PASS/FAIL lines
  for config, TLS handshake (naming which of CA bundle / client certificate /
  insecure is in effect), NTLM, the inbox and its counts, one `newer_than:1d`
  search through the real translator, one 7-day calendar window, the server
  build, and whether the newest message exposes `InternetMessageId` and an
  `Authentication-Results` header — the two facts the design record could not
  settle from the documentation. It never prints the password and never writes.

## 2026-09-25 — v2.47.0: Windows air gap — the lock, the compose floor

An operator at an air-gapped Windows site sent a page of notes from an install
that would not finish. Verified independently rather than taken at face value,
they came apart into five separate causes — one of them ours, three of them
host prerequisites nothing checked, and one a message that named a component
instead of a command. The site was installing v2.41.0, where the answer file
was still `deploy/single/.env`, so some of what they hit is already gone; what
follows is what survived verification.

The one that was ours: **`requirements.lock` could not install on Windows at
all.** It was a `pip freeze` of the Linux venv with no platform markers, so with
`CC_AIRGAP=1` (install from the lock, resolve nothing) a Windows host was told
to install uvloop, which has no Windows build, and onnxruntime 1.29.0, which
magika 0.6.3 caps at 1.20.1 on win32 — and `uv pip install` failed before it
reached anything else. It is now a UNIVERSAL lock, regenerated by
`scripts/regen_lock.sh` with `uv pip compile --universal`, constrained to the
existing pins so that **no Linux pin moved** — the same versions this release
was tested with, plus the environment markers that make the file resolvable on
another platform:

- `uvloop` carries its `sys_platform != 'win32'` exclusion (it has no Windows
  build, and never had).
- `onnxruntime` is FORKED by marker — 1.29.0 off win32, 1.20.1 on it. Not a
  preference: markitdown 0.1.x pins magika 0.6.x, which caps onnxruntime on
  win32 at 1.20.1, and a universal resolve has to satisfy both platforms at
  once.
- The Windows-only dependencies that appear in a universal resolve (colorama,
  pywin32, tzdata and friends) are marker-guarded, so a Linux install
  resolves to exactly what it did before.
- `tests/test_requirements_lock.py` is the guard: uvloop must carry its win32
  exclusion, onnxruntime must be forked, and a duplicate pin without a marker
  is a corrupted regeneration — so a Linux-only lock fails the suite rather
  than the operator's install.

The other four were the host's, and `check` now says so before anything is
installed:

- **podman-compose 1.5.0 is too old, and `check` called it a PASS.** The host
  section only ever asked whether a provider ANSWERED. Two things this profile
  depends on first shipped in podman-compose 1.6.0 (2026-06-03): `up --wait`,
  which is how the deploy phases wait on `compose.yaml`'s healthchecks, and the
  config-hash change that made a second `up -d` idempotent — below it, every
  re-run of the install dies with `container name ... is already in use`. There
  is now a `compose-version` line next to `compose-provider`: a FAIL naming
  both the reason and the fix (`uv tool install podman-compose==1.6.0`, or
  `pip install podman-compose==1.6.0` from the site's PyPI mirror), a PASS with
  the version, and `docker compose` explicitly carrying no floor. The parse
  reads the PRODUCT line, because `podman compose version` prints the
  external-provider banner first and `podman version` second.
- **The host had only Python 3.14, and a missing CPython 3.12 was a WARN.**
  The venv is built with `uv venv --python 3.12`, which downloads an
  interpreter from python-build-standalone (github.com) when the host has
  none — impossible in an air gap. With `CC_AIRGAP=1`, no 3.12 and
  `CC_PYTHON_MIRROR` unset, that line is a FAIL now, naming both ways out
  (install CPython 3.12 on the host, or set the mirror).
- **uv does not read `pip.ini`.** The site had its mirror configured there and
  left `CC_PYPI_INDEX_URL` blank, so every uv resolve went to pypi.org and hung
  against a network that cannot reach it. `CC_PYPI_INDEX_URL` is the seam —
  it is fanned out to `UV_DEFAULT_INDEX` as well as `PIP_INDEX_URL` — and
  `check`'s index section already WARNs when it is blank under `CC_AIRGAP=1`;
  the site never ran `check`, because v2.41.0 had none.
- **`uv run` as the Python fallback SYNCED THE PROJECT.** With no `python3`
  on PATH (Windows), the scripts fall back to `uv run --python 3.12 python`
  — and `uv run` inside the checkout discovers `pyproject.toml`, resolves the
  whole project for every platform (which a mirror holding only Windows
  wheels cannot satisfy) and writes `uv.lock` into the tree. Found on the
  testbed the moment the lock became installable: every `$PY` call in
  `check`'s llm section died on uvloop and the endpoint "listed 0 models".
  The fallback now carries `--no-project`; a test walks the four scripts.
- **The resolver's dry run timed out at 120 seconds.** With the
  `CC_REGISTRY_*` seams unset, every registry request is a TCP connect to a
  public host that will never answer, and each burned the full `--max-time 30`
  before the next. Every curl in `resolve-images.sh`'s `reg_req` now carries
  `--connect-timeout 5`: a connect that has not landed in five seconds is not
  going to, and the run reports instead of expiring.

Two smaller things from the same notes:

- **`update.sh`'s closing line said "start your uvicorn API"** and the
  operator did not know that `./setup.sh boot` is what does it. It now names
  the command: "update applied — start the API with `./setup.sh boot` (or your
  own uvicorn + sandbox runner), then confirm with: ./setup.sh status".
- **The site's checkout path contains a space** (`.../Working Folder/...`).
  Every path expansion in `deploy/single/*.sh` and `deploy/env-lib.sh` was
  audited for it and the scripts were already quoted throughout; `check
  --list`, `preflight` and the resolver's self-test were re-run from a path
  with a space to confirm.

`deploy/AIRGAP.md` and `deploy/single/README.md` now list both host
prerequisites where the tools are listed, and
`tests/test_single_compose_floor.py` pins the floor decision — including the
real three-line `podman compose version` output, banner and all.

## 2026-09-25 — v2.46.0: an update should not re-copy 47,000 files that did not change

The last four findings of the Windows testbed run, each with a measured cause:

- **`update.sh import` took over an hour on NTFS** for a tree `git clone`
  wrote in four minutes. `docs/vendor/` is 47,225 of the repo's 48,420 files
  (553 MB) and it MUST travel in every release zip — it is the air-gapped
  machine's only offline reference — yet almost no release changes it, and
  every import unpacked it, `git rm`'d it, tar-copied it and re-added it.
  `docs/vendor/MANIFEST` is now a committed fingerprint (sha256 over the
  index's blob hashes for that tree, mode-free, milliseconds to compute),
  regenerated by the two vendor fetch scripts through
  `scripts/vendor_manifest.sh` and guarded by a test that fails the suite
  when it is stale. The importer reads the zip's manifest first: equal to the
  deployed one → the whole directory is excluded from unzip, from the
  wipe, from the copy and from the add (`PASS vendor-docs: unchanged … 47225
  files skipped`); different or missing → the full path as before. A zip
  built from a tree with a stale manifest cannot be released, so equal
  manifests mean identical trees.
- **`unzip` reported `symlink error` and exited 0**, so an imported tree
  could silently lose a link. Its stderr is captured; any message or non-zero
  exit is `FAIL unzip` naming it, and the import stops.
- **`check`'s memory probe read the HOST's RAM on a machine-backed podman.**
  It now reads the machine's allocation (`podman machine inspect
  --format '{{.Resources.Memory}}'`, MiB) and names the command that raises
  it; bare Linux keeps `/proc/meminfo`.
- **The test suite hung without limit when the graph's embedder did not
  answer.** The fixtures deliberately let live graph READS run, each of which
  embeds through LiteLLM to an external backend; with that backend off they
  did not fail, they hung — the Windows testbed's "11-hour suite". The nine
  tests that embed carry `@pytest.mark.graph_live`; a session preflight
  probes the read path once with a 10-second budget and SKIPS them with a
  reason naming the cause when it does not answer; and `timeout = 120` is
  now pytest configuration, not a flag anyone has to remember. A `graph_live`
  skip in the gate's summary means the backend was down, not that those
  tests passed.

Owed to the next Windows testbed run: the import fast path and pytest-timeout
under Git Bash, and the machine-memory probe against a real machine.

## 2026-09-25 — v2.45.6: one warning per run, and the mirror is the only insecure thing

Three cosmetic findings from the Windows testbed run, fixed:

- **The `tls-insecure` WARN printed once per COMMAND** — five times in one
  `check`, since every child script warned on its own. The rule stands
  (with `CC_TLS_INSECURE=1` every run prints exactly one, never zero): the
  first script to warn exports `CC_TLS_INSECURE_WARNED=1` through
  `cc_tls_insecure_warn_once`, and every later script in the same run is
  silent; a script run standalone still warns exactly once. Log files keep
  every line.
- **The loopback rule flagged a machine-local mirror.** `localhost:5000` is
  the one spelling of a registry published by the podman machine that works
  from both the Windows host and inside the machine, so `CC_REGISTRY_*` and
  operator `CC_IMG_*` pins are exempt from the rule that keeps the app's own
  URLs on `127.0.0.1`.
- **The registries drop-in marked the PUBLIC registries insecure too.** With
  the knob on, `insecure = true` now lands only on the mirror sub-table and
  the direct mirror-host and pin-host blocks; the canonical prefix block keeps
  its `location` (the v2.45.4 fix) and nothing else.

## 2026-09-24 — v2.45.5: a CA is not a secret, and a pin is honoured every run

Scenario B of the Windows testbed run proved the CA route end to end on a real
podman machine: the host's curl trusted the private-CA mirror through the
generated `.curlrc`, the `machine` phase installed the anchor and the
in-machine probe passed with verification ON, the drop-in carried no insecure
line, and `fetch` pulled everything over verified TLS. It also answered an
owed unknown with a no:

- **`podman build --secret` is broken on Windows against a podman machine**
  (a Windows separator joined into a Linux temp path; reproduced with a
  trivial Dockerfile, gone the moment the flag is removed). With
  `CC_CA_BUNDLE` set, none of the three local images could build there. A CA
  certificate is public material, so the secret bought nothing but that
  failure. Each `build-*-image.sh` now stages its Dockerfile's context into
  `<state>/build/<image>/` (regenerable, outside the checkout) with a
  `cc-ca.crt` beside it — the real CA when set, an EMPTY file when not — and
  the Dockerfiles `COPY` it and install it when non-empty. The empty file is
  deliberate: a bare glob `COPY` with zero matches is a silent no-op under
  BuildKit but an error under buildah, which is what `podman build` is
  (containers/buildah#3284). The k3s build scripts stage the same empty file.
  `CC_BUILD_DRY_RUN=1` prints the resolved command and touches nothing.
- **An operator `CC_IMG_*` pin was honoured exactly once.** The honoured pin
  was recorded verbatim, so the next run mistook it for the resolver's own
  write and silently re-resolved the row — on a path-renaming mirror the
  second run would have FAILed. The manifest lookup now ignores rows recorded
  `pinned`; verified live.
- **`CC_CA_BUNDLE` REPLACES the trust store** (correct `cacert` semantics for
  every consumer), but the prompt read as additive, and a bundle holding only
  the mirror's CA lost pypi, npm and deb with curl 60. The prompt,
  `.env.example` and `AIRGAP.md` now say the bundle must be COMPLETE, with a
  recipe for a combined bundle; `check` WARNs when the bundle holds one
  certificate while any public source seam is blank.
- **An MSYS path answer (`/c/Users/…`) passed the validator and then failed
  in native curl and podman.** On MSYS/Cygwin, path answers are normalised
  with `cygpath -m` before validation and storage.
- `pytest-timeout` is declared in the dev extras: every gate this week ran
  with `--timeout=120` against a venv that carried it undeclared, while a fresh
  install rejected the flag.

Still open from the testbed: the `test` phase emits no progress and has no
timeout, and the by-hand Windows suite ran an order of magnitude slower in
aggregate than in slices (database latency and the CA bundle both measured
and excluded; cause not found). The `tls-insecure` WARN prints once per
command; the loopback rule WARNs on a machine-local `localhost:5000` mirror;
the registries drop-in marks the public registries insecure too.

## 2026-09-24 — v2.45.4: pointing podman at a mirror had never worked on a real machine

Scenario A of the Windows testbed run — a self-signed registry inside the
podman machine, seeded WITHOUT the postgres lock tag and with redis under a
renamed path — passed on every criterion: the resolver substituted `16.10`
within the `16` constraint, honoured the renamed-path pin, every pull and all
three local builds came from the mirror, and `check` converged at 48 pass /
0 fail. Getting there found three defects:

- **CRITICAL — the `machine` phase wrote a registries drop-in podman refuses
  to load.** `[[registry]] prefix = "docker.io"` with no `location` is
  "invalid condition" to podman; `podman info` then failed outright and
  `fetch` could resolve nothing. The one mechanism the air-gapped design rests
  on had never been exercised on a real machine — Linux has no machine, and
  the unit tests asserted the rendered text, not podman's acceptance. Every
  prefix block now carries `location`; a test walks them; verified live.
- **`CC_CA_BUNDLE` never reached host-side curl on Windows.** Windows curl is
  Schannel-built and ignores `CURL_CA_BUNDLE` (measured: 000 with the
  variable, 200 with `--cacert`). The earlier note that "the CA must be in the
  Windows Root store" was measured false. The CA is now written as a `cacert`
  line into the `.curlrc` the fan-out already generates. D4's table corrected.
- **A mirror seeded by push failed 4 of 8 rows as "poisoned".** `podman push`
  re-serialises the manifest, so the locked digest never matches on such a
  mirror — yet the lock's stated purpose is PUBLIC-registry tag poisoning, a
  threat the mirrored air gap does not carry. Under a configured mirror a
  locked-tag digest mismatch is now a WARN naming both digests, recorded as
  `locked-mirror`; on the public host it stays a FAIL.

Reported, not fixed: the `tls-insecure` WARN prints once per command and so
several times per `check`; the loopback rule WARNs on `CC_REGISTRY_*=
localhost:5000` although that is the spelling a machine-local mirror needs;
the drop-in marks the public registries insecure too.

## 2026-09-24 — v2.45.3: v2.45.2 shipped an empty VERSION file

A release-mechanics slip, not a product change: the v2.45.2 commit's `VERSION`
file is empty (the bump truncated the file before reading it), so an updater
that installed v2.45.2 would read no installed version at all. This release
carries the same tree with `VERSION` restored. **The `v2.45.2` tag was deleted
from origin on 2026-09-25** (the commit stays in history as v2.45.3's parent),
so no updater can offer it; a clone that fetched it earlier still holds the
stale local tag until `git fetch --prune --prune-tags`.
`tests/test_version_file.py` caught it; the release went out because the
pipeline that ran the test masked its exit code. Lesson recorded: run the
gate with `pipefail`.

## 2026-09-24 — v2.45.2: the install gate was red on Windows, in test code alone

`./setup.sh test` is the install gate, and on the Windows testbed it failed —
13 failures and 7 errors, every one in TEST code, none in the product. Four
Windows-only causes, all fixed here:

- A bare `"bash"` on Windows is System32's WSL launcher, not Git Bash; with no
  WSL distribution it exits 1 writing UTF-16LE, which the assertions reported
  as gibberish. Tests that shell out now resolve bash the way the product does
  (`central_command.api.update._bash`) and keep the inherited PATH on Windows.
- A backslash path inside double quotes is an escape sequence to bash: the
  helper is sourced by its POSIX spelling.
- `shutil.copytree` of `deploy/` died on `deploy/single/NUL`, a real file
  podman's MSYS ssh creates (`UserKnownHostsFile=NUL`) that is a Windows
  reserved device name; the fixture ignores reserved names and `.env`.
- A tripwire allowlist keyed with forward slashes compared against
  backslash paths, so it matched nothing and fired on a clean tree.

Reported, not fixed (design items, recorded in the design record's open
items): `update.sh import` round-trips the tree through unzip + a tar pipe,
which on NTFS with Defender took over an hour for what `git clone` wrote in
four minutes — a git-native checkout is the lever; and `unzip` reports a
symlink error yet exits 0, so an imported tree could silently lose a link.

## 2026-09-24 — v2.45.1: the first Windows run of the loop, and what it found

The v2.45.0 install loop was exercised end to end on the Windows Podman
Desktop testbed it was built for (ledger in the private instance repo). The
install reached `verify` with every phase green — after five defects, two of
them fatal on every Windows box. All five are fixed here; the run continues on
the same install with the mirror and CA scenarios.

- **The LLM catalog is the LiteLLM UI's, by operator decision — the same
  methodology as k3s.** v2.44.0 made the `CC_LLM_UPSTREAM_*` keys REQUIRED,
  so `check` raised a USERACTION on a blank catalog and the `all` gate refused
  to run the very method the operator uses: enter provider details where
  LiteLLM can express them, with setup PAUSING at the `llm` phase (exit 3)
  until the aliases answer. Those keys are now optional (no question in
  `questions.tsv` is required today), `check`'s llm section says the catalog
  will be entered in the UI and probes nothing, and the pause is a PASS line,
  not a WARN, so a UI-driven install ends at exit 0. The design record's D3 is
  reworded accordingly. Per-alias `.env` overrides were considered and
  rejected.
- **`podman machine list` marks the default machine with a trailing `*`**
  (`podman-machine-default*`), which every `podman machine ssh` then rejected
  — so the whole machine section FAILed on a healthy machine, the normal case
  on Windows and macOS. The marker is stripped.
- **MSYS rewrites POSIX-looking values for native Windows processes, and
  `podman-compose.exe` is one.** `/dev/null` became `nul` (`volume [nul] not
  defined` on EVERY Windows compose render) and the in-machine CA path became
  `C:/Program Files/Git/etc/pki/...`, silently breaking the CA route.
  `MSYS2_ENV_CONV_EXCL` now exempts `CC_CA_BUNDLE_MOUNT_SRC` and
  `CC_CA_BUNDLE_IN_CONTAINER` on every compose invocation.
- `check` with no `.env` is a USERACTION (exit 3) pointing at `configure`,
  not a FAIL — the gate already walks you there.
- Reported, not fixed: `check`'s memory probe reads the HOST's RAM on a
  machine-backed podman (the machine's 2 GiB is what matters); Windows curl is
  Schannel-built, so `CURL_CA_BUNDLE` on the host side is unverified.

## 2026-09-23 — v2.45.0: the install asks its own questions, and refuses to guess

`check` could prove every input, but nothing ASKED for one. The answers still
arrived by reading `.env.example` and editing a file by hand — which is how a
required key ends up blank, a mirror ends up spelled as a URL, and an install
gets to `fetch` before anyone notices. So the questions are now DATA in the tree,
one command asks them, the same data is what `check` validates, and an installer
that cannot ask does not guess. P4 and P5 of
`docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md` —
D6, plus the documentation and the skill.

- **One question schema: `deploy/single/questions.tsv`.** Key, group, prompt,
  default, required, validator, a `when` guard and a secret flag — one row per
  question, in ask order. TWO commands read it, which is the whole point:
  `./setup.sh configure` ASKS from it and `./setup.sh check` VALIDATES from it,
  so a new dependency is a new ROW rather than a new prompt in one place and a
  new check in another (debconf-preseed and Zarf's InteractiveVariable, the two
  patterns the research pass said to copy). The validators live in
  `deploy/single/questions-lib.sh`, print one line of reason, and may never
  write — `check` reaches them. `when` is `KEY=value` / `KEY!=value`,
  comma-separated ANDs, evaluated against the answers so far: a tiny expression
  language and not bash, because `eval`ing a data file makes every row a code
  path.
- **`./setup.sh configure [--all] [--non-interactive]`.** Plain `read -rp`
  prompts grouped as `identity`, `features`, `network`, `mirrors`, `llm`,
  `paths` (`--all` adds the ports and re-asks everything with the current value
  as the default); no TUI, because gum and whiptail both break under Git Bash's
  mintty and there is no venv yet to run anything else. It prints the diff before
  it writes — `set KEY=<value>`, `keep KEY`, and a secret as
  `(secret, not printed)` — writes nothing but `.env`, then runs
  `make-secrets.sh` so the generated credentials exist before `check` runs, and
  ends by naming the next command. A blank answer is a real answer wherever a key
  is optional: for a mirror it means the public source.
- **It fails closed (rustup's rule).** With no terminal, or with
  `--non-interactive`, it prompts for nothing: it lists every unanswered
  REQUIRED key as a `USERACTION` and exits 3. REQUIRED means "setup cannot run
  without it", which is the upstream LLM keys and nothing else —
  `CC_OPERATOR_NAME` is not required, because the cockpit asks it on first run.
  Under Git Bash a non-TTY stdin is usually the missing `winpty`, and the summary
  line says so.
- **`.env` is a preseed file, and now provably so.** Filled in on a connected
  machine and carried across with the release zip, it makes `configure` report
  `keep` for every row, ask nothing, and leave the file byte-identical — a test
  runs exactly that, plus the empty-file and absent-file cases.
- **`configure` is the ONE command that creates `.env`.** `check` and the full
  run no longer offer `cp .env.example .env`; they say "run configure". A command
  that silently invents an answer file is a command that can report PASS on a
  file nobody filled in.
- **`check`'s answers section is the schema now.** Its hand-written required-key
  list is gone: it walks `questions.tsv`, reports a blank required key as a
  `USERACTION` naming the key and the command that asks it, and a key that IS set
  but fails its own validator as a `FAIL` carrying the validator's reason. The
  sourceability, loopback and ports checks are unchanged. A guard test pins the
  schema to `.env.example`, to the validators that exist, to a `when` the parser
  accepts, and to `models.json`'s alias list.
- **An answer containing a space is written QUOTED.** The answer file is SOURCED,
  so `CC_OPERATOR_NAME=Jane Doe` written bare runs `Doe` as a command and leaves
  the variable unset. Found while building this; the `boot` phase's fallback name
  prompt had the same hazard and is fixed with it.
- **The documentation is the loop.** `deploy/AIRGAP.md` is restructured around
  it — why, the two knobs, the seam table (including the `CC_IMG_<NAME>` pin as
  the seam for a renamed path), the loop, what `check` cannot prove, the
  podman-machine notes and what still needs a machine restart, and the design
  record's open items — with no step left that asks the operator to edit anything
  but `.env`. `deploy/single/README.md` and the root README follow.
  `.claude/skills/setup/SKILL.md` now CONDUCTS the loop: it has the operator run
  `configure` in their own terminal (an agent cannot answer prompts), or collects
  the answers conversationally and confirms with `configure --non-interactive`,
  then triages `check`'s lines against the seam table editing only `.env`, and
  re-runs until green. `.claude/skills/discover/SKILL.md` says where discovery
  sits in that loop.

## 2026-09-23 — v2.44.0: prove every input before anything is installed

An air-gapped install did not fail on reachability — it failed halfway through,
on a value nobody could check in advance: a tag the mirror did not have, a model
id the endpoint did not serve, a credential typed into a web UI while setup sat
paused at an exit-3 gate. So there is a new command that checks EVERYTHING and
changes NOTHING, and the LLM catalog — the last configuration that lived outside
the answer file — can now be declared in it. P3 of
`docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md` —
D5 and D3.

- **`./setup.sh check` — everything dry, one table.** Eight sections in order
  (`./setup.sh check --list` names them): the answer file and every required key,
  this host, the podman machine's current state and the diff `machine` would
  apply, every `images.txt` row resolved against its registry, the package
  indexes plus the Python resolution, the UPSTREAM LLM probed from this host, the
  compose render, and the speech models' source. Same protocol and exit taxonomy
  as every phase, plus a `CHECK: <n> pass, <n> warn, <n> fail, <n> action`
  summary and the state-dir path. It COMPOSES `validate`, `preflight` and
  `machine --dry-run` rather than copying their probes — a second copy of a probe
  is a probe that drifts — and it executes nothing: no pull, no build, no
  `compose up`, no install, no secret generated, and nothing written inside the
  checkout but `.env` (`CC_STATE_DIR` and `CC_EMBED_DIM`, and only when unset).
  A guard test walks every function `check` can reach and fails the suite on a
  mutating construct.
- **It is the gate.** A full `./setup.sh` run is now `check` and then the nine
  phases that change something. It refuses to continue past a `FAIL` or a
  `USERACTION`, and a WARN-only check continues only with `--accept-warnings` or
  an interactive `y` — with no terminal and no flag it stops and names the flag
  instead of deciding for you. `validate` and `preflight` stay callable on their
  own. The operator's loop is: edit `.env` → `check` → triage → `check` → run.
- **Its ceiling is printed, not implied:** *check proves inputs, not builds.* A
  local image build can still fail inside the build, and the LiteLLM alias probes
  still belong to the `llm` phase.
- **The LLM catalog can be declared in `.env`.** `CC_LLM_UPSTREAM_BASE_URL`,
  `CC_LLM_UPSTREAM_API_KEY` and one `CC_LLM_UPSTREAM_MODEL_<ALIAS>` per required
  alias (the alias upper-cased, every non-alphanumeric `_`), with
  `cc_required_aliases` in `deploy/env-lib.sh` as the one place that decides
  which aliases a deployment needs — the speech pair only with
  `CC_ENABLE_SPEECH=1`. Declared, `register-models.py` creates REAL rows
  (`openai/<upstream id>` + `api_base` + `api_key`) and the `llm` phase skips its
  UI pause; undeclared, it creates today's `PLACEHOLDER` skeletons and pauses
  exactly as before, which is what the k3s profile relies on. A `127.0.0.1`
  upstream is rewritten to `host.containers.internal` for the row, with a WARN
  saying so — the row is dialled by a container. The key is never printed, never
  logged and never compared (LiteLLM masks it).
- **Create-only, with one narrow exception.** A row that is still a
  `PLACEHOLDER` skeleton is UPDATED once `.env` declares the upstream (the
  operator who ran setup first and filled the answer file afterwards); a row
  anyone filled in is never written to, and it WINS over `.env` — said out loud,
  because two sources disagreeing silently is how you end up debugging a model id
  that exists only in a file.
- **`CC_EMBED_DIM` stays measured, never declared.** `check` measures it against
  the upstream embedder and writes it only when unset; the `llm` phase still
  measures it through the proxy alias and still refuses to change a value that
  differs — it is written into the Neo4j vector index and is permanent.
- **A compose variable it requires and `.env` does not set is now a finding**,
  per key: a FAIL normally, a WARN for the credentials `make-secrets.sh`
  generates. Both providers report an unset variable as a warning and exit 0,
  rendering an empty credential — which is exactly the failure a pre-deployment
  check exists to catch.

## 2026-09-23 — v2.43.0: a seam only reaches what it is plumbed into

v2.42.0 gave the install one answer file. This is the other half of the same
complaint: several facts in that file reached only *some* of the places that
needed them. The image manifest listed the three build BASES in rows nothing
read, so a mirror lacking a base tag — or re-namespacing its path — meant
editing a Dockerfile. The corporate CA reached the host's curl and nothing
inside a build, nothing in the podman machine, nothing in the two containers
that dial outward. And the podman machine, which on Windows is a second host
with its own trust store and its own registries file, was configured by the
operator typing commands preflight printed. P2 of
`docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md` —
D2 and D4.

- **The image manifest reaches every image, and an operator pin wins.**
  `images.txt`'s `graphiti-base` / `sandbox-base` / `crawler-base` rows resolve
  like any other row; each `build-*-image.sh` passes the result as
  `--build-arg CC_IMG_<NAME>`, and each Dockerfile's `FROM` is that variable
  with the locked ref as the `ARG` default — so a bare `podman build` and the
  k3s build scripts stay on the tested base, and a test fails the suite if a
  default and its `images.txt` row ever drift. A `CC_IMG_<NAME>` the operator
  sets by hand is now AUTHORITATIVE: the resolver verifies that exact ref exists
  (a manifest HEAD by tag, or by digest for a `…@sha256:…` ref, parsed from the
  PINNED ref so a re-namespaced path works), WARNs that it honoured a pin,
  records it as `pinned` in `installed.manifest`, and never rewrites it; a pin
  the registry does not have is a FAIL naming the key. Since the resolver writes
  that key itself, what distinguishes a pin from its own last write is the
  manifest's record — which gained a leading variable column for exactly that.
  That is the seam for a path-renaming mirror, which no host variable can
  express.
- **The sandbox image name is configuration, not app code.** It was a literal
  in `central_command/sandbox/runner.py`, so a re-tagged or mirrored sandbox
  image meant editing Python. `CC_SANDBOX_IMAGE` / `CC_SANDBOX_IMAGE_K8S`, with
  the previous literals as defaults; the local tags the build scripts produce
  are unchanged.
- **Two trust knobs, fanned out everywhere, from one function.** `CC_CA_BUNDLE`
  and `CC_TLS_INSECURE=0|1` — exactly two, because per-tool knobs are what
  drifted. `deploy/env-lib.sh`'s new `cc_export_tls_env` is the ONE fan-out
  (curl's generated `.curlrc`, `SSL_CERT_FILE`, `PIP_CERT`/`PIP_TRUSTED_HOST`,
  `UV_INSECURE_HOST`, `NPM_CONFIG_CAFILE`/`NPM_CONFIG_STRICT_SSL`,
  `NODE_EXTRA_CA_CERTS`/`NODE_TLS_REJECT_UNAUTHORIZED`,
  `GIT_SSL_CAINFO`/`GIT_SSL_NO_VERIFY`) and every command in the profile calls
  it. The builds take the CA as `podman build --secret id=cc_ca` — never a
  build-arg, which `podman history` shows, and never in the build context — and
  install it into the image's trust store from an optional
  `RUN --mount=type=secret`, so the k3s build scripts, which pass no secret,
  still build. `--tls-verify=false` and a `CC_TLS_INSECURE` build-arg carry the
  other knob into pulls, apt, pip and npm. LiteLLM gets `SSL_VERIFY` /
  `SSL_CERT_FILE` and the speech engine `REQUESTS_CA_BUNDLE`, from a CA mounted
  read-only at `/etc/cc/ca.pem` — those are the only two containers that dial
  outward, and Hugging Face has no insecure switch at all, which the WARN says
  rather than implying otherwise.
- **The "never disable verification" rule is retired, by the operator's
  decision (2026-09-23).** The site assumes security through isolation, and the
  honest answer to that is one documented switch rather than six undocumented
  ones. `CC_TLS_INSECURE=1` is a supported configuration now instead of a
  prober-only diagnostic — and it is never silent: every command that sees it
  prints exactly one `WARN tls-insecure:` line naming the consumers that
  command drives, and it is never a PASS.
- **A new `machine` phase writes the podman machine.** Between `preflight` and
  `fetch`; a no-op on bare Linux. Where a machine exists it applies, over
  `podman machine ssh`, idempotently, printing the diff before each write: the
  CA into the machine's trust store (plus
  `podman machine set --import-native-ca` where podman supports it — it arrived
  in 6.0), a `registries.conf.d` drop-in with a mirror per configured
  `CC_REGISTRY_*` and `insecure = true` where asked (including the host of every
  `CC_IMG_*` pin), and a `containers.conf.d` drop-in carrying `CC_PROXY` as the
  engine's environment. Drop-ins only — the main files are never touched — and a
  proxy VALUE is never printed, only its key name. The CA is then VERIFIED by a
  live `curl` from inside the machine rather than by reading a settings file,
  because Podman Desktop's CA propagation is a known rough edge.
  `./setup.sh machine --dry-run` reports the diff and writes nothing, which is
  what `preflight` calls — so preflight REPORTS machine state and stops handing
  out instructions for what the phase now does. The renderers are pure functions
  in `deploy/single/machine-lib.sh` and unit-tested on Linux, where no machine
  can exist.

Docs: `deploy/AIRGAP.md`'s trust section is rewritten around the two knobs with
the full fan-out table and a section on what the `machine` phase writes;
`images.txt`'s header, `.env.example`, `deploy/single/README.md`, the
`deploy-single` rule file and the `/setup` skill follow.

## 2026-09-23 — v2.42.0: one answer file, and nothing written inside the checkout

The air-gapped installs did not fail on reachability — the site has mirrors and
images pull. They failed on *finding where a value is defined*: a tag, a CA, a
proxy, an index each lived somewhere else, across `deploy/single/.env`, the
root `.env`, `web/.env` and `deploy/discovery.conf`, and the same fact was
spelled two ways in two of them. Meanwhile every command dropped generated
files into the tree, so `git status` was never clean and an update had to merge
around a log file. This release is the plumbing half of the answer — D1 and D7
of `docs/superpowers/specs/2026-09-23-airgap-check-configure-setup-design.md`.
Nothing about the install's behaviour changes; where it reads and writes does.

- **ONE answer file: the repo-root `.env`.** `deploy/single/env.example`'s 35
  keys moved into `.env.example` as a delimited "Deployment — single-node
  profile" section, comments and all. Every reader follows — `setup.sh`,
  `update.sh`, `update-run.sh`, `resolve-images.sh`, `make-secrets.sh`,
  `verify.sh`, `discover-llm.sh`, the three `build-*-image.sh`,
  `deploy/discover.sh` and `deploy/n8n/apply-workflows.sh` — and compose is
  invoked with `--env-file <repo>/.env`, before `-f`, because there is no
  `.env` beside `compose.yaml` for it to find any more (a hand-run
  `podman compose` needs the flag too).
- **A duplicated fact now has ONE key, and the `CC_` app name wins.** The
  `app` phase used to COPY five values from one file to the other;
  `make-secrets.sh` generates `CC_LLM_PROXY_ADMIN_KEY`, `CC_LITELLM_SALT_KEY`
  and `CC_NEO4J_PASSWORD` directly instead, the `llm` phase writes
  `CC_EMBED_DIM` where the app already reads it, and the copy step is gone.
  Container-side variable names inside `compose.yaml` are untouched — the
  proxy still sees `LITELLM_MASTER_KEY`, neo4j still sees `NEO4J_AUTH` — since
  those are the images' contract, not ours.
- **`web/.env` and `deploy/discovery.conf` are retired on this profile.** The
  cockpit launcher EXPORTS `PORT`, `GATEWAY_URL` and `CC_UPDATE_BACKEND=api`
  into the node process, which is exactly equivalent (`dotenv/config` never
  overrides an existing variable) and leaves the checkout clean; the prober
  reads `CC_CA_BUNDLE`, `CC_PROXY`, `CC_NETRC`, `CC_TLS_INSECURE` and the
  mirror seams from `.env` instead of its own `DISCO_*` file. `CC_TLS_INSECURE`
  is introduced here as a DIAGNOSTIC the prober alone honours, and every run
  that sees it prints a WARN — it is never a PASS and never a fix. The k3s
  profile is out of scope throughout and keeps its own `web/.env`.
- **Migration is the release path, not a manual step.** `setup.sh`'s
  `load_env` and `update.sh` fold an existing `deploy/single/.env`, `web/.env`
  and `deploy/discovery.conf` into the root `.env` (never over a value the
  operator already set, renaming per the rule above), move each old file to
  `<state>/migrated/` at 0600, print one `PASS env-migrate` line naming what
  moved, and continue. Nothing is deleted and no value is ever printed. A
  `web/.env` carrying anything this profile never wrote is left alone.
- **Generated files live outside the checkout.** `CC_STATE_DIR` (default
  `${XDG_STATE_HOME:-~/.local/state}/central-command/<dir>-<short-hash>`,
  resolved on the first run and written back into `.env` so bash and Python
  never disagree about a Windows path's spelling) holds `setup-log.txt`,
  `setup-diagnostics.txt`, `installed.manifest`, the API and cockpit logs and
  pid files, the generated `.curlrc`, the Windows logon wrapper and its log,
  the cockpit-driven updater's working directory, and discovery's report and
  evidence. `./setup.sh diagnose` prints the path first; `status` shows it.
- **The `.gitignore` entries that used to hide the litter are deliberately
  gone** — `deploy/single/.gitignore` is deleted and `deploy/discovery.out/` /
  `deploy/discovery.conf` are out of the root file — so a regression is a
  dirty checkout rather than a quiet line in a diff.
  `tests/test_single_no_tree_writes.py` walks every write in the profile's
  scripts and fails on a target inside the tree; a companion test fails a new
  `${CC_…}` seam that has no documented line in `.env.example`.

## 2026-09-23 — v2.41.0: Jira Data Center is a different product, not a different login

Atlassian ships two products under one name, and the client only ever spoke
to one of them. Jira Cloud exposes REST API v3; Jira Data Center (and the
retired Server line) only ever exposed v2. `integrations/jira.py` hardcoded
v3 in twenty-three places, so on a Data Center instance its very first call —
the `/rest/api/3/myself` auth sanity check — is a 404 and every Jira
operation fails before doing anything. The 2026-08-21 work-transition record
had called this an auth-mode seam with verification deferred on-site; the
verification happened, and the gap is a product boundary. Design record:
`docs/superpowers/specs/2026-09-23-jira-data-center-flavor-design.md`.

- **`CC_JIRA_API_FLAVOR=cloud|server`** (default `cloud` — nothing changes
  for an existing deployment). Every path goes through one helper, `_api()`,
  and a guard test fails the suite on a literal version segment anywhere
  else. Four more shapes follow the switch: rich text is an ADF document on
  Cloud and a wiki-markup string on Data Center, JQL search is a cursor there
  and an offset here (`POST /search`, `startAt`/`total`, same ten-page cap),
  `GET /project` is the whole unpaginated list, and a new project's lead is a
  username rather than an account id.
- **The auth mode now follows the flavor.** `CC_JIRA_AUTH_MODE` /
  `CC_CONFLUENCE_AUTH_MODE` default to empty, meaning bearer under `server`
  and basic under `cloud`; an explicit value still wins, because Basic works
  on both products. `configured()` no longer demands an email under bearer —
  requiring one silently routed a PAT-configured deployment back to the n8n
  façade, so the cutover never happened.
- **The switch is cross-checked against the instance, once.** After
  `/myself` succeeds the client reads `serverInfo.deploymentType` and refuses
  on a definitive mismatch, naming `CC_JIRA_API_FLAVOR` and what the instance
  reported; a 404 from the flavor's own `/myself` triggers the same probe, so
  the operator reads "this is a Data Center instance, set the flavor" instead
  of "authCheck — not found". A missing `deploymentType` is NOT a failure —
  the check catches a wrong switch, it is not a new way to be down.
- **What cannot work is withheld, not offered-to-fail.** Under `server` the
  pack machinery drops `jira_list_filters`, `jira_list_dashboards`,
  `jira_list_gadgets` and `jira.create_dashboard` from the toolset, the
  generated charter section and the granted-capability check alike — one
  filtered view, so they cannot disagree. Grant rows are untouched, and
  `known_capability_names()` stays whole: a withheld capability is ungranted,
  never invented. The client functions behind them refuse by name.
  `jira.create_filter` stays (Data Center has `POST /filter`); its note now
  tells the agent to say it could not check for duplicates there.
- **`scripts/atlassian_probe.py`** — read-only, pure Python, Windows-safe.
  Walks every endpoint both configured flavors use, one PASS/FAIL/SKIP line
  per check, never a token or an email. It also reports what the docs could
  not settle: the real shape of an issue's `description`, and whether epics
  surface as `parent` or as an "Epic Link" custom field. Until it has run on
  a real instance the Data Center shapes here are coded to Atlassian's
  published reference and are marked as such.
## 2026-09-23 — v2.40.1: the built-in triage charter is the v2 procedure

Inbox triage. v2.40.0 shipped the mechanism (mail rules, targeted pending
context) but the charter rewrite it was built for landed only as a governed
version in one instance's database; the public tree's built-in "v0" charter
still opened with "when an email implies a change to a Jira issue" and told
the agent to ask questions in plain text — the two lines behind most of the
misses that review found. A fresh installation would have started exactly
there.

- `runtime/agent.py`'s built-in `CHARTER` is now the v2 procedure, rendered
  for any deployment: `<<operator_name>>` placeholder, neutral pronouns, the
  task project read from `jira_list_projects` rather than named. Identify
  (what is this and why does the operator get it), extract, decide (task /
  tracked work / untracked work / knowledge / dismiss, in that order),
  verify; the operator's personal affairs explicitly in scope; sender
  dispositions never as episodes, a standing rule instead when the agent
  holds `mail-rule-propose`; questions through `ask_operator`, with an
  answer's durable content proposed back as an episode citing the
  operator's words; "when in doubt, surface". THREADS, REJECTIONS and DATES
  carried verbatim.
- A deployment that already runs a governed charter is unaffected: the
  database version wins over the built-in.

## 2026-09-22 — v2.40.0: a sender disposition is a rule, not a fact

Inbox triage. A review of 200 live triage sessions found the agent writing
"X sends the operator expected no-action mail" into the SHARED knowledge
graph — 499 episode proposals in a fortnight, roughly 266 of them this
shape, one approval each — and nothing ever read them back when the next
copy of that mail was claimed. Two mechanisms fed it: the triage charter
framed the whole job as Jira-change detection with graph sync as "half the
job", and every prompt carried the intents of up to twenty pending
proposals, related or not, which the model read as house style (one run
cited "the standing practice for the dozens of other opted-in marketing
senders" as its reason). This release gives that memory a home that acts,
and stops the priming. The charter itself was rewritten the same day as a
governed version (v2, operator-authored, no code) — see the instance journal.

- **Mail rules** (`mail_rule` table, `ingest/mail_rules.py`): standing inbox
  rules in the shape Gmail filters and Outlook rules take. Criteria are
  AND-combined and case-insensitive — `from_address` exact, `from_domain` or
  a subdomain, `subject_contains`, `body_contains` — with optional
  exceptions on the same fields; a rule must identify the sender, and a bare
  provider domain (gmail.com) is refused. Rules apply in creation order,
  first match wins. The dispatcher matches them at claim time, right after
  hydration and BEFORE sibling hydration, embedding or any model call: a
  match folds the row (FOLDED, reopenable) at zero model cost.
- **`propose_mail_rule` / `mail.create_rule`** (new pack `mail-rule-propose`,
  seeded to inbox-triage): the agent previews the queue and the proposal
  pins the plain-words description, the current match count and sample
  rows — the operator approves exactly what they can read. `apply_to_queued`
  (default on) also folds the queued matches on approval. The Executor
  re-validates the criteria and re-derives the description from them rather
  than trusting either as written.
- **Operator path**, ungated like the operator's bulk dismissal: `GET
  /api/mail/rules`, `POST /api/mail/rules/preview`, `POST /api/mail/rules`,
  `POST /api/mail/rules/{id}/revoke`. Revocation is a timestamp, never a
  delete. A rule-folded item reopens through the existing
  `POST /api/work/{id}/reopen`, goes back to the queue with the note, and is
  rule-exempt from then on; the reopen event carries the rule id, so a rule
  the operator keeps overriding shows a rising `reopened_count`.
- **Cockpit:** a "Mail rules" settings category lists active (and, on
  request, revoked) rules with revoke, and a new-rule form with preview
  before create; the Decisions Inbox renders a `mail.create_rule` action
  with its description, criteria, match count and samples.
- **Targeted pending-proposal context:** the prompt block now carries only
  pending intents whose embedding sits within `pending_context_threshold`
  (0.50) of the item, at most `pending_context_limit` (3), nearest first —
  and no block at all when the embedder is unreachable, since the claim
  query's hard keys and the semantic freeze still stand behind the
  duplicate guard. Intent vectors are cached in-process and pruned to the
  pending set.
## 2026-09-22 — v2.39.3: every top-level yaml in deploy/k3s/ is a manifest to the updater

k3s deployment. The v2.39.2 apply died at the manifests phase: `kubectl apply
-f deploy/k3s/` reads every `*.yaml` in the directory, and the k3s server
drop-in it shipped there is not a Kubernetes object ("apiVersion not set,
kind not set"). It was the last file alphabetically, so every real manifest
had already applied; the updater's recovery restarted the services on the
merged tree and the deployment ran on unchanged code throughout.

- The drop-in moves to `deploy/k3s/host/10-central-command.yaml`, named as
  it is installed. `apply -f <dir>` is not recursive, so `host/` is the
  place for files a node's filesystem gets by hand and kubectl must never
  see. README §1, `setup.sh`, `verify.sh` and the guard test follow it.
- The guard test now also loads every top-level `deploy/k3s/*.yaml` and
  requires `apiVersion` and `kind` on each document — the check the suite
  lacked, since a file only kubectl reads was one nothing pinned.
- Operator step on the reference cluster: "Check for updates" again; the
  drop-in install + `systemctl restart k3s` from v2.39.2 still applies.

## 2026-09-22 — v2.39.2: a terminated pod is a record until something collects it

k3s deployment. `kubectl get pods` on the reference cluster listed 16 dead
pods beside 14 live ones: fifteen `Completed` and one LiteLLM pod in `Error`.
None was a fault. Kubernetes keeps a Succeeded/Failed pod's record until the
cluster-wide count passes kube-controller-manager's
`terminated-pod-gc-threshold`, whose default of 12500 is never on a two-node
cluster, and every anchor-node reboot runs graceful node shutdown, which
terminates that node's pods and lets the ReplicaSets replace them — one full
generation of dead records per reboot (four reboots since the 2026-08-29
clean install, each one datable from the records). The `Error` pod was the
LiteLLM instance that had failed over to the anchor on 2026-09-08 — the
designed behaviour, working — killed mid-flight by the 2026-09-10 reboot.

- `deploy/k3s/k3s-server-config.yaml` — a k3s server drop-in
  (`/etc/rancher/k3s/config.yaml.d/`) setting the threshold to 10, so the
  collector keeps only the most recent few. Hand-installed on the anchor
  (README §1): it needs a k3s restart, which is not the updater's to run.
- `setup.sh preflight` warns and `verify.sh` fails while it is missing; a
  guard test pins the file's shape (one controller-manager argument, a
  positive threshold — zero or negative DISABLES the collector).
- The 16 records on the reference cluster were deleted by hand the same day.

## 2026-09-21 — v2.39.1: a re-submitted episode carries the instant it was approved with

Graph verification. Ten episodes acked by Graphiti but not yet extracted when
the v2.38.4 apply replaced the pod were lost with its in-memory queue. Once
past their absence deadline, the verify sweep re-sent each one every tick —
and every re-send raised `add_episode() missing 1 required keyword-only
argument: 'reference_time'`, logged as "graph verification failed for <row>".
v2.38.0 made `reference_time` mandatory with no default (DL-057) and updated
the Executor's first send; the sweep's re-submit still called the old shape.
The suite missed it because the test's fake `add_episode` gave the argument a
default the real function refuses.

- `graph_auditor._resubmit` now passes the approved proposal's
  `reference_time` through the Executor's own normaliser, so a re-sent
  episode is byte-for-byte the first send.
- The test fake mirrors the real keyword-only signature and the re-submit
  assertion pins the instant, so a call that omits it fails the suite.

## 2026-09-21 — v2.39.0: the built-in docstrings are the guidance, and the client is upstream's

Graph extraction. Since the v2.38.4 apply (2026-09-20 22:35 UTC) nine
approved episodes landed with no entities and the Verify tab parked them as
"extraction produced nothing". Nothing was lost: the local model answered
`{"extracted_entities": []}`, an 8-token reply, and Graphiti saved the episode
as told. Two things put it there, both ours.

- **v2.38.4 removed the extraction guidance.** The prompt's entity-types block
  is built from each type model's docstring and nothing else. MCP 1.1.0's
  built-in models carry multi-line "Instructions for identifying and
  extracting …" per type; the v2.38.4 patch replaced them with field-less
  models built from `config.yaml`'s one-line descriptions to stop the
  built-ins' required `description` attribute growing without bound, and the
  guidance went with it. With thinking off the model no longer wanted JSON at
  all, and the two grammar-legal openers `{` and `{"` sat 0.1 nats apart —
  pretty-printed lists the entities, compact closes the list empty — with
  llama.cpp's prompt-cache state deciding which won (identical request: 8
  empties, then 13 successes). Measured on four failing texts with the
  prompt cache off: config descriptions 0/4, built-in docstrings 4/4 with a
  0.5–1.2 nat margin. `cc-entity-type-source.patch` now keeps the built-in
  docstring and drops only the fields, switched by
  `GRAPHITI_ENTITY_TYPE_FIELDS=none`: the prompt is byte-identical to
  upstream's and attribute extraction is still skipped.
- **The Responses-client pin is gone.** `cc-openai-client-switch.patch` kept
  graphiti_core's Responses-API client on MCP 1.1.0 so the
  `openai/chat_completions/` bridge alias kept working — an alias that only
  existed because 1.0.2 had no other client. 1.1.0's stock chat-completions
  client is what upstream picks for a local model: it passes `llm.max_tokens`
  itself and sends `response_format: json_schema`, which LiteLLM forwards and
  llama.cpp enforces (verified through the proxy 2026-09-21). `graphiti-llm`
  is now a plain `openai/<model>` alias like cc-default; a `chat_completions/`
  prefix on it 404s, and the setup, update and discovery probes now POST a
  chat completion with `response_format` and assert the prefix is absent.
  **Operator action on update:** in the LiteLLM UI change `graphiti-llm`'s
  model from `openai/chat_completions/<model>` to `openai/<model>` (keep its
  api_base, key scope and `chat_template_kwargs: {"enable_thinking": false}`)
  right before running the updater — the running Responses client 404s on the
  plain alias and the new chat client 404s on the bridged one, so the window
  is the update itself.
- **Cockpit build fix.** v2.38.6 appended `createdAt` to the fallback label but
  never declared it on the `Session` type, so `tsc -b` failed and the updater
  stopped at rebuild (2026-09-21 04:48 UTC). Declared.
- Guards: `tests/test_graphiti_image_patches.py` rewritten for the new shape and
  the retired pin; the model-preferences and single-node declaration tests pin
  the plain prefix; DL-063 records the decision and supersedes DL-055.

## 2026-09-20 — v2.38.6: the server sends an instant, the browser renders a time

Cockpit fix. A task-less lane's sidebar fallback label read "Inbox Triage ·
oneshot Sep 21 03:05" at 21:05 on Sep 20 in the operator's zone. The clocks
were fine: the gateway built the fallback as finished text on the server,
formatting the row's UTC `created_at` with no idea what timezone the viewer
was in, and the browser had nothing it could re-localise.

- **`label` no longer carries a time.** The fallback is "<agent> · <mode>"; the
  row's ISO `createdAt` (already on the wire) is the instant, and a new
  `labelStamped` flag marks rows whose label the cockpit should finish. A
  titled lane is never stamped.
- **The cockpit appends the stamp in the browser's timezone, 24-hour**, via
  `formatLabelStamp` in `sessionKeys.ts` — the same `toLocaleTimeString('en-GB',
  hour12: false)` convention every other timestamp in the cockpit already
  follows. This was the one place a server-rendered time slipped through.
- Guards: `tests/test_session_sidebar_wire.py` pins that the fallback label
  contains no formatted time and that `labelStamped` is set only without a
  title; `sessionKeys.test.ts` pins the browser-side rendering.

## 2026-09-20 — v2.38.5: an invariant nobody tests is a convention

Tests and records only — no runtime behavior changes. v2.38.3's decision log
made it visible which load-bearing rules were held up by discipline alone;
this release gives the ones with a real code seam a guard, each proven to fail
against an injected violation before it was kept.

- **The runtime's reach into credentialed clients is now a checked boundary.**
  `runtime/` imports Jira, Confluence, forge, Graphiti, LiteLLM and mail
  clients, and until now "it only ever reads through them" was true by
  inspection. `tests/test_runtime_integration_reads.py` walks every runtime
  module, resolves every spelling of an `integrations` import, and compares
  each attribute reached against a per-client allowlist of confirmed reads — a
  new name fails until someone confirms it is a read or routes the write
  through a `propose_*` tool and the Executor. The sandbox client is exempt by
  design (the sandbox holds no credentials); `neo4j_writer` may not be imported
  at all; the one raw LiteLLM transport call is pinned to a literal `GET`.
  Recorded as DL-103.
- **Seven more guards**: every agent run passes `deps=` and every fresh-run
  builder loads a charter, with the resume factory pinned as the only
  charter-free one (`tests/test_agent_run_contract.py`); the Executor's
  `proposer` comes from the proposal row, never from agent-authored arguments
  (`tests/test_executor_provenance.py`, behavioural plus source walk); dispatch,
  feed and heartbeat loops stay off unless asked for, and
  `dispatcher.process_claimed()` stays the one path a work item takes
  (`tests/test_dispatch_one_path.py`); a mis-sized embedding is dropped and
  every text-changing graph write re-embeds
  (`tests/test_graph_embedding_width.py`); every composer refusal code is
  classified (`tests/test_composer_refusal_codes.py`); and the autodiscovery
  fingerprint's field list is pinned, closing the gap where dropping `pricing`
  or adding a volatile field would have passed silently
  (`tests/test_autodiscovery_fingerprint.py`). No violation was found.
- **The decision log learned its history.** Two dozen entries that could only
  say "not recorded" now carry the incident that produced the rule, in generic
  terms, with dates. One entry was simply wrong and is corrected: a removed
  k3s manifest is handled by the `deploy/k3s/removed.txt` tombstone list
  (v2.19.2), not an open limit.
- **`docs/ARCHITECTURE.md`**: the id index now explains the founding numbers
  that never appeared in code (they were open-decisions-register entries, not
  architecture decisions) and M0; `ProposalStatus.proposed` is described
  correctly as the in-memory default before a proposal is parked, not as dead.

## 2026-09-20 — v2.38.4: a required attribute is an unbounded one

Graphiti extraction was spending most of the local model's time on output
nobody kept. Measured over a week: 197 calls ran past 8k output tokens, ~700
GPU-minutes, nearly all of it discarded — each a 4-6 minute generation that
failed JSON validation and was retried twice, on the one serial model slot
every agent run and graph verification also waits on.

- **The cause was one entity's `description`, not the model thinking.** The
  Graphiti log names it: a `Person` reply whose `description` string ran to
  41-52k characters before the output cap cut it off. MCP server 1.1.0
  substitutes its own built-in model for any configured entity type whose
  name it knows — all ten of ours — discarding the descriptions written in
  `config.yaml` and adding a REQUIRED `description` attribute. graphiti-core
  re-extracts attributes on every episode with the prior value in the prompt
  and exempts required fields from its 250-character cap, so on a hub entity
  the value only grows (4378 characters on a node with 502 edges; the next
  largest in the graph was 254).
- **`GRAPHITI_ENTITY_TYPE_SOURCE=config`** (new image patch
  `cc-entity-type-source.patch`, set in both deploy profiles) makes the
  configured types win. They carry no fields, so graphiti-core skips the
  per-entity attribute call entirely; the type label and its description
  still classify. The Person guidance in `config.yaml` reaches the model
  again. Unset is upstream behaviour. Node searches stop returning a
  `description` attribute for newly written entities; `summary` is unchanged.
- **`llm.max_tokens` is now enforced.** The Responses client took its cap from
  a constructor default of 16384 and never from the config (upstream
  getzep/graphiti#763); the client-switch patch now passes it. Edge
  extraction still sets its own (upstream #1869).
- **Operator action for a hybrid-thinking local model:** switch thinking off
  on the `graphiti-llm` alias — `chat_template_kwargs: {"enable_thinking":
  false}` in its litellm_params. graphiti-core sends reasoning controls only
  for gpt-5/o1/o3 model names, and llama.cpp does not enforce a json_schema
  grammar while the model thinks. It is an alias value, not a tracked one: a
  cloud model behind the alias would reject the key. The enforced output cap
  assumes it, because thinking tokens count against the cap.
- An existing oversized `description` is not rewritten by this release (a
  field-less type leaves prior attributes untouched) — remove it by hand.

## 2026-09-20 — v2.38.3: the map is drawn from the code, and every record says what it became

A documentation release: no runtime behavior changes. The 2026-09 consistency
audit found the code in good shape and the records *about* the code drifting —
a founding design standing in for a current map, 53 design records with no
status of their own, and load-bearing decisions living only in a YAML comment
or a plan file. This release gives each of those a home and a guard.

- **`docs/ARCHITECTURE.md` is the living map.** Written from the code as it
  is, not from what the founding design intended: every package under
  `central_command/` (including the ones `DESIGN.md` never named — the
  orchestration driver, `contract/`, `heartbeat/`, `integrations/`,
  `reports/`, the out-of-process sandbox and crawler), the verified package
  import graph, the as-built proposal and session lifecycles, the cockpit's
  two channels to the API, the deploy surfaces, and an index that finally
  resolves the M0–M16 and D-number citations scattered through code comments
  (including the places two specs reuse D-numbers for unrelated things).
  `DESIGN.md` stays frozen as the founding design.
- **"Who may approve what" is written down.** Every world-change passes one
  seam; the approver is the operator by default; an action class graduates to
  the independent auditor only by per-class, revocable configuration and only
  on a concurring verdict; and two deterministic write paths carry no proposal
  at all. All of it defaults to the human gate.
- **What the founding design promised and the code never built is now said
  plainly**: the DRAFT / UNDER_AUDIT / AUTO_APPROVED / STALE / EXPIRED proposal
  states and the BLOCKED task state do not exist, and `ProposalStatus` declares
  two members nothing assigns (listed as a cleanup in the roadmap).
- **`docs/decisions/` is the decision log** — the index and the *why* behind
  the rules in `AGENTS.md` and `.claude/rules/`, which remain the operative
  text (entries link to a rule by its lead phrase; they never restate it).
  Seeded with every invariant those files carry, the decisions that had no
  durable home, and the durable principles from this changelog's release
  titles. Each entry names what enforces it — a test, a script, SQL, code
  structure, or discipline. `tests/test_decision_log.py` fails on a duplicate
  id, a dead rule link, a quoted lead phrase that no longer appears in its
  rule file, or a cited guard test that does not exist.
- **Every design record carries its own `Status:` and `As-built:` header**
  (implemented · diverged · partial · superseded · open), verified against the
  code. `docs/superpowers/README.md` is generated from those headers by
  `scripts/gen_records_index.py`, and `tests/test_design_record_headers.py`
  fails on a missing header, an as-built path that no longer exists, or a stale
  index. The hand-maintained table in `DESIGN.md` — which had two wrong cells
  and a missing row — is replaced by a pointer; its as-built prose moved into
  the records it described.
- **`docs/ROADMAP.md`** lists the unfinished work the records contain, each
  marked spec-next, blocked (on what), operator task, or deliberately deferred.
- **`web/VENDORED.md` named the wrong file as the seam to the API.**
  `server/lib/gateway-rpc.ts` is upstream's remote workspace-file client; the
  real seam is the `cc-*` routes' HTTP proxying plus the `/ws` relay to
  `api/nerve_gateway.py`.

## 2026-09-20 — v2.38.2: a shared proposal tool needs the same retry budget as its siblings

A cleanup release: no new capability, but one real bug and a pass through
several places where the code, the docs and the ignore file had drifted from
what is actually true.

- **`propose_mcp_tool_call` had no redraft budget.** Every other `propose_*`
  tool gets wrapped in `Tool(fn, max_retries=10)` at attach time
  (`runtime/packs.py:toolset_for`, the 2026-08-18 incident fix) — the one
  tool `mcp_toolsets_for` attaches for gated MCP calls was handed to its
  `FunctionToolset` bare, so a second bad draft against it would fail the
  whole session exactly like the original incident. A new source-walk guard
  (`tests/test_propose_max_retries.py`) fails the suite if any `propose_*`
  function reaches a `FunctionToolset(...)` literal unwrapped, on this path
  or a future one.
- **`propose_jira_update` is gone.** The alias was renamed to `propose_action`
  in 2026-08-16, dropped from every pack in 2026-08-21, and had carried no
  behavior since — it existed only because a test asserted every name in
  `ADVISORY_DEFERRAL_TOOLS` resolved to a real tool. The function, that set's
  entry and every other live reference are removed; the resume-compat path
  (old parked sessions still classify and resume under the dropped name) is
  untouched, since it was always tool-call-id-based and never called the
  function.
- **The roster docstring stopped naming a count that rots.** `SEED` is called
  "the founding roster," not "the founding five" — it has held eight rows for
  a while.
- **Two root-owned `.kube/` caches, fixed at the source.** `cc-backup.service`
  and `cc-update.service` run `kubectl` as root with no `HOME`; without a cache
  directory, kubectl's discovery cache resolves the relative default
  `.kube/cache` against whatever the working directory happens to be (the
  checkout for `cc-backup.service`, systemd's default `/` for
  `cc-update.service`) and lands root-owned there. Both units now set
  `CacheDirectory=cc-kube` and `KUBECACHEDIR=/var/cache/cc-kube`. `_bmad/` and
  `.claude/skills/bmad-*/` (local tooling) and `.kube/` (this cache, if it's
  already there) are now gitignored too.
- **`deploy/pi/` gets a README saying which of its files are still live.**
  Several comments called the whole directory "the superseded compose
  stack," but `deploy/k3s/` still reads `deploy/pi/.env` (secrets),
  `deploy/pi/litellm/` (the live routing policy) and `deploy/pi/graphiti/`
  (the image build context) directly, and installs `deploy/pi/cc-nerve.service`
  as the live cockpit unit. Only the compose stack, the old `cc-uvicorn`
  unit and the old `backup.sh` are actually retired.
- **`docs/DESIGN.md` gets a founding-design banner** pointing at the living
  `docs/ARCHITECTURE.md` being written, plus corrections (marked "corrected
  2026-09-20") to statements the code no longer matches: a mail body IS
  persisted (fetched once, converted, stored in `work_item.payload`, not
  re-fetched); n8n is the email/calendar façade, not "mutation credentials"
  generally — Jira is a native client; the local-serving/embedding spec's
  Units 2–4 are built (Unit 1 was replaced by `llama-swap` instead of the
  specced router mode); the adaptive-routing spec's fallback declarations
  are applied but `fallbacks: {}` by operator decision, so nothing actually
  falls back; the deploy-refactor spec gets its missing row (D1+D2 shipped
  as v2.22.0, D3 partial, D4 not started); and the graph-inspection row no
  longer calls curation writes a deferred increment — they shipped
  2026-08-15, as a closed write set, not through the proposal gate. Two
  other design records get short corrected-status notes for the same
  reason: the MCP-sandbox research doc no longer says "not yet built," and
  the graph-inspection spec gets a pointer at its own as-built correction.
- **`.claude/skills/cc-test-sweep/SKILL.md` no longer teaches a hardcoded
  approver name as a permanent accepted risk.** The approve endpoint's
  actor is derived from `CC_OPERATOR_NAME` (fixed 2026-08-21) — the real,
  still-true finding is that provenance does not distinguish an operator
  click from any other caller reaching the endpoint.
- **Two more one-off scripts documented, four removed.**
  `requeue_invalidation_rows_2026_09_15.py` and
  `delete_duplicate_episodes_2026_09_15.py` get rows in
  `scripts/oneoff/README.md`; the four scripts the README already marked
  spent (`replay_cancelled_reject_resume.py`,
  `arm_orphaned_resumes_2026_08_15.py`, `recommit_lost_private_episodes.py`,
  `clear_and_requeue_inbox_2026_08_16.py`) are deleted — their rows stay,
  marked "removed 2026-09-20 — in git history."
- **`.env.example` documents `CC_TTS_VOICE` and `CC_N8N_JIRA_URL`**, neither
  of which was declared before.

**Operator note:** after applying this release, delete the stray root-owned
`.kube/` directory in the checkout once (`sudo rm -rf .kube/`) — it predates
this release's fix and will not clean itself up.

## 2026-09-19 — v2.38.1: a fact's window is read from words, so say the words and check the read

The operator's follow-up to v2.38.0: does the law cover both the start and
the end, and can either be unbounded? On a fact, yes — Graphiti reads each
relationship's `valid_at` / `invalid_at` from the sentence that states it,
and null on either side means unbounded. An episode has no window of its
own, only the reference time v2.38.0 made mandatory, and Graphiti offers no
per-fact date input (its direct `add_triplet` takes none). So the honest
design is: write the dates the extractor keys on, and verify what it read.

- **The graph-propose pack names the phrasings.** `since <date>` for a
  start; `until` / `through` / `ended on <date>` for an end; `from … until …`
  for both; an outright end-state sentence for something that stopped; full
  dates over month names; one sentence per claim so each window binds to its
  own fact. It says plainly that a present-tense claim with no date is dated
  to the reference time — right for "true as of the source", wrong when the
  source says it started earlier — and that a start the source omits is
  written into the claim as not stated, never guessed.
- **The auditor checks every window against the text.** The judgment prompt
  now shows the episode's reference time and asks, fact by fact, whether the
  window carries the start or end the approved text states — flagging a fact
  dated to the reference time when the text gives an earlier start, and a
  fact with no end when the text says it ceased, while a dateless
  present-tense claim on the reference time is correct and not flagged. The
  built-in charter says the same; the prompt is the seam a charter edit
  cannot remove. Flags route to the curator as before.
- **The operator's hand obeys the same law.** `graph.create_edge` now
  requires `valid_at`, with the literal `unbounded` as the explicit spelling
  for "the text gives no start" (the Executor maps it to null); the writer
  stores a None start as null instead of the creation instant, so the
  cockpit's "new relationship" form — which gained a "valid from" date
  field — records exactly what was given and nothing more. The curator's
  pack and profile carry the new wording.

Not built, by decision after discussion: an auto-approved repair lane for
plain date mismatches. The judge stays a judge; repairs stay proposals.

## 2026-09-19 — v2.38.0: an episode's time is stated, never assumed

Reviewing the Verify tab, the operator noticed that most facts' "valid from"
dates matched the day they were entered, not the dates in the episodes. The
live graph agreed: of 2,739 relationship edges, 1,194 (44%) carried a
`valid_at` within half an hour of their own ingestion. Two causes, one
upstream and one ours. Graphiti's extractor anchors every present-tense fact
to the episode's *reference time*, and the deployed MCP server (1.0.2)
hard-coded that to the moment it processed the episode — its `add_memory`
had no parameter for anything else. And Central Command never tried to send
one. The operator's rule for the fix: the agent determines the time from the
source material, the operator approves it, and Graphiti is never left to
assume it — no exceptions.

- **`graph.add_episode` requires `reference_time`** — the ISO-8601 instant
  the source material is from (the mail's sent date, the issue event, the
  moment the operator said it). It joins `name`, `episode_body` and `scope`
  in the one shared argument spec, so the runtime hands a draft without it
  back to the model and the Executor refuses it before any action runs. The
  Executor also refuses anything that is not a real instant ("today" is the
  assumption in different clothes) and normalises what it accepts to UTC.
  The graph-propose pack states the argument and where it comes from; the
  capability registry lists it; the demo model's fixtures carry it; the
  reflection path supplies the session's close time in code, since the
  transcript is the source there and its time is a fact the code holds.
- **The Graphiti client has no default for it** and sends it on every
  `add_memory` call. A keyword-only parameter with no default is the
  mechanical form of "never assumed".
- **The Graphiti MCP server moves from 1.0.2 to 1.1.0** (graphiti-core
  0.28.2 → 0.30.1, the newest published image), because 1.1.0's `add_memory`
  accepts `reference_time`. Verified end to end against a scratch Neo4j
  before release: a present-tense episode sent with a 2024-03-01 reference
  time produced edges valid from 2024-03-01, created on the day of the test.
  Upstream research found no schema or index migration between the two
  cores, no Neo4j version change, and no config key removed; one new key
  (`structured_output_mode`) affects only a client this deployment does not
  use. The base image already ships the Anthropic SDK, so the build's only
  PyPI install layer is gone.
- **Two 1.1.0 behaviour changes are handled by patches.** The server now
  selects graphiti-core's chat-completions client for any LLM URL that is
  not api.openai.com — and a plain chat call to the bridged `graphiti-llm`
  alias sends `chat_completions/<model>` upstream, which llama-swap answers
  with 404 (measured). `cc-openai-client-switch.patch` adds
  `GRAPHITI_OPENAI_CLIENT`: `responses` (set in both profiles) keeps the
  Responses-API client the bridge exists for. The server also builds its own
  cross-encoder from the provider config now, so `cc-rerank-client.patch`
  was rewritten to wrap that pick instead of racing it (the old hunks would
  have passed `cross_encoder` twice). The two upstream patches (1729
  invalidation scope, 1666 reasoning-first dedupe) apply to 0.30.1 unchanged;
  both PRs remain open upstream.
- **`LLM_API_URL` is load-bearing now.** 1.0.2 ignored the config's llm
  `api_url`; 1.1.0 passes it as the client's base URL. Both profiles set it
  explicitly and the "decorative" comments are gone.
- The single profile's image manifest locks `1.1.0-standalone` by digest
  (constraint series `1.1`); the resolver's self-test covers the new series.
  The local image tag `cc-graphiti:1.0.2-anthropic` is deliberately
  unchanged — it is a build identifier referenced from the Deployment, the
  updater, both setup scripts and verify.sh, and renaming it buys nothing.

Existing edges keep their dates; the curator fixes specific ones the operator
flags. The review flag `episodes-carry-their-time` (a body with no dates in
its words) stays — it is about the claims' own dates, which the extractor
still reads from the text. Follow-ups noted, not done: graphiti-core 0.30.2
(two multi-group concurrency fixes; the 1.1.0 image pins 0.30.1), and
retiring the Responses bridge in favour of an un-bridged alias plus the
generic client, which is a LiteLLM registration change with its own gates.

## 2026-09-19 — v2.37.14: the instructions load where they apply

`CLAUDE.md` had grown to about 5,650 words, all of it accurate and all of it
loaded into every agent session — a Graphiti invalidation rule charged to a
session fixing a cron dialog. Nothing was reworded; the file was split by
where each rule applies.

- **`AGENTS.md` is the always-loaded file** (about 2,050 words): a small
  managed block (orientation, policy, where things are, running and
  verifying), the Architecture section, and the 22 governance bite marks a
  session can break from anywhere — proposals, the approval gate, charters,
  the event log, the schema, the sandbox. `CLAUDE.md` is now `@AGENTS.md`,
  because Claude Code reads an `AGENTS.md` on its own only when no
  `CLAUDE.md` exists.
- **Subtree bite marks moved VERBATIM to `.claude/rules/`** — `graph`,
  `deploy-k3s`, `deploy-single`, `models`, `cockpit`, `integrations`,
  `runtime-resilience`, `tests` — each with `paths:` frontmatter, so it loads
  when an agent reads a matching file: before the edit it guards, and never
  in a session that does not go there. New bite marks go in the matching
  rules file, or outside the block markers in `AGENTS.md`; the block itself
  is regenerated by `bmad-project-context`.
- **Two governance rules get the guard they never had**
  (`tests/test_agent_construction_guards.py`): no `Agent(...,
  instructions=...)` — a resume would run under today's charter, not the one
  it proposed under — and no `approval_required`, which would run the
  approved write inside the runtime tier. Source walks, the same shape as
  `test_proposal_created.py`. There is no CI, so the rules keep their lines.
- The stored "Repo layout" tree and the feature inventory are gone (an agent
  reads both more accurately first-hand); the policy facts the tree carried —
  never edit `docs/vendor/`, `servers/` arrives only by approved sync — moved
  into the block. `tests/test_setup_phase_docs.py` now pins the phase list in
  `.claude/rules/deploy-single.md`, and `deploy/k3s/README.md` no longer
  points at a `CLAUDE.md` section that left the public tree in v2.17.2.

## 2026-09-19 — v2.37.13: a mail body is converted, not tag-stripped

Two airline confirmations killed ten triage runs — five attempts each, all
context overflows. The mails held about 2,400 tokens of content. The prompt
held 313,000 characters, 96% of them whitespace.

- **HTML mail goes through a real converter** (`ingest/mailtext.py`,
  inscriptis). The old path was a tag regex, which keeps everything that is
  not a tag: the whole `<style>` sheet, undecoded `&zwnj;&nbsp;` preheader
  padding, and the indentation of every nested layout table. Measured on 39
  real messages: 124k tokens before, 41k after, no fact lost; a table row
  stays one line ("Depart: … | Arrive: …"). Markdown converters were tried
  and cost 5-8x MORE than plain text on mail (layout-table pipes, tracking
  URLs); article extractors deleted receipts outright.
- **The HTML part wins over text/plain.** The plain part of marketing mail is
  mostly raw tracking URLs — 6x the tokens of the converted HTML over the
  mails that carried both. When only a plain part exists, URLs longer than 80
  characters are cut to their host. Link targets are dropped from HTML;
  unsubscribe was always derived from the message headers, never the body.
- **Text a reader cannot see is not text.** Elements hidden by inline
  `display:none`, `visibility:hidden`, or a zero `font-size` / `max-height` /
  `opacity` are removed before conversion — the documented injection vector
  against mail summarisers, and one no converter covers on its own. Colour
  tricks are not detected.
- **`mail_read` and the hand-fed RFC-822 path use the same function.**
  `mail_read` on an unenrolled message read `body_text or snippet` and never
  the HTML; `parse_email` handed a single-part `text/html` mail to the agent
  as raw markup.
- **The first prompt is bounded**, at three tool-result ceilings (~30% of the
  smallest input window), with an honest marker. It was outside every window
  guard — `clip_tool_results` only cuts tool returns. `payload.text` stays
  whole, so quotes are still checked against the full record.
- **A context overflow parks FAILED on the first attempt.** The verdict is
  decided by the input and a retry re-sends the same input. Matched on the
  proxy's own words (`ContextWindowExceededError`), not on pydantic-ai's
  output-cap message, which a retry CAN change.
- New pinned dependency: `inscriptis==2.7.4` (Apache-2.0, pure Python over
  the already-locked lxml and requests). A mirrored install needs it served.

After applying: reopen the two FAILED "Flight Confirmation" items. Rows
hydrated before this release keep their old text; refs-only backlog rows are
converted when they are claimed.

## 2026-09-19 — v2.37.12: a gateway 403 is "come back later"

- **HTTP 403 from the model gateway is classified TRANSIENT**, so a task
  whose first model turn meets it is parked and re-run on the existing
  backoff (1, 2, 4 minutes…) instead of landing FAILED on the spot. A
  gateway's edge firewall (Vercel in front of Kilo.ai) denies a whole
  egress IP for about six minutes with a bare 403 — seven maintenance tasks
  died that way in one day, each before its first turn — and the retry
  window outlasts the deny. A genuinely revoked key still fails, through
  retry exhaustion, a few minutes later and still loudly; 401 stays
  semantic because no credential appears by waiting.

## 2026-09-19 — v2.37.11: an unhealthy model is a finding, and a schedule fires once at a time

Found by the first two v2.37.9 discovery passes, which still failed the same way.

- **A single-alias health check that comes back 503 is READ, not raised.**
  The proxy answers 503 whenever no checked endpoint is healthy — for one
  alias, that is exactly "this model is down" — with the report in the body.
  `check_model_health` raised on it, so every unhealthy managed model has
  been landing in the tick's `errors` (the `health:<alias>` chips) and never
  in the agent's UNHEALTHY list; the maintenance task had nothing to fix.
  A 503 whose body is not the report is still a proxy failure.
- **One firing per schedule at a time.** Two run-now presses two seconds
  apart ran the discovery sweep twice concurrently, doubling its provider
  requests; the second press now returns `skipped: already running`.
- **`health_batch` defaults to 15, down from 40**, sized to the one
  published budget we know of: Kilo.ai allows 200 requests per hour per IP
  on free models, shared by every Kilo call this host makes — the manager's
  own turns, the capability probes and a failing probe's retries included —
  and the ban hits the whole IP, catalog fetch and all.

## 2026-09-19 — v2.37.10: a rollback retires the success it undid

- **`update.sh rollback` rewrites the cockpit's status record to
  `rolled_back`.** The record is durable and the dialog reads "success for
  the offered version" as *Update Complete*, hiding Apply. After a rollback
  the undone version is exactly what gets offered again — so from the cockpit
  it could never be re-applied. Found on the Windows testbed by rolling a
  test build back while the real release of the same number was published.

## 2026-09-19 — v2.37.9: the health walk stops getting the whole gateway banned

- **The discovery pass health-checks at most `health_batch` managed
  deployments PER CREDENTIAL per tick (default 40), rotating** through the
  credential's fleet from where the last tick stopped
  (`autodiscovery_health_cursor` app setting), so every alias is still
  reached over a few nights. One probe per deployment is one request at the
  provider, and 282 of them in ten minutes got the egress IP banned by a
  gateway's edge for ~2 hours — which then failed that credential's catalog
  fetch AND the maintenance task's own model, twice in one night. A
  LiteLLM-side rpm limit is not the lever: it is per deployment, the proxy's
  `/health` calls the provider past the router, and a limit refuses rather
  than paces. The maintenance brief now says a fix is verified by a LATER
  pass, not necessarily the next one. `tests/test_heartbeat.py` walks three
  ticks over two credentials and asserts the windows and the wrap.

## 2026-09-19 — v2.37.8: the by-hand suite is green on Windows too

Second pass of the unattended Windows install, after v2.37.7 was applied
through `update.sh`.

- **`tests/test_version_file.py` reads its files as UTF-8.** `setup.sh` exports
  `PYTHONUTF8=1`, so the `test` phase passed — but the phase skips while the
  API is healthy and names `python -m pytest -q` as the by-hand gate, and there
  cp1252 mangled the heading's em dash.
- **The EA report's boundary test takes its boundary from the database's
  clock** — the rows it is compared with carry that clock, and a podman
  machine a few milliseconds ahead of Windows put the "before" event inside
  the window (the intermittent failure of the first pass; same cause as
  v2.37.7's verification-row age).
- `.gitignore` covers `uv.lock` and `NUL`: on Windows `uv run` writes the
  former at the root, and podman hands Git's MSYS ssh
  `UserKnownHostsFile=NUL`, which creates a literal file of that name in the
  deployment tree.

## 2026-09-19 — v2.37.7: a headless boot leaves the name to the cockpit

Found by a clean Windows single-node install driven end to end with nobody at
the keyboard.

- **The podman `boot` phase no longer gates a headless run on
  `CC_OPERATOR_NAME`.** v2.37.0 moved the question into the cockpit and removed
  the k3s gate, but this driver still exited 3 without a name — so on the
  single-node profile the API never started unnamed and the cockpit's first-run
  prompt could not appear. A terminal is still asked in place; a headless run
  passes with a note and the agents say "the operator" until the cockpit is
  answered.
- **A verification row's age is never negative.** `created_at` is the
  database's clock and "now" is the host's; a podman machine's clock a few
  milliseconds ahead of Windows made a fresh row's age negative, so an absence
  past a zero deadline read `waiting` instead of `resubmitted`.
- **The demo's "your move" text names the cockpit port**, like the USERACTION
  line above it — it pointed at the API's port, which serves the static build
  without the cockpit server's routes.
- `tests/test_graph_bolt_unit.py` runs a systemd unit's `/bin/sh` line and is
  skipped on Windows, where it could only fail.

## 2026-09-19 — v2.37.6: the update dialog reads the record for THIS target

- **A previous run's success is not this update's completion.** The update
  status record is durable and belongs to whichever run was last; the dialog
  read any `success` as done, opened as "Update Complete — vNEXT is
  running" with only a Close button, and so hid "Apply update now" for every
  update after the first successful one (2026-09-18: v2.37.5 offered,
  v2.37.4's record shown as its completion). The dialog now treats the
  record as this update's only when its `target` is the version offered,
  the same comparison the staging gate beside it already made.

## 2026-09-19 — v2.37.5: the gateway re-parses what the tool accepted

- **A stringified `proposal` parses on the decision resume too.** v2.37.2
  taught the propose_* tools to load a `proposal` handed over as JSON text;
  the gateway re-parses the PERSISTED tool call on every decision resume
  through `proposal_from_call`, which only loaded a string at the top level,
  not one nested under `proposal`. The first redraft in that shape died
  inside a detached resume ("Task exception was never retrieved") and left
  its session AWAITING_HUMAN over a proposal that was never parked — the
  orphan shape the resume sweep's first worklist exists for, so it converges
  on the next sweep once this is applied.

## 2026-09-18 — v2.37.4: the estimate learns its density from the proxy's own count

The v2.36.0 overflow guard estimated at a fixed 3 chars per token and never
tripped: a turn that opened eleven 8k-character emails read as 65% of the
window and the proxy rejected it (one more dead session after the fix,
2026-09-18). The proxy counts the exact bytes sent, tool schemas included,
and reports them in every response — `WindowedModel` now records that count
per model (`record_density`, clamped, one measurement replaces the guess),
and the estimate, the overflow guard and the tool-result ceiling use the
measured density from the first response on.

## 2026-09-18 — v2.37.3: the bolt relay's second socat had no address

`cc-graph-bolt.service` (v2.36.1) relays 127.0.0.1:7474 and :7687 to the
Neo4j ClusterIP with two `socat` processes from one shell line: `IP=$(…) &&
[ -n "$IP" ] && echo … && socat …7474… & exec socat …7687…`. In sh, `A && B
& C` is `(A && B) & C` — the lookup, the guard and the 7474 relay all ran in
the backgrounded subshell, and the `exec`'d 7687 relay started with `$IP`
empty: `socat … E getaddrinfo("", "NULL")`, the unit restarting every five
seconds, and every bolt client on the anchor node (the Graph panel, the
verify sweep) seeing "closed with incomplete handshake response". Browser on
7474 worked, which is how it hid.

The line had never actually run before: the anchor node had no `socat`, so
the unit died at `exec` with exit 127 from the moment v2.36.1 was applied —
8,743 restarts over two days — and the updater's install-if-missing step is
gated on the unit file being in the release diff, which it was not on the
run that first needed it. Fixed the shell line (`;` before the background
relay, so the address is set in the shell that execs) and added
`tests/test_graph_bolt_unit.py`, which runs the ExecStart line under stubbed
`k3s` and `socat` and asserts both relays receive the address. This release
changes the unit file, so the updater installs `socat` and restarts the
relay.

## 2026-09-18 — v2.37.2: a dead summary degrades to the clip, and a 404 is not an outage

Investigation of one afternoon of litellm-manager errors on a 318-model
autodiscovery batch. Six seams, each traced to a row on the event log.

- **Compaction that fails falls through to the clip, never to raw history.**
  The context summary is one model call; when the session's reasoning model
  spent its whole output cap thinking, the summarizer raised and
  `prepare_window`'s outer guard sent the RAW 600k-token record — the one
  request guaranteed not to fit (proxy 400, session and task failed). The
  summary call is now guarded on its own: no summary, trimmed window, overflow
  clip as before.
- **The transient sniff no longer matches "429" inside an id.** A 404
  ("Model 0e6dc227-…-34292af47192 not found") classified as transient because
  the uuid contained the digits, so every phantom-id update was retried five
  times as a dependency outage and then promoted to a question. The status
  code now matches as a token.
- **An exhaustion notice is acknowledged, not resumed.** The question the
  retry budget promotes carries no `tool_call_id` because nothing is paused
  on it; answering routed through `resume_with_answer`, which raised "not
  paused on a question" and emitted `task.run_failed`. Only a question an
  agent asked (one with a `tool_call_id`) resumes a run.
- **`litellm_list_models` takes a `name` filter.** The unfiltered list did not
  fit the tool ceiling at 318 models; an agent that could not find its own row
  in the truncated text invented a model_id (seven sessions, one re-proposing
  the same phantom id three times). The docstring now says to read the id
  here, never guess it.
- **A stringified `proposal` parses.** kilo-auto/free hands the nested object
  over as JSON text; pydantic rejected it as "Input should be an object" in 19
  sessions in a week, one exhausting all ten retries. A `BeforeValidator` on
  every propose_* tool's `proposal` parameter loads the text; the wire schema
  is unchanged and non-JSON text is still a validation error.
- **Context pressure is measured against the session's model.** A 256k-window
  session was reporting 140% of the 81k cc-default window.

Not fixed here, by decision: the litellm-manager's model declares a 10000
max_output_tokens and routinely spends it reasoning (30 failed resumes a
day). That is a per-model declaration on the proxy, probed and set by the
operator, not a code change.

## 2026-09-18 — v2.37.1: the logon entry needs no elevation

`schtasks /create … /sc onlogon` is "Access is denied" from a shell that is
not elevated — which is what an operator's Git Bash usually is (and what the
v2.36.7 boot phase ran under on the Windows box). The boot phase now falls
back to the user's Startup folder (`cc-boot.cmd`, same moment, no
privilege; a console window while boot runs) and says which of the two it
registered. Proven on the box: the logon trigger fired at the next boot and
the task's wrapper brought the API and the cockpit back.
## 2026-09-18 — v2.37.0: onboarding happens in the product, and a fresh install starts live

- **The operator's name is asked by the cockpit, not by Claude Code.** While
  the server still reads the unnamed default, the cockpit shows a first-run
  prompt bar; the answer lands as the `operator_name` app setting through a
  new `operator.name.set` RPC and applies to the live settings at once (the
  graph naming rule and the provenance slug read it live). `CC_OPERATOR_NAME`
  stays the env fallback and the podman `boot` phase still asks on a
  terminal. Charters rendered at an earlier hire keep "the operator" until
  coached — the five startup template hires, if the name comes after first
  boot.
- **The team tour asks about the operator's world.** The EA's host brief
  gains step 1b — work environment, the team (full name, role, reporting
  line, expertise, load), working preferences — recorded as
  `graph.add_episode` proposals the operator approves, one per topic and one
  per person. This replaces the setup-time interview: its sections are gone
  from the /setup skill and `scripts/onboard_episode.py` is deleted. The
  2026-08-21 reason for interviewing before first boot was weaker than
  recorded: founders render the name placeholder on read until coached, and
  the tour spec had already ratified gate-mediated recording of the
  operator's own words.
- **The k3s driver no longer holds first boot.** `cc-uvicorn` is enabled and
  started in the `app` phase with the other units; the first-boot USERACTION
  gate is gone.
- **A fresh install runs the executor `live`.** Both drivers stop overriding a
  new `.env` to `dry_run`, and the k3s unit's `Environment=CC_EXECUTOR_MODE`
  pin is removed with the systemd drop-in it required. The flag itself stays
  (and the cockpit still banners it). `dry_run` is one line that no-ops
  every capability, internal ones included, and its record was only
  incidents: a tour whose episodes evaporated, a day of approvals nobody knew
  were simulated, forty minutes of production running dry after a rename.
  The approval gate is the safety; the feed, the drain and every schedule
  still ship off. `verify.sh --clean-install` now asserts the running API is
  live, and the go-live checklist loses its executor item.
- **The demo performs a real write.** It feeds
  `fixtures/emails/007-ownership-change.eml`, a knowledge-only email whose
  proposal is a graph episode the Executor performs against the local graph —
  the invoice fixture named a Jira issue no fresh install has. A `work.failed`
  event after the approval now fails the phase instead of reading as a
  rejection.

## 2026-09-18 — v2.36.7: the API and cockpit come back at logon, and the update dialog notices success

- **A logon scheduled task re-runs `./setup.sh boot` on Windows.** podman-restart
  brings the containers back after a reboot; the API and the cockpit server are
  host processes and nothing brought them back. The boot phase registers
  `cc-boot` (the mechanism the podman machine itself starts with); boot is
  idempotent, so a process that already answers is left alone.
- **The update dialog notices success.** After the runner reported healthy, the
  header still offered the old version and Apply stayed enabled — a second
  click would have re-applied the same version. The title, description and
  button change, and the version badge refreshes.
- **The demo phase exits 0 once the decision is taken in the same run** — the
  gate's counted USERACTION no longer turns a completed install into
  "stopped for your action".

## 2026-09-18 — v2.36.6: containers come back on a rootless machine, and staging outlives a fetch

Two reboots and one cockpit-driven update on the Windows box, after v2.36.5.

- **`podman-restart` is the USER unit on a podman machine.** The machine's
  containers are rootless, so the system unit v2.36.4 enabled restarted
  nothing after a reboot; and `systemctl --user enable` is "Access denied"
  there because the machine's `~/.config/systemd` is root-owned. The stack
  phase enables it with `--global` (and starts it) — every container was
  back, healthy, within a minute of the next boot with nothing started by
  hand.
- **The cockpit's update proxy streams over `node:http` with no timeout.**
  The upload reached the API and staging began, then undici's fetch gave up
  on response headers at 300 s ("gateway unreachable: fetch failed") while
  the API went on staging.
- **The API's `update.sh` ceiling is an hour, not ten minutes.** A 600 s
  `subprocess.run` timeout killed the stage after the import of a 270 MB zip
  (~13 minutes on that box: `unzip` and `tar` over docs/vendor's thousands
  of small files) — the import committed, no plan was written.

## 2026-09-18 — v2.36.5: the cockpit's update routes, and a Windows proxy is three seams

The v2.27.3 → v2.36.4 update ran on the Windows box through
`deploy/single/update.sh`, then the cockpit came up on the Node server for
the first time on that profile — and its Updates panel said "Up to date" at
v2.27.3 while v2.36.4 was published, and Update from file answered 413.

- **The Node server proxies the update routes on the single-node profile.**
  On k3s it owns `/api/update/*` and `/api/version/check` (root helper units,
  local git tags); on the single-node profile the FastAPI app owns them
  (`update.sh` through a detached runner, upload from file). With
  `CC_UPDATE_BACKEND=api` in `web/.env` — written by the boot phase — the
  five routes forward to the gateway, body streamed, mounted before the
  `/api/*` body limit so a release zip is not a 413 (`routes/cc-update-proxy.ts`).
- **Git's bash is found from `Git/cmd` as well as `Git/mingw64/bin`.** The
  resolver only tried the two-level form, so an API launched from cmd,
  PowerShell or a service spawned WSL's bash for `update.sh`.
- **A proxy on Windows is three seams, and preflight checks all three.** Git
  for Windows' curl is schannel-only: it ignores `CURL_CA_BUNDLE` and it
  checks revocation, which an intercepting proxy cannot answer
  (`CRYPT_E_REVOCATION_OFFLINE`). So the CA must be in the Windows Root store
  (`ca-windows-store` names the `certutil` command), `setup.sh` writes a
  setup-owned `.curlrc` (`ssl-revoke-best-effort`, via `CURL_HOME`), and the
  podman MACHINE — a second host with its own egress — must carry the proxy
  at start and the CA in its anchors (`machine-egress`, `machine-ca`). With a
  dead host proxy, pulls went DIRECT and fetch passed; the resolver's blind
  path now names curl's error and says whose egress it used. `deploy/AIRGAP.md`
  states the Windows contract.
- **A CRLF `images.txt` survives the merge that fixes it.** The `.gitattributes`
  that pins LF lands in the same merge, so the working file stayed CRLF and
  the resolver read a blank line as a one-column row. The resolver strips CR.
- **`update.sh init` moves a clone checked out at a tag onto `local`.** It
  created the branch at that very commit and then WARNed that HEAD was
  detached; apply would have refused.
- **Boot polls the roster** instead of sampling it once right after
  `/health` — v2.36.4's startup hires after the health endpoint answers.
- The cockpit server's `cockpit.log`/`cockpit.pid` and the setup-owned
  `.curl/` are ignored.

Three defects from the first full cockpit walk on that box (every view,
every control, Playwright-driven):

- **Bulk-dismiss preview on an install without n8n was a 500** plus three
  "Exception in ASGI application" toasts: the email façade client let httpx's
  `ConnectError` through. It is an `EmailFacadeError` now, so the route
  answers a 400 that names the façade URL.
- **The New-task assignee picker offered agents the backend then 422s.** The
  API sends `taskable_agents` with every task list (roster truth, D24); the
  Node kanban route dropped it and the dialog built its list from sessions.
  It rides through as `taskableAgents` and the picker filters on it (a Node
  test pins the pass-through).
- **The long skill dialogs scroll** (`max-h-[calc(100dvh-2rem)]`, the
  agents dialogs' pattern) — Add document's Save button sat below the fold on
  a short viewport.

## 2026-09-18 — v2.36.4: a Windows install is measured, not assumed

The single-node profile's first end-to-end run on a Windows 10 box (Git Bash
+ podman machine, 2026-09-17) found four things the Linux runs never could.
Every one is a seam the real target — a Windows Podman Desktop box behind
enterprise mirrors — will hit on day one.

- **Every text file is LF.** Root `.gitattributes` pinned only `*.sh`, `*.tmpl`
  and `*.sql`, so under `core.autocrlf=true` `images.txt`, `env.example`,
  `compose.yaml`, `models.json` and `requirements.lock` all checked out CRLF
  and the resolver refused `images.txt` ("expected 6 columns"). Now
  `* text=auto eol=lf` (web/ already had its own).
- **`localhost` is gone from every config default.** Windows resolves it to
  `::1` first and the podman machine publishes IPv4 only, so each Postgres
  connection cost 2.1 s (35 tests in 25 minutes). `.env.example` already said
  127.0.0.1; a minimal or hand-made `.env` fell to the code default.
  `config.py` now defaults postgres, LiteLLM, Graphiti and the n8n façades to
  127.0.0.1 — 0.06 s per connection, measured.
- **A probe timeout is a seam, not a verdict.** `discover-llm.sh` and
  `verify.sh` hard-coded `--max-time 60`; a shared backend that queues
  requests (a `--parallel 1` llama-server serving another deployment) read as
  "the alias row is wrong" three runs in a row. `CC_PROBE_TIMEOUT` (default
  300) governs both, and the LiteLLM gate text names curl's 28.
- **Containers come back after a host reboot.** `restart: always` is
  honoured by `podman-restart.service`, which a podman machine ships
  disabled — every container sat Exited after the first reboot. The stack
  phase now enables it inside the machine (`restart-on-boot`; a system
  podman has no machine and skips).

- **The boot phase starts the cockpit server.** The SPA uvicorn serves from
  `web/dist` is not the cockpit: every panel is a route or a WebSocket proxy
  the Node server in `web/server-dist` owns (the k3s `cc-nerve` unit), and
  without it the cockpit sat at CONNECTING behind a wall of 404s. `boot` now
  writes `web/.env` (`PORT`, `GATEWAY_URL` → the API) on first run and starts
  the server detached on `CC_COCKPIT_PORT` (3080); the demo gate and README
  point there. Proven on the box: enrol → triage → durable pause → cockpit
  Approve → dry-run execution with provenance.
- **`./setup.sh stop` proves the ports are free.** Under Git Bash `kill`
  reports success against a native Windows process it never signalled, so
  "sent TERM" left the API running and the next `boot` adopted the stale
  process (old `.env`, no key). Stop now TERMs the pid file, waits, and if
  the port still answers kills the listener (`taskkill` by port on Windows)
  — or FAILs, never claims.
- **`get_kv`/`set_kv` strip a trailing CR.** A fresh `.env` copied from a
  CRLF `.env.example` made `CC_LLM_API_KEY=` read as `"\r"` — "already set",
  no key minted, and the API refused every run with
  `LLMProviderNotConfigured`. Belt to the `.gitattributes` braces.
- **A dispatch step that outlives curl is in flight, not failed.** The demo's
  `POST /api/dispatch/step` awaits the whole triage; on a modest or shared
  backend it outlived the 30-second call, curl's 28 read as FAIL, and the
  proposal parked anyway. 28 now means "still running" and the proposal poll
  is the wait.
- **Tests no longer depend on the developer's `.env`** (a live key,
  `mcp_build_host`), on POSIX path separators, or on `bash` accepting a
  Windows path — the Windows run of the offline suite is what found the 20
  that did.

## 2026-09-18 — v2.36.3: a gateway catalog id is the whole model string

The litellm-manager registered `openai/gpt-5.6-sol` where the Kilo.ai catalog
id is `openai/gpt-5.6-sol` — dropping the vendor segment because it "repeated"
the format prefix — and `anthropic/claude-opus-5` where LiteLLM's native
Anthropic provider is not a gateway path at all. 14 of 121 registrations in
the first full autodiscovery pass; five 404'd on their add probe, the rest
routed on whatever the gateway aliased the bare name to.

- `skills/model-evaluation/references/registration-recipes.md` gains the
  rule with a table: `model = "openai/" + catalog_id`, vendor included;
  `openai/openai/…` looks wrong and is right. The add brief
  (`heartbeat/actions._add_brief`) states it inline, next to the catalog
  block the agent reads the id from.
## 2026-09-17 — v2.36.2: an approval executes once, and an update names the row it touched

Reviewing the first full Kilo.ai autodiscovery pass (318 single-model add
tasks): 8 proposals were approved and executed two to four times, 20 seconds
apart, leaving 11 duplicate deployments on the proxy and resuming the same
session two or three times in parallel — which is where the repeated
"declare the measured capabilities" and "add the document" proposals came
from. The gateway checked the status BEFORE the Executor ran and flipped it
to EXECUTED only after; an add's full capability probe keeps the Executor
busy 20–40 s, and every click inside that window passed the same check.

- `gateway.approve_and_execute` now CLAIMS the proposal atomically
  (`AWAITING_HUMAN`/`PROPOSED` → `EXECUTING`, `repo.claim_proposal_for_execution`)
  before anything runs — the status flip is the lock, the same idiom as the
  retry sweep's `claim_proposal_retry`. A second approve, or a reject, during
  execution is a 409. A crash that is not the Executor's verdict hands the
  claim back so the operator can decide again. `tests/test_approve_once.py`.
- `integrations/litellm.update_model` reports the model id it ADDRESSED.
  LiteLLM's `PATCH /model/{id}/update` answers with a `model_info.id` that is
  not the row's; the client preferred it, the agent read the phantom id from
  the execution result, targeted it (404, FAILED) and then wrote one model's
  measured flags onto another's row.

## 2026-09-17 — v2.36.1: a relay that cannot go stale, and a graph outage is a 503

The first Graph-panel read after every nightly backup was a 500 and a red
"Exception in ASGI application" toast (three mornings running). Neo4j
Community can only dump a STOPPED store, so the backup replaces the pod —
and `cc-graph-bolt` was a `kubectl port-forward`, which resolves `svc/neo4j`
to one pod at start, never re-resolves, and does not exit when that pod
dies: it errors on the NEXT client connection, hours later
(kubernetes/kubernetes#67059, kubernetes/kubectl#686 — unfixed since 2018).
`Restart=always` cannot cover a failure that arrives lazily.

- `deploy/k3s/cc-graph-bolt.service` is now a `socat` relay from
  127.0.0.1:7687/7474 to the Service's ClusterIP: a fresh upstream connection
  per client connection, with kube-proxy carrying the ClusterIP to whichever
  pod is current. Same unit name, same loopback-only contract, Neo4j stays
  ClusterIP-only. `socat` is a new anchor-node prerequisite: `setup.sh`
  preflight checks for it and `cc-update.sh` installs it when the unit
  changes, then restarts the relay (the one unit nothing else restarted).
- The API answers `neo4j.exceptions.ServiceUnavailable` with **503 "graph
  unavailable"** and `Retry-After: 10` from one app-level handler. The graph
  is legitimately down for about a minute every night; that is an expected
  state, not a traceback. `tests/test_graph_routes.py` pins it through the
  real app.

## 2026-09-16 — v2.36.0: a tool result is sized by the input window, and the operator has a name

Ten inbox-triage sessions died in one day with the proxy's 400
"context window exceeded" — daily since 2026-09-03. One turn had opened
four full marketing emails through `mail_read`; the tool-result clip never
fired because its ceiling was the OUTPUT cap × 4 (a million characters
against an 81920-token input window), and the working window's estimate at
4 chars/token called a 111k-token request half-full — mail tokenises at
about 2. Three seams:

- `_clip` now defaults to a share of the smallest input window the runtime
  has discovered (`context.tool_result_ceiling`), and `mail_read` caps the
  message body at 8000 characters on top — the agent reads siblings to
  classify a sender, not to quote them. Both cuts carry their marker.
- The estimate counts 3 characters per token; pressure and compaction fire
  earlier on prose and no longer late on mail.
- A request the estimate says would not fit is clipped before it is sent
  (every tool result down to a small share, head kept, marker appended,
  `session.context_overflow_clipped` emitted) instead of failing the
  session and re-running the same oversized read.

The Verify tab, once its invalidation noise was gone (v2.35.0), showed the
next thing: about half the "operator subscribed to X" episodes land with no
subscriber, because agents write "the operator" and the graph's Person type
refuses a role as a name — the extractor either drops the subject or spawns
a bare `operator` entity beside the real Person node (109 edges on one, 301
on the other). The graph-propose pack now tells agents to write the
configured operator name in every episode, and the Person type text in both
ontology files says a role mention resolves to that one named Person. The
one-time merge of the bare node into the named one is a curator proposal for
the operator to approve after this deploys.

Also: `cc-update.sh` never refreshed the three configmaps that
`make-secrets.sh` builds from files, so an ontology or LiteLLM config edit
in a release changed nothing in the cluster; it now re-applies the ones the
release touched and restarts their consumer.

## 2026-09-15 — v2.35.0: an invalidation is a fact that pre-dates the episode

The Verify tab filled with retirements that made no sense — 46 rows, 90
"invalidated" facts, and on audit only one of them was a fact an episode had
actually retired (and the curator had already reversed that one). Two
mechanisms, both in how `episode_delta` read Neo4j, not in what Graphiti
wrote:

- Graphiti stamps `expired_at = now` on a brand-new edge whenever the
  extractor supplied an `invalid_at` — a deadline, a "through <date>" range,
  a future date — unchanged from 0.28.2 to upstream main and asserted by
  upstream's own test. The reader took every `expired_at` as a retired
  existing fact, so an episode was reported as retiring a fact it had
  created a minute earlier (33 of 90). Now a fact must PRE-DATE the episode
  to count, and each entry carries when it was first known.
- The 30-minute attribution window credited one retirement to every episode
  ingested in the preceding half hour; with a backlog draining every 2-8
  minutes, each retirement appeared under 3-5 neighbouring rows (56 of 90).
  The window now closes when the next episode in the group begins.

The judge's rendering and the cockpit say what `window` attribution means
(timing, not a recorded link) and show when the retired fact was known.

Also in this release:

- The v2.34.0 re-submit fired on 13 episodes that were merely queued behind
  a 72-episode replay (the serial worker was 6.5 hours behind) and every one
  landed twice. The MCP server exposes no queue depth, so the absence
  deadline now stretches with the PENDING rows queued ahead in the group at
  the measured drain rate (15 min/episode), floor unchanged.
- `graph.delete_node` records the uuids of the edges it detached, not just a
  count — two edges a verification row had recorded vanished on 2026-09-01
  and nothing in Postgres named them until the delete's proposal was read
  by hand.
- Two one-off scripts for the operator to run after this deploys, dry-run by
  default: `scripts/oneoff/requeue_invalidation_rows_2026_09_15.py` sends
  the open invalidation rows back through the sweep under the new reader;
  `scripts/oneoff/delete_duplicate_episodes_2026_09_15.py` removes the 13
  duplicate Episodic nodes, re-pointing their provenance to the surviving
  copy and deleting no edges.

## 2026-09-15 — v2.34.0: an absent episode is re-submitted once before it is a finding

Graphiti acknowledges an approved episode the moment it is QUEUED, and that
queue lives in memory. Anything that stops the pod before extraction finishes
— the nightly Neo4j dump scales it to zero, a node reboot, an OOM — drops
every acked-but-unextracted episode without a trace, and an LLM-side failure
(a missing proxy alias, an exhausted retry) drops them one by one. The only
detector was the verify sweep's six-hour "episode never landed" finding,
which told the operator the episode was gone and offered nothing that could
bring it back: a curation re-check re-looks for the same marker, so a fix
task on a missing episode loops forever.

The sweep now recovers instead of reporting. When a PENDING row's episode is
absent past the ingestion deadline, the sweep re-sends the approved episode
byte-identical to the Executor's original send — same name, body, provenance
stamp and marker, read from the approved proposal (following `remediation_of`
back to the original for a re-check row) — stamps `resubmitted_at`, and the
settle/deadline clock restarts from there. Once only: a second absence parks
the row as before, with `mechanical.resubmitted` telling the operator the
system already tried. A row with no approved text on record (an unattributed
write) still parks on the first miss. `graph.verification.resubmitted` goes
on the log and counts as a material sweep outcome.

Additive schema: `graph_verification.resubmitted_at`. The Executor's
source-description stamp is now one shared composition
(`executor.episode_source_description`) so a replay cannot drift from the
original.

## 2026-09-14 — v2.33.3: a measured ceiling fills a blank, never overwrites a declaration

The capability probe's output-ceiling step asks for a million tokens and
reads the cap out of the refusal. A gateway that counts requested output
against its CONTEXT refuses with the context length and the request echoed
back — "requested about 1000008 tokens" — and the parser took the echo as
the ceiling. The discovery tick then handed the manager a "measured"
`max_output_tokens` of 1000008 for an alias whose hand-declared cap was
10000, with instructions to propose it verbatim. Approving it would have
restored the exact request shape v2.28.4 fixed. The tick re-probes that
alias every pass (its `mode`/`supports_*` are undeclared), so the trap was
regenerated on every run.

- **A context-length refusal is inconclusive** (`integrations/litellm.py`
  probe step 8): no request isolates the output cap on such an endpoint, so
  the result is "declare from the model card" — the same answer as when the
  million is accepted. Any number at or above what was asked for is the
  request echoed back, never a ceiling.
- **A measured `max_output_tokens`/`max_input_tokens` only fills a blank.**
  `suggested_model_info` never carries a ceiling over a declared one; the
  measurement stays visible in `observed`. One guard at the probe covers
  test-on-add, the discovery tick and the manager's tool.
- **A failed cap/window discovery is not cached** (`runtime/context.py`).
  `/model/info` unreachable at first sight used to pin "nobody said" — the
  deployment ceiling — on that alias for the life of the process, silently.
  Now the lookup answers with the default and the next run asks again; only
  a proxy answer is cached. Defensive: 25 requests on 2026-09-14 carried the
  ceiling after the cap was declared, and this is the candidate cause, not a
  proven one.

Operator follow-up on an instance: dismiss any pending `litellm.update_model`
carrying `max_output_tokens: 1000008`; after deploy, run discovery once and
approve the alias's `mode`/`supports_*` declaration so it stops re-qualifying,
then re-enable the discovery schedule.

## 2026-09-14 — v2.33.2: a resumed run that dies lands its task

LiteLLM was OOM-killed on the compute node: its bundled Prisma query engine
had grown to 5.3 GB over four days inside the pod's 6 GiB cap. Every agent
turn in flight for the ~40 s restart failed with a connection error. The
outage logic handled all of it — six queue items released with backoff,
four tasks retry-parked — except one: a task session the update hold had
stopped and the next process resumed. Its resume driver caught only "stopped
again" and "window exhausted"; the connection error escaped, `_run_live`
landed the SESSION failed, and the task sat IN_PROGRESS on a failed
transcript with no owner. The startup sweep could not see it (it lands tasks
whose session is still RUNNING).

- **`resume_stopped_session` and `continue_session` land the task when the
  run dies.** Transient → the same retry park a first run gets (a fresh run
  through the normal wrapper; the transcript stays on the failed session);
  semantic → FAILED with the reason. Orchestrator and conversation resumes
  are untouched — the orchestrator loop has its own failure protocol, and a
  conversation has no task. Guarded by `tests/test_stop_resume.py`.
- **LiteLLM spend logs get a retention period** (`deploy/pi/litellm/config.yaml`,
  30 days, cleanup at 04:00 after the backup). `LiteLLM_SpendLogs` had no
  retention and reached 577 MB in 16 days with prompts stored; LiteLLM's own
  guidance ties the query engine's high-water mark to its largest statements.
  The cockpit's usage panel reads the daily aggregate tables and is
  unaffected; the per-request prompt text in the proxy UI expires. The 6Gi
  cap stays as the backstop — this stretches the interval, it is not a
  promise the engine never grows.

Operator follow-up on an instance: the one stuck task from 2026-09-14 was
parked for retry by hand (the SQL the fixed code would have run). The new
proxy config is applied by the updater's ConfigMap step; the retention job
starts on the proxy's next start.

## 2026-09-14 — v2.33.1: the spend repair sets daily rows from the log, not by delta

Running v2.33.0's `repair_spend_prices.py` left the Usage panel at
−$77,405. The log rows and the running totals came out exact ($0.25
all-time), but the daily aggregates did not: LiteLLM keeps a SEPARATE daily
row per model for its failed requests (no provider, no endpoint, spend 0),
the script keyed its daily deltas without the provider, and each delta
landed on both rows.

- **Daily rows are recomputed from the corrected log**, keyed the way
  LiteLLM keys them (date, key, model, `custom_llm_provider`, and the
  table's own dimension — tag rows expand `request_tags`, tool rows join
  `LiteLLM_SpendLogToolIndex`). Exact, idempotent, and it heals the rows
  the first run over-subtracted. The running user/team/key totals keep the
  delta: they span all time and cannot be rebuilt.
- **The dry run shows the final state.** Phase 1's log update runs inside
  the same transaction and is rolled back on a dry run, so the daily diff
  is computed against the log as it will be.

Operator follow-up on an instance: re-run the script for 2026-09-13 (dry
run, then `--apply`); expect the eight negative daily rows to return to 0
and the `get_weather` tool row to its real value.

## 2026-09-14 — v2.33.0: a price is catalog data, never an agent's claim

The cockpit's Usage panel showed $80,589 for the last 30 days. Every dollar
was booked on 2026-09-13 against Kilo.ai models the autodiscovery add-tasks
had just registered: the litellm-manager had written each card's per-MILLION
price as the per-TOKEN price (`mercury-2.5` at 2.0/7.5 instead of 2e-7 /
7.5e-7 — its own description quoted "$0.20/$0.75 per 1M"), and LiteLLM
priced the capability probe's twelve requests per model with it. The panel
relays LiteLLM's own aggregation and was right; the price was wrong. The
gateway's catalog had carried the correct per-token price the whole time,
in LiteLLM's own unit, and the agent transcribed it.

- **The Executor prices a deployment from the credential's catalog.** On
  every `litellm.add_model`, and on every `litellm.update_model` that
  touches a price, the proposal's cost fields are dropped and the stored
  credential's own catalog entry fills them (OpenRouter-shaped gateways
  publish `pricing` in USD per token); the execution result says where the
  price came from and what it replaced. A catalog with no pricing (OpenAI,
  Anthropic) leaves the model to LiteLLM's cost map via `base_model`, as
  before; an unreadable catalog is reported, not fatal — unpriced costs $0
  in the ledger until the next pass, mispriced cost $80k. The same rule as
  `created_by`: an agent-written value is a claim, the Executor stamps.
- **A moved price re-opens the model.** `pricing` joins the autodiscovery
  fingerprint, so a provider price change flows through the same copy
  instead of leaving the deployment right on the day of the add and stale
  forever after.
- **A per-token price above a cent is refused at the contract.**
  `contract.ARG_SPECS` gains `ceilings`, and the three litellm model
  capabilities gain the shape spec every subscripting handler owes: the
  runtime hands the draft back naming the unit error, the Executor refuses
  the same proposal arriving by API. LiteLLM answers 200 to a wrong price
  and bills with it — the kind of failure a shape guard exists for.
- **The add brief, the manager's profile and the capability text say
  never to set a price.** Smallest part, last: pack text alone left the
  hole open for the next inconsistent draft, which is what happened within
  a single batch (four models in the same run were priced correctly).
- **`scripts/oneoff/repair_spend_prices.py` re-prices the record.** It
  recomputes each affected spend row from its tokens and the catalog's
  current price and carries the per-row delta into every table LiteLLM
  aggregates spend into (daily user/team/tag/end-user/organization/agent/
  tool, and the running user/team/key totals). Deltas, never rebuilt sums,
  so rows it never touches are untouched. Dry run by default.

Operator follow-up on an instance, after the update: run the repair script
for 2026-09-13 (dry run, then `--apply`). Nothing budget-scoped was affected
— the probe requests ran under the master key and every virtual key shows
zero spend.

## 2026-09-14 — v2.32.0: autodiscovery can see a gateway, and the review answers by group

A review of the autodiscovery run against a gateway credential (Kilo.ai)
found the diff had never seen a single one of its deployments. The
credential's provider is `openai_compatible`; its deployments say `openai`,
or carry the model with no prefix at all when registered by hand in the
LiteLLM UI (`kilo-auto/free`). Nothing matched, so every catalog id read as
NEW — the registered one included — the managed set was empty, and stale and
unhealthy could never fire for a gateway. The same alias then failed the
capability probe: our validator refused the `/` the proxy happily serves,
and the maintenance brief told the agent a probe error was a mechanism
failure to surface with `ask_operator`, so a code bug became a question the
operator had to answer. Meanwhile the review task — 314 ids in one model
turn with "group them and resolve the operator's patterns to exact ids
yourself" — had not finished on two consecutive days.

- **Ownership decides provider membership.** A deployment tied to the
  credential is that credential's provider, whatever its provider fields
  say, and a configured model matches a catalog id on the full model string
  as well as its prefix-stripped form (and through the Responses-bridge
  segment). Tested with the live gateway shape.
- **An alias may carry `/`.** `ALIAS_RE` accepts what the proxy accepts, so
  probe and health can read a hand-registered gateway alias.
- **Mechanism failures are the tick's own.** A probe or health call that
  raises lands in the run result's `errors` (material to the engine, visible
  in the run history), never in a brief; the `ask_operator` instruction for
  probe errors is gone.
- **The review is pre-grouped by vendor prefix**, in code. The agent
  recommends per group, the operator answers per group, and
  `autodiscovery.skip` takes `vendors` (expanded to exact ids from the
  credential's snapshot by the Executor; an unknown vendor is refused) as
  well as `model_ids` — at least one of the two (`ArgSpec.any_of`).
- **A registered model that leaves the proxy re-enters review** (`removed`),
  instead of being carried as registered forever or inferred as a skip: 46
  approved-and-registered models had been removed by hand and the memory
  never noticed.

Operator follow-up on an instance: cancel any still-running review task
from before this release; the next pass re-offers its ids grouped.

## 2026-09-14 — v2.31.6: a tool-search miss no longer reads as a missing tool

Two agents on one day declared `missing_tool` gaps for tools they held. The
Jira expert's nightly sweep asked `search_tools` for "jira search" and got
"No matching tools found. The tools you need may not be available."; the
graph curator asked it for "graph entity uuid" and got the same, then asked
the operator for uuids it could have read with `search_graph_group`. Both
had the tools on the wire from turn one — pydantic-ai's `search_tools` only
indexes DEFERRED tools (here: each skill's reference search, which
`load_capability` reveals anyway), and its default description tells the
model "If no tools are found, they do not exist — do not retry."

- **`search_tools` now carries a truthful description** (`ToolSearch` in
  `runtime/context.capabilities()`, so every builder gets it): it searches
  only skill reference material, every other tool is already in the list,
  and a miss is never grounds for a `missing_tool` gap. Guarded by a
  first-turn capture test.
- **The `graph-read` pair leads every line with the uuid.** `graph.create_edge`
  endpoints and every node/edge edit take one, and the only readers that
  rendered it were the curator's any-partition tools — so a `graph-propose`
  holder had no way to name an existing node (declared 2026-08-31, again
  2026-09-14). `- <uuid> | <fact> …` and `- <uuid> | <name>: <summary>`.
- **The graphiti skill's `operations` reference told the curator it holds
  "exactly two graph tools".** It now names the three `graph-curate` reads,
  the uuid-leading render, and what `search_tools` does and does not search.
  Re-import the skill folder for the live library to see it.
- **`make-litellm-kubeconfig.sh` hands the minted kubeconfigs to the
  operator.** Run under sudo it left both files root-owned in the operator's
  home, and `cc-uvicorn` runs as the operator — `litellm_read_logs` had been
  "permission denied" since install (declared 2026-09-04). It now chowns to
  `$SUDO_USER`; an existing install fixes it with one `chown`.

## 2026-09-14 — v2.31.5: the suite's parallel run is documented as working

Docs only. `pyproject.toml` and CLAUDE.md still described pytest-xdist as
broken (missing per-worker databases, cross-worker FK races, 2026-08-21) and
cited an 11-minute sequential gate. Retrialled on v2.31.0: `-n 2` and `-n 4`
pass in full (each worker gets its own database), at roughly half the
sequential wall time on the Pi. Sequential `pytest -q` remains the gate by
decision — it is the run that catches a test leaking state into its
neighbour — and `-n 4` is the sanctioned quick pass.

## 2026-09-14 — v2.31.4: the curator pack tells the truth about graph writes

Nine graph-curator remediation proposals failed after approval in a week,
and in every one the agent had followed its pack text exactly — the text
was wrong, incomplete, or asked for something impossible. The pack said
`labels` was optional; the Executor dropped an absent optional and the
writer's signature has no default, so the write died on a `TypeError`.
The pack listed the ontology as "(Person, Organization, …)"; the agent
guessed Task, Email and EmailList for the ellipsis. And the edge template
said `'<entity>'`, so the agent named a node it was creating in the same
proposal, which has no uuid until it executes.

- `graph.create_node`'s pack entry now requires `labels` and names all
  ten ontology types, with the two most-guessed non-types called out. A
  guard test pins the typed list to the writer's `ENTITY_TYPES`.
- `graph.create_edge`'s entry says both endpoints are uuids of entities
  that already exist, and that a node created in the same proposal has
  none yet: create the nodes first, then propose the edges.
- The Executor's curation handler forwards an absent optional as `None`
  instead of dropping it, so a missing `labels` is a valid node with no
  ontology type rather than a failure.

## 2026-09-14 — v2.31.3: an indented block in chat no longer rules every line

The chat bubble's inline-code pill (`.msg-body code`: 1px border, 8px
radius) was never reset on `pre code`, only its background and padding.
The `code` inside a block is `display: inline`, so the border fragmented
per line box: every line of an indented code block carried a top and bottom
rule, and a whitespace-only line rendered as a bare hairline the width of its
indentation. Marketing mail whose text/plain part is a flattened HTML
template (four-space indentation on nearly every line) hit it hardest — the
transcript read as a staircase of rules. `pre code` now resets the border
and radius too; no behaviour change, the agent always saw the plain text.

## 2026-09-13 — v2.31.2: the update-hold routes are visible to the route-parity guard

`web/server/api-route-parity.test.ts` reads every `app.<method>('/api/…')`
from source and fails on a frontend fetch no server route serves. v2.30.0
registered the three `/api/update/hold` proxy routes through a table loop,
so the guard could not see them and has failed on `master` since — a real
green suite was one file short. The three are literal registrations now;
no behaviour change.

## 2026-09-13 — v2.31.1: the cockpit names the model an agent actually runs on

Since 2026-08-19 a run with no session override lands on the AGENT ROW's
model, but both places the cockpit reads a default from — the `/api/models`
catalog behind the dropdown's "Default (…)" entry and the per-session
`model` in `sessions.list` — still read the env/global default. An agent
pinned to `kilo-auto/free` showed "Default (cc-default)" for three weeks
while the proxy's spend log put every call on the free alias. The precedence
now lives once, in `runtime.models.configured_model_name` (row → env →
global), and `resolve_model`, both label sites and the attachment capability
check (`api/attachments.session_model_id`, a third restated copy that also
skipped the row) call it. A backend wire test pins the root row and a
no-override session to the agent row's model.

Two smaller truths in the same surface: a LiteLLM alias is one name, so the
catalog no longer strips everything before the first `/` from the label
(`kilo-auto/free` read as "free"), and the cockpit's "same name under another
provider" matching is gone with it — an alias could have been silently
swapped for a lookalike. And changing the model while every conversation of
an agent is closed now says "press New session first" (409) instead of "no
Central Command session behind the key" (404).

## 2026-09-13 — v2.31.0: the spine pools its database connections

`pytest -q` took 16.5 minutes on the Pi, and four fifths of that was the
Postgres handshake: `repo._conn()` opened a fresh connection for every call
(387 call sites, ~19 per test), and a fresh connection costs ~38 ms there —
backend fork plus scram, since traffic through ServiceLB misses the loopback
`trust` rule — against 0.2 ms for a query on an open one. Connections now
come from one asyncpg pool per event loop; every caller keeps its
`_conn()` … `close()` shape and `close()` releases instead of hanging up.
The app shuts the pool down last in the lifespan, and the suite releases it
at every test's teardown because pytest-asyncio gives each test its own loop.
`tests/test_db_pool.py` pins the reuse, the two-handles-two-backends case
the ledger's `skip locked` tests depend on, and the concurrent-first-use
race.

## 2026-09-13 — v2.30.1: the updater applies the n8n workflows every time

The first `mail.report_spam` approval failed with n8n's `Error in workflow`:
the live `lib-email-provider` was still the July canvas, without the
`report_spam` mode v2.27.0 shipped. The updater's n8n phase was gated on
"this release touches `deploy/n8n/`" — but the run that installs release N
executes release N-1's script, so the phase never fired for the release that
introduced it, and every later release diffed only newer tags. The phase now
runs on every update (the apply is an idempotent upsert, and services are
already stopped at that point). Alongside:

- `apply-workflows.sh` selects the **Running** n8n pod — after a rollout the
  label also matches Completed pods, and `items[0]` of those is an exec into
  a dead container.
- trafilatura's own ERROR records (it logs three for every empty page it is
  handed, e.g. a login redirect with no body) no longer reach the cockpit as
  `log.error` notices; the fetch tool already reports its outcome and
  journald keeps the records.
- `tests/test_feed.py` no longer probes the live email façade when
  `CC_EMAIL_FACADE_TOKEN` is empty — a worktree suite was hitting the real
  n8n untokened every run and filling its execution log with "unauthorized".

## 2026-09-13 — v2.30.0: an update waits for the agents to finish

v2.29.6 taught the updater to refuse while agents were mid-turn; this release
makes "Apply update" do the waiting. Clicking it now engages an **update
hold** in the API tier instead of writing the trigger:

- The heartbeat, feed and dispatch loops stop, so nothing new is scheduled.
  Fresh task runs are refused (the task stays ASSIGNED and starts after the
  restart) and the chat composer is disabled with the reason shown.
- Every task-linked run and conversation turn is asked to stop at its next
  node boundary. It parks STOPPED with its re-entry point kept, marked as
  parked *for the update* — and the process the updater starts resumes those
  on its own, because the operator never pressed stop on them. Triage runs
  finish on their own; nothing parks a run mid-item.
- The update dialog shows what is still running, with each run's time since
  its last step (a run silent for half an hour is called out as likely dead),
  and two buttons: **Update now** (writes the trigger with `force`, killing
  what is listed) and **Cancel update** (loops restart, parked runs resume).
- The moment nothing is RUNNING the API writes the trigger itself and the
  existing updater flow takes over. The wait is unbounded by design and the
  root updater never waits: all of it happens in the process that owns the
  loops and the run gate.

## 2026-09-13 — v2.29.6: the updater refuses to stop the API under a running agent

Six releases went live on 2026-09-13, and each one killed whatever the agents
were doing at that moment: twelve task runs died with the process and were
swept FAILED at the next startup, to be re-created by hand. The updater's stop
phase was a plain `systemctl stop` with no idea what was in flight.

- `cc-update.sh` now checks for RUNNING sessions before it touches anything and
  again right before the stop, and refuses with the agents named (`status.json`
  phase `busy`). Parked sessions survive a restart by construction, so RUNNING
  is the whole criterion. The request's `force: true` is the override.
- The cockpit's update dialog explains the refusal and offers **Update anyway
  (kills in-flight runs)**, which re-applies with `force`.
- A failure before the stop phase no longer restarts `cc-nerve`; there was
  nothing to bring back and the cockpit blipped for no reason.

## 2026-09-13 — v2.29.5: the Activity screen keeps one quick link

The Activity screen's header carried three external links — n8n, LiteLLM
and the infra log console — built by hard-coding a port onto the page's own
hostname. The Systems view has since become the launchpad: it reads
configured URLs, shows up/down and latency, and now lists the local-model
slot too (v2.29.4). Two link sources that derive the same destinations two
different ways is how one of them silently rots, and n8n and LiteLLM have
nothing to do with what the Activity screen shows.

The n8n and LiteLLM links are removed from Activity. The infra log console
link stays: it belongs beside the runs and events it explains.

## 2026-09-13 — v2.29.4: the Systems view lists the local-model slot

The local-model slot LiteLLM routes to is a llama-swap instance on the
compute host, and llama-swap ships a Web UI of its own — loaded models, swap
state, and per-request token counts and timings — that the cockpit had no
way to reach: the Systems launchpad knew LiteLLM, n8n, VictoriaLogs and the
rest, but not the server actually running the weights.

A `CC_LLAMA_SWAP_UI_URL` setting adds it, same "unset = no link" pattern as
the other display-only browser URLs. It is the one Systems entry whose
liveness probe is the browser URL's origin: llama-swap runs on the compute
host and is reached over the tailnet by LiteLLM and browser alike, so no
ServiceLB loopback carries it. `verify.sh` exempts the new variable from the
loopback rule accordingly. Nothing changes for an install that leaves it
unset.

## 2026-09-13 — v2.29.3: an approval returns when the write is recorded, not when the agent's turn ends

After approving a proposal or two, the next click in the cockpit — the next
proposal, another tab — took minutes to load. The approve RPC executed the
write, then awaited the agent's closing turn before replying, and on a local
model that turn is a full re-prefill queued behind every other agent's work:
a median of 18 minutes across three days of live logs. Each cockpit socket
allows eight RPCs in flight; a few approvals in a row held most of them, and
every later request queued behind the semaphore — invisible in the timings,
which are stamped only once a slot is acquired.

Approve now follows the contract reject has had since v2.27.2: the reply
comes once the execution is recorded (proposal EXECUTED, provenance stamped,
folds committed, park record armed) and the agent's closing turn runs
detached, announcing itself through the event log as before. The failed-
execution leg detaches its resume the same way. The awaited form remains for
the auditor and the acceptance script.
## 2026-09-13 — v2.29.2: the episode walk's source pane wraps like the rest of the cockpit

v2.29.0's Episode Walk rendered episode content in a `whitespace-pre-wrap`
block without the cockpit's `cockpit-wrap` class, so an unbroken token (a
long URL, a hash) could push the Graph panel wider than its column. The
source-walking guard in `wrapUnbreakableText.test.ts` caught it and has been
red on master since. The class is added; nothing else changes.

## 2026-09-13 — v2.29.1: a scheduled lever explains itself

Opening "LiteLLM model autodiscovery" in the cron dialog showed a one-line
description and two blank text boxes. The action registry knew far more —
the run function's docstring, the integrations the lever touches, which
params are enums, and that the work it creates lands on the litellm-manager
— but the list endpoint served three keys, the cockpit's hand-declared wire
types carried the same three, and the dialog rendered what survived.

- **The API serves the whole `ActionSpec`.** `GET /heartbeat/schedules`'s
  `actions` now carry `doc` (the run function's docstring), `levers`,
  `choices` and a new `runs_as` — the agent an action hands its work to when
  the action fixes that agent (`litellm.discovery` → litellm-manager,
  `ea.contact` → ea). `runs_as` is a display literal pinned to the runtime
  constant by a test, since a module-scope runtime import from the registry
  would be circular. `tests/test_cc_routes_wire.py` pins the wire shape.
- **The dialog renders it.** A built-in action's Execution section shows
  "Runs as", the levers it reads or touches, and a collapsible "How it
  works". A param with declared choices is a select; a blank param shows its
  default as the placeholder. Every registry kind has a friendly label
  (before, three did).
- **Run history renders the result, not a JSON dump.** A firing's
  `task_ids` become links that open the task on the board; the remaining
  keys render as labelled facts (`backlog: kilo 3`, `credentials: kilo`), a
  manual firing carries its trigger chip, and an empty result reads
  "Nothing to do". Before, the whole result was stringified and clamped at
  150 characters.

## 2026-09-13 — v2.29.0: the graph can be walked one episode at a time

The Graph panel could be searched, shown whole, clustered and audited, but
not stepped through: reviewing what a week of ingestion did to the graph
meant already knowing what to search for. The unit that grows during use,
and the one place extraction errors enter, is the episode.

- **Walk** in the Graph toolbar opens an episode walk: newest episode first,
  its source text in a side panel, and exactly the entities and
  relationships it produced on the canvas — previous / next, or jump from
  the list. Each step replaces the canvas; editing goes through the same
  detail drawer as any other selection. Nothing is written to the graph and
  no "reviewed" mark exists — this is a navigation view, by decision.
- Two read-only bolt routes back it, `/graph/episodes/index` and
  `/graph/episodes/subgraph`, same node/edge wire shape as the neighbourhood
  read (a backend test pins it). The as-of filter does not apply to a walk
  step: an episode's subgraph is what it produced, whenever.
## 2026-09-13 — v2.28.4: the output ceiling is the model's, not the deployment's

Every live run sent one `max_tokens` — the deployment ceiling, sized to the
local model — to whichever model it addressed. A hosted alias with a smaller
cap rejects that outright rather than clamping, and an OpenRouter-style
gateway counts the requested output against its context: 262144 of output
alone overran a 256k window, so the alias failed on every run with the
prompt barely 27k. Lowering the ceiling for everyone was the wrong lever.

- `max_tokens` is now the LOWER of the deployment ceiling and what the model
  DECLARES — `max_output_tokens` on its proxy entry, read once per alias
  through the same `/model/info` discovery the context window already uses
  (`context.output_cap_for`). Undeclared means "nobody said" and keeps the
  ceiling; a declaration above the ceiling never raises it.
- The `config.py` note that prescribed a global `CC_MAX_OUTPUT_TOKENS`
  override for a smaller hosted model now says to declare the cap on the
  model instead. A fallback deployment still receives the ORIGINAL
  `max_tokens` from LiteLLM; clamping there is the proxy's
  `modify_params` switch, deliberately not turned on here.

Operator step: declare `max_input_tokens`/`max_output_tokens` on any hosted
alias whose cap is below the ceiling (the litellm-manager's mandate).

## 2026-09-13 — v2.28.3: a parked run has its levers where you are looking at it

Forty task runs sat "IDLE" in the sessions panel with nothing to click: the
read-only notice under a paused run named the task and said what held it,
but the only stop and cancel lived on the task board — and the board's list
had aged those tasks off its page (fixed in v2.28.1). An open run the
operator can see but cannot act on is the same failure as one they cannot
see.

- The notice now carries the run's two levers. **Stop run** on a LIVE run
  (cooperative, parks STOPPED at the next node boundary, the existing
  `/tasks/{id}/stop`). **Cancel task** on any PARKED run — awaiting a
  decision, a dependency retry, a continuation, or stopped — behind a
  confirm, through the existing `/tasks/{id}/cancel`, which withdraws the
  session's open proposals and questions and closes it with the transcript
  kept. Neither shows once the task is terminal.
- After either, the cockpit reloads the session's history and the notice
  reflects the server's account — never a client-side status flip (the
  "push the frames, or the UI lies" rule). A refused action (a live run
  cannot be cancelled: stop it first) is shown under the buttons in the
  server's own words.

## 2026-09-13 — v2.28.2: the admission limit belongs to the backend

v2.28.1's `CC_MODEL_CONCURRENCY` was one global integer, which is the wrong
shape: the constraint is a property of the BACKEND. The workstation serves
one request at a time; a hosted API serves hundreds, and a global 1 would
have parked a cloud model behind a local 27B turn and serialised the
orchestrator for no reason.

- The setting is now a spec of alias GROUPS that share one backend:
  `cc-default+gpt-4.1-nano=1` gives both aliases one shared slot (a request
  to either lands on the same single-slot server); `;` separates pools; `*`
  is the pool for any alias not named, and without it unnamed aliases are
  unlimited. A bare integer still means `*=N`, so a v2.28.1 `.env` keeps
  working. The gate resolves per request from the wrapped model's name, so
  the cockpit's per-session model override is honoured.
- Embedding and rerank never pass through the chat model seam and are
  outside the gate by construction; Graphiti's own extraction traffic
  likewise. The gate's job is only to stop Central Command from being the
  flood.

## 2026-09-13 — v2.28.1: model turns are admitted, not just submitted

An afternoon of approving a hundred autodiscovery proposals left 40 sessions
parked AWAITING_RESUME on "Request timed out", six more RUNNING for twenty
minutes, and a 4-token request unable to get a slot in two minutes. The
backend's own log explained it: a llama-server with `--parallel 1` and a FIFO
queue was returning completions after 1h08m to 1h12m — HTTP 200, to clients
that LiteLLM had abandoned at 300 s. Every timed-out turn still burned its
full turn of GPU time, the retry sweep re-dispatched every parked session in
the same minute behind it, and the queue never drained: a livelock, with
every individual mechanism (the parks, the retries, the health gate that
correctly stopped the sweep) working as designed. The gap was admission
control: nothing bounded how many turns Central Command submits at once
against a backend that serves one.

- `CC_MODEL_CONCURRENCY` (default 0 = unlimited): how many model requests
  may be in flight at once across every agent and path. Enforced at the one
  model seam, `WindowedModel`, so fresh runs, resumes, conversations and
  heartbeat work all queue IN-PROCESS instead of at the backend — waiting
  costs nothing, a client timeout no longer leaves a ghost request running,
  and each request's wall time drops to its real turn time, inside the
  proxy's timeout. One semaphore per event loop (the module-scope
  `asyncio.Event` lesson), keyed on the limit.
- Size it to the backend's real parallelism (a single-slot local model → 1);
  leave 0 for a hosted API. The retry sweep is untouched: under the gate its
  herd is harmless.
- Two things the clean-up itself exposed, fixed alongside: cancelling a
  task closes its session, and that close spawned a REFLECTION turn per
  session — a bulk cancel of 38 parked autodiscovery tasks became 38 more
  model turns against the same backend. A `cancelled` close now reflects on
  nothing, like `dismissed`. And the task board's list capped EVERYTHING at
  the newest 100 rows, so yesterday's 40 REVIEW tasks were off the board
  behind today's churn — an open task the operator cannot see cannot be
  cancelled. The cap now applies to terminal rows only; open tasks always
  list.
- Test infrastructure: the suite's database is now ONE PER CHECKOUT
  (`central_command_test_<hash of the repo root>`). Worktrees isolate code,
  not the database, and the fixture drops the test database with force at
  the start of every run — so two sessions gating releases in two worktrees
  pulled each other's tables away mid-suite, which read as flaky asyncpg
  failures. Concurrent sessions in different worktrees can no longer
  collide. A deleted worktree leaves its database behind; drop it by hand.
## 2026-09-13 — v2.28.0: autodiscovery asks before it adds

A gateway credential surfaced 377 catalog models at once, and autodiscovery
did what it was built to do: one add-task per model, 262 of them queued on
the litellm-manager's board and 99 registration proposals waiting in the
Inbox. The per-pass cap had been removed on 2026-08-21 because the agent's
task queue drains any count one at a time — true, and beside the point: the
count that mattered was the operator's, not the queue's.

New catalog ids now reach the agent first as ONE review task per credential.
The brief carries the compact id list and registers nothing; the agent
groups it by family, opens a discussion (`ask_operator(needs_discussion=True)`),
and the operator settles which to add and which to skip. The skips become a
gated `autodiscovery.skip` proposal — a new capability on the
`litellm-admin-propose` pack, executed by the Executor into the
`autodiscovery_decisions` app setting, per credential (`skip_by_credential`)
because raw ids collide across providers. Once the review is DONE, the next
pass hands out the agreed adds as the same small add-tasks as before, one
model each. A day with nothing new creates nothing, as the snapshot already
guaranteed.

- The snapshot entry carries `review_task_id` alongside `task_id`; a DONE
  review re-offers what is still missing as `reviewed` (the add cue), a
  FAILED add re-offers as `reviewed` too, a FAILED or CANCELLED review is
  reviewed again. Both generation guards (`… review`, `… batch`) hold per
  credential.
- The legacy flat `skip` list stays honoured; `skip_by_credential` is added
  next to it, never replacing it.
- Operator follow-up on an instance mid-wave: cancel the queued add-tasks
  from earlier passes; the next pass offers those ids for review.

## 2026-09-12 — v2.27.3: autodiscovery can read an OpenAI-style gateway

Storing an OpenAI-compatible credential the way every such gateway documents
it — an `api_base` that already ends in `/v1` — left autodiscovery blind to
it: the catalog fetcher appended `/v1/models` to the base and asked
`/v1/v1/models`, which Kilo.ai answers with a 405 and no body. The credential
was right (LiteLLM's `openai/` provider appends `/chat/completions` to that
same base and chat works); the fetcher now strips one trailing `/v1` before
adding its own.

The second blocker sat one step later: a gateway names its models
`vendor/model[:tag]`, so the provider string an add carries is
`openai/vendor/model` — and the model-string validator allowed exactly one
slash, rejecting every such registration (and, on paper, the Responses-bridge
form `openai/chat_completions/<model>` too). The model half may now be a path.

## 2026-09-12 — v2.27.2: a rejection returns when it is recorded, not when the redraft ends

Rejecting a proposal held the cockpit's rpc open for the whole redraft — a
full model turn — and on a slow model that outran the 30s rpc timeout every
time. The decision had landed, the list refreshed, the pane re-rendered the
proposal as REJECTED with its action row gone, and the timeout error had
nowhere left to render: the operator saw a closed record that never went
away and no explanation.

- `gateway.reject_with_feedback(detach=True)` — the REST/cockpit path —
  returns once the rejection is recorded and the resume is armed; the
  redraft runs in the background and announces itself through the event log
  like any other resume. A process death mid-redraft is `resume_sweep`'s
  to finish, exactly as before. Direct callers (tests, replay scripts) keep
  the awaited contract.
- The proposal pane now closes when the proposal it is ACTING on leaves the
  pending pool, whether or not the rpc has returned. A proposal decided
  elsewhere still stays on screen (the no-displacement rule).

## 2026-09-12 — v2.27.1: a missing model alias is an outage, not a verdict

Deleting the `cc-default` alias from LiteLLM for nine minutes failed 273
sessions, exhausted 53 work items in twelve seconds and landed six curator
tasks FAILED for good — because LiteLLM answers a missing alias with HTTP
400, and the failure taxonomy filed every 400 as "the provider judged the
request". It now reads the body first: a 400 whose body says `Invalid model
name` classifies TRANSIENT, so tasks retry-park with backoff, resumes park
instead of landing, and work items release without spending an attempt, all
gated on the retry sweep's LLM probe. Any other 400 is still semantic — the
taxonomy's unknown-means-semantic rule is unchanged.

## 2026-09-12 — v2.27.0: the n8n façade ships with the repo

Until now the two n8n workflows behind the email façade existed only inside
one deployment's n8n, built by hand; a new install had to reconstruct them
from a runbook, and v2.26.0 shipped its `report_spam` mode as an edit sheet
for the operator to apply on the canvas. Both are over: `deploy/n8n/` holds
the workflows as code and the updaters apply them.

- `deploy/n8n/workflows/cc-email-facade.json` and `lib-email-provider.json`
  are the source of truth (sanitized exports, ids kept stable so an import
  REPLACES the deployment's copy in place, credentials referenced by name).
  They already include the `report_spam` mode and the unsubscribe header
  fields v2.26.0 needs.
- `deploy/n8n/apply-workflows.sh --k3s | --podman` renders the façade
  token from `.env`, copies the files into the n8n container (sha-checked),
  runs `n8n import:workflow`, activates by SQL (the CLI cannot activate
  outside queue mode), restarts n8n and polls the webhook. `cc-update.sh`
  runs it when a release touches `deploy/n8n/`; the single-node
  `update.sh apply` runs it whenever the n8n profile is on. Both runbooks
  point a fresh install at it.
- A deployment provides two things: `CC_EMAIL_FACADE_TOKEN` and a Gmail
  OAuth2 credential named exactly `Gmail account`. The script reports a
  USERACTION when a node found no credential of that name.
- `tests/test_n8n_workflows.py` pins the shipped files: stable ids, the
  token placeholder, by-name credentials, every validated mode routed, the
  unsubscribe fields present, and `report_spam` as the one write.
- `deploy/pi/n8n/email-facade-writes.md` is gone; its content is the JSON.

Both mail packs are seeded for inbox-triage in `schema.sql`, which the
updaters apply, so an existing deployment gains the grants on update; the
cockpit's grant dialog is the fallback.

## 2026-09-12 — v2.26.1: the unsubscribe POST trusts less

Security review of v2.26.0, before it was deployed. Three things a sender
controls could satisfy the one-click rule on their own; none can now.

- Only the FIRST `Authentication-Results` header is read — the one Gmail
  prepends on receipt. A sender can add its own `mx.google.com; dkim=pass`
  header, but never above Gmail's.
- The signature that covers the `List-Unsubscribe` headers must be the
  signature Gmail verified: the verdict's `header.b=` is required to be the
  prefix of the covering signature's `b=`. The signing domain is surfaced in
  the proposal ("eligible (signed by …)") so the operator sees who vouches
  for the link; From-domain alignment is deliberately not required, since
  RFC 8058 does not ask for it and service-sent newsletters would all fail.
- The URL host must be a public name (no IP literal, no `localhost`), and
  the Executor resolves it before connecting and refuses loopback, private,
  link-local and tailnet addresses — a POST an email chose must never reach
  an n8n webhook or the proxy on this host.

## 2026-09-12 — v2.26.0: the triage agent can report spam and unsubscribe

Until now every mail capability changed only the queue: a dismissal, bulk or
single, left the mailbox exactly as it was. Two new packs let inbox-triage
propose the two things the operator was doing by hand after every triage
pass. Both are gated, both are performed by the Executor, and both are pinned
at propose time, so the Decisions Inbox reviews read facts (sender, subject,
URL) rather than agent-written claims.

- `mail.report_spam` (pack `mail-spam-propose`): Gmail moves the message to
  Spam and out of the inbox, through a new `report_spam` mode on the n8n
  email façade. `deploy/pi/n8n/email-facade-writes.md` is the operator's edit
  sheet; the façade must serve the mode before the pack is granted.
  Reversible from Gmail.
- `mail.unsubscribe` (pack `mail-unsubscribe-propose`): RFC 8058 one-click
  only. The propose tool reads the message's own `List-Unsubscribe` headers
  and Gmail's DKIM verdict (the façade's `message` mode now returns both),
  refuses anything mailto-only, unsigned, or without `List-Unsubscribe-Post`,
  and pins the https URL. The Executor re-derives the URL from the mailbox
  and refuses to POST anywhere else, then sends the bare
  `List-Unsubscribe=One-Click` POST with no cookies and no redirect
  following. Marked irreversible. `contract/mail.py` holds the one
  eligibility rule both tiers run.
- The triage run now knows which work item it is handling
  (`TriageDeps.item_id`), so both tools act on the current email by default.

After the update: apply the façade edit, then grant both packs to
inbox-triage from the cockpit.

## 2026-09-11 — v2.25.1: a dropdown you can scroll on a phone

Granting a pack from a phone was impossible past the first screenful of
options: the cockpit's inline select chose an option on `pointerdown`, and a
touch scroll begins with a pointerdown too, so the first swipe selected
whatever was under the finger and closed the menu. Selection now happens on
`click`, which touch browsers only synthesize for a tap. `preventDefault` on
pointerdown stays, since that is what stops the compat mouse events from
retargeting a click onto whatever sits under the menu.

## 2026-09-11 — v2.25.0: autodiscovery remembers, and the heartbeat never waits on a lane

Two findings from one bad day. The LiteLLM autodiscovery pass had no memory:
every night it re-diffed the provider catalog and handed the litellm-manager
one task per model it had already examined — 67 tasks and a dozen review
items on 2026-09-11, 21 of which concluded "skip" for models skipped the day
before, because a skip lived only in the agent's prose. Then the workstation
went offline, the retry sweep re-ran one of those parked tasks INLINE in the
heartbeat tick, the run queued on the litellm-manager lane lock behind thirty
siblings, and every schedule on the heartbeat (mail poll, graph verification,
drain window, the sweep itself) froze for seven hours.

- Autodiscovery keeps a per-credential snapshot (`autodiscovery_snapshot`):
  a fingerprint of the catalog fields that can actually move (`id`,
  `shutdown_date`, `display_name`) and a disposition — registered, skipped,
  pending. Only NEW ids, ids whose fingerprint CHANGED (even if skipped or
  registered), and ids whose examining task FAILED reach the agent. A
  pending id whose task finished DONE without registering it becomes skipped
  and is never re-offered while unchanged. A registered id whose entry moved
  is a CHANGED maintenance finding. A credential with no snapshot bootstraps
  one from the add-tasks of earlier passes, so the first pass after this
  release does not repeat the wave already examined.
- The retry sweep dispatches session resumes and task re-runs detached and
  returns immediately; the drivers keep the claim, the attempt accounting and
  the failure landing. `sweep_settle()` awaits the in-flight set for tests.
- Two new bite marks in CLAUDE.md; six new tests.

## 2026-09-10 — v2.24.3: the working window stays off the record

v2.24.0's working window was meant to rewrite only the outgoing request. It
did not: pydantic-ai writes a `ProcessHistory` processor's output back into
the run's message history, which is what every persistence path snapshots —
so the `[cleared from context …]` placeholders went INTO `run_state.messages`,
the cleared tool output was gone from the record for good, each turn trimmed
the previous turn's trimmed copy, and a typed `capability-load` return whose
dict content became a string made the whole transcript fail validation on the
next load. The cockpit showed it as "chat error" on every send into that
conversation (the graph curator, 2026-09-10).

- `prepare_window` now returns the history unchanged and measures the window
  into a task-local; `WindowedModel`, wrapped around every live model at the
  `resolve_model` seam, swaps it in on the wire. The record stays raw on every
  run path (fresh, resume, consult) without any of them knowing.
- `clear_tool_results` leaves typed returns (`tool_kind` set) alone — their
  content is a dict by type.
- `durable.load_messages` repairs a row the leak already damaged: a typed
  return holding a string drops its `tool_kind` and loads as the plain part it
  now is. Idempotent, and the same repair to apply to the database if a
  deployment ran v2.24.0–v2.24.2 (the payload itself is unrecoverable).

## 2026-09-10 — v2.24.2: the graphiti skill names the action it means

Follow-up to v2.24.1 from the full graph audit. `episodes-entities-facts`
described `add_episode(name, episode_body, source_description)` — Graphiti's
client call, not the `graph.add_episode` proposal an agent actually makes —
and so omitted `scope`; it now points at `what-belongs` for the argument
list. `what-belongs` also states where agent-specific doctrine goes (that
agent's private partition via `for_agent`, never shared), which retires the
2026-08-29 "record private, operator relocates" workaround episode.

## 2026-09-10 — v2.24.1: two skills say what the graph was saying for them

A graph sweep found tool-usage facts living as episodes — API behaviour that
belongs in a skill, not in the knowledge graph. The skills now carry them, so
the episodes can be deleted:

- `jira` / `jql` — `statusCategory` values with a space must be double-quoted
  (`"In Progress"`); the unquoted form is an HTTP 400.
- `graphiti` / `what-belongs` — `graph.add_episode` takes a required `scope`
  of exactly `shared` or `private` (plus `for_agent` for another agent's
  partition). The reference listed the other arguments and omitted this one,
  which the contract already requires.

Re-import both skills (`POST /api/skills/import` with `skill_id`) to deliver
the new document versions to the agents that hold them.

## 2026-09-10 — v2.24.0: an agent's window is managed, not just measured

Found live the same day: a graph-curator conversation failed with
`UnexpectedModelBehavior: Model token limit (262144) exceeded before any
response was generated`. The number was a red herring — it is the pinned
output cap. The real ceiling was the serving model's 81,920-token context:
the last request carried 81,911 input tokens, llama.cpp accepted it, had nine
tokens left for the answer, and returned HTTP 200 with `finish_reason:
length`. No proxy fallback fires on a 200. About 40% of that transcript was
reasoning from earlier turns, sent back on every request.

Central Command measured pressure since slice 1 (`session.context_pressure`,
five events on that session from 0.61 to 0.87) and changed nothing. Slice 2
manages the **working window** — what the model is SENT — while the record
stays complete and raw. A pydantic-ai `ProcessHistory` capability
(`runtime/context.prepare_window`), attached to every long-lived agent
builder, rewrites the outgoing request only, in the order the field converged
on (Anthropic context editing, Claude Code microcompact, OpenCode, MemGPT):

- **Drop old reasoning** — thinking parts from every response but the last.
- **Clear old tool output** — tool results older than the kept turns become a
  one-line placeholder naming the tool and the size; the call stays.
- **Warn the agent** — past the pressure threshold the outgoing request
  carries a context notice, so the agent can record what lives only in the
  conversation before it is compacted (MemGPT's memory-pressure warning).
- **Reserve output headroom** — pressure now counts a reply-sized reserve
  against the window, catching exactly the 81,911-of-81,920 case.
- **Summarize when still over budget** — the oldest half is compressed by
  the session's own model, once per growth step, cached in
  `run_state.context_summary`, announced as `session.context_compacted`. The
  retained tail always starts with a response, so no tool return ever loses
  the call it answers.

**Every step is an operator toggle: Settings › Context** (a new tab), backed
by one `app_setting` row (`GET/PUT /api/context/settings`). A toggle applies
at the agent's next model request, and because nothing edits the transcript,
switching one off sends the full history again. Defaults: all five on, three
turns of tool output kept, 8,192 tokens of headroom, summarize at 0.85.

A trim that fails sends the raw history — yesterday's behaviour, logged.
Demo mode is untouched. `session.context_pressure` now reports the working
window when one has been measured, plus the `headroom` it counted.

## 2026-09-10 — v2.23.5: the single-node cockpit can update itself from a zip

Rescued from a worktree last touched 2026-09-03, written as "v2.22.0" and
overtaken by the Compose refactor that shipped under that number. Rebased
onto v2.23.4; its tests, the seam test and the cockpit checks pass.

Found on an air-gapped single-node install: Settings › Updates could neither
check nor apply — the whole update surface lived only in the Node cockpit
server the k3s profile runs, and the single-node profile (where the API
serves `web/dist` itself) had no `/api/version/check` or `/api/update/*` at
all. The air-gapped operator's only path was the `./update.sh <zip>` CLI.

- **`/api/version/check` + `/api/update/*` now exist on the single-node
  profile** (`central_command/api/update.py`): VERSION vs the GitHub
  release/tag when the box has a route out, and the from-file path when it
  doesn't.
- **Settings › Updates grows "Update from file"** — always visible, right
  next to "Check for updates". Pick the downloaded source zip; the API
  stages it via the new promptless `./update.sh stage` (init/import/plan —
  safe under the live API, only the `upstream` branch moves), reports the
  staged version, and the familiar apply dialog takes it from there. A zip
  that is not newer is refused with the version gate's own verdict, before
  anything stops.
- **Apply is a detached runner, not the API updating itself**
  (`deploy/single/update-run.sh`): `./setup.sh stop` → `./update.sh apply`
  (version gate, spine DB backup, three-way merge, redeploy — every existing
  guard) → `./setup.sh boot` → health check, with automatic rollback to the
  pre-update tag if the apply fails. `CC_UPDATE_DRIVEN=1` tells `update.sh`
  the runner owns the restart, so its clean exit is not the operator gate's
  exit 3.
- `.gitattributes` pins `*.sh`, `*.tmpl` and `*.sql` to LF: a Windows
  checkout with `core.autocrlf=true` corrupted shebangs and heredocs for the
  Git Bash-driven single-node pipeline (2026-09-03 Windows review).
- Not yet validated on a live Windows single-node install — that run was
  the gate the original worktree never reached.

## 2026-09-10 — v2.23.4: a probe for every mode, not just chat

Rescued from a worktree last touched 2026-09-02 and never merged. The
LiteLLM probe ran the chat battery against every model, so a transcription,
speech, image, rerank or moderation deployment answered a chat request
with a 404 and was recorded UNHEALTHY — a measurement of the wrong thing.

- `probe_model` dispatches on the declared catalog `mode` (or an explicit
  `battery=` for a model whose mode is not declared yet) and sends ONE
  mode-shaped request to the model's own endpoint: an embedding, a rerank,
  a quarter-second synthetic WAV for transcription, a short TTS line, a
  small image, a moderation call, a legacy completion. Finer facts (voices,
  sizes, languages) come from the model card, never a probe.
- A mode with no battery (e.g. realtime) is INCONCLUSIVE, never a failure;
  the `litellm.add_model` approval record reports "not probed" rather than
  UNHEALTHY, and the autodiscovery brief tells the agent to register
  non-chat models the same way instead of skipping them.
- Three tests: the transcription battery, the `battery=` override with a
  mode suggestion, and unknown-mode-is-inconclusive.

## 2026-09-10 — v2.23.3: the embedding probe keeps its stderr

Rescued from a worktree left behind by the 2026-09-04 Windows run. The
single-node `setup.sh` measured the `cc-embedding` dimension with the
probe's stderr silenced, so a 404 ("no router for requested model") read
exactly like a timeout and the operator had nothing to act on.

- The probe command is echoed, its stderr stays visible, and a non-numeric
  answer FAILs `probe-embed` by name before the gate message.

## 2026-09-10 — v2.23.2: an operator who decides mid-audit is not an error

Two bulk dismissals were approved by the operator seconds after they parked;
the auditor's verdicts landed four minutes later (a slow local model), each
concur tried to approve an already-EXECUTED proposal, and the refusal surfaced
as an `audit error` toast — for a race the design expects.

- `audit_bulk_dismissal` re-reads the proposal status right before its
  auto-approve. An operator decision in the meantime stands: the verdict
  stays on the log for the agreement record, the record notes
  `operator_decided_first`, and no `audit.error` is emitted.

## 2026-09-10 — v2.23.1: the orchestrator can ask a teammate

Talked to in chat, the orchestrator holds no `assign_work` (a conversation
has no plan to approve), so when it needed the live Jira board for a
read-only review its only vehicle was a gated `task.create` for jira-expert
— which the operator rejected with "why a task if this is read-only?". Its
charter already told it to consult a teammate when it lacks a capability;
nothing granted the tool.

- `orchestrator` now holds the `consult` pack (DEFAULT_PACKS + an idempotent
  schema seed). Consult is advice the specialist spends its own context on;
  any gated change the specialist drafts still parks for the operator.
- Existing deployments pick the grant up from the updater's idempotent
  schema apply; it takes effect on the orchestrator's next run.

## 2026-09-10 — v2.23.0: a Jira proposal shows the issue, not just its key

A Jira-targeted proposal read as `jira.add_comment  jira:TASKS-48` — twelve
actions across eight keys, none of them naming the issue. The reviewer had
the agent's `jira_state` claims and nothing to check them against, where an
email proposal has always shown the mail itself.

- `proposals.get` now attaches `jira_issues`: a live snapshot (summary,
  status, type, priority, assignee, due date, labels, last updated, link,
  description) of every issue the actions touch — the action's target and
  the argument-side counterparts such as a link's other end. One failed
  read becomes an `error` for that key; the detail never fails on Jira.
- The Decisions pane renders an issue card under each action: key, summary,
  status, due date, a link out to Jira, and the description on expand —
  the email card's shape.
- An issue Jira shows as updated AFTER the proposal was drafted gets a
  "changed since proposed" badge: the world moved between propose and
  approve, and the agent's claims about it may be stale.

## 2026-09-10 — v2.22.6: mail_read opens the backlog it was built to review

`mail-read` shipped in v2.21.1 so a drafter could read the set it was about
to bulk-dismiss. It did — for mail already decided. The backlog is enrolled
as references only (body fetched at claim time, an M13 decision that keeps a
10,000-email sweep from meaning 10,000 fetches), and `mail_read` rendered
those rows as "? from ?: (no subject) … (no message text recorded)". On
2026-09-09 inbox-triage read three unprocessed items, saw nothing, and
proposed a 51-item dismissal it honestly described as unverified.

- `mail_read` on an enrolled-but-unfetched row now reads the message from
  the mailbox through the façade, shaped exactly as the agent would be fed
  it, and says so. The ledger row is left alone — a read tool does not
  hydrate.
- `mail_search` labels such rows "not yet fetched from the mailbox" instead
  of a blank sender and subject.

## 2026-09-10 — v2.22.5: the brand badge stops eating the name

The v2.22.4 total badge sat in the brand row beside "NERVE", in the flow —
and the brand block is allowed to shrink, so on the desktop the badge took
its width out of the name and rendered "NER…". The phone layout happened
to have room.

- The badge is now overlaid on the logo tile, app-icon style, at its
  top-right corner. It takes no width from anything; the name is never
  truncated by it in either layout.

## 2026-09-10 — v2.22.4: a badge on a scrolled-away tab is no badge

The v2.22.3 diagnosis was wrong about WHERE the notification went missing.
The operator's screenshots show it: the tab strip scrolls sideways on the
phone and on the desktop alike, and every attention badge sits on its own
tab — so with Decisions scrolled off to the left, six waiting proposals have
no indication anywhere on screen. The toast fix stands (it is real under
pinch-zoom) but it never touched this.

- One TOTAL badge on the brand block, the one element that never scrolls in
  either layout: the sum of the chat, decisions, tasks and verify counts.
  Clicking it switches to the leftmost tab that has something waiting.
- The active tab is scrolled into view whenever the view changes, so a
  switch made from the badge (or the command palette) never lands on a tab
  that is itself off-screen.

## 2026-09-10 — v2.22.3: the toast follows the visible viewport

A notification toast is `position: fixed` in the bottom-right corner, which
anchors it to the LAYOUT viewport. Under pinch-zoom on a phone or tablet the
operator pans a smaller visual viewport across the page, and the corner —
toast included — sits outside whatever slice is on screen. An interrupt-tier
notification nobody can see is worse than none: it auto-dismisses after ten
seconds believing it was read.

- `useVisualViewportPin` translates the toast host by the offset between
  the visual and layout viewports on every `visualViewport` resize/scroll,
  so the stack follows the visible slice. Unzoomed desktop is a no-op.
- The host is always mounted (empty when there is nothing to show) so the
  pin attaches before the first toast arrives.

Under evaluation: the operator reports losing toasts on a laptop as well,
where the page cannot scroll sideways by construction — this release covers
the zoomed case only; the laptop case is still being characterised.

## 2026-09-05 — v2.22.2: one vacation marker took out the calendar

The EA's 2026-09-04 morning brief reported the calendar unavailable —
`can't compare offset-naive and offset-aware datetimes` — and a direct
`read_calendar` retry failed the same way, so the EA declared a gap
(twice: the Thursday look-ahead hit it first). Root cause in
`reports/ea_calendar.py`: `first_event_at` took `min()` over every event's
parsed start, but a REAL all-day event's start is a bare date, which parses
offset-naive, while timed starts parse aware — Python refuses the
comparison. One all-day vacation marker beside one timed flight crashed the
whole read; a day with only the marker sailed through, which is why it
looked intermittent. The suite never caught it because its all-day fixture
used a full RFC3339 stamp.

- All-day events are excluded from `first_event_at` — it now means the first
  timed commitment, which is what a brief should lead with anyway.
- Regression test mirrors the real failing shape: bare-date all-day event
  beside an aware timed one.

The first Windows run of v2.22.0 failed at `probe-tts`, and the thread led
somewhere older than the refactor: **no deployment had ever installed a
speech model.** `PRELOAD_MODELS` is not a setting in speaches 0.8.3 — upstream
master's `preload_models` is unreleased — so the pinned engine ignored it and
booted with an empty catalog on the single-node profile AND on k3s, where
`/health` answered 200 for a month over zero models. And a `voice` is
REQUIRED on the wire: the engine has no default (422 without one) and the
LiteLLM `main-stable` built 2026-09-02 stopped injecting one
(`Router.aspeech() missing … 'voice'`), while both the setup probe and the
API left it out on the theory that the engine's default would stand.

- Single-node: `setup.sh llm` installs both models through the engine's own
  API (`POST /v1/models/<id>`, `speech-model` step) after `/health` answers;
  `verify.sh` asserts each model is installed, not merely that the engine is
  up. `PRELOAD_MODELS` is gone from `compose.yaml`.
- k3s: `90-speech.yaml` installs the models from a `postStart` hook (the
  image ships curl); `verify.sh` gains the same two model checks. Apply via
  the updater — the running pod gets its models on the next rollout.
- `CC_TTS_VOICE` (default `af_heart`, the bundled Kokoro's first voice) is
  what `cc-tts` speaks in when the cockpit names none; `api/speech.py` always
  sends it, `discover-llm.sh`'s probe reads the same seam, and
  `/api/tts/config` reports it to Settings > Audio.
- `setup.sh` exports `PYTHONUTF8=1`: Python on Windows encodes a piped stdout
  in the ANSI code page, so `register-models.py`'s banner reached the log as
  cp1252 bytes.
- Noted, not fixed: the first install pulled a `main-stable` LiteLLM one day
  newer than the cluster's and got a behaviour change — the rolling-tag
  trade the D2 design record accepts, seen live on day one.

## 2026-09-03 — v2.22.0: the single-node install runs on Compose

The operator's verdict on installation was "miserable every single time —
error prone, fragile", and the air-gapped Windows target had never deployed
successfully. `deploy/` was ~8,300 lines of bash doing what standard
orchestrators do. Phase 1 of the deploy refactor (design record
`docs/superpowers/specs/2026-09-03-deploy-refactor-design.md`, D1 + D2)
replaces the single-node profile's bespoke choreography. **The k3s profile is
untouched** — its Helm rework is phase 3 — and nothing in the app, the schema,
the gateway or the trust boundary changed: this is deployment-only.

- **One `compose.yaml` replaces `render.sh` and five envsubst templates.**
  `podman kube play` choreography, the manual network create, the rendered
  `secrets.yaml` and the `${CC_POD_PREFIX}`-as-DNS convention are all gone.
  Services find each other by compose service name; readiness is
  `healthcheck` + `depends_on: service_healthy`, so the startup order lives
  in the file instead of in phase ordering. The optional components (n8n,
  crawler, speech) are **profiles** the `CC_ENABLE_*` flags select. Two
  host-side polls survive on purpose: LiteLLM's first-boot Prisma migration,
  and the speech engine's ~1GB model download (which is why that one service
  carries no healthcheck at all). Deleted, not kept as a second maintained
  path — the removed air-gap bundle mechanism is the cautionary tale.
- **Bite marks Compose structurally removed, and the comments went with
  them:** `enableServiceLinks: false` (compose injects no service-discovery
  env vars, so Neo4j cannot CrashLoop on its own service name), envsubst's
  explicit variable list and its rendered-secret leak check (nothing is
  rendered), and the "no readiness gates under kube play" caveats. The traps
  that survive are carried verbatim: the pipefail/grep-capture inversion, the
  NTFS chmod stat-verify, 127.0.0.1-never-localhost, `curl -H @-`, and the
  Windows python-stub probe.
- **Image versions became a constraint, a lock and a resolution** — rigid
  `@sha256` pinning broke real installs when an enterprise mirror lacked the
  exact artifact. `images.txt` gains constraint and locked-tag columns;
  `resolve-images.sh` asks the registry's `/v2/<path>/tags/list` what it
  actually has and PASSes on the locked tag (verifying its digest — a
  mismatch FAILS, that tag has drifted or been poisoned; a tag that is a
  series or a channel is declared rolling instead, since those move on every
  upstream rebuild), WARNs when it
  substitutes the newest tag in the same series AND flavour (`16` never
  becomes `16.10-alpine`, `5.26.2` never `5.26.4-enterprise`), and FAILs naming the
  constraint and the mirror's contents when nothing fits. A mirror with no
  tags-list API still installs, blind, with a WARN. Resolved refs land in
  `.env` as `CC_IMG_*` and in a new `installed.manifest` (the provenance
  record, and phase 2's rollback record). Flexibility is for third-party
  dependencies only: our own locally built images stay exact.
- **A WARN-level substitution plus a green `verify` is a supported install.**
  Capability is proven by probes, not version strings — the same principle as
  the model-capability probes.
- `setup.sh` keeps every gate that matters unchanged: the same ten phases and
  subcommand names, the same output protocol and exit taxonomy, the LLM
  catalog pause with its live per-alias probes, the embed-dimension
  measure-and-refuse guard, and the app/verify/test/boot/demo phases verbatim.
  What changed: `fetch` resolves before it pulls, `llm`/`stack` are
  `compose up -d --wait`, `validate` hands its port/reference arithmetic to
  `compose config`, and preflight now requires a compose provider (`podman
  compose`, or `docker compose` on a dev box).

Windows/Podman-Desktop live validation gates this release for the air-gapped
target; `update.sh`'s own rework is phase 2.

## 2026-09-03 — v2.21.2: speech on a phone

The two speech affordances now exist on a touch screen. The message action
row (read-aloud, COPY) was hidden below the `sm` breakpoint and
hover-revealed above it — on a phone it did not render at all. It is now a
static row under each message on narrow screens and fades in on hover only
where a pointer can hover (`@media (hover: hover)`), so tablets keep it
visible too. The composer gains a mic button beside Send — press to record,
press again to send — the touch equivalent of double Left Shift, which is
unchanged. Also: `deploy/discover.sh` maps its huggingface.co probe onto the
`CC_HF_ENDPOINT` seam, so a mirror named in `discovery.conf` is probed and
the report emits the `.env` line for the speech engine's model downloads.
Cockpit rebuild only; no manifest change.

## 2026-09-02 — v2.21.1: the triager can read the mail it dismisses

Seven capability gaps were declared on 2026-09-02. Four were the graph
curator's and the steward's partition asks, already answered by v2.20.0 (the
`graphiti` skill grant is an operator click). The other three were one wall
hit from two sides: inbox-triage proposed a 177-item bulk dismissal of mail
it had never seen — the tool pins a set from a Gmail query and the drafter
gets only the one message in hand — and, after the operator rejected it,
neither triage nor the EA could re-derive what had already been dismissed
from that sender, or why, for a review digest. No read capability over the
mailbox existed.

- **`mail-read`** — a new read-only pack, two tools. `mail_search(query)`
  runs the same Gmail search `propose_bulk_dismiss` pins and cross-reads
  every match against the ledger: work-item id, state, sender, subject,
  date, the session that handled it and the recorded dismissal reason, plus
  how many matches were never enrolled. `mail_read(ref)` opens one record —
  the message exactly as it was fed to the agent, its decision locators
  (session, covering proposal), the full dismissal rationale, the auditor's
  verdict and any operator note; a message not in the queue is read from the
  mailbox and says so. Nothing is marked, moved or deleted; the OAuth stays
  in the n8n façade as it does for the feed.
- Granted to **inbox-triage** (schema seed — the updater applies it) and the
  **EA** (template default for fresh installs; the live row is added by hand
  after this release is running, the `calendar-propose` precedent — a grant
  naming a pack the running process has never heard of fails the agent's
  next run).
- Known limit, stated in the tool: attachment metadata does not cross the
  façade. An agent that needs it says it could not see the attachment.

## 2026-09-02 — v2.21.0: speech lives in the deployment

Both deployment profiles now ship a self-hosted speech engine — `cc-speech`,
the Speaches container (Kokoro TTS + faster-whisper STT, CPU, multi-arch,
digest-pinned) — and the cockpit's voice features address it through two
new LiteLLM aliases: `cc-tts` (`/v1/audio/speech`) and `cc-stt`
(`/v1/audio/transcriptions`). Nothing about speech leaves the deployment.
The aliases are catalog rows like every other: setup registers them as
PLACEHOLDER skeletons, PAUSES, and on the re-run proves them with a real
round trip (synthesise "Central Command is listening.", transcribe it back,
require "command" in the text). An operator with hosted Whisper-convention
models points `cc-stt` at those instead; `CC_ENABLE_SPEECH=0` (single) means
both aliases are yours to point elsewhere.

- Single-node: `optional-speech.yaml` (played in the `llm` phase, model
  cache in a `speech-models` volume, `CC_SPEECH_PORT` default 8093,
  `CC_HF_ENDPOINT` seam for a Hugging Face mirror), and the API now serves
  `/api/tts`, `/api/tts/config`, `/api/transcribe`, `/api/transcribe/config`
  itself (`central_command/api/speech.py`) — the profile runs no Node
  server, so read-aloud and voice input silently 404'd there.
- k3s: `90-speech.yaml` (compute-required, ServiceLB :8093, startup probe
  budgets the first-boot model download); `web/.env` gains
  `OPENAI_BASE_URL`/`OPENAI_TTS_MODEL`/`OPENAI_STT_MODEL`/`STT_PROVIDER`
  and its own `cc-cockpit` virtual key scoped to the two aliases.
- The spine's virtual key is now scoped to `cc-default` + the two aliases.
- `deploy/AIRGAP.md`: huggingface.co and the ghcr speech image rows.

**Existing installs.** The image, the two alias rows and the wider key scope
are all new. Single: `./update.sh apply` (it now re-runs `./setup.sh llm`,
which plays the pod and pauses on the fresh aliases); then either add the
two aliases to the existing key in the proxy UI or clear `CC_LLM_API_KEY`
in `.env` so `setup.sh app` re-mints. k3s: `cc-update.sh` applies the
manifest; then `./setup.sh llm` (registers + probes the aliases) and
`FORCE=1 ./mint-keys.sh` (re-scopes the spine key, mints the cockpit key)
and restart cc-uvicorn + the cockpit.

## 2026-09-02 — v2.20.4: read it to me

The cockpit gains a speaker button: press it on any assistant message
(hover, next to COPY) or at the top of a proposal in Decisions and the
content is read aloud through the configured TTS provider; press again to
stop. It ignores the auto-speak toggle — a press is explicit intent — so
the voice-brief flow (ask by voice, hear the reply) and the point-and-listen
flow coexist. A proposal is read as a brief: the drafter and intent, the
auditor's verdict, each action's prose arguments (subject, body, comment,
summary…), and the expected effect — ids, JSON and diffs are skipped.

Groundwork for routing speech through the deployment's own LiteLLM instead
of external providers: the transcription model name is now the
`OPENAI_STT_MODEL` env seam (was a hard-coded `whisper-1`), the first-run
OpenAI TTS model/voice defaults come from `OPENAI_TTS_MODEL` /
`OPENAI_TTS_VOICE`, and `/api/tts/config` now reports a `defaultProvider`
that a browser with no saved preference adopts — `openai` whenever a key is
configured, Edge (Microsoft's endpoint) only without one. A browser with no
saved STT preference likewise adopts the server's `STT_PROVIDER`. The
speech service itself (self-hosted TTS behind `cc-tts`, `cc-stt` for the
operator's Whisper-convention models) is the next release; nothing in a
deployment's manifests changes here.
## 2026-09-02 — v2.20.3: the Inbox names the partition

A private episode recorded on a teammate's behalf (`for_agent`, v2.20.0)
rendered in the Decisions Inbox as a bare `scope: private` badge whose
tooltip said "this agent's own partition" — the one field that says where
the rule actually lands was folded into "other arguments". The operator
reviewing an onboarding write could not see the routing they were approving.

- The badge reads `scope: private → <agent>` when `for_agent` is set, with a
  matching tooltip; `for_agent` no longer appears under "other arguments".

## 2026-09-02 — v2.20.2: one model per autodiscovery task

`litellm.discovery`'s default `batch_size` drops from 5 to 1. On the first
large real drift (25 OpenAI models, 2026-09-02), two of the five-model batch
tasks blew the running model's context window mid-task — a batch multiplies
the per-model registration work (catalog reads, library lookups, the
probe-on-add result) inside one session. One model per task gives each
registration the full window; the per-agent task queue already drains any
number of tasks one at a time, so more tasks costs nothing. A schedule that
sets `batch_size` explicitly is unaffected.

## 2026-09-02 — v2.20.1: the resumed turn reaches the pane

The first live run of v2.20.0 moved all eight episodes and the curator
verified the end state — and the cockpit showed none of it. A decision
resume drives `agent.run()` directly and announces only
`conversation.continued`, which the live-transcript bridge did not treat as
"reload": the pane stopped at the proposal turn and read as stuck.

- `CcLiveBridge` reloads the watched pane on `cc.conversation.continued`;
  a source guard pins the trigger list.

Known gap: the resume turn still streams no per-tool frames (it emits no
`session.step`); the transcript arrives whole when the turn ends.

## 2026-09-01 — v2.20.0: the curator can see the patient

Onboarding recorded eight teammates' operating doctrines through the EA, and
`graph.add_episode`'s `private` scope could only mean *the proposer's own*
partition — so every one of them landed in `central_command_ea`. Asked to fix
it, the graph curator could neither read that partition nor propose a move.

- **`graph.add_episode` takes `for_agent`** (private scope only): a rule
  about how a teammate works lands in THAT teammate's partition. The target
  is visible on the proposal and must be an active roster member; omitted,
  `private` still means the proposer's own. This is the root cause.
- **`graph.rescope_episode`** — a new gated curation capability. The EPISODE
  is the unit of scope: Graphiti dedupes entities within a group, so a node
  like "operator" is shared by every episode in a partition and cannot
  follow one of them. The writer moves the episode and what only it
  produced; entities and facts shared with a staying episode are split into
  a copy in the target group. Reversible; nothing deleted. (Verified by the
  offline suite; the live-Neo4j round-trip in `tests/test_graph_curation.py`
  is opt-in, `CC_LIVE_GRAPH_TESTS=1`.)
- **Any-partition reads for the `graph-curate` pack:** `list_graph_groups`,
  `list_graph_group_episodes`, `search_graph_group` see every agent's
  private partition — the one deliberate exception to "an agent never reads
  another's partition", granted by holding the pack, never by agent id.
  Every graph read now also stamps `[group: …]` on each hit.
- The curator's charter gains the second entry point (operator-tasked
  curation, no verification_id) and the scope doctrine; the pack carries the
  same doctrine as generated guidance, so an already-hired curator gets it
  at its next run. **The charter prose itself does not auto-update a hired
  agent** — the operator adopts the new v0 text as a new charter version
  from the cockpit (or leaves v1; the pack guidance covers the mechanics).
- `docs/DESIGN.md` wrote the private group with a colon; it has been
  `central_command_<agent_id>` since the 2026-08-15 charset fix.

## 2026-09-01 — v2.19.4: a backup is fetched, never streamed

`cc-update.sh` and `backup.sh` no longer trust `kubectl exec`'s stdout for
bulk data: exec silently drops the tail of a large, fast stream and still
exits 0 — the litellm pre-update dump (125 MB of spend logs) lost its last
~300 KB on most attempts, and the updater's completion-marker guard
correctly refused to proceed. Both scripts now dump to a file INSIDE the
pod (`pg_dump -Z6 -f`, completeness guarded by pg_dump's own exit code),
then transfer it out checksum-verified with up to three retries; the
completion-marker check remains the final authority. Unblocking an
installed tree whose updater predates this fix: `git fetch origin --tags &&
git checkout v2.19.4 -- deploy/k3s/cc-update.sh deploy/k3s/backup.sh`,
commit, re-run the update.

## 2026-09-01 — v2.19.3: discovery feeds the deployment

The discovery prober and the deployment now meet in the middle — as
evidence, never as authority; `.env` remains the single decision of record.

`deploy/discover.sh`'s report gains a "Suggested Central Command deploy
seams" section: every verified finding translated into a ready-to-paste
`deploy/single/.env` line, commented out on purpose — uncommenting one is
the operator's approval, because a probe cannot see path-layout or policy
nuances. Registry suggestions are host-prefix-only with the images.txt
caveat inline.

Two seams that had no home get one: `CC_CA_BUNDLE` (a private/corporate CA
— TLS interception, self-signed mirror) and `CC_PROXY` (mandatory egress
proxy) in `deploy/single/.env`, fanned out by `setup.sh` to every name the
acquisition tools actually read (`CURL_CA_BUNDLE`, `SSL_CERT_FILE`,
`REQUESTS_CA_BUNDLE`, `NODE_EXTRA_CA_CERTS`, `NPM_CONFIG_CAFILE`;
`http(s)_proxy` with `no_proxy` pinned to loopback). AIRGAP.md's seam table
records both, plus an honest map of what `CC_CA_BUNDLE` does NOT cover
(podman pulls read the host trust store; the in-build package fetches trust
only the base image's roots).

`setup.sh preflight` cross-checks `.env` against `discovery.env`'s observed
classes when a discovery run exists — a resource discovery saw fail with no
seam set is a WARN naming the seam; the operator's conf file is deliberately
never read. `setup.sh diagnose` includes `discovery.env` (classes only) in
the support bundle and points at the report rather than inlining it (the
report names internal hosts).

The /setup skill now reads `deploy/discovery.out/` as its environment
briefing: pre-filling air-gap elicitation from discovery-verified answers,
consulting the report and raw/ evidence on network-shaped failures before
proposing a cause, and recommending /discover instead of iterating blind —
with the standing guardrail that a `DISCO_INSECURE` diagnostic never
becomes disabled verification in deploy config. /discover's closing step
tells the operator to leave `discovery.out/` in place for exactly this.

## 2026-09-01 — v2.19.2: a deleted manifest takes its resource with it

`kubectl apply -f deploy/k3s/` creates and updates but never deletes, so a
resource whose manifest left the tree ran forever: v2.18.4 replaced Adminer
with pgweb on the same anchor `hostPort 8092`, the orphaned `cc-adminer`
deployment kept the port, and `cc-pgweb` sat `Pending` with
`FailedScheduling` from the moment it shipped. New
`deploy/k3s/removed.txt` is the explicit tombstone list — one
`<namespace> <kind> <name>` line per resource whose manifest was removed —
and `cc-update.sh`'s manifests phase deletes each line with
`--ignore-not-found`, so re-runs and fresh installs are quiet no-ops.
Seeded with `cc-adminer`; applying this release performs that delete and
pgweb schedules. Removing a manifest now means adding its tombstone, and
`tests/test_k3s_removed.py` guards both failure shapes: a malformed line,
and a tombstone naming a resource some manifest still declares (which the
very next apply would resurrect).

## 2026-09-01 — v2.19.1: an embedding is never served from memory

LiteLLM's redis response cache no longer covers `/v1/embeddings` — in both
proxy config sources (`deploy/pi/litellm/config.yaml` and the single-node
profile's inline copy in `deploy/single/stack-llm.yaml.tmpl`),
`cache_params.supported_call_types` now lists only chat-completion call
types. With embeddings cached, a batch mixing cache hits and misses came
back **misaligned**: miss rows received a neighboring cached input's vector
(reproduced live against the proxy). Graphiti embeds each episode's entity
names as one batch, so any batch containing an already-seen name silently
corrupted graph `name_embedding`s — 16 clusters of *different* entities
carried byte-identical vectors, flooding the graph audit's
duplicate-entities report with false 100% pairs and cross-wiring semantic
recall. A new guard test (`tests/test_litellm_cache_call_types.py`) walks
both config sources so neither a hand edit nor the gated
`litellm.apply_config_change` capability can quietly re-add embedding
caching. Cached embeddings bought nothing on a local embedder; correctness
was the only thing at stake. (Existing deployments: after updating, re-run
`scripts/oneoff/reembed_graph.py --apply` — clear `embedding_model` stamps
first to force a full pass — to repair any vectors written while the cache
was live.)

## 2026-08-31 — v2.19.0: the update is ready before you ask

Two changes: staged updates, and the end of the air-gap bundle mechanism.

**Updates now prepare themselves.** The moment a version check sees a newer
release — the hourly poll, a tab regaining focus, or the Settings "Check for
updates" button — the cockpit server writes `/run/cc-update/stage-trigger`
and the new root one-shot `cc-update-stage.service` runs `cc-update.sh
stage`: it resolves and version-gates the same target the apply would, then
runs every changed image build with the new `CC_BUILD_ONLY=1` mode of the
three build scripts — layer caches warm on both nodes, nothing imported, no
ref touched, no service stopped. Importing at stage time would replace the
running bytes under the tag the updater's rollback preserves, which is why
staging is a cache and a proof, never a source of truth the apply must
trust: the apply pipeline is unchanged and simply fast-forwards through the
warm caches, so the long pole (the Chromium build) is paid before anyone
commits to downtime, and a build that would fail fails in the background
with a retry button instead of mid-update.

The dialog's "Apply update now" button now appears only when
`/var/lib/cc-update/stage.json` says the offered version is staged (with an
honest fallback when the stage units aren't installed), shows "Preparing the
update…" while builds run, and surfaces a stage failure with `journalctl -u
cc-update-stage` and a retry. Two companions fix the stale-button trap the
old flow had: the dialog re-reads VERSION the moment its own run reaches a
terminal state (previously the badge and both apply buttons kept offering an
update that was already installed until the next hourly poll), and
`POST /api/update/apply` now refuses a target equal to the installed version
server-side, so a stale click can no longer re-run the whole pipeline
against itself.

Operator action on the anchor node after applying this release:
`sudo cp deploy/k3s/cc-update-stage.{service,path} /etc/systemd/system/ &&
sudo systemctl daemon-reload && sudo systemctl enable --now
cc-update-stage.path` (the updater installs future changes to these units
itself, but cannot enable a unit that predates it).

**The air-gap bundle mechanism is gone.** The discovery approach won:
`deploy/discover.sh` maps what a restricted network can actually reach and
its report names the mirror to write into each `.env` seam, so the
export/import bundle (`deploy/single/bundle.sh`, its k3s sibling
`deploy/airgap-image-tarballs.sh`, the `CC_SOURCE_<X>=bundle` /
`CC_BUNDLE_DIR` seams and every branch that read them in the single-node
`setup.sh`/`update.sh`) is removed rather than left as a second,
never-exercised path. `deploy/AIRGAP.md` and the single-node README are
rewritten around discovery-first; `images.txt` keeps its digest-pinned
manifest role unchanged. Existing `.env` files need nothing: the removed
variables were opt-in and default-off.

## 2026-08-31 — v2.18.5: the graph fits in a pocket

Phone-reported fixes to the cockpit Graph panel (`web/src/features/graph/
GraphView.tsx`). The search row now wraps and the input takes the remaining
width with a 160px floor, so a narrow screen no longer crushes it to an
untappable sliver. Expanding a collapsed cluster works by touch: the
expand-collapse extension's "+" cue and cytoscape's `dbltap` are both
mouse-hit-tested and never fired on a phone, so the panel now detects the
double tap itself from plain `tap` events (two taps on the same supernode
within 500 ms) — identical behavior for mouse double-click and touch
double-tap.

## 2026-08-31 — v2.18.4: the doors unlock where the perimeter already holds

Single-operator convenience pass over the new links, on the standing posture
that the tailnet is the perimeter. The DB UI ships as **pgweb** instead of
Adminer: `PGWEB_DATABASE_URL` auto-connects to the spine at boot, so the
Systems link opens straight into the schema with no login form — the
connection string in the manifest is the same in-tree default credential
`20-postgres.yaml` already declares, so nothing new is disclosed
(`deploy/k3s/85-pgweb.yaml`, image pinned 0.16.2, amd64+arm64). Neo4j auth
is disabled (`NEO4J_AUTH=none`, replacing the secret ref) so Neo4j Browser
connects without a password; the manifest comment records exactly what that
buys, what it costs (any tailnet device can write to the graph over bolt),
and the one-line revert. LiteLLM's admin UI and n8n keep their logins on
purpose — the LiteLLM UI fronts stored provider keys and n8n has no
supported no-auth mode; the browser password manager is the right tool for
both — and the cockpit's own session auth is load-bearing (it fronts the
approval gate) and is not in scope for removal.

## 2026-08-31 — v2.18.3: every system earns its link

The Systems page stops being a launchpad with half its doors painted on.
Neo4j Browser becomes reachable the same loopback-only way bolt already
was: `cc-graph-bolt.service` forwards 7474 alongside 7687 (Neo4j itself
stays ClusterIP-only; tailnet reach is an explicit tailscale-serve entry on
top, TLS page + TLS-terminated bolt websocket). New `deploy/k3s/85-adminer.yaml`
adds Adminer — a stateless, credential-free Postgres UI pinned to the anchor
on loopback hostPort 8092, login typed per-session — so the operator can
view/inspect/fix the spine without psql. The control-plane API's Swagger
moves under its /api prefix (`/api/docs`) and the cockpit server proxies
those two GETs same-origin, so the link works wherever the cockpit is
viewed with no new port exposure; the sandbox runner's and crawler's
Swagger pages link through display-only `CC_SANDBOX_DOCS_URL` /
`CC_CRAWLER_DOCS_URL` (unset = no link, like every `*_UI_URL`), and Adminer
through `CC_DB_UI_URL`. System entries can now carry a `link_label`
("Swagger" instead of "Open"), asserted end-to-end by the wire-shape test.
`verify.sh` gains the Adminer and 7474-forward probes.

## 2026-08-31 — v2.18.2: the cockpit stops fighting the pointer

Graph panel interaction fixes, found live. Scroll-zoom moves at cytoscape's
full rate (`wheelSensitivity` 0.25 → 1). The expand-collapse extension's cue
canvas defaulted to z-index 999 — above the detail drawer — so drags and
scrollbar grabs inside the drawer fell through and panned the canvas; it now
sits below the drawer (cue clicks are hit-tested via cytoscape taps, not the
canvas, so nothing is lost). A collapsed community expands on double-click
as well as its "+" cue. The app shell drops `scrollbar-gutter: stable
both-edges` on `html`, which reserved a permanent scrollbar-width strip on
BOTH viewport edges. The Activity page's infra-logs link inherits the page's
own scheme instead of hard-coding http (a tailscale-serve TLS listener on
9428 answered the hard-coded form with a raw protocol error).

Decisions inbox: `graph.create_edge` / `graph.update_edge` proposals now
render the fact as a quoted claim with labelled `valid from` / `invalid at`
rows — the validity window is part of what the operator approves, and an
absent bound states its real executor semantics (create: stamped as becoming
true today; update: unchanged) instead of hiding in the args JSON.

## 2026-08-31 — v2.18.1: the docs catch up to the ten-phase ride

Documentation-only truth-up after a cross-check of every deployment/setup
doc against the scripts. The 2026-08-28 rework that made
`deploy/single/setup.sh` run the whole ride (`fetch`, then
`test`/`boot`/`demo` — ten phases) had drifted out of the prose: the /setup
skill still carried the pre-rework hand-conducted walkthrough (manual
pytest, manual uvicorn boot, manual demo POST) alongside the rule saying
not to; the skill frontmatter, `deploy/single/README.md`, the root
`README.md` and `CLAUDE.md` listed six-, seven- or nine-phase variants; two
exit-code summaries omitted the load-bearing exit 3. All now state the ten
phases and 0/1/2/3; the skill's podman path is renumbered to Phase 0
(elicit) / 1 (run `./setup.sh`) / 2 (interview) / 3 (integration proof +
go-live), with the k3s substrate keeping the hand-conducted demo and its
interview-before-first-boot ordering. Also: the k3s README no longer
hardcodes a `verify.sh` assertion count (it drifts by design), and the
orphaned `deploy/k3s/migrate-from-docker.sh` (superseded by the completed
one-time v1→v2 cutover; never referenced by any runbook) is deleted. New
guard `tests/test_setup_phase_docs.py` pins the four prose phase lists and
their exit-3 mentions to `setup.sh`'s own phase loop, so the next phase
change fails the suite instead of shipping stale docs.

## 2026-08-31 — v2.18.0: the environment speaks first

`deploy/discover.sh`: an exhaustive environment-discovery prober for
restricted and air-gapped networks — ~70 commonly needed external resources
(package indexes, container registries and their separate token/blob hosts,
forges, OS archives, developer tooling, AI hosts, CDNs), each classified by
failure MODE (DNS / refused / timeout / TLS interception / proxy-auth /
auth / denied / throttled), because the mode is the diagnosis. Detects TLS
inspection even when every probe passes, captive portals, clock skew, and
object-store 403s that actually prove reachability. Writes a gitignored
`discovery-report.md` (the environment guide) plus sourceable
`discovery.env` facts; elicitation is config-and-rerun via gitignored
`discovery.conf`. The new `/discover` skill conducts the loop under the
/setup contract (script is the spine, agent is the exception handler), and
`deploy/AIRGAP.md` gains the Step 0 section mapping report findings onto
the existing seams. Prior-art research found no tool that classifies egress
failure modes; the classifier ships with an offline selftest.

## 2026-08-31 — v2.17.3: the partial-availability playbook

`deploy/AIRGAP.md` gains a per-source table: when exactly ONE external
source is unavailable and everything else is mirrored, the smallest move
that covers it — apt-less installs via the three prebuilt-image bundles,
the cockpit's Node runtime from the official tarball instead of NodeSource,
per-artifact `CC_SOURCE_<X>=bundle` for the rest. Everything in the table
is existing machinery; the release is the map, not new code.

## 2026-08-31 — v2.17.2: the public orientation sheds the instance

`CLAUDE.md` is public-facing and now reads like it: it orients any
deployment, not this one. Everything specific to the reference instance —
node names and addresses, checkout paths, backup locations, the operator's
release/deploy workflow, the model fleet, incident dates and war stories —
moved to the operator's private instance repo, loadable per-session via a
gitignored `CLAUDE.local.md` (now in `.gitignore`). The product-level bite
marks stay, compressed to the rule and its mechanism; generalizable k3s
placement/exposure facts stay under "Deployment profiles". No code changes.

## 2026-08-31 — v2.17.1: a replayed consult reuses the draft that survived

Fixes the duplicate-side-effect window found in the 2026-08-31 operational
audit (two real Jira issues, TASKS-61 and TASKS-62, created 14 seconds apart
from one request). A consulted specialist's drafted proposal commits inside
`consult()`, but the asker's own consult-wait park commits later, in the
caller — so a process death in between left a live proposal with nobody
parked on it, and the retry sweep re-drove the asker's whole turn. The
re-run specialist's duplicate check sees only committed world state, never a
sibling still AWAITING_HUMAN, so it drafted a second real proposal.

- `consult()` now opens with a replay guard: a running asker session can
  only coexist with a live draft of its own making through that crash
  window, so the replay reuses the surviving AWAITING_HUMAN proposal (same
  specialist, keyed on `origin.caller_session_id`) instead of re-running the
  specialist — the same arm-before-run discipline `resume_park` enforces,
  one level deeper. A decided draft never short-circuits a new consult.
- The reuse is loud: `agent.consult_draft_reused` lands on the audit trail,
  and the asker parks on the existing specialist session exactly as if the
  draft were fresh.
- New `repo.live_consult_draft()`; regression-tested in
  `tests/test_consult.py` (replay reuses, decided draft does not).

## 2026-08-31 — v2.17.0: the great scrub — every file read, every loose end pulled

An exhaustive file-by-file review of the whole tree (~30 read-only audit
agents over every non-vendored file, plus a live-deployment sync audit that
came back clean: cluster, schema, config and running bytes all match the
release). What it found is fixed here; the diff is deletion-heavy on purpose.

- **The kanban board stops promising writes the backend refuses.** The task
  board is deliberately read-mostly (a task is the operator's ask, verbatim)
  — but the vendored UI still carried a full edit-and-save drawer whose
  PATCH always 400'd, Create-dialog Status/Priority pickers the backend
  never read, a same-column drag-reorder that silently self-reverted on the
  next poll, and a proposal inbox polling a hardcoded-empty endpoint every
  5s. All excised; the drawer is a read-only detail view with the levers
  that actually work (execute/abort/resume/cancel). The `nerve-kanban`
  cockpit skill — which documented the upstream API wholesale, wrong
  statuses and four nonexistent endpoints included — is deleted.
- **Dead cockpit levers removed**: the unreachable "Restart OpenClaw
  Gateway" dialog/spinner/banner (its trigger was removed long ago; the
  backend route 500s here and is now documented inert in `web/VENDORED.md`),
  and session rename (the gateway no-ops `sessions.patch` labels, so a
  rename showed then silently reverted). The dashboard hook's listeners for
  event kinds nothing emits (`memory.stored`, `tokens.update`, …) are gone,
  and the cc-nerve startup banner logs the real product version instead of
  the vendored fork's 1.5.3.
- **Skill docs corrected where an agent would faithfully do the wrong
  thing**: the Jira tool surface now documents `jira_list_projects` (the
  read built 2026-08-15 to end project-key guessing — it was invisible to
  the skill) and `jira.create_project`; the createIssue error example lists
  all six issue types; the Confluence `set_labels` self-contradiction is
  resolved (it is additive); the conventions skill teaches the **Dismiss**
  verdict (withdrawn, folds released, drafter never resumed) alongside
  approve/reject; deployment-facts refreshed to the three locally-built
  images and current manifest set.
- **The k3s runbook can produce a working install again**: a "label the
  nodes" step (`cc-role/anchor` / `cc-role/compute`) — every manifest
  schedules by those labels and an unlabeled cluster leaves every pinned pod
  Pending with no event saying why. `install-gvisor.sh`'s proof pod uses the
  label now, not a hostname. `deploy/pi/.env.example` documents
  `CC_COCKPIT_ORIGIN`. CLAUDE.md's intro no longer claims a Docker CE
  single-node deployment.
- **Docs synced to shipped reality**: DESIGN.md's status table caught up on
  six stale rows (the EA tour, activity coverage, self-directed learning —
  built and enabled by default, previously undocumented anywhere public —
  Confluence capture, setup-onboarding, the graph-curation capability
  count) and gained rows for bulk-dismissal and the MCP sandbox; stale spec
  headers marked shipped; the skills-library spec records that
  `agent_capability_gate`/`resolve_gate` was never built; `VENDORED.md`'s
  JOURNAL pointer follows the instance-repo move; `docs/vendor/README.md`
  lists `model-library/`; `scripts/oneoff/README.md` stops calling
  `reembed_graph.py` spent (it is the standing embedding-swap procedure) and
  `extend_lib_jira.py` — an unguarded live write at import time against a
  retired n8n workflow — is deleted.
- **Code hygiene with teeth**: `ProposalStatus` gains the `WITHDRAWN` member
  the gateway was writing as a raw string; `build_agent_for` no longer lists
  `"auditor"` (a falsy-packs fallthrough would have handed the gate-auditor
  the inbox-triage toolset if the path were ever reached); the catalog
  message-id format is built from shared constants in both the Python
  builder and the enrollment SQL, pinned by a test; 23 `endswith("1")`
  command-tag checks normalized to the safe `" 1"` form; the systems-panel
  TCP fallbacks stop defaulting to the retired port 5432; dead `RiskTier`
  enum removed; stale module docstrings/comments (graphiti compose-era
  topology, the abandoned generic-MCP-wrapper plan, repo.py's imaginary
  future pool) now tell the truth. New tests drive `litellm.discovery` and
  `sandbox.run_script` through the real `engine.fire()` path so a handler
  return-shape change can no longer silently kill `heartbeat.completed`.
- The operator's first name, found in one tracked spec, is scrubbed
  (forward-only; the pre-push identifier list now catches the pattern).

Deliberately deferred, on the record: a `repo.py` connection pool (real
engineering change, its own release) and the GV identifier rename (already
earmarked). Suites: 1711 Python + 1720 frontend tests green.

## 2026-08-31 — v2.16.0: a running agent shows its hand, and dismissals stay findable

- **The transcript pane shows a run's prompt while the model is still
  thinking** (`runtime/run.py`): the live snapshot now persists the OUTGOING
  `ModelRequest` at every request boundary, not just the history after each
  response. Before this, nothing landed until the first model response — and
  on the local models the first turn dominates a oneshot run's wall-clock,
  so the operator watched an empty pane with no hint of which document or
  task the run was on. A trailing request is exactly the shape a
  continuation park already persists, so every downstream reader tolerated
  it from day one; the next boundary's snapshot overwrites it with the
  response. Tool returns now also surface before the model's next answer.
- **Confirmed dismissals are findable again**: the Decisions history view
  (`decisions.history`) now carries `processedItems` — the recent PROCESSED
  work items — rendered as read-only rows after the proposal history. Until
  now confirming a dismissal made the item vanish with no history surface at
  all (140 rows were invisible on the live deployment). Wire shape pinned by
  a backend test.
- **Settings drawer sheds three vestigial controls**: the Gateway URL and
  Auth Token inputs (display-only in this deployment — the server resolves
  the real gateway and injects the token itself) and the Sign Out button
  (auth is not used single-operator). Reconnect, the status indicator and
  the disabled restart button stay.
- The run notice reads "This is an agent run" now, not "a agent run".

## 2026-08-31 — v2.15.1: a source id must be a slug

- Found live on the first real Sources-panel use: the Add-source form let a
  BLANK id through and `POST /api/sources` accepted it, creating a row that
  no route could ever address again ("Walk now" posts to
  `/api/sources/{id}/walk`). The id is now validated as a URL-safe slug at
  the backend (the guard every caller gets) with a matching client-side
  check and message in the form. The one malformed live row was removed by
  hand (it had no catalog rows attached).

## 2026-08-30 — v2.15.0: the graph learns to arrange itself, and to answer for its own quality

- **Layout that stays put** (`web/src/features/graph/GraphView.tsx`): the
  panel's force layout is fCoSE now (spectral init + force refinement,
  `cytoscape-fcose`), and an incremental merge keeps existing node positions
  — expanding a neighborhood no longer reshuffles the canvas the operator
  was reading. Labels drop out below a zoom threshold instead of smearing
  into noise, and the DetailDrawer gains a display-only "Remove from view"
  distinct from the destructive curation Delete.
- **The graph audits itself — read-only** (`GET /graph/audit`,
  `neo4j_reader.audit()`): duplicate-entity candidates by name-embedding
  cosine (core `vector.similarity.cosine`, no GDS plugin) unioned with
  exact-name matches where an embedding is missing (a node without one is
  invisible to semantic search — the known half-write class), duplicate live
  edges between the same node pair, and structural health per scope:
  isolated, untyped and unembedded entities, plus dangling edges whose
  dual-stored endpoint uuids disagree. Surfaces problems as data; every fix
  still goes through the existing curation routes. Wire shape pinned by a
  backend test.
- **An Audit panel in the cockpit** drives it: run per scope with an
  editable similarity threshold, click a finding to load the nodes onto the
  canvas, curate with the existing merge tooling.
- **A Cluster toggle** collapses Louvain communities (3+ members) into
  expandable supernodes (`graphology` + `cytoscape-expand-collapse`), so
  "Show all" reads as a map of clusters rather than a hairball. Clustering
  is a snapshot — merged-in nodes stay loose until re-toggled — and every
  curation path unclusters first, because the extension genuinely removes
  collapsed children from the graph.

## 2026-08-30 — v2.14.0: publication — the wiki remembers what it believes, and why

_(v2.13.0 was reserved for a concurrent session's in-flight release; that
release ultimately shipped as v2.15.0, so the gap is permanent and
deliberate.)_

- **Claims capture** (Decision 9, slice 7): when a wiki-agent Confluence page
  proposal executes, every evidence citation becomes a durable `wiki_claim`
  row stamped with its evidence version at write time (catalog head
  version_no; graph/operator pointers as-is — append-only records don't
  drift; jira/confluence stamped with the time). Page updates retire the old
  claim set and insert the new one — regeneration is idempotent, the ledger
  keeps history. Non-fatal by construction: a capture failure emits
  `wiki.claims.capture_failed`, never fails an executed proposal.
- **Staleness is computed, never stored**: `wiki_claim_states` derives
  supported / stale (evidence has a newer catalog version) / unsupported
  (evidence rescinded — beats stale: there is nothing to re-verify) at read
  time. v1 machine-checks catalog evidence; graph/jira/operator supersession
  hooks are future wiring. `GET /api/wiki/claims` is the operator surface.
- **`wiki.freshness` heartbeat action** (seeded disabled): sweeps claim
  states, emits `wiki.claims.stale` only when a page's stale-set CHANGED
  (sha256 of the sorted claim ids — the same digest keys the repair item's
  message_id, so emit-suppression and enrollment idempotency can never
  disagree), and enrolls one `kind='wiki_repair'` item per page, capped per
  tick, `thread_id = the stale catalog lineage` so the relatedness lock lands
  the steward's graph update before the page repairs.
- **The repair path**: `wiki_repair` dispatches to `wiki_agent.run_repair` —
  a labelled brief of each stale/unsupported claim, its evidence, and what
  changed; the agent re-verifies or corrects and proposes the gated page
  update, which re-captures a fresh claim set.
- **Stale-page annotation, ladder-shaped**: `CC_WIKI_ANNOTATION_MODE=off`
  (default) — staleness reaches pages only through gated repair proposals.
  `auto` is the operator's graduation flip: a deterministic template panel
  between owned markers, spliced idempotently, never touching authored
  prose, stamped `system:wiki-freshness` with a `wiki.page.annotated` event.
- **`catalog-read` pack**: the wiki agent can finally see the library —
  `catalog_list_documents` / `catalog_get_document` read tools (latest
  version's text only, capped), seeded grant + template parity.

## 2026-08-30 — v2.12.0: the Confluence watcher, document auditing in shadow, and gated catalog tags

- **Document dismissals now audit — shadow-first, in their OWN class**
  (slice 6): the auditor re-derives "no action needed" from the document
  itself, booking verdicts under `dismissal.confirm.document` with its own
  mode knob (`CC_AUDITOR_DOCUMENT_MODE`, default `shadow`) — email may be
  active while documents accrue their own agreement evidence; one class
  going active never carries another with it. `audit_kwargs_for_kind` is
  the one seam all three audit call sites route through. Agreement
  reporting is class-scoped, so the records never blend. Auto-confirmation
  begins only when the operator flips the knob.
- **`catalog.tag` — the steward can propose catalog curation** (Decision 7's
  metadata class, gated for now; auditor-agreement autonomy graduates later
  on evidence): replace/add/remove a document's tags ("current as of",
  "superseded", "draft", …) through the full five-site capability plumbing
  (ARG_SPECS, registry, executor handler, `catalog-propose` pack, steward
  template). Every parity guard extended. NOTE for the operator: the LIVE
  steward was hired before this release — grant it `catalog-propose` by
  hand (`insert into agent_grant … on conflict do nothing`); a fresh
  install gets it from the hire template. Ungranted, it simply never
  proposes a tag.

- **`kind: 'confluence'` sources** (slice 5): scope by `config.cql` or
  `config.space_keys`, always `type = page`, incremental walks via a
  `lastmodified >=` cursor ordered ascending (the 2026-07-29 record's
  Decision 3 — CQL crawls are ground truth; the air-gapped work target has
  no webhooks anyway, so this is the target shape, not a stopgap). Page
  bodies extract through the same seam; `lineage_key` is the page id;
  version meta carries the Confluence version number, timestamp and space.
- **Cursor overlap is configurable** (`cursor_overlap_minutes`, default 2 —
  CQL is minute-granular) with a documented caution: Confluence evaluates
  bare CQL date literals in the API user's PROFILE TIMEZONE — set that
  account to UTC or raise the overlap past the offset, or increments can
  silently skip pages. Re-reads are free (content-hash idempotency).
- **No missing-detection on increments, deliberately** — a CQL window only
  sees changed pages, so marking the rest missing would be the false-missing
  trap; deletion detection waits for the occasional full-crawl reconcile.
  Per-page fetch failures are counted and skipped, never abort the walk.
- `search()` now surfaces the CQL result's top-level `lastModified` as
  `last_modified` (additive) — the only API carrier of a page's "when".
  Enrollment needed zero changes: the sweep is kind-agnostic.

## 2026-08-30 — v2.11.0: documents ride the ledger — the deterministic tier and enrollment land

- **Cross-lineage exact dedupe** (slice 3): a newly-observed file whose
  extracted-text hash matches the latest version of any ACTIVE document —
  across every source — becomes a location link to that document, never a new
  lineage. Only when extraction was clean: raw-bytes hashes of scans never
  merge lineages.
- **The enrollment sweep** (`ingest/catalog_enroll.py`, slice 4): each clean
  catalog version becomes one `kind='document'` work item on the existing
  ledger — `thread_id = the lineage id` (the relatedness lock serializes a
  lineage), `received_at = seen_at` (the claim query's newest-first order does
  the rest), `feed='backlog'` so live email always outranks catalog work.
  Head versions are full reads; older versions are labelled unified diffs
  against their already-processed newer neighbour, with the ratified
  rewrite fallback (>~half the document changed → full text). Two mechanical
  outcomes cost no agent time: whitespace-only revisions AUTOFOLD
  (`catalog.version.autofolded`), unreadable extractions are stamped and
  skipped. Per-source pacing via `config.pace_per_walk` (default 25/sweep);
  enrollment is idempotent so the remainder enrolls next sweep.
- **`source.walk` heartbeat action**: walks every enabled source then enrolls
  at its pace — deterministic end to end, quiet-eligible (a tree nobody
  touched costs no history), seeded every-30-min and DISABLED. One dead
  source records its error and the sweep continues.
- The walk route now returns the enrollment summary; `catalog_overview` and
  the Sources panel gained the `unenrolled` backlog count. The dispatcher and
  steward needed zero changes — the diff shape is built at enroll time and
  `_handle_document` reads `payload.text` as ever.

## 2026-08-30 — v2.10.0: the Sources panel — and the email feed is its first row

- **Sources panel in the cockpit** (sources-catalog slice 2): a new top-level
  view listing every source — filesystem sources with their catalog counts
  (documents/versions/locations/missing/rescinded), add/edit (id, name, root,
  globs), enable/disable, "Walk now" with the summary shown inline, and the
  per-source document table with rescind (reason required) / reinstate. Plain
  responsive grid, so the `@container` scoping trap has nothing to bite.
- **The email feed appears as its first row** — the visibility retrofit
  Decision 2 promised. Synthesized at READ time from live truth (never a
  stored row — a DB copy of env config is drift waiting to happen):
  `CC_FEED_*` settings, the backlog-sweep cursor, the `feed.poll` schedule's
  `last_fired_at`, and a ledger census by state (enrolled/pending/processed/
  failed). Read-only by the ratified default; configurability is the
  operator's later call. `POST /sources/{id}/enable` 409s for it, naming
  `CC_FEED_ENABLED`.
- **Wire discipline**: `tests/test_sources_wire.py` pins every key the panel
  reads, for both row kinds — the hand-declared-interface drift class the
  cockpit is documented to suffer. New `cc-sources.ts` Hono forward.
- **Two stale frontend tests fixed** (pre-existing failures, unrelated to
  this change): the upload-config default test still expected the pre-cap
  4 MB (50 since 2026-08-20), and the auth test asserted a `/api/health`
  route that has never existed (the health check is `/health`). The frontend
  suite is fully green again.

## 2026-08-30 — v2.9.0: the library exists — sources catalog slice 1, and the wiki learns how it will forget

- **The document catalog is real** (sources-catalog spec slice 1): four new
  tables — `source` (governed data: kind, config, cursor, enabled=false by
  default), `catalog_document` (stable lineage identity per source+key, with
  RESCINDED as a status flip that never deletes), `catalog_version`
  (monotonic per lineage, content-hash of extracted text), `catalog_location`
  (every uri a lineage appears at, `missing_at` when a walk stops finding
  one). Inventory only — nothing enrolls into the work ledger yet; that is
  slices 3/4 by the ratified order.
- **A filesystem watcher walks it** (`ingest/watcher.py`): deterministic, no
  LLM — extract, hash, record; new version only on content change; idempotent
  re-walks write nothing and emit nothing (the material-events rule). Per-file
  read/extract failures land in that version's meta and never abort the walk.
  Closed watcher registry: an unknown source kind fails loudly.
- **The extraction seam is shared now** (`ingest/extract.py`): the markitdown
  machinery hoisted from the chat-attachment gate, which delegates to it
  unchanged — the gate keeps its refuse-on-empty contract; the watcher records
  `extraction: empty|failed` instead (a scan is an inventory fact, not an
  error). OCR-at-watcher-time is the noted upgrade path.
- **Operator levers**: `GET/POST /api/sources`, `POST /api/sources/{id}/walk`
  (409 while disabled), `GET /api/catalog/documents`, and
  rescind/reinstate with a mandatory recorded reason — direct internal-state
  actions, same posture as hire/retire. The Sources panel is slice 2.
- **Decision 9 amended into the sources-catalog spec** (out of the OpenWiki
  discussion): every wiki citation becomes a durable claim row with its
  evidence version recorded at write time; staleness is a deterministic
  version comparison (no stored flag — supported/stale/unsupported are
  computed); repair is scheduled, paced ledger work, never event-triggered
  churn; operator statements go stale only by explicit supersession. The
  `wiki_claim` table ships now, empty, so slice 7 needs no migration.

## 2026-08-30 — v2.8.1: curation writes stamp their embeddings, and the migration runbook is written down

- **`neo4j_writer` stamps every embedding it stores** with
  `embedding_model` + `embedding_dimensions` — the same properties
  `scripts/oneoff/reembed_graph.py` keys its resumability and `--verify`
  on. Before this, only the migration script stamped, so all curation-
  written vectors read `<unstamped>` and `--verify` was meaningful only
  immediately after a full `--apply`. A degraded write (embedder
  unreachable → no vector) nulls the stamp too: stamp-iff-vector is the
  invariant, guarded by a live-graph test. Rows written before this
  release stay unstamped until the first migration touches them.
- **The embedding-migration runbook is canonical now**
  (`skills/graphiti/references/operations.md`, "Changing the embedding
  model"): same-dimension swaps still require a full re-embed (different
  models' vectors are not comparable at any width); different-dimension
  swaps additionally change the three hand-synced declarations together.
- **Corrected a false claim in four comments**: there is NO Neo4j vector
  index (verified live 2026-08-30 — graphiti scores similarity per-row
  with `vector.similarity.cosine()`), so "corrupts the index" is really
  "silently breaks similarity search", and no index-rebuild step exists
  in a migration.
- v2.8.0's operator sequencing was performed live in the same session:
  `cc-embedding`/`cc-rerank` rows completed (the UI-created `cc-rerank`
  was missing its api_base and fell through to Cohere's cloud — 401),
  both graphiti keys re-scoped with TRANSITION scopes (old + new names,
  so the running pod keeps working until this release deploys), and the
  app's `CC_EMBED_ALIAS` moved to `cc-embedding`. Tighten the key scopes
  to the new names only once v2.8.x is live, if desired.

## 2026-08-30 — v2.8.0: every consumer addresses a cc-* role alias, and the real models keep their own rows

- **`cc-embedding` and `cc-rerank` are the new ROLE aliases** (operator
  decision, 2026-08-30): every Central Command consumer now addresses a
  `cc-*` role — `cc-default` (agents), `cc-embedding` (graphiti embedder,
  `config.py embed_alias`, the curation writer), `cc-rerank`
  (`GRAPHITI_RERANK_MODEL`) — so a role can be re-pointed in the LiteLLM UI
  without touching the app. The real local models (`qwen3-embedding-local`,
  `qwen3-rerank-local`, `qwen3.8-27b`, …) keep their own rows; two rows onto
  one upstream is the pattern, not duplication. This is parity with the
  single-node profile, which already shipped `cc-embedding`.
  `gpt-4.1-nano` deliberately stays: graphiti_core's fallback reranker
  addresses that literal name and renaming it would grow our patch surface
  for a dormant path.
- **Re-pointing `cc-embedding` is a migration, never a swap** — vectors from
  a different model live in a different semantic space even at the same
  1024 dimensions, so hybrid search silently degrades until the graph is
  re-embedded (`scripts/oneoff/reembed_graph.py`). The declaration, the
  graphiti config and `setup.sh`'s CC_EMBED_DIM refusal all say so now.
- **OPERATOR SEQUENCING before installing this release**: the live proxy
  must serve the two new aliases first, or graphiti's embedder/reranker
  calls fail on restart. In the LiteLLM UI, add `cc-embedding` and
  `cc-rerank` as copies of the `qwen3-*-local` rows (cc-rerank keeps
  `cohere/`, api_base ending `/v1/rerank`, mode rerank), then re-scope (or
  FORCE=1 re-mint) `EMBEDDER_API_KEY` → `["cc-embedding"]` and
  `RERANKER_API_KEY` → `["cc-default","cc-rerank"]`. Existing minted keys
  are scoped to the old names and will 401 the new ones. `CC_EMBED_ALIAS`
  in the app's `.env` may stay on `qwen3-embedding-local` (still served) or
  move to `cc-embedding` — setup only writes the default when unset.

## 2026-08-30 — v2.7.0: the graph panel says "scope", not "group_id"

- **Graph groups render as scope in the cockpit.** The graph panel's node
  badge, group filter and create-entity dropdown now label each Graphiti
  `group_id` as **Public** (the shared write group, the configured read
  groups, any steward's domain — everything in every agent's read set) or
  **Private · \<agent\>** (that agent's own `private_group` partition,
  matched against the roster, never by splitting the id). Unrecognised
  groups render public rather than "private to nobody", and the raw
  `group_id` stays one hover away in the tooltip. Classification is
  server-side: `/graph/status` carries a new `groups` list (`id`, `scope`,
  `agent_id`) beside the unchanged `group_ids`, with a wire-shape test
  pinning it — the cockpit renders what the gateway says, it doesn't
  re-derive tenancy rules. Display only: scope is still chosen at propose
  time (`graph.add_episode`'s `shared`/`private` enum) and re-scoping an
  existing node remains deliberately out of scope.

## 2026-08-30 — v2.6.0: the updater applies the declared LiteLLM policy, and the declaration matches the proxy again

- **`cc-update.sh` runs `policy.py --apply` after a healthy update** — a
  release that changes `model-preferences.yaml` is not live until the
  declaration reaches the proxy's DB, and that step was the operator's to
  remember (it was forgotten exactly once, which is once too many — and by
  design it could not be remembered before the update, because the file it
  applies arrives WITH the release). WARN-only on failure: the code deploy
  is healthy and a tree rollback cannot fix a proxy-side refusal;
  `verify.sh --check` stays red until the operator re-runs it. Standing
  limit: like a changed `cc-update.service`, this block takes effect on
  the NEXT update after the one that ships it.
- **The `claude-*` declarations are retired** (commented, not deleted) —
  the operator removed the three models from the proxy on 2026-08-30
  (registered-but-401 since the clean install took the old
  `anthropic-main` credential). `policy.py --apply` refuses a
  declared-but-absent model by design, so the declaration now matches the
  operator's action. Re-adding is a paste: store an Anthropic credential,
  uncomment the block, `--apply`. Applied live: 4 models patched, `--check`
  clean, provenance stamps (`updated_by: policy.py`) now populated.
- Charter and skill text no longer name `anthropic-main` as a present
  credential — the stored set changes with a clean install, so the rule is
  "read `litellm_list_credentials`, never a remembered name."

## 2026-08-30 — v2.5.0: every model is probeable, undeclared capabilities reconcile themselves, and setup stamps its provenance

- **The probe covers the whole fleet now.** Non-chat aliases get a battery
  of their own, dispatched on the declared `mode` or the caller's explicit
  `battery=` ("embedding" → one `/v1/embeddings` call reporting the vector
  DIMENSIONS — the number that decides index compatibility; "rerank" → one
  `/v1/rerank` call). The chat battery gains `pdf_input` (a 192-byte blank
  PDF as an OpenAI `file` part, feeding `supports_pdf_input`) and
  `thinking_template` (Qwen-style `chat_template_kwargs`, run only when no
  `thinking_mechanism` is declared) — the latter produces a NOTE
  recommending `qwen_template`, never an automatic declaration, because a
  mechanism changes how the runtime CONTROLS the model. Verified live:
  1024 dims on the embedder, rerank results, and a measured
  `supports_pdf_input: false` on `cc-default`.
- **The nightly discovery pass declares the undeclared** (`probe_batch`
  param, default 3): managed deployments missing any of `mode` /
  `supports_function_calling` / `supports_response_schema` /
  `supports_vision` are probed and their `suggested_model_info` lands in
  the maintenance task as an UNDECLARED finding — one `litellm.update_model`
  proposal each. Converging by construction (a declared alias never
  re-qualifies); re-measuring a declared fleet stays an operator-triggered
  task, not a heartbeat.
- **Setup stamps its provenance.** `register-models.py` sets
  `created_by`/`created_at` (+updated) on the skeletons it creates and
  `policy.py --apply` stamps `updated_by`/`updated_at` on every patch —
  the live fleet's all-None stamps came from these two writers, not the
  Executor (which has stamped gated changes all along). Stamps are never
  compared as drift. All-None stamps on a model simply predate this
  release; any later gated update or `policy.py --apply` re-run fills them.

## 2026-08-30 — v2.4.0: test-on-add runs the full capability probe, and the offline library gains three benchmark datasets

- **The Executor's test-on-add is the full probe now** (operator decision):
  approving a `litellm.add_model` runs the whole capability battery (~10
  small real requests) and the execution result carries the
  declared→observed diff — the exact `model_info` the follow-up
  `litellm.update_model` proposal should declare. A failing probe still
  reports rather than fails the action. The autodiscovery add-brief now
  points the agent at that result instead of asking it to re-probe.
- **The probe names two 404/401 causes it met on the live fleet:** a
  Responses-bridge alias (`openai/chat_completions/` prefix, e.g.
  `graphiti-llm`) answers only `/v1/responses` — probe the underlying
  alias instead; and a registered-but-credential-less model 401s (the
  dormant `claude-*` entries on a fresh install, whose `anthropic-main`
  credential lives in the LiteLLM database the clean install recreated).
  `skills/model-evaluation/references/probe-protocol.md` documents both,
  plus the embedding/rerank aliases the chat battery cannot probe.
- **Three benchmark datasets join `docs/vendor/model-library/`** (now
  9.8 MB, every license verified): Epoch AI's benchmarking-hub CSVs
  (CC-BY, `epoch.ai/data/benchmark_data.zip` — GPQA Diamond, SWE-bench
  Verified, FrontierMath and ~40 more), the LMArena text-leaderboard
  latest snapshot (CC-BY-4.0, 580 KB parquet — human-preference Elo), and
  BFCL's `data_overall.csv` (Apache-2.0 — tool-calling accuracy per
  model). Epoch's Airtable-only "runs" tables were considered and not
  bundled (need an API key); the README records the rejection.

## 2026-08-30 — v2.3.1: the version stamp v2.3.0 forgot

- **`VERSION` now says 2.3.1.** v2.3.0 shipped its CHANGELOG entry and tag
  without bumping `VERSION`, which is what `cc-update.sh` reads as the
  installed version — so a successful update still reported 2.2.0 and the
  cockpit re-offered 2.3.0 every time (each "retry" re-ran the full
  stop/merge/restart against an already-updated tree; the code was v2.3.0
  throughout). No functional change beyond the stamp.
- **`tests/test_version_file.py`** pins `VERSION` to the newest CHANGELOG
  release heading, so an entry without a bump fails the suite.

## 2026-08-30 — v2.3.0: the LiteLLM manager measures a model's capabilities instead of guessing them

- **New read tool `litellm_probe_model`** (`integrations/litellm.probe_model`,
  in the `litellm-read` pack): one small real request per capability through
  the proxy — chat, system message, forced `tool_choice`, tool calling and
  parallel calls, `json_schema` and `json_object` output, vision (a 1×1 PNG),
  reasoning (`reasoning_effort` accepted AND `reasoning_content` returned),
  the output-token ceiling, streaming; `measure_context=True` bisects the
  input ceiling (≤10 long prompts, opt-in). Returns `declared`, `observed`
  and `suggested_model_info` — the declared→observed diff a
  `litellm.update_model` proposal carries. "HTTP 200, empty content,
  `finish_reason: length`" is reported as INCONCLUSIVE, never as a
  capability finding: a thinking model spends a small budget on reasoning
  before it answers (the first cut scored every JSON/vision check on
  `cc-default` as "no" for exactly that reason). Nothing in LiteLLM does
  this — its `supports_*()` helpers are static cost-map lookups and
  `/health` only proves a model answers. Measured live against the whole
  local fleet; matches known truth (the judges' vision 500 is the mmproj
  incident the attachment gate was built around).
- **`litellm_list_models` no longer hides the capability fields.** Each
  entry carries a `capabilities` object (`mode`, `max_input_tokens`,
  `max_output_tokens`, the `supports_*` flags, `thinking_mechanism`,
  `thinking_levels`), None-preserving — the manager was told to declare
  `supports_vision` and could never see whether it had. Note the asymmetry
  this exposed: Central Command reads an undeclared flag as "nobody said";
  LiteLLM's own `/model_group/info` coerces it to **false** — `cc-default`
  advertised `supports_function_calling: false` while every agent called
  tools through it.
- **The local fleet is declared from measurement**
  (`deploy/pi/litellm/model-preferences.yaml`; `policy.py`'s
  `OPTIONAL_MODEL_INFO_KEYS` gains `supports_function_calling`,
  `supports_response_schema`, `mode`, `max_output_tokens`). **After
  updating, run `python3 deploy/pi/litellm/policy.py --apply`** — the
  updater does not apply policy, and `verify.sh` reports the new
  declarations as drift until it is run.
- **New skill `skills/model-evaluation/`** — the probe protocol, the
  registration recipes for private gateways (OpenAI vs Anthropic format
  detection, `base_model` for cost-map defaults, `additional_drop_params`,
  per-model health knobs), and the pre-staged public model library in
  `docs/vendor/model-library/` (LiteLLM's cost map, models.dev, LLMStats,
  the Aider polyglot leaderboard — all MIT/Apache-2.0/CC-BY, refetched by
  `scripts/model_library_fetch.sh`). Import it and grant it to
  `litellm-manager` from the Skills screen; the manager now also holds
  `skill-propose` (schema seed + `DEFAULT_PACKS`) so a probed model's
  measured profile becomes a versioned library document, not a session
  memory. The public card is a HYPOTHESIS for a private variant; the probe
  is the evidence.
- **Charter + autodiscovery brief:** a "testing a model" section (register
  with what is certain → probe → declare → record) and the add brief no
  longer says "plus a web read" — useless where the models live.
- **`scripts/run_evals.py --model A --model B [--out results.json]`** runs
  the same charter and cases against several aliases and prints a per-model
  table — a MODEL comparison on our own workload, the shape a comparison
  record in the library takes.

## 2026-08-30 — v2.2.0: the single-node setup acquires every dependency up front, from mirrors or an explicit bundle

- **New `fetch` phase** (`deploy/single/setup.sh`, between `preflight` and
  `llm`): the only phase that touches the network, and it runs before
  anything is deployed. Images are pulled **by digest** from the new
  manifest `deploy/single/images.txt` and tagged locally (the templates'
  `name:tag` never triggers a pull; a mirror cannot serve a drifted or
  poisoned tag — the k3s docs' stated reason to prefer digests); the three
  local images are built with the operator's mirrors passed in as
  build-args; the Python graph is resolved (`uv pip install --dry-run`); the
  cockpit's `npm ci` runs. Every artifact that cannot be acquired is a
  `FAIL` naming the `.env` seam that governs it, and the phase ends in
  `USERACTION` (exit 3). `stack` now only ASSERTS the images are present.
  `update.sh apply` runs `fetch` before the schema or the code moves.
- **One answer file for every seam** (`deploy/single/env.example`, "Where
  every dependency comes from"): `CC_REGISTRY_{DOCKERIO,GHCR,MCR}`,
  `CC_APT_MIRROR` + `CC_APT_SECURITY_MIRROR`, `CC_PYPI_INDEX_URL` (fanned
  out to `PIP_INDEX_URL` AND `UV_DEFAULT_INDEX` — uv reads no `PIP_*`
  variable and `UV_INDEX_URL` is deprecated), `CC_PYTHON_MIRROR`,
  `CC_NPM_REGISTRY`, and per-artifact `CC_SOURCE_<X>=mirror|bundle` with
  `CC_BUNDLE_DIR`. Mirrors are the primary path; the bundle is the
  operator's explicit per-artifact fallback; **nothing falls back on its
  own** (the shape Zarf and k3s take: the artifact set is fixed in a
  manifest, fail-loud is deliberate).
- **Build containers get the mirrors as build-args.** The graphiti and
  sandbox Dockerfiles REWRITE `/etc/apt/sources.list.d/debian.sources` from
  `/etc/os-release` — the slim images ship only the deb822 file and delete
  `sources.list`, so a sed of the classic file silently does nothing, and
  the security archive is a separate path on every mirror needing its own
  stanza. Registry prefix on every `FROM`; `UV_DEFAULT_INDEX` /
  `PIP_INDEX_URL` / `NPM_CONFIG_REGISTRY` where each tool looks.
- **The crawler is rebased on Microsoft's Playwright image**
  (`mcr.microsoft.com/playwright/python:v1.62.0-noble`): browsers and OS
  libraries are baked in, so the build no longer needs a Debian mirror or
  the browser CDN (`crawl4ai-setup` runs in `CRAWL4AI_MODE=api`, which
  skips its `playwright install --with-deps`; the build launches Chromium
  once as its own check). `playwright==1.62.0` is pinned to the base tag;
  fastapi/uvicorn/httpx and the sandbox's `@anthropic-ai/sandbox-runtime`
  are pinned so a mirror rebuild produces the bytes a bundle holds.
- **`deploy/single/bundle.sh`** export/import: every image in `images.txt`
  under its public ref, the three local images under `localhost/cc-*`, a
  `pip download` wheelhouse of `requirements.lock`, the built cockpit
  (`dist`, `server-dist`, `bin-dist`, `node_modules`), a sha256 `MANIFEST`
  and a `RELEASE` marker; import refuses another release and verifies
  checksums before loading anything. With `CC_SOURCE_COCKPIT=bundle` the
  site needs no npm. `deploy/airgap-image-tarballs.sh` is k3s-only now —
  its `single` path loaded images under `docker.io/library/cc-*`, a name
  this profile's templates never referenced.
- `deploy/airgap.env.example` no longer offers the deprecated `UV_INDEX_URL`.
  `deploy/AIRGAP.md` rewritten as the map of every external source and its
  seam. `tests/test_single_airgap_seams.py` walks the five files that must
  agree (every pulled image pinned in `images.txt`, every seam declared in
  `env.example`, `fetch` ordered before `llm`, scripts parse).


- **Setup no longer knows your LLM provider.** Both drivers' `llm` phase
  bring the proxy up, create every required alias as a **skeleton** in
  LiteLLM's database — the name plus the facts that are not the operator's to
  choose (`graphiti-llm`'s `openai/chat_completions/` bridge prefix, the
  reranker's `mode: rerank` and `/v1/rerank` path, per-alias timeouts) with
  `PLACEHOLDER` where the model id and `api_base` go — and **stop (exit 3)
  on every fresh catalog** so the operator enters model ids, endpoints and
  keys/credentials in the LiteLLM UI before anything else is deployed.
  Re-running `setup.sh llm` checks each row (placeholder gone, invariants
  kept), then validates with real requests — chat through `cc-default`, a
  schema-constrained **Responses-API round trip through `graphiti-llm`**
  (the failure a chat probe cannot see: without the prefix the proxy
  returns prose with HTTP 200), an embedding with its dimension — and
  continues. Operator decision: models live in the LiteLLM database and
  are managed through its API/UI; the config file is the fallback for what
  the API cannot set.
- **`register-models.py` is create-only.** An alias that exists is never
  written to, so nothing entered or later changed in the UI is overwritten
  by a re-run or an update. Declared values are patterns
  (`openai/chat_completions/PLACEHOLDER`), `api_key` is never declared, and
  exit 3 means operator action. `model-preferences.yaml`'s registrations
  and the new `deploy/single/models.json` are skeletons; the k3s routing
  policy (`policy.py`) is unchanged.
- **Single-node `.env` drops `CC_LLM_BASE_URL` / `CC_LLM_API_KEY` /
  `CC_CHAT_MODEL` / `CC_EMBED_MODEL` and the split-embed pair.** The key is
  entered in the UI and stored encrypted under `LITELLM_SALT_KEY`; nothing
  renders or mounts it. `discover-llm.sh` gains `structured <alias>` and its
  direct mode takes the endpoint from the environment only. This closes the
  k3s gap where the three Anthropic rows registered with no credential and
  401'd on first use — the credential is created during the pause.

## 2026-08-30 — v2.0.3: the single-node profile keeps its models in LiteLLM's database, not the config file

- **`deploy/single` no longer declares models in `config.yaml`.** The profile
  had four entries in the ConfigMap's `model_list` *and* `store_model_in_db:
  true` — config-declared entries are static (the proxy UI cannot edit them,
  and a same-named DB row becomes a second deployment in the group) and they
  carried no `model_info`, so the app's thinking and vision declarations were
  silently absent on every gift install. The catalog is now seeded the way
  the k3s profile has always done it: `models.json.tmpl` renders to
  `models.json` from `.env`, and the `llm` phase applies it through
  `deploy/pi/litellm/register-models.py` — upsert by `model_name`, everything
  else on the proxy left alone, so operator edits made in the UI/API survive
  a re-run. The rule this lands: **models live in the LiteLLM database and
  are managed through its API/UI; the config file is the fallback for what
  the API cannot set, never the default.**
- `register-models.py` takes `--policy <file>`; a `.json` declaration is read
  with the stdlib so the pre-venv system python needs no PyYAML. The k3s
  default (`model-preferences.yaml`) is unchanged.
- `render.sh` renders and leak-checks `models.json` in both modes.

## 2026-08-30 — v2.0.2: a resume answers every deferred call in the parking response

- **A turn that defers two calls no longer loses the second.** A park records
  one `tool_call_id`, but a model may defer several calls in one response
  (two `propose_action`s; a propose and an ask). Every resume site answered
  the one id, and pydantic-ai refuses a resume that does not cover every
  deferred call in the parking response — so the run failed
  (`session.resume_failed`, non-transient) and the decision paths completed
  the session anyway, with the sibling draft never shown to the operator
  (live 2026-08-30: the onboarding tour's closing turn drafted two episodes).
  `durable.deferred_results` is now the one seam all six resume paths use:
  the decided call gets its result and each sibling a `ToolFailed` telling
  the model it was never seen and to raise it again; on the approved leg the
  existing follow-on branch parks the re-draft as its own proposal. Each
  bounce is recorded as `session.deferred_siblings_bounced`.
- Why `ToolFailed`: `ModelRetry` spends the tool's retry budget (one for
  `ask_operator`/consult), and `ToolDenied` is an approval-kind result that
  reaches the model as a serialised dict when placed in `.calls` (the reject
  path has carried that shape since it landed — unchanged here, noted for a
  deliberate follow-up). Measured, not assumed: `parallel_tool_calls=false`
  IS honoured by the LiteLLM → llama.cpp path (1 call vs 2), but forcing one
  call per turn fleet-wide is a behavioural change left out on purpose.

## 2026-08-30 — v2.0.1: a discussion lane runs under its charter, and cannot be closed out from under its question

- **A tier-3 discussion lane now carries the agent's charter.** `_open_discussion`
  seeded the lane with the agent's question as a `ModelResponse` and nothing
  else, and pydantic-ai adds system-prompt parts only when the history is
  EMPTY — so every turn of every seeded lane ran with the agent's tools and
  none of its charter: no pack guidance, no "conclude before you propose", no
  team section. Live 2026-08-29 the EA hosted the whole onboarding tour that
  way and, asked how to end it, said "there is nothing for me to conclude".
  The seed now leads with a `ModelRequest` of the same system-prompt parts a
  fresh chat would have persisted (`converse.lane_system_prompt`, built by the
  same builder the lane's turns use; a test pins the equality).
- **Closing a lane by hand is refused while its question is OPEN.**
  `end_conversation` was a third door with no resolution semantics: the lane
  went terminal, the item stayed OPEN, the task stayed blocked forever. It now
  refuses (409 in the cockpit) and points at the Decisions Inbox — answering
  the item closes the lane with the answer, as the agent's own
  `conclude_discussion` always did. Lanes opened before this release that were
  already closed this way still resolve by answering their item.
- `min_upgrade_from=2.0.0`: the v2.0.0 rename is applied by hand
  (`migrate-to-cc.sh`), so the cockpit updater carries only 2.x → 2.x.

## 2026-08-29 — v2.0.0: one name everywhere — the historical identifiers are gone

**Breaking. This release is applied BY HAND, not by the cockpit updater**
(`deploy/k3s/migrate-to-cc.sh`, see its header and `deploy/k3s/README.md`):
it renames the updater's own units, the Python package, the databases and
the Kubernetes namespaces, so the running v1.0.x updater cannot carry
itself across. `min_upgrade_from=1.0.7`.

- The product's historical code name is removed from every identifier, not
  just prose: Python package `central_command/` (`import central_command`),
  env prefix `CC_*` (every reader — `config.py`, the sandbox runner, the
  deploy scripts, `verify.sh`), pods/units/images/scripts `cc-*`, k8s
  namespaces `central-command` / `cc-mcp` / `cc-sandbox`, node labels
  `cc-role/*`, databases `central_command` / `central_command_test` and role
  `central_command`, Graphiti groups `central_command` / `central_command_<agent>`,
  LiteLLM alias `cc-default`, n8n webhook paths `webhook/cc-*-facade`,
  cockpit wire events `cc.*` and routes `cc-*.ts`, `CC_POD_PREFIX=cc-` in
  `deploy/single/`, `~/cc-backups`, `~/.cc-private-identifiers`.
- Data migration (`migrate-to-cc.sh`): renames the Postgres databases and
  role in place; rewrites the Graphiti `group_id` on every node and
  relationship (embeddings untouched); rewrites the synthesized
  `work_item.message_id` suffix and the stored prose in `audit_event.payload`,
  `session.run_state`, `proposal.*` and `operator_item.body` — the
  append-only log is rewritten in place, once, by operator decision; moves
  every local-path PV's data into the new namespace's claims; retags the
  three locally-built images on both nodes; installs the renamed units and
  removes the old ones; rewrites the gitignored `.env` files to the `CC_` prefix
  with a backup. Rollback reverses the recorded log.
- Cockpit persisted preferences are re-keyed (`cc-*` / `cc:*`) without a
  fallback to the old keys, so the "show history" toggles reset and
  already-seen notifications toast once more after the upgrade.
- `docs/vendor/{cva,dompurify,hono,hono-node-server}/README.md` were stale
  copies of this repo's own README, vendored in error on 2026-08-25;
  refetched for real from their tags (LICENSE files now included).
- Fixed: `web/src/components/TopBar.tsx` imported `LayoutGrid` twice (TS2300),
  which broke `npm run build` on v1.0.7 — the cockpit updater's rebuild
  phase failed on it.
- Git history is rewritten in the same release (every historical blob and
  commit message; all `v1.0.x` tags re-pointed), so an existing checkout must
  be re-pointed: `git fetch origin && git reset --hard origin/master`.

## 2026-08-29 — v1.0.7: Systems launchpad; private-only agent memory; LiteLLM UI login fields

- **Systems view** (top bar › Systems, or "Open Systems" in the palette): one
  launchpad listing every deployed or integrated system — cockpit, control
  plane API, LiteLLM, both Postgres stores, Graphiti, Neo4j, n8n,
  VictoriaLogs, sandbox runner, crawler, and Jira/Confluence when configured
  — with live up/down + latency from a concurrent health fan-out
  (`GET /api/systems`, `central_command/api/systems.py`), an **Open →** link
  where a browser URL is configured, and WHERE each credential lives (env
  var name / file) — never the value. New optional browser-URL settings on
  the `CC_LLM_PROXY_UI_URL` pattern: `CC_N8N_UI_URL`, `CC_VLOGS_UI_URL`,
  `CC_NEO4J_BROWSER_URL` (tailnet addresses; `deploy/k3s/verify.sh`
  exempts them from the loopback rule for the same reason).
- The per-agent **memory panel** on the chat page now shows only that
  agent's PRIVATE episodes by default (`/api/graph/episodes?scope=private`;
  `scope=all` restores the shared+private union). The graph view is the
  place for shared knowledge. It also never silently truncates: the response
  carries a real graph count (`total`) and `has_more`, the panel shows
  "Showing N of TOTAL" and a **Load more** button that doubles the page.
- **LiteLLM admin-UI login**: `UI_USERNAME` / `UI_PASSWORD` are now
  declared (commented out) in `deploy/pi/.env.example` and
  `deploy/single/env.example` and plumbed into the proxy's Secret and pod
  env, so uncommenting them replaces the master-key login. Unset keeps
  LiteLLM's default (`admin` + master key). On k3s the keys are only written
  when set (`optional: true` on the pod); on the podman profile the Secret
  carries LiteLLM's own defaults, because LiteLLM reads `UI_PASSWORD` with
  `os.getenv(..., None)` and an EMPTY string would become the real password.

## 2026-08-29 — v1.0.6: Settings › Updates with a manual "Check for updates"

- The cockpit's update check is now one shared state (`web/src/lib/
  version-check.ts`): checked on load, hourly, and whenever the tab regains
  focus. **Settings › Advanced › Updates** shows the running version, the
  latest published one, when it was last checked, a **Check for updates**
  button (`GET /api/version/check?force=1` bypasses the server's hourly
  cache) and, when one is available, the same apply dialog the status-bar
  badge opens. Nothing auto-applies; the root updater remains the only path.
- The status-bar and settings-footer version labels now read the product's
  `VERSION` (they showed the vendored Nerve cockpit's `package.json` version).

## 2026-08-29 — v1.0.5: updater uses `npm ci`; verify.sh exempts the proxy-UI link

- `cc-update.sh` (and both `setup.sh`s) build the cockpit with `npm ci`
  instead of `npm install`: install rewrote `web/package-lock.json` during
  the v1.0.4 update (one metadata line), leaving a dirty tracked file that
  would have made the next update refuse at its clean-tree check.
- `deploy/k3s/verify.sh` no longer flags `CC_LLM_PROXY_UI_URL` as a
  non-loopback endpoint: the app never calls it — it is the LiteLLM admin
  link the cockpit hands to the operator's browser, so a tailnet address is
  the correct value.

## 2026-08-29 — v1.0.4: argument-shape validation before the Inbox

- A proposal's action ARGUMENTS are now checked at propose time, not first at
  execution. `contract.ARG_SPECS` declares each capability's required keys
  and closed enums (the graph family to start: `graph.add_episode` and the
  seven curation actions); `contract.validate_action_args` runs in the
  runtime — a bad draft goes back to the model as a tool error listing EVERY
  problem, it redrafts in the same run, and only a well-formed proposal
  reaches the Decisions Inbox — and again in the Executor before any action
  runs, so an API-submitted proposal gets the same refusal with an empty
  completed-cursor instead of a half-applied one. Found live 2026-08-29: one
  `graph.add_episode` intent cost four approvals (`summary` for
  `episode_body`, then no `name`, then no `scope`), the Executor surfacing
  one problem per round, two of them as bare KeyErrors (`'name'`).
- Every in-run rejection is recorded as a `proposal.rejected_in_run` event
  (agent, capabilities, problems, intent): the operator is spared the
  re-approval, not the knowledge — a cluster of these is the coaching signal.
- Every `propose_*` tool now carries `max_retries=10` (was pydantic-ai's
  default of 1 for all but bulk-dismiss), so a second bad draft no longer
  fails the whole session; exhausting the budget still does, loudly.
- Two demo-model (`spike_model.py`) `graph.add_episode` drafts had carried no
  `scope` since the 2026-08-27 executor guard — never noticed because parked
  demo proposals never executed. The new propose-time check caught both.

## 2026-08-29 — cc-update covers the full release surface

- `deploy/k3s/cc-update.sh` now handles the parts of a release it used to
  silently skip: changed k8s manifests are `kubectl apply`ed (with rollout
  waits), changed systemd unit files are installed + `daemon-reload`ed, and
  the three locally-built images (`cc-graphiti`, `cc-sandbox`, `cc-crawler`)
  are rebuilt when their inputs changed — **before any service stops**, from
  a detached worktree of the target tag, natively per architecture on each
  node in parallel. The running image bytes are preserved first by a
  containerd retag (`:pre-update-<stamp>`), so automatic rollback now also
  restores images and re-applies the checkpoint's manifests. Downtime is
  unchanged; only total wall-clock grows when a release actually ships an
  image change (`TimeoutStartSec` raised to 5400 accordingly).

## 2026-08-29 — cc-update backup scope widened; update-docs audit

- `deploy/k3s/cc-update.sh`'s pre-update backup now dumps the LiteLLM and n8n
  databases alongside the spine, captures `N8N_ENCRYPTION_KEY` /
  `LITELLM_SALT_KEY` beside them (without the keys those dumps are
  undecryptable ciphertext), and validates every dump carries pg_dump's
  completion marker before proceeding — a truncated dump now blocks the
  update instead of posing as a backup. Neo4j stays deliberately out of scope
  (nightly `cc-backup.timer` covers it; dumping it would scale the graph
  stack down mid-update for no update-safety gain).
- Update-process documentation audit: exit-code corrections in
  `deploy/single/README.md` (the one-command path gates with exit 3, and a
  successful apply ends with a `USERACTION restart`, not a WARN), the root
  README now teaches the one-command `./update.sh <zip>` path first, the
  cockpit's update modal describes the widened backup scope, and this
  changelog was backfilled for v1.0.1–v1.0.3 (entries below).

## 2026-08-28 — v1.0.3: `update.sh <zip>`, the one-command update path

- `deploy/single/update.sh <path-to-zip>` chains
  init → import → plan → (explicit y/n, or an exit-3 gate if headless) → apply,
  and offers to stop a `./setup.sh boot`-started API by its own pid file
  before applying. The named subcommands (`init`/`import`/`plan`/`apply`/
  `rollback`) remain for granular or agent-conducted flows.
- Fixed a bug where `cmd_import`'s cleanup trap stayed armed across later
  function returns and could re-fire under the new one-command path with its
  temp directory already out of scope.

## 2026-08-27 — v1.0.2: one-command install-to-demo, gateway model catalog

- `deploy/single/setup.sh` gained `test` (pytest gate), `boot` (starts uvicorn
  detached, elicits `CC_OPERATOR_NAME`), and `demo` (feeds a fixture email,
  steps the dispatcher, waits for a real operator approval in the cockpit) —
  probing live state for idempotency rather than a state file.
- `/api/gateway/models` added to FastAPI, fixing a 404 on the single-node
  profile (the k3s Node server route it was missing didn't exist there).

## 2026-08-27 — v1.0.1: Windows clean-install fixes

- Windows-safe header piping (`curl -H @-` from stdin, not process
  substitution) and a doc fix for which URL the container itself dials.
- Two suite failures caught by the Windows clean-install pytest gate fixed
  (a stale fixture scope, a symlink-attack test skipped where Windows
  developer mode isn't available).

## 2026-08-27 — cc-update: one-click apply for the k3s deployment

- `deploy/k3s/cc-update.sh` + `cc-update.path`/`.service`/`-tmpfiles.conf`:
  the cockpit's "Apply update now" writes a trigger file; a systemd `.path`
  unit runs the updater as root. It resolves the latest (or requested) origin
  tag, version-gates it, tags a rollback checkpoint, dumps the spine DB,
  stops `cc-uvicorn`/`cc-sandbox-runner`, merges the tag, reapplies
  `schema.sql`, rebuilds, restarts, and automatically rolls back on a failed
  health check. Status is written to `/var/lib/cc-update/status.json` outside
  the repo tree so a rollback's `reset --hard` can't clobber it.
  Scoped to code/schema/systemd-managed processes only — it does not apply
  Kubernetes manifests or rebuild locally-built images.

## 2026-08-27 — Zip-based update path for air-gapped deployments

- `deploy/single/update.sh`: `init / import <zip> / plan / apply / rollback`.
  A zip-installed deployment becomes a two-branch git repo (`upstream` =
  pristine imports, `local` = the deployment); updates are compare-then-merge
  with local modifications preserved by three-way merge, schema applied
  before code goes live (additive-only, idempotent), deps/cockpit reconciled
  via `setup.sh app`, and a tagged rollback point per update.
- README rewritten as a getting-started walkthrough (get the code → 
  prerequisites → `/setup` → onboarding → updating);
  `deploy/single/README.md` gains the full update reference.

## 2026-08-27 — Initial public release

First public snapshot, fresh history. The system at this point:

- The full governed spine, built and human-verified (M0–M16): agent proposes →
  durable pause (survives restart) → Decisions Inbox → operator approval →
  gateway → credentialed Executor performs the write → provenance stamped →
  agent resumes. Demo mode (no API key, dry-run writes) included.
- Phase 4 in active development: graduated auditor, coaching loop with real
  charter versions, D7 multi-agent orchestrator, governed heartbeat scheduler,
  data-driven capability packs and roster, skills library.
- Deployments: two-node k3s (`deploy/k3s/`, the reference deployment) and the
  giftable single-node podman profile (`deploy/single/` + `/setup`).
- Runtime: Pydantic AI 2.0 + Claude; Postgres spine; Graphiti/Neo4j knowledge
  graph; LiteLLM proxy; forked MIT Nerve cockpit (`web/`).
