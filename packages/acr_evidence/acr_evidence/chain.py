"""Arc reads (and the one write) Proof-of-Print needs.

Subjects mirror ``EvidenceLedger.printSubject`` / ``decisionSubject`` exactly —
an anvil test holds the two to the same bytes — so anyone can compute which
ledger slot a print should be recorded under without calling the contract.
"""

from __future__ import annotations

from eth_abi import encode as abi_encode
from eth_utils import keccak, to_checksum_address

KIND_PRINT = 1
KIND_DECISION = 2

LEDGER_ABI = [
    {"type": "function", "name": "record", "stateMutability": "nonpayable",
     "inputs": [{"name": "kind", "type": "uint8"}, {"name": "subjects", "type": "bytes32[]"},
                {"name": "contentHash", "type": "bytes32"}, {"name": "blobId", "type": "bytes32"},
                {"name": "morseRef", "type": "string"}], "outputs": []},
    {"type": "function", "name": "entryOf", "stateMutability": "view",
     "inputs": [{"name": "subject", "type": "bytes32"}],
     "outputs": [{"name": "", "type": "tuple", "components": [
         {"name": "contentHash", "type": "bytes32"}, {"name": "blobId", "type": "bytes32"},
         {"name": "recordedAt", "type": "uint64"}, {"name": "kind", "type": "uint8"},
         {"name": "recorder", "type": "address"}]}]},
    {"type": "function", "name": "isRecorder", "stateMutability": "view",
     "inputs": [{"name": "", "type": "address"}], "outputs": [{"name": "", "type": "bool"}]},
    {"type": "function", "name": "count", "stateMutability": "view",
     "inputs": [], "outputs": [{"name": "", "type": "uint256"}]},
    {"type": "function", "name": "subjectAt", "stateMutability": "view",
     "inputs": [{"name": "i", "type": "uint256"}], "outputs": [{"name": "", "type": "bytes32"}]},
    {"type": "function", "name": "printSubject", "stateMutability": "pure",
     "inputs": [{"name": "oracle", "type": "address"}, {"name": "indexId", "type": "bytes32"},
                {"name": "ts", "type": "uint64"}], "outputs": [{"name": "", "type": "bytes32"}]},
    {"type": "function", "name": "decisionSubject", "stateMutability": "pure",
     "inputs": [{"name": "wallet", "type": "address"}, {"name": "decisionHash", "type": "bytes32"}],
     "outputs": [{"name": "", "type": "bytes32"}]},
    {"type": "event", "name": "Recorded", "anonymous": False, "inputs": [
        {"name": "subject", "type": "bytes32", "indexed": True},
        {"name": "kind", "type": "uint8", "indexed": True},
        {"name": "recorder", "type": "address", "indexed": True},
        {"name": "contentHash", "type": "bytes32", "indexed": False},
        {"name": "blobId", "type": "bytes32", "indexed": False},
        {"name": "morseRef", "type": "string", "indexed": False}]},
]

#: PolicyWallet's payment event. Its topic is unchanged since decisionHash was
#: added (the third indexed field was renamed agent -> actor, which does not
#: touch the signature), so this decodes the old testnet bytecode too.
SPENT_EVENT_ABI = {
    "type": "event", "name": "Spent", "anonymous": False, "inputs": [
        {"name": "category", "type": "bytes32", "indexed": True},
        {"name": "to", "type": "address", "indexed": True},
        {"name": "actor", "type": "address", "indexed": True},
        {"name": "amount", "type": "uint256", "indexed": False},
        {"name": "decisionHash", "type": "bytes32", "indexed": False},
        {"name": "ownerApproved", "type": "bool", "indexed": False},
        {"name": "spentInPeriod", "type": "uint256", "indexed": False},
        {"name": "cap", "type": "uint256", "indexed": False},
        {"name": "periodStart", "type": "uint64", "indexed": False}]}
SPENT_TOPIC = "0x" + keccak(
    text="Spent(bytes32,address,address,uint256,bytes32,bool,uint256,uint256,uint64)"
).hex()

#: ACROracleV2.Print, in storage order (historyAt / latestPrint).
PRINT_FIELDS = ("value", "ciLo", "ciHi", "attackCostPerBp", "humanAdjustedBound", "policyHash",
                "windowStart", "windowEnd", "timestamp", "postedAt", "exists")


