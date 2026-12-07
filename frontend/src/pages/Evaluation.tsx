import { insights } from "../api/insights";
import { useAsync } from "../hooks/useAsync";
import { Bars, RocChart } from "../components/charts";
import { Details } from "../components/Level";
import { EmptyBlock, ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatCount, formatPercent } from "../lib/format";
import { CASE_NAMES, outOf100 } from "../lib/plain";

type Case = { code: string; name: string; mean_percentile: number };

const caseBars = (cases: Case[], tone: "data" | "high") =>
  cases.map((c) => ({
    label: CASE_NAMES[c.code] ?? c.name,
    value: c.mean_percentile,
    text: `${outOf100(c.mean_percentile)} of 100`,
    tone,
  }));

export function Evaluation() {
  const result = useAsync(() => insights.evaluation(), []);
  const e = result.data;
  const hundred = e?.top_k?.find((k) => k.k === 100) ?? e?.top_k?.[0];

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">Is it right?</h1>
          <p className="page-header__subtitle">
            To test it, we secretly added strange visits to the data. The computer was not told which
            ones they were. Then we checked how many it found.
          </p>
        </div>
      </header>

      {result.loading && <LoadingBlock label="Checking the test" />}
      {result.error && <ErrorBlock message={result.error} />}
      {e && !e.available && <EmptyBlock message="The test needs checked visits and hidden test visits." />}

      {e?.available && hundred && (
        <>
          <section className="panel verdict verdict--slight">
            <div className="panel__body">
              <h2>
                In the {hundred.k} strangest visits, {Math.round(hundred.precision * hundred.k)} were
                ones we had hidden.
              </h2>
              <p>
                We hid {formatCount(e.labelled)} strange visits among {formatCount(e.total)}. The
                computer finds many of them, but it misses some and also raises false alarms.
              </p>
            </div>
          </section>

          <div className="grid grid--halves">
            <section className="panel">
              <div className="panel__header">
                <h2 className="panel__title">What it catches best</h2>
                <span className="panel__note">Strangeness mark out of 100</span>
              </div>
              <div className="panel__body"><Bars max={1} data={caseBars(e.cases!.slice(0, 5), "data")} /></div>
            </section>
            <section className="panel">
              <div className="panel__header">
                <h2 className="panel__title">What it often misses</h2>
                <span className="panel__note">A lower mark is easier to miss</span>
              </div>
              <div className="panel__body">
                <Bars max={1} data={caseBars(e.cases!.slice(-5).reverse(), "high")} />
              </div>
            </section>
          </div>

          <Details title="Show scores and charts (for your teacher)">
            <div className="metric-row">
              <div className="metric">
                <span className="metric__value">{e.roc_auc!.toFixed(3)}</span>
                <span className="type-label">ROC AUC (0.5 is guessing)</span>
              </div>
              <div className="metric">
                <span className="metric__value">{e.average_precision!.toFixed(3)}</span>
                <span className="type-label">Average precision (guessing: {e.base_rate!.toFixed(3)})</span>
              </div>
              <div className="metric">
                <span className="metric__value">
                  {e.cases!.filter((c) => c.mean_percentile >= 0.9).length}/{e.cases!.length}
                </span>
                <span className="type-label">Cases ranked in the top 10% on average</span>
              </div>
            </div>
            <div className="grid grid--halves">
              <section className="panel">
                <div className="panel__header"><h2 className="panel__title">ROC curve</h2></div>
                <div className="panel__body"><RocChart points={e.roc_curve!} /></div>
              </section>
              <section className="panel">
                <div className="panel__body panel__body--flush scroll-x">
                  <table className="table">
                    <thead>
                      <tr><th className="num">Visits reviewed</th><th className="num">Precision</th><th className="num">Recall</th></tr>
                    </thead>
                    <tbody>
                      {e.top_k!.map((k, i) => (
                        <tr key={i}>
                          <td className="num">{k.k}</td>
                          <td className="num">{formatPercent(k.precision)}</td>
                          <td className="num">{formatPercent(k.recall)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
            <section className="panel">
              <div className="panel__header">
                <h2 className="panel__title">All test cases, best detected first</h2>
              </div>
              <div className="panel__body">
                <Bars max={1} data={e.cases!.map((c) => ({
                  label: `${c.code}  ${c.name} (${c.sessions})`,
                  value: c.mean_percentile,
                  text: formatPercent(c.mean_percentile),
                }))} />
              </div>
            </section>
            <p className="callout">
              These results measure injected synthetic cases. They are not a detection rate for real users.
            </p>
          </Details>
        </>
      )}
    </div>
  );
}
