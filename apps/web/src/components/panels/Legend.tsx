import { ACCOUNT_ROLES } from "@/api/generated/contracts";
import { useInvestigation, type EncodingMode } from "@/stores/investigation";
import { color, roleStyle } from "@/styles/tokens";
import { cn } from "@/utils/cn";

/** The legend always describes exactly the active encoding. */
export function Legend() {
  const mode = useInvestigation((s) => s.mode);
  const setMode = useInvestigation((s) => s.setMode);
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border bg-surface/90 p-2 text-[11px] backdrop-blur">
      <div className="flex gap-1" role="radiogroup" aria-label="Encoding mode">
        {(["risk", "role", "flow"] as EncodingMode[]).map((m) => (
          <button
            key={m}
            role="radio"
            aria-checked={mode === m}
            onClick={() => setMode(m)}
            className={cn("rounded px-2 py-0.5 capitalize", mode === m ? "bg-accent/20 text-accent" : "text-fg-muted hover:text-fg")}
          >
            {m}
          </button>
        ))}
      </div>
      {mode === "risk" && (
        <ul className="space-y-0.5">
          <Item c={color.risk} t="Supplied score ≥ 0.75" />
          <Item c={color.review} t="Supplied score 0.50–0.75" />
          <Item c={color.accent} t="Supplied score < 0.50" />
          <Item c={color.unknown} t="No score supplied" />
          <li className="pt-1 text-fg-muted">Scores are normalized, not probabilities.</li>
        </ul>
      )}
      {mode === "role" && (
        <ul className="space-y-0.5">
          {ACCOUNT_ROLES.map((r) => (
            <Item key={r} c={roleStyle[r].color} t={`${roleStyle[r].glyph} ${roleStyle[r].label}`} />
          ))}
        </ul>
      )}
      {mode === "flow" && (
        <ul className="space-y-0.5">
          <Item c={color.accent} t="Edge has AFCE attributed amount" />
          <Item c={color.border} t="Observed only (dimmed)" />
          <li className="pt-1 text-fg-muted">Width = observed amount (bounded scale).</li>
        </ul>
      )}
    </div>
  );
}

function Item({ c, t }: { c: string; t: string }) {
  return (
    <li className="flex items-center gap-1.5">
      <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: c }} />
      <span>{t}</span>
    </li>
  );
}
