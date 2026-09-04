"""
Frozen population artifacts.

Two things in the feature layer are fitted from the population as a whole
rather than from a single user:

    * the population baseline  (medians and scales, used as the cold-start
      fallback)
    * the page transition model (used by `transition_rarity`)

Both must be fitted ONCE, from an early warm-up window, and then FROZEN.

Why freezing matters
--------------------
If these were recomputed every time features were rebuilt, then adding new
sessions could change the numbers produced for OLD sessions - because the new
data would enter the fit. That is a genuine information leak: subtler than a
per-user one, because it is global rather than personal, but just as invalid.
A session's features would depend on data recorded after it happened.

Freezing is also what actually happens in production: the population baseline
is part of the trained model bundle. You fit it at training time and every
later prediction uses that same frozen copy.

The artifacts are stored as plain JSON so they can be opened and read in a
text editor during a viva, and so no extra dependency is needed.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import PROJECT_ROOT
from features.baseline import PopulationBaseline
from features.spec import FEATURE_SPEC_VERSION, WARMUP_DAYS
from features.transitions import PageTransitionModel

DEFAULT_ARTIFACT_PATH = PROJECT_ROOT / "artifacts" / "population_baseline.json"


@dataclass
class PopulationArtifacts:
    """Everything fitted from the population, bundled and frozen together."""

    population: PopulationBaseline
    transitions: PageTransitionModel
    warmup_cutoff: datetime
    n_warmup_sessions: int
    feature_spec_version: str = FEATURE_SPEC_VERSION
    fitted_at: datetime | None = None

    # -- serialisation ----------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "feature_spec_version": self.feature_spec_version,
            "fitted_at": (self.fitted_at or datetime.now(timezone.utc)).isoformat(),
            "warmup_cutoff": self.warmup_cutoff.isoformat(),
            "warmup_days": WARMUP_DAYS,
            "n_warmup_sessions": self.n_warmup_sessions,
            "population": {
                "centers": self.population.centers,
                "scales": self.population.scales,
                "n_sessions": self.population.n_sessions,
                "sessions_per_day_center": self.population.sessions_per_day_center,
                "sessions_per_day_scale": self.population.sessions_per_day_scale,
            },
            "transitions": {
                # JSON keys must be strings, so the (from, to) tuple is joined
                # with a character that cannot appear in a URL path.
                "counts": {
                    f"{a}\t{b}": c for (a, b), c in self.transitions._counts.items()
                },
                "from_totals": self.transitions._from_totals,
                "vocabulary": sorted(self.transitions._vocabulary),
                "n_transitions": self.transitions.n_transitions,
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PopulationArtifacts":
        stored = data["population"]
        population = PopulationBaseline(
            centers=stored["centers"],
            scales=stored["scales"],
            n_sessions=stored["n_sessions"],
            sessions_per_day_center=stored["sessions_per_day_center"],
            sessions_per_day_scale=stored["sessions_per_day_scale"],
        )

        transitions = PageTransitionModel()
        raw = data["transitions"]
        transitions._counts = {
            tuple(key.split("\t", 1)): count for key, count in raw["counts"].items()
        }
        transitions._from_totals = raw["from_totals"]
        transitions._vocabulary = set(raw["vocabulary"])
        transitions.n_transitions = raw["n_transitions"]

        return cls(
            population=population,
            transitions=transitions,
            warmup_cutoff=datetime.fromisoformat(data["warmup_cutoff"]),
            n_warmup_sessions=data["n_warmup_sessions"],
            feature_spec_version=data.get("feature_spec_version", FEATURE_SPEC_VERSION),
            fitted_at=datetime.fromisoformat(data["fitted_at"]),
        )

    def save(self, path: Path | None = None) -> Path:
        target = Path(path or DEFAULT_ARTIFACT_PATH)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: Path | None = None) -> "PopulationArtifacts | None":
        source = Path(path or DEFAULT_ARTIFACT_PATH)
        if not source.exists():
            return None

        data = json.loads(source.read_text(encoding="utf-8"))

        # Refuse to use artifacts fitted under a different feature spec: the
        # baselined quantities may not even be the same list.
        if data.get("feature_spec_version") != FEATURE_SPEC_VERSION:
            raise ValueError(
                f"population artifacts at {source} were fitted for feature spec "
                f"{data.get('feature_spec_version')}, but this code is "
                f"{FEATURE_SPEC_VERSION}. Refit with --refit."
            )

        return cls.from_dict(data)
