# Olympix pre-audit review — ACR

## 1. Summary

- **Project:** ACR (Arc Compute Rate), repository `kaustubh76/ACR---Arc-Compute-Rate`, Foundry project in `contracts/`.
- **Date:** 2026-12-01
- **Review level:** max (Critical, High, Medium and Low), with Slither static analysis and Foundry unit tests. Two independent reviewers ran before the fixes and again after them. This is a best-effort pre-audit review, not a substitute for the Olympix audit.
- **Solidity compiler version:** 0.8.24 (`solc_version` in `contracts/foundry.toml`, optimizer 200 runs, `via_ir = true`). Every in-scope file now carries `pragma solidity 0.8.24;`.
- **Scope:** every production Solidity contract under `contracts/src/`. Excluded as instructed: `contracts/test/`, `contracts/script/`, `contracts/lib/`. Also excluded as testnet stand-ins and fixtures (read as context only, unchanged): `contracts/src/sim/SimUsyc.sol` (`1741c30d9d6e32db0cea6ebe082d7efdc3840722d66b3545fb6e166e01d24f13`) and `contracts/src/float/FloatTestSeller.sol` (`f2c908273336f2a1421adce99e53f77ed470d14f66ed3a6cf35e3813533b53dd`).
- **Deployment note:** the original contracts are already deployed (Arc mainnet and testnet). The fixes below change bytecode, so they take effect only on a redeploy. Nothing was deployed in this review.

### Reviewed files

| File | SHA-256 before the review | SHA-256 after the fixes |
|---|---|---|
| `contracts/src/ACRFutures.sol` | `94c7ab200575ce6fc22c397107bb2549ef0a14bcd7c9843ab3277a44e47c8b8a` | `350bbe16b75bee3a5692134c460dea94c7dbd2a4e580c68dc534f4b9185ac469` |
| `contracts/src/ACROracle.sol` | `d88329557465089a07806292b7c0f14e64546c4c014e75ce3000b2a92c0f1095` | `2ff26a380dcfd44a2d8097e9a3bd0794bdc195722f1d445a0f899cbf7a93fc03` |
| `contracts/src/ACROracleV2.sol` | `c84509c1e585965b7b1262d9bbabcbb81162ac0a9d5a998700b4f22352c09e1b` | `8ce857953bdffd32bd8c6f96e53f762bdb9a645e5b25d5a830d45258a9d08097` |
| `contracts/src/AttestationRegistry.sol` | `983b0fd151ca38aeffb20b8754a7a1988ebcd1a2561c444abe697cfa96f18dd6` | `e0dbf70f63f5e6ae27df71ff53dae05992f7a0a5a53b3dfeb4d649216c4c1a8b` |
| `contracts/src/FeedAccessAttestor.sol` | `8953bd656cc960021ac8e835033f7eb7dd0d1e70003f25115bf053a56b7d373a` | `2f8a40a73e660fb0214ea19c6558337282ff154cf82466040a4459961f9fbfdd` |
| `contracts/src/HumanIdMirror.sol` | `98ec91b33f96a16c11576cd4afbccdeee85e5ca03bc0a2bdf17885b8b1e056a2` | `78578b7febd6724cddbd3d6b7a1d4089657df27e0a6816ec3c771cb1bdb0f4c1` |
| `contracts/src/PolicyWallet.sol` | `49864e42db94b76ea85e40b8a42016c6e87bc47299e2f0f8ffd5db20c57f6457` | `85b6d55268308a8a7cc2a3e76b0bea4b4ab96496d9cc0091ae0e6525f7b36ce2` |
| `contracts/src/ReceiptMirror.sol` | `c3692c1168cf5db98f8ae74fe0e7806d16b03e4a6cb1b28ab2e89235c06333c3` | `ae3e539f049f1138650261ec925ca1d9911651753be418321f2bbcd3f9509abf` |
| `contracts/src/float/FloatPrintStore.sol` | `25569ef7b1dd577fa718e48640e1f3fdb5ed015b4e5c9f30e7698cc4934c5161` | `25569ef7b1dd577fa718e48640e1f3fdb5ed015b4e5c9f30e7698cc4934c5161` (unchanged) |
| `contracts/src/float/FloatVault.sol` | `b63e654232dc28bbea9dfe0a5c5f01482feb3a0ac7b32ac4de75efa6c3722e49` | `11e7aa724e23d845d36a1738a917a00fa482d8cb36d015cf835fe97322097374` |
| `contracts/src/float/IFloat.sol` | `99dce08a763f01ca7938e07868134c704c879bb8e8fbb42ad435a2d2a5c4adab` | `99dce08a763f01ca7938e07868134c704c879bb8e8fbb42ad435a2d2a5c4adab` (unchanged) |
| `contracts/src/float/Sleeves.sol` | `f0e658a2dad38370496cf8a0122c95e11cf8f8a871dd4b1ff3f3561d90e53346` | `f0e658a2dad38370496cf8a0122c95e11cf8f8a871dd4b1ff3f3561d90e53346` (unchanged) |
| `contracts/src/float/UsycSleeve.sol` | `4b9b65033bc42cbb96ce8c90394c7acc65d4dc519a59f27e1f3dd60b9c128bfc` | `4b9b65033bc42cbb96ce8c90394c7acc65d4dc519a59f27e1f3dd60b9c128bfc` (unchanged) |

