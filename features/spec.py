"""
The canonical feature specification.

This file is the single source of truth for what the feature vector contains
and in what order. Both the training pipeline and (later) the live scoring
service import FEATURE_NAMES from here, so the two can never disagree about
column order - a mismatch would produce confidently wrong scores with no error.
"""

FEATURE_SPEC_VERSION = "2.0.0"

# ---------------------------------------------------------------------------
# Block A - within-session
# Measurable from the session's own activities (plus two frozen artifacts).
# ---------------------------------------------------------------------------
BLOCK_A = [
    "session_duration_min",
    "n_page_views",
    "n_distinct_pages",
    "n_downloads",
    "n_failed_logins",
    "total_events",
    "actions_per_min",
    "cv_inter_event_gap",
    "page_repeat_ratio",
    "downloads_per_page",
    "error_rate",
    "log_total_bytes",
    "frac_pages_new_to_user",
    "transition_rarity",
]

# ---------------------------------------------------------------------------
# Block B - per-user relative deviation
# Robust z-scores against this user's own point-in-time baseline.
# This block is what makes the project work: it is why 20 actions is alarming
# for a light user and unremarkable for a heavy one.
# ---------------------------------------------------------------------------
BLOCK_B = [
    "z_duration",
    "z_page_views",
    "z_distinct_pages",
    "z_downloads",
    "z_failed_logins",
    "z_actions_per_min",
    "z_total_bytes",
]

#: Which Block A feature each Block B z-score is derived from.
Z_SOURCE = {
    "z_duration": "session_duration_min",
    "z_page_views": "n_page_views",
    "z_distinct_pages": "n_distinct_pages",
    "z_downloads": "n_downloads",
    "z_failed_logins": "n_failed_logins",
    "z_actions_per_min": "actions_per_min",
    "z_total_bytes": "log_total_bytes",
}

#: Raw quantities that get a per-user baseline (median + MAD) maintained.
BASELINED_FEATURES = sorted(set(Z_SOURCE.values()))

# ---------------------------------------------------------------------------
# Block C - temporal
# ---------------------------------------------------------------------------
BLOCK_C = [
    "hour_sin",
    "hour_cos",
    "hour_rarity_for_user",
    "weekend_rarity_for_user",
    "schedule_shift_hours",
]

# ---------------------------------------------------------------------------
# Block D - cross-session context
# ---------------------------------------------------------------------------
BLOCK_D = [
    "n_sessions_last_24h",
    "z_sessions_per_day",
    "log_hours_since_prev_session",
    "is_new_device",
    "n_distinct_devices_last_24h",
    "concurrent_session_minutes",
]

#: The feature vector, in order. ORDER IS PART OF THE CONTRACT.
FEATURE_NAMES = BLOCK_A + BLOCK_B + BLOCK_C + BLOCK_D

N_FEATURES = len(FEATURE_NAMES)

#: Stored alongside the features but NEVER fed to the model.
#: `is_cold_start` is excluded on purpose: giving it to the model would let it
#: learn "new users are different", which is circular reasoning.
METADATA_FIELDS = ["session_id", "user_id", "is_cold_start", "n_prior_sessions"]


# ---------------------------------------------------------------------------
# Tuning constants - every magic number in the feature layer lives here
# ---------------------------------------------------------------------------

#: Makes MAD a consistent estimator of the standard deviation for normal data,
#: so a z-score computed from it is on the familiar "sigma" scale.
MAD_TO_SIGMA = 1.4826

#: Added to the MAD denominator. Without it, a user whose download count is
#: always exactly 2 has MAD = 0 and the z-score is a division by zero.
Z_EPSILON = 0.5

#: z-scores are clipped here. Without a clip, a near-zero MAD can produce a
#: z of 10^6 that would dominate every split in the forest.
Z_CLIP = 20.0

#: Shrinkage weight w = n / (n + K). At n = 10 the blend is 50/50.
SHRINKAGE_K = 10

#: Below this many prior sessions the user is flagged as cold start in the
#: metadata (they are still scored - just against mostly-population norms).
MIN_HISTORY_SESSIONS = 10

#: Hour-of-day buckets for the per-user "is this a normal hour for you" feature.
HOUR_BUCKET_SIZE = 4
N_HOUR_BUCKETS = 24 // HOUR_BUCKET_SIZE

#: Laplace smoothing for the hour/weekend rarity probabilities, so a user with
#: no history in a bucket gets a sensible number instead of a hard 1.0.
RARITY_ALPHA = 1.0

#: Rolling window for the user's long-term baseline.
BASELINE_WINDOW_DAYS = 90
BASELINE_WINDOW_SESSIONS = 60

#: Short window used by schedule_shift_hours (recent vs long-term habits).
RECENT_WINDOW_DAYS = 7

#: Days at the start of the dataset used to fit the frozen population
#: artifacts (population baseline + page transition matrix).
WARMUP_DAYS = 14

#: Value used for log_hours_since_prev_session when there is no previous
#: session at all. log1p(168) - one week - is a deliberate, documented choice.
NO_PREVIOUS_SESSION_HOURS = 168.0


def validate_feature_row(row: dict) -> None:
    """Raise if a feature row does not match the spec exactly."""
    missing = set(FEATURE_NAMES) - set(row)
    if missing:
        raise ValueError(f"feature row is missing: {sorted(missing)}")

    extra = set(row) - set(FEATURE_NAMES) - set(METADATA_FIELDS)
    if extra:
        raise ValueError(f"feature row has unexpected keys: {sorted(extra)}")
