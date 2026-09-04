# Scenario Review — 25 Behavioural Anomaly Scenarios
## Technical review and recommended final list (v1.0)

**Status:** Review only. No implementation. Companion to `ARCHITECTURE_PLAN.md`.

---

# PART A — THE THREE FINDINGS THAT MATTER

Read these before the table. Everything else is detail.

## A.1 Eight of your 25 scenarios cannot be detected by the architecture I gave you

`ARCHITECTURE_PLAN.md` §0.2 fixed the unit of analysis as **one completed session**. That was correct for six scenarios. It is **wrong for eight of these twenty-five**, because they are not properties of a session at all:

| Scenario | Why a single session cannot express it |
|---|---|
| 5 — Repeated login–logout | The pattern is *many short sessions*. One session cannot see the others. |
| 13 — Too many sessions | A count *across* sessions in a day. |
| 14 — Unusually frequent sessions | A gap *between* sessions. |
| 15 — Overlapping sessions | Requires two sessions to exist simultaneously. |
| 21 — Multiple device usage | Devices accumulate across sessions, not within one. |
| 22 — Rapid device switching | A gap between device changes across sessions. |
| 25 — Activity after long inactivity | The *dormancy gap* precedes the session entirely. |
| 19 — Sudden change in working hours | A drift over *weeks*. No single session or day contains it. |

There are two ways to fix this, and the choice matters:

**Option 1 — Two models (session-level + user-day-level).** Rejected. It gives you two feature spaces, two fitted models, two scoring paths, two sets of thresholds, and a dashboard that has to explain which model produced which alert. It also edges toward the "multiple models" outcome you explicitly ruled out.

**Option 2 — One model, one unit (session), plus a new cross-session context feature block. ✅ Recommended.**

Compute a small set of features *about the user's recent history* and attach them **to the session row** at the moment the session closes:

```
n_sessions_last_24h            -> scenarios 5, 13
log_hours_since_prev_session   -> scenarios 14, 25
concurrent_session_minutes     -> scenario 15
n_distinct_devices_last_24h    -> scenarios 21, 22
is_new_device                  -> scenario 20
schedule_shift_hours           -> scenario 19
```

The session remains the unit. One feature vector, one Isolation Forest, one threshold, one score. The 8th session of a day simply carries `n_sessions_last_24h = 8`, and *that session* gets flagged.

**This is the single change that lets all 25 scenarios share one pipeline.** It is called "Block D" throughout this document. Architectural consequences are in Part D.

**Known minor cost, and its fix:** if a user opens 9 sessions in a day, sessions 5–9 all carry a high `n_sessions_last_24h` and all get flagged — five alerts for one behaviour. Fix in the alert service, not the model: deduplicate alerts by `(user_id, date, dominant_factor)` and show a count. Roughly 20 lines. Noted so a reviewer does not think it was missed.

## A.2 Six of your 25 are the same scenario twice

Not "similar" — the same region of feature space, reachable by the same behaviour. Detail per row in Part B; summary:

| Duplicate pair | Correlation between their driving features | Action |
|---|---|---|
| 1 Excessive page visits / 6 Excessive overall activity | ρ ≈ 0.90 (page views dominate total events) | Merge |
| 7 Rapid activity burst / 10 Extremely fast browsing | ρ ≈ −0.95 (`actions_per_min` ≈ 60 / `mean_inter_event_sec`) | Merge |
| 13 Too many sessions / 14 Frequent sessions | ρ ≈ −0.90 (many sessions/day ⇒ short gaps, necessarily) | Merge |
| 16 Unusual login time / 17 Unusual activity time | Effectively identical | Merge |
| 21 Multiple devices / 22 Rapid device switching | Same feature, different window length | Merge |
| **3 Excessive login attempts** | — | **Remove** |

**Scenario 3 deserves special mention: it has no independent existence.** Login attempts = successes + failures. If they are mostly failures, it *is* scenario 4. If they are mostly successes, it *is* scenario 13 (many sessions). There is no third case and no feature that isn't already covered. Including it would mean an evaluation row whose recall is a copy of another row's.

Six removals brings 25 → 19. Part C adds six genuinely new ones to return to 25.

## A.3 Only about half of the 25 actually need machine learning — say so

This is the most important thing in this review, and getting it right in the viva is worth more than any additional scenario.

Sorted honestly by what is actually required to detect them:

