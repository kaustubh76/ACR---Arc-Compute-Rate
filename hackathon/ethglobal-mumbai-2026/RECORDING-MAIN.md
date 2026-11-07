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
| 1 · the tape pan (2:05) | ~10s | 3:30 | The ladder already showed the twelve rungs; the tape only proved they fired for real. The rows stay on the page for anyone who opens it. |
| 2 · **Runway, in compute** (0:45) | ~15s | 3:15 | The *why a band* argument becomes assertion. The ±33% spread survives in `SUBMISSION.md`. |
| 3 · the who-touches table down to the `agent` row alone (0:30) | ~8s | 3:07 | Lose the owner-row candour. It is still on the page, just not narrated. |
| 4 · the compile half of the Studio beat (2:15) | ~6s | 3:01 | Keep the drift. Say "it compiled a policy our validator accepted" and move straight on. |
| 5 · the fourth ladder preset, "one it never enrolled" | ~8s | 2:53 | Three refusal shapes instead of four. Rung 2 is the least surprising of them. |

**Do not drop, in order of how much they carry:**

1. **The deny clip** (3:00). It is a hard rule below, not a preference.
2. **The three ladder presets** (1:00). This is the only place the product is
   *driven* rather than described, and it is the cheapest thirty seconds here —
   no transaction, no risk, three different refusals.
3. **The Studio drift** (2:15). This is the Arc Studio Continuity track and that
   sentence is the only moment the tool is shown doing something we could not
   have done ourselves.
4. **The single-key disclosure** (2:53). Publishing our own audit finding on the
   product page is the most credible thirty seconds in the cut, and no other
   submission will have it.
5. **The USYC three-things** (1:40). The newest work, asked for specifically, and
   the one place a refusal is *explained* rather than merely observed.

---

## Before you start

### The browser, first — Act 1 lives in it

One window, one tab, `https://arc-compute-rate.vercel.app/float`. Everything in
Act 1 is on that page.

1. **Load it and let it settle before you record.** The masthead says "waking
   the press · ~35s" on a cold start and you do not want that on camera. Reload
   once; the second load is instant.
2. **Confirm the chip beside "One payment" reads `live on chain`** — teal, with a
   breathing dot. If it reads *"the chain is busy; some figures are missing"*,
   wait and reload: the page is telling you Arc is rate-limiting this host, and
   some panels will be blank rather than wrong. Do not narrate over that state.
3. **Scroll the whole page once, to the bottom.** This warms every panel's read,
   including the reserve panel and the approvals queue you will visit in Act 2.
4. **Check the one honest gap.** The payment panel sometimes reads *"the print it
   named could not be found, so the fair total is unchecked"*. That is the page
   refusing to verify a receipt whose print it could not fetch. It is correct
   behaviour and a bad opening shot — reload until a receipt resolves, or pick
   the 0:12 beat on a paid row that shows `asked … against a fair total of …`.
5. Default chain is correct; measured at 09:20 with no cookie set, the page came
   up `live on chain` with the full 108 KB DOM. You do **not** need to touch the
   mainnet/testnet switch.

Verified at 09:20: 108 KB DOM, every panel present — hero, one-payment scene,
who-touches table, Runway, the ladder, where-the-float-is, the second sleeve,
the tape, the two doors. `/float/approve` and `/float/join` both 200, and
`/api/float/queue` answers `checkpoints: []`.

### The numbers behind it — run this, read your own output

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

The buffer and under-management figures should match what the page's **Where the
float is** panel shows. If the chain and the page disagree, the page is stale —
reload it rather than explaining the difference on camera.

**Act 2 — anvil, for the approve-and-deny pair only.** Per `RECORDING-WORLD.md`,
but with one new hazard:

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

## Act 1 · Arc — the money (0:00 – 2:40, the live page)

**This act is the UI.** One browser window on
`https://arc-compute-rate.vercel.app/float`, scrolled top to bottom in the
page's own order. No terminal in Act 1 at all. The page reads the chain itself,
so every figure on it is live and every receipt is a link.

Measured in a real browser at 09:20: 108 KB of DOM, the chip reads **live on
chain**, and every panel below is present. **Load it and let it finish before you
hit record** — the server-side read wakes on first call and the masthead will say
"waking the press · ~35s" if you film the cold start.

