import { insights } from "../api/insights";
import { useAsync } from "../hooks/useAsync";
import { ErrorBlock, LoadingBlock } from "./StateBlock";

const show = (n: number, unit: string) =>
  `${n.toLocaleString("en-US", { maximumFractionDigits: 1 })}${unit ? ` ${unit}` : ""}`;

function verdict(z: number) {
  const size = Math.abs(z);
  if (size < 2) return { text: "Close to usual", tone: "normal" };
  const direction = z > 0 ? "above" : "below";
  return size < 5
    ? { text: `Somewhat ${direction} usual`, tone: "slight" }
    : { text: `Far ${direction} usual`, tone: "high" };
}

/** This visit beside the same user's earlier visits. */
export function WhatChanged({ sessionId }: { sessionId: number }) {
  const result = useAsync(() => insights.comparison(sessionId), [sessionId]);

  if (result.loading) return <LoadingBlock label="Comparing with earlier visits" />;
  if (result.error) return <ErrorBlock message={result.error} />;
  if (!result.data) return null;
  const { earlier_sessions: n, changes } = result.data;

  return (
    <section className="panel">
      <div className="panel__header">
        <h2 className="panel__title">What changed from usual activity</h2>
        <span className="panel__note">
          {n ? `Usual = median of ${n} earlier sessions` : "No earlier sessions for this user"}
        </span>
      </div>
      <div className="panel__body panel__body--flush scroll-x">
        <table className="table">
          <thead>
            <tr>
              <th>Measure</th>
              <th className="num">This visit</th>
              <th className="num">Usual</th>
              <th>Reading</th>
              <th className="num">Robust z</th>
            </tr>
          </thead>
          <tbody>
            {changes.map((c) => {
              const v = verdict(c.z);
              return (
                <tr key={c.measure}>
                  <td>{c.measure}</td>
                  <td className="num">{show(c.current, c.unit)}</td>
                  <td className="num">{c.usual === null ? "—" : show(c.usual, c.unit)}</td>
                  <td>
                    <span className={`tag tag--${v.tone}`}>{v.text}</span>
                  </td>
                  <td className="num">{c.z.toFixed(2)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="panel__body panel__note">
        Robust z is the stored model feature. With little history it leans on what is typical for all
        users, and it is capped at ±20.
      </p>
    </section>
  );
}
