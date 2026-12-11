"""The worker's safety promises, against fakes: a paid upload is never repeated,
a sent record is never blindly re-sent, a conflict is never overwritten, and a
bundle our own verifier would fail never leaves the machine."""

from __future__ import annotations

import base64
import hashlib
import json
import time
from pathlib import Path

import pytest
from acr_evidence import worker
from acr_evidence.walrus import bytes32_to_blob_id, parse_add_output
from acr_oracle_client.evidence_spool import atomic_write

ORACLE = "0x00000000000000000000000000000000000000aa"
PAYLOAD = {"indexId": "0x01", "value": "5"}


class FakeChain:
    def __init__(self):
        self.prints: dict = {}
        self.entries: dict = {}
        self.sent: list = []
        self.status: dict = {}
        self.gas = True

    def find_print_payload(self, oracle, iid, ts):
        return self.prints.get((iid, int(ts)))

    def find_spent(self, wallet, dh, tx, at_wall, block=None):
        return None

    def entry(self, subject):
        return self.entries.get(subject)

    def send_record(self, kind, subjects, content_hash, blob_id, morse_ref):
        tx = f"0xtx{len(self.sent)}"
        self.sent.append((kind, list(subjects), content_hash, blob_id, morse_ref))
        return tx

    def receipt_status(self, tx):
        return self.status.get(tx)

    def gas_ok(self):
        return self.gas

    def mine(self, content_hash: str, blob: bytes):
        """Apply every sent record, as a block would."""
        for _kind, subjects, ch_, b, _ in self.sent:
            for s in subjects:
                self.entries.setdefault(s, {"contentHash": "0x" + ch_.hex(), "blobId": b})
        for i in range(len(self.sent)):
            self.status[f"0xtx{i}"] = 1


class FakeMorse:
    def __init__(self, code=0):
        self.calls = 0
        self.code = code
        self.blobs: dict[str, bytes] = {}

    def __call__(self, name, path, col, epochs):
        self.calls += 1
        if self.code:
            return self.code, "", "boom"
        raw = Path(path).read_bytes()
        bid = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
        self.blobs[bid] = raw
        return 0, json.dumps({"entryId": self.calls - 1, "blobId": bid, "blobObjectId": "0xb",
                              "digest": "D", "viewUrl": "u"}), ""


def make(tmp_path, *, morse=None, chain=None, selfcheck=(True, "exact"), balances=None):
    morse = morse or FakeMorse()
    chain = chain or FakeChain()
    t = {"now": time.time()}
    deps = worker.Deps(
        spool=tmp_path, chain=chain, add_entry=morse,
        fetch=lambda bid: morse.blobs[bid], selfcheck=lambda p, ids: selfcheck,
        balances=lambda: balances if balances is not None else {"SUI": 9, "WAL": 9},
        publication="0xpub", now=lambda: t["now"],
    )
    return deps, morse, chain, t


def spool_print(deps, ts=3600, payloads=None):
    d = worker.dirs(deps.spool)["items"] / f"print-{ts}"
    atomic_write(d / "bundle.json", b'{"schema":"x","n":' + str(ts).encode() + b"}")
    atomic_write(d / "intent.json", json.dumps({
        "kind": "print", "print_ts": ts, "oracle": ORACLE, "chain_id": 5042002,
        "payloads": payloads or {"ACR-INF": PAYLOAD}, "at_wall": deps.now()}).encode())
    return d


def test_happy_path_records_once_and_moves_to_done(tmp_path):
    deps, morse, chain, _ = make(tmp_path)
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    worker.run_once(deps)  # -> sends the record tx, waits for it
    assert len(chain.sent) == 1 and morse.calls == 1
    chain.mine(None, None)
    worker.run_once(deps)
    st = worker.status(tmp_path)
    assert st["live"] == 0 and st["done"] == 1 and st["dead"] == {}
    rec = json.loads((tmp_path / "done" / "print-3600" / "record.json").read_text())
    assert rec["morse_ref"] == "morse:testnet:0xpub/prints/0"


