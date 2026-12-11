"""The Proof-of-Print producer: one hourly fixing on the proof oracle, with its inputs.

    uv run python scripts/proof_press.py --once      # one fixing now
    uv run python scripts/proof_press.py --loop      # every hour, forever

Each tick: refresh the press's own PrintStore at the current fixing, write the
evidence bundle and an intent to the spool, THEN post each index to the
dedicated proof oracle. The Walrus worker (scripts/walrus_worker.py) takes it
from there: confirms the print on chain, re-derives it in a fresh process,
uploads the bundle through Morse, reads it back, records it on EvidenceLedger.

Deliberately NOT the index_api app: a local `make api` starts keepers that
spend from whatever keys `.env` holds. This script reads no `.env`, refuses to
start if any press key or oracle address is in its environment, and holds one
key — the evidence key, from ~/.acr-proof/env — which can do nothing but sign
proof-oracle prints and record evidence.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages" / "acr_evidence"))
from acr_evidence.pin import reexec_pinned  # noqa: E402

reexec_pinned()

import argparse  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402

REFUSE = ("ACR_ORACLE_ADDRESS", "ACR_ORACLE_V2_ADDRESS", "ACR_POSTER_PRIVATE_KEY",
          "ACR_BUYER_PRIVATE_KEY", "ACR_OWNER_PRIVATE_KEY")
log = logging.getLogger("proof_press")


def guard_env() -> None:
    bad = [k for k in REFUSE if os.environ.get(k)]
    bad += [k for k in os.environ if k.startswith("ACR_CIRCLE_") and os.environ[k]]
    if bad:
        sys.exit(f"refusing: {', '.join(sorted(bad))} set in this environment. The producer "
                 "holds only the evidence key; run it from a clean shell.")


def setup(args):
    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None  # never read .env
    from acr_core import config as cfg
    from acr_evidence.runtime import load_env_file

    priv = load_env_file(args.env_file)
    key = priv.get("ACR_EVIDENCE_PRIVATE_KEY", "")
    if not key:
        sys.exit(f"no ACR_EVIDENCE_PRIVATE_KEY in {args.env_file}")
    os.environ.setdefault("ACR_ARC_RPC_URL", args.rpc)
    os.environ.setdefault("ACR_ARC_CHAIN_ID", str(args.chain_id))
    os.environ["ACR_TAPE_SOURCE"] = "sim"
    cfg.reset_settings()
    s = cfg.get_settings()
    return s, priv, key


def preflight(w3, s, args, key: str) -> str:
    from acr_evidence import chain as ch
    from eth_account import Account

    cid = int(w3.eth.chain_id)
    if cid != args.chain_id:
        sys.exit(f"refusing: RPC is chain {cid}, expected {args.chain_id}")
    if not w3.eth.get_code(w3.to_checksum_address(args.oracle)):
        sys.exit(f"refusing: no contract at proof oracle {args.oracle}")
    me = Account.from_key(key).address
    oc = ch.oracle_contract(w3, args.oracle)
    if not oc.functions.isSigner(me).call():
        sys.exit(f"refusing: {me} is not a signer on {args.oracle}")
    if s.tape_source != "sim":
        sys.exit("refusing: tape_source is not sim")
    return me


def tick(store, w3, s, args, key: str, spool: Path) -> dict:
    from acr_evidence import chain as ch
    from acr_evidence.bundle import (
        build_print_bundle,
        parse_bundle,
        producer_fingerprint,
        read_basket_text,
    )
    from acr_oracle_client.client import ORACLE_V2, OracleClient
    from acr_oracle_client.evidence_spool import atomic_write

    now = int(w3.eth.get_block("latest")["timestamp"])
    step = int(args.step_s)
    ts = (now // step) * step
    name = f"print-{ts}"
    for sub in ("items", "done", "dead"):
        if (spool / sub / name).exists():
            return {"fixing": ts, "skipped": f"already spooled ({sub})"}

    latest = {iid: ch.latest_ts(w3, args.oracle, iid) for iid in args.indices}
    due = [iid for iid in args.indices if latest[iid] is None or latest[iid] < ts]
    if not due:
        return {"fixing": ts, "skipped": "every index already printed at or after this fixing"}

    store.refresh(ts=float(ts))
    inputs = store.inputs[float(ts)]
    raw = build_print_bundle(
        inputs, chain_id=args.chain_id, oracle=args.oracle, c_human_json=read_basket_text(),
        producer=producer_fingerprint(),
        tape={"source": "sim", "events_per_service": int(s.sim_events_per_service),
              "horizon": float(s.sim_horizon_seconds)},
    )
    b = parse_bundle(raw)
    payloads = {iid: v["payload"] for iid, v in b["prints"].items() if iid in due}
    if not payloads:
        return {"fixing": ts, "skipped": "no due index estimated at this fixing"}

    d = spool / "items" / name
    # The bundle and the intent go down BEFORE any post: a crash after a post
    # must still leave the worker something to reconcile against the chain.
    atomic_write(d / "bundle.json", raw)
    atomic_write(d / "intent.json", json.dumps({
        "kind": "print", "print_ts": ts, "oracle": args.oracle.lower(),
        "chain_id": args.chain_id, "payloads": payloads, "at_wall": time.time(),
    }, sort_keys=True).encode())

    client = OracleClient(rpc_url=s.arc_rpc_url, oracle_address=args.oracle, private_key=key,
                          schema=ORACLE_V2)
    sent: dict[str, str] = {}
    for iid in sorted(payloads):
        p = inputs.prints[iid]
        try:
            tx = client.post(p)
            sent[iid] = tx or f"skipped: {client.last_skip_reason or 'offline'}"
        except Exception as exc:  # noqa: BLE001 — unknown, not failed: the worker reads the chain
            sent[iid] = f"error: {str(exc)[:200]}"
    atomic_write(d / "sent.json", json.dumps(sent, sort_keys=True).encode())
    return {"fixing": ts, "posted": sent, "bundle_bytes": len(raw)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--loop", action="store_true")
    ap.add_argument("--env-file", default="~/.acr-proof/env")
    ap.add_argument("--spool", default=os.environ.get("ACR_EVIDENCE_SPOOL_DIR", "~/.acr-proof/spool"))
    from acr_evidence.deployments import TESTNET

    ap.add_argument("--oracle", default=os.environ.get("ACR_PROOF_ORACLE_ADDRESS") or TESTNET["proof_oracle"])
    ap.add_argument("--rpc", default="https://rpc.testnet.arc.io")
    ap.add_argument("--chain-id", type=int, default=5042002)
    ap.add_argument("--step-s", type=int, default=3600)
    ap.add_argument("--indices", nargs="+", default=["ACR-INF", "ACR-GPU", "ACR-DATA"])
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    guard_env()
    if not args.oracle:
        sys.exit("set --oracle or ACR_PROOF_ORACLE_ADDRESS")

    s, _priv, key = setup(args)
    from acr_evidence import chain as ch
    from index_api.store import PrintStore

    w3 = ch.connect(s.arc_rpc_url)
    me = preflight(w3, s, args, key)
    spool = Path(args.spool).expanduser()
    (spool / "items").mkdir(parents=True, exist_ok=True)
    print(f"producer {me} -> proof oracle {args.oracle} on chain {args.chain_id}; spool {spool}")
    store = PrintStore()

    while True:
        failed = False
        try:
            out = tick(store, w3, s, args, key, spool)
            print(json.dumps(out, default=str), flush=True)
        except Exception as exc:  # noqa: BLE001 — one bad tick must not end the soak
            failed = True
            log.exception("tick failed: %s", exc)
            if args.once:
                return 1
        if args.once:
            return 0
        from acr_evidence.worker import next_wake_s

        time.sleep(next_wake_s(time.time(), args.step_s, failed))


if __name__ == "__main__":
    sys.exit(main())
