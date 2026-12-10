# Proof-of-Print: every ACR number on this oracle, re-derivable from bytes on Walrus

A benchmark you can't recompute is a number you have to trust. ACR publishes
compute-price prints on Arc. Proof-of-Print stores, for every print on a
dedicated testnet oracle, **the exact bytes the estimator ran on**. They are
stored on Walrus through Morse, and the sha256 of those bytes plus the blob id
are recorded on Arc by a write-once `EvidenceLedger`. Anyone can then fetch the
bytes, check them against Arc, re-run the estimator, and get **the oracle's own
integers, bit for bit**.

The same goes for money. Every `PolicyWallet` payment already commits on chain to
a `decisionHash`, the keccak of the decision record that justified it. Those
records used to live on a disk that every deploy erased. Now each one is stored on
Walrus and recorded on the same ledger, so the reason for a USDC payment is
checkable too.

## Check it yourself (no key, no account)

```bash
git clone … && cd …          # this repo, at the submission tag
uv sync --all-packages
uv run python scripts/verify_walrus.py print --latest                  # ACR-INF, newest print
uv run python scripts/verify_walrus.py print --latest --index ACR-GPU
uv run python scripts/verify_walrus.py print --latest --tamper         # four forgeries, each caught
uv run python scripts/verify_walrus.py coverage                        # N/N prints recorded
uv run python scripts/verify_walrus.py decision --hash <decisionHash>  # the payment below
```

For a print, the verifier walks one ladder and stops at the first rung that fails:

| # | Check | Fails as |
|---|---|---|
| 1 | `EvidenceLedger.entryOf(printSubject(oracle, index, ts))` names a blob | `NOT_RECORDED` (`PENDING` if posted < 30 min ago) |
| 2 | the blob can be fetched from a Walrus aggregator | `UNAVAILABLE` (cannot check, **not** false) |
| 3 | `sha256(bytes)` equals the recorded `contentHash` | `CONTENT_MISMATCH` |
| 4 | the bundle names this chain, oracle, index and timestamp | `BUNDLE_INVALID` |
| 5 | the print is on `ACROracleV2` at that timestamp | `NOT_ON_CHAIN` |
| 6 | `policy_hash(bundle.settings)` equals the print's `policyHash` | `POLICY_MISMATCH` |
| 7 | `estimate_index` on the bundle gives the print's 10 integers, `n_obs` and exclusion sets | `VALUE_MISMATCH` (or `DRIFT`, see limits) |

Exit codes: `0` EXACT · `1` falsified · `2` usage · `3` cannot check now · `4` drift only.

`--tamper` takes the real bundle it just verified and forges it four ways. It exits
0 only if each forgery is caught at its own rung:

| Forgery | Caught as |
|---|---|
| flip one byte of the stored bundle | `CONTENT_MISMATCH` |
| move one trade's price by 0.01%, then re-hash so the ledger check passes | `VALUE_MISMATCH` |
| loosen the trim policy, then re-hash | `POLICY_MISMATCH` |
| drop one trade, then re-hash | `VALUE_MISMATCH` |

## What is where