| Tier | Scenarios | What is required | Does ML earn its place? |
|---|---|---|---|
| **Tier 1** | 24 (low-and-slow), 23 (multi-behaviour), 11 (rare navigation) | A genuinely multivariate model. No per-feature threshold at any setting catches these — each feature is individually unremarkable. | **Yes. This is the proof.** |
| **Tier 2** | 1, 2, 4, 5, 7, 8, 9, 12, 13, 16, 18, 19, 25, and the volume/ratio additions | Per-user relative baselines. A *global* threshold fails (your User A / User B argument); a *per-user z-score rule* would largely succeed. | **Partly.** ML gives unified scoring and handles feature interaction, but a well-built rule is competitive here. |
| **Tier 3** | 15 (overlapping sessions), 20 (new device), 21 (multiple devices) | Essentially a deterministic check. Either the account was in two places at once or it wasn't. | **No.** A rule does this perfectly. |

**Roughly 3 of 25 genuinely require ML, ~19 benefit from per-user baselines, ~3 need no ML at all.**

Do not hide this. Claiming all 25 need machine learning is an overclaim that an examiner will dismantle in one question, and it is completely unnecessary — because the argument you actually have is stronger:

> *"We built one model that scores every kind of behavioural deviation on one comparable scale. For most scenarios a hand-written rule could compete; we measured that, and here is the table. But for the composite scenarios — where nothing is individually abnormal — every rule we tried failed and the model succeeded. That is where the ML is doing work that nothing else can do, and it is also the class of behaviour a rule-writer would never anticipate."*

That claim is defensible, measurable, and it survives cross-examination. The overclaim does not.

**Direct consequence for evaluation:** the per-scenario recall table in `ARCHITECTURE_PLAN.md` §4.11 becomes 25 rows and gains a **Tier** column. Expect — and report without embarrassment — that the R2 per-user z-rule matches or beats Isolation Forest on most Tier 3 and several Tier 2 rows. A table where the model wins everything looks fabricated. A table where it wins exactly where theory says it should looks like real work.

---

# PART B — SCENARIO-BY-SCENARIO REVIEW

Difficulty is *implementation cost within this project*, not detection difficulty.