### Behavior changes made by the fixes

- **F-01** `ACRFutures.withdrawCollateral`: before settlement, a withdrawal must now leave at least initial margin **plus** realized losses (rounded up to USDC-6). Previously a trader who closed a losing position could withdraw everything. Same revert string (`"below margin"`). Post-settlement and `trade` are unchanged.
- **F-03** `DOMAIN_SEPARATOR()` in eight contracts is now a getter that returns the cached value on the deployment chain and recomputes it if `block.chainid` changes. ABI and on-chain digests are identical on the deployment chain.
- **F-05** `AttestationRegistry.attest` now advances the caller's signature nonce, so any outstanding signed attestation for that seller stops working after a direct self-attestation.
- **F-10** `FloatVault.setKeeper` now emits a new event `KeeperSet(address indexed keeper)`. This is the only ABI addition.
- **F-19** Order of operations only: `ACRFutures.postCollateral` credits collateral before the token pull (a failed pull still reverts everything); `FloatVault._spend` takes its receipt number before funding the payment. Receipt ids stay sequential.
- **F-13, F-27, F-11** No runtime behavior change: pragma pinned to 0.8.24 in three files, `FloatVault.guestDailyCap` is now `immutable` (same public getter), one NatSpec comment corrected.

## 2. Findings

Severity is the reviewer's rating after de-duplication. Where the two reviewers disagreed, the description says so. Line numbers refer to the files after the fixes.