| | Address / link |
|---|---|
| Proof oracle (`ACROracleV2`, Arc testnet 5042002) | [`0x792Af16E9804968782b337a0b9D69C0de6b21CA6`](https://explorer.testnet.arc.io/address/0x792Af16E9804968782b337a0b9D69C0de6b21CA6) |
| `EvidenceLedger` | [`0x6F70B3332Ec98B6b954f55898CfAcD61C1B23433`](https://explorer.testnet.arc.io/address/0x6F70B3332Ec98B6b954f55898CfAcD61C1B23433) (deployed at block 76626264) |
| `PolicyWallet` (the payment) | `0xa67F188746f479A9d93D112BeeB7aadB90bE834b` |
| Morse publication (Walrus testnet) | `acr-proof-of-print` (`0x6d80b60d5479eba4d8694052f4e8a0677b49479b92dd89c597612ad490d5c813`), blob-mode collections `prints` and `decisions` |
| One bundle on a Walrus aggregator | [the first fixing, 1796918400](https://aggregator.walrus-testnet.walrus.space/v1/blobs/XPupXD8JFgxCCKueYkmxuuiZSE6yTy44k66W-w1xQs0) (771,812 bytes, `morse:testnet:acr-proof-of-print/prints/0`) |
| The payment (`Spent` with `decisionHash`) | [`0xe5a47fd9…75bb`](https://explorer.testnet.arc.io/tx/0xe5a47fd99f8204454adcd3158df9f3d5c25c2e6634893648e032d3678e3975bb): 0.04 USDC to `0x1547B0d3C334F264D28B087566B512AB5CD85379`, decisionHash `0xa4f1c9de0407b8af80a5afac8e280413094f2149183e24df9fee965b0ee2406e`; its record is [on Walrus](https://aggregator.walrus-testnet.walrus.space/v1/blobs/TdbOTcI4tvKMVwnJqQeW8OsSMXhpGQOldqDkLS8S6Mc) |

## How it runs

```
proof_press.py (hourly)    PrintStore.refresh → bundle + intent to the spool → post to the proof oracle
PolicyClient.spend*()      decision record to the spool BEFORE the USDC moves
walrus_worker.py (loop)    confirmed on chain → re-derived EXACT in a fresh process → morse entry add
                           → read back from an aggregator, sha256 equal → EvidenceLedger.record
```

- **Nothing unverifiable is published.** Before any upload, the worker re-derives
  every print in a fresh interpreter, and a bundle that our own verifier would fail
  never leaves the machine.
- **No double spend of storage or of the ledger.** A paid Morse upload is never
  repeated, even when its output can't be parsed; the item is parked for a person.
  A sent ledger transaction is re-checked on chain before anything is sent again.
  The ledger is write-once, so the worst a crash can cost is one orphaned blob.
- **One bundle per hourly fixing** holds all three indices: one upload and one
  `record` transaction per hour. A bundle is about 0.7 MB of canonical JSON, and
  the aggregator link opens it in a browser.
- **The producer holds one key**, which can only sign proof-oracle prints and
  record evidence. It reads no `.env` and refuses to start if any press key is in
  its environment.

## Honest limits

- **The tape is simulated.** Every ACR index on testnet runs on the simulator
  (`ACR_TAPE_SOURCE=sim`; real Arc USDC transfers carry no compute-price signal).
  Proof-of-Print proves the pipeline: this number came from these inputs by this
  code. It does not prove the inputs are real market data.
- **Arc can't see Sui.** The ledger proves which bytes were committed, not that
  Walrus still serves them. Availability is checked off-chain, and an unavailable
  blob is reported as `UNAVAILABLE`, never as a mismatch.
- **Walrus testnet is not forever.** Testnet epochs are one day. The first fixing
  was stored for 53 epochs (the maximum); later blobs are stored for 30, which is
  what our testnet WAL covers at one blob an hour (each blob is billed about
  65 MiB, mostly shard metadata, so ~0.011 WAL at 30 epochs). That keeps
  everything through early January 2027. The Walrus testnet is also wiped every
  few months.
  Morse uploads blobs as deletable, so the Sui key that paid for them could delete
  them early. That would show as `UNAVAILABLE`; it could never substitute
  different bytes.
- **EXACT is exact on the reference platform.** The estimator runs LAPACK (an SVD
  and a linear solve), and a WAD integer exposes every bit of a float64. Recomputed
  on the producer's platform (macOS arm64, Accelerate, single-threaded), the
  integers match exactly. On a different BLAS they agree to about 1e-12 but may
  differ in the last bits, which the verifier reports as `DRIFT` (exit 4), distinct
  from both EXACT and a mismatch. The bundle records the producer's numeric stack
  so the difference is visible.
- **The payment pays ourselves.** The one real PolicyWallet payment sends
  0.04 USDC to `0x1547B0d3…5379`, which is ACR's own press address and the
  wallet's agent. It is a real `spend` through the real policy (budget, per-tx
  limit, `Spent` with `decisionHash`), and its record says so in a `memo`; it is
  not a purchase from a third party.
- **A dedicated oracle.** These prints go to their own `ACROracleV2` instance,
  deployed from the same source as ACR's oracles, whose only signer is the
  producer. The existing testnet oracle can also be posted to by the hosted press,
  which would leave prints there with no stored inputs.
