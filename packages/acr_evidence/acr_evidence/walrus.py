"""Walrus, through Morse: upload a bundle, fetch it back, check what it costs.

Writes go through the pinned Morse CLI (walrus/package.json) as a subprocess:
the CLI is documented end to end, has stable exit codes, and prints JSON with
``--json``. Its key comes from ``MORSE_PRIVATE_KEY`` in the subprocess env only
— never a flag (``ps`` would show it) and never ``ACRSettings``.

Reads go straight to a Walrus aggregator over HTTP. The aggregator is trusted
for nothing: the verifier checks the bytes against the sha256 recorded on Arc,
so a lying aggregator shows up as a mismatch, and a down one as unavailable.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass

#: Morse CLI exit codes (docs.morsecms.xyz/publish-from-ci): 0 ok, 1 other
#: (incl. a write that uploaded then failed on chain), 2 usage, 3 not found,
#: 4 auth/permission, 5 network/transport.
RETRYABLE = {1, 5}
HALT = {4}

WAL_COIN_SUFFIX = "::wal::WAL"
SUI_COIN = "0x2::sui::SUI"
SUI_GRAPHQL_TESTNET = "https://graphql.testnet.sui.io/graphql"


class MorseError(RuntimeError):
    def __init__(self, code: int, message: str):
        super().__init__(f"morse exit {code}: {message[:400]}")
        self.code = code

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE or self.code < 0

    @property
    def halt(self) -> bool:
        return self.code in HALT


class Unavailable(RuntimeError):
    """The blob could not be fetched. Not the same thing as a wrong blob."""


@dataclass(frozen=True)
class MorseResult:
    entry_id: int
    blob_id: str
    blob_object_id: str
    digest: str
    view_url: str
    raw: dict


def blob_id_to_bytes32(blob_id: str) -> bytes:
    raw = base64.urlsafe_b64decode(blob_id + "=" * (-len(blob_id) % 4))
    if len(raw) != 32:
        raise ValueError(f"a Walrus blob id is 32 bytes, got {len(raw)} from {blob_id!r}")
    return raw


def bytes32_to_blob_id(b: bytes) -> str:
    return base64.urlsafe_b64encode(bytes(b)).rstrip(b"=").decode("ascii")


def parse_add_output(stdout: str) -> MorseResult:
    """Parse ``morse --json entry add``. Strict: a missing field is an error,
    so an upload whose output we cannot read is parked, never silently lost."""
    text = stdout.strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # Anything printed before the result (a stray progress line) is not
        # JSON; the result is the last line that is.
        lines = [ln for ln in text.splitlines() if ln.lstrip().startswith("{")]
        if not lines:
            raise
        obj = json.loads(lines[-1])
    blob_id = str(obj["blobId"])
    blob_id_to_bytes32(blob_id)  # validates shape
    return MorseResult(
        entry_id=int(obj["entryId"]),
        blob_id=blob_id,
        blob_object_id=str(obj.get("blobObjectId") or ""),
        digest=str(obj.get("digest") or ""),
        view_url=str(obj.get("viewUrl") or ""),
        raw=obj,
    )


class MorseCLI:
    def __init__(self, bin_path: str, *, network: str = "testnet", publication: str,
                 private_key: str, timeout_s: float = 300.0, upload_relay: str = ""):
        self.bin = bin_path
        # "auto" = the network's canonical Walrus upload relay (testnet tip: a
        # flat 105 MIST). Without it the SDK writes slivers to every storage
        # node itself, and from a laptop that failed AFTER the blob was
        # registered and paid for ("Too many failures while writing blob").
        self.upload_relay = upload_relay
        self.network = network
        self.publication = publication
        self._key = private_key
        self.timeout_s = timeout_s

    def _env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("MORSE_")}
        env["MORSE_PRIVATE_KEY"] = self._key
        env["MORSE_NETWORK"] = self.network
        return env

    def run(self, *args: str, timeout_s: float | None = None) -> tuple[int, str, str]:
        relay = ["--upload-relay", self.upload_relay] if self.upload_relay else []
        cmd = [self.bin, "--json", "-q", "--yes", "--network", self.network, *relay, *args]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, env=self._env(),
                               timeout=timeout_s or self.timeout_s)
        except subprocess.TimeoutExpired as exc:
            return -1, (exc.stdout or "") if isinstance(exc.stdout, str) else "", "timeout"
        return r.returncode, r.stdout, r.stderr

    def add_entry(self, name: str, path: str, *, collection: str, epochs: int) -> tuple[int, str, str]:
        """Upload ``path`` as a new entry. Returns the raw (code, stdout, stderr)
        so the caller can persist it BEFORE parsing: an upload is paid for, and
        output we fail to parse must never cause a second one."""
        return self.run("entry", "add", name, "--file", path, "--epochs", str(int(epochs)),
                        "-P", self.publication, "-C", collection)

    def get_entry(self, entry_id: int, *, collection: str) -> dict:
        code, out, err = self.run("entry", "get", str(int(entry_id)), "-P", self.publication,
                                  "-C", collection, timeout_s=60)
        if code != 0:
            raise MorseError(code, err or out)
        return json.loads(out)

    def read_entry(self, entry_id: int, out_path: str, *, collection: str,
                   via_aggregator: bool = False) -> None:
        args = ["entry", "read", str(int(entry_id)), "-P", self.publication, "-C", collection,
                "--out", out_path]
        if via_aggregator:
            args.append("--via-aggregator")
        code, out, err = self.run(*args, timeout_s=180)
        if code != 0:
            raise MorseError(code, err or out)


def fetch_blob(blob_id: str, aggregators: list[str], timeout_s: float = 60.0) -> bytes:
    """The blob's bytes from the first aggregator that serves them."""
    errors = []
    for base in aggregators:
        url = f"{base.rstrip('/')}/v1/blobs/{blob_id}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "acr-evidence/1"})
            with urllib.request.urlopen(req, timeout=timeout_s) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            errors.append(f"{base}: {exc}")
    raise Unavailable("; ".join(errors) or "no aggregator configured")


