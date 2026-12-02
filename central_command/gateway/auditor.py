"""The independent auditor — Phase 4's answer to approval fatigue (D8/D12).

The design rules honoured here:

- **Independent re-derivation.** The auditor judges from the RAW stored email,
  never from the triage agent's summary — the agent's stated reason is shown
  as a CLAIM to test, never as evidence (DL-231). It is given the same time
  context triage is (the reference day and the mail's age, one calculation).
  Evidence is a reference, not the agent's account.
- **It checks a claim against the source, with read tools only** (DL-239, the
  operator's ruling 2026-12-02). A dismissal that rests on a fact the mail
  does not contain ("already tracked as a ticket", "they never wrote again")
  is VERIFIED: the auditor is granted every read-only pack over the
  deployment's own sources (ordinary grants, seeded once, revocable in the
  cockpit; `packs.auditor_packs` drops anything that is not a pure read
  whatever the rows say) and reads the ticket,
  searches the mailbox or opens the page itself. It concurs on what the mail
  shows plus what it read; a check that contradicts the claim, or one it could
  not make, is a challenge naming the fact. It holds no propose tool, no
  trigger and no credential it did not hold before: the tools are the same
  reads every agent has. A read whose dependency is down fails the audit run,
  which is the existing "auditor error → the human gate" path; an audit never
  parks. The tool calls it made are kept on the audit record (`checks`).
- **Shadow-first, graduated per action-class, revocable.** `CC_AUDITOR_ENABLED`
  (default false) turns it on in `shadow` mode: verdicts are recorded on the
  log and shown to the operator, but every gate stays exactly as it was.
  `CC_AUDITOR_MODE=active` graduates ONE action class — EMAIL dismissal
  confirmations, the lowest-risk class there is (a wrong concur costs a missed
  email review, never a world change). Flip the config back and the human gate
  returns; graduation is configuration, never code. Every other class has its
  own name and its own knob: `CC_AUDITOR_DOCUMENT_MODE` for document
  dismissals, so one class going active never carries another with it.
- **The auditor is itself fallible.** Active mode auto-confirms only CONCUR
  verdicts; every CHALLENGE parks for the operator with the auditor's reason
  shown. An auditor error degrades to the human gate — it can never wedge the
  drain, and it can never confirm anything.
"""

from __future__ import annotations

from pydantic import BaseModel
from pydantic_ai import Agent, UsageLimits
from pydantic_ai.messages import ToolCallPart

from central_command import events
from central_command.config import settings
from central_command.contract import is_transient
from central_command.db import repo

# The action classes graduated so far. Anything else the auditor ever covers
# gets its own class name, its own shadow period, and its own revocable flag.
AUDIT_ACTION_CLASS = "dismissal.confirm"
# Bulk dismissals, graduated 2026-08-17 by explicit operator decision (The operator):
# same shape one rung up — triage proposes the pattern, the auditor is the
# secondary check, agreement executes and only DISAGREEMENT reaches the
# operator. Same off switch (`CC_AUDITOR_ENABLED` / `CC_AUDITOR_MODE=active`)
# and the same per-kind flag on the dispatcher's HANDLERS.
BULK_AUDIT_ACTION_CLASS = "work.bulk_dismiss"
# Document dismissals (sources-catalog slice 6, 2026-08-30). Same shape as the
# email class one source-kind over, and deliberately NOT the same class: a
# document is not an email, its agreement bookkeeping is its own, and its mode
# is its own knob (`CC_AUDITOR_DOCUMENT_MODE`, default shadow). Inheriting the
# email class here — by sharing the name or by sharing the flag — would be a
# graduation nobody decided.
DOCUMENT_AUDIT_ACTION_CLASS = "dismissal.confirm.document"


def audit_kwargs_for_kind(kind: str | None) -> dict:
    """The per-CLASS audit parameters for one work-item kind — the one seam
    every caller of `audit_dismissal` routes through (the dispatcher, the
    startup sweep, the operator's backlog button), so a new class is decided
    once rather than in three places that can drift apart."""
    if kind == "document":
        return {
            "kind_label": "DOCUMENT",
            "action_class": DOCUMENT_AUDIT_ACTION_CLASS,
            "mode": settings.auditor_document_mode,
        }
    return {}


