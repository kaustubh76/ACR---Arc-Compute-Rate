"""The Walrus worker: drains the evidence spool onto Walrus and the EvidenceLedger.

    uv run python scripts/walrus_worker.py --once
    uv run python scripts/walrus_worker.py --loop          # every 60 s
    uv run python scripts/walrus_worker.py --status
    uv run python scripts/walrus_worker.py --retry-dead print-1765364400

One instance at a time (a lock file in the spool). Keys come from the private
env file only: ACR_EVIDENCE_PRIVATE_KEY (records on Arc) and MORSE_PRIVATE_KEY
(pays Walrus storage through Morse). See acr_evidence/worker.py for the stages.
"""

from __future__ import annotations

import sys
from pathlib import Path

from acr_evidence.pin import reexec_pinned

reexec_pinned()

import argparse  # noqa: E402
import fcntl  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import time  # noqa: E402

#: Measured on Walrus testnet, Dec 2026, one blob per hourly fixing: Sui gas for
#: register + certify + the Morse entry, and the blob's billed size (64 MiB of it
#: is shard metadata, whatever the bundle's size).
SUI_PER_UPLOAD = 0.008
BILLED_MIB = 65
#: Arc USDC per fixing: three oracle posts and one ledger record.
USDC_PER_FIXING = 0.044


def funds(priv: dict, rpc: str) -> dict:
    """Balances that keep the soak going, and roughly how many hours they last.

    The WAL cost uses the testnet price measured in Dec 2026 (5,299 FROST per
    MiB-epoch, 10,598 per MiB written) and the configured epochs; it is an
    estimate, not a live price. "Could not read" stays None, never 0."""
    from acr_evidence.walrus import sui_balances

    epochs = int(priv.get("ACR_WALRUS_EPOCHS") or 53)
    wal_per_blob = BILLED_MIB * (5_299 * epochs + 10_598) / 1e9
    out: dict = {"epochs": epochs, "wal_per_blob": round(wal_per_blob, 5)}
    sui_addr = priv.get("ACR_WALRUS_SUI_ADDRESS")
    b = sui_balances(sui_addr) if sui_addr else None
    out["sui"] = None if b is None else round(b.get("SUI", 0.0), 6)
    out["wal"] = None if b is None else round(b.get("WAL", 0.0), 6)
    if b is not None and (b.get("SUI_address") or b.get("WAL_address")):
        # Not counted in the runway: the CLI pays from coin objects only. Turn it
        # into a coin with a self-transfer (see docs/PROOF_OF_PRINT.md) to use it.
        out["address_balance_unspendable"] = {"SUI": round(b.get("SUI_address", 0.0), 6),
                                              "WAL": round(b.get("WAL_address", 0.0), 6)}
    try:
        from acr_evidence import chain as ch

        w3 = ch.connect(rpc)
        out["arc_usdc"] = round(w3.eth.get_balance(w3.to_checksum_address(priv["ACR_EVIDENCE_ADDRESS"])) / 1e18, 6)
    except Exception:  # noqa: BLE001 — a status line must not crash on a flaky RPC
        out["arc_usdc"] = None
    floor_sui = float(priv.get("ACR_WALRUS_MIN_SUI") or 0.05)
    floor_wal = float(priv.get("ACR_WALRUS_MIN_WAL") or 0.04)
    hours = []
    if out["sui"] is not None:
        hours.append(("SUI gas", (out["sui"] - floor_sui) / SUI_PER_UPLOAD))
    if out["wal"] is not None:
        hours.append(("WAL storage", (out["wal"] - floor_wal) / wal_per_blob))
    if out["arc_usdc"] is not None:
        hours.append(("Arc USDC", out["arc_usdc"] / USDC_PER_FIXING))
    if hours:
        what, h = min(hours, key=lambda x: x[1])
        out["runway_hours"] = max(0, int(h))
        out["runs_out_first"] = what
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--loop", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--retry-dead", metavar="ITEM")
    ap.add_argument("--env-file", default="~/.acr-proof/env")
    ap.add_argument("--spool", default=os.environ.get("ACR_EVIDENCE_SPOOL_DIR", "~/.acr-proof/spool"))
    ap.add_argument("--rpc", default="https://rpc.testnet.arc.io")
    ap.add_argument("--chain-id", type=int, default=5042002)
    ap.add_argument("--interval", type=int, default=60)
    args = ap.parse_args()

    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None
    from acr_core import config as cfg
    from acr_evidence import worker
    from acr_evidence.runtime import build_deps, load_env_file

    spool = Path(args.spool).expanduser()
    worker.dirs(spool)

    if args.status:
        st = worker.status(spool)
        st["funds"] = funds(load_env_file(args.env_file), args.rpc)
        print(json.dumps(st, indent=1, default=str))
        return 0
    if args.retry_dead:
        src = spool / "dead" / args.retry_dead
        if not src.exists():
            sys.exit(f"no dead item {args.retry_dead}")
        for f in ("attempts.jsonl", "reason.json"):
            (src / f).unlink(missing_ok=True)
        shutil.move(str(src), str(spool / "items" / args.retry_dead))
        print(f"requeued {args.retry_dead}")
        return 0

    priv = load_env_file(args.env_file)
    # The make targets run under `env -i`, so a setting that lives only in the
    # private env file must be copied here or it silently reverts to its default.
    for k in ("ACR_EVIDENCE_LEDGER_ADDRESS", "ACR_WALRUS_EPOCHS",
              "ACR_WALRUS_MIN_SUI", "ACR_WALRUS_MIN_WAL", "ACR_WALRUS_AGGREGATOR_URLS"):
        if priv.get(k):
            os.environ.setdefault(k, priv[k])
    os.environ.setdefault("ACR_ARC_RPC_URL", args.rpc)
    os.environ.setdefault("ACR_ARC_CHAIN_ID", str(args.chain_id))
    cfg.reset_settings()
    s = cfg.get_settings()
    if not s.evidence_ledger_address:
        sys.exit("set ACR_EVIDENCE_LEDGER_ADDRESS (env or the private env file)")
    if not priv.get("MORSE_PRIVATE_KEY") or not priv.get("MORSE_PUBLICATION"):
        sys.exit("MORSE_PRIVATE_KEY and MORSE_PUBLICATION must be in the private env file")

    lock = open(spool / ".worker.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("another worker holds the spool lock")

    deps, port = build_deps(s, priv, spool)
    if int(port.w3.eth.chain_id) != args.chain_id:
        sys.exit(f"refusing: RPC chain {port.w3.eth.chain_id} != {args.chain_id}")
    print(f"worker: recorder {port.address} -> ledger {s.evidence_ledger_address}; "
          f"morse {deps.network}/{deps.publication} for {deps.epochs} epochs "
          f"(pause below {deps.min_sui} SUI / {deps.min_wal} WAL); spool {spool}", flush=True)

    while True:
        try:
            res = worker.run_once(deps)
            if res:
                print(json.dumps({"at": int(time.time()), **res}), flush=True)
            if any(v.startswith("halt") for v in res.values()):
                print("HALT: Morse refused authorization; fix the key/cap, then restart.", flush=True)
                return 4
        except Exception as exc:  # noqa: BLE001 — a bad pass must not end the soak
            print(f"pass failed: {exc!r}", flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
