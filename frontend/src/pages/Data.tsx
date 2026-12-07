import { insights } from "../api/insights";
import { useAsync } from "../hooks/useAsync";
import { AreaChart, Bars } from "../components/charts";
import { CountUp } from "../components/CountUp";
import { Details } from "../components/Level";
import { ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatCount, titleCase } from "../lib/format";
import { personType } from "../lib/plain";

const num = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });

const DID: Record<string, string> = {
  PAGE_VIEW: "Opened a page",
  DOWNLOAD: "Downloaded a file",
  LOGIN_SUCCESS: "Logged in",
  LOGOUT: "Logged out",
  LOGIN_FAILED: "Typed a wrong password",
  DEVICE_CHANGE: "Switched device",
};

export function Data() {
  const result = useAsync(() => insights.data(), []);
  const header = (
    <header className="page-header">
      <div>
        <h1 className="page-header__title">Our data</h1>
        <p className="page-header__subtitle">
          What we collected. It is made-up practice data, so no real person’s information is used.
        </p>
      </div>
    </header>
  );

  if (result.loading) return <div>{header}<LoadingBlock label="Loading the data" /></div>;
  if (result.error || !result.data) return <div>{header}<ErrorBlock message={result.error ?? "No data"} /></div>;
  const d = result.data;
  const totals: [string, number][] = [
    ["People", d.personas.reduce((n, p) => n + p.users, 0)],
    ["Visits", d.personas.reduce((n, p) => n + p.sessions, 0)],
    ["Clicks and actions", d.activity_types.reduce((n, a) => n + a.count, 0)],
    ["Days watched", d.daily_activity.length],
  ];
  const passed = d.checks.filter((c) => c.failed === 0).length;

  return (
    <div>
      {header}
      <div className="metric-row">
        {totals.map(([label, value]) => (
          <div className="metric" key={label}>
            <span className="metric__value"><CountUp value={value} format={formatCount} /></span>
            <span className="type-label">{label}</span>
          </div>
        ))}
      </div>

      <section className="panel">
        <div className="panel__header">
          <h2 className="panel__title">How busy the website was each day</h2>
          <span className="panel__note">The dips are weekends, or a day that is not over yet</span>
        </div>
        <div className="panel__body">
          <AreaChart unit="actions" points={d.daily_activity.map((x) => ({ label: x.date, value: x.count }))} />
        </div>
      </section>

      <div className="grid grid--halves">
        <section className="panel">
          <div className="panel__header"><h2 className="panel__title">What people did</h2></div>
          <div className="panel__body">
            <Bars data={d.activity_types.map((a) => ({
              label: DID[a.type] ?? titleCase(a.type.toLowerCase()),
              value: a.count,
            }))} />
          </div>
        </section>
        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">People are different</h2>
            <span className="panel__note">Average actions in one visit</span>
          </div>
          <div className="panel__body">
            <Bars data={d.personas.map((p) => ({
              label: personType(p.persona),
              value: p.mean_actions,
              text: String(Math.round(p.mean_actions)),
            }))} />
            <p className="callout">
              One rule for everybody would be unfair. So each person is compared with their own habits.
            </p>
          </div>
        </section>
      </div>

      <section className={`panel verdict verdict--${passed === d.checks.length ? "normal" : "high"}`}>
        <div className="panel__body">
          <h2>{passed} of {d.checks.length} data checks passed</h2>
          <p>We look for mistakes in the data before using it.</p>
        </div>
      </section>

      <Details title="Show the checks and all 32 features (for your teacher)">
        <section className="panel">
          <div className="panel__body panel__body--flush scroll-x">
            <table className="table">
              <thead>
                <tr><th>Check</th><th className="num">Records checked</th><th className="num">Failed</th></tr>
              </thead>
              <tbody>
                {d.checks.map((c) => (
                  <tr key={c.name}>
                    <td>{c.name}</td>
                    <td className="num">{formatCount(c.checked)}</td>
                    <td className="num">{formatCount(c.failed)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="panel">
          <div className="panel__body panel__body--flush scroll-x">
            <table className="table">
              <thead>
                <tr>
                  <th>Feature</th><th>Group</th><th className="num">Mean</th><th className="num">Median</th>
                  <th className="num">Std dev</th><th className="num">Min</th><th className="num">Max</th>
                </tr>
              </thead>
              <tbody>
                {d.features.map((f) => (
                  <tr key={f.name}>
                    <td className="type-mono">{f.name}</td>
                    <td>{f.group}</td>
                    <td className="num">{num(f.mean)}</td>
                    <td className="num">{num(f.median)}</td>
                    <td className="num">{num(f.std)}</td>
                    <td className="num">{num(f.min)}</td>
                    <td className="num">{num(f.max)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </Details>
    </div>
  );
}