class AuditVerdict(BaseModel):
    """concur = the dismissal holds; challenge = the email deserves a human."""

    concur: bool
    rationale: str


# The auditor is a TEAM MEMBER: its built-in charter lives in the runtime tier
# (runtime/auditor_profile.py) so the coaching loop can fall back to it, and
# the CURRENT governed version (M11) wins at audit time — the operator edits
# and coaches the auditor exactly like any other agent.
from central_command.runtime.auditor_profile import AGENT_ID  # noqa: E402 — placed under the comment that explains it
from central_command.runtime.auditor_profile import CHARTER as AUDITOR_CHARTER  # noqa: E402
from central_command.runtime.templates import render_v0  # noqa: E402


async def ensure_registered() -> None:
    await repo.upsert_agent(AGENT_ID, "Auditor", "", "audit no-action claims")


def build_auditor(model, charter: str | None = None, packs=None) -> Agent:
    """The auditor: a structured verdict, plus the read tools of its granted
    packs (DL-239). `packs` are its grants (`None` = the default set); whatever
    they name, only pure-read packs are assembled. The generated read-tools
    section is appended in code, after the charter, so an operator-saved
    charter cannot drop it."""
    from central_command.runtime import context as _context
    from central_command.runtime import packs as packs_mod
    from central_command.runtime.deps import TriageDeps

    if packs is None:
        packs = packs_mod.AUDITOR_DEFAULT_PACKS
    held = packs_mod.auditor_packs(packs)
    return Agent(
        model,
        name="auditor",
        output_type=AuditVerdict,
        system_prompt=(charter or render_v0(AUDITOR_CHARTER))
        + "\n\n"
        + packs_mod.auditor_charter_section(held),
        deps_type=TriageDeps,
        toolsets=[packs_mod.toolset_for(held)],
        capabilities=_context.capabilities(),
    )


# How much of one tool call's arguments the audit record keeps, and how many
# calls: the record is what the operator reads beside a verdict, not a
# transcript.
_CHECK_ARG_CHARS = 200
_CHECKS_KEPT = 25


def _checks(messages, held: frozenset[str]) -> list[dict]:
    """The read-tool calls one audit run made, in order: what the auditor
    looked at before it gave its verdict. Only calls to its read tools; the
    structured-output call is not a check."""
    out: list[dict] = []
    for message in messages:
        for part in getattr(message, "parts", []):
            if not isinstance(part, ToolCallPart) or part.tool_name not in held:
                continue
            try:
                args = part.args_as_dict()
            except Exception:  # noqa: BLE001 — a malformed call is still a call the record names
                args = {"_raw": str(part.args)}
            out.append(
                {
                    "tool": part.tool_name,
                    "args": {k: str(v)[:_CHECK_ARG_CHARS] for k, v in args.items()},
                }
            )
    return out[:_CHECKS_KEPT]


async def _run_audit(prompt: str, model=None, *, item_id: str | None = None):
    """One audit run: the verdict and the checks it made. `item_id` is the mail
    work item under audit, which the mail read tools default to; None for
    every other class. No read parks (`park_reads` stays False): a down
    dependency fails the run and the caller's handler returns the item to the
    human gate."""
    from central_command.runtime import packs as packs_mod
    from central_command.runtime.deps import TriageDeps

    await ensure_registered()
    governed = await repo.current_charter(AGENT_ID)
    granted = await packs_mod.auditor_granted_packs()
    run = await build_auditor(
        await _resolve_model(model),
        charter=governed["content"] if governed else None,
        packs=granted,
    ).run(
        prompt,
        deps=TriageDeps(agent_id=AGENT_ID, item_id=item_id),
        usage_limits=UsageLimits(request_limit=settings.run_request_limit),
    )
    return run.output, _checks(run.all_messages(), packs_mod.auditor_tool_names(granted))


