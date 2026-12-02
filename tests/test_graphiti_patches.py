"""The graphiti-core patch applier (D7): exact, idempotent, all-or-nothing, atomic.

Behaviour is tested against small synthetic trees; one test also runs against a
COPY of the real installed package when graphiti-core is present (it is not yet
a declared dependency, so the suite must not require it). Nothing here imports
`graphiti_core` — the applier must work without executing it.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from central_command.integrations import graphiti_patches as gp

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "apply_graphiti_patches.py"

# The target and edit are tiny and distinctive; the second file keeps the
# "nothing written anywhere on failure" check honest.
ALPHA_OLD = ["import os", "", "def one():", "    return 1", "", "def two():", "    return 2", ""]
ALPHA_NEW = [
    "import os",
    "import re",
    "",
    "def one():",
    "    return 1",
    "",
    "def two():",
    "    return 22",
    "",
]
BETA_OLD = ["x = 1", "y = 2", "z = 3", ""]
BETA_NEW = ["x = 1", "y = 20", "z = 3", ""]

PATCH_A = """--- a/pkg/alpha.py\t2026-01-01 00:00:00
+++ b/pkg/alpha.py\t2026-01-01 00:00:00
@@ -1,3 +1,4 @@
 import os
+import re
 
 def one():
@@ -5,3 +6,3 @@
 
 def two():
-    return 2
+    return 22
"""
PATCH_B = """diff --git a/pkg/beta.py b/pkg/beta.py
index 111..222 100644
--- a/pkg/beta.py
+++ b/pkg/beta.py
@@ -1,3 +1,3 @@
 x = 1
-y = 2
+y = 20
 z = 3
"""
PATCH_C = """--- a/pkg/gamma.py
+++ b/pkg/gamma.py
@@ -1,3 +1,3 @@
 a = 1
-b = 2
+b = 30
 c = 3
"""
GAMMA_OLD = ["a = 1", "b = 2", "c = 3", ""]
GAMMA_NEW = ["a = 1", "b = 30", "c = 3", ""]
PATCH_D = """--- a/pkg/delta.py
+++ b/pkg/delta.py
@@ -1,3 +1,3 @@
 p = 1
-q = 2
+q = 40
 r = 3
"""
# The fifth stacks on the fourth, as the real 0005 does on 0004: its OLD block holds
# a line only the fourth writes ("q = 40"), and it adds outside the fourth's block,
# so both stay recognisable once both are applied.
PATCH_E = """--- a/pkg/delta.py
+++ b/pkg/delta.py
@@ -2,3 +2,4 @@
 q = 40
 r = 3
+r2 = 35
 s = 4
