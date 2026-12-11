"""The verifier: from a ledger entry to "these exact integers came from these bytes".

Needs no key and no configuration beyond public addresses. Every check is
reported with what it compared, and the outcome is ONE class — so "the blob is
gone" (unavailable) can never be read as "the print is false" (mismatch), and
"recomputed on a different BLAS" (drift) can never be read as either.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from statistics import median

from . import SCHEMA_DECISION, SCHEMA_PRINT
from . import chain as ch
from .bundle import BundleError, canonical_bytes, parse_bundle, payload_of, producer_fingerprint
from .walrus import Unavailable, bytes32_to_blob_id, fetch_blob

# Result classes, worst-first within each family.
EXACT = "EXACT"
DRIFT = "DRIFT"
PENDING = "PENDING"
UNAVAILABLE = "UNAVAILABLE"
NOT_RECORDED = "NOT_RECORDED"
CONTENT_MISMATCH = "CONTENT_MISMATCH"
BUNDLE_INVALID = "BUNDLE_INVALID"
NOT_ON_CHAIN = "NOT_ON_CHAIN"
POLICY_MISMATCH = "POLICY_MISMATCH"
VALUE_MISMATCH = "VALUE_MISMATCH"
PREIMAGE_MISMATCH = "PREIMAGE_MISMATCH"
SPENT_NOT_FOUND = "SPENT_NOT_FOUND"
SPENT_MISMATCH = "SPENT_MISMATCH"

EXIT = {EXACT: 0, DRIFT: 4, PENDING: 3, UNAVAILABLE: 3}

#: A recorded print younger than this with no ledger entry is PENDING, not missing.
PENDING_GRACE_S = 1800

WAD_FIELDS = ("value", "ciLo", "ciHi")
USDC_FIELDS = ("attackCostPerBp", "humanAdjustedBound")
DRIFT_REL = 1e-12


@dataclass
class Check:
    name: str
    status: str  # "pass" | "fail" | "warn" | "skip"
    detail: str = ""


@dataclass
class Report:
    kind: str
    subject: str
    result: str = ""
    checks: list[Check] = field(default_factory=list)
    facts: dict = field(default_factory=dict)

    def add(self, name, status, detail=""):
        self.checks.append(Check(name, status, detail))

    def done(self, result: str) -> Report:
        self.result = result
        return self

    @property
    def exit_code(self) -> int:
        return EXIT.get(self.result, 1)

    def as_dict(self) -> dict:
        return {"kind": self.kind, "subject": self.subject, "result": self.result,
                "exit_code": self.exit_code, "facts": self.facts,
                "checks": [c.__dict__ for c in self.checks]}


@dataclass
class Ctx:
    w3: object
    ledger: str
    oracle: str
    aggregators: list[str]
    chain_id: int
    wallet: str = ""
    #: Wallets to look a decision up under when ``wallet`` is not given. The
    #: ledger subject is keccak(2, wallet, decisionHash), so the wallet is part
    #: of what is proven, never inferred from the bundle.
    wallets: tuple[str, ...] = ()


def sha256_0x(raw: bytes) -> str:
    return "0x" + hashlib.sha256(raw).hexdigest()


# --- prints -----------------------------------------------------------------


def _classify_values(onchain: dict[str, str], recomputed: dict[str, str]) -> tuple[str, dict]:
    diff = {k: (onchain[k], recomputed.get(k)) for k in onchain if onchain[k] != recomputed.get(k)}
    if not diff:
        return EXACT, {}
    drift_ok = True
    for k, (a, b) in diff.items():
        if k in WAD_FIELDS and b is not None:
            a_i, b_i = int(a), int(b)
            if abs(a_i - b_i) > DRIFT_REL * max(abs(a_i), 1):
                drift_ok = False
        elif k in USDC_FIELDS and b is not None:
            if abs(int(a) - int(b)) > 1:
                drift_ok = False
        else:
            drift_ok = False
    return (DRIFT if drift_ok else VALUE_MISMATCH), diff


def check_print_bundle(rep: Report, ctx: Ctx, raw: bytes, recorded_hash: str, index_id: str,
                       ts: int, onchain: dict | None) -> Report:
    """Checks 3..8 on given bytes. Split out so --tamper can run the same code
    on a forged bundle, with a forged ledger hash where the case calls for one."""
    from acr_estimator.cleaning import policy_hash

    from .recompute import bundle_settings, compare, recompute_all

    got_hash = sha256_0x(raw)
    if got_hash != recorded_hash:
        rep.add("bytes match the ledger", "fail", f"ledger {recorded_hash}, bytes {got_hash}")
        return rep.done(CONTENT_MISMATCH)
    rep.add("bytes match the ledger", "pass", f"sha256 {got_hash}")

    try:
        b = parse_bundle(raw)
    except BundleError as exc:
        rep.add("bundle is well-formed", "fail", str(exc))
        return rep.done(BUNDLE_INVALID)
    ident = (b["schema"] == SCHEMA_PRINT and int(b["chain_id"]) == int(ctx.chain_id)
             and str(b["oracle"]).lower() == ctx.oracle.lower()
             and int(float(b["print_ts"])) == int(ts) and index_id in b["prints"])
    if not ident:
        rep.add("bundle names this print", "fail",
                f"schema={b.get('schema')} chain={b.get('chain_id')} oracle={b.get('oracle')} "
                f"ts={b.get('print_ts')} indices={sorted(b.get('prints', {}))}")
        return rep.done(BUNDLE_INVALID)
    rep.add("bundle names this print", "pass",
            f"{len(b['events'])} events, {len(b['attestations'])} attestations")

    if onchain is None:
        rep.add("print is on the oracle", "fail", f"no {index_id} print at ts {ts}")
        return rep.done(NOT_ON_CHAIN)
    oc = ch.onchain_payload(index_id, onchain)
    rep.add("print is on the oracle", "pass", f"value {oc['value']} posted at {onchain['postedAt']}")
    rep.facts["onchain"] = oc

    ph = policy_hash(bundle_settings(b))
    if ph != oc["policyHash"]:
        rep.add("policy hash matches", "fail", f"oracle {oc['policyHash']}, bundle {ph}")
        return rep.done(POLICY_MISMATCH)
    rep.add("policy hash matches", "pass", ph)

    (p, d), = recompute_all(b, [index_id]).values()
    rec = payload_of(p)
    rep.facts["recomputed"] = rec
    cls, diff = _classify_values(oc, rec)
    side = compare(b, index_id, p, d)
    side = {k: v for k, v in side.items() if k == "n_obs" or k.startswith("exclusions.")}
    if cls == EXACT and side:
        cls, diff = VALUE_MISMATCH, side
    if cls == EXACT:
        rep.add("recompute equals the oracle", "pass",
                "all 10 integers identical (value " + rec["value"] + "), exclusions identical")
    elif cls == DRIFT:
        rep.add("recompute equals the oracle", "warn",
                "agrees within 1e-12 but not bit-exact (a different BLAS/platform): "
                + json.dumps(diff))
    else:
        rep.add("recompute equals the oracle", "fail", json.dumps(diff, default=str))

    mine = producer_fingerprint()
    theirs = b.get("producer") or {}
    keys = ("estimator_source", "numpy", "scipy", "statsmodels", "networkx", "blas", "platform")
    differ = {k: (theirs.get(k), mine.get(k)) for k in keys if theirs.get(k) != mine.get(k)}
    if differ:
        rep.add("same code and numeric stack", "warn", json.dumps(differ))
    else:
        rep.add("same code and numeric stack", "pass", f"git {str(theirs.get('git_sha', ''))[:10]}")
    return rep.done(cls)


def verify_print(ctx: Ctx, index_id: str, ts: int, *, now: float | None = None) -> Report:
    import time

    subject = ch.print_subject(ctx.oracle, index_id, ts)
    rep = Report("print", "0x" + subject.hex())
    rep.facts.update({"index_id": index_id, "ts": int(ts), "oracle": ctx.oracle})
    entry = ch.entry_of(ctx.w3, ctx.ledger, subject)
    onchain = ch.find_print(ctx.w3, ctx.oracle, index_id, ts)
    if entry is None:
        if onchain is not None and (now or time.time()) - int(onchain["postedAt"]) < PENDING_GRACE_S:
            rep.add("recorded on the ledger", "skip", "posted minutes ago; the worker records it next")
            return rep.done(PENDING)
        rep.add("recorded on the ledger", "fail", "no EvidenceLedger entry for this print")
        return rep.done(NOT_RECORDED)
    blob_id = bytes32_to_blob_id(entry["blobId"])
    rep.facts.update({"blob_id": blob_id, "content_hash": entry["contentHash"],
                      "recorded_at": entry["recordedAt"],
                      "walrus_url": f"{ctx.aggregators[0].rstrip('/')}/v1/blobs/{blob_id}"})
    rep.add("recorded on the ledger", "pass", f"blob {blob_id}")
    try:
        raw = fetch_blob(blob_id, ctx.aggregators)
    except Unavailable as exc:
        rep.add("bytes fetched from Walrus", "fail", str(exc))
        return rep.done(UNAVAILABLE)
    rep.add("bytes fetched from Walrus", "pass", f"{len(raw)} bytes")
    rep.facts["_raw"] = raw
    return check_print_bundle(rep, ctx, raw, entry["contentHash"], index_id, ts, onchain)


# --- tamper -----------------------------------------------------------------


def _forge(b: dict) -> bytes:
    return canonical_bytes(b)


def tamper_cases(ctx: Ctx, raw: bytes, recorded_hash: str, index_id: str, ts: int,
                 onchain: dict) -> list[tuple[str, str, Report]]:
    """Each forgery, the class it MUST be caught as, and the report it got."""
    from acr_core import spec_for

    b = json.loads(raw)
    svc = spec_for(index_id).service.value if hasattr(spec_for(index_id).service, "value") \
        else str(spec_for(index_id).service)
    out = []

    flipped = bytearray(raw)
    flipped[len(flipped) // 2] ^= 0x01
    rep = Report("print", "tamper:flip-one-byte")
    out.append(("flip one byte of the stored bundle", CONTENT_MISMATCH,
                check_print_bundle(rep, ctx, bytes(flipped), recorded_hash, index_id, ts, onchain)))

    mine = [i for i, e in enumerate(b["events"]) if str(e.get("service")) == svc]
    excluded = set()
    for v in b["prints"][index_id]["exclusions"].values():
        excluded.update(v)
    kept = [i for i in mine if b["events"][i]["event_id"] not in excluded]
    med = median(b["events"][i]["price"] for i in kept)
    i_core = min(kept, key=lambda i: abs(b["events"][i]["price"] - med))
    nudged = json.loads(raw)
    nudged["events"][i_core]["price"] = nudged["events"][i_core]["price"] * 1.0001
    forged = _forge(nudged)
    rep = Report("print", "tamper:nudge-one-price")
    out.append(("move one trade's price by 0.01% and re-hash", VALUE_MISMATCH,
                check_print_bundle(rep, ctx, forged, sha256_0x(forged), index_id, ts, onchain)))

    loose = json.loads(raw)
    loose["settings"]["trim_alpha"] = round(float(loose["settings"]["trim_alpha"]) + 0.01, 10)
    forged = _forge(loose)
    rep = Report("print", "tamper:policy")
    out.append(("loosen the trim policy and re-hash", POLICY_MISMATCH,
                check_print_bundle(rep, ctx, forged, sha256_0x(forged), index_id, ts, onchain)))

    dropped = json.loads(raw)
    last = max(mine)
    del dropped["events"][last]
    forged = _forge(dropped)
    rep = Report("print", "tamper:drop-one-trade")
    out.append(("drop one trade and re-hash", VALUE_MISMATCH,
                check_print_bundle(rep, ctx, forged, sha256_0x(forged), index_id, ts, onchain)))
    return out


# --- decisions ----------------------------------------------------------------


def check_decision_bundle(rep: Report, ctx: Ctx, raw: bytes, recorded_hash: str,
                          decision_hash: str, spent: dict | None) -> Report:
    from acr_oracle_client.policy import decision_hash_of_canonical

    got = sha256_0x(raw)
    if got != recorded_hash:
        rep.add("bytes match the ledger", "fail", f"ledger {recorded_hash}, bytes {got}")
        return rep.done(CONTENT_MISMATCH)
    rep.add("bytes match the ledger", "pass", f"sha256 {got}")
    try:
        b = parse_bundle(raw)
    except BundleError as exc:
        rep.add("bundle is well-formed", "fail", str(exc))
        return rep.done(BUNDLE_INVALID)
    wallet = str(rep.facts.get("wallet") or ctx.wallet).lower()
    if (b["schema"] != SCHEMA_DECISION or b["decision_hash"].lower() != decision_hash.lower()
            or (wallet and str(b.get("wallet", "")).lower() != wallet)):
        rep.add("bundle names this payment", "fail",
                f"{b.get('schema')} {b.get('decision_hash')} on {b.get('wallet')}")
        return rep.done(BUNDLE_INVALID)
    rep.add("bundle names this payment", "pass", b["spend_path"] or "spend")
    h = "0x" + decision_hash_of_canonical(b["canonical"]).hex()
    if h != decision_hash.lower():
        rep.add("record hashes to the on-chain decisionHash", "fail", f"record {h}")
        return rep.done(PREIMAGE_MISMATCH)
    rep.add("record hashes to the on-chain decisionHash", "pass", h)
    if spent is None:
        rep.add("the payment is on chain", "fail", "no Spent carries this decisionHash")
        return rep.done(SPENT_NOT_FOUND)
    rep.facts["spent"] = spent
    rec = json.loads(b["canonical"])
    problems = []
    if "vendor" in rec and str(rec["vendor"]).lower() != spent["to"]:
        problems.append(f"to {spent['to']} vs record vendor {rec['vendor']}")
    if "billed_usdc" in rec:
        from acr_oracle_client.policy import usdc_units

        if usdc_units(rec["billed_usdc"]) != int(spent["amount"]):
            problems.append(f"amount {spent['amount']} vs record {rec['billed_usdc']}")
    if "category" in rec:
        from acr_oracle_client.policy import category_id

        if "0x" + category_id(rec["category"]).hex() != spent["category"]:
            problems.append(f"category {spent['category']} vs record {rec['category']}")
    if problems:
        rep.add("the payment matches its record", "fail", "; ".join(problems))
        return rep.done(SPENT_MISMATCH)
    rep.add("the payment is on chain", "pass",
            f"{int(spent['amount']) / 1e6:.6f} USDC to {spent['to']} in {spent['tx']}")
    return rep.done(EXACT)


def verify_decision(ctx: Ctx, decision_hash: str, *, tx: str | None = None,
                    from_block: int | None = None) -> Report:
    dh = bytes.fromhex(decision_hash[2:] if decision_hash.startswith("0x") else decision_hash)
    candidates = [ctx.wallet] if ctx.wallet else [w for w in ctx.wallets if w]
    wallet, subject, entry = (candidates[0] if candidates else ""), b"", None
    for w in candidates:
        subject = ch.decision_subject(w, dh)
        entry = ch.entry_of(ctx.w3, ctx.ledger, subject)
        if entry is not None:
            wallet = w
            break
    rep = Report("decision", "0x" + subject.hex() if subject else "")
    rep.facts.update({"decision_hash": "0x" + dh.hex(), "wallet": wallet})
    if entry is None:
        rep.add("recorded on the ledger", "fail",
                f"no EvidenceLedger entry for this payment on {', '.join(candidates) or 'no wallet'}")
        return rep.done(NOT_RECORDED)
    blob_id = bytes32_to_blob_id(entry["blobId"])
    rep.facts.update({"blob_id": blob_id, "content_hash": entry["contentHash"],
                      "walrus_url": f"{ctx.aggregators[0].rstrip('/')}/v1/blobs/{blob_id}"})
    rep.add("recorded on the ledger", "pass", f"blob {blob_id}")
    try:
        raw = fetch_blob(blob_id, ctx.aggregators)
    except Unavailable as exc:
        rep.add("bytes fetched from Walrus", "fail", str(exc))
        return rep.done(UNAVAILABLE)
    rep.add("bytes fetched from Walrus", "pass", f"{len(raw)} bytes")
    rep.facts["_raw"] = raw
    block = None
    try:
        stored = json.loads(raw).get("spent", {}) or {}
        tx = tx or stored.get("tx")
        block = stored.get("block")
    except Exception:  # noqa: BLE001 — a bad bundle is reported by the checks below
        pass
    # The stored block is only a hint for WHERE to look: the event found there is
    # decoded from the chain, and every field is then checked against the record.
    spent = None
    if tx or block is not None:
        spent = ch.find_spent(ctx.w3, wallet, "0x" + dh.hex(), tx=tx,
                              block=int(block) if block is not None else None)
    if spent is None and from_block is not None:
        spent = ch.find_spent(ctx.w3, wallet, "0x" + dh.hex(), from_block=from_block)
    return check_decision_bundle(rep, ctx, raw, entry["contentHash"], "0x" + dh.hex(), spent)


def tamper_decision(ctx: Ctx, raw: bytes, decision_hash: str, spent: dict | None) -> tuple[str, str, Report]:
    b = json.loads(raw)
    rec = json.loads(b["canonical"])
    key = "rule" if "rule" in rec else sorted(rec)[0]
    rec[key] = f"{rec[key]} (edited)"
    from acr_oracle_client.policy import canonical_record

    b["canonical"] = canonical_record(rec)
    forged = canonical_bytes(b)
    rep = Report("decision", "tamper:edit-the-reason")
    return ("edit the recorded reason and re-hash", PREIMAGE_MISMATCH,
            check_decision_bundle(rep, ctx, forged, sha256_0x(forged), decision_hash, spent))


# --- everything ---------------------------------------------------------------


def worst_exit(reports: list[Report]) -> int:
    """One exit code for many results: falsified (1) beats cannot-check (3)
    beats drift (4) beats exact (0)."""
    codes = {r.exit_code for r in reports}
    for c in (1, 3, 4):
        if c in codes:
            return c
    return 0


@dataclass
class LedgerView:
    """The ledger and the oracle's histories, read once in bulk (Multicall3).

    `all` used to read them one call at a time: a subjectAt and an entryOf per
    entry, a binary search per print, then the whole history again for
    coverage. On 16 fixings that was ~280 of its 308 seconds."""
    entries: list
    histories: dict


def read_view(ctx: Ctx, index_ids: list[str]) -> LedgerView:
    return LedgerView(entries=ch.ledger_entries(ctx.w3, ctx.ledger),
                      histories=ch.histories(ctx.w3, ctx.oracle, index_ids))


def _prefetch(blob_ids: list[str], aggregators: list[str], workers: int = 4) -> dict:
    """Each blob's bytes, or the Unavailable it raised, fetched a few at a time.
    I/O only: every recompute still runs serially, on the pinned stack."""
    from concurrent.futures import ThreadPoolExecutor

    def one(bid):
        try:
            return bid, fetch_blob(bid, aggregators)
        except Unavailable as exc:
            return bid, exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(one, blob_ids))


def verify_all(ctx: Ctx, *, sample: int | None = None, seed: int | None = None,
               progress=None, refs_from_block: int | None = None,
               view: LedgerView | None = None) -> list[Report]:
    """Every subject the EvidenceLedger holds, checked from its Walrus bytes.

    Entries are grouped by blob so each bundle is fetched once: a fixing's three
    prints share one bundle. Each bundle must account for EVERY subject the
    ledger points at it (a print subject is re-derived from the bundle's own
    oracle, index and timestamp; a decision subject from its wallet and hash),
    then each print is recomputed and each payment checked as the single-item
    commands would. ``sample`` checks that many random fixings (all payments
    are always checked: they are cheap).
    """
    import random

    entries = view.entries if view is not None else ch.ledger_entries(ctx.w3, ctx.ledger)
    hist = view.histories if view is not None else {}
    groups: dict[tuple, list[tuple[bytes, dict]]] = {}
    for subj, e in entries:
        if e is not None:
            groups.setdefault((e["blobId"], e["contentHash"], e["kind"]), []).append((subj, e))
    refs = ch.morse_refs(ctx.w3, ctx.ledger, refs_from_block) if refs_from_block is not None else {}
    keys = list(groups)
    prints = [k for k in keys if k[2] == 1]
    if sample is not None and sample < len(prints):
        keep = set(random.Random(seed).sample(prints, sample))
        keys = [k for k in keys if k[2] != 1 or k in keep]
    out: list[Report] = []
    fetched = _prefetch([bytes32_to_blob_id(k[0]) for k in keys], ctx.aggregators)
    for blob, content_hash, kind in keys:
        members = groups[(blob, content_hash, kind)]
        blob_id = bytes32_to_blob_id(blob)
        url = f"{ctx.aggregators[0].rstrip('/')}/v1/blobs/{blob_id}"
        if progress:
            progress(f"{'fixing' if kind == 1 else 'payment'} blob {blob_id}")
        raw = fetched[blob_id]
        if isinstance(raw, Unavailable):
            exc = raw
            for subj, _e in members:
                r = Report("print" if kind == 1 else "decision", "0x" + subj.hex())
                r.facts.update({"blob_id": blob_id, "walrus_url": url})
                r.add("recorded on the ledger", "pass", f"blob {blob_id}")
                r.add("bytes fetched from Walrus", "fail", str(exc))
                out.append(r.done(UNAVAILABLE))
            continue
        try:
            b = parse_bundle(raw)
        except BundleError as exc:
            b = {"schema": None, "_error": str(exc)}
        explained: dict[bytes, tuple] = {}
        if kind == 1 and b.get("schema") == SCHEMA_PRINT:
            ts = int(float(b["print_ts"]))
            for iid in b.get("prints", {}):
                explained[ch.print_subject(b["oracle"], iid, ts)] = ("print", iid, ts)
        elif kind == 2 and b.get("schema") == SCHEMA_DECISION:
            dh = bytes.fromhex(str(b["decision_hash"])[2:])
            explained[ch.decision_subject(b["wallet"], dh)] = ("decision", b["wallet"], b["decision_hash"])
        for subj, _e in members:
            r = Report("print" if kind == 1 else "decision", "0x" + subj.hex())
            r.facts.update({"blob_id": blob_id, "content_hash": content_hash, "walrus_url": url,
                            "recorded_at": _e["recordedAt"], "morse_ref": refs.get("0x" + subj.hex())})
            r.add("recorded on the ledger", "pass", f"blob {blob_id}")
            r.add("bytes fetched from Walrus", "pass", f"{len(raw)} bytes")
            r.facts["_raw"] = raw
            what = explained.get(subj)
            if what is None:
                if sha256_0x(raw) != content_hash:
                    r.add("bytes match the ledger", "fail", f"ledger {content_hash}, bytes {sha256_0x(raw)}")
                    out.append(r.done(CONTENT_MISMATCH))
                else:
                    r.add("bundle names this subject", "fail",
                          b.get("_error") or "the ledger points this subject at a bundle that does not name it")
                    out.append(r.done(BUNDLE_INVALID))
                continue
            if what[0] == "print":
                _, iid, ts = what
                r.facts.update({"index_id": iid, "ts": ts, "oracle": ctx.oracle})
                onchain = (hist[iid].get(ts) if iid in hist
                           else ch.find_print(ctx.w3, ctx.oracle, iid, ts))
                out.append(check_print_bundle(r, ctx, raw, content_hash, iid, ts, onchain))
            else:
                _, wallet, dh = what
                r.facts.update({"decision_hash": dh, "wallet": wallet})
                stored = b.get("spent") or {}
                spent = ch.find_spent(ctx.w3, wallet, dh, tx=stored.get("tx"),
                                      block=int(stored["block"]) if stored.get("block") is not None else None)
                out.append(check_decision_bundle(r, ctx, raw, content_hash, dh, spent))
    return out


# --- coverage -----------------------------------------------------------------


def coverage(ctx: Ctx, index_ids: list[str], *, now: float | None = None,
             view: LedgerView | None = None) -> dict:
    """Every print on the proof oracle, and whether it is recorded."""
    import time

    now = now or time.time()
    view = view or read_view(ctx, index_ids)
    recorded = {subj for subj, e in view.entries if e is not None}
    out = {"total": 0, "recorded": 0, "pending": [], "missing": []}
    for iid in index_ids:
        for p in sorted(view.histories.get(iid, {}).values(), key=lambda q: int(q["timestamp"])):
            out["total"] += 1
            subject = ch.print_subject(ctx.oracle, iid, int(p["timestamp"]))
            if subject in recorded:
                out["recorded"] += 1
            elif now - int(p["postedAt"]) < PENDING_GRACE_S:
                out["pending"].append((iid, int(p["timestamp"])))
            else:
                out["missing"].append((iid, int(p["timestamp"])))
    return out
