# ACR Proof-of-Print: submission text (Arc × Walrus, December 2026)

Each section below answers one standard submission field and can be pasted on
its own. Numbers are dated. Every address and link was opened on 2026-12-11.
The live state is always on the page in the second line below, not in this file.

---

## Project name

ACR Proof-of-Print

## One line

Every compute-price print ACR posts on Arc can be re-derived from the exact
bytes stored on Walrus, and the reason behind every agent payment is stored
there too. Check it in your browser, or recompute it bit for bit.

## Links

| | |
|---|---|
| Check it in a browser | https://arc-compute-rate.vercel.app/proof |
| Code (public) | https://github.com/kaustubh76/ACR---Arc-Compute-Rate/tree/proof/walrus-evidence |
| Runbook (verify without a key) | https://github.com/kaustubh76/ACR---Arc-Compute-Rate/blob/proof/walrus-evidence/docs/PROOF_OF_PRINT.md |
| Proof oracle (`ACROracleV2`, Arc testnet) | https://explorer.testnet.arc.io/address/0x792Af16E9804968782b337a0b9D69C0de6b21CA6 |
| `EvidenceLedger` (Arc testnet) | https://explorer.testnet.arc.io/address/0x6F70B3332Ec98B6b954f55898CfAcD61C1B23433 |
| One stored fixing on Walrus | https://aggregator.walrus-testnet.walrus.space/v1/blobs/XPupXD8JFgxCCKueYkmxuuiZSE6yTy44k66W-w1xQs0 |
| Demo video | _to be added_ |

## The problem

ACR (Arc Compute Rate) publishes benchmark prices for AI compute: inference,
GPU-hours and data. Agents use them to tell whether a bill is fair. A benchmark
is a number other people act on, and a number you cannot recompute is a number
you have to trust. Most oracles publish the result and keep the inputs. So when
a print looks wrong, nobody outside can show how it was made, or that it was
made honestly.

Agent payments have the same gap. ACR's `PolicyWallet` already commits every
USDC payment on chain to a `decisionHash`, the hash of the record that says why
the payment was allowed. But that record lived on a server disk that every
deploy erased. The commitment outlived the thing it committed to.

## What it does

A dedicated `ACROracleV2` on Arc testnet prints three indices every hour:
ACR-INF, ACR-GPU and ACR-DATA. For every hourly fixing, the producer packs the
exact inputs the estimator ran on into one canonical JSON bundle: the trades,
the seller attestations in the order it read them, the settings, the basket
file, and the producer's numeric stack. It then:

1. **re-derives the prints from that bundle in a fresh process**, so a bundle
   our own verifier would fail never leaves the machine;
2. **stores the bundle on Walrus** through Morse;
3. **reads it back** from a public Walrus aggregator and checks its sha256;
4. **records the sha256 and the Walrus blob id on Arc** in `EvidenceLedger`, a
   write-once contract keyed by the print it proves.

Anyone can then fetch the bytes, check them against Arc, re-run the estimator
and get the oracle's own integers, bit for bit. The same pipeline stores the
decision record behind every `PolicyWallet` payment, keyed by the payment's
`decisionHash`.

As of 2026-12-11 08:00 UTC the ledger holds **55 entries**:

- **48 prints**, from 16 hourly fixings in a row.
- **7 payments.** One is a live 0.04 USDC spend. The other six are real agent
  payments from October, recovered from a committed archive and stored only
  after each one re-hashed to the `decisionHash` it carries on chain.

## How it uses Walrus

- **One blob per hourly fixing** (about 0.75 MB of canonical JSON, all three
  indices), and **one blob per payment record**. Both are published through
  **Morse** as entries in the publication `acr-proof-of-print`, in the
  collections `prints` and `decisions`.
- **Stored for 30 epochs** on Walrus testnet; the first fixing for the maximum
  53. Uploads go through the **upload relay**: direct fan-out from a laptop
  failed after the blob was paid for, and the relay fixed it.
- **Read back before it counts.** The worker fetches every blob from a public
  aggregator and checks its sha256 before anything is recorded on Arc, so a
  ledger entry always points at bytes Walrus actually serves.