"""
DELTA_OLD = ["p = 1", "q = 2", "r = 3", "s = 4", ""]
DELTA_D = ["p = 1", "q = 40", "r = 3", "s = 4", ""]
DELTA_NEW = ["p = 1", "q = 40", "r = 3", "r2 = 35", "s = 4", ""]


def _tree(tmp_path: Path, *, version: str = gp.PINNED_VERSION, beta: list[str] = BETA_OLD):
    # Every tree file is written LF, as a wheel installs it: the applier matches
    # exact lines, and a bare write_text writes CRLF on Windows.
    site = tmp_path / "site"
    (site / "pkg").mkdir(parents=True)
    (site / "pkg" / "alpha.py").write_text("\n".join(ALPHA_OLD), encoding="utf-8", newline="\n")
    (site / "pkg" / "beta.py").write_text("\n".join(beta), encoding="utf-8", newline="\n")
    (site / "pkg" / "gamma.py").write_text("\n".join(GAMMA_OLD), encoding="utf-8", newline="\n")
    (site / "pkg" / "delta.py").write_text("\n".join(DELTA_OLD), encoding="utf-8", newline="\n")
    dist = site / f"graphiti_core-{version}.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(
        f"Metadata-Version: 2.4\nName: graphiti-core\nVersion: {version}\n\nbody\n",
        encoding="utf-8",
    )
    pdir = tmp_path / "patches"
    pdir.mkdir()
    # The applier reads the real names; here they carry the synthetic diffs.
    (pdir / gp.PATCH_FILES[0]).write_text(PATCH_A, encoding="utf-8", newline="\n")
    (pdir / gp.PATCH_FILES[1]).write_text(PATCH_B, encoding="utf-8", newline="\n")
    (pdir / gp.PATCH_FILES[2]).write_text(PATCH_C, encoding="utf-8", newline="\n")
    (pdir / gp.PATCH_FILES[3]).write_text(PATCH_D, encoding="utf-8", newline="\n")
    (pdir / gp.PATCH_FILES[4]).write_text(PATCH_E, encoding="utf-8", newline="\n")
    return site, pdir


def _read(site: Path, name: str) -> str:
    return (site / "pkg" / name).read_text(encoding="utf-8")


def test_apply_patches_every_hunk_and_reports_each_file(tmp_path):
    site, pdir = _tree(tmp_path)
    assert len(gp.PATCH_FILES) == 5
    assert gp.patch_state(site, pdir) == {n: "pristine" for n in gp.PATCH_FILES}
    lines = gp.apply_patches(site, pdir)
    assert [(f, s) for _, f, s in lines] == [
        ("pkg/alpha.py", "patched"),
        ("pkg/beta.py", "patched"),
        ("pkg/gamma.py", "patched"),
        ("pkg/delta.py", "patched"),
        ("pkg/delta.py", "patched"),
    ]
    assert _read(site, "alpha.py") == "\n".join(ALPHA_NEW)
    assert _read(site, "beta.py") == "\n".join(BETA_NEW)
    assert _read(site, "gamma.py") == "\n".join(GAMMA_NEW)
    assert _read(site, "delta.py") == "\n".join(DELTA_NEW)
    assert gp.patch_state(site, pdir) == {n: "patched" for n in gp.PATCH_FILES}


def test_second_run_is_a_no_op(tmp_path):
    site, pdir = _tree(tmp_path)
    gp.apply_patches(site, pdir)
    before = {n: (site / "pkg" / n).stat().st_ino for n in ("alpha.py", "beta.py")}
    lines = gp.apply_patches(site, pdir)
    assert {s for _, _, s in lines} == {"already patched"}
    # Nothing was rewritten, not even to the same bytes.
    assert before == {n: (site / "pkg" / n).stat().st_ino for n in ("alpha.py", "beta.py")}


def test_a_half_applied_file_finishes_the_missing_hunk(tmp_path):
    site, pdir = _tree(tmp_path)
    (site / "pkg" / "alpha.py").write_text(
        "\n".join(ALPHA_OLD).replace("return 2", "return 22"), encoding="utf-8", newline="\n"
    )
    assert gp.patch_state(site, pdir)[gp.PATCH_FILES[0]] == "unknown"
    gp.apply_patches(site, pdir)
    assert _read(site, "alpha.py") == "\n".join(ALPHA_NEW)


def test_a_patch_stacked_on_an_earlier_one_applies_over_a_file_that_has_only_the_earlier(tmp_path):
    """The live install carries the previous fourth patch and not the fifth: the
    fourth reads as patched, the fifth as pristine, and one run finishes it with
    both recognisable afterwards."""
    site, pdir = _tree(tmp_path)
    (site / "pkg" / "delta.py").write_text("\n".join(DELTA_D), encoding="utf-8", newline="\n")
    state = gp.patch_state(site, pdir)
    assert state[gp.PATCH_FILES[3]] == "patched" and state[gp.PATCH_FILES[4]] == "pristine"
    gp.apply_patches(site, pdir)
    assert _read(site, "delta.py") == "\n".join(DELTA_NEW)
    assert gp.patch_state(site, pdir) == {n: "patched" for n in gp.PATCH_FILES}


def test_a_mismatch_fails_loudly_and_writes_nothing_anywhere(tmp_path):
    # alpha is fine; beta drifted. alpha must stay untouched too.
    site, pdir = _tree(tmp_path, beta=["x = 1", "y = 999", "z = 3", ""])
    before = {n: _read(site, n) for n in ("alpha.py", "beta.py")}
    with pytest.raises(gp.PatchError) as e:
        gp.apply_patches(site, pdir)
    msg = str(e.value)
    assert gp.PATCH_FILES[1] in msg and "pkg/beta.py" in msg and "hunk 1" in msg
    assert {n: _read(site, n) for n in ("alpha.py", "beta.py")} == before
    assert gp.patch_state(site, pdir) == {n: "unknown" for n in gp.PATCH_FILES}
    assert not list((site / "pkg").glob(".*.tmp"))


def test_context_is_exact_no_fuzz(tmp_path):
    site, pdir = _tree(tmp_path)
    # One context line differs by trailing whitespace: a fuzzy applier would take it.
    (site / "pkg" / "beta.py").write_text("x = 1 \ny = 2\nz = 3\n", encoding="utf-8", newline="\n")
    with pytest.raises(gp.PatchError):
        gp.apply_patches(site, pdir)


def test_write_is_atomic_hardlink_safe_and_keeps_the_mode(tmp_path):
    site, pdir = _tree(tmp_path)
    target = site / "pkg" / "alpha.py"
    cache_link = tmp_path / "uv-cache-copy.py"  # what uv's cache looks like to us
    os.link(target, cache_link)
    os.chmod(target, 0o640)
    # NTFS keeps only the read-only bit, so there 0o640 reads back as 0o666:
    # the applier must hand back whatever mode the file had.
    mode = stat.S_IMODE(target.stat().st_mode)
    if os.name != "nt":
        assert mode == 0o640
    original = cache_link.read_text(encoding="utf-8")
    gp.apply_patches(site, pdir)
    assert target.read_text(encoding="utf-8") == "\n".join(ALPHA_NEW)
    assert cache_link.read_text(encoding="utf-8") == original, (
        "the other hardlink was written through"
    )
    assert target.stat().st_ino != cache_link.stat().st_ino
    assert stat.S_IMODE(target.stat().st_mode) == mode
    assert not list((site / "pkg").glob(".*.tmp"))


def test_another_version_is_refused_unless_forced(tmp_path):
    site, pdir = _tree(tmp_path, version="0.31.0")
    with pytest.raises(gp.PatchError, match="0.31.0"):
        gp.apply_patches(site, pdir)
    assert _read(site, "alpha.py") == "\n".join(ALPHA_OLD)
    gp.apply_patches(site, pdir, force_version=True)
    assert _read(site, "alpha.py") == "\n".join(ALPHA_NEW)


def test_missing_package_or_patch_files_report_unknown_not_crash(tmp_path):
    site, pdir = _tree(tmp_path)
    shutil.rmtree(site / "pkg")
    assert set(gp.patch_state(site, pdir).values()) == {"unknown"}
    site, pdir = _tree(tmp_path / "again")
    (pdir / gp.PATCH_FILES[0]).unlink()
    assert set(gp.patch_state(site, pdir).values()) == {"unknown"}


def test_cli_check_and_apply_and_exit_codes(tmp_path):
    site, pdir = _tree(tmp_path)

    def run(*a):
        # The CLI takes the site-packages override but reads the real patch
        # directory; point it at the synthetic one through the module constant.
        code = (
            "import runpy, sys;"
            f"sys.argv = ['x'] + {list(a)!r};"
            f"sys.path.insert(0, {str(ROOT)!r});"
            "import importlib.util as u;"
            f"s = u.spec_from_file_location('m', {str(SCRIPT)!r}); m = u.module_from_spec(s);"
            "sys.modules['m'] = m; s.loader.exec_module(m);"
            f"m.gp.PATCH_DIR = __import__('pathlib').Path({str(pdir)!r});"
            "sys.exit(m.main())"
        )
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    r = run("--site-packages", str(site), "--check")
    assert r.returncode == 1 and "NOT patched" in r.stdout
    assert _read(site, "alpha.py") == "\n".join(ALPHA_OLD)  # --check changes nothing
    r = run("--site-packages", str(site))
    assert r.returncode == 0 and r.stdout.count("pkg/") == 5 and "patched" in r.stdout
    r = run("--site-packages", str(site))
    assert r.returncode == 0 and "already patched" in r.stdout
    assert run("--site-packages", str(site), "--check").returncode == 0


def test_the_real_patches_parse_to_the_expected_files():
    patches = gp._load_patches(gp.PATCH_DIR)
    got = {name: [(f.path, len(f.hunks)) for f in files] for name, files in patches}
    assert got == {
        "1729-invalidation-scope.patch": [
            ("graphiti_core/utils/maintenance/edge_operations.py", 3)
        ],
        "1666-reasoning-first-dedupe.patch": [("graphiti_core/prompts/dedupe_edges.py", 1)],
        "0003-entity-embedding-name-summary.patch": [("graphiti_core/nodes.py", 1)],
        "0004-dedupe-name-candidates.patch": [
            ("graphiti_core/utils/maintenance/node_operations.py", 2)
        ],
        "0005-dedupe-alias-candidates.patch": [
            ("graphiti_core/utils/maintenance/node_operations.py", 1)
        ],
    }


def test_the_pinned_version_is_the_one_the_design_names():
    assert gp.PINNED_VERSION == "0.30.2"


@pytest.mark.skipif(
    importlib.util.find_spec("graphiti_core") is None, reason="graphiti-core is not installed"
)
def test_each_real_patch_applies_cleanly_or_is_already_applied_to_a_copy(tmp_path):
    real = gp.find_site_packages()
    copy = tmp_path / "site"
    copy.mkdir()
    shutil.copytree(real / "graphiti_core", copy / "graphiti_core")
    for dist in real.glob("graphiti_core-*.dist-info"):
        shutil.copytree(dist, copy / dist.name)
    state = gp.patch_state(copy)
    assert set(state.values()) <= {"pristine", "patched"}, state
    if gp.installed_version(copy) != gp.PINNED_VERSION:
        pytest.skip("installed graphiti-core is not the pinned version")
    gp.apply_patches(copy)
    assert set(gp.patch_state(copy).values()) == {"patched"}
    assert all(s == "already patched" for _, _, s in gp.apply_patches(copy))


# --- the third patch: one text recipe (epic-embedder-integrity story 3) ----------------

ENTITY_PATCH = "0003-entity-embedding-name-summary.patch"
_INSTALLED = importlib.util.find_spec("graphiti_core") is not None


def _patched_create_entity_node_embeddings(tmp_path: Path):
    """The patched function, compiled from the patched TEXT alone: applying the
    real patches to a scratch copy of the three files they touch, then lifting
    that one function out with `ast`. graphiti_core itself is never imported
    (it reads the environment and arms telemetry on import); the function only
    names `EmbedderClient` and `EntityNode` in its annotations."""
    import ast

    real = gp.find_site_packages()
    site = tmp_path / "site"
    for rel in {f.path for _, files in gp._load_patches(gp.PATCH_DIR) for f in files}:
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(real / rel, site / rel)
    for dist in real.glob("graphiti_core-*.dist-info"):
        shutil.copytree(dist, site / dist.name)
    if gp.installed_version(site) != gp.PINNED_VERSION:
        pytest.skip("installed graphiti-core is not the pinned version")
    # The install may already carry the third patch (the operator applies them
    # after every update); "before" must be the upstream seam either way, so on
    # a patched copy the patch's one hunk is reversed (new lines back to old).
    if gp.patch_state(site)[ENTITY_PATCH] == "patched":
        ((_, files),) = [p for p in gp._load_patches(gp.PATCH_DIR) if p[0] == ENTITY_PATCH]
        for fp in files:
            lines = (site / fp.path).read_text(encoding="utf-8").split("\n")
            for h in fp.hunks:
                n = len(h.new)
                at = next(i for i in range(len(lines) - n + 1) if tuple(lines[i : i + n]) == h.new)
                lines[at : at + n] = list(h.old)
            (site / fp.path).write_text("\n".join(lines), encoding="utf-8", newline="\n")
        assert gp.patch_state(site)[ENTITY_PATCH] == "pristine"
    before = (site / "graphiti_core" / "nodes.py").read_text(encoding="utf-8")
    gp.apply_patches(site)

    def lift(text: str):
        tree = ast.parse(text)
        fn = next(
            n
            for n in tree.body
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "create_entity_node_embeddings"
        )
        scope = {"EmbedderClient": object, "EntityNode": object}
        exec(compile(ast.Module([fn], []), "nodes.py", "exec"), scope)
        return scope["create_entity_node_embeddings"]

    return lift(before), lift((site / "graphiti_core" / "nodes.py").read_text(encoding="utf-8"))


class _Node:
    def __init__(self, name, summary):
        self.name, self.summary, self.name_embedding = name, summary, None


class _Embedder:
    def __init__(self):
        self.inputs: list[list[str]] = []

    async def create_batch(self, texts):
        self.inputs.append(list(texts))
        return [[float(len(t))] for t in texts]


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
async def test_the_patched_entity_embedding_input_is_embedding_text(tmp_path):
    """The patch cannot import central_command, so the recipe is inlined there;
    this is where drift between the two is caught."""
    from central_command.contract.embedding_text import embedding_text

    unpatched, patched = _patched_create_entity_node_embeddings(tmp_path)
    cases = [
        ("Jane Doe", "Approved the storage renewal."),
        ("Acme", None),
        ("Acme", ""),
        ("  Padded  ", "  and a summary\nover two lines  "),
        ("Solo", "x"),
    ]
    nodes = [_Node(n, s) for n, s in cases] + [_Node("", "no name: filtered out")]

    embedder = _Embedder()
    await patched(embedder, nodes)

    assert embedder.inputs == [[embedding_text("entity", n, s) for n, s in cases]]
    assert [n.name_embedding for n in nodes[:-1]] == [[float(len(t))] for t in embedder.inputs[0]]
    assert nodes[-1].name_embedding is None

    old = _Embedder()
    await unpatched(old, [_Node("Jane Doe", "Approved the storage renewal.")])
    assert old.inputs == [["Jane Doe"]], "the seam upstream embeds the name alone"


def test_the_third_patch_has_one_hunk_at_the_one_seam_and_names_the_left_alone_one():
    ((_name, files),) = [p for p in gp._load_patches(gp.PATCH_DIR) if p[0] == ENTITY_PATCH]
    assert [(f.path, len(f.hunks)) for f in files] == [("graphiti_core/nodes.py", 1)]
    header = " ".join(
        ln.lstrip("# ")
        for ln in (gp.PATCH_DIR / ENTITY_PATCH).read_text(encoding="utf-8").splitlines()
        if ln.startswith("#")
    )
    assert "generate_name_embedding" in header and "NOT on the add_episode path" in header


def test_the_ingest_gate_refuses_extraction_while_the_third_patch_is_pristine(
    tmp_path, monkeypatch
):
    """The first two applied, the third not: `patches_ok()` is False, so the worker
    takes no extraction (the same gate as with the two)."""
    from central_command.integrations import graphiti_client, graphiti_ingest

    site, pdir = _tree(tmp_path)
    # The real applier puts all three on a synthetic tree; the third is then taken
    # back out, which is what an install that predates the patch looks like.
    gp.apply_patches(site, pdir)
    (site / "pkg" / "gamma.py").write_text("\n".join(GAMMA_OLD), encoding="utf-8", newline="\n")

    state = gp.patch_state(site, pdir)
    assert state == {
        gp.PATCH_FILES[0]: "patched",
        gp.PATCH_FILES[1]: "patched",
        gp.PATCH_FILES[2]: "pristine",
        gp.PATCH_FILES[3]: "patched",
        gp.PATCH_FILES[4]: "patched",
    }
    monkeypatch.setattr(gp, "patch_state", lambda: state)
    assert graphiti_client.patches_ok() is False
    monkeypatch.setattr(gp, "patch_state", lambda: {**state, gp.PATCH_FILES[2]: "patched"})
    assert graphiti_client.patches_ok() is True

    monkeypatch.setattr(gp, "patch_state", lambda: state)
    worker = graphiti_ingest.IngestWorker()
    assert worker._patches_gate() is False


# --- the fourth patch: dedupe candidates by name (2026-11) ------------------------------

NAME_PATCH = "0004-dedupe-name-candidates.patch"


def _patched_name_lane(tmp_path: Path) -> dict:
    """The fourth patch's functions, compiled from the patched TEXT of a scratch copy
    (graphiti_core is never imported). `EntityNode`, `semaphore_gather` and the limit
    are the only module names they use; the caller supplies stand-ins."""
    import ast
    import asyncio

    real = gp.find_site_packages()
    site = tmp_path / "site"
    for rel in {f.path for _, files in gp._load_patches(gp.PATCH_DIR) for f in files}:
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(real / rel, site / rel)
    for dist in real.glob("graphiti_core-*.dist-info"):
        shutil.copytree(dist, site / dist.name)
    if gp.installed_version(site) != gp.PINNED_VERSION:
        pytest.skip("installed graphiti-core is not the pinned version")
    gp.apply_patches(site)
    text = (site / "graphiti_core/utils/maintenance/node_operations.py").read_text(encoding="utf-8")
    wanted = {
        "_name_tokens",
        "_rank_name_candidates",
        "_name_candidate_search",
        "_collect_candidate_nodes",
        "_merge_candidate_nodes",
    }
    tree = ast.parse(text)
    body = [
        n
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in wanted
    ]
    assert {n.name for n in body} == wanted
    limit = next(
        n
        for n in tree.body
        if isinstance(n, ast.Assign)
        and getattr(n.targets[0], "id", "") == "NAME_DEDUP_CANDIDATE_LIMIT"
    )

    async def gather(*coros):
        return await asyncio.gather(*coros)

    scope: dict = {"GraphitiClients": object, "EntityNode": object, "semaphore_gather": gather}
    exec(compile(ast.Module([limit, *body], []), "node_operations.py", "exec"), scope)
    return scope


class _Entity:
    def __init__(self, uuid, name, group_id="g"):
        self.uuid, self.name, self.group_id = uuid, name, group_id


class _NameDriver:
    """Answers the lane's one read from a list of stored entities, the way Neo4j would."""

    def __init__(self, stored):
        self.stored, self.queries = stored, []

    async def execute_query(self, query, **params):
        self.queries.append((query, params))
        rows = [
            {"uuid": e.uuid, "name": e.name}
            for e in self.stored
            if e.group_id == params["group_id"]
            and any(t in e.name.lower() for t in params["tokens"])
        ]
        return rows, None, None


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
async def test_the_name_lane_offers_the_full_name_for_a_short_one(tmp_path):
    """The live failure: "Rivers" never met "Jane Rivers Doe" because the vector
    lane ranked it past its limit. By name it is offered, ahead of the vector hits,
    and names that merely share a word with other words of their own are not."""
    scope = _patched_name_lane(tmp_path)
    stored = [
        _Entity("u-full", "Jane Rivers Doe"),
        _Entity("u-poss", "Rivers's work deployment"),
        _Entity("u-other", "Jane Doe"),
        _Entity("u-part", "Rivers Lee"),
        _Entity("u-far", "Jane Rivers Doe", group_id="elsewhere"),
    ]

    class _Loaded:
        @classmethod
        async def get_by_uuids(cls, driver, uuids):
            return [e for e in reversed(stored) if e.uuid in uuids]

    scope["EntityNode"] = _Loaded
    vector_hit = _Entity("u-vec", "draw.io Diagrams")

    async def vector_lane(clients, nodes):
        return [[vector_hit] for _ in nodes]

    scope["_semantic_candidate_search"] = vector_lane

    class _Clients:
        driver = _NameDriver(stored)

    got = await scope["_collect_candidate_nodes"](
        _Clients,
        [_Entity("new-1", "Rivers"), _Entity("new-2", "Rivers Doe"), _Entity("new-3", "Acme")],
        None,
    )
    # Closest word overlap first ("Rivers Lee" holds every word of "Rivers" too); a tie
    # is broken by uuid so the order is stable.
    assert [e.uuid for e in got[0]] == ["u-part", "u-full", "u-poss", "u-vec"]
    assert [e.uuid for e in got[1]] == ["u-full", "u-vec"]
    assert [e.uuid for e in got[2]] == ["u-vec"]
    assert all(p["routing_"] == "r" for _, p in _Clients.driver.queries), "the lane only reads"


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
def test_the_name_ranking_is_capped_and_ignores_a_possessive(tmp_path):
    scope = _patched_name_lane(tmp_path)
    tokens, rank = scope["_name_tokens"], scope["_rank_name_candidates"]
    assert tokens("Rivers\u2019s  Xcel-Energy account") == {"rivers", "xcel", "energy", "account"}
    assert tokens("Rivers's") == {"rivers"} and tokens("  ") == frozenset()
    rows = [(f"u{i:02d}", f"Rivers thing {i}") for i in range(30)] + [("exact", "rivers")]
    ranked = rank("Rivers", rows, scope["NAME_DEDUP_CANDIDATE_LIMIT"])
    assert len(ranked) == scope["NAME_DEDUP_CANDIDATE_LIMIT"] == 10 and ranked[0] == "exact"
    assert rank("", rows, 10) == [] and rank("Rivers", [("x", "Jane Doe"), ("y", None)], 10) == []


