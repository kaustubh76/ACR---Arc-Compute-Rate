import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { Hex } from "viem";
import {
  blobIdOf,
  checkDecision,
  checkPrint,
  decisionPreimageHash,
  decisionSubject,
  forge,
  indexBytes32,
  printSubject,
  proven,
  sha256Hex,
  type Entry,
  type OnchainPrint,
  type SpentLog,
} from "./proofCheck";
import { PROOF } from "./proofLedger";

const here = dirname(fileURLToPath(import.meta.url));

/* A REAL PAYMENT'S BUNDLE, byte for byte as Walrus serves it: the 0.04 USDC
   spend from PolicyWallet 0xa67F on 2026-12-10, blob
   TdbOTcI4tvKMVwnJqQeW8OsSMXhpGQOldqDkLS8S6Mc. Every vector below was
   produced by the Python code (`acr_evidence.chain`, `acr_evidence.walrus`)
   and read back off the live ledger, so these tests pin the browser's
   encodings to the verifier's rather than to themselves. */
const DECISION = new Uint8Array(
  readFileSync(join(here, "proofCheck.fixture.json")),
);
const D = {
  sha: "0x53be01dbd2fb69d5053023154b09db48a76e42fc56c3434c6767eee5a277c387" as Hex,
  blob32:
    "0x4dd6ce4dc238b6f28c5709c9a90796f0eb123178691903a576a0e42d2f12e8c7" as Hex,
  blobId: "TdbOTcI4tvKMVwnJqQeW8OsSMXhpGQOldqDkLS8S6Mc",
  dh: "0xa4f1c9de0407b8af80a5afac8e280413094f2149183e24df9fee965b0ee2406e" as Hex,
  subject:
    "0x599959ff4057117064a23d32d00a4f4e411dc6f44657a064d15e0a1c0000958f" as Hex,
  wallet: "0xa67f188746f479a9d93d112beeb7aadb90be834b",
  tx: "0xe5a47fd99f8204454adcd3158df9f3d5c25c2e6634893648e032d3678e3975bb" as Hex,
  block: 76627513,
};
/* `print_subject(proof_oracle, id, 1796965200)` from Python, each one a live
   ledger subject (the fixing of 2026-12-11 05:00 UTC). */
const PRINT_SUBJECTS: Record<string, Hex> = {
  "ACR-GPU":
    "0x1199e26c8f9433d69846740b013da2ff1f815a0a5cc3e22781044ca5c659bc59",
  "ACR-INF":
    "0x348e28225bc340bc901fcdf5a1c8a14b101a019abf039dbd8e7c9e8d4bbcab17",
  "ACR-DATA":
    "0xce9426d861680f57712037e21ff40c93e2672370487f2e545a1c1c68fb7130e4",
};

const decisionEntry = (over: Partial<Entry> = {}): Entry => ({
  subject: D.subject,
  kind: 2,
  contentHash: D.sha,
  blobId: D.blob32,
  recordedAt: 1796920000,
  ...over,
});
const theSpent: SpentLog = {
  tx: D.tx,
  decisionHash: D.dh,
  amount: 40000n,
  to: "0x1547b0d3c334f264d28b087566b512ab5cd85379",
};
const spentAt =
  (logs: SpentLog[] | "unread" | undefined) => (w: string, b: number) =>
    w.toLowerCase() === D.wallet && b === D.block ? logs : [];

test("the browser derives every subject, hash and blob id exactly as the Python verifier does", async () => {
  assert.equal(
    indexBytes32("ACR-GPU"),
    "0x4143522d47505500000000000000000000000000000000000000000000000000",
  );
  for (const [id, want] of Object.entries(PRINT_SUBJECTS)) {
    assert.equal(printSubject(PROOF.oracle, id, 1796965200n), want, id);
  }
  assert.equal(await sha256Hex(DECISION), D.sha);
  assert.equal(blobIdOf(D.blob32), D.blobId);
  const b = JSON.parse(new TextDecoder().decode(DECISION));
  assert.equal(decisionPreimageHash(b.canonical), D.dh);
  assert.equal(decisionSubject(D.wallet, D.dh), D.subject);
});

test("a real payment proves itself through rung five, and only by its block", async () => {
  const { rungs, facts } = await checkDecision(
    decisionEntry(),
    DECISION,
    spentAt([theSpent]),
  );
  assert.deepEqual(
    rungs.map((r) => r.state),
    ["ok", "ok", "ok", "ok", "ok"],
  );
  assert.ok(proven(rungs));
  assert.equal(facts?.amount, 0.04);
  assert.equal(facts?.block, D.block);
  // Not yet read is not proven, and is not a failure either.
  const waiting = await checkDecision(
    decisionEntry(),
    DECISION,
    () => undefined,
  );
  assert.equal(waiting.rungs[4].state, "wait");
  assert.ok(!proven(waiting.rungs));
  // A read that FAILED is neither: never drawn as a forgery.
  const failed = await checkDecision(
    decisionEntry(),
    DECISION,
    spentAt("unread"),
  );
  assert.equal(failed.rungs[4].state, "unread");
  assert.ok(
    !failed.rungs.some((r) => r.state === "bad"),
    "a throttle is not a forgery",
  );
});

