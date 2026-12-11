# ACR Proof-of-Print: 2-minute demo recording script

Every command and screen here was run on 2026-12-11 and did what this script
says. Timings are what was measured then. The ledger grows by three prints every
hour, so read the counts off the screen, not off this page.

## Before recording (5 minutes)

1. **The soak is current.** `make proof-soak-status` says `running`. Then
   `scripts/walrus_worker.py --status` should show `live: 0`, `dead: {}`, and
   the newest fixing in `done`.
2. **Warm the browser.** Open https://arc-compute-rate.vercel.app/proof once and
   let the summary reach "N/N checked match", so the recorded load is the fast
   second one. Use a window about 1280 px wide.
3. **Warm the terminal.** In the repo, on branch `proof/walrus-evidence`, run
   `uv sync --all-packages --python 3.13`, then run the two commands from
   scenes 6 and 7 once. The first run of a session imports numpy and scipy.
4. **Avoid the top of the hour.** Don't record between :58 and :03 UTC. That's
   when the producer posts, and a recording that hammers the same Arc RPC can
   throttle it.
5. Increase the terminal font size and clear the scrollback.

## Script

| Time | Screen | What to show | Say (roughly) |
|---|---|---|---|
| 0:00–0:10 | `/proof`, top of page | The headline "Every print, stored where you can check it" | "ACR publishes compute prices on Arc. A price you can't recompute is a price you have to trust. So every print's inputs are on Walrus." |
| 0:10–0:28 | `/proof`, "What your browser checked" | The chip counting up to "N/N checked match", and the line "Read by your browser, not our server, from rpc.testnet.arc.io and aggregator.walrus-testnet.walrus.space" | "This page isn't our server talking. Your browser reads the ledger on Arc and the bytes on Walrus, and checks one against the other." |
| 0:28–0:48 | Fixings table, open the newest row | Rungs 1–5 green and rung 6 dim. Scroll to **Walrus blob id** (the full 43 characters) and **Morse entry** (`morse:testnet:acr-proof-of-print/prints/N`) | "Each hour is one Walrus blob, published through Morse. Arc recorded its hash. The bytes name this print, and their numbers are the oracle's, field by field." |
| 0:48–1:00 | Same row: click **forge one byte** | Rung 3 turns red ("DIFFERENT BYTES"), and the log says the forged copy was caught at step 3. Click **put the real bytes back** | "Change one byte, and it no longer matches what Arc recorded." |
| 1:00–1:15 | Payments table, open the 0.040000 USDC row | Rung 4, "the record hashes to the payment's commitment", and rung 5, "Spent log in block …". Optionally click the Tx link to show `decisionHash` on the explorer | "Payments too. The PolicyWallet committed on chain to a hash of why it paid. That reason is on Walrus, and it hashes to exactly that commitment." |
| 1:15–1:38 | Terminal | `uv run python scripts/verify_walrus.py all --sample 2`, about 19 s. Ends `prints 6/6 EXACT across 2 fixing(s) …; payments 7/7 EXACT; oracle coverage N/N recorded`, with a Morse entry per line | "The browser can't re-run the estimator. This can: two random hours, re-derived from the Walrus bytes, bit for bit." |
| 1:38–1:55 | Terminal | `uv run python scripts/verify_walrus.py print --latest --tamper`, about 16 s. Four forgeries: `CONTENT_MISMATCH`, `VALUE_MISMATCH`, `POLICY_MISMATCH`, `VALUE_MISMATCH`, each "caught", then "every forgery caught" | "And it catches forgeries: a flipped byte, a trade moved 0.01%, a looser policy, a dropped trade. Each fails at its own check." |
| 1:55–2:00 | `/proof` head line | The ledger and oracle links | "Arc for the commitments, Walrus for the evidence. Link in the description." |

## If something is off on the day

- **A row says "could not read".** The Arc RPC throttled a read. Opening the row
  retries it. It's never shown as a mismatch, and saying so on camera is fine.
- **Coverage says "N pending".** A fixing was posted in the last few minutes and
  is still being stored. It reaches `done` within about two minutes.
- **On Linux the terminal says `DRIFT`.** Record the terminal scenes on the Mac
  that produced the prints. On another numeric stack the prints agree to within
  5e-15 but aren't bit-identical, which the runbook explains.