# --- the fifth patch: the name lane also matches aliases (2026-11) ----------------------

ALIAS_PATCH = "0005-dedupe-alias-candidates.patch"
_NODE_OPS = "graphiti_core/utils/maintenance/node_operations.py"


def _scratch_node_ops(tmp_path: Path) -> Path:
    """A scratch site holding the files the patches touch, as the install has them."""
    real = gp.find_site_packages()
    site = tmp_path / "site"
    for rel in {f.path for _, files in gp._load_patches(gp.PATCH_DIR) for f in files}:
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(real / rel, site / rel)
    for dist in real.glob("graphiti_core-*.dist-info"):
        shutil.copytree(dist, site / dist.name)
    if gp.installed_version(site) != gp.PINNED_VERSION:
        pytest.skip("installed graphiti-core is not the pinned version")
    return site


def _reverse(site: Path, patch_name: str) -> None:
    ((_, files),) = [p for p in gp._load_patches(gp.PATCH_DIR) if p[0] == patch_name]
    for fp in files:
        lines = (site / fp.path).read_text(encoding="utf-8").split("\n")
        for h in fp.hunks:
            n = len(h.new)
            at = next(i for i in range(len(lines) - n + 1) if tuple(lines[i : i + n]) == h.new)
            lines[at : at + n] = list(h.old)
        (site / fp.path).write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _patched_alias_lane(tmp_path: Path) -> dict:
    """The fourth and fifth patches' functions and the fifth's rebinding, compiled in
    source order from the patched TEXT (graphiti_core is never imported)."""
    import ast
    import asyncio

    site = _scratch_node_ops(tmp_path)
    gp.apply_patches(site)
    tree = ast.parse((site / _NODE_OPS).read_text(encoding="utf-8"))
    wanted = {
        "_name_tokens",
        "_rank_name_candidates",
        "_name_candidate_search",
        "_collect_candidate_nodes",
        "_merge_candidate_nodes",
        "_rank_name_and_alias_candidates",
        "_name_and_alias_candidate_search",
    }
    body = [
        n
        for n in tree.body
        if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in wanted)
        or (
            isinstance(n, ast.Assign)
            and getattr(n.targets[0], "id", "")
            in {"NAME_DEDUP_CANDIDATE_LIMIT", "_name_candidate_search"}
        )
    ]
    assert {getattr(n, "name", None) or n.targets[0].id for n in body} == wanted | {
        "NAME_DEDUP_CANDIDATE_LIMIT"
    }

    async def gather(*coros):
        return await asyncio.gather(*coros)

    scope: dict = {"GraphitiClients": object, "EntityNode": object, "semaphore_gather": gather}
    exec(compile(ast.Module(body, []), "node_operations.py", "exec"), scope)
    return scope


