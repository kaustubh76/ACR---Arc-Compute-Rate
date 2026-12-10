"""Where Proof-of-Print lives, so a verifier needs no configuration at all.

Filled in when the pair is deployed (make deploy-proof). Every value can be
overridden by flags on scripts/verify_walrus.py.
"""

TESTNET = {
    "chain_id": 5042002,
    "rpc": "https://rpc.testnet.arc.io",
    "explorer": "https://testnet.arcscan.app",
    "proof_oracle": "",
    "evidence_ledger": "",
    "ledger_deploy_block": 0,
    "policy_wallet": "0xa67F188746f479A9d93D112BeeB7aadB90bE834b",
    "morse_network": "testnet",
    "morse_publication": "",
    "aggregators": ["https://aggregator.walrus-testnet.walrus.space"],
    "index_ids": ["ACR-INF", "ACR-GPU", "ACR-DATA"],
}