- **Verifiers read Walrus directly.** The CLI and the browser page fetch the
  bytes from a public aggregator, with nothing of ours in between. Every row on
  the page names its Walrus blob id and its Morse entry
  (`morse:testnet:acr-proof-of-print/prints/N`).
- **No double payment for storage.** A paid upload is never repeated, even when
  its output can't be parsed. The item is parked for a person instead.

## How it uses Arc

- **`ACROracleV2`**: a dedicated instance on Arc testnet whose only signer is
  the producer. Every print on it has stored inputs.
- **`EvidenceLedger`**: a write-once contract. Each entry is keyed by
  `keccak(1, oracle, indexId, ts)` for a print, or `keccak(2, wallet,
  decisionHash)` for a payment. It stores the content hash, the Walrus blob id
  and when it was recorded. The `Recorded` event also names the Morse entry.
- **`PolicyWallet`**: a USDC payment passes on-chain policy (budget, per-payment
  limit) and emits `Spent` with a `decisionHash`. The record behind that hash
  is now on Walrus and on the ledger.
- **USDC as gas.** Every Arc transaction here, prints, records and the payment,
  is paid in USDC.

## How to check it (no key, no account)

**In a browser:** https://arc-compute-rate.vercel.app/proof. Your browser reads
the ledger from Arc and every blob from Walrus. For each entry it shows, as a
ladder of steps:

1. Arc recorded it.
2. Walrus returned the bytes.
3. The bytes are the ones Arc recorded.
4. The bytes name this print or payment.
5. They say what the chain says: the oracle's nine payload fields, or the
   `Spent` log's `decisionHash`.

**Forge one byte** flips a byte of the fetched copy, and the ladder stops at
step 3. The one thing a browser does not do is re-run the estimator; the page
gives the command for it.

**On the command line:**

```bash
git clone -b proof/walrus-evidence https://github.com/kaustubh76/ACR---Arc-Compute-Rate
cd ACR---Arc-Compute-Rate && uv sync --all-packages --python 3.13
uv run python scripts/verify_walrus.py all                      # every print and payment
uv run python scripts/verify_walrus.py print --latest --tamper  # four forgeries, each caught
```

`--tamper` forges the real bundle four ways: one flipped byte, a trade price
moved 0.01%, a loosened cleaning policy, and a dropped trade. Each forgery is
caught by its own check.

## Honest limits

- **The market tape is simulated.** Every testnet ACR index runs on the
  simulator, so this proves the pipeline (this number came from these inputs by
  this code), not that the inputs are real market data.
- **Bit-exact on the producer's platform.** Recomputed on the producer's
  platform (macOS arm64), every print is EXACT. On Linux arm64 and amd64,
  measured on 2026-12-11 from a fresh clone, every print agrees to within 5e-15
  relative but is not bit-identical (`DRIFT`). Payments are EXACT everywhere,
  and every forgery is still caught: the 0.01% forgery moves a print by about
  1e-4.
- **Arc cannot see Sui.** The ledger proves which bytes were committed, not that
  Walrus still serves them. Availability is checked off-chain, and an
  unavailable blob is reported as that, never as a mismatch.
- **Walrus testnet storage is time-limited.** 30 epochs is about a month, which
  keeps everything through early January 2027.
- **The live payment pays ourselves.** The 0.04 USDC spend goes to ACR's own
  press address. It is a real spend through the real policy, and its record says
  so. The six October payments were made by ACR's operator agent before
  Proof-of-Print existed. Three of them also went to an ACR address (the testnet
  poster `0x8366…5cb0`); the runbook lists every recipient.

## Built with

Arc testnet (USDC gas), Solidity/Foundry (`EvidenceLedger`, `ACROracleV2`),
Walrus testnet through Morse (CLI 0.14.0, upload relay), Python 3.13 (producer,
worker, verifier, numpy/scipy estimator), web3.py, Next.js 16 and viem (the
`/proof` page), and the Sui TypeScript SDK (WAL funding).
