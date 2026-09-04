/**
 * Mirrors features/spec.py's block structure so the dashboard can present
 * the feature vector the way the detector actually reasons about it,
 * instead of as a flat alphabetical dump.
 */

export interface FeatureBlock {
  code: string;
  title: string;
  description: string;
  fields: string[];
}

export const FEATURE_BLOCKS: FeatureBlock[] = [
  {
    code: "A",
    title: "Within-session",
    description: "Measured directly from this session's own activity.",
    fields: [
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
    ],
  },
  {
    code: "B",
    title: "Relative deviation",
    description: "Robust z-scores against this user's own point-in-time baseline.",
    fields: [
      "z_duration",
      "z_page_views",
      "z_distinct_pages",
      "z_downloads",
      "z_failed_logins",
      "z_actions_per_min",
      "z_total_bytes",
    ],
  },
  {
    code: "C",
    title: "Temporal",
    description: "When the session happened, relative to this user's usual schedule.",
    fields: ["hour_sin", "hour_cos", "hour_rarity_for_user", "weekend_rarity_for_user", "schedule_shift_hours"],
  },
  {
    code: "D",
    title: "Cross-session context",
    description: "Device and concurrency signals from surrounding sessions.",
    fields: [
      "n_sessions_last_24h",
      "z_sessions_per_day",
      "log_hours_since_prev_session",
      "is_new_device",
      "n_distinct_devices_last_24h",
      "concurrent_session_minutes",
    ],
  },
];
