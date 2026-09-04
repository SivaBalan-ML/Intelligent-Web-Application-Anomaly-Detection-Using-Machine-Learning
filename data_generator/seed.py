"""
Seed the database with a full synthetic history.

This is the script that saves you from clicking around the demo website
thousands of times. One command produces users, devices, sessions,
activities, and the labelled anomaly scenarios.

Usage
-----
    python -m data_generator.seed
    python -m data_generator.seed --users 60 --days 45
    python -m data_generator.seed --reset          # wipe first
    python -m data_generator.seed --per-scenario 4 # 4 examples of each scenario
"""

import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.config import DEFAULT_N_DAYS, DEFAULT_N_USERS, RANDOM_SEED
from app.database import create_all_tables, drop_all_tables, session_scope
from app.models import Activity, ScenarioLabel, Session, User, UserDevice
from data_generator.generator import SyntheticDataGenerator
from data_generator.personas import PERSONAS_BY_NAME, build_user_profile
from data_generator.scenarios import COLD_START_SCENARIOS, SCENARIOS


def seed_database(
    n_users: int = DEFAULT_N_USERS,
    n_days: int = DEFAULT_N_DAYS,
    per_scenario: int = 3,
    seed: int = RANDOM_SEED,
    reset: bool = False,
) -> dict:
    """Generate and store a complete synthetic history."""
    if reset:
        print("Dropping existing tables ...")
        drop_all_tables()

    create_all_tables()

    # History ends today, so the newest data is recent.
    end_date = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_date = end_date - timedelta(days=n_days)

    with session_scope() as db:
        gen = SyntheticDataGenerator(db, seed=seed)

        # ---- 1. users and their devices -------------------------------
        print(f"Creating {n_users} users ...")
        gen.create_users(n_users, start_date)
        db.commit()

        # ---- 2. normal day-to-day history -----------------------------
        print(f"Generating {n_days} days of normal activity ...")
        gen.generate_normal_history(start_date, n_days)
        print(
            f"  normal history: {gen.stats['sessions']} sessions, "
            f"{gen.stats['activities']} activities"
        )

        # ---- 3. the 25 anomaly scenarios ------------------------------
        print(f"Injecting anomaly scenarios ({per_scenario} of each) ...")
        _inject_scenarios(gen, db, per_scenario, start_date, n_days)
        db.commit()

    return _summarise()


def _inject_scenarios(gen, db, per_scenario, start_date, n_days):
    """Add labelled examples of each of the 25 scenarios."""
    # Scenarios land in the last third of the period, so every user already
    # has enough normal history behind them to make the deviation meaningful.
    window_start = start_date + timedelta(days=int(n_days * 0.65))
    window_days = max(1, n_days - int(n_days * 0.65) - 2)

    normal_users = [u for u in gen.users]

    for code, (name, fn) in sorted(SCENARIOS.items()):
        for repeat in range(per_scenario):
            if code in COLD_START_SCENARIOS:
                user = _make_cold_start_user(gen, db, code, repeat, window_start)
            else:
                idx = int(gen.rng.integers(0, len(normal_users)))
                user = normal_users[idx]

            profile = gen.profiles[user.id]

            day_offset = int(gen.rng.integers(0, window_days))
            base_time = (window_start + timedelta(days=day_offset)).replace(
                hour=profile.active_hours[0],
                minute=int(gen.rng.integers(0, 60)),
                second=0,
                microsecond=0,
            )

            for plan in fn(gen, user, profile, base_time):
                gen.materialise(user, plan)

        db.commit()
        print(f"  {code}  {name}")


def _make_cold_start_user(gen, db, code, repeat, when):
    """
    Create a brand-new account with no history.

    Needed by S25: the point of that scenario is that there is nothing to
    compare the user against except the population.
    """
    persona = PERSONAS_BY_NAME["moderate"]
    username = f"newuser_{code.lower()}_{repeat}"

    user = User(
        username=username,
        email=f"{username}@example-corp.test",
        persona="moderate",
        is_demo=False,
        created_at=when,
    )
    db.add(user)
    db.flush()

    gen.profiles[user.id] = build_user_profile(gen.rng, username, persona)
    gen._create_devices(user, gen.profiles[user.id], when)
    gen.users.append(user)
    gen.stats["users"] += 1
    return user


def _summarise() -> dict:
    """Read back counts from the database."""
    with session_scope() as db:
        summary = {
            "users": db.execute(select(func.count(User.id))).scalar_one(),
            "devices": db.execute(select(func.count(UserDevice.id))).scalar_one(),
            "sessions": db.execute(select(func.count(Session.id))).scalar_one(),
            "activities": db.execute(select(func.count(Activity.id))).scalar_one(),
            "labelled_anomalies": db.execute(
                select(func.count(ScenarioLabel.id))
            ).scalar_one(),
        }

        by_persona = db.execute(
            select(User.persona, func.count(User.id)).group_by(User.persona)
        ).all()
        summary["by_persona"] = {p: c for p, c in by_persona}

        by_scenario = db.execute(
            select(ScenarioLabel.scenario_code, func.count(ScenarioLabel.id))
            .group_by(ScenarioLabel.scenario_code)
            .order_by(ScenarioLabel.scenario_code)
        ).all()
        summary["by_scenario"] = {s: c for s, c in by_scenario}

    return summary


def print_summary(summary: dict) -> None:
    print("\n" + "=" * 58)
    print("SEED COMPLETE")
    print("=" * 58)
    print(f"  Users               {summary['users']:>8,}")
    print(f"  Devices             {summary['devices']:>8,}")
    print(f"  Sessions            {summary['sessions']:>8,}")
    print(f"  Activities          {summary['activities']:>8,}")
    print(f"  Labelled anomalies  {summary['labelled_anomalies']:>8,}")

    print("\n  Users by persona:")
    for persona, count in sorted(summary["by_persona"].items()):
        print(f"    {persona:<14} {count:>4}")

    anomalous = summary["labelled_anomalies"]
    total = summary["sessions"]
    if total:
        print(f"\n  Anomalous sessions: {100 * anomalous / total:.2f}% of all sessions")

    print(f"\n  Scenarios covered: {len(summary['by_scenario'])} of 25")
    print("=" * 58)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed synthetic activity data.")
    parser.add_argument("--users", type=int, default=DEFAULT_N_USERS)
    parser.add_argument("--days", type=int, default=DEFAULT_N_DAYS)
    parser.add_argument(
        "--per-scenario",
        type=int,
        default=3,
        help="How many labelled examples to create per scenario.",
    )
    parser.add_argument("--seed", type=int, default=RANDOM_SEED)
    parser.add_argument(
        "--reset", action="store_true", help="Drop all tables before seeding."
    )
    args = parser.parse_args()

    summary = seed_database(
        n_users=args.users,
        n_days=args.days,
        per_scenario=args.per_scenario,
        seed=args.seed,
        reset=args.reset,
    )
    print_summary(summary)


if __name__ == "__main__":
    main()
