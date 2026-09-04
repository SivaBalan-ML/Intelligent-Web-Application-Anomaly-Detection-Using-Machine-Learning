import { FEATURE_BLOCKS } from "../lib/featureBlocks";
import "./DetectionPipeline.css";

const N_FEATURES = FEATURE_BLOCKS.reduce((n, b) => n + b.fields.length, 0);

interface Stage {
  code: string;
  title: string;
  detail: string;
  /** The one stage that is neither raw input nor the resulting score. */
  isModel?: boolean;
}

/**
 * Every `detail` line below states something the code actually does - the
 * feature count is derived from the real block spec, the band cut-offs are
 * the ones evaluate_detector.py writes, and the label-blindness is enforced
 * in detector/dataset.py. Nothing here is illustrative filler.
 */
const STAGES: Stage[] = [
  {
    code: "01",
    title: "User history",
    detail: "A median and MAD baseline per user, frozen at the point in time the session began.",
  },
  {
    code: "02",
    title: "Current session",
    detail: "Page views, downloads, failed logins, inter-event timing and device context.",
  },
  {
    code: "03",
    title: "Feature deviation",
    detail: `${N_FEATURES} features in ${FEATURE_BLOCKS.length} blocks. Block B carries the robust z-scores against that user's own baseline.`,
  },
  {
    code: "04",
    title: "Isolation Forest",
    detail: "Unsupervised. Trained on the feature matrix alone — scenario labels are never an input.",
    isModel: true,
  },
  {
    code: "05",
    title: "Anomaly score",
    detail: "Calibrated to 0–1, then banded at 0.80 and 0.95 for display.",
  },
];

export function DetectionPipeline({ modelVersion }: { modelVersion?: string | null }) {
  return (
    <ol className="pipeline">
      {STAGES.map((stage, i) => (
        <li
          className={`pipeline__stage ${stage.isModel ? "pipeline__stage--model" : ""}`}
          key={stage.code}
        >
          <div className="pipeline__rail" aria-hidden="true">
            <span className="pipeline__node" />
            {i < STAGES.length - 1 && <span className="pipeline__connector" />}
          </div>
          <div className="pipeline__body">
            <span className="pipeline__code type-mono">{stage.code}</span>
            <h3 className="pipeline__title">{stage.title}</h3>
            <p className="pipeline__detail">{stage.detail}</p>
            {i === STAGES.length - 1 && modelVersion && (
              <span className="pipeline__stamp type-mono">{modelVersion}</span>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
