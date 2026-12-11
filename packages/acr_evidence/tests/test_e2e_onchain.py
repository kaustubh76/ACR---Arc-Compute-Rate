"""Proof-of-Print end to end on a real EVM — runs only when anvil is reachable.

The whole loop with nothing faked that a judge would rely on: the real
ACROracleV2 and EvidenceLedger bytecode, the press's own PrintStore and
OracleClient, the real worker state machine, the real self-check in a fresh
process, and the real verifier fetching over HTTP. Only Walrus is stood in for,
by a local HTTP server speaking the aggregator's one route, and Morse by a fake
that returns the CLI's documented JSON — Walrus itself is exercised on testnet.

Skipped (not failed) without a node, like the other on-chain suites.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RPC = os.environ.get("ACR_TEST_RPC", "http://127.0.0.1:8545")
KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
AGENT_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"
OUT = Path(__file__).resolve().parents[3] / "contracts" / "out"


def _art(name: str) -> dict:
    return json.loads((OUT / f"{name}.sol" / f"{name}.json").read_text())


def _send(w3, acct, tx):
    signed = acct.sign_transaction(tx)
    return w3.eth.wait_for_transaction_receipt(w3.eth.send_raw_transaction(signed.raw_transaction),
                                               timeout=30)


def _deploy(w3, acct, name, *args):
    a = _art(name)
    c = w3.eth.contract(abi=a["abi"], bytecode=a["bytecode"]["object"])
    tx = c.constructor(*args).build_transaction({
        "from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address),
        "gas": 8_000_000, "chainId": w3.eth.chain_id})
    return w3.eth.contract(address=_send(w3, acct, tx).contractAddress, abi=a["abi"])


class _Blobs:
    """An in-memory Walrus: a fake Morse writes here, a real HTTP route serves it."""

    def __init__(self):
        self.store: dict[str, bytes] = {}
        self.entries = 0

    def add_entry(self, name, path, collection, epochs):
        raw = Path(path).read_bytes()
        blob_id = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
        self.store[blob_id] = raw
        self.entries += 1
        out = {"digest": "TxFake", "gasUsedMist": "1", "entryId": self.entries - 1, "revisionId": 0,
               "blobObjectId": "0x" + "ab" * 32, "blobId": blob_id,
               "viewUrl": f"http://agg/v1/blobs/{blob_id}"}
        return 0, json.dumps(out), ""


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from eth_account import Account
    from web3 import Web3

    w3 = Web3(Web3.HTTPProvider(RPC, request_kwargs={"timeout": 3}))
    try:
        if not w3.is_connected():
            pytest.skip(f"no anvil at {RPC}")
    except Exception:
        pytest.skip(f"no anvil at {RPC}")
    if not (OUT / "EvidenceLedger.sol" / "EvidenceLedger.json").exists():
        pytest.skip("contracts not built (cd contracts && forge build)")

    acct = Account.from_key(KEY)
    oracle = _deploy(w3, acct, "ACROracleV2", 2000)
    ledger = _deploy(w3, acct, "EvidenceLedger")

    blobs = _Blobs()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            bid = self.path.rsplit("/", 1)[-1]
            raw = blobs.store.get(bid)
            self.send_response(200 if raw is not None else 404)
            self.end_headers()
            if raw is not None:
                self.wfile.write(raw)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    agg = f"http://127.0.0.1:{srv.server_address[1]}"
    spool = tmp_path_factory.mktemp("spool")
    yield {"w3": w3, "acct": acct, "oracle": oracle, "ledger": ledger, "blobs": blobs,
           "agg": agg, "spool": spool}
    srv.shutdown()


def _deps(env):
    from acr_evidence.runtime import ArcPort, run_selfcheck
    from acr_evidence.walrus import fetch_blob
    from acr_evidence.worker import Deps

    port = ArcPort(RPC, env["ledger"].address, KEY)
    return Deps(spool=env["spool"], chain=port, add_entry=env["blobs"].add_entry,
                fetch=lambda b: fetch_blob(b, [env["agg"]]), selfcheck=run_selfcheck,
                balances=lambda: {"SUI": 5.0, "WAL": 5.0}, publication="0xpub",
                chain_id=int(env["w3"].eth.chain_id))


def _drain(deps, rounds=12):
    from acr_evidence import worker

    for _ in range(rounds):
        worker.run_once(deps)
        if not any(worker.dirs(deps.spool)["items"].iterdir()):
            return
        time.sleep(0.5)


def _ctx(env, wallet=""):
    from acr_evidence.verify import Ctx

    return Ctx(w3=env["w3"], ledger=env["ledger"].address, oracle=env["oracle"].address,
               aggregators=[env["agg"]], chain_id=int(env["w3"].eth.chain_id), wallet=wallet)


@pytest.fixture(scope="module")
def recorded(env):
    """One fixing, produced and drained exactly as the scripts do it."""
    from acr_evidence.bundle import (
        build_print_bundle,
        parse_bundle,
        producer_fingerprint,
        read_basket_text,
    )
    from acr_oracle_client.client import ORACLE_V2, OracleClient
    from acr_oracle_client.evidence_spool import atomic_write
    from acr_sim import SimConfig
    from acr_tape import SimSource
    from index_api.store import PrintStore

    w3 = env["w3"]
    now = int(w3.eth.get_block("latest")["timestamp"])
    ts = (now // 3600) * 3600
    st = PrintStore(source=SimSource(config=SimConfig(events_per_service=1500, horizon=7200.0)))
    st.refresh(ts=float(ts))
    inputs = st.inputs[float(ts)]
    oracle = env["oracle"].address
    raw = build_print_bundle(inputs, chain_id=int(w3.eth.chain_id), oracle=oracle,
                             c_human_json=read_basket_text(), producer=producer_fingerprint(),
                             tape={"source": "sim"})
    payloads = {i: v["payload"] for i, v in parse_bundle(raw)["prints"].items()}
    assert sorted(payloads) == ["ACR-DATA", "ACR-GPU", "ACR-INF"]
    d = env["spool"] / "items" / f"print-{ts}"
    atomic_write(d / "bundle.json", raw)
    atomic_write(d / "intent.json", json.dumps({
        "kind": "print", "print_ts": ts, "oracle": oracle.lower(), "chain_id": int(w3.eth.chain_id),
        "payloads": payloads, "at_wall": time.time()}).encode())

    os.environ["ACR_PRESS_PRINT_FLOOR_USDC"] = "0"
    from acr_core import config as cfg

    cfg.reset_settings()
    client = OracleClient(rpc_url=RPC, oracle_address=oracle, private_key=KEY, schema=ORACLE_V2)
    for iid in sorted(payloads):
        assert client.post(inputs.prints[iid]), iid
    _drain(_deps(env))
    return ts, sorted(payloads), raw


def test_the_fixing_is_recorded_and_the_spool_is_empty(env, recorded):
    from acr_evidence import worker

    st = worker.status(env["spool"])
    assert st["live"] == 0 and st["dead"] == {}, st
    assert st["done"] >= 1


def test_every_index_verifies_exact(env, recorded):
    from acr_evidence.verify import verify_print

    ts, ids, raw = recorded
    for iid in ids:
        rep = verify_print(_ctx(env), iid, ts)
        assert rep.result == "EXACT", (iid, [c.__dict__ for c in rep.checks])
        assert rep.facts["content_hash"] == "0x" + hashlib.sha256(raw).hexdigest()


def test_every_forgery_is_caught_at_its_own_check(env, recorded):
    from acr_evidence import chain as ch
    from acr_evidence.verify import tamper_cases, verify_print

    ts, ids, _ = recorded
    rep = verify_print(_ctx(env), "ACR-INF", ts)
    onchain = ch.find_print(env["w3"], env["oracle"].address, "ACR-INF", ts)
    cases = tamper_cases(_ctx(env), rep.facts["_raw"], rep.facts["content_hash"], "ACR-INF", ts, onchain)
    assert len(cases) == 4
    for what, want, trep in cases:
        assert trep.result == want, (what, trep.result, [c.__dict__ for c in trep.checks])


def test_python_and_solidity_agree_on_subjects(env, recorded):
    from acr_evidence import chain as ch

    ts, _, _ = recorded
    L = env["ledger"]
    o = env["oracle"].address
    assert L.functions.printSubject(o, ch.index_bytes32("ACR-INF"), ts).call() == \
        ch.print_subject(o, "ACR-INF", ts)
    dh = b"\x11" * 32
    assert L.functions.decisionSubject(o, dh).call() == ch.decision_subject(o, dh)


def test_an_unrecorded_print_is_reported_as_such(env, recorded):
    from acr_evidence.verify import verify_print

    ts, _, _ = recorded
    assert verify_print(_ctx(env), "ACR-INF", ts + 3600).result == "NOT_RECORDED"


def test_a_ledger_record_cannot_be_repointed(env, recorded):
    from acr_evidence import chain as ch

    ts, _, _ = recorded
    s = ch.print_subject(env["oracle"].address, "ACR-INF", ts)
    acct = env["acct"]
    fn = env["ledger"].functions.record(1, [s], b"\x22" * 32, b"\x33" * 32, "m")
    with pytest.raises(Exception, match="already recorded"):
        fn.call({"from": acct.address})


def test_a_payment_and_its_reason_round_trip(env, recorded, monkeypatch):
    """A real PolicyWallet spend through PolicyClient with the spool on: the
    decision record is spooled before the send, stored, recorded, and verifies;
    an edited reason is caught as a preimage mismatch."""
    from acr_evidence.verify import tamper_decision, verify_decision
    from acr_oracle_client.policy import PolicyClient, category_id, decision_hash
    from acr_oracle_client.signer import LocalKeySigner
    from eth_account import Account

    w3, owner = env["w3"], env["acct"]
    agent = Account.from_key(AGENT_KEY)
    usdc = _deploy(w3, owner, "MockUSDC")
    wallet = _deploy(w3, owner, "PolicyWallet", usdc.address)

    def tx(fn):
        return _send(w3, owner, fn.build_transaction({
            "from": owner.address, "nonce": w3.eth.get_transaction_count(owner.address),
            "gas": 500_000, "chainId": w3.eth.chain_id}))

    tx(usdc.functions.mint(wallet.address, 1_000 * 10**6))
    tx(wallet.functions.setAgent(agent.address, True))
    tx(wallet.functions.setBudget(category_id("general"), 5 * 10**6, 50_000, 86_400))

    from types import SimpleNamespace

    pc = PolicyClient(rpc_url=RPC, wallet_address=wallet.address,
                      agent_signer=LocalKeySigner(AGENT_KEY), owner_signer=LocalKeySigner(KEY),
                      settings=SimpleNamespace(arc_rpc_url=RPC, policy_wallet_address=wallet.address,
                                               evidence_spool_dir=str(env["spool"])))
    vendor = "0x3333333333333333333333333333333333333333"
    record = {"obligation_id": "proof:test", "vendor": vendor, "category": "general",
              "billed_usdc": 0.04, "intent": "pay", "rule": "below the per-tx limit, at par"}
    txh = pc.spend("general", vendor, 0.04, record)
    assert (env["spool"] / "items" / f"decision-{decision_hash(record).hex()}" / "intent.json").exists() \
        or (env["spool"] / "done" / f"decision-{decision_hash(record).hex()}").exists()
    _drain(_deps(env))

    dh = "0x" + decision_hash(record).hex()
    ctx = _ctx(env, wallet=wallet.address)
    rep = verify_decision(ctx, dh, tx=txh)
    assert rep.result == "EXACT", [c.__dict__ for c in rep.checks]
    what, want, trep = tamper_decision(ctx, rep.facts["_raw"], dh, rep.facts["spent"])
    assert trep.result == want == "PREIMAGE_MISMATCH"

    # Arc testnet's public RPC stopped serving receipts for payments a couple of
    # months old (eth_getLogs still had them). With the receipt gone, the block
    # stored in the bundle must still find the Spent, and with the wallet only
    # in the known-wallets list (no --wallet), the ledger subject must still bind it.
    from web3.exceptions import TransactionNotFound

    def pruned(*_a, **_k):
        raise TransactionNotFound("pruned by the RPC")

    monkeypatch.setattr(env["w3"].eth, "get_transaction_receipt", pruned)
    from acr_evidence import chain as ch

    block = rep.facts["spent"]["block"]
    assert ch.find_spent(env["w3"], wallet.address, dh, tx=txh) is None
    hit = ch.find_spent(env["w3"], wallet.address, dh, tx=txh, block=block)
    assert hit is not None and hit["tx"] == txh.lower()
    from dataclasses import replace

    listed = replace(_ctx(env), wallets=("0x" + "11" * 20, wallet.address))
    rep2 = verify_decision(listed, dh)
    assert rep2.result == "EXACT", [c.__dict__ for c in rep2.checks]
    assert rep2.facts["wallet"] == wallet.address
    assert verify_decision(replace(_ctx(env), wallets=("0x" + "11" * 20,)), dh).result == "NOT_RECORDED"


def test_verify_all_checks_every_subject_and_catches_a_stray_one(env, recorded):
    """`verify_walrus.py all`: every ledger subject, each blob fetched once.
    A subject pointed at a real bundle that does not name it must not pass just
    because the bytes are genuine."""
    from acr_evidence.verify import verify_all, worst_exit
    from acr_evidence.walrus import blob_id_to_bytes32

    ts, ids, _ = recorded
    reps = verify_all(_ctx(env), refs_from_block=0)
    prints = [r for r in reps if r.kind == "print"]
    assert all(str(r.facts.get("morse_ref", "")).startswith("morse:") for r in reps), \
        [r.facts.get("morse_ref") for r in reps]
    assert reps and all(r.result == "EXACT" for r in reps), [(r.kind, r.result) for r in reps]
    assert {r.facts["index_id"] for r in prints if r.facts["ts"] == ts} == set(ids)
    assert worst_exit(reps) == 0

    one = next(r for r in prints if r.facts["ts"] == ts)
    stray = b"\x42" * 32
    acct, w3 = env["acct"], env["w3"]
    fn = env["ledger"].functions.record(1, [stray], bytes.fromhex(one.facts["content_hash"][2:]),
                                        blob_id_to_bytes32(one.facts["blob_id"]), "test:stray")
    _send(w3, acct, fn.build_transaction({"from": acct.address, "gas": 300_000,
                                          "nonce": w3.eth.get_transaction_count(acct.address),
                                          "chainId": w3.eth.chain_id}))
    reps = verify_all(_ctx(env))
    bad = [r for r in reps if r.subject == "0x" + stray.hex()]
    assert len(bad) == 1 and bad[0].result == "BUNDLE_INVALID", [(r.subject, r.result) for r in reps]
    assert worst_exit(reps) == 1
    assert all(r.result == "EXACT" for r in reps if r is not bad[0])


def test_the_bulk_reads_answer_exactly_what_the_single_reads_do(env, recorded):
    """`all` reads the ledger and the oracle's histories through Multicall3
    where the chain has one, and call by call where it does not (a bare anvil).
    Both paths must return the same entries and prints, and verdicts that do
    not depend on which path read them. Multicall3 is installed here from its
    canonical runtime bytecode, byte-identical on Arc testnet and Ethereum."""
    from pathlib import Path

    from acr_evidence import chain as ch
    from acr_evidence.verify import read_view, verify_all

    _ts, ids, _ = recorded
    w3, ctx = env["w3"], _ctx(env)
    assert ch.multicall(w3, []) is None, "this anvil already has a Multicall3"
    slow = read_view(ctx, list(ids))

    code = (Path(__file__).parent / "fixtures" / "multicall3_runtime.hex").read_text().strip()
    w3.provider.make_request("anvil_setCode", [ch.MULTICALL3, code])
    try:
        assert ch.multicall(w3, []) == [], "Multicall3 did not install"
        fast = read_view(ctx, list(ids))
        assert fast.entries == slow.entries
        assert fast.histories == slow.histories
        assert sum(len(h) for h in fast.histories.values()) >= len(ids)
        by_slow = {r.subject: r.result for r in verify_all(ctx, view=slow)}
        by_fast = {r.subject: r.result for r in verify_all(ctx, view=fast)}
        assert by_slow and by_slow == by_fast
    finally:
        w3.provider.make_request("anvil_setCode", [ch.MULTICALL3, "0x"])