| ID | Severity | Source | Title | File and line | Status | Fix or reason |
|---|---|---|---|---|---|---|
| F-01 | High | review | Losing trader can withdraw collateral that backs realized losses; the loss is then socialized onto winners and the maker (one reviewer rated Critical) | `contracts/src/ACRFutures.sol:233`, `:421` | Fixed | Withdrawals now keep initial margin plus realized losses until settlement. |
| F-02 | High | review | `trade` fills at the last stored oracle mark, so a taker holding a newer signed print can buy at the old mark, publish, and sell at the new one against the maker | `contracts/src/ACRFutures.sol:258` | Open | Needs a design decision (quote-signed fills or batch execution); changes the trading model. |
| F-03 | Medium | review | EIP-712 domain separator cached at deploy keeps the old chain ID after a fork or chain-ID change (reviewer rated High) | `ACROracle.sol:91`, `ACROracleV2.sol:127`, `AttestationRegistry.sol:51`, `FeedAccessAttestor.sol:87`, `HumanIdMirror.sol:154`, `PolicyWallet.sol:158`, `ReceiptMirror.sol:136`, `float/FloatVault.sol:315` | Fixed | `DOMAIN_SEPARATOR()` recomputes when `block.chainid` differs from the cached one. |
| F-04 | Medium | review | A validly signed but old print can be posted much later and is stamped `postedAt = block.timestamp`, so it reads fresh and can become a settlement print | `contracts/src/ACROracle.sol:188`, `contracts/src/ACROracleV2.sol:259` | Open | Fix needs a signed issuance time in the print digest, which changes the signing format of the off-chain press. |
| F-05 | Medium | review | Direct `attest` does not advance the nonce, so a previously signed attestation can overwrite newer self-attested data | `contracts/src/AttestationRegistry.sol:72` | Fixed | `attest` now increments `nonces[msg.sender]`. |
| F-06 | Medium | review | A relayer can submit a newer receipt first and permanently block older valid receipts for the same payer via the per-payer monotone floor (one reviewer rated High) | `contracts/src/ReceiptMirror.sol:295` | Open | The floor is a deliberate anti-backdating guard; relaxing it changes the benchmark's trust model. |
| F-07 | Medium | review | Dust collateral (or dust trades) from 127 addresses fills all 128 participant slots of a series and blocks new traders (one reviewer rated High) | `contracts/src/ACRFutures.sol:217`, `:474` | Open | Removing the join from `postCollateral` would not stop a dust trade from joining; a real fix changes admission rules. |
| F-08 | Medium | review | If the working sleeve's withdrawal reverts, `_fund` reverts even though the reserve could pay (one reviewer rated High) | `contracts/src/float/FloatVault.sol:863` | Open | Revert is pinned by an existing test as intended ("venue will not pay out" reverts with the venue's reason). |
| F-09 | Medium | review | `setSleeves` on a funded sleeve removes its assets from `totalValueUsdc()` and automatic funding until it is re-wired | `contracts/src/float/FloatVault.sol:371` | Open | Documented in an existing test as a known property; a guard could lock rewiring if a sleeve is broken. |
| F-10 | Low | review | `setKeeper` changes the rebalancing authority without emitting an event | `contracts/src/float/FloatVault.sol:401` | Fixed | Added and emitted `KeeperSet`. |
| F-11 | Low | review | NatSpec calls `amountUsdc` Arc's "native" 6-decimal USDC; native is 18 decimals, the 6-decimal view is ERC-20 | `contracts/src/ReceiptMirror.sol:35` | Fixed | Comment corrected; no code change. |
| F-12 | Low | review | `ecrecover` is used without a low-s or `v` check, so a high-s twin of a valid signature is also accepted | `ACROracle.sol:179`, `ACROracleV2.sol:246`, `AttestationRegistry.sol:102`, `FeedAccessAttestor.sol:161`, `HumanIdMirror.sol:280`, `PolicyWallet.sol:349`, `ReceiptMirror.sol:297`, `:345`, `float/FloatVault.sol:959` | Accepted risk | Every replay guard is keyed by nonce, id or ref, not by signature bytes, so the twin works only once (tested). Rejecting high-s could break the current signer. |
| F-13 | Informational | review | Floating pragma `^0.8.24` in three files while the project compiles with 0.8.24 | `ACRFutures.sol:2`, `ACROracle.sol:2`, `AttestationRegistry.sol:2` | Fixed | Pinned to `0.8.24`. |
| F-14 | High | Slither | `arbitrary-send-erc20`: `transferFrom(treasury, ...)` in both sleeves | `contracts/src/float/Sleeves.sol:62`, `contracts/src/float/UsycSleeve.sol:98` | False positive | `treasury` is immutable and only the treasury can call `depositIdle`, so the "from" is always the caller. |
| F-15 | Medium | Slither | `unused-return`: ignored returns from `venue.deposit/withdraw`, `teller.deposit/redeem`, `prices.latest` (partial tuple) | `Sleeves.sol:64`, `:87`, `UsycSleeve.sol:100`, `:135`, `float/FloatVault.sol:735` | Accepted risk | The vault measures balance deltas instead of trusting return values; the unused tuple fields are not needed. |
| F-16 | Medium | Slither | `divide-before-multiply` in period rollover and margin and band math | `float/FloatVault.sol:596`, `:751`, `PolicyWallet.sol:259`, `ACRFutures.sol:437` | Accepted risk | Period math floors on purpose (whole periods only). Margin and band rounding is at most one USDC-6 unit. |
| F-17 | Medium | Slither | `incorrect-equality` on zero sentinels (`openedAt == 0`, `shares == 0`, `printId == 0`, `periodLength == 0`) and window match | `ReceiptMirror.sol:278`, `Sleeves.sol:93`, `UsycSleeve.sol:146`, `FloatPrintStore.sol:220`, `HumanIdMirror.sol:277`, `FloatVault.sol:590` | False positive | Comparisons against unset or zero values, not balance-manipulable equality. |
| F-18 | Low | Slither | `missing-zero-check` on keeper, registrar and studio addresses | `contracts/src/float/FloatVault.sol:343`, `:396`, `:401` | Accepted risk | Zero deliberately means "role unset". |
| F-19 | Low | Slither | `reentrancy-benign`: state written after external calls in `postCollateral` and `_spend` | `contracts/src/ACRFutures.sol:217`, `contracts/src/float/FloatVault.sol` (`_spend`) | Fixed | State is now written before the external calls (both functions were already guarded). Slither no longer reports it. |
| F-20 | Low | Slither | `reentrancy-events`: events emitted after token or venue calls (7 sites) | `PolicyWallet.sol`, `FloatVault.sol:withdraw`, `Sleeves.sol`, `UsycSleeve.sol` | Accepted risk | Owner-only or `nonReentrant` paths into trusted USDC and venues; only log ordering is affected. |
| F-21 | Low | Slither | `timestamp`: 33 comparisons against `block.timestamp` | All in-scope contracts | Accepted risk | Tolerances are minutes to days; the chain has deterministic finality. |
| F-22 | Informational | Slither | `naming-convention` on `DOMAIN_SEPARATOR()`, `MARGIN_BPS`, `MAX_MOVE_BPS`, `SALT_COMMITMENT` | Eight contracts | False positive | These names are part of the public ABI used by off-chain signers and the subgraph. The new private cache variables were named in mixedCase. |
| F-23 | Informational | Slither | `unused-state`: `ACRFutures.USDC`, `ACROracle.WAD`, `PolicyWallet.USDC`, `FloatVault.EXPIRED` | `ACRFutures.sol:58`, `ACROracle.sol:29`, `PolicyWallet.sol:72`, `float/FloatVault.sol:90` | Accepted risk | Internal constants with no effect; left to keep the diff behavior-neutral. |
| F-24 | Informational | Slither | `missing-inheritance`: oracles and price store do not declare the interfaces they implement | `ACROracle.sol`, `ACROracleV2.sol`, `float/FloatPrintStore.sol` | Accepted risk | Matching is by selector today; declaring inheritance would add cross-file coupling for no behavior change. |
| F-25 | Informational | Slither | `unindexed-event-address` on `Wired` and `SleevesSet` | `contracts/src/float/FloatVault.sol:266`, `:271` | Accepted risk | Changing indexing changes topic layout that indexers depend on. |
| F-26 | Informational | Slither | `low-level-calls`: constructor `staticcall` | `contracts/src/ACRFutures.sol:158` | False positive | Deliberate deploy-time check that the oracle exposes the settlement views. |
| F-27 | Informational | Slither | `immutable-states`: `guestDailyCap` is only set in the constructor | `contracts/src/float/FloatVault.sol:209` | Fixed | Declared `immutable`; getter unchanged. |

