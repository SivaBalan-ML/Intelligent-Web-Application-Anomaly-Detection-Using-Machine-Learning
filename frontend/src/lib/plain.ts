/** Turns the system's terms into words anyone can read. */
import type { Comparison } from "../api/insights";
import type { Band } from "../api/types";

export const personName = (username: string) =>
  username.startsWith("user_")
    ? `User ${username.slice(5)}`
    : username.startsWith("newuser_")
      ? `New user ${username.slice(8).replace("_", "-")}`
      : username.replace(/^demo_/, "Demo ").replace(/\b\w/g, (c) => c.toUpperCase());

const TYPES: Record<string, string> = {
  light: "Visits a little",
  moderate: "Visits sometimes",
  heavy: "Visits a lot",
  night_shift: "Works at night",
};
export const personType = (persona: string) => TYPES[persona] ?? persona;

export const LEVELS: Record<Band, { word: string; tone: "normal" | "slight" | "high"; sentence: string }> = {
  NORMAL: { word: "Normal", tone: "normal", sentence: "This visit looks normal." },
  SLIGHTLY_UNUSUAL: { word: "A bit strange", tone: "slight", sentence: "This visit is a bit strange." },
  HIGHLY_UNUSUAL: { word: "Very strange", tone: "high", sentence: "This visit is very strange." },
};

/** The score is a rank, so "stranger than N of every 100 visits" is exactly what it means. */
export const outOf100 = (score: number) => Math.min(99, Math.floor(score * 100));

const amount = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: n < 10 ? 1 : 0 });

const some = (n: string, one: string) => `${n} ${n === "1" ? one : `${one}s`}`;

const SENTENCES: Record<string, (now: string, usual: string) => string> = {
  "Session length": (n, u) => `Stayed for ${some(n, "minute")}. Usually about ${u}.`,
  "Pages viewed": (n, u) => `Opened ${some(n, "page")}. Usually about ${u}.`,
  "Different pages": (n, u) => `Looked at ${some(n, "different page")}. Usually about ${u}.`,
  Downloads: (n, u) => `Downloaded ${some(n, "file")}. Usually about ${u}.`,
  "Failed logins": (n, u) => `Typed a wrong password ${some(n, "time")}. Usually ${u}.`,
  "Actions per minute": (n, u) => `Did ${some(n, "action")} a minute. Usually about ${u}.`,
  "Data transferred": (n, u) => `Moved ${n} MB of data. Usually about ${u} MB.`,
};

/** What was different about a visit: things that went up first, then extra clues, then things that went down. */
export function reasons(comparison: Comparison, features: Record<string, number> | null): string[] {
  const different = comparison.changes
    .filter((c) => c.usual !== null && Math.abs(c.z) >= 2 && amount(c.current) !== amount(c.usual))
    .sort((a, b) => Math.abs(b.z) - Math.abs(a.z));
  const sentences = (up: boolean) =>
    different
      .filter((c) => c.current > (c.usual as number) === up)
      .map((c) => SENTENCES[c.measure]?.(amount(c.current), amount(c.usual as number)))
      .filter((s): s is string => Boolean(s));

  const list = sentences(true);
  const f = features;
  if (f) {
    if (f.is_new_device === 1) list.push("Used a phone or computer not seen before.");
    if (f.concurrent_session_minutes > 0) list.push("Was logged in twice at the same time.");
    if (f.hour_rarity_for_user >= 0.9) list.push("Came at a time of day this person rarely uses.");
    if (f.weekend_rarity_for_user >= 0.85) list.push("Came on a weekend, which is rare for this person.");
    if (f.error_rate >= 0.2) list.push("Many of the things they tried did not work.");
    if (f.n_sessions_last_24h >= 6) list.push("Visited many times within one day.");
    if (f.frac_pages_new_to_user >= 0.15) list.push("Opened pages this person has never opened before.");
  }
  list.push(...sentences(false));
  if (comparison.earlier_sessions === 0) list.unshift("This is a new person, so there is no past to compare with.");
  return list;
}

export const NO_CLEAR_REASON =
  "No single thing stands out. Several small differences together made it look unusual.";

/** The hidden test cases, said simply. */
export const CASE_NAMES: Record<string, string> = {
  S01: "Did far more than usual",
  S02: "Downloaded far too many files",
  S03: "Opened far too many different pages",
  S04: "Opened the same page again and again",
  S05: "Moved an unusual amount of data",
  S06: "Clicked very fast, all at once",
  S07: "Clicked like a machine, at exact times",
  S08: "Stayed far longer than usual",
  S09: "Typed a wrong password many times",
  S10: "Logged in and out again and again",
  S11: "Visited too many times",
  S12: "Was logged in twice at once",
  S13: "Suddenly busy after a long break",
  S14: "Logged in at an odd time",
  S15: "Surprise weekend visit",
  S16: "Suddenly changed working hours",
  S17: "Used a new device",
  S18: "Used several devices",
  S19: "Mostly downloaded, hardly looked",
  S20: "Many things suddenly failed",
  S21: "Went to a new part of the website",
  S22: "Took an unusual path through the website",
  S23: "Many things changed together",
  S24: "Quiet, slow strange behaviour",
  S25: "A new person acting unlike others",
};

/** What a practice visitor can be told to do. */
export const TRICK_NAMES: Record<string, string> = {
  wrong_password: "type a wrong password 8 times",
  many_downloads: "download 15 files in a row",
  big_file: "take the big database backup",
  fast_pages: "open 60 pages in one minute",
  admin: "try to get into the admin area",
  long_stay: "stay for 4 extra hours",
  night: "come at 3 in the morning",
  new_device: "use a new device",
};

const DID: Record<string, string> = {
  LOGIN_SUCCESS: "Logged in",
  LOGIN_FAILED: "Typed a wrong password",
  LOGOUT: "Logged out",
  PAGE_VIEW: "Opened",
  DOWNLOAD: "Downloaded",
  DEVICE_CHANGE: "Switched device",
};
export const eventText = (type: string, target: string | null) =>
  `${DID[type] ?? type}${target ? ` ${target}` : ""}`;
