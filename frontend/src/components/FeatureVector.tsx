import { FEATURE_BLOCKS } from "../lib/featureBlocks";
import "./FeatureVector.css";

function ZBar({ value }: { value: number }) {
  const clamped = Math.max(-4, Math.min(4, value));
  const pct = (Math.abs(clamped) / 4) * 50;
  const positive = clamped >= 0;
  return (
    <div className="zbar">
      <div className="zbar__axis" />
      <div
        className={`zbar__fill ${positive ? "zbar__fill--pos" : "zbar__fill--neg"}`}
        style={{
          width: `${pct}%`,
          left: positive ? "50%" : `${50 - pct}%`,
        }}
      />
    </div>
  );
}

/** Renders a scored feature vector grouped the way the detector reasons about it: Block A/B/C/D. */
export function FeatureVector({ features }: { features: Record<string, number> }) {
  return (
    <div className="feature-vector">
      {FEATURE_BLOCKS.map((block) => (
        <div className="feature-block" key={block.code}>
          <div className="feature-block__header">
            <span className="feature-block__code">{block.code}</span>
            <div>
              <div className="feature-block__title">{block.title}</div>
              <div className="feature-block__desc">{block.description}</div>
            </div>
          </div>
          <div className="feature-block__rows">
            {block.fields.map((name) => {
              const value = features[name];
              if (value === undefined) return null;
              const isZ = name.startsWith("z_");
              return (
                <div className="feature-row" key={name}>
                  <span className="feature-row__name type-mono">{name}</span>
                  {isZ && <ZBar value={value} />}
                  <span className="feature-row__value type-mono">{value.toFixed(3)}</span>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