Re-review after the fixes: both reviewers returned no new findings and no regressions. Slither went from 84 to 81 results: the two `reentrancy-benign` results and the `immutable-states` result are gone, and nothing new appeared.

## 3. Tests

- **Exact command run:** `cd /home/user/app/contracts && forge test`
- **Result:** 23 suites, **387 passed, 0 failed, 0 skipped**. That is the 335 tests that already existed (all still passing after the fixes) plus 52 new tests. Fuzz and invariant runs use the settings in `foundry.toml` (256 fuzz runs, 64 invariant runs).
- **New test files** (all in `contracts/test/`):

| File | Tests | Finding IDs covered |
|---|---|---|
| `OlympixReviewFutures.t.sol` | 14 | F-01 (8, including one fuzz test), F-19 (4), F-02 (1, characterization), F-07 (1, characterization) |
| `OlympixReviewSignatures.t.sol` | 23 | F-03 (16, all eight contracts plus end-to-end old-chain and new-chain signature checks), F-05 (4), F-12 (4, characterization) |
| `OlympixReviewFloat.t.sol` | 12 | F-03 (1, FloatVault approval path), F-10 (2), F-27 (3), F-19 (3, receipt ids), F-08 (1, characterization), F-09 (2, characterization) |
| `OlympixReviewOracleMirror.t.sol` | 3 | F-04 (2, characterization), F-06 (1, characterization) |

- **Characterization tests** for open or accepted findings (F-02, F-04, F-06, F-07, F-08, F-09, F-12) pass by asserting today's behavior. If you later fix one of those, its test is expected to fail and should be rewritten to assert the new behavior.
- **No tests** for F-11 (comment only) and F-13 (compile-time pragma); the full suite compiling under 0.8.24 covers F-13. Slither findings F-14 to F-18 and F-20 to F-26 are covered by review, not by tests.

