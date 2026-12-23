/** Line drawings for the six steps and six instruments. Decorative layout, drawn with currentColor and the page's copper and sage. */
import type { ReactNode } from "react";

const P = { A: [18, 80], B: [60, 80], C: [102, 44], D: [102, 116], E: [144, 80], F: [184, 80], M: [66, 132] } as const;
type Id = keyof typeof P;
const IDS = Object.keys(P) as Id[];
const LINKS: [Id, Id, number][] = [["A", "B", 5], ["B", "C", 3], ["B", "D", 3], ["C", "E", 3], ["D", "E", 3], ["E", "F", 5], ["B", "M", 1]];
const CU = "var(--copper)";
const SG = "var(--sage)";
const PG = "var(--pg)";

const Ln = ({ a, b, w = 1, dash, color, opacity }: { a: Id; b: Id; w?: number; dash?: string; color?: string; opacity?: number }) => (
  <line x1={P[a][0]} y1={P[a][1]} x2={P[b][0]} y2={P[b][1]} stroke="currentColor" strokeWidth={w} strokeDasharray={dash} style={color ? { color } : undefined} opacity={opacity} />
);
const Nd = ({ k, fill = PG, r = 6 }: { k: Id; fill?: string; r?: number }) => (
  <circle cx={P[k][0]} cy={P[k][1]} r={r} fill={fill} stroke="currentColor" strokeWidth={1.2} />
);
const Svg = ({ label, children }: { label: string; children: ReactNode }) => (
  <svg viewBox="0 0 204 156" role="img" aria-label={label}>{children}</svg>
);
const links = (f: (l: [Id, Id, number], i: number) => ReactNode) => LINKS.map((l, i) => <g key={i}>{f(l, i)}</g>);
const nodes = (f: (k: Id) => ReactNode = (k) => <Nd k={k} />) => IDS.map((k) => <g key={k}>{f(k)}</g>);

const SHAPE: Partial<Record<Id, string>> = {
  B: "M50 70h20l-6 20h-8z",
  C: "M94 36h16v16h-16zM99 41v6h6v-6z",
  D: "M94 108h16v16h-16zM99 113v6h6v-6z",
  E: "M134 90v-7h4v-7h4v-6h5v6h4v7h4v7z",
  F: "M175 90v-20h18v20h-5v-13h-8v13z",
};
const roles = () => nodes((k) => (SHAPE[k] ? <path d={SHAPE[k]} fill={CU} fillRule="evenodd" /> : <Nd k={k} fill={k === "M" ? SG : PG} r={7} />));

const RolesDrawing = () => (
  <Svg label="Accounts replaced by shapes for their suggested roles">
    {links(([a, b]) => <Ln a={a} b={b} />)}
    {roles()}
  </Svg>
);

/** One drawing per step of the line of inquiry. */
export const STEP_DRAWINGS: (() => ReactNode)[] = [
  () => (
    <Svg label="Transactions arriving along a time axis">
      {links(([a, b]) => <Ln a={a} b={b} w={0.8} dash="1 5" />)}
      {nodes()}
      <path d="M8 24h188" stroke="currentColor" />
      {[10, 34, 60, 78, 112, 130, 168].map((x) => <path key={x} d={`M${x} 18v12`} stroke="currentColor" />)}
    </Svg>
  ),
  () => (
    <Svg label="Five accounts outlined as one candidate ring">
      {links(([a, b]) => <Ln a={a} b={b} />)}
      <path d="M44 80C44 40 80 22 110 24S204 44 202 82 150 138 110 138C86 138 82 118 68 104S44 96 44 80z" fill="none" stroke={CU} strokeWidth={1.6} />
      {nodes()}
    </Svg>
  ),
  () => (
    <Svg label="The same accounts with money paths drawn to thickness">
      {links(([a, b, w]) => <Ln a={a} b={b} w={w * 2} color={a === "B" && b === "M" ? undefined : CU} />)}
      {nodes()}
    </Svg>
  ),
  RolesDrawing,
  () => (
    <Svg label="One account removed and its links dashed">
      {links(([a, b]) => (a === "D" || b === "D" ? <Ln a={a} b={b} dash="4 4" /> : <Ln a={a} b={b} w={1.6} />))}
      {nodes((k) => (k === "D" ? <circle cx={102} cy={116} r={8} fill="none" stroke="currentColor" strokeDasharray="3 3" /> : <Nd k={k} />))}
    </Svg>
  ),
  () => (
    <Svg label="A signed report with the case drawing">
      <path d="M46 12h92l24 24v108H46z" fill="none" stroke="currentColor" strokeWidth={1.2} />
      <path d="M138 12v24h24" fill="none" stroke="currentColor" />
      <g transform="translate(58 34) scale(.42)">
        {links(([a, b]) => <Ln a={a} b={b} w={3} />)}
        {roles()}
      </g>
      <path d="M62 108h84M62 118h84M62 128h46" stroke="currentColor" />
      <path d="M124 128l7 7 14-17" fill="none" stroke={CU} strokeWidth={2.6} />
    </Svg>
  ),
];

