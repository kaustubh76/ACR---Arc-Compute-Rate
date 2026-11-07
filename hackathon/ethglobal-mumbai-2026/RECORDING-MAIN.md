# The main cut — one video, both tracks

Arc and World in a single recording. Act 1 runs against **live Arc Testnet**, so
every transaction in it has a hash a judge can open. Act 2 runs against a local
anvil through `make rehearse-float`, which prints the value at every step so the
screen does the talking and the narration only has to say *why*.

**Read this once before pressing record.** The one thing an edit cannot fix is a
missing clip, and one of the clips is mandatory.

---

## Step 0 · Read the length limit off the submission form

Do this first, before any other preparation. It governs the whole document.

`RECORDING-WORLD.md` records that the limit could not be read last time and the
pages disagreed — anything from "under 3 mins" to "5 minutes or less". The script
below lands at **~3:40**. If the form says 3:00, use the drop order in the next
section; it is written down precisely so nobody is improvising a cut at six in
the morning.

## If it has to be shorter — the drop order

Cut from the top of this list. Each entry says what it costs, so the decision is
informed rather than panicked.

| drop | saves | lands at | what it costs |
|---|---|---|---|
| 1 · World's "parked, not refused" beat (2:30) | ~17s | 3:23 | Fold it into the approval beat as one sentence. The denial still carries the argument. |
| 2 · the provider-spread beat (0:18) | ~17s | 3:06 | The *why a band* argument becomes assertion. The five-fold spread survives in `SUBMISSION.md`. |
| 3 · the compile half of the Studio beat (2:12) | ~10s | 2:56 | Keep the drift — drop "seven of eight fields". Say "it compiled a policy our validator accepted" and move on. |
| 4 · the close down to its first and last sentence | ~8s | 2:48 | Lose the blocked-check explanation; keep "re-derivable from one command". It is in the README and the submission table. |

**Do not drop, in order of how much they carry:**

1. **The deny clip.** It is a hard rule below, not a preference.
2. **The Studio drift** (2:12). This is the Arc Studio Continuity track and that
   sentence is the only moment the tool is shown doing something we could not
   have done ourselves. The policy beat at 2:00 shows Studio's *output*; this
   shows its *judgement*.
3. **The USYC beat** (1:40). The newest work, asked for specifically, and the
   registry read is the one place a refusal gets explained rather than observed.
4. **The policy beat** (2:00), because the refusal *reason* changing is what
   proves the policy landed rather than merely deployed.

---

## Before you start

**Act 1 — the live chain. Run this block, then read your own numbers off it.**

**Do not pin these numbers back into this document.** An earlier draft did, and
within four hours all three were wrong — the tape spends the treasury while you
sleep. Run the block, read your own output. Pipe through `cast to-fixed-point 6`
or you are dividing micro-USDC by a million on camera.

```bash
R=https://rpc.testnet.arc.io
V=0xb030e7e592eb2d8a989c7cbca01270b957bb4bdc
U=0x3600000000000000000000000000000000000000
cast to-fixed-point 6 $(cast call $U 'balanceOf(address)(uint256)' $V --rpc-url $R)          # buffer
cast to-fixed-point 6 $(cast call $V 'totalValueUsdc()(uint256)' --rpc-url $R)               # under management
cast to-fixed-point 6 $(cast call $V 'remaining(bytes32)(uint256)' $(cast keccak scout) --rpc-url $R)   # of 60
cd float && FLOAT_NET=arc-testnet npm run verify                                             # see the note below
```

Run at 09:10 it printed buffer **2.683425**, under management **8.944750**, scout
cap **37.839750** of $60 — eight payments of headroom and thirty-six of cap,
ready to record. Those are a worked example of the block's output, **not**
figures to read on camera.

**What you need, in shapes rather than figures:** under management ≥ about three
payments of `~1.055` each, and the scout's remaining cap above one payment. If
the buffer is dry, `make float-sweep` returns the test seller's takings — no
faucet needed. Enough for the cut is **not** enough to leave a tape running
beforehand.

**The scout's cap rolls at 04:09 IST and the tape spends roughly $3/hour against
$60.** Record in the morning and there is plenty; record late in the window and
T2/T5 are refused for the cap, which looks exactly like the product failing and
is not. The suite now says which it is, but do not find that out on camera.

Open `https://arc-compute-rate.vercel.app/float` and confirm it says `live` with
a buffer matching the chain. Verified 200 and hydrating at 07:45 — 32 KB of HTML
becoming a 111 KB DOM, all fifteen assets served.

**Act 2 — anvil.** Per `RECORDING-WORLD.md`, but with one new hazard:

```bash
lsof -nP -iTCP:8546 -sTCP:LISTEN     # CHECK FIRST
```