## 4. Open items

Open findings (need your decision):

- **F-02 (High) fills at the stored oracle mark.** Risk: anyone who holds a newer signed print can buy at the old mark, post the new print, and sell, taking risk-free profit from the designated maker (tested: +200 USDC in the test setup). Decision: keep this as a known property of an oracle-mark maker model, or move to maker-signed quotes or batch fills against a later fixing. Both change the product design.
- **F-04 (Medium) delayed signed prints read as fresh.** Risk: a keeper or anyone who holds an old signed print can post it later and it counts as fresh for freshness checks and settlement. Decision: add a signed issuance time and expiry to the print digest. That changes what the off-chain press signs and the subgraph reads.
- **F-06 (Medium) receipt ordering floor.** Risk: a relayer holding two valid receipts can publish the newer first, so the older one can never be recorded, leaving a gap in the settlement tape. Decision: keep the strict floor (anti-backdating), or accept out-of-order receipts with a label, which weakens that guarantee.
- **F-07 (Medium) participant-slot griefing.** Risk: 127 cheap addresses can fill a series so no new trader can join for that series. Decision: accept the cap as a testnet-reference limit, or change admission rules (for example, a minimum collateral or position size, or slot reclaim). The simple "do not join on deposit" change is not enough because a dust trade also joins.
- **F-08 (Medium) working-sleeve revert blocks the reserve.** Risk: a stuck yield venue can block payments the reserve could cover. Decision: keep revert-with-reason (current, tested) or fall back to the reserve when the working sleeve fails.
- **F-09 (Medium) `setSleeves` on a funded sleeve.** Risk: the owner can hide funded assets from the treasury by swapping the sleeve address. Decision: keep the owner's freedom to rewire (current) or require the old sleeve to be empty first, which could block rewiring when a venue is broken.
- **F-12 (Low, accepted) signature malleability.** Risk: a high-s twin of a valid signature is accepted, but only once because nonces, ids and refs are consumed. Decision: confirm the signers (including Circle custody signing) always emit low-s signatures; if so, add a low-s and `v` check in a follow-up.

Non-fixed Slither findings (no action unless you disagree):

- **F-14 (High, false positive):** the sleeves pull only from their immutable treasury, and only the treasury can call them.
- **F-15, F-16 (Medium, accepted):** ignored return values are replaced by measured balance changes; rounding error is at most one USDC-6 unit.
- **F-17 (Medium, false positive):** zero-sentinel comparisons.
- **F-18 (Low, accepted):** zero address means "role not set" in the float vault.
- **F-20, F-21 (Low, accepted):** log ordering on guarded paths; time tolerances far larger than any block-time influence.
- **F-22, F-26 (Informational, false positives):** ABI-fixed names and a deliberate constructor check.
- **F-23, F-24, F-25 (Informational, accepted):** unused internal constants, undeclared interface inheritance, unindexed addresses in two events; changing them adds churn or breaks indexers.

Also for you to know: the fixed contracts are new bytecode. Redeploying them means re-wiring owners, signers and (for `FloatVault`) the `wire` call, and pointing `ACRFutures` at the right oracle. Existing deployed contracts do not have the F-01, F-03, F-05, F-10 and F-19 fixes.

## 5. Audit Provenance

Round 1, before the fixes:

| Subagent | Dispatched | Files audited | Corpus rules cited |
|---|---|---|---|
| solidity-auditor | yes | 13 | no-corpus-rule, mempool-oracle-update-ordering-against-borrow-liquidation, domain-separator-must-invalidate-when-chainid-changes, missing-timestamp-based-validation-for-time-sensitive-operations, emit-events-access-control, inaccurate-or-outdated-documentation-comments |

| Subagent | Dispatched | Files audited | Corpus rules cited |
|---|---|---|---|
| functional-auditor | yes | 13 | — |

Round 2, after the fixes:

| Subagent | Dispatched | Files audited | Corpus rules cited |
|---|---|---|---|
| solidity-auditor | yes | 13 | none |

| Subagent | Dispatched | Files audited | Corpus rules cited |
|---|---|---|---|
| functional-auditor | yes | 13 | — |
