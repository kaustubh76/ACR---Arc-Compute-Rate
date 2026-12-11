/* The checks /proof runs in the reader's browser, as pure functions.

   WHAT A BROWSER CAN PROVE, AND WHAT IT CANNOT. Given the ledger's entry for a
   subject and the bytes Walrus returns for its blob, a browser can prove:
     - the bytes are the bytes Arc recorded (sha256 against `contentHash`);
     - the bytes are ABOUT that subject (the subject re-derived from them);
     - for a print, the ten numbers inside are the oracle's own, field by field;
     - for a payment, the record inside hashes to the `decisionHash` the
       payment carried on chain, and that payment is where the bytes say.
   It cannot re-run the estimator on the trades inside a print; that is the
   Python verifier's job (`scripts/verify_walrus.py`), and the page says so
   rather than implying a re-run it did not do.

   EVERY ENCODING HERE IS PINNED TO THE PYTHON ONE. The subject derivations,
   the decision preimage and the blob id are each checked against vectors the
   Python code produced (`proofCheck.test.ts`). A JS re-implementation that
   drifted would turn every row red, or worse, green on the wrong thing.

   No `server-only`, no React: `npm test` collects only `lib/*.test.ts`. */

import {
  encodeAbiParameters,
  keccak256,
  stringToHex,
  toBytes,
  type Hex,
} from "viem";
import { KIND_DECISION, KIND_PRINT, PROOF } from "./proofLedger";

export const SCHEMA_PRINT = "acr.evidence.print/1";
export const SCHEMA_DECISION = "acr.evidence.decision/1";

/** One ledger entry, from its storage: what Arc says was stored, and where. */
export type Entry = {
  subject: Hex;
  kind: number;
  contentHash: Hex;
  blobId: Hex;
  /** Unix seconds of the block that recorded it. */
  recordedAt: number;
};

/** The oracle's print, as `historyAt` returns it. */
export type OnchainPrint = {
  value: bigint;
  ciLo: bigint;
  ciHi: bigint;
  attackCostPerBp: bigint;
  humanAdjustedBound: bigint;
  policyHash: Hex;
  windowStart: bigint;
  windowEnd: bigint;
  timestamp: bigint;
};

/** The `Spent` log a payment left, found at the block its bundle names. */
export type SpentLog = { tx: Hex; decisionHash: Hex; amount: bigint; to: Hex };

export type RungKey =
  "recorded" | "fetched" | "bytes" | "names" | "onchain" | "rerun";
/** ok: proven here. bad: disproven here. wait: not yet read. unread: the read
 *  failed (a throttle, a dropped connection), which proves NOTHING either way
 *  and must never be drawn as a forgery. skip: not checked, either because an
 *  earlier rung failed or because a browser cannot do it. */
export type RungState = "ok" | "bad" | "wait" | "unread" | "skip";

/** What a lookup can answer: the thing, definitely-absent, not-yet, or could-not. */
export const UNREAD = "unread" as const;
/** `detail` is data (a hash, a size, a field name), never prose: the copy for
 *  each rung lives in the component, in both editions. */
export type Rung = {
  n: number;
  key: RungKey;
  state: RungState;
  detail?: string;
};

export type PrintFacts = { indexId: string; ts: number; value: bigint } | null;
export type DecisionFacts = {
  wallet: string;
  decisionHash: Hex;
  tx: Hex;
  block: number;
  amount: number;
  to: string;
  backfilled: boolean;
} | null;

// --- encodings --------------------------------------------------------------

