import { insights } from "../api/insights";
import { useAsync } from "../hooks/useAsync";
import { Bars, Histogram } from "../components/charts";
import { Details } from "../components/Level";
import { EmptyBlock, ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatCount, formatPercent, titleCase } from "../lib/format";
import { personType } from "../lib/plain";

const STEPS = [
  ["It remembers", "For each person it learns what they usually do: how long they stay, how many pages they open and when they come."],
  ["It compares", "For every visit it checks how different it is from that person’s usual."],
  ["It gives a mark", "A method called Isolation Forest finds the visits that stand apart from the rest."],
];

export function Detection() {
  const result = useAsync(() => insights.scores(), []);

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">How it works</h1>
          <p className="page-header__subtitle">
            Think of a teacher who notices when a quiet student suddenly acts very differently.
          </p>
        </div>
      </header>

      <ol className="steps grid grid--thirds">
        {STEPS.map(([title, text], i) => (
          <li key={title} className="panel">
            <span className="steps__number">{i + 1}</span>
            <div><h2>{title}</h2><p>{text}</p></div>
          </li>
        ))}
      </ol>

      {result.loading && <LoadingBlock label="Loading" />}
      {result.error && <ErrorBlock message={result.error} />}
      {result.data && !result.data.stats && <EmptyBlock message="No visits have been checked yet." />}

      {result.data?.stats && (
        <>
          <section className="panel">
            <div className="panel__header"><h2 className="panel__title">Most visits are normal</h2></div>
            <div className="panel__body">
              <Histogram bins={result.data.histogram} cuts={result.data.cuts} />
              <p className="callout">
                A taller bar means more visits. Visits further to the right are stranger. The yellow and
                orange bars are the ones marked strange, about 1 visit in every 5.
              </p>
            </div>
          </section>

          <section className="panel">
            <div className="panel__header">
              <h2 className="panel__title">A weakness you should know</h2>
              <span className="panel__note">How many visits get marked strange</span>
            </div>
            <div className="panel__body">
              <Bars max={1} data={result.data.personas.map((p) => ({
                label: personType(p.persona),
                value: p.flagged_share,
                text: formatPercent(p.flagged_share),
                tone: "slight",
              }))} />
              <p className="callout">
                Some kinds of user get marked much more often than others, even for ordinary visits.
                So always look before you decide.
              </p>
            </div>
          </section>

          <Details title="Show statistics (for your teacher)">
            <div className="metric-row">
              {([
                ["Mean raw score", result.data.stats.mean],
                ["Median", result.data.stats.median],
                ["Standard deviation", result.data.stats.std],
                ["90th percentile", result.data.stats.p90],
                ["95th percentile", result.data.stats.p95],
              ] as [string, number][]).map(([label, value]) => (
                <div className="metric" key={label}>
                  <span className="metric__value">{value.toFixed(3)}</span>
                  <span className="type-label">{label}</span>
                </div>
              ))}
            </div>
            <section className="panel">
              <div className="panel__body panel__body--flush scroll-x">
                <table className="table">
                  <thead>
                    <tr>
                      <th>User type</th><th className="num">Sessions</th><th className="num">Median rank</th>
                      <th className="num">90th pct rank</th><th className="num">At 0.80+</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.data.personas.map((p) => (
                      <tr key={p.persona}>
                        <td>{titleCase(p.persona)}</td>
                        <td className="num">{formatCount(p.sessions)}</td>
                        <td className="num">{p.median.toFixed(3)}</td>
                        <td className="num">{p.p90.toFixed(3)}</td>
                        <td className="num">{formatPercent(p.flagged_share)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </Details>
        </>
      )}
    </div>
  );
}
