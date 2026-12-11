"use client";

import { useState } from "react";
import { Ed } from "@/components/Ed";
import { fmtInt } from "@/lib/format";
import type { Rung } from "@/lib/proofCheck";

/* One stored record, proving itself in the reader's browser.

   THE SAME VOCABULARY AS THE FLOAT LADDER (`components/float/Walk.tsx`): a
   sequence of checks and where it stopped. A reader who has walked one
   payment there already knows how to read this.

   THE LAST PRINT RUNG IS DIM ON PURPOSE. A browser does not re-run the
   estimator over a print's trades; the Python verifier does. Drawing that
   rung green would claim a check this page never ran, and leaving it off
   would imply the rungs above were the whole proof. */

function rungClass(r: Rung): string {
  if (r.state === "ok") return "passed";
  if (r.state === "bad") return "blocked";
  return "dim";
}

const short = (h?: string) =>
  h && h.length > 18 ? `${h.slice(0, 10)}…${h.slice(-6)}` : (h ?? "");

function Title({ r, payment }: { r: Rung; payment: boolean }) {
  switch (r.key) {
    case "recorded":
      return <Ed x="Arc recorded it" p="Arc keeps its fingerprint" />;
    case "fetched":
      return <Ed x="Walrus returned the bytes" p="Walrus gave back the file" />;
    case "bytes":
      return (
        <Ed
          x="the bytes are the ones Arc recorded"
          p="the file matches the fingerprint"
        />
      );
    case "names":
      return payment ? (
        <Ed
          x="the record hashes to the payment's commitment"
          p="the record is the one the payment promised"
        />
      ) : (
        <Ed x="the bytes name this print" p="the file is about this hour" />
      );
    case "onchain":
      return payment ? (
        <Ed
          x="the payment carries that hash on Arc"
          p="the payment on Arc names this record"
        />
      ) : (
        <Ed
          x="its numbers are the oracle's, field by field"
          p="its numbers are the ones on Arc"
        />
      );
    default:
      return (
        <Ed
          x="re-run the estimator on its trades"
          p="redo the maths from the raw trades"
        />
      );
  }
}

function Said({ r, payment }: { r: Rung; payment: boolean }) {
  if (r.state === "wait") return <Ed x="reading" p="checking" />;
  if (r.state === "unread") {
    return r.detail === "absent" ? (
      <Ed
        x="Walrus answered that it has no such blob"
        p="Walrus says it does not have this file"
      />
    ) : (
      <Ed
        x="could not read it: open the row again"
        p="could not read it; open the row again"
      />
    );
  }
  if (r.state === "skip") {
    return r.key === "rerun" ? (
      <Ed
        x="not run in a browser: the command below does it"
        p="a browser cannot redo this; the command below can"
      />
    ) : (
      <Ed
        x="not checked: an earlier step failed"
        p="skipped, because an earlier step failed"
      />
    );
  }
  if (r.state === "bad") {
    if (r.key === "fetched")
      return (
        <Ed x="Walrus would not serve it" p="Walrus did not give it back" />
      );
    if (r.key === "bytes") {
      return (
        <>
          <Ed x="DIFFERENT BYTES, sha256" p="a different file, fingerprint" />{" "}
          <span className="mono">{short(r.detail)}</span>
        </>
      );
    }
    if (r.key === "names")
      return (
        <Ed
          x="the bytes are about something else"
          p="the file is about something else"
        />
      );
    return (
      <>
        <Ed x="differs from the chain:" p="does not match the chain:" />{" "}
        <span className="mono">{r.detail ?? ""}</span>
      </>
    );
  }
  // ok: the data that proves it, never more words.
  if (r.key === "fetched") {
    return (
      <>
        <span className="num">{fmtInt(Number(r.detail ?? 0))}</span>{" "}
        <Ed x="bytes" p="bytes" />
      </>
    );
  }
  if (r.key === "onchain" && !payment) {
    return (
      <>
        <span className="num">{r.detail}</span>{" "}
        <Ed
          x="fields identical, none differ"
          p="numbers identical, none differ"
        />
      </>
    );
  }
  if (r.key === "names" && !payment)
    return <span className="mono">{r.detail}</span>;
  if (r.key === "onchain") {
    return (
      <>
        <Ed x="Spent log in block" p="found in block" />{" "}
        <span className="num">{fmtInt(Number(r.detail ?? 0))}</span>
      </>
    );
  }
  return <span className="mono">{short(r.detail)}</span>;
}

