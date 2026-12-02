"""Environment configuration. All vars are prefixed CC_ (see .env.example)."""

import os
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, PrivateAttr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Pydantic's env_file populates Settings FIELDS only — it never exports to
# os.environ. The per-agent lookups (CC_LLM_PROXY_KEY_<AGENT_ID>,
# CC_MODEL_<AGENT_ID>) must read os.environ because their names are open-ended,
# so mirror .env into the process env too. load_dotenv never overrides vars
# already set in the real environment, so systemd/CLI overrides still win.
# (Found live 2026-07-22: the cc-smart canary in .env was silently ignored.)
#
# Since v2.42.0 the root `.env` is also the SINGLE-NODE DEPLOYMENT's answer
# file (design record 2026-09-23, D1), so a handful of non-CC_ keys now land in
# this process's environment too: LITELLM_POSTGRES_PASSWORD, N8N_*,
# UI_USERNAME/UI_PASSWORD. (The Graphiti-only keys that used to ride here —
# GRAPHITI_LLM_API_KEY, EMBEDDER_API_KEY, RERANKER_API_KEY — left with the
# Graphiti server; the application's own LiteLLM key now carries those
# aliases.) `extra="ignore"` means pydantic never sees them, and
# nothing in central_command/ or web/server reads any of those names — checked
# when the merge landed. Keep it that way: a deploy key whose name collides
# with something the app or the cockpit reads (PORT, GATEWAY_URL, OPENAI_*,
# NERVE_*, LLM_API_KEY) would be configuration by accident.
load_dotenv()


# Settings that no longer exist. A deployment `.env` may still carry them (the
# updater never edits it), and `extra="ignore"` would drop them silently, so the
# app says once at startup that they are ignored (`warn_retired_settings`).
_OUTAGE_DOCTRINE_REASON = (
    "parked work now retries until the dependency is back, at most once per "
    "CC_RETRY_BACKOFF_CAP_SECONDS"
)
RETIRED_ENV_KEYS = {
    "CC_RESUME_RETRY_LIMIT": _OUTAGE_DOCTRINE_REASON,
    "CC_EXECUTION_RETRY_LIMIT": _OUTAGE_DOCTRINE_REASON,
    "CC_TASK_RETRY_LIMIT": _OUTAGE_DOCTRINE_REASON,
    "CC_DISPATCH_TOKEN_BUDGET": (
        "the per-process token budget valve is gone; LiteLLM owns spend "
        "limits (per-key budgets), so a ceiling set here is not honoured"
    ),
    "CC_LITELLM_KUBECONFIG": (
        "litellm.apply_config_change is removed, and nothing uses its write "
        "kubeconfig; CC_LITELLM_LOG_KUBECONFIG (litellm_read_logs) stays"
    ),
}

# The websocket frame limit the API is started with (uvicorn --ws-max-size):
# deploy/k3s/cc-uvicorn.service.in and deploy/single/phases/boot.sh carry this
# number on the command line (tests/test_attachments.py pins all three
# together). An attachment travels base64-inflated (~4/3) inside one frame, so
# `attachment_max_bytes` must fit under it or the socket closes with a raw 1009
# before the application's clean refusal can fire.
WS_MAX_SIZE_BYTES = 100663296


