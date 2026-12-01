"""No mail provider is a NO, never an outage (2026-12-01 Windows demo).

A single-node install with n8n off (`CC_ENABLE_N8N=0`) and no Exchange has no
mailbox at all. The triage demo's `mail_search` reached the façade's loopback
default, read the refused connection as n8n DOWN, and the run parked and was
retried on a growing backoff for ever; the outage table then showed n8n "up"
with an item failing against it. Now `email_facade.provider_configured()` is the
one answer to "is there a mailbox", a mail read with none answers the agent
"no mail provider is configured" and never parks, and the n8n and calendar
probes have nothing to wait for when no façade URL is set. A configured façade
that is DOWN parks exactly as before.

Offline: the suite holds both façades at nothing (`conftest.NO_LIVE_WORLD`), so
the default here IS the unconfigured deployment; a test that wants a configured
façade sets it with a function-scoped monkeypatch.
"""

from __future__ import annotations

import socket
from types import SimpleNamespace

import httpx
import pytest
from pydantic_ai import CallDeferred

from central_command.config import settings
from central_command.heartbeat import probes
from central_command.integrations import email_facade, exchange
from central_command.runtime import tools
from central_command.runtime.deps import TriageDeps

NONE_CONFIGURED = "no mail provider is configured on this deployment"


def _park_ctx():
    """A run with a landing tail: a DOWN read here would raise CallDeferred."""
    return SimpleNamespace(deps=TriageDeps(agent_id="inbox-triage", park_reads=True))


@pytest.fixture(autouse=True)
def no_provider(monkeypatch):
    monkeypatch.setattr(settings, "test_model", True)
    for name in ("exchange_url", "exchange_username", "exchange_password"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "google_provider", "n8n")
    monkeypatch.setattr(settings, "email_facade_url", "")
    monkeypatch.setattr(settings, "email_facade_token", "generated-on-every-install")
    assert exchange.configured() is False


def _closed_loopback_url() -> str:
    """A façade URL on a loopback port nothing listens on: a refused connect,
    the shape of an n8n that is configured and DOWN."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}/webhook/cc-email-facade"


def test_provider_configured_is_the_one_answer(monkeypatch):
    # The installer's empty URL, with the token make-secrets always mints.
    assert email_facade.provider_configured() is False
    monkeypatch.setattr(settings, "email_facade_url", "http://n8n.example.com/webhook/x")
    assert email_facade.provider_configured() is True
    # Exchange configured wins over an empty façade.
    monkeypatch.setattr(settings, "email_facade_url", "")
    monkeypatch.setattr(settings, "exchange_url", "https://mail.example.com/ews/exchange.asmx")
    monkeypatch.setattr(settings, "exchange_username", "jane@example.com")
    monkeypatch.setattr(settings, "exchange_password", "pw")
    assert email_facade.provider_configured() is True
    # A selected Google client counts only with its settings.
    for name in ("exchange_url", "exchange_username", "exchange_password"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "google_provider", "native")
    monkeypatch.setattr(settings, "google_client_id", "")
    assert email_facade.provider_configured() is False


async def test_mail_search_with_no_provider_answers_a_no_and_never_parks():
    out = (await tools.mail_search(_park_ctx(), "from:jane@example.com")).return_value
    assert out.startswith(NONE_CONFIGURED)
    assert "not an outage" in out


async def test_mail_read_of_a_mail_not_in_the_queue_answers_a_no(monkeypatch):
    from central_command.db import repo

    async def no_row(ref):
        return None

    monkeypatch.setattr(repo, "mail_item", no_row)
    out = (await tools.mail_read(_park_ctx(), "u9")).return_value
    assert out.startswith(NONE_CONFIGURED)
    assert "'u9' is not in the queue" in out


async def test_mail_list_folders_with_no_provider_lists_no_gmail_labels():
    out = await tools.mail_list_folders(_park_ctx())
    assert out.startswith(NONE_CONFIGURED)
    assert "in:inbox" not in out


async def test_a_configured_facade_that_is_down_still_parks(monkeypatch):
    """The other half, unchanged: a façade with an address that refuses the
    connection is n8n DOWN, and the read parks on it."""
    monkeypatch.setattr(settings, "email_facade_url", _closed_loopback_url())
    assert email_facade.provider_configured() is True
    with pytest.raises(CallDeferred) as paused:
        await tools.mail_search(_park_ctx(), "from:jane@example.com")
    assert paused.value.metadata["dependencies"] == ["n8n"]


@pytest.mark.parametrize(
    ("probe", "url_key"),
    [(probes.probe_n8n, "email_facade_url"), (probes.probe_calendar, "calendar_facade_url")],
)
async def test_no_facade_url_probes_up_without_a_socket(monkeypatch, probe, url_key):
    class NoSocket:
        def __init__(self, *a, **k):
            raise AssertionError("an unconfigured façade must not be probed")

    monkeypatch.setattr(settings, url_key, "")
    monkeypatch.setattr(httpx, "AsyncClient", NoSocket)
    assert await probe() is True


async def test_a_configured_facade_is_still_probed(monkeypatch):
    monkeypatch.setattr(settings, "email_facade_url", _closed_loopback_url())
    with pytest.raises(httpx.ConnectError):
        await probes.probe_n8n()