export function ProofWalk({
  rungs,
  payment,
  forged,
  onForge,
  rerun,
  blobId,
  blobHref,
  morseRef,
}: {
  rungs: Rung[];
  payment: boolean;
  forged: boolean;
  onForge: () => void;
  rerun: string | null;
  /** The Walrus blob id in full (unpadded base64url), and its aggregator URL. */
  blobId: string;
  blobHref: string;
  /** The Morse entry, e.g. `morse:testnet:acr-proof-of-print/prints/14`;
   *  null until the ledger's logs are read. */
  morseRef: string | null;
}) {
  const [copied, setCopied] = useState(false);
  const [copiedBlob, setCopiedBlob] = useState(false);
  const copyBlob = async () => {
    try {
      await navigator.clipboard.writeText(blobId);
      setCopiedBlob(true);
      setTimeout(() => setCopiedBlob(false), 1_400);
    } catch {
      /* refused clipboard: the id is on screen to select */
    }
  };
  const bad = rungs.find((r) => r.state === "bad") ?? null;
  const waiting = rungs.some((r) => r.state === "wait");
  const unreadable = rungs.some((r) => r.state === "unread");

  const copy = async () => {
    if (!rerun) return;
    try {
      await navigator.clipboard.writeText(rerun);
      setCopied(true);
      setTimeout(() => setCopied(false), 1_400);
    } catch {
      /* refused clipboard: the command is on screen to select */
    }
  };

  return (
    <>
      <div
        aria-label="the checks for this record"
        className="flow flow-rungs"
        role="list"
      >
        {rungs.map((r) => (
          <div
            className="flow-station"
            data-node={`rung-${r.n}`}
            key={r.n}
            role="listitem"
          >
            <div className={`flow-node ${rungClass(r)}`}>
              <div className="rung">
                <span className="rung-no">{r.n}</span>
                <span className="label">
                  <Title payment={payment} r={r} />
                </span>
                <span className="rung-said">
                  <Said payment={payment} r={r} />
                </span>
              </div>
            </div>
            <span aria-hidden className="flow-arrow" />
          </div>
        ))}
      </div>

      <div aria-live="polite" className="flow-log" role="status">
        {waiting ? (
          <Ed x="checking." p="checking." />
        ) : forged && bad ? (
          <Ed
            x="Forged copy: one byte was changed in your browser, and the check caught it at step 3."
            p="We changed one letter of the file in your browser, and step 3 caught it."
          />
        ) : unreadable && !bad ? (
          <Ed
            x="Part of this could not be read, so it is neither proven nor disproven here. Open the row again to retry."
            p="We could not read part of this, so it is not checked yet. Open the row again to retry."
          />
        ) : bad ? (
          <>
            <Ed x="DOES NOT MATCH at step" p="This does not match at step" />{" "}
            <span className="num">{bad.n}</span>
            <Ed
              x=". An altered record stops here."
              p=". A changed record stops here."
            />
          </>
        ) : payment ? (
          <Ed
            x="Everything a browser can check matches: these are the bytes Arc recorded, and the payment committed to exactly this record."
            p="It all matches: this is the file Arc recorded, and the payment promised exactly this record."
          />
        ) : (
          <Ed
            x="Everything a browser can check matches: these are the bytes Arc recorded, and they say what the oracle says."
            p="It all matches: this is the file Arc recorded, and it says what the chain says."
          />
        )}
      </div>

      {/* WHERE THE BYTES LIVE, IN FULL. The table shows a short id; this is the
          one a reader pastes into a Walrus client or looks up in Morse. The
          blob id is what Arc's ledger stores; the Morse entry is what its
          Recorded event names. */}
      <div className="specimen" style={{ marginTop: "var(--s-3)" }}>
        <button className="copy-btn" onClick={copyBlob} type="button">
          {copiedBlob ? <Ed x="copied" p="copied" /> : <Ed x="copy blob id" p="copy file id" />}
        </button>
        <p className="label" style={{ margin: 0 }}>
          <Ed x="Walrus blob id" p="Walrus file id" />
        </p>
        <a
          className="tx-link mono"
          href={blobHref}
          rel="noreferrer"
          style={{ wordBreak: "break-all", paddingRight: "var(--s-8)" }}
          target="_blank"
        >
          {blobId} <span className="ext">↗</span>
        </a>
        <p className="label" style={{ margin: 0, marginTop: "var(--s-2)" }}>
          <Ed x="Morse entry" p="Morse entry" />
        </p>
        <span className="mono" style={{ wordBreak: "break-all" }}>
          {morseRef ?? "…"}
        </span>
      </div>

      <div className="btn-row" style={{ marginTop: "var(--s-3)" }}>
        <button className="btn btn-quiet" onClick={onForge} type="button">
          {forged ? (
            <Ed x="put the real bytes back" p="undo" />
          ) : (
            <Ed x="forge one byte" p="change one letter" />
          )}
        </button>
      </div>

      {rerun ? (
        <div className="specimen" style={{ marginTop: "var(--s-3)" }}>
          <button className="copy-btn" onClick={copy} type="button">
            {copied ? <Ed x="copied" p="copied" /> : <Ed x="copy" p="copy" />}
          </button>
          <pre
            style={{
              margin: 0,
              whiteSpace: "pre-wrap",
              wordBreak: "break-all",
              paddingRight: "var(--s-8)",
            }}
          >
            {rerun}
          </pre>
        </div>
      ) : null}
    </>
  );
}
