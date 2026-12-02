"""Minimal async persistence for the spine (asyncpg).

Connections come from ONE pool per event loop. Every caller keeps the shape it
always had — `conn = await _conn()` … `await conn.close()` — and `close()`
returns the connection to the pool instead of hanging up. Measured 2026-09-13:
a fresh connection cost ~38 ms on the anchor node, a small ARM board (backend fork + scram; the raw TCP
connect is 0.3 ms) against 0.2 ms for a query on an open one, and with ~19
connects per test that handshake was ~80% of the suite's 16.5 minutes.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import uuid
from datetime import UTC, datetime

import asyncpg

from central_command.config import settings
from central_command.contract.dependencies import LLM

# ponytail: max_size=20 is a guess above anything measured; raise it if
# `acquire` ever shows up waiting. min_size=0 so a pool costs nothing until
# it is used — pytest makes a fresh loop (hence a fresh pool) per test.
_POOL_MAX = 20
_POOL_CLOSE_TIMEOUT_S = 5.0

_pool: asyncpg.Pool | None = None
_pool_loop: asyncio.AbstractEventLoop | None = None
_pool_url: str | None = None
_pool_lock: asyncio.Lock | None = None


class _PooledConnection:
    """A pooled connection whose `close()` is a release.

    asyncpg's own proxy forwards `close()` to the real connection, which would
    hang up the socket and hand the pool a dead member — so the one method
    callers use to finish is the one we intercept. Everything else forwards.
    """

    __slots__ = ("_pool", "_proxy")

    def __init__(self, pool: asyncpg.Pool, proxy) -> None:
        self._pool = pool
        self._proxy = proxy

    def __getattr__(self, name):
        return getattr(self._proxy, name)

    async def close(self) -> None:
        proxy, self._proxy = self._proxy, None
        if proxy is not None:
            await self._pool.release(proxy)


async def _get_pool() -> asyncpg.Pool:
    """The pool for the RUNNING loop, keyed the way `neo4j_reader._get_driver`
    keys its driver: a pool holds futures bound to the loop that created it,
    so a module-global one raises from every loop but the first. Production
    has one loop and never sees it; pytest gives each test its own.

    The loop check and the lock swap happen with no `await` between them, so
    two coroutines racing onto a fresh loop share one lock and build one pool.
    """
    global _pool, _pool_loop, _pool_url, _pool_lock
    loop = asyncio.get_running_loop()
    if _pool_loop is not loop:
        old_pool, old_loop = _pool, _pool_loop
        _pool, _pool_loop, _pool_url, _pool_lock = None, loop, None, asyncio.Lock()
        # Nobody closed the previous loop's pool (a test that skipped the
        # conftest teardown, say). Its sockets can be torn down without that
        # loop; its futures cannot, so only terminate while the loop lives.
        if old_pool is not None and old_loop is not None and not old_loop.is_closed():
            old_pool.terminate()
    async with _pool_lock:
        if _pool is None or _pool_url != settings.database_url:
            if _pool is not None:
                _pool.terminate()
            _pool = await asyncpg.create_pool(settings.database_url, min_size=0, max_size=_POOL_MAX)
            _pool_url = settings.database_url
        return _pool


async def _conn() -> asyncpg.Connection:
    pool = await _get_pool()
    return _PooledConnection(pool, await pool.acquire())  # type: ignore[return-value]


async def close_pool() -> None:
    """Return every connection and forget the pool (app shutdown; test teardown).

    Waits for members still checked out, then gives up and terminates: a
    holder that never releases (a leaked task, an advisory-lock lease whose
    owner died) must not turn shutdown into a hang.
    """
    global _pool, _pool_loop, _pool_url, _pool_lock
    pool, _pool, _pool_loop, _pool_url, _pool_lock = _pool, None, None, None, None
    if pool is None:
        return
    try:
        await asyncio.wait_for(pool.close(), _POOL_CLOSE_TIMEOUT_S)
    except TimeoutError:
        pass  # asyncpg terminates the pool itself when close() is cancelled


async def upsert_agent(agent_id: str, name: str, model: str, charter: str) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into agent (id, name, model, charter) values ($1, $2, $3, $4)
            on conflict (id) do nothing
            """,
            agent_id,
            name,
            model,
            charter,
        )
    finally:
        await conn.close()


def _current_charter_sql(agent_id_sql: str) -> str:
    """The agent's CURRENT charter version as a SQL expression, 0 for the built-in
    code charter. In the row's own statement, so a stamp and its row are one write."""
    return (
        "coalesce((select g.version from guidance_version g "
        f"where g.agent_id = {agent_id_sql} and g.status = 'CURRENT'), 0)"
    )


async def save_paused_session(session_id: str, agent_id: str, run_state: dict) -> None:
    """MERGE, not replace — see `update_session_run_state`."""
    conn = await _conn()
    try:
        await conn.execute(
            f"""
            insert into session (id, agent_id, status, run_state, charter_version)
            values ($1, $2, 'AWAITING_HUMAN', $3::jsonb, {_current_charter_sql("$2")})
            on conflict (id) do update
              set status = 'AWAITING_HUMAN',
                  run_state = coalesce(session.run_state, '{{}}'::jsonb) || $3::jsonb,
                  updated_at = now()
            """,
            session_id,
            agent_id,
            json.dumps(run_state),
        )
    finally:
        await conn.close()


async def load_paused_session(session_id: str) -> dict | None:
    """Run state for a session that is actually paused. Completed sessions keep
    their run_state for the Workspace transcript (M15), but are not resumable —
    hence the status filter, which preserves this function's old semantics."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select run_state from session where id = $1 and status = 'AWAITING_HUMAN'",
            session_id,
        )
        if row is None or row["run_state"] is None:
            return None
        rs = row["run_state"]
        return json.loads(rs) if isinstance(rs, str) else rs
    finally:
        await conn.close()


async def get_session_run_state(session_id: str) -> dict | None:
    """Run state regardless of status — the Workspace transcript source."""
    conn = await _conn()
    try:
        row = await conn.fetchrow("select run_state from session where id = $1", session_id)
        if row is None or row["run_state"] is None:
            return None
        rs = row["run_state"]
        return json.loads(rs) if isinstance(rs, str) else rs
    finally:
        await conn.close()


async def session_status(session_id: str) -> str | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select status from session where id = $1", session_id)
        return row["status"] if row else None
    finally:
        await conn.close()


async def mark_session_done(session_id: str) -> None:
    """Complete a session. The run history is KEPT (M15) — it is the episodic
    record the Agent Workspace renders; only the resumability ends."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set status = 'DONE', updated_at = now() where id = $1",
            session_id,
        )
    finally:
        await conn.close()


async def mark_session_closed(session_id: str, reason: str) -> None:
    """Close a conversation and RECORD WHY ('operator' | 'concluded').

    Same status flip as `mark_session_done` — sessions are never destroyed —
    plus the one column that three consumers read: the lock rule in
    `why_not_sendable`, the cockpit's terminal divider, and the
    `conversation.ended` payload. Written through `converse.close_session`,
    which is the only caller."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set status = 'DONE', closed_reason = $2, "
            "updated_at = now() where id = $1",
            session_id,
            reason,
        )
    finally:
        await conn.close()


async def create_running_session(
    session_id: str,
    agent_id: str,
    parent_session_id: str | None = None,
    rerun_of: str | None = None,
) -> None:
    """A session row exists from the moment the run STARTS (live transcript):
    the Workspace can watch the transcript grow instead of only reading it
    after the pause. `save_paused_session`'s upsert flips it to AWAITING_HUMAN
    at deferral; `mark_session_done`/`mark_session_failed` close it out.
    `parent_session_id` (D7 phase 2) links a child run to the orchestrator
    session that assigned it — the cockpit's spawnedBy tree. `rerun_of` names
    the session this run re-runs (`gateway/rerun.py`)."""
    conn = await _conn()
    try:
        await conn.execute(
            f"""
            insert into session (id, agent_id, status, parent_session_id, rerun_of,
                                 charter_version)
            values ($1, $2, 'RUNNING', $3, $4, {_current_charter_sql("$2")})
            on conflict (id) do nothing
            """,
            session_id,
            agent_id,
            parent_session_id,
            rerun_of,
        )
    finally:
        await conn.close()


async def update_session_run_state(session_id: str, run_state: dict) -> bool:
    """Persist the transcript-so-far of a live run (status untouched).

    Returns the session's `stop_requested` flag, which is why the UPDATE has a
    `returning` at all: `_run_live` snapshots at every node boundary, so the
    operator's stop is read on a query the run was already paying for rather
    than on a second one per node. False when the row is gone (nothing to stop).

    MERGE (`||`), not replace, like the two park writers below. `run_state` is a
    shared jsonb bag: the writers here mention `messages` (sometimes plus
    `tool_call_id` / `orch`), while `pending_resume`, `pending_continue` and —
    from the context split — `archived` are written by OTHER paths. A
    whole-object write drops whatever the writer happened not to mention, which
    for `archived` would mean silently destroying the archived half of a
    transcript. The merge is at the KEY level, so a writer that means to replace
    `messages` still replaces it wholesale.

    Nothing relied on the old overwrite to CLEAR a key: the pending markers are
    consumed by a status flip (`claim_parked_resume` / `claim_parked_continue`),
    not by their own absence, and `test_the_driver_finishes_a_parked_approved_
    resume` asserts `pending_resume` outlives the retry as the record of the
    outage."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "update session set "
            "run_state = coalesce(run_state, '{}'::jsonb) || $2::jsonb, "
            "updated_at = now() where id = $1 returning stop_requested",
            session_id,
            json.dumps(run_state),
        )
        return bool(row and row["stop_requested"])
    finally:
        await conn.close()


# --- orchestration parks (D7 phase 2) -----------------------------------------


async def park_session_awaiting_agents(session_id: str, run_state: dict) -> None:
    """Park an orchestrator run that is waiting on child tasks and/or operator
    items — the same durable-pause shape as AWAITING_HUMAN (messages + pending
    deferred calls persisted; a fresh process can resume), distinct status so
    every surface tells the truth about WHAT the session waits for."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update session set status = 'AWAITING_AGENTS',
                   run_state = coalesce(run_state, '{}'::jsonb) || $2::jsonb,
                   updated_at = now()
             where id = $1
            """,
            session_id,
            json.dumps(run_state),
        )
    finally:
        await conn.close()


async def claim_parked_orchestration(session_id: str) -> dict | None:
    """Atomically claim a parked orchestration for resume: flips
    AWAITING_AGENTS → RUNNING and returns the run state, or None if the session
    is not parked (someone else already claimed it — two children resolving at
    once must produce ONE resume). The flip is the lock; it lives in SQL like
    every other claim in this codebase."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            update session set status = 'RUNNING', stop_requested = false,
                   updated_at = now()
             where id = $1 and status = 'AWAITING_AGENTS'
            returning run_state
            """,
            session_id,
        )
        if row is None or row["run_state"] is None:
            return None
        rs = row["run_state"]
        return json.loads(rs) if isinstance(rs, str) else rs
    finally:
        await conn.close()


async def drop_session_run_state_keys(session_id: str, keys: list[str]) -> None:
    """Remove keys from the run_state bag (status untouched). The merge writers
    above cannot delete a key — `|| {"k": null}` leaves a JSON null behind —
    so a park block that is over (`consult_wait` once the asker has carried
    on) is removed here rather than nulled."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set run_state = coalesce(run_state, '{}'::jsonb) - $2::text[], "
            "updated_at = now() where id = $1",
            session_id,
            list(keys),
        )
    finally:
        await conn.close()


async def sessions_awaiting_agents() -> list[str]:
    """Parked sessions waiting on other agents — the resume sweep's worklist.

    Two shapes share this status and this worklist, distinguished by run_state:
    orchestrations (`run_state->'orch'`) and consult waits
    (`run_state->'consult_wait'`). Both mean the same thing to every surface
    that reads a status, which is exactly why they share one."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select id from session where status = 'AWAITING_AGENTS' order by updated_at"
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


async def sessions_waiting_on(specialist_session_id: str) -> list[str]:
    """Askers parked on a consult with THIS specialist session — the wake-up
    hook's worklist.

    Keyed on the specialist's SESSION rather than its proposal because a
    rejection makes the specialist redraft under a new proposal id; the session
    is what stays put until it is genuinely finished."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id from session
             where status = 'AWAITING_AGENTS'
               and run_state -> 'consult_wait' ->> 'specialist_session_id' = $1
             order by updated_at
            """,
            specialist_session_id,
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


# --- retryable resume parks (outage equivalence, slice 2) ---------------------
#
# No DDL: `session.status` is unconstrained text and the pending deferred result
# rides inside the existing `run_state` jsonb, next to the messages the resume
# replays. A transient provider failure on a decision resume must cost latency,
# never the agent's final turn.


async def park_session_awaiting_resume(session_id: str, pending: dict) -> None:
    """Park a session whose RESUME leg failed transiently: status
    AWAITING_RESUME plus `run_state.pending_resume` describing the deferred
    result still owed to the run. The messages already in `run_state` are the
    same history the original resume would have replayed, so the merge (`||`)
    matters — a whole-object write would drop the transcript."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update session
               set status = 'AWAITING_RESUME',
                   run_state = coalesce(run_state, '{}'::jsonb)
                               || jsonb_build_object('pending_resume', $2::jsonb),
                   updated_at = now()
             where id = $1
            """,
            session_id,
            json.dumps(pending),
        )
    finally:
        await conn.close()


async def claim_parked_resume(session_id: str) -> dict | None:
    """Atomically claim a parked resume: AWAITING_RESUME → RUNNING, returning
    the run state, or None if it is not parked (someone else claimed it). The
    flip IS the lock — the same SQL idiom as `claim_parked_orchestration`, so
    two sweeps racing produce exactly one resume."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            update session set status = 'RUNNING', stop_requested = false,
                   updated_at = now()
             where id = $1 and status = 'AWAITING_RESUME'
            returning run_state
            """,
            session_id,
        )
        if row is None or row["run_state"] is None:
            return None
        # `pending_resume` is deliberately NOT cleared here: it is the record
        # that an outage happened, and `test_the_driver_finishes_a_parked_
        # approved_resume` asserts it survives a successful retry. The status
        # flip is what stops it being re-claimed.
        rs = row["run_state"]
        return json.loads(rs) if isinstance(rs, str) else rs
    finally:
        await conn.close()


# --- continuation parks (resumable request window) ----------------------------
#
# Same no-DDL shape as the retryable resume park above, different meaning: the
# run hit its `run_request_limit` LOOP BREAKER and is waiting on a human to
# grant another window. Deliberately NOT `AWAITING_RESUME`, which the sweep
# auto-retries — auto-driving a limit-parked run is the loop-forever behaviour
# the limit exists to stop. Nothing is owed to the run here; it simply stopped
# between turns, and the persisted history ends with the unsent ModelRequest
# that pydantic-ai will pop and re-send on re-entry.


async def park_session_awaiting_continue(session_id: str, marker: dict) -> None:
    """Park a session that exhausted its request window: status
    AWAITING_CONTINUE plus `run_state.pending_continue`. The merge (`||`)
    matters for the same reason as the resume park — a whole-object write would
    drop the transcript, which here IS the thing being continued."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update session
               set status = 'AWAITING_CONTINUE',
                   run_state = coalesce(run_state, '{}'::jsonb)
                               || jsonb_build_object('pending_continue', $2::jsonb),
                   updated_at = now()
             where id = $1
            """,
            session_id,
            json.dumps(marker),
        )
    finally:
        await conn.close()


async def claim_parked_continue(session_id: str) -> dict | None:
    """Atomically claim a window-parked session: AWAITING_CONTINUE → RUNNING,
    returning the run state, or None if it is not parked. The flip IS the lock,
    so a continue racing a decline produces exactly one outcome."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            update session set status = 'RUNNING', stop_requested = false,
                   updated_at = now()
             where id = $1 and status = 'AWAITING_CONTINUE'
            returning run_state
            """,
            session_id,
        )
        if row is None or row["run_state"] is None:
            return None
        # Kept, like `pending_resume` — the record of which windows were granted.
        # Before the `||` merge a later whole-object snapshot happened to erase
        # it; that was a side effect of the write shape, never a decision, and
        # the parallel resume park keeps its marker on purpose. Re-claiming is
        # blocked by the status flip, not by the marker's absence.
        rs = row["run_state"]
        return json.loads(rs) if isinstance(rs, str) else rs
    finally:
        await conn.close()


# --- operator stop (2026-08-02) -----------------------------------------------
#
# Same shape again — a marker in `run_state`, a status flip, a SQL claim — and
# deliberately its OWN status: no sweep looks for STOPPED, because a run the
# operator stopped must stay stopped until the operator resumes it. The one
# difference from a continuation park is that nobody is asked anything: the
# operator initiated this, so there is no operator_item to nag them with.


async def request_session_stop(session_id: str) -> bool:
    """Ask a RUNNING session to stop at its next node boundary.

    RUNNING-only, in SQL: every parked status is cancel-for-good territory, and
    setting the flag on one would arm a trap that fires on its next resume.
    Returns False when the session is missing or not running.

    Deliberately does NOT touch `updated_at`: that column is the run's
    liveness signal, refreshed by the run's own snapshots. An operator clicking stop is not evidence the run is alive —
    on 2026-08-17, 17 stop clicks on an already-dead session each reset the
    staleness clock, hiding the zombie from the very sweep that lands it."""
    conn = await _conn()
    try:
        r = await conn.execute(
            "update session set stop_requested = true where id = $1 and status = 'RUNNING'",
            session_id,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def park_session_stopped(session_id: str, marker: dict) -> None:
    """Park a run the operator stopped: status STOPPED, `run_state.pending_stop`
    describing how to re-enter, and the request flag CLEARED (it has been
    honoured — leaving it set would stop the resume at its first boundary). The
    merge (`||`) matters exactly as it does for the other two parks."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update session
               set status = 'STOPPED',
                   stop_requested = false,
                   run_state = coalesce(run_state, '{}'::jsonb)
                               || jsonb_build_object('pending_stop', $2::jsonb),
                   updated_at = now()
             where id = $1
            """,
            session_id,
            json.dumps(marker),
        )
    finally:
        await conn.close()


async def cancel_parked_resume(session_id: str, marker: dict, reason: str) -> bool:
    """The operator cancels a lane PARKED on a dependency outage (story 6):
    AWAITING_RESUME → STOPPED in one conditional UPDATE, so a racing sweep
    claim and this cancel produce exactly one outcome. The park is cleared by
    the flip (no worklist reads STOPPED); `pending_resume` stays as the record
    that the outage happened, and `pending_stop` says who stopped it. False:
    it was not parked (the sweep already re-drove it, or it never was)."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update session set status = 'STOPPED', stop_requested = false,
                   closed_reason = $3,
                   run_state = coalesce(run_state, '{}'::jsonb)
                               || jsonb_build_object('pending_stop', $2::jsonb),
                   updated_at = now()
             where id = $1 and status = 'AWAITING_RESUME'
            """,
            session_id,
            json.dumps(marker),
            reason,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def claim_stopped_session(session_id: str) -> dict | None:
    """Atomically claim a stopped session for resume: STOPPED → RUNNING,
    returning the run state, or None if it is not stopped (someone else won).
    The flip IS the lock — the same idiom as `claim_parked_continue`, so a
    resume racing a cancel produces exactly one outcome. `pending_stop` is kept
    for the same reason the other markers are: it is the record."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            update session set status = 'RUNNING', stop_requested = false,
                   updated_at = now()
             where id = $1 and status = 'STOPPED'
            returning run_state
            """,
            session_id,
        )
        if row is None or row["run_state"] is None:
            return None
        rs = row["run_state"]
        return json.loads(rs) if isinstance(rs, str) else rs
    finally:
        await conn.close()


# A decided proposal on its way to the world: it holds a session back from a re-run.
LANDING_PROPOSAL_STATUSES = ("APPROVED", "EXECUTING", "RETRY_PENDING")


async def _withdraw_operator_items(conn, session_id: str) -> list[str]:
    rows = await conn.fetch(
        "update operator_item set status = 'WITHDRAWN', answered_at = now() "
        "where session_id = $1 and status = 'OPEN' returning id",
        session_id,
    )
    return [r["id"] for r in rows]


async def withdraw_operator_items_for_session(session_id: str) -> list[str]:
    """Withdraw every OPEN ask hanging off this session — the work it blocks is
    being cancelled for good, so the question is moot. WITHDRAWN, never deleted
    and never ANSWERED: nobody answered it."""
    conn = await _conn()
    try:
        return await _withdraw_operator_items(conn, session_id)
    finally:
        await conn.close()


async def latest_proposal_for_session(session_id: str) -> dict | None:
    """The newest proposal a session drafted, or None.

    Newest rather than by-id because a REJECTION makes the drafter redraft: the
    original goes REJECTED and a fresh proposal appears under the same session.
    A consult wait that reported the id it started with would report a stale
    rejection while the accepted redraft sat in the record beside it.

    The jsonb columns are DECODED, like `load_proposal` does — asyncpg hands
    them back as strings otherwise. Its one caller reads
    `prop["provenance"]["result_text"]` to tell an asker what its specialist's
    approved change actually produced, and got `'str' object has no attribute
    'get'` every time (found 2026-08-23 building the chained wait): the resume
    raised, the asker's session landed FAILED, and the one outcome the wait
    exists to deliver — the executed result — was the only one that could
    never arrive."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select * from proposal where session_id = $1 order by created_at desc limit 1",
            session_id,
        )
        if row is None:
            return None
        d = dict(row)
        for k in (
            "actions",
            "evidence",
            "provenance",
            "confidence",
            "origin",
            "retry_state",
            "redraft",
        ):
            v = d.get(k)
            d[k] = json.loads(v) if isinstance(v, str) else v
        return d
    finally:
        await conn.close()


async def _withdraw_proposals(conn, session_id: str) -> list[str]:
    rows = await conn.fetch(
        """
        update proposal set status = 'WITHDRAWN', decided_at = now()
         where session_id = $1 and status in ('AWAITING_HUMAN', 'PROPOSED')
        returning id
        """,
        session_id,
    )
    return [r["id"] for r in rows]


async def withdraw_proposals_for_session(session_id: str) -> list[str]:
    """Withdraw this session's undecided proposals. AWAITING_HUMAN/PROPOSED
    only: an APPROVED / EXECUTING / RETRY_PENDING proposal is an approval the
    operator already gave, and an approval executes — its landing finds a
    terminal task and no-ops."""
    conn = await _conn()
    try:
        return await _withdraw_proposals(conn, session_id)
    finally:
        await conn.close()


async def sessions_awaiting_resume(due_only: bool = False) -> list[str]:
    """Parked resumes, oldest first — the resume sweep's second worklist.

    `due_only` applies the backoff in SQL (`pending_resume.not_before`, the one
    curve), the same predicate shape as `tasks_awaiting_retry`: the recurring
    sweep asks for due ones; the startup catch-up and a caller naming a session
    do not. A record with no `not_before` (written before the curve) is due."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id from session
             where status = 'AWAITING_RESUME'
               and (not $1
                    or coalesce(run_state -> 'pending_resume' ->> 'not_before', '') = ''
                    or (run_state -> 'pending_resume' ->> 'not_before')::timestamptz <= now())
             order by updated_at
            """,
            due_only,
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


async def sessions_with_orphaned_resume(armed_before: datetime) -> list[dict]:
    """Sessions whose resume died with its process — still AWAITING_HUMAN, but
    holding an armed `pending_resume` describing a turn the agent is OWED.
    Oldest first. Returns `{id, pending}`.

    Three predicates, each load-bearing:

    * **The armed marker** (`resume_park.arm`) is the whole discriminator
      between "the operator decided and we lost the follow-through" and "nothing
      has happened yet". A session AWAITING_HUMAN without one is simply waiting.

    * **`tool_call_id` must still match.** run_state is a key-level MERGE, so a
      run that resumed successfully and then re-parked (a redraft) leaves the
      OLD marker sitting beside a NEW `tool_call_id`. Re-driving that would hand
      a redraft's deferred call the previous decision's outcome. Matching ids
      means the session is still parked on the very call the marker describes —
      i.e. the resume genuinely never landed.

    * **Armed before `armed_before`.** A live resume does not flip any status
      while it runs (it reads through `load_paused_session` and writes only
      when it settles), so an in-flight resume is indistinguishable from a dead
      one by status. What kills a resume is its PROCESS dying, and `arm` stamps
      the row (`updated_at = now()`), so the caller passes the instant THIS
      process started: a marker armed before it was armed by a process that is
      gone; one armed after it is in flight here, however long the model's
      queue holds it. (Until DL-204 this was a 900 s clock, which re-drove
      resumes that were merely queued behind a burst of agent turns and made
      duplicate proposals, 2026-11-02.)

    Like `park_orphaned_sessions` (which lands RUNNING sessions at startup),
    these are re-driven, never failed: the operator answered a question or
    approved a proposal and the agent's turn is owed to them. Losing it would
    discard the operator's own decision.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id, run_state->'pending_resume' as pending from session
             where status = 'AWAITING_HUMAN'
               and run_state->'pending_resume' is not null
               and run_state->'pending_resume'->>'tool_call_id'
                   = run_state->>'tool_call_id'
               and updated_at < $1
             order by updated_at
            """,
            armed_before,
        )
        return [
            {
                "id": r["id"],
                "pending": json.loads(r["pending"])
                if isinstance(r["pending"], str)
                else r["pending"],
            }
            for r in rows
        ]
    finally:
        await conn.close()


# --- operator items (D7 phase 2): plan reviews + questions --------------------


async def create_operator_item(
    item_id: str,
    kind: str,
    session_id: str,
    agent_id: str,
    body: str,
    task_id: str | None = None,
    tool_call_id: str | None = None,
) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into operator_item
                (id, kind, session_id, agent_id, task_id, body, tool_call_id)
            values ($1, $2, $3, $4, $5, $6, $7)
            """,
            item_id,
            kind,
            session_id,
            agent_id,
            task_id,
            body,
            tool_call_id,
        )
    finally:
        await conn.close()


async def get_operator_item(item_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from operator_item where id = $1", item_id)
        return dict(row) if row else None
    finally:
        await conn.close()


async def answer_operator_item(item_id: str, answer: str, verdict: str | None = None) -> bool:
    """Record the operator's answer. Guarded: an already-answered item is never
    re-answered — the first answer is the one the parked run resumes with."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update operator_item
               set status = 'ANSWERED', answer = $2, verdict = $3, answered_at = now()
             where id = $1 and status = 'OPEN'
            """,
            item_id,
            answer,
            verdict,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def list_operator_items(status: str | None = "OPEN") -> list[dict]:
    conn = await _conn()
    try:
        if status is None:
            rows = await conn.fetch(
                "select * from operator_item order by created_at desc limit 200"
            )
        else:
            rows = await conn.fetch(
                "select * from operator_item where status = $1 order by created_at",
                status,
            )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def operator_item_statuses(item_ids: list[str]) -> dict[str, str]:
    """The CURRENT status (OPEN | ANSWERED | WITHDRAWN) of each item id, in one
    query. An id with no row is absent from the result — the caller decides
    what "not found" means; this read invents nothing."""
    ids = [i for i in dict.fromkeys(item_ids) if i]
    if not ids:
        return {}
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select id, status from operator_item where id = any($1::text[])", ids
        )
        return {r["id"]: r["status"] for r in rows}
    finally:
        await conn.close()


# --- conversational sessions (Phase 3) ---------------------------------------


async def create_conversation_session(
    session_id: str,
    agent_id: str,
    rerun_of: str | None = None,
    model_override: str | None = None,
    thinking_override: str | None = None,
) -> None:
    """A conversation session starts RUNNING in mode='conversation' — the mode
    is what makes text replies rest in AWAITING_OPERATOR instead of going DONE.
    A re-run's lane names the lane it re-runs and carries its model settings."""
    conn = await _conn()
    try:
        await conn.execute(
            f"""
            insert into session (id, agent_id, status, mode, rerun_of,
                                 model_override, thinking_override, charter_version)
            values ($1, $2, 'RUNNING', 'conversation', $3, $4, $5,
                    {_current_charter_sql("$2")})
            on conflict (id) do nothing
            """,
            session_id,
            agent_id,
            rerun_of,
            model_override,
            thinking_override,
        )
    finally:
        await conn.close()


async def restamp_unstarted_session(session_id: str) -> None:
    """A lane opened with no message loads its charter at its first turn, so the
    version it started under is the one current then. Only while it has no record."""
    conn = await _conn()
    try:
        await conn.execute(
            f"""
            update session set charter_version = {_current_charter_sql("session.agent_id")}
             where id = $1 and run_state is null
            """,
            session_id,
        )
    finally:
        await conn.close()


async def mark_session_running(session_id: str) -> None:
    """Flip a resting conversation session back to RUNNING for a fresh turn, so
    the Workspace shows it working while the transcript grows.

    Clears `stop_requested`, like every other flip to RUNNING: a stop asks the
    run that is live when it is pressed, and a flag a finished run never read
    must not stop the next one (see `clear_stop_request`)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set status = 'RUNNING', stop_requested = false, "
            "updated_at = now() where id = $1",
            session_id,
        )
    finally:
        await conn.close()


async def clear_stop_request(session_id: str) -> None:
    """Drop a stop request its run never acted on.

    A run parks STOPPED only at a boundary where a model request is about to be
    sent. A stop (the operator's, or the update hold's) that arrives while the
    run is on its LAST model call finds no such boundary: the run ends
    normally and the flag stays set, and the next run on the session would
    read it at its first step and stop at once, attributed to the operator
    (2026-11-20: an update hold flagged a conversation mid-reply, and the
    operator's next message after the update was parked unanswered). The run
    that saw the flag and finished clears it here."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set stop_requested = false where id = $1 and stop_requested",
            session_id,
        )
    finally:
        await conn.close()


async def clear_session_exec_failure(session_id: str) -> None:
    """A conversation lane answered a later turn with a plain text reply: its
    red exec-failed mark has served (operator's ruling, 2026-10-29). Mode
    `conversation` only — a task-run session keeps the mark for the hand-close
    lever — and a no-op when none is set, so an ordinary reply touches nothing.
    Called from `converse._land_turn`'s text-reply branch and nowhere else:
    never at `mark_session_running` (a turn that dies keeps the mark) and never
    in `mark_session_awaiting_operator` (the gateway's post-decision rest)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set exec_failure = null, updated_at = now() "
            "where id = $1 and mode = 'conversation' and exec_failure is not null",
            session_id,
        )
    finally:
        await conn.close()


async def mark_session_awaiting_operator(session_id: str, run_state: dict | None = None) -> None:
    """The conversation's resting state: the agent has replied and awaits the
    operator's next message. Optionally re-persist the transcript (the gateway
    passes the post-decision history; a plain text turn already persisted it)."""
    conn = await _conn()
    try:
        if run_state is not None:
            await conn.execute(
                "update session set status = 'AWAITING_OPERATOR', "
                "run_state = coalesce(run_state, '{}'::jsonb) || $2::jsonb, "
                "updated_at = now() where id = $1",
                session_id,
                json.dumps(run_state),
            )
        else:
            await conn.execute(
                "update session set status = 'AWAITING_OPERATOR', updated_at = now() where id = $1",
                session_id,
            )
    finally:
        await conn.close()


async def session_mode(session_id: str) -> str | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select mode from session where id = $1", session_id)
        return row["mode"] if row else None
    finally:
        await conn.close()


async def mark_session_exec_failed_open(
    session_id: str, reason: str, run_state: dict | None = None
) -> None:
    """A FINAL execution failure (no redraft): rest the session OPEN and
    flagged instead of landing it — operator's rule (2026-08-20). The task and
    work items land FAILED at the gateway; the session sits AWAITING_OPERATOR
    with `exec_failure` set until the operator closes it by hand (the one
    hand-closable run, `nerve_gateway._close_conversation_for_key`). Same rest
    shape as a conversation's post-decision return, so a restart treats it
    identically."""
    conn = await _conn()
    try:
        if run_state is not None:
            await conn.execute(
                "update session set status = 'AWAITING_OPERATOR', "
                "exec_failure = $2, "
                "run_state = coalesce(run_state, '{}'::jsonb) || $3::jsonb, "
                "updated_at = now() where id = $1",
                session_id,
                reason,
                json.dumps(run_state),
            )
        else:
            await conn.execute(
                "update session set status = 'AWAITING_OPERATOR', "
                "exec_failure = $2, updated_at = now() where id = $1",
                session_id,
                reason,
            )
    finally:
        await conn.close()


async def get_session_model_override(session_id: str) -> str | None:
    """The cockpit-set model for this session, or None for "agent default"."""
    conn = await _conn()
    try:
        row = await conn.fetchrow("select model_override from session where id = $1", session_id)
        return row["model_override"] if row else None
    finally:
        await conn.close()


async def get_session_thinking_override(session_id: str) -> str | None:
    """The cockpit-set thinking level for this session ('off'|'low'|'medium'|
    'xhigh'), or None for the deployment default."""
    conn = await _conn()
    try:
        row = await conn.fetchrow("select thinking_override from session where id = $1", session_id)
        return row["thinking_override"] if row else None
    finally:
        await conn.close()


async def set_session_thinking_override(session_id: str, level: str | None) -> bool:
    """Set (or clear, with None) this session's thinking override. False if
    there is no such session."""
    conn = await _conn()
    try:
        result = await conn.execute(
            "update session set thinking_override = $2, updated_at = now() where id = $1",
            session_id,
            level,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def get_session_operator_title(session_id: str) -> str | None:
    """The operator's name for this conversation, or None if never renamed."""
    conn = await _conn()
    try:
        row = await conn.fetchrow("select operator_title from session where id = $1", session_id)
        return row["operator_title"] if row else None
    finally:
        await conn.close()


