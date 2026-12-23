import { ACCOUNT_ROLES } from "@/api/generated/contracts";
import { useInvestigation, type EncodingMode } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { noRoleStyle, roleStyle } from "@/styles/tokens";
import { cn } from "@/utils/cn";
import { clusterName } from "@/visualization/graph/clusters";

/** The legend always describes exactly the active encoding. `inline` lays it out as a strip that covers nothing. */
export function Legend({ inline = false }: { inline?: boolean }) {
  const mode = useInvestigation((s) => s.mode);
  const setMode = useInvestigation((s) => s.setMode);
  const { color, roleColor, noRoleColor, clusterColor } = useTokens();
  const list = inline ? "flex flex-wrap items-center gap-x-3 gap-y-0.5" : "space-y-0.5";
  const note = cn("text-fg-muted", !inline && "pt-1");
  return (
    <div
      className={cn(
        "flex gap-2 text-[11px]",
        inline ? "flex-wrap items-center gap-x-4 border-t border-border px-3 py-1.5" : "flex-col rounded-md border border-border bg-surface/90 p-2 backdrop-blur",
      )}
    >
      <div className="flex gap-1" role="radiogroup" aria-label="Encoding mode">
        {(["risk", "role", "flow", "cluster"] as EncodingMode[]).map((m) => (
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
        <ul className={list}>
          <Item c={color.risk} t="Supplied score ≥ 0.75" />
          <Item c={color.review} t="Supplied score 0.50–0.75" />
          <Item c={color.accent} t="Supplied score < 0.50" />
          <Item c={color.unknown} t="No score supplied" />
          <li className={note}>Scores are normalized, not probabilities.</li>
        </ul>
      )}
      {mode === "role" && (
        <ul className={list}>
          {ACCOUNT_ROLES.map((r) => (
            <Item key={r} c={roleColor[r]} t={`${roleStyle[r].glyph} ${roleStyle[r].label}`} />
          ))}
          <Item c={noRoleColor} t={`${noRoleStyle.glyph} ${noRoleStyle.label}`} />
        </ul>
      )}
      {mode === "cluster" && (
        <ul className={list}>
          {[0, 1, 2, 3, 4, 5].map((c) => <Item key={c} c={clusterColor(c)} t={`Cluster ${clusterName(c)}`} />)}
          <Item c={clusterColor(undefined)} t="Groups under 3 accounts" />
          <li className={note}>
            A cluster is a group of accounts more connected to each other than to the rest of the loaded graph, found in this browser from the
            transfers. Not a ring, not a score. Cluster A is the largest; in the overview each cluster is drawn as its own disc.
          </li>
        </ul>
      )}
      {mode === "flow" && (
        <ul className={list}>
          <Item c={color.accent} t="Edge has AFCE attributed amount" />
          <Item c={color.border} t="Observed only (dimmed)" />
          <li className={note}>Width = observed amount (bounded scale).</li>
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
