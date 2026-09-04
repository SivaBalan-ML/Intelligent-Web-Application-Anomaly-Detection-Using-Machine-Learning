"""
Build the feature matrix for every stored session.

    python -m scripts.build_features
    python -m scripts.build_features --show 5
    python -m scripts.build_features --csv features.csv

Reads sessions and activities, computes the 32-column feature vector, and
writes it to the `session_features` table.

Scenario labels are never read here. They exist only to evaluate the model in
Phase 3, and keeping them out of this script is part of how that separation
is maintained.
"""

import argparse
import sys
from datetime import datetime, timezone

from sqlalchemy import delete, func, select

from app.database import create_all_tables, session_scope
from app.models import SessionFeature, User
from features.artifacts import DEFAULT_ARTIFACT_PATH, PopulationArtifacts
from features.assemble import (
    build_feature_matrix,
    fit_population_artifacts,
    to_dataframe,
)
from features.spec import FEATURE_NAMES, FEATURE_SPEC_VERSION, N_FEATURES


def build_and_store(verbose: bool = True, refit: bool = False) -> list[dict]:
    """
    Compute features for all closed sessions and store them.

    The population artifacts are loaded from disk if they exist, and fitted
    (then saved) only if they do not. This is deliberate: refitting them on a
    growing dataset would let newly-recorded sessions change the features of
    older ones. Use --refit only when the data has been regenerated from
    scratch.
    """
    create_all_tables()

    with session_scope() as db:
        if verbose:
            print(f"Building features (spec version {FEATURE_SPEC_VERSION}) ...")

        artifacts = None if refit else PopulationArtifacts.load()
        if artifacts is None:
            if verbose:
                print("  no frozen population artifacts found - fitting them now")
            artifacts = fit_population_artifacts(db, verbose=verbose)
            saved_to = artifacts.save()
            if verbose:
                print(f"  saved frozen artifacts to {saved_to}")
        elif verbose:
            print(
                f"  reusing frozen artifacts from {DEFAULT_ARTIFACT_PATH.name} "
                f"(fitted on {artifacts.n_warmup_sessions} warm-up sessions)"
            )

        rows = build_feature_matrix(db, artifacts=artifacts, verbose=verbose)
        if not rows:
            print("No closed sessions found. Run the seed script first.")
            return []

        # Recompute from scratch rather than trying to patch existing rows:
        # activities are append-only, so a full rebuild is always correct and
        # takes seconds.
        db.execute(delete(SessionFeature))

        now = datetime.now(timezone.utc)
        db.add_all(
            [
                SessionFeature(
                    session_id=row["session_id"],
                    user_id=row["user_id"],
                    feature_spec_version=FEATURE_SPEC_VERSION,
                    computed_at=now,
                    is_cold_start=bool(row["is_cold_start"]),
                    n_prior_sessions=int(row["n_prior_sessions"]),
                    **{name: float(row[name]) for name in FEATURE_NAMES},
                )
                for row in rows
            ]
        )

    return rows


def print_report(rows: list[dict]) -> None:
    """Summarise what was built."""
    frame = to_dataframe(rows)

    print("\n" + "=" * 74)
    print("FEATURE BUILD COMPLETE")
    print("=" * 74)
    print(f"  sessions with features : {len(rows):,}")
    print(f"  features per session   : {N_FEATURES}")
    print(f"  cold-start sessions    : {int(frame['is_cold_start'].sum()):,}")

    print("\n" + "-" * 74)
    print("FEATURE SUMMARY")
    print("-" * 74)
    print(f"  {'feature':<30}{'mean':>11}{'std':>11}{'min':>10}{'max':>11}")
    for name in FEATURE_NAMES:
        col = frame[name]
        print(
            f"  {name:<30}{col.mean():>11.3f}{col.std():>11.3f}"
            f"{col.min():>10.3f}{col.max():>11.3f}"
        )

    # The whole point of the project, shown as numbers.
    print("\n" + "-" * 74)
    print("PER-USER BASELINES DIFFER  (why one global threshold cannot work)")
    print("-" * 74)

    with session_scope() as db:
        personas = {
            u.id: u.persona
            for u in db.execute(select(User)).scalars().all()
        }

    frame = frame.copy()
    frame["persona"] = frame["user_id"].map(personas)

    grouped = (
        frame[~frame["is_cold_start"]]
        .groupby("persona")
        .agg(
            users=("user_id", "nunique"),
            sessions=("session_id", "count"),
            mean_events=("total_events", "mean"),
            mean_z_events=("z_page_views", "mean"),
            mean_hour_rarity=("hour_rarity_for_user", "mean"),
        )
        .sort_values("mean_events")
    )

    print(f"  {'persona':<14}{'users':>7}{'sessions':>10}{'avg events':>13}"
          f"{'avg z_pages':>13}{'avg hr rarity':>15}")
    for persona, r in grouped.iterrows():
        print(
            f"  {str(persona):<14}{int(r['users']):>7}{int(r['sessions']):>10}"
            f"{r['mean_events']:>13.1f}{r['mean_z_events']:>13.2f}"
            f"{r['mean_hour_rarity']:>15.3f}"
        )

    print(
        "\n  Note: 'avg events' differs hugely between personas, but 'avg z_pages'\n"
        "  stays near zero for all of them - each user is measured against their\n"
        "  OWN normal. That is the entire argument for this design.\n"
        "  'avg hr rarity' stays low for night_shift users too: working at night\n"
        "  is normal for them, so it is not treated as unusual."
    )
    print("=" * 74)


def show_examples(rows: list[dict], n: int) -> None:
    """Print a few complete feature vectors."""
    print("\n" + "=" * 74)
    print(f"EXAMPLE FEATURE VECTORS (first {n})")
    print("=" * 74)
    for row in rows[:n]:
        print(
            f"\n  session {row['session_id']}  user {row['user_id']}  "
            f"prior_sessions={row['n_prior_sessions']}  "
            f"cold_start={row['is_cold_start']}"
        )
        for name in FEATURE_NAMES:
            print(f"      {name:<32}{row[name]:>12.4f}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the session feature matrix.")
    parser.add_argument("--show", type=int, default=0, help="print N example vectors")
    parser.add_argument("--csv", type=str, default=None, help="also write a CSV file")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument(
        "--refit",
        action="store_true",
        help="refit the frozen population artifacts (only after reseeding)",
    )
    args = parser.parse_args()

    rows = build_and_store(verbose=not args.quiet, refit=args.refit)
    if not rows:
        return 1

    print_report(rows)

    if args.show:
        show_examples(rows, args.show)

    if args.csv:
        to_dataframe(rows).to_csv(args.csv, index=False)
        print(f"\nWrote {args.csv}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