async def set_session_operator_title(session_id: str, title: str | None) -> bool:
    """Set (or clear, with None) the operator's name for a session. Writes that
    one column only: `updated_at` is left alone, because a rename is not
    activity (the sidebar's waiting clocks read it), and the transcript is never
    touched. False if there is no such session."""
    conn = await _conn()
    try:
        result = await conn.execute(
            "update session set operator_title = $2 where id = $1",
            session_id,
            title,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def set_session_model_override(session_id: str, model: str | None) -> bool:
    """Set (or clear, with None) this session's model override. False if there
    is no such session — the caller says so rather than reporting a silent win."""
    conn = await _conn()
    try:
        result = await conn.execute(
            "update session set model_override = $2, updated_at = now() where id = $1",
            session_id,
            model,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def mark_session_failed(session_id: str) -> None:
    """A run that died before reaching an outcome. The partial transcript is
    KEPT — a failed run's history is exactly what the operator needs to see."""
    conn = await _conn()
    try:
        await conn.execute(
            "update session set status = 'FAILED', updated_at = now() where id = $1",
            session_id,
        )
    finally:
        await conn.close()


RESTART_REASON = "process restarted"


def restart_reason(task_id: str | None = None) -> str:
    """The one wording a restart-closed transcript carries. With a task, it
    names the re-run, so the cockpit can follow the task row to it."""
    if task_id:
        return f"{RESTART_REASON}; re-run queued as a new session of task {task_id}"
    return RESTART_REASON


def record_tail(run_state: dict | None) -> str:
    """Where a persisted record stops, read off the raw message dicts (the db
    tier may not import the runtime): `request` — an unsent ModelRequest, the
    stop-boundary shape a resume re-enters safely; `open` — a ModelResponse
    whose tool calls nothing answered (the hazard `runtime/run.py` documents:
    a tool may already have fired, and re-entering would re-run or orphan it);
    `closed` — a ModelResponse with no calls, a turn that had finished;
    `empty` — no record at all."""
    messages = (run_state or {}).get("messages") or []
    if not messages:
        return "empty"
    last = messages[-1]
    if last.get("kind") == "request":
        return "request"
    if any(p.get("part_kind") == "tool-call" for p in last.get("parts", [])):
        return "open"
    return "closed"


def _owes_pending_resume(run_state: dict | None) -> bool:
    """A killed RESUME, not a killed run: `pending_resume` is present AND the
    call it answers is still the unanswered tail of the record. The match is
    load-bearing (runtime-resilience): `pending_resume` is never cleared after
    a successful retry, so a later run of the same session still carries a
    stale one — re-driving that would hand the run an old outcome."""
    rs = run_state or {}
    pending = rs.get("pending_resume") or {}
    call_id = pending.get("tool_call_id")
    if not call_id:
        return False
    messages = rs.get("messages") or []
    if not messages or messages[-1].get("kind") != "response":
        return False
    return any(
        p.get("part_kind") == "tool-call" and p.get("tool_call_id") == call_id
        for p in messages[-1].get("parts", [])
    )


def _restart_task_retry_state(now: datetime) -> dict:
    """The park a restart leaves on a task whose run it killed: re-run FRESH,
    due now, whatever its age (the operator's ruling of 2026-10-27: they issued
    it and can cancel it). `kind: restart` re-enters through the plain run
    entry; `attempts: 0` because a restart is not a failure of the task."""
    return {
        "kind": "restart",
        "attempts": 0,
        "restart": True,
        "not_before": now.isoformat(),
        "parked_at": now.isoformat(),
        "dependencies": [LLM],
        "last_error": "the run died with its process",
    }


async def park_orphaned_sessions() -> list[dict]:
    """Land every RUNNING session a dead process left behind — STARTUP ONLY,
    age 0: runs are in-process, so nothing is running in a process that has
    not started one yet. A restart is not a failure, so NOTHING here lands
    FAILED (epic-outage-doctrine story 5, the operator's ruling of 2026-10-27);
    each session lands by what it owes:

    (a) a killed RESUME (`pending_resume` still owed, `_owes_pending_resume`)
        goes back to AWAITING_RESUME with its record intact and due now — the
        sweep re-drives the owed turn;
    (b) a killed TASK RUN: the IN_PROGRESS task goes back to ASSIGNED with a
        `restart` retry_state, due now, re-run FRESH as a new session; the dead
        transcript is closed STOPPED naming the task. Never a mid-turn resume:
        a kill during tool execution leaves calls nothing answered, and the
        tool may already have fired;
    (c) a CHAT LANE killed mid-turn: a record ending in a finished response is
        a turn that landed (the lane goes back to AWAITING_OPERATOR); one
        ending in an unsent request is exactly a parked turn's shape, so the
        lane parks AWAITING_RESUME with a `turn` record after `converse`, due
        now, and the sweep re-sends the operator's message (story 6). One
        ending in unanswered calls cannot be re-entered (the next send would
        carry them), so that lane closes DONE with the turn marked lost;
    (d) anything else (coach, steward, wiki, reflection, an orchestrator round)
        closes STOPPED with the restart reason; its own next occurrence absorbs
        the gap.

    Returns one `{session_id, agent_id, outcome, task_id, reason}` per session
    for the caller to announce (this tier emits nothing)."""
    now = datetime.now(UTC)
    out: list[dict] = []
    conn = await _conn()
    try:
        async with conn.transaction():
            rows = await conn.fetch(
                "select id, agent_id, mode, run_state from session "
                "where status = 'RUNNING' for update"
            )
            for r in rows:
                sid, agent_id = r["id"], r["agent_id"]
                rs = r["run_state"]
                rs = json.loads(rs) if isinstance(rs, str) else (rs or {})
                task = await conn.fetchrow(
                    "select id from task where session_id = $1 and status = 'IN_PROGRESS'",
                    sid,
                )
                task_id = task["id"] if task else None
                entry = {"session_id": sid, "agent_id": agent_id, "task_id": task_id}
                if _owes_pending_resume(rs):
                    pending = {**rs["pending_resume"], "not_before": now.isoformat()}
                    await conn.execute(
                        """
                        update session set status = 'AWAITING_RESUME',
                               run_state = run_state || jsonb_build_object(
                                   'pending_resume', $2::jsonb),
                               updated_at = now()
                         where id = $1
                        """,
                        sid,
                        json.dumps(pending),
                    )
                    out.append(
                        {**entry, "outcome": "resume", "reason": RESTART_REASON, "pending": pending}
                    )
                    continue
                if task_id:
                    state = _restart_task_retry_state(now)
                    await conn.execute(
                        """
                        update task set status = 'ASSIGNED',
                               retry_state = $2::jsonb, outcome = $3
                         where id = $1
                        """,
                        task_id,
                        json.dumps(state),
                        "queued for re-run (process restarted)",
                    )
                    reason = restart_reason(task_id)
                    await _stop_for_restart(
                        conn, sid, reason, after="task", task_id=task_id, resumable=False
                    )
                    out.append(
                        {**entry, "outcome": "task_rerun", "reason": reason, "retry_state": state}
                    )
                    continue
                if r["mode"] == "conversation":
                    tail = record_tail(rs)
                    if tail == "closed":
                        await conn.execute(
                            "update session set status = 'AWAITING_OPERATOR', "
                            "updated_at = now() where id = $1",
                            sid,
                        )
                        out.append({**entry, "outcome": "turn_landed", "reason": RESTART_REASON})
                    elif tail == "request":
                        # The parked-turn shape (`resume_park.park_turn`), due
                        # now: a restart is not an outage, nothing to wait out.
                        pending = {
                            "kind": "turn",
                            "after": "converse",
                            "attempts": 0,
                            "dependencies": [LLM],
                            "window": 1,
                            "last_error": RESTART_REASON,
                            "parked_at": now.isoformat(),
                            "not_before": now.isoformat(),
                        }
                        await conn.execute(
                            """
                            update session set status = 'AWAITING_RESUME',
                                   run_state = coalesce(run_state, '{}'::jsonb)
                                       || jsonb_build_object('pending_resume', $2::jsonb),
                                   updated_at = now()
                             where id = $1
                            """,
                            sid,
                            json.dumps(pending),
                        )
                        out.append(
                            {
                                **entry,
                                "outcome": "resume",
                                "reason": RESTART_REASON,
                                "pending": pending,
                            }
                        )
                    else:
                        reason = "the last turn was lost to a restart; say it again"
                        await conn.execute(
                            "update session set status = 'DONE', "
                            "closed_reason = $2, updated_at = now() where id = $1",
                            sid,
                            reason,
                        )
                        out.append({**entry, "outcome": "turn_lost", "reason": reason})
                    continue
                await _stop_for_restart(conn, sid, RESTART_REASON, after=None, resumable=False)
                out.append({**entry, "outcome": "stopped", "reason": RESTART_REASON})
        return out
    finally:
        await conn.close()


async def _stop_for_restart(
    conn,
    session_id: str,
    reason: str,
    *,
    after: str | None,
    task_id: str | None = None,
    resumable: bool,
) -> None:
    """Close a dead run's transcript STOPPED — kept whole, never FAILED — with a
    `pending_stop` marker saying a restart did it. `resumable` is false unless
    the record ends at a safe re-entry point; the resume driver refuses a
    non-resumable restart stop (`orchestration.resume_stopped_session`), so the
    operator's Resume lever can never re-enter a dead tool batch or race the
    task's fresh re-run."""
    marker = {
        "reason": "restart",
        "restart_reason": reason,
        "after": after,
        "task_id": task_id,
        "resumable": resumable,
        "stopped_at": datetime.now(UTC).isoformat(),
    }
    await conn.execute(
        """
        update session set status = 'STOPPED', stop_requested = false,
               closed_reason = $3,
               run_state = coalesce(run_state, '{}'::jsonb)
                           || jsonb_build_object('pending_stop', $2::jsonb),
               updated_at = now()
         where id = $1
        """,
        session_id,
        json.dumps(marker),
        reason,
    )


def _rerun_chain(first: str, *, origin: bool = False) -> str:
    """The recursive CTE `chain` that walks a re-run chain FORWARD (old session ->
    `rerun_by` -> ...): `first` is the select that seeds it, one `id` column (or
    `asked, asked` with `origin=True`, so each seed keeps the session it started
    from and `chain` carries `origin, id`). The ONE copy of the walk the readers
    share: a re-run session keeps its task and its item through the chain because
    the row names only the newest run. `claim_owed_rerun`'s tail walk keeps its own
    SQL: it also needs the previous id and a depth cap."""
    cols, step = ("origin, id", "c.origin, n.rerun_by") if origin else ("id", "n.rerun_by")
    return (
        f"with recursive chain({cols}) as ({first} union "
        f"select {step} from session n join chain c on n.id = c.id "
        "where n.rerun_by is not null)"
    )


async def list_sessions(
    limit: int = 50,
    status: str | None = None,
    mode: str | None = None,
    agent_id: str | None = None,
    before: datetime | None = None,
    before_id: str | None = None,
    exclude_terminal_oneshot: bool = False,
) -> list[dict]:
    """Recent sessions, newest first, with the Activity browser's facets.

    The filters are all optional so a call passing none of them is unchanged.
    `exclude_terminal_oneshot` is opt-in, for the cockpit sidebar only: at
    3408 oneshot dispatch runs vs 50 closed conversations, the unfiltered
    `limit 1000` pushed conversations out of the window before the client-side
    history toggle ever saw them. RUNNING oneshots still show (the
    paused-task-run-in-panel behavior) — only terminal ones are dropped, a run
    a restart closed STOPPED and unresumable among them, so
    the Activity/Runs browser and the spawnedBy child lookup, which need every
    row, must never pass it. Paging is KEYSET on `(created_at, id)`, not offset: sessions
    are created while the operator pages, and an offset would silently skip or
    repeat a row every time one lands. Ties on `created_at` are real here —
    the D7 orchestrator assigns a fan-out in one transaction — so the id is
    part of the cursor, never decoration.

    `token_estimate` is a stored generated column since 2026-08-12 — the
    in-query detoast it replaced grew to ~1.5s at 668 sessions (22-26s under
    the cockpit's concurrent reconnect burst) and took the sidebar down.
    """
    where = ["true"]
    args: list = []

    def _arg(value) -> str:
        args.append(value)
        return f"${len(args)}"

    if status:
        where.append(f"s.status = {_arg(status)}")
    if mode:
        where.append(f"s.mode = {_arg(mode)}")
    if agent_id:
        where.append(f"s.agent_id = {_arg(agent_id)}")
    if before is not None:
        # Strict keyset: everything ordered after the cursor row itself.
        where.append(f"(s.created_at, s.id) < ({_arg(before)}, {_arg(before_id or '')})")
    if exclude_terminal_oneshot:
        # A re-run pair stays: both rows show the link, and the cockpit keeps them
        # under its closed-sessions toggle.
        # A run a restart closed STOPPED with no way back in is over too (the
        # same test as `orchestration._finished_for_waiters`): its work was
        # re-run fresh, Resume refuses it, and listed it reads as paused work
        # with no lever. A run the operator stopped stays: that one resumes.
        # The CASE keeps `run_state` unread for every row that is not STOPPED;
        # the coalesces keep a missing marker from turning the test NULL, which
        # would drop the row.
        where.append(
            "not (s.mode = 'oneshot' and s.rerun_of is null and s.rerun_by is null "
            "and (s.status in ('DONE','FAILED','CANCELLED') or "
            "case when s.status = 'STOPPED' then "
            "coalesce(s.run_state->'pending_stop'->>'reason', '') = 'restart' "
            "and not coalesce((s.run_state->'pending_stop'->>'resumable')::boolean, false) "
            "else false end))"
        )
    limit_ph = _arg(limit)
    where_sql = " and ".join(where)

    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select s.id, s.agent_id, s.status, s.mode, s.created_at, s.updated_at,
                   s.parent_session_id, s.closed_reason, s.model_override,
                   s.thinking_override, s.exec_failure, s.rerun_of, s.rerun_by,
                   s.charter_version, s.operator_title,
                   {_current_charter_sql("s.agent_id")} as charter_current,
                   (select par.agent_id from session par
                     where par.id = s.parent_session_id) as parent_agent_id,
                   (select p.intent from proposal p where p.session_id = s.id
                     order by p.created_at desc limit 1) as latest_intent,
                   (select count(*) from proposal p where p.session_id = s.id)
                     as proposal_count,
                   -- What the run is FOR, so the cockpit sidebar can name a lane
                   -- instead of printing its uuid. A task links its run here.
                   -- A re-run session's task has moved on to the newest run, so
                   -- its title is found along the chain, and only for such a row.
                   coalesce(
                     (select t.title from task t where t.session_id = s.id
                       order by t.created_at desc limit 1),
                     case when s.rerun_by is not null then
                       ({_rerun_chain("select s.rerun_by")}
                        select t.title from task t
                         where t.session_id in (select id from chain) limit 1)
                     end) as task_title,
                   -- The predicted ceiling arrived (2026-08-12): the detoast
                   -- that used to live here hit ~1.5s at 668 sessions, and the
                   -- cockpit's reconnect burst ran several concurrently — 22-26s
                   -- EACH on the anchor node, presenting as socket deaths. The estimate
                   -- is a STORED GENERATED column now (schema.sql): computed by
                   -- the row write, which already carries the full jsonb; this
                   -- read is a plain column.
                   coalesce(s.token_estimate, 0) as token_estimate,
                   -- The other half of "what is this run FOR". 423 of the 601
                   -- sessions on the anchor node are ledger drains with no task, so
                   -- without this the Activity browser prints a uuid for 70%
                   -- of its rows. `work_item.session_id` is the existing link.
                   -- A re-run session's item moves on at the new run's terminal
                   -- mark, so its subject is found along the chain, as the title is.
                   coalesce(
                     (select w.subject from work_item w where w.session_id = s.id
                       order by w.enrolled_at limit 1),
                     case when s.rerun_by is not null then
                       ({_rerun_chain("select s.rerun_by")}
                        select w.subject from work_item w
                         where w.session_id in (select id from chain)
                         order by w.enrolled_at limit 1)
                     end) as work_subject
            from session s
            where {where_sql}
            order by s.created_at desc, s.id desc
            limit {limit_ph}
            """,
            *args,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def oldest_unprocessed_at() -> datetime | None:
    """When the longest-waiting queued item was enrolled, or None if the queue
    is empty. `list_work_items` orders newest-first, which is the wrong end for
    a backlog-age tile — the question is how long the OLDEST has waited."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            "select min(enrolled_at) from work_item where state = 'UNPROCESSED'"
        )
    finally:
        await conn.close()


async def session_agent_ids() -> list[str]:
    """Distinct agents that have ever held a session — the Activity facet's
    vocabulary. Served with the list so the dropdown needs no second fetch
    (and can never disagree with the rows beside it)."""
    conn = await _conn()
    try:
        rows = await conn.fetch("select distinct agent_id from session order by agent_id")
        return [r["agent_id"] for r in rows]
    finally:
        await conn.close()


async def save_proposal(
    proposal_id: str,
    session_id: str,
    agent_id: str,
    intent: str,
    actions: list,
    evidence: list,
    expected_effect: str,
    idempotency_key: str,
    status: str = "AWAITING_HUMAN",
    confidence: dict | None = None,
    origin: dict | None = None,
    redraft: dict | None = None,
) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into proposal
              (id, session_id, agent_id, intent, actions, evidence, expected_effect,
               status, idempotency_key, confidence, origin, redraft)
            values ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7, $8, $9, $10::jsonb,
                    $11::jsonb, $12::jsonb)
            on conflict (id) do update set status = excluded.status
            """,
            proposal_id,
            session_id,
            agent_id,
            intent,
            json.dumps(actions),
            json.dumps(evidence),
            expected_effect,
            status,
            idempotency_key,
            json.dumps(confidence) if confidence is not None else None,
            json.dumps(origin) if origin is not None else None,
            json.dumps(redraft) if redraft is not None else None,
        )
    finally:
        await conn.close()


async def consult_caller_session(session_id: str) -> str | None:
    """The asking session of a consult specialist's session, from the `origin`
    on its proposal (stamped by `runtime/consult.py`), or None."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            "select origin->>'caller_session_id' from proposal "
            "where session_id = $1 and origin->>'caller_session_id' is not null "
            "limit 1",
            session_id,
        )
    finally:
        await conn.close()


async def live_consult_draft(caller_session_id: str, agent_id: str) -> dict | None:
    """The surviving side effect of a consult that already DRAFTED for this
    caller session: the specialist's still-undecided proposal, or None.

    Keyed on `origin->>'caller_session_id'` (stamped by `runtime/consult.py`'s
    drafted branch) plus the specialist's id. A RUNNING caller session can only
    coexist with such a row through the crash window between the specialist's
    proposal committing and the asker's own consult-wait park committing — see
    the replay guard in `runtime/consult.py` (TASKS-61/62, 2026-08-31)."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            select id, session_id, intent, expected_effect from proposal
            where status = 'AWAITING_HUMAN' and agent_id = $2
              and origin->>'caller_session_id' = $1
            order by created_at desc limit 1
            """,
            caller_session_id,
            agent_id,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def set_proposal_status(proposal_id: str, status: str) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            "update proposal set status = $2, decided_at = now() where id = $1",
            proposal_id,
            status,
        )
    finally:
        await conn.close()


# Was this execution a SIMULATION? This reads HISTORY: the retired dry-run
# executor mode (gone since epic-run-modes) prefixed every result it logged with
# "[dry-run]", and `proposal.executed`'s payload carries that text verbatim
# (2026-08-26: the operator approved six proposals believing they had
# executed). Nothing writes the prefix any more; the log keeps it, and a
# decision's record is never rewritten.
_SIMULATED_SQL = """
    exists (select 1 from audit_event e
             where e.ref_id = p.id and e.kind = 'proposal.executed'
               and e.payload ->> 'result_text' like '[dry-run]%') as simulated
"""


async def load_proposal(proposal_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            select p.id, p.session_id, p.agent_id, p.intent, p.actions,
                   p.evidence, p.expected_effect, p.status, p.provenance,
                   p.created_at, p.decided_at, p.confidence, p.origin,
                   p.retry_state, p.override_eval, p.redraft, {_SIMULATED_SQL}
            from proposal p where p.id = $1
            """,
            proposal_id,
        )
        if row is None:
            return None
        d = dict(row)
        for k in (
            "actions",
            "evidence",
            "provenance",
            "confidence",
            "origin",
            "retry_state",
            "override_eval",
            "redraft",
        ):
            v = d.get(k)
            d[k] = json.loads(v) if isinstance(v, str) else v
        return d
    finally:
        await conn.close()


async def proposal_gate_facts(proposal_ids: list[str]) -> dict[str, dict]:
    """Per proposal, the three facts the cockpit's "which gate decided" signal
    reads, in one query for a whole page: the newest `proposal.decided` event's
    actor, the provenance approver, and `override_eval`. Read-only."""
    if not proposal_ids:
        return {}
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select p.id, p.status, p.override_eval, p.retry_state,
                   p.provenance ->> 'approver' as provenance_approver,
                   (select e.actor from audit_event e
                     where e.ref_id = p.id and e.kind = 'proposal.decided'
                     order by e.id desc limit 1) as decided_actor
              from proposal p where p.id = any($1::text[])
            """,
            proposal_ids,
        )
        out = {}
        for r in rows:
            d = dict(r)
            v = d["override_eval"]
            d["override_eval"] = json.loads(v) if isinstance(v, str) else v
            rs = d.get("retry_state")
            d["retry_state"] = json.loads(rs) if isinstance(rs, str) else rs
            out[d["id"]] = d
        return out
    finally:
        await conn.close()


# A chain longer than this is a cycle or corruption, not a redraft history.
_CHAIN_WALK_CAP = 50


async def proposal_chain(proposal_ids: list[str]) -> dict[str, dict]:
    """Per proposal, its redraft link and the chain behind it, for a whole page
    in ONE query (epic-world-changed-redraft story 5). Read-only.

    Each id maps to `{redraft, chain, chain_exhausted}`:

    - `redraft` — the row's `{of, root, cause, world_moved_count}` column, None
      for a first draft;
    - `chain` — the ancestors from `redraft.of` back to the root, OLDEST first,
      each `{id, status, verdict, approver, decided_at, failure, chain_exhausted}`
      where `verdict`/`approver` come from the newest `proposal.decided` event
      (approver falling back to the provenance's) and `failure` from the newest
      `proposal.failed` event (`{capability, error, world_moved}`, else None);
    - `chain_exhausted` — this row's OWN newest `proposal.failed` carries the
      flag (the row has no marker; the event does).

    The walk follows `redraft.of` links in SQL, so a mid-chain row that was
    deleted ends the chain there rather than failing the page."""
    if not proposal_ids:
        return {}
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            with recursive walk as (
                select p.id as leaf, p.id as id, p.redraft ->> 'of' as nxt, 0 as depth
                  from proposal p where p.id = any($1::text[])
                union all
                select w.leaf, a.id, a.redraft ->> 'of', w.depth + 1
                  from walk w
                  join proposal a on a.id = w.nxt
                 where w.depth < $2
            )
            select w.leaf, w.depth, p.id, p.status, p.decided_at, p.redraft,
                   p.provenance ->> 'approver' as provenance_approver,
                   (select e.payload from audit_event e
                     where e.ref_id = p.id and e.kind = 'proposal.decided'
                     order by e.id desc limit 1) as decided_payload,
                   (select e.actor from audit_event e
                     where e.ref_id = p.id and e.kind = 'proposal.decided'
                     order by e.id desc limit 1) as decided_actor,
                   (select e.payload from audit_event e
                     where e.ref_id = p.id and e.kind = 'proposal.failed'
                     order by e.id desc limit 1) as failed_payload
              from walk w join proposal p on p.id = w.id
            """,
            proposal_ids,
            _CHAIN_WALK_CAP,
        )
    finally:
        await conn.close()

    def _j(v):
        return json.loads(v) if isinstance(v, str) else v

    by_leaf: dict[str, list[dict]] = {}
    for r in rows:
        by_leaf.setdefault(r["leaf"], []).append(dict(r))

    out: dict[str, dict] = {}
    for pid in proposal_ids:
        walked = sorted(by_leaf.get(pid, []), key=lambda r: r["depth"])
        if not walked:
            continue
        own = walked[0]
        links = []
        for r in walked[1:]:
            decided = _j(r["decided_payload"]) or {}
            failed = _j(r["failed_payload"])
            links.append(
                {
                    "id": r["id"],
                    "status": r["status"],
                    "verdict": decided.get("verdict"),
                    "approver": r["decided_actor"] or r["provenance_approver"],
                    "decided_at": r["decided_at"],
                    "failure": (
                        {
                            "capability": failed.get("failed_capability"),
                            "error": failed.get("error"),
                            "world_moved": failed.get("world_moved"),
                        }
                        if failed
                        else None
                    ),
                    "chain_exhausted": bool((failed or {}).get("chain_exhausted")),
                }
            )
        links.reverse()  # the walk ran leaf-ward to root; the wire is oldest first
        own_failed = _j(own["failed_payload"]) or {}
        out[pid] = {
            "redraft": _j(own["redraft"]),
            "chain": links,
            "chain_exhausted": bool(own_failed.get("chain_exhausted")),
        }
    return out


async def set_proposal_executed(proposal_id: str, provenance: dict) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            update proposal
              set status = 'EXECUTED', provenance = $2::jsonb, decided_at = now()
            where id = $1
            """,
            proposal_id,
            json.dumps(provenance),
        )
    finally:
        await conn.close()


# --- retryable executions (outage equivalence, slice 3) -----------------------
#
# An approved proposal whose execution hit a TRANSIENT dependency failure is
# never terminal FAILED: it rests RETRY_PENDING carrying the replay cursor, and
# a retry resumes from the first INCOMPLETE action.


async def park_proposal_retry(proposal_id: str, retry_state: dict) -> None:
    """Park an approved-but-unexecuted proposal for replay. `decided_at` is NOT
    touched — the decision happened when the operator made it, and a park is not
    a new decision."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update proposal
               set status = 'RETRY_PENDING', retry_state = $2::jsonb
             where id = $1
            """,
            proposal_id,
            json.dumps(retry_state),
        )
    finally:
        await conn.close()


async def claim_proposal_for_execution(proposal_id: str) -> str | None:
    """Atomically claim an operator decision: AWAITING_HUMAN/PROPOSED →
    EXECUTING, returning the status it held, or None if it is no longer
    awaiting one. The flip IS the lock (2026-09-17): an add's full probe
    keeps the Executor busy 20–40 s, and the old read-then-check guard let
    every click in that window execute again — 11 duplicate proxy rows and
    three parallel resumes of one session in a single evening."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            """
            update proposal set status = 'EXECUTING'
             where id = $1 and status in ('AWAITING_HUMAN', 'PROPOSED')
            returning (select status from proposal where id = $1)
            """,
            proposal_id,
        )
    finally:
        await conn.close()


async def claim_proposal_retry(proposal_id: str) -> dict | None:
    """Atomically claim a parked execution: RETRY_PENDING → EXECUTING, returning
    the whole row, or None if it is not parked (someone else claimed it). The
    flip IS the lock — the same SQL idiom as `claim_parked_resume`, so two
    sweeps racing replay the actions exactly once."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            update proposal set status = 'EXECUTING'
             where id = $1 and status = 'RETRY_PENDING'
            returning id, session_id, agent_id, intent, actions, evidence,
                      expected_effect, status, provenance, created_at,
                      decided_at, confidence, origin, retry_state, override_eval
            """,
            proposal_id,
        )
        if row is None:
            return None
        d = dict(row)
        for k in (
            "actions",
            "evidence",
            "provenance",
            "confidence",
            "origin",
            "retry_state",
            "override_eval",
        ):
            v = d.get(k)
            d[k] = json.loads(v) if isinstance(v, str) else v
        return d
    finally:
        await conn.close()


# --- the execution cursor (DL-218) ---------------------------------------------
#
# While a proposal is EXECUTING, `retry_state` carries where its execution is,
# written by the Executor around every action: `in_flight_index` /
# `in_flight_capability` BEFORE the action starts, then its result at
# `completed_results[index]`, `next_action_index = index + 1` and the in-flight
# keys cleared AFTER it returns. Invariant: `next_action_index ==
# len(completed_results)`, so the action at `next_action_index` is the only one
# that can be in flight. Every write is one transaction under the row lock that
# changes only these keys (the park's own keys stay), and only while the row is
# EXECUTING: a row someone else moved is never written.


class ExecutionCursorMismatch(RuntimeError):
    """A cursor write that does not follow the stored cursor (starting an action
    other than the next one, or completing one that is not the last started) —
    a bug or a corrupt record, never a state to write over."""


async def _write_execution_cursor(proposal_id: str, change) -> bool:
    conn = await _conn()
    try:
        async with conn.transaction():
            row = await conn.fetchrow(
                "select retry_state from proposal "
                "where id = $1 and status = 'EXECUTING' for update",
                proposal_id,
            )
            if row is None:
                return False
            prior = row["retry_state"]
            prior = json.loads(prior) if isinstance(prior, str) else prior
            state = change(dict(prior or {}))
            await conn.execute(
                "update proposal set retry_state = $2::jsonb "
                "where id = $1 and status = 'EXECUTING'",
                proposal_id,
                json.dumps(state),
            )
            return True
    finally:
        await conn.close()


async def record_action_started(proposal_id: str, index: int, capability: str) -> bool:
    """Mark action `index` (absolute, in the proposal) in flight, BEFORE it runs.
    False when the row is not EXECUTING (nothing written). Writing the same
    start twice is a no-op; starting any action but the next one raises
    `ExecutionCursorMismatch` (a completed action is never started again)."""

    def change(state: dict) -> dict:
        completed = list(state.get("completed_results") or [])
        if index != len(completed):
            raise ExecutionCursorMismatch(
                f"proposal {proposal_id}: action {index + 1} cannot start, the "
                f"stored cursor has {len(completed)} action(s) complete"
            )
        state.update(
            {
                "completed_results": completed,
                "next_action_index": index,
                "in_flight_index": index,
                "in_flight_capability": capability,
            }
        )
        return state

    return await _write_execution_cursor(proposal_id, change)


async def record_action_completed(proposal_id: str, index: int, result: str) -> bool:
    """Record action `index`'s result, AFTER it returned: set at
    `completed_results[index]` (by index, so a repeated write never appends
    twice), `next_action_index = index + 1`, the in-flight keys cleared. False
    when the row is not EXECUTING (nothing written)."""

    def change(state: dict) -> dict:
        completed = list(state.get("completed_results") or [])
        if index == len(completed):
            completed.append(result)
        elif index == len(completed) - 1:
            completed[index] = result
        else:
            raise ExecutionCursorMismatch(
                f"proposal {proposal_id}: action {index + 1} cannot complete, the "
                f"stored cursor has {len(completed)} action(s) complete"
            )
        state.update({"completed_results": completed, "next_action_index": index + 1})
        state.pop("in_flight_index", None)
        state.pop("in_flight_capability", None)
        return state

    return await _write_execution_cursor(proposal_id, change)


async def hand_back_execution(proposal_id: str, status: str) -> bool:
    """Give an EXECUTING claim back to the status it was claimed from, guarded:
    only a row still EXECUTING moves. `decided_at` is touched as
    `set_proposal_status` touches it, except for a RETRY_PENDING handback, whose
    decision happened when the operator approved. The caller has established
    that no action of this claim can have landed (`gateway.
    _land_stopped_execution`)."""
    conn = await _conn()
    try:
        moved = await conn.fetchval(
            """
            update proposal
               set status = $2,
                   decided_at = case when $2 = 'RETRY_PENDING' then decided_at
                                     else now() end
             where id = $1 and status = 'EXECUTING'
            returning id
            """,
            proposal_id,
            status,
        )
        return moved is not None
    finally:
        await conn.close()


async def _interrupted_state(
    conn, proposal_id: str, actions: list, prior: dict | None, *, now: str, last_error: str
) -> dict:
    """THE record of an execution stopped mid-run with no Executor verdict — one
    shape for the startup landing and the in-process handback. MERGED into the
    stored cursor (its completed prefix kept); a row with no retry_state at all
    (stopped before the first cursor write) is seeded at action 0. The action
    at the cursor is the one that may or may not have landed: recorded as
    `in_flight_index` / `in_flight_capability` and, for the record (the cursor
    keys move again if the operator retries), as `interrupted_action`."""
    from central_command.contract.dependencies import dependencies_for_capability

    state = (
        dict(prior)
        if prior
        else {
            "next_action_index": 0,
            "completed_results": [],
            "attempts": 0,
        }
    )
    # A first execution's cursor carries no park bookkeeping: no attempt spent.
    state.setdefault("attempts", 0)
    if not state.get("approver"):
        approver = await conn.fetchval(
            "select actor from audit_event where kind = 'proposal.decided' "
            "and ref_id = $1 and payload->>'verdict' = 'approved' "
            "order by id desc limit 1",
            proposal_id,
        )
        if approver:
            state["approver"] = approver
    index = int(state.get("next_action_index") or 0)
    capability = actions[index].get("capability") if 0 <= index < len(actions) else None
    state.update(
        {
            "interrupted": True,
            "parked_at": now,
            "dependencies": list(dependencies_for_capability(capability)),
            "last_error": last_error[:500],
            "in_flight_index": index,
            "in_flight_capability": capability,
            "interrupted_action": {"index": index, "capability": capability},
        }
    )
    if capability:
        state["failed_capability"] = capability
    return state


async def park_interrupted_execution(proposal_id: str, last_error: str) -> dict | None:
    """Park ONE EXECUTING proposal RETRY_PENDING `interrupted`, in this process:
    the handback arms' landing when the execution stopped without a verdict
    after an action may have run (`gateway._land_stopped_execution`). The same
    record `park_interrupted_executions` writes at startup; guarded, so a row no
    longer EXECUTING is left alone (None). Returns `{id, session_id, agent_id,
    retry_state}`."""
    now = datetime.now(UTC).isoformat()
    conn = await _conn()
    try:
        async with conn.transaction():
            r = await conn.fetchrow(
                "select id, session_id, agent_id, actions, retry_state "
                "from proposal where id = $1 and status = 'EXECUTING' for update",
                proposal_id,
            )
            if r is None:
                return None
            actions = r["actions"]
            actions = json.loads(actions) if isinstance(actions, str) else (actions or [])
            prior = r["retry_state"]
            prior = json.loads(prior) if isinstance(prior, str) else prior
            state = await _interrupted_state(
                conn, r["id"], actions, prior, now=now, last_error=last_error
            )
            await conn.execute(
                "update proposal set status = 'RETRY_PENDING', "
                "retry_state = $2::jsonb where id = $1",
                r["id"],
                json.dumps(state),
            )
            return {
                "id": r["id"],
                "session_id": r["session_id"],
                "agent_id": r["agent_id"],
                "retry_state": state,
            }
    finally:
        await conn.close()


async def withdraw_proposal_if_open(proposal_id: str) -> str | None:
    """The operator dismisses a proposal that has NOT been executed: AWAITING_HUMAN
    (no action needed) or RETRY_PENDING (a waiting approved execution) →
    WITHDRAWN, returning the status it held, or None if it is neither any more.

    The transition IS the lock, in SQL, the way `claim_proposal_for_execution`
    and `claim_proposal_retry` are: a dismiss racing a retry's claim (RETRY_PENDING
    → EXECUTING) cannot both withdraw and execute — whoever flips the row first
    wins, and the other sees no row to flip. `retry_state` is left on the row for
    the record. `decided_at` is not touched for a RETRY_PENDING dismiss: the
    decision happened when the operator approved, and only the execution is
    being withdrawn."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            """
            with prior as (
                select id, status from proposal
                 where id = $1 and status in ('AWAITING_HUMAN', 'RETRY_PENDING')
                 for update
            )
            update proposal p
               set status = 'WITHDRAWN',
                   decided_at = case when prior.status = 'AWAITING_HUMAN'
                                     then now() else p.decided_at end
              from prior where p.id = prior.id
            returning prior.status
            """,
            proposal_id,
        )
    finally:
        await conn.close()


async def list_waiting_proposals() -> list[dict]:
    """Approved proposals WAITING on an outage (RETRY_PENDING), oldest first —
    the Decisions Inbox's waiting section. Not in `list_proposals("AWAITING_HUMAN")`
    and not in the decided history, so without this a parked approval is
    listed nowhere (epic-outage-doctrine story 8)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select id, session_id, agent_id, intent, status, created_at,
                      decided_at, origin
               from proposal where status = 'RETRY_PENDING'
               order by coalesce(decided_at, created_at), created_at"""
        )
        out = []
        for r in rows:
            d = dict(r)
            o = d.get("origin")
            d["origin"] = json.loads(o) if isinstance(o, str) else o
            out.append(d)
        return out
    finally:
        await conn.close()


async def list_proposals(status: str | None = None, *, due_only: bool = False) -> list[dict]:
    """Proposals, newest first, optionally of one `status`. `due_only` keeps
    only rows whose `retry_state.not_before` has passed (or that have none) —
    the recurring retry sweep's backoff filter for RETRY_PENDING, in SQL like
    the task and session worklists."""
    conn = await _conn()
    try:
        if status:
            rows = await conn.fetch(
                """select id, session_id, agent_id, intent, status, created_at,
                          decided_at, origin
                   from proposal where status = $1
                    and (not $2
                         or coalesce(retry_state ->> 'not_before', '') = ''
                         or (retry_state ->> 'not_before')::timestamptz <= now())
                   order by created_at desc""",
                status,
                due_only,
            )
        else:
            rows = await conn.fetch(
                """select id, session_id, agent_id, intent, status, created_at,
                          decided_at, origin
                   from proposal order by created_at desc"""
            )
        out = []
        for r in rows:
            # `origin` rides the LIST, not just the detail: the Inbox renders
            # "drafted by X · asked by Y" on the row, and a field the gateway
            # never sends is invisible to the cockpit's hand-declared types.
            d = dict(r)
            o = d.get("origin")
            d["origin"] = json.loads(o) if isinstance(o, str) else o
            out.append(d)
        return out
    finally:
        await conn.close()


_DECIDED_STATUSES = (
    "EXECUTED",
    "REJECTED",
    "FAILED",
    "WITHDRAWN",
    "APPROVED",
    "EXECUTING",
)


async def list_decided_proposals(limit: int, offset: int) -> tuple[list[dict], bool]:
    """Decisions Inbox history: everything no longer awaiting the operator,
    newest-decided-first. Paginated (fetch limit+1, slice) rather than a
    separate count query — `has_more` is all the cockpit needs to render a
    "load more" affordance."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""select p.id, p.session_id, p.agent_id, p.intent, p.status,
                       p.created_at, p.decided_at, p.origin, {_SIMULATED_SQL}
                  from proposal p where p.status = any($1::text[])
                 order by coalesce(p.decided_at, p.created_at) desc
                 limit $2 offset $3""",
            list(_DECIDED_STATUSES),
            limit + 1,
            offset,
        )
        out = []
        for r in rows:
            d = dict(r)
            o = d.get("origin")
            d["origin"] = json.loads(o) if isinstance(o, str) else o
            out.append(d)
        has_more = len(out) > limit
        return out[:limit], has_more
    finally:
        await conn.close()


async def list_open_proposals_with_capabilities(
    agent_id: str,
    capabilities: list[str],
) -> list[dict]:
    """One agent's proposals still awaiting a decision (AWAITING_HUMAN or
    PROPOSED — the same pair `withdraw_proposals_for_session` treats as open)
    that carry at least one action of a named capability (the `@version`
    suffix ignored), newest first. Scoped and filtered in SQL, for the
    cockpit's per-agent "what has this agent learned" view."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select p.id, p.session_id, p.agent_id, p.intent, p.status,
                      p.created_at, p.actions
                 from proposal p
                where p.agent_id = $1
                  and p.status in ('AWAITING_HUMAN', 'PROPOSED')
                  and exists (
                      select 1 from jsonb_array_elements(p.actions) a
                       where split_part(a ->> 'capability', '@', 1) = any($2::text[]))
                order by p.created_at desc""",
            agent_id,
            list(capabilities),
        )
        out = []
        for r in rows:
            d = dict(r)
            a = d.get("actions")
            d["actions"] = json.loads(a) if isinstance(a, str) else a
            out.append(d)
        return out
    finally:
        await conn.close()


async def list_proposals_for(agent_id: str) -> list[dict]:
    """One agent's proposals, newest first — scoped in SQL rather than fetched
    whole and filtered in Python. The unscoped `list_proposals()` used to cap
    at 100 rows system-wide, which silently hid an agent's older history from
    the callers that filter by agent (a coaching corpus that reports "no
    history" when it means "none in the window" is worse than a slow query)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select id, session_id, agent_id, intent, status, created_at,
                      decided_at, confidence
               from proposal where agent_id = $1 order by created_at desc""",
            agent_id,
        )
        out = []
        for r in rows:
            d = dict(r)
            c = d.get("confidence")
            d["confidence"] = json.loads(c) if isinstance(c, str) else c
            out.append(d)
        return out
    finally:
        await conn.close()


async def get_session(session_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select id, agent_id, status, mode, parent_session_id, closed_reason, "
            "model_override, thinking_override, stop_requested, exec_failure, "
            "rerun_of, rerun_by, charter_version, operator_title, "
            f"{_current_charter_sql('session.agent_id')} as charter_current, "
            "created_at, updated_at "
            "from session where id = $1",
            session_id,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


# --- Event log (M8) ----------------------------------------------------------
# Append-only. Nothing here updates or deletes; `id` is both the total order and
# the SSE resume cursor.


async def append_event(
    kind: str, ref_id: str | None, payload: dict, actor: str | None = None
) -> dict:
    """Append one event and return it (with its assigned id and timestamp)."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into audit_event (kind, ref_id, actor, payload)
            values ($1, $2, $3, $4::jsonb)
            returning id, kind, ref_id, actor, created_at
            """,
            kind,
            ref_id,
            actor,
            json.dumps(payload),
        )
        d = dict(row)
        d["payload"] = payload
        return d
    finally:
        await conn.close()


async def list_events(
    since_id: int = 0,
    kind: str | None = None,
    ref_id: str | None = None,
    limit: int = 200,
    actor: str | None = None,
    before_id: int | None = None,
    newest_first: bool = False,
) -> list[dict]:
    """Events after `since_id`, oldest-first — the replay/cursor query.

    The audit-trail browser reads the other way: `newest_first=True` with a
    `before_id` cursor pages backwards through history (the log is append-only,
    so an id is a stable page boundary forever).
    """
    clauses = ["id > $1"]
    args: list = [since_id]
    if kind:
        # `kind=work` matches the whole `work.*` namespace.
        args.append(kind)
        clauses.append(f"(kind = ${len(args)} or kind like ${len(args)} || '.%')")
    if ref_id:
        args.append(ref_id)
        clauses.append(f"ref_id = ${len(args)}")
    if actor:
        args.append(actor)
        clauses.append(f"actor = ${len(args)}")
    if before_id is not None:
        args.append(before_id)
        clauses.append(f"id < ${len(args)}")
    args.append(limit)

    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select id, kind, ref_id, actor, payload, created_at
            from audit_event
            where {" and ".join(clauses)}
            order by id {"desc" if newest_first else ""}
            limit ${len(args)}
            """,
            *args,
        )
        out = []
        for r in rows:
            d = dict(r)
            p = d.get("payload")
            d["payload"] = json.loads(p) if isinstance(p, str) else p
            out.append(d)
        return out
    finally:
        await conn.close()