def retired_settings_present() -> list[str]:
    """The retired keys this process was given, from the environment or `.env`
    (`load_dotenv` above put the file's keys into the environment)."""
    return [k for k in RETIRED_ENV_KEYS if os.environ.get(k) not in (None, "")]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CC_", extra="ignore")

    # Database — the framework spine.
    # 5442 = Central Command's own PG (docker-compose.yml). 5432 is n8n's nat-postgres.
    # 127.0.0.1, never localhost, in every default: Windows resolves localhost
    # to ::1 first and the podman machine publishes IPv4 only — 2.1 s per
    # connection, a 35-dot pytest in 25 minutes (2026-09-17 Windows run).
    database_url: str = (
        "postgresql://central_command:central_command@127.0.0.1:5442/central_command"
    )

    # Provider:model string for Pydantic AI. Confirm the exact current id at M0.
    default_model: str = "anthropic:claude-sonnet-5"

    # Output-token ceiling for every live agent run. MUST be set explicitly:
    # unset, the OpenAI path sends no max_tokens (unbounded generation on
    # llama.cpp), and the Anthropic-era client defaulted to 4096 — and
    # 4096 is not enough for the one action that re-emits a whole document —
    # `charter.update` carries the FULL revised charter as a single JSON
    # argument. litellm-manager's charter alone is ~3.4k tokens, and with JSON
    # escaping plus intent/rationale/evidence it overran 4096 mid-string: the
    # tool call arrived unterminated, could not be parsed, and the coach run
    # died after four identical retries (2026-07-28, the first live coach test).
    #
    # Sized to THE DEPLOYMENT, not to the job (The operator, 2026-07-28): the serving
    # model is qwen3.6-27b on the model host, where llama.cpp reports
    # n_ctx = 262144 per slot and sets no output cap of its own (n_predict
    # defaults to unlimited, bounded only by remaining context). So this is the
    # model host's own ceiling — Central Command imposes nothing tighter, and a
    # bigger document later needs no code change. llama.cpp clamps generation
    # to whatever context the prompt leaves free.
    #
    # A hosted model with a SMALLER cap fails rather than clamping (opus/
    # sonnet cap at 128000, haiku at 64000, a Kilo.ai alias 10000 — and an
    # OpenRouter-style gateway counts requested output against its context,
    # so 262144 of output alone overran a 256k window, 2026-09-13). That is a
    # PER-MODEL fact and it is answered per model: declare `max_output_tokens`
    # on the model's proxy entry and `runtime/models._live_model` sends the
    # lower of that and this ceiling (`context.output_cap_for`). This value is
    # the ceiling for models that declare nothing — never lower it for one
    # model's sake.
    #
    # THE FALLBACK IS PART OF THE DEPLOYMENT (found 2026-07-29, the first real
    # model-host outage): cc-default falls back to claude-haiku-4-5, and a
    # 262144 max_tokens request is REJECTED by haiku (64000 cap) — so with the
    # model host off, every agent run failed even though the fallback route
    # itself was healthy. "Sized to the deployment" therefore means sized to
    # the MINIMUM across primary + fallback — and since the per-model clamp
    # above, the way to say that is to declare the fallback's cap on the
    # fallback's entry, not to lower this ceiling for everyone. (LiteLLM
    # re-sends the ORIGINAL max_tokens to a fallback deployment; a fallback
    # whose entry declares less than the primary's still needs
    # `litellm_settings: modify_params: true` on the proxy to clamp there.)
    max_output_tokens: int = 262144

    # THE LLM provider agents talk to (live mode). Presence is enablement:
    # there is no on/off flag and no fallback — you configure one endpoint and
    # one key, resolve_model() always pins base_url explicitly (so an ambient
    # ANTHROPIC_BASE_URL cannot redirect traffic), and a provider that is not
    # available fails loudly. Both empty here on purpose: missing config raises
    # in live mode instead of half-configuring a client. .env.example ships the
    # LiteLLM defaults the operator runs.
    #   llm_base_url -> the endpoint's root (e.g. http://localhost:4000);
    #                   runtime/models.py appends /v1 and the OpenAI client adds
    #                   /chat/completions (OpenAI format since 2026-08-19 — the
    #                   backing model is an `openai/...` LiteLLM deployment, so
    #                   the old Anthropic /v1/messages path was a needless
    #                   double translation). The default_model name is sent
    #                   as the model id, so it doubles as the LiteLLM alias.
    #   llm_api_key  -> the key for whatever that endpoint is: a LiteLLM VIRTUAL
    #                   key scoped to Central Command (never the master key), or an
    #                   Anthropic key when pointed at Anthropic directly.
    # The test model is unaffected (never hits a provider).
    llm_base_url: str = ""
    llm_api_key: str = ""
    # Per-agent keys (Phase 5, attribution): OPTIONAL env vars named
    # CC_LLM_PROXY_KEY_<AGENT_ID> (agent_id upper-cased, '-'→'_'), e.g.
    # CC_LLM_PROXY_KEY_INBOX_TRIAGE. When set, that agent authenticates against
    # the SAME llm_base_url with its own LiteLLM virtual key, so spend
    # attributes per agent. The operator provisions these (create the key via
    # the manager or UI, capture the plaintext once, paste it here) — Central Command never
    # stores plaintext keys itself. Unset for an agent = the shared llm_api_key.
    # Read dynamically (per-agent env names can't be static fields) —
    # see agent_proxy_key() below.

    # Anthropic key held by the EXECUTOR — not a routing credential. It is the
    # raw key injected into approved LiteLLM `anthropic/...` model registrations
    # (gateway/executor.py::_provider_key) so a re-registered model still
    # authenticates. Agent traffic uses llm_api_key above, never this.
    anthropic_api_key: str = ""

    # The LiteLLM deployment Central Command ADMINISTERS (M/D23 litellm-manager).
    # A different fact from where agent traffic goes: the manager needs a
    # LiteLLM address and master key whether or not llm_base_url points at it.
    #   llm_proxy_base_url -> proxy root for /model/new, /key/generate, …
    #   llm_proxy_admin_key -> see below
    llm_proxy_base_url: str = "http://127.0.0.1:4000"
    # Browser-reachable LiteLLM UI URL (tailnet) — display-only, for the
    # cockpit's "View in LiteLLM" link. Distinct from llm_proxy_base_url,
    # which is loopback by rule (the failover invariant). Unset = no link.
    llm_proxy_ui_url: str = ""
    # LiteLLM MASTER key — the admin-plane credential the Executor holds to
    # perform the LiteLLM-manager agent's approved model changes (add/delete)
    # and the manager's reads. Powerful (proxy-wide); lives only here + in .env.
    # Unset = the manager's reads/writes fail loudly (integrations.litellm
    # configured() is False), never half-work.
    llm_proxy_admin_key: str = ""

    # The embedder the curation writer (integrations/neo4j_writer) uses — the
    # LiteLLM ALIAS, not the upstream model name, and the vector dimension the
    # graph's stored vectors carry. The embedder `graphiti_client` builds
    # for extraction uses the same two settings, so the curation writer and
    # graphiti-core index the same vectors; a mismatched dimension is
    # silently-broken similarity, not an error (verified 2026-08-30: there
    # is NO Neo4j vector index — graphiti scores per-row with
    # vector.similarity.cosine(), so nothing schema-side enforces the width).
    # The dimension is discovered at setup and is effectively permanent —
    # changing the embedder later is a re-embed-the-whole-graph migration
    # (skills/graphiti/references/operations.md, "Changing the embedding
    # model"). Defaults = the reference deployment.
    embed_alias: str = "cc-embedding"
    embed_dim: int = 1024
    # The embedder record's check (integrations/embedder_record.py): how long a
    # verdict is reused, because a read passes the gate twice and a census scans
    # the graph, and the cosine below which a canary means the model behind the
    # alias changed. The threshold holds for a deterministic embedder; a lossy
    # one tunes it per model.
    embedder_check_ttl_seconds: float = 30.0
    embedder_canary_threshold: float = 0.999
    # `graph_reembed run` refuses a Neo4j dump older than this (R6).
    graph_reembed_backup_max_age_seconds: float = 3600.0
    # The voice cc-tts speaks in when the cockpit names none. REQUIRED on the
    # wire: LiteLLM's Router.aspeech() and the speaches engine both reject a
    # request without one (2026-09-03 Windows run). Default = the bundled
    # Kokoro's first voice; discover-llm.sh's probe reads the same CC_TTS_VOICE.
    tts_voice: str = "af_heart"

    # How charters address the human team lead — the first charter-template
    # placeholder (<<operator_name>>, rendered ONCE at hire). The default
    # keeps every pre-onboarding hire reading exactly as before; the setup
    # interview writes the real name.
    operator_name: str = "the operator"

    # Autodiscovery reads LiteLLM's OWN stored credentials straight out of ITS
    # Postgres (2026-08-20 redesign) — the operator's only enrollment step is
    # adding a credential in the LiteLLM UI, nothing to configure here beyond
    # how to reach that database. 5443 = the litellm-db loopback hostPort
    # (deploy/k3s/30-litellm.yaml), same pattern as cc-postgres:5442.
    litellm_db_url: str = ""
    # The salt key LiteLLM encrypts credential_values with (its
    # LITELLM_SALT_KEY) — needed to decrypt what litellm_db_url reads. Unset =
    # integrations.litellm_credstore fails loudly, never half-decrypts.
    litellm_salt_key: str = ""

    # The knowledge graph's extraction and search run IN THIS PROCESS through
    # graphiti-core (design record 2026-10-04, D1-D2) — there is no Graphiti
    # server any more. `integrations/graphiti_client.py` builds the one client
    # from these plus settings this file already has: CC_LLM_BASE_URL and
    # CC_LLM_API_KEY (the application's own LiteLLM key, which carries the
    # graph's aliases), CC_EMBED_ALIAS/CC_EMBED_DIM, CC_NEO4J_URL/
    # CC_NEO4J_PASSWORD. Nothing here is ever exported as OPENAI_* (see the
    # load_dotenv note at the top of this file); base URL and key are passed
    # to the library as arguments.
    #   graph_llm_alias        -> the extraction model's LiteLLM alias. A PLAIN
    #                             `openai/<model>` alias (.claude/rules/graph.md).
    #   graph_llm_max_tokens   -> output cap per extraction call, passed as the
    #                             client's constructor argument (it overrides
    #                             the config field).
    #   graph_llm_temperature  -> 0: unset means the backend's default
    #                             sampling, not determinism.
    #   graph_semaphore_limit  -> graphiti-core's SEMAPHORE_LIMIT (how many of
    #                             its own coroutines one extraction runs at
    #                             once). Read by the library at IMPORT, so the
    #                             client sets it before the first import. 3 is
    #                             the value the retired server ran with.
    #   graph_rerank_alias     -> the reranker's LiteLLM alias (`cc-rerank`;
    #                             D3 as rebuilt in v2.62.0). Set: fact and
    #                             entity search use the cross-encoder recipes.
    #                             Empty: no reranker, the RRF recipes (rank
    #                             fusion alone — measurably worse ordering).
    #   graph_rerank_kind      -> what is behind that alias: `rerank` (a
    #                             dedicated model behind LiteLLM's /rerank) or
    #                             `chat` (a chat model asked True/False per
    #                             candidate, scored from logprobs — the alias
    #                             must have thinking OFF). Empty with an alias
    #                             set means `rerank`, which is what every
    #                             install meant before this setting existed.
    #                             The installers PROBE it; an operator's value
    #                             wins. A failing reranker RAISES — there is no
    #                             fallback order and no time budget (routing
    #                             and retries are LiteLLM's).
    #   graph_ingest_enabled   -> the durable ingest worker (D5). ON by
    #                             default — unlike the opt-in loops, it is the
    #                             only thing that lands an APPROVED episode;
    #                             off means approvals queue and nothing
    #                             extracts. The test suite turns it off.
    graph_llm_alias: str = "graphiti-llm"
    graph_llm_max_tokens: int = 4096
    graph_llm_temperature: float = 0.0
    graph_semaphore_limit: int = 3
    graph_rerank_alias: str = ""
    graph_rerank_kind: str = ""
    graph_ingest_enabled: bool = True

    # Knowledge graph tenanting: reads span the preserved homelab graph ("main")
    # plus Central Command's own group; writes land ONLY in Central Command's group, so
    # approved episodes never pollute the inherited graph.
    graph_read_groups: str = "main,central_command"
    graph_write_group: str = "central_command"

    # Session-close reflection (self-directed learning §2). Everything it
    # produces is human-gated: episodes are ordinary proposals, the coaching
    # self-nomination is a signal the coach may cite. `max_episodes` is the
    # per-session bound N — provisional, to be revised from observed shadow
    # volume rather than from taste.
    reflection_enabled: bool = True
    reflection_max_episodes: int = 3
    # Scope limit (2026-08-05): a transcript below this many characters skips
    # reflection entirely — trivial sessions were the bulk of the review load.
    reflection_min_transcript_chars: int = 2000
    # The skill correction (DL-215): at most ONE exact-span correction per
    # closed session, only for a skill the session loaded, with a quote the
    # code re-checks against the transcript — still an ordinary gated
    # `skill.doc_add` proposal. Off turns that part alone off; the lessons and
    # the self-nomination are unaffected.
    reflection_skill_corrections: bool = True
    # The standing note (DL-217): at most this many PRIVATE notes per closed
    # session, proposed only inside a distill call that already happens and
    # only for a note-propose holder — each an ordinary gated
    # `memory.note_add`. 0 turns that part alone off.
    reflection_max_notes: int = 1

    # Native Jira client (D23; the n8n façade fallback was removed in v2.50.0 —
    # an unconfigured client now raises instead of routing to a webhook).
    # Base URL is the Cloud site.
    # No instance-specific default (2026-08-21, sibling of rehearsal finding
    # F11): a gift install must never point at the operator's Jira. Unset + jira packs
    # granted = reads fail loudly with a URL-shaped error, which is the honest
    # state. The operator's instance sets this in .env.
    jira_base_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""

    # n8n email façade (M12) — wraps lib-email-provider; Gmail creds stay in n8n.
    email_facade_url: str = "http://127.0.0.1:5678/webhook/cc-email-facade"
    email_facade_token: str = ""

    # n8n calendar façade — wraps the operator's Google Calendar; the OAuth
    # credential stays in n8n. The credential is FULL-SCOPE by operator
    # decision: the writes are reachable only from the Executor, after approval
    # (integrations/calendar_facade.py and the workflow's mode gate). Empty
    # token = the n8n façade is not configured; a deployment whose calendar is
    # on Exchange is still configured (calendar_facade.provider_configured()),
    # and a deployment with neither answers the EA's day "availability unknown".
    calendar_facade_url: str = "http://127.0.0.1:5678/webhook/cc-calendar-facade"
    calendar_facade_token: str = ""

    # Native Exchange client (Exchange native client design, 2026-09-25) — an
    # on-premises Microsoft Exchange mailbox over EWS, the second deployment's
    # only mail path (no Gmail, no Graph, no OAuth there). Setting url +
    # username + password is the whole cutover: `integrations/exchange.py`
    # answers `configured()` true and the email and calendar façades route to
    # it instead of the n8n webhooks; unset them and the Gmail path is back.
    # The username is `DOMAIN\\user` or a UPN; `exchange_email` is the mailbox's
    # primary SMTP address and is only needed when the username is not a UPN.
    # NOTHING about TLS lives here on purpose (design decision 3): trust is the
    # global CC_CA_BUNDLE / CC_CLIENT_CERT / CC_CLIENT_KEY / CC_TLS_INSECURE
    # surface (`ca_bundle`..`tls_insecure` below, read through
    # integrations/http.py:client_kwargs()), never a per-tool knob.
    exchange_url: str = ""  # the EWS endpoint, e.g. https://mail.corp.example/ews/exchange.asmx
    exchange_username: str = ""  # DOMAIN\\user or user@corp.example
    exchange_password: str = ""
    exchange_email: str = ""  # primary SMTP address; defaults to the username when it is a UPN

    # Native Google client (DL-234) — Gmail and Google Calendar over Google's
    # REST APIs from this process, in place of the two n8n façade workflows.
    # The ONE switch is `google_provider`: "n8n" (the default) keeps every mail
    # and calendar call on the n8n webhooks exactly as before and no Google code
    # runs; "native" routes the email and calendar façades to
    # `integrations/google.py`. Exchange still wins when it is configured. The
    # client id and secret are the operator's own Desktop-app OAuth client; the
    # refresh token is written into `.env` by the one-time consent command
    # (`python -m central_command.google_consent`), never typed by hand. Trust is
    # the global CC_CA_BUNDLE / CC_CLIENT_CERT / CC_TLS_INSECURE surface, as for
    # every other client.
    # "mcp" (DL-237) routes the same two façades to
    # `integrations/google_mcp.py`, which reaches Gmail and Google Calendar
    # through GOOGLE'S OWN remote MCP servers (Google's Workspace AI Tools
    # Addendum, effective 2027-02-01, wants agent-driven access there, not on
    # REST). It uses the same three settings below and the same `google` extra;
    # Google's per-tool approvals are given once by the operator with
    # `python -m central_command.google_mcp_grant`. The two endpoint settings
    # are Google's servers; they exist so the tests can point at a local stub
    # and are not set in a deployment.
    google_provider: Literal["n8n", "native", "mcp"] = "n8n"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_refresh_token: str = ""
    google_mcp_gmail_url: str = "https://gmailmcp.googleapis.com/mcp/v1"
    google_mcp_calendar_url: str = "https://calendarmcp.googleapis.com/mcp/v1"
    # The least time between two mail-feed lists on the MCP provider, whichever
    # poller asks (the feed loop or the heartbeat's `feed.poll`). Google counts
    # one `search_threads` as 10 of the 5,000 requests a day its Standard Tier
    # allows, so 500 searches a day: a list a minute spent the day's allowance in
    # seven hours and mail then stopped until Google's reset (2026-11-27 to 29).
    # 600 s is 144 lists, 1,440 requests. This is about Google's MCP quota only:
    # Exchange, the REST client and n8n keep `feed_poll_seconds`.
    google_mcp_poll_seconds: float = 600.0

    # Web fetch (D-web-read): an ungated read, granted only via the `web-read`
    # pack. The cert/key/CA-bundle settings configure ONE outbound identity for
    # every fetch this process makes — never a per-call agent argument (see the
    # policy note in gateway/capabilities.py). PEM paths, not PKCS#12; must be
    # readable by the process running the app.
    fetch_client_cert: str = ""
    fetch_client_key: str = ""
    fetch_ca_bundle: str = ""
    # Comma-separated host suffixes the client cert may be PRESENTED to
    # (e.g. "corp.example.com,tools.internal"). Empty = present it to every
    # host — fine on a home network, but a corporate PKI identity should be
    # scoped so an agent-named external URL can't be handed the cert.
    fetch_cert_hosts: str = ""
    fetch_timeout: float = 30.0
    fetch_max_bytes: int = 2_000_000

    # Pluggable outbound trust for the FIXED, operator-configured integration
    # clients — Jira, graphiti-core's LiteLLM calls, the LiteLLM admin/embed calls
    # (work-transition compatibility design, decision 3; see
    # integrations/http.py). Distinct from the fetch_* settings above, which
    # scope an agent-named URL's client identity by host; these apply
    # uniformly because the target of each of those calls is one fixed,
    # operator-configured endpoint. Empty (default) = unchanged home-network
    # behavior — public CA verification, no client cert.
    ca_bundle: str = ""  # path to a custom trust bundle (httpx `verify=`)
    client_cert: str = ""  # path to a client cert, or a combined cert+key PEM
    client_key: str = ""  # path to the client key, if not combined with client_cert above
    # CC_TLS_INSECURE=1 turns verification OFF for EVERY client built from
    # integrations/http.py:client_kwargs() — Jira, Confluence, LiteLLM, the
    # graph, forge, speech, attachments, the self-check and Systems probes,
    # Exchange and the agents' web fetch — and WINS over CC_CA_BUNDLE (ruled
    # 2026-10-29, epic small-fixes Decision 11). It is the same deployment
    # knob curl/uv/npm/podman read, and this field is the ONE place the
    # application reads it; no module reads it from os.environ. An EMPTY
    # value (`CC_TLS_INSECURE=`) is false, so a blank `.env` line boots.
    tls_insecure: bool = False

    # Jira API flavor (Jira Data Center flavor design, 2026-09-23, decision 1):
    # "cloud" (default — REST API v3, ADF rich text, cursor search) or
    # "server" (Data Center/Server — REST API v2 only, wiki-markup rich text,
    # offset search, and no filter-search/dashboard/gadget endpoints at all).
    # This is NOT an auth-only seam: the flavor selects the PATHS and body
    # shapes `integrations/jira.py` uses, through `_api()`. The server shapes
    # are coded to Atlassian's published Data Center REST reference;
    # `scripts/atlassian_probe.py` is how they are verified against a real
    # instance, and `_verify_auth_once` cross-checks the switch against the
    # instance's own `serverInfo.deploymentType`.
    jira_api_flavor: str = "cloud"
    # Jira auth mode: "" (default) means DERIVE FROM THE FLAVOR — "bearer"
    # under `server` (a PAT in CC_JIRA_API_TOKEN, email ignored), "basic"
    # under `cloud` (email + API token). An explicit "basic"/"bearer" always
    # wins: Basic works on BOTH products, so the flavor can only pick a
    # sensible default, never dictate the mode.
    jira_auth_mode: str = ""

    # Git-hosting read integration (work-transition compatibility design, the
    # "Git hosting" catalog-implications bullet): Central Command is a CLIENT of
    # existing forges (GitHub, self-hosted GitLab), never a host. Multiple
    # NAMED instances are first-class — "name=kind:base_url" per instance,
    # comma-separated, e.g.
    # "github=github:https://api.github.com,work-gl=gitlab:https://gitlab.example.com".
    # Empty = the `forge-read` pack's tools answer "no forge instances
    # configured" rather than erroring. Parsed defensively by
    # integrations/forge.py — a malformed entry fails loud, naming itself.
    forge_instances: str = ""
    # Per-instance PAT: CC_FORGE_TOKEN_<NAME> (name upper-cased, '-'→'_'), the
    # same convention as CC_LLM_PROXY_KEY_<AGENT_ID> above — read dynamically
    # from os.environ by forge.py, not a Settings field (the instance set is
    # open-ended). Missing token for a configured instance = requests go
    # UNAUTHENTICATED (works for public GitHub, subject to rate limits) rather
    # than refusing.

    # Native Confluence client (D-confluence). Same giftable
    # convention as jira_base_url above: no instance-specific default, so a
    # gift install never points at the operator's Confluence — unset + a confluence
    # pack granted means reads fail loudly with a URL-shaped error. The operator's
    # instance sets these in .env.
    confluence_base_url: str = ""
    confluence_email: str = ""
    confluence_api_token: str = ""
    # Auth mode, same seam as jira_auth_mode: "" (default) derives from
    # confluence_api_flavor — "bearer" under `server` (a PAT, email ignored),
    # "basic" under `cloud` (email + API token). An explicit value wins.
    confluence_auth_mode: str = ""
    # API flavor: "cloud" (default, REST API v2 + v1 search) or "server" (DC
    # 9.x, everything via REST API v1). The server shapes are coded to
    # Atlassian's published DC 9.x docs; `scripts/atlassian_probe.py` walks
    # every path each flavor uses and is how they get verified on-site.
    confluence_api_flavor: str = "cloud"
    # Names the active macro/profile an operator is using (e.g. a documented
    # space layout or template set) — informational only, read by agents to
    # know which convention applies; nothing here parses or enforces it.
    confluence_profile: str = ""

    # Brave Search (the `web-search` pack). Empty = search is UNAVAILABLE and
    # `search_web` says so honestly rather than raising — an agent without it
    # asks the operator for URLs and reads them with `fetch_url`.
    brave_api_key: str = ""

    # The operator's own timezone — the EA's calendar day is a LOCAL day
    # (00:00-24:00 here), never a UTC one, because "today's schedule" is a fact
    # about where the operator is standing.
    ea_timezone: str = "America/Denver"

    # Live email feed (M12). PULL: Central Command polls the façade and enrolls new
    # mail into the Work Ledger; the dispatcher's valves then govern the pace.
    #   feed_enabled       -> autostart the poll loop with the API (default OFF)
    #   feed_poll_seconds  -> how often to list for new mail
    #   feed_query         -> the Gmail search scoping WHAT is ingested — this
    #                         one knob decides ingest volume. EVERY email is
    #                         considered (the operator's ruling, 2026-12-02,
    #                         DL-240): sent and received, every folder and
    #                         label, spam and trash included. Drafts are left
    #                         out: a draft is mail nobody sent or received yet,
    #                         and it changes under edit. Gmail's `in:anywhere`
    #                         is every place; Exchange lists every mail folder.
    feed_enabled: bool = False
    feed_poll_seconds: float = 60.0
    feed_query: str = "in:anywhere -in:drafts newer_than:1d"

    # Backlog sweep (M13): windowed walk backwards through mailbox history,
    # enrolling refs only (content fetched at claim time). The cutoff is a
    # DATE, not a duration — a fixed, auditable line per deployment: mail older
    # than this is never processed. Empty = the sweep refuses to start.
    # Window = days per list query (bisected if over the provider's 2,500-ref cap).
    # The query is every place but drafts, as the feed's (DL-240); a sweep is
    # progress through ONE query, so changing it starts the sweep again.
    backlog_query: str = "in:anywhere -in:drafts"
    backlog_window_days: int = 30
    backlog_cutoff_date: str = ""  # ISO date/datetime, e.g. "2026-04-20"

    # API.
    api_host: str = "0.0.0.0"
    api_port: int = 8080

    # Run modes.
    #   test_model      -> drive agents with a deterministic model (no API key
    #                      needed). NOT a field: no environment variable or env
    #                      file can set it (see the property at the foot of the
    #                      class), only code in this process.
    # There is no executor mode: every approved action performs its write.

    # Backpressure dispatcher (Phase 2, M7). PULL not push — these are the valves.
    #   dispatch_enabled          -> autostart the drain loop with the API
    #   dispatch_concurrency      -> max work items in flight at once (D15: start 1)
    #   dispatch_approval_limit   -> pause dispatch while this many proposals are
    #                                AWAITING_HUMAN, so agents can't outrun review
    #   dispatch_max_attempts     -> attempts before an item is parked FAILED
    #   dispatch_stale_claim_seconds -> recover items a crashed process left CLAIMED
    dispatch_enabled: bool = False
    dispatch_concurrency: int = 1
    dispatch_approval_limit: int = 3
    dispatch_poll_seconds: float = 2.0
    dispatch_max_attempts: int = 3
    dispatch_stale_claim_seconds: int = 900

    # The largest attachment the cockpit send path accepts, in bytes (R4,
    # GATE-084). 50 MiB is the ruled default (the operator, 2026-10-29,
    # Decision 2: today's value, so nothing that works starts failing). The
    # validator refuses a cap whose base64 frame cannot fit under the API's
    # websocket limit (`WS_MAX_SIZE_BYTES`). The cockpit's own inline limit is
    # its own env knob (NERVE_UPLOAD_INLINE_ATTACHMENT_MAX_MB), Node cannot
    # read this one; only the defaults are pinned equal.
    attachment_max_bytes: int = 50 * 1024 * 1024

    # Mail attachments (DL-216). The largest one fetched and read, in bytes:
    # a bigger file is named to the agent as not read. 10 MiB is under Gmail's
    # own 25 MB message limit on purpose: the bytes cross n8n as one base64
    # JSON answer. And how much of one attachment's text the first prompt
    # shows; the whole text (to `mail_attachments.STORED_CHARS`) is kept and
    # `mail_read` pages through it.
    mail_attachment_max_bytes: int = 10 * 1024 * 1024
    mail_attachment_prompt_chars: int = 20_000

    @field_validator("tls_insecure", mode="before")
    @classmethod
    def _empty_tls_flag_is_false(cls, value):
        # `CC_TLS_INSECURE=` is how an installer leaves the key unanswered; a
        # plain bool field rejects "" and would stop the boot.
        if isinstance(value, str) and not value.strip():
            return False
        return value

    @field_validator("attachment_max_bytes")
    @classmethod
    def _attachment_cap_fits_the_transport(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("CC_ATTACHMENT_MAX_BYTES must be a positive number of bytes")
        inflated = 4 * ((value + 2) // 3)  # base64 length of `value` bytes
        if inflated > WS_MAX_SIZE_BYTES:
            raise ValueError(
                f"CC_ATTACHMENT_MAX_BYTES={value:,} is {inflated:,} bytes after "
                f"base64, over the API's websocket limit of {WS_MAX_SIZE_BYTES:,} "
                "(--ws-max-size); the socket would close before the clean "
                "refusal could fire. Lower the cap."
            )
        return value

    @field_validator("plan_day_start", "plan_day_end")
    @classmethod
    def _plan_day_is_a_local_clock_time(cls, value: str) -> str:
        import re
        from datetime import time as _time

        text = str(value or "").strip()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
        if not m:
            raise ValueError(f"CC_PLAN_DAY_START/END must be a local time HH:MM, got {value!r}")
        _time(int(m.group(1)), int(m.group(2)))  # raises on 25:00 or 08:61
        return text

    @field_validator("plan_min_block_minutes")
    @classmethod
    def _plan_min_block_is_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("CC_PLAN_MIN_BLOCK_MINUTES must be a positive number of minutes")
        return value

    # Semantic relatedness freeze (2026-08-19) — the fuzzy layer of the
    # relatedness lock. The claim query hard-locks exact keys (thread, subject,
    # sender); this gate catches what no key can — same topic, different
    # everything — by comparing the claimed item's embedding against every item
    # still in flight or owing an unexecuted proposal, and releasing it back
    # with a backoff on a match. Fail-open: an unreachable embedder never
    # blocks dispatch. Skipped under the test model (no proxy to embed with).
    #   semantic_freeze_enabled   -> the gate itself
    #   semantic_freeze_threshold -> cosine similarity at or above which the
    #                                item is frozen; lower = more aggressive
    semantic_freeze_enabled: bool = True
    semantic_freeze_threshold: float = 0.70
    # Relatedness lock, fourth key (epic relatedness-hold, 2026-11-02): the
    # entities the triage model extracts from each claimed item, stored on the
    # row as `work_item.entity_keys`. Off means no extraction and no entity
    # overlap in the lock; rows already keyed keep locking.
    #   entity_keys_enabled -> the layer itself
    entity_keys_enabled: bool = True

    # Targeted pending-proposal context (2026-09-22, v2.40.0). The triage
    # prompt used to carry the intents of up to 20 proposals awaiting the
    # operator, related or not — twenty examples of whatever the queue was
    # full of, which primed the agent into repeating the pattern (the
    # sender-disposition episode flood). Now only pending intents whose
    # embedding sits within `pending_context_threshold` of the item are
    # shown, at most `pending_context_limit`, and none when the embedder is
    # unreachable (the duplicate guard degrades to the mechanical locks).
    pending_context_threshold: float = 0.50
    pending_context_limit: int = 3

    # Heartbeat (Phase 4, D27) — the scheduler for recurring team work.
    # Approval attaches to what the work DOES, never to the trigger: the
    # heartbeat only invokes levers the operator already has (enroll mail,
    # open the drain, create tasks, snapshot reports) and can neither perform
    # nor approve a write. Same opt-in rule as the dispatcher and feed:
    #   heartbeat_enabled      -> autostart the tick loop with the API
    #   heartbeat_tick_seconds -> how often due schedules are checked
    heartbeat_enabled: bool = False
    heartbeat_tick_seconds: float = 15.0

    # Orchestration (D7 phase 2). Safety BACKSTOPS, not pacing — the operator's call
    # (2026-07-24): how long a project takes doesn't matter; what matters is
    # catching stuck. The control is the progress ledger + stall escalation;
    # these caps only bound runaway token burn, and hitting any of them forces
    # an operator question instead of another round.
    #   orch_stall_limit  -> consecutive no-progress/looping rounds before the
    #                        driver escalates to the operator
    #   orch_max_rounds   -> hard ceiling on orchestration rounds per project
    #   orch_fanout_limit -> hard ceiling on child assignments per project
    orch_stall_limit: int = 2
    orch_max_rounds: int = 50
    orch_fanout_limit: int = 25

    # Task backstops (epic-task-backstops). An agent-created task records its
    # creator chain; a creation that would make the chain longer than this is
    # refused at `routes.create_and_run_task` with a `task.refused` event.
    #   task_max_depth -> agent-created tasks in the lineage INCLUDING the new
    #                     one (operator task -> T1 -> T2 -> T3 allowed, T4 not)
    #   task_fanout_limit -> tasks one creating TASK may create (counted by
    #                     parent task id, so a retry-parked re-run in a new
    #                     session continues the count; a creator with no task is
    #                     counted by its session). The orchestrator's assign_work
    #                     lands here too, against its project task
    task_max_depth: int = 3
    task_fanout_limit: int = 25

    # Gate overrides, safeguard 3 (epic-gate-overrides story 5.7): the shadow
    # period a NEW override runs — how many matching proposals the operator
    # must approve (as ordinary proposals, created after the override was
    # granted) before the override decides one itself. 0 turns it off, except
    # on a class that requires acknowledgement (irreversible / LIVE), which is
    # floored at 1. Copied onto the override row at authoring: changing this
    # later never alters an override already authored.
    gate_override_shadow_runs: int = 5

    # Auditor (Phase 4, D8/D12) — independent re-verification of agent claims.
    #   auditor_enabled -> off by default; the human gate is the baseline
    #   auditor_mode    -> "shadow" records verdicts without changing any gate;
    #                      "active" graduates exactly one low-risk action class:
    #                      auto-confirming CONCURRED dismissals. Revocable by
    #                      flipping back — graduation is config, never code.
    #   auditor_document_mode -> the DOCUMENT dismissal class's own knob
    #                      (sources-catalog slice 6). `auditor_mode` stays the
    #                      EMAIL class's knob and nothing else: a per-class
    #                      mode is exactly what makes turning documents on NOT
    #                      an ungraduated graduation — email can be active
    #                      while documents accrue their own shadow evidence,
    #                      and each class is revoked on its own.
    auditor_enabled: bool = False
    auditor_mode: str = "shadow"
    auditor_document_mode: str = "shadow"

    # Deterministic stale-page annotation (sources-catalog slice 7,
    # Decision 9's own action class) — the same graduation ladder, its own
    # knob:
    #   'off'  (default) -> staleness reaches pages ONLY through gated repair
    #                       proposals. The claims ledger and the freshness
    #                       sweep still run; nothing touches Confluence.
    #   'auto'           -> the operator's graduation flip: the freshness
    #                       sweep writes the bounded stale panel DIRECTLY
    #                       through the credentialed Confluence client,
    #                       stamped actor 'system:wiki-freshness' and emitting
    #                       wiki.page.annotated. Deterministic template over
    #                       claim rows — no model anywhere in that path, which
    #                       is what makes it graduatable at all.
    wiki_annotation_mode: str = "off"

    # Graph verification auditor (2026-08-19 spec) — closes the loop after
    # graph.add_episode: the approval gated the EPISODE, extraction ran after
    # it, unreviewed. Same ladder, its own flags:
    #   graph_auditor_enabled -> off by default; the sweep still runs its
    #                            MECHANICAL checks once its schedule is
    #                            enabled, but the judgment agent only runs
    #                            (and verdicts only accrue) when this is on
    #   graph_auditor_mode    -> "shadow" parks every audited episode for the
    #                            operator with the verdict attached; "active"
    #                            auto-closes ONLY aligned + mechanically-clean
    #                            + addition-only rows. Deltas that INVALIDATE
    #                            existing facts always park — that class
    #                            (graph.verify_invalidation) graduates
    #                            separately, with its own flag, later.
    graph_auditor_enabled: bool = False
    graph_auditor_mode: str = "shadow"

    # The outage doctrine's ONE backoff curve (epic-outage-doctrine story 4,
    # 2026-10-27): every parked unit — a session resume, an approved execution,
    # a task re-run, a ledger item, an ingest job — waits `min(60 * 2^n, cap)`
    # seconds after its n-th transient failure (`contract.retry_backoff_seconds`)
    # and is retried for as long as the outage lasts. There is NO attempt limit
    # and DOWN never promotes anything to FAILED (the operator's ruling of
    # 2026-10-27); a semantic failure still lands FAILED at once. The cap is how
    # often a long outage is re-checked: an hour by default.
    retry_backoff_cap_seconds: int = 3600

    # LOUDNESS without a limit. A unit whose failures classify transient while
    # every dependency it recorded probes UP (a revoked key answering 403, a
    # firewall deny) would otherwise retry hourly in silence. From this many
    # attempts the retry sweep reports it once (`retry.failing_despite_probe`)
    # and `repo.units_failing_despite_probe` lists it for the outages surface.
    retry_loud_after_attempts: int = 3

    # The world-moved redraft chain's bound (epic-world-changed-redraft story
    # 3, the operator's ruling of 2026-10-28). A write that fails because the
    # world moved between approval and execution resumes its drafter, whose
    # redraft parks linked to it; this many such automatic redrafts may follow
    # ONE original. The failure after the last one is terminal and loud (FAILED
    # with chain_exhausted, one proposal.redraft_limit_reached, the drafter not
    # resumed, the session flagged exec_failed, the task FAILED). 0 means the
    # first world-moved failure is terminal; there is no unlimited value, and a
    # negative number is refused at startup. Only world-moved failures count:
    # any other semantic failure keeps its own honest resume.
    world_moved_redraft_limit: int = Field(default=3, ge=0)

    # ADMISSION CONTROL for model turns (2026-09-13, v2.28.1; per-backend in
    # v2.28.2). How many model requests Central Command lets be in flight at
    # once PER BACKEND, across every agent and every path (fresh runs,
    # resumes, conversations, heartbeat work). A local backend serving one
    # request at a time (llama-server `--parallel 1`) queues FIFO, so N
    # concurrent turns each wait N turns; the proxy's 300s timeout then
    # abandons most of them while the GPU keeps grinding the abandoned ones
    # — measured 2026-09-13: completions returned after 1h08m to clients
    # gone at 5 minutes. Queueing in-process costs nothing and a client
    # timeout no longer leaves a ghost request running.
    #
    # The limit is a property of the BACKEND, not of Central Command: a
    # hosted API takes hundreds in parallel and must not wait behind a local
    # 27B turn. So the spec names alias GROUPS that share one backend:
    #   "cc-default+cc-smart=1"              one slot shared by both aliases
    #   "cc-default=1;*=8"                    plus a pool of 8 for everything else
    # `+` joins aliases onto one pool, `;` (or `,`) separates pools, `*` is
    # the pool for any alias not named. Unnamed aliases are UNLIMITED when
    # there is no `*`. A bare integer means "*=N" (the v2.28.1 global form).
    # Empty = no gate at all.
    model_concurrency: str = ""

    # (The three per-surface retry limits that stood here — sessions,
    # executions, tasks — were removed by epic-outage-doctrine story 4; a value
    # still in a deployment's .env is ignored with one warning at startup, see
    # `RETIRED_ENV_KEYS`.)

    # LOOP BREAKER, not a budget. How many model requests one run may make
    # before pydantic-ai raises `UsageLimitExceeded`. Tokens are free here
    # (local models) — what is not free is a run that ping-pongs the same tool
    # call forever, holding a session RUNNING and nobody watching. Applied at
    # the one seam (`runtime/run.py:_run_live`), so every run path inherits it.
    # `UsageLimitExceeded` classifies SEMANTIC: a looping run re-loops on retry,
    # so exhaustion promotes to the operator rather than spinning.
    run_request_limit: int = 50

    # CONTEXT WINDOW of the model agents actually talk to, in input tokens —
    # the fallback when the proxy cannot tell us. LiteLLM only knows
    # `max_input_tokens` for models in its cost map, and the local deployments
    # (`cc-default` → qwen3.6-27b) are not in it, so `/model/info` answers
    # None today; declaring `model_info.max_input_tokens` on those deployments
    # is a litellm-manager proposal, not a code change. 200000 is deliberately
    # conservative: under-estimating the window makes us measure pressure too
    # early, over-estimating makes us miss it entirely.
    context_window: int = 200000

    # Fraction of the window at which a session is called "under context
    # pressure" (slice 1 emits an event and changes nothing). 0.6, not Claude
    # Code's 0.8-0.9: these sessions pause for days and the window can shrink
    # under them when the `cc-default` alias is re-pointed.
    context_pressure_threshold: float = 0.6

    # Tier-3: how long a clarification discussion may sit quiet before the
    # sweep flags it (S1, at the operator) or nudges the agent (S2).
    discussion_stall_hours: int = 24

    # The EA's CONTACT BUDGET (teaming doctrine, Decision 4; reduced to a
    # backstop 2026-11-18, docs/superpowers/specs/2026-11-18-ea-planning-design.md
    # D9): how many times a day the EA may open a conversation with the
    # operator unprompted. It no longer shapes the assistant's behaviour — its
    # charter does not mention it — and remains only as a mechanical stop on a
    # schedule that misfires, so the default (20) sits far above the scheduled
    # cadence. The dial is the operator's. 0 = unlimited, and every other
    # agent's budget IS 0 — this is a per-agent rule (runtime/attention.py),
    # not a system-wide throttle.
    ea_contact_budget_per_day: int = 20

    # The EA's PLANNING block (docs/superpowers/specs/2026-11-18-ea-planning-design.md
    # D2-D4; `reports/ea_backlog.py`). The control plane reads the operator's
    # backlog from Jira and ranks it in code; the EA narrates the ranking.
    #   plan_backlog_jql      -> the JQL that IS the operator's backlog. The
    #                            default reads the configured account's open
    #                            issues; a deployment where every issue is the
    #                            operator's sets its own (e.g. a project clause).
    #   plan_field_*          -> the display NAMES of the four planning custom
    #                            fields, resolved through the client's name-keyed
    #                            custom-field read. Names, never `customfield_NNNNN`
    #                            ids: an id means nothing on another instance.
    #   plan_value_unit       -> "points" or "currency": the label on Value and
    #                            Lateness loss. The arithmetic is the same.
    #   plan_hours_per_day    -> working hours a day assumed when a due date and an
    #                            estimate become a latest start. Kept as the rule
    #                            at step 3: free time is computed for ONE day, and
    #                            no future day's free time is forecast.
    #   plan_backlog_limit    -> the most issues read for ranking (`truncated` says
    #                            when the read hit it).
    #   plan_brief_items      -> the most ranked rows written into the brief.
    #   plan_day_start/end    -> the working window, local "HH:MM" in
    #                            `ea_timezone`, inside which the calendar block's
    #                            `free_time` is computed (step 3, D2/D5). Today's
    #                            window starts at now.
    #   plan_min_block_minutes-> a free stretch shorter than this is dropped, and
    #                            no work block is proposed shorter than it.
    #   plan_padding_window_days -> the days of recorded review outcomes (step 4a,
    #                            D6) the padding ratio of D4 reads: actual hours
    #                            over planned estimate hours.
    #   plan_padding_min_samples -> fewer outcomes than this with both numbers
    #                            and the padding stays 1.0 (the estimate as
    #                            entered); the ratio is clamped to 1.0-3.0.
    #   plan_enrich_per_run   -> the most issues `jira_planning_gaps` returns
    #                            (step 4b, D8): one night's enrichment, paced so
    #                            a first pass over a large backlog is not
    #                            hundreds of approvals at once.
    #   plan_overbooked_free_minutes -> an available day with less free time
    #                            than this inside the working window is
    #                            overbooked in the weekly plan's `week` block
    #                            (step 5, D9).
    #   plan_quarter_days     -> the quarterly review's reach: its audit reads
    #                            the last this-many days of the record and its
    #                            deadlines the coming this-many days (step 5).
    #   plan_team_jql         -> the JQL that IS the team's open, assigned work,
    #                            read by `jira_team_load` (step 6, D10;
    #                            `reports/ea_team.py`). Its one `assignee is not
    #                            EMPTY` clause is turned round for the unassigned
    #                            count; a JQL without exactly one gives none.
    #   plan_team_limit       -> the most issues that read takes (`truncated`
    #                            says when it hit it); the unassigned search too.
    #   plan_delegated_jql    -> the issues the operator waits on from other
    #                            people, the EA brief's `delegated` block (step 6,
    #                            D2). Empty turns the block off.
    plan_backlog_jql: str = "assignee = currentUser() AND statusCategory != Done"
    plan_field_stakes: str = "Stakes"
    plan_field_value: str = "Value"
    plan_field_lateness: str = "Lateness loss"
    plan_field_deadline_type: str = "Deadline type"
    plan_value_unit: str = "points"
    plan_hours_per_day: float = 6.0
    plan_backlog_limit: int = 200
    plan_brief_items: int = 25
    plan_day_start: str = "08:00"
    plan_day_end: str = "18:00"
    plan_min_block_minutes: int = 30
    plan_padding_window_days: int = 30
    plan_padding_min_samples: int = 5
    plan_enrich_per_run: int = 10
    plan_overbooked_free_minutes: int = 120
    plan_quarter_days: int = 90
    plan_team_jql: str = "statusCategory != Done AND assignee is not EMPTY"
    plan_team_limit: int = 500
    plan_delegated_jql: str = (
        "reporter = currentUser() AND assignee != currentUser() AND statusCategory != Done"
    )

    # Sandbox slice 1 (D-sandbox): the runner is a SEPARATE, credential-free
    # service (central_command/sandbox/runner.py) that drives ephemeral gVisor
    # Jobs on the compute node by shelling out to kubectl — this process talks
    # to it over plain HTTP, localhost-only, same trust as api_port today.
    #   sandbox_runner_url            -> ONE address for the whole process
    #   sandbox_session_ttl_seconds   -> mirrors CC_SANDBOX_SESSION_TTL_SECONDS
    #                                     read by the runner itself (kept here
    #                                     too so tools can describe it honestly)
    #   sandbox_exec_timeout_seconds  -> default per-exec bound; a tool call
    #                                     may ask for less, never more
    sandbox_runner_url: str = "http://127.0.0.1:8090"
    sandbox_runner_token: str = ""  # shared bearer token; runner enforces when set
    sandbox_session_ttl_seconds: int = 3600
    sandbox_exec_timeout_seconds: int = 120
    # The sandbox IMAGE, per backend. These were literals in runner.py until
    # v2.43.0, which made a re-tagged or mirrored image an edit to app source
    # (2026-09-23 design record, D2: the image manifest reaches every image).
    # The runner reads them from os.environ at call time — load_dotenv above
    # mirrors .env into the process environment — so these fields are the
    # DECLARATION (and .env.example's documentation), not a second reader.
    # Same image, a different ref form per backend on purpose: the kubelet
    # normalises a bare name to docker.io/library and cannot see `localhost/`,
    # podman resolves `localhost/` locally and would search registries for a
    # bare name. The local tags the build scripts produce are unchanged.
    sandbox_image: str = "localhost/cc-sandbox:1"  # rootless-podman backend
    sandbox_image_k8s: str = "docker.io/library/cc-sandbox:1"  # kubectl backend

    # Sandbox slice 2 (mcp.sync_source): the one gated exit from a sandbox into
    # servers/<id>/ in this repo. Cap is on TOTAL captured bytes across every
    # file in one proposal — the content is embedded in the proposal at
    # propose time, so an uncapped read would bloat the append-only event log
    # forever. mcp_servers_root empty means "<repo root>/servers", resolved at
    # use (both runtime, for the diff, and the Executor, for the write).
    mcp_sync_max_bytes: int = 524288
    mcp_servers_root: str = ""

    # Sandbox slice 3 (mcp.build_image / mcp.server_deploy): the two gated
    # steps that turn reviewed source into a running (namespace-scoped,
    # resource-limited, gVisor-isolated) pod. Both refuse loudly, not
    # silently, when unconfigured — an unset build host or kubeconfig must
    # never look like a build/deploy that quietly did nothing.
    #   mcp_build_host        -> ssh target the image is built ON (single-arch
    #                            per design §9.3 — the compute node only, since
    #                            that's where gVisor/the image will run).
    #                            Empty = refuse to build.
    #   mcp_deploy_kubeconfig -> path to the SCOPED kubeconfig
    #                            (make-mcp-kubeconfig.sh writes one) the
    #                            Executor applies manifests with. Empty =
    #                            refuse to deploy.
    mcp_build_host: str = ""
    mcp_deploy_kubeconfig: str = ""

    # litellm-manager troubleshooting (2026-08-06): a read-only kubeconfig
    # (deploy/k3s/make-litellm-kubeconfig.sh writes it) for runtime/tools.py's
    # litellm_read_logs — pods get/list + pods/log get ONLY, no
    # configmaps/deployments/secrets, because runtime/ tools may hold READ
    # credentials only.
    litellm_log_kubeconfig: str = ""

    # cc-crawler (2026-08-07): the browser-rendering crawl service, a
    # compute-node-pinned pod exposed by ServiceLB, so this stays LOOPBACK like
    # every other CC_* endpoint. Rung 2 for docs ingestion — rung 1 is
    # webfetch. Not reachable is a normal state (compute node down / not
    # deployed); integrations/crawler.py degrades instead of raising.
    crawler_url: str = "http://127.0.0.1:8091"

    # Bolt to the knowledge graph (2026-08-09 for the cockpit Graph panel;
    # since 2026-10-04 also graphiti-core's own driver), via
    # deploy/k3s/cc-graph-bolt.service (a standing port-forward of svc/neo4j
    # 7687 to 127.0.0.1 ONLY — same loopback rule as every other CC_*
    # endpoint; the ClusterIP-only Service is unchanged).
    # `integrations/neo4j_reader.py` opens every session read-only; there is
    # no raw-Cypher endpoint. Agents' graph READS run over this bolt
    # in-process; the rule `runtime/` lives under is that it holds no WRITE
    # path — it may not import graphiti_ingest, graphiti_client or
    # neo4j_writer (tests/test_governance.py).
    neo4j_url: str = "bolt://127.0.0.1:7687"
    neo4j_password: str = ""
    # Browser-reachable Neo4j Browser URL (tailnet) — display-only, for the
    # Systems view's "Open →" link. Same pattern as llm_proxy_ui_url: distinct
    # from neo4j_url (loopback bolt, by the failover invariant). Unset = no
    # link.
    neo4j_browser_url: str = ""

    # Browser-reachable n8n UI URL (tailnet) — display-only, for the Systems
    # view. Same pattern as llm_proxy_ui_url. Unset = no link.
    n8n_ui_url: str = ""

    # Browser-reachable VictoriaLogs UI URL (tailnet) — display-only, for the
    # Systems view. Same pattern as llm_proxy_ui_url. Unset = no link.
    vlogs_ui_url: str = ""

    # Browser-reachable llama-swap Web UI (tailnet) — the local-model slot
    # LiteLLM routes to (models, load state, request activity, token counts).
    # Display-only, for the Systems view; same pattern as llm_proxy_ui_url.
    # llama-swap lives on the compute host, not behind ServiceLB, so its
    # liveness probe is the same tailnet origin (no loopback exists for it).
    # Unset = no link.
    llama_swap_ui_url: str = ""

    # Browser-reachable Swagger (/docs) URLs for the sandbox runner and the
    # crawler — display-only, for the Systems view, labelled "Swagger" there.
    # Both services are loopback/cluster-internal; a value here implies the
    # operator has put a tailnet listener in front (e.g. tailscale serve).
    # Unset = no link.
    sandbox_docs_url: str = ""
    crawler_docs_url: str = ""

    # Browser-reachable database UI (e.g. pgweb, deploy/k3s/85-pgweb.yaml)
    # — display-only, for the Systems view. Unset = no link.
    db_ui_url: str = ""

    # The application self-check (central_command/selfcheck.py; design record
    # 2026-10-01, D4): the same checks the installer's `verify` phase runs, as
    # the app, from inside the API. READINESS only — a failed check changes
    # nothing, it is shown (see the module docstring for why that line holds).
    #   selfcheck_on_start            -> one run in the background at API
    #                                    start, so the Systems page has a
    #                                    result without anyone asking. Never
    #                                    under the test suite or the test model
    #                                    (api/selfcheck.py:start_on_boot).
    #                                    Two checks spend one model request
    #                                    each, which is why it is a switch.
    #   selfcheck_completion_timeout  -> seconds `completion-as-app` waits for
    #                                    its one-token reply. GENEROUS on
    #                                    purpose: a local single-slot backend
    #                                    queues requests FIFO (see
    #                                    model_concurrency), so the check can
    #                                    wait behind a whole agent turn and
    #                                    still be healthy. The CLI's
    #                                    `--timeout` overrides it for one run.
    selfcheck_on_start: bool = True
    selfcheck_completion_timeout: float = 300.0

    # Where everything a deploy command GENERATES lives — logs, diagnostics,
    # the installed manifest, pid files, the cockpit-driven updater's working
    # dir, discovery evidence (design record 2026-09-23, D7). Nothing under
    # `deploy/` is written any more, so `git status` is clean after every
    # command and an update never has to merge around a log file. The BASH
    # side resolves this and writes it into `.env` on first run (deploy/
    # env-lib.sh `cc_state_dir`), because bash-on-MSYS and Python disagree on
    # how to spell a Windows path; `resolved_state_dir()` below is the
    # fallback for a process that starts before any script has run, and it
    # mirrors that function exactly.
    state_dir: str = ""

    def resolved_state_dir(self) -> str:
        """`CC_STATE_DIR`, or the same default deploy/env-lib.sh computes.

        Mirror of `cc_state_dir` / `cc_install_id`: `<basename>-<sha256[:8]>`
        of the repo root's POSIX spelling, under
        `${XDG_STATE_HOME:-~/.local/state}/central-command/`. A second checkout
        of the same release on one machine therefore gets its own state dir.
        """
        if self.state_dir:
            return self.state_dir
        import hashlib
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        norm = root.as_posix()
        install_id = f"{root.name}-{hashlib.sha256(norm.encode()).hexdigest()[:8]}"
        base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
        return str(Path(base).as_posix() + f"/central-command/{install_id}")

    # The instance overlay for the bundled skills (epic-instance-facts-
    # relocation, R1/R2, INSTANCE-008): a directory of `<field>.md` files, each
    # the deployment's own text for one `<!-- overlay: <field> -->` marker in a
    # skill. It lives OUTSIDE the checkout on purpose — it cannot be committed
    # and the updater's `git reset --hard` never touches it. Blank = the
    # default under the state directory.
    skill_overlay_dir: str = ""

    # The checkout whose `skills/` tree the release comparison and the import's
    # provenance stamp read (`importer.checkout_root()` is the one reader). Blank = the checkout
    # this code runs from, which is what every deployment wants.
    repo_root: str = ""

    def resolved_skill_overlay_dir(self) -> str:
        """`CC_SKILL_OVERLAY_DIR`, or `<resolved_state_dir()>/skill-overlay`."""
        if self.skill_overlay_dir:
            return self.skill_overlay_dir
        return self.resolved_state_dir().rstrip("/") + "/skill-overlay"

    def agent_proxy_key(self, agent_id: str | None) -> str:
        """The per-agent LiteLLM virtual key for `agent_id`, from
        CC_LLM_PROXY_KEY_<AGENT_ID> (upper-cased, '-'→'_'), or "" if unset.
        Read from the environment dynamically since the agent set is open."""
        if not agent_id:
            return ""
        return os.environ.get(f"CC_LLM_PROXY_KEY_{agent_id.upper().replace('-', '_')}", "")

    def agent_model(self, agent_id: str | None) -> str:
        """Per-agent MODEL override for `agent_id`, from CC_MODEL_<AGENT_ID>
        (same provider:model shape as CC_DEFAULT_MODEL), or "" if unset. Lets
        one agent canary a different LiteLLM alias while everyone else stays
        on default_model. Read dynamically
        for the same reason as agent_proxy_key."""
        if not agent_id:
            return ""
        return os.environ.get(f"CC_MODEL_{agent_id.upper().replace('-', '_')}", "")

    # The test model: a switch the environment cannot reach. A pydantic private
    # attribute is never read from env or `.env`, so `CC_TEST_MODEL=true` (or
    # the retired demo-model key) in either leaves it False; the property
    # setter below is what `monkeypatch.setattr(settings, "test_model", True)`
    # calls, because pydantic v2's BaseModel.__setattr__ routes a name that is a
    # class-level property to that property. Epic run-modes, story 3.
    _test_model: bool = PrivateAttr(default=False)

    @property
    def test_model(self) -> bool:
        """True when agents run on the deterministic doubles of
        `runtime/spike_model.py` (no provider, no key). Set in-process only —
        by the test suite — and never by a deployment."""
        return self._test_model

    @test_model.setter
    def test_model(self, value: bool) -> None:
        self._test_model = bool(value)


settings = Settings()
