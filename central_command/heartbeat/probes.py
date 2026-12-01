"""Cheap per-dependency health probes — the health gate in front of the retry
sweep (outage equivalence, slice 5).

**Why a gate at all.** There is no attempt limit (outage doctrine story 4): a
parked unit waits as long as the outage lasts, and its attempt count drives the
one backoff curve. Re-driving it into a dependency that is still down would only
re-park it one step further along that curve, so the sweep asks the dependency
first, and **a gated skip consumes NO attempt** and moves no `not_before`, by
construction: skipping means the driver is never called. Attempts are spent
only when the dependency LOOKED healthy and the real call still failed — and a
unit that keeps doing that is reported (`retry.failing_despite_probe`).

**Cheap.** One probe per dependency per sweep (`ProbeCache`), run CONCURRENTLY
(`ProbeCache.warm`), and a dependency nothing is parked on and nothing records
down is never probed at all — so the common tick makes zero network calls. A
probe of a service is a raw, UNAUTHENTICATED request (operator ruling
2026-10-27): the sweep never spends a service credential asking whether Jira,
Confluence, a forge, n8n, the graph or the sandbox is there. The two model
probes are the stated exception (the operator confirmed it 2026-11-18): `llm`
and `embedder` each make one real request through the model proxy and send the
scoped model key it requires, never the admin key.
A jira / confluence / forge probe is a bare GET of the configured instance's
status route; ANY answer short of the transient statuses (the same set the
failure taxonomy uses, 403 included) means the instance is up. Calendar and mail
ride the n8n façade, so they are asked of its health.

**The model probes are the ones that cost anything** (a 1-token completion and a
one-word embedding, fractions of a cent). `litellm_check_model_health` is deliberately NOT used: its own
docstring says it makes a real provider call PER REGISTERED MODEL, which is a
health check that costs more than the work it guards.

Endpoints (the first three verified against the live Pi stack on 2026-07-31):
  n8n        GET  http://127.0.0.1:5678/healthz          -> 200 {"status":"ok"}
  calendar   the same n8n health (the façade host)
  google     GET  the root of oauth2/gmail/www.googleapis.com (unauthenticated;
             with CC_GOOGLE_PROVIDER=mcp the token host and the two MCP hosts,
             gmailmcp/calendarmcp.googleapis.com; UP without a socket unless
             CC_GOOGLE_PROVIDER is native or mcp)
  graph      TCP  the bolt port of CC_NEO4J_URL          (since 2026-10-04: graphiti-core
             runs in-process, so the graph's dependency is Neo4j itself)
  litellm    GET  http://127.0.0.1:4000/health/liveliness -> 200 "I'm alive!"
  llm        POST a 1-token completion on the default alias
  embedder   POST one embedding of one word on CC_EMBED_ALIAS
  jira       GET  <CC_JIRA_BASE_URL>/status    (unauthenticated)
  confluence GET  <CC_CONFLUENCE_BASE_URL>/status
  forge      GET  each CC_FORGE_INSTANCES base url; up when any answers
  sandbox    GET  CC_SANDBOX_RUNNER_URL (no /health route; a bare GET proves it
             is listening, as `api/systems.py` does)
Each is derived from the SAME setting the real client uses, so a redeployment
that moves a service moves its probe with it. A service that is NOT configured
(no Jira URL, no forge instance, no n8n façade URL, the test model for the model
chain) has nothing to wait for and probes UP.

The names are `contract/dependencies.DEPENDENCIES` (without `local`, which is
never probed); `PROBES` is keyed by exactly those, pinned by a parity test.
There is no UNKNOWN: a name with no probe cannot be recorded by any park.

Tier note: this module imports config, httpx and the standard library and
nothing else. It must stay that way — `heartbeat/` may never reach the gate
(tests/test_heartbeat.py).
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from central_command.config import settings

log = logging.getLogger(__name__)

# One constant, not a config knob: this is a liveness ping on the LAN (or a
# provider round-trip for a single token). Anything slower than this is, for the
# sweep's purposes, down — and the sweep's own cadence is the schedule row.
# The one exception is the model probe: a completion that is ACCEPTED and then
# silent for this long is queued behind other work, and `probe_llm` asks the
# proxy whether it is there before calling that an outage (DL-207).
PROBE_TIMEOUT_SECONDS = 5.0

# The dependency names (the vocabulary lives in `contract/dependencies.py`,
# which this module may not import; a parity test keeps the two equal). Strings
# rather than an enum so a result dict is JSON.
LLM = "llm"
EMBEDDER = "embedder"
GRAPH = "graph"
LITELLM = "litellm"
N8N = "n8n"
CALENDAR = "calendar"
GOOGLE = "google"
JIRA = "jira"
CONFLUENCE = "confluence"
FORGE = "forge"
SANDBOX = "sandbox"

# A response with one of these statuses is the dependency being unavailable, not
# answering. The same set as `contract.failures.TRANSIENT_STATUS` (pinned equal
# by a test), copied because this module may import config, httpx and the
# standard library only.
_DOWN_STATUS = frozenset({403, 408, 429, 500, 502, 503, 504, 529})


def _root(url: str) -> str:
    """The scheme://host:port root of a service URL, from the setting the real
    client uses — so the probe cannot drift away from the thing it probes."""
    parsed = httpx.URL(url)
    return f"{parsed.scheme}://{parsed.netloc.decode()}"


async def _get_ok(url: str) -> bool:
    async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
        resp = await client.get(url)
    return resp.status_code == 200


async def _answers(url: str) -> bool:
    """An UNAUTHENTICATED GET: any response that is not a transient status means
    the service is there and talking (a 401 or 404 is an answer). Raises on a
    transport failure — the cache reads a raise as DOWN."""
    async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
        resp = await client.get(url)
    return resp.status_code not in _DOWN_STATUS


async def probe_n8n() -> bool:
    """The n8n façade host (the email and calendar façades ride it). No façade
    URL means no n8n to wait for (the single-node install with n8n off leaves it
    empty): UP without a socket, like an unset Jira. The same setting the
    façade's own `configured()` reads; this module may not import it."""
    if not settings.email_facade_url:
        return True
    return await _get_ok(_root(settings.email_facade_url) + "/healthz")


