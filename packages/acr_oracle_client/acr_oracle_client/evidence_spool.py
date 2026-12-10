"""Write a payment's decision record to the evidence spool. Standard library only.

Every ``PolicyWallet`` payment commits on chain to ``decisionHash`` =
keccak256 of a canonical decision record (``policy.decision_hash``). The chain
holds the hash; the record itself lived on a disk every deploy erases. When an
evidence spool is configured (``ACR_EVIDENCE_SPOOL_DIR``), each spend path
writes the exact hashed string here BEFORE the transaction is sent and notes
the outcome after, and the Walrus worker (``acr_evidence.worker``) stores it on
Walrus and records it on the ``EvidenceLedger``.

Two rules, because this sits in front of money:

* It never raises. A spool that cannot be written must not stop a payment the
  policy already cleared; it logs and the payment goes ahead. (The worker's
  coverage report is what notices a payment with no record.)
* It is written BEFORE the send. A process that dies between broadcasting and
  noting the hash leaves an intent the worker can still reconcile against the
  chain, rather than a payment nobody wrote down.

Deliberately free of ``acr_evidence`` imports: that package depends on this
one, and a payment path must not import the verifier.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path

log = logging.getLogger("acr_oracle_client.evidence_spool")

SCHEMA = "acr.evidence.decision-intent/1"


def _items(spool_dir: str) -> Path:
    return Path(spool_dir).expanduser() / "items"


def item_id(decision_hash: bytes) -> str:
    """The spool directory name for one decision: stable, so a retry finds it."""
    return f"decision-{decision_hash.hex()}"


def atomic_write(path: Path, data: bytes) -> None:
    """Write-then-rename, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_decision_intent(
    spool_dir: str,
    *,
    decision_hash: bytes,
    canonical: str,
    wallet: str,
    sender: str,
    spend_path: str,
    category: str,
    to: str,
    amount_units: int,
    provenance: str | None = None,
) -> str | None:
    """Record that a payment under ``decision_hash`` is about to be sent.

    ``canonical`` is the exact string that was hashed; it is stored as-is and
    never re-serialized, because re-encoding a record is how a hash stops
    matching its own preimage. Returns the item id, or None when disabled or on
    any failure (logged, never raised).
    """
    if not spool_dir:
        return None
    try:
        iid = item_id(decision_hash)
        d = _items(spool_dir) / iid
        intent = {
            "schema": SCHEMA,
            "kind": "decision",
            "decision_hash": "0x" + decision_hash.hex(),
            "canonical": canonical,
            "wallet": wallet,
            "sender": sender,
            "spend_path": spend_path,
            "category": category,
            "to": to,
            "amount_units": int(amount_units),
            "at_wall": time.time(),
        }
        if provenance:
            intent["provenance"] = str(provenance)
        atomic_write(d / "intent.json", json.dumps(intent, sort_keys=True).encode())
        return iid
    except Exception as exc:  # noqa: BLE001 — never block a cleared payment
        log.warning("evidence spool: intent not written (%s)", exc)
        return None


def note_sent(spool_dir: str, item: str | None, *, tx: str | None = None, error: str | None = None,
              block: int | None = None) -> None:
    """Note how the send went: a tx hash, or the error the send raised.

    An error here does NOT mean the payment failed: a receipt timeout raises
    after broadcast. The worker decides from the chain, never from this note.
    """
    if not spool_dir or not item:
        return
    try:
        body = {"tx": tx, "error": (error or None) and str(error)[:300], "at_wall": time.time()}
        if block is not None:
            body["block"] = int(block)  # where to find the Spent when the receipt is gone
        atomic_write(_items(spool_dir) / item / "sent.json", json.dumps(body, sort_keys=True).encode())
    except Exception as exc:  # noqa: BLE001
        log.warning("evidence spool: send not noted (%s)", exc)
