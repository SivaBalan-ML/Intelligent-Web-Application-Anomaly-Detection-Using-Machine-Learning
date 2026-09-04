/**
 * Mirrors api/schemas.py. Kept hand-written and 1:1 with the backend rather
 * than generated, since the schema is small and stable within this project's
 * scope.
 */

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface HealthResponse {
  status: string;
  database: string;
}

export interface SummaryResponse {
  total_users: number;
  total_sessions: number;
  total_closed_sessions: number;
  total_activities: number;
  total_scored_sessions: number;
  total_anomalies: number;
  anomaly_rate: number;
  model_version: string | null;
  band_counts: Record<string, number>;
}

/** The scenario answer key. Evaluation-only - never model input. */
export interface GroundTruthLabel {
  scenario_code: string;
  scenario_name: string;
  is_anomaly: boolean;
  note: string | null;
}

export type Band = "NORMAL" | "SLIGHTLY_UNUSUAL" | "HIGHLY_UNUSUAL";

export interface SessionListItem {
  session_id: number;
  user_id: number;
  username: string;
  persona: string;
  started_at: string;
  ended_at: string | null;
  is_active: boolean;
  duration_minutes: number;
  activity_count: number;
  source: string;
  anomaly_score: number | null;
  band: Band | null;
}

export interface SessionDetail extends SessionListItem {
  end_reason: string | null;
  device_id: number | null;
  features: Record<string, number> | null;
  is_cold_start: boolean | null;
  n_prior_sessions: number | null;
  ground_truth: GroundTruthLabel | null;
}

export interface AnomalyListItem {
  session_id: number;
  user_id: number;
  username: string;
  persona: string;
  started_at: string;
  scored_at: string;
  model_version: string;
  raw_score: number;
  anomaly_score: number;
  band: Band;
  prediction: 0 | 1;
  ground_truth: GroundTruthLabel | null;
}

export interface AnomalyDetail extends AnomalyListItem {
  features: Record<string, number>;
  top_factors: Record<string, unknown> | null;
}

export interface UserListItem {
  user_id: number;
  username: string;
  persona: string;
  is_demo: boolean;
  created_at: string;
  total_sessions: number;
  mean_anomaly_score: number | null;
  max_anomaly_score: number | null;
  flagged_session_count: number;
}

export interface RecentSession {
  session_id: number;
  started_at: string;
  ended_at: string | null;
  duration_minutes: number;
  activity_count: number;
  anomaly_score: number | null;
  band: Band | null;
}

export interface UserDetail extends UserListItem {
  n_devices: number;
  recent_sessions: RecentSession[];
}