async def probe_calendar() -> bool:
    """The calendar façade is a webhook on the same n8n host; its health IS the
    host's. (When the native Exchange client is configured the façade routes
    there instead, and this still asks n8n — a stated limit, see the epic.) No
    façade URL: nothing to wait for, UP without a socket."""
    if not settings.calendar_facade_url:
        return True
    return await _get_ok(_root(settings.calendar_facade_url) + "/healthz")


# The hosts the native Google client (`integrations/google.py`, DL-234) talks
# to: the token endpoint and the two API hosts. Copied because this module may
# import config, httpx and the standard library only; a test pins them equal to
# the client's own constants.
GOOGLE_HOSTS = (
    "https://oauth2.googleapis.com",
    "https://gmail.googleapis.com",
    "https://www.googleapis.com",
)


# The hosts the Google MCP client (`integrations/google_mcp.py`, DL-237) talks
# to by default: the same token endpoint and Google's two MCP servers. The probe
# derives the two MCP hosts from the settings the client posts to; a test pins
# these defaults equal to the settings' defaults.
GOOGLE_MCP_HOSTS = (
    "https://oauth2.googleapis.com",
    "https://gmailmcp.googleapis.com",
    "https://calendarmcp.googleapis.com",
)


def google_hosts() -> tuple[str, ...]:
    """The hosts the selected Google client calls; () when none is selected."""
    if settings.google_provider == "native":
        return GOOGLE_HOSTS
    if settings.google_provider == "mcp":
        return (
            GOOGLE_MCP_HOSTS[0],
            _root(settings.google_mcp_gmail_url),
            _root(settings.google_mcp_calendar_url),
        )
    return ()


