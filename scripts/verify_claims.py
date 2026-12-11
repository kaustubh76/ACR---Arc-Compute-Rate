#!/usr/bin/env python
"""Check that the numbers in the README are still true.

This project's whole argument is that its claims are true, and its front door
states them. But numbers written into prose rot silently: every figure this
script found stale was correct the day it was typed, and nothing in the repo
noticed when the suites grew past it. `verify_live.py` proves the deployed
product; this proves the documentation.

The claims are **parsed out of the docs** and re-measured, rather than compared
against a second hardcoded list — a checker that carries its own copy of the
answer is a mirror, and drifts in step with whatever it was meant to catch.

Measuring costs real time (it collects the test suites), so the expensive checks
are skippable for a quick pass:

    uv run python scripts/verify_claims.py          # == make verify-claims
    CLAIMS_FAST=1 …                                 # skip suite collection

Hackathon-era documents (hackathon/) were audited once and are now frozen;
only what a user reads is held to reality.

Exit codes: 0 = every claim still holds; 1 = the README is lying.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: The README is the one document this audit holds to reality. It is the first
#: thing a user opens, and every number it states — suite sizes, the glossary,
#: the receipts archive, the CI shape, the deployed addresses — is re-measured
#: here so it cannot drift. Hackathon-era documents (now under hackathon/) were
#: once audited too; the older ones are frozen and no longer checked. The Mumbai
#: set is the exception — it is live submission copy, and its counts are held to
#: reality by FLOAT_DOC_CLAIMS below.
README = ROOT / "README.md"
AGENT_PASS = "hackathon/ethglobal-mumbai-2026/SUBMISSION-WORLD-AGENT-PASS.md"
IDKIT = "hackathon/ethglobal-mumbai-2026/SUBMISSION-WORLD-IDKIT.md"
FAST = os.environ.get("CLAIMS_FAST", "") not in ("", "0", "false")

_failures: list[str] = []


def check(ok: bool, label: str) -> bool:
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        _failures.append(label)
    return ok


#: Why the last measurement could not be made, per label. A measurement that
#: fails has to be able to say HOW, or every failure reads as the same shrug.
LAST_FAILURE: dict[str, str] = {}


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 900) -> str:
    """Capture a command's output; '' when it cannot run (never raises, so one
    missing toolchain reports itself instead of hiding every other claim)."""
    try:
        p = subprocess.run(
            cmd, cwd=cwd or ROOT, capture_output=True, text=True, timeout=timeout
        )
        return (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return f"__ERROR__ timed out after {timeout}s running {' '.join(cmd[:3])}…"
    except Exception as exc:  # noqa: BLE001 — a verdict beats a traceback
        return f"__ERROR__ {exc}"


def git_lines(args: list[str]) -> list[str] | None:
    """stdout lines for a git command, or None when git REFUSED.

    `run()` deliberately folds stderr into stdout so a missing toolchain reports
    itself. For measurements that is the wrong trade: in CI this turned
    `git log --oneline v1.0-submission..0aff288` — which fails outright in the
    shallow clone `actions/checkout` makes by default — into a three-line error
    message that got counted as THREE COMMITS, and the continuity claims were
    reported STALE against numbers that were never measured.

    A failure must not be able to look like a small answer. None means "could not
    measure", which is a different fact from "measured and it disagrees", and the
    caller is obliged to say which.
    """
    try:
        p = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=120
        )
    except Exception:  # noqa: BLE001 — a verdict beats a traceback
        return None
    if p.returncode != 0:
        return None
    return p.stdout.splitlines()


def claim(text: str, pattern: str) -> int | None:
    """The first integer a documented claim asserts, or None if the doc no
    longer phrases it that way — which is itself worth reporting, because a
    check silently matching nothing is a check that always passes."""
    m = re.search(pattern, text)
    return int(m.group(1).replace(",", "")) if m else None


#: The architecture canvas states the suite sizes on two of its cards, and
#: docs/ARCHITECTURE-DIAGRAM.md advertises that canvas as "implementation-accurate" — so those are
#: claims, not decoration. They rotted to 289 py / 81 terminal against a suite of
#: 367 / 95 for exactly the reason the deck rotted before it was parsed here:
#: nothing read them. The sentence lives in three committed files (the generator,
#: the canvas it writes, and the SVG the deck renders from it); the canvas and
#: the SVG are both checked, because "edited the generator, forgot `make
#: diagram`" has already happened twice in this history.
DIAGRAM = ROOT / "acr_architecture.excalidraw"
DIAGRAM_SVG = ROOT / "docs" / "assets" / "acr_architecture.preview.svg"
#: Matches both spellings the canvas uses — "TESTS · N py + N forge + …" on the
#: verification card and "N py · N forge · … — green" on the metrics card. Only
#: the separator differs.
SUITES_RE = re.compile(
    r"(\d+)\s*py\s*[·+]\s*(\d+)\s*forge\s*[·+]\s*(\d+)\s*terminal\s*[·+]\s*(\d+)\s*agent"
)


def diagram_suite_claims(path: Path) -> list[tuple[int, ...]]:
    """Every (py, forge, terminal, agent) tuple an artefact states.

    A list rather than a first match on purpose: two cards say this, and a card
    edited alone must report as a disagreement instead of hiding behind its twin.
    """
    if not path.exists():
        return []
    text = path.read_text()
    if path.suffix == ".excalidraw":
        doc = json.loads(text)
        text = "\n".join(
            e.get("text", "") for e in doc["elements"] if e.get("type") == "text"
        )
    return [tuple(int(g) for g in m) for m in SUITES_RE.findall(text)]


# --- the measurements -------------------------------------------------------


@cache
def measured_pytest() -> int | None:
    """Collected, not executed — cheap, and it counts the anvil-gated tests that
    SKIP on a machine without a node. Deliberately not `-q`: that suppresses the
    very summary line this needs."""
    out = run(["uv", "run", "pytest", "packages", "services", "tests",
               "-p", "no:cacheprovider", "--collect-only"])
    m = re.search(r"(\d+)\s+tests? collected", out)
    return int(m.group(1)) if m else None


@cache
def pytest_verdict() -> tuple[int, int] | None:
    """(passed, failed) from a REAL run — the question `--collect-only` cannot ask.

    `measured_pytest` counts COLLECTION, and that is the right number for the
    docs: it is stable across machines and it includes the anvil-gated tests
    that skip without a node. What it cannot do is notice that a test failed.
    The documents it gates say "**N passed**" and print a ✅, so for as long as
    this did not exist a fully red suite reported green on every count claim in
    every document — which is exactly what happened on 2026-09-10, when a
    genuinely broken test sat behind a green audit.

    Costly by construction, so CLAIMS_FAST skips it and says so rather than
    passing silently. In CI that is covered: the python job runs the suite
    itself and goes red on its own. The gap this closes is the local one, where
    a green audit is read as "the suite passes".
    """
    # NO `-q` HERE. pyproject's addopts already supplies one, so adding a
    # second makes it `-qq`, and `-qq` suppresses the very summary line this
    # parses — the run goes green, the parse finds nothing, and the check
    # reports "could not run it", which is indistinguishable from a missing
    # toolchain. Measured: that is exactly what happened on the first attempt.
    # ITS OWN BUDGET. `run`'s 900 s default was sized when this suite took ~336 s
    # (2026-09-28). It is now 565–805 s under `.venv/bin/python -m pytest` plus
    # ~60 s of `uv run` startup, so the measurement became MARGINAL: on
    # 2026-10-01 the same tree passed this gate twice and reported "could not
    # measure" three times, which sent me chasing a venv lock that did not
    # exist. A budget that trips on a healthy suite makes "could not measure"
    # meaningless, and the gate's whole value is that it means something.
    out = run(["uv", "run", "pytest", "packages", "services", "tests",
               "-p", "no:cacheprovider", "--tb=no"], timeout=2400)
    if out.startswith("__ERROR__"):
        LAST_FAILURE["python suite"] = out.removeprefix("__ERROR__ ").strip()
        return None
    failed = int(m.group(1)) if (m := re.search(r"(\d+) failed", out)) else 0
    passed = int(m.group(1)) if (m := re.search(r"(\d+) passed", out)) else 0
    errors = int(m.group(1)) if (m := re.search(r"(\d+) errors?", out)) else 0
    if passed == 0 and failed == 0 and errors == 0:
        return None  # could not read a summary at all — not "nothing failed"
    return passed, failed + errors


@cache
def measured_forge() -> int | None:
    """Plain `forge test` — `--summary` prints a table and moves the one-line
    total out of reach."""
    out = run(["forge", "test"], cwd=ROOT / "contracts")
    m = re.search(r"(\d+) tests? passed", out)
    return int(m.group(1)) if m else None


@cache
def measured_terminal() -> int | None:
    out = run(["npm", "test"], cwd=ROOT / "apps" / "terminal")
    # `node --test` reports TAP ("# pass 12") on node 20, which is what CI pins,
    # and the spec reporter ("i pass 12") on newer node. Accept both: matching
    # only CI's format meant a developer on a current runtime saw every terminal
    # claim reported as unmeasurable, which reads exactly like documentation
    # that has drifted — and the fix for that looks like editing the docs.
    m = re.search(r"^# pass (\d+)$", out, re.M) or re.search(r"^\D? ?pass (\d+)$", out, re.M)
    return int(m.group(1)) if m else None


@cache
def measured_glossary() -> int | None:
    out = run(["uv", "run", "python", "scripts/check_glossary_coverage.py"])
    m = re.search(r"all (\d+) uncommon diagram terms", out)
    return int(m.group(1)) if m else None


def measured_matchstick() -> int | None:
    """The subgraph mappings' own suite.

    A fifth measurement rather than a fifth column across seven docs: the file
    already argues that a claim should be parsed out of the docs rather than
    carried twice, and the same logic says one new checker beats one new number
    in every deck. Costly — `graph test` compiles WASM — so CLAIMS_FAST skips it.
    """
    out = run(["npx", "graph", "test"], cwd=ROOT / "graph")
    m = re.search(r"All (\d+) tests passed", out)
    return int(m.group(1)) if m else None


@cache
def measured_forge_event() -> int | None:
    """The contract suite as the ETHGlobal event had it: plain `forge test`
    minus every test file added after EVENT_END.

    The event's write-ups quote the suite a judge could run on submission
    day. Counting today's suite against them made the next track's tests
    (EvidenceLedger, 14) read as the event's docs drifting, and the only
    "fix" on offer was to raise a number in submission copy past what was
    submitted. Files MODIFIED after the event would still be counted. There
    were none when this was written; if one appears, this is the place to
    say how to treat it."""
    added = run(["git", "diff", "--name-only", "--diff-filter=A",
                 f"{EVENT_END}..HEAD", "--", "contracts/test"], cwd=ROOT)
    paths = [p.removeprefix("contracts/") for p in (added or "").split() if p.endswith(".sol")]
    cmd = ["forge", "test"]
    if paths:
        cmd += ["--no-match-path", paths[0] if len(paths) == 1 else "{" + ",".join(paths) + "}"]
    out = run(cmd, cwd=ROOT / "contracts")
    m = re.search(r"(\d+) tests? passed", out)
    return int(m.group(1)) if m else None


@cache
def measured_forge_float() -> int | None:
    """Just the Float suites. A subtotal the submission states separately, and
    which no total can vouch for: `74` and `75` sat in two documents while the
    three files held 80."""
    out = run(["forge", "test", "--match-path", "test/Float*"], cwd=ROOT / "contracts")
    m = re.search(r"(\d+) tests? passed", out)
    return int(m.group(1)) if m else None


@cache
def measured_float_unit() -> int | None:
    out = run(["npm", "test"], cwd=ROOT / "float")
    m = re.search(r"^# pass (\d+)$", out, re.M) or re.search(r"^\D? ?pass (\d+)$", out, re.M)
    return int(m.group(1)) if m else None


def measured_float_checks() -> int | None:
    """How many acceptance checks `verify.ts` actually contains.

    Counted from the SOURCE, not from a run, which is the whole point: the
    acceptance harness needs a live chain and funded keys, so a check that
    measured it could only ever run on the operator's laptop. Distinct `T`-ids
    are a static fact about the file, so this one is cheap, needs no chain, and
    stays on under CLAIMS_FAST — and it is the claim that actually drifted, when
    adding T0 left four documents saying eleven.
    """
    src = ROOT / "float" / "src" / "bin" / "verify.ts"
    if not src.exists():
        return None
    ids = set(re.findall(r'check\(\s*"(T\d+)"', src.read_text()))
    return len(ids) or None


@cache
def _collected(rel: tuple[str, ...]) -> int | None:
    """Tests COLLECTED under these files.

    Collection, not execution, for the same reason `measured_pytest` chooses it:
    the number is stable across machines and it counts the anvil-gated tests
    that SKIP where there is no node, which is what a reader re-running the
    document's command on a laptop will see claimed.
    """
    missing = [r for r in rel if not (ROOT / r).exists()]
    if not rel or missing:
        return None
    out = run(["uv", "run", "pytest", *rel, "-p", "no:cacheprovider", "--collect-only"])
    m = re.search(r"(\d+)\s+tests? collected", out)
    return int(m.group(1)) if m else None


def measured_world_suites() -> int | None:
    """The World and gate suites, counted from the command the document PRINTS.

    Deliberately not a list in this file. The write-up's promise is that its
    numbers are re-derivable by the command beside them, so the honest
    measurement runs that command's own file list: add a seventh suite to the
    document and the count it is held to moves with it, while a list kept here
    would have drifted exactly the way the nine hand-copied numbers did.
    """
    doc = ROOT / AGENT_PASS
    if not doc.exists():
        return None
    m = re.search(r"test_\{([^}]+)\}\.py", doc.read_text())
    if m is None:
        return None
    names = [n.strip() for n in m.group(1).split(",") if n.strip()]
    return _collected(tuple(f"services/index_api/tests/test_{n}.py" for n in names))


def measured_guest_tests() -> int | None:
    """The guest server's own suite — the one the IDKit write-up cites."""
    return _collected(("services/index_api/tests/test_floatguest.py",))