Something was already listening on 8546 at 04:55 and it may be another session's
node, carrying state that is not yours and possibly a different chain. A foreign
node answers just as fast as a fresh one and nothing will warn you. Confirm it is
yours or use another port. **Do not `pkill anvil`** — it is not necessarily ours
to kill.

```bash
cd contracts && forge build          # the artifact must match the source
make rehearse-float                  # run it TWICE before recording
```

The first run tells you the stack is healthy; the second is the one you will have
muscle memory for. Each run deploys a fresh vault, so nothing carries over.

**Screen set-up:** one window, nothing else. No notifications. Font large enough
that a judge on a laptop can read `18.540000 USDC` — if in doubt, too large. Do
not clear the screen between legs: a viewer scrolling back should see the denial
sitting under the approval.

## Hard rules

- **The deny clip is mandatory.** A submission without an unsuccessful path is
  incomplete, and the denial is what proves the system refuses rather than
  merely succeeding slowly.
- **Screen capture only.** Not filmed on a phone.
- **Human narration.** No text-to-speech, no AI voice.
- **Do not speed it up.** Sped-up footage reads as hiding something.

---

## Act 1 · Arc — the money (0:00 – 2:30, live testnet)

| t | you do | you say |
|---|---|---|
| 0:00 | dashboard, runway panel | "This agent's wallet holds zero dollars. Not a small allowance — **zero**, before and after every payment it causes. It is about to pay a bill anyway. Anyone can park USDC in a yield vault; a treasury only exists if it can *forecast*, and forecasting what an agent will spend needs a live price of compute. We've printed it since September." |
| 0:18 | the three prints, then llama-3.3's spread | "Nine providers serve this one model between $0.000155 and $0.000783 per thousand tokens. A five-fold disagreement about one product. That's why a fair price has to be a *band*, and why the treasury carries that spread as its margin." |
| 0:35 | `npm run agents -- --once --park 0.5`, then click the **four steps** on the paid row | "The price is read, the exact shortfall comes out of the Morpho vault, the seller is paid, the receipt is written. One transaction. That USDC was earning yield in the previous block. This walkthrough page was written by Arc Studio." |
| 1:05 | stay on step 2, read the two numbers aloud | "It pulled fifty-five cents against a dollar-five payment, because fifty cents was already liquid. It pulls the *shortfall*, not the payment — that's the difference between just-in-time funding and simply keeping your money elsewhere. Log 28, then log 30. Arc has no transaction tracing, so the **order of the logs is the proof**, and anyone with an ordinary node can check it." |
| 1:22 | the refused row; open its `Denied` event | "Now the same request at three times the rate. Refused, on chain, in English, with the fair counter-price attached. The benchmark is the bouncer." |
| 1:40 | scroll to **“The second sleeve, and the two gates in front of it”** | **(see the script below — get this one exactly right)** |
| 2:00 | edit `policy.config.json` to freeze waster → `npm run policy` → next agent tick | "The treasurer writes a sentence, not Solidity — Arc Studio compiles it to JSON and *our* validator refuses it if it's wrong. One transaction, and the refusal **reason** changes: it was 'quote exceeds ACR fair band', now it's 'agent frozen by policy'. The policy didn't just land — it's what answered." |
| 2:12 | `float/app/studio.html` — scroll to run 0, then the drift panel | "And here is every Arc Studio run that built this, traced. Same sentence in; it emitted a policy our validator **accepted**, matching the live chain on seven of eight fields. It disagreed on one — whether 'never more than 1%' binds a *human* approver too — and its reading is arguably the more faithful one. Then this: asked only which agent is frozen, it volunteered that our committed policy file says a twenty-five dollar cap where the chain says sixty. **It found a drift in our own repository that we hadn't.** Real trace ids, and the run changed no files." |

### The USYC beat, at 1:40 — the wording matters

The panel is headed **"The second sleeve, and the two gates in front of it"**,
and it labels them on screen: *gate one · Circle's entitlements registry* and
*gate two · our own policy*. Say "two gates", not three — the screen is counting.

This is the newest work and the easiest thing on the whole recording to
overstate. Say it close to this:

> "Idle float sits in two tiers. The working tier is a real Morpho Vault V2, and
> that's the one the just-in-time pull hits. The reserve tier is Circle's own
> tokenised treasury fund, USYC — and the sleeve in front of it is real, written
> against the Teller's verified ABI. **The fund behind it today is ours, named
> `SimUsycTeller` so the explorer says so** — though its *price* is Circle's, read
> from their own NAV oracle, so what's simulated is the permission and nothing
> else.
>
> And we didn't guess at the permission. We asked Circle's entitlements registry:
> **we hold no roles, and `deposit` wants role zero or role nine.** So the support
> ticket can name the role instead of asking for access.
>
> Two gates, and only one of them is Circle's. The other is ours: a hundred
> percent of every sweep is routed to the working tier, so the grant alone would
> never fund this leg. When the allowlist lands it's one constructor argument —
> and a policy change we control."