async def count_events_since(kind: str, actor: str, since) -> int:
    """How many `kind` events `actor` wrote at or after `since` — counted in
    SQL, deliberately.

    The attention budget (runtime/attention.py) reads this every time an agent
    tries to open a lane. Doing it as a Python filter over a capped list read
    would make the budget silently wrong the day the cap is reached: an agent
    that had spent its whole budget would look like it had spent none, which
    fails in the direction of MORE unsolicited contact. Counting in the
    database has no cap to be wrong about.
    """
    conn = await _conn()
    try:
        return await conn.fetchval(
            """
            select count(*) from audit_event
             where kind = $1 and actor = $2 and created_at >= $3
            """,
            kind,
            actor,
            since,
        )
    finally:
        await conn.close()


async def list_events_of_kinds(kinds: list[str], since_id: int = 0) -> list[dict]:
    """All events whose kind is in the list, ascending — the agreement report's
    read (it pairs verdicts with later operator outcomes, so order matters)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id, kind, ref_id, actor, payload, created_at
            from audit_event
            where id > $1 and kind = any($2)
            order by id
            """,
            since_id,
            kinds,
        )
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = _payload(d.get("payload"))
            out.append(d)
        return out
    finally:
        await conn.close()


def _payload(raw) -> dict:
    """asyncpg may hand back jsonb as str or dict depending on codec setup.
    `list_events_of_kinds` already normalises this way — same rule here so two
    readers of the same column can never disagree about its type."""
    return json.loads(raw) if isinstance(raw, str) else (raw or {})


async def gaps_for_session(session_id: str | None) -> list[dict]:
    """Every gap declared during one session, oldest first."""
    if not session_id:
        return []
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select payload, created_at from audit_event
             where kind = 'gap.declared' and ref_id = $1
             order by id
            """,
            session_id,
        )
        return [{**_payload(r["payload"]), "at": r["created_at"].isoformat()} for r in rows]
    finally:
        await conn.close()


async def recent_gaps(limit: int = 100) -> list[dict]:
    """The operator's gap queue — newest first."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select ref_id, payload, created_at from audit_event
             where kind = 'gap.declared'
             order by id desc
             limit $1
            """,
            limit,
        )
        return [
            {**_payload(r["payload"]), "session_id": r["ref_id"], "at": r["created_at"].isoformat()}
            for r in rows
        ]
    finally:
        await conn.close()


async def work_item_subjects(ids: list[str]) -> dict[str, str]:
    conn = await _conn()
    try:
        rows = await conn.fetch("select id, subject from work_item where id = any($1)", ids)
        return {r["id"]: r["subject"] for r in rows}
    finally:
        await conn.close()


async def task_titles(ids: list[str]) -> dict[str, str]:
    conn = await _conn()
    try:
        rows = await conn.fetch("select id, title from task where id = any($1)", ids)
        return {r["id"]: r["title"] for r in rows}
    finally:
        await conn.close()


async def session_statuses(ids: list[str]) -> dict[str, str]:
    """Batched `session_status` — one query for a whole `decisions.list` page
    rather than one per discussion lane."""
    conn = await _conn()
    try:
        rows = await conn.fetch("select id, status from session where id = any($1)", ids)
        return {r["id"]: r["status"] for r in rows}
    finally:
        await conn.close()


async def event_kinds() -> list[dict]:
    """Every event kind the log has ever recorded, with counts — the audit
    trail's filter vocabulary comes from the log itself, never a hardcoded list."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select kind, count(*) as count, max(id) as latest_id
            from audit_event
            group by kind
            order by kind
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def get_event(event_id: int) -> dict | None:
    conn = await _conn()
    try:
        r = await conn.fetchrow(
            "select id, kind, ref_id, actor, payload, created_at from audit_event where id = $1",
            event_id,
        )
        if r is None:
            return None
        d = dict(r)
        p = d.get("payload")
        d["payload"] = json.loads(p) if isinstance(p, str) else p
        return d
    finally:
        await conn.close()


async def latest_event_id() -> int:
    conn = await _conn()
    try:
        return await conn.fetchval("select coalesce(max(id), 0) from audit_event")
    finally:
        await conn.close()


# --- Work Ledger (M6) --------------------------------------------------------
# Invariants: enrollment is idempotent on message_id; the claim is atomic (one
# dispatcher wins a row, never two); a row goes terminal only on a committed
# outcome, so a crash mid-flight leaves it reclaimable rather than lost.


async def enroll_work_item(
    item_id: str,
    message_id: str,
    payload: dict,
    *,
    thread_id: str | None = None,
    feed: str = "backlog",
    source: str = "fixture",
    subject: str | None = None,
    received_at=None,
    kind: str = "email",
) -> bool:
    """Idempotently enroll one work item. Returns True if this call created the row.

    `kind` is WHAT the item is (email | document); `source` stays the TRANSPORT
    it arrived on. The dispatcher routes on the former.
    """
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into work_item
              (id, message_id, thread_id, feed, source, subject, payload,
               received_at, kind)
            values ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9)
            on conflict (message_id) do nothing
            returning id
            """,
            item_id,
            message_id,
            thread_id,
            feed,
            source,
            subject,
            json.dumps(payload),
            received_at,
            kind,
        )
        return row is not None
    finally:
        await conn.close()


# Proposal statuses that still OWE the world a change — undecided, or decided
# but not yet executed (RETRY_PENDING is an approved execution parked by an
# outage). The relatedness lock holds until none remain: "the next related item
# starts after the actions are ACCOMPLISHED, not after the verdict" (The operator,
# 2026-08-19). Interpolated into the claim queries and the semantic gate's
# comparison set so the three can never drift.
_UNEXECUTED_PROPOSALS = "('AWAITING_HUMAN', 'APPROVED', 'EXECUTING', 'RETRY_PENDING')"

# What "busy" means for the relatedness lock (epic relatedness-hold,
# 2026-11-02, the operator's rule: "if something is in any state other than
# 100% completed, anything that is related is skipped"). An item `s` is busy
# while ANY of these holds — read from the tables, never from the event log:
#   - it is in flight or awaiting a verdict on its own fate (CLAIMED,
#     FOLD_PENDING, DISMISS_PENDING);
#   - it is PROCESSED or FOLDED and the session that processed it is not DONE
#     (RUNNING, AWAITING_HUMAN, AWAITING_OPERATOR, FAILED): a question parked
#     for the operator, a rejected draft being redrafted, a run that died —
#     none of these has a proposal to key on, and all of them resume;
#   - a proposal of that session is still undecided or not yet executed;
#   - it is FAILED and the operator has not acknowledged the failure: the
#     operator may requeue it, and a relative run meanwhile is the duplicate
#     session this lock exists to prevent. `failure_ack` is the exit — the
#     operator's "seen, not worth retrying" — so a dead-end failure cannot
#     hold its family forever.
# A session row that does not exist holds nothing. The fragment is shared by
# the claim predicate and the semantic gate's comparison set.
_BUSY_ITEM = f"""(s.state in ('CLAIMED', 'FOLD_PENDING', 'DISMISS_PENDING')
                             or (s.state in ('PROCESSED', 'FOLDED') and (
                                     exists (select 1 from session ss
                                             where ss.id = s.session_id
                                               and ss.status <> 'DONE')
                                  or exists (select 1 from proposal p
                                             where p.session_id = s.session_id
                                               and p.status in {_UNEXECUTED_PROPOSALS})))
                             or (s.state = 'FAILED'
                                 and not coalesce((s.payload ->> 'failure_ack')::boolean, false)))"""


# The sender key relates two items only when NEITHER is mail the operator SENT
# (DL-240): every sent mail's sender is the operator, so the key would
# serialise all of it and, on a corporate domain, lock it against every
# colleague's mail. Thread, subject and entity keys still relate a sent mail.
# `a` and `b` are the two rows' aliases.
def _same_sender(a: str, b: str) -> str:
    return (
        f"({a}.sender_key is not null and {a}.sender_key = {b}.sender_key"
        f" and coalesce({a}.payload->>'direction', '') <> 'sent'"
        f" and coalesce({b}.payload->>'direction', '') <> 'sent')"
    )


# The relatedness lock's shared predicate: `w` is claimable only if no other
# item sharing a key with it — thread, normalized subject, sender family (not
# for sent mail), or one extracted ENTITY (`entity_keys`, the fourth key) — is
# busy as `_BUSY_ITEM` defines it.
_RELATED_BUSY = f"""
                  and not exists (
                      select 1 from work_item s
                      where s.id <> w.id
                        and ((s.thread_id is not null and s.thread_id = w.thread_id)
                             or (s.subject_key is not null and s.subject_key = w.subject_key)
                             or {_same_sender("s", "w")}
                             or (s.entity_keys is not null and w.entity_keys is not null
                                 and s.entity_keys && w.entity_keys))
                        and {_BUSY_ITEM}
                  )"""


async def claim_next_work_item(session_id: str | None = None) -> dict | None:
    """Atomically claim the next eligible item, or return None if there is none.

    Pick order (D16, revised 2026-07-20 per the operator): live-feed-first, then
    NEWEST-first — recency correlates with relevance, and stale backlog must
    never starve fresh mail. Refs-only rows carry no received_at, and `nulls
    last` puts them behind EVERY dated row, however old — enrolled_at only
    orders rows WITHIN that date-less group, it is not a per-row fallback. So
    a Date-less hand-fed email waits out the entire dated backlog no matter
    how recently it was enrolled (observed live 2026-08-25: a dispatch/step
    claimed an old dated fixture over a just-fed date-less one). That is the
    accepted reading of newest-first — "no date" sorts as "oldest" — not a
    bug; feed with a Date header if pick order matters. `for update skip
    locked` makes concurrent dispatchers safe once concurrency rises above 1.

    Relatedness lock (D17/M9, widened 2026-08-19 and again 2026-11-02 per the
    operator): an item is skipped while ANY other item sharing its thread_id,
    its normalized subject (`subject_key`), its sender family (`sender_key`) or
    one extracted entity (`entity_keys`) is BUSY as `_BUSY_ITEM` defines it:
    in flight or awaiting a verdict on its own fate, PROCESSED/FOLDED under a
    session that is not DONE, owing an unexecuted proposal, or FAILED and not
    yet acknowledged. The lock holds through approval, any outage park, an
    operator question and a rejected draft's redraft, so the world change LANDS
    and the session CLOSES before a related item starts. Deliberately broad:
    a false "related" costs one deferred item at ~zero opportunity cost, a
    false "unrelated" costs a duplicate session. The lock releases by itself
    when the session lands DONE, the proposal executes, or the operator
    acknowledges the failure — no new state transitions.

    Outage equivalence (slice 4): a row transiently released while a dependency
    was down carries `not_before`, and is simply not eligible until then. The
    predicate lives HERE, in the same statement as the claim — a Python-side
    filter would race two dispatchers into claiming the same backed-off row.
    """
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            with picked as (
                select w.id
                from work_item w
                where w.state = 'UNPROCESSED'
                  and (w.not_before is null or w.not_before <= now())
                  {_RELATED_BUSY}
                order by (w.feed <> 'live'), w.received_at desc nulls last, w.enrolled_at
                for update skip locked
                limit 1
            )
            update work_item
               set state = 'CLAIMED',
                   session_id = coalesce($1, session_id),
                   attempts = attempts + 1,
                   claimed_at = now()
             where id in (select id from picked)
            returning id, message_id, thread_id, feed, source, subject, payload,
                      attempts, kind, transient_releases, embedding, entity_keys,
                      received_at
            """,
            session_id,
        )
        if row is None:
            return None
        d = dict(row)
        p = d.get("payload")
        d["payload"] = json.loads(p) if isinstance(p, str) else p
        if "embedding" in d and isinstance(d["embedding"], str):
            d["embedding"] = json.loads(d["embedding"])
        return d
    finally:
        await conn.close()


async def claim_specific_work_item(item_id: str, session_id: str | None = None) -> dict | None:
    """Claim one named item — the operator's "process this now" path.

    Deliberately still honours the relatedness lock: skipping the queue is the
    operator's call to make, but running two sessions on related items is a
    correctness bug regardless of who asked for it.

    It deliberately does NOT honour `not_before`, for the same reason it skips
    the valves: the backoff exists to stop the drain loop hot-looping into a
    dead dependency, and an operator naming one item is not a loop. If the
    dependency is still down the run fails transiently again and re-backs-off.
    """
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            with picked as (
                select w.id
                from work_item w
                where w.id = $1
                  and w.state = 'UNPROCESSED'
                  {_RELATED_BUSY}
                for update skip locked
            )
            update work_item
               set state = 'CLAIMED',
                   session_id = coalesce($2, session_id),
                   attempts = attempts + 1,
                   claimed_at = now()
             where id in (select id from picked)
            returning id, message_id, thread_id, feed, source, subject, payload,
                      attempts, kind, transient_releases, embedding, entity_keys,
                      received_at
            """,
            item_id,
            session_id,
        )
        if row is None:
            return None
        d = dict(row)
        p = d.get("payload")
        d["payload"] = json.loads(p) if isinstance(p, str) else p
        if "embedding" in d and isinstance(d["embedding"], str):
            d["embedding"] = json.loads(d["embedding"])
        return d
    finally:
        await conn.close()


async def work_item_related_busy(item_id: str) -> bool:
    """The claim queries' relatedness predicate, re-run for one already-CLAIMED
    item — the post-hydration re-check (2026-08-19). A refs-only backlog stub
    has no subject/sender keys when the claim's SQL lock evaluates it; they
    materialize at hydration, so the dispatcher asks again once they exist.
    Reuses `_RELATED_BUSY` verbatim — the two checks can never drift.

    Two stubs hydrating concurrently can each see the other and BOTH freeze:
    that degrades safe (both wait out a backoff, one wins the retry), never
    unsafe, so it is left simple.
    """
    conn = await _conn()
    try:
        row = await conn.fetchval(
            f"""
            select 1 from work_item w
            where w.id = $1
              {_RELATED_BUSY}
            """,
            item_id,
        )
        # The fragment is a NOT EXISTS filter: a row back means NOT busy.
        return row is None
    finally:
        await conn.close()


async def clear_work_item_embeddings() -> int:
    """Forget every ledger vector after the graph's embedding model or width
    changed: they are from the old model, and the duplicate guard embeds again on
    demand (`graph_reembed`, epic-embedder-integrity A13). Returns the rows cleared."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        done = await conn.execute(
            "update work_item set embedding = null where embedding is not null"
        )
    return int(done.split()[-1])


async def set_work_item_embedding(item_id: str, vector: list[float]) -> None:
    """Persist the item's semantic-freeze embedding (computed once, at claim)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update work_item set embedding = $2::jsonb where id = $1",
            item_id,
            json.dumps(vector),
        )
    finally:
        await conn.close()


async def set_work_item_entity_keys(item_id: str, keys: list[str]) -> None:
    """Persist the item's extracted entity keys (the lock's fourth key, computed
    once at claim, after hydration). An empty list is a real answer — "about
    nothing nameable" — distinct from NULL, which means not extracted yet."""
    conn = await _conn()
    try:
        await conn.execute(
            "update work_item set entity_keys = $2::text[] where id = $1",
            item_id,
            list(keys),
        )
    finally:
        await conn.close()


async def held_work_items(limit: int = 20) -> dict:
    """What the relatedness lock is holding right now, for the dispatch status:
    every busy item (`_BUSY_ITEM`) that has at least one claimable relative
    queued behind it, with how many it holds and why it is busy. A SQL-level
    skip is otherwise silent — the claim simply does not pick the row — so this
    is the one place a hold becomes visible. Bounded by the busy set, which the
    valves keep small; `held` is the count of distinct queued items held."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            with busy as (
                select s.id, s.subject, s.state, s.session_id, s.claimed_at,
                       s.thread_id, s.subject_key, s.sender_key, s.entity_keys, s.payload
                from work_item s
                where {_BUSY_ITEM}
            ),
            holds as (
                select b.id as holder, w.id as held
                from busy b
                join work_item w
                  on w.id <> b.id
                 and w.state = 'UNPROCESSED'
                 and (w.not_before is null or w.not_before <= now())
                 and ((b.thread_id is not null and b.thread_id = w.thread_id)
                      or (b.subject_key is not null and b.subject_key = w.subject_key)
                      or {_same_sender("b", "w")}
                      or (b.entity_keys is not null and w.entity_keys is not null
                          and b.entity_keys && w.entity_keys))
            )
            select b.id, b.subject, b.state, b.session_id, b.claimed_at,
                   (select status from session ss where ss.id = b.session_id) as session_status,
                   (select count(*) from proposal p where p.session_id = b.session_id
                      and p.status in {_UNEXECUTED_PROPOSALS}) as open_proposals,
                   count(h.held) as holds,
                   (select count(distinct held) from holds) as held_total
            from busy b join holds h on h.holder = b.id
            group by b.id, b.subject, b.state, b.session_id, b.claimed_at
            order by holds desc, b.claimed_at
            limit $1
            """,
            limit,
        )
        return {
            "held": int(rows[0]["held_total"]) if rows else 0,
            "holders": [
                {
                    "item_id": r["id"],
                    "subject": r["subject"],
                    "state": r["state"],
                    "session_id": r["session_id"],
                    "session_status": r["session_status"],
                    "open_proposals": int(r["open_proposals"] or 0),
                    "holds": int(r["holds"]),
                    "since": r["claimed_at"].isoformat() if r["claimed_at"] else None,
                }
                for r in rows
            ],
        }
    finally:
        await conn.close()


async def in_flight_embeddings(exclude_id: str) -> list[dict]:
    """Embeddings of every item the relatedness lock counts as busy — the
    semantic gate's comparison set. Small by construction: bounded by
    dispatch_concurrency plus the approval limit, never the queue."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select id, subject, embedding
            from work_item s
            where s.embedding is not null
              and s.id <> $1
              and {_BUSY_ITEM}
            """,
            exclude_id,
        )
        out = []
        for r in rows:
            d = dict(r)
            e = d.get("embedding")
            d["embedding"] = json.loads(e) if isinstance(e, str) else e
            out.append(d)
        return out
    finally:
        await conn.close()


async def finish_work_item(
    item_id: str,
    state: str,
    *,
    session_id: str | None = None,
    error: str | None = None,
) -> None:
    """Move a claimed item to a terminal state (PROCESSED | FOLDED | FAILED)."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update work_item
               set state = $2,
                   session_id = coalesce($3, session_id),
                   last_error = $4,
                   terminal_at = now()
             where id = $1
            """,
            item_id,
            state,
            session_id,
            error,
        )
    finally:
        await conn.close()


async def release_work_item(
    item_id: str,
    error: str | None = None,
    *,
    count_attempt: bool = True,
    not_before: datetime | None = None,
    dependencies: tuple[str, ...] | list[str] | None = None,
    freeze: bool = False,
) -> None:
    """Hand a claimed item back to the queue (crash/transient failure).

    `dependencies` is what a TRANSIENT release waited on (`work_item.
    dependencies`, jsonb); None leaves the column as it was, and a reader takes
    a row with none to mean `llm`. A release that names dependencies is the
    only one that is a FAILURE: it bumps `transient_failures` and opens the
    streak (`failing_since`) if none is open.

    `freeze=True` is the semantic freeze (R33): the item was held back, not
    failed. It clears the dependency record, the failure count and the streak,
    so a frozen item never reads as failing despite a healthy probe because an
    OLD transient record outlived the freeze. The backoff exponent
    (`transient_releases`) still grows.

    `count_attempt=False` is the outage-equivalence release: the CLAIM already
    incremented `attempts`, so a run that died because the PROVIDER was down
    gives that attempt back — otherwise three poll cycles during one outage
    would park the item FAILED for a reason that was never the item's fault.
    Such a release bumps `transient_releases` (the backoff exponent) instead,
    and `not_before` holds the row out of the queue until the backoff elapses.

    A semantic release keeps any existing `not_before` rather than clearing it:
    the row was claimable, so its `not_before` is already in the past.
    """
    conn = await _conn()
    try:
        await conn.execute(
            """
            update work_item
               set state = 'UNPROCESSED',
                   claimed_at = null,
                   last_error = $2,
                   attempts = case when $3 then attempts
                                   else greatest(attempts - 1, 0) end,
                   transient_releases = case when $3 then transient_releases
                                             else transient_releases + 1 end,
                   not_before = coalesce($4, not_before),
                   dependencies = case when $6 then null
                                       else coalesce($5::jsonb, dependencies) end,
                   transient_failures = case when $6 then 0
                                             when $5::jsonb is not null
                                               then transient_failures + 1
                                             else transient_failures end,
                   failing_since = case when $6 then null
                                        when $5::jsonb is not null
                                          then coalesce(failing_since, now())
                                        else failing_since end
             where id = $1 and state = 'CLAIMED'
            """,
            item_id,
            error,
            count_attempt,
            not_before,
            None if dependencies is None else json.dumps(list(dependencies)),
            freeze,
        )
    finally:
        await conn.close()


async def reclaim_stale_work_items(older_than_seconds: int = 900) -> int:
    """Recover items left CLAIMED by a crashed process. Returns rows recovered."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update work_item
               set state = 'UNPROCESSED', claimed_at = null,
                   last_error = 'reclaimed: stale claim'
             where state = 'CLAIMED'
               and claimed_at < now() - make_interval(secs => $1)
            """,
            older_than_seconds,
        )
        return int(result.rsplit(" ", 1)[-1])
    finally:
        await conn.close()


# --- Thread-aware batching (M9) ----------------------------------------------
# The fold lifecycle. A fold is a *claim of coverage*, not an outcome: siblings
# go FOLD_PENDING while the covering proposal awaits review, and only become
# terminal (FOLDED) once it is approved. Rejection returns them to the queue —
# which is what makes "no skips" survive a wrong fold decision.


async def thread_siblings(thread_id: str, exclude_id: str, limit: int = 500) -> list[dict]:
    """Unprocessed siblings of a claimed item — the survey the agent folds over.

    `limit` raised from 20 to 500: sized to the deployment ceiling
    (n_ctx=262144, no output cap). Still a bound (a thread with more than 500
    live unprocessed siblings is a runaway-thread scenario, not a normal
    context need) — `dispatcher._bundle_prompt` reports honestly when the
    result exactly hits this cap, since a query limit hides whether more
    siblings exist.
    """
    if not thread_id:
        return []
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id, message_id, subject, payload, received_at
            from work_item
            where thread_id = $1 and id <> $2 and state = 'UNPROCESSED'
            order by received_at nulls last, enrolled_at
            limit $3
            """,
            thread_id,
            exclude_id,
            limit,
        )
        out = []
        for r in rows:
            d = dict(r)
            p = d.get("payload")
            d["payload"] = json.loads(p) if isinstance(p, str) else p
            out.append(d)
        return out
    finally:
        await conn.close()


async def mark_fold_pending(message_ids: list[str], proposal_id: str) -> int:
    """Reserve siblings as covered by `proposal_id`. Only UNPROCESSED rows move,
    so a race can never steal an item another session already claimed."""
    if not message_ids:
        return 0
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update work_item
               set state = 'FOLD_PENDING', folded_into = $2
             where message_id = any($1::text[]) and state = 'UNPROCESSED'
            """,
            message_ids,
            proposal_id,
        )
        return int(result.rsplit(" ", 1)[-1])
    finally:
        await conn.close()


async def commit_folds(proposal_id: str) -> int:
    """The covering proposal was approved — the fold is now a committed outcome."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update work_item
               set state = 'FOLDED', terminal_at = now()
             where folded_into = $1 and state = 'FOLD_PENDING'
            """,
            proposal_id,
        )
        return int(result.rsplit(" ", 1)[-1])
    finally:
        await conn.close()


async def release_folds(proposal_id: str) -> int:
    """The covering proposal was rejected — nothing covers these emails after
    all, so they go back in the queue to be handled on their own."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update work_item
               set state = 'UNPROCESSED', folded_into = null,
                   last_error = 'fold released: covering proposal rejected'
             where folded_into = $1 and state = 'FOLD_PENDING'
            """,
            proposal_id,
        )
        return int(result.rsplit(" ", 1)[-1])
    finally:
        await conn.close()


async def work_items_for_session(session_id: str) -> list[dict]:
    """The email(s) a session worked — so the reviewer can read the source, not
    just the agent's summary of it. A re-run session keeps its item through the
    rerun chain, as it keeps its task: the row names only the newest run."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            _rerun_chain("select $1::text")
            + """
               select id, message_id, subject, payload, received_at, state, kind
               from work_item where session_id in (select id from chain)
               order by enrolled_at""",
            session_id,
        )
        out = []
        for r in rows:
            d = dict(r)
            p = d.get("payload")
            d["payload"] = json.loads(p) if isinstance(p, str) else p
            out.append(d)
        return out
    finally:
        await conn.close()


async def work_items_folded_into(proposal_id: str) -> list[dict]:
    """Emails this proposal claims to also resolve. Approving it makes them
    terminal, so the reviewer must be shown them BEFORE deciding."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select id, message_id, subject, payload, state, kind
               from work_item where folded_into = $1 order by enrolled_at""",
            proposal_id,
        )
        out = []
        for r in rows:
            d = dict(r)
            p = d.get("payload")
            d["payload"] = json.loads(p) if isinstance(p, str) else p
            out.append(d)
        return out
    finally:
        await conn.close()


async def ledger_counts() -> dict:
    conn = await _conn()
    try:
        rows = await conn.fetch("select state, count(*) as n from work_item group by state")
        return {r["state"]: r["n"] for r in rows}
    finally:
        await conn.close()


async def list_work_items(
    state: str | None = None, limit: int = 100, include_payload: bool = False
) -> list[dict]:
    conn = await _conn()
    try:
        cols = """id, message_id, thread_id, feed, source, kind, subject, state,
                  session_id, attempts, last_error, enrolled_at, claimed_at,
                  terminal_at, parked_at, received_at"""
        if include_payload:
            cols += ", payload"
        if state:
            rows = await conn.fetch(
                f"""select {cols} from work_item where state = $1
                    order by enrolled_at desc limit $2""",
                state,
                limit,
            )
        else:
            rows = await conn.fetch(
                f"select {cols} from work_item order by enrolled_at desc limit $1", limit
            )
        out = []
        for r in rows:
            d = dict(r)
            p = d.get("payload")
            if isinstance(p, str):
                d["payload"] = json.loads(p)
            out.append(d)
        return out
    finally:
        await conn.close()


async def work_items_for_sessions(session_ids: list[str]) -> dict[str, dict]:
    """session_id -> the work item (with payload) that session was processing.
    Empty for sessions that were not spawned by a ledger item (tasks, chats).
    Each asked session is walked along its rerun chain, so a re-run session keeps
    its email after the new run's terminal mark moves the row's link."""
    if not session_ids:
        return {}
    conn = await _conn()
    try:
        rows = await conn.fetch(
            _rerun_chain("select asked, asked from unnest($1::text[]) as asked", origin=True)
            + """
               select w.id, w.message_id, w.thread_id, w.feed, w.source, w.kind, w.subject,
                      w.state, w.session_id, w.enrolled_at, w.payload, c.origin
               from work_item w join chain c on w.session_id = c.id""",
            session_ids,
        )
        out: dict[str, dict] = {}
        for r in rows:
            d = dict(r)
            origin = d.pop("origin")
            p = d.get("payload")
            if isinstance(p, str):
                d["payload"] = json.loads(p)
            out[origin] = d
        return out
    finally:
        await conn.close()


async def proposal_counts_by_agent() -> list[dict]:
    """Per-agent proposal outcomes — the Coaching screen's approval-rate read."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select agent_id, status, count(*) as count from proposal"
            " group by agent_id, status order by agent_id, status"
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def open_session_counts_by_agent() -> dict[str, int]:
    """Sessions that have not landed, per agent — the Agents page's "working
    now" bucket, which sorts those agents to the top of the roster.

    Terminal states are the ALLOWLIST, not the open ones: `session.status` is
    free text on purpose (see schema.sql), so a wait state added later must
    count as active by default rather than silently read as finished. An open
    conversation counts as working too — closing one lands it DONE.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select agent_id, count(*) as count from session"
            " where status not in ('DONE', 'FAILED')"
            " group by agent_id"
        )
        return {r["agent_id"]: r["count"] for r in rows}
    finally:
        await conn.close()


async def count_awaiting_human() -> int:
    """Proposals sitting in the Decisions Inbox — the approval-coupled throttle."""
    conn = await _conn()
    try:
        return await conn.fetchval("select count(*) from proposal where status = 'AWAITING_HUMAN'")
    finally:
        await conn.close()


async def count_in_flight() -> int:
    conn = await _conn()
    try:
        return await conn.fetchval("select count(*) from work_item where state = 'CLAIMED'")
    finally:
        await conn.close()


async def cleanup_spike() -> None:
    """Remove spike rows so the demo is repeatable."""
    conn = await _conn()
    try:
        await conn.execute("delete from proposal where session_id = 'sess_m2_spike'")
        await conn.execute("delete from session where id = 'sess_m2_spike'")
    finally:
        await conn.close()


# --- governed charters (Phase 3, M11) -----------------------------------------


async def list_agents(include_retired: bool = True, roster_only: bool = True) -> list[dict]:
    """The roster (D24: DB rows ARE the roster), with each agent's current
    charter version (0 = built-in) and lifecycle fields.

    Roster membership = a non-empty `role`, which only the schema seeds and
    `hire_agent` ever set. Plain `upsert_agent` registrations (runtime
    bookkeeping so sessions can FK to something — including piles of
    throwaway test agents) never join the roster."""
    where = ["a.role <> ''"] if roster_only else []
    if not include_retired:
        where.append("a.status = 'ACTIVE'")
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select a.id, a.name, a.model, a.thinking, a.created_at,
                   a.role, a.status, a.taskable, a.consultable, a.conversational,
                   a.deviations, a.template, a.hired_by, a.retired_reason, a.retired_at,
                   a.steward_group,
                   coalesce(g.version, 0) as charter_version
            from agent a
            left join guidance_version g
              on g.agent_id = a.id and g.status = 'CURRENT'
            {("where " + " and ".join(where)) if where else ""}
            order by a.created_at
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def get_agent(agent_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            select id, name, model, thinking, created_at, role, status, taskable,
                   consultable, conversational, deviations, template, hired_by,
                   retired_reason, retired_at, steward_group
            from agent where id = $1
            """,
            agent_id,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def set_agent_model(agent_id: str, model: str, thinking: str) -> dict | None:
    """The operator's per-agent model + thinking choice. '' clears either half
    back to "unset" (fall through to CC_MODEL_<AGENT_ID>, then the default) —
    which is why both are written every time: a partial write would leave a
    cleared model still carrying the old thinking level."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "update agent set model = $2, thinking = $3 where id = $1 returning id",
            agent_id,
            model,
            thinking,
        )
    finally:
        await conn.close()
    return await get_agent(agent_id) if row else None


async def hire_agent(
    agent_id: str,
    name: str,
    role: str,
    charter: str,
    packs: list[str],
    *,
    template: str,
    taskable: bool = True,
    consultable: bool = False,
    conversational: bool = True,
    deviations: str = "",
    hired_by: str = "operator",
    steward_group: str = "",
) -> dict:
    """Create a roster agent — the D24 uniform-management invariant enforced at
    creation, in ONE transaction: the agent row cannot land without its charter
    v1 and its capability grants. A duplicate id fails loud (retired ids stay
    reserved: history is keyed by agent_id forever)."""
    if not charter.strip():
        raise ValueError("an agent cannot be hired without a charter")
    if not packs:
        raise ValueError("an agent cannot be hired without capability grants")
    if len(role) > 140:
        # `role` rides the generated "YOUR TEAM" section as a one-line routing
        # description (runtime/roster.py:team_section) — a long one bloats
        # every teammate's charter, not just this agent's own.
        raise ValueError(
            f"role must be a one-line routing description (<=140 chars, got {len(role)})"
        )
    conn = await _conn()
    try:
        async with conn.transaction():
            await conn.execute(
                """
                insert into agent (id, name, model, charter, role, status,
                                   taskable, consultable, conversational,
                                   deviations, template, hired_by, steward_group)
                values ($1, $2, '', $3, $3, 'ACTIVE', $4, $5, $6, $7, $8, $9, $10)
                """,
                agent_id,
                name,
                role,
                taskable,
                consultable,
                conversational,
                deviations,
                template,
                hired_by,
                steward_group,
            )
            await conn.execute(
                """
                insert into guidance_version
                    (agent_id, version, content, status, rationale, created_by)
                values ($1, 1, $2, 'CURRENT', $3, $4)
                """,
                agent_id,
                charter,
                f"hired from template {template!r}",
                hired_by,
            )
            for pack in packs:
                await conn.execute(
                    "insert into agent_grant (agent_id, pack, granted_by) values ($1, $2, $3)",
                    agent_id,
                    pack,
                    hired_by,
                )
    except asyncpg.UniqueViolationError:
        raise ValueError(
            f"agent id {agent_id!r} already exists (retired ids stay reserved — "
            "history is keyed by agent_id forever)"
        ) from None
    finally:
        await conn.close()
    return (await get_agent(agent_id)) or {}


async def retire_agent(agent_id: str, reason: str, retired_by: str = "operator") -> bool:
    """Retire = a status flip with a recorded reason. Nothing is deleted:
    sessions, charters, grants and events stay keyed by agent_id."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent
            set status = 'RETIRED', retired_reason = $2, retired_at = now()
            where id = $1 and status = 'ACTIVE'
            """,
            agent_id,
            reason,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def reactivate_agent(agent_id: str) -> bool:
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent
            set status = 'ACTIVE', retired_reason = null, retired_at = null
            where id = $1 and status = 'RETIRED'
            """,
            agent_id,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


# --- capability-pack grants (D25) --------------------------------------------


async def list_grants(agent_id: str) -> list[dict]:
    """Every grant row for one agent, revoked included — callers filter on
    revoked_at. Returning history keeps 'no rows at all' distinguishable from
    'everything revoked' (the DEFAULT_PACKS fallback needs that distinction)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select agent_id, pack, granted_by, granted_at, revoked_at, revoked_reason
            from agent_grant where agent_id = $1
            order by granted_at
            """,
            agent_id,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def grant_pack(agent_id: str, pack: str, granted_by: str = "operator") -> None:
    """Grant a pack (or re-grant a revoked one — the row revives with a fresh
    granted_at so the flip is visible in the record).

    Sandbox slice 5: `pack` may also be a DYNAMIC `mcp:<server_id>` grant —
    server access rides the same agent_grant machinery packs use (D25's
    lever, reused rather than duplicated). It is refused when no such
    `mcp_server` row exists, so an operator cannot grant access to a server
    that was never even proposed."""
    if pack.startswith("mcp:"):
        server_id = pack[len("mcp:") :]
        if await get_mcp_server(server_id) is None:
            raise ValueError(f"unknown mcp_server {server_id!r} — cannot grant {pack!r}")
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into agent_grant (agent_id, pack, granted_by)
            values ($1, $2, $3)
            on conflict (agent_id, pack) do update
                set revoked_at = null, revoked_reason = null,
                    granted_by = excluded.granted_by, granted_at = now()
            """,
            agent_id,
            pack,
            granted_by,
        )
    finally:
        await conn.close()


async def revoke_pack(agent_id: str, pack: str, reason: str | None = None) -> bool:
    """Revoke = timestamp the row, never delete it — so idempotent seeds can
    never resurrect a pack the operator took away."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent_grant
            set revoked_at = now(), revoked_reason = $3
            where agent_id = $1 and pack = $2 and revoked_at is null
            """,
            agent_id,
            pack,
            reason,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def current_charter(agent_id: str) -> dict | None:
    """The CURRENT guidance version, or None when the agent runs on its
    built-in code charter."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            select version, content, rationale, created_by, created_at, proposal_id
            from guidance_version
            where agent_id = $1 and status = 'CURRENT'
            """,
            agent_id,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def list_charter_versions(agent_id: str) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select version, content, status, rationale, created_by, created_at, proposal_id
            from guidance_version
            where agent_id = $1
            order by version desc
            """,
            agent_id,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


class StaleCharter(Exception):
    """`save_charter_version` refused: the CURRENT version is not the one the
    caller drafted against. The Executor turns it into its typed world-moved
    verdict (`executor._charter_moved`)."""

    def __init__(self, agent_id: str, expected: int, actual: int):
        super().__init__(f"{agent_id}'s charter is at v{actual}, not v{expected}")
        self.agent_id, self.expected, self.actual = agent_id, expected, actual


async def save_charter_version(
    agent_id: str,
    content: str,
    rationale: str | None,
    created_by: str = "operator",
    proposal_id: str | None = None,
    expected_version: int | None = None,
    shown_session_id: str | None = None,
) -> dict:
    """Append a new CURRENT version, superseding the previous one — atomically,
    so the one-CURRENT-per-agent index can never be tripped by a race.

    `proposal_id` links back to the coaching proposal that produced this
    version (None for operator-typed saves — never backfilled).

    `expected_version` (a coached edit's `base_version`; 0 = the built-in)
    makes the write refuse with `StaleCharter` when the CURRENT version is
    another one — compared INSIDE the transaction, under a row lock, so an
    operator save landing between the Executor's re-check and this write still
    cannot be overwritten. None (the operator's own PUT and revert) never
    compares. `shown_session_id` records the new version as SHOWN to the
    drafting session in the same transaction (it wrote that text), so its next
    edit of this charter is stamped with it (`charter_base_version`)."""
    conn = await _conn()
    try:
        async with conn.transaction():
            if expected_version is not None:
                current = (
                    await conn.fetchval(
                        "select version from guidance_version"
                        " where agent_id = $1 and status = 'CURRENT' for update",
                        agent_id,
                    )
                    or 0
                )
                if current != expected_version:
                    raise StaleCharter(agent_id, expected_version, current)
            await conn.execute(
                "update guidance_version set status = 'SUPERSEDED'"
                " where agent_id = $1 and status = 'CURRENT'",
                agent_id,
            )
            row = await conn.fetchrow(
                """
                insert into guidance_version
                    (agent_id, version, content, status, rationale, created_by, proposal_id)
                values (
                    $1,
                    coalesce((select max(version) from guidance_version where agent_id = $1), 0) + 1,
                    $2, 'CURRENT', $3, $4, $5
                )
                returning version, content, rationale, created_by, created_at, proposal_id
                """,
                agent_id,
                content,
                rationale,
                created_by,
                proposal_id,
            )
            if shown_session_id is not None:
                await _record_charter_shown(conn, shown_session_id, agent_id, row["version"])
        return dict(row)
    finally:
        await conn.close()


# --- the charter version a session was SHOWN (epic-small-fixes R24) -------------
# A coached `charter.update` is stamped at park time with the version of the
# target's charter its drafting session was last shown (`runtime/proposals.
# park_proposal`), and the Executor refuses it as world-moved when the charter
# has moved since. The record is `run_state.charter_shown = {agent_id: version}`
# on the drafting session, written by whoever put the charter in front of the
# model: `run_coach`'s prompt (runtime), the world-moved report for a
# `charter:` target (gateway) and the coached write itself (the drafter wrote
# that text). A key inside the merge-written jsonb bag, so no writer of
# `messages` can drop it.