async def _resolve_model(model=None):
    if model is not None:
        return model
    if settings.test_model:
        from central_command.runtime.spike_model import make_auditor_model

        return make_auditor_model()
    from central_command.runtime.models import resolve_model

    return await resolve_model(agent_id="auditor")


async def time_context(item_id: str, kind_label: str = "EMAIL") -> str:
    """The time block of the auditor's input (DL-231): the reference day and,
    for an email, its age — computed by the SAME code that writes triage's
    "[queue context]" line (`dispatcher.email_age_line`, on the dispatcher's own
    clock seam), so the auditor and the agent it checks reason from one
    reference time. Old backlog mail was being read as if its own date were
    today, and the auditor "corrected" a triage agent that had the age right."""
    from central_command.ingest import dispatcher

    today = dispatcher._today_local()
    age = None
    if kind_label == "EMAIL":
        row = await repo.get_work_item(item_id)
        age = dispatcher.email_age_line(row or {}, today)
    lines = [
        "TIME CONTEXT (computed by the control plane, not by either agent):",
        f"- Reference time: today is {today.isoformat()} ({today.strftime('%A')}).",
        f"- {age}" if age else f"- The {kind_label.lower()}'s received date is not recorded.",
        (
            f"- The {kind_label.lower()}'s own dates are in the PAST relative to the "
            "reference time; never read them as today."
        ),
    ]
    return "\n".join(lines)


async def audit_prompt(
    item_id: str,
    subject: str | None,
    email_text: str,
    agent_rationale: str,
    *,
    kind_label: str = "EMAIL",
) -> str:
    """The auditor's input for one parked dismissal. The triage agent's reason
    is labelled as what it is — a CLAIM to test against the source, never
    evidence (DL-231): the auditor had concurred on facts no mail contained
    ("claim closed", "already tracked under a ticket"), taken from that reason.
    Since DL-239 it checks such a fact with its read tools instead of
    challenging on sight, and challenges when the check fails or cannot be
    made. The rule rides the input as well as the built-in charter, so it
    holds under an operator-saved charter too."""
    noun = kind_label.lower()
    return (
        f"{kind_label} (subject: {subject or '(none)'}):\n"
        f"---\n{email_text}\n---\n\n"
        f"{await time_context(item_id, kind_label)}\n\n"
        "THE TRIAGE AGENT'S CLAIM — its stated reason for dismissing, NOT a "
        f"fact: nothing in it is verified, so test it against the {noun} and "
        "the sources:\n"
        f'"{agent_rationale}"\n\n'
        f"Does 'no action needed' hold? Re-derive from the {noun} itself and "
        "the time context. If the dismissal depends on a fact the "
        f"{noun} does not contain (that something is already closed, tracked, "
        "paid, decided or handled elsewhere, that a ticket exists or does not, "
        "that a sender did or did not write again), CHECK it with your read "
        "tools against the source itself: read the ticket, search the mailbox, "
        "open the page. A concur must rest on what the "
        f"{noun} shows plus what you read yourself. If a check contradicts the "
        "claim, or you could not make it (no tool reaches the source, or the "
        "read failed), challenge, and say in your rationale which fact you "
        "could not verify or found to be wrong."
    )