def index_bytes32(index_id: str) -> bytes:
    from acr_oracle_client.client import index_id_to_bytes32

    return index_id_to_bytes32(index_id)


def print_subject(oracle: str, index_id: str, ts: int) -> bytes:
    return keccak(abi_encode(
        ["uint8", "address", "bytes32", "uint64"],
        [KIND_PRINT, to_checksum_address(oracle), index_bytes32(index_id), int(ts)],
    ))


def decision_subject(wallet: str, decision_hash: bytes) -> bytes:
    return keccak(abi_encode(
        ["uint8", "address", "bytes32"], [KIND_DECISION, to_checksum_address(wallet), decision_hash]
    ))


def connect(rpc_url: str, timeout: int = 20):
    from web3 import Web3

    return Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": timeout}))


def ledger(w3, address: str):
    return w3.eth.contract(address=to_checksum_address(address), abi=LEDGER_ABI)


#: Reads the client's ORACLE_V2 ABI does not carry.
ORACLE_EXTRA_ABI = [
    {"type": "function", "name": "isSigner", "stateMutability": "view",
     "inputs": [{"name": "", "type": "address"}], "outputs": [{"name": "", "type": "bool"}]},
    {"type": "function", "name": "owner", "stateMutability": "view",
     "inputs": [], "outputs": [{"name": "", "type": "address"}]},
]


def oracle_contract(w3, address: str):
    from acr_oracle_client.client import ORACLE_V2

    names = {e.get("name") for e in ORACLE_V2.abi}
    extra = [e for e in ORACLE_EXTRA_ABI if e["name"] not in names]
    return w3.eth.contract(address=to_checksum_address(address), abi=[*ORACLE_V2.abi, *extra])


def entry_of(w3, ledger_address: str, subject: bytes) -> dict | None:
    """The ledger entry, or None when the subject was never recorded."""
    e = ledger(w3, ledger_address).functions.entryOf(subject).call()
    content, blob, recorded_at, kind, recorder = e
    if int(recorded_at) == 0:
        return None
    return {"contentHash": "0x" + bytes(content).hex(), "blobId": bytes(blob),
            "recordedAt": int(recorded_at), "kind": int(kind), "recorder": recorder}


def _print_dict(raw) -> dict:
    d = dict(zip(PRINT_FIELDS, raw, strict=True))
    d["policyHash"] = "0x" + bytes(d["policyHash"]).hex()
    return d


def history_length(w3, oracle: str, index_id: str) -> int:
    return int(oracle_contract(w3, oracle).functions.historyLength(index_bytes32(index_id)).call())


def history_at(w3, oracle: str, index_id: str, i: int) -> dict:
    return _print_dict(oracle_contract(w3, oracle).functions.historyAt(index_bytes32(index_id), i).call())


def latest_ts(w3, oracle: str, index_id: str) -> int | None:
    n = history_length(w3, oracle, index_id)
    return None if n == 0 else int(history_at(w3, oracle, index_id, n - 1)["timestamp"])


def find_print(w3, oracle: str, index_id: str, ts: int) -> dict | None:
    """The print for ``index_id`` at economic timestamp ``ts``, or None.

    Binary search over the history: ``postPrint`` enforces strictly increasing
    timestamps, so the history is sorted by them.
    """
    n = history_length(w3, oracle, index_id)
    lo, hi = 0, n - 1
    ts = int(ts)
    while lo <= hi:
        mid = (lo + hi) // 2
        p = history_at(w3, oracle, index_id, mid)
        t = int(p["timestamp"])
        if t == ts:
            p["index"] = mid
            return p
        if t < ts:
            lo = mid + 1
        else:
            hi = mid - 1
    return None


def onchain_payload(index_id: str, p: dict) -> dict[str, str]:
    """An on-chain print in the bundle's payload format, for a direct compare."""
    return {
        "indexId": "0x" + index_bytes32(index_id).hex(),
        "value": str(int(p["value"])),
        "ciLo": str(int(p["ciLo"])),
        "ciHi": str(int(p["ciHi"])),
        "attackCostPerBp": str(int(p["attackCostPerBp"])),
        "timestamp": str(int(p["timestamp"])),
        "humanAdjustedBound": str(int(p["humanAdjustedBound"])),
        "policyHash": p["policyHash"],
        "windowStart": str(int(p["windowStart"])),
        "windowEnd": str(int(p["windowEnd"])),
    }


