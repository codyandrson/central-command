# shellcheck shell=bash
# ============================================================================
# phases/demo.sh — the `demo` phase of the single-node install (deploy/single).
#
#   DEMO: fixture email -> triage -> YOUR approval in the cockpit -> a real
#   execution and its provenance, verified on the event log.
#
#   SOURCED by deploy/single/setup.sh, never executed: setup.sh sources the
#   ten phase files in steps.tsv's phase order before main runs, and this
#   file defines functions and constants and does nothing else, so sourcing it
#   twice is harmless. What more than one phase uses — the output protocol,
#   load_env and the .env helpers, compose, the image catch-up, the process
#   helpers `stop` shares, the probes two phases read — is setup.sh's.
#
#   Design record: docs/superpowers/specs/2026-10-01-setup-ledger-selfcheck-design.md
#   D11 — "a thin orchestrator sourcing step files in order" (Sentry's
#   installer), one file per manifest phase (v2.58.0). The functions below
#   MOVED here from setup.sh unchanged, comments and all; the records they
#   cite are the ones that shaped them.
#
#   ROWS (steps.tsv, phase `demo`) — step, kind, probe; a probe marked
#   (setup.sh) is shared with another phase or the driver and lives there:
#     demo-feed                          run    p_demo_fed
#     demo-dispatch                      run    p_demo_fed
#     demo-approve                       gate   p_demo_decided
#     demo-decided                       run    p_demo_decided
#     demo-executed                      run    p_demo_decided
# ============================================================================

[[ -n "${CC_PHASE_DEMO_LOADED:-}" ]] && return 0
CC_PHASE_DEMO_LOADED=1

demo_decided() { # true once the event log shows a decided proposal
  local c; c="$(api_json "$(api_url)/api/events?kind=proposal.decided&limit=1" 'len(d.get("events",[]))')"
  [[ "$c" =~ ^[1-9] ]]
}
demo_awaiting() {
  local c; c="$(api_json "$(api_url)/api/dispatch" 'd.get("awaiting_human",0)')"
  [[ "$c" =~ ^[1-9] ]]
}
# True once an agent has parked a QUESTION for the operator (`agent.asked`).
# Triage may ask instead of drafting — its charter tells it to when it is
# unsure — and that stop proves the same loop short of approve-and-execute:
# the model answered, the tools ran, the run parked on the operator. Counting
# only a proposal made the demo wait ten minutes and FAIL on exactly that run
# (2026-12-02 Windows testbed; the operator ruled a parked question a pass).
demo_asked() {
  local c; c="$(api_json "$(api_url)/api/events?kind=agent.asked&limit=1" 'len(d.get("events",[]))')"
  [[ "$c" =~ ^[1-9] ]]
}
demo_parked() { demo_awaiting || demo_asked; }

# The question ending: every remaining row passes, saying what was and was
# not exercised. No gate — the question waits in the cockpit like any other,
# and answering it is the operator's, in their own time.
demo_passed_on_question() {
  pass "demo-approve" "triage asked you a question instead of drafting a proposal — it waits in the cockpit at http://127.0.0.1:${CC_COCKPIT_PORT:-3080}; answer it whenever you like"
  pass "demo-decided" "nothing to decide — the run parked on a question, which proves the model, the tools and the park"
  pass "demo-executed" "not exercised — no proposal was drafted, so approve-and-execute was not run; the first proposal you approve in the cockpit exercises it"
  note ""
  note "The install is complete: triage ran against your model and stopped for you."
  note "The approve-and-execute step was NOT exercised by this demo."
}

