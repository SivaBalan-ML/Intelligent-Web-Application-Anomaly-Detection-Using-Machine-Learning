/** Mirrors api/shop.py. */
import { post, request } from "./client";
import type { LiveResult } from "./live";

export type VisitStatus = "signing_in" | "shopping" | "left" | "blocked";

export interface ShopVisit extends LiveResult {
  id: number;
  status: VisitStatus;
  opened_at: string;
  new_device: boolean;
  /** Size of the ordinary visit it begins with. */
  usual_actions: number;
  failed_logins: number;
  clicks: number;
  /** The score after each step, oldest first. */
  scores: number[];
}

export interface Customer {
  user_id: number;
  username: string;
  persona: string;
  visits: number;
  practice: boolean;
}

export const shopApi = {
  customers: () => request<Customer[]>("/api/shop/customers"),
  login: (userId: number, password: string, newDevice: boolean) =>
    post<{ ok: boolean; visit: ShopVisit }>("/api/shop/login", { user_id: userId, password, new_device: newDevice }),
  visits: () => request<ShopVisit[]>("/api/shop/visits"),
  visit: (id: number) => request<ShopVisit>(`/api/shop/visits/${id}`),
  click: (id: number, action: string) => post<ShopVisit>(`/api/shop/visits/${id}/click`, { action }),
  logout: (id: number) => post<ShopVisit>(`/api/shop/visits/${id}/logout`),
  block: (id: number) => post<ShopVisit>(`/api/shop/visits/${id}/block`),
};