async def _record_charter_shown(conn, session_id: str, agent_id: str, version: int) -> None:
    await conn.execute(
        """
        update session set
            run_state = coalesce(run_state, '{}'::jsonb) || jsonb_build_object(
                'charter_shown',
                coalesce(run_state -> 'charter_shown', '{}'::jsonb)
                    || jsonb_build_object($2::text, $3::int)),
            updated_at = now()
        where id = $1
        """,
        session_id,
        agent_id,
        int(version),
    )


async def record_charter_shown(session_id: str, agent_id: str, version: int) -> None:
    """Record that `session_id` was shown `agent_id`'s charter at `version`
    (0 = the built-in). Merges into `charter_shown`; the session row must
    exist (a missing row records nothing, and the stamp then falls back to the
    version current at the session's start)."""
    conn = await _conn()
    try:
        await _record_charter_shown(conn, session_id, agent_id, version)
    finally:
        await conn.close()


async def charter_base_version(session_id: str, agent_id: str) -> int:
    """The version of `agent_id`'s charter a coached edit drafted in
    `session_id` is stamped with: the version the session was last SHOWN
    (`charter_shown`), else the version CURRENT when the session started (the
    newest version created at or before its `created_at`; versions only ever
    append, a revert included, so that is the one that was CURRENT), else 0,
    the built-in. A session with no row yet starts now: the CURRENT version."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            select (s.run_state -> 'charter_shown' ->> $2)::int as shown,
                   (select max(g.version) from guidance_version g
                     where g.agent_id = $2 and g.created_at <= s.created_at) as at_start
            from session s where s.id = $1
            """,
            session_id,
            agent_id,
        )
        if row is None:
            return (
                await conn.fetchval(
                    "select version from guidance_version"
                    " where agent_id = $1 and status = 'CURRENT'",
                    agent_id,
                )
                or 0
            )
        if row["shown"] is not None:
            return int(row["shown"])
        return int(row["at_start"] or 0)
    finally:
        await conn.close()


async def get_charter_version(agent_id: str, version: int) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select version, content, rationale, created_by, created_at, proposal_id"
            " from guidance_version where agent_id = $1 and version = $2",
            agent_id,
            version,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def existing_message_ids(message_ids: list[str]) -> set[str]:
    """Which of these ids are already enrolled — the feed poller's cheap
    already-seen check, so known mail is never re-fetched from the provider."""
    if not message_ids:
        return set()
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select message_id from work_item where message_id = any($1::text[])",
            message_ids,
        )
        return {r["message_id"] for r in rows}
    finally:
        await conn.close()


async def get_feed_state(key: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select value from feed_state where key = $1", key)
        if row is None:
            return None
        v = row["value"]
        return json.loads(v) if isinstance(v, str) else v
    finally:
        await conn.close()


async def set_feed_state(key: str, value: dict) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into feed_state (key, value) values ($1, $2::jsonb)
            on conflict (key) do update set value = $2::jsonb, updated_at = now()
            """,
            key,
            json.dumps(value),
        )
    finally:
        await conn.close()


# --- lines of effort (2026-08-12) ----------------------------------------------
# The three-layer model is documented in schema.sql: check-ins are append-only
# data, `semantic` is versioned meaning, `presentation` is unversioned display.


def _loe_row(row) -> dict:
    d = dict(row)
    for key in ("semantic", "presentation"):
        v = d.get(key)
        d[key] = json.loads(v) if isinstance(v, str) else v
    return d


async def create_loe(
    loe_id: str,
    name: str,
    cadence: str,
    agent_id: str,
    semantic: dict,
    presentation: dict | None = None,
) -> dict:
    """Fails loud on a duplicate id — LOE ids are operator-facing names."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into line_of_effort
                (id, name, cadence, agent_id, semantic, presentation)
            values ($1, $2, $3, $4, $5::jsonb, $6::jsonb)
            returning *
            """,
            loe_id,
            name,
            cadence,
            agent_id,
            json.dumps(semantic),
            json.dumps(presentation or {}),
        )
        return _loe_row(row)
    finally:
        await conn.close()


async def get_loe(loe_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from line_of_effort where id = $1", loe_id)
        return _loe_row(row) if row else None
    finally:
        await conn.close()


async def list_loes(include_retired: bool = False) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from line_of_effort"
            + ("" if include_retired else " where status = 'ACTIVE'")
            + " order by id"
        )
        return [_loe_row(r) for r in rows]
    finally:
        await conn.close()


async def update_loe(
    loe_id: str,
    *,
    name: str | None = None,
    cadence: str | None = None,
    semantic: dict | None = None,
    presentation: dict | None = None,
) -> dict | None:
    """Patch an ACTIVE line of effort. Returns None if it does not exist.

    A CHANGED `semantic` bumps `semantic_version`: past check-ins keep the
    version they were scored under, so a target change never silently rewrites
    what an old green meant. An unchanged semantic (or a presentation-only
    edit) does NOT bump — the version tracks meaning, not writes.
    """
    row = await get_loe(loe_id)
    if row is None:
        return None
    if row["status"] != "ACTIVE":
        raise ValueError(f"line of effort {loe_id!r} is RETIRED")

    sets, args = [], []
    for key, value in (("name", name), ("cadence", cadence)):
        if value is not None:
            args.append(value)
            sets.append(f"{key} = ${len(args)}")
    for key, value in (("semantic", semantic), ("presentation", presentation)):
        if value is not None:
            args.append(json.dumps(value))
            sets.append(f"{key} = ${len(args)}::jsonb")
    bump = semantic is not None and semantic != row["semantic"]
    if bump:
        sets.append("semantic_version = semantic_version + 1")

    args.append(loe_id)
    conn = await _conn()
    try:
        if bump:
            # Archive the outgoing version BEFORE overwriting it — the stamp
            # on past check-ins must always resolve to readable content.
            await conn.execute(
                "insert into loe_semantic (loe_id, version, semantic) "
                "values ($1, $2, $3::jsonb) on conflict do nothing",
                loe_id,
                row["semantic_version"],
                json.dumps(row["semantic"]),
            )
        # updated_at is always touched, even for an empty patch — the caller
        # asked for a write and "nothing changed" is still a fact about now.
        out = await conn.fetchrow(
            "update line_of_effort set "
            + "".join(f"{s}, " for s in sets)
            + f"updated_at = now() where id = ${len(args)} returning *",
            *args,
        )
        return _loe_row(out) if out else None
    finally:
        await conn.close()


async def retire_loe(loe_id: str, reason: str) -> bool:
    """Status flip, never a delete — the check-in history stays readable
    (the grant-revocation pattern). Idempotent-ish: retiring an already
    retired row returns False."""
    conn = await _conn()
    try:
        result = await conn.execute(
            "update line_of_effort set status = 'RETIRED', retired_at = now(), "
            "retired_reason = $1, updated_at = now() "
            "where id = $2 and status = 'ACTIVE'",
            reason,
            loe_id,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def record_loe_checkin(
    loe_id: str,
    light: str,
    confidence: int,
    summary: str,
    proposal_id: str | None = None,
    action_key: str | None = None,
) -> dict:
    """Append one check-in, stamped with the LOE's CURRENT semantic version.

    The stamp is read here rather than passed in: what a light means is a
    property of the LOE at the moment it was scored, not something the caller
    (ultimately an agent's proposal) may assert about itself.

    `action_key` (the Executor's, DL-219) makes a repeat of the SAME action a
    no-op: the row already written under it is returned with
    `already_existed: True`, before any other check (a retry must land on what
    its first attempt wrote, whatever changed since). The insert is
    `on conflict do nothing` against the partial unique index, so two attempts
    racing cannot both append. With no key a check-in appends as it always did.
    """
    if action_key:
        existing = await _loe_checkin_by_key(action_key)
        if existing is not None:
            return existing
    row = await get_loe(loe_id)
    if row is None:
        raise ValueError(f"no such line of effort: {loe_id!r}")
    if row["status"] != "ACTIVE":
        raise ValueError(f"line of effort {loe_id!r} is RETIRED")
    conn = await _conn()
    try:
        out = await conn.fetchrow(
            """
            insert into loe_checkin
                (loe_id, semantic_version, light, confidence, summary, proposal_id,
                 action_key)
            values ($1, $2, $3, $4, $5, $6, $7)
            on conflict (action_key) where action_key is not null do nothing
            returning *
            """,
            loe_id,
            row["semantic_version"],
            light,
            confidence,
            summary,
            proposal_id,
            action_key,
        )
    finally:
        await conn.close()
    if out is None:
        # Another attempt of this action committed between the look-up and the
        # insert: its row is the record.
        existing = await _loe_checkin_by_key(action_key)
        if existing is None:
            raise RuntimeError(
                f"loe_checkin: the insert under action key {action_key!r} conflicted "
                "but no row carries that key"
            )
        return existing
    return {**dict(out), "already_existed": False}


async def _loe_checkin_by_key(action_key: str) -> dict | None:
    conn = await _conn()
    try:
        out = await conn.fetchrow(
            "select * from loe_checkin where action_key = $1",
            action_key,
        )
    finally:
        await conn.close()
    return {**dict(out), "already_existed": True} if out is not None else None


async def list_loe_semantic_versions(loe_id: str) -> list[dict]:
    """Superseded semantic versions, newest first. The CURRENT version lives
    on the LOE row itself — callers compose full history as current + these."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select version, semantic, superseded_at from loe_semantic "
            "where loe_id = $1 order by version desc",
            loe_id,
        )
        return [
            {
                "version": r["version"],
                "semantic": json.loads(r["semantic"])
                if isinstance(r["semantic"], str)
                else r["semantic"],
                "superseded_at": r["superseded_at"],
            }
            for r in rows
        ]
    finally:
        await conn.close()


async def list_loe_checkins(loe_id: str, limit: int = 12) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from loe_checkin where loe_id = $1 "
            "order by created_at desc, id desc limit $2",
            loe_id,
            limit,
        )
        # `action_key` is control-plane (DL-219): agents read this list.
        return [{k: v for k, v in dict(r).items() if k != "action_key"} for r in rows]
    finally:
        await conn.close()


# --- heartbeat schedules (Phase 4, D27) ----------------------------------------


def _heartbeat_row(row) -> dict:
    d = dict(row)
    for key in ("schedule", "action_params"):
        v = d.get(key)
        d[key] = json.loads(v) if isinstance(v, str) else v
    return d


async def list_heartbeat_schedules(enabled_only: bool = False) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from heartbeat_schedule"
            + (" where enabled" if enabled_only else "")
            + " order by id"
        )
        return [_heartbeat_row(r) for r in rows]
    finally:
        await conn.close()


async def get_heartbeat_schedule(schedule_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from heartbeat_schedule where id = $1", schedule_id)
        return _heartbeat_row(row) if row else None
    finally:
        await conn.close()


async def create_heartbeat_schedule(
    schedule_id: str,
    name: str,
    schedule_kind: str,
    schedule: dict,
    action_kind: str,
    action_params: dict,
    created_by: str = "operator",
) -> None:
    """Fails loud on a duplicate id — schedule ids are operator-facing names."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into heartbeat_schedule
                (id, name, schedule_kind, schedule, action_kind, action_params, created_by)
            values ($1, $2, $3, $4::jsonb, $5, $6::jsonb, $7)
            """,
            schedule_id,
            name,
            schedule_kind,
            json.dumps(schedule),
            action_kind,
            json.dumps(action_params),
            created_by,
        )
    finally:
        await conn.close()


async def update_heartbeat_schedule(schedule_id: str, fields: dict) -> bool:
    """Patch name/schedule_kind/schedule/action_kind/action_params. The engine
    watches updated_at to recompute a changed schedule's next due time."""
    allowed = {"name", "schedule_kind", "schedule", "action_kind", "action_params"}
    sets, args = [], []
    for key, value in fields.items():
        if key not in allowed:
            raise ValueError(f"not a patchable field: {key}")
        args.append(json.dumps(value) if key in ("schedule", "action_params") else value)
        cast = "::jsonb" if key in ("schedule", "action_params") else ""
        sets.append(f"{key} = ${len(args)}{cast}")
    if not sets:
        return False
    args.append(schedule_id)
    conn = await _conn()
    try:
        result = await conn.execute(
            f"update heartbeat_schedule set {', '.join(sets)}, updated_at = now() "
            f"where id = ${len(args)}",
            *args,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def set_heartbeat_enabled(schedule_id: str, enabled: bool) -> bool:
    conn = await _conn()
    try:
        result = await conn.execute(
            "update heartbeat_schedule set enabled = $1, updated_at = now() where id = $2",
            enabled,
            schedule_id,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def delete_heartbeat_schedule(schedule_id: str) -> dict | None:
    """Delete a schedule, returning the removed row so the event record can
    carry a full snapshot (the log keeps the history; the table need not)."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "delete from heartbeat_schedule where id = $1 returning *", schedule_id
        )
        return _heartbeat_row(row) if row else None
    finally:
        await conn.close()


async def touch_heartbeat_fired(schedule_id: str) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            "update heartbeat_schedule set last_fired_at = now() where id = $1",
            schedule_id,
        )
    finally:
        await conn.close()


async def hydrate_work_item(item_id: str, payload: dict, subject: str | None, received_at) -> None:
    """Fill in the content of a refs-only row at claim time (M13). Subject and
    received_at only fill blanks — enrollment-time facts are never overwritten."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update work_item
               set payload = $2::jsonb,
                   subject = coalesce(subject, $3),
                   received_at = coalesce(received_at, $4)
             where id = $1
            """,
            item_id,
            json.dumps(payload),
            subject,
            received_at,
        )
    finally:
        await conn.close()


# --- dismissal review (M14) ----------------------------------------------------
# "No action needed" is a CLAIM, not an outcome — same rule as folds. The agent
# parks the item DISMISS_PENDING with its rationale; only the operator's
# confirmation makes it terminal. Reopening returns it to the queue with the
# operator's note riding the payload into the next run's prompt.


async def mark_dismiss_pending(item_id: str, rationale: str, session_id: str | None) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            update work_item
               set state = 'DISMISS_PENDING',
                   parked_at = now(),
                   session_id = coalesce($3, session_id),
                   payload = payload || jsonb_build_object('dismissal_rationale', $2::text)
             where id = $1 and state = 'CLAIMED'
            """,
            item_id,
            rationale,
            session_id,
        )
    finally:
        await conn.close()


async def record_audit(item_id: str, audit: dict) -> None:
    """Attach the auditor's verdict to the work item's payload, where it rides
    to the operator's dismissal list alongside the agent's rationale."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            update work_item
               set payload = payload || jsonb_build_object('audit', $2::jsonb)
             where id = $1
            """,
            item_id,
            json.dumps(audit),
        )
    finally:
        await conn.close()


async def unaudited_dismiss_pending() -> list[dict]:
    """Parked dismissals whose inline audit never landed — no verdict in the
    payload means it was either never run, cancelled by a restart, or errored
    (errors are deliberately not recorded on the item). A recorded CHALLENGE
    stays put: the operator gate it parked behind is the verdict."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id, kind, subject, payload from work_item
             where state = 'DISMISS_PENDING' and not payload ? 'audit'
             order by claimed_at
            """
        )
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d["payload"]) if d.get("payload") else {}
            out.append(d)
        return out
    finally:
        await conn.close()


async def unaudited_bulk_proposal_ids() -> list[dict]:
    """AWAITING_HUMAN proposals with no audit.verdict on the log (the log is
    the only place a bulk verdict lives). `operator_hold` mirrors the inline
    hook's `allow_auto_confirm=not note`: the run's work item still carries
    the reopen note that meant "I want eyes on this"."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select p.id,
                   exists (select 1 from work_item w
                            where w.session_id = p.session_id
                              and w.payload ? 'operator_note') as operator_hold
              from proposal p
             where p.status = 'AWAITING_HUMAN'
               and not exists (select 1 from audit_event e
                                where e.ref_id = p.id and e.kind = 'audit.verdict')
             order by p.created_at
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def list_processed_work_items(limit: int) -> list[dict]:
    """Confirmed dismissals (and any other PROCESSED work item) for the
    Decisions history view — newest-terminal-first, no offset: the history
    toggle wants a recent slice, not full pagination (`list_decided_proposals`
    already carries that for proposals)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select id, subject, source, terminal_at
                 from work_item where state = 'PROCESSED'
                order by terminal_at desc nulls last, enrolled_at desc
                limit $1""",
            limit,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def confirm_dismissal(item_id: str) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update work_item set state = 'PROCESSED', terminal_at = now()
             where id = $1 and state = 'DISMISS_PENDING'
            """,
            item_id,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def unprocessed_items_for_message_ids(message_ids: list[str]) -> list[dict]:
    """Which of these ledger identities are still UNPROCESSED — the bulk-dismiss
    resolution seam (2026-08-17 design): candidates are pinned to concrete rows
    at resolve time, never a standing query."""
    if not message_ids:
        return []
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select id, message_id from work_item
                where message_id = any($1::text[]) and state = 'UNPROCESSED'""",
            message_ids,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


_MAIL_ITEM_COLUMNS = """
    id, message_id, state, subject, received_at, session_id, folded_into,
    terminal_at, payload->>'from' as sender,
    payload->>'provider_uuid' as provider_uuid,
    payload->>'dismissal_rationale' as dismissal_rationale,
    payload->>'operator_note' as operator_note
"""


async def mail_items_for_message_ids(message_ids: list[str]) -> list[dict]:
    """The ledger rows behind a set of provider messages, ANY state — the
    mail-read cross-read (2026-09-02): what the queue knows about each match,
    headers and locators only (no bodies), oldest first."""
    if not message_ids:
        return []
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""select {_MAIL_ITEM_COLUMNS} from work_item
                 where message_id = any($1::text[])
                 order by received_at nulls last, enrolled_at""",
            message_ids,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def mail_item(ref: str) -> dict | None:
    """One ledger row by work-item id, ledger message_id or provider uuid —
    with the email as it was fed to the agent (`text`) and the audit block."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""select {_MAIL_ITEM_COLUMNS}, payload->>'text' as text,
                       payload->'audit' as audit,
                       payload->'attachments' as attachments
                  from work_item
                 where id = $1 or message_id = $1 or payload->>'provider_uuid' = $1
                 limit 1""",
            ref,
        )
        if row is None:
            return None
        out = dict(row)
        out["audit"] = _payload(out["audit"])
        out["attachments"] = _payload(out["attachments"]) if out.get("attachments") else []
        return out
    finally:
        await conn.close()


async def bulk_dismiss_unprocessed(message_ids: list[str], rationale: str) -> int:
    """One UPDATE, scoped to UNPROCESSED exactly like `mark_fold_pending` — a
    race can never touch a row another session already claimed. Returns the
    count actually flipped."""
    if not message_ids:
        return 0
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update work_item
               set state = 'PROCESSED',
                   terminal_at = now(),
                   payload = coalesce(payload, '{}'::jsonb)
                              || jsonb_build_object('dismissal_rationale', $2::text)
             where message_id = any($1::text[]) and state = 'UNPROCESSED'
            """,
            message_ids,
            rationale,
        )
        return int(result.rsplit(" ", 1)[-1])
    finally:
        await conn.close()


async def confirm_all_dismissals() -> list[str]:
    """Bulk confirm — returns the confirmed item ids (for the audit event)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            update work_item set state = 'PROCESSED', terminal_at = now()
             where state = 'DISMISS_PENDING'
            returning id
            """
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


async def reopen_work_item(item_id: str, note: str | None = None) -> bool:
    """Back to the queue for another pass; the operator's note (trusted input)
    rides the payload into the next run's prompt."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update work_item
               set state = 'UNPROCESSED', claimed_at = null, session_id = null,
                   parked_at = null,
                   payload = case when $2::text is null then payload
                                  else payload || jsonb_build_object('operator_note', $2::text) end
             where id = $1 and state = 'DISMISS_PENDING'
            """,
            item_id,
            note,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def count_dismiss_pending() -> int:
    conn = await _conn()
    try:
        return await conn.fetchval("select count(*) from work_item where state = 'DISMISS_PENDING'")
    finally:
        await conn.close()


async def count_prior_individual_dismissals(sender: str) -> int:
    """Recurrence fact for triage context (2026-08-17): how many prior emails
    from this sender the agent dismissed one at a time. Excludes rows stamped
    by an operator bulk dismissal — those are not individual decisions."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            """
            select count(*) from work_item
             where payload->>'from' = $1
               and state = 'PROCESSED'
               and payload ? 'dismissal_rationale'
               and payload->>'dismissal_rationale' not like 'operator bulk dismissal:%'
            """,
            sender,
        )
    finally:
        await conn.close()


async def fail_work_items_for_session(session_id: str, error: str) -> list[str]:
    """Ledger honesty for execution failures: an email goes PROCESSED when its
    proposal parks, so when that proposal later FAILS to execute (and the
    session ends without a successful redraft) the row is a lie — it looks
    handled while nothing happened in the world. Flip it to FAILED with the
    error, so the false negative is visible instead of silent."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            update work_item
               set state = 'FAILED', last_error = $2, terminal_at = now()
             where session_id = $1 and state = 'PROCESSED'
            returning id
            """,
            session_id,
            error[:500],
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


async def get_work_item(item_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from work_item where id = $1", item_id)
        if row is None:
            return None
        d = dict(row)
        d["payload"] = json.loads(d["payload"]) if d.get("payload") else {}
        return d
    finally:
        await conn.close()


async def requeue_failed_work_item(item_id: str, payload: dict | None = None) -> bool:
    """The operator's redo: a FAILED email goes back to UNPROCESSED for a fresh
    run (e.g. after the missing capability it needed gets built). `payload`
    optionally replaces the stored one — the requeue route re-parses hand-fed
    raw text so a payload stored under an old parser bug is healed instead of
    replayed (the wi_68bb23613065 incident: text '\\n' 400s Claude forever)."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update work_item
               set state = 'UNPROCESSED', claimed_at = null, session_id = null,
                   terminal_at = null, last_error = null, attempts = 0,
                   -- a requeue withdraws any earlier acknowledgment: if this
                   -- run fails again, the failure must ask for action again
                   payload = coalesce($2::jsonb, payload) - 'failure_ack'
             where id = $1 and state = 'FAILED'
            """,
            item_id,
            json.dumps(payload) if payload is not None else None,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def requeue_items_for_reprocessing(item_ids: list[str]) -> list[str]:
    """Send already-landed items back through triage — the operator clearing the
    Decisions Inbox without throwing the mail away.

    Distinct from `requeue_failed_work_item`, which is the redo for ONE item
    that FAILED. These have not failed: they were triaged, produced a proposal,
    a question or a dismissal claim, and the operator has decided that whole
    conclusion should be drawn again (2026-08-16: everything triaged while the
    graph was retiring true facts). So the eligible states are the LANDED ones,
    and CLAIMED is deliberately not among them — an item a live session is
    holding must be unwound through that session, never yanked underneath it.

    `attempts = 0` because this is a first run of new work, not a continuation:
    leaving it would walk the retry machinery toward exhaustion for reasons
    that have nothing to do with the mail. Returns the ids actually moved, so
    the caller records what happened rather than what it asked for."""
    if not item_ids:
        return []
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            update work_item
               set state = 'UNPROCESSED', claimed_at = null, session_id = null,
                   terminal_at = null, last_error = null, attempts = 0,
                   not_before = null, payload = payload - 'failure_ack'
             where id = any($1::text[])
               and state in ('PROCESSED', 'DISMISS_PENDING', 'FOLD_PENDING', 'FOLDED')
            returning id
            """,
            item_ids,
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


async def acknowledge_failed_work_item(item_id: str) -> bool:
    """The operator closes the loop on a failure not worth retrying: the row
    STAYS FAILED (the record is the truth) but carries the acknowledgment, so
    the Failures strip stops asking for action. An acknowledgment is an
    operator decision and is logged by the caller."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update work_item
               set payload = payload || '{"failure_ack": true}'::jsonb
             where id = $1 and state = 'FAILED'
               and coalesce((payload ->> 'failure_ack')::boolean, false) = false
            """,
            item_id,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


# --- first-class Tasks (Phase 4, SC-2 groundwork) ------------------------------

TASK_TERMINAL = ("DONE", "FAILED", "CANCELLED")


async def create_task(
    task_id: str,
    title: str,
    instructions: str,
    agent_id: str | None,
    parent_session_id: str | None = None,
    created_by: str | None = None,
    approved_by: str | None = None,
    parent_task_id: str | None = None,
    creator_chain: list[str] | None = None,
) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into task (id, title, instructions, agent_id, status,
                              parent_session_id, created_by, approved_by,
                              parent_task_id, creator_chain)
            values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
            """,
            task_id,
            title,
            instructions,
            agent_id,
            "ASSIGNED" if agent_id else "NEW",
            parent_session_id,
            created_by,
            approved_by,
            parent_task_id,
            list(creator_chain or []),
        )
    finally:
        await conn.close()


@contextlib.asynccontextmanager
async def fanout_lock(ref: str):
    """Serialise one creator's fan-out count and task insert (story 4.8).

    A transaction-scoped Postgres advisory lock (`pg_advisory_xact_lock`) keyed
    on the fan-out reference — the creating TASK id, else the creating session
    id, exactly the key `count_child_tasks` counts by — hashed server-side to a
    bigint with `hashtextextended('task-fanout:' || ref, 0)`. Everything between
    entering and leaving runs with the lock held; the lock is released when the
    transaction ends, whether it commits or the body raises, and a crashed
    process loses it with its connection.

    The lock rides a DEDICATED connection, never one from the pool: the body
    runs its count and insert on pooled connections, and a pool whose members
    were all taken by creators waiting for this lock could never hand the holder
    the connection it needs to finish.
    """
    conn = await asyncpg.connect(settings.database_url)
    try:
        async with conn.transaction():
            await conn.execute(
                "select pg_advisory_xact_lock(hashtextextended($1, 0))", f"task-fanout:{ref}"
            )
            yield
    finally:
        await conn.close()


async def count_child_tasks(
    *,
    parent_task_id: str | None = None,
    parent_session_id: str | None = None,
) -> int:
    """How many tasks one creator has made: by `parent_task_id` when it has a
    task (the indexed column, so a new session for the same task continues the
    count), else by the creating session."""
    conn = await _conn()
    try:
        if parent_task_id:
            return await conn.fetchval(
                "select count(*) from task where parent_task_id = $1", parent_task_id
            )
        return await conn.fetchval(
            "select count(*) from task where parent_session_id = $1 and parent_task_id is null",
            parent_session_id,
        )
    finally:
        await conn.close()


async def assign_task(task_id: str, agent_id: str) -> bool:
    """Assign an unassigned task. Only NEW tasks are assignable — once a run
    has started, the assignment is history, not a mutable field."""
    conn = await _conn()
    try:
        r = await conn.execute(
            "update task set agent_id = $2, status = 'ASSIGNED' where id = $1 and status = 'NEW'",
            task_id,
            agent_id,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def start_task(task_id: str, session_id: str | None) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            "update task set status = 'IN_PROGRESS', session_id = $2, "
            "started_at = coalesce(started_at, now()) where id = $1",
            task_id,
            session_id,
        )
    finally:
        await conn.close()


async def park_task_review(task_id: str, session_id: str) -> None:
    """A proposal from this task is awaiting the operator; the task holds in
    REVIEW until the session resolves (the gateway resolves it)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update task set status = 'REVIEW', session_id = $2, "
            "started_at = coalesce(started_at, now()) where id = $1 "
            "and status not in ('DONE', 'FAILED', 'CANCELLED')",
            task_id,
            session_id,
        )
    finally:
        await conn.close()


async def resolve_task(
    task_id: str,
    status: str,
    outcome: str | None = None,
    only_from: str | None = None,
) -> bool:
    """Move a task to a terminal state. Guarded: an already-terminal task is
    never re-resolved, and `only_from` narrows further (e.g. cancel is
    NEW-only — a running task can't be cancelled out from under its session)."""
    if status not in TASK_TERMINAL:
        raise ValueError(f"{status!r} is not a terminal task status")
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update task
               set status = $2, outcome = coalesce($3, outcome), terminal_at = now()
             where id = $1
               and status != all($4::text[])
               and ($5::text is null or status = $5)
            """,
            task_id,
            status,
            outcome,
            list(TASK_TERMINAL),
            only_from,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def claim_rerun(
    session_id: str,
    new_session_id: str,
    task_id: str | None = None,
    *,
    work_item_id: str | None = None,
    refuse_live_children: bool = False,
) -> dict | None:
    """THE re-run claim, in one transaction: the old session closes naming the
    new one, its undecided work is withdrawn, and whatever carries its inputs goes
    back to its queue state. A task returns to ASSIGNED with no `retry_state`, so
    the sweep never sees it and the re-run's own start is the only one. A work item
    returns to UNPROCESSED and KEEPS `session_id`, so the old session holds its
    email until the new run's terminal mark moves it; it is rule-exempt from here
    on, as a reopened item is, because the operator asked to see it again. A
    conversation carries its own inputs and moves nothing. Returns the withdrawn
    `{"items", "proposals"}` ids, or None with nothing changed.

    One transaction because each of these is a race otherwise: an approval or a
    parked resume landing between the claim and the close would run against a
    task already handed to the new run. The session's proposals are locked first,
    so a decision in flight either commits before this reads it, and refuses the
    claim, or finds the proposal WITHDRAWN and does nothing.

    This is the only way a terminal task returns. `park_task_retry` and
    `resolve_task` keep their guards, because a late failure on a DONE task must
    never resurrect it. `task.session_id` stays on the old session until the new
    run links itself, which is what `claim_owed_rerun` reads, so a queued re-run
    survives a restart under the id it was promised."""
    conn = await _conn()
    try:
        async with conn.transaction():
            statuses = await conn.fetch(
                "select status from proposal where session_id = $1 for update",
                session_id,
            )
            if any(r["status"] in LANDING_PROPOSAL_STATUSES for r in statuses):
                return None
            if refuse_live_children and await conn.fetchval(
                """
                select exists (select 1 from task
                                where parent_session_id = $1
                                  and status != all($2::text[]))
                """,
                session_id,
                list(TASK_TERMINAL),
            ):
                return None
            claimed = await conn.fetchval(
                """
                update session
                   set rerun_by = $2, status = 'DONE', closed_reason = 'rerun',
                       updated_at = now()
                 where id = $1 and rerun_by is null and status != 'RUNNING'
                returning id
                """,
                session_id,
                new_session_id,
            )
            if claimed is None:
                return None
            items = await _withdraw_operator_items(conn, session_id)
            proposals = await _withdraw_proposals(conn, session_id)
            if task_id is not None:
                moved = await conn.fetchval(
                    """
                    update task
                       set status = 'ASSIGNED', retry_state = null, outcome = null,
                           terminal_at = null
                     where id = $1 and session_id = $2
                    returning id
                    """,
                    task_id,
                    session_id,
                )
                if moved is None:
                    raise _RerunLost
            if work_item_id is not None:
                moved = await conn.fetchval(
                    """
                    update work_item
                       set state = 'UNPROCESSED', claimed_at = null, terminal_at = null,
                           last_error = null, attempts = 0, not_before = null,
                           payload = (coalesce(payload, '{}'::jsonb) - 'failure_ack')
                                     || '{"rule_exempt": true}'::jsonb
                     where id = $1 and session_id = $2
                       and state not in ('CLAIMED', 'UNPROCESSED')
                    returning id
                    """,
                    work_item_id,
                    session_id,
                )
                if moved is None:
                    raise _RerunLost
        return {"items": items, "proposals": proposals}
    except _RerunLost:
        return None
    finally:
        await conn.close()


class _RerunLost(Exception):
    """Rolls back `claim_rerun`'s link when its task has moved on."""


async def claim_owed_rerun(
    session_id: str | None = None,
    *,
    work_item_id: str | None = None,
) -> dict | None:
    """What this start owes the rerun chain from the session its task or item names
    (`work_item_id` names the item whose run is owed, and its current session is
    read here): `{"rerun_of", "session_id"}`, or None when that session is in no chain.

    At the chain's tail is either an id no row has yet, which is the owed id the old
    session promised (a read), or a row that already ran: an attempt that died on a DOWN
    dependency or a restart, whose work is being started again. Then the chain grows by
    one, which WRITES `rerun_by` on that tail: the old session would otherwise lose
    its task and its email at the next mark."""
    if work_item_id is not None:
        conn = await _conn()
        try:
            session_id = await conn.fetchval(
                "select session_id from work_item where id = $1", work_item_id
            )
        finally:
            await conn.close()
    if not session_id:
        return None
    conn = await _conn()
    try:
        tail = await conn.fetchrow(
            """
            with recursive chain(id, prev, depth) as (
                select $1::text, null::text, 0
                union all
                select s.rerun_by, c.id, c.depth + 1 from session s join chain c on s.id = c.id
                 where s.rerun_by is not null and c.depth < 100
            )
            select id, prev, depth,
                   exists (select 1 from session n where n.id = chain.id) as has_row,
                   (select s.rerun_of from session s where s.id = $1) as first_of
              from chain order by depth desc limit 1
            """,
            session_id,
        )
        if not tail["has_row"]:
            return {"rerun_of": tail["prev"], "session_id": tail["id"]}
        if tail["depth"] == 0 and tail["first_of"] is None:
            return None
        next_id = "sess_" + uuid.uuid4().hex[:12]
        await conn.execute(
            "update session set rerun_by = $2, updated_at = now() "
            "where id = $1 and rerun_by is null",
            tail["id"],
            next_id,
        )
        return {"rerun_of": tail["id"], "session_id": next_id}
    finally:
        await conn.close()


async def rerun_waiting_on(session_id: str) -> str | None:
    """The session that names this id as its re-run, while this id has no row yet."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            "select s.id from session s where s.rerun_by = $1 "
            "and not exists (select 1 from session n where n.id = $1)",
            session_id,
        )
    finally:
        await conn.close()


async def session_has_live_children(session_id: str) -> bool:
    """Whether a task this session assigned has not reached a terminal state."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            "select exists (select 1 from task where parent_session_id = $1 "
            "and status != all($2::text[]))",
            session_id,
            list(TASK_TERMINAL),
        )
    finally:
        await conn.close()


async def session_has_landing_proposal(session_id: str) -> bool:
    """Whether a decided proposal of this session is still on its way to the world."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            "select exists (select 1 from proposal where session_id = $1 "
            "and status = any($2::text[]))",
            session_id,
            list(LANDING_PROPOSAL_STATUSES),
        )
    finally:
        await conn.close()


# --- retryable task runs (outage equivalence, slice 4) ------------------------
#
# A task whose run died on a TRANSIENT dependency failure is never terminal
# FAILED: it returns to ASSIGNED — its pre-run status, same agent, same
# instructions — carrying the retry bookkeeping, and a fresh run IS the
# unit-level replay the doctrine promises.


async def park_task_retry(task_id: str, retry_state: dict, hint: str | None = None) -> bool:
    """Return a task to ASSIGNED carrying its retry bookkeeping.

    Guarded against a terminal task: a run that raised after the task was
    already resolved (a late failure on a DONE task) must not resurrect it.
    `outcome` carries the operator-visible hint — the Task Board renders it
    today as the task's result, so a queued-for-retry task explains itself with
    no new wire field. It is cleared again by `claim_task_retry`.
    """
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update task
               set status = 'ASSIGNED',
                   retry_state = $2::jsonb,
                   outcome = $3
             where id = $1
               and status != all($4::text[])
            """,
            task_id,
            json.dumps(retry_state),
            hint,
            list(TASK_TERMINAL),
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def claim_task_retry(task_id: str) -> dict | None:
    """Atomically claim a retry-parked task: ASSIGNED-with-retry_state →
    IN_PROGRESS, returning the whole row, or None if it is not parked (someone
    else claimed it). The flip IS the lock — the same SQL idiom as
    `claim_parked_resume` / `claim_proposal_retry`, so two sweeps racing re-run
    the task exactly once.

    The returned row carries the retry_state that was claimed; the ROW in the
    database no longer does, because the retry it describes is now in flight.
    That is why the state comes from a CTE rather than from `returning`:
    `returning` yields the NEW tuple, so it would hand every caller the null it
    just wrote and the attempt count would reset to zero on every claim —
    retrying forever, which is the one thing the limit exists to prevent. The
    CTE reads the statement's snapshot (the OLD value) while the UPDATE's own
    `retry_state is not null` predicate, re-checked under the row lock, is
    still what makes the flip the lock.
    """
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            with prev as (
                select id, retry_state from task where id = $1
            )
            update task
               set status = 'IN_PROGRESS',
                   retry_state = null,
                   outcome = null,
                   started_at = coalesce(started_at, now())
              from prev
             where task.id = prev.id
               and task.status = 'ASSIGNED'
               and task.retry_state is not null
            returning task.id, task.title, task.instructions, task.agent_id,
                      task.status, task.session_id, task.parent_session_id,
                      task.outcome, task.recommendation, task.created_at,
                      task.started_at, task.terminal_at,
                      prev.retry_state as retry_state
            """,
            task_id,
        )
        return _task_row(row) if row else None
    finally:
        await conn.close()


async def tasks_awaiting_retry(due_only: bool = True) -> list[dict]:
    """Retry-parked tasks, oldest park first — the resume sweep's worklist.

    `due_only` applies the backoff: a task whose `retry_state.not_before` has
    not elapsed is not offered yet. Like the ledger's `not_before` predicate
    this is SQL, not a Python filter, so the sweep can't hand a racing caller a
    task it is about to skip.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select * from task
             where status = 'ASSIGNED' and retry_state is not null
               and (not $1 or coalesce(retry_state ->> 'not_before', '')  = ''
                    or (retry_state ->> 'not_before')::timestamptz <= now())
             order by coalesce((retry_state ->> 'parked_at')::timestamptz,
                               created_at)
            """,
            due_only,
        )
        return [_task_row(r) for r in rows]
    finally:
        await conn.close()


def _task_row(row) -> dict:
    """jsonb comes back from asyncpg as a string — decode the recommendation
    (and the retry state) so every caller sees a dict, the same treatment
    run_state gets.

    `stopped` rides along wherever the query joined the session: the cockpit
    hand-declares its interfaces over these payloads, so a board that had to
    fetch each session separately to learn a task was stopped would simply
    never render the badge. Derived, never stored — the session's status is the
    truth and this cannot drift from it.
    """
    d = dict(row)
    for k in ("recommendation", "retry_state"):
        v = d.get(k)
        if isinstance(v, str):
            d[k] = json.loads(v)
    if "session_status" in d:
        d["stopped"] = d["session_status"] == "STOPPED"
    if "refusal_count" in d:
        # Only the board's list query joins the refusals; null = never refused.
        n = d.pop("refusal_count")
        reason, at = d.pop("refusal_reason"), d.pop("refusal_at")
        d["refusals"] = (
            {"count": n, "latest_reason": reason, "latest_at": at.isoformat()} if n else None
        )
    return d


async def task_for_session(session_id: str) -> dict | None:
    """The task this session ran. A re-run session keeps its task through the
    rerun chain (old -> `rerun_by` -> `task.session_id`): the row names only the
    newest run, and there is no second link column to drift from it."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            _rerun_chain("select $1::text")
            + " select * from task where session_id in (select id from chain) limit 1",
            session_id,
        )
        return _task_row(row) if row else None
    finally:
        await conn.close()