async def audit_dismissal(
    item_id: str,
    subject: str | None,
    email_text: str,
    agent_rationale: str,
    allow_auto_confirm: bool = True,
    model=None,
    *,
    kind_label: str = "EMAIL",
    action_class: str = AUDIT_ACTION_CLASS,
    mode: str | None = None,
) -> dict | None:
    """Audit one parked dismissal and apply the outcome for the current mode.

    Returns the audit record, or None when the auditor is disabled or errored —
    in both cases the item simply stays DISMISS_PENDING behind the human gate.

    The three keyword-only parameters are the per-CLASS seam: what the source
    is called in the prompt, which action class the verdict is booked under,
    and which mode knob governs it (`None` → the email class's
    `settings.auditor_mode`). Callers get them from `audit_kwargs_for_kind`.
    """
    if not settings.auditor_enabled:
        return None

    try:
        prompt = await audit_prompt(
            item_id, subject, email_text, agent_rationale, kind_label=kind_label
        )
        verdict, checks = await _run_audit(
            prompt, model, item_id=item_id if kind_label == "EMAIL" else None
        )
    except Exception as e:  # noqa: BLE001 — a down auditor degrades to the human gate
        await events.emit(
            "audit.error",
            ref_id=item_id,
            payload={"error": str(e), "transient": is_transient(e), "action_class": action_class},
            actor="auditor",
        )
        return None

    mode = mode if mode is not None else settings.auditor_mode
    mode = mode if mode == "active" else "shadow"
    record = {
        "action_class": action_class,
        "verdict": "concur" if verdict.concur else "challenge",
        "rationale": verdict.rationale,
        "mode": mode,
        "auto_confirmed": False,
        # An item the operator reopened is theirs: the auditor may opine but
        # never close it — a reopen note means "I want eyes on this".
        "operator_hold": not allow_auto_confirm,
        # What the auditor read before the verdict (DL-239): tool and arguments.
        "checks": checks,
    }

    # The verdict goes on the log BEFORE any state change it authorises (the
    # M8 ordering rule) — a confirmation must never appear before its reason.
    # `auto_confirmed` is excluded: at emit time the confirmation hasn't run,
    # so the event cannot know it — the outcome's authoritative record is the
    # `work.dismissal_confirmed` event (actor=auditor) that follows, and the
    # post-flip copy persisted on the work item. (2026-08-18: the field used
    # to ride along, permanently false, and read as "never auto-confirmed".)
    await events.emit(
        "audit.verdict",
        ref_id=item_id,
        payload={k: v for k, v in record.items() if k != "auto_confirmed"},
        actor="auditor",
    )

    if mode == "active" and verdict.concur and allow_auto_confirm:  # noqa: SIM102 — merging re-indents the block; formatting is a later release
        if await repo.confirm_dismissal(item_id):
            record["auto_confirmed"] = True
            await events.emit(
                "work.dismissal_confirmed",
                ref_id=item_id,
                payload={
                    "by": "auditor",
                    "action_class": action_class,
                    "rationale": verdict.rationale,
                },
                actor="auditor",
            )

    await repo.record_audit(item_id, record)
    return record


def _spread(rows: list[dict], k: int = 5) -> list[dict]:
    """Up to `k` rows spread evenly across the set (first, middle…, last) —
    deterministic, so the same proposal is always judged on the same sample."""
    if len(rows) <= k:
        return rows
    idx = sorted({round(i * (len(rows) - 1) / (k - 1)) for i in range(k)})
    return [rows[i] for i in idx]


