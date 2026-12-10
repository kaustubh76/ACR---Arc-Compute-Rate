"""Evidence bundles: the exact bytes a print or a payment was made from.

A print bundle holds everything ``estimate_index`` read for one fixing — the
event slice in the order the estimator received it, the attestation list in
order (the hedonic stage keeps the LAST attestation per seller, so order is an
input), the nine settings it reads, the anchor-basket text the human bound is
priced from — plus, per index, the payload the oracle was sent and the
cleaning exclusions. A decision bundle holds the exact string a payment's
``decisionHash`` was computed over, and the ``Spent`` it paid under.

Encoding is canonical JSON (sorted keys, no whitespace, no NaN), and the hash
that gets recorded on Arc is sha256 of the STORED bytes. Nothing here carries a
wall-clock time, so one fixing always produces the same bytes from the same
code: re-spooling it cannot mint a second, different bundle.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path

from . import SCHEMA_DECISION, SCHEMA_PRINT
from .pin import PINS

#: The settings ``estimate_index`` reads — all of them, and nothing else. The
#: bundle carries exactly these, never the settings object, which holds keys.
#: tests/test_bundle.py fails if the estimator starts reading another one.
SETTINGS_FIELDS: tuple[str, ...] = (
    "trim_alpha",
    "bar_volume_usdc",
    "ci_bootstrap",
    "ci_level",
    "cluster_volume_cap",
    "estimator_seed",
    "batch_interval_seconds",
    "usdc_fee_bps",
    "usdc_fee_flat",
)

#: The ten fields of ``ACROracleV2.PrintInput``, in typehash order.
PAYLOAD_FIELDS: tuple[str, ...] = (
    "indexId", "value", "ciLo", "ciHi", "attackCostPerBp", "timestamp",
    "humanAdjustedBound", "policyHash", "windowStart", "windowEnd",
)

REPO_ROOT = Path(__file__).resolve().parents[3]


class BundleError(ValueError):
    """The bytes are not a well-formed bundle of the expected schema."""


def canonical_bytes(obj) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def sha256_hex(raw: bytes) -> str:
    return "0x" + hashlib.sha256(raw).hexdigest()


def payload_of(p) -> dict[str, str]:
    """The exact ``postPrint`` message for print ``p``, as decimal / 0x strings.

    Built through ``PostPayload.from_print`` itself, so the WAD scaling, the CI
    clamp and the ``max(1, …)`` on the bound are the signer's own, not a copy.
    """
    from acr_oracle_client.client import ORACLE_V2, PostPayload

    m = PostPayload.from_print(p).message(ORACLE_V2)
    out: dict[str, str] = {}
    for k in PAYLOAD_FIELDS:
        v = m[k]
        out[k] = "0x" + v.hex() if isinstance(v, (bytes, bytearray)) else str(int(v))
    return out


def settings_dict(settings) -> dict:
    return {f: getattr(settings, f) for f in SETTINGS_FIELDS}


def read_basket_text() -> str:
    from acr_estimator import human_caps

    return Path(human_caps._BASKET).read_text(encoding="utf-8")


def _source_hash(*packages: str) -> str:
    h = hashlib.sha256()
    for pkg in packages:
        root = REPO_ROOT / "packages" / pkg / pkg
        for f in sorted(root.rglob("*.py")):
            h.update(str(f.relative_to(REPO_ROOT)).encode())
            h.update(b"\0")
            h.update(f.read_bytes())
    return "0x" + h.hexdigest()


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def _blas_name() -> str:
    try:
        import numpy as np

        cfg = np.show_config(mode="dicts")
        return str(cfg["Build Dependencies"]["blas"]["name"])
    except Exception:  # noqa: BLE001
        return "unknown"


def producer_fingerprint() -> dict:
    """What produced the bundle: code and the numeric environment.

    A verifier compares it with its own. A difference is a WARNING, not a
    failure — the recompute itself is the test — but it is the first thing to
    read when a recompute drifts.
    """
    import networkx
    import numpy
    import pydantic
    import scipy
    import statsmodels

    return {
        "git_sha": _git_sha(),
        "estimator_source": _source_hash("acr_estimator", "acr_core"),
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "scipy": scipy.__version__,
        "statsmodels": statsmodels.__version__,
        "networkx": networkx.__version__,
        "pydantic": pydantic.__version__,
        "blas": _blas_name(),
        "platform": f"{platform.system()}-{platform.machine()}",
        "pins": {k: os.environ.get(k, "") for k in PINS},
    }


def build_print_bundle(
    inputs,
    *,
    chain_id: int,
    oracle: str,
    c_human_json: str,
    producer: dict,
    tape: dict | None = None,
) -> bytes:
    """Canonical bytes for one fixing, from a ``RefreshInputs``.

    Only prints stamped with THIS fixing's timestamp go in: the store keeps an
    index's previous print when its estimate fails, and that one was not made
    from these inputs.
    """
    prints: dict[str, dict] = {}
    for iid, p in sorted(inputs.prints.items()):
        if float(p.ts) != float(inputs.print_ts):
            continue
        d = inputs.diags.get(iid)
        cr = getattr(d, "cleaning", None)
        prints[iid] = {
            "payload": payload_of(p),
            "n_obs": int(p.n_obs),
            "exclusions": {
                "self_dealing": sorted(getattr(cr, "flagged_self_dealing", ()) or ()),
                "wash": sorted(getattr(cr, "flagged_wash", ()) or ()),
                "sybil": sorted(getattr(cr, "flagged_sybil", ()) or ()),
            },
        }
    if not prints:
        raise BundleError("no print in this fixing was estimated from these inputs")
    body = {
        "schema": SCHEMA_PRINT,
        "chain_id": int(chain_id),
        "oracle": oracle.lower(),
        "print_ts": inputs.print_ts,
        "step_s": inputs.step_s,
        "window_s": inputs.window_s,
        "tape": {
            **(tape or {}),
            "k": inputs.k,
            "lo": inputs.lo,
            "hi": inputs.hi,
            "i0": inputs.i0,
            "i1": inputs.i1,
            "n_windows": inputs.n_windows,
        },
        "settings": settings_dict(inputs.settings),
        "c_human_json": c_human_json,
        "attestations": [a.model_dump(mode="json") for a in inputs.attestations],
        "events": [e.model_dump(mode="json") for e in inputs.events],
        "prints": prints,
        "producer": producer,
    }
    return canonical_bytes(body)


def build_decision_bundle(intent: dict, spent: dict, *, chain_id: int) -> bytes:
    """Canonical bytes for one payment: the hashed string, and the ``Spent``.

    ``provenance`` (when the intent has one) says where the record came from,
    e.g. a backfill from the committed archive. It sits beside ``canonical``,
    never inside it, so it cannot change what the decisionHash commits to."""
    body = {
        "schema": SCHEMA_DECISION,
        "chain_id": int(chain_id),
        "wallet": str(intent["wallet"]).lower(),
        "decision_hash": intent["decision_hash"],
        "canonical": intent["canonical"],
        "spend_path": intent.get("spend_path", ""),
        "spent": spent,
    }
    if intent.get("provenance"):
        body["provenance"] = str(intent["provenance"])
    return canonical_bytes(body)


def parse_bundle(raw: bytes) -> dict:
    """Decode stored bytes. Refuses anything that is not one of our schemas."""
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise BundleError(f"not a JSON bundle: {exc}") from exc
    if not isinstance(obj, dict) or obj.get("schema") not in (SCHEMA_PRINT, SCHEMA_DECISION):
        raise BundleError(f"unknown bundle schema {obj.get('schema') if isinstance(obj, dict) else None!r}")
    if obj["schema"] == SCHEMA_PRINT:
        for k in ("chain_id", "oracle", "print_ts", "window_s", "settings", "c_human_json",
                  "attestations", "events", "prints"):
            if k not in obj:
                raise BundleError(f"print bundle missing {k!r}")
        if set(obj["settings"]) != set(SETTINGS_FIELDS):
            raise BundleError("print bundle settings are not exactly the estimator's nine")
    else:
        for k in ("chain_id", "wallet", "decision_hash", "canonical", "spent"):
            if k not in obj:
                raise BundleError(f"decision bundle missing {k!r}")
    return obj
