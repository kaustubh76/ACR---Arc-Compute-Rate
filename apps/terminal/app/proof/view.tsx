"use client";

import { Fragment, useState } from "react";
import { Ed } from "@/components/Ed";
import { TxLink } from "@/components/chain/TxLink";
import { ProofWalk } from "@/components/proof/ProofWalk";
import { addrUrl } from "@/lib/chain";
import { CHAINS } from "@/lib/chainChoice";
import { fmtInt, fmtPrice, shortAddr } from "@/lib/format";
import {
  blobIdOf,
  blobUrl,
  combine,
  morseShort,
  proven,
  unread,
  type Entry,
  type Rung,
} from "@/lib/proofCheck";
import { PROOF } from "@/lib/proofLedger";
import {
  AUTO_FIXINGS,
  useProof,
  type Fixing,
  type RowCheck,
} from "@/lib/useProof";

/* /proof: every print and every payment, checked by the reader's browser.

   THE NETWORK IS PROOF-OF-PRINT'S, NOT THE READER'S. The masthead's chain
   switch governs every other page; this one always reads the deployment in
   `lib/proofLedger.ts`, and its explorer links say so by taking the explorer
   from that network's profile rather than from `useChain()`. */

const NET = CHAINS.testnet.profile;
const host = (u: string) => {
  try {
    return new URL(u).host;
  } catch {
    return u;
  }
};
const utc = (ts: number) =>
  `${new Date(ts * 1000).toLocaleString("en-GB", {
    timeZone: "UTC",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  })} UTC`;

type Verdict = "match" | "mismatch" | "unread" | "checking" | "unchecked";

function verdictOf(rungs: Rung[] | null, asked: boolean): Verdict {
  if (!rungs) return asked ? "checking" : "unchecked";
  if (rungs.some((r) => r.state === "bad")) return "mismatch";
  if (unread(rungs)) return "unread";
  if (rungs.some((r) => r.state === "wait")) return "checking";
  return proven(rungs) ? "match" : "checking";
}

function VerdictChip({ v }: { v: Verdict }) {
  if (v === "match") {
    return (
      <span className="chip chip-teal">
        <Ed x="matches" p="matches" />
      </span>
    );
  }
  if (v === "mismatch") {
    return (
      <span className="chip chip-breach">
        <Ed x="does not match" p="does not match" />
      </span>
    );
  }
  if (v === "unread") {
    return (
      <span className="chip chip-sim">
        <Ed x="could not read" p="could not read" />
      </span>
    );
  }
  if (v === "checking") {
    return (
      <span className="chip chip-sky">
        <Ed x="checking" p="checking" />
      </span>
    );
  }
  return (
    <span className="muted">
      <Ed x="open to check" p="open to check" />
    </span>
  );
}

/* `.sheet td.mono` wraps on a phone (globals.css, max-width 640px), which is
   right for prose and wrong for a time, a price, an address or an id: those
   never break, and the table scrolls sideways inside `.table-scroll` instead.
   Measured at 375px before this was on every cell: a shortened address broke
   one character per line. */
const KEEP = { whiteSpace: "nowrap" } as const;
/* The open ladder stays in view while its table scrolls sideways: as wide as
   the row on a desktop, as wide as the screen's gutters allow on a phone. */
const PINNED = {
  position: "sticky",
  left: 0,
  width: "min(100%, calc(100vw - 32px))",
} as const;

/** A row that opens like a button, as the float tape's rows do. */
function rowProps(open: boolean, toggle: () => void) {
  return {
    "aria-expanded": open,
    className: "row-link",
    onClick: toggle,
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle();
      }
    },
    role: "button" as const,
    tabIndex: 0,
  };
}

