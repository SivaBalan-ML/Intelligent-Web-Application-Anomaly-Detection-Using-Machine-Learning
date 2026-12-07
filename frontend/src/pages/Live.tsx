import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Band } from "../api/types";
import { useAsync } from "../hooks/useAsync";
import { useLiveVisitors, type Arrival } from "../hooks/useLiveVisitors";
import { Gauge } from "../components/Gauge";
import { LevelTag } from "../components/Level";
import { LoadingBlock } from "../components/StateBlock";
import { formatCount } from "../lib/format";
import { LEVELS, NO_CLEAR_REASON, TRICK_NAMES, outOf100, personName, personType, reasons } from "../lib/plain";

const SLOTS = 40;
const ANSWERS: { band: Band; label: string }[] = [
  { band: "NORMAL", label: "Normal visits" },
  { band: "SLIGHTLY_UNUSUAL", label: "A bit strange" },
  { band: "HIGHLY_UNUSUAL", label: "Very strange" },
];

const whyOf = (v: Arrival) => reasons(v.comparison, v.features);
const shortLine = (v: Arrival) =>
  v.band === "NORMAL" ? "Behaving as usual." : (whyOf(v)[0] ?? NO_CLEAR_REASON);

function Counter({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className={`metric counter${tone ? ` answer answer--${tone}` : ""}`}>
      {/* the key restarts the little "pop" every time the number changes */}
      <span key={value} className="answer__number counter__value">{value}</span>
      <span className="type-label">{label}</span>
    </div>
  );
}

function Secret({ visitor }: { visitor: Arrival }) {
  const told = visitor.staged.map((s) => TRICK_NAMES[s] ?? s).join(" and ");
  const strange = visitor.band !== "NORMAL";
  return (
    <p className="secret">
      <strong>The secret (the computer was not told):</strong>{" "}
      {told
        ? `this practice visitor was asked to ${told}. ${strange ? "The computer noticed." : "The computer missed it."}`
        : `nothing odd was asked of this visitor. ${strange ? "So this may be a false alarm." : "The computer agrees."}`}
    </p>
  );
}

function Spotlight({ visitor }: { visitor: Arrival }) {
  const why = whyOf(visitor);
  return (
    <div key={visitor.key} className="spotlight">
      <h3>{personName(visitor.username)}</h3>
      <p className="panel__note">
        {personType(visitor.persona)} · {visitor.activity_count} actions · arrived {visitor.arrived}
      </p>
      <Gauge score={visitor.anomaly_score} band={visitor.band} />
      {visitor.band !== "NORMAL" && (
        <ul className="reasons">
          {(why.length ? why.slice(0, 4) : [NO_CLEAR_REASON]).map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      <Secret visitor={visitor} />
    </div>
  );
}

export function Live() {
  const [paused, setPaused] = useState(false);
  const [pinned, setPinned] = useState<Arrival | null>(null);
  const { visitors, checked, slight, high, error } = useLiveVisitors(paused);
  const summary = useAsync(() => api.summary(), []);
  const shown = pinned ?? visitors.find((v) => v.band !== "NORMAL") ?? visitors[0];

  return (
    <div>
      <header className="page-header">
        <div>
          <span className={`onair${paused ? " onair--off" : ""}`}>{paused ? "Paused" : "Live"}</span>
          <h1 className="page-header__title">Watching the website right now</h1>
          <p className="page-header__subtitle">
            A practice visitor arrives every few seconds and is checked on the spot. The visitors are
            made up; the checking is done by the real detector.
          </p>
        </div>
        <button className="button page-header__aside" onClick={() => setPaused((p) => !p)}>
          {paused ? "▶ Start watching" : "❚❚ Pause"}
        </button>
      </header>

      {error && <p className="secret" role="alert">{error}</p>}

      <div className="grid counters">
        <Counter label="Checked while you watched" value={checked} />
        <Counter label="A bit strange" value={slight} tone="slight" />
        <Counter label="Very strange" value={high} tone="high" />
      </div>

      <section className="panel">
        <div className="panel__header">
          <h2 className="panel__title">Heartbeat of the website</h2>
          <span className="panel__note">One bar per visitor. Taller and redder means stranger. Tap a bar.</span>
        </div>
        <div className="panel__body">
          <div className="pulse">
            {Array.from({ length: SLOTS }, (_, i) => {
              const v = visitors[SLOTS - 1 - i];
              return v ? (
                <button
                  key={v.key}
                  className={`pulse__bar pulse__bar--${LEVELS[v.band].tone}`}
                  style={{ height: `${8 + v.anomaly_score * 92}%` }}
                  aria-label={`${personName(v.username)}: ${LEVELS[v.band].word}`}
                  title={`${personName(v.username)} · ${LEVELS[v.band].word} · ${outOf100(v.anomaly_score)}`}
                  onClick={() => setPinned(v)}
                />
              ) : (
                <span key={`empty-${i}`} className="pulse__empty" />
              );
            })}
          </div>
        </div>
      </section>

      <div className="grid grid--halves live">
        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">Arriving now</h2>
            <span className="panel__note">Tap a visitor to look closer</span>
          </div>
          <div className="panel__body">
            {visitors.length === 0 && <LoadingBlock label="Waiting for the first visitor" />}
            <ul className="feed">
              {visitors.slice(0, 7).map((v) => (
                <li key={v.key}>
                  <button
                    className={`feed__item feed__item--${LEVELS[v.band].tone}`}
                    aria-pressed={shown?.key === v.key}
                    onClick={() => setPinned(v)}
                  >
                    <span className="feed__who">
                      <strong>{personName(v.username)}</strong>
                      <LevelTag band={v.band} />
                    </span>
                    <span className="feed__why">{shortLine(v)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">Looking closer</h2>
            {pinned ? (
              <button className="chip" onClick={() => setPinned(null)}>Follow the live ones</button>
            ) : (
              <span className="panel__note">Newest strange visitor</span>
            )}
          </div>
          <div className="panel__body">
            {shown ? <Spotlight visitor={shown} /> : <p className="panel__note">Nobody has arrived yet.</p>}
          </div>
        </section>
      </div>

      <section className="panel dare">
        <div>
          <h2>Want real clicks?</h2>
          <p>Buy shoes in our Solewise store as one of our users and watch yourself being checked.</p>
        </div>
        <Link to="/shop-watch" className="button">Go to the shop →</Link>
      </section>

      <section className="panel dare">
        <div>
          <h2>Can you trick the computer?</h2>
          <p>Pretend to be a user, do something sneaky and watch the needle move.</p>
        </div>
        <Link to="/try" className="button">Try it yourself →</Link>
      </section>

      {summary.data && (
        <>
          <h2 className="section-title">Visits already saved from the past weeks</h2>
          <div className="grid answers">
            {ANSWERS.map((a) => (
              <Link
                key={a.band}
                to={`/anomalies?level=${a.band}`}
                className={`metric answer answer--${LEVELS[a.band].tone}`}
              >
                <span className="answer__number">{formatCount(summary.data!.band_counts[a.band] ?? 0)}</span>
                <span className="answer__word">{a.label}</span>
                <span className="answer__go">Tap to see them →</span>
              </Link>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