test("each forgery is caught at its own rung", async () => {
  // One byte changed in what Walrus returned: the bytes are not Arc's.
  const flipped = await checkDecision(
    decisionEntry(),
    forge(DECISION),
    spentAt([theSpent]),
  );
  assert.deepEqual(
    flipped.rungs.map((r) => r.state),
    ["ok", "ok", "bad", "skip", "skip"],
  );

  // The record edited AND the ledger hash forged to match: the record no
  // longer hashes to what the payment committed to on chain.
  const edited = new TextEncoder().encode(
    new TextDecoder()
      .decode(DECISION)
      .replace('\\"intent\\":\\"pay\\"', '\\"intent\\":\\"PAY\\"'),
  );
  assert.notDeepEqual(edited, DECISION, "the edit must change the bytes");
  const e2 = await checkDecision(
    decisionEntry({ contentHash: await sha256Hex(edited) }),
    edited,
    spentAt([theSpent]),
  );
  assert.equal(e2.rungs[2].state, "ok");
  assert.equal(e2.rungs[3].state, "bad");
  assert.equal(e2.rungs[3].detail, "preimage");

  // Honest bytes filed under another subject.
  const moved = await checkDecision(
    decisionEntry({ subject: PRINT_SUBJECTS["ACR-GPU"] }),
    DECISION,
    spentAt([theSpent]),
  );
  assert.equal(moved.rungs[3].state, "bad");

  // The payment the bytes name is not where they say.
  const elsewhere = await checkDecision(
    decisionEntry(),
    DECISION,
    spentAt([{ ...theSpent, tx: `0x${"1".repeat(64)}` as Hex }]),
  );
  assert.equal(elsewhere.rungs[4].state, "bad");

  // Walrus has no such blob, or the fetch failed: unavailable, never "forged".
  const gone = await checkDecision(decisionEntry(), null, spentAt([theSpent]));
  assert.deepEqual(
    gone.rungs.map((r) => r.state),
    ["ok", "unread", "skip", "skip", "skip"],
  );
  const dropped = await checkDecision(
    decisionEntry(),
    "unread",
    spentAt([theSpent]),
  );
  assert.equal(dropped.rungs[1].detail, "failed");
});

/* A print bundle is ~0.77 MB, so this one is built to the same shape with the
   real subject vector, rather than committed. */
const payload = {
  value: "11449139423453248",
  ciLo: "11312803598799200",
  ciHi: "11451302946473414",
  attackCostPerBp: "11651",
  humanAdjustedBound: "10007651",
  policyHash:
    "0xa828392b6f2dd69503ff8b31a0ab70a8a580286457b3cfddeea4d77fe5ecf1b2",
  windowStart: "1796961600",
  windowEnd: "1796965200",
  timestamp: "1796965200",
  indexId: "0x4143522d494e4600000000000000000000000000000000000000000000000000",
};
const onchain: OnchainPrint = {
  value: 11449139423453248n,
  ciLo: 11312803598799200n,
  ciHi: 11451302946473414n,
  attackCostPerBp: 11651n,
  humanAdjustedBound: 10007651n,
  policyHash: payload.policyHash as Hex,
  windowStart: 1796961600n,
  windowEnd: 1796965200n,
  timestamp: 1796965200n,
};
const printBytes = (over: Record<string, unknown> = {}) =>
  new TextEncoder().encode(
    JSON.stringify({
      schema: "acr.evidence.print/1",
      chain_id: 0,
      oracle: PROOF.oracle.toLowerCase(),
      print_ts: 1796965200.0,
      prints: { "ACR-INF": { payload } },
      ...over,
    }),
  );
const printEntry = async (bytes: Uint8Array): Promise<Entry> => ({
  subject: PRINT_SUBJECTS["ACR-INF"],
  kind: 1,
  contentHash: await sha256Hex(bytes),
  blobId: D.blob32,
  recordedAt: 1796965260,
});
const atTs =
  (oc: OnchainPrint | null | "unread") => (id: string, ts: number) =>
    id === "ACR-INF" && ts === 1796965200 ? oc : null;