def test_waits_quietly_until_the_print_is_on_chain(tmp_path):
    deps, morse, chain, _ = make(tmp_path)
    spool_print(deps)
    assert worker.run_once(deps)["print-3600"] == "waiting:not-on-chain"
    assert morse.calls == 0 and worker.attempts(tmp_path / "items" / "print-3600") == []


def test_a_print_that_never_lands_is_dead_not_uploaded(tmp_path):
    deps, morse, chain, t = make(tmp_path)
    spool_print(deps)
    t["now"] += worker.NEVER_POSTED_AFTER_S + 1
    assert worker.run_once(deps)["print-3600"] == "dead:never-posted"
    assert morse.calls == 0


def test_something_else_on_chain_at_this_fixing_is_not_ours_to_record(tmp_path):
    deps, morse, chain, _ = make(tmp_path)
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = {**PAYLOAD, "value": "6"}
    assert worker.run_once(deps)["print-3600"] == "dead:onchain-differs"
    assert morse.calls == 0 and chain.sent == []


def test_a_nonreproducible_bundle_never_leaves_the_machine(tmp_path):
    deps, morse, chain, _ = make(tmp_path, selfcheck=(False, '{"diff": "value"}'))
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    assert worker.run_once(deps)["print-3600"] == "dead:nonreproducible"
    assert morse.calls == 0 and chain.sent == []


def test_a_paid_upload_is_never_repeated_even_if_its_output_cannot_be_read(tmp_path):
    deps, morse, chain, _ = make(tmp_path)
    d = spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    real = morse.__call__

    def garbled(*a):
        code, out, err = real(*a)
        return code, "Uploading… not json", err

    deps.add_entry = garbled
    r = worker.run_once(deps)["print-3600"]
    assert r.startswith("parked:unparsed-upload")
    for _ in range(3):
        worker.run_once(deps)
    assert morse.calls == 1, "a second paid upload"
    assert worker.stage(d) == "upload-unparsed"


def test_low_walrus_balance_pauses_without_burning_attempts(tmp_path):
    deps, morse, chain, _ = make(tmp_path, balances={"SUI": 1.0, "WAL": 0.0})
    d = spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    assert worker.run_once(deps)["print-3600"].startswith("paused:low-balance")
    assert morse.calls == 0 and worker.attempts(d) == []


def test_unknown_balance_does_not_block(tmp_path):
    deps, morse, chain, _ = make(tmp_path)
    deps.balances = lambda: None
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    worker.run_once(deps)
    assert morse.calls == 1


def test_morse_auth_failure_halts_and_network_failure_retries(tmp_path):
    deps, morse, chain, _ = make(tmp_path, morse=FakeMorse(code=4))
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    assert worker.run_once(deps)["print-3600"].startswith("halt")

    deps2, morse2, chain2, t = make(tmp_path / "b", morse=FakeMorse(code=5))
    d = spool_print(deps2)
    chain2.prints[("ACR-INF", 3600)] = PAYLOAD
    assert worker.run_once(deps2)["print-3600"] == "retry:upload"
    assert not worker.ready(d, t["now"]), "backoff must hold the next attempt"
    for _ in range(deps2.max_attempts + 2):
        t["now"] += 4000
        worker.run_once(deps2)
    assert worker.status(tmp_path / "b")["dead"] == {"print-3600": "upload-failed"}


def test_a_sent_record_is_rechecked_before_any_resend(tmp_path):
    deps, morse, chain, t = make(tmp_path)
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    worker.run_once(deps)
    assert len(chain.sent) == 1
    for _ in range(3):  # receipt unknown, within the resend window
        assert worker.run_once(deps)["print-3600"] == "waiting:record-tx"
    assert len(chain.sent) == 1, "re-sent while the first was still in flight"
    t["now"] += worker.RECORD_RESEND_AFTER_S + 1  # vanished: safe to resend (write-once ledger)
    worker.run_once(deps)
    assert len(chain.sent) == 2