def measured_gate_onchain() -> int | None:
    """The on-chain gate suite, which runs against a real vault or skips."""
    return _collected(("services/index_api/tests/test_floatgate_onchain.py",))


#: Count claims in the Float and submission documents: (file, label, pattern,
#: measure, costly).
#:
#: These were exempt for years because `hackathon/` held frozen, post-hoc
#: write-ups. The Mumbai set is not that — it is live submission copy whose own
#: stated premise is "every claim below is re-derivable by a command", which
#: makes an unchecked number in it worse than an unchecked number anywhere else.
#: Nine had drifted, and two pairs disagreed with each OTHER about one quantity
#: (294 vs 295 contract tests, 74 vs 75 Float tests) — the signature of a number
#: hand-copied into nine places with nothing reading any of them.
#: The event baseline, from CONTINUITY.md section 1. The diff statistics in the
#: submission are measured against it.
EVENT_BASELINE = "6e6a827"

#: ...and the event's END: the last commit before the 2026-11-07 09:00 IST
#: submission deadline. Until this existed the range ran to HEAD, so every
#: commit after the event counted as the event's work. The next track built
#: on this branch (Walrus Proof-of-Print, 28 commits) took "154 commits"
#: from 9.9% drift to 23% without the event changing at all. The 10% band
#: was sized for an event still in progress. After the event it only
#: delayed a red that every later commit made permanent. Measured to this
#: end: 170 commits (9.4%) and 40,832 hand-written insertions (6.3%).
EVENT_END = "327ea57"