| t | you do | you say |
|---|---|---|
| 0:00 | the hero — **"The agent holds no money"** | "That headline is the whole product. This agent's wallet holds zero dollars — not a small allowance, **zero**, before and after every payment it causes. Give an agent a wallet and its worst case is the balance. Give it a limit and its worst case is the limit. Neither one asks whether the price is fair." |
| 0:12 | **One payment, and who touches the money** — click **Run this payment** and let the scene move | "Agent: zero. Treasury: two dollars sixty-eight. Earning, in a real Morpho vault: six twenty-six. The treasury checks the asking price against the benchmark, pulls the *exact shortfall* out of the vault, and pays the seller — in one transaction. And read the line underneath: **the pull came before the pay.** Arc has no transaction tracing, so the order of the logs *is* the proof, and any ordinary node can check it." |
| 0:30 | the **who touches the money** table — stop on the `agent` row, then the last row, `owner` | "Eleven parties, each with what it may do and what *enforces* that. The agent asks, and nothing else: it signs no transfer, it is nobody's payee, and the test that holds that is named in the row. And we did not hide the bottom of the table — the owner wires the roles, sets the policy and can withdraw the float outright. If a judge wants the weakest link here, it is already on our own page." |
| 0:45 | **Runway, in compute** | "A treasury counted in dollars does not know what it can afford to *do*. Twelve and a half million tokens of llama-3.3, at that model's own on-chain price, give or take thirty-three percent. That spread is exactly why a fair price has to be a band." |
| 1:00 | **The ladder** — read the chip `costs nothing, signs nothing`, then the three presets in order | **(see below — this is the centrepiece)** |
| 1:40 | **Where the float is**, then **The second sleeve, and why it is not live** | **(see the USYC script below — get this one exactly right)** |
| 2:05 | **Every payment, and every refusal** — pan the tape, stop on a rung-**12** row | "Forty rows, read straight off the chain, every one with a transaction hash. Rung ten, 'quote exceeds ACR fair band', two hundred percent over. And rung twelve, 'daily cap exceeded' — that one is not a demo. That is the tape running into its own ceiling while it ran." |
| 2:15 | `float/app/studio.html` — run 1, then the **run 2** drift panel | "Every Arc Studio run that built this, traced — real run ids, and not one of them changed a file. Give it the treasurer's sentence in English and it compiles a policy our own validator **accepts**, matching the live chain on seven of eight fields. Then this one. We asked two narrow questions — which agent is frozen, and what is the band. It answered both, and then volunteered two things nobody asked for. First, that **a file is not a chain**. Second, that the committed artifact it was reading says a twenty-five dollar daily cap where the live vault says sixty. Neither number is wrong — the chain moved after it compiled. **But nothing in this repository said so until the agent did.**" |

### The ladder, at 1:00 — the centrepiece

This is the best thing on the page and it is **safe**: it asks the vault the same
question a real payment asks, reads the answer, and signs nothing. You can make
it refuse on camera as many times as you like, with no transaction and no risk.

Say **"it reads the chain and signs nothing"** out loud. A judge watching a
slider change a verdict will otherwise assume it is a mock.

The buttons under the sliders, in this order:

1. **"quote it fairly"** — all twelve rungs go ✓ and the payment scene above
   pays. *"Twelve checks in a fixed order, and the first one to fail answers. The
   vault would pay this one."*
2. **"overcharge by three times"** — stops at rung **10**. *"Rung ten: inside the
   fair band. Three times the print, so it refuses — and the sentence on screen
   is the vault's own, not this page's."*
3. **"push it past its own authority"** — stops at rung **11**. *"Rung eleven is
   the one that is not a refusal. Past its own authority, this payment is
   **parked** for a human rather than thrown away. That is Act 2."*

Then one more by hand: set **whose money** to **"one it never enrolled"** — it
stops at rung **2**. *"And a stranger's agent never reaches the price question at
all."*

The figures beside the rail are live: `ACR fair 1.0500`, `band tops out at
1.0605`, `its own authority 5.0000`, `left today 37.840`. If the last one is
small, the tape has been spending — see the cap warning above.

### The Studio beat, at 2:15 — name the right file

**Say "the committed artifact", or name `float/studio/policy.generated.json`.**
Do **not** say "our policy file". A judge who hears that will open
`float/policy.config.json` — the hand-written one — find `"dailyCapUsdc": "60"`
agreeing with the chain, and conclude we invented the drift.

The drift is real and it is in the *generated* artifact, which is tracked:

```bash
python3 -c "import json;print(json.load(open('float/studio/policy.generated.json'))['agents']['scout'])"
# {'dailyCapUsdc': '25', 'perRequestUsdc': '5', 'frozen': False}   ← Studio's record of 2026-11-06
cast call $V 'agentOf(bytes32)' $(cast keccak scout) --rpc-url $R  # ← 60000000 on chain
```

