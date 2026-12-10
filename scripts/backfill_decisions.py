"""Put the archived real payments' decision records on Walrus, provably.

    uv run python scripts/backfill_decisions.py            # dry run: prove each one, write nothing
    uv run python scripts/backfill_decisions.py --write    # spool them; the Walrus worker does the rest

ACR's operator logged every decision to a JSONL file that each deploy erased,
and the committed archive (services/index_api/index_api/operator_decisions.jsonl)
is what survived. Six of its rows paid on Arc testnet through PolicyWallet
0xA755…5b32, and each payment's ``Spent`` event carries a decisionHash.

For every row with a tx this script:

1. finds the payment's block from the CHAIN alone (binary search on the row's
   timestamp, then the wallet's ``Spent`` logs around it). No explorer, and no
   receipt: Arc testnet's RPC has pruned receipts this old;
2. finds the record that hashes to that decisionHash among ALL archive rows.
   An owner-approved payment commits to the escalation the owner approved,
   not to the row that logged the approval, so matching by hash (never by row
   position) is what finds it;
3. builds the decision bundle and runs the verifier's own decision checks on
   it offline. It refuses unless they say EXACT: same hash, same recipient,
   same amount, same category.

With --write each one goes into the evidence spool with the block noted and a
provenance line saying where it came from; the running worker uploads,
reads back and records it.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ARCHIVE = "services/index_api/index_api/operator_decisions.jsonl"
FLEET_WALLET = "0xA755f87BD00c90DBFc9DdfD6651e4c3071665b32"


def patient(call, *a, **k):
    """Arc's public RPC answers bursts with -32005 'rate limit exceeded'; back off."""
    for i in range(8):
        try:
            return call(*a, **k)
        except Exception as exc:  # noqa: BLE001
            if "rate limit" not in str(exc).lower() and "429" not in str(exc):
                raise
            time.sleep(min(30, 2 ** i))
    return call(*a, **k)


def block_at(w3, ts: float) -> int:
    """The last block with timestamp <= ts (a binary search: ~27 reads)."""
    lo, hi = 0, int(patient(lambda: w3.eth.block_number))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if int(patient(w3.eth.get_block, mid)["timestamp"]) <= ts:
            lo = mid
        else:
            hi = mid - 1
        time.sleep(0.05)
    return lo


def spent_between(w3, wallet: str, first_at: float, last_at: float) -> dict[str, dict]:
    """Every Spent on ``wallet`` from ~5 min before ``first_at`` to ~25 min after
    ``last_at``, by tx hash. One binary search, then pages of getLogs."""
    from acr_evidence import chain as ch

    start = max(0, block_at(w3, first_at) - 600)
    end = start + 600 + int((last_at - first_at) / 0.5) + 3_000
    out: dict[str, dict] = {}
    for lo in range(start, end + 1, 9_000):
        logs = patient(w3.eth.get_logs, {"address": w3.to_checksum_address(wallet), "fromBlock": lo,
                                         "toBlock": min(lo + 8_999, end), "topics": [ch.SPENT_TOPIC]})
        for log in logs:
            s = ch.decode_spent(w3, log)
            out[s["tx"]] = s
    return out


