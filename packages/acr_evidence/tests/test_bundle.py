"""The bundle is the proof's whole promise: these bytes re-derive this print.

Every test here is about that promise holding, or about the ways it would
quietly stop holding: an unstable encoding, a lossy float, a setting the bundle
forgot, an input whose ORDER matters, a basket read from the verifier's disk
instead of the bundle.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from acr_evidence.bundle import (
    SETTINGS_FIELDS,
    BundleError,
    build_print_bundle,
    canonical_bytes,
    parse_bundle,
    payload_of,
    producer_fingerprint,
    sha256_hex,
)
from acr_evidence.recompute import compare, recompute_all

REPO = Path(__file__).resolve().parents[3]


def test_canonical_bytes_are_stable_and_refuse_nan():
    a = canonical_bytes({"b": 1.5, "a": [3, "x"], "c": {"z": None, "y": 0.1}})
    b = canonical_bytes({"c": {"y": 0.1, "z": None}, "a": [3, "x"], "b": 1.5})
    assert a == b == b'{"a":[3,"x"],"b":1.5,"c":{"y":0.1,"z":null}}'
    with pytest.raises(ValueError):
        canonical_bytes({"x": float("nan")})


def test_same_fixing_builds_the_same_bytes(fixing, bundle_bytes):
    from acr_evidence.bundle import read_basket_text

    _, inputs = fixing
    again = build_print_bundle(
        inputs, chain_id=5042002, oracle="0x00000000000000000000000000000000000000AA",
        c_human_json=read_basket_text(), producer=producer_fingerprint(),
        tape={"source": "sim", "events_per_service": 1500, "horizon": 7200.0},
    )
    assert again == bundle_bytes
    assert sha256_hex(again) == sha256_hex(bundle_bytes)


def test_floats_survive_the_round_trip_exactly(fixing, bundle_bytes):
    _, inputs = fixing
    b = parse_bundle(bundle_bytes)
    for orig, stored in zip(inputs.events, b["events"], strict=True):
        assert float(stored["price"]).hex() == float(orig.price).hex()
        assert float(stored["ts"]).hex() == float(orig.ts).hex()


def test_bundle_recomputes_every_print_exactly(fixing, bundle_bytes):
    st, inputs = fixing
    b = parse_bundle(bundle_bytes)
    assert set(b["prints"]) == set(inputs.prints)
    for iid, (p, d) in recompute_all(b).items():
        assert compare(b, iid, p, d) == {}, iid
        assert payload_of(p) == payload_of(st.latest[iid])


def test_bundle_carries_exactly_the_estimators_nine_settings(bundle_bytes):
    b = json.loads(bundle_bytes)
    assert set(b["settings"]) == set(SETTINGS_FIELDS)
    # no secret-shaped key anywhere in the bundle
    text = bundle_bytes.decode()
    for needle in ("private_key", "entity_secret", "api_key", "client_secret", "salt"):
        assert needle not in text


def test_the_allowlist_is_what_the_estimator_reads():
    """If the estimator starts reading a tenth setting, the bundle would stop
    re-deriving prints made with a non-default value of it. Fail here first."""
    pkg = REPO / "packages" / "acr_estimator" / "acr_estimator"
    read: set[str] = set()
    for f in pkg.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in {"settings", "s"}):
                read.add(node.attr)
    read -= {"model_copy", "model_dump"}
    assert read == set(SETTINGS_FIELDS), sorted(read ^ set(SETTINGS_FIELDS))


def test_attestation_order_is_an_input(fixing, bundle_bytes):
    """The hedonic stage keeps the LAST attestation per seller
    (``hedonic._seller_features``), so the bundle must store the list in the
    order the estimator saw it. Prove order matters: give the busiest seller in
    the window a second, different attestation and swap the two."""
    from collections import Counter

    b = parse_bundle(bundle_bytes)
    busiest = Counter(e["seller"] for e in b["events"]).most_common(1)[0][0]
    atts = b["attestations"]
    i = next(i for i, a in enumerate(atts) if a["seller"] == busiest)
    first = dict(atts[i])
    twin = dict(first)
    choices = ["frontier", "mid", "small", "open"]
    twin["model_class"] = next(c for c in choices if c != first.get("model_class"))
    twin["latency_slo_ms"] = float(first.get("latency_slo_ms") or 100.0) * 7 + 13
    rest = atts[:i] + atts[i + 1:]
    a = {**b, "attestations": [*rest, first, twin]}
    z = {**b, "attestations": [*rest, twin, first]}
    pa = {k: payload_of(p) for k, (p, _) in recompute_all(a).items()}
    pz = {k: payload_of(p) for k, (p, _) in recompute_all(z).items()}
    assert pa != pz


def test_the_basket_comes_from_the_bundle_not_the_disk(bundle_bytes):
    b = parse_bundle(bundle_bytes)
    basket = json.loads(b["c_human_json"])
    rule = basket.get("rule") or {}
    if rule.get("aggregate") != "floor":
        pytest.skip("basket is not a floor rule; nothing simple to perturb")
    rule["floor_usd"] = float(rule["floor_usd"]) * 3.0
    moved = {**b, "c_human_json": json.dumps(basket)}
    base = {i: payload_of(p)["humanAdjustedBound"] for i, (p, _) in recompute_all(b).items()}
    alt = {i: payload_of(p)["humanAdjustedBound"] for i, (p, _) in recompute_all(moved).items()}
    assert base != alt, "the human bound did not move with the bundle's basket"


def test_a_print_from_another_fixing_is_left_out(fixing):
    """The store keeps an index's PREVIOUS print when its estimate fails; that
    print was not made from these inputs and must not enter this bundle."""
    from acr_evidence.bundle import read_basket_text

    _, inputs = fixing
    stale = next(iter(inputs.prints.values())).model_copy(update={"ts": inputs.print_ts - 3600})
    from dataclasses import replace

    mixed = replace(inputs, prints={**inputs.prints, "ACR-INF": stale})
    raw = build_print_bundle(mixed, chain_id=1, oracle="0x" + "0" * 40,
                             c_human_json=read_basket_text(), producer={})
    assert "ACR-INF" not in parse_bundle(raw)["prints"]


def test_parse_refuses_what_is_not_a_bundle():
    with pytest.raises(BundleError):
        parse_bundle(b"not json")
    with pytest.raises(BundleError):
        parse_bundle(canonical_bytes({"schema": "something/else"}))
    with pytest.raises(BundleError):
        parse_bundle(canonical_bytes({"schema": "acr.evidence.print/1", "chain_id": 1}))


def test_a_fresh_process_with_another_hash_seed_recomputes_exactly(tmp_path, bundle_bytes):
    """Cross-process is the real verifier's situation: a different interpreter,
    a different hash seed, nothing shared but the bytes."""
    f = tmp_path / "b.json"
    f.write_bytes(bundle_bytes)
    code = (
        "import sys,json;from acr_evidence.bundle import parse_bundle;"
        "from acr_evidence.recompute import recompute_all, compare;"
        "b=parse_bundle(open(sys.argv[1],'rb').read());"
        "bad={i:compare(b,i,p,d) for i,(p,d) in recompute_all(b).items()};"
        "bad={i:v for i,v in bad.items() if v};print(json.dumps(bad,default=str));"
        "sys.exit(1 if bad else 0)"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("ACR_")}
    env["PYTHONHASHSEED"] = "4242"
    r = subprocess.run([sys.executable, "-c", code, str(f)], capture_output=True, text=True,
                       env=env, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