test("a print proves its bytes and its ten numbers, and leaves the re-run to Python", async () => {
  const bytes = printBytes();
  const { rungs, facts } = await checkPrint(
    await printEntry(bytes),
    bytes,
    atTs(onchain),
  );
  assert.deepEqual(
    rungs.map((r) => r.state),
    ["ok", "ok", "ok", "ok", "ok", "skip"],
  );
  assert.equal(rungs[5].key, "rerun");
  assert.ok(
    proven(rungs),
    "the re-run is not run here, and that is not a failure",
  );
  assert.equal(facts?.indexId, "ACR-INF");
  assert.equal(facts?.value, 11449139423453248n);
});

test("a print filed under another hour, or with one number moved, is caught", async () => {
  // The same honest-looking bundle, claiming the next fixing.
  const later = printBytes({ print_ts: 1796968800.0 });
  const r1 = await checkPrint(await printEntry(later), later, atTs(onchain));
  assert.equal(r1.rungs[3].state, "bad");

  // The oracle says one wei more than the stored payload.
  const bytes = printBytes();
  const r2 = await checkPrint(
    await printEntry(bytes),
    bytes,
    atTs({ ...onchain, value: onchain.value + 1n }),
  );
  assert.equal(r2.rungs[4].state, "bad");
  assert.equal(r2.rungs[4].detail, "value");

  // The oracle could not be read: not proven, not a mismatch.
  const r0 = await checkPrint(await printEntry(bytes), bytes, atTs("unread"));
  assert.equal(r0.rungs[4].state, "unread");

  // No such print on the oracle at all.
  const r3 = await checkPrint(await printEntry(bytes), bytes, atTs(null));
  assert.equal(r3.rungs[4].state, "bad");

  // A flipped byte stops the ladder at rung three.
  const r4 = await checkPrint(
    await printEntry(bytes),
    forge(bytes),
    atTs(onchain),
  );
  assert.deepEqual(
    r4.rungs.map((r) => r.state),
    ["ok", "ok", "bad", "skip", "skip", "skip"],
  );
});

test("the page reads the same deployment the Python verifier does", () => {
  /* One source of truth, checked: an address that drifted between the page and
     `deployments.py` would have the page verify a different ledger from the
     one the runbook tells a judge to run. */
  const py = readFileSync(
    join(here, "../../../packages/acr_evidence/acr_evidence/deployments.py"),
    "utf8",
  );
  const val = (k: string) =>
    py.match(new RegExp(`"${k}":\\s*"?([^",\\n]+)"?`))?.[1];
  assert.equal(val("proof_oracle"), PROOF.oracle);
  assert.equal(val("evidence_ledger"), PROOF.ledger);
  assert.equal(BigInt(val("ledger_deploy_block") ?? "0"), PROOF.fromBlock);
  assert.equal(val("morse_publication"), PROOF.publication);
  assert.ok(py.includes(`"${PROOF.aggregator}"`), "aggregator");
  for (const w of PROOF.wallets) assert.ok(py.includes(`"${w}"`), w);
});

test("a fixing is green only when all three of its prints are", async () => {
  const { combine } = await import("./proofCheck");
  const ok = (n: number) => ({
    n,
    key: "names" as const,
    state: "ok" as const,
    detail: "x",
  });
  const bad = (n: number) => ({
    n,
    key: "names" as const,
    state: "bad" as const,
    detail: "value",
  });
  assert.deepEqual(
    combine([[ok(1)], [ok(1)], [ok(1)]]).map((r) => r.state),
    ["ok"],
  );
  const mixed = combine([[ok(1)], [bad(1)], [ok(1)]]);
  assert.equal(mixed[0].state, "bad");
  assert.equal(mixed[0].detail, "value");
  // Three prints' fields add up; three index ids are listed once each.
  const fields = (d: string) => ({
    n: 5,
    key: "onchain" as const,
    state: "ok" as const,
    detail: d,
  });
  assert.equal(
    combine([[fields("9")], [fields("9")], [fields("9")]])[0].detail,
    "27",
  );
  const named = (d: string) => ({
    n: 4,
    key: "names" as const,
    state: "ok" as const,
    detail: d,
  });
  assert.equal(
    combine([[named("ACR-INF")], [named("ACR-GPU")], [named("ACR-DATA")]])[0]
      .detail,
    "ACR-DATA · ACR-GPU · ACR-INF",
  );
});

test("a Morse reference shortens to the collection and entry a reader looks up", async () => {
  const { morseShort } = await import("./proofCheck");
  // The exact format the ledger's Recorded events carry (read 2026-12-11).
  assert.equal(morseShort("morse:testnet:acr-proof-of-print/prints/14"), "prints/14");
  assert.equal(morseShort("morse:testnet:acr-proof-of-print/decisions/0"), "decisions/0");
  assert.equal(morseShort(""), "…");
  assert.equal(morseShort(undefined), "…");
});