def test_an_existing_matching_record_is_adopted_not_resent(tmp_path):
    from acr_evidence.chain import print_subject

    deps, morse, chain, _ = make(tmp_path)
    d = spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    content = "0x" + hashlib.sha256((d / "bundle.json").read_bytes()).hexdigest()
    chain.entries[print_subject(ORACLE, "ACR-INF", 3600)] = {"contentHash": content, "blobId": b""}
    worker.run_once(deps)
    assert chain.sent == []
    assert worker.status(tmp_path)["done"] == 1


def test_a_conflicting_record_is_never_overwritten(tmp_path):
    from acr_evidence.chain import print_subject

    deps, morse, chain, _ = make(tmp_path)
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    chain.entries[print_subject(ORACLE, "ACR-INF", 3600)] = {"contentHash": "0x" + "ee" * 32,
                                                            "blobId": b""}
    assert worker.run_once(deps)["print-3600"] == "dead:conflict"
    assert chain.sent == []


def test_a_readback_that_differs_is_dead(tmp_path):
    deps, morse, chain, _ = make(tmp_path)
    spool_print(deps)
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    deps.fetch = lambda bid: b"something else"
    assert worker.run_once(deps)["print-3600"] == "dead:readback-mismatch"
    assert chain.sent == []


def test_only_the_indices_that_landed_are_recorded(tmp_path):
    deps, morse, chain, t = make(tmp_path)
    spool_print(deps, payloads={"ACR-INF": PAYLOAD, "ACR-GPU": PAYLOAD})
    chain.prints[("ACR-INF", 3600)] = PAYLOAD
    assert worker.run_once(deps)["print-3600"] == "waiting:partial"
    t["now"] += worker.NEVER_POSTED_AFTER_S + 1
    worker.run_once(deps)
    assert len(chain.sent) == 1 and len(chain.sent[0][1]) == 1


def test_blob_id_round_trip_and_the_cli_output_parser():
    raw = bytes(range(32))
    assert len(bytes32_to_blob_id(raw)) == 43
    from acr_evidence.walrus import blob_id_to_bytes32

    assert blob_id_to_bytes32(bytes32_to_blob_id(raw)) == raw
    out = json.dumps({"digest": "8Xk", "gasUsedMist": "123", "entryId": 7, "revisionId": 0,
                      "blobObjectId": "0x" + "cd" * 32, "blobId": bytes32_to_blob_id(raw),
                      "viewUrl": "https://aggregator.walrus-testnet.walrus.space/v1/blobs/x"})
    r = parse_add_output(out)
    assert (r.entry_id, r.blob_id) == (7, bytes32_to_blob_id(raw))
    assert parse_add_output("Uploading 10 bytes\n" + out).entry_id == 7
    with pytest.raises(json.JSONDecodeError):
        parse_add_output("no json here")


FIXTURES = Path(__file__).parent / "fixtures"


def test_the_real_testnet_morse_output_parses():
    """Captured from the first live upload (Morse 0.14.0, 10 Dec 2026): entry 0
    of acr-proof-of-print/prints, the blob the EvidenceLedger recorded."""
    from acr_evidence.walrus import blob_id_to_bytes32

    r = parse_add_output((FIXTURES / "morse_entry_add_testnet.json").read_text())
    assert r.entry_id == 0
    assert r.blob_id == "XPupXD8JFgxCCKueYkmxuuiZSE6yTy44k66W-w1xQs0"
    assert r.view_url.endswith("/v1/blobs/" + r.blob_id)
    assert bytes32_to_blob_id(blob_id_to_bytes32(r.blob_id)) == r.blob_id


def test_the_real_node_write_failure_is_retryable_not_dead():
    """The direct fan-out failure seen live: exit 5 must back off and retry."""
    from acr_evidence.walrus import MorseError

    err = json.loads((FIXTURES / "morse_entry_add_network_failure.json").read_text())["error"]
    e = MorseError(err["exitCode"], err["description"])
    assert e.retryable and not e.halt