async def probe_google() -> bool:
    """The selected Google client's hosts (REST or MCP), each an UNAUTHENTICATED
    GET of its root: any answer short of the transient statuses means Google is
    there (a 404 is an answer). Not selected (`CC_GOOGLE_PROVIDER` is neither
    `native` nor `mcp`) means nothing to wait for, and probes UP without a
    socket."""
    hosts = google_hosts()
    if not hosts:
        return True
    answers = await asyncio.gather(*(_answers(h + "/") for h in hosts))
    return all(answers)


async def probe_jira() -> bool:
    """The configured Jira instance's status route, unauthenticated. Unset means
    nothing to wait for."""
    if not settings.jira_base_url:
        return True
    return await _answers(settings.jira_base_url.rstrip("/") + "/status")


async def probe_confluence() -> bool:
    if not settings.confluence_base_url:
        return True
    return await _answers(settings.confluence_base_url.rstrip("/") + "/status")


async def probe_forge() -> bool:
    """Every configured forge instance is asked at once; the forge is up when
    ANY answers (a unit parked on one instance re-parks cheaply if it was the
    other that fell). No instance configured: nothing to wait for."""
    raw = [
        e.split(":", 1)[1].strip()
        for e in settings.forge_instances.split(",")
        if "=" in e and ":" in e.split("=", 1)[1]
    ]
    if not raw:
        return True

    async def _one(url: str) -> bool:
        try:
            return await _answers(url)
        except Exception:  # noqa: BLE001 — an unreachable instance is one "no"
            return False

    return any(await asyncio.gather(*(_one(u) for u in raw)))


async def probe_sandbox() -> bool:
    """The sandbox runner: it has no /health route (api/systems.py does the same
    bare GET), so reaching it at all is the proof."""
    if not settings.sandbox_runner_url:
        return True
    async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
        await client.get(settings.sandbox_runner_url)
    return True


async def probe_embedder() -> bool:
    """One embedding of a one-word input on the configured alias, through the
    same base URL and key the graph's embedder uses. The test model has no provider;
    an unconfigured live one is DOWN. Only a transient status counts as down."""
    if settings.test_model:
        return True
    base_url, api_key = settings.llm_base_url, settings.llm_api_key
    if not base_url or not api_key:
        return False
    async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
        resp = await client.post(
            base_url.rstrip("/") + "/v1/embeddings",
            headers={"Authorization": f"Bearer {api_key}", "content-type": "application/json"},
            json={"model": settings.embed_alias, "input": "ping"},
        )
    return resp.status_code not in _DOWN_STATUS


async def probe_graph() -> bool:
    """The knowledge graph: graphiti-core runs in this process, so what a
    retried `graph.*` action needs is Neo4j's bolt port (curation writes over
    it; an add_episode only enqueues, and the ingest worker retries its own
    transient failures). A TCP connect — no driver import, per the tier note."""
    parsed = httpx.URL(settings.neo4j_url)
    host, port = parsed.host, parsed.port or 7687
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=PROBE_TIMEOUT_SECONDS
        )
    except (TimeoutError, OSError):
        return False
    writer.close()
    try:
        await writer.wait_closed()
    except OSError:
        pass
    return True


async def probe_litellm() -> bool:
    """The LiteLLM ADMIN plane — the same deployment agent traffic proxies
    through, asked the cheapest question it answers."""
    return await _get_ok(settings.llm_proxy_base_url.rstrip("/") + "/health/liveliness")