class _AliasEntity(_Entity):
    def __init__(self, uuid, name, aliases=None, group_id="g"):
        super().__init__(uuid, name, group_id)
        self.aliases = aliases


class _AliasDriver(_NameDriver):
    """Answers the extended read the way Neo4j would: a token in the name OR in an alias."""

    async def execute_query(self, query, **params):
        self.queries.append((query, params))
        rows = []
        for e in self.stored:
            forms = [e.name, *(e.aliases or [])]
            if (
                e.group_id == params["group_id"]
                and e.uuid != params["uuid"]
                and any(t in f.lower() for t in params["tokens"] for f in forms)
            ):
                rows.append({"uuid": e.uuid, "name": e.name, "aliases": list(e.aliases or [])})
        return rows, None, None


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
async def test_the_alias_lane_offers_an_entity_known_by_another_name(tmp_path):
    """ "Jane R. Doe" shares no word-set relation with "Jane Rivers Doe", but the entity's
    aliases hold it: the extended lane offers it first, ahead of the vector hits."""
    scope = _patched_alias_lane(tmp_path)
    assert scope["_name_candidate_search"] is scope["_name_and_alias_candidate_search"]
    stored = [
        _AliasEntity("u-jane", "Jane Rivers Doe", ["Jane R. Doe", "JRD"]),
        _AliasEntity("u-barb", "Barbara Doe", None),
        _AliasEntity("u-far", "Jane Rivers Doe", ["JRD"], group_id="elsewhere"),
    ]

    class _Loaded:
        @classmethod
        async def get_by_uuids(cls, driver, uuids):
            return [e for e in stored if e.uuid in uuids]

    scope["EntityNode"] = _Loaded
    vector_hit = _Entity("u-vec", "draw.io Diagrams")

    async def vector_lane(clients, nodes):
        return [[vector_hit] for _ in nodes]

    scope["_semantic_candidate_search"] = vector_lane

    class _Clients:
        driver = _AliasDriver(stored)

    got = await scope["_collect_candidate_nodes"](
        _Clients,
        [
            _AliasEntity("new-1", "Jane R. Doe"),
            _AliasEntity("new-2", "jrd"),
            _AliasEntity("new-3", "Acme"),
        ],
        None,
    )
    assert [e.uuid for e in got[0]] == ["u-jane", "u-vec"]
    assert [e.uuid for e in got[1]] == ["u-jane", "u-vec"]
    assert [e.uuid for e in got[2]] == ["u-vec"]
    query, _params = _Clients.driver.queries[0]
    assert "coalesce(n.aliases, [])" in query and "toLower(alias) CONTAINS token" in query
    assert all(p["routing_"] == "r" for _, p in _Clients.driver.queries), "the lane only reads"


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
def test_the_alias_ranking_takes_the_best_form_and_an_exact_alias_ties_an_exact_name(tmp_path):
    scope = _patched_alias_lane(tmp_path)
    rank, limit = scope["_rank_name_and_alias_candidates"], scope["NAME_DEDUP_CANDIDATE_LIMIT"]
    rows = [
        ("a-name", "Jane Doe", []),
        ("b-alias", "Jane Rivers Doe", ["  JANE   doe "]),
        ("c-part", "Jane Doe Rivers Smith", []),
        ("d-none", "Barbara Doe", ["Barb"]),
    ]
    # Both exact forms score 1.0 (tie broken by uuid); the partial name scores its overlap.
    assert rank("Jane Doe", rows, limit) == ["a-name", "b-alias", "c-part"]
    # The best form wins: a weak name match is lifted by an exact alias.
    assert rank("Barb", rows, limit) == ["d-none"]
    many = [(f"u{i:02d}", f"Other {i}", [f"Jane thing {i}"]) for i in range(30)]
    assert len(rank("Jane", many, limit)) == limit == 10
    assert rank("", rows, limit) == [] and rank("Acme", [("x", None, None)], limit) == []


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
def test_the_fifth_patch_applies_over_the_previous_fourth_and_leaves_it_recognisable(tmp_path):
    """The updater's path: an install carrying the shipped fourth patch only. From
    pristine and from fourth-only, one run lands on the same text, all five patched."""
    site = _scratch_node_ops(tmp_path)
    state = gp.patch_state(site)
    if state[ALIAS_PATCH] == "patched":
        _reverse(site, ALIAS_PATCH)
    if gp.patch_state(site)[NAME_PATCH] == "patched":
        _reverse(site, NAME_PATCH)
    assert gp.patch_state(site)[NAME_PATCH] == "pristine"
    pristine = (site / _NODE_OPS).read_text(encoding="utf-8")

    gp.apply_patches(site)
    from_pristine = (site / _NODE_OPS).read_text(encoding="utf-8")
    assert set(gp.patch_state(site).values()) == {"patched"}

    (site / _NODE_OPS).write_text(pristine, encoding="utf-8", newline="\n")
    original = gp.PATCH_FILES
    try:
        gp.PATCH_FILES = original[:-1]
        gp.apply_patches(site)
    finally:
        gp.PATCH_FILES = original
    assert gp.patch_state(site)[NAME_PATCH] == "patched"
    assert gp.patch_state(site)[ALIAS_PATCH] == "pristine"
    gp.apply_patches(site)
    assert (site / _NODE_OPS).read_text(encoding="utf-8") == from_pristine
    assert set(gp.patch_state(site).values()) == {"patched"}


