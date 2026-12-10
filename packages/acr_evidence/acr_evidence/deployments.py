"""Where Proof-of-Print lives, so a verifier needs no configuration at all.

Filled in when the pair is deployed (make deploy-proof). Every value can be
overridden by flags on scripts/verify_walrus.py.
"""

TESTNET = {
    "chain_id": 5042002,
    "rpc": "https://rpc.testnet.arc.io",
    "explorer": "https://explorer.testnet.arc.io",
    "proof_oracle": "0x792Af16E9804968782b337a0b9D69C0de6b21CA6",
    "evidence_ledger": "0x6F70B3332Ec98B6b954f55898CfAcD61C1B23433",
    "ledger_deploy_block": 76626264,
    "policy_wallet": "0xa67F188746f479A9d93D112BeeB7aadB90bE834b",
    # Every PolicyWallet whose payments are recorded: the live one, and the
    # acr-fleet wallet whose six archived payments were backfilled.
    "policy_wallets": ["0xa67F188746f479A9d93D112BeeB7aadB90bE834b",
                       "0xA755f87BD00c90DBFc9DdfD6651e4c3071665b32"],
    "morse_network": "testnet",
    "morse_publication": "acr-proof-of-print",
    "morse_publication_id": "0x6d80b60d5479eba4d8694052f4e8a0677b49479b92dd89c597612ad490d5c813",
    "aggregators": ["https://aggregator.walrus-testnet.walrus.space"],
    "index_ids": ["ACR-INF", "ACR-GPU", "ACR-DATA"],
}
