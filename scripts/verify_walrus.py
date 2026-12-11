"""Verify an ACR print — or a payment — from the bytes stored on Walrus. No keys.

    uv run python scripts/verify_walrus.py print --latest
    uv run python scripts/verify_walrus.py print --index ACR-INF --ts 1765364400
    uv run python scripts/verify_walrus.py print --latest --tamper
    uv run python scripts/verify_walrus.py decision --hash 0x… [--tx 0x…] [--tamper]
    uv run python scripts/verify_walrus.py coverage
    uv run python scripts/verify_walrus.py all [--sample N]     # everything on the ledger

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


def cmd_all(args) -> int:
    from acr_evidence.verify import coverage, read_view, verify_all, worst_exit

    ctx, net = ctx_from(args)
    print(f"{B}ACR Proof-of-Print: everything on EvidenceLedger {ctx.ledger}{X}")
    # The ledger and the oracle's histories, read once in bulk and shared by
    # the checks and by coverage: a few Multicall3 calls, not hundreds.
    view = read_view(ctx, net["index_ids"])
    reports = verify_all(ctx, sample=args.sample, seed=args.seed, view=view,
                         progress=(lambda m: print(f"  {D}{m}{X}", flush=True)) if args.progress else None,
                         refs_from_block=net.get("ledger_deploy_block") if ctx.ledger == net.get("evidence_ledger") else None)
    fixings: dict[int, list] = {}
    payments = []
    for r in reports:
        if r.kind == "print" and "ts" in r.facts:
            fixings.setdefault(int(r.facts["ts"]), []).append(r)
        elif r.kind == "decision":
            payments.append(r)
        else:
            fixings.setdefault(-1, []).append(r)

    def mark(res: str) -> str:
        c = G if res == "EXACT" else (Y if res in ("DRIFT", "PENDING", "UNAVAILABLE") else R)
        return f"{c}{res}{X}"

    for ts in sorted(fixings):
        rs = sorted(fixings[ts], key=lambda r: str(r.facts.get("index_id", "")))
        cells = "  ".join(f"{r.facts.get('index_id', r.subject[:10])} {mark(r.result)}" for r in rs)
        ref = rs[0].facts.get("morse_ref") or rs[0].facts.get("blob_id", "")
        print(f"  fixing {ts if ts >= 0 else '?':>10}  {cells}  {D}{ref}{X}")
    for r in payments:
        sp = r.facts.get("spent") or {}
        amt = f"{int(sp['amount']) / 1e6:.6f} USDC to {sp['to'][:10]}…" if sp else ""
        print(f"  payment {str(r.facts.get('decision_hash', ''))[:12]}…  {mark(r.result)}  "
              f"{D}{amt} on {str(r.facts.get('wallet', ''))[:10]}…  "
              f"{r.facts.get('morse_ref') or r.facts.get('blob_id', '')}{X}")
    bad = [r for r in reports if r.result != "EXACT"]
    for r in bad:
        show(r, title=f"{r.kind} {r.facts.get('index_id', '')} {r.facts.get('ts', r.facts.get('decision_hash', ''))}")
    n_p = sum(len(v) for v in fixings.values())
    ok_p = sum(1 for v in fixings.values() for r in v if r.result == "EXACT")
    drift_p = sum(1 for v in fixings.values() for r in v if r.result == "DRIFT")
    ok_d = sum(1 for r in payments if r.result == "EXACT")
    cov = coverage(ctx, net["index_ids"], view=view)
    # On a different BLAS every print is DRIFT (measured on Linux arm64 and
    # amd64, 2026-12-11: at most 5.0e-15 relative, 200x inside the bound), so
    # "0/12 EXACT" alone would read as a failure to exactly the reader who ran it.
    if drift_p:
        print(f"\n{Y}{drift_p} print(s) reproduce to within 1e-12 but not bit for bit: this machine's"
              f" numeric stack differs from the producer's (see the 'same code and numeric stack' check)."
              f" Bit-exact needs the producer's platform; a forgery moves a value by far more.{X}")
    print(f"\n{B}prints {ok_p}/{n_p} EXACT{X}"
          + (f" {Y}+ {drift_p} DRIFT{X}" if drift_p else "")
          + f" across {len([t for t in fixings if t >= 0])} fixing(s)"
          f"{' (a sample of ' + str(args.sample) + ')' if args.sample else ''};  "
          f"{B}payments {ok_d}/{len(payments)} EXACT{X};  "
          f"oracle coverage {cov['recorded']}/{cov['total']} recorded"
          + (f", {len(cov['pending'])} pending" if cov["pending"] else "")
          + (f", {R}{len(cov['missing'])} missing{X}" if cov["missing"] else ""))
    if args.json:
        def lean(r):
            d = r.as_dict()
            d["facts"] = {k: v for k, v in d["facts"].items() if not k.startswith("_")}
            return d

        print(json.dumps([lean(r) for r in reports], default=str))
    code = worst_exit(reports)
    return code if code else (1 if cov["missing"] else 0)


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
    a = sub.add_parser("all")
    a.add_argument("--sample", type=int, help="check this many random fixings (payments: all)")
    a.add_argument("--seed", type=int)
    a.add_argument("--progress", action="store_true")
    c = sub.add_parser("coverage")
    c.add_argument("--indices", nargs="+")
    args = ap.parse_args()
    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None
    return {"print": cmd_print, "decision": cmd_decision, "coverage": cmd_coverage,
            "all": cmd_all}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