**Do not say** we hold USYC, or that the reserve is live. A staticcall of
Circle's real Teller reverts `NotPermissioned()`, acceptance check T15 reports
that on every run, and the production vault's reserve slot is deliberately
`address(0)`.

**The detail worth keeping if a judge leans in**, and say it as a shape rather
than a number: `maxDeposit` returns a **non-zero** figure for the very address
that cannot deposit. The obvious eligibility check is a lie, and we only know
because we drove the deposit itself. Do not quote the integer — it read 5,723,443
once, 3,161,154 an hour later and 3,125,338 after that, because it is per-address
and tracks the fund's daily subscription limit. Offer to run it instead:

```bash
cast call 0x9fdF14c5B14173D74C08Af27AebFf39240dC105A 'maxDeposit(address)(uint256)' \
  0x64E21e01e7D9Abfd4C32cfaC4F590B24ECf38d16 --rpc-url $R
```

## Act 2 · World — the human (2:30 – 3:24, anvil)

| t | you do | you say |
|---|---|---|
| 2:30 | rehearse step 4, parked | "Over the per-request threshold, this request is **not** refused — a checkpoint opens on chain, naming the agent and the exact request hash. And one detail that makes it real: the earlier refusal burned its nonce, so a price move can never make it payable later. The parked one still holds its nonce. That's the one a human can clear." |
| 2:47 | step 5, approved | "A human authenticates with World ID. The token is validated against nine named checks. Then one single-use signature, and the money moves. The checkpoint is consumed — the same approval cannot be used twice." |
| 3:04 | **step 6, DENIED** | "Same request, human says no. `CheckpointResolved(denied)` on chain — **and the seller's balance does not move.** The refusal is evidence, not silence." |

**The sentence to get right**, because it is the whole argument and the easiest
thing to overstate:

> An approval **widens** the band. It never removes it. A person can authorise
> paying more than usual. Nobody — including the approver — can authorise paying
> an unpriced amount to an unapproved seller.

**Do not claim** the approver is the only trusted party. Our own audit found the
executor can resolve an open checkpoint, including writing EXPIRED over a
signature a human already gave. It is disclosed in the submission; if a judge
asks, say so plainly and say it is unrepaired.

## Close (3:24 – 3:40)

| t | you do | you say |
|---|---|---|
| 3:24 | `npm run verify` scrolling, then the continuity table | "Fifteen checks against a live chain, re-derivable from one command — and each prints what it *observed*, not a tick. Fourteen pass. One says it cannot ask from here, and names what it would need: registering a guest agent takes the registrar's key, and that key is deliberately not on this laptop. ETHOnline we built the price of compute. This weekend, the price runs the money." |

**Expect a `BLOCK` and do not flinch at it.** The suite prints **14 passed, 1
blocked** and exits **0**. The blocked check is T10, guest registration. The
roles were separated so that no single key can park a payment, approve it, *and*
register the agent that asked for it — this laptop holds the agent's key, not the
registrar's. A suite that printed "pass" there would be lying, and one that
printed "fail" would be blaming the product for a key being in the right place.

If a judge pushes on it, the gate is still proved from this side: T12 reads
`guestDailyCap()` at **$2** and shows a staticcall of `registerGuest` from the
deployer reverting `not registrar`. Read-only, no key needed.

---

## Clips to keep separately, whatever the edit does

A judge may ask for any of these on their own:

1. **The denial**, with the seller's balance visible before and after.
2. **The just-in-time pull**, with both log indices on screen.
3. **The 3× refusal** with its `Denied` event and fair counter-price.
4. **The yield panel** showing two gates with ownership attributed.
5. **The Studio drift**, from `studio.html`: the trace, the $25 in the artifact,
   the $60 on chain. Thirty seconds, stands entirely alone, and it is the clip
   to lead with if a judge asks what Arc Studio actually did.
6. The expiry and the wrong-human refusal, from `make rehearse-float` steps 7
   and 8 — not in this cut, but the strongest answers to "what if the approver
   is compromised".

## If something goes wrong on camera

| it breaks | you do |
|---|---|
| RPC flaky mid-demo | the dashboard retries every 12s by itself; keep talking, it comes back |
| a print has gone stale on screen | that is the product working — say so, then `npm run keeper -- --once` |
| the treasury is empty | `make float-sweep` returns the seller's takings; no faucet needed |
| a transaction appears to hang | Arc silently drops anything under 20 Gwei `maxFeePerGas` — retry with `--legacy` |
| `rehearse-float` fails a leg | **keep rolling.** It prints failures in a block with the sentence "would not survive the demo". A run that fails visibly and gets explained is better television than a cut that hides it. |
| you are tempted to add a feature | the freeze is the freeze |