def sui_balances(address: str, url: str = SUI_GRAPHQL_TESTNET, timeout_s: float = 20.0) -> dict | None:
    """``{"SUI": float, "WAL": float, "SUI_address": float, "WAL_address": float}``
    for ``address``, or None when unreadable.

    ``SUI`` and ``WAL`` count COIN OBJECTS only. The Sui faucet now credits an
    ADDRESS BALANCE (a top-up on 2026-12-11 landed 0.995 SUI there beside 0.216
    in coins). Upload GAS was then observed coming out of the address balance
    first (two uploads: coins unchanged, address balance down ~0.007 each), but
    `walrus get-wal` and the WAL exchange need a SUI coin, and WAL is spent from
    coins. So the floors count coins, which makes the SUI runway a FLOOR, and the
    address balance is reported beside it rather than added in.

    None means "could not tell", and callers must not read it as empty: pausing
    uploads because an RPC blinked would be the worse failure.
    """
    q = {"query": "query($a: SuiAddress!){ address(address:$a){ balances{ nodes{ "
                  "coinType{ repr } totalBalance coinBalance addressBalance } } } }",
         "variables": {"a": address}}
    try:
        req = urllib.request.Request(url, data=json.dumps(q).encode(),
                                     headers={"content-type": "application/json",
                                              "User-Agent": "acr-evidence/1"})
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            data = json.loads(r.read())
        nodes = data["data"]["address"]["balances"]["nodes"] if data["data"]["address"] else []
    except Exception:  # noqa: BLE001
        return None
    return balances_from_nodes(nodes)


def balances_from_nodes(nodes: list[dict]) -> dict:
    """Split GraphQL balance nodes into spendable coins and address balance.

    A node without ``coinBalance`` (an older schema) counts its total as coins,
    which is what every balance was before address balances existed."""
    out = {"SUI": 0.0, "WAL": 0.0, "SUI_address": 0.0, "WAL_address": 0.0}
    for n in nodes:
        repr_ = n["coinType"]["repr"]
        coins = n.get("coinBalance")
        coins = int(n["totalBalance"] if coins is None else coins) / 1e9
        addr = int(n.get("addressBalance") or 0) / 1e9
        key = "SUI" if repr_.endswith("::sui::SUI") else "WAL" if repr_.endswith(WAL_COIN_SUFFIX) else None
        if key:
            out[key] += coins
            out[key + "_address"] += addr
    return out
