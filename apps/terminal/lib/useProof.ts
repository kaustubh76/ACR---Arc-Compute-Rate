"use client";

/* The reads behind /proof, made by the reader's own browser.

   WHY THIS PAGE READS THE CHAIN FROM THE BROWSER, WHEN NOTHING ELSE DOES. Every
   other read in the terminal goes through a server route, and
   `lib/floatOnchain.ts` explains why: keep network literals out of shipping
   source. Here the point of the page is the opposite property. A proof that
   arrives through our server is our word; a proof the reader's browser fetched
   from Arc and from Walrus itself is not. So the network comes from
   `CHAINS.testnet.profile` (never a literal), and both hosts answer any
   origin, which was measured before this was written.

   READ ONCE, NOT POLLED. A new fixing lands hourly; a Read again button is
   enough, and a polled ledger walk would spend the RPC's patience on nothing. */

import { useCallback, useEffect, useRef, useState } from "react";
import { createPublicClient, http, type Hex } from "viem";
import { CHAINS } from "./chainChoice";
import {
  checkDecision,
  checkPrint,
  forge,
  type DecisionFacts,
  type Entry,
  type OnchainPrint,
  type PrintFacts,
  type Rung,
  type SpentLog,
  UNREAD,
  blobUrl,
  indexBytes32,
} from "./proofCheck";
import {
  KIND_DECISION,
  KIND_PRINT,
  LEDGER_ABI,
  ORACLE_ABI,
  PROOF,
  SPENT_EVENT,
} from "./proofLedger";
import { isRangeError, isThrottled } from "./rpcErrors";

const GAP_MS = 350;
/** Multicall3, at its usual address and confirmed on this network
 *  (`getChainId` and an `aggregate3` of ledger reads answered, 2026-12-11). */
const MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11";
/** Ledger reads per `aggregate3`. The whole ledger is a few calls at any size,
 *  where a walk over its logs grew by a page every two hours. */
const READ_CHUNK = 100;
const BLOB_CONCURRENCY = 3;
/** Newest fixings checked without being asked: each bundle is ~0.77 MB. */
export const AUTO_FIXINGS = 6;

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

let _client: ReturnType<typeof createPublicClient> | null = null;
function client() {
  if (!_client) {
    _client = createPublicClient({
      transport: http(CHAINS.testnet.profile.rpc, {
        batch: true,
        timeout: 12_000,
        retryCount: 1,
        fetchOptions: { cache: "no-store" },
      }),
    });
  }
  return _client;
}

/** A dropped request, as a browser sees it. A throttle from a CDN in front of
 *  the RPC can arrive without CORS headers, and then the browser reports only
 *  "Failed to fetch": the same retry is the right answer to both. */
function transient(e: unknown): boolean {
  const msg = String((e as Error)?.message ?? e);
  return (
    isThrottled(e) ||
    /Failed to fetch|NetworkError|network|timed? ?out|HTTP request failed|Load failed/i.test(
      msg,
    )
  );
}

/** A read that waits out a throttle or a dropped request, and gives up on
 *  anything else (a revert, a refused range) at once. */
async function patient<T>(fn: () => Promise<T>, tries = 5): Promise<T> {
  let last: unknown;
  for (let i = 0; i < tries; i += 1) {
    try {
      return await fn();
    } catch (e) {
      last = e;
      if (!transient(e)) throw e;
      await sleep(GAP_MS * (i + 2) * 2);
    }
  }
  throw last;
}

/** `fn` over `items` in chunks of one `aggregate3` each, in order. */
async function chunked<I, O>(
  items: I[],
  fn: (part: I[]) => Promise<O[]>,
): Promise<O[]> {
  const out: O[] = [];
  for (let i = 0; i < items.length; i += READ_CHUNK) {
    out.push(...(await patient(() => fn(items.slice(i, i + READ_CHUNK)))));
    if (i + READ_CHUNK < items.length) await sleep(GAP_MS);
  }
  return out;
}

