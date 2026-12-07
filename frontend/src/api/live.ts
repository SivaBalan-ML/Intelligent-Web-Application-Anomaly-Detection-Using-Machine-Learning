/** Mirrors api/live.py. */
import { request } from "./client";
import type { Comparison } from "./insights";
import type { Band } from "./types";

export interface LiveEvent {
  minute: number;
  type: string;
  target: string | null;
  added: boolean;
  /** What a person would call it; set by the practice shop. */
  label?: string | null;
}

export interface LiveResult {
  user_id: number;
  username: string;
  persona: string;
  duration_min: number;
  activity_count: number;
  hour: number;
  anomaly_score: number;
  band: Band;
  comparison: Comparison;
  features: Record<string, number>;
  events: LiveEvent[];
}

export interface LiveVisitor extends LiveResult {
  /** What this practice visitor was told to do. The detector never sees it. */
  staged: string[];
}

export interface TryResult extends LiveResult {
  pages: string[];
}

export interface PracticePerson {
  user_id: number;
  username: string;
  persona: string;
  visits: number;
}

export const live = {
  people: () => request<PracticePerson[]>("/api/live/people"),
  visit: () => request<LiveVisitor>("/api/live/visit"),
  attempt: (userId: number, actions: string[], night: boolean, newDevice: boolean) => {
    const query = new URLSearchParams({ user_id: String(userId), night: String(night), new_device: String(newDevice) });
    actions.forEach((a) => query.append("do", a));
    return request<TryResult>(`/api/live/try?${query}`);
  },
};
