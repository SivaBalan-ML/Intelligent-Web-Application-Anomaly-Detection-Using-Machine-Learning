"""
Print a readable summary of whatever is currently in the database.

Useful during the viva: it shows at a glance that different users really do
have different normal behaviour, which is the whole premise of the project.

    python -m scripts.inspect_data
"""

from sqlalchemy import func, select

from app.database import session_scope
from app.models import Activity, ScenarioLabel, Session, User, UserDevice


def main() -> None:
    with session_scope() as db:
        n_users = db.execute(select(func.count(User.id))).scalar_one()
        if n_users == 0:
            print("Database is empty. Run:  python -m data_generator.seed --reset")
            return

        print("=" * 70)
        print("ROW COUNTS")
        print("=" * 70)
        for label, model in [
            ("users", User),
            ("user_devices", UserDevice),
            ("sessions", Session),
            ("activities", Activity),
            ("scenario_labels", ScenarioLabel),
        ]:
            count = db.execute(select(func.count(model.id))).scalar_one()
            print(f"  {label:<18} {count:>10,}")

        # ---- activity mix ------------------------------------------------
        print("\n" + "=" * 70)
        print("ACTIVITY TYPES")
        print("=" * 70)
        rows = db.execute(
            select(Activity.activity_type, func.count(Activity.id))
            .group_by(Activity.activity_type)
            .order_by(func.count(Activity.id).desc())
        ).all()
        total = sum(c for _, c in rows)
        for kind, count in rows:
            print(f"  {kind:<16} {count:>9,}   {100 * count / total:>5.1f}%")

        # ---- the point of the whole project ------------------------------
        print("\n" + "=" * 70)
        print("NORMAL BEHAVIOUR BY PERSONA")
        print("  (this is why one fixed threshold cannot work for everyone)")
        print("=" * 70)
        print(f"  {'persona':<14}{'users':>7}{'sessions':>10}"
              f"{'avg acts/session':>19}{'avg minutes':>13}")

        # Exclude the deliberately-injected anomalous sessions, otherwise this
        # table would not be showing normal behaviour at all.
        labelled = select(ScenarioLabel.session_id)

        rows = db.execute(
            select(
                User.persona,
                func.count(func.distinct(User.id)),
                func.count(Session.id),
                func.avg(Session.activity_count),
            )
            .join(Session, Session.user_id == User.id)
            .where(Session.id.notin_(labelled))
            .group_by(User.persona)
            .order_by(User.persona)
        ).all()

        for persona, users, sessions, avg_acts in rows:
            durations = db.execute(
                select(Session.started_at, Session.ended_at)
                .join(User, User.id == Session.user_id)
                .where(
                    User.persona == persona,
                    Session.ended_at.isnot(None),
                    Session.id.notin_(labelled),
                )
                .limit(4000)
            ).all()
            if durations:
                mins = [
                    (e - s).total_seconds() / 60.0 for s, e in durations if e and s
                ]
                avg_min = sum(mins) / len(mins) if mins else 0.0
            else:
                avg_min = 0.0

            print(f"  {persona:<14}{users:>7}{sessions:>10}"
                  f"{float(avg_acts or 0):>19.1f}{avg_min:>13.1f}")

        # ---- a couple of concrete users ----------------------------------
        print("\n" + "=" * 70)
        print("SAMPLE USERS - showing they are genuinely different")
        print("=" * 70)
        for persona in ["light", "moderate", "heavy", "night_shift"]:
            row = db.execute(
                select(User).where(User.persona == persona).limit(1)
            ).scalar_one_or_none()
            if row is None:
                continue
            stats = db.execute(
                select(func.count(Session.id), func.avg(Session.activity_count))
                .where(Session.user_id == row.id, Session.id.notin_(labelled))
            ).one()
            n_activities = db.execute(
                select(func.count(Activity.id))
                .where(Activity.user_id == row.id)
            ).scalar_one()
            print(f"  {row.username:<12} {persona:<12} "
                  f"{stats[0]:>4} normal sessions   "
                  f"avg {float(stats[1] or 0):>5.1f} actions/session   "
                  f"{n_activities:>6,} activities")

        # ---- scenarios ---------------------------------------------------
        print("\n" + "=" * 70)
        print("LABELLED ANOMALY SCENARIOS")
        print("=" * 70)
        rows = db.execute(
            select(
                ScenarioLabel.scenario_code,
                ScenarioLabel.scenario_name,
                func.count(ScenarioLabel.id),
            )
            .group_by(ScenarioLabel.scenario_code, ScenarioLabel.scenario_name)
            .order_by(ScenarioLabel.scenario_code)
        ).all()
        for code, name, count in rows:
            print(f"  {code}  {name:<42} {count:>3} sessions")
        print(f"\n  {len(rows)} of 25 scenarios present")
        print("=" * 70)


if __name__ == "__main__":
    main()