def test_the_fifth_patch_comes_after_the_fourth_and_its_header_says_why():
    assert gp.PATCH_FILES.index(ALIAS_PATCH) == gp.PATCH_FILES.index(NAME_PATCH) + 1
    header = " ".join(
        ln.lstrip("# ")
        for ln in (gp.PATCH_DIR / ALIAS_PATCH).read_text(encoding="utf-8").splitlines()
        if ln.startswith("#")
    )
    assert "aliases" in header and "rebinds" in header and "NEW block" in header


@pytest.mark.skipif(not _INSTALLED, reason="graphiti-core is not installed")
def test_an_exact_alias_is_indexed_like_an_exact_name(tmp_path):
    """The dedupe prompt, shown a candidate's aliases, still declined names that were
    listed there (measured on the live model), so the fifth patch puts each alias in
    the index graphiti's exact-name step reads: one holder resolves without the model,
    two go to the prompt. Compiled from the patched TEXT; upstream's index builder and
    its normaliser are stood in for (their behaviour here is one dict and one fold)."""
    import ast
    from collections import defaultdict
    from types import SimpleNamespace

    site = _scratch_node_ops(tmp_path)
    gp.apply_patches(site)
    text = (site / _NODE_OPS).read_text(encoding="utf-8")
    assert "\n_build_candidate_indexes = _build_alias_candidate_indexes\n" in text
    tree = ast.parse(text)
    fn = next(
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "_build_alias_candidate_indexes"
    )

    def upstream(existing):
        index = defaultdict(list)
        for node in existing:
            index[" ".join(node.name.lower().split())].append(node)
        return SimpleNamespace(normalized_existing=index)

    scope: dict = {
        "EntityNode": object,
        "DedupCandidateIndexes": object,
        "_upstream_build_candidate_indexes": upstream,
        "_normalize_string_exact": lambda name: " ".join(name.lower().split()),
    }
    exec(compile(ast.Module([fn], []), "node_operations.py", "exec"), scope)

    def node(uuid, name, aliases):
        return SimpleNamespace(uuid=uuid, name=name, attributes={"aliases": aliases})

    jane = node("u-jane", "Jane", ["Jane Rivers Doe", "Jane  DOE", "jane", 7, ""])
    barbara = node("u-barbara", "Barbara Doe", ["Barb"])
    other_barb = node("u-other", "Barb Lee", ["Barb"])
    odd = SimpleNamespace(uuid="u-odd", name="Acme", attributes={"aliases": "not a list"})
    bare = SimpleNamespace(uuid="u-bare", name="Initech", attributes=None)

    index = scope["_build_alias_candidate_indexes"](
        [jane, barbara, other_barb, odd, bare]
    ).normalized_existing
    assert [n.uuid for n in index["jane rivers doe"]] == ["u-jane"]
    assert [n.uuid for n in index["jane doe"]] == ["u-jane"]
    assert [n.uuid for n in index["jane"]] == ["u-jane"], (
        "an alias equal to the name is not listed twice"
    )
    assert [n.uuid for n in index["barb"]] == ["u-barbara", "u-other"], (
        "two holders: the prompt decides"
    )
    assert [n.uuid for n in index["acme"]] == ["u-odd"] and [n.uuid for n in index["initech"]] == [
        "u-bare"
    ]
    assert "7" not in index and "" not in index
