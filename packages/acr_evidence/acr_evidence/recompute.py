"""Re-derive a print from its bundle, through the press's own code path.

The recompute is ``estimate_index`` on the bundle's events and attestations,
at the bundle's timestamp, under the bundle's nine settings — then the same
``stamp_provenance`` the store applies, then the same ``PostPayload`` the signer
builds. Nothing here re-implements a step, so a match is a match with the code
that posted, not with a copy of it.

Settings start from ``ACRSettings.model_construct()``: class defaults, with no
environment and no ``.env`` read, then the bundle's nine on top. A verifier's
own configuration therefore cannot leak into the number it checks.
"""

from __future__ import annotations

import contextlib
import tempfile
from pathlib import Path

from .bundle import payload_of


@contextlib.contextmanager
def basket(text: str):
    """Price the human bound from the bundle's basket text, not the local file."""
    from acr_estimator import human_caps

    old = human_caps._BASKET
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "C-HUMAN.json"
        p.write_text(text, encoding="utf-8")
        human_caps._BASKET = p
        try:
            yield p
        finally:
            human_caps._BASKET = old


def bundle_settings(bundle: dict):
    from acr_core.config import ACRSettings

    return ACRSettings.model_construct().model_copy(update=dict(bundle["settings"]))


def parse_inputs(bundle: dict) -> tuple[list, list]:
    from acr_core.types import SellerAttestation, TapeEvent

    events = [TapeEvent.model_validate(e) for e in bundle["events"]]
    attestations = [SellerAttestation.model_validate(a) for a in bundle["attestations"]]
    return events, attestations


def recompute_all(bundle: dict, index_ids=None) -> dict[str, tuple]:
    """``{iid: (ACRPrint, PrintDiagnostics)}`` for each index the bundle prints."""
    from acr_estimator import estimate_index
    from acr_estimator.pipeline import stamp_provenance

    s = bundle_settings(bundle)
    events, attestations = parse_inputs(bundle)
    ids = list(index_ids or bundle["prints"].keys())
    out: dict[str, tuple] = {}
    with basket(bundle["c_human_json"]):
        for iid in ids:
            p, d = estimate_index(iid, events, attestations, ts=bundle["print_ts"], settings=s)
            out[iid] = (stamp_provenance(p, s, bundle["window_s"]), d)
    return out


def exclusions_of(diag) -> dict[str, list[str]]:
    cr = diag.cleaning
    return {
        "self_dealing": sorted(cr.flagged_self_dealing),
        "wash": sorted(cr.flagged_wash),
        "sybil": sorted(cr.flagged_sybil),
    }


def compare(bundle: dict, iid: str, p, d) -> dict[str, tuple]:
    """Field -> (stored, recomputed) for every field that differs; {} = exact."""
    want = bundle["prints"][iid]
    got = payload_of(p)
    diff: dict[str, tuple] = {}
    for k, v in want["payload"].items():
        if got.get(k) != v:
            diff[k] = (v, got.get(k))
    if int(want["n_obs"]) != int(p.n_obs):
        diff["n_obs"] = (want["n_obs"], p.n_obs)
    ex = exclusions_of(d)
    for k, v in want["exclusions"].items():
        if sorted(v) != ex[k]:
            diff[f"exclusions.{k}"] = (len(v), len(ex[k]))
    return diff
