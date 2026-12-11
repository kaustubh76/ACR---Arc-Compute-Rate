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
uv sync --all-packages --python 3.13   # the producer's Python; uv fetches it if missing
uv run python scripts/verify_walrus.py all                             # EVERYTHING on the ledger
uv run python scripts/verify_walrus.py all --sample 3                  # 3 random fixings + every payment
uv run python scripts/verify_walrus.py print --latest                  # ACR-INF, newest print
uv run python scripts/verify_walrus.py print --latest --index ACR-GPU
uv run python scripts/verify_walrus.py print --latest --tamper         # four forgeries, each caught
uv run python scripts/verify_walrus.py coverage                        # N/N prints recorded
uv run python scripts/verify_walrus.py decision --hash <decisionHash>  # any recorded payment
```

### In a browser

[**arc-compute-rate.vercel.app/proof**](https://arc-compute-rate.vercel.app/proof)
needs nothing installed. Its client code reads the `EvidenceLedger`'s storage
from the Arc RPC (`count`, `subjectAt`, `entryOf`, in a few Multicall3 calls)
and fetches each blob from a public Walrus aggregator. No ACR server sits
between the reader and either one. For every entry it runs the checks a browser
can:

| # | Check | Prints | Payments |
|---|---|---|---|
| 1 | Arc recorded it | `entryOf(subject)` | same |
| 2 | Walrus returned the bytes | aggregator `/v1/blobs/<id>` | same |
| 3 | `sha256(bytes)` equals the recorded `contentHash` | WebCrypto | same |
| 4 | the bytes name this entry | `printSubject(oracle, index, ts)` re-derived | `keccak("acr.decision::"+canonical)` equals `decision_hash`, and `decisionSubject` matches |
| 5 | they say what the chain says | the oracle's nine payload fields, read with `historyAt` | the `Spent` log at the bundle's block carries that hash and that tx |
| 6 | re-run the estimator | **not in a browser**: shown dim, with the command | n/a |

The newest six fixings and every payment are checked on load (about 10 s), and
the rest on request. **Forge one byte** flips a byte of the fetched copy and the
ladder stops at step 3. A read that fails (a throttle, a dropped connection) is
shown as "could not read", never as a mismatch, and opening the row retries it.
Every row names where its bytes live: the **Walrus blob id** (what the ledger
stores) and the **Morse entry** (what its `Recorded` event names, for example
`morse:testnet:acr-proof-of-print/prints/14`). An open row shows both in full,
with the blob id linked to the aggregator and a Copy button.
Every encoding the page uses is pinned to vectors the Python code produced, in
`apps/terminal/lib/proofCheck.test.ts`. On 2026-12-11 the page checked 55/55
ledger entries (48 prints and 7 payments), and its Morse entries matched the
Python verifier's, one for one.

### On the command line

`all` reads the ledger and the oracle's histories in bulk through Multicall3 and
fetches the blobs a few at a time, so most of its time is the estimator re-run,
about 2 s per fixing. Measured on 2026-12-11: 17 fixings and 7 payments in 42 s;
`all --sample 2` in 19 s; `print --latest --tamper` in 16 s. (Before the bulk
reads, the same 16 fixings took 308 s, almost all of it RPC round trips.)

`all` walks every subject the `EvidenceLedger` holds, fetches each Walrus blob
once, and requires each bundle to account for every subject the ledger points
at it before re-running the checks below on every print and every payment. A
ledger entry aimed at a genuine bundle that does not name it is
`BUNDLE_INVALID`, not a pass. It ends with one line, for example
`prints 30/30 EXACT across 10 fixing(s); payments 7/7 EXACT; oracle coverage 30/30 recorded`.
On a machine whose numeric stack differs from the producer's it reads, for
example, `prints 0/12 EXACT + 12 DRIFT`, preceded by a line saying why (see the
limits below).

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

## Payments on record

Seven real `PolicyWallet` payments have their decision records on Walrus, and
each verifies EXACT: the stored record hashes to the `decisionHash` in the
payment's `Spent` event, and that event's recipient, amount and category match
the record.

| Payment | Wallet | USDC | To | How | Morse entry |
|---|---|---|---|---|---|
| [`0xe5a47fd9…`](https://explorer.testnet.arc.io/tx/0xe5a47fd99f8204454adcd3158df9f3d5c25c2e6634893648e032d3678e3975bb) | 0xa67F…834b | 0.040000 | 0x1547…5379 (ACR's own press address) | `spend`, Dec 2026 | `decisions/0` |
| [`0xc72a0399…`](https://explorer.testnet.arc.io/tx/0xc72a03999b58c4a489c36134a91825a3fcc375160e5c87bda71a29da8dc99eff) | 0xA755…5b32 | 0.000200 | 0x8366…5cb0 | `spend`, Oct 2026, backfilled | `decisions/1` |
| [`0x289e3986…`](https://explorer.testnet.arc.io/tx/0x289e398693d3be3e0ef798d51bd7a93cdf2c007e048930b4cb66c2266d920124) | 0xA755…5b32 | 0.039686 | 0xefe0…DF19 | `spend`, Oct 2026, backfilled | `decisions/2` |
| [`0xd5c57e8c…`](https://explorer.testnet.arc.io/tx/0xd5c57e8cd29cdddc677fc7fa5633466d97bf26d46a4cf92fccd680896088c461) | 0xA755…5b32 | 0.000200 | 0x8366…5cb0 | `spend`, Oct 2026, backfilled | `decisions/3` |
| [`0xf547349b…`](https://explorer.testnet.arc.io/tx/0xf547349b4c83398c469c2f1fce9523f50f0f8d4e67e25384a59a68c3f94672e4) | 0xA755…5b32 | 0.000200 | 0x8366…5cb0 | `spend`, Oct 2026, backfilled | `decisions/4` |
| [`0x8b3e8c8b…`](https://explorer.testnet.arc.io/tx/0x8b3e8c8b2cbac8fe615446515579818cb6dc8e0ebacaf2936799fa298218679a) | 0xA755…5b32 | 0.069463 | 0xEC95…cF9D | `spendApproved` (owner signed), Oct 2026, backfilled | `decisions/5` |
| [`0x61238e8e…`](https://explorer.testnet.arc.io/tx/0x61238e8e9fc84e6279a7c5fe468f854eda73233cfed8fb719a96be7f8c660a82) | 0xA755…5b32 | 0.044614 | 0x0721…9b23 | `spend`, Oct 2026, backfilled | `decisions/6` |

The six October payments were made by ACR's operator (business `acr-fleet`)
before Proof-of-Print existed. Their records survived only in the committed
archive `services/index_api/index_api/operator_decisions.jsonl`, because every
deploy erased the operator's disk. `scripts/backfill_decisions.py` found each
payment from the chain alone and refused to store a record unless the
verifier's own checks said EXACT. Each bundle carries a `provenance` note saying
so, beside the hashed string and never inside it.

The owner-approved payment shows why records are matched by hash and never by
position. Its `decisionHash` commits to the escalation the owner approved
(archive row 15, intent `escalate`), not to row 18, which logged the approval
and its result. Hashing row 18 gives a different value.

Old payments stay checkable after the RPC forgets them. Arc testnet's public RPC
no longer returns receipts for payments this old, but it still serves the logs
of the block. The verifier reads the block from the stored bundle, then decodes
the `Spent` from the chain and checks every field against the record.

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
- **A throttled hour is retried, not skipped.** A tick that fails (for
  example an HTTP 429 from the Arc RPC) retries every minute until it lands,
  never past the next fixing. This is safe because a tick skips any fixing
  already spooled or already on the oracle.
- **Coins and the address balance.** The Sui faucet now credits an *address
  balance*, not a coin. Upload gas was seen to come out of it first, but
  `walrus get-wal` (the WAL exchange) needs a SUI coin and WAL is spent from
  coins. So the worker's floors and `--status` runway count coin objects only,
  which makes the SUI hours a floor, and list the address balance beside them.
  To swap it for WAL, use an SDK transaction (`coinWithBalance` into
  `wal_exchange::exchange_all_for_wal`).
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
  integers match exactly. On a different BLAS they agree to within 1e-12 but
  differ in the last bits, which the verifier reports as `DRIFT` (exit 4), distinct
  from both EXACT and a mismatch. The bundle records the producer's numeric stack
  so the difference is visible. **Measured on 2026-12-11** from a fresh clone with
  no `.env`, in `python:3.13-slim` on `linux/arm64` and `linux/amd64`
  (scipy-openblas): every sampled print was `DRIFT`, the largest relative
  difference was 5.0e-15 (200 times inside the bound), all 7 payments were EXACT,
  coverage was 42/42, and every `--tamper` forgery was still caught. A forgery
  moves a value by many orders of magnitude more: the 0.01% price move shifts
  the print by about 1e-4.
- **The payment pays ourselves.** The one real PolicyWallet payment sends
  0.04 USDC to `0x1547B0d3…5379`, which is ACR's own press address and the
  wallet's agent. It is a real `spend` through the real policy (budget, per-tx
  limit, `Spent` with `decisionHash`), and its record says so in a `memo`; it is
  not a purchase from a third party.
- **A dedicated oracle.** These prints go to their own `ACROracleV2` instance,
  deployed from the same source as ACR's oracles, whose only signer is the
  producer. The existing testnet oracle can also be posted to by the hosted press,
  which would leave prints there with no stored inputs.