export function ProofView() {
  const { state: s, check, toggleForge, isForged, refresh } = useProof();
  const [open, setOpen] = useState<string | null>(null);
  const [askedAll, setAskedAll] = useState(false);

  const fixRungs = (f: Fixing): Rung[] | null => {
    const got = f.entries
      .map((e) => s.checks[e.subject]?.rungs)
      .filter(Boolean) as Rung[][];
    return got.length === f.entries.length ? combine(got) : null;
  };
  const checks = Object.values(s.checks);
  const checkedN = checks.length;
  const matchN = checks.filter((c: RowCheck) => proven(c.rungs)).length;
  const badN = checks.filter((c: RowCheck) =>
    c.rungs.some((r) => r.state === "bad"),
  ).length;
  const unreadN = checks.filter((c: RowCheck) => unread(c.rungs)).length;
  const unchecked = s.fixings
    .slice(AUTO_FIXINGS)
    .filter((f) => !f.entries.every((e) => s.checks[e.subject]));
  const mb = (unchecked.length * 0.77).toFixed(0);

  const toggle = (key: string, entries: Entry[]) => {
    setOpen((o) => (o === key ? null : key));
    /* Unchecked, or a read failed last time: opening the row (re)checks it. */
    const again = entries.some(
      (e) => !s.checks[e.subject] || unread(s.checks[e.subject].rungs),
    );
    if (again) void check(entries);
  };

  return (
    <>
      <div className="page-head">
        <p className="label">
          <Ed x="ACR Proof of Print" p="Check our numbers" />
        </p>
        <h1 className="display">
          <Ed
            x="Every print, stored where you can check it"
            p="Every number we publish, kept where you can check it"
          />
        </h1>
        <Ed
          as="p"
          className="standfirst"
          x="Each hourly print, and each payment an agent made against one, is stored on Walrus with its hash recorded on Arc. This page fetches both from your browser and checks one against the other."
          p="Every hour's numbers, and every payment made with them, are saved on Walrus with a fingerprint on Arc. Your browser checks they match."
        />
        <p className="muted" style={{ maxWidth: "var(--measure)" }}>
          <Ed
            x="Read by your browser, not our server, from"
            p="Your browser read this itself, from"
          />{" "}
          <span className="mono">{host(NET.rpc)}</span> <Ed x="and" p="and" />{" "}
          <span className="mono">{host(PROOF.aggregator)}</span> · {NET.name} ·{" "}
          <a
            className="tx-link"
            href={addrUrl(PROOF.ledger, NET.explorer)}
            rel="noreferrer"
            target="_blank"
          >
            <Ed x="the ledger" p="the ledger" /> {shortAddr(PROOF.ledger)}{" "}
            <span className="ext">↗</span>
          </a>{" "}
          ·{" "}
          {/* Proof-of-Print's OWN oracle. The masthead's print strip is the
              terminal's main oracle on this chain, a different contract, so a
              reader comparing the two needs to see which one this page reads. */}
          <a
            className="tx-link"
            href={addrUrl(PROOF.oracle, NET.explorer)}
            rel="noreferrer"
            target="_blank"
          >
            <Ed x="its oracle" p="its rate contract" /> {shortAddr(PROOF.oracle)}{" "}
            <span className="ext">↗</span>
          </a>
        </p>
      </div>

      <section className="section">
        <div className="section-head">
          <h2 className="label">
            <Ed x="What your browser checked" p="What your browser checked" />
          </h2>
          <span className="label">
            {s.phase === "reading" ? (
              <span className="chip chip-sky">
                <i aria-hidden className="dot breathe" />
                <Ed x="reading the ledger" p="reading the ledger" />{" "}
                <span className="num">
                  {s.count === null ? "…" : fmtInt(s.count)}
                </span>
              </span>
            ) : s.phase === "unreachable" ? (
              <span className="chip chip-sim">
                <Ed x="chain unreachable" p="cannot reach the chain" />
              </span>
            ) : badN > 0 ? (
              <span className="chip chip-breach">
                <span className="num">{fmtInt(badN)}</span>{" "}
                <Ed x="do not match" p="do not match" />
              </span>
            ) : unreadN > 0 ? (
              <span className="chip chip-sim">
                <span className="num">{fmtInt(unreadN)}</span>{" "}
                <Ed
                  x="could not be read: open to retry"
                  p="could not be read; open to retry"
                />
              </span>
            ) : (
              <span className="chip chip-teal">
                <i aria-hidden className="dot breathe" />
                <span className="num">{fmtInt(matchN)}</span>/
                <span className="num">{fmtInt(checkedN)}</span>{" "}
                <Ed x="checked match" p="checked match" />
              </span>
            )}
          </span>
        </div>

        {s.phase === "unreachable" ? (
          <Ed
            as="p"
            className="muted"
            style={{ maxWidth: "var(--measure)" }}
            x="The chain did not answer, so this page shows nothing rather than an empty ledger, which would mean the opposite. Read again in a moment."
            p="We could not reach the chain, so we show nothing instead of pretending it is empty. Try again in a moment."
          />
        ) : null}
        {s.phase === "unreachable" ? (
          s.reason ? (
            <p className="label mono">{s.reason}</p>
          ) : null
        ) : (
          <p className="muted" style={{ maxWidth: "var(--measure)" }}>
            <Ed x="The ledger holds" p="The ledger holds" />{" "}
            <span className="num">
              {s.count === null ? "…" : fmtInt(s.count)}
            </span>{" "}
            <Ed x="entries; this page read" p="records; this page read" />{" "}
            <span className="num">{fmtInt(s.read)}</span>{" "}
            <Ed x="of them and has checked" p="of them and has checked" />{" "}
            <span className="num">{fmtInt(checkedN)}</span>.{" "}
            {s.phase === "ready" && s.count !== null && s.count !== s.read ? (
              <span className="chip chip-sim">
                <Ed
                  x="some entries did not load: read again"
                  p="some of it did not load: try again"
                />
              </span>
            ) : null}
          </p>
        )}

        <div className="btn-row">
          {s.phase === "ready" && unchecked.length > 0 ? (
            <button
              className="btn"
              disabled={askedAll}
              onClick={() => {
                setAskedAll(true);
                void check(unchecked.flatMap((f) => f.entries));
              }}
              type="button"
            >
              <Ed x="check the other" p="check the other" />{" "}
              <span className="num">{fmtInt(unchecked.length)}</span>{" "}
              <Ed x="fixings" p="hours" /> (≈<span className="num">{mb}</span>{" "}
              MB)
            </button>
          ) : null}
          <button
            className="btn btn-quiet"
            onClick={() => {
              setAskedAll(false);
              setOpen(null);
              refresh();
            }}
            type="button"
          >
            <Ed x="read again" p="check again" />
          </button>
        </div>
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="label">
            <Ed x="Payments" p="Payments" />
          </h2>
          <span className="label">
            <span className="num">{fmtInt(s.payments.length)}</span>
          </span>
        </div>
        <Ed
          as="p"
          className="muted"
          style={{ maxWidth: "var(--measure)" }}
          x="Each payment's PolicyWallet Spent log carries a decisionHash; the record stored on Walrus has to hash to it. The oldest six were made in October and stored here afterwards."
          p="Each payment on Arc carries a fingerprint of the reason it was allowed. The saved reason has to match it."
        />
        {s.payments.length === 0 ? null : (
          <div className="table-scroll">
            <table className="sheet">
              <thead>
                <tr>
                  <th>
                    <Ed x="Paid" p="Paid" />
                  </th>
                  <th>
                    <Ed x="To" p="To" />
                  </th>
                  <th>
                    <Ed x="Wallet" p="From" />
                  </th>
                  <th>
                    <Ed x="Tx" p="Proof" />
                  </th>
                  <th>
                    <Ed x="Stored on Walrus" p="Saved file" />
                  </th>
                  <th>
                    <Ed x="Morse entry" p="Morse entry" />
                  </th>
                  <th>
                    <Ed x="Check" p="Check" />
                  </th>
                </tr>
              </thead>
              <tbody>
                {s.payments.map((e) => {
                  const c = s.checks[e.subject];
                  const d = c?.decision ?? null;
                  const key = e.subject;
                  const isOpen = open === key;
                  return (
                    <Fragment key={key}>
                      <tr {...rowProps(isOpen, () => toggle(key, [e]))}>
                        <td className="mono num" style={KEEP}>
                          <span aria-hidden>{isOpen ? "▾ " : "▸ "}</span>
                          {d ? `${fmtPrice(d.amount)} USDC` : "…"}
                        </td>
                        <td className="mono" style={KEEP}>{d ? shortAddr(d.to) : "…"}</td>
                        <td className="mono" style={KEEP}>
                          {d ? shortAddr(d.wallet) : "…"}
                        </td>
                        <td className="mono" style={KEEP}>
                          {d ? (
                            <TxLink explorer={NET.explorer} txRef={d.tx} />
                          ) : (
                            "…"
                          )}
                        </td>
                        <td className="mono" style={KEEP}>
                          <a
                            className="tx-link"
                            href={blobUrl(e.blobId)}
                            rel="noreferrer"
                            target="_blank"
                          >
                            {blobIdOf(e.blobId).slice(0, 10)}…{" "}
                            <span className="ext">↗</span>
                          </a>
                        </td>
                        <td
                          className="mono"
                          style={KEEP}
                          title={s.morse[e.subject.toLowerCase()] ?? ""}
                        >
                          {morseShort(s.morse[e.subject.toLowerCase()])}
                        </td>
                        <td>
                          <VerdictChip
                            v={verdictOf(c?.rungs ?? null, s.phase === "ready")}
                          />
                        </td>
                      </tr>
                      {isOpen ? (
                        <tr>
                          <td
                            colSpan={7}
                            style={{ textAlign: "left", padding: 0 }}
                          >
                            <div style={PINNED}>
                              {c ? (
                                <ProofWalk
                                  blobHref={blobUrl(e.blobId)}
                                  blobId={blobIdOf(e.blobId)}
                                  morseRef={
                                    s.morse[e.subject.toLowerCase()] ?? null
                                  }
                                  forged={isForged(e)}
                                  onForge={() => toggleForge(e)}
                                  payment
                                  rerun={
                                    d
                                      ? `uv run python scripts/verify_walrus.py decision --hash ${d.decisionHash}`
                                      : null
                                  }
                                  rungs={c.rungs}
                                />
                              ) : (
                                <p className="muted awaiting">
                                  <Ed
                                    x="fetching the record from Walrus."
                                    p="getting the saved file."
                                  />
                                </p>
                              )}
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="section">
        <div className="section-head">
          <h2 className="label">
            <Ed x="Fixings" p="Hourly numbers" />
          </h2>
          <span className="label">
            <span className="num">{fmtInt(s.fixings.length)}</span>
          </span>
        </div>
        <Ed
          as="p"
          className="muted"
          style={{ maxWidth: "var(--measure)" }}
          x="One bundle per fixing holds the trades, the cleaning policy and the three posted prints. The newest six are checked on arrival; open any other row to check it."
          p="One file per hour holds the raw trades and the three numbers we posted. The newest six are checked for you; open a row to check another."
        />
        {s.fixings.length === 0 ? null : (
          <div className="table-scroll">
            <table className="sheet">
              <thead>
                <tr>
                  <th>
                    <Ed x="Fixing" p="Hour" />
                  </th>
                  {PROOF.indices.map((id) => (
                    <th key={id}>{id}</th>
                  ))}
                  <th>
                    <Ed x="Stored on Walrus" p="Saved file" />
                  </th>
                  <th>
                    <Ed x="Morse entry" p="Morse entry" />
                  </th>
                  <th>
                    <Ed x="Check" p="Check" />
                  </th>
                </tr>
              </thead>
              <tbody>
                {s.fixings.map((f) => {
                  const key = f.blobId;
                  const isOpen = open === key;
                  const rungs = fixRungs(f);
                  const facts = f.entries
                    .map((e) => s.checks[e.subject]?.print)
                    .filter(Boolean);
                  const ts = facts[0]?.ts ?? null;
                  const val = (id: string) =>
                    facts.find((p) => p?.indexId === id)?.value;
                  const forged = f.entries.some((e) => isForged(e));
                  /* One blob and one Morse entry per fixing: its three prints
                     are recorded together, so the first subject's ref is all. */
                  const ref = s.morse[f.entries[0].subject.toLowerCase()];
                  return (
                    <Fragment key={key}>
                      <tr {...rowProps(isOpen, () => toggle(key, f.entries))}>
                        <td className="mono" style={KEEP}>
                          <span aria-hidden>{isOpen ? "▾ " : "▸ "}</span>
                          {ts ? (
                            utc(ts)
                          ) : (
                            <span
                              className="muted"
                              title="when Arc recorded it"
                            >
                              {utc(f.recordedAt)}
                            </span>
                          )}
                        </td>
                        {PROOF.indices.map((id) => {
                          const v = val(id);
                          return (
                            <td className="mono num" key={id} style={KEEP}>
                              {v === undefined
                                ? "…"
                                : fmtPrice(Number(v) / 1e18)}
                            </td>
                          );
                        })}
                        <td className="mono" style={KEEP}>
                          <a
                            className="tx-link"
                            href={blobUrl(f.blobId)}
                            rel="noreferrer"
                            target="_blank"
                          >
                            {blobIdOf(f.blobId).slice(0, 10)}…{" "}
                            <span className="ext">↗</span>
                          </a>
                        </td>
                        <td className="mono" style={KEEP} title={ref ?? ""}>
                          {morseShort(ref)}
                        </td>
                        <td>
                          <VerdictChip
                            v={verdictOf(
                              rungs,
                              s.phase === "ready" &&
                                f.entries.some((e) => s.checks[e.subject]),
                            )}
                          />
                        </td>
                      </tr>
                      {isOpen ? (
                        <tr>
                          <td
                            colSpan={PROOF.indices.length + 4}
                            style={{ textAlign: "left", padding: 0 }}
                          >
                            <div style={PINNED}>
                              {rungs ? (
                                <ProofWalk
                                  blobHref={blobUrl(f.blobId)}
                                  blobId={blobIdOf(f.blobId)}
                                  morseRef={ref ?? null}
                                  forged={forged}
                                  onForge={() =>
                                    f.entries.forEach((e) => toggleForge(e))
                                  }
                                  payment={false}
                                  rerun={
                                    ts
                                      ? `uv run python scripts/verify_walrus.py print --index ACR-GPU --ts ${ts}`
                                      : null
                                  }
                                  rungs={rungs}
                                />
                              ) : (
                                <p className="muted awaiting">
                                  <Ed
                                    x="fetching the bundle from Walrus."
                                    p="getting the saved file."
                                  />
                                </p>
                              )}
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <Ed
          as="p"
          className="muted"
          style={{ maxWidth: "var(--measure)", marginTop: "var(--s-3)" }}
          x="To re-run the estimator on every stored fixing, clone the repository and run: uv run python scripts/verify_walrus.py all"
          p="To redo the maths on every saved hour, get the code and run: uv run python scripts/verify_walrus.py all"
        />
      </section>
    </>
  );
}
