"""The dismissal auditor verifies a claim against the source, with read tools
only (DL-239, the operator's ruling 2026-12-02).

Until this, the auditor held no tools: a dismissal resting on a fact the mail
does not contain ("already tracked as TASKS-9") could only be challenged on
sight, so the operator did the check. Now it holds every pure-read pack,
as ordinary grants seeded once, and never a propose tool or a trigger,
whatever its grant rows say.
Every text here is synthetic.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pydantic_ai import RunContext
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from central_command.config import settings
from central_command.contract import DependencyDown
from central_command.contract.dependencies import NOT_READS, TOOL_DEPENDENCY
from central_command.db import repo
from central_command.gateway import auditor
from central_command.ingest import ledger
from central_command.runtime import packs
from central_command.runtime import tools as tools_mod
from tests.conftest import needs_pg
from tests.fake_world import fake_world

ROOT = Path(__file__).resolve().parent.parent

MAIL = (
    "Message-ID: <cc-audread-1@example.com>\nFrom: support@example-audread.com\n"
    "Subject: We've received your message\nDate: Tue, 01 Dec 2026 09:00:00 +0000\n\n"
    "Thanks for writing. A member of the team will reply soon.\n"
)
CLAIM = "auto-reply; the case is already tracked as TASKS-9, nothing owed"


DEFAULT = packs.AUDITOR_DEFAULT_PACKS


def test_the_default_grant_is_every_pure_read_pack_and_each_exception_is_named():
    # Pinned on purpose: a new read pack is NOT granted to the auditor until
    # someone adds it here, to AUDITOR_DEFAULT_PACKS and to the schema seed, or names
    # why it is left out. The loop below fails the suite until they do.
    assert DEFAULT == (
        "jira-read",
        "forge-read",
        "confluence-read",
        "graph-read",
        "catalog-read",
        "record-read",
        "activity-read",
        "calendar-read",
        "loe-read",
        "mail-read",
        "litellm-read",
    )
    for name in packs.PACKS:
        if not packs.is_pure_read_pack(name):
            continue
        assert (
            name in DEFAULT
            or packs.AUDITOR_NEVER_PACKS.get(name)
            or packs.AUDITOR_NOT_SEEDED_PACKS.get(name)
        ), f"{name} is a read pack the auditor is neither granted nor says why not"
    named = set(packs.AUDITOR_NEVER_PACKS) | set(packs.AUDITOR_NOT_SEEDED_PACKS)
    assert named <= set(packs.PACKS) and not named & set(DEFAULT)
    assert all(packs.is_pure_read_pack(n) for n in DEFAULT)


def test_the_schema_seed_grants_exactly_the_default_set_once():
    sql = (ROOT / "central_command" / "db" / "schema.sql").read_text(encoding="utf-8")
    block = sql[sql.index("select 'auditor', p, 'seed:auditor-read-packs'") :]
    listed = re.findall(r"'([a-z-]+-read)'", block[: block.index(") as p")])
    assert tuple(listed) == DEFAULT
    # Once per database: a revoked pack is never handed back by an update.
    assert "not exists (select 1 from app_setting where key = 'seed:auditor-read-packs')" in block


@needs_pg
async def test_the_auditor_holds_its_read_grants_in_the_database():
    rows = await repo.list_grants("auditor")
    active = {r["pack"] for r in rows if r["revoked_at"] is None}
    assert set(DEFAULT) <= active
    assert not active & {"task-create", "session-recall", "consult", "web-read", "web-search"}


def test_a_grant_can_never_give_the_auditor_anything_but_a_read():
    """The operator can revoke a read or grant the web packs; a mistaken grant
    of a propose pack, a trigger, the sandbox, consult or session recall is
    dropped at assembly."""
    mistaken = (*DEFAULT, "jira-propose", "task-create", "consult", "sandbox", "session-recall")
    assert packs.auditor_packs(mistaken) == DEFAULT
    assert packs.auditor_packs(("jira-read", "web-read")) == ("jira-read", "web-read")
    assert packs.auditor_packs(()) == ()
    names = packs.auditor_tool_names(mistaken)
    assert names, "the auditor holds no read tools"
    for name in names:
        assert not name.startswith("propose_"), name
        assert not name.startswith("sandbox_"), name
        assert name not in NOT_READS, name
        assert name in TOOL_DEPENDENCY, name
    assert not names & {"create_task", "consult_agent", "ask_operator", "search_my_sessions"}
    # No outbound channel by default: it reads untrusted mail beside every
    # private reader.
    assert not packs.auditor_tool_names(DEFAULT) & {"fetch_url", "search_web"}


def test_the_built_agent_carries_the_tools_and_the_section_under_any_charter():
    agent = auditor.build_auditor(FunctionModel(lambda m, i: None), charter="OPERATOR-SAVED TEXT")
    prompt = "\n".join(agent._system_prompts)
    # An operator-saved charter replaces the built-in text and still gets the
    # generated read-tools section.
    assert "OPERATOR-SAVED TEXT" in prompt and "YOUR READ TOOLS" in prompt
    toolset_tools = set()
    for ts in agent.toolsets:
        toolset_tools |= set(getattr(ts, "tools", {}) or {})
    assert packs.auditor_tool_names(DEFAULT) <= toolset_tools
    # Every grant revoked: no tools, and the prompt says so.
    bare = auditor.build_auditor(FunctionModel(lambda m, i: None), packs=())
    assert "You hold none" in "\n".join(bare._system_prompts)


def test_the_charter_and_input_tell_it_to_check_and_when_to_challenge():
    from central_command.runtime.auditor_profile import CHARTER

    low = " ".join(CHARTER.lower().split())
    assert "verify it with your read tools against the source itself" in low
    assert "a check that contradicts the claim is a challenge" in low
    assert "never concur on an unchecked fact the dismissal depends on" in low
    assert "you hold read tools only" in low


def _checking_model(seen: dict):
    """Reads the ticket the claim names, then concurs only if it was found."""

    def respond(messages, info: AgentInfo) -> ModelResponse:
        seen["tools"] = sorted(t.name for t in info.function_tools)
        returns = [
            str(p.content)
            for m in messages
            for p in getattr(m, "parts", [])
            if getattr(p, "part_kind", "") == "tool-return"
        ]
        if not returns:
            return ModelResponse(
                parts=[ToolCallPart(tool_name="jira_get_issue", args={"key": "TASKS-9"})]
            )
        seen["returned"] = returns[-1]
        found = "TASKS-9" in returns[-1] and "not found" not in returns[-1]
        verdict = {
            "concur": found,
            "rationale": "I read TASKS-9 myself." if found else "TASKS-9 does not exist.",
        }
        return ModelResponse(
            parts=[ToolCallPart(tool_name=info.output_tools[0].name, args=verdict)]
        )

    return FunctionModel(respond)


@pytest.fixture
async def parked(monkeypatch):
    monkeypatch.setattr(settings, "test_model", True)
    fake_world(monkeypatch)
    monkeypatch.setattr(settings, "auditor_enabled", True)
    monkeypatch.setattr(settings, "auditor_mode", "active")

    async def wipe():
        conn = await repo._conn()
        try:
            await conn.execute("delete from work_item where message_id like '<cc-audread-%'")
        finally:
            await conn.close()

    await wipe()
    enrolled = await ledger.enroll_email(MAIL)
    item_id = enrolled["item_id"]
    conn = await repo._conn()
    try:
        await conn.execute("update work_item set state = 'DISMISS_PENDING' where id = $1", item_id)
    finally:
        await conn.close()
    yield item_id
    await wipe()


async def _state(item_id: str) -> tuple[str, dict]:
    conn = await repo._conn()
    try:
        r = await conn.fetchrow("select state, payload from work_item where id = $1", item_id)
    finally:
        await conn.close()
    payload = r["payload"]
    return r["state"], json.loads(payload) if isinstance(payload, str) else payload


def _fake_jira(monkeypatch, answer):
    async def jira_get_issue(ctx: RunContext, key: str) -> str:
        """Read one Jira issue by key."""
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(tools_mod, "jira_get_issue", jira_get_issue)


@needs_pg
async def test_a_claim_the_source_confirms_is_concurred_and_the_check_is_recorded(
    parked, monkeypatch
):
    _fake_jira(monkeypatch, "TASKS-9 | Decide the repair option | status: To Do")
    seen: dict = {}
    since = await repo.latest_event_id()
    record = await auditor.audit_dismissal(
        parked, "We've received your message", MAIL, CLAIM, model=_checking_model(seen)
    )
    assert record["verdict"] == "concur" and record["auto_confirmed"] is True
    assert record["checks"] == [{"tool": "jira_get_issue", "args": {"key": "TASKS-9"}}]
    assert "Decide the repair option" in seen["returned"]
    # It was offered reads and no propose tool.
    assert "mail_search" in seen["tools"] and "confluence_get_page" in seen["tools"]
    assert not [t for t in seen["tools"] if t.startswith("propose_") or t == "create_task"]
    state, payload = await _state(parked)
    assert state == "PROCESSED" and payload["audit"]["checks"] == record["checks"]
    verdict = next(
        e
        for e in await repo.list_events(since_id=since, ref_id=parked)
        if e["kind"] == "audit.verdict"
    )
    assert verdict["payload"]["checks"] == record["checks"]


@needs_pg
async def test_a_claim_the_source_contradicts_is_challenged(parked, monkeypatch):
    _fake_jira(monkeypatch, "issue not found")
    record = await auditor.audit_dismissal(
        parked, "We've received your message", MAIL, CLAIM, model=_checking_model({})
    )
    assert record["verdict"] == "challenge" and record["auto_confirmed"] is False
    assert record["checks"][0]["tool"] == "jira_get_issue"
    state, _ = await _state(parked)
    assert state == "DISMISS_PENDING"  # the operator decides


@needs_pg
async def test_a_down_source_fails_the_audit_to_the_human_gate_and_never_parks(parked, monkeypatch):
    _fake_jira(monkeypatch, DependencyDown(("jira",), "jira_get_issue", RuntimeError("jira down")))
    since = await repo.latest_event_id()
    record = await auditor.audit_dismissal(
        parked, "We've received your message", MAIL, CLAIM, model=_checking_model({})
    )
    assert record is None
    state, payload = await _state(parked)
    assert state == "DISMISS_PENDING" and "audit" not in payload
    kinds = [e["kind"] for e in await repo.list_events(since_id=since, ref_id=parked)]
    assert "audit.error" in kinds and "audit.verdict" not in kinds


@needs_pg
async def test_the_grant_route_refuses_the_auditor_anything_but_a_read():
    from fastapi import HTTPException

    from central_command.api import routes

    for pack in ("jira-propose", "task-create", "consult", "session-recall", "sandbox"):
        with pytest.raises(HTTPException) as refused:
            await routes.grant_pack("auditor", routes.GrantIn(pack=pack))
        assert refused.value.status_code == 422 and "auditor" in str(refused.value.detail)
    active = {r["pack"] for r in await repo.list_grants("auditor") if r["revoked_at"] is None}
    assert not active & {"jira-propose", "task-create", "consult", "session-recall", "sandbox"}