And keep the page's own honesty, because it is the stronger claim: **neither
number is wrong.** The artifact records what Studio compiled on 6 November and
the chain has moved since. The point is not that we had a bug — it is that
nothing in the repository noticed, and the agent volunteered it unasked, along
with the caveat that a file is not a chain.

### The USYC beat, at 1:40 — the wording matters

**The live page counts three things, not two.** It says *"Three things must be
true before it earns; one is Circle's."* Say **three**. (The static
`float/app/index.html` says "two gates" — that page is the offline fallback, not
the one you are showing.)

The three, as the page lists them, and who owns each:

| on screen | whose |
|---|---|
| the vault's reserve slot holds `0x0000…0000` — "no venue, which is the honest answer" | **ours** |
| "the fund refuses this treasury · `NotPermissioned`" — and an unrelated address is refused the same way, so this is reading *permission*, not a broken call | **Circle's** |
| "policy sends it **0%** of every sweep, so nothing would reach it even if the door opened" | **ours** |

Say it close to this:

> "Idle float sits in two tiers. The working tier is a real Morpho Vault V2, and
> that's the one the just-in-time pull hits. The reserve tier was built for
> Circle's own tokenised treasury fund, USYC — and the page reads that fund
> rather than asserting it: six decimals, a million three hundred and
> seventy-eight thousand dollars in it, a teller whose bytecode still matches
> what we recorded.
>
> Three things have to be true before it earns, and only one of them is
> Circle's. The fund refuses us — `NotPermissioned` — and a stranger's address is
> refused the same way, so that is a permission answer and not a broken call. The
> other two are ours: the vault's reserve slot is deliberately the zero address,
> and the policy routes a hundred percent of every sweep to the working tier, so
> nothing would reach the reserve even if Circle opened the door tomorrow.
>
> And the sleeve itself is real and running — right here, two thousand six
> hundred bytes of it, holding fifty cents net of the fund's fee against a
> stand-in whose share price is **Circle's own NAV**, read from their oracle. What
> is simulated is the permission. Nothing else."

**Do not say** we hold USYC, or that the reserve is live. The page says
`this treasury holds 0.00000` and `not wired to this treasury` on screen while
you talk, so a claim otherwise is contradicted by your own slide.

**Two lean-ins, if a judge pushes.** Neither belongs in the narration.

*We can name the role, not just the refusal.* We asked Circle's own entitlements
registry: `getUserRoles(sleeve)` is **`0x0`** and
`getRolesWithCapability(teller, deposit)` is **`0x201`** — roles **0 or 9**, and
the capability is not public. So the support ticket can ask for a numbered role
instead of asking for "access". Acceptance check T15 prints this every run.

*And the obvious eligibility check is a lie* — say it as a shape rather than a
number: `maxDeposit` returns a **non-zero** figure for the very address
that cannot deposit. The obvious eligibility check is a lie, and we only know
because we drove the deposit itself. Do not quote the integer — it read 5,723,443
once, 3,161,154 an hour later and 3,125,338 after that, because it is per-address
and tracks the fund's daily subscription limit. Offer to run it instead:

```bash
cast call 0x9fdF14c5B14173D74C08Af27AebFf39240dC105A 'maxDeposit(address)(uint256)' \
  0x64E21e01e7D9Abfd4C32cfaC4F590B24ECf38d16 --rpc-url $R
```

## Act 2 · World — the human (2:40 – 3:27, the live page, then anvil)

Act 2 is also the UI for as long as the UI can carry it. **Stay in the browser
and follow "The two doors" at the bottom of `/float` to `/float/approve`.** Only
the approve-and-deny pair drops to a local chain, and the script says why on
camera rather than cutting silently.

| t | you do | you say |
|---|---|---|
| 2:40 | click through to **`/float/approve` — The World gate** | "A payment an agent cannot make on its own is not refused. It is parked, on chain, until a verified person says yes — and that yes is good for one payment only. The top panel is a live request our server made to World's own issuer when this page loaded: answered in **fifty milliseconds**. It advertises orb; we require orb; and the claims parameter is supported, so we can *demand* that assurance level rather than hope for it. And look what the panel says about itself: this is not evidence that any person has approved anything. That is a different claim and it has its own panel." |
| 2:53 | **The gate, on chain** — four values, then scroll to **"what moves on a single key, with no person in the path"** | "These four come off the vault, not our server, so this panel answers even when we are down. The binding is set; there is a named approver. And then the part most submissions would not publish. The human gate covers payments and policy. It does **not** cover the yield moves — `rebalance` runs on the keeper key alone, and `openCheckpoint` does not even take a sleeve kind, so a yield move cannot be parked for a human *even in principle*. That is our own audit's finding M5, accepted rather than repaired, printed on the product page." |
| 3:05 | anvil: `make rehearse-float`, steps 5 and **6** | "Approving for real needs a live World ID session and the approver's key, so the pair runs on a local chain where I hold both. Step five: one single-use signature, bound to this exact request hash and inside its window — the money moves, and the checkpoint is consumed so the same approval cannot be used twice. Step six, same request, the human says **no**: `CheckpointResolved(denied)` on chain — **and the seller's balance does not move.** The refusal is evidence, not silence." |

