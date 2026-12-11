/* Streams instantly while the ledger is read. The shapes match what lands: a
   caption, the standfirst, and the two tables' rows. */
export default function Loading() {
  return (
    <div aria-busy="true" aria-label="setting type">
      <div className="skel-caption" />
      <div className="skel skel-line" style={{ maxWidth: 58 * 8, marginTop: "var(--s-3)" }} />
      <div className="skel-gap">
        {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
          <div className="skel skel-line" key={i} style={{ marginTop: "var(--s-3)" }} />
        ))}
      </div>
    </div>
  );
}