def iso(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), UTC).strftime("%Y-%m-%d %H:%M UTC")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", default=ARCHIVE)
    ap.add_argument("--wallet", default=FLEET_WALLET)
    ap.add_argument("--spool", default="~/.acr-proof/spool")
    ap.add_argument("--rpc", default="https://rpc.testnet.arc.io")
    ap.add_argument("--write", action="store_true", help="spool the proven records (default: dry run)")
    args = ap.parse_args()

    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None
    from acr_evidence import chain as ch
    from acr_evidence.bundle import build_decision_bundle
    from acr_evidence.deployments import TESTNET
    from acr_evidence.verify import Ctx, Report, check_decision_bundle, sha256_0x
    from acr_oracle_client.evidence_spool import note_sent, write_decision_intent
    from acr_oracle_client.policy import canonical_record, decision_hash_of_canonical
    from index_api.operator import hashable_record

    w3 = ch.connect(args.rpc)
    if int(w3.eth.chain_id) != TESTNET["chain_id"]:
        sys.exit(f"refusing: chain {w3.eth.chain_id} is not Arc testnet")
    wallet = w3.to_checksum_address(args.wallet)
    rows = [json.loads(line) for line in Path(args.archive).read_text().splitlines() if line.strip()]
    preimages = {}
    for i, r in enumerate(rows):
        c = canonical_record(hashable_record(r))
        preimages.setdefault("0x" + decision_hash_of_canonical(c).hex(), (i, c))

    ctx = Ctx(w3=w3, ledger=TESTNET["evidence_ledger"], oracle=TESTNET["proof_oracle"],
              aggregators=TESTNET["aggregators"], chain_id=TESTNET["chain_id"], wallet=wallet.lower())
    spool = str(Path(args.spool).expanduser())
    proven, refused = [], []
    paid = [r for r in rows if r.get("tx")]
    if not paid:
        sys.exit("no archived row carries a tx")
    found = spent_between(w3, wallet, min(float(r["at"]) for r in paid), max(float(r["at"]) for r in paid))
    for i, r in enumerate(rows):
        tx = r.get("tx")
        if not tx:
            continue
        spent = found.get(tx.lower())
        if spent is None:
            refused.append((i, tx, "no Spent for this tx on the wallet near its time"))
            continue
        hit = preimages.get(spent["decision_hash"])
        if hit is None:
            refused.append((i, tx, f"no archive row hashes to {spent['decision_hash']}"))
            continue
        j, canonical = hit
        note = (f"Backfilled in Dec 2026 from the committed archive {args.archive}: row {j}, "
                f"logged {iso(rows[j]['at'])}, paid in {tx} at block {spent['block']}.")
        if j != i:
            note += (f" The payment was owner-approved: the decisionHash commits to the record "
                     f"the owner approved (row {j}, intent {rows[j].get('intent')!r}); row {i} "
                     f"logs the approval and its result.")
        rec = json.loads(canonical)
        intent = {"wallet": wallet.lower(), "decision_hash": spent["decision_hash"],
                  "canonical": canonical,
                  "spend_path": "spendApproved" if spent["owner_approved"] else "spend",
                  "provenance": note}
        raw = build_decision_bundle(intent, spent, chain_id=TESTNET["chain_id"])
        rep = check_decision_bundle(Report("decision", "backfill"), ctx, raw, sha256_0x(raw),
                                    spent["decision_hash"], spent)
        if rep.result != "EXACT":
            refused.append((i, tx, f"{rep.result}: {rep.checks[-1].detail}"))
            continue
        recorded = patient(ch.entry_of, w3, ctx.ledger,
                           ch.decision_subject(wallet, bytes.fromhex(spent["decision_hash"][2:])))
        proven.append({"row": i, "preimage_row": j, "tx": tx, "block": spent["block"],
                       "decision_hash": spent["decision_hash"], "to": spent["to"],
                       "usdc": spent["amount"] / 1e6, "approved": spent["owner_approved"],
                       "recorded": recorded is not None, "intent": intent, "rec": rec,
                       "actor": spent["actor"]})

    print(f"{'row':>4} {'hash row':>8}  {'tx':<14} {'block':>9}  {'USDC':>9}  {'to':<12} state")
    for p in proven:
        state = "already recorded" if p["recorded"] else "proven EXACT"
        print(f"{p['row']:>4} {p['preimage_row']:>8}  {p['tx'][:12]}… {p['block']:>9}  {p['usdc']:>9.6f}  "
              f"{p['to'][:10]}… {state}{'  (owner-approved)' if p['approved'] else ''}")
    for i, tx, why in refused:
        print(f"{i:>4}        -  {tx[:12]}… REFUSED: {why}")
    if refused:
        print(f"{len(refused)} row(s) refused; nothing is written while any row fails")
        return 1
    if not args.write:
        print(f"dry run: {len(proven)} proven, nothing written (--write spools them)")
        return 0
    wrote = 0
    for p in proven:
        if p["recorded"]:
            continue
        item = write_decision_intent(
            spool, decision_hash=bytes.fromhex(p["decision_hash"][2:]), canonical=p["intent"]["canonical"],
            wallet=p["intent"]["wallet"], sender=p["actor"], spend_path=p["intent"]["spend_path"],
            category=str(p["rec"].get("category", "")), to=p["to"], amount_units=int(round(p["usdc"] * 1e6)),
            provenance=p["intent"]["provenance"])
        if item is None:
            print(f"row {p['row']}: spool write failed")
            return 1
        note_sent(spool, item, tx=p["tx"], block=p["block"])
        wrote += 1
        time.sleep(0.05)
    print(f"spooled {wrote} decision(s); the Walrus worker uploads and records them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