async def probe_llm() -> bool:
    """The agent model chain: a 1-token completion against the configured base
    URL and default alias (`cc-default`), i.e. exactly the route a retried agent
    run would take — proxy, routing and provider together.

    Under the test model there is no provider to ask and no run that could fail on one,
    so the answer is yes. An UNCONFIGURED live provider is reported DOWN: a
    retry would raise the moment it resolved a model, and burning an attempt on
    that helps nobody.

    A response the chain actually produced means the chain is up, even when it
    is a refusal (a 4xx about the request). Only 429 and 5xx — the shapes the
    failure taxonomy calls transient — count as down.

    A completion the proxy ACCEPTED and had not answered within the probe
    timeout is not, on its own, an outage: the model server queues requests
    first-in-first-out behind whatever is generating (a triage turn over a
    long prompt holds the slot for minutes), and a one-token ping waits its
    turn like every other call. So a read timeout asks the proxy's admin
    plane whether it is there (`probe_litellm`, the question it answers
    without a model): yes means the chain is reachable and BUSY — up, and a
    retried run queues behind the slot exactly as it would have anyway; no
    means down. A connect failure never reaches this branch: it raises, and
    the cache reads a raise as down. (DL-207: read 2026-11-05, twenty false
    "llm down, ReadTimeout" outages in five days, every one with a session
    mid-generation.)
    """
    if settings.test_model:
        return True
    base_url, api_key = settings.llm_base_url, settings.llm_api_key
    if not base_url or not api_key:
        return False
    model = settings.default_model.split(":", 1)[-1]
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                base_url.rstrip("/") + "/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "content-type": "application/json"},
                json={
                    "model": model,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}],
                },
            )
    except httpx.ReadTimeout:
        log.info("probe llm: completion queued past %ss; asking the proxy", PROBE_TIMEOUT_SECONDS)
        return await probe_litellm()
    return resp.status_code != 429 and resp.status_code < 500


PROBES = {
    LLM: probe_llm,
    EMBEDDER: probe_embedder,
    GRAPH: probe_graph,
    LITELLM: probe_litellm,
    N8N: probe_n8n,
    CALENDAR: probe_calendar,
    GOOGLE: probe_google,
    JIRA: probe_jira,
    CONFLUENCE: probe_confluence,
    FORGE: probe_forge,
    SANDBOX: probe_sandbox,
}


class ProbeCache:
    """One answer per dependency per sweep.

    `warm()` probes a set of names CONCURRENTLY (the sweep calls it once, with
    every name a waiting unit or a recorded-down row needs), so a sweep over
    five dependencies costs the slowest probe, not the sum. Nothing is probed
    that nobody asked about, so a tick with nothing parked and nothing recorded
    down makes no network calls at all. A probe that RAISES (or times out) is a
    down dependency — an unreachable service is the case the gate exists for,
    and letting the exception escape would fail the whole sweep instead of
    deferring one worklist.
    """

    def __init__(self) -> None:
        self._results: dict[str, bool] = {}
        self._errors: dict[str, str] = {}

    async def _probe_one(self, dependency: str) -> None:
        probe = PROBES.get(dependency)
        if probe is None:  # `local`, or a name nothing can record
            self._results[dependency] = True
            return
        try:
            # The backstop allows two probe round-trips: the model probe may
            # follow its timed-out completion with the proxy question.
            ok = bool(await asyncio.wait_for(probe(), 2 * PROBE_TIMEOUT_SECONDS + 1))
            if not ok:
                self._errors[dependency] = "probe answered unhealthy"
        except Exception as e:  # noqa: BLE001 — an unreachable probe IS the signal
            log.info("probe %s failed: %s", dependency, e)
            ok = False
            self._errors[dependency] = (str(e) or type(e).__name__)[:300]
        self._results[dependency] = ok

    async def warm(self, dependencies) -> None:
        """Probe every not-yet-probed name in `dependencies`, all at once."""
        todo = [d for d in dict.fromkeys(dependencies or ()) if d and d not in self._results]
        if todo:
            await asyncio.gather(*(self._probe_one(d) for d in todo))

    async def healthy(self, dependency: str | None) -> bool:
        if dependency is None:
            return True
        if dependency not in self._results:
            await self._probe_one(dependency)
        return self._results[dependency]

    def mark_down(self, dependency: str, error: str) -> None:
        """Record `dependency` DOWN with `error`, overriding what its probe said.
        For a caller that knows something the probe cannot (the embedder
        record's mismatch, which the orchestration reads: this module imports
        no integration, so it cannot ask)."""
        self._results[dependency] = False
        self._errors[dependency] = error

    @property
    def results(self) -> dict[str, bool]:
        """What was probed this sweep, and what it said — for the sweep result,
        so a skipped tick that IS material says which dependency was down."""
        return dict(self._results)

    @property
    def errors(self) -> dict[str, str]:
        """Why each DOWN probe said no (an exception's text, or "unhealthy")."""
        return dict(self._errors)