/** Every entry on the ledger, read from its STORAGE: `subjectAt(i)` for each
 *  index below `count()`, then `entryOf` for each subject. Storage is what a
 *  verifier checks against, and it is the same few calls at any size. */
async function readLedger(count: number): Promise<Entry[]> {
  const idx = Array.from({ length: count }, (_, i) => BigInt(i));
  const subjects = await chunked(
    idx,
    (part) =>
      client().multicall({
        allowFailure: false,
        multicallAddress: MULTICALL3,
        contracts: part.map(
          (i) =>
            ({
              address: PROOF.ledger,
              abi: LEDGER_ABI,
              functionName: "subjectAt",
              args: [i],
            }) as const,
        ),
      }) as Promise<Hex[]>,
  );
  const entries = await chunked(
    subjects,
    (part) =>
      client().multicall({
        allowFailure: false,
        multicallAddress: MULTICALL3,
        contracts: part.map(
          (sub) =>
            ({
              address: PROOF.ledger,
              abi: LEDGER_ABI,
              functionName: "entryOf",
              args: [sub],
            }) as const,
        ),
      }) as Promise<
        { contentHash: Hex; blobId: Hex; recordedAt: bigint; kind: number }[]
      >,
  );
  return entries.map((e, i) => ({
    subject: subjects[i],
    kind: Number(e.kind),
    contentHash: e.contentHash,
    blobId: e.blobId,
    recordedAt: Number(e.recordedAt),
  }));
}

/** Morse references, from the ledger's `Recorded` logs. ENRICHMENT ONLY: the
 *  reference says where in Morse the bytes were published, while every check
 *  runs on storage and on the bytes. So this walk runs after the checks, a page
 *  at a time, and a page it cannot read leaves those rows showing "…" rather
 *  than failing anything. A throttle waits; a refused range narrows. */
/* Measured 2026-12-11: this network now refuses 14000 blocks (-32012
   "requested range too large", where futuresOnchain.ts once measured 14843
   answering) and answers 9000 in ~0.3 s. Leading with 14000 cost every page a
   wasted call and pushed the walk into throttling: 56-91 s to label 22 rows. */
const LOG_SPANS = [9000n, 2500n];
async function readMorseRefs(onPage: (refs: Record<string, string>) => void): Promise<void> {
  const head = await patient(() => client().getBlockNumber());
  const event = LEDGER_ABI.find((x) => x.type === "event")!;
  /** One page from `lo`; the block after it, or null if it would not answer. */
  const page = async (lo: bigint): Promise<bigint | null> => {
    for (const span of LOG_SPANS) {
      const hi = lo + span - 1n < head ? lo + span - 1n : head;
      try {
        const logs = await patient(() =>
          client().getLogs({ address: PROOF.ledger, event, fromBlock: lo, toBlock: hi }),
        );
        const refs: Record<string, string> = {};
        for (const l of logs) refs[String(l.args.subject).toLowerCase()] = String(l.args.morseRef ?? "");
        onPage(refs);
        return hi + 1n;
      } catch (e) {
        if (transient(e) || !isRangeError(e)) return null;
      }
    }
    return null;
  };
  /* A page that will not answer is set aside and asked again at the end, once
     the node has had a rest: measured, a skipped page left two fixings with
     no Morse entry for good. */
  const missed: bigint[] = [];
  for (let lo: bigint = PROOF.fromBlock; lo <= head; ) {
    const next = await page(lo);
    if (next === null) {
      missed.push(lo);
      lo += LOG_SPANS[0];
    } else lo = next;
    await sleep(GAP_MS);
  }
  for (const lo of missed) {
    await sleep(GAP_MS * 6);
    await page(lo);
  }
}

/** A fixing is the blob its three prints share: they are recorded together. */
export type Fixing = { blobId: Hex; recordedAt: number; entries: Entry[] };

export type RowCheck = {
  rungs: Rung[];
  print?: PrintFacts;
  decision?: DecisionFacts;
};