async def get_task(task_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select t.*, s.status as session_status from task t "
            "left join session s on s.id = t.session_id where t.id = $1",
            task_id,
        )
        return _task_row(row) if row else None
    finally:
        await conn.close()


async def list_tasks(
    status: str | None = None, limit: int = 100, agent_id: str | None = None
) -> list[dict]:
    """Every OPEN task, plus the newest `limit` terminal ones. The cap is for
    the Done column only (2026-09-13): a flat `limit 100` over everything
    dropped 40 REVIEW tasks from yesterday off the board behind today's
    churn, and an open task the operator cannot see cannot be cancelled."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            with recent_terminal as (
                select id from task where status = any($4::text[])
                order by created_at desc limit $2
            )
            select t.*, s.status as session_status,
                   r.refusal_count, r.refusal_reason, r.refusal_at
              from task t left join session s on s.id = t.session_id
              left join (
                    -- The refusal mark: one grouped pass over task.refused
                    -- events, joined by ref_id (the parent task) - not a
                    -- query per card.
                    select ref_id,
                           count(*) as refusal_count,
                           (array_agg(payload ->> 'reason' order by id desc))[1]
                               as refusal_reason,
                           max(created_at) as refusal_at
                      from audit_event where kind = 'task.refused'
                     group by ref_id
              ) r on r.ref_id = t.id
            where ($1::text is null or t.status = $1)
              and ($3::text is null or t.agent_id = $3)
              and (t.status <> all($4::text[]) or t.id in (select id from recent_terminal))
            order by t.created_at desc
            """,
            status,
            limit,
            agent_id,
            list(TASK_TERMINAL),
        )
        return [_task_row(r) for r in rows]
    finally:
        await conn.close()


async def tasks_orphaned_at_startup() -> list[dict]:
    """Plain-ASSIGNED tasks (no retry_state) with an agent — a run that was
    queued but never got to `task.started` before the process died, oldest
    first. Startup-sweep worklist ONLY (`api/app.py` lifespan): the in-memory
    task queue is empty by definition right after a restart, so any row still
    sitting here is genuinely orphaned, not merely "queued and waiting its
    turn" (a periodic sweep could not tell those apart).

    Deliberately excludes ASSIGNED-with-retry_state (owned by
    `orchestration.retry_parked_task`'s own atomic claim, `claim_task_retry`)
    and NEW/unassigned tasks (never started, not this sweep's job)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from task where status = 'ASSIGNED' and retry_state is null "
            "and agent_id is not null order by created_at"
        )
        return [_task_row(r) for r in rows]
    finally:
        await conn.close()


async def park_sessionless_in_progress_tasks() -> list[dict]:
    """Land tasks the process died on BETWEEN `start_task(id, None)` and the
    session actually being created — IN_PROGRESS with `session_id is null`.

    Startup-only, same by-construction argument as `tasks_orphaned_at_startup`:
    nothing in a fresh process can be mid-run yet, so a sessionless IN_PROGRESS
    row is genuinely orphaned. It is invisible to every OTHER landing: the
    session-orphan sweep matches on session_id (null never matches), the
    ASSIGNED sweep excludes IN_PROGRESS, and `_land_run_failure` only fires on
    an in-process exception a hard kill never raises. Found live 2026-08-25 —
    a restart in that window left a task stuck on the board forever. A re-run
    that dies in the same window still names its old session, whose `rerun_by`
    gives it away, and keeps that link so its restart keeps the promised id.

    Re-run, never FAILED (epic-outage-doctrine story 5): the same `restart`
    retry park a killed task run gets (`park_orphaned_sessions` (b)), due now."""
    state = _restart_task_retry_state(datetime.now(UTC))
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            update task
               set status = 'ASSIGNED', retry_state = $1::jsonb,
                   outcome = 'queued for re-run (process restarted before its session existed)'
             where status = 'IN_PROGRESS'
               and (session_id is null or exists (
                     select 1 from session s
                      where s.id = task.session_id and s.rerun_by is not null))
            returning *
            """,
            json.dumps(state),
        )
        return [_task_row(r) for r in rows]
    finally:
        await conn.close()


async def park_interrupted_executions() -> list[dict]:
    """Proposals a dead process left EXECUTING — STARTUP ONLY: nothing executes
    in a process that has not started. Parked RETRY_PENDING with
    `retry_state.interrupted = true`, MERGED into the stored cursor
    (`_interrupted_state`): the Executor writes `completed_results` and
    `next_action_index` around every action of every execution, a first one
    included (DL-218), so the known-complete prefix is kept and the one action
    that may or may not have landed is named (`in_flight_index`,
    `in_flight_capability`, `interrupted_action`). Only a row with no
    retry_state at all — killed before its first cursor write — is seeded at
    action 0 with nothing complete, and the approver its decision event
    recorded. Where no in-flight marker was written (killed between one
    action's completion and the next one's start, or a row from before the
    cursor), the next action is named as the uncertain one: it is the next to
    run either way.

    INTERIM, by the operator's decision of 2026-10-27: an interrupted proposal
    waits for the operator (retry-now or dismiss); no sweep re-runs it, because
    the action that was in flight may or may not have landed. The desired end
    state is RECONCILIATION — the Executor's record of the in-flight action is
    enough to ask the service (was the Jira issue created?) and resume past it
    or re-run it with no operator click. Not built here (deferred work).

    Returns `{id, session_id, agent_id, retry_state}` per proposal."""
    now = datetime.now(UTC).isoformat()
    out: list[dict] = []
    conn = await _conn()
    try:
        async with conn.transaction():
            rows = await conn.fetch(
                "select id, session_id, agent_id, actions, retry_state "
                "from proposal where status = 'EXECUTING' for update"
            )
            for r in rows:
                actions = r["actions"]
                actions = json.loads(actions) if isinstance(actions, str) else (actions or [])
                prior = r["retry_state"]
                prior = json.loads(prior) if isinstance(prior, str) else prior
                state = await _interrupted_state(
                    conn,
                    r["id"],
                    actions,
                    prior,
                    now=now,
                    last_error="execution interrupted by a process restart",
                )
                await conn.execute(
                    "update proposal set status = 'RETRY_PENDING', "
                    "retry_state = $2::jsonb where id = $1",
                    r["id"],
                    json.dumps(state),
                )
                out.append(
                    {
                        "id": r["id"],
                        "session_id": r["session_id"],
                        "agent_id": r["agent_id"],
                        "retry_state": state,
                    }
                )
        return out
    finally:
        await conn.close()


async def tasks_with_title_prefix(prefix: str) -> list[dict]:
    """Every task (any status) whose title starts with `prefix`, with its
    instructions — how autodiscovery bootstraps a credential's snapshot from
    the add-tasks of passes that predate the snapshot."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select id, status, instructions from task where title like $1 || '%' "
            "order by created_at",
            prefix,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def count_nonterminal_tasks_with_title_prefix(prefix: str) -> int:
    """Count of non-terminal (ASSIGNED/IN_PROGRESS/REVIEW) tasks whose title
    starts with `prefix` — the litellm.discovery generation guard's read: a
    still-open task from an earlier autodiscovery pass means the current
    pass must task nothing new for that slice (see `heartbeat.actions.
    _litellm_discovery`)."""
    conn = await _conn()
    try:
        return await conn.fetchval(
            "select count(*) from task where status != all($2::text[]) and title like $1 || '%'",
            prefix,
            list(TASK_TERMINAL),
        )
    finally:
        await conn.close()


async def set_task_recommendation(task_id: str, recommendation: dict) -> None:
    """Store the orchestrator's routing recommendation (D7, advisory only)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update task set recommendation = $2::jsonb where id = $1",
            task_id,
            json.dumps(recommendation),
        )
    finally:
        await conn.close()


async def task_counts() -> dict:
    conn = await _conn()
    try:
        rows = await conn.fetch("select status, count(*) as n from task group by status")
        return {r["status"]: r["n"] for r in rows}
    finally:
        await conn.close()


async def link_operator_item_discussion(item_id: str, session_id: str) -> None:
    """Tier 3: record which clarification conversation an item opened."""
    conn = await _conn()
    try:
        await conn.execute(
            "update operator_item set discussion_session_id = $2 where id = $1",
            item_id,
            session_id,
        )
    finally:
        await conn.close()


async def get_operator_item_by_discussion(session_id: str) -> dict | None:
    """The item a clarification conversation belongs to — how a concluding
    discussion finds the task it is unblocking."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select * from operator_item where discussion_session_id = $1", session_id
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def list_open_discussions() -> list[dict]:
    """Every OPEN item that opened a clarification conversation, carrying the
    discussion session's current state beside it — what `discussion.sweep`
    reads.

    One query, not two, because the classifier needs the item's stall stamps AND
    when the lane last moved AND its transcript (to read who spoke last), and a
    per-item follow-up read would be a query per open discussion every tick.

    Deliberately unfiltered by age: "too quiet" is the classifier's judgement
    (`runtime/discussions.py`), which is pure and unit-tested without a
    database. Pushing the hours into SQL here would put the rule in two places.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select i.*,
                   s.updated_at as session_updated_at,
                   s.status     as session_status,
                   s.run_state  as session_run_state
              from operator_item i
              join session s on s.id = i.discussion_session_id
             where i.status = 'OPEN'
               and i.discussion_session_id is not null
             order by s.updated_at
            """
        )
        out = []
        for r in rows:
            row = dict(r)
            rs = row.get("session_run_state")
            row["session_run_state"] = json.loads(rs) if isinstance(rs, str) else rs
            out.append(row)
        return out
    finally:
        await conn.close()


async def mark_discussion_stalled(item_id: str) -> None:
    """S1 flagged. Current state, not history: "this lane was already flagged
    during THIS quiet window" — the classifier compares it against the session's
    updated_at, so a lane that moves and goes quiet again flags again."""
    conn = await _conn()
    try:
        await conn.execute("update operator_item set stalled_at = now() where id = $1", item_id)
    finally:
        await conn.close()


async def mark_discussion_nudged(item_id: str) -> None:
    """S2 nudged. Counted separately from `stalled_at` on purpose: a lane nudged
    as S2 that then flips to S1 must still be flagged."""
    conn = await _conn()
    try:
        await conn.execute("update operator_item set nudged_at = now() where id = $1", item_id)
    finally:
        await conn.close()


# --- Skills Library ----------------------------------------------------------
# Curated subject knowledge as governed data. Versioning mirrors `charter`: one
# CURRENT row per (skill, doc_key) enforced by a partial unique index, history
# immutable, a revert is a NEW version carrying old content.


async def create_skill(skill_id: str, title: str, summary: str) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into skill (id, title, summary) values ($1, $2, $3)
            on conflict (id) do update set title = $2, summary = $3
            """,
            skill_id,
            title,
            summary,
        )
    finally:
        await conn.close()


async def list_skills(include_retired: bool = False) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select s.*,
                   (select count(*) from skill_doc d
                     where d.skill_id = s.id and d.is_current and d.kind = 'reference')
                       as reference_count,
                   -- Mirrors `get_skill_route`'s holder set EXACTLY, because the
                   -- catalog row and the detail pane show the operator the same
                   -- number and must never disagree about it. Three predicates,
                   -- each load-bearing: `a.role <> ''` is roster membership
                   -- (D24 — plain `upsert_agent` registrations, including piles
                   -- of throwaway test agents, are NOT the roster, and
                   -- `list_agents` excludes them); `g.revoked_at is null` is an
                   -- active grant (revocation is a timestamp, never a delete);
                   -- and `s.status = 'ACTIVE'` matches `list_agent_skills`,
                   -- which drops grants on a retired skill, so a retired skill
                   -- reports 0 holders here just as it does there.
                   (select count(*) from agent_skill_grant g
                     join agent a on a.id = g.agent_id
                    where g.skill_id = s.id
                      and g.revoked_at is null
                      and a.role <> ''
                      and s.status = 'ACTIVE') as holder_count
              from skill s
             where ($1 or s.status = 'ACTIVE')
             order by s.id
            """,
            include_retired,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def get_skill(skill_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from skill where id = $1", skill_id)
        return dict(row) if row else None
    finally:
        await conn.close()


class StaleSkillDoc(Exception):
    """`add_skill_doc` refused: the CURRENT version of the document is not the
    one a correction was applied to. The Executor turns it into its typed
    world-moved verdict (`executor._skill_doc_moved`)."""

    def __init__(self, skill_id: str, doc_key: str, expected: int, actual: int):
        super().__init__(f"{skill_id}/{doc_key} is at v{actual}, not v{expected}")
        self.skill_id, self.doc_key = skill_id, doc_key
        self.expected, self.actual = expected, actual


async def add_skill_doc(
    skill_id: str,
    doc_key: str,
    kind: str,
    title: str,
    content: str,
    *,
    source_url: str | None = None,
    describes: str | None = None,
    captured_at=None,
    added_by: str = "operator",
    bundled_release: str | None = None,
    bundled_path: str | None = None,
    bundled_hash: str | None = None,
    bundled_text: str | None = None,
    expected_version: int | None = None,
) -> dict:
    """Add a NEW version of one document, superseding the prior current one.

    `expected_version` (a correction's `base_version`, DL-215) makes the write
    refuse with `StaleSkillDoc` when the CURRENT version of the key (0 when it
    has none) is not that one — checked inside the transaction, with the
    current row locked, so two approvals cannot both pass the Executor's
    pre-check and land on top of each other.

    Supersede-then-insert runs in a transaction: the partial unique index makes a
    half-applied version impossible rather than merely unlikely. Chunks are
    rebuilt here too, so `skill_chunk` can never describe a version that is no
    longer current.

    The three `bundled_*` values are provenance for a version posted from a
    bundled file: they come together or not at all (a hash without its release
    and path, or the reverse, is a caller's bug and raises). Given a hash, the
    `skill_bundled_text` row for it is inserted if absent in the SAME
    transaction as the version, so no version ever names a hash the library
    cannot resolve. The row holds `content`, which is why the hash must be of
    the stored content (`importer.bundled_text_hash`); a hand post passes none.

    `bundled_text` is for the one version whose content is not the bundled text:
    a keep-mine posts the library's content with the target's provenance, so the
    base moves to the target's text while the content stays. It takes a hash, and
    a hash that is not this text's raises before any write.
    """
    given = (bundled_release, bundled_path, bundled_hash)
    if any(v is not None for v in given) and not all(v is not None for v in given):
        raise ValueError(
            "bundled_release, bundled_path and bundled_hash are given together or not at all"
        )
    _require_bundled_text_hash(bundled_hash, bundled_text)

    conn = await _conn()
    try:
        async with conn.transaction():
            if expected_version is not None:
                # Lock the current row first (a concurrent writer waits here),
                # then read the version from a FRESH statement that does not
                # depend on that row surviving: the loser of a race finds the
                # row it waited on no longer current (the locked select returns
                # nothing), and the newest version is what it lost to — never
                # "v0", which would read as deleted.
                locked = await conn.fetchval(
                    """
                    select version from skill_doc
                     where skill_id = $1 and doc_key = $2 and is_current
                     for update
                    """,
                    skill_id,
                    doc_key,
                )
                current = locked
                if current is None:
                    current = (
                        await conn.fetchval(
                            "select max(version) from skill_doc"
                            " where skill_id = $1 and doc_key = $2",
                            skill_id,
                            doc_key,
                        )
                        or 0
                    )
                    # No current row and nothing newer than the base: the key
                    # was RETIRED, which is not the base either.
                    if current == expected_version:
                        current = 0
                if current != expected_version:
                    raise StaleSkillDoc(skill_id, doc_key, expected_version, current)
            row = await _insert_skill_doc(
                conn,
                skill_id,
                doc_key,
                kind,
                title,
                content,
                source_url=source_url,
                describes=describes,
                captured_at=captured_at,
                added_by=added_by,
                bundled_release=bundled_release,
                bundled_path=bundled_path,
                bundled_hash=bundled_hash,
                bundled_text=bundled_text,
            )
        return dict(row)
    finally:
        await conn.close()


def _require_bundled_text_hash(bundled_hash: str | None, bundled_text: str | None) -> None:
    if bundled_text is None:
        return
    from central_command.skills.importer import bundled_text_hash

    if bundled_hash != bundled_text_hash(bundled_text):
        raise ValueError(f"bundled_hash {bundled_hash!r} is not the hash of the bundled text given")


async def _insert_skill_doc(
    conn,
    skill_id: str,
    doc_key: str,
    kind: str,
    title: str,
    content: str,
    *,
    source_url,
    describes,
    captured_at,
    added_by,
    bundled_release,
    bundled_path,
    bundled_hash,
    bundled_text,
):
    """The version, its supersede, its bundled text and its chunks, on the
    caller's connection and inside the caller's transaction."""
    from central_command.skills.chunking import split_markdown

    prior = await conn.fetchval(
        """
        select max(version) from skill_doc
         where skill_id = $1 and doc_key = $2
        """,
        skill_id,
        doc_key,
    )
    version = (prior or 0) + 1
    await conn.execute(
        """
        update skill_doc set is_current = false
         where skill_id = $1 and doc_key = $2 and is_current
        """,
        skill_id,
        doc_key,
    )
    doc_id = f"doc_{uuid.uuid4().hex[:12]}"
    row = await conn.fetchrow(
        """
        insert into skill_doc
            (id, skill_id, doc_key, kind, title, content, version,
             source_url, describes, captured_at, added_by,
             bundled_release, bundled_path, bundled_hash)
        values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)
        returning *
        """,
        doc_id,
        skill_id,
        doc_key,
        kind,
        title,
        content,
        version,
        source_url,
        describes,
        captured_at,
        added_by,
        bundled_release,
        bundled_path,
        bundled_hash,
    )
    if bundled_hash is not None:
        await conn.execute(
            """
            insert into skill_bundled_text (hash, content, first_seen_release)
            values ($1, $2, $3)
            on conflict (hash) do nothing
            """,
            bundled_hash,
            content if bundled_text is None else bundled_text,
            bundled_release,
        )
    # Only reference docs are searchable — guidance arrives in context
    # whole when the capability loads, so indexing it would return the
    # agent text it is already reading.
    if kind == "reference":
        for ord_, chunk in enumerate(split_markdown(content)):
            await conn.execute(
                "insert into skill_chunk (doc_id, ord, content) values ($1, $2, $3)",
                doc_id,
                ord_,
                chunk,
            )
    return row


async def list_skill_docs_added_by(added_by: str, limit: int = 200) -> list[dict]:
    """Every skill document version written under `added_by` (`agent:<id>` for
    one the Executor wrote from that agent's approved proposal), newest first,
    WITHOUT the content (a list row, not a reader), joined to its skill's title
    and status. Includes superseded versions — each was a decision."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select d.id, d.skill_id, s.title as skill_title, s.status as skill_status,
                      d.doc_key, d.kind, d.title, d.version, d.is_current,
                      d.describes, d.created_at, d.retired_at
                 from skill_doc d join skill s on s.id = d.skill_id
                where d.added_by = $1
                order by d.created_at desc, d.id
                limit $2""",
            added_by,
            limit,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def list_skill_docs(
    skill_id: str,
    current_only: bool = True,
    include_retired: bool = False,
) -> list[dict]:
    """`include_retired` adds, for each doc_key with NO current version, its
    newest row (which carries `retired_at`) — the operator's click-target for
    a retired doc's history. The runtime never passes it: delivery and search
    stay current-only, which is what makes a retire invisible to new sessions.
    """
    conn = await _conn()
    try:
        if include_retired:
            rows = await conn.fetch(
                """
                select distinct on (doc_key) * from skill_doc
                 where skill_id = $1
                 order by doc_key, is_current desc, version desc
                """,
                skill_id,
            )
            return sorted(
                (dict(r) for r in rows),
                key=lambda d: (d["kind"], d["doc_key"]),
            )
        rows = await conn.fetch(
            """
            select * from skill_doc
             where skill_id = $1 and ($2 = false or is_current)
             order by kind, doc_key, version desc
            """,
            skill_id,
            current_only,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def skill_review_library() -> dict:
    """What the release comparison (`skills/refresh.py`) reads about the whole
    library, from one snapshot: `skills` {id: status}; `docs` {(skill, doc_key):
    the current row, or the newest one when the key is retired}; `provenance`
    {(skill, doc_key): the newest row carrying a bundled_hash — the stored base —
    with `bundled_text` from `skill_bundled_text`, None if that row is missing}."""
    conn = await _conn()
    try:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            skills = await conn.fetch("select id, status from skill")
            docs = await conn.fetch(
                """
                select distinct on (skill_id, doc_key)
                       skill_id, doc_key, kind, is_current, content
                  from skill_doc
                 order by skill_id, doc_key, is_current desc, version desc
                """
            )
            provenance = await conn.fetch(
                """
                select distinct on (d.skill_id, d.doc_key)
                       d.skill_id, d.doc_key, d.bundled_hash, d.bundled_path,
                       t.content as bundled_text
                  from skill_doc d
                  left join skill_bundled_text t on t.hash = d.bundled_hash
                 where d.bundled_hash is not null
                 order by d.skill_id, d.doc_key, d.version desc
                """
            )
        return {
            "skills": {r["id"]: r["status"] for r in skills},
            "docs": {(r["skill_id"], r["doc_key"]): dict(r) for r in docs},
            "provenance": {(r["skill_id"], r["doc_key"]): dict(r) for r in provenance},
        }
    finally:
        await conn.close()


class SkillDocFlagClosed(ValueError):
    """No open flag for the doc: nothing waits on the operator there."""


async def skill_doc_flags_seen() -> set[tuple]:
    """Every flag ever written, open or decided, as (skill_id, doc_key, change,
    base_hash, release_hash): what the release comparison has already put in
    front of the operator, so the same release text over the same base is never
    flagged twice (DL-232)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select skill_id, doc_key, change, base_hash, release_hash from skill_doc_flag"
        )
        return {tuple(r) for r in rows}
    finally:
        await conn.close()


async def list_open_skill_doc_flags() -> list[dict]:
    """The open flags, the newest per doc, each with the library's text now
    (`ours`, None when the doc is retired here) and what the release ships
    (`release_text`, None when the release removed it)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select distinct on (f.skill_id, f.doc_key)
                   f.*, d.kind,
                   case when d.is_current then d.content end as ours,
                   t.content as release_text
              from skill_doc_flag f
              left join lateral (
                    select kind, content, is_current from skill_doc
                     where skill_id = f.skill_id and doc_key = f.doc_key
                     order by is_current desc, version desc limit 1
              ) d on true
              left join skill_bundled_text t on t.hash = f.release_hash
             where f.decision is null
             order by f.skill_id, f.doc_key, f.flagged_at desc
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def apply_bundled_skill_doc(
    skill_id: str,
    doc_key: str,
    *,
    ours_hash: str | None,
    post: dict | None = None,
    retire_reason: str | None = None,
    skill: dict | None = None,
    flag: dict | None = None,
    decision: str | None = None,
) -> dict:
    """One bundled doc's write, in ONE transaction: what the release comparison
    does to a doc (`skills/refresh.py`), or what the operator decided on its flag.

    `post` is a new version's fields (a `content` of None keeps the current
    version's content, which records a new base under an edit the library
    keeps; a `title` or `kind` of None keeps the doc's own); `retire_reason`
    retires the doc; `skill` {title, summary, follow, default_agents} creates a
    skill the library lacks, and retitles an existing one only when `follow` is
    set; `flag` {release, change, bundled_path, base_hash, release_hash} writes
    the flag for the operator; `decision` closes every open flag of the doc and
    raises `SkillDocFlagClosed` when none is open.

    Before a post or a retirement, the library's current text is checked
    against `ours_hash` under a row lock, so an edit that landed after the
    caller read the library is never overwritten: a mismatch raises
    `ValueError` and changes nothing; so does a skill the operator retired.
    Returns {doc, retired, created_skill, grants}.
    """
    if post is not None and post.get("bundled_hash") is not None:
        _require_bundled_text_hash(post["bundled_hash"], post["bundled_text"])
    from central_command.skills.importer import bundled_text_hash

    conn = await _conn()
    try:
        async with conn.transaction():
            if decision is not None:
                open_flags = await conn.fetch(
                    """
                    select release from skill_doc_flag
                     where skill_id = $1 and doc_key = $2 and decision is null
                     for update
                    """,
                    skill_id,
                    doc_key,
                )
                if not open_flags:
                    raise SkillDocFlagClosed(f"{skill_id}/{doc_key} has no open flag")

            out = {"doc": None, "retired": None, "created_skill": False, "grants": None}
            current = None
            if post is not None or retire_reason is not None or flag is not None:
                status = await conn.fetchval("select status from skill where id = $1", skill_id)
                if status == "RETIRED" and (post is not None or retire_reason is not None):
                    raise ValueError(f"the skill {skill_id} is retired")
                current = await conn.fetchval(
                    """
                    select content from skill_doc
                     where skill_id = $1 and doc_key = $2 and is_current for update
                    """,
                    skill_id,
                    doc_key,
                )
                ours = bundled_text_hash(current) if current is not None else None
                if ours != ours_hash:
                    raise ValueError(
                        f"the library text of {skill_id}/{doc_key} changed while this ran; "
                        "nothing was written"
                    )

            if skill is not None:
                created = await conn.fetchval(
                    """
                    insert into skill (id, title, summary) values ($1, $2, $3)
                    on conflict (id) do nothing returning id
                    """,
                    skill_id,
                    skill["title"],
                    skill["summary"],
                )
                if created is not None:
                    out["created_skill"] = True
                    out["grants"] = await _seed_skill_grants(
                        conn,
                        skill_id,
                        skill["default_agents"],
                        "seed:skill",
                    )
                elif skill["follow"]:
                    await conn.execute(
                        "update skill set title = $2, summary = $3 where id = $1",
                        skill_id,
                        skill["title"],
                        skill["summary"],
                    )

            if post is not None:
                newest = await conn.fetchrow(
                    """
                    select kind, title, source_url, describes from skill_doc
                     where skill_id = $1 and doc_key = $2
                     order by is_current desc, version desc limit 1
                    """,
                    skill_id,
                    doc_key,
                )
                kind = post.get("kind") or (newest["kind"] if newest else None)
                if kind is None:
                    raise ValueError(
                        f"{skill_id}/{doc_key}: no kind for a doc the library never held"
                    )
                content = post["content"] if post["content"] is not None else current
                if content is None:
                    raise ValueError(f"{skill_id}/{doc_key}: no text to keep")
                doc = await _insert_skill_doc(
                    conn,
                    skill_id,
                    doc_key,
                    kind,
                    post.get("title") or (newest["title"] if newest else doc_key),
                    content,
                    source_url=newest["source_url"] if newest else None,
                    describes=newest["describes"] if newest else None,
                    captured_at=post.get("captured_at"),
                    added_by=post["added_by"],
                    bundled_release=post.get("bundled_release"),
                    bundled_path=post.get("bundled_path"),
                    bundled_hash=post.get("bundled_hash"),
                    bundled_text=post.get("bundled_text"),
                )
                out["doc"] = dict(doc)
            if retire_reason is not None:
                retired = await _retire_skill_doc(conn, skill_id, doc_key, retire_reason)
                out["retired"] = dict(retired) if retired else None
            if flag is not None:
                await conn.execute(
                    """
                    insert into skill_doc_flag
                        (skill_id, doc_key, release, change, bundled_path, base_hash, release_hash)
                    values ($1, $2, $3, $4, $5, $6, $7)
                    on conflict (skill_id, doc_key, release) do nothing
                    """,
                    skill_id,
                    doc_key,
                    flag["release"],
                    flag["change"],
                    flag["bundled_path"],
                    flag["base_hash"],
                    flag["release_hash"],
                )
            if decision is not None:
                await conn.execute(
                    """
                    update skill_doc_flag set decision = $3, decided_at = now()
                     where skill_id = $1 and doc_key = $2 and decision is null
                    """,
                    skill_id,
                    doc_key,
                    decision,
                )
        return out
    finally:
        await conn.close()


async def retire_skill_doc(skill_id: str, doc_key: str, reason: str) -> dict | None:
    """End a doc_key: stamp the current version retired and drop its search
    chunks, so new sessions can neither load nor find it. Every version row
    stays — in-flight sessions already hold the text in their message history,
    and the operator's history view keeps working. Returns the retired row,
    or None when the key has no current version (unknown or already retired).

    Re-importing the same doc_key later simply creates version N+1 as current
    again — "retire then refresh" and "supersede" converge on purpose.
    """
    conn = await _conn()
    try:
        async with conn.transaction():
            row = await _retire_skill_doc(conn, skill_id, doc_key, reason)
        return dict(row) if row else None
    finally:
        await conn.close()


async def _retire_skill_doc(conn, skill_id: str, doc_key: str, reason: str):
    row = await conn.fetchrow(
        """
        update skill_doc
           set is_current = false, retired_at = now(), retired_reason = $3
         where skill_id = $1 and doc_key = $2 and is_current
        returning *
        """,
        skill_id,
        doc_key,
        reason,
    )
    if row is not None:
        await conn.execute("delete from skill_chunk where doc_id = $1", row["id"])
    return row


async def get_skill_doc(doc_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from skill_doc where id = $1", doc_id)
        return dict(row) if row else None
    finally:
        await conn.close()


async def skill_doc_history(skill_id: str, doc_key: str) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select * from skill_doc
             where skill_id = $1 and doc_key = $2
             order by version desc
            """,
            skill_id,
            doc_key,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def retire_skill(skill_id: str, reason: str) -> bool:
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update skill set status = 'RETIRED', retired_reason = $2, retired_at = now()
             where id = $1 and status = 'ACTIVE'
            """,
            skill_id,
            reason,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def reactivate_skill(skill_id: str) -> bool:
    """Bring a retired skill back, mirroring `reactivate_agent`.

    Grants are NOT touched here, because retirement never touched them: the
    `agent_skill_grant` rows survive a retirement with `revoked_at` still null,
    and what hid them was the `s.status = 'ACTIVE'` predicate in
    `list_agent_skills` (and the matching one in `list_skills`'s `holder_count`
    subselect). Flipping the status back therefore restores every previous
    holder — nothing needs re-granting.

    `and status = 'RETIRED'` makes the False return mean exactly one thing:
    nothing moved. An unknown id and an already-active skill both land there,
    which is what the route turns into its 409.
    """
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update skill
               set status = 'ACTIVE', retired_reason = null, retired_at = null
             where id = $1 and status = 'RETIRED'
            """,
            skill_id,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def grant_skill(agent_id: str, skill_id: str, granted_by: str = "operator") -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into agent_skill_grant (agent_id, skill_id, granted_by)
            values ($1, $2, $3)
            on conflict (agent_id, skill_id) do update
              set revoked_at = null, revoked_reason = null,
                  granted_by = $3, granted_at = now()
            """,
            agent_id,
            skill_id,
            granted_by,
        )
    finally:
        await conn.close()


async def seed_skill_grants(
    skill_id: str,
    agent_ids: list[str],
    granted_by: str = "seed:skill",
) -> dict:
    """Grant `skill_id` to each listed agent, CREATE-ONLY.

    A row that exists in ANY state blocks the grant: an active one is already
    done, and a revoked one is the operator's decision, which an idempotent
    seed must never undo (`grant_skill` deliberately clears `revoked_at`; this
    function never calls it). An id that is not an ACTIVE roster member
    (`role <> ''`) is reported, not an error — a default list names agents a
    given instance may not have hired.
    Returns {"applied": [...], "skipped": [...], "unknown": [...]}.
    """
    conn = await _conn()
    try:
        return await _seed_skill_grants(conn, skill_id, agent_ids, granted_by)
    finally:
        await conn.close()


async def _seed_skill_grants(conn, skill_id: str, agent_ids: list[str], granted_by: str) -> dict:
    out: dict[str, list[str]] = {"applied": [], "skipped": [], "unknown": []}
    for agent_id in dict.fromkeys(agent_ids):
        on_roster = await conn.fetchval(
            "select 1 from agent where id = $1 and role <> '' and status = 'ACTIVE'",
            agent_id,
        )
        if not on_roster:
            out["unknown"].append(agent_id)
            continue
        result = await conn.execute(
            """
            insert into agent_skill_grant (agent_id, skill_id, granted_by)
            values ($1, $2, $3)
            on conflict (agent_id, skill_id) do nothing
            """,
            agent_id,
            skill_id,
            granted_by,
        )
        out["applied" if result.endswith(" 1") else "skipped"].append(agent_id)
    return out


async def revoke_skill(agent_id: str, skill_id: str, reason: str) -> bool:
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent_skill_grant set revoked_at = now(), revoked_reason = $3
             where agent_id = $1 and skill_id = $2 and revoked_at is null
            """,
            agent_id,
            skill_id,
            reason,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def list_agent_skills(agent_id: str, include_revoked: bool = False) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select g.*, s.title, s.summary, s.status,
                   -- Mirrors `runtime.skills.capabilities_for`'s skip condition
                   -- EXACTLY, because it is the same claim computed twice and
                   -- the Agents page's Skills panel renders it as "delivered"
                   -- or "not delivered". That function reads
                   -- `list_skill_docs(skill_id)` — whose `current_only` default
                   -- is `is_current` and nothing else — then takes the first
                   -- doc with `kind == 'guidance'`, and offers the agent NO
                   -- capability at all when there is none. So: two predicates,
                   -- `is_current` and `kind = 'guidance'`, and deliberately no
                   -- third. Not `doc_key = 'guidance'` (the key is a slug, the
                   -- kind is the contract, and `add_skill_doc` lets a new
                   -- version change the kind under the same key); not
                   -- `s.status = 'ACTIVE'` (retirement is a separate reason for
                   -- non-delivery, shown as its own state — folding it in here
                   -- would report a documented skill as undocumented).
                   -- `tests/test_agent_skills_panel.py` holds the two sides
                   -- together against the live runtime.
                   exists (select 1 from skill_doc d
                            where d.skill_id = s.id
                              and d.is_current
                              and d.kind = 'guidance') as has_guidance,
                   -- Same shape as `list_skills`'s count, so the number the
                   -- panel shows is the number the catalog shows.
                   (select count(*) from skill_doc d
                     where d.skill_id = s.id and d.is_current and d.kind = 'reference')
                       as reference_count
              from agent_skill_grant g
              join skill s on s.id = g.skill_id
             where g.agent_id = $1
               and ($2 or (g.revoked_at is null and s.status = 'ACTIVE'))
             order by g.skill_id
            """,
            agent_id,
            include_revoked,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


_SKILL_CHUNK_SEARCH = """
    select c.content, c.ord,
           d.doc_key, d.title, d.source_url, d.describes, d.captured_at,
           ts_rank(c.tsv, {q}) as rank
      from skill_chunk c
      join skill_doc d on d.id = c.doc_id
     where d.skill_id = $1
       and d.is_current
       and d.kind = 'reference'
       and c.tsv @@ {q}
     order by rank desc, d.doc_key, c.ord
     limit $3
"""

# `websearch_to_tsquery` joins bare terms with `&`, so a natural-language query
# needs EVERY lexeme present in one ~2000-char chunk. Measured on the live
# index: 'defer_loading' returns 14 hits; the same term plus four ordinary
# English words returns 0. That is what made 3 of 5 conceptual searches come
# back "no matching passage" on the library's first live outing — not FTS being
# unsuited to conceptual queries, but AND over a long query.
#
# The `::text` round-trip is how a tsquery's operators are rewritten without
# re-parsing the user's words: the text form is `'a' & 'b'`, and only the
# top-level conjunctions become `|`. Phrase operators (`<->`, from quoted
# input) render as their own token and survive untouched.
#
# NEGATION IS THE EXCEPTION, so it is excluded rather than glossed over:
# `-unwanted` renders as `!'unwant'`, and OR-ing that in would match every
# chunk that merely lacks the word — the fallback would return noise ranked
# above nothing. A query carrying `!` therefore keeps its AND form, i.e. gets
# no fallback at all and still returns the honest empty result.
_ANY_TERM = """
    case when position('!' in websearch_to_tsquery('english', $2)::text) > 0
         then websearch_to_tsquery('english', $2)
         else replace(websearch_to_tsquery('english', $2)::text, ' & ', ' | ')::tsquery
    end
"""


async def search_skill_chunks(skill_id: str, query: str, limit: int = 50) -> list[dict]:
    """Full-text search over ONE skill's current reference documents.

    `websearch_to_tsquery` is used rather than `plainto_tsquery` because it
    tolerates the way a model actually phrases a lookup (quotes, `or`, `-term`)
    instead of erroring on it.

    Two passes: ALL terms first, and if that finds nothing, ANY term ranked by
    `ts_rank`. The strict pass keeps precision where precision is available;
    the fallback exists because the alternative is telling the agent a subject
    is undocumented when the library documents it — three best partial matches
    beat "nothing here", and the agent can see the passages and judge.

    Postgres FTS rather than embeddings, deliberately: the work deployment target
    is air-gapped, and Graphiti's OpenAI embedding call is already one of the few
    off-box dependencies. If retrieval quality disappoints, an embedding index
    goes behind THIS function without touching a caller.
    """
    # Clamp raised from 10 to 500: sized to the deployment ceiling
    # (n_ctx=262144, no output cap), not a small-context guess. Still clamped
    # (not removed) because this backs a full-text index scan, not a plain
    # bound on text a model reads — an unbounded caller-supplied limit here
    # is a query-cost knob, not a context-budget one.
    limit = max(1, min(int(limit), 500))
    conn = await _conn()
    try:
        rows = await conn.fetch(
            _SKILL_CHUNK_SEARCH.format(q="websearch_to_tsquery('english', $2)"),
            skill_id,
            query,
            limit,
        )
        if not rows:
            rows = await conn.fetch(
                _SKILL_CHUNK_SEARCH.format(q=_ANY_TERM),
                skill_id,
                query,
                limit,
            )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


# --- sandbox copy-in grants (sandbox slice 1, D-sandbox) ---------------------
# Same shape as agent_grant on purpose (revoke-as-timestamp, operator-
# attributed): this is what makes copy-in "operator-granted", not "agent-
# chosen path". The sandbox-runner never reads this table — it has no DB
# access at all, by design; runtime/tools.py checks it before calling
# sandbox_copy_in.


async def list_sandbox_sources(agent_id: str) -> list[dict]:
    """Every `agent_sandbox_source` row for one agent, revoked included —
    callers filter on `revoked_at`, matching the `list_grants` convention."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select agent_id, source_path, granted_by, granted_at, revoked_at
            from agent_sandbox_source where agent_id = $1
            order by granted_at
            """,
            agent_id,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def grant_sandbox_source(
    agent_id: str, source_path: str, granted_by: str = "operator"
) -> None:
    """Grant (or re-grant a revoked) copy-in source, mirroring `grant_pack`."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into agent_sandbox_source (agent_id, source_path, granted_by)
            values ($1, $2, $3)
            on conflict (agent_id, source_path) do update
                set revoked_at = null, granted_by = excluded.granted_by,
                    granted_at = now()
            """,
            agent_id,
            source_path,
            granted_by,
        )
    finally:
        await conn.close()


async def revoke_sandbox_source(agent_id: str, source_path: str) -> bool:
    """Revoke = timestamp the row, never delete it, mirroring `revoke_pack`."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent_sandbox_source
            set revoked_at = now()
            where agent_id = $1 and source_path = $2 and revoked_at is null
            """,
            agent_id,
            source_path,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def upsert_mcp_server_synced(server_id: str, created_by: str) -> None:
    """Sandbox slice 2: the ONLY writer of `mcp_server` rows so far — called by
    the mcp.sync_source Executor handler after a successful commit. Insert as
    'synced' the first time; a later sync of the same server just moves an
    already-synced row's status back to 'synced' (idempotent, no history
    kept per-status — the git log is the history)."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into mcp_server (id, status, created_by)
            values ($1, 'synced', $2)
            on conflict (id) do update set status = 'synced'
            """,
            server_id,
            created_by,
        )
    finally:
        await conn.close()


async def get_mcp_server(server_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from mcp_server where id = $1", server_id)
        return dict(row) if row else None
    finally:
        await conn.close()


async def list_mcp_servers() -> list[dict]:
    """Every mcp_server row (sandbox slice 5's operator view). No prior slice
    needed a list-all — only get_mcp_server(id) by the state machine."""
    conn = await _conn()
    try:
        rows = await conn.fetch("select * from mcp_server order by created_at")
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def mark_mcp_server_built(server_id: str, image_ref: str, digest: str) -> None:
    """Sandbox slice 3: mcp.build_image's write, after the image is built,
    imported into containerd, and its presence verified. Unconditional set
    (not `on conflict`) — the row already exists (build's precondition is a
    prior 'synced'-or-later row), so this is a plain state-machine advance."""
    conn = await _conn()
    try:
        await conn.execute(
            "update mcp_server set status = 'built', image_ref = $2, digest = $3 where id = $1",
            server_id,
            image_ref,
            digest,
        )
    finally:
        await conn.close()


async def mark_mcp_server_deployed(server_id: str, namespace: str) -> None:
    """Sandbox slice 3: mcp.server_deploy's write, after `kubectl apply` and a
    successful rollout. Same idiom as mark_mcp_server_built."""
    conn = await _conn()
    try:
        await conn.execute(
            "update mcp_server set status = 'deployed', namespace = $2 where id = $1",
            server_id,
            namespace,
        )
    finally:
        await conn.close()


async def mark_mcp_server_retired(server_id: str) -> None:
    """mcp.server_remove's write, after k8s teardown and litellm deregistration
    both complete (or were skipped idempotently). Same idiom as
    mark_mcp_server_built/deployed/registered (unconditional set)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update mcp_server set status = 'retired', retired_at = now() where id = $1",
            server_id,
        )
    finally:
        await conn.close()


