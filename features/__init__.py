"""
Feature engineering layer.

Turns raw activities into the numeric feature vector that Phase 3's
Isolation Forest will consume.

Module map
----------
    spec.py             the canonical feature list and version
    within_session.py   Block A - things measurable from one session alone
    baseline.py         per-user and population baselines, robust statistics
    relative.py         Block B/C - deviation from the user's own normal
    context.py          Block D - cross-session context
    assemble.py         the chronological pipeline that ties it together

The one rule that matters: a session's features may only use information
that existed BEFORE that session started. See assemble.py.
"""