| # | Scenario | Verdict | Why | Required features | Difficulty |
|---|---|---|---|---|---|
| 1 | Excessive Page Visits | **MERGE** with 6 → *Activity Volume Spike* | Page views dominate total event count in any realistic app (ρ ≈ 0.90). Two scenarios occupying one feature region give you two evaluation rows measuring the same thing. | `n_page_views`, `total_events`, `z_page_views` | Easy |
| 2 | Excessive Downloads | **KEEP** | Genuinely separate axis. A user can download heavily while browsing little. Core demo scenario. | `n_downloads`, `z_downloads` | Easy |
| 3 | Excessive Login Attempts | **REMOVE** | No independent existence. Attempts = successes + failures; the failure case *is* #4, the success case *is* #13. Contributes no feature not already present. | — | — |
| 4 | Excessive Failed Logins | **KEEP** | Distinct feature, distinct region, very interpretable. Tier 2 — expect a rule to match ML here. | `n_failed_logins`, `z_failed_logins` | Easy |
| 5 | Repeated Login–Logout | **KEEP, modify** | Distinct from #13 by the *short duration* component: many sessions that are each near-empty is a churn/probing pattern, not heavy use. Redefine explicitly as "≥5 sessions in 2h, each <3 min". | `n_sessions_last_24h`, `log_hours_since_prev_session`, `session_duration_min`, `z_duration` | Medium — needs Block D |
| 6 | Excessive Overall Activity | **MERGE** into 1 | See #1. | — | — |
| 7 | Rapid Activity Burst | **KEEP**, absorbs 10 | Rate is a real axis distinct from volume (200 actions over 6 hours ≠ 200 actions over 4 minutes). | `actions_per_min`, `z_actions_per_min` | Easy |
| 8 | Excessive Unique Pages | **KEEP** | *Breadth*, not volume. Separable from #1 by the repeat ratio: a crawler has high distinct-page count and a repeat ratio near 1. | `n_distinct_pages`, `z_distinct_pages`, `page_repeat_ratio` | Easy |
| 9 | Repeated Same-Page Activity | **KEEP** | The clean inverse of #8 — high volume, low breadth. One ratio feature separates the two cleanly, so both earn their slots. Real behaviour: refresh loops, polling one endpoint. | `page_repeat_ratio` | Easy |
| 10 | Extremely Fast Browsing | **MERGE** into 7 | `mean_inter_event_sec` ≈ 60 / `actions_per_min`; ρ ≈ −0.95. This is the same feature with a reciprocal. **Replaced by a better scenario — see #26.** | — | — |
| 11 | Unusual Browsing Sequence | **KEEP, heavily modified** ⚑ | **The hardest item on the list.** True sequence anomaly detection needs Markov models, n-grams or an LSTM — a different model class that will not fit a flat feature vector, and deep learning is excluded. Approximate honestly: build one **population-level first-order page-transition matrix** over the demo app's ~15-page vocabulary, and reduce the whole session to one scalar — the mean negative log-probability of its transitions. Rare paths (e.g. landing directly on `/admin/export` without passing through `/dashboard`) score high. | `transition_rarity` + a page vocabulary + a transition matrix artifact | **Hard** — top cut candidate |
| 12 | Unusually Long Session | **KEEP** | Distinct axis, trivially interpretable, in the brief's original examples. | `session_duration_min`, `z_duration` | Easy |
| 13 | Too Many Sessions | **KEEP**, absorbs 14 | Real and distinct from #5 (these sessions are normal length — the user is simply logging in far more often). | `n_sessions_last_24h`, `z_sessions_per_day` | Medium — Block D |
| 14 | Unusually Frequent Sessions | **MERGE** into 13 | Sessions-per-day and gap-between-sessions are the same quantity inverted. Many sessions in a day *necessarily* means short gaps. ρ ≈ −0.90. | — | — |
| 15 | Overlapping Sessions | **KEEP** | One of your strongest scenarios — unambiguous, highly interpretable, and the clearest account-sharing signal available without geolocation. **Tier 3: honestly, a rule detects this perfectly.** Keep it for coverage and unified scoring, and say that plainly. | `concurrent_session_minutes` | Medium — requires a session-key change, see D.2 |
| 16 | Unusual Login Time | **KEEP**, absorbs 17 | Must be **per-user** rarity, not a global "night = bad" rule — 03:00 is routine for the night-shift persona. This is a clean, easy demonstration of the whole per-user-baseline argument. | `hour_sin`, `hour_cos`, `hour_rarity_for_user` | Easy |
| 17 | Unusual Activity Time | **MERGE** into 16 | If the login is at 03:00 the activity is at 03:00. The only separating case is a session that starts in the evening and runs into the night — which is already #12. | — | — |
| 18 | Unexpected Weekend Activity | **KEEP** | Genuinely separate axis (day-of-week, not hour-of-day). **Caveat to report:** inherently low precision — people legitimately work occasional weekends. Its low precision is a *useful* result to show, because it makes the case for human triage rather than automated action. | `weekend_rarity_for_user` | Easy |
| 19 | Sudden Change in Working Hours | **KEEP, modify** ⚑ | Genuinely distinct from #16: a *sustained drift* over weeks, not a one-off odd-hour session. Needs a **dual-window baseline** — compare the user's 7-day mean active hour against their 90-day baseline, as a circular distance. Costs one extra baseline window. Worth it: this is also the mitigation for the "boiling the frog" limitation flagged in `ARCHITECTURE_PLAN.md` §12/R4, so it turns a documented weakness into a demonstrated feature. | `schedule_shift_hours` + dual-window baselines | **Hard** |
| 20 | New Device Usage | **KEEP** | Distinct from #21 (unseen device vs. many known devices). Tier 3 — near-deterministic. | `is_new_device` | Easy |
| 21 | Multiple Device Usage | **KEEP**, absorbs 22 | Real and distinct from #20. Tier 3. | `n_distinct_devices_last_24h` | Medium — Block D |
| 22 | Rapid Device Switching | **MERGE** into 21 | Without geolocation, "rapid" switching is just "several devices within a shorter window" — that is a *window-length parameter*, not a separate scenario. Genuine impossible-travel detection needs IP geolocation, which is excluded (external API, demo fragility). | — | — |
| 23 | Multi-Behaviour Deviation | **KEEP**, pin the level | Overlaps #24 unless the two are pinned at *explicitly different* magnitudes. Define #23 as **~2.5σ on 3–4 features**. | Many, weakly | Medium |
| 24 | Low-and-Slow Composite | **KEEP** ⚑ **flagship** | Define as **~1.3σ on 5–6 features** — every feature individually invisible. **This is the single most important scenario in the project.** It is the one no threshold at any setting can catch, and it is where Isolation Forest must win. | All, very weakly | Medium |
| 25 | Sudden Activity After Long Inactivity | **KEEP** | The only scenario driven by a *high* inter-session gap. Dormant-account reactivation is real, common, and very demo-friendly. | `log_hours_since_prev_session` + volume features | Medium — Block D |