async def audit_bulk_dismissal(
    proposal_id: str,
    allow_auto_confirm: bool = True,
    model=None,
    resume_model=None,
) -> dict | None:
    """Audit a parked bulk dismissal and, on agreement, approve it.

    Independent re-derivation, same rule as the single-email class: the ground
    truth is the rows the proposal actually RESERVED (`folded_into` =
    proposal_id, FOLD_PENDING), hydrated fresh from the mailbox — never the
    samples the agent pinned into its own args.

    Returns the audit record, or None when the auditor is disabled, the
    proposal is not a bulk dismissal, it reserved nothing (a chat-raised one),
    or the auditor errored. In every one of those cases the proposal simply
    stays AWAITING_HUMAN behind the operator's gate.
    """
    if not settings.auditor_enabled:
        return None

    prop = await repo.load_proposal(proposal_id)
    if prop is None or prop["status"] not in ("AWAITING_HUMAN", "PROPOSED"):
        return None
    action = next(
        (
            a
            for a in prop["actions"]
            if str(a.get("capability", "")).split("@")[0] == BULK_AUDIT_ACTION_CLASS
        ),
        None,
    )
    if action is None:
        return None
    query = str((action.get("arguments") or {}).get("query") or "")

    covered = [
        r for r in await repo.work_items_folded_into(proposal_id) if r["state"] == "FOLD_PENDING"
    ]
    if not covered:
        return None  # nothing reserved, so nothing to sample — human gate.

    try:
        from central_command.ingest.ledger import provider_body, provider_uuid
        from central_command.integrations import email_facade

        sampled = _spread(covered)
        blocks = []
        for r in sampled:
            uuid = provider_uuid(r["message_id"])
            msg = await email_facade.get_message(uuid) if uuid else {}
            blocks.append(
                f"--- from: {msg.get('from') or '(unknown)'} | "
                f"subject: {msg.get('subject') or r.get('subject') or '(none)'}\n"
                f"{provider_body(msg)[:600]}\n---"
            )

        prompt = (
            f"BULK DISMISSAL: the triage agent proposes closing {len(covered)} "
            f"queued email(s) in ONE decision.\n"
            f"Gmail query it pinned: {query}\n"
            f'Its rationale: "{prop["intent"]}"\n\n'
            f"{len(blocks)} of the covered emails, sampled across the set:\n"
            + "\n".join(blocks)
            + "\n\nDoes 'no action needed' hold for this whole set? Re-derive "
            "from the emails themselves: are they genuinely no-action bulk "
            "mail, is the rationale supported by them, and is the query scoped "
            "to that pattern rather than to mail nobody has looked at? You may "
            "check with your read tools: run the pinned query yourself, open a "
            "covered mail, or verify a fact the rationale states. Concur on "
            "what the emails show plus what you read yourself."
        )
        verdict, checks = await _run_audit(prompt, model)
    except Exception as e:  # noqa: BLE001 — a down auditor degrades to the human gate
        await events.emit(
            "audit.error",
            ref_id=proposal_id,
            payload={
                "error": str(e),
                "transient": is_transient(e),
                "action_class": BULK_AUDIT_ACTION_CLASS,
            },
            actor="auditor",
        )
        return None

    mode = settings.auditor_mode if settings.auditor_mode == "active" else "shadow"
    record = {
        "action_class": BULK_AUDIT_ACTION_CLASS,
        "verdict": "concur" if verdict.concur else "challenge",
        "rationale": verdict.rationale,
        "mode": mode,
        "auto_confirmed": False,
        "operator_hold": not allow_auto_confirm,
        "covered": len(covered),
        "sampled_message_ids": [r["message_id"] for r in sampled],
        "checks": checks,
    }
    # Before the approval it authorises (the M8 ordering rule). This is also
    # the only place the verdict is stored: the proposal table has no column
    # for it, and `api.routes.get_proposal` reads it back off the log.
    # `auto_confirmed` is excluded: the approval hasn't run at emit time, so
    # the event cannot know it — whether this proposal auto-approved is
    # recorded authoritatively by proposal.executed's approver ('auditor' vs
    # 'human:lee'). (2026-08-18: the field used to ride along, permanently
    # false, and read as "never auto-confirmed".)
    await events.emit(
        "audit.verdict",
        ref_id=proposal_id,
        payload={k: v for k, v in record.items() if k != "auto_confirmed"},
        actor="auditor",
    )

    if mode == "active" and verdict.concur and allow_auto_confirm:
        # The operator may have decided while the auditor was thinking (live
        # 2026-09-10: two approvals landed ~4 min before the local model's
        # verdicts). Their decision stands; the concur is recorded above for
        # the agreement record, and the miss is nobody's error.
        fresh = await repo.load_proposal(proposal_id)
        if fresh is None or fresh["status"] not in ("AWAITING_HUMAN", "PROPOSED"):
            record["operator_decided_first"] = True
            return record
        # THE one approval seam — everything downstream (proposal.decided
        # before execute, commit_folds, the drafter's resume) is the normal
        # path, unchanged. `approver` names the mechanism honestly, exactly as
        # the dismissal class's `by: auditor` does.
        from central_command.gateway import gateway

        try:
            await gateway.approve_and_execute(
                prop["session_id"],
                proposal_id,
                approver="auditor",
                model=resume_model,
            )
            record["auto_confirmed"] = True
        except Exception as e:  # noqa: BLE001 — a failed approval is the human gate
            await events.emit(
                "audit.error",
                ref_id=proposal_id,
                payload={
                    "error": str(e),
                    "transient": is_transient(e),
                    "action_class": BULK_AUDIT_ACTION_CLASS,
                    "stage": "auto_approve",
                },
                actor="auditor",
            )
    return record


