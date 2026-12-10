"""The real ports the worker and the producer drive: Arc, Morse, Walrus, a fresh
process for the self-check. Kept apart from ``worker`` so the state machine is
tested against fakes and this file stays a thin, boring adapter.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from eth_account import Account
from eth_utils import to_checksum_address

from . import chain as ch
from .pin import pinned_env
from .walrus import MorseCLI, fetch_blob, sui_balances
from .worker import Deps


class ArcPort:
    """Arc reads + the one write (``EvidenceLedger.record``) for the worker."""

    def __init__(self, rpc_url: str, ledger_address: str, recorder_key: str | None,
                 *, gas_floor_usdc: float = 0.05, spent_lookback_blocks: int = 20_000):
        self.w3 = ch.connect(rpc_url)
        self.ledger_address = to_checksum_address(ledger_address)
        self._acct = Account.from_key(recorder_key) if recorder_key else None
        self.gas_floor = gas_floor_usdc
        self.lookback = spent_lookback_blocks

    @property
    def address(self) -> str | None:
        return self._acct.address if self._acct else None

    def find_print_payload(self, oracle: str, index_id: str, ts: int) -> dict | None:
        p = ch.find_print(self.w3, oracle, index_id, ts)
        return None if p is None else ch.onchain_payload(index_id, p)

    def find_spent(self, wallet: str, decision_hash: str, tx: str | None, at_wall: float,
                   block: int | None = None) -> dict | None:
        if tx or block is not None:
            # Receipt first, then the one block it was mined in: an RPC that has
            # pruned the receipt still serves that block's logs.
            hit = ch.find_spent(self.w3, wallet, decision_hash, tx=tx, block=block)
            if hit:
                return hit
            if block is not None:
                return None  # we know where it is, and it is not there
        head = int(self.w3.eth.block_number)
        # Arc makes ~2 blocks a second; start a little before the intent was written.
        age_blocks = int(max(0.0, (self.w3.eth.get_block("latest")["timestamp"] - at_wall)) / 0.5)
        start = max(0, head - age_blocks - 2_000)
        return ch.find_spent(self.w3, wallet, decision_hash, from_block=start,
                             max_blocks=max(self.lookback, age_blocks + 4_000))

    def entry(self, subject: bytes) -> dict | None:
        return ch.entry_of(self.w3, self.ledger_address, subject)

    def send_record(self, kind: int, subjects: list[bytes], content_hash: bytes, blob_id: bytes,
                    morse_ref: str) -> str:
        if self._acct is None:
            raise RuntimeError("no recorder key")
        fn = ch.ledger(self.w3, self.ledger_address).functions.record(
            kind, subjects, content_hash, blob_id, morse_ref)
        tx = fn.build_transaction({
            "from": self._acct.address,
            "nonce": self.w3.eth.get_transaction_count(self._acct.address, "pending"),
            "chainId": self.w3.eth.chain_id,
        })
        signed = self._acct.sign_transaction(tx)
        h = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        return "0x" + bytes(h).hex()

    def receipt_status(self, tx: str) -> int | None:
        try:
            r = self.w3.eth.get_transaction_receipt(tx)
        except Exception:  # noqa: BLE001 — not found yet
            return None
        return int(r["status"])

    def gas_ok(self) -> bool | None:
        if self._acct is None:
            return None
        try:
            return self.w3.eth.get_balance(self._acct.address) / 1e18 >= self.gas_floor
        except Exception:  # noqa: BLE001
            return None


def run_selfcheck(bundle_path: Path, index_ids: list[str]) -> tuple[bool, str]:
    """Re-derive in a FRESH, pinned interpreter. Returns (exact, its report)."""
    r = subprocess.run(
        [sys.executable, "-m", "acr_evidence.selfcheck", str(bundle_path), *index_ids],
        capture_output=True, text=True, env=pinned_env(), timeout=900,
    )
    return r.returncode == 0, (r.stdout.strip() or r.stderr.strip())[-2000:]


def _relay(v: str) -> str:
    """The relay flag for Morse: on ("auto") unless the env says "none"/"off"."""
    v = (v or "").strip()
    return "" if v.lower() in ("", "none", "off", "direct") else v


def build_deps(settings, env: dict, spool: Path) -> tuple[Deps, ArcPort]:
    """Deps from settings + the private env file (keys never via ACRSettings dumps)."""
    from .worker import Deps

    port = ArcPort(settings.arc_rpc_url, settings.evidence_ledger_address,
                   env.get("ACR_EVIDENCE_PRIVATE_KEY"))
    pub = env.get("MORSE_PUBLICATION", "")
    morse = MorseCLI(settings.morse_bin, network=env.get("MORSE_NETWORK", "testnet"),
                     publication=pub, private_key=env.get("MORSE_PRIVATE_KEY", ""),
                     upload_relay=_relay(env.get("MORSE_WALRUS_UPLOAD_RELAY", "auto")))
    aggs = [a.strip() for a in settings.walrus_aggregator_urls.split(",") if a.strip()]
    sui_addr = env.get("ACR_WALRUS_SUI_ADDRESS") or settings.walrus_sui_address

    deps = Deps(
        spool=spool,
        chain=port,
        add_entry=lambda name, path, col, ep: morse.add_entry(name, path, collection=col, epochs=ep),
        fetch=lambda blob_id: fetch_blob(blob_id, aggs),
        selfcheck=run_selfcheck,
        balances=(lambda: sui_balances(sui_addr)) if sui_addr else (lambda: None),
        publication=pub,
        network=morse.network,
        epochs=int(settings.walrus_epochs),
        max_attempts=int(settings.evidence_max_attempts),
        min_sui=float(settings.walrus_min_sui),
        min_wal=float(settings.walrus_min_wal),
        chain_id=int(settings.arc_chain_id),
    )
    return deps, port


def load_env_file(path: str | Path) -> dict[str, str]:
    """KEY=VALUE lines from the private env file (~/.acr-proof/env)."""
    out: dict[str, str] = {}
    p = Path(path).expanduser()
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out
