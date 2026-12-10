"""The payment path's evidence hook: written before the money moves, never in
its way, and byte-exact to the hash the chain will hold."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from acr_oracle_client import evidence_spool
from acr_oracle_client.policy import (
    PolicyClient,
    canonical_record,
    decision_hash,
    decision_hash_of_canonical,
)

RECORD = {"obligation_id": "o-1", "vendor": "0x3333333333333333333333333333333333333333",
          "billed_usdc": 0.04, "intent": "pay", "rule": "at par", "note": "café"}


def test_the_stored_string_is_the_hashed_string():
    c = canonical_record(RECORD)
    assert decision_hash_of_canonical(c) == decision_hash(RECORD)
    assert "café" in c  # ensure_ascii=False: stored as UTF-8, hashed as UTF-8


def _client(spool: str, send):
    agent = SimpleNamespace(address="0x" + "aa" * 20)
    pc = PolicyClient(rpc_url="http://127.0.0.1:1", wallet_address="0x" + "bb" * 20,
                      agent_signer=agent, owner_signer=agent,
                      settings=SimpleNamespace(arc_rpc_url="http://127.0.0.1:1",
                                               policy_wallet_address="0x" + "bb" * 20,
                                               evidence_spool_dir=spool))
    pc._send = send
    return pc


def test_intent_is_written_before_the_send_and_the_tx_after(tmp_path):
    seen = {}
    item = tmp_path / "items" / f"decision-{decision_hash(RECORD).hex()}"

    def send(fn, signer=None):
        seen["intent_existed_at_send"] = (item / "intent.json").exists()
        return "0xabc"

    tx = _client(str(tmp_path), send)._send_decision(
        object(), RECORD, spend_path="spend", category="general", to=RECORD["vendor"],
        amount_usdc=0.04)
    assert tx == "0xabc" and seen["intent_existed_at_send"]
    intent = json.loads((item / "intent.json").read_text())
    assert intent["canonical"] == canonical_record(RECORD)
    assert intent["decision_hash"] == "0x" + decision_hash(RECORD).hex()
    assert intent["amount_units"] == 40_000
    assert json.loads((item / "sent.json").read_text())["tx"] == "0xabc"


def test_a_failed_send_is_noted_and_still_raises(tmp_path):
    def send(fn, signer=None):
        raise TimeoutError("receipt timeout after broadcast")

    with pytest.raises(TimeoutError):
        _client(str(tmp_path), send)._send_decision(
            object(), RECORD, spend_path="spend", category="general", to=RECORD["vendor"],
            amount_usdc=0.04)
    item = tmp_path / "items" / f"decision-{decision_hash(RECORD).hex()}"
    assert "receipt timeout" in json.loads((item / "sent.json").read_text())["error"]


def test_an_unwritable_spool_never_blocks_a_payment(tmp_path):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    tx = _client(str(blocker), lambda fn, signer=None: "0xok")._send_decision(
        object(), RECORD, spend_path="spend", category="general", to=RECORD["vendor"],
        amount_usdc=0.04)
    assert tx == "0xok"


def test_off_by_default_writes_nothing(tmp_path):
    tx = _client("", lambda fn, signer=None: "0xok")._send_decision(
        object(), RECORD, spend_path="spend", category="general", to=RECORD["vendor"],
        amount_usdc=0.04)
    assert tx == "0xok" and not any(tmp_path.iterdir())
    assert evidence_spool.write_decision_intent("", decision_hash=b"\x00" * 32, canonical="{}",
                                                wallet="", sender="", spend_path="", category="",
                                                to="", amount_units=0) is None