# The verdict on a demo step's RESPONSE BODY: prints `ok <message>` or
# `fail <message>`. curl -f only says the API answered 200, and both routes
# answer 200 when the run they started failed: POST /api/emails returns the
# hand-fed run's result (`"ok":false` with the error), and POST
# /api/dispatch/step returns `"dispatched":false` when it claimed nothing.
# Both printed PASS on exactly those bodies (2026-12-01 Windows run) and only
# the postcondition re-check marked them failed, with no reason.
demo_judge() { # demo_judge <feed|dispatch> <body>
  printf '%s' "$2" | $PY -c '
import json, sys
# UTF-8 both ways whatever the console code page: the body carries the
# words of the app (façade), and a Windows Python would otherwise decode and
# print them in cp1252.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
kind = sys.argv[1]
try:
    d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
except Exception:
    print("fail the API answered something that is not JSON"); sys.exit(0)
if not isinstance(d, dict):
    print("fail the API answered something that is not a JSON object"); sys.exit(0)

def run(r):
    """One dispatch result (routes.feed_email, dispatcher.process_claimed)."""
    if r.get("ok") is True:
        if r.get("asked"):
            return "ok", "triage ran and parked a question for you"
        if r.get("deferred"):
            return "ok", "triage ran and parked its proposal"
        if r.get("dismiss_pending"):
            return "ok", "triage ran and judged no action needed (no proposal to decide)"
        if r.get("frozen"):
            return "ok", "the item waits behind related work in flight"
        return "ok", "the item was handled"
    err = r.get("error") or "no error recorded"
    if r.get("transient"):
        return "fail", ("the triage run failed on a dependency that did not answer (" + err
                        + ") - the item is back in the queue and is retried on its backoff")
    return "fail", "the triage run failed (" + err + ")"

if kind == "feed":
    if d.get("duplicate"):
        verdict = ("ok", "fixture email already enrolled (a repeat Message-ID is a no-op by design)")
    elif "ok" in d:
        verdict = run(d)
        verdict = (verdict[0], "fixture email enrolled; " + verdict[1])
    else:
        verdict = ("fail", "POST /api/emails answered without a result")
else:
    if d.get("dispatched") is True:
        verdict = run(d.get("result") or {})
        verdict = (verdict[0], "dispatcher claimed the item; " + verdict[1])
    elif d.get("awaiting_human"):
        verdict = ("ok", "nothing left to claim - the fed email already ran and its proposal waits for you")
    else:
        ledger = ", ".join("%s: %s" % kv for kv in sorted((d.get("ledger") or {}).items())) or "empty"
        verdict = ("fail", "the dispatcher claimed nothing (" + str(d.get("reason") or "no reason given")
                   + "; ledger " + ledger + ") - an item released on a backoff is not due yet")
print(verdict[0] + " " + verdict[1])
' "$1"
}

# PASS or FAIL <check-name> on a response body, by demo_judge. 0 = PASS.
demo_report() { # demo_report <check-name> <feed|dispatch> <body>
  # A Windows Python ends its line with \r, which $(...) keeps.
  local v; v="$(demo_judge "$2" "$3")"; v="${v%$'\r'}"
  case "$v" in
    ok\ *) pass "$1" "${v#ok }"; return 0 ;;
    fail\ *) fail "$1" "${v#fail } — read $STATE_DIR/uvicorn.log"; return 1 ;;
    *) fail "$1" "could not judge the API's answer (no verdict from $PY) — read $STATE_DIR/uvicorn.log"; return 1 ;;
  esac
}

