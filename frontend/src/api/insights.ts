/** Mirrors api/insights.py. */
import { request } from "./client";

export interface DataProfile {
  daily_activity: { date: string; count: number }[];
  activity_types: { type: string; count: number }[];
  personas: { persona: string; users: number; sessions: number; mean_actions: number }[];
  checks: { name: string; checked: number; failed: number }[];
  features: {
    name: string;
    group: string;
    mean: number;
    median: number;
    std: number;
    min: number;
    max: number;
  }[];
}

export interface ScoreProfile {
  total: number;
  histogram: { from: number; to: number; count: number }[];
  stats: { mean: number; median: number; std: number; p90: number; p95: number } | null;
  cuts: { slight: number | null; high: number | null } | null;
  personas: { persona: string; sessions: number; median: number; p90: number; flagged_share: number }[];
}

export interface Comparison {
  session_id: number;
  earlier_sessions: number;
  changes: { measure: string; unit: string; current: number; usual: number | null; z: number }[];
}

export interface Evaluation {
  available: boolean;
  total: number;
  labelled: number;
  roc_auc?: number;
  average_precision?: number;
  base_rate?: number;
  top_k?: { k: number; precision: number; recall: number }[];
  roc_curve?: { fpr: number; tpr: number }[];
  cases?: { code: string; name: string; sessions: number; mean_percentile: number }[];
}

export const insights = {
  data: () => request<DataProfile>("/api/data-profile"),
  scores: () => request<ScoreProfile>("/api/score-profile"),
  evaluation: () => request<Evaluation>("/api/evaluation"),
  comparison: (sessionId: number) => request<Comparison>(`/api/sessions/${sessionId}/comparison`),
};
