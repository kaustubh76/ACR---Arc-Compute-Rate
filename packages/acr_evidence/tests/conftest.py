"""Shared fixtures: one small real fixing, built through the press's own store."""

from __future__ import annotations

import pytest


@pytest.fixture(scope="session")
def fixing():
    """A real ``PrintStore.refresh`` over a small sim tape, and its inputs.

    Small (1500 events per service over two hours) so the suite stays fast, but
    the same code path the producer runs: store -> estimate_index ->
    stamp_provenance -> RefreshInputs.
    """
    from acr_sim import SimConfig
    from acr_tape import SimSource
    from index_api.store import PrintStore

    st = PrintStore(source=SimSource(config=SimConfig(events_per_service=1500, horizon=7200.0)))
    k = 491_000
    st.refresh(ts=k * 3600.0)
    inputs = st.inputs[k * 3600.0]
    # A fixture where an index silently fails to estimate would test the proof
    # on fewer indices than it claims; insist on all three.
    assert sorted(inputs.prints) == ["ACR-DATA", "ACR-GPU", "ACR-INF"]
    return st, inputs


@pytest.fixture(scope="session")
def bundle_bytes(fixing):
    from acr_evidence.bundle import build_print_bundle, producer_fingerprint, read_basket_text

    _, inputs = fixing
    return build_print_bundle(
        inputs,
        chain_id=5042002,
        oracle="0x00000000000000000000000000000000000000aa",
        c_human_json=read_basket_text(),
        producer=producer_fingerprint(),
        tape={"source": "sim", "events_per_service": 1500, "horizon": 7200.0},
    )
