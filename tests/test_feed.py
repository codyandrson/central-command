"""Live email feed tests (M12).

The properties that matter: **provider messages get a stable ledger identity**
(Gmail's immutable id → idempotent enrollment; conversation_id → thread id, so
M9 folding works on real mail), **known mail is never re-fetched** (the poller
checks the ledger before touching the provider), and **HTML-only mail still
yields a body** (real inboxes are full of it — the first live fetch was one).

The façade is faked here; a live smoke test runs only on CC_LIVE_FACADE_TESTS=1.
"""

from __future__ import annotations

import os

import pytest

from central_command.config import settings
from central_command.db import repo
from central_command.ingest import feed, ledger
from central_command.integrations import email_facade
from tests.conftest import needs_pg

MSG = {
    "uuid": "feedtest001",
    "conversation_id": "feedthread001",
    "from": "dana@example.com",
    "subject": "TASKS-12 moving again",
    "date": "2026-07-18T10:00:00.000Z",
    "snippet": "the snippet",
    "body_text": "TASKS-12 moves to Sep 1.",
    "body_html": "",
}


@pytest.fixture(autouse=True)
async def clean():
    # NB: conftest's `pg_available()` can't be called here — it runs
    # `asyncio.run`, which inside the running test loop always throws, and that
    # silently skipped the wipe once. Probe by just doing the work.
    try:
        await _wipe()
    except Exception:  # noqa: BLE001 — no PG; the needs_pg tests skip anyway
        yield
        return
    yield
    await _wipe()


async def _wipe():
    conn = await repo._conn()
    try:
        await conn.execute("delete from work_item where message_id like '<gmail-msg-feedtest%'")
    finally:
        await conn.close()


def test_provider_body_falls_back_html_then_snippet():
    assert ledger.provider_body(MSG) == "TASKS-12 moves to Sep 1."
    html_only = {**MSG, "body_text": "", "body_html": "<p>Hello <b>world</b></p>"}
    assert ledger.provider_body(html_only) == "Hello world"
    # HTML wins when both parts exist: the plain part of marketing mail is
    # mostly tracking URLs (`ingest/mailtext.py`).
    both = {**MSG, "body_html": "<p>from the html part</p>"}
    assert ledger.provider_body(both) == "from the html part"
    bare = {**MSG, "body_text": "", "body_html": ""}
    assert ledger.provider_body(bare) == "the snippet"


@needs_pg
async def test_enrollment_is_idempotent_and_thread_aware():
    first = await ledger.enroll_provider_message(MSG)
    again = await ledger.enroll_provider_message(MSG)
    assert first["enrolled"] and again["duplicate"]

    conn = await repo._conn()
    try:
        row = await conn.fetchrow(
            "select thread_id, feed, source, subject from work_item where message_id = $1",
            first["message_id"],
        )
    finally:
        await conn.close()
    assert row["thread_id"] == "<gmail-thread-feedthread001@central_command.feed>"
    assert (row["feed"], row["source"]) == ("live", "gmail")
    assert row["subject"] == "TASKS-12 moving again"


@needs_pg
async def test_poll_stores_direction_from_the_record_or_else_the_listed_reference(monkeypatch):
    """DL-240: every place is listed, sent mail included. The record's labels
    decide the direction; when the read carries none (Gmail's MCP message
    read) the labels the list showed on the reference serve; none anywhere
    means no `direction` key."""

    async def fake_list(scope_query):
        return [
            {"uuid": "feedtest101", "conversation_id": "t101"},
            {"uuid": "feedtest102", "conversation_id": "t102", "labels": ["sent"]},
            {"uuid": "feedtest103", "conversation_id": "t103"},
        ]

    records = {
        "feedtest101": {**MSG, "uuid": "feedtest101", "to": "a@example.com", "labels": ["inbox"]},
        "feedtest102": {**MSG, "uuid": "feedtest102", "to": "jane.doe@example.com"},
        "feedtest103": {**MSG, "uuid": "feedtest103"},
    }

    async def fake_get(uuid):
        return records[uuid]

    monkeypatch.setattr(email_facade, "list_refs", fake_list)
    monkeypatch.setattr(email_facade, "get_message", fake_get)
    assert (await feed.poll_once())["enrolled"] == 3

    async def payload(uuid):
        conn = await repo._conn()
        try:
            raw = await conn.fetchval(
                "select payload from work_item where message_id = $1",
                ledger.provider_message_id(uuid),
            )
        finally:
            await conn.close()
        import json

        return json.loads(raw) if isinstance(raw, str) else raw

    received = await payload("feedtest101")
    assert (received["direction"], received["labels"]) == ("received", ["inbox"])
    assert received["to"] == "a@example.com" and "To: a@example.com" in received["text"]
    sent = await payload("feedtest102")
    assert (sent["direction"], sent["labels"]) == ("sent", ["sent"])
    unknown = await payload("feedtest103")
    assert "direction" not in unknown and "labels" not in unknown


@needs_pg
async def test_poll_skips_known_mail_without_refetching(monkeypatch):
    fetched = []

    async def fake_list(scope_query):
        return [
            {"uuid": "feedtest001", "conversation_id": "feedthread001"},
            {"uuid": "feedtest002", "conversation_id": "feedthread002"},
        ]

    async def fake_get(uuid):
        fetched.append(uuid)
        return {**MSG, "uuid": uuid, "conversation_id": "feedthread002"}

    monkeypatch.setattr(email_facade, "list_refs", fake_list)
    monkeypatch.setattr(email_facade, "get_message", fake_get)

    # First sweep: both are new → both fetched and enrolled.
    r1 = await feed.poll_once()
    assert (r1["refs"], r1["new"], r1["enrolled"]) == (2, 2, 2)
    assert sorted(fetched) == ["feedtest001", "feedtest002"]

    # Second sweep: nothing new → the provider is not asked for content at all.
    fetched.clear()
    r2 = await feed.poll_once()
    assert (r2["refs"], r2["new"], r2["enrolled"]) == (2, 0, 0)
    assert fetched == []


