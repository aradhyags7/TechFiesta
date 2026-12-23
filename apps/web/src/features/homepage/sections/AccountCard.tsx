/** The account card. Supplied values only: a missing score reads "Unavailable". */
import { accountById, inr, observed, ringLabel, roleLabel, scoreLabel, tracedOutsideRing, transfersOf } from "../data";

export function AccountCard({ id, onBack }: { id: string; onBack: () => void }) {
  const a = accountById[id];
  return (
    <aside className="sh-card" aria-label={a ? `Account ${id}` : "Background account"} aria-live="polite">
      {a ? (
        <>
          <h3>Account {id}</h3>
          <p>
            {a.ringId
              ? `In ${ringLabel(a.ringId)}${a.caseId ? `, ${a.caseId}` : ""}`
              : a.role === "bystander"
                ? "Not in the candidate ring. Potential bystander, review required"
                : "Not in any candidate ring"}
          </p>
          <dl>
            <dt>Suggested role</dt>
            <dd>{roleLabel(a)}</dd>
            <dt>Supplied score</dt>
            <dd>{scoreLabel(a)}</dd>
            <dt>Observed in</dt>
            <dd>{inr(observed(id, "in"))}</dd>
            <dt>Observed out</dt>
            <dd>{inr(observed(id, "out"))}</dd>
          </dl>
          {tracedOutsideRing(id).map((t) => (
            <p key={t.id} className="sh-note">
              {t.id} ({t.from} to {t.to}, {inr(t.rupees)}) was also traced. Exposure is not involvement.
            </p>
          ))}
          <ul aria-label="Transfers">
            {transfersOf(id).map((t) => (
              <li key={t.id}>
                <span>{t.time}</span>
                <span>{t.to === id ? `from ${t.from}` : `to ${t.to}`}</span>
                <span>{inr(t.rupees)}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <h3>Background account</h3>
          <p>Illustrative context, seeded for this page. It has no score, role or case.</p>
        </>
      )}
      <button type="button" onClick={onBack}>Back to the whole network</button>
    </aside>
  );
}
