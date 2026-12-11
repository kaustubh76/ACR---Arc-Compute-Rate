"""The Walrus worker: spool -> on chain? -> reproducible? -> Walrus -> read back -> recorded.

Each spooled item is a directory, and its stage is WHICH FILES EXIST — never a
flag in memory — so a crash at any point resumes at the right step:

    intent.json            written by the producer / the spend path, before sending
    bundle.json            the exact bytes that will be stored (prints: at spool
                           time; decisions: built once the Spent is found)
    sent.json              what the send returned (informational only)
    confirmed.json         the chain holds exactly what the intent said
    selfcheck.json         a FRESH process re-derived every confirmed print EXACT
    upload.intent.json     an upload was started
    upload.raw.json        the CLI's raw output, persisted BEFORE parsing
    upload.json            the parsed Morse result (entry id, blob id)
    readback.json          an aggregator served bytes whose sha256 matches
    record.intent.json     the EvidenceLedger tx hash, persisted BEFORE waiting
    record.json            the ledger holds the entry -> item moves to done/

Two rules carry the money-and-storage safety:

* An item with ``upload.raw.json`` is never uploaded again. A paid upload whose
  output we cannot parse is PARKED for a human, not retried into a second one.
* An item with ``record.intent.json`` re-checks that tx and the ledger before
  ever sending another. The ledger is write-once, so the worst case after any
  crash is one orphaned Walrus blob, never two different records.

Nothing is decided from a send's own report: a receipt timeout raises after
broadcast. Every "did it happen" is answered by reading the chain.
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from acr_oracle_client.evidence_spool import atomic_write

from .bundle import build_decision_bundle, sha256_hex
from .chain import KIND_DECISION, KIND_PRINT, decision_subject, print_subject
from .walrus import MorseError, Unavailable, blob_id_to_bytes32, parse_add_output

#: How long a spooled print may wait to appear on chain before it is declared
#: never-posted (a revert, a skipped post, a crash before the send).
NEVER_POSTED_AFTER_S = 2 * 3600
#: A sent record tx that has neither a receipt nor a ledger entry after this
#: long is re-sent (the ledger refuses a duplicate, so re-sending is safe).
RECORD_RESEND_AFTER_S = 600


# --- the ports the worker drives; real ones in acr_evidence.runtime ---------


class ChainPort:  # pragma: no cover - interface
    def find_print_payload(self, oracle: str, index_id: str, ts: int) -> dict | None: ...
    def find_spent(self, wallet: str, decision_hash: str, tx: str | None, at_wall: float,
                   block: int | None = None) -> dict | None: ...
    def entry(self, subject: bytes) -> dict | None: ...
    def send_record(self, kind: int, subjects: list[bytes], content_hash: bytes, blob_id: bytes,
                    morse_ref: str) -> str: ...
    def receipt_status(self, tx: str) -> int | None: ...
    def gas_ok(self) -> bool | None: ...


@dataclass
class Deps:
    spool: Path
    chain: ChainPort
    add_entry: Callable[[str, str, str, int], tuple[int, str, str]]
    fetch: Callable[[str], bytes]
    selfcheck: Callable[[Path, list[str]], tuple[bool, str]]
    balances: Callable[[], dict | None]
    publication: str
    network: str = "testnet"
    epochs: int = 53
    max_attempts: int = 8
    min_sui: float = 0.2
    min_wal: float = 0.2
    chain_id: int = 5042002
    collections: dict = field(default_factory=lambda: {"print": "prints", "decision": "decisions"})
    now: Callable[[], float] = time.time


# --- file helpers -----------------------------------------------------------


def _read(d: Path, name: str) -> dict | None:
    f = d / name
    return json.loads(f.read_text()) if f.exists() else None


def _write(d: Path, name: str, obj) -> None:
    atomic_write(d / name, json.dumps(obj, sort_keys=True, indent=1, default=str).encode())


def dirs(spool: Path) -> dict[str, Path]:
    out = {k: spool / k for k in ("items", "done", "dead")}
    for p in out.values():
        p.mkdir(parents=True, exist_ok=True)
    return out


def stage(d: Path) -> str:
    for name, st in (("record.json", "recorded"), ("readback.json", "readback"),
                     ("upload.json", "uploaded"), ("upload.raw.json", "upload-unparsed"),
                     ("selfcheck.json", "selfchecked"), ("confirmed.json", "confirmed")):
        if (d / name).exists():
            return st
    return "pending"


def attempts(d: Path) -> list[dict]:
    f = d / "attempts.jsonl"
    if not f.exists():
        return []
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()]


def _backoff_s(n: int) -> float:
    return min(3600.0, 60.0 * (2 ** max(0, n - 1)))


def ready(d: Path, now: float) -> bool:
    a = attempts(d)
    return not a or now >= a[-1]["at"] + _backoff_s(len(a))


def kill(deps: Deps, d: Path, reason: str, detail: str = "") -> str:
    _write(d, "reason.json", {"reason": reason, "detail": detail[:2000], "at": deps.now()})
    target = dirs(deps.spool)["dead"] / d.name
    if target.exists():
        shutil.rmtree(target)
    shutil.move(str(d), str(target))
    return f"dead:{reason}"


def fail(deps: Deps, d: Path, step: str, err: str, *, retryable: bool = True) -> str:
    with open(d / "attempts.jsonl", "a") as f:
        f.write(json.dumps({"step": step, "error": err[:1000], "at": deps.now()}) + "\n")
    if not retryable or len(attempts(d)) >= deps.max_attempts:
        return kill(deps, d, f"{step}-failed", err)
    return f"retry:{step}"


# --- steps ------------------------------------------------------------------


def _subjects(intent: dict, confirmed: dict) -> tuple[int, list[bytes]]:
    if intent["kind"] == "print":
        ts = int(intent["print_ts"])
        return KIND_PRINT, [print_subject(intent["oracle"], iid, ts)
                            for iid in sorted(confirmed["indices"])]
    return KIND_DECISION, [decision_subject(intent["wallet"], bytes.fromhex(intent["decision_hash"][2:]))]


def step_confirm(deps: Deps, d: Path, intent: dict) -> str:
    now = deps.now()
    if intent["kind"] == "print":
        found: dict[str, dict] = {}
        ts = int(intent["print_ts"])
        for iid, payload in sorted(intent["payloads"].items()):
            onchain = deps.chain.find_print_payload(intent["oracle"], iid, ts)
            if onchain is None:
                continue
            if onchain != payload:
                # Something else is on chain at this fixing: not ours to record.
                return kill(deps, d, "onchain-differs", json.dumps({iid: [payload, onchain]}))
            found[iid] = {"timestamp": ts}
        if not found:
            if now - float(intent.get("at_wall", now)) > NEVER_POSTED_AFTER_S:
                return kill(deps, d, "never-posted", json.dumps(_read(d, "sent.json") or {}))
            return "waiting:not-on-chain"
        missing = sorted(set(intent["payloads"]) - set(found))
        if missing and now - float(intent.get("at_wall", now)) <= NEVER_POSTED_AFTER_S:
            return "waiting:partial"  # give the slower posts a chance first
        _write(d, "confirmed.json", {"indices": found, "missing": missing, "at": now})
        return "confirmed"
    # decision
    sent = _read(d, "sent.json") or {}
    spent = deps.chain.find_spent(intent["wallet"], intent["decision_hash"], sent.get("tx"),
                                  float(intent.get("at_wall", now)), block=sent.get("block"))
    if spent is None:
        if now - float(intent.get("at_wall", now)) > NEVER_POSTED_AFTER_S:
            return kill(deps, d, "never-paid", json.dumps(sent))
        return "waiting:no-spent"
    raw = build_decision_bundle(intent, spent, chain_id=deps.chain_id)
    atomic_write(d / "bundle.json", raw)
    _write(d, "confirmed.json", {"spent": spent, "at": now})
    return "confirmed"


def step_selfcheck(deps: Deps, d: Path, intent: dict) -> str:
    if intent["kind"] != "print":
        _write(d, "selfcheck.json", {"skipped": "decisions are checked by their hash"})
        return "selfchecked"
    confirmed = _read(d, "confirmed.json") or {}
    ok, detail = deps.selfcheck(d / "bundle.json", sorted(confirmed.get("indices", {})))
    if not ok:
        # Never publish a bundle our own verifier would fail.
        return kill(deps, d, "nonreproducible", detail)
    _write(d, "selfcheck.json", {"exact": True, "detail": detail[:500], "at": deps.now()})
    return "selfchecked"


def step_upload(deps: Deps, d: Path, intent: dict) -> str:
    bal = deps.balances()
    if bal is not None and (bal.get("SUI", 0) < deps.min_sui or bal.get("WAL", 0) < deps.min_wal):
        return f"paused:low-balance SUI={bal.get('SUI', 0):.3f} WAL={bal.get('WAL', 0):.3f}"
    _write(d, "upload.intent.json", {"at": deps.now()})
    collection = deps.collections[intent["kind"]]
    code, out, err = deps.add_entry(d.name, str(d / "bundle.json"), collection, deps.epochs)
    if code != 0:
        e = MorseError(code, err or out)
        if e.halt:
            return f"halt:{e}"
        return fail(deps, d, "upload", str(e), retryable=e.retryable)
    # Persist the raw output FIRST: this upload is paid for, and an output we
    # cannot parse must park the item, never trigger a second upload.
    _write(d, "upload.raw.json", {"code": code, "stdout": out, "stderr": err, "at": deps.now()})
    return step_parse_upload(deps, d)


def step_parse_upload(deps: Deps, d: Path) -> str:
    raw = _read(d, "upload.raw.json") or {}
    try:
        r = parse_add_output(raw.get("stdout", ""))
    except Exception as exc:  # noqa: BLE001
        return f"parked:unparsed-upload ({exc})"
    _write(d, "upload.json", {"entry_id": r.entry_id, "blob_id": r.blob_id,
                              "blob_object_id": r.blob_object_id, "digest": r.digest,
                              "view_url": r.view_url})
    return "uploaded"


def step_readback(deps: Deps, d: Path) -> str:
    up = _read(d, "upload.json") or {}
    want = sha256_hex((d / "bundle.json").read_bytes())
    try:
        got = deps.fetch(up["blob_id"])
    except Unavailable as exc:
        return fail(deps, d, "readback", f"unavailable: {exc}")
    have = sha256_hex(got)
    if have != want:
        return kill(deps, d, "readback-mismatch", f"stored {want}, served {have}")
    _write(d, "readback.json", {"sha256": have, "bytes": len(got), "at": deps.now()})
    return "readback"


def morse_ref(deps: Deps, intent: dict, up: dict) -> str:
    return (f"morse:{deps.network}:{deps.publication}/{deps.collections[intent['kind']]}"
            f"/{up['entry_id']}")


def step_record(deps: Deps, d: Path, intent: dict) -> str:
    confirmed = _read(d, "confirmed.json") or {}
    up = _read(d, "upload.json") or {}
    kind, subjects = _subjects(intent, confirmed)
    content = sha256_hex((d / "bundle.json").read_bytes())
    entries = [deps.chain.entry(s) for s in subjects]
    clash = [e for e in entries if e is not None and e["contentHash"] != content]
    if clash:
        return kill(deps, d, "conflict", json.dumps(clash, default=str))
    todo = [s for s, e in zip(subjects, entries, strict=True) if e is None]
    if not todo:
        prev = _read(d, "record.intent.json") or {}
        _write(d, "record.json", {"tx": prev.get("tx"), "subjects": ["0x" + s.hex() for s in subjects],
                                  "content_hash": content, "blob_id": up["blob_id"],
                                  "morse_ref": morse_ref(deps, intent, up), "at": deps.now(),
                                  "adopted": not prev})
        return "recorded"
    prev = _read(d, "record.intent.json")
    if prev is not None:
        st = deps.chain.receipt_status(prev["tx"])
        if st is None and deps.now() - prev["at"] < RECORD_RESEND_AFTER_S:
            return "waiting:record-tx"
        if st == 1:  # mined, but entries not visible yet: read again next pass
            return "waiting:record-visible"
        # reverted, or vanished: fall through and send again (write-once makes this safe)
    gas = deps.chain.gas_ok()
    if gas is False:
        return "paused:low-arc-gas"
    try:
        tx = deps.chain.send_record(kind, todo, bytes.fromhex(content[2:]),
                                    blob_id_to_bytes32(up["blob_id"]), morse_ref(deps, intent, up))
    except Exception as exc:  # noqa: BLE001
        return fail(deps, d, "record", repr(exc))
    _write(d, "record.intent.json", {"tx": tx, "at": deps.now()})
    return "waiting:record-tx"


def advance(deps: Deps, d: Path) -> str:
    """Run one item as far as it will go now. Returns where it stopped."""
    intent = _read(d, "intent.json")
    if intent is None:
        return "skip:no-intent"
    last = ""
    for _ in range(8):
        st = stage(d)
        if st == "recorded":
            target = dirs(deps.spool)["done"] / d.name
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(d), str(target))
            return "done"
        if st == "pending":
            last = step_confirm(deps, d, intent)
        elif st == "confirmed":
            last = step_selfcheck(deps, d, intent)
        elif st == "selfchecked":
            last = step_upload(deps, d, intent)
        elif st == "upload-unparsed":
            last = step_parse_upload(deps, d)
        elif st == "uploaded":
            last = step_readback(deps, d)
        elif st == "readback":
            last = step_record(deps, d, intent)
        if not d.exists() or last.split(":")[0] in {"waiting", "paused", "parked", "retry",
                                                     "halt", "dead"}:
            return last
    return last


def run_once(deps: Deps) -> dict[str, str]:
    """One pass over every live item. ``halt`` stops the pass (auth problem)."""
    out: dict[str, str] = {}
    for d in sorted(dirs(deps.spool)["items"].iterdir()):
        if not d.is_dir() or not ready(d, deps.now()):
            continue
        r = advance(deps, d)
        out[d.name] = r
        if r.startswith("halt"):
            break
    return out


def status(spool: Path) -> dict:
    ds = dirs(spool)
    live = [d for d in ds["items"].iterdir() if d.is_dir()]
    by_stage: dict[str, int] = {}
    oldest = None
    for d in live:
        by_stage[stage(d)] = by_stage.get(stage(d), 0) + 1
        i = _read(d, "intent.json") or {}
        at = i.get("at_wall")
        if at is not None and (oldest is None or at < oldest):
            oldest = at
    dead = {}
    for d in ds["dead"].iterdir():
        r = _read(d, "reason.json") or {}
        dead[d.name] = r.get("reason", "?")
    return {"live": len(live), "by_stage": by_stage, "oldest_pending_at": oldest,
            "done": sum(1 for d in ds["done"].iterdir() if d.is_dir()), "dead": dead}


#: After a failed producer tick, try again this soon rather than at the next fixing.
RETRY_S = 60


def next_wake_s(now: float, step_s: int, failed: bool) -> float:
    """Seconds the producer sleeps before its next tick.

    A tick that worked sleeps to 45 s past the next fixing. A tick that FAILED
    retries in a minute: on 2026-12-11 one HTTP 429 from the Arc RPC at 06:00
    UTC cost the whole fixing, because the loop then slept for an hour. A retry
    is safe because `proof_press.tick` skips any fixing already spooled or
    already on the oracle, and it never waits past the next fixing.

    Here rather than in the script: `scripts/proof_press.py` re-execs itself at
    import to pin the BLAS threads, so a test cannot import it.
    """
    to_next = step_s - (now % step_s) + 45
    return min(RETRY_S, to_next) if failed else to_next