/** Walrus blob ids are 32 bytes on chain and unpadded base64url off it. */
export function blobIdOf(bytes32: Hex): string {
  const raw = toBytes(bytes32);
  let bin = "";
  for (const b of raw) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function blobUrl(bytes32: Hex): string {
  return `${PROOF.aggregator}/v1/blobs/${blobIdOf(bytes32)}`;
}

/** `index_id_to_bytes32`: the id's UTF-8 bytes, right-padded with zeros. */
export function indexBytes32(indexId: string): Hex {
  return stringToHex(indexId, { size: 32 });
}

export function printSubject(oracle: string, indexId: string, ts: bigint): Hex {
  return keccak256(
    encodeAbiParameters(
      [
        { type: "uint8" },
        { type: "address" },
        { type: "bytes32" },
        { type: "uint64" },
      ],
      [KIND_PRINT, oracle as Hex, indexBytes32(indexId), ts],
    ),
  );
}

export function decisionSubject(wallet: string, decisionHash: Hex): Hex {
  return keccak256(
    encodeAbiParameters(
      [{ type: "uint8" }, { type: "address" }, { type: "bytes32" }],
      [KIND_DECISION, wallet as Hex, decisionHash],
    ),
  );
}

/** What a payment commits to: the canonical record, domain-separated. The
 *  canonical STRING is stored in the bundle, so this needs no port of the
 *  Python canonicaliser, only the same keccak over the same bytes. */
export function decisionPreimageHash(canonical: string): Hex {
  return keccak256(toBytes(`acr.decision::${canonical}`));
}

export async function sha256Hex(bytes: Uint8Array): Promise<Hex> {
  const d = await crypto.subtle.digest("SHA-256", bytes as BufferSource);
  return `0x${Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("")}`;
}

/** A copy of `bytes` with one byte changed: the forgery the Forge button
 *  makes. The middle byte, so it lands inside the data, not on a brace. */
export function forge(bytes: Uint8Array): Uint8Array {
  const out = new Uint8Array(bytes);
  if (out.length > 0) out[Math.floor(out.length / 2)] ^= 0x01;
  return out;
}

const same = (a: string | undefined | null, b: string | undefined | null) =>
  typeof a === "string" &&
  typeof b === "string" &&
  a.toLowerCase() === b.toLowerCase();

function parse(bytes: Uint8Array): Record<string, unknown> | null {
  try {
    const v = JSON.parse(
      new TextDecoder("utf-8", { fatal: true }).decode(bytes),
    );
    return v && typeof v === "object" && !Array.isArray(v)
      ? (v as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

// --- the ladders --------------------------------------------------------------

/** Rungs 1 to 3, shared: the entry, the bytes, and whether they are the same. */
/** `bytes`: the blob, `null` when Walrus answered that it has none, UNREAD when
 *  the fetch failed, undefined while it runs. Neither of the last three is a
 *  forgery: the Python verifier calls them UNAVAILABLE, never a mismatch. */
type Bytes = Uint8Array | null | undefined | typeof UNREAD;

async function common(
  entry: Entry,
  bytes: Bytes,
): Promise<{ rungs: Rung[]; good: boolean }> {
  const rungs: Rung[] = [
    { n: 1, key: "recorded", state: "ok", detail: entry.contentHash },
  ];
  if (bytes === undefined) {
    rungs.push(
      { n: 2, key: "fetched", state: "wait" },
      { n: 3, key: "bytes", state: "wait" },
    );
    return { rungs, good: false };
  }
  if (bytes === null || bytes === UNREAD) {
    rungs.push(
      {
        n: 2,
        key: "fetched",
        state: "unread",
        detail: bytes === null ? "absent" : "failed",
      },
      { n: 3, key: "bytes", state: "skip" },
    );
    return { rungs, good: false };
  }
  rungs.push({
    n: 2,
    key: "fetched",
    state: "ok",
    detail: String(bytes.length),
  });
  const got = await sha256Hex(bytes);
  const good = same(got, entry.contentHash);
  rungs.push({ n: 3, key: "bytes", state: good ? "ok" : "bad", detail: got });
  return { rungs, good };
}

const PAYLOAD_FIELDS = [
  "value",
  "ciLo",
  "ciHi",
  "attackCostPerBp",
  "humanAdjustedBound",
  "policyHash",
  "windowStart",
  "windowEnd",
  "timestamp",
] as const;

/** Which of the ten numbers differ between the stored payload and the oracle. */
export function payloadDiff(
  payload: Record<string, unknown>,
  onchain: OnchainPrint,
): string[] {
  return PAYLOAD_FIELDS.filter((k) => {
    const want = payload[k];
    const got = onchain[k];
    if (typeof want !== "string") return true;
    return typeof got === "bigint" ? BigInt(want) !== got : !same(want, got);
  });
}

export async function checkPrint(
  entry: Entry,
  bytes: Bytes,
  onchainFor: (
    indexId: string,
    ts: number,
  ) => OnchainPrint | null | undefined | typeof UNREAD,
): Promise<{ rungs: Rung[]; facts: PrintFacts }> {
  const { rungs, good } = await common(entry, bytes);
  const rest = (from: number): Rung[] =>
    (["names", "onchain", "rerun"] as const)
      .map((key, i) => ({ n: 4 + i, key, state: "skip" as RungState }))
      .filter((r) => r.n >= from);
  if (!good || !(bytes instanceof Uint8Array))
    return { rungs: [...rungs, ...rest(4)], facts: null };

  const b = parse(bytes);
  const prints = (b?.prints ?? null) as Record<
    string,
    { payload?: Record<string, unknown> }
  > | null;
  const ts = Number(b?.print_ts);
  let indexId: string | null = null;
  if (
    b &&
    b.schema === SCHEMA_PRINT &&
    same(String(b.oracle), PROOF.oracle) &&
    prints &&
    Number.isFinite(ts)
  ) {
    for (const id of Object.keys(prints)) {
      if (
        same(
          printSubject(PROOF.oracle, id, BigInt(Math.trunc(ts))),
          entry.subject,
        )
      )
        indexId = id;
    }
  }
  if (!indexId || !prints) {
    rungs.push({ n: 4, key: "names", state: "bad" }, ...rest(5));
    return { rungs, facts: null };
  }
  rungs.push({ n: 4, key: "names", state: "ok", detail: indexId });

  const payload = prints[indexId]?.payload ?? {};
  const facts: PrintFacts = {
    indexId,
    ts: Math.trunc(ts),
    value: BigInt(String(payload.value ?? "0")),
  };
  const oc = onchainFor(indexId, Math.trunc(ts));
  if (oc === undefined) rungs.push({ n: 5, key: "onchain", state: "wait" });
  else if (oc === UNREAD) rungs.push({ n: 5, key: "onchain", state: "unread" });
  else if (oc === null)
    rungs.push({ n: 5, key: "onchain", state: "bad", detail: "absent" });
  else {
    const diff = payloadDiff(payload, oc);
    rungs.push({
      n: 5,
      key: "onchain",
      state: diff.length ? "bad" : "ok",
      detail: diff.join(",") || String(PAYLOAD_FIELDS.length),
    });
  }
  /* A browser does not re-run the estimator. Shown, dim, with the command,
     because leaving it off would imply the four rungs above were the whole
     proof, and putting it on green would be a claim this page never earned. */
  rungs.push({ n: 6, key: "rerun", state: "skip" });
  return { rungs, facts };
}

export async function checkDecision(
  entry: Entry,
  bytes: Bytes,
  spentFor: (
    wallet: string,
    block: number,
  ) => SpentLog[] | undefined | typeof UNREAD,
): Promise<{ rungs: Rung[]; facts: DecisionFacts }> {
  const { rungs, good } = await common(entry, bytes);
  if (!good || !(bytes instanceof Uint8Array)) {
    rungs.push(
      { n: 4, key: "names", state: "skip" },
      { n: 5, key: "onchain", state: "skip" },
    );
    return { rungs, facts: null };
  }
  const b = parse(bytes);
  const spent = (b?.spent ?? null) as Record<string, unknown> | null;
  const canonical = typeof b?.canonical === "string" ? b.canonical : null;
  const dh =
    typeof b?.decision_hash === "string" ? (b.decision_hash as Hex) : null;
  const wallet = typeof b?.wallet === "string" ? b.wallet : null;
  const known = wallet !== null && PROOF.wallets.some((w) => same(w, wallet));
  const preimage =
    canonical !== null &&
    dh !== null &&
    same(decisionPreimageHash(canonical), dh);
  const subject =
    known && dh !== null && same(decisionSubject(wallet!, dh), entry.subject);
  if (!b || b.schema !== SCHEMA_DECISION || !spent || !preimage || !subject) {
    rungs.push(
      {
        n: 4,
        key: "names",
        state: "bad",
        detail: !preimage ? "preimage" : !subject ? "subject" : "shape",
      },
      { n: 5, key: "onchain", state: "skip" },
    );
    return { rungs, facts: null };
  }
  rungs.push({ n: 4, key: "names", state: "ok", detail: dh! });

  const facts: DecisionFacts = {
    wallet: wallet!,
    decisionHash: dh!,
    tx: String(spent.tx) as Hex,
    block: Number(spent.block),
    amount: Number(spent.amount) / 1e6,
    to: String(spent.to),
    backfilled: typeof b.provenance === "string",
  };
  /* By the block the bundle names, never by the transaction hash: Arc's
     testnet RPC no longer serves receipts this old, and the log is still
     there. This is the same lesson `find_spent(block=…)` carries in Python. */
  const logs = spentFor(facts.wallet, facts.block);
  /* A FAILED READ IS NOT A MISSING PAYMENT. Measured on the first local run:
     one throttled getLogs among seven drew a real payment as "does not match",
     a false forgery on the one page whose job is to tell them apart. */
  if (logs === undefined) rungs.push({ n: 5, key: "onchain", state: "wait" });
  else if (logs === UNREAD)
    rungs.push({ n: 5, key: "onchain", state: "unread" });
  else {
    const hit = logs.find(
      (l) => same(l.decisionHash, facts.decisionHash) && same(l.tx, facts.tx),
    );
    rungs.push({
      n: 5,
      key: "onchain",
      state: hit ? "ok" : "bad",
      detail: hit ? String(facts.block) : "absent",
    });
  }
  return { rungs, facts };
}

/** The first rung that failed, or null. A row's verdict is its worst rung,
 *  and "bad" is reported only for a rung that actually ran. */
export function firstBad(rungs: Rung[]): Rung | null {
  return rungs.find((r) => r.state === "bad") ?? null;
}

/** Not proven and not disproven: a read failed, and opening the row retries. */
export function unread(rungs: Rung[]): boolean {
  return rungs.some((r) => r.state === "unread");
}

/** Proven here: every rung a browser can run came back ok. */
export function proven(rungs: Rung[]): boolean {
  return rungs.every(
    (r) => r.state === "ok" || (r.state === "skip" && r.key === "rerun"),
  );
}

const RANK: Record<RungState, number> = {
  bad: 4,
  unread: 3,
  wait: 2,
  skip: 1,
  ok: 0,
};

/** One ladder for a fixing's three prints: each rung takes the worst state any
 *  of them reached, so a fixing is green only if all three are. Details of the
 *  rungs that failed are kept, joined, so the row can say which print it was. */
export function combine(lists: Rung[][]): Rung[] {
  if (lists.length === 0) return [];
  return lists[0].map((r0, i) => {
    const all = lists.map((l) => l[i]).filter(Boolean);
    const worst = all.reduce(
      (a, b) => (RANK[b.state] > RANK[a.state] ? b : a),
      r0,
    );
    const same = all
      .filter((r) => r.state === worst.state && r.detail)
      .map((r) => r.detail!);
    /* Fields compared add up across the fixing (three prints of nine each);
       every other detail is listed once: one hash, or the three index ids. */
    if (
      worst.state === "ok" &&
      worst.key === "onchain" &&
      same.every((d) => /^\d+$/.test(d))
    ) {
      return {
        ...worst,
        detail: String(same.reduce((n, d) => n + Number(d), 0)),
      };
    }
    return {
      ...worst,
      detail: same.length
        ? [...new Set(same)].sort().join(" · ")
        : worst.detail,
    };
  });
}

/** `morse:testnet:acr-proof-of-print/prints/14` → `prints/14`: the collection
 *  and entry number a reader can find in Morse. The full reference stays the
 *  link's title. Empty (not read yet, or its log page did not load) is "…". */
export function morseShort(ref: string | undefined | null): string {
  if (!ref) return "…";
  const path = ref.split(":").pop() ?? ref;
  const parts = path.split("/");
  return parts.length >= 2 ? parts.slice(-2).join("/") : path;
}