async def audit_sweep(model=None) -> dict:
    """Re-audit parked dismissals and bulk proposals that carry no verdict.

    The inline hooks fire exactly once, at park time — a restart cancels them
    with CancelledError (a BaseException their `except Exception` never sees)
    and a transient 5xx degrades to the human gate, and in both cases nothing
    ever retried: the item sat DISMISS_PENDING (or the proposal AWAITING_HUMAN)
    forever, reading as "the auditor never showed up" (found live 2026-08-18,
    8 orphans across 5 restarts). Runs at startup beside `resume_sweep`, same
    doctrine: the inline hook is the accelerator, this is the guarantee.

    A recorded CHALLENGE is never re-rolled — the repo queries exclude anything
    with a verdict. Errors here degrade to the human gate exactly like inline.
    """
    if not settings.auditor_enabled:
        return {"items": 0, "proposals": 0}

    items = 0
    for row in await repo.unaudited_dismiss_pending():
        payload = row.get("payload") or {}
        record = await audit_dismissal(
            row["id"],
            row.get("subject"),
            payload.get("text") or "",
            payload.get("dismissal_rationale") or "no rationale given",
            allow_auto_confirm=not payload.get("operator_note"),
            model=model,
            **audit_kwargs_for_kind(row.get("kind")),
        )
        items += record is not None

    proposals = 0
    for prop in await repo.unaudited_bulk_proposal_ids():
        record = await audit_bulk_dismissal(
            prop["id"],
            allow_auto_confirm=not prop["operator_hold"],
            model=model,
        )
        proposals += record is not None
    return {"items": items, "proposals": proposals}


# --- the agreement record (D8 graduation evidence) ---------------------------
# Shadow mode's whole point: every auditor verdict lands on the log next to
# the operator's eventual confirm/reopen for the same item. Pairing them gives
# the four quadrants that decide graduation:
#   concur    + confirm -> agreement (the auto-confirmable case)
#   challenge + reopen  -> agreement (the challenge was vindicated)
#   challenge + confirm -> auditor over-cautious (noise; costs one extra look)
#   concur    + reopen  -> AUDITOR MISS (the dangerous kind — in active mode
#                          this email would have been buried)


