"""Verify an ACR print — or a payment — from the bytes stored on Walrus. No keys.

    uv run python scripts/verify_walrus.py print --latest
    uv run python scripts/verify_walrus.py print --index ACR-INF --ts 1765364400
    uv run python scripts/verify_walrus.py print --latest --tamper
    uv run python scripts/verify_walrus.py decision --hash 0x… [--tx 0x…] [--tamper]
    uv run python scripts/verify_walrus.py coverage

For a print, in order: the EvidenceLedger names a Walrus blob for it; the blob
can be fetched; its sha256 is the one recorded; it names this print; the print
is on the oracle; its policy hash matches; and the estimator, re-run on those
bytes, gives the oracle's exact integers. Exit codes: 0 EXACT, 1 falsified,
2 usage, 3 cannot check right now (blob unavailable / just posted), 4 agrees
only within 1e-12 (a different numeric platform).

--tamper forges the fetched bundle four ways (and a decision one way) and
exits 0 only if every forgery is caught at the check it should be.
"""

from __future__ import annotations

import sys

from acr_evidence.pin import reexec_pinned

reexec_pinned()

import argparse  # noqa: E402
import json  # noqa: E402

G, R, Y, D, B, X = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"
MARK = {"pass": f"{G}PASS{X}", "fail": f"{R}FAIL{X}", "warn": f"{Y}WARN{X}", "skip": f"{D}SKIP{X}"}


def show(rep, *, title: str = "") -> None:
    if title:
        print(f"\n{B}{title}{X}")
    for i, c in enumerate(rep.checks, 1):
        print(f"  {i}. {MARK.get(c.status, c.status)}  {c.name:<44} {D}{c.detail}{X}")
    colour = G if rep.result == "EXACT" else (Y if rep.result in ("DRIFT", "PENDING", "UNAVAILABLE") else R)
    print(f"  {B}=> {colour}{rep.result}{X}")


def ctx_from(args):
    from acr_evidence import chain as ch
    from acr_evidence.deployments import TESTNET
    from acr_evidence.verify import Ctx

    oracle = args.oracle or TESTNET["proof_oracle"]
    ledger = args.ledger or TESTNET["evidence_ledger"]
    if not oracle or not ledger:
        sys.exit("no deployed addresses: pass --oracle and --ledger")
    aggs = args.aggregator or TESTNET["aggregators"]
    w3 = ch.connect(args.rpc or TESTNET["rpc"])
    return Ctx(w3=w3, ledger=ledger, oracle=oracle, aggregators=aggs,
               chain_id=int(w3.eth.chain_id), wallet=args.wallet or "",
               wallets=tuple(TESTNET.get("policy_wallets") or [TESTNET["policy_wallet"]])), TESTNET


def cmd_print(args) -> int:
    from acr_evidence import chain as ch
    from acr_evidence.verify import tamper_cases, verify_print

    ctx, net = ctx_from(args)
    index_id = args.index
    ts = args.ts
    if args.latest or ts is None:
        ts = ch.latest_ts(ctx.w3, ctx.oracle, index_id)
        if ts is None:
            sys.exit(f"no {index_id} print on {ctx.oracle} yet")
    rep = verify_print(ctx, index_id, int(ts))
    print(f"{B}ACR Proof-of-Print{X}  {index_id} @ {ts}  oracle {ctx.oracle}")
    show(rep)
    f = {k: v for k, v in rep.facts.items() if not k.startswith("_")}
    if "walrus_url" in f:
        print(f"  {D}walrus : {f['walrus_url']}{X}")
    if "onchain" in f:
        print(f"  {D}oracle : value {f['onchain']['value']}  ciLo {f['onchain']['ciLo']}  "
              f"ciHi {f['onchain']['ciHi']}  attackCostPerBp {f['onchain']['attackCostPerBp']}{X}")
    if "recomputed" in f:
        r = f["recomputed"]
        print(f"  {D}redone : value {r['value']}  ciLo {r['ciLo']}  ciHi {r['ciHi']}  "
              f"attackCostPerBp {r['attackCostPerBp']}{X}")
    if args.json:
        print(json.dumps(rep.as_dict(), default=str))
    if not args.tamper:
        return rep.exit_code
    if rep.result not in ("EXACT", "DRIFT"):
        print(f"{R}--tamper needs a print that verifies first{X}")
        return 1
    onchain = ch.find_print(ctx.w3, ctx.oracle, index_id, int(ts))
    caught = True
    for what, want, trep in tamper_cases(ctx, rep.facts["_raw"], rep.facts["content_hash"],
                                         index_id, int(ts), onchain):
        ok = trep.result == want
        caught &= ok
        show(trep, title=f"TAMPER: {what}  (must be {want})")
        print(f"  {G + 'caught' if ok else R + 'NOT CAUGHT'}{X}")
    print(f"\n{B}{G + 'every forgery caught' if caught else R + 'a forgery got through'}{X}")
    return 0 if caught else 1


def cmd_decision(args) -> int:
    from acr_evidence import chain as ch
    from acr_evidence.verify import tamper_decision, verify_decision

    ctx, _ = ctx_from(args)
    rep = verify_decision(ctx, args.hash, tx=args.tx)
    print(f"{B}ACR Proof-of-Payment{X}  decisionHash {args.hash}  wallet {rep.facts.get('wallet')}")
    show(rep)
    f = rep.facts
    if "walrus_url" in f:
        print(f"  {D}walrus : {f['walrus_url']}{X}")
    if args.json:
        print(json.dumps(rep.as_dict(), default=str))
    if not args.tamper:
        return rep.exit_code
    if rep.result != "EXACT":
        return 1
    spent = f.get("spent") or ch.find_spent(ctx.w3, f["wallet"], args.hash, tx=args.tx)
    what, want, trep = tamper_decision(ctx, f["_raw"], args.hash, spent)
    show(trep, title=f"TAMPER: {what}  (must be {want})")
    ok = trep.result == want
    print(f"  {G + 'caught' if ok else R + 'NOT CAUGHT'}{X}")
    return 0 if ok else 1


def cmd_coverage(args) -> int:
    from acr_evidence.verify import coverage

    ctx, net = ctx_from(args)
    c = coverage(ctx, args.indices or net["index_ids"])
    print(f"{B}{c['recorded']}/{c['total']}{X} prints on {ctx.oracle} are recorded with their inputs")
    if c["pending"]:
        print(f"  {Y}pending (posted < 30 min ago):{X} {c['pending']}")
    if c["missing"]:
        print(f"  {R}missing:{X} {c['missing']}")
    return 0 if not c["missing"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rpc")
    ap.add_argument("--oracle")
    ap.add_argument("--ledger")
    ap.add_argument("--wallet")
    ap.add_argument("--aggregator", action="append")
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("print")
    p.add_argument("--index", default="ACR-INF")
    p.add_argument("--ts", type=int)
    p.add_argument("--latest", action="store_true")
    p.add_argument("--tamper", action="store_true")
    d = sub.add_parser("decision")
    d.add_argument("--hash", required=True)
    d.add_argument("--tx")
    d.add_argument("--tamper", action="store_true")
    c = sub.add_parser("coverage")
    c.add_argument("--indices", nargs="+")
    args = ap.parse_args()
    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None
    return {"print": cmd_print, "decision": cmd_decision, "coverage": cmd_coverage}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