**If the live queue is empty, say so and move on.** It almost certainly will be:
`/api/float/queue` answered `checkpoints: []` at 09:25. That is the honest state
and the page distinguishes it from a failure on purpose — *"an empty queue and an
unreachable press look the same on a screen and mean opposite things."* Point at
that sentence instead of apologising for the empty list; it is a better beat than
a queue with something in it.

**To put a real one in the queue** — optional, and only if you have time before
recording, not during: `npm run agents -- --once --park 0.5` parks a live
checkpoint on testnet and it will appear on this page.

**The nonce detail, if a judge leans in:** the refused request burned its nonce,
so a later price move can never make it payable. The *parked* one keeps its
nonce — that is the one a human can clear. `D_PER_REQUEST` is the single
refusal code exempted from the nonce burn, and there is a test named for it.

**The sentence to get right**, because it is the whole argument and the easiest
thing to overstate:

> An approval **widens** the band. It never removes it. A person can authorise
> paying more than usual. Nobody — including the approver — can authorise paying
> an unpriced amount to an unapproved seller.

**Do not claim** the approver is the only trusted party. Our own audit found the
executor can resolve an open checkpoint, including writing EXPIRED over a
signature a human already gave. It is disclosed in the submission; if a judge
asks, say so plainly and say it is unrepaired.

## Close (3:27 – 3:40)

| t | you do | you say |
|---|---|---|
| 3:27 | `npm run verify` scrolling, then the continuity table | "Fifteen checks against a live chain, re-derivable from one command — and each prints what it *observed*, not a tick. Fourteen pass. One says it cannot ask from here, and names what it would need: registering a guest agent takes the registrar's key, and that key is deliberately not on this laptop. ETHOnline we built the price of compute. This weekend, the price runs the money." |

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
2. **The ladder, driven**: the three presets in sequence, so one clip shows a
   pass, a band refusal and a parked escalation with the chip `costs nothing,
   signs nothing` in frame the whole time.
3. **The just-in-time pull** — "the pull came before the pay" on the payment
   panel, and `walk.html` if a judge wants both log indices on screen.
4. **The second-sleeve panel**, three things with ownership attributed, with
   `NotPermissioned` and the `0x0000…0000` reserve slot both visible.
5. **The single-key disclosure** on `/float/approve`: our own audit finding,
   published, with `openCheckpoint` taking no sleeve kind.
6. **The Studio drift**, from `studio.html`: the trace, the $25 in the artifact,
   the $60 on chain. Thirty seconds, stands entirely alone, and it is the clip
   to lead with if a judge asks what Arc Studio actually did.
7. The expiry and the wrong-human refusal, from `make rehearse-float` steps 7
   and 8 — not in this cut, but the strongest answers to "what if the approver
   is compromised".

## If something goes wrong on camera

| it breaks | you do |
|---|---|
| a panel goes blank, or the chip flips to **"the chain is busy"** | that is the page refusing to show a part-read as live. Say that out loud — "it is telling me the chain is rate-limiting us, so it will not pretend" — and keep scrolling. It retries by itself. |
| the ladder's rungs all go blank | no print was issued for the selected model. Pick another model in **Runway** — the rail is priced against whichever one is chosen there. |
| **left today** on the ladder is near zero | the tape has eaten the cap. Say so: it is rung 12 doing its job, and the tape below shows it firing. Do not re-record. |
| the approvals queue is empty | expected, and the page says empty rather than broken on purpose. Point at that sentence. |
| the payment panel says the print could not be found | honest, but a weak shot. Reload, or narrate a different paid row. |
| RPC flaky mid-demo | the dashboard retries every 12s by itself; keep talking, it comes back |
| a print has gone stale on screen | that is the product working — say so, then `npm run keeper -- --once` |
| the treasury is empty | `make float-sweep` returns the seller's takings; no faucet needed |
| a transaction appears to hang | Arc silently drops anything under 20 Gwei `maxFeePerGas` — retry with `--legacy` |
| `rehearse-float` fails a leg | **keep rolling.** It prints failures in a block with the sentence "would not survive the demo". A run that fails visibly and gets explained is better television than a cut that hides it. |
| you are tempted to add a feature | the freeze is the freeze |