**Running total: 19 scenarios retained (6 merged or removed).**

## B.1 On the 23 / 24 pair

They survive as two because they form a deliberate **evaluation gradient**, which makes the comparison table more informative rather than more repetitive:

| | Static global rule (R1) | Per-user rule at z>3 (R2) | Per-user rule at z>2 | Isolation Forest |
|---|---|---|---|---|
| #23 (~2.5σ × 4 features) | miss | miss | catch | catch |
| #24 (~1.3σ × 6 features) | miss | miss | **miss** | **catch** |

That second row is the entire "why ML" argument reduced to one line. Keeping both lets you show that the rule's failure on #24 is not a matter of picking a better threshold — lowering it to catch #23 still misses #24, while flooding you with false positives. **Report false-positive counts alongside that table**, or the argument is only half made.

---

# PART C — REPLACEMENTS AND ADDITIONS

Six merges/removals took you from 25 to 19. Rather than reinstating weak duplicates to reach 25, here are six additions that each occupy a **feature-space region none of the surviving 19 touches**. Every one is justified by a distinct feature, not by the count.

| # | New scenario | What it is | Why it is genuinely different | New feature | Difficulty |
|---|---|---|---|---|---|
| **26** | **Machine-Like Regular Timing** | Actions arrive at near-constant intervals (~0.8 s ± 0.05 s) rather than in human bursts-and-pauses. | Replaces merged #10 with something strictly better. Every other rate scenario asks *how fast*; this asks **how regular**. Humans are irregular — they read, pause, get distracted. A script is not. Two sessions can have identical `actions_per_min` and be obviously different here. It is also the feature a rule-writer would never think to write. | `cv_inter_event_gap` (std ÷ mean of gaps — scale-free, so it is not just a restatement of rate) | Easy |
| **27** | **Download-to-Browse Ratio Anomaly** | The user downloads many files relative to pages viewed — grabbing without browsing. | Distinct from #2, which is about *count*. Here the count can be entirely normal: 5 downloads after viewing 2 pages vs. this user's usual 5 downloads after viewing 40 pages. Same downloads, different behaviour. Catches "knew exactly what to take". | `downloads_per_page` | Easy |
| **28** | **Access Failure Rate Spike** | A spike in the share of requests returning 403/404. | The only scenario using `status_code`, which is already in your event schema and currently unused. Catches probing for pages the user cannot reach, and broken automation. **Frame carefully:** this is "the user is hitting unavailable resources far more than usual", a behavioural deviation — *not* intrusion detection. | `error_rate` | Easy |
| **29** | **First-Time Section Access** | The user visits areas of the application they have never touched before. | Distinct from #8 (many unique pages): you can visit only three pages and have never visited any of them. This is about *novelty relative to that user*, not breadth. Very demo-friendly — "a finance user opened the HR reports section for the first time in six months". | `frac_pages_new_to_user` | Medium — needs a per-user visited-page set |
| **30** | **Unusual Data Volume** | Normal file *count*, abnormal total *bytes*. | Three files at 800 MB each vs. this user's usual three files at 400 KB. Completely invisible to every count-based feature. `bytes` is already in your event schema. | `total_bytes_downloaded`, `z_total_bytes` | Easy |
| **31** | **Cold-Start User Population Deviation** | A brand-new account with no personal history immediately behaves unlike any population norm. | **Weakest of the six — flagged honestly.** It introduces no new feature; it is a *pathway* test, exercising the shrinkage/population-fallback code from `ARCHITECTURE_PLAN.md` §4.5 that no other scenario touches. Its value is demo value: it answers "what does your system do with a new user?" by showing rather than explaining. **If you want 24 instead of 25, drop this one.** | none (uses population baseline + `is_cold_start` metadata) | Medium |

**19 + 6 = 25.**

## C.1 Considered and rejected as additions

Listed so a reviewer can see the additions were selected, not scraped together:

