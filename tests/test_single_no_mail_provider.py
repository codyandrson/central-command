"""The single-node install with no mail provider, and the demo that judges its
own answers (2026-12-01 Windows run of `./setup.sh demo`, v2.141.2).

Two installer defects, each pinned here against the SHIPPED functions, lifted
out of the phase files and run in bash with the API and the network stubbed:

* `app/app-n8n-facades` — with `CC_ENABLE_N8N=0` the install left the façade
  URLs at this profile's loopback n8n (config.py's default, .env.example's
  line) beside the token make-secrets always mints, so the app read a mail
  provider as CONFIGURED and every mail read was an n8n outage that parked for
  ever. The app phase now empties them (the app's own "no provider"), puts
  them back when the flag is turned on, and never touches an operator's own
  n8n URL; the row's probe is false on the old state, so an existing install
  re-runs it.
* `demo/demo-feed` and `demo/demo-dispatch` printed PASS on `{"ok":false,…}`
  and `{"dispatched":false,…}` because curl's exit status was the verdict;
  the body is now (`demo_judge`), and a failed run is a FAIL at the step that
  saw it, naming the error.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

from tests.installer_source import installer_functions, write_lf
from tests.test_single_driver_forks import bash

ROOT = Path(__file__).resolve().parents[1]
FUNCS = installer_functions()

# The two bodies the 2026-12-01 run printed PASS on, verbatim, and the third
# (the retry's) — every one a failed run.
RUN7_FEED = (
    '{"item_id":"wi_206fb775030a","ok":false,"error":"email façade list unreachable at '
    'http://127.0.0.1:5678/webhook/cc-email-facade: All connection attempts failed",'
    '"transient":true}'
)
RUN7_DISPATCH = (
    '{"dispatched":false,"running":false,"may_dispatch":true,"reason":"not started",'
    '"in_flight":0,"awaiting_human":0,"held":{"held":0,"holders":[]},'
    '"valves":{"concurrency":1,"approval_limit":3},"ledger":{"UNPROCESSED":1}}'
)
RUN8_DISPATCH = '{"dispatched":true,"result":' + RUN7_FEED + "}"


def _lift(*names: str) -> str:
    return "".join(f"{n}() {{{FUNCS[n]}\n}}\n" for n in names)


def _run(script: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    prelude = (
        f". '{(ROOT / 'deploy' / 'env-lib.sh').as_posix()}'\n"
        f". '{(ROOT / 'deploy' / 'single' / 'questions-lib.sh').as_posix()}'\n"
        # The product runs $PY unquoted (it may be several words), so a wrapper
        # function rather than an interpreter path that may hold a space.
        'py() { "$PYEXE" "$@"; }\nexport -f py\nPY=py\n'
    )
    # Through a file, not `bash -c`: under Git Bash the MSYS runtime re-globs an
    # argument from a native parent that holds a `*` and drops its backslashes,
    # which unbalanced the lifted phase_demo's quotes ("unexpected EOF while
    # looking for matching `\"'", 2026-12-02 Windows testbed).
    with tempfile.TemporaryDirectory() as tmp:
        body = write_lf(Path(tmp) / "run.sh", prelude + textwrap.dedent(script))
        return subprocess.run(
            [bash(), body.as_posix()],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYEXE": sys.executable, **(env or {})},
        )


# ── demo_judge: the body is the verdict ────────────────────────────────────


def _judge(kind: str, body: str) -> str:
    r = _run(_lift("demo_judge") + 'demo_judge "$KIND" "$BODY"', {"KIND": kind, "BODY": body})
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.mark.parametrize(
    ("kind", "body", "verdict", "words"),
    [
        ("feed", RUN7_FEED, "fail", "unreachable at http://127.0.0.1:5678"),
        ("dispatch", RUN7_DISPATCH, "fail", "claimed nothing (not started; ledger UNPROCESSED: 1)"),
        ("dispatch", RUN8_DISPATCH, "fail", "did not answer (email façade list unreachable"),
        ("feed", '{"item_id":"wi_1","ok":false,"error":"boom"}', "fail", "failed (boom)"),
        ("feed", "Internal Server Error", "fail", "not JSON"),
        (
            "feed",
            '{"deferred":false,"duplicate":true,"message_id":"<m>"}',
            "ok",
            "already enrolled",
        ),
        ("feed", '{"item_id":"wi_1","ok":true,"deferred":true}', "ok", "parked its proposal"),
        ("dispatch", '{"dispatched":true,"result":{"ok":true,"deferred":true}}', "ok", "parked"),
        # ask_operator's park is `deferred` AND `asked`: a question, not a proposal.
        (
            "feed",
            '{"item_id":"wi_1","ok":true,"deferred":true,"asked":true}',
            "ok",
            "parked a question",
        ),
        # The fed email already ran (POST /api/emails runs it there and then):
        # nothing is left to claim, and its proposal is waiting.
        ("dispatch", '{"dispatched":false,"awaiting_human":1,"ledger":{}}', "ok", "already ran"),
    ],
)
def test_demo_judge_reads_the_body(kind, body, verdict, words):
    out = _judge(kind, body)
    assert out.split(" ", 1)[0] == verdict, out
    assert words in out, out


# ── phase_demo: a failed run FAILs at the step that saw it ─────────────────

_DEMO_STUBS = r"""
load_env() { :; }
api_up() { :; }
api_url() { printf 'http://127.0.0.1:8080'; }
api_json() {
  case "$1$2" in
    *awaiting_human*) printf '%s' "${AWAIT:-0}" ;;
    *agent.asked*)
      # ASKED_FLAG: asked only once the feed has run (the stub curl touches it).
      if [[ -n "${ASKED_FLAG:-}" && -e "$ASKED_FLAG" ]]; then printf '1'; else printf '%s' "${ASKED:-0}"; fi ;;
    *) printf '0' ;;
  esac
}
poll_until() { return 0; }
is_tty() { return 1; }
note() { printf '%s\n' "$*" >&2; }
pass() { printf 'PASS %s: %s\n' "$1" "$2"; }
fail() { printf 'FAIL %s: %s\n' "$1" "$2"; }
useraction() { printf 'USERACTION %s: %s\n' "$1" "$2"; }
curl() {
  case "$*" in
    */api/emails*)
      cat >/dev/null; [[ -n "${ASKED_FLAG:-}" ]] && : >"$ASKED_FLAG"
      printf '%s' "$FEED_BODY" ;;
    */api/dispatch/step*) printf '%s' "$DISPATCH_BODY" ;;
  esac
}
export -f curl
"""


_DEMO_FUNCS = (
    "demo_decided",
    "demo_awaiting",
    "demo_asked",
    "demo_parked",
    "demo_passed_on_question",
    "demo_judge",
    "demo_report",
    "phase_demo",
)


def _demo(
    feed: str, dispatch: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    script = (
        _DEMO_STUBS
        + _lift(*_DEMO_FUNCS)
        + f"REPO_ROOT='{ROOT.as_posix()}'\nSTATE_DIR=/tmp/cc-state\n"
        + 'phase_demo; echo "rc=$?"'
    )
    return _run(script, {"FEED_BODY": feed, "DISPATCH_BODY": dispatch, **(env or {})})


def test_a_failed_feed_run_is_a_fail_at_demo_feed_and_nothing_passes():
    r = _demo(RUN7_FEED, RUN7_DISPATCH)
    lines = r.stdout.splitlines()
    assert any(
        ln.startswith("FAIL demo-feed: fixture email enrolled; the triage run failed")
        and "unreachable" in ln
        for ln in lines
    ), r.stdout + r.stderr
    assert not [ln for ln in lines if ln.startswith("PASS")], r.stdout
    assert lines[-1] == "rc=1"


def test_a_dispatch_that_claimed_nothing_is_a_fail_at_demo_dispatch():
    r = _demo('{"deferred":false,"duplicate":true,"message_id":"<m>"}', RUN7_DISPATCH)
    lines = r.stdout.splitlines()
    assert any(ln.startswith("PASS demo-feed: fixture email already enrolled") for ln in lines)
    assert any(
        ln.startswith("FAIL demo-dispatch: the dispatcher claimed nothing") for ln in lines
    ), r.stdout + r.stderr
    assert lines[-1] == "rc=1"


def test_a_run_that_parked_its_proposal_passes_and_stops_for_the_operator():
    r = _demo(
        '{"item_id":"wi_1","ok":true,"deferred":true}',
        '{"dispatched":false,"awaiting_human":1,"ledger":{"PROCESSED":1}}',
    )
    lines = r.stdout.splitlines()
    assert any(ln.startswith("PASS demo-feed:") for ln in lines), r.stdout + r.stderr
    assert any(ln.startswith("PASS demo-dispatch:") for ln in lines), r.stdout
    assert not [ln for ln in lines if ln.startswith("FAIL")], r.stdout
    assert any(ln.startswith("USERACTION demo-approve:") for ln in lines)
    assert lines[-1] == "rc=3"


def test_a_run_that_parked_a_question_passes_every_row_and_does_not_stop(tmp_path):
    """Triage may ask instead of drafting; the operator ruled that a pass
    (2026-12-02). No gate, no FAIL, and the lines say approve-and-execute was
    not exercised. The question lands only after the feed, so this is the
    path through the feed, the dispatch and the poll."""
    r = _demo(
        '{"item_id":"wi_1","ok":true,"deferred":true,"asked":true}',
        '{"dispatched":true,"result":{"ok":true,"deferred":true,"asked":true}}',
        {"ASKED_FLAG": (tmp_path / "asked").as_posix()},
    )
    lines = r.stdout.splitlines()
    assert not [ln for ln in lines if ln.startswith(("FAIL", "USERACTION"))], r.stdout + r.stderr
    assert any(ln.startswith("PASS demo-feed:") and "parked a question" in ln for ln in lines)
    for row in ("demo-dispatch", "demo-approve", "demo-decided", "demo-executed"):
        assert any(ln.startswith(f"PASS {row}:") for ln in lines), r.stdout
    assert any(ln.startswith("PASS demo-executed: not exercised") for ln in lines), r.stdout
    assert lines[-1] == "rc=0"


def test_a_question_already_parked_passes_without_feeding_again():
    r = _demo("should-not-be-read", "should-not-be-read", {"ASKED": "1"})
    lines = r.stdout.splitlines()
    assert not [ln for ln in lines if "demo-feed" in ln], r.stdout
    assert any(ln.startswith("PASS demo-approve:") for ln in lines), r.stdout + r.stderr
    assert lines[-1] == "rc=0"


def test_a_waiting_proposal_outranks_an_earlier_question():
    r = _demo("{}", "{}", {"ASKED": "1", "AWAIT": "1"})
    lines = r.stdout.splitlines()
    assert any(ln.startswith("USERACTION demo-approve:") for ln in lines), r.stdout + r.stderr
    assert lines[-1] == "rc=3"


def test_the_demo_probes_count_a_parked_question():
    script = (
        _DEMO_STUBS
        + _lift("demo_decided", "demo_awaiting", "demo_asked", "demo_parked")
        + _lift("p_demo_fed", "p_demo_decided")
        + 'p_demo_fed; echo "fed=$?"; p_demo_decided; echo "decided=$?"'
    )
    assert _run(script, {"ASKED": "1"}).stdout.split() == ["fed=0", "decided=0"]
    assert _run(script, {"AWAIT": "1"}).stdout.split() == ["fed=0", "decided=1"]
    assert _run(script, {}).stdout.split() == ["fed=1", "decided=1"]


# ── app/app-n8n-facades: no n8n, no façade URL ────────────────────────────

_FACADE_FUNCS = (
    "get_kv",
    "set_kv",
    "is_placeholder",
    "p_flag",
    "p_off",
    "p_kv_set",
    "set_kv_if_unset",
    "n8n_own_facade_url",
    "env_has_key",
    "n8n_facade_is_own",
    "derive_n8n_facades",
    "p_n8n_facades",
)
OWN_EMAIL = "http://127.0.0.1:5678/webhook/cc-email-facade"
OWN_CAL = "http://127.0.0.1:5678/webhook/cc-calendar-facade"


def _facades(tmp_path: Path, env_text: str, flag: str) -> tuple[str, str, str]:
    """Run the probe, the derivation and the probe again over `env_text`;
    returns (probe-before, probe-after + output, the .env after)."""
    env_file = tmp_path / ".env"
    env_file.write_bytes(env_text.encode())
    script = (
        'pass() { printf \'PASS %s: %s\\n\' "$1" "$2"; }\n'
        'warn() { printf \'WARN %s: %s\\n\' "$1" "$2"; }\n'
        + _lift(*_FACADE_FUNCS)
        + f"ENV_FILE='{env_file.as_posix()}'\nCC_ENABLE_N8N={flag}\n"
        + "p_n8n_facades && echo before=done || echo before=pending\n"
        + "derive_n8n_facades\n"
        + "p_n8n_facades && echo after=done || echo after=pending\n"
    )
    r = _run(script)
    assert r.returncode == 0, r.stderr
    return r.stdout, env_file.read_text(encoding="utf-8"), r.stderr


def test_n8n_off_empties_the_profiles_own_facade_urls(tmp_path):
    # What .env.example ships, and so what the 2026-12-01 install carried.
    out, env, err = _facades(
        tmp_path,
        f"CC_ENABLE_N8N=0\nCC_EMAIL_FACADE_URL={OWN_EMAIL}\nCC_EMAIL_FACADE_TOKEN=minted\n"
        f"CC_CALENDAR_FACADE_URL={OWN_CAL}\n",
        "0",
    )
    assert "before=pending" in out, out + err  # the old state re-runs the row
    assert "after=done" in out, out + err
    assert "\nCC_EMAIL_FACADE_URL=\n" in "\n" + env
    assert "\nCC_CALENDAR_FACADE_URL=\n" in "\n" + env
    assert "CC_EMAIL_FACADE_TOKEN=minted" in env  # the token is not this row's


def test_n8n_off_writes_an_absent_url_empty_because_absent_means_the_default(tmp_path):
    out, env, err = _facades(tmp_path, "CC_ENABLE_N8N=0\n", "0")
    assert "before=pending" in out and "after=done" in out, out + err
    assert "CC_EMAIL_FACADE_URL=\n" in env and "CC_CALENDAR_FACADE_URL=\n" in env


def test_n8n_off_leaves_an_operators_own_n8n_alone(tmp_path):
    theirs = "https://n8n.example.com/webhook/cc-email-facade"
    out, env, err = _facades(
        tmp_path, f"CC_EMAIL_FACADE_URL={theirs}\nCC_CALENDAR_FACADE_URL=\n", "0"
    )
    assert "before=done" in out and "after=done" in out, out + err
    assert f"CC_EMAIL_FACADE_URL={theirs}" in env
    assert "left alone" in out


def test_n8n_turned_on_points_the_app_back_at_its_n8n(tmp_path):
    out, env, err = _facades(
        tmp_path, "CC_N8N_PORT=5678\nCC_EMAIL_FACADE_URL=\nCC_CALENDAR_FACADE_URL=\n", "1"
    )
    assert "before=pending" in out and "after=done" in out, out + err
    assert f"CC_EMAIL_FACADE_URL={OWN_EMAIL}" in env
    assert f"CC_CALENDAR_FACADE_URL={OWN_CAL}" in env