#: WHAT IS NOT WORK. Counting a vendored `forge-std` as "lines added during the
#: event" inflates the figure by three quarters, and the submission's own
#: statistics table said 8,383 insertions for most of the event against a true
#: 78,524 — because nothing gated it. These were the only numbers in the
#: submission that nothing measured, and the only ones that drifted. The
#: exclusions live here, where they are reviewable, rather than inside a doc.
_NOT_WORK_PREFIX = (
    "contracts/lib/",      # vendored forge-std: committed, not authored
    "docs/assets/",        # generated by `make diagram`
    "anchors/",            # a refreshed market basket: data, not logic
    "float/studio/policy.generated.json",
)
_NOT_WORK_SUFFIX = ("package-lock.json", ".excalidraw")


def _is_handwritten(path: str) -> bool:
    return not (path.startswith(_NOT_WORK_PREFIX) or path.endswith(_NOT_WORK_SUFFIX))


def measured_event_commits() -> int | None:
    """Commits in the event: from the frozen baseline to its end."""
    out = run(["git", "rev-list", "--count", f"{EVENT_BASELINE}..{EVENT_END}"], cwd=ROOT)
    m = re.search(r"\b(\d+)\b", out or "")
    return int(m.group(1)) if m else None


def measured_handwritten_insertions() -> int | None:
    """Insertions in the event (baseline to end), excluding vendored, generated and data
    files. This is the number the submission claims as work."""
    out = run(["git", "diff", "--numstat", f"{EVENT_BASELINE}..{EVENT_END}"], cwd=ROOT)
    total, seen = 0, False
    for line in (out or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        if _is_handwritten(parts[2]):
            total += int(parts[0])
            seen = True
    return total if seen else None


FLOAT_DOC_CLAIMS: tuple[tuple[str, str, str, object, bool], ...] = (
    ("hackathon/ethglobal-mumbai-2026/SUBMISSION.md", "contract tests",
     r"\| (\d+) contract tests", measured_forge_event, True),
    ("hackathon/ethglobal-mumbai-2026/SUBMISSION.md", "float unit tests",
     r"contract tests, (\d+) unit tests", measured_float_unit, True),
    ("hackathon/ethglobal-mumbai-2026/SUBMISSION.md", "acceptance checks",
     r"\| (\w+) acceptance checks on a live chain", measured_float_checks, False),
    ("hackathon/ethglobal-mumbai-2026/CONTINUITY.md", "float tests",
     r"\*\*(\d+) tests\*\*", measured_forge_float, True),
    ("hackathon/ethglobal-mumbai-2026/CONTINUITY.md", "contract tests",
     r"forge test\s+# (\d+) tests", measured_forge_event, True),
    ("hackathon/ethglobal-mumbai-2026/RUNBOOK.md", "acceptance checks",
     r'"(\w+) checks, re-derivable', measured_float_checks, False),
    ("float/README.md", "contract tests",
     r"forge test\s+# (\d+) tests", measured_forge, True),
    ("float/README.md", "float unit tests",
     r"# (\d+) unit tests", measured_float_unit, True),
    ("float/README.md", "acceptance checks",
     r"# (\d+) checks against the live chain", measured_float_checks, False),
    ("float/README.md", "acceptance checks (prose)",
     r"the (\w+) checks above", measured_float_checks, False),
    ("float/studio/README.md", "float tests",
     r"the sleeves, or their\s+(\d+) tests", measured_forge_float, True),
    #: The two World write-ups make the same promise in the same words, so they
    #: get held to it the same way. Both drifted within a day of being written.
    (AGENT_PASS, "World and gate suites",
     r"\| (\d+) tests across the World and gate suites", measured_world_suites, False),
    (AGENT_PASS, "on-chain gate tests",
     r"\((\d+) tests, against a real vault", measured_gate_onchain, False),
    (IDKIT, "guest server tests",
     r"\| (\d+) tests over the guest server", measured_guest_tests, False),
)

#: Prose states small counts as words. A check that only read digits would have
#: passed over "Eleven acceptance checks" without comment, which is the failure
#: mode this whole file exists to prevent.
_WORDS = {
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20,
}


def stated_number(raw: str) -> int | None:
    """An integer from a doc's own wording, digits or word, or None."""
    raw = raw.strip().replace(",", "")
    if raw.isdigit():
        return int(raw)
    return _WORDS.get(raw.lower())


def measured_ci_jobs() -> int:
    """Jobs in ci.yml — top-level keys under `jobs:`, counted from the file so a
    new job shows up here without anyone remembering to say so."""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    body = text.split("\njobs:", 1)[-1]
    return len(re.findall(r"^  ([a-z][\w-]*):", body, re.M))


def measured_workflows() -> int:
    return len(list((ROOT / ".github" / "workflows").glob("*.yml")))


# --- the checks -------------------------------------------------------------



def check_event_statistics() -> None:
    """The submission's own diff statistics, checked WITH A TOLERANCE.

    These moved with every commit while the event ran, so exact equality would
    have made the gate go red the moment anyone committed — a check that cannot be satisfied gets deleted,
    and then the number rots again. What actually went wrong was an
    ORDER-OF-MAGNITUDE drift: the table said 8,383 insertions and 13 commits
    for most of the event, against a true 78,524 and 154, because nothing
    measured it. A 10% band catches that and ignores ordinary progress.

    Both numbers are printed either way, so a reader always sees the measured
    value next to the claimed one even when the check passes.
    """
    print(f"\nThe event's own diff statistics ({EVENT_BASELINE}..{EVENT_END}, the event's end; held to a 10% band)")
    want = [
        ("CONTINUITY.md commits", "hackathon/ethglobal-mumbai-2026/CONTINUITY.md",
         r"6e6a827\.\.HEAD\s+# ([\d,]+) commits", measured_event_commits),
        ("CONTINUITY.md hand-written insertions", "hackathon/ethglobal-mumbai-2026/CONTINUITY.md",
         r"\| \*\*hand-written\*\* \| \*\*([\d,]+)\*\*", measured_handwritten_insertions),
        ("SUBMISSION.md hand-written insertions", "hackathon/ethglobal-mumbai-2026/SUBMISSION.md",
         r"\*\*([\d,]+) hand-written insertions", measured_handwritten_insertions),
    ]
    for label, rel, pattern, measure in want:
        path = ROOT / rel
        if not path.exists():
            check(False, f"{label}: {rel} is gone")
            continue
        m = re.search(pattern, path.read_text())
        if m is None:
            check(False, f"{label}: no claim found — has it been reworded?")
            continue
        stated = stated_number(m.group(1))
        actual = measure()
        if stated is None or actual is None:
            check(False, f"{label}: could not read or measure it")
            continue
        drift = abs(actual - stated) / actual if actual else 0
        check(
            drift <= 0.10,
            f"{label}: doc says {stated:,}, measured {actual:,}"
            + (f" — {drift * 100:.0f}% drift, over the 10% band" if drift > 0.10
               else f" ({drift * 100:.1f}% drift, inside the band)"),
        )

def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    readme = README.read_text()

    print("ACR claim audit — does the README still tell the truth?")
    if FAST:
        print("  (CLAIMS_FAST — forge/terminal re-runs skipped; python count still measured)")

    print("\ntest counts (README · Measured numbers)")
    # `costly` decides what CLAIMS_FAST may skip. The python count is NOT
    # costly — `--collect-only` executes nothing — and skipping it once cost
    # the audit its sharpest check: CI ran green for days over a doc that said
    # 248 against a suite of 260. Only `forge test`, `npm test` and matchstick,
    # which genuinely re-run suites other CI jobs already ran, are skippable.
    for label, pattern, measure, costly in (
        ("python suite", r"\*\*(\d+) py\*\*", measured_pytest, False),
        ("forge suite", r"\*\*(\d+) forge\*\*", measured_forge, True),
        ("terminal suite", r"\*\*(\d+) terminal\*\*", measured_terminal, True),
        ("subgraph suite", r"\*\*(\d+) matchstick\*\*", measured_matchstick, True),
        ("glossary", r"glossary \*\*(\d+)/\d+\*\*", measured_glossary, False),
    ):
        stated = claim(readme, pattern)
        if stated is None:
            check(False, f"{label}: no claim found in README — has it been reworded?")
            continue
        if FAST and costly:
            print(f"  · {label}: claims {stated} (not measured)")
            continue
        actual = measure()
        if actual is None:
            # Name WHICH failure. A timeout on a healthy suite and an absent
            # toolchain are different problems, and printing one sentence for
            # both is how a real stall gets read as a missing binary — the same
            # trap `git_lines` above was written to avoid.
            why = LAST_FAILURE.get(label) or "toolchain missing, or the output did not parse"
            check(False, f"{label}: could not measure — {why}")
            continue
        check(actual == stated, f"{label}: README says {stated}, measured {actual}")

    # The question every count above is incapable of asking: does the suite
    # actually PASS? A count produced by `--collect-only` executes nothing, so
    # a red suite and a green one are identical to it.
    if FAST:
        print("  · python suite actually passes: not measured (CLAIMS_FAST)")
    else:
        verdict = pytest_verdict()
        if verdict is None:
            check(False, "python suite: could not run it to see whether it passes")
        else:
            passed, failed = verdict
            check(failed == 0,
                  f"python suite actually PASSES: {passed} passed, {failed} failed")

    print("\nthe architecture diagram (README calls it implementation-accurate)")
    canvas = diagram_suite_claims(DIAGRAM)
    svg = diagram_suite_claims(DIAGRAM_SVG)
    if not canvas:
        check(False, "diagram: no '<n> py · <n> forge · <n> terminal · <n> agent' "
                     "claim found — has a card been reworded?")
    else:
        # Both cheap, and both on even under CLAIMS_FAST: they catch a skipped
        # `make diagram`, which is how the SVG once kept 289 after the canvas
        # was fixed. Neither runs a suite.
        check(len(set(canvas)) == 1,
              f"diagram: its two cards agree with each other {sorted(set(canvas))}")
        check(sorted(set(svg)) == sorted(set(canvas)),
              f"diagram: docs/assets/*.svg matches the canvas (svg says {sorted(set(svg))})")
        py, forge, term, _agent = canvas[0]
        for label, stated, measure, costly in (
            ("diagram python count", py, measured_pytest, False),
            ("diagram forge count", forge, measured_forge, True),
            ("diagram terminal count", term, measured_terminal, True),
        ):
            if FAST and costly:
                print(f"  · {label}: claims {stated} (not measured)")
                continue
            actual = measure()
            if actual is None:
                check(False, f"{label}: could not measure (toolchain missing?)")
                continue
            check(actual == stated, f"{label}: diagram says {stated}, measured {actual}")

    print("\nFloat and the Mumbai submission (live copy, not frozen write-ups)")
    for rel, label, pattern, measure, costly in FLOAT_DOC_CLAIMS:
        path = ROOT / rel
        # Last two components, because `float/README.md` and
        # `float/studio/README.md` both state counts and a bare basename would
        # report two different files under one indistinguishable name.
        name = f"{'/'.join(Path(rel).parts[-2:])} {label}"
        if not path.exists():
            check(False, f"{name}: {rel} is gone — has the submission moved?")
            continue
        m = re.search(pattern, path.read_text())
        if m is None:
            # A pattern that matches nothing is a check that always passes, so
            # this is a failure and not a skip.
            check(False, f"{name}: no claim found — has it been reworded?")
            continue
        stated = stated_number(m.group(1))
        if stated is None:
            check(False, f'{name}: cannot read "{m.group(1)}" as a number')
            continue
        if FAST and costly:
            print(f"  · {name}: claims {stated} (not measured)")
            continue
        actual = measure()
        if actual is None:
            check(False, f"{name}: could not measure (toolchain missing?)")
            continue
        check(actual == stated, f"{name}: doc says {stated}, measured {actual}")

    check_event_statistics()

    print("\nthe receipts archive (the number a reader is most likely to spot-check)")
    # This once rotted to 11 in three places while the archive held 31, because
    # no check read the file. The ledger is the source; the README states it.
    ledger = ROOT / "services" / "index_api" / "index_api" / "receipts_live.jsonl"
    rows, payers = [], {}
    for ln in (ledger.read_text().splitlines() if ledger.exists() else []):
        if not ln.strip():
            continue
        try:
            who = str(json.loads(ln).get("payer", "")).lower()
        except Exception:
            continue
        rows.append(ln)
        payers[who] = payers.get(who, 0) + 1
    stated = claim(readme, r"\*\*(\d+)\*\* real Gateway x402 settlements")
    if stated is None:
        check(False, "receipts: no count found in README — has it been reworded?")
    else:
        check(stated == len(rows), f"receipts: README says {stated}, the archive holds {len(rows)}")
    stated_payers = claim(readme, r"from \*\*(\d+)(?:\*\*)? distinct payers")
    if stated_payers is None:
        check(False, "receipts: README states no payer count I can parse")
    else:
        check(stated_payers == len(payers),
              f"receipts: README says {stated_payers} payer(s), the archive has {len(payers)}")

    print("\nCI shape")
    stated_jobs = claim(readme, r"\*\*(\d+) jobs\*\*")
    jobs = measured_ci_jobs()
    if stated_jobs is None:
        check(False, "CI: no '**<n> jobs**' claim found in README")
    else:
        check(jobs == stated_jobs, f"CI jobs: README says {stated_jobs}, ci.yml defines {jobs}")
    check(
        "keeper" in readme,
        f"README says what keeps the venue alive ({measured_workflows()} workflow files exist)",
    )

    print("\naddresses named in the README match the live deploy")
    from acr_core import get_settings

    s = get_settings()
    checked = 0
    for label, addr in (
        ("oracle", s.oracle_address),
        ("oracle v2", getattr(s, "oracle_v2_address", "")),
        ("registry", s.registry_address),
        ("futures venue", s.futures_address),
        ("feed-access attestor", s.attestor_address),
        ("receipt mirror", getattr(s, "receipt_mirror_address", "")),
        ("human-id mirror", getattr(s, "humanid_mirror_address", "")),
    ):
        if not addr:
            continue
        checked += 1
        check(addr.lower() in readme.lower(), f"{label} {addr[:12]}… appears in the README")

    # AND from a COMMITTED source, because the loop above reads `.env` — which a
    # CLONE DOES NOT HAVE. For anyone but the operator every address was empty,
    # `continue` skipped all seven, and this section printed its header and
    # nothing at all while the audit still reported "every documented number
    # still holds". Found on 2026-11-06 by running this script inside a fresh
    # clone of the public repo, which is the only way it could have shown up.
    #
    # `graph/networks.json` is tracked, needs no secrets, and carries BOTH
    # chains rather than whichever one `.env` happens to point at — so this is
    # also twice the coverage, not merely a clone-safe version of it.
    nets = ROOT / "graph" / "networks.json"
    if nets.exists():
        for net, entries in sorted(json.loads(nets.read_text()).items()):
            for name, cfg in sorted((entries or {}).items()):
                addr = (cfg or {}).get("address", "")
                if not addr:
                    continue
                checked += 1
                check(
                    addr.lower() in readme.lower(),
                    f"{net} {name} {addr[:12]}… appears in the README",
                )

    # A section that proved NOTHING must say so, rather than read as a pass.
    check(checked > 0, f"the README's addresses were actually checked ({checked} of them)")

    print("\nevidence integrity")
    # An on-chain identifier that differs from another by one character is a
    # typo in evidence — the worst kind, because it still looks like evidence.
    tokens: dict[str, set[str]] = {}
    scanned = [README] + [
        q
        for pattern in ("*.md", "*.svg")
        for q in sorted((ROOT / "docs").rglob(pattern))
    ]
    for path in scanned:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:  # pragma: no cover - unreadable file reports as no tokens
            continue
        for tok in re.findall(r"0x[0-9a-fA-F]{8,}", text):
            tokens.setdefault(tok.lower(), set()).add(str(path.relative_to(ROOT)))

    divergent: list[str] = []
    keys = sorted(tokens)
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            if len(a) != len(b):
                continue
            if sum(1 for x, y in zip(a, b, strict=True) if x != y) == 1:
                divergent.append(
                    f"{a[:14]}… ({', '.join(sorted(tokens[a]))}) vs "
                    f"{b[:14]}… ({', '.join(sorted(tokens[b]))})"
                )
    check(not divergent,
          f"no two on-chain identifiers in README or docs/ differ by one character "
          f"({len(keys)} scanned)")
    for d in divergent:
        print(f"      {d}")

    # Naming a test is the strongest claim a document here makes: go run this
    # one and watch it hold. A RENAMED test turns that into a citation of
    # nothing, which still reads like evidence — the same failure as an address
    # that is one character off, a layer up. This nearly landed on 2026-11-06,
    # when a test was renamed four ways in a single commit and only luck meant
    # no write-up had cited the old name.
    #
    # Scoped to the LIVE submission copy. The older `hackathon/` sets are
    # frozen, post-hoc write-ups whose test names are a record of what the
    # suite was called then, so holding them to today's suite would be wrong.
    # BOTH languages, because the live copy cites both and a one-language scan
    # reports the other one's tests as missing. That is not hypothetical: the
    # first run of this check called two REAL Forge tests dangling.
    defined: set[str] = set()
    for top, pattern, expr in (
        ("packages", "test_*.py", r"^def (test_[A-Za-z0-9_]+)"),
        ("services", "test_*.py", r"^def (test_[A-Za-z0-9_]+)"),
        ("tests", "test_*.py", r"^def (test_[A-Za-z0-9_]+)"),
        ("contracts", "*.t.sol", r"function\s+(test_[A-Za-z0-9_]+)\s*\("),
        ("float", "*.t.sol", r"function\s+(test_[A-Za-z0-9_]+)\s*\("),
    ):
        base = ROOT / top
        if not base.is_dir():
            continue
        for f in sorted(base.rglob(pattern)):
            # `contracts/out/` holds DIRECTORIES named `*.t.sol` — that is
            # forge's artifact layout, and rglob walks straight into them. The
            # build trees are excluded outright: `lib/` is vendored forge-std,
            # whose tests are nobody's claim here.
            if not f.is_file() or {"out", "cache", "lib", "node_modules"} & set(f.parts):
                continue
            defined |= set(re.findall(expr, f.read_text(errors="ignore"), re.M))

    live_copy = sorted((ROOT / "hackathon" / "ethglobal-mumbai-2026").glob("*.md"))
    live_copy.append(ROOT / "docs" / "WORLD_DEBRIEF.md")
    dangling: list[str] = []
    citations = 0
    for path in live_copy:
        if not path.exists():
            continue
        # `(?!\.py)` keeps module PATHS out of it: `test_floatgate.py` is a file
        # the reader is told to run, not a function this could look up.
        for name in sorted(
            set(re.findall(r"\b(test_[A-Za-z0-9_]+)\b(?!\.py)",
                           path.read_text(encoding="utf-8", errors="ignore")))
        ):
            citations += 1
            if name not in defined:
                dangling.append(f"{path.relative_to(ROOT)} cites {name}, which no file defines")
    check(
        not dangling,
        f"every test the live submission copy names by hand exists "
        f"({citations} citations against {len(defined)} defined tests)",
    )
    for d in dangling:
        print(f"      {d}")

    print()
    if _failures:
        print(f"claims: {len(_failures)} STALE — the README is ahead of, or behind, reality")
        for f in _failures:
            print(f"    ✗ {f}")
        sys.exit(1)
    print("claims: EVERY DOCUMENTED NUMBER STILL HOLDS")
    sys.exit(0)


if __name__ == "__main__":
    main()