@needs_pg
async def test_one_unreadable_message_never_stops_the_poll(monkeypatch, caplog):
    """The operator's ruling, 2026-11-27: Gmail withholding one message must
    not break the feed. The poll used to stop at the first failed read, so
    every later poll stopped at the same message and nothing after it was ever
    enrolled."""

    async def fake_list(scope_query):
        return [
            {"uuid": "feedskip001", "conversation_id": "feedskipt001"},
            {"uuid": "feedskip002", "conversation_id": "feedskipt002"},
            {"uuid": "feedskip003", "conversation_id": "feedskipt003"},
        ]

    async def fake_get(uuid):
        if uuid == "feedskip001":
            raise email_facade.EmailFacadeError("HTTP 422 withheld", status_code=422)
        if uuid == "feedskip002":
            raise email_facade.EmailFacadeError("HTTP 503 blocked", status_code=503)
        return {**MSG, "uuid": uuid, "conversation_id": "feedskipt003"}

    monkeypatch.setattr(email_facade, "list_refs", fake_list)
    monkeypatch.setattr(email_facade, "get_message", fake_get)
    feed._refused.clear()
    with caplog.at_level("WARNING", logger="central_command.ingest.feed"):
        r1 = await feed.poll_once()
        # The third message got through although the two before it failed.
        assert (r1["new"], r1["enrolled"], r1["skipped"]) == (3, 1, 2)
        # Next poll: both are still listed and nothing new got through, and one
        # failure is outage-shaped, so the poll says so (never silent)...
        with pytest.raises(email_facade.EmailFacadeError, match="503"):
            await feed.poll_once()
    # ...but the per-message warning is not repeated every poll.
    assert sum("could not be read" in r.message for r in caplog.records) == 2


@needs_pg
async def test_a_provider_that_is_down_still_fails_the_poll(monkeypatch):
    asked = []

    async def fake_list(scope_query):
        return [{"uuid": f"feeddown00{i}", "conversation_id": f"feeddownt00{i}"} for i in range(6)]

    async def fake_get(uuid):
        asked.append(uuid)
        raise email_facade.EmailFacadeError("HTTP 503 down", status_code=503)

    monkeypatch.setattr(email_facade, "list_refs", fake_list)
    monkeypatch.setattr(email_facade, "get_message", fake_get)
    feed._refused.clear()
    with pytest.raises(email_facade.EmailFacadeError):
        await feed.poll_once()
    assert len(asked) == feed._DOWN_AFTER  # it stops asking; it does not hammer


# A live read of the real mailbox is opt-in, like the graph's live probes
# (CC_LIVE_GRAPH_TESTS): the suite's no-live-world guard holds the façade at
# nothing, so this test reads the real endpoint and token from a fresh
# `Settings()` (the `.env`) and sets them function-scoped.
LIVE_FACADE = os.getenv("CC_LIVE_FACADE_TESTS") == "1"


@pytest.mark.skipif(not LIVE_FACADE, reason="live façade read is opt-in: CC_LIVE_FACADE_TESTS=1")
async def test_live_facade_lists_refs(monkeypatch):
    from central_command.config import Settings

    live = Settings()
    if not live.email_facade_token:  # a worktree without .env would probe the live n8n untokened
        pytest.skip("no email façade token in .env")
    monkeypatch.setattr(settings, "email_facade_url", live.email_facade_url)
    monkeypatch.setattr(settings, "email_facade_token", live.email_facade_token)
    refs = await email_facade.list_refs("newer_than:2d")
    assert all(set(r) >= {"uuid", "conversation_id"} for r in refs)


async def test_the_mcp_provider_lists_no_oftener_than_its_floor(monkeypatch):
    """Google counts one search as 10 of 5,000 requests a day, and two pollers
    call `poll_once`: a poll inside the floor sends nothing, whoever asks. No
    other provider has a floor (the operator, 2026-11-29: Gmail only)."""
    calls = []

    async def _list(query):
        calls.append(query)
        return []

    monkeypatch.setattr(feed.email_facade, "list_refs", _list)
    monkeypatch.setattr(feed, "_last_list", None)
    clock = [1000.0]
    monkeypatch.setattr(feed.time, "monotonic", lambda: clock[0])

    monkeypatch.setattr(feed.email_facade, "min_list_interval_seconds", lambda: 600.0)
    assert "not_due" not in await feed.poll_once()
    clock[0] += 599
    assert (await feed.poll_once())["not_due"] is True
    assert len(calls) == 1
    clock[0] += 1
    assert "not_due" not in await feed.poll_once()
    assert len(calls) == 2

    monkeypatch.setattr(feed.email_facade, "min_list_interval_seconds", lambda: 0.0)
    await feed.poll_once()
    await feed.poll_once()
    assert len(calls) == 4


def test_only_the_mcp_provider_has_a_list_floor(monkeypatch):
    from central_command.config import settings
    from central_command.integrations import email_facade

    monkeypatch.setattr(email_facade, "_exchange", lambda: None)
    for provider, floor in (("n8n", 0.0), ("native", 0.0), ("mcp", 600.0)):
        monkeypatch.setattr(settings, "google_provider", provider)
        assert email_facade.min_list_interval_seconds() == floor
    monkeypatch.setattr(email_facade, "_exchange", lambda: object())
    assert email_facade.min_list_interval_seconds() == 0.0  # Exchange reads the mail