async def mark_mcp_server_registered(server_id: str, litellm_id: str) -> None:
    """Sandbox slice 4: litellm.register_mcp_server's write, after the proxy
    accepts the registration. `litellm_alias` stores LiteLLM's own generated
    server_id (a uuid) — the LiteLLM-SIDE HANDLE deregistration will need,
    despite the column's name: the naming convention on OUR side is that
    `server_name`/`alias` sent to the proxy are both `server_id`, so this
    column is the only place the proxy's own id is recorded. Same idiom as
    mark_mcp_server_built/deployed (unconditional set; precondition is a
    prior 'deployed'-or-later row)."""
    conn = await _conn()
    try:
        await conn.execute(
            "update mcp_server set status = 'registered', litellm_alias = $2 where id = $1",
            server_id,
            litellm_id,
        )
    finally:
        await conn.close()


async def insert_mcp_server_registered_by_url(
    server_id: str,
    *,
    url: str,
    transport: str,
    display_name: str,
    description: str,
    litellm_id: str | None,
    created_by: str,
) -> bool:
    """`mcp.server_register`'s write (DL-233), after the proxy accepted the
    registration: one new row, born 'registered' with source 'url'. An id names
    one server for good, so an id already in the table (any status, either
    source) is never overwritten: False then, and the caller fails loudly.
    `litellm_alias` holds the proxy's own server id, as for a pipeline row."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            insert into mcp_server
                (id, status, source, url, transport, display_name, description,
                 litellm_alias, created_by)
            values ($1, 'registered', 'url', $2, $3, $4, $5, $6, $7)
            on conflict (id) do nothing
            """,
            server_id,
            url,
            transport,
            display_name,
            description or "",
            litellm_id,
            created_by,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


# --- MCP tool grants (sandbox slice 5) ---------------------------------------
# mcp_tool carries the DEFAULT gate per (server_id, tool_name), discovered at
# registration time; agent_mcp_gate_override is the operator's per-agent
# widen/narrow, written ONLY by the operator API routes (never a propose
# path) — its existence IS the explicit buy-in the governance doctrine
# requires. Both mirror agent_grant's revoke-as-timestamp shape.


async def upsert_mcp_tools(server_id: str, tools: list[dict]) -> None:
    """Insert/update the tools a server exposes (name + description only).
    `default_gate` is deliberately OMITTED from the update clause: a
    re-discovery (the server's tool catalog changed) must never silently
    re-gate a tool the operator already ungated — only a first INSERT sets
    the conservative default. `tools` items are {'name': ..., 'description':
    ...}; missing/empty description is stored as ''."""
    if not tools:
        return
    conn = await _conn()
    try:
        async with conn.transaction():
            for t in tools:
                name = t.get("name")
                if not name:
                    continue
                await conn.execute(
                    """
                    insert into mcp_tool (server_id, tool_name, description)
                    values ($1, $2, $3)
                    on conflict (server_id, tool_name) do update
                        set description = excluded.description
                    """,
                    server_id,
                    name,
                    t.get("description") or "",
                )
    finally:
        await conn.close()


async def list_mcp_tools(server_id: str | None = None) -> list[dict]:
    """Every `mcp_tool` row, optionally scoped to one server."""
    conn = await _conn()
    try:
        if server_id is None:
            rows = await conn.fetch(
                "select server_id, tool_name, default_gate, description "
                "from mcp_tool order by server_id, tool_name"
            )
        else:
            rows = await conn.fetch(
                "select server_id, tool_name, default_gate, description "
                "from mcp_tool where server_id = $1 order by tool_name",
                server_id,
            )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def set_mcp_tool_default_gate(server_id: str, tool_name: str, gate: str) -> bool:
    conn = await _conn()
    try:
        result = await conn.execute(
            "update mcp_tool set default_gate = $3 where server_id = $1 and tool_name = $2",
            server_id,
            tool_name,
            gate,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def set_agent_mcp_gate_override(
    agent_id: str,
    server_id: str,
    tool_name: str,
    gate: str,
    granted_by: str = "operator",
) -> None:
    """Upsert an operator override — re-granting after a revoke REACTIVATES the
    row (fresh granted_at, revoked_at cleared), mirroring `grant_pack`."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into agent_mcp_gate_override
                (agent_id, server_id, tool_name, gate, granted_by)
            values ($1, $2, $3, $4, $5)
            on conflict (agent_id, server_id, tool_name) do update
                set gate = excluded.gate, granted_by = excluded.granted_by,
                    granted_at = now(), revoked_at = null
            """,
            agent_id,
            server_id,
            tool_name,
            gate,
            granted_by,
        )
    finally:
        await conn.close()


async def revoke_agent_mcp_gate_override(agent_id: str, server_id: str, tool_name: str) -> bool:
    """Revoke = timestamp the row, never delete — the default_gate takes back
    over once revoked_at is set (see `effective_mcp_gates`)."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent_mcp_gate_override set revoked_at = now()
            where agent_id = $1 and server_id = $2 and tool_name = $3
              and revoked_at is null
            """,
            agent_id,
            server_id,
            tool_name,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def list_agent_mcp_overrides(agent_id: str) -> list[dict]:
    """Every override row for one agent, revoked included — same convention as
    `list_grants`/`list_sandbox_sources`."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select agent_id, server_id, tool_name, gate, granted_by, granted_at, revoked_at
            from agent_mcp_gate_override where agent_id = $1
            order by granted_at
            """,
            agent_id,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def list_active_mcp_overrides() -> list[dict]:
    """Every UNREVOKED override across agents — the server view's "who
    deviates from the default" list. Revoked rows stay out (they are history,
    read per agent through `list_agent_mcp_overrides`)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select agent_id, server_id, tool_name, gate, granted_at
            from agent_mcp_gate_override where revoked_at is null
            order by server_id, tool_name, agent_id
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def list_mcp_server_holders() -> dict[str, list[str]]:
    """server_id -> the agents holding an UNREVOKED `mcp:<server_id>` grant:
    the agents a default-gate change on that server reaches (those without an
    override of their own on the tool)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select substr(pack, 5) as server_id, agent_id
            from agent_grant
            where pack like 'mcp:%' and revoked_at is null
            order by pack, agent_id
            """
        )
        out: dict[str, list[str]] = {}
        for r in rows:
            out.setdefault(r["server_id"], []).append(r["agent_id"])
        return out
    finally:
        await conn.close()


# --- gate overrides (epic-gate-overrides, FR-4) -------------------------------
# The operator's per-agent relaxation of a capability's default gate. Read by
# `gateway/overrides.resolve`; a row is never deleted or edited in place
# (revoke = timestamp; a scope change is a revoke plus a new row). The writer's
# one caller is `gateway/overrides.author`, reached only from the operator's
# REST route and cockpit RPC (a source walk in tests/test_gate_overrides.py
# pins it); no agent path writes a row.


_OVERRIDE_COLS = """id, agent_id, capability, scope, gate, granted_by, granted_at,
                    revoked_at, revoked_reason, shadow_runs,
                    acknowledged_irreversible_at"""


def _override_row(row) -> dict:
    d = dict(row)
    if isinstance(d.get("scope"), str):
        d["scope"] = json.loads(d["scope"])
    return d


async def create_gate_override(
    agent_id: str,
    capability: str,
    *,
    scope: dict | None = None,
    granted_by: str = "operator",
    shadow_runs: int | None = None,
    acknowledged_irreversible: bool = False,
) -> dict:
    """Insert a new override row (always a NEW id — never an upsert, so a
    re-grant after a revoke is a second row and the first keeps its history).

    The shadow period is COPIED onto the row here (safeguard 3): `shadow_runs`
    is the setting `gate_override_shadow_runs` when omitted, floored for a
    class that requires acknowledgement, so a later change to the setting never
    alters an override already authored."""
    from central_command.gateway.capabilities import effective_shadow_runs

    if shadow_runs is None:
        shadow_runs = settings.gate_override_shadow_runs
    shadow_runs = effective_shadow_runs(capability, shadow_runs)
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            insert into agent_gate_override
                (id, agent_id, capability, scope, granted_by, shadow_runs,
                 acknowledged_irreversible_at)
            values ($1, $2, $3, $4::jsonb, $5, $6,
                    case when $7 then now() end)
            returning {_OVERRIDE_COLS}
            """,
            f"govr_{uuid.uuid4().hex[:12]}",
            agent_id,
            capability,
            json.dumps(scope or {}),
            granted_by,
            shadow_runs,
            acknowledged_irreversible,
        )
        return _override_row(row)
    finally:
        await conn.close()


async def revoke_gate_override(override_id: str, reason: str | None = None) -> bool:
    """Revoke = timestamp the row, never delete it. False if it was already
    revoked or does not exist."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update agent_gate_override
               set revoked_at = now(), revoked_reason = $2
             where id = $1 and revoked_at is null
            """,
            override_id,
            reason,
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def live_gate_overrides(agent_id: str, capability: str) -> list[dict]:
    """The unrevoked overrides of one agent on one capability, oldest first."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select {_OVERRIDE_COLS} from agent_gate_override
             where agent_id = $1 and capability = $2 and revoked_at is null
             order by granted_at, id
            """,
            agent_id,
            capability,
        )
        return [_override_row(r) for r in rows]
    finally:
        await conn.close()


async def list_gate_overrides(
    agent_id: str | None = None,
    capability: str | None = None,
) -> list[dict]:
    """Every override row of one agent or on one capability, revoked included
    (the history is the record), oldest first."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select {_OVERRIDE_COLS} from agent_gate_override
             where ($1::text is null or agent_id = $1)
               and ($2::text is null or capability = $2)
             order by granted_at, id
            """,
            agent_id,
            capability,
        )
        return [_override_row(r) for r in rows]
    finally:
        await conn.close()


async def override_match_candidates(
    agent_id: str,
    capability: str,
    granted_at,
    revoked_at=None,
) -> list[dict]:
    """The proposals an override of `agent_id` on `capability` may have
    matched while it was unrevoked: drafted by the agent, created after the
    grant (and before the revoke), carrying an action of the capability, not a
    redraft or a follow-on (never evaluated). Any status. The caller applies
    the scope — the same window `shadow_approval_candidates` narrows to the
    operator's approvals."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select p.id, p.session_id, p.actions, p.created_at
              from proposal p
             where p.agent_id = $1
               and p.created_at > $3
               and ($4::timestamptz is null or p.created_at < $4)
               and coalesce(p.override_eval ->> 'reason', '') not in ('redraft', 'follow_on')
               and exists (select 1 from jsonb_array_elements(p.actions) a
                            where split_part(a ->> 'capability', '@', 1) = $2)
             order by p.created_at, p.id
            """,
            agent_id,
            capability,
            granted_at,
            revoked_at,
        )
        out = []
        for r in rows:
            d = dict(r)
            if isinstance(d.get("actions"), str):
                d["actions"] = json.loads(d["actions"])
            out.append(d)
        return out
    finally:
        await conn.close()


async def get_gate_override(override_id: str) -> dict | None:
    """One override row by id, revoked or not — the pre-check and the
    Executor's backstop re-read it fresh at decision and execution time."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"select {_OVERRIDE_COLS} from agent_gate_override where id = $1",
            override_id,
        )
        return _override_row(row) if row else None
    finally:
        await conn.close()


async def shadow_approval_candidates(
    agent_id: str,
    capability: str,
    granted_at,
) -> list[dict]:
    """The proposals that may count as one shadow approval for an override of
    `agent_id` on `capability` granted at `granted_at` — the pinned window,
    computed from the proposal rows alone (no counter column): drafted by the
    agent, CREATED after the grant, EXECUTED with a human approver (an
    override's, the auditor's or `system`'s approval never counts), carrying an
    action of the capability, and not a redraft or a follow-on (parked
    unevaluated, so not an ordinary proposal). A rejected, dismissed or
    withdrawn proposal never reaches EXECUTED. The caller applies the scope."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select p.id, p.session_id, p.actions, p.override_eval
              from proposal p
             where p.agent_id = $1 and p.status = 'EXECUTED'
               and p.created_at > $3
               and p.provenance ->> 'approver' like 'human:%'
               and coalesce(p.override_eval ->> 'reason', '') not in ('redraft', 'follow_on')
               and exists (select 1 from jsonb_array_elements(p.actions) a
                            where split_part(a ->> 'capability', '@', 1) = $2)
             order by p.created_at, p.id
            """,
            agent_id,
            capability,
            granted_at,
        )
        out = []
        for r in rows:
            d = dict(r)
            for k in ("actions", "override_eval"):
                if isinstance(d.get(k), str):
                    d[k] = json.loads(d[k])
            out.append(d)
        return out
    finally:
        await conn.close()


async def count_events(kind: str, ref_id: str) -> int:
    """How many events of `kind` the log holds for `ref_id` (the once-only
    check for an event that must be emitted a single time)."""
    conn = await _conn()
    try:
        return int(
            await conn.fetchval(
                "select count(*) from audit_event where kind = $1 and ref_id = $2",
                kind,
                ref_id,
            )
        )
    finally:
        await conn.close()


async def session_has_operator_note(session_id: str) -> bool:
    """Does a work item of this session carry the operator's reopen note?
    The same test `unaudited_bulk_proposal_ids` makes for the auditor's hold."""
    conn = await _conn()
    try:
        return bool(
            await conn.fetchval(
                """
            select exists (select 1 from work_item w
                            where w.session_id = $1 and w.payload ? 'operator_note')
            """,
                session_id,
            )
        )
    finally:
        await conn.close()


async def record_override_eval(proposal_id: str, record: dict) -> bool:
    """Write a proposal's override evaluation ONCE: compare-and-set where null.
    False means another caller already recorded one — that caller owns the
    decision, and this one must do nothing."""
    conn = await _conn()
    try:
        result = await conn.execute(
            """
            update proposal set override_eval = $2::jsonb
             where id = $1 and override_eval is null
            """,
            proposal_id,
            json.dumps(record),
        )
        return result.endswith(" 1")
    finally:
        await conn.close()


async def amend_override_eval(proposal_id: str, record: dict) -> None:
    """Correct a recorded `decided` evaluation whose decision could not be
    carried out (the operator claimed the proposal first, or the approval
    crashed) — the record must say the override did NOT decide it."""
    conn = await _conn()
    try:
        await conn.execute(
            "update proposal set override_eval = $2::jsonb where id = $1",
            proposal_id,
            json.dumps(record),
        )
    finally:
        await conn.close()


async def override_sweep_candidates() -> list[str]:
    """The proposals the startup override sweep may evaluate, oldest first:
    unresolved (AWAITING_HUMAN, `override_eval` null), created after the
    granted_at of a LIVE override of their drafter — so an item the operator
    could already see before the override existed is never even looked at —
    and in a session that is no longer RUNNING, so a caller that has not
    finished its bookkeeping is never raced (a proposal whose session row is
    missing counts as not running). `resolve()` re-applies every rule."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select p.id from proposal p
              left join session s on s.id = p.session_id
             where p.status = 'AWAITING_HUMAN' and p.override_eval is null
               and s.status is distinct from 'RUNNING'
               and exists (select 1 from agent_gate_override o
                            where o.agent_id = p.agent_id
                              and o.revoked_at is null
                              and p.created_at > o.granted_at)
             order by p.created_at, p.id
            """
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


async def get_app_setting(key: str, default: dict | list) -> dict | list:
    """Small key/value settings store (see schema.sql's app_setting). Absent
    row = default — settings persist only once an operator actually sets one."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select value from app_setting where key = $1",
            key,
        )
        return json.loads(row["value"]) if row else default
    finally:
        await conn.close()


async def set_app_setting(key: str, value: dict) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into app_setting (key, value, updated_at)
            values ($1, $2::jsonb, now())
            on conflict (key) do update
                set value = $2::jsonb, updated_at = now()
            """,
            key,
            json.dumps(value),
        )
    finally:
        await conn.close()


async def effective_mcp_gates(agent_id: str) -> dict[tuple[str, str], str]:
    """The gate that actually applies, per (server_id, tool_name), for this
    agent: an unrevoked operator override wins over `mcp_tool.default_gate`.
    Every server's tools appear (even with no override), so callers never need
    to fall back to a second lookup."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select t.server_id, t.tool_name,
                   coalesce(o.gate, t.default_gate) as gate
            from mcp_tool t
            left join agent_mcp_gate_override o
                on o.server_id = t.server_id and o.tool_name = t.tool_name
               and o.agent_id = $1 and o.revoked_at is null
            """,
            agent_id,
        )
        return {(r["server_id"], r["tool_name"]): r["gate"] for r in rows}
    finally:
        await conn.close()


# --- graph verification worklist (2026-08-19 spec) ------------------------------
# One row per approved graph.add_episode, written by the Executor at execute
# time. The graph-verify-sweep is the only PENDING consumer; the operator
# routes decide AWAITING_OPERATOR rows. Statuses are documented on the table
# in schema.sql.


def _graph_verification_row(row) -> dict:
    d = dict(row)
    for key in ("mechanical", "delta"):
        v = d.get(key)
        if isinstance(v, str):
            d[key] = json.loads(v)
    return d


async def create_graph_verification(
    *,
    proposal_id: str,
    episode_name: str,
    group_id: str,
    scope: str,
    marker: str,
    remediation_of: str | None = None,
) -> dict:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into graph_verification
                (id, proposal_id, episode_name, group_id, scope, marker,
                 remediation_of)
            values ($1, $2, $3, $4, $5, $6, $7)
            returning *
            """,
            str(uuid.uuid4()),
            proposal_id,
            episode_name,
            group_id,
            scope,
            marker,
            remediation_of,
        )
        return _graph_verification_row(row)
    finally:
        await conn.close()


async def graph_verification_for_proposal(proposal_id: str) -> dict | None:
    """The verification row a proposal already produced — the once-per-proposal
    guard for the curation re-check (one curation proposal may carry several
    actions; the first to execute creates the re-check, the rest find it)."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            "select * from graph_verification where proposal_id = $1 limit 1",
            proposal_id,
        )
        return _graph_verification_row(row) if row else None
    finally:
        await conn.close()


async def due_graph_verifications(settle_minutes: int, limit: int = 20) -> list[dict]:
    """PENDING rows past the settle delay. Whether a row is READY is no
    longer inferred from its age: the sweep reads the row's ingest job
    (`ingest_job_for_verification`) and waits while it is QUEUED/RUNNING."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select * from graph_verification
             where status = 'PENDING'
               and created_at < now() - make_interval(mins => $1)
             order by created_at
             limit $2
            """,
            settle_minutes,
            limit,
        )
        return [_graph_verification_row(r) for r in rows]
    finally:
        await conn.close()


async def finish_graph_verification(
    verification_id: str,
    *,
    status: str,
    episode_uuid: str | None = None,
    mechanical: dict | None = None,
    delta: dict | None = None,
    verdict: str | None = None,
    verdict_rationale: str | None = None,
    has_invalidations: bool = False,
    closed_by: str | None = None,
) -> bool:
    """The sweep's one writer: audit results + the transition out of PENDING.
    `closed_by` set means a terminal close (active-mode auto-verify) and stamps
    `closed_at`; otherwise the row parks AWAITING_OPERATOR."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update graph_verification
               set status = $2, episode_uuid = $3,
                   mechanical = $4::jsonb, delta = $5::jsonb,
                   verdict = $6, verdict_rationale = $7,
                   has_invalidations = $8,
                   closed_by = $9,
                   closed_at = case when $9::text is null then null else now() end
             where id = $1 and status = 'PENDING'
            """,
            verification_id,
            status,
            episode_uuid,
            json.dumps(mechanical) if mechanical is not None else None,
            json.dumps(delta) if delta is not None else None,
            verdict,
            verdict_rationale,
            has_invalidations,
            closed_by,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def close_graph_verification(
    verification_id: str, *, status: str, closed_by: str, problem_note: str | None = None
) -> bool:
    """The operator's decision on a parked row. Status-guarded like
    `confirm_dismissal`: only AWAITING_OPERATOR rows close this way."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update graph_verification
               set status = $2, closed_by = $3, problem_note = $4, closed_at = now()
             where id = $1 and status = 'AWAITING_OPERATOR'
            """,
            verification_id,
            status,
            closed_by,
            problem_note,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def get_graph_verification(verification_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from graph_verification where id = $1", verification_id)
        return _graph_verification_row(row) if row else None
    finally:
        await conn.close()


async def list_graph_verifications(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = await _conn()
    try:
        if status:
            rows = await conn.fetch(
                """select * from graph_verification where status = $1
                   order by created_at desc limit $2""",
                status,
                limit,
            )
        else:
            rows = await conn.fetch(
                "select * from graph_verification order by created_at desc limit $1",
                limit,
            )
        return [_graph_verification_row(r) for r in rows]
    finally:
        await conn.close()


# --- the durable graph ingest queue (design record 2026-10-04, D5) -------------
async def count_running_ingest_jobs() -> int:
    """How many ingest jobs are mid-flight: `graph_reembed run` waits on them."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchval("select count(*) from graph_ingest_job where status = 'RUNNING'")


# One `graph_ingest_job` per approved episode. The Executor writes it in the
# same transaction as the verification row; `integrations/graphiti_ingest.py`
# is its only consumer. Statuses are documented on the table in schema.sql.

# Serialises claims across processes. The worker also holds a session lease
# (graphiti_ingest.INGEST_LEASE_KEY), so in practice one process claims; this
# keeps the head-of-group read and the RUNNING flip atomic regardless.
_INGEST_CLAIM_LOCK = 0x67760004


def _ingest_job_row(row) -> dict:
    d = dict(row)
    for key in ("payload", "result"):
        v = d.get(key)
        if isinstance(v, str):
            d[key] = json.loads(v)
    return d


async def create_graph_verification_with_job(
    *,
    proposal_id: str,
    episode_name: str,
    group_id: str,
    scope: str,
    marker: str,
    payload: dict,
) -> tuple[dict, dict]:
    """The Executor's `graph.add_episode`: the verification row and the ingest
    job, in ONE transaction — there is no state in which an approved episode
    has a verification row the queue does not know about, or a job no
    verification row will audit."""
    conn = await _conn()
    try:
        async with conn.transaction():
            ver = await conn.fetchrow(
                """
                insert into graph_verification
                    (id, proposal_id, episode_name, group_id, scope, marker)
                values ($1, $2, $3, $4, $5, $6)
                returning *
                """,
                str(uuid.uuid4()),
                proposal_id,
                episode_name,
                group_id,
                scope,
                marker,
            )
            job = await conn.fetchrow(
                """
                insert into graph_ingest_job (verification_id, proposal_id, group_id, payload)
                values ($1, $2, $3, $4::jsonb)
                returning *
                """,
                ver["id"],
                proposal_id,
                group_id,
                json.dumps(payload),
            )
        return _graph_verification_row(ver), _ingest_job_row(job)
    finally:
        await conn.close()


async def create_ingest_job(
    *,
    verification_id: str | None,
    proposal_id: str | None,
    group_id: str,
    payload: dict,
    kind: str = "add_episode",
) -> dict:
    """One job outside the Executor's add-episode transaction: the cutover's
    enqueue for an EXISTING verification row, or an episode deletion
    (`kind='remove_episode'`, no verification row)."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into graph_ingest_job (verification_id, proposal_id, group_id, payload, kind)
            values ($1, $2, $3, $4::jsonb, $5)
            returning *
            """,
            verification_id,
            proposal_id,
            group_id,
            json.dumps(payload),
            kind,
        )
        return _ingest_job_row(row)
    finally:
        await conn.close()


async def claim_ingest_jobs(
    exclude_groups: list[str] | tuple[str, ...] = (),
    kinds: list[str] | tuple[str, ...] | None = None,
) -> list[dict]:
    """Claim the HEAD of every group that can start now, flipping it RUNNING.

    The head of a group is its oldest non-terminal job (QUEUED or RUNNING, by
    id). A group whose head is RUNNING, or QUEUED but backing off
    (`not_before` in the future), yields nothing — later jobs wait behind it:
    strict per-group FIFO. FAILED and DONE are terminal and never block.
    `exclude_groups` are groups this process is already running. `kinds`
    (None = any) claims only heads of those kinds — a head of another kind
    still holds its group, so the order never changes."""
    conn = await _conn()
    try:
        async with conn.transaction():
            await conn.execute("select pg_advisory_xact_lock($1)", _INGEST_CLAIM_LOCK)
            rows = await conn.fetch(
                """
                with heads as (
                    select distinct on (group_id) id, group_id, status, not_before, kind
                      from graph_ingest_job
                     where status in ('QUEUED', 'RUNNING')
                     order by group_id, id
                )
                update graph_ingest_job j
                   set status = 'RUNNING', started_at = now(), attempts = j.attempts + 1,
                       not_before = null
                  from heads h
                 where j.id = h.id
                   and h.status = 'QUEUED'
                   and (h.not_before is null or h.not_before <= now())
                   and not (h.group_id = any($1::text[]))
                   and ($2::text[] is null or h.kind = any($2::text[]))
                returning j.*
                """,
                list(exclude_groups),
                None if kinds is None else list(kinds),
            )
        return sorted((_ingest_job_row(r) for r in rows), key=lambda r: r["id"])
    finally:
        await conn.close()


async def finish_ingest_job(job_id: int, *, episode_uuid: str, result: dict) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update graph_ingest_job
               set status = 'DONE', episode_uuid = $2, result = $3::jsonb,
                   last_error = null, finished_at = now()
             where id = $1 and status = 'RUNNING'
            """,
            job_id,
            episode_uuid,
            json.dumps(result),
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def defer_ingest_job(
    job_id: int,
    *,
    error: str,
    delay_seconds: int,
    dependencies: tuple[str, ...] | list[str] | None = None,
) -> bool:
    """A transient failure: back to QUEUED, not eligible for `delay_seconds`.
    The group waits behind it (strict FIFO). `dependencies` names what the
    failing call needed (`embedder`, `llm`, `graph`); a row with none reads as
    `llm`."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update graph_ingest_job
               set status = 'QUEUED', last_error = $2,
                   not_before = now() + make_interval(secs => $3),
                   dependencies = coalesce($4::jsonb, dependencies)
             where id = $1 and status = 'RUNNING'
            """,
            job_id,
            error,
            float(delay_seconds),
            None if dependencies is None else json.dumps(list(dependencies)),
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def fail_ingest_job(job_id: int, *, error: str) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update graph_ingest_job
               set status = 'FAILED', last_error = $2, finished_at = now()
             where id = $1 and status = 'RUNNING'
            """,
            job_id,
            error,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def requeue_ingest_job(job_id: int) -> bool:
    """Back to QUEUED with no backoff — a job interrupted by shutdown or a
    crash whose episode did NOT land (`recover_ingest_job_done` is the landed
    case). No attempt is refunded: `attempts` counts starts."""
    conn = await _conn()
    try:
        r = await conn.execute(
            "update graph_ingest_job set status = 'QUEUED', not_before = null "
            "where id = $1 and status = 'RUNNING'",
            job_id,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def recover_ingest_job_done(job_id: int, *, episode_uuid: str) -> bool:
    """A RUNNING job whose episode IS in the graph (add_episode writes the
    episode and everything it produced in one transaction, so it landed
    whole): DONE with the uuid the marker found. The node/edge lists are
    unknown on this path — the result says so."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update graph_ingest_job
               set status = 'DONE', episode_uuid = $2,
                   result = '{"recovered": true}'::jsonb, finished_at = now()
             where id = $1 and status = 'RUNNING'
            """,
            job_id,
            episode_uuid,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def running_ingest_jobs() -> list[dict]:
    """Every RUNNING job, with its verification row's marker — the startup
    recovery's worklist (nothing runs in THIS process yet, so each one is an
    orphan of a dead one)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select j.*, v.marker as marker
              from graph_ingest_job j
              left join graph_verification v on v.id = j.verification_id
             where j.status = 'RUNNING'
             order by j.id
            """
        )
        return [_ingest_job_row(r) for r in rows]
    finally:
        await conn.close()


async def ingest_job_for_verification(verification_id: str) -> dict | None:
    """The newest job feeding a verification row, or None (a row from before
    the queue, or a curation re-check, which never has one)."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """select * from graph_ingest_job where verification_id = $1
                order by id desc limit 1""",
            verification_id,
        )
        return _ingest_job_row(row) if row else None
    finally:
        await conn.close()


async def episode_deletion_job(episode_uuid: str) -> dict | None:
    """The DONE deletion job that removed this episode, or None — how the
    verification sweep and the Verify tab tell "deleted on purpose" from
    "extraction produced nothing"."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """select * from graph_ingest_job
                where kind = 'remove_episode' and status = 'DONE'
                  and payload->>'episode_uuid' = $1
                order by id desc limit 1""",
            episode_uuid,
        )
        return _ingest_job_row(row) if row else None
    finally:
        await conn.close()


async def deleted_episode_uuids(episode_uuids: list[str]) -> set[str]:
    """Which of these episodes a DONE deletion job removed."""
    if not episode_uuids:
        return set()
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """select distinct payload->>'episode_uuid' as u from graph_ingest_job
                where kind = 'remove_episode' and status = 'DONE'
                  and payload->>'episode_uuid' = any($1::text[])""",
            list(episode_uuids),
        )
        return {r["u"] for r in rows}
    finally:
        await conn.close()


async def get_ingest_job(job_id: int) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from graph_ingest_job where id = $1", job_id)
        return _ingest_job_row(row) if row else None
    finally:
        await conn.close()


async def pending_verifications_without_job() -> list[dict]:
    """The cutover's candidates: PENDING verification rows that are not a
    curation re-check and have no ingest job, oldest first."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select v.* from graph_verification v
             where v.status = 'PENDING' and v.remediation_of is null
               and not exists (select 1 from graph_ingest_job j where j.verification_id = v.id)
             order by v.created_at
            """
        )
        return [_graph_verification_row(r) for r in rows]
    finally:
        await conn.close()


async def ingest_queue_counts() -> dict[str, int]:
    """`{status: count}` over the whole queue — for the status surfaces."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select status, count(*) as n from graph_ingest_job group by status"
        )
        return {r["status"]: int(r["n"]) for r in rows}
    finally:
        await conn.close()


