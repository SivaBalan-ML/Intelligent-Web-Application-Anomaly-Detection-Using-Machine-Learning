import { useState } from "react";
import { live, type PracticePerson, type TryResult } from "../api/live";
import { useAsync } from "../hooks/useAsync";
import { Gauge } from "../components/Gauge";
import { ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { LEVELS, NO_CLEAR_REASON, eventText, outOf100, personName, personType, reasons } from "../lib/plain";

const MAX = 40;
const TRICKS = [
  ["wrong_password", "Guess the password", "8 wrong tries"],
  ["many_downloads", "Grab lots of files", "15 downloads in a row"],
  ["big_file", "Take the big backup", "One 240 MB file"],
  ["fast_pages", "Click like a robot", "60 pages in a minute"],
  ["admin", "Sneak into admin", "Pages that are not allowed"],
  ["long_stay", "Never leave", "4 extra hours"],
];
const FILES = ["q1-report.pdf", "payroll-register.xlsx", "customer-list.csv"];

function Verdict({
  result,
  before,
  changed,
  checking,
}: {
  result: TryResult;
  before: number | null;
  changed: boolean;
  checking: boolean;
}) {
  const why = reasons(result.comparison, result.features);
  const move = before === null ? null : outOf100(result.anomaly_score) - outOf100(before);
  let message = "This is an ordinary visit for this person. Now try something sneaky.";
  if (checking) message = "Checking that move…";
  else if (changed) {
    if (result.band === "HIGHLY_UNUSUAL") message = "Caught! The computer noticed.";
    else if (move !== null && move >= 5) message = `The strangeness jumped up by ${move}.`;
    else if (move !== null && move <= -5) message = `The strangeness went down by ${-move}.`;
    else message = "It hardly moved. One small thing is often not enough, so try adding another.";
  }

  return (
    <>
      <Gauge score={result.anomaly_score} band={result.band} />
      <p
        key={message}
        className={`shout shout--${changed ? LEVELS[result.band].tone : "normal"}`}
        role="status"
      >
        {message}
      </p>
      {changed && why.length > 0 && (
        <>
          <h3 className="mini-title">What the computer sees</h3>
          <ul className="reasons">{why.slice(0, 5).map((r) => <li key={r}>{r}</li>)}</ul>
        </>
      )}
      {changed && why.length === 0 && result.band !== "NORMAL" && <p>{NO_CLEAR_REASON}</p>}
    </>
  );
}

export function TryIt() {
  const people = useAsync(() => live.people(), []);
  const [chosen, setChosen] = useState<PracticePerson | null>(null);
  const [actions, setActions] = useState<string[]>([]);
  const [night, setNight] = useState(false);
  const [newDevice, setNewDevice] = useState(false);
  const [before, setBefore] = useState<number | null>(null);
  const person = chosen ?? people.data?.[0] ?? null;

  const attempt = useAsync<TryResult | null>(
    () => (person ? live.attempt(person.user_id, actions, night, newDevice) : Promise.resolve(null)),
    [person?.user_id, actions, night, newDevice],
  );
  const result = attempt.data && attempt.data.user_id === person?.user_id ? attempt.data : null;

  const changed = actions.length > 0 || night || newDevice;
  const full = actions.length >= MAX;
  // Every move first notes the current score, so the change can be put into words.
  const noteScore = () => setBefore(result?.anomaly_score ?? null);
  const act = (a: string) => {
    noteScore();
    setActions((list) => (list.length < MAX ? [...list, a] : list));
  };
  const flip = (set: (update: (on: boolean) => boolean) => void) => {
    noteScore();
    set((on) => !on);
  };
  const undo = () => {
    noteScore();
    setActions((list) => list.slice(0, -1));
  };
  const startAgain = () => {
    setActions([]);
    setNight(false);
    setNewDevice(false);
    setBefore(null);
  };

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">Can you trick the computer?</h1>
          <p className="page-header__subtitle">
            Pretend to be one of these people. Do something sneaky and watch the needle. Nothing here
            is saved.
          </p>
        </div>
        <button className="button page-header__aside" onClick={startAgain}>↺ Start again</button>
      </header>

      {people.loading && <LoadingBlock label="Finding practice people" />}
      {people.error && <ErrorBlock message={people.error} />}

      {people.data && (
        <div className="chips" role="group" aria-label="Choose who to pretend to be">
          {people.data.map((p) => (
            <button
              key={p.user_id}
              className="chip"
              aria-pressed={person?.user_id === p.user_id}
              onClick={() => {
                startAgain();
                setChosen(p);
              }}
            >
              {personName(p.username)} · {personType(p.persona)}
            </button>
          ))}
        </div>
      )}

      {result && (
        <p className={`stickyscore tag tag--${LEVELS[result.band].tone}`} aria-hidden="true">
          Now: {LEVELS[result.band].word} · {outOf100(result.anomaly_score)} of 100
        </p>
      )}

      <div className="grid grid--halves try">
        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">1. Do something sneaky</h2>
            <span className="panel__note">{actions.length} of {MAX} moves used</span>
          </div>
          <div className="panel__body">
            <div className="tricks">
              {TRICKS.map(([id, title, text]) => {
                const times = actions.filter((a) => a === id).length;
                return (
                  <button key={id} className={`trick${times ? " trick--used" : ""}`} disabled={full} onClick={() => act(id)}>
                    <strong>{title}</strong>
                    <span>{text}</span>
                    {times > 0 && <em>×{times}</em>}
                  </button>
                );
              })}
              <button className={`trick${night ? " trick--used" : ""}`} aria-pressed={night} onClick={() => flip(setNight)}>
                <strong>Come at 3 AM</strong>
                <span>{night ? "On — tap to turn off" : "While everyone sleeps"}</span>
              </button>
              <button className={`trick${newDevice ? " trick--used" : ""}`} aria-pressed={newDevice} onClick={() => flip(setNewDevice)}>
                <strong>Use a new device</strong>
                <span>{newDevice ? "On — tap to turn off" : "One never seen before"}</span>
              </button>
            </div>

            <h3 className="mini-title">Or just click around the website</h3>
            <div className="portal">
              <div className="portal__bar"><i /><i /><i /><span>Document Portal</span></div>
              <div className="portal__body">
                {result?.pages.map((p) => (
                  <button key={p} disabled={full} onClick={() => act(`page:${p}`)}>{p}</button>
                ))}
                {FILES.map((f) => (
                  <button key={f} className="portal__file" disabled={full} onClick={() => act(`file:${f}`)}>↓ {f}</button>
                ))}
              </div>
            </div>

            <button className="chip" disabled={actions.length === 0} onClick={undo}>
              Undo last move
            </button>
            {night && person?.persona === "night_shift" && (
              <p className="secret">
                This person works at night, so 3 AM is normal for them. That is why everyone is
                compared with their own habits.
              </p>
            )}
          </div>
        </section>

        <section className="panel try__watch">
          <div className="panel__header">
            <h2 className="panel__title">2. Watch the detector</h2>
            <span className="panel__note">{attempt.loading ? "Checking…" : "Checked just now"}</span>
          </div>
          <div className="panel__body">
            {attempt.error && <ErrorBlock message={attempt.error} />}
            {!result && !attempt.error && <LoadingBlock label="Setting up the visit" />}
            {result && (
              <>
                <Verdict result={result} before={before} changed={changed} checking={attempt.loading} />
                <h3 className="mini-title">
                  This visit so far: {result.activity_count} actions in {Math.round(result.duration_min)} minutes
                </h3>
                <ol className="log">
                  {result.events
                    // logging out always comes last, so it would hide the newest move
                    .filter((e) => e.type !== "LOGOUT")
                    .map((e, i) => ({ ...e, i }))
                    .slice(-8)
                    .reverse()
                    .map((e) => (
                      <li key={`${e.i}-${e.type}-${e.target}`} className={e.added ? "log__added" : ""}>
                        <span>minute {Math.floor(e.minute)}</span>
                        {eventText(e.type, e.target)}
                      </li>
                    ))}
                </ol>
              </>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
