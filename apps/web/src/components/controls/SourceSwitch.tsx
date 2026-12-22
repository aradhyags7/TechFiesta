/**
 * Top-bar switch between the synthetic fixture (default, needs no server) and
 * the live API through the dev proxy. Not remembered across reloads.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSourceMode } from "@/api/client";
import type { SourceMode } from "@/api/source";
import { switchSource } from "@/api/switchSource";
import { cn } from "@/utils/cn";

const OPTIONS: { mode: SourceMode; label: string }[] = [
  { mode: "fixture", label: "Fixture" },
  { mode: "live", label: "Live API" },
];

export function SourceSwitch() {
  const mode = useSourceMode();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const choose = (m: SourceMode) => {
    setBusy(true);
    void switchSource(m, qc).finally(() => setBusy(false));
  };
  return (
    <fieldset disabled={busy} className="flex items-center rounded border border-border p-0.5">
      <legend className="sr-only">Data source</legend>
      {OPTIONS.map((o) => (
        <label
          key={o.mode}
          className={cn(
            "flex cursor-pointer items-center gap-1 rounded-sm px-2 py-0.5 has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
            mode === o.mode ? "bg-accent/15 font-semibold text-fg" : "text-fg-muted hover:text-fg",
          )}
        >
          <input type="radio" name="data-source" value={o.mode} checked={mode === o.mode} onChange={() => choose(o.mode)} className="sr-only" />
          {/* Shape as well as colour marks the choice. */}
          <span aria-hidden className={cn("size-1.5 rounded-full", mode === o.mode ? "bg-accent" : "border border-fg-muted")} />
          {o.label}
        </label>
      ))}
    </fieldset>
  );
}