export type ProofState = {
  phase: "reading" | "ready" | "unreachable";
  /** Why the walk stopped, in the node's own words, for the unreachable state. */
  reason: string | null;
  /** What the ledger says it holds (`count()`), and how many entries were read. */
  count: number | null;
  read: number;
  fixings: Fixing[];
  payments: Entry[];
  /** Keyed by subject. Absent means not checked yet. */
  checks: Record<string, RowCheck>;
  /** Keyed by blob: still fetching, fetched, or Walrus would not serve it. */
  blobs: Record<string, "fetching" | "ok" | "gone">;
  /** Keyed by subject (lowercase): the Morse entry each was published as. */
  morse: Record<string, string>;
};

const EMPTY: ProofState = {
  phase: "reading",
  reason: null,
  count: null,
  read: 0,
  fixings: [],
  payments: [],
  checks: {},
  blobs: {},
  morse: {},
};

export function useProof() {
  const [s, setS] = useState<ProofState>(EMPTY);
  const [round, setRound] = useState(0);
  const bytes = useRef(new Map<string, Uint8Array | null>());
  const inflight = useRef(new Map<string, Promise<Uint8Array | null>>());
  const prints = useRef(new Map<string, Map<number, OnchainPrint>>());
  const printFloor = useRef(new Map<string, number>());
  const spent = useRef(new Map<string, SpentLog[]>());
  const forged = useRef(new Set<string>());
  /* Reads that FAILED, kept apart from reads that answered. Each is cleared
     when the row is checked again, so opening it retries. */
  const failed = useRef(new Set<string>());
  const queue = useRef<Promise<void>>(Promise.resolve());

  // --- the ledger walk ------------------------------------------------------
  useEffect(() => {
    let dead = false;
    bytes.current.clear();
    inflight.current.clear();
    prints.current.clear();
    printFloor.current.clear();
    spent.current.clear();
    forged.current.clear();
    failed.current.clear();
    setS(EMPTY);
    (async () => {
      try {
        const count = Number(
          await patient(() =>
            client().readContract({
              address: PROOF.ledger,
              abi: LEDGER_ABI,
              functionName: "count",
            }),
          ),
        );
        if (dead) return;
        setS((p) => ({ ...p, count }));
        const all = await readLedger(count);
        if (dead) return;
        const byBlob = new Map<string, Fixing>();
        const payments: Entry[] = [];
        for (const e of all) {
          if (e.kind === KIND_DECISION) payments.push(e);
          else if (e.kind === KIND_PRINT) {
            const k = e.blobId.toLowerCase();
            const f = byBlob.get(k) ?? {
              blobId: e.blobId,
              recordedAt: e.recordedAt,
              entries: [],
            };
            f.entries.push(e);
            byBlob.set(k, f);
          }
        }
        const fixings = [...byBlob.values()].sort(
          (a, b) => b.recordedAt - a.recordedAt,
        );
        payments.sort((a, b) => b.recordedAt - a.recordedAt);
        setS((p) => ({
          ...p,
          phase: "ready",
          read: all.length,
          fixings,
          payments,
        }));
        /* After the checks: the references are labels, and a walk racing the
           checks for the same RPC slowed both (measured 67-91 s to label every
           row). The auto-check is queued by the effect below on this render. */
        await sleep(1_000);
        await queue.current;
        if (dead) return;
        void readMorseRefs((refs) => {
          if (!dead) setS((p) => ({ ...p, morse: { ...p.morse, ...refs } }));
        }).catch(() => {
          /* labels only: the rows keep "…" */
        });
      } catch (e) {
        const err = e as {
          shortMessage?: string;
          message?: string;
          code?: unknown;
        };
        const reason =
          `${err?.code ?? ""} ${err?.shortMessage ?? String(err?.message ?? e)}`
            .trim()
            .slice(0, 160);
        if (!dead) setS((p) => ({ ...p, phase: "unreachable", reason }));
      }
    })();
    return () => {
      dead = true;
    };
  }, [round]);

  // --- the bytes, the oracle, the payments -----------------------------------
  const blob = useCallback((id: Hex): Promise<Uint8Array | null> => {
    const k = id.toLowerCase();
    if (bytes.current.has(k))
      return Promise.resolve(bytes.current.get(k) ?? null);
    const running = inflight.current.get(k);
    if (running) return running;
    setS((p) => ({ ...p, blobs: { ...p.blobs, [k]: "fetching" } }));
    const go = (async () => {
      for (let i = 0; i < 3; i += 1) {
        try {
          const r = await fetch(blobUrl(id), { cache: "force-cache" });
          if (r.ok) return new Uint8Array(await r.arrayBuffer());
          if (r.status === 404) return null;
        } catch {
          /* a dropped connection is retried; a 404 is an answer */
        }
        await sleep(800 * (i + 1));
      }
      return UNREAD;
    })().then((b) => {
      inflight.current.delete(k);
      if (b === UNREAD) {
        failed.current.add(`blob:${k}`);
        setS((p) => ({ ...p, blobs: { ...p.blobs, [k]: "gone" } }));
        return null;
      }
      bytes.current.set(k, b);
      setS((p) => ({ ...p, blobs: { ...p.blobs, [k]: b ? "ok" : "gone" } }));
      return b;
    });
    inflight.current.set(k, go);
    return go;
  }, []);

  /** The oracle's prints for `indexId` back to `minTs`, read newest first and
   *  only as deep as asked: the newest fixings cost a handful of calls. */
  const printsTo = useCallback(async (indexId: string, minTs: number) => {
    const have = prints.current.get(indexId) ?? new Map<number, OnchainPrint>();
    prints.current.set(indexId, have);
    const id = indexBytes32(indexId);
    let next = printFloor.current.get(indexId);
    if (next === undefined) {
      const n = await patient(() =>
        client().readContract({
          address: PROOF.oracle,
          abi: ORACLE_ABI,
          functionName: "historyLength",
          args: [id],
        }),
      );
      next = Number(n) - 1;
    }
    let oldest = Math.min(...[...have.keys(), Number.POSITIVE_INFINITY]);
    while (next >= 0 && oldest > minTs) {
      const idx = Array.from(
        { length: Math.min(8, next + 1) },
        (_, j) => next! - j,
      );
      const got = await Promise.all(
        idx.map((i) =>
          patient(() =>
            client().readContract({
              address: PROOF.oracle,
              abi: ORACLE_ABI,
              functionName: "historyAt",
              args: [id, BigInt(i)],
            }),
          ),
        ),
      );
      for (const p of got) {
        const ts = Number(p.timestamp);
        have.set(ts, p as unknown as OnchainPrint);
        oldest = Math.min(oldest, ts);
      }
      next -= idx.length;
      printFloor.current.set(indexId, next);
      await sleep(GAP_MS);
    }
    printFloor.current.set(indexId, next);
  }, []);

  const spentAt = useCallback(async (wallet: string, block: number) => {
    const k = `${wallet.toLowerCase()}@${block}`;
    if (spent.current.has(k)) return;
    try {
      const logs = await patient(() =>
        client().getLogs({
          address: wallet as Hex,
          event: SPENT_EVENT,
          fromBlock: BigInt(block),
          toBlock: BigInt(block),
        }),
      );
      spent.current.set(
        k,
        logs.map((l) => ({
          tx: (l.transactionHash ?? "0x") as Hex,
          decisionHash: l.args.decisionHash as Hex,
          amount: l.args.amount ?? 0n,
          to: l.args.to as Hex,
        })),
      );
    } catch {
      failed.current.add(`spent:${k}`);
    }
  }, []);

  /** Run the ladder for one entry with what is known now. */
  const evaluate = useCallback(async (e: Entry): Promise<RowCheck> => {
    const k = e.blobId.toLowerCase();
    const raw = bytes.current.has(k)
      ? (bytes.current.get(k) ?? null)
      : failed.current.has(`blob:${k}`)
        ? UNREAD
        : undefined;
    const b =
      raw instanceof Uint8Array && forged.current.has(e.subject)
        ? forge(raw)
        : raw;
    if (e.kind === KIND_DECISION) {
      const r = await checkDecision(e, b, (w, blk) => {
        const key = `${w.toLowerCase()}@${blk}`;
        if (spent.current.has(key)) return spent.current.get(key) ?? [];
        return failed.current.has(`spent:${key}`) ? UNREAD : undefined;
      });
      return { rungs: r.rungs, decision: r.facts };
    }
    const r = await checkPrint(e, b, (id, ts) => {
      const have = prints.current.get(id);
      if (have?.has(ts)) return have.get(ts)!;
      if (failed.current.has(`prints:${id}`)) return UNREAD;
      const floor = printFloor.current.get(id);
      /* Read past this timestamp and not found: absent. Not read that far yet:
         still waiting, which is not the same answer. */
      return have &&
        floor !== undefined &&
        (floor < 0 || Math.min(...have.keys()) < ts)
        ? null
        : undefined;
    });
    return { rungs: r.rungs, print: r.facts };
  }, []);

  const publish = useCallback(
    async (entries: Entry[]) => {
      const out: Record<string, RowCheck> = {};
      for (const e of entries) out[e.subject] = await evaluate(e);
      setS((p) => ({ ...p, checks: { ...p.checks, ...out } }));
      return out;
    },
    [evaluate],
  );

  /** Check these entries end to end. Serialised so two clicks never race the
   *  same RPC, and blob fetches run a few at a time. */
  const check = useCallback(
    (entries: Entry[]) => {
      queue.current = queue.current.then(async () => {
        /* A retry starts clean: forget the failures these rows hit last time. */
        for (const e of entries)
          failed.current.delete(`blob:${e.blobId.toLowerCase()}`);
        for (const f of [...failed.current])
          if (!f.startsWith("blob:")) failed.current.delete(f);
        const blobs = [
          ...new Map(
            entries.map((e) => [e.blobId.toLowerCase(), e.blobId]),
          ).values(),
        ];
        for (let i = 0; i < blobs.length; i += BLOB_CONCURRENCY) {
          await Promise.all(
            blobs.slice(i, i + BLOB_CONCURRENCY).map((b) => blob(b)),
          );
          await publish(
            entries.filter((e) =>
              blobs.slice(i, i + BLOB_CONCURRENCY).includes(e.blobId),
            ),
          );
        }
        const first = await publish(entries);
        const needPrints = new Map<string, number>();
        for (const e of entries) {
          const f = first[e.subject]?.print;
          if (f)
            needPrints.set(
              f.indexId,
              Math.min(needPrints.get(f.indexId) ?? Infinity, f.ts),
            );
        }
        for (const [id, ts] of needPrints) {
          try {
            await printsTo(id, ts);
          } catch {
            failed.current.add(`prints:${id}`); // drawn as "could not read", never as a mismatch
          }
        }
        for (const e of entries) {
          const d = first[e.subject]?.decision;
          if (d) await spentAt(d.wallet, d.block);
        }
        await publish(entries);
      });
      return queue.current;
    },
    [blob, printsTo, publish, spentAt],
  );

  /** Flip one byte of the fetched copy for this subject, or put it back. */
  const toggleForge = useCallback(
    (e: Entry) => {
      if (forged.current.has(e.subject)) forged.current.delete(e.subject);
      else forged.current.add(e.subject);
      void publish([e]);
    },
    [publish],
  );

  // The newest fixings and every payment are checked without being asked.
  useEffect(() => {
    if (s.phase !== "ready") return;
    const auto = [
      ...s.payments,
      ...s.fixings.slice(0, AUTO_FIXINGS).flatMap((f) => f.entries),
    ];
    void check(auto);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.phase, round]);

  return {
    state: s,
    check,
    toggleForge,
    isForged: (e: Entry) => forged.current.has(e.subject),
    refresh: () => setRound((r) => r + 1),
  };
}