| Rejected addition | Why not |
|---|---|
| Impossible travel (geo-IP) | Needs an external geolocation API — a live network dependency that can rate-limit or fail during the viva. Excluded in the architecture plan for the same reason. |
| Unusually short session | Already the defining component of #5. |
| Upload volume anomaly | Requires building a full file-upload path in the demo app to populate one feature. Same cost/benefit failure as `n_uploads` in the architecture plan. |
| User-agent / browser change | Almost perfectly correlated with `is_new_device` (#20). |
| Privilege escalation attempts | Genuinely a security scenario, not a behavioural one. Out of scope by your own project principles. |
| Time-between-login-and-first-action | Real but tiny signal; would add a feature for near-zero discriminative value. |

---

# PART D — FINAL RECOMMENDED LIST (25) AND FEATURE SPACE

## D.1 The 25, grouped by behavioural family

| # | Scenario | Family | Tier | Primary driving feature |
|---|---|---|---|---|
| 1 | Activity Volume Spike | Volume | 2 | `z_page_views`, `total_events` |
| 2 | Excessive Downloads | Volume | 2 | `z_downloads` |
| 3 | Excessive Unique Pages (breadth) | Volume | 2 | `z_distinct_pages` |
| 4 | Repeated Same-Page Activity | Volume | 2 | `page_repeat_ratio` |
| 5 | Unusual Data Volume | Volume | 2 | `z_total_bytes` |
| 6 | Rapid Activity Burst | Rate | 2 | `z_actions_per_min` |
| 7 | Machine-Like Regular Timing | Rate | 2 | `cv_inter_event_gap` |
| 8 | Unusually Long Session | Duration | 2 | `z_duration` |
| 9 | Excessive Failed Logins | Auth | 2 | `z_failed_logins` |
| 10 | Repeated Login–Logout | Auth | 2 | `n_sessions_last_24h` + low `z_duration` |
| 11 | Too Many Sessions | Session pattern | 2 | `z_sessions_per_day` |
| 12 | Overlapping Sessions | Session pattern | **3** | `concurrent_session_minutes` |
| 13 | Sudden Activity After Long Inactivity | Session pattern | 2 | high `log_hours_since_prev_session` |
| 14 | Unusual Login Time | Temporal | 2 | `hour_rarity_for_user` |
| 15 | Unexpected Weekend Activity | Temporal | 2 | `weekend_rarity_for_user` |
| 16 | Sudden Change in Working Hours | Temporal | 2 | `schedule_shift_hours` |
| 17 | New Device Usage | Device | **3** | `is_new_device` |
| 18 | Multiple Device Usage | Device | **3** | `n_distinct_devices_last_24h` |
| 19 | Download-to-Browse Ratio Anomaly | Ratio | 2 | `downloads_per_page` |
| 20 | Access Failure Rate Spike | Ratio | 2 | `error_rate` |
| 21 | First-Time Section Access | Novelty | 2 | `frac_pages_new_to_user` |
| 22 | Rare Navigation Path | Novelty | **1** | `transition_rarity` |
| 23 | Multi-Behaviour Deviation (~2.5σ × 4) | Composite | **1** | many, weakly |
| 24 | Low-and-Slow Composite (~1.3σ × 6) | Composite | **1** ⚑ | all, very weakly |
| 25 | Cold-Start Population Deviation | Cold start | 2 | population baseline path |

Nine families. Tier 1 = 3, Tier 2 = 19, Tier 3 = 3.

## D.2 Feature space (32 columns → target ~28 after pruning)

`feature_spec_version` moves from `1.0.0` to **`2.0.0`**.

**Block A — Within-session (14)**

| Feature | Serves scenarios |
|---|---|
| `session_duration_min` | 8, 10 |
| `n_page_views` | 1 |
| `n_distinct_pages` | 3 |
| `n_downloads` | 2 |
| `n_failed_logins` | 9 |
| `total_events` | 1 |
| `actions_per_min` | 6 |
| `cv_inter_event_gap` | **7** |
| `page_repeat_ratio` | 3, 4 |
| `downloads_per_page` | **19** |
| `error_rate` | **20** |
| `total_bytes_downloaded` (log1p) | **5** |
| `frac_pages_new_to_user` | **21** |
| `transition_rarity` | **22** |

**Block B — Per-user relative, robust z vs point-in-time baseline (7)**
`z_duration` · `z_page_views` · `z_distinct_pages` · `z_downloads` · `z_failed_logins` · `z_actions_per_min` · `z_total_bytes`

**Block C — Temporal (5)**
`hour_sin` · `hour_cos` · `hour_rarity_for_user` · `weekend_rarity_for_user` · `schedule_shift_hours`

**Block D — Cross-session context (6) — NEW**
`n_sessions_last_24h` · `z_sessions_per_day` · `log_hours_since_prev_session` · `is_new_device` · `n_distinct_devices_last_24h` · `concurrent_session_minutes`

**Total 32.** `is_cold_start` is deliberately **excluded from the vector** and stored as metadata only — feeding it in would let the model learn "cold-start users are different", which is circular.

### The dimensionality cost, stated plainly

Going from 6 scenarios to 25 takes the feature space from 18 to 32 columns. That is a real cost, not a free win: `ARCHITECTURE_PLAN.md` §4.1 notes that Isolation Forest degrades as irrelevant dimensions grow, because random split axes get spent on noise. Three mitigations, all measurable:

1. **Correlation pruning (Phase 2).** Drop one of any pair with |ρ| > 0.95. Likely casualties: `total_events` vs `n_page_views`, `z_page_views` vs `z_distinct_pages`. Expect to land near 28.
2. **`n_estimators` 200 → 300.** More trees, more coverage per feature. Costs seconds.
3. **A feature-ablation study (Phase 3).** Train on Block A only, then A+B, then A+B+C, then all four. Report PR-AUC at each step. This directly measures whether Blocks C and D pay for their dimensions — and it is a genuinely good result to have in the report either way.

Own this in the viva rather than waiting to be asked: *"25 scenarios required 32 features. We measured the cost with an ablation, pruned the correlated ones, and here is the curve."*

## D.3 Every scenario maps to the shared pipeline — verification

Same preprocessing, same Isolation Forest, same ECDF calibration, same bands, same score. Confirming your question 9 and 10 explicitly:

- **All 25 use one feature space.** ✅ Verified above — every scenario names a column in D.2.
- **All 25 use one model.** ✅ No scenario requires a separate estimator.
- **No scenario requires a rule engine.** ✅ Scenarios 12, 17, 18 are near-deterministic, but their *features* are computed deterministically and then scored by the same model as everything else. There is no `if` branch anywhere in the scoring path.
- **No scenario requires a different model class.** ⚠️ **One qualified exception: #22 (Rare Navigation Path).** Sequence structure genuinely wants a Markov or n-gram model. The design sidesteps this by pre-computing the transition matrix **offline** and reducing each session to one scalar that enters the normal vector. So the *scoring* path stays unified, but be honest in the report: this is a first-order approximation of sequence behaviour, not sequence modelling. Full treatment is future scope.

---

# PART E — CHANGES REQUIRED TO THE ARCHITECTURE

Answering your final question: **yes, `ARCHITECTURE_PLAN.md` needs modification.** Nine changes. None alters the stack, the single-model decision, or the calibration approach.

| # | Change | Where | Size | Why |
|---|---|---|---|---|
| **E1** | **Add Block D — cross-session context features** | `ml/src/anomaly_ml/features/context.py` (new); §4.3 | **Large** | Part A.1. Without this, 8 scenarios are undetectable. The single most important change. |
| **E2** | **Session key becomes `(user_id, client_id)`, not `user_id`** | `services/session_assembler.py`; `sessions` table | Medium | Scenario 12 requires two sessions for one user to be open simultaneously. The current assembler permits only one. Without this change, overlapping sessions are structurally impossible to observe. |
| **E3** | **Dual-window baselines: 7-day recent + 90-day long** | `baseline_service.py`; `user_baselines` table | Medium | Scenario 16 (`schedule_shift_hours`) compares recent against long-term. Also mitigates the "boiling the frog" limitation in §12/R4. |
| **E4** | **Page vocabulary + population transition matrix + per-user visited-page set** | new artifact; `user_baselines`; generator | **Large** | Serves scenarios 21 and 22. **The largest complexity add after E1**, because the generator must now simulate navigation over a page *graph* rather than emitting counts. Side benefit: makes the synthetic data materially more realistic. |
| **E5** | **`session_features` grows 18 → 32 named columns** | `db/models.py`; §7.2 | Small | Mechanical. `events` is append-only, so features are recomputable from scratch — bump `feature_spec_version` to `2.0.0` and rebuild. |
| **E6** | **Scenario registry: 6 → 25 injection functions** | `ml/src/anomaly_ml/generator/scenarios.py` | Medium | ~20 lines each, one shared interface. This is why 25 scenarios is affordable — see F.1. |
| **E7** | **Alert deduplication by `(user_id, date, dominant_factor)`** | `services/alert_service.py` | Small | Part A.1's known cost. Prevents five alerts for one day's session-count anomaly. |
| **E8** | **Enriched, balanced evaluation set, separate from training data** | `pipelines/evaluate.py` | Medium | **See F.2 — this is a statistical necessity, not a nicety.** |
| **E9** | **Demo simulator: 25 buttons → 9 family groups** | `pages/LiveDemo.tsx`; `/api/v1/demo/simulate` | Small | 25 buttons is unusable in a live demo. Group by the families in D.1, with a scenario dropdown inside each. |

### Unchanged — no revision needed

The stack (FastAPI · SQLite · SQLAlchemy · React/Vite · Recharts · Flask demo app · joblib) · the single-Isolation-Forest decision · the session as unit of analysis · ECDF calibration and the 0.95/0.99 bands · point-in-time correctness and `test_leakage.py` · the cold-start shrinkage policy · the shared feature-extraction code boundary · the 9-table schema (columns change, tables do not) · all six dashboard pages.

### Revised phase estimates

| Phase | Was | Now | Reason |
|---|---|---|---|
| 1 — Setup + generator | 7 d | **10 d** | E4 page-graph navigation, E6 twenty-five scenarios |
| 2 — Features + baselines | 7 d | **11 d** | E1 Block D, E3 dual-window, E4 per-user page sets, 32-column pruning |
| 3 — ML core (gate) | 10 d | **12 d** | 25-row per-scenario table, ablation study |
| 4 — Backend | 10 d | **11 d** | E2 session key, E7 dedup |
| 5–9 | 35 d | **36 d** | E9 only |
| **Total** | 72 d | **~80 d (≈13 weeks)** | |

### Revised cut order

Unchanged in principle, with the new hard items inserted:

1. SHAP (Phase 8)
2. **Scenario 22 Rare Navigation Path** — drops E4's transition matrix. Saves ~4 days.
3. **Scenario 16 Sudden Schedule Change** — drops E3's dual-window baselines. Saves ~2 days.
4. **Scenario 25 Cold-Start Deviation** — weakest justification (C, #31).
5. CERT external validation (Phase 7)

Cutting items 2–4 leaves **22 scenarios and ~28 features**, still comfortably inside your 20–25 target, and removes both "Hard" ratings from the list. That is a legitimate, pre-planned fallback — decide it now while it is a calm judgement.

**Never cut:** scenarios 23 and 24 (the composites), the R1/R2 rule baselines, `test_leakage.py`, Block D.

---

# PART F — IS 25 REASONABLE FOR A COLLEGE PROJECT?

**Yes — but for a reason worth understanding, and with one statistical consequence that must be handled.**

## F.1 Why 25 is affordable

25 scenarios is *not* 25 units of work, because the scenarios are not the system. The system is:

| Component | Scales with scenario count? |
|---|---|
| Feature extraction | Weakly — 25 scenarios need 32 features, not 25 modules |
| The model | **No.** One Isolation Forest, regardless |
| Preprocessing, calibration, thresholds | **No.** Identical for all |
| Backend, scoring service, database | **No** |
| Dashboard | **No** — one detail page renders any scenario |
| Generator injection functions | **Yes** — but ~20 lines each behind one interface |
| Evaluation table rows | **Yes** — but generated, not hand-written |

The marginal cost of scenario #25 over scenario #6 is roughly **one 20-line generator function plus one row in a results table.** That is why this is tractable and why "25 scenarios" is not the same request as "25 models".

Put differently: your faculty asked for demonstrated *coverage*. Coverage is cheap when the pipeline is shared. It would be ruinously expensive if it weren't — which is itself the argument for the architecture.

## F.2 The one real cost — and it is statistical, not engineering ⚑

This is the finding most likely to be missed, and it invalidates the evaluation if left alone.

The architecture plan specified ~15,000 sessions with a realistic ~3% anomaly rate:

```
15,000 × 3%  =  450 anomalies  ÷  25 scenarios  =  18 per scenario
```

**Eighteen samples is not enough to estimate recall.** With n = 18, a measured recall of 0.72 carries a 95% confidence interval of roughly **±21 percentage points**. Your per-scenario recall table — the most important table in the report — would be almost entirely noise, and two scenarios differing by 15 points would be statistically indistinguishable.

**Fix: separate the training distribution from the evaluation distribution.**

| Set | Size | Anomaly rate | Purpose |
|---|---|---|---|
| **Training** | ~20,000 sessions | **~2.5%, naturally distributed** | Must stay realistic — Isolation Forest's implicit assumption is that anomalies are rare. Enriching this set would teach it that anomalies are normal. |
| **Evaluation** | ~8,000 sessions | **Enriched and balanced: 100 injections per scenario** | Gives ±9 pp confidence intervals — tight enough for per-scenario claims to mean something. |

Two consequences to state explicitly in the report, because a reviewer will look for them:

- **Precision figures from the enriched set are inflated** and must not be quoted as operational precision. Report *recall* per scenario from the enriched set, and report *precision and alert volume* from a separate realistically-distributed holdout. Label both clearly.
- **Report confidence intervals on every per-scenario recall.** A recall column without CIs, over 25 rows at n = 100, invites exactly the question you don't want.

Total generated data rises to ~28,000 sessions (~850k events). Still generates in about three minutes, still a single-digit-megabyte SQLite file.

## F.3 Where the real risk sits

Not in the scenario count. In two places:

- **Scenario 22 (Rare Navigation Path)** — the only item requiring machinery the rest of the project doesn't need: a page graph in the generator, a transition matrix artifact, a new baseline field. It is #2 in the cut order for exactly this reason.
- **Feature dimensionality** — 32 columns is the upper end of comfortable for Isolation Forest. Mitigated and, importantly, *measured* (D.2).

## F.4 Direct answers to your eleven questions

| Q | Answer |
|---|---|
| 1. Which are genuinely distinct? | 19 of 25. Grouped into 9 behavioural families in D.1. |
| 2. Which overlap too much? | Five merge pairs: 1↔6, 7↔10, 13↔14, 16↔17, 21↔22. Correlations in A.2. |
| 3. Which are not actually anomalies? | **#3 (Excessive Login Attempts)** — has no independent existence; it is arithmetically #4 or #13. **#18 (Weekend)** is a genuine deviation but inherently low-precision — keep it and report that honestly. |
| 4. Which are hard to detect reliably? | **#11 (Browsing Sequence)** — needs sequence modelling, approximated by a scalar. **#19 (Working-Hours Change)** — needs dual-window baselines and is self-healing as the rolling baseline adapts. |
| 5. Which need features that overcomplicate things? | **#11** (page vocabulary + transition matrix) and **#22** (would need geo-IP — hence merged away). Everything else uses fields already in your event schema. |
| 6. Remove or replace? | Remove 1 (#3). Merge 5. Replace #10 with a better scenario (Machine-Like Regular Timing). |
| 7. Better anomalies available? | Six, in Part C. Each adds a feature-space region none of the surviving 19 touches. Six others were considered and rejected (C.1). |
| 8. Is 25 reasonable? | **Yes**, because they share one pipeline (F.1). One statistical caveat in F.2 that must be handled. |
| 9. Same feature space and pipeline for all 25? | **Yes** — verified column-by-column in D.2/D.3, **but only after adding Block D (E1).** Without it, 8 scenarios have no home. |
| 10. Does any need a separate model or rules? | **No separate model, no rule engine.** One qualified exception: #22's transition matrix is a Markov structure computed *offline*; its output enters the same vector. Scenarios 12/17/18 are near-deterministic but still flow through the same model — no `if` branch in the scoring path. |
| 11. Do these justify ML over if/else? | **Partly, and you should say exactly that.** ~3 of 25 genuinely require ML (Tier 1). ~19 need per-user baselines, where a per-user z-rule would compete. ~3 need no ML at all. The honest claim — one unified scoring system, plus a measured win on composites that no rule catches — is stronger and survives cross-examination. See A.3. |

---

# PART G — WHAT TO DO NEXT

1. **Review Part A** — the three findings. A.1 (Block D) is the one that changes the build; A.3 (the tiering) is the one that changes what you *claim*.
2. **Decide on scenario 22 (Rare Navigation Path) now, not in Phase 3.** It is the only item that adds machinery nothing else needs. Keeping it: +4 days, +1 Tier-1 scenario, a more realistic generator. Dropping it: 24 scenarios, one fewer hard item, a simpler generator. Both are defensible; deciding late is not.
3. **Send this plus `ARCHITECTURE_PLAN.md` to your reviewer together.** This document only records deltas — it does not restate the architecture.
4. **On approval, Phase 0** is rewriting `feature-spec.md` at version `2.0.0` with formal definitions for all 32 features, and `docs/scenarios.md` with the 25 scenario definitions including their injection parameters (the σ levels for #23 and #24 in particular). Still no code.

---

*End of scenario review v1.0. No implementation started.*