async def ingest_queue_summary() -> dict:
    """What the Systems page says about the ingest queue: `{"QUEUED": n,
    "RUNNING": n, "FAILED": n, "retry_error": str | None}`.

    `retry_error` is the most recent `last_error` among QUEUED jobs that have
    already been attempted (`attempts > 0`) — a job back in the queue with a
    reason, i.e. a transient failure being retried. A key that is mis-scoped
    answers 403, which is classified transient and retried forever; without
    this the reason lives only on a job row nobody opens."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select status, count(*) as n from graph_ingest_job "
            "where status in ('QUEUED', 'RUNNING', 'FAILED') group by status"
        )
        counts = {r["status"]: int(r["n"]) for r in rows}
        error = await conn.fetchval(
            """
            select last_error from graph_ingest_job
             where status = 'QUEUED' and attempts > 0 and last_error is not null
             order by started_at desc nulls last, id desc
             limit 1
            """
        )
        return {
            "QUEUED": counts.get("QUEUED", 0),
            "RUNNING": counts.get("RUNNING", 0),
            "FAILED": counts.get("FAILED", 0),
            "retry_error": error,
        }
    finally:
        await conn.close()


# --- Sources catalog (slice 1, 2026-08-30) ------------------------------------
# Three tables per docs/superpowers/specs/2026-08-23-sources-catalog-design.md:
# `source` (governed data), `catalog_document`/`catalog_version`/`catalog_location`
# (the lineage inventory a watcher writes), `wiki_claim` untouched here (slice 7).


def _jsonb(v):
    return json.loads(v) if isinstance(v, str) else v


def _source_row(row) -> dict:
    d = dict(row)
    d["config"] = _jsonb(d["config"])
    d["cursor"] = _jsonb(d["cursor"])
    return d


async def upsert_source(id: str, kind: str, name: str, config: dict, enabled: bool = False) -> dict:
    """Insert or update the operator-owned fields — never `cursor`, which is
    the watcher's own progress record, not a lever the operator's edit form
    should be able to clobber."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into source (id, kind, name, config, enabled)
            values ($1, $2, $3, $4::jsonb, $5)
            on conflict (id) do update
              set kind = $2, name = $3, config = $4::jsonb, enabled = $5,
                  updated_at = now()
            returning *
            """,
            id,
            kind,
            name,
            json.dumps(config),
            enabled,
        )
        return _source_row(row)
    finally:
        await conn.close()


async def list_sources() -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch("select * from source order by id")
        return [_source_row(r) for r in rows]
    finally:
        await conn.close()


async def get_source(id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from source where id = $1", id)
        return _source_row(row) if row else None
    finally:
        await conn.close()


async def set_source_enabled(id: str, enabled: bool) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            "update source set enabled = $2, updated_at = now() where id = $1",
            id,
            enabled,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def save_source_cursor(id: str, cursor: dict) -> None:
    conn = await _conn()
    try:
        await conn.execute(
            "update source set cursor = $2::jsonb, updated_at = now() where id = $1",
            id,
            json.dumps(cursor),
        )
    finally:
        await conn.close()


async def record_observation(
    source_id: str,
    lineage_key: str,
    uri: str,
    title: str | None,
    content_hash: str,
    extracted_text: str,
    extractor: str,
    meta: dict,
) -> dict:
    """The walk write path (Decision 4/5), one transaction: find-or-create the
    lineage, version it only when the content hash changed, and upsert the
    location. Returns what changed so the caller (the watcher) can decide
    whether the walk did anything worth an event.

    CROSS-LINEAGE EXACT DEDUPE (Decision 4, slice 3): a would-be NEW lineage
    whose content hash equals the latest version of any existing ACTIVE
    document — across every source — is not a new document at all, it is
    another LOCATION of that one ("the same document circulating as a .docx and
    an exported PDF"). Only when this observation extracted cleanly: an
    empty/failed extraction hashes RAW BYTES, and two different scans that
    happen to share a byte hash are the same FILE, while two that don't are
    invisible to it — neither is evidence about the document, so merging
    lineages on it would be a guess.
    """
    conn = await _conn()
    try:
        async with conn.transaction():
            doc = await conn.fetchrow(
                "select id from catalog_document where source_id = $1 and lineage_key = $2",
                source_id,
                lineage_key,
            )
            if doc is None and (meta or {}).get("extraction") == "ok":
                twin = await conn.fetchval(
                    """
                    select d.id from catalog_document d
                      join catalog_version v on v.document_id = d.id
                     where d.status = 'ACTIVE'
                       and v.content_hash = $1
                       and v.version_no = (select max(v2.version_no)
                                             from catalog_version v2
                                            where v2.document_id = d.id)
                     limit 1
                    """,
                    content_hash,
                )
                if twin is not None:
                    await conn.execute(
                        """
                        insert into catalog_location (id, source_id, document_id, uri)
                        values ($1, $2, $3, $4)
                        on conflict (source_id, uri) do update
                          set document_id = $3, last_seen = now(), missing_at = null
                        """,
                        "loc_" + uuid.uuid4().hex[:12],
                        source_id,
                        twin,
                        uri,
                    )
                    return {
                        "document_id": twin,
                        "version_id": None,
                        "new_lineage": False,
                        "new_version": False,
                        "deduped": True,
                    }

            new_lineage = doc is None
            if doc is None:
                document_id = "doc_" + uuid.uuid4().hex[:12]
                await conn.execute(
                    """
                    insert into catalog_document (id, source_id, lineage_key, title)
                    values ($1, $2, $3, $4)
                    """,
                    document_id,
                    source_id,
                    lineage_key,
                    title,
                )
            else:
                document_id = doc["id"]
                if title:
                    await conn.execute(
                        "update catalog_document set title = $2, updated_at = now() where id = $1",
                        document_id,
                        title,
                    )

            latest = await conn.fetchrow(
                """
                select version_no, content_hash from catalog_version
                 where document_id = $1 order by version_no desc limit 1
                """,
                document_id,
            )
            new_version = latest is None or latest["content_hash"] != content_hash
            version_id = None
            if new_version:
                version_no = (latest["version_no"] + 1) if latest else 1
                version_id = "ver_" + uuid.uuid4().hex[:12]
                await conn.execute(
                    """
                    insert into catalog_version
                        (id, document_id, version_no, content_hash, extracted_text,
                         extractor, meta)
                    values ($1, $2, $3, $4, $5, $6, $7::jsonb)
                    """,
                    version_id,
                    document_id,
                    version_no,
                    content_hash,
                    extracted_text,
                    extractor,
                    json.dumps(meta),
                )

            await conn.execute(
                """
                insert into catalog_location (id, source_id, document_id, uri)
                values ($1, $2, $3, $4)
                on conflict (source_id, uri) do update
                  set document_id = $3, last_seen = now(), missing_at = null
                """,
                "loc_" + uuid.uuid4().hex[:12],
                source_id,
                document_id,
                uri,
            )

        return {
            "document_id": document_id,
            "version_id": version_id,
            "new_lineage": new_lineage,
            "new_version": new_version,
            "deduped": False,
        }
    finally:
        await conn.close()


async def mark_locations_missing(source_id: str, seen_uris: list[str]) -> list[str]:
    """Set `missing_at` on this source's locations NOT among `seen_uris` and
    not already missing. Returns the uris it marked."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            update catalog_location
               set missing_at = now()
             where source_id = $1 and missing_at is null and not (uri = any($2::text[]))
            returning uri
            """,
            source_id,
            seen_uris,
        )
        return [r["uri"] for r in rows]
    finally:
        await conn.close()


async def rescind_document(document_id: str, reason: str, by: str) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update catalog_document
               set status = 'RESCINDED', rescinded_reason = $2, rescinded_by = $3,
                   rescinded_at = now(), updated_at = now()
             where id = $1
            """,
            document_id,
            reason,
            by,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def reinstate_document(document_id: str) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update catalog_document
               set status = 'ACTIVE', rescinded_reason = null, rescinded_by = null,
                   rescinded_at = null, updated_at = now()
             where id = $1
            """,
            document_id,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def set_document_tags(
    document_id: str, tags: list[str], mode: str = "replace"
) -> list[str] | None:
    """Apply a tag edit and return the resulting list (None: no such document).

    `add`/`remove` are read-modify-write, so they hold the row `for update`
    inside one transaction — two concurrent adds must not lose one another's
    tag. Order is preserved and duplicates collapse; a tag is never a delete
    of anything but itself (Decision 9's posture).
    """
    conn = await _conn()
    try:
        async with conn.transaction():
            row = await conn.fetchrow(
                "select tags from catalog_document where id = $1 for update", document_id
            )
            if row is None:
                return None
            current = _jsonb(row["tags"]) or []
            if mode == "add":
                new = list(dict.fromkeys([*current, *tags]))
            elif mode == "remove":
                new = [t for t in current if t not in tags]
            else:
                new = list(dict.fromkeys(tags))
            await conn.execute(
                "update catalog_document set tags = $2::jsonb, updated_at = now() where id = $1",
                document_id,
                json.dumps(new),
            )
        return new
    finally:
        await conn.close()


async def get_catalog_document(document_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow("select * from catalog_document where id = $1", document_id)
        if row is None:
            return None
        d = dict(row)
        d["tags"] = _jsonb(d["tags"])
        return d
    finally:
        await conn.close()


async def list_catalog_documents(source_id: str | None = None) -> list[dict]:
    """One row per lineage, with its latest version number and location counts
    — the shape `GET /api/catalog/documents` renders."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select d.id, d.source_id, d.lineage_key, d.title, d.status,
                   d.rescinded_reason, d.rescinded_at,
                   (select max(v.version_no) from catalog_version v
                     where v.document_id = d.id) as latest_version,
                   (select count(*) from catalog_location l
                     where l.document_id = d.id) as location_count,
                   (select count(*) from catalog_location l
                     where l.document_id = d.id and l.missing_at is not null) as missing_count
              from catalog_document d
             where $1::text is null or d.source_id = $1
             order by d.updated_at desc
            """,
            source_id,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def catalog_document_detail(document_id: str) -> dict | None:
    """One lineage with its version list and locations — what the wiki agent's
    `catalog_get_document` renders. Version rows carry no extracted text: the
    LATEST version's text rides separately (and clipped by the caller), because
    a lineage with twenty versions would otherwise be a token bomb."""
    doc = await get_catalog_document(document_id)
    if doc is None:
        return None
    conn = await _conn()
    try:
        versions = await conn.fetch(
            """
            select id, version_no, content_hash, extractor, seen_at
              from catalog_version where document_id = $1
             order by version_no desc
            """,
            document_id,
        )
        latest_text = await conn.fetchval(
            """
            select extracted_text from catalog_version where document_id = $1
             order by version_no desc limit 1
            """,
            document_id,
        )
        locations = await conn.fetch(
            """
            select uri, first_seen, last_seen, missing_at
              from catalog_location where document_id = $1 order by uri
            """,
            document_id,
        )
    finally:
        await conn.close()
    return {
        **doc,
        "versions": [dict(v) for v in versions],
        "locations": [dict(location) for location in locations],
        "latest_extracted_text": latest_text or "",
    }


# --- enrollment (slice 3/4) ---------------------------------------------------
# A catalog version's work item is keyed on the VERSION id, so enrollment is
# idempotent per version and the anti-join below is the whole backlog query.
# Mechanically disposed versions (autofolded, or skipped for unreadable text)
# are stamped in `meta` and drop out of it — otherwise every sweep would
# re-examine them forever and `remaining` would never reach zero.
CATALOG_ITEM_PREFIX = "<cc-cat-"
CATALOG_ITEM_SUFFIX = "@central_command.local>"


def catalog_message_id(version_id: str) -> str:
    return f"{CATALOG_ITEM_PREFIX}{version_id}{CATALOG_ITEM_SUFFIX}"


# Interpolates the same two constants `catalog_message_id` uses, so the SQL
# and the Python builder can't desync (they were hand-duplicated before this).
_UNENROLLED_VERSION = f"""
               d.status = 'ACTIVE'
           and not (v.meta ? 'autofolded' or v.meta ? 'skipped_enrollment')
           and not exists (
                   select 1 from work_item w
                    where w.message_id = '{CATALOG_ITEM_PREFIX}' || v.id || '{CATALOG_ITEM_SUFFIX}')
"""


def _version_row(row) -> dict:
    d = dict(row)
    d["meta"] = _jsonb(d["meta"])
    return d


async def unenrolled_catalog_versions(source_id: str, limit: int | None = None) -> list[dict]:
    """This source's catalog versions still owed a work item, NEWEST FIRST.

    Newest-first is the governor (Decision 5): an older revision only enrolls
    once everything newer has, so the diff item's newer neighbour is already
    processed by the time the lineage lock lets it run.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select v.id, v.document_id, v.version_no, v.seen_at, v.extracted_text,
                   v.meta, d.title, d.lineage_key, d.source_id,
                   (select max(v2.version_no) from catalog_version v2
                     where v2.document_id = v.document_id) as head_version_no
              from catalog_version v
              join catalog_document d on d.id = v.document_id
             where d.source_id = $1 and {_UNENROLLED_VERSION}
             order by v.seen_at desc, v.version_no desc
             limit $2
            """,
            source_id,
            limit,
        )
        return [_version_row(r) for r in rows]
    finally:
        await conn.close()


async def catalog_sibling_version(document_id: str, version_no: int, *, newer: bool) -> dict | None:
    """The IMMEDIATELY newer (or older) version of the same lineage, or None."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            select id, version_no, seen_at, extracted_text from catalog_version
             where document_id = $1 and version_no {">" if newer else "<"} $2
             order by version_no {"asc" if newer else "desc"}
             limit 1
            """,
            document_id,
            version_no,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def update_version_meta(version_id: str, patch: dict) -> None:
    """Merge keys into a version's `meta` — never a replace: the watcher's own
    extraction record (size, mtime, raw hash) must survive an enrollment stamp."""
    conn = await _conn()
    try:
        await conn.execute(
            "update catalog_version set meta = meta || $2::jsonb where id = $1",
            version_id,
            json.dumps(patch),
        )
    finally:
        await conn.close()


async def catalog_backlog_remaining(source_id: str) -> int:
    conn = await _conn()
    try:
        return await conn.fetchval(
            f"""
            select count(*) from catalog_version v
              join catalog_document d on d.id = v.document_id
             where d.source_id = $1 and {_UNENROLLED_VERSION}
            """,
            source_id,
        )
    finally:
        await conn.close()


async def catalog_overview(source_id: str | None = None) -> dict:
    """Counts for the walk summary and the future Sources panel."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            select
                (select count(*) from catalog_document d
                  where $1::text is null or d.source_id = $1) as documents,
                (select count(*) from catalog_document d
                  where d.status = 'RESCINDED'
                    and ($1::text is null or d.source_id = $1)) as rescinded,
                (select count(*) from catalog_version v
                  join catalog_document d on d.id = v.document_id
                 where $1::text is null or d.source_id = $1) as versions,
                (select count(*) from catalog_location l
                 where $1::text is null or l.source_id = $1) as locations,
                (select count(*) from catalog_location l
                 where l.missing_at is not null
                   and ($1::text is null or l.source_id = $1)) as missing,
                (select count(*) from catalog_version v
                  join catalog_document d on d.id = v.document_id
                 where ($1::text is null or d.source_id = $1)
                   and {_UNENROLLED_VERSION}) as unenrolled
            """,
            source_id,
        )
        return dict(row)
    finally:
        await conn.close()


async def count_work_items_by_state(kind: str) -> dict:
    """Ledger census for one work-item kind — the Sources panel's counts for
    the email feed, which is a synthesized source row with no catalog of its
    own. States absent from the ledger are absent from the dict."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select state, count(*) as n from work_item where kind = $1 group by state",
            kind,
        )
        return {r["state"]: r["n"] for r in rows}
    finally:
        await conn.close()


# --- Wiki claims (slice 7, Decision 9) ----------------------------------------
# Every citation on an executed wiki proposal becomes a claim row carrying the
# evidence version recorded at write time. There is NO stored stale flag: the
# recorded version IS the check, compared against the catalog at read time by
# `wiki_claim_states`.


async def catalog_document_heads(document_ids: list[str]) -> dict[str, dict]:
    """{document_id: {'status', 'head_version'}} — the stamp source at capture
    time and the comparison source at staleness time, so both halves of
    Decision 9 read the same query."""
    if not document_ids:
        return {}
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select d.id, d.status,
                   (select max(v.version_no) from catalog_version v
                     where v.document_id = d.id) as head_version
              from catalog_document d
             where d.id = any($1::text[])
            """,
            list(document_ids),
        )
        return {r["id"]: {"status": r["status"], "head_version": r["head_version"]} for r in rows}
    finally:
        await conn.close()


async def insert_wiki_claims(rows: list[dict]) -> int:
    """Insert one claim row per citation. `rows` carry page_ref, proposal_id,
    statement and the stamped evidence entry list."""
    if not rows:
        return 0
    conn = await _conn()
    try:
        await conn.executemany(
            """
            insert into wiki_claim (id, page_ref, proposal_id, statement, evidence)
            values ($1, $2, $3, $4, $5::jsonb)
            """,
            [
                (
                    "clm_" + uuid.uuid4().hex[:12],
                    r.get("page_ref"),
                    r.get("proposal_id"),
                    r["statement"],
                    json.dumps(r.get("evidence") or []),
                )
                for r in rows
            ],
        )
        return len(rows)
    finally:
        await conn.close()


async def retire_wiki_claims(page_ref: str) -> int:
    """Retire — never delete — every live claim on a page. A regeneration
    writes the new set afterwards, so the ledger keeps what the page USED to
    claim and on what evidence."""
    conn = await _conn()
    try:
        result = await conn.execute(
            "update wiki_claim set retired_at = now()  where page_ref = $1 and retired_at is null",
            page_ref,
        )
        return int(result.rsplit(" ", 1)[-1] or 0)
    finally:
        await conn.close()


async def list_wiki_claims(page_ref: str | None = None, live_only: bool = True) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select id, page_ref, proposal_id, statement, evidence,
                   created_at, retired_at
              from wiki_claim
             where ($1::text is null or page_ref = $1)
               and ($2::bool is false or retired_at is null)
             order by created_at
            """,
            page_ref,
            live_only,
        )
        out = []
        for r in rows:
            d = dict(r)
            d["evidence"] = _jsonb(d["evidence"])
            out.append(d)
        return out
    finally:
        await conn.close()


async def wiki_claim_states(page_ref: str | None = None) -> list[dict]:
    """Decision 9's three states, COMPUTED — [{claim, state, reasons}].

    'unsupported' beats 'stale': a rescinded lineage has nothing left to
    re-verify against, so it is not a "check back later". Anything else is
    'supported'.

    v1 machine-checks CATALOG evidence ONLY. Graph, Jira, Confluence and
    operator citations carry their stamp but never move a claim's state here:
    Decision 9 puts those on "staleness by supersession only", and the
    supersession EVENTS are not wired to claims yet. Their hooks are the
    stamps already on the row — future work, not a silent gap.
    """
    claims = await list_wiki_claims(page_ref, live_only=True)
    doc_ids = {
        e.get("source_ref")
        for c in claims
        for e in (c["evidence"] or [])
        if e.get("kind") == "catalog" and e.get("source_ref")
    }
    heads = await catalog_document_heads(sorted(doc_ids))

    out = []
    for c in claims:
        stale: list[str] = []
        unsupported: list[str] = []
        for e in c["evidence"] or []:
            if e.get("kind") != "catalog":
                continue
            head = heads.get(e.get("source_ref"))
            if head is None:
                continue
            if head["status"] == "RESCINDED":
                unsupported.append(f"{e['source_ref']}: the catalog lineage is RESCINDED")
            elif (head["head_version"] or 0) > (e.get("version") or 0):
                stale.append(
                    f"{e['source_ref']}: head version {head['head_version']} "
                    f"vs recorded {e.get('version')}"
                )
        state = "unsupported" if unsupported else ("stale" if stale else "supported")
        out.append({"claim": c, "state": state, "reasons": unsupported + stale})
    return out


# ── update hold (api/hold.py) ───────────────────────────────────────────────


async def request_stop_for_update() -> int:
    """Ask every RUNNING run the hold can park to stop at its next boundary.

    Task-linked runs and conversation turns: both park STOPPED with a re-entry
    marker the resume driver already understands. Dispatch (triage) runs are
    left to finish — a triage session parked mid-item would be resumed outside
    its work_item claim and the item re-run from scratch beside it. Re-applied
    every hold tick, so a turn that starts DURING the hold (an approval's
    resume) parks at its first boundary too. Returns rows newly flagged."""
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update session s set stop_requested = true
             where s.status = 'RUNNING' and not s.stop_requested
               and (s.mode = 'conversation'
                    or exists (select 1 from task t where t.session_id = s.id))
               and not exists (select 1 from work_item w where w.session_id = s.id)
            """
        )
        return int(r.rsplit(" ", 1)[-1] or 0)
    finally:
        await conn.close()


async def running_sessions_for_hold() -> list[dict]:
    """Every RUNNING session with what the wait screen needs to tell a live
    turn from a corpse: seconds since its last persisted step."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select s.id, s.agent_id, s.mode, s.stop_requested,
                   extract(epoch from now() - s.updated_at)::int as last_step_age_s,
                   (select t.id from task t where t.session_id = s.id limit 1) as task_id,
                   exists (select 1 from work_item w where w.session_id = s.id) as dispatch
              from session s where s.status = 'RUNNING' order by s.updated_at
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def sessions_stopped_for_update() -> list[str]:
    """Sessions the HOLD parked (not the operator) — the resume worklist."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select id from session where status = 'STOPPED' "
            "and run_state->'pending_stop'->>'reason' = 'update_hold' order by updated_at"
        )
        return [r["id"] for r in rows]
    finally:
        await conn.close()


# --- mail rules (2026-09-22, v2.40.0) -----------------------------------------
# Standing inbox rules matched at claim time. The Python matcher is
# `ingest/mail_rules.py`; the SQL predicate below is its twin for previews
# and sweeps (pinned to each other by tests/test_mail_rules.py).

_RULE_ADDR = (
    "btrim(lower(coalesce(substring(w.payload->>'from' from '<([^>]+)>'), w.payload->>'from', '')))"
)
_RULE_BODY = (
    # `text_body` once attachments are read (DL-216): `text` then also holds
    # their extracted text, which a body rule was never written against.
    "lower(regexp_replace(coalesce(w.payload->>'text_body', w.payload->>'text', ''), "
    "E'^.*?\\n\\n', '', 's'))"
)


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _rule_predicate(spec: dict, params: list) -> str:
    """AND over one spec's fields as SQL, appending its parameters to `params`
    (1-based `$n` placeholders continue from len(params))."""
    parts = []
    if "from_address" in spec:
        params.append(spec["from_address"])
        parts.append(f"{_RULE_ADDR} = ${len(params)}")
    if "from_domain" in spec:
        params.append(spec["from_domain"])
        n = len(params)
        parts.append(
            f"(split_part({_RULE_ADDR}, '@', 2) = ${n} "
            f"or split_part({_RULE_ADDR}, '@', 2) like '%.' || ${n})"
        )
    if "subject_contains" in spec:
        params.append("%" + _like_escape(spec["subject_contains"]) + "%")
        parts.append(f"lower(coalesce(w.subject, '')) like ${len(params)} escape '\\'")
    if "body_contains" in spec:
        params.append("%" + _like_escape(spec["body_contains"]) + "%")
        parts.append(f"{_RULE_BODY} like ${len(params)} escape '\\'")
    return "(" + " and ".join(parts) + ")" if parts else "true"


def _rule_where(criteria: dict, exceptions: dict, params: list) -> str:
    where = _rule_predicate(criteria, params)
    if exceptions:
        where += " and not " + _rule_predicate(exceptions, params)
    where += " and coalesce((w.payload->>'rule_exempt')::boolean, false) = false"
    # A rule names a sender; a mail the operator SENT is never one (DL-240).
    where += " and coalesce(w.payload->>'direction', '') <> 'sent'"
    return where


async def mail_rule_matches(criteria: dict, exceptions: dict, samples: int = 5) -> dict:
    """What a rule would take from the queue RIGHT NOW: the count of matching
    UNPROCESSED rows and up to `samples` from/subject/date lines, newest
    first. Refs-only rows carry no text yet, so a body/subject criterion can
    only see hydrated rows — the count is honest about the rows it can read,
    and claim-time matching covers the rest after hydration."""
    params: list = []
    where = _rule_where(criteria, exceptions, params)
    conn = await _conn()
    try:
        count = await conn.fetchval(
            f"select count(*) from work_item w where w.state = 'UNPROCESSED' and {where}",
            *params,
        )
        rows = await conn.fetch(
            f"""
            select w.payload->>'from' as "from", w.subject, w.received_at
            from work_item w
            where w.state = 'UNPROCESSED' and {where}
            order by w.received_at desc nulls last
            limit {int(samples)}
            """,
            *params,
        )
    finally:
        await conn.close()
    return {
        "queued_matches": int(count or 0),
        "samples": [
            {
                "from": r["from"],
                "subject": r["subject"],
                "date": r["received_at"].isoformat() if r["received_at"] else None,
            }
            for r in rows
        ],
    }


def _rule_row(r) -> dict:
    d = dict(r)
    for key in ("criteria", "exceptions"):
        v = d.get(key)
        d[key] = json.loads(v) if isinstance(v, str) else (v or {})
    return d


async def create_mail_rule(
    criteria: dict,
    exceptions: dict,
    description: str,
    reason: str,
    created_by: str,
) -> dict:
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into mail_rule
              (id, position, criteria, exceptions, description, reason, created_by)
            values ($1, (select coalesce(max(position), 0) + 1 from mail_rule),
                    $2::jsonb, $3::jsonb, $4, $5, $6)
            returning *
            """,
            "rule_" + uuid.uuid4().hex[:12],
            json.dumps(criteria),
            json.dumps(exceptions),
            description,
            reason,
            created_by,
        )
        return _rule_row(row)
    finally:
        await conn.close()


_RULE_SELECT = """
    select r.*,
           (select count(*) from audit_event e
             where e.kind = 'work.reopened' and e.payload->>'rule_id' = r.id) as reopened_count
    from mail_rule r
"""


async def list_mail_rules(include_revoked: bool = False) -> list[dict]:
    conn = await _conn()
    try:
        rows = await conn.fetch(
            _RULE_SELECT
            + ("" if include_revoked else " where r.revoked_at is null")
            + " order by r.position, r.created_at"
        )
        return [_rule_row(r) for r in rows]
    finally:
        await conn.close()


async def get_mail_rule(rule_id: str) -> dict | None:
    conn = await _conn()
    try:
        row = await conn.fetchrow(_RULE_SELECT + " where r.id = $1", rule_id)
        return _rule_row(row) if row else None
    finally:
        await conn.close()


async def active_mail_rules() -> list[dict]:
    """The rules the dispatcher matches at claim time, in position order.
    Small by construction (tens, not thousands); read per claim so a revoke
    takes effect on the next item."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from mail_rule where revoked_at is null order by position, created_at"
        )
        return [_rule_row(r) for r in rows]
    finally:
        await conn.close()


async def revoke_mail_rule(rule_id: str, reason: str | None) -> bool:
    conn = await _conn()
    try:
        r = await conn.execute(
            """
            update mail_rule set revoked_at = now(), revoked_reason = $2
             where id = $1 and revoked_at is null
            """,
            rule_id,
            reason,
        )
        return r.endswith(" 1")
    finally:
        await conn.close()


async def fold_by_mail_rule(item_ids: list[str], rule: dict, rationale: str) -> list[str]:
    """Fold the named rows under a rule: FOLDED (terminal, reopenable), the
    rationale and rule id on the payload, the session cleared. Scoped to the
    two states a rule may take a row from — UNPROCESSED (a sweep) and
    CLAIMED (the dispatcher's own claim) — so a row another run holds can
    never be yanked. Bumps the rule's counters by the rows actually moved."""
    if not item_ids:
        return []
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            update work_item
               set state = 'FOLDED', terminal_at = now(), session_id = null,
                   claimed_at = null,
                   payload = coalesce(payload, '{}'::jsonb)
                             || jsonb_build_object('dismissal_rationale', $2::text,
                                                   'rule_id', $3::text)
             where id = any($1::text[]) and state in ('UNPROCESSED', 'CLAIMED')
            returning id
            """,
            item_ids,
            rationale,
            rule["id"],
        )
        moved = [r["id"] for r in rows]
        if moved:
            await conn.execute(
                """
                update mail_rule
                   set matched_count = matched_count + $2, last_matched_at = now()
                 where id = $1
                """,
                rule["id"],
                len(moved),
            )
        return moved
    finally:
        await conn.close()


async def sweep_mail_rule(rule: dict, rationale: str) -> int:
    """Fold every UNPROCESSED row the rule matches right now — the
    'also apply to existing mail' opt-in. Returns the count folded."""
    params: list = []
    where = _rule_where(rule.get("criteria") or {}, rule.get("exceptions") or {}, params)
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"select w.id from work_item w where w.state = 'UNPROCESSED' and {where}",
            *params,
        )
    finally:
        await conn.close()
    return len(await fold_by_mail_rule([r["id"] for r in rows], rule, rationale))


async def reopen_rule_folded(item_id: str, note: str | None) -> str | None:
    """Put a rule-folded row back in the queue with the operator's note, and
    mark it `rule_exempt` so no rule takes it again. Returns the rule id it
    was folded under, or None if the row is not a rule fold."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            update work_item
               set state = 'UNPROCESSED', claimed_at = null, session_id = null,
                   terminal_at = null, last_error = null, attempts = 0,
                   not_before = null,
                   payload = (case when $2::text is null then payload
                                   else payload || jsonb_build_object('operator_note', $2::text) end)
                             || '{"rule_exempt": true}'::jsonb
             where id = $1 and state = 'FOLDED' and payload ? 'rule_id'
            returning payload->>'rule_id' as rule_id
            """,
            item_id,
            note,
        )
        return row["rule_id"] if row else None
    finally:
        await conn.close()


# --- dependency_probe (outage doctrine story 3) --------------------------------


async def dependency_probe_states() -> dict[str, dict]:
    """Every recorded dependency's row, by name. A name with no row has never
    been seen down (read it as up)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select name, state, checked_at, error, down_since from dependency_probe"
        )
        return {r["name"]: dict(r) for r in rows}
    finally:
        await conn.close()


async def record_dependency_probe(name: str, up: bool, error: str | None = None) -> dict | None:
    """Record a CHANGE of state, returning the row before it (None if there was
    none). The caller only calls this when the state differs from what
    `dependency_probe_states` said; the statement is still safe to repeat —
    `down_since` is set on the first down write and cleared on recovery, and an
    already-down row keeps its original `down_since`."""
    conn = await _conn()
    try:
        before = await conn.fetchrow(
            "select name, state, checked_at, error, down_since "
            "from dependency_probe where name = $1",
            name,
        )
        await conn.execute(
            """
            insert into dependency_probe (name, state, checked_at, error, down_since)
            values ($1, $2, now(), $3, case when $2 = 'down' then now() end)
            on conflict (name) do update
               set state = excluded.state,
                   checked_at = now(),
                   error = excluded.error,
                   down_since = case
                       when excluded.state = 'down'
                         then coalesce(dependency_probe.down_since, now())
                       else null end
            """,
            name,
            "up" if up else "down",
            None if up else (error or "")[:500] or None,
        )
        return dict(before) if before else None
    finally:
        await conn.close()


def _deps_sql(expr: str) -> str:
    """The SQL twin of `contract.dependencies.recorded_dependencies`: a jsonb
    dependency list as the outages surface and the loud rule read it — a record
    with none (NULL or an empty list) reads as `["llm"]`. THE one place that
    default lives in SQL; every query over parked units wraps its column in it."""
    return f"coalesce(nullif({expr}, '[]'::jsonb), '[\"{LLM}\"]'::jsonb)"


async def units_failing_despite_probe(n: int) -> list[dict]:
    """Parked units that have failed at least `n` times while every dependency
    they recorded probes UP (outage doctrine story 4, the loud rule).

    With no attempt limit, a unit whose failures classify transient but whose
    dependencies answer the probe (a revoked key answering 403, a firewall
    deny) would retry once an hour in silence. This lists them so the retry
    sweep can say so once (`retry.failing_despite_probe`) and the outages
    surface can show them. "Up" is `dependency_probe` as the sweep recorded it:
    a name with no row is up (story 3), and `local` is never probed, so it
    never makes a unit look down. A record with no dependencies reads `llm`.

    `failures` is normalised across the surfaces, because each counts from a
    different place: a session's `pending_resume.attempts` counts RE-DRIVES (its
    first park is 0), so its failures are attempts + 1; a proposal's and a
    task's first park is attempt 1; a ledger item counts `transient_releases`;
    an ingest job counts its claims. Returns `{unit, id, failures, dependencies,
    last_error, episode}`, oldest kind first.

    `episode` is when the unit's CURRENT failure streak began, the identity the
    sweep reports once per (R36); never a count, which the sweep cannot see
    drop (it lists only units at or over the threshold). Per kind: a session,
    proposal or task carries `episode_at` in its park record, set at the first
    park and carried through every re-park (`parked_at`, rewritten on each
    re-park, is the fallback for a park written before the stamp); a ledger
    item's is `failing_since`, opened by its first release that recorded a
    dependency and cleared by a freeze; an ingest job is one streak for life
    (a success makes it terminal), so its `created_at`. A freeze is not a
    failure (R33): the ledger arm counts `transient_failures`, which a freeze
    never bumps, and lists only an item still carrying a dependency record.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            with parked as (
                select 'session' as unit, id,
                       coalesce((run_state -> 'pending_resume' ->> 'attempts')::int, 0) + 1
                         as failures,
                       {_deps_sql("run_state -> 'pending_resume' -> 'dependencies'")} as deps,
                       run_state -> 'pending_resume' ->> 'last_error' as last_error,
                       coalesce((run_state -> 'pending_resume' ->> 'episode_at')::timestamptz,
                                (run_state -> 'pending_resume' ->> 'parked_at')::timestamptz)
                         as episode
                  from session where status = 'AWAITING_RESUME'
                union all
                select 'proposal', id,
                       coalesce((retry_state ->> 'attempts')::int, 1),
                       {_deps_sql("retry_state -> 'dependencies'")},
                       retry_state ->> 'last_error',
                       coalesce((retry_state ->> 'episode_at')::timestamptz,
                                (retry_state ->> 'parked_at')::timestamptz)
                  from proposal where status = 'RETRY_PENDING'
                union all
                select 'task', id,
                       coalesce((retry_state ->> 'attempts')::int, 1),
                       {_deps_sql("retry_state -> 'dependencies'")},
                       retry_state ->> 'last_error',
                       coalesce((retry_state ->> 'episode_at')::timestamptz,
                                (retry_state ->> 'parked_at')::timestamptz)
                  from task where status = 'ASSIGNED' and retry_state is not null
                union all
                select 'work_item', id, transient_failures, {_deps_sql("dependencies")}, last_error,
                       failing_since
                  from work_item
                 where state = 'UNPROCESSED' and dependencies is not null
                union all
                select 'ingest_job', 'ingest-job-' || id::text, attempts,
                       {_deps_sql("dependencies")}, last_error, created_at
                  from graph_ingest_job
                 where status = 'QUEUED' and last_error is not null
                   and not_before is not null
            )
            select unit, id, failures, deps, last_error, episode
              from parked
             where failures >= $1
               and not exists (
                   select 1
                     from jsonb_array_elements_text(parked.deps) d(name)
                     join dependency_probe p on p.name = d.name
                    where p.state = 'down')
            """,
            int(n),
        )
        out = []
        for r in rows:
            d = r["deps"]
            out.append(
                {
                    "unit": r["unit"],
                    "id": r["id"],
                    "failures": r["failures"],
                    "dependencies": json.loads(d) if isinstance(d, str) else d,
                    "last_error": r["last_error"],
                    "episode": (r["episode"].isoformat() if r["episode"] is not None else None),
                }
            )
        return out
    finally:
        await conn.close()


def _parked_units_sql(future_only: bool) -> str:
    """ONE statement for every parked unit, as `(kind, id, dependency,
    interrupted)` — a unit recorded on several dependencies appears once per
    dependency, and a record with none reads `llm` (the rule every park shares).
    Kinds: `sessions` (AWAITING_RESUME, by `pending_resume.dependencies` — read
    AND turn parks), `proposals` (RETRY_PENDING, by `retry_state.dependencies`;
    `interrupted` marks a restart-cut execution; an EMPTY recorded list reads
    `llm` too, as `gate_names` does), `tasks` (ASSIGNED with a
    `retry_state`, restart parks included), `work_items` (UNPROCESSED, released
    transient) and `ingest_jobs` (QUEUED, deferred). `future_only` keeps a ledger
    item or ingest job only while its `not_before` is still ahead — what the
    outages surface counts as WAITING; the sweep's own probe set passes False,
    so an item whose backoff just elapsed still has its dependency probed."""
    item_gate = (
        "and not_before > now()" if future_only else ("and not_before > now() - interval '1 day'")
    )
    return f"""
        with parked as (
            select 'sessions' as kind, id,
                   {_deps_sql("run_state -> 'pending_resume' -> 'dependencies'")} as deps, false as interrupted
              from session where status = 'AWAITING_RESUME'
            union all
            select 'proposals', id, {_deps_sql("retry_state -> 'dependencies'")},
                   coalesce((retry_state ->> 'interrupted')::boolean, false)
              from proposal where status = 'RETRY_PENDING'
            union all
            select 'tasks', id, {_deps_sql("retry_state -> 'dependencies'")}, false
              from task where status = 'ASSIGNED' and retry_state is not null
            union all
            select 'work_items', id, {_deps_sql("dependencies")}, false
              from work_item
             where state = 'UNPROCESSED' and not_before is not null {item_gate}
            union all
            select 'ingest_jobs', 'ingest-job-' || id::text,
                   {_deps_sql("dependencies")}, false
              from graph_ingest_job
             where status = 'QUEUED' and not_before is not null {item_gate}
        )
        select p.kind, p.id, d.name as dependency, p.interrupted
          from parked p, jsonb_array_elements_text(p.deps) as d(name)
    """


async def parked_unit_counts() -> dict[str, dict]:
    """What is waiting on each dependency, counted in SQL, for GET /api/outages:
    `{dependency: {"waiting": {kind: n}, "interrupted": n}}`. A unit recorded on
    two dependencies counts once under each. An interrupted proposal counts
    under `interrupted`, NOT under `proposals` — only the operator's retry or a
    dismiss moves it, so it is not simply 'waiting'."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select dependency, kind, interrupted, count(*)::int as n
              from ({_parked_units_sql(True)}) u
             group by dependency, kind, interrupted
            """
        )
    finally:
        await conn.close()
    out: dict[str, dict] = {}
    for r in rows:
        d = out.setdefault(r["dependency"], {"waiting": {}, "interrupted": 0})
        if r["kind"] == "proposals" and r["interrupted"]:
            d["interrupted"] += r["n"]
        else:
            d["waiting"][r["kind"]] = d["waiting"].get(r["kind"], 0) + r["n"]
    return out


async def dependencies_waited_on_by_queues() -> set[str]:
    """What the units the retry sweep does NOT drive are waiting on: a work
    item released transient and an ingest job deferred by a transient failure.
    Their own loops re-drive them; the sweep only PROBES these names, so the
    persisted `dependency_probe` — the ingest worker's gate, the banner — learns
    of an outage only they have met (epic-outage-doctrine story 7). Built from
    the same statement as `parked_unit_counts`."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select distinct dependency
              from ({_parked_units_sql(False)}) u
             where kind in ('work_items', 'ingest_jobs')
            """
        )
        return {r["dependency"] for r in rows}
    finally:
        await conn.close()


async def pull_queued_units_due(dependency: str) -> dict[str, int]:
    """The operator's retry-now for the two queues the sweep does not drive:
    bring every ledger item and ingest job waiting on `dependency` DUE NOW
    (`not_before = now()`), so their own loops take them on the next poll. The
    claim queries, not this statement, still decide when and by whom a row runs
    — one convergence path per unit kind. Returns the counts pulled."""
    conn = await _conn()
    try:
        items = await conn.fetchval(
            f"""
            with moved as (
                update work_item set not_before = now()
                 where state = 'UNPROCESSED' and not_before is not null
                   and not_before > now()
                   and {_deps_sql("dependencies")} ? $1
                returning 1)
            select count(*)::int from moved
            """,
            dependency,
        )
        jobs = await conn.fetchval(
            f"""
            with moved as (
                update graph_ingest_job set not_before = now()
                 where status = 'QUEUED' and not_before is not null
                   and not_before > now()
                   and {_deps_sql("dependencies")} ? $1
                returning 1)
            select count(*)::int from moved
            """,
            dependency,
        )
        return {"work_items": items, "ingest_jobs": jobs}
    finally:
        await conn.close()


# --- Episodic recall (FR-52, DL-214) -------------------------------------------
#
# SQL for the derived full-text index over an agent's OWN past sessions
# (`session_recall`, `session_recall_mark`; schema.sql). The text extraction and
# the rendering live in `runtime/session_recall.py`; this section only moves
# rows. Every read here takes the CALLING agent's id and filters on it in SQL:
# scope is a WHERE clause, not a check a caller may forget.

# The same substitution schema.sql applies before `to_tsvector`: a query term is
# normalised in SQL with it, so index and query can never use two spellings.
RECALL_SEP_SQL = "'[-_/.@:]+'"

# Where a session came from, as columns: the task that ran it (and whether a
# heartbeat schedule created that task), the mail item it drained, or neither.
_RECALL_ORIGIN_SQL = """
    (select t.title from task t where t.session_id = s.id
      order by t.created_at desc limit 1) as task_title,
    exists (select 1 from task t where t.session_id = s.id) as has_task,
    exists (select 1 from task t where t.session_id = s.id
             and t.created_by like 'heartbeat:%') as from_heartbeat,
    (select w.subject from work_item w where w.session_id = s.id
      order by w.enrolled_at limit 1) as mail_subject,
    exists (select 1 from work_item w where w.session_id = s.id) as has_mail
"""


async def recall_pending_sessions(
    agent_id: str, first: str | None, limit: int
) -> tuple[list[dict], int, int]:
    """`(sessions, pending, failed)`: the agent's sessions whose index is missing,
    behind the record or partway through (newest first, `first` — the caller's
    current session — ahead of all), how many there are in all, and how many
    could not be indexed. A session never indexed has no mark; one the indexer
    has fully read since its last write has `source_updated_at >= updated_at` and
    is skipped without touching its transcript; a chunked one keeps a null stamp
    until it has caught up. One whose indexing raised recorded the `updated_at`
    it failed at in `failed_for`: it is left out here (and counted apart) until
    the session changes."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select s.id, s.updated_at, count(*) over () as total
              from session s left join session_recall_mark m on m.session_id = s.id
             where s.agent_id = $1
               and (m.session_id is null or m.source_updated_at is null
                    or s.updated_at > m.source_updated_at)
               and (m.failed_for is null or s.updated_at > m.failed_for)
             order by (s.id = $2) desc, s.created_at desc, s.id desc
             limit $3
            """,
            agent_id,
            first or "",
            limit,
        )
        failed = await conn.fetchval(
            """
            select count(*) from session s join session_recall_mark m on m.session_id = s.id
             where s.agent_id = $1 and m.failed_for is not null
               and s.updated_at <= m.failed_for
            """,
            agent_id,
        )
        return [dict(r) for r in rows], (rows[0]["total"] if rows else 0), failed
    finally:
        await conn.close()


