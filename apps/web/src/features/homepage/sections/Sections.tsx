/** The homepage's text sections, in page order. */
import { Link } from "react-router";
import { forwardRef } from "react";
import { ACCOUNT_BUTTONS, COPY, HILL_LABEL, INSTRUMENTS, STEPS, type HillId } from "../content";
import { INSTRUMENT_DRAWINGS, KeyIcon, STEP_DRAWINGS } from "./drawings";

const scrollTo = (id: string) => {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: reduce ? "auto" : "smooth" });
};

export function Nav() {
  return (
    <header className="sh-nav sh-pad">
      <strong>STRATUM</strong>
      <span className="sh-tag">Synthetic demo data</span>
      <nav aria-label="Homepage sections" style={{ display: "contents" }}>
        <button type="button" className="sh-m" onClick={() => scrollTo("sh-network")}>Network</button>
        <button type="button" className="sh-m" onClick={() => scrollTo("sh-method")}>Method</button>
        <button type="button" className="sh-m" onClick={() => scrollTo("sh-instruments")}>Instruments</button>
        <Link to="/command-center">Open workstation</Link>
      </nav>
    </header>
  );
}

export function Hero() {
  return (
    <section className="sh-hero sh-pad" aria-labelledby="sh-title">
      <div className="sh-head">
        <h1 id="sh-title">{COPY.h1}</h1>
        <p className="sh-tagline">{COPY.tagline}</p>
        <p className="sh-sub">{COPY.subtitle}</p>
      </div>
      <div className="sh-cap">
        <p className="sh-tag-m">Synthetic demo data</p>
        <p>{COPY.lead}</p>
        <Link className="sh-btn sh-go" to="/command-center">Open the workstation</Link>
      </div>
    </section>
  );
}

export type Focus = "" | HillId | `g${number}`;

interface ChaptersProps {
  focus: Focus;
  selected: string | null;
  onFocus: (f: Focus) => void;
  onChoose: (id: string) => void;
}

export const Chapters = forwardRef<HTMLDivElement, ChaptersProps>(function Chapters({ focus, selected, onFocus, onChoose }, ref) {
  return (
    <div id="sh-network" ref={ref}>
      {COPY.chapters.map((c, i) => (
        <section key={c.title} className={`sh-ch sh-pad${i % 2 ? " right" : ""}`} data-chapter={i + 1} aria-labelledby={`sh-ch-${i}`}>
          <div>
            <h2 id={`sh-ch-${i}`}>{c.title}</h2>
            <p>{c.body}</p>
            {"more" in c && c.more && <p>{c.more}</p>}
            {"key" in c && c.key && (
              <ul className="sh-key">
                {c.key.map((k) => (
                  <li key={k.label}>
                    <KeyIcon kind={k.kind} />
                    {k.label}
                  </li>
                ))}
              </ul>
            )}
            {i === 3 && (
              <>
                <div className="sh-pick" role="group" aria-label="Communities">
                  {(["", "c1", "c2", "x"] as Focus[]).map((f) => (
                    <button key={f || "all"} type="button" aria-pressed={focus === f} onClick={() => onFocus(f)}>
                      {f ? HILL_LABEL[f as HillId] : "Whole network"}
                    </button>
                  ))}
                </div>
                <div className="sh-pick accounts" role="group" aria-label="Accounts">
                  {ACCOUNT_BUTTONS.map((id) => (
                    <button key={id} type="button" aria-label={`Account ${id}`} aria-pressed={selected === id} onClick={() => onChoose(id)}>
                      {id}
                    </button>
                  ))}
                </div>
                <p className="sh-cap" style={{ marginTop: 14 }}>{COPY.dataNote}</p>
              </>
            )}
          </div>
        </section>
      ))}
    </div>
  );
});

/** Terrain profile behind the six steps. */
const Profile = () => (
  <svg className="sh-prof" viewBox="0 0 1200 150" preserveAspectRatio="none" aria-hidden="true">
    <path d="M0 150V118h90V96h80V74h130V52h90V30h120V14h150V36h90V58h70V80h110V62h80V44h140V70h60V98h90V150z" fill="#363d36" />
  </svg>
);

export function Inquiry() {
  return (
    <section id="sh-method" className="sh-proc sh-solid sh-dark sh-pad" aria-labelledby="sh-method-title">
      <h2 id="sh-method-title">{COPY.inquiry}</h2>
      <Profile />
      <ol className="sh-steps">
        {STEPS.map(([title, body, where], i) => (
          <li key={title}>
            {STEP_DRAWINGS[i]?.()}
            <h3>{title}</h3>
            <p>{body}</p>
            <small>{where}</small>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Instruments() {
  return (
    <section id="sh-instruments" className="sh-capsec sh-solid sh-light sh-pad" aria-labelledby="sh-instruments-title">
      <h2 id="sh-instruments-title">{COPY.instruments}</h2>
      <ul className="sh-caps">
        {INSTRUMENTS.map(([name, body], i) => (
          <li key={name}>
            <figure>{INSTRUMENT_DRAWINGS[i]?.()}</figure>
            <h3>{name}</h3>
            <p>{body}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

export const BreakGround = forwardRef<HTMLElement>(function BreakGround(_, ref) {
  return (
    <section id="sh-end" ref={ref} className="sh-end sh-pad" aria-labelledby="sh-end-title">
      <div>
        <h2 id="sh-end-title">{COPY.end}</h2>
        <Link className="sh-btn sh-go" to="/command-center">Open the workstation</Link>
      </div>
      <footer className="sh-foot sh-pad">
        {COPY.footer.map((f) => <span key={f}>{f}</span>)}
      </footer>
    </section>
  );
});
