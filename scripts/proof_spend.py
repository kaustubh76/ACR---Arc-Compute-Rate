"""One real PolicyWallet payment on Arc testnet, with its reason stored on Walrus.

    uv run python scripts/proof_spend.py --keys-env /path/to/.env --to 0xVENDOR [--amount 0.04] --dry-run
    uv run python scripts/proof_spend.py --keys-env /path/to/.env --to 0xVENDOR [--amount 0.04] --yes

The decision record names the proof-oracle print it paid against (index,
timestamp, the exact WAD value and that print's EvidenceLedger subject). The
spend goes through PolicyClient with the evidence spool on, so the record is
spooled BEFORE the USDC moves; the Walrus worker then stores it and records it.
Verify afterwards with:

    uv run python scripts/verify_walrus.py decision --hash <decisionHash> --tx <tx>

Keys are read from --keys-env, and only two: ACR_POSTER_PRIVATE_KEY (the
wallet's agent) and ACR_BUYER_PRIVATE_KEY (the wallet's owner, for the budget
read-out only — the agent pays). Nothing else in that file is loaded.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys-env", required=True)
    ap.add_argument("--to", required=True, help="the vendor being paid")
    ap.add_argument("--amount", type=float, default=0.04, help="USDC; must be below the per-tx limit")
    ap.add_argument("--category", default="general")
    ap.add_argument("--index", default="ACR-INF")
    ap.add_argument("--spool", default="~/.acr-proof/spool")
    ap.add_argument("--rpc", default="https://rpc.testnet.arc.io")
    ap.add_argument("--memo", default="", help="a plain note stored in the record (omitted when empty)")
    ap.add_argument("--dry-run", action="store_true", help="print the record and its hash, send nothing")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    args = ap.parse_args()

    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None
    from acr_evidence import chain as ch
    from acr_evidence.deployments import TESTNET
    from acr_evidence.runtime import load_env_file
    from acr_oracle_client.policy import PolicyClient, decision_hash
    from acr_oracle_client.signer import LocalKeySigner
    from web3 import Web3

    to = Web3.to_checksum_address(args.to)

    keys = load_env_file(args.keys_env)
    agent_key, owner_key = keys.get("ACR_POSTER_PRIVATE_KEY"), keys.get("ACR_BUYER_PRIVATE_KEY")
    if not agent_key or not owner_key:
        sys.exit(f"{args.keys_env} must hold ACR_POSTER_PRIVATE_KEY and ACR_BUYER_PRIVATE_KEY")
    spool = str(Path(args.spool).expanduser())
    wallet = TESTNET["policy_wallet"]
    oracle = TESTNET["proof_oracle"]
    if not oracle:
        sys.exit("proof oracle not deployed yet (acr_evidence/deployments.py)")

    w3 = ch.connect(args.rpc)
    if int(w3.eth.chain_id) != TESTNET["chain_id"]:
        sys.exit(f"refusing: chain {w3.eth.chain_id} is not Arc testnet")
    ts = ch.latest_ts(w3, oracle, args.index)
    if ts is None:
        sys.exit(f"no {args.index} print on the proof oracle yet; run proof_press first")
    p = ch.find_print(w3, oracle, args.index, ts)

    pc = PolicyClient(rpc_url=args.rpc, wallet_address=wallet,
                      agent_signer=LocalKeySigner(agent_key), owner_signer=LocalKeySigner(owner_key),
                      settings=SimpleNamespace(arc_rpc_url=args.rpc, policy_wallet_address=wallet,
                                               evidence_spool_dir=spool))
    b = pc.budget(args.category) or {}
    record = {
        "obligation_id": f"proof:{args.index}:{ts}",
        "vendor": to.lower(),
        "category": args.category,
        "billed_usdc": args.amount,
        "intent": "pay",
        "rule": "below the per-transaction limit, inside the category budget, "
                "against the recorded benchmark print named here",
        "benchmark": {
            "oracle": oracle.lower(),
            "index_id": args.index,
            "timestamp": int(ts),
            "value_wad": str(int(p["value"])),
            "evidence_subject": "0x" + ch.print_subject(oracle, args.index, ts).hex(),
        },
    }
    if args.memo:
        record["memo"] = args.memo
    dh = "0x" + decision_hash(record).hex()
    print(json.dumps({"wallet": wallet, "budget": b, "paying": args.amount, "to": to,
                      "decisionHash": dh, "record": record}, indent=1, default=str))
    if args.dry_run:
        print("dry run: nothing sent (the hash changes with the print it names, so re-check before --yes)")
        return 0
    if not args.yes and input("send this payment? [y/N] ").strip().lower() != "y":
        print("not sent")
        return 1
    tx = pc.spend(args.category, to, args.amount, record)
    print(json.dumps({"tx": tx, "explorer": f"{TESTNET['explorer']}/tx/{tx}", "decisionHash": dh,
                      "verify": f"uv run python scripts/verify_walrus.py decision --hash {dh} --tx {tx}"},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