def test_morse_goes_through_the_upload_relay_by_default(tmp_path):
    from acr_evidence.runtime import _relay
    from acr_evidence.walrus import MorseCLI

    fake = tmp_path / "morse"
    fake.write_text('#!/bin/sh\necho "$@"\n')
    fake.chmod(0o755)
    _, out, _ = MorseCLI(str(fake), publication="p", private_key="k",
                         upload_relay=_relay("auto")).run("entry", "add", "x")
    assert out.split()[:7] == ["--json", "-q", "--yes", "--network", "testnet", "--upload-relay", "auto"]
    assert _relay("none") == "" and _relay("") == ""


def test_a_decision_whose_receipt_is_gone_confirms_by_its_block(tmp_path):
    """Backfilled payments are months old, and the RPC no longer serves their
    receipts: the worker must use the block noted with the send, and carry the
    provenance into the bundle without touching the hashed string."""
    from acr_oracle_client.evidence_spool import note_sent, write_decision_intent

    seen = {}

    class Chain(FakeChain):
        def find_spent(self, wallet, dh, tx, at_wall, block=None):
            seen["block"] = block
            if block is None:
                return None
            return {"tx": tx, "block": block, "log_index": 0, "wallet": wallet, "decision_hash": dh,
                    "to": "0xt", "amount": 1, "category": "0x00", "actor": "0xa",
                    "owner_approved": False}

    deps, _morse, _chain, _ = make(tmp_path, chain=Chain())
    item = write_decision_intent(str(tmp_path), decision_hash=b"\x01" * 32, canonical='{"a":1}',
                                 wallet="0x" + "77" * 20, sender="0x" + "88" * 20,
                                 spend_path="spend", category="general", to="0x" + "99" * 20,
                                 amount_units=1, provenance="backfilled from the archive")
    note_sent(str(tmp_path), item, tx="0xabc", block=123)
    worker.run_once(deps)
    assert seen["block"] == 123
    found = list(tmp_path.glob(f"*/{item}/bundle.json"))
    b = json.loads(found[0].read_text())
    assert b["spent"]["block"] == 123 and b["canonical"] == '{"a":1}'
    assert b["provenance"] == "backfilled from the archive"


def test_the_floors_count_coins_and_report_the_address_balance_apart():
    """The Sui faucet credits an address balance, while buying WAL needs a coin,
    so the floors count coin objects and the runway is a floor. These are the
    nodes GraphQL returned on 2026-12-11 after a top-up: 1.21 SUI in total,
    0.216 of it in coins."""
    from acr_evidence.walrus import balances_from_nodes

    wal = "0x8270feb7375eee355e64fdb69c50abb6b5f9393a722883c1cf45f8e26048810a::wal::WAL"
    b = balances_from_nodes([
        {"coinType": {"repr": "0x" + "0" * 63 + "2::sui::SUI"}, "totalBalance": "1211246604",
         "coinBalance": "215908606", "addressBalance": "995337998"},
        {"coinType": {"repr": wal}, "totalBalance": "343046191", "coinBalance": "343046191",
         "addressBalance": "0"},
    ])
    assert b["SUI"] == pytest.approx(0.215908606)
    assert b["SUI_address"] == pytest.approx(0.995337998)
    assert b["WAL"] == pytest.approx(0.343046191)
    # An older schema with no split counts the total as coins, as before.
    old = balances_from_nodes([{"coinType": {"repr": wal}, "totalBalance": "5000000000"}])
    assert old["WAL"] == 5.0 and old["WAL_address"] == 0.0


def test_a_failed_producer_tick_retries_in_a_minute_not_an_hour():
    """One 429 at the top of the hour cost the 06:00 UTC fixing on 2026-12-11,
    because the producer then slept until 07:00. A failed tick now retries
    within the hour; a good one still waits for the next fixing."""
    press = worker
    at = 1796968800 + 49  # 06:00:49 UTC, just after the fixing
    assert press.next_wake_s(at, 3600, failed=False) == 3600 - 49 + 45
    assert press.next_wake_s(at, 3600, failed=True) == press.RETRY_S
    # Never sleeps past the next fixing, where a normal tick is due anyway.
    assert press.next_wake_s(1796968800 + 3590, 3600, failed=True) == 10 + 45
