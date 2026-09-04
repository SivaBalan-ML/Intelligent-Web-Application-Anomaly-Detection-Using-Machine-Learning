# Feature Specification

**Version `2.0.0`** · 32 features · unit of analysis: **one completed session**

Defined in [`features/spec.py`](../features/spec.py), which is the single source of truth for the list and its order.

---

## The idea in one line

Block A says **what the user did**. Block B says **how far that sits from what *they* normally do**. Blocks C and D add **when** it happened and **what else was going on around it**.

Measured on the real data (normal sessions only, cold-start excluded):

| persona | avg raw events | avg `z_page_views` |
|---|---|---|
| light | 6.0 | −0.63 |
| moderate | 17.4 | −0.24 |
| night_shift | 22.1 | −0.12 |
| heavy | 57.2 | +0.41 |

Raw behaviour spans **9.5×**; the relative feature spans **1.05σ**. Every user is measured against their own normal, which is exactly why no global threshold appears anywhere in this design.

---

## Block A — within-session (14)

Measurable from the session's own activities. `frac_pages_new_to_user` and `transition_rarity` additionally consult history/frozen artifacts.

| # | Feature | Definition | Why |
|---|---|---|---|
| 1 | `session_duration_min` | `(ended_at − started_at)` in minutes | Long-session scenarios |
| 2 | `n_page_views` | count of `PAGE_VIEW` | Volume |
| 3 | `n_distinct_pages` | distinct `page_path` | Breadth — a crawler hits many *different* pages |
| 4 | `n_downloads` | count of `DOWNLOAD` | Volume |
| 5 | `n_failed_logins` | count of `LOGIN_FAILED` | Credential-guessing |
| 6 | `total_events` | all activities in the session | Overall volume |
| 7 | `actions_per_min` | `total_events / max(duration_min, 1)` | Rate. Denominator guarded so a 10-second session cannot report thousands/min |
| 8 | `cv_inter_event_gap` | `std(gaps) / mean(gaps)` | **Regularity.** Humans burst-and-pause (cv ≈ 1.0); scripts fire evenly (cv ≈ 0.03). Using the *coefficient* not the raw std makes it independent of speed, so it isn't a restatement of #7 |
| 9 | `page_repeat_ratio` | `n_page_views / max(n_distinct_pages, 1)` | Separates breadth (#3) from repetition |
| 10 | `downloads_per_page` | `n_downloads / max(n_page_views, 1)` | Grabbing files without browsing |
| 11 | `error_rate` | share of activities with status 401/403/404 | Hitting unavailable resources |
| 12 | `log_total_bytes` | `log1p(sum(bytes_transferred))` | Data volume. `log1p` because one 240 MB file would otherwise dominate the range |
| 13 | `frac_pages_new_to_user` | distinct pages never seen in *earlier* sessions ÷ distinct pages | Novelty. Distinct from #3: you can visit 3 pages and have seen none of them |
| 14 | `transition_rarity` | mean `−log P(page→page)` under the frozen population transition matrix | Route rarity — the only feature using page *order* |

## Block B — per-user relative deviation (7)

Robust z-score against this user's point-in-time baseline:

```
z = (value − median_user) / (1.4826 · MAD_user + 0.5)      clipped to ±20
```

`z_duration` · `z_page_views` · `z_distinct_pages` · `z_downloads` · `z_failed_logins` · `z_actions_per_min` · `z_total_bytes`

Three deliberate choices:

- **`1.4826`** makes MAD a consistent estimator of σ for normal data, so z reads on the familiar sigma scale.
- **Median/MAD, not mean/std.** If a user's history already contains one 300-download session, the mean and std both jump — and the inflated scale makes the *next* unusual session look ordinary. The anomaly would hide the anomaly. Median/MAD tolerate up to 50% contamination.
- **`+0.5` epsilon and ±20 clip.** A user who downloads exactly 2 files every session has MAD = 0. Without epsilon that's a division by zero; without the clip, a near-zero scale yields a z in the thousands, and Isolation Forest picks split points uniformly across a feature's range, so one extreme value would waste that dimension's entire split budget.

### The central example, as executable test

`tests/test_baseline.py::test_the_central_project_example`

| | history | this session | median | scale | **z** |
|---|---|---|---|---|---|
| User A | 3–6 actions | 20 | 4.5 | 0.74 | **+12.49** |
| User B | 40–55 actions | 70 | 48.5 | 4.45 | **+4.35** |

A's smaller absolute number is **2.9× more deviant** than B's larger one. Honest reading: 70 is *somewhat* elevated for B too — their history is tight (MAD = 3). What matters is the ranking, and the test asserts relative ordering rather than an invented cut-off.

## Block C — temporal (5)

| Feature | Definition |
|---|---|
| `hour_sin`, `hour_cos` | `sin/cos(2π·hour/24)`. Cyclic — raw hour would put 23:00 and 00:00 23 units apart |
| `hour_rarity_for_user` | `1 − P(4-hour bucket \| user)`, Laplace-smoothed over 6 buckets |
| `weekend_rarity_for_user` | `1 − P(weekend \| user)` on weekends; `0.0` on weekdays |
| `schedule_shift_hours` | circular distance between the user's mean active hour over 7 days vs the full baseline window (0–12) |

**`hour_rarity_for_user` is per-user by construction.** A global "night is suspicious" rule would flag every night-shift worker on every shift. Measured on real data, night_shift users have the *lowest* mean hour-rarity of any persona (0.584 vs 0.671–0.734). Two tests enforce this: `test_night_shift_user_is_not_penalised_for_working_at_night` and `test_same_hour_is_rare_for_a_day_worker_but_not_for_a_night_worker`.

`schedule_shift_hours` uses a **circular mean** — averaging [23, 0, 1] arithmetically gives 8am, which is nowhere near when the user works.

## Block D — cross-session context (6)

| Feature | Definition |
|---|---|
| `n_sessions_last_24h` | user's sessions started in the preceding 24h |
| `z_sessions_per_day` | robust z of today's count vs the user's own daily rhythm |
| `log_hours_since_prev_session` | `log1p(hours since previous session start)` |
| `is_new_device` | 1 if this device was never used in an earlier session |
| `n_distinct_devices_last_24h` | distinct devices in the preceding 24h |
| `concurrent_session_minutes` | overlap with an *earlier* session still open when this began |

Eight of the 25 scenarios are not properties of a single session (`too many sessions`, `overlapping sessions`, `activity after dormancy`, …). Rather than build a second model at a different time granularity, this block attaches a little recent-history context to the session row. **One unit of analysis, one feature vector, one model.**

---

## Point-in-time correctness

> A session's features may only use information that existed **before that session started.**

Leakage is the failure mode that produces no error message: the model appears to work, the metrics look excellent, and every number in the report is invalid. Two distinct mechanisms guard it.

### 1. Per-user — structural, not filtered

A `WHERE ended_at < ...` filter is a line of code that can be written wrong and fails silently. Instead, each user's sessions are walked in chronological order and a session joins the history **only after** its features are emitted:

```python
for session in chronological_order(user_sessions):
    features = extract(session, baseline)   # baseline has no idea
    emit(features)                          #   this session exists
    baseline.add_session(session)           # only now does it
```

There is no code path by which a later session can enter the baseline early. `UserBaseline.assert_can_score` is an independent second guard that raises if a future refactor ever shuffles the order.

### 2. Population — frozen artifacts

The population baseline and page-transition matrix are fitted **once** from a 14-day warm-up window and frozen to `artifacts/population_baseline.json`. They are loaded, never recomputed.

> **This caught a real bug.** The artifacts were originally refitted on every build, so new sessions landing inside the warm-up window silently changed the features of *older* sessions. `test_future_sessions_cannot_change_earlier_features` failed on `transition_rarity` and exposed it. Freezing is also what production does — the population baseline ships inside the trained model bundle.

### Two deliberately different cutoffs

| Used for | Rule | Why |
|---|---|---|
| Baseline **statistics** | sessions that **ended** before this one started | You need *final* counts; a still-running session hasn't finished accumulating |
| Session **counts** | sessions that **started** before this one started | You know a login happened as soon as it happens |

### Documented limitation

For a pair of overlapping sessions, only the **later** one reports `concurrent_session_minutes > 0`. When the first begins, the second hasn't started — a real-time system genuinely cannot know. Detecting it on the earlier session would require information from the future.

---

## Cold start

No user is ever given a fabricated personal baseline. Statistics are shrunk toward the population:

```
w    = n / (n + 10)
stat = w · user_stat + (1 − w) · population_stat
```

| n prior sessions | w | Effective behaviour |
|---|---|---|
| 0 | 0.00 | Pure population |
| 5 | 0.33 | Mostly population |
| 10 | 0.50 | Even blend |
| 30 | 0.75 | Mostly personal |
| 90 | 0.90 | Essentially personal |

A James–Stein style estimator. `is_cold_start` is set below 10 prior sessions. In the current data, **608 of 3,639** sessions are cold-start.

**`is_cold_start` is stored as metadata but is NOT a model feature.** Feeding it in would let the model learn "new users are different," which is circular.

---

## Label separation

Scenario labels live in their own table (`scenario_labels`) and are read **nowhere** in the `features/` package or `scripts/build_features.py`. Isolation Forest trains *without* labels; they exist only to score it in Phase 3.

Three tests enforce this:
- `test_feature_matrix_contains_no_label_columns` — no column may match `anomal|scenario|label|persona`
- `test_features_are_identical_with_and_without_labels` — deleting every label changes no feature value, proving labels aren't read rather than merely not output
- `test_scenario_labels_live_in_a_separate_table` — no label column on `sessions` or `session_features`

---

## Modules

| File | Responsibility |
|---|---|
| `features/spec.py` | Canonical feature list, order, and every tuning constant |
| `features/within_session.py` | Block A |
| `features/baseline.py` | Robust statistics, `UserBaseline`, `PopulationBaseline`, shrinkage |
| `features/relative.py` | Blocks B and C, `robust_z` |
| `features/context.py` | Block D, `SessionHistory` |
| `features/transitions.py` | Page-transition model |
| `features/artifacts.py` | Freezing / loading population artifacts |
| `features/assemble.py` | The chronological pipeline |

Storage: `session_features` table, **named columns** (not a JSON blob) so it can be inspected in plain SQL during a demo.

## Commands

```bash
.venv\Scripts\python.exe -m scripts.build_features
```

`--refit` refits the frozen artifacts — **only** after regenerating the data from scratch. `--show N` prints full vectors; `--csv PATH` exports.

---

## Known limitations

1. **`transition_rarity` is first-order only.** It models pairs of consecutive pages and cannot represent longer patterns. Proper sequence modelling needs higher-order Markov chains, n-grams, or a recurrent network — a different model class that wouldn't fit a flat vector. Reducing a route to one scalar is a deliberate approximation, not sequence modelling.
2. **Overlap detection is one-sided** (see above).
3. **32 features is the upper end for Isolation Forest**, which degrades as irrelevant dimensions grow because random split axes get spent on noise. Phase 3 should run correlation pruning (drop one of any pair with |ρ| > 0.95 — `total_events`/`n_page_views` are the likely casualties) and a block ablation to measure whether C and D earn their dimensions.
4. **`frac_pages_new_to_user` is 0.0 for a user with no history**, not 1.0. Every page is technically new, but reporting 1.0 would make every first session look maximally novel while saying nothing about behaviour.
5. **The night-shift guarantee is at feature level.** `hour_rarity_for_user` is per-user by construction, but `hour_sin`/`hour_cos` are absolute, so the *model* could still learn a population-level time preference. Verifying that is Phase 3's job.

---

## Test coverage

**81 tests pass** (36 from Phase 1, 45 added here).

| File | Covers |
|---|---|
| `tests/test_leakage.py` (14) | Future / current-session / label / population leakage, determinism, artifact round-trip |
| `tests/test_baseline.py` (15) | Robust stats, contamination resistance, shrinkage curve, the central example, circular time |
| `tests/test_features.py` (16) | Hand-computed Block A, timing regularity, night shift, Block D, transitions, edge cases |