const T = ({ x, y, children, anchor = "middle" }: { x: number; y: number; children: ReactNode; anchor?: "middle" | "start" }) => (
  <text x={x} y={y} textAnchor={anchor} fontSize={14} fill="currentColor">{children}</text>
);

/** One drawing per field instrument, in the order of content.INSTRUMENTS. */
export const INSTRUMENT_DRAWINGS: (() => ReactNode)[] = [
  () => (
    <Svg label="A money flow that splits in two and merges again">
      <path d="M10 60h40c26 0 26-34 52-34s26 34 52 34h40v36h-40c-26 0-26 34-52 34s-26-34-52-34H10z" fill={CU} />
      <path d="M58 78c22 0 22-34 44-34s22 34 44 34c-22 0-22 34-44 34s-22-34-44-34z" fill={PG} />
      <path d="M10 52v52M194 52v52" stroke="currentColor" strokeWidth={2} />
    </Svg>
  ),
  () => (
    <Svg label="Timeline: began 10:00, detected 10:40">
      <path d="M6 92h192" stroke="currentColor" />
      {Array.from({ length: 17 }, (_, i) => <path key={i} d={`M${6 + i * 12} 92v${i % 4 ? 7 : 14}`} stroke="currentColor" />)}
      <path d="M54 92V40M150 92V40" stroke={CU} strokeWidth={2} />
      <path d="M54 40l9 9-9 9-9-9z" fill="none" stroke={CU} strokeWidth={2} />
      <path d="M150 40l9 9-9 9-9-9z" fill={CU} />
      <T x={54} y={30}>Began</T>
      <T x={150} y={30}>Detected</T>
      <T x={54} y={126}>10:00</T>
      <T x={150} y={126}>10:40</T>
    </Svg>
  ),
  RolesDrawing,
  () => (
    <Svg label="One bystander account ringed for review">
      {links(([a, b]) => <Ln a={a} b={b} opacity={0.45} />)}
      {nodes((k) => (k === "M" ? null : <Nd k={k} />))}
      <circle cx={66} cy={132} r={19} fill="none" stroke={SG} strokeWidth={2} strokeDasharray="5 4" />
      <Nd k="M" fill={SG} r={8} />
      <T x={94} y={142} anchor="start">Review, not blame</T>
    </Svg>
  ),
  () => (
    <Svg label="Baseline network beside the same network without account E">
      {[0, 1].map((j) => (
        <g key={j} transform={`translate(${j * 108} 34) scale(.47)`}>
          {LINKS.filter((l) => !j || !l.includes("E")).map(([a, b], i) => <Ln key={i} a={a} b={b} w={2.4} />)}
          {IDS.map((k) =>
            j && k === "E" ? <circle key={k} cx={144} cy={80} r={11} fill="none" stroke={CU} strokeWidth={3} strokeDasharray="5 5" /> : <Nd key={k} k={k} r={9} />,
          )}
        </g>
      ))}
      <path d="M102 20v112" stroke="currentColor" />
      <T x={46} y={128}>Baseline</T>
      <T x={154} y={128}>Without E</T>
    </Svg>
  ),
  () => (
    <Svg label="Two rings joined by one solid and one dashed link">
      <path d="M70 66h64" stroke={CU} strokeWidth={3} />
      <path d="M66 96h72" stroke="currentColor" strokeDasharray="5 5" />
      <circle cx={42} cy={80} r={33} fill={PG} stroke="currentColor" />
      <circle cx={160} cy={80} r={25} fill={PG} stroke="currentColor" />
      {([[30, 68], [54, 68], [30, 92], [54, 92], [42, 80]] as const).map(([x, y]) => <rect key={`${x}-${y}`} x={x - 4} y={y - 4} width={8} height={8} fill={CU} />)}
      {([[152, 74], [168, 74], [160, 90]] as const).map(([x, y]) => <rect key={`${x}-${y}`} x={x - 4} y={y - 4} width={8} height={8} fill="currentColor" />)}
    </Svg>
  ),
];

/** Key icons for chapter 1. */
export function KeyIcon({ kind }: { kind: "ivory" | "copper" | "bronze" | "sage" | "arc" }) {
  const pin = "M13 5a8 8 0 1 0 .01 0z";
  const core = "M13 4a9 9 0 1 0 .01 0zM13 9a4 4 0 1 0 .01 0z";
  return (
    <svg viewBox="0 0 26 26" aria-hidden="true">
      {kind === "arc" ? (
        <path d="M3 21C6 8 20 8 23 21" fill="none" stroke="var(--copper)" strokeWidth={3} />
      ) : (
        <path d={kind === "ivory" || kind === "sage" ? pin : core} fill={{ ivory: "#f3efe4", copper: "var(--copper)", bronze: "#6a5640", sage: "var(--sage)" }[kind]} fillRule="evenodd" />
      )}
    </svg>
  );
}
