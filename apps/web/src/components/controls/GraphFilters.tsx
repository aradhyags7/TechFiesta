/** Filter form for the case graph. Writes to the shared store; what each filter means is in filterGraph.ts. */
import { useId, useState } from "react";
import { ACCOUNT_ROLES } from "@/api/generated/contracts";
import { useInvestigation, type Filters } from "@/stores/investigation";
import { roleStyle } from "@/styles/tokens";
import { cn } from "@/utils/cn";
import { minorDigits, parseMajor } from "@/utils/money";
import type { GraphVM } from "@/visualization/graph/viewModel";

const ROLE_FILTERS = [...ACCOUNT_ROLES, "none"] as const;
const input = "h-7 rounded border border-control bg-surface-2 px-1.5 font-mono text-fg [color-scheme:dark] aria-invalid:border-risk";

/** `graph` is the unfiltered graph: it decides which roles and currencies are offered. */
export function GraphFilters({ graph }: { graph: GraphVM }) {
  const f = useInvestigation((s) => s.filters);
  const setFilters = useInvestigation((s) => s.setFilters);
  const [pickedCurrency, setPickedCurrency] = useState<string | null>(null);

  const currencies = [...new Set(graph.edges.map((e) => e.currency))].sort();
  const currency = f.currency ?? pickedCurrency ?? currencies[0] ?? "INR";
  const present = new Set<string>(graph.nodes.map((n) => n.role ?? "none"));
  const roles = ROLE_FILTERS.filter((r) => present.has(r) || (f.roles && !f.roles.includes(r)));

  const toggleRole = (role: (typeof ROLE_FILTERS)[number]) => {
    const now = f.roles ?? ROLE_FILTERS;
    const next = ROLE_FILTERS.filter((r) => (r === role ? !now.includes(r) : now.includes(r)));
    setFilters({ roles: next.length === ROLE_FILTERS.length ? null : next });
  };
  const toggleKind = (kind: Filters["edgeKinds"][number]) =>
    setFilters({ edgeKinds: f.edgeKinds.includes(kind) ? f.edgeKinds.filter((k) => k !== kind) : [...f.edgeKinds, kind] });
  const setAmount = (limits: Partial<Pick<Filters, "minAmountMinor" | "maxAmountMinor">>) => {
    const next = { minAmountMinor: f.minAmountMinor, maxAmountMinor: f.maxAmountMinor, ...limits };
    setFilters({ ...next, currency: next.minAmountMinor === null && next.maxAmountMinor === null ? null : currency });
  };
  const digits = minorDigits(currency);
  const toMajor = (minor: number | null) => (minor === null ? "" : (minor / 10 ** digits).toFixed(digits));
  const parseScore = (text: string) => (/^(0(\.\d*)?|1(\.0*)?|\.\d+)$/.test(text.trim()) ? Number(text) : null);

  return (
    <form
      aria-label="Graph filters"
      onSubmit={(e) => e.preventDefault()}
      className="flex flex-wrap items-start gap-x-5 gap-y-2 border-b border-border px-3 py-2 text-xs"
    >
      <Group label="Role">
        {roles.map((r) => (
          <Check key={r} checked={!f.roles || f.roles.includes(r)} onChange={() => toggleRole(r)}>
            {r === "none" ? "No role supplied" : `${roleStyle[r].glyph} ${roleStyle[r].label}`}
          </Check>
        ))}
      </Group>
      <Group label="Supplied score">
        <Draft label="Minimum score" value={f.minRisk?.toString() ?? ""} parse={parseScore} onChange={(minRisk) => setFilters({ minRisk })} placeholder="0" className="w-14" />
        <span aria-hidden>to</span>
        <Draft label="Maximum score" value={f.maxRisk?.toString() ?? ""} parse={parseScore} onChange={(maxRisk) => setFilters({ maxRisk })} placeholder="1" className="w-14" />
        <Check checked={f.unscored} onChange={() => setFilters({ unscored: !f.unscored })}>No score supplied</Check>
      </Group>
      <Group label="Time (UTC)">
        <input
          type="datetime-local"
          aria-label="From (UTC)"
          className={input}
          value={f.from?.slice(0, 16) ?? ""}
          onChange={(e) => setFilters({ from: e.target.value ? `${e.target.value.slice(0, 16)}:00Z` : null })}
        />
        <span aria-hidden>to</span>
        <input
          type="datetime-local"
          aria-label="To (UTC)"
          className={input}
          value={f.to?.slice(0, 16) ?? ""}
          onChange={(e) => setFilters({ to: e.target.value ? `${e.target.value.slice(0, 16)}:59Z` : null })}
        />
      </Group>
      <Group label="Observed amount">
        {currencies.length > 1 ? (
          <select
            aria-label="Currency"
            className={input}
            value={currency}
            onChange={(e) => {
              setPickedCurrency(e.target.value);
              // A limit typed for one currency means nothing in another.
              setFilters({ minAmountMinor: null, maxAmountMinor: null, currency: null });
            }}
          >
            {currencies.map((c) => <option key={c}>{c}</option>)}
          </select>
        ) : (
          <span className="font-mono text-fg-muted">{currency}</span>
        )}
        <Draft
          label={`Minimum amount (${currency})`}
          value={toMajor(f.minAmountMinor)}
          parse={(t) => parseMajor(t, currency)}
          onChange={(minAmountMinor) => setAmount({ minAmountMinor })}
          placeholder="any"
          className="w-24"
        />
        <span aria-hidden>to</span>
        <Draft
          label={`Maximum amount (${currency})`}
          value={toMajor(f.maxAmountMinor)}
          parse={(t) => parseMajor(t, currency)}
          onChange={(maxAmountMinor) => setAmount({ maxAmountMinor })}
          placeholder="any"
          className="w-24"
        />
      </Group>
      <Group label="Transfers">
        <Check checked={f.edgeKinds.includes("allocated")} onChange={() => toggleKind("allocated")}>With attributed amount</Check>
        <Check checked={f.edgeKinds.includes("observed")} onChange={() => toggleKind("observed")}>Observed only</Check>
      </Group>
    </form>
  );
}

function Group({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-fg-muted">{label}</legend>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">{children}</div>
    </fieldset>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: () => void; children: React.ReactNode }) {
  return (
    <label className="flex h-7 items-center gap-1 whitespace-nowrap">
      <input type="checkbox" className="accent-accent" checked={checked} onChange={onChange} />
      {children}
    </label>
  );
}

/** Text field for a number. Keeps what is being typed, applies it once it parses, and says so when it does not. */
function Draft({ label, value, parse, onChange, placeholder, className }: {
  label: string;
  value: string;
  parse: (text: string) => number | null;
  onChange: (value: number | null) => void;
  placeholder: string;
  className: string;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const hint = useId();
  const invalid = !!draft?.trim() && parse(draft) === null;
  return (
    <>
      <input
        type="text"
        inputMode="decimal"
        autoComplete="off"
        aria-label={label}
        aria-invalid={invalid}
        aria-describedby={invalid ? hint : undefined}
        placeholder={placeholder}
        className={cn(input, className)}
        value={draft ?? value}
        onChange={(e) => {
          setDraft(e.target.value);
          onChange(parse(e.target.value));
        }}
        onBlur={() => !invalid && setDraft(null)}
      />
      {invalid && <span id={hint} role="alert" className="text-risk">Not a valid value, so no limit is set</span>}
    </>
  );
}
