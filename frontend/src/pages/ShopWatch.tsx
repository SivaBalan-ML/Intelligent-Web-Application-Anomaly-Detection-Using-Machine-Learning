import { useState } from "react";
import { shopApi, type ShopVisit, type VisitStatus } from "../api/shop";
import { usePoll } from "../hooks/usePoll";
import { Gauge } from "../components/Gauge";
import { LevelTag } from "../components/Level";
import { LEVELS, NO_CLEAR_REASON, outOf100, personName, personType, reasons } from "../lib/plain";
import { clickText } from "../shop/catalog";

const STATUS: Record<VisitStatus, string> = {
  signing_in: "Trying to sign in",
  shopping: "Shopping now",
  left: "Signed out",
  blocked: "Ended by you",
};

const STEPS = [
  ["Open the shop", "Press the button. Put the shop window beside this one."],
  ["Act as a customer", "Sign in as one of our users and click around. Or try something sneaky."],
  ["Watch here", "Every click shows up here and the needle moves."],
];

const openShop = (
  <a href="/solewise/index.html" target="_blank" rel="noopener" className="button page-header__aside">
    Open the Solewise shop ↗
  </a>
);

function Watching({ visit }: { visit: ShopVisit }) {
  const [busy, setBusy] = useState(false);
  const open = visit.status === "shopping" || visit.status === "signing_in";
  const why = reasons(visit.comparison, visit.features);
  const strange = visit.band !== "NORMAL";

  return (
    <>
      {visit.band === "HIGHLY_UNUSUAL" && open && (
        <div className="alarmbar" role="alert">
          <strong>Alert: this does not look like {personName(visit.username)}.</strong>
          <button
            className="button button--small"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              shopApi.block(visit.id).finally(() => setBusy(false));
            }}
          >
            End this visit
          </button>
        </div>
      )}

      <div className="grid grid--halves try">
        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">{personName(visit.username)}</h2>
            <span className={`tag tag--${open ? "normal" : "slight"}`}>{STATUS[visit.status]}</span>
          </div>
          <div className="panel__body">
            <Gauge score={visit.anomaly_score} band={visit.band} />
            {strange && (
              <>
                <h3 className="mini-title">What the computer sees</h3>
                <ul className="reasons">
                  {(why.length ? why.slice(0, 5) : [NO_CLEAR_REASON]).map((r) => <li key={r}>{r}</li>)}
                </ul>
              </>
            )}
            <h3 className="mini-title">How the mark changed, step by step</h3>
            <div className="pulse pulse--small">
              {visit.scores.map((s, i) => (
                <span
                  key={i}
                  className={`pulse__bar pulse__bar--${s >= 0.95 ? "high" : s >= 0.8 ? "slight" : "normal"}`}
                  style={{ height: `${8 + s * 92}%` }}
                  title={`Stranger than ${outOf100(s)} of 100`}
                />
              ))}
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">What is happening in the shop</h2>
            <span className="panel__note">
              {visit.clicks} clicks · {visit.failed_logins} wrong passwords
            </span>
          </div>
          <div className="panel__body">
            {visit.new_device && <p className="secret">Signed in from a phone never seen before.</p>}
            {visit.events.length === 0 && <p>Signed in. Waiting for the first click…</p>}
            <ol className="log">
              {visit.events
                .map((e, i) => ({ ...e, i }))
                .slice(-12)
                .reverse()
                .map((e) => (
                  <li key={`${e.i}-${e.type}-${e.target}`} className="log__added">
                    <span>minute {Math.floor(e.minute)}</span>
                    {e.label ?? clickText(e.type, e.target)}
                  </li>
                ))}
            </ol>
            <p className="secret">
              <strong>How to read this:</strong> the detector judges whole visits, so this one starts
              with {personName(visit.username)}’s ordinary shopping ({visit.usual_actions} actions)
              already in it. The shop clicks are added on top. The practice clock runs fast: a few
              seconds count as about a minute.
            </p>
          </div>
        </section>
      </div>
    </>
  );
}

export function ShopWatch() {
  const { data, failed } = usePoll(() => shopApi.visits(), 1200);
  const [pinned, setPinned] = useState<number | null>(null);
  const visits = data ?? [];
  const shown = visits.find((v) => v.id === pinned) ?? visits[0];

  return (
    <div>
      <header className="page-header">
        <div>
          <span className={`onair${failed ? " onair--off" : ""}`}>{failed ? "Not connected" : "Live"}</span>
          <h1 className="page-header__title">Watch the Solewise shop</h1>
          <p className="page-header__subtitle">
            A demo shoe store that our users can sign in to. Real clicks, checked as they happen.
          </p>
        </div>
        {openShop}
      </header>

      {visits.length === 0 && (
        <>
          <ol className="steps grid grid--thirds">
            {STEPS.map(([title, text], i) => (
              <li key={title} className="panel">
                <span className="steps__number">{i + 1}</span>
                <div><h2>{title}</h2><p>{text}</p></div>
              </li>
            ))}
          </ol>
          <div className="panel"><div className="panel__body">Nobody is in the shop yet.</div></div>
        </>
      )}

      {visits.length > 1 && (
        <div className="chips" role="group" aria-label="Choose a shop visit">
          {visits.slice(0, 6).map((v) => (
            <button key={v.id} className="chip" aria-pressed={shown?.id === v.id} onClick={() => setPinned(v.id)}>
              {personName(v.username)} · {personType(v.persona)} <LevelTag band={v.band} />
              <span className="sr-only">{LEVELS[v.band].word}</span>
            </button>
          ))}
          {pinned !== null && <button className="chip" onClick={() => setPinned(null)}>Follow the latest</button>}
        </div>
      )}

      {shown && <Watching key={shown.id} visit={shown} />}
    </div>
  );
}