def morse_refs(w3, ledger_address: str, from_block: int, *, page: int = 9_000) -> dict[str, str]:
    """``{subject_hex: morseRef}`` from the ledger's ``Recorded`` events.

    The Morse entry reference lives only in the event (it is not 32 bytes), so
    this is the one place a verifier reads logs for it. Best effort: a page the
    RPC refuses is skipped, and the caller treats a missing ref as unknown."""
    c = ledger(w3, ledger_address)
    head = int(w3.eth.block_number)
    out: dict[str, str] = {}
    for lo in range(int(from_block), head + 1, page):
        try:
            logs = c.events.Recorded().get_logs(from_block=lo, to_block=min(lo + page - 1, head))
        except Exception:  # noqa: BLE001
            continue
        for ev in logs:
            out["0x" + bytes(ev["args"]["subject"]).hex()] = str(ev["args"]["morseRef"])
    return out


def decode_spent(w3, log) -> dict:
    ev = w3.eth.contract(abi=[SPENT_EVENT_ABI]).events.Spent().process_log(log)
    a = ev["args"]
    return {
        "tx": "0x" + bytes(ev["transactionHash"]).hex(),
        "block": int(ev["blockNumber"]),
        "log_index": int(ev["logIndex"]),
        "wallet": str(ev["address"]).lower(),
        "category": "0x" + bytes(a["category"]).hex(),
        "to": str(a["to"]).lower(),
        "actor": str(a["actor"]).lower(),
        "amount": int(a["amount"]),
        "decision_hash": "0x" + bytes(a["decisionHash"]).hex(),
        "owner_approved": bool(a["ownerApproved"]),
    }


def spent_in_tx(w3, wallet: str, tx_hash: str) -> list[dict]:
    rcpt = w3.eth.get_transaction_receipt(tx_hash)
    out = []
    for log in rcpt["logs"]:
        if str(log["address"]).lower() != wallet.lower() or not log["topics"]:
            continue
        if "0x" + bytes(log["topics"][0]).hex() == SPENT_TOPIC:
            out.append(decode_spent(w3, log))
    return out


def find_spent(w3, wallet: str, decision_hash: str, *, tx: str | None = None,
               block: int | None = None, from_block: int | None = None,
               max_blocks: int = 200_000, page: int = 9_000) -> dict | None:
    """The ``Spent`` carrying ``decision_hash`` on ``wallet``, or None.

    Three ways in, cheapest first: the transaction's receipt; the logs of the
    one block it was mined in (``block``); a forward scan from ``from_block``
    in pages under Arc's ~15k-block getLogs cap.

    The receipt path is allowed to fail. Arc testnet's public RPC stopped
    answering ``eth_getTransactionReceipt`` for a payment two months old while
    ``eth_getLogs`` over its block still served the event, so a verifier that
    trusted the receipt would crash on exactly the old payments it exists to
    check. A stored bundle records its block, which is what makes this cheap.
    """
    want = decision_hash.lower()
    if tx:
        try:
            for s in spent_in_tx(w3, wallet, tx):
                if s["decision_hash"] == want:
                    return s
        except Exception:  # noqa: BLE001 — not found / pruned / throttled: fall through
            pass
    if block is not None:
        logs = w3.eth.get_logs({"address": to_checksum_address(wallet), "fromBlock": int(block),
                                "toBlock": int(block), "topics": [SPENT_TOPIC]})
        for log in logs:
            s = decode_spent(w3, log)
            if s["decision_hash"] == want and (not tx or s["tx"] == tx.lower()):
                return s
    if from_block is None:
        return None
    head = int(w3.eth.block_number)
    start = max(0, int(from_block))
    end_all = min(head, start + max_blocks)
    while start <= end_all:
        end = min(start + page - 1, end_all)
        logs = w3.eth.get_logs({"address": to_checksum_address(wallet), "fromBlock": start,
                                "toBlock": end, "topics": [SPENT_TOPIC]})
        for log in logs:
            s = decode_spent(w3, log)
            if s["decision_hash"] == want:
                return s
        start = end + 1
    return None