phase_demo() {
  load_env || return 1
  # Under the first row's name: nothing of the demo can run without the API,
  # and a check-name that is no row would mark none of them.
  api_up || { fail "demo-feed" "the API is not running — run ./setup.sh (it resumes at boot, which starts it)"; return 1; }

  if demo_decided; then
    pass "demo" "skipped — the event log already shows a decided proposal (the loop is proven on this install)"
    return 0
  fi

  # A proposal waiting outranks an earlier question: the gate below is for it.
  if ! demo_awaiting && demo_asked; then
    demo_passed_on_question
    return 0
  fi

  if ! demo_awaiting; then
    # Knowledge-only email: triage proposes a graph episode, which the
    # Executor performs for REAL against the local graph — no Jira needed.
    # (The invoice fixture named a Jira issue no fresh install has, so it
    # would fail here.)
    local eml="$REPO_ROOT/fixtures/emails/007-ownership-change.eml"
    [[ -f "$eml" ]] || { fail "demo-feed" "$eml missing"; return 1; }
    # pipefail INSIDE the body (D5): a `bash -c` child does not inherit this
    # script's, so a python that failed to read the fixture handed curl an empty
    # body and the step's status was curl's alone. The route runs the triage
    # there and then and answers 200 whatever the run did, so the BODY is the
    # verdict (demo_judge), never curl's exit status alone.
    local feed_cmd="set -o pipefail; $PY -c'import json,sys,pathlib;print(json.dumps({\"text\":pathlib.Path(sys.argv[1]).read_text()}))' '$eml' \
        | curl -fsS -X POST -H 'content-type: application/json' -d @- '$(api_url)/api/emails'"
    note "--> bash -c $feed_cmd"
    local fbody frc=0; fbody="$(bash -c "$feed_cmd")" || frc=$?
    note "$fbody"
    if (( frc )); then
      fail "demo-feed" "POST /api/emails failed (exit $frc) — see stderr for the command's own output"
      return 1
    fi
    demo_report "demo-feed" feed "$fbody" || return 1

    # Fire the dispatcher only when nothing is already working the queue.
    local busy; busy="$(api_json "$(api_url)/api/dispatch" 'd.get("in_flight",0)')"
    if [[ "$busy" =~ ^[1-9] ]]; then
      pass "demo-dispatch" "a run is already in flight — riding it"
    else
      # /api/dispatch/step AWAITS the whole triage run, and on a modest or shared
      # backend that outlives any curl ceiling (30 s here read as FAIL while the
      # run went on to park its proposal — 2026-09-17 Windows run). curl's 28
      # means "still running", not "failed": the proposal poll below is the wait.
      # A 200 is not a claim: the body says whether anything was dispatched
      # and how the run it started ended (demo_judge).
      note "--> curl -fsS -m 30 -X POST $(api_url)/api/dispatch/step"
      local drc=0 dbody; dbody="$(curl -fsS -m 30 -X POST "$(api_url)/api/dispatch/step")" || drc=$?
      note "$dbody"
      case "$drc" in
        0)  demo_report "demo-dispatch" dispatch "$dbody" || return 1 ;;
        28) pass "demo-dispatch" "dispatcher claimed the item — the inference is still running (outlived the 30 s call; polling for the proposal)" ;;
        *)  fail "demo-dispatch" "POST /api/dispatch/step failed (curl $drc) — read $STATE_DIR/uvicorn.log"; return 1 ;;
      esac
    fi

    note "triage is thinking — a real model call; this commonly takes a few minutes"
    if ! poll_until 600 10 demo_parked; then
      local failed; failed="$(api_json "$(api_url)/api/dispatch" '(d.get("ledger") or {}).get("FAILED",0)')"
      if [[ "$failed" =~ ^[1-9] ]]; then
        fail "demo-dispatch" "the triage run FAILED — read $STATE_DIR/uvicorn.log; recover with POST $(api_url)/api/work/<item_id>/requeue (never re-POST the email: a repeat Message-ID is a silent no-op)"
      else
        fail "demo-dispatch" "no proposal or question parked within 10 minutes — read $STATE_DIR/uvicorn.log and $(api_url)/api/dispatch"
      fi
      return 1
    fi
    if ! demo_awaiting && demo_asked; then
      demo_passed_on_question
      return 0
    fi
  fi

  # ── the operator's moment — never scripted away ────────────────────────────
  useraction "demo-approve" "a proposal is waiting in the Decisions Inbox — open http://127.0.0.1:${CC_COCKPIT_PORT:-3080}, review it, and decide (approve to see the Executor perform it)"
  if ! is_tty; then
    return 3
  fi
  note ""
  note "== your move =="
  note "Open http://127.0.0.1:${CC_COCKPIT_PORT:-3080} -> Decisions Inbox. Read the proposal and its evidence,"
  note "then decide. This gate IS the product; nothing here will decide for you."
  note "(waiting — checks every 10s, Ctrl-C to abandon and re-run later)"
  if ! poll_until 1800 10 demo_decided; then
    fail "demo" "no decision within 30 minutes — run ./setup.sh whenever you are ready; it resumes here, at demo"
    return 1
  fi
  pass "demo-decided" "decision recorded on the event log"
  # The gate above counted a USERACTION; the operator has now taken it in this
  # very run, so the phase must not exit 3 ("stopped for your action") on a
  # completed install (2026-09-18 Windows run: PASS, PASS, exit 3).
  ACTIONS=0

  local execd; execd="$(api_json "$(api_url)/api/events?kind=proposal.executed&limit=1" 'len(d.get("events",[]))')"
  local wfail; wfail="$(api_json "$(api_url)/api/events?kind=work.failed&limit=1" 'len(d.get("events",[]))')"
  if [[ "$execd" =~ ^[1-9] ]]; then
    pass "demo-executed" "the Executor performed the approved action and stamped provenance (a real write to the local graph)"
  elif [[ "$wfail" =~ ^[1-9] ]]; then
    fail "demo-executed" "the approval was recorded but execution FAILED — read $STATE_DIR/uvicorn.log (the graph service is the usual suspect: ./setup.sh status)"
    return 1
  else
    # Reject/dismiss is a legitimate decision — the loop is still proven.
    pass "demo-executed" "no execution event — you rejected or dismissed, which proves the gate just as well"
  fi
  note ""
  note "The install is complete and the spine is proven end to end."
  note "Deliberately still OFF: the mail feed, the dispatch drain, and every"
  note "recurring schedule — the cockpit's Crons tab and the root .env flip"
  note "each one when YOU decide. The rest of onboarding is your EA's: the"
  note "cockpit asks your name, then the team tour asks about your world."
}

# ── demo ────────────────────────────────────────────────────────────────────
p_demo_fed() {
  demo_decided && return 0
  demo_parked
}

# A parked question proves the loop as a decision does (demo_asked), and the
# event stays on the log, so the rows stay done once the operator answers.
p_demo_decided() {
  demo_decided || demo_asked
}