def pair_verdicts(rows: list[dict], action_class: str = AUDIT_ACTION_CLASS) -> dict:
    """Pure pairing over event rows (any kinds; ordered by id ascending).

    ONE action class per report — pass `DOCUMENT_AUDIT_ACTION_CLASS` for the
    document bucket. The classes must never blend: each graduates on its own
    agreement record, so a report mixing them would justify a flip nobody's
    evidence supports.

    A verdict pairs with the NEXT operator outcome for its item, so an item
    that cycles (dismiss → reopen → dismiss again) contributes one pair per
    round. Auditor auto-confirms (active mode) carry no operator signal and
    are tallied separately, as are verdicts still awaiting an outcome.
    """
    pending: dict[str, dict] = {}
    pairs: list[dict] = []
    auto_confirmed = 0

    def close(item_id: str, outcome: str, outcome_event: int, note: str | None = None) -> None:
        verdict = pending.pop(item_id, None)
        if verdict is not None:
            pairs.append(
                {
                    "item_id": item_id,
                    "outcome": outcome,
                    "outcome_event": outcome_event,
                    "note": note,
                    **verdict,
                }
            )

    for e in rows:
        kind, ref, payload = e["kind"], e["ref_id"], e.get("payload") or {}
        if kind == "audit.verdict":
            # One class per record: a bulk verdict is keyed on a PROPOSAL and
            # pairs with an approval, not with a confirm/reopen — counting it
            # here would sit in `awaiting_outcome` forever and skew the rate.
            if (payload.get("action_class") or AUDIT_ACTION_CLASS) != action_class:
                continue
            pending[ref] = {
                "verdict": payload.get("verdict"),
                "rationale": payload.get("rationale", ""),
                "mode": payload.get("mode"),
                "verdict_event": e["id"],
            }
        elif kind == "work.dismissal_confirmed":
            if e.get("actor") == "auditor":
                # Same class filter as the verdict: an auditor confirm in the
                # other class must not inflate this one's tally.
                if (payload.get("action_class") or AUDIT_ACTION_CLASS) != action_class:
                    continue
                auto_confirmed += 1
                pending.pop(ref, None)
            else:  # operator: single confirm carries ref_id, Confirm-all a list
                for item_id in [ref] if ref else payload.get("item_ids", []):
                    close(item_id, "confirmed", e["id"])
        elif kind == "work.reopened":
            close(ref, "reopened", e["id"], note=payload.get("note"))

    q = {
        "concur_confirmed": 0,
        "challenge_reopened": 0,
        "challenge_confirmed": 0,
        "concur_reopened": 0,
    }
    for p in pairs:
        q[f"{p['verdict']}_{p['outcome']}"] += 1

    agreed = q["concur_confirmed"] + q["challenge_reopened"]
    return {
        "pairs": pairs,
        "quadrants": q,
        "agreed": agreed,
        "total_paired": len(pairs),
        "agreement_rate": round(agreed / len(pairs), 3) if pairs else None,
        "auditor_misses": [
            p for p in pairs if p["verdict"] == "concur" and p["outcome"] == "reopened"
        ],
        "over_cautious": [
            p for p in pairs if p["verdict"] == "challenge" and p["outcome"] == "confirmed"
        ],
        "auto_confirmed": auto_confirmed,
        "awaiting_outcome": len(pending),
    }


def signals_from_report(report: dict, subjects: dict[str, str] | None = None) -> list[dict]:
    """The auditor's coaching signals ARE the disagreement quadrants: every
    over-cautious challenge and every miss is the operator's recorded verdict
    on the auditor's judgment, citable by its verdict event. Pure, so the
    derivation is testable without a database."""
    subjects = subjects or {}
    signals: list[dict] = []
    for p in report.get("over_cautious", []):
        subject = subjects.get(p["item_id"]) or p.get("subject") or p["item_id"]
        signals.append(
            {
                "kind": "audit-overcautious",
                "event_id": p["verdict_event"],
                "feedback": (
                    f"on “{subject}” you challenged with “{p['rationale']}” — "
                    "the team lead confirmed the dismissal anyway: no action was needed"
                ),
            }
        )
    for p in report.get("auditor_misses", []):
        subject = subjects.get(p["item_id"]) or p.get("subject") or p["item_id"]
        note = f" — their note: “{p['note']}”" if p.get("note") else ""
        signals.append(
            {
                "kind": "audit-miss",
                "event_id": p["verdict_event"],
                "feedback": (
                    f"on “{subject}” you concurred with “{p['rationale']}” — "
                    f"the team lead REOPENED it: action WAS needed{note}"
                ),
            }
        )
    return signals


async def auditor_signals() -> list[dict]:
    """Candidate coaching inputs for the auditor, fresh from the log."""
    return signals_from_report(await agreement_report())


async def agreement_report(action_class: str = AUDIT_ACTION_CLASS) -> dict:
    """The shadow-vs-operator record for ONE action class, computed fresh from
    the event log every time — the log is the truth; nothing here is cached or
    re-stated."""
    rows = await repo.list_events_of_kinds(
        ["audit.verdict", "work.dismissal_confirmed", "work.reopened"]
    )
    report = pair_verdicts(rows, action_class)
    # Subjects for the disagreement lists — that's what the operator reviews
    # when deciding graduation.
    ids = {p["item_id"] for p in report["auditor_misses"] + report["over_cautious"]}
    subjects = await repo.work_item_subjects(sorted(ids)) if ids else {}
    for p in report["auditor_misses"] + report["over_cautious"]:
        p["subject"] = subjects.get(p["item_id"])
    return report