async def recall_sync_session(
    session_id: str, extract, max_messages: int | None = None, max_chars: int | None = None
) -> tuple[int, int, int, bool]:
    """Index ONE CHUNK of one session; returns `(parts written, indexed, total,
    done)`.

    `extract(run_state, start, max_messages, max_chars)` returns `(total, parts,
    end)` for the messages from position `start` (a part is `(msg_idx, part_idx,
    kind, tool_name, body, at)`); the watermark advances to `end`. A session
    longer than one chunk stays pending (`source_updated_at` is stamped only when
    `end` reaches `total`) and the next call continues from the watermark.
    Everything runs in one transaction under a per-session advisory lock, so two
    calls racing on the same session serialise: the second reads the watermark
    the first advanced. The insert is `on conflict do nothing` as well, belt and
    braces. A record SHORTER than its watermark (it should never be: the record
    is append-only) is re-indexed from the start. A successful chunk clears any
    recorded failure."""
    conn = await _conn()
    try:
        async with conn.transaction():
            await conn.execute(
                "select pg_advisory_xact_lock(hashtextextended($1, 0))",
                f"session-recall:{session_id}",
            )
            row = await conn.fetchrow(
                "select agent_id, run_state, updated_at from session where id = $1", session_id
            )
            if row is None:
                return 0, 0, 0, True
            rs = row["run_state"]
            run_state = (json.loads(rs) if isinstance(rs, str) else rs) or {}
            mark = await conn.fetchrow(
                "select indexed_messages from session_recall_mark where session_id = $1", session_id
            )
            start = mark["indexed_messages"] if mark else 0
            total, rows, end = extract(run_state, start, max_messages, max_chars)
            if total < start:
                await conn.execute("delete from session_recall where session_id = $1", session_id)
                total, rows, end = extract(run_state, 0, max_messages, max_chars)
            if rows:
                await conn.executemany(
                    """
                    insert into session_recall
                        (session_id, msg_idx, part_idx, agent_id, kind, tool_name, body, at)
                    values ($1, $2, $3, $4, $5, $6, $7, $8)
                    on conflict (session_id, msg_idx, part_idx) do nothing
                    """,
                    [
                        (session_id, m, pi, row["agent_id"], k, tn, b, at)
                        for (m, pi, k, tn, b, at) in rows
                    ],
                )
            done = end >= total
            await conn.execute(
                """
                insert into session_recall_mark
                    (session_id, agent_id, indexed_messages, total_messages,
                     source_updated_at, indexed_at)
                values ($1, $2, $3, $4, case when $6::bool then $5::timestamptz end, now())
                on conflict (session_id) do update
                   set indexed_messages = excluded.indexed_messages,
                       total_messages = excluded.total_messages,
                       source_updated_at = case when $6::bool then excluded.source_updated_at
                                                else session_recall_mark.source_updated_at end,
                       failed_for = null, failed_error = null,
                       indexed_at = now()
                """,
                session_id,
                row["agent_id"],
                end,
                total,
                row["updated_at"],
                done,
            )
            return len(rows), end, total, done
    finally:
        await conn.close()


async def recall_session_updated_at(session_id: str) -> datetime | None:
    conn = await _conn()
    try:
        return await conn.fetchval("select updated_at from session where id = $1", session_id)
    finally:
        await conn.close()


async def recall_mark_failed(session_id: str, updated_at: datetime, error: str) -> None:
    """Record that indexing `session_id` raised while it stood at `updated_at`:
    it is not retried (and not counted as pending) until `updated_at` moves."""
    conn = await _conn()
    try:
        await conn.execute(
            """
            insert into session_recall_mark
                (session_id, agent_id, indexed_messages, failed_for, failed_error)
            select s.id, s.agent_id, 0, $2, $3 from session s where s.id = $1
            on conflict (session_id) do update
               set failed_for = excluded.failed_for, failed_error = excluded.failed_error
            """,
            session_id,
            updated_at,
            error,
        )
    finally:
        await conn.close()


def _recall_tsquery(
    terms: list[tuple[str, bool]], joiner: str, first_arg: int
) -> tuple[str, str, list[str]]:
    """`(query, positives, args)`: a tsquery expression over `terms` ((text,
    negated) pairs) and the same without its exclusions. Each term is a PHRASE
    over its normalised words (`DEMO-12` is `demo <-> 12`), positives joined by
    `joiner` (`&&` or `||`), negated terms excluded. A search must hold only
    when the POSITIVES are not empty: an exclusion beside nothing is "every part
    that lacks foo", which matches the whole table."""
    args: list[str] = []

    def frag(term: str) -> str:
        args.append(term)
        return (
            f"phraseto_tsquery('simple', "
            f"regexp_replace(${first_arg + len(args) - 1}::text, "
            f"{RECALL_SEP_SQL}, ' ', 'g'))"
        )

    pos = [frag(text) for text, negated in terms if not negated]
    excluded = [f"!!({frag(text)})" for text, negated in terms if negated]
    positives = f" {joiner} ".join(f"({p})" for p in pos) or "''::tsquery"
    expr = positives
    for e in excluded:
        expr = f"({expr}) && {e}"
    return expr, positives, args


async def recall_search(
    agent_id: str, terms: list[tuple[str, bool]], joiner: str, heartbeat_weight: float, limit: int
) -> list[dict]:
    """Matching parts of the agent's own sessions, best first. The score is
    `ts_rank_cd` times `heartbeat_weight` when a heartbeat schedule created the
    task that ran the session — a multiplier, so such a session still ranks
    when nothing else matches. The heartbeat sessions are one set built once per
    query (a hash join), not a lookup per matching part."""
    expr, positives, args = _recall_tsquery(terms, joiner, 4)
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            with q as (select ({expr}) as q, ({positives}) as pq),
                 hb as (select distinct t.session_id from task t
                         where t.agent_id = $1 and t.session_id is not null
                           and t.created_by like 'heartbeat:%')
            select r.session_id, r.msg_idx, r.part_idx, r.kind, r.tool_name, r.body,
                   ts_rank_cd(r.tsv, q.q, 33)
                     * (case when hb.session_id is not null then $2::float8 else 1.0 end)
                     as score,
                   s.created_at, s.status, s.mode, {_RECALL_ORIGIN_SQL}
              from q cross join session_recall r
                   join session s on s.id = r.session_id
                   left join hb on hb.session_id = r.session_id
             where r.agent_id = $1 and numnode(q.pq) > 0 and r.tsv @@ q.q
             order by score desc, s.created_at desc, r.msg_idx
             limit $3
            """,
            agent_id,
            heartbeat_weight,
            limit,
            *args,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def recall_browse(agent_id: str, limit: int) -> list[dict]:
    """The agent's most recent sessions, newest first, with their origin and
    how many messages the index holds for each."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            f"""
            select s.id, s.status, s.mode, s.created_at, s.updated_at,
                   s.closed_reason,
                   coalesce(m.total_messages, m.indexed_messages, 0) as messages,
                   {_RECALL_ORIGIN_SQL}
              from session s left join session_recall_mark m on m.session_id = s.id
             where s.agent_id = $1
             order by s.created_at desc, s.id desc
             limit $2
            """,
            agent_id,
            limit,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def recall_session(agent_id: str, session_id: str) -> dict | None:
    """One session's header — only if it is the agent's OWN; None otherwise,
    whether the id is another agent's or no session at all."""
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            f"""
            select s.id, s.status, s.mode, s.created_at, s.updated_at,
                   s.closed_reason, s.exec_failure,
                   coalesce(m.total_messages, m.indexed_messages, 0) as messages,
                   {_RECALL_ORIGIN_SQL}
              from session s left join session_recall_mark m on m.session_id = s.id
             where s.id = $1 and s.agent_id = $2
            """,
            session_id,
            agent_id,
        )
        return dict(row) if row else None
    finally:
        await conn.close()


async def recall_message_indices(session_id: str) -> list[int]:
    """The message positions of a session that carry indexed text, ascending."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select distinct msg_idx from session_recall where session_id = $1 order by msg_idx",
            session_id,
        )
        return [r["msg_idx"] for r in rows]
    finally:
        await conn.close()


async def recall_parts(session_id: str, msg_indices: list[int]) -> list[dict]:
    """Every indexed part of the named messages of one session, in order."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select msg_idx, part_idx, kind, tool_name, body, at from session_recall "
            "where session_id = $1 and msg_idx = any($2::int[]) "
            "order by msg_idx, part_idx",
            session_id,
            msg_indices,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


# --- the note store (DL-217, FR-53) --------------------------------------------
# Append-only by convention: nothing here updates `text` or deletes a row. The
# ONLY writers are `add_agent_note` and `retire_agent_note`, and their only
# callers are the Executor's `memory.note_add` / `memory.note_retire` handlers
# (a source walk in tests/test_agent_notes.py pins that), so every note that
# exists passed the gate.

NOTE_SCOPES = ("private", "operator")


class NoteRefused(Exception):
    """A note write the store refused: over budget, or a retire id that is not
    an active note the proposer may retire. The Executor turns it into a
    semantic failure, which sends the drafter to redraft."""


async def list_agent_notes(
    agent_id: str | None = None, *, scope: str | None = None, active_only: bool = True
) -> list[dict]:
    """Notes, oldest first. `agent_id` narrows to that drafter's rows; `scope`
    to one scope."""
    clauses, params = [], []
    if agent_id is not None:
        params.append(agent_id)
        clauses.append(f"agent_id = ${len(params)}")
    if scope is not None:
        params.append(scope)
        clauses.append(f"scope = ${len(params)}")
    if active_only:
        clauses.append("retired_at is null")
    where = (" where " + " and ".join(clauses)) if clauses else ""
    conn = await _conn()
    try:
        rows = await conn.fetch(f"select * from agent_note{where} order by created_at, id", *params)
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def get_agent_note(note_id: str) -> dict | None:
    conn = await _conn()
    try:
        r = await conn.fetchrow("select * from agent_note where id = $1", note_id)
        return dict(r) if r else None
    finally:
        await conn.close()


async def notes_for_prompt(agent_id: str) -> tuple[list[dict], list[dict]]:
    """(the active operator-scope notes, the agent's own active private notes),
    each oldest first — what a fresh run's notes block renders."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select * from agent_note
             where retired_at is null
               and (scope = 'operator' or (scope = 'private' and agent_id = $1))
             order by created_at, id
            """,
            agent_id,
        )
    finally:
        await conn.close()
    notes = [dict(r) for r in rows]
    return (
        [n for n in notes if n["scope"] == "operator"],
        [n for n in notes if n["scope"] == "private"],
    )


def note_may_be_retired_by(note: dict, proposer: str) -> bool:
    """An agent may retire its OWN private note, or any operator-scope note."""
    return note["scope"] == "operator" or note["agent_id"] == proposer


async def _lock_notes(conn) -> None:
    # One lock for the whole store: two approvals landing at once must not both
    # pass the budget check against the same usage. The store is tiny and its
    # writes are human-paced, so serialising them costs nothing.
    await conn.execute("select pg_advisory_xact_lock(hashtext('agent_note'))")


# A note is ONE line of plain text (review fix, 2026-11-15): the notes block
# renders `- [note_id] text`, so a newline or a control character in a stored
# note could forge a header or another note's line. The tool collapses
# whitespace at propose time, so the operator reviews exactly what is stored;
# here a text that still carries one is REFUSED, never cleaned — the Executor
# writes what was approved, or nothing.
NOTE_FORGERY_RE = re.compile(
    r"\[note_[0-9a-f]|STANDING NOTES|THE OPERATOR'S PREFERENCES|YOUR PRIVATE NOTES", re.IGNORECASE
)


def note_text_problem(text: str) -> str | None:
    """Why `text` cannot be stored as a note, or None. The character test is
    the one the build-time collapse uses (`contract.note_forbidden_char`)."""
    from central_command.contract import note_forbidden_char

    for ch in text:
        if note_forbidden_char(ch):
            return (
                "the text carries a newline, a control character or an invisible "
                "character; a note is ONE line of visible text"
            )
    if NOTE_FORGERY_RE.search(text):
        return (
            "the text carries a note id or a notes-block header; a note states "
            "one fact, never the block's own markup"
        )
    return None


async def _active_retirable(
    conn, retire_ids: list[str], proposer: str, scope: str | None = None
) -> list[dict]:
    """The named notes, locked, each ACTIVE and one the proposer may retire.
    `scope` (an add's swap) also requires every one to be of that SAME scope:
    a private note may never retire an operator-scope note in passing."""
    rows = []
    for nid in dict.fromkeys(retire_ids):
        r = await conn.fetchrow("select * from agent_note where id = $1 for update", nid)
        if r is None:
            # Echo only a well-formed id: this text becomes an Executor error,
            # which is also text-classified, and free text could read as an
            # outage ("timeout") and retry forever.
            shown = nid if re.fullmatch(r"note_[0-9a-f]{12}", str(nid)) else "(malformed)"
            raise NoteRefused(f"retire id {shown} names no note")
        r = dict(r)
        if r["retired_at"] is not None:
            raise NoteRefused(f"note {nid} is already retired")
        if not note_may_be_retired_by(r, proposer):
            raise NoteRefused(
                f"note {nid} is another agent's private note; an agent retires only "
                "its own private notes or an operator-scope note"
            )
        if scope is not None and r["scope"] != scope:
            raise NoteRefused(
                f"note {nid} is a {r['scope']}-scope note; a {scope}-scope note may "
                f"retire only {scope}-scope notes"
            )
        rows.append(r)
    return rows


async def add_agent_note(
    *,
    agent_id: str,
    scope: str,
    text: str,
    budget: int,
    retire_ids: list[str] | None = None,
    proposal_id: str | None = None,
    source_session_id: str | None = None,
    source_quote: str | None = None,
    origin: str = "agent",
) -> dict:
    """Retire `retire_ids` and insert the new note in ONE transaction, under the
    store lock, refusing (`NoteRefused`, nothing written) when the scope's
    usage after the swap would exceed `budget` characters. Usage is the summed
    length of the scope's ACTIVE notes: the agent's own for `private`, every
    agent's for `operator`.

    IDEMPOTENT on the proposal: a re-execution of the same approved proposal
    (an emit that raised after the commit, a retry) finds the note it already
    wrote — same `proposal_id`, agent, scope and text — and returns it, with
    the notes that proposal retired, instead of inserting a second one."""
    if scope not in NOTE_SCOPES:
        raise NoteRefused(f"scope {scope!r} is not one of {NOTE_SCOPES}")
    text = (text or "").strip()
    if not text:
        raise NoteRefused("a note needs text")
    problem = note_text_problem(text)
    if problem:
        raise NoteRefused(f"{problem} - nothing was written")
    note_id = "note_" + uuid.uuid4().hex[:12]
    conn = await _conn()
    try:
        async with conn.transaction():
            await _lock_notes(conn)
            if proposal_id:
                done = await conn.fetchrow(
                    "select * from agent_note where proposal_id = $1 and agent_id = $2 "
                    "and scope = $3 and text = $4",
                    proposal_id,
                    agent_id,
                    scope,
                    text,
                )
                if done is not None:
                    retired = await conn.fetch(
                        "select id from agent_note where retired_by = $1 order by id", proposal_id
                    )
                    return {**dict(done), "retired": [r["id"] for r in retired], "replayed": True}
            retiring = await _active_retirable(conn, list(retire_ids or []), agent_id, scope=scope)
            if scope == "private":
                used = await conn.fetchval(
                    "select coalesce(sum(length(text)), 0) from agent_note "
                    "where retired_at is null and scope = 'private' and agent_id = $1",
                    agent_id,
                )
            else:
                used = await conn.fetchval(
                    "select coalesce(sum(length(text)), 0) from agent_note "
                    "where retired_at is null and scope = 'operator'"
                )
            freed = sum(len(r["text"]) for r in retiring)
            after = int(used) - freed + len(text)
            if after > budget:
                # Counts are written `<n>chars`, never `<n> chars`: an Executor
                # error is also text-classified, and a bare 429 would read as
                # a rate limit (contract.failures._STATUS_429) and retry forever.
                raise NoteRefused(
                    f"the {scope}-scope notes would use {after}chars, over the "
                    f"{budget}chars budget ({used}chars in use, {freed}chars "
                    f"retired by this proposal, {len(text)}chars added) - "
                    "nothing was written; retire a note in the same proposal "
                    "(retire_ids) or shorten this one"
                )
            for r in retiring:
                await conn.execute(
                    "update agent_note set retired_at = now(), retired_by = $2 "
                    "where id = $1 and retired_at is null",
                    r["id"],
                    proposal_id,
                )
            row = await conn.fetchrow(
                """
                insert into agent_note (id, agent_id, scope, text, origin, proposal_id,
                                        source_session_id, source_quote)
                values ($1, $2, $3, $4, $5, $6, $7, $8)
                returning *
                """,
                note_id,
                agent_id,
                scope,
                text,
                origin,
                proposal_id,
                source_session_id,
                source_quote,
            )
        return {**dict(row), "retired": [r["id"] for r in retiring], "replayed": False}
    finally:
        await conn.close()


async def retire_agent_note(*, note_id: str, proposer: str, proposal_id: str | None = None) -> dict:
    """Retire one ACTIVE note the proposer may retire — a timestamp and the
    retiring proposal, never a delete. `NoteRefused` otherwise. IDEMPOTENT on
    the proposal: a note already retired BY THIS SAME proposal is returned as
    done (a re-execution), never refused."""
    conn = await _conn()
    try:
        async with conn.transaction():
            await _lock_notes(conn)
            if proposal_id:
                done = await conn.fetchrow(
                    "select * from agent_note where id = $1 and retired_by = $2 "
                    "and retired_at is not null",
                    note_id,
                    proposal_id,
                )
                if done is not None:
                    return {**dict(done), "replayed": True}
            await _active_retirable(conn, [note_id], proposer)
            r = await conn.fetchrow(
                "update agent_note set retired_at = now(), retired_by = $2 "
                "where id = $1 and retired_at is null returning *",
                note_id,
                proposal_id,
            )
        return {**dict(r), "replayed": False}
    finally:
        await conn.close()


def _user_prompts(run_state: dict | None) -> list[str]:
    """Every user-prompt text of a stored transcript (archived + live window)."""
    out: list[str] = []
    for message in list((run_state or {}).get("archived") or []) + list(
        (run_state or {}).get("messages") or []
    ):
        for part in message.get("parts", []) or []:
            if part.get("part_kind") != "user-prompt":
                continue
            content = part.get("content")
            if isinstance(content, str):
                out.append(content)
            elif isinstance(content, list):
                out.extend(c for c in content if isinstance(c, str))
    return out


async def operator_words_for_session(
    session_id: str, *, live_prompts: list[str] | None = None
) -> list[dict]:
    """Every text the RECORD attributes to the operator in this session, one
    entry per source: `{source, ref, text}`. The authorship test for an
    operator-scope note and an operator-scope retirement (DL-217): each is
    proven by an operator-actor event, never by a message's role. Fail closed:
    a source not listed here does not qualify.

      chat       — `chat.operator_message`, emitted by the cockpit gateway with
                   the operator's TYPED words only (attachment text is framed
                   and appended after the event is written), ref = this session,
                   AND found in a user prompt of this session's transcript (the
                   stored record, plus `live_prompts`: the current run's, not
                   yet stored) — so an event for a turn that never ran grounds
                   nothing.
      answer     — `orchestration.item_answered`, actor operator, whose session
                   is this one: the operator's answer to an ask.
      lane       — `chat.operator_message` of the discussion lane an ask of this
                   session opened, found in a user prompt of THAT lane's
                   stored transcript.
      rejection  — `proposal.decided`, verdict rejected, actor operator, on a
                   proposal of this session: the rejection feedback.
      reopen     — `work.reopened`, actor operator, on a work item this session
                   handled: the reopen note.

    Not a source: task instructions. `task.created_by = 'operator'` records who
    CALLED the create, not who wrote the text — graph remediation creates an
    operator task from mail-derived episode text, and the Task Board appends
    extracted attachment text to the instructions — so a task grounds nothing
    (review fix, 2026-11-15); the operator says it in chat.
    """
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select 'chat' as source, 'event:' || e.id as ref,
                   e.payload->>'text' as text, e.ref_id as sid, e.id as ord
              from audit_event e
             where e.kind = 'chat.operator_message' and e.actor = 'operator'
               and e.ref_id = $1
            union all
            select 'answer', 'event:' || e.id, e.payload->>'answer', null, e.id
              from audit_event e
             where e.kind = 'orchestration.item_answered' and e.actor = 'operator'
               and e.payload->>'session_id' = $1
            union all
            select 'lane', 'event:' || e.id, e.payload->>'text', e.ref_id, e.id
              from audit_event e
              join operator_item i on i.discussion_session_id = e.ref_id
             where e.kind = 'chat.operator_message' and e.actor = 'operator'
               and i.session_id = $1
            union all
            select 'rejection', 'event:' || e.id, e.payload->>'feedback', null, e.id
              from audit_event e
              join proposal p on p.id = e.ref_id
             where e.kind = 'proposal.decided' and e.actor = 'operator'
               and e.payload->>'verdict' = 'rejected' and p.session_id = $1
            union all
            select 'reopen', 'event:' || e.id, e.payload->>'note', null, e.id
              from audit_event e
              join work_item w on w.id = e.ref_id
             where e.kind = 'work.reopened' and e.actor = 'operator'
               and w.session_id = $1
             order by ord
            """,
            session_id,
        )
    finally:
        await conn.close()
    prompts: dict[str, list[str]] = {}

    async def _prompts_of(sid: str) -> list[str]:
        if sid not in prompts:
            prompts[sid] = _user_prompts(await get_session_run_state(sid))
            if sid == session_id:
                prompts[sid] += list(live_prompts or [])
        return prompts[sid]

    out = []
    for r in rows:
        text = r["text"] or ""
        if not text.strip():
            continue
        if r["source"] in ("chat", "lane") and not any(
            text in p for p in await _prompts_of(r["sid"])
        ):
            continue
        out.append({"source": r["source"], "ref": r["ref"], "text": text})
    return out


# --- the calendar plan ledger (the EA planning design, D5; DL-221 step 3) -------
# Which calendar events the assistant created or adopted, and as what. The ONLY
# writers are `record_calendar_plan_event`, `retire_calendar_plan_event`,
# `move_calendar_plan_event_date`, `set_calendar_plan_event_snapshot` (the
# Executor) and `advance_calendar_plan_event_snapshots` (the EA contact), and
# their only callers are the Executor's calendar handlers, after an approved
# action ran, and for the last one `heartbeat/actions.py` once a planning run
# that was handed the changes finished (a source walk in
# tests/test_calendar_plan_ledger.py pins that).
# A row is never deleted; retirement is a timestamp.

PLAN_EVENT_KINDS = ("placeholder", "work_block")


def _ledger_row(r) -> dict:
    """A ledger row as a dict, its `issue_snapshot` (jsonb, which asyncpg hands
    back as text) parsed."""
    out = dict(r)
    if isinstance(out.get("issue_snapshot"), str):
        out["issue_snapshot"] = json.loads(out["issue_snapshot"])
    return out


async def record_calendar_plan_event(
    *,
    event_id: str,
    calendar_id: str,
    kind: str,
    issue_key: str | None = None,
    plan_date=None,
    proposal_id: str | None = None,
    issue_snapshot: dict | None = None,
) -> dict:
    """Write the ledger row for one event, idempotently: when the event already
    has an ACTIVE row (a retried create that read its own event back, a re-run
    adoption) nothing is written and that row comes back with `created: False`.
    The caller decides whether an existing row is a replay or a refusal.

    `issue_snapshot` is what the tracker held about the issue when a work block
    was recorded (`ea_plan.issue_snapshot`); the Executor reads it, it is never an
    agent's."""
    from datetime import date as _date

    if kind not in PLAN_EVENT_KINDS:
        raise ValueError(f"calendar plan kind must be one of {PLAN_EVENT_KINDS}, got {kind!r}")
    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    conn = await _conn()
    try:
        row = await conn.fetchrow(
            """
            insert into calendar_plan_event
                   (event_id, calendar_id, kind, issue_key, plan_date, proposal_id,
                    issue_snapshot)
            values ($1, $2, $3, $4, $5, $6, $7::jsonb)
            on conflict (calendar_id, event_id) where retired_at is null do nothing
            returning *
            """,
            event_id,
            calendar_id,
            kind,
            issue_key,
            plan_date,
            proposal_id,
            json.dumps(issue_snapshot) if issue_snapshot is not None else None,
        )
        if row is not None:
            return {**_ledger_row(row), "created": True}
        existing = await conn.fetchrow(
            "select * from calendar_plan_event where calendar_id = $1 and event_id = $2 "
            "and retired_at is null",
            calendar_id,
            event_id,
        )
        return {**_ledger_row(existing), "created": False}
    finally:
        await conn.close()


async def get_calendar_plan_event(event_id: str, calendar_id: str = "primary") -> dict | None:
    """The ACTIVE ledger row for one event, or None (a commitment)."""
    conn = await _conn()
    try:
        r = await conn.fetchrow(
            "select * from calendar_plan_event where calendar_id = $1 and event_id = $2 "
            "and retired_at is null",
            calendar_id,
            event_id,
        )
        return _ledger_row(r) if r else None
    finally:
        await conn.close()


async def list_calendar_plan_events(
    *,
    event_ids: list[str] | None = None,
    plan_date=None,
    calendar_id: str = "primary",
) -> list[dict]:
    """ACTIVE ledger rows of one calendar: those whose event id is in
    `event_ids`, or (and) the work blocks planned for `plan_date`."""
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    clauses, params = ["retired_at is null", "calendar_id = $1"], [calendar_id]
    either = []
    if event_ids is not None:
        params.append(list(event_ids))
        either.append(f"event_id = any(${len(params)}::text[])")
    if plan_date is not None:
        params.append(plan_date)
        either.append(f"plan_date = ${len(params)}")
    if either:
        clauses.append("(" + " or ".join(either) + ")")
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from calendar_plan_event where "
            + " and ".join(clauses)
            + " order by created_at, id",
            *params,
        )
        return [_ledger_row(r) for r in rows]
    finally:
        await conn.close()


async def retire_calendar_plan_event(
    event_id: str,
    calendar_id: str = "primary",
    *,
    proposal_id: str | None = None,
) -> dict | None:
    """Retire the event's ACTIVE row (a timestamp and the retiring proposal);
    None when the ledger did not know the event."""
    conn = await _conn()
    try:
        r = await conn.fetchrow(
            """
            update calendar_plan_event set retired_at = now(), retired_by = $3
             where calendar_id = $1 and event_id = $2 and retired_at is null
            returning *
            """,
            calendar_id,
            event_id,
            proposal_id,
        )
        return _ledger_row(r) if r else None
    finally:
        await conn.close()


async def move_calendar_plan_event_date(
    event_id: str,
    calendar_id: str = "primary",
    *,
    plan_date,
) -> dict | None:
    """Set an ACTIVE work block's local plan date (a moved block keeps its date
    right, DL-221 step 4a). None when the ledger holds no active work block for
    the event. Called only by the Executor's `calendar.update_event`."""
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    conn = await _conn()
    try:
        r = await conn.fetchrow(
            """
            update calendar_plan_event set plan_date = $3
             where calendar_id = $1 and event_id = $2 and retired_at is null
               and kind = 'work_block'
            returning *
            """,
            calendar_id,
            event_id,
            plan_date,
        )
        return _ledger_row(r) if r else None
    finally:
        await conn.close()


async def set_calendar_plan_event_snapshot(
    event_id: str,
    calendar_id: str = "primary",
    *,
    issue_snapshot: dict | None,
) -> dict | None:
    """Replace an ACTIVE work block's issue snapshot with one the Executor just
    read from the tracker (a moved block). None when the ledger holds no active
    work block for the event. Called only by the Executor."""
    conn = await _conn()
    try:
        r = await conn.fetchrow(
            """
            update calendar_plan_event set issue_snapshot = $3::jsonb
             where calendar_id = $1 and event_id = $2 and retired_at is null
               and kind = 'work_block'
            returning *
            """,
            calendar_id,
            event_id,
            json.dumps(issue_snapshot) if issue_snapshot is not None else None,
        )
        return _ledger_row(r) if r else None
    finally:
        await conn.close()


async def advance_calendar_plan_event_snapshots(advances: list[dict]) -> int:
    """Advance work blocks' snapshots to the state a planning run was SHOWN
    (DL-221): each `{event_id, calendar_id, from, to}` sets `to` only while the
    row still holds `from` (a snapshot the Executor refreshed in between is
    newer than what was shown and is left alone), on an ACTIVE work block. Returns
    how many rows moved. Called only by the heartbeat's EA contact, after the
    run that was handed the changes finished without error."""
    moved = 0
    conn = await _conn()
    try:
        for a in advances:
            r = await conn.fetchval(
                """
                update calendar_plan_event set issue_snapshot = $4::jsonb
                 where calendar_id = $1 and event_id = $2 and retired_at is null
                   and kind = 'work_block'
                   and issue_snapshot is not distinct from $3::jsonb
                returning 1
                """,
                a.get("calendar_id") or "primary",
                a["event_id"],
                json.dumps(a["from"]) if a.get("from") is not None else None,
                json.dumps(a["to"]),
            )
            moved += 1 if r else 0
    finally:
        await conn.close()
    return moved


async def calendar_plan_event_retired_by(event_id: str, calendar_id: str, proposal_id: str) -> bool:
    """Did `proposal_id` retire a ledger row of this event? (A re-run of the
    same release is then a no-op, not a refusal.)"""
    conn = await _conn()
    try:
        return bool(
            await conn.fetchval(
                "select 1 from calendar_plan_event where calendar_id = $1 and event_id = $2 "
                "and retired_by = $3 limit 1",
                calendar_id,
                event_id,
                proposal_id,
            )
        )
    finally:
        await conn.close()


async def list_calendar_plan_events_for_date(
    plan_date, calendar_id: str | None = None, *, include_retired: bool = True
) -> list[dict]:
    """Every ledger work block planned for `plan_date`, retired ones included
    by default: the evening review reports a block that was deleted as retired,
    not as never planned."""
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    clauses, params = ["kind = 'work_block'", "plan_date = $1"], [plan_date]
    if calendar_id is not None:
        params.append(calendar_id)
        clauses.append(f"calendar_id = ${len(params)}")
    if not include_retired:
        clauses.append("retired_at is null")
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from calendar_plan_event where "
            + " and ".join(clauses)
            + " order by created_at, id",
            *params,
        )
        return [_ledger_row(r) for r in rows]
    finally:
        await conn.close()


# --- the stored day plan and its outcomes (the EA planning design, D6; DL-221
# step 4a). The ONLY writers are `record_day_plan` and `record_day_plan_outcomes`,
# and their only callers are the Executor's `plan.record_day` and
# `plan.record_review` handlers, after an approved action ran (a source walk in
# tests/test_day_plan.py pins that). Rows are never deleted: a later record
# supersedes an earlier one by a timestamp.


def _plan_row(r) -> dict:
    import json as _json

    out = dict(r)
    if isinstance(out.get("items"), str):
        out["items"] = _json.loads(out["items"])
    return out


async def record_day_plan(
    *, plan_date, items: list[dict], proposal_id: str | None = None, action_key: str | None = None
) -> dict:
    """Store the day's plan and supersede the date's earlier ACTIVE plan, in one
    transaction under a per-date advisory lock. A repeat of the SAME action
    (`action_key`, DL-219) returns the plan its first attempt stored with
    `already_existed: True` and supersedes nothing."""
    import json as _json
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    conn = await _conn()
    try:
        async with conn.transaction():
            await conn.execute(
                "select pg_advisory_xact_lock(hashtextextended($1, 0))",
                f"day_plan:{plan_date.isoformat()}",
            )
            if action_key:
                existing = await conn.fetchrow(
                    "select * from day_plan where action_key = $1", action_key
                )
                if existing is not None:
                    return {**_plan_row(existing), "already_existed": True, "superseded_id": None}
            prior = await conn.fetchrow(
                """
                update day_plan set superseded_at = now()
                 where plan_date = $1 and superseded_at is null
                returning id
                """,
                plan_date,
            )
            row = await conn.fetchrow(
                """
                insert into day_plan (plan_date, proposal_id, action_key, items)
                values ($1, $2, $3, $4::jsonb)
                returning *
                """,
                plan_date,
                proposal_id,
                action_key,
                _json.dumps(items, default=str),
            )
            return {
                **_plan_row(row),
                "already_existed": False,
                "superseded_id": prior["id"] if prior else None,
            }
    finally:
        await conn.close()


async def day_plan_by_action_key(action_key: str) -> dict | None:
    """The plan an earlier attempt of the same action stored, or None."""
    conn = await _conn()
    try:
        r = await conn.fetchrow("select * from day_plan where action_key = $1", action_key)
        return _plan_row(r) if r else None
    finally:
        await conn.close()


async def get_day_plan(plan_date) -> dict | None:
    """The ACTIVE stored plan for one local date, or None."""
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    conn = await _conn()
    try:
        r = await conn.fetchrow(
            "select * from day_plan where plan_date = $1 and superseded_at is null", plan_date
        )
        return _plan_row(r) if r else None
    finally:
        await conn.close()


async def record_day_plan_outcomes(
    *,
    plan_date,
    outcomes: list[dict],
    proposal_id: str | None = None,
    action_key: str | None = None,
) -> dict:
    """Record the review's outcomes for one date, each replacing the ACTIVE row
    of its (date, issue) by timestamp. `planned` is computed HERE from the
    date's active stored plan, never taken from the caller. One transaction
    under the date's lock; a repeat of the same action (`action_key`) returns
    the rows its first attempt wrote with `already_existed: True`."""
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    conn = await _conn()
    try:
        async with conn.transaction():
            await conn.execute(
                "select pg_advisory_xact_lock(hashtextextended($1, 0))",
                f"day_plan:{plan_date.isoformat()}",
            )
            if action_key:
                existing = await conn.fetch(
                    "select * from day_plan_outcome where action_key = $1 order by id", action_key
                )
                if existing:
                    return {
                        "rows": [dict(r) for r in existing],
                        "already_existed": True,
                        "replaced": [],
                    }
            plan = await conn.fetchrow(
                "select items from day_plan where plan_date = $1 and superseded_at is null",
                plan_date,
            )
            items = _plan_row(plan)["items"] if plan else []
            on_plan = {str(i.get("issue_key")) for i in items}
            rows, replaced = [], []
            for o in outcomes:
                key = str(o["issue_key"])
                old = await conn.fetchrow(
                    """
                    update day_plan_outcome set superseded_at = now()
                     where plan_date = $1 and issue_key = $2 and superseded_at is null
                    returning id
                    """,
                    plan_date,
                    key,
                )
                if old is not None:
                    replaced.append(key)
                r = await conn.fetchrow(
                    """
                    insert into day_plan_outcome
                        (plan_date, issue_key, done, actual_hours, note, planned,
                         proposal_id, action_key)
                    values ($1, $2, $3, $4, $5, $6, $7, $8)
                    returning *
                    """,
                    plan_date,
                    key,
                    bool(o["done"]),
                    (float(o["actual_hours"]) if o.get("actual_hours") is not None else None),
                    o.get("note"),
                    key in on_plan,
                    proposal_id,
                    action_key,
                )
                rows.append(dict(r))
            return {"rows": rows, "already_existed": False, "replaced": replaced}
    finally:
        await conn.close()


async def list_day_plan_outcomes(plan_date) -> list[dict]:
    """The ACTIVE outcome rows of one date, by issue key."""
    from datetime import date as _date

    if isinstance(plan_date, str):
        plan_date = _date.fromisoformat(plan_date)
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from day_plan_outcome where plan_date = $1 and superseded_at is null "
            "order by issue_key",
            plan_date,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


def _as_date_arg(value):
    from datetime import date as _date

    return _date.fromisoformat(value) if isinstance(value, str) else value


async def list_day_plans_between(since, until) -> list[dict]:
    """The ACTIVE stored plans dated in `[since, until]`, oldest first (the
    time audit of DL-221 step 5). A read; the writers are above."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from day_plan where superseded_at is null "
            "and plan_date between $1 and $2 order by plan_date",
            _as_date_arg(since),
            _as_date_arg(until),
        )
        return [_plan_row(r) for r in rows]
    finally:
        await conn.close()


async def list_day_plan_outcomes_between(since, until) -> list[dict]:
    """The ACTIVE outcome rows dated in `[since, until]`, by date then issue."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from day_plan_outcome where superseded_at is null "
            "and plan_date between $1 and $2 order by plan_date, issue_key",
            _as_date_arg(since),
            _as_date_arg(until),
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def list_active_work_blocks_from(first_date) -> list[dict]:
    """The ACTIVE ledger work blocks planned for `first_date` or later, by
    date (the deadline coverage of DL-221 step 5)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            "select * from calendar_plan_event where kind = 'work_block' "
            "and retired_at is null and plan_date >= $1 order by plan_date, created_at, id",
            _as_date_arg(first_date),
        )
        return [_ledger_row(r) for r in rows]
    finally:
        await conn.close()


async def list_work_blocks_created_between(start, end) -> list[dict]:
    """Every ledger work block created in `[start, end)` (timestamps), retired
    ones included, each with `created_for`: the date its creating proposal's
    `calendar.create_event` action gave it (`plan.date` for the same issue;
    the action whose date still matches wins), or null when that proposal is
    not on record. The time audit compares it with the row's `plan_date`,
    which a move rewrites (`move_calendar_plan_event_date`)."""
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select e.*,
                   (select a->'arguments'->'plan'->>'date'
                      from proposal p, jsonb_array_elements(p.actions) a
                     where p.id = e.proposal_id
                       and split_part(a->>'capability', '@', 1) = 'calendar.create_event'
                       and a->'arguments'->'plan'->>'issue_key' = e.issue_key
                     order by (a->'arguments'->'plan'->>'date' = e.plan_date::text) desc
                     limit 1) as created_for
              from calendar_plan_event e
             where e.kind = 'work_block' and e.created_at >= $1 and e.created_at < $2
             order by e.created_at, e.id
            """,
            start,
            end,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def plan_padding_samples(since, until) -> list[dict]:
    """Estimate against actual, for the padding ratio of D4: every ACTIVE
    outcome with `actual_hours` dated in `[since, until]`, joined to the same
    date's ACTIVE stored plan for that issue's `estimate_hours` (null when the
    plan has none). `{plan_date, issue_key, actual_hours, estimate_hours}`."""
    from datetime import date as _date

    since = _date.fromisoformat(since) if isinstance(since, str) else since
    until = _date.fromisoformat(until) if isinstance(until, str) else until
    conn = await _conn()
    try:
        rows = await conn.fetch(
            """
            select o.plan_date, o.issue_key, o.actual_hours,
                   (select (item->>'estimate_hours')::double precision
                      from day_plan p, jsonb_array_elements(p.items) item
                     where p.plan_date = o.plan_date and p.superseded_at is null
                       and item->>'issue_key' = o.issue_key
                       and jsonb_typeof(item->'estimate_hours') = 'number'
                     limit 1) as estimate_hours
              from day_plan_outcome o
             where o.superseded_at is null and o.actual_hours is not null
               and o.plan_date between $1 and $2
             order by o.plan_date, o.issue_key
            """,
            since,
            until,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()
