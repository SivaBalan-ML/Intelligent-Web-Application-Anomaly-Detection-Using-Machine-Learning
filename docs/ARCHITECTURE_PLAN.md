# Intelligent Web Application Anomaly Detection Using Machine Learning
## Architecture & Development Plan (v1.0 — for independent technical review)

**Status:** Design only. No implementation started.
**Target environment:** Windows 11, Python 3.13 (`py` launcher), Node 24.19, npm 11.17, git 2.55.

---

# SECTION 0 — EXECUTIVE SUMMARY AND DECISIONS THAT DIFFER FROM THE BRIEF

Read this section first. It contains the design decisions a reviewer should attack hardest, and the places where I am deliberately *not* doing what the brief asked.

## 0.1 The one insight the whole project hangs on

The brief contains its own hardest requirement, in Section 3:

> User A normally performs 3–6 activities, then suddenly performs 20.
> User B normally performs 40–55 activities, then performs 70.
> A single fixed threshold cannot properly understand both users.

This is correct, and it has a consequence the brief does not draw out:

**An Isolation Forest trained on raw absolute counts (`n_downloads`, `n_page_views`, …) CANNOT satisfy this requirement either.** It is a *global* outlier detector. It learns the population distribution. Trained on absolute counts, User A's 20 actions sits comfortably inside the population's normal range (User B does 50 routinely), so it is scored normal. Meanwhile every session from a legitimately high-volume user gets flagged. The model degenerates into exactly the "if count > X then anomaly" rule the brief forbids — just with the threshold learned instead of typed.

**The fix, and the core technical contribution of this project:** the feature vector must contain **per-user relative deviation features**, not just absolute counts. Each session is described partly by what the user *did*, and partly by how far that sits from **that specific user's own historical baseline**, measured in robust units.

```
z_downloads = (downloads_this_session − median_u(downloads)) / (1.4826 × MAD_u(downloads) + ε)
```

Then a single global Isolation Forest is trained not on "how much activity", but on **"what does a normal deviation-profile look like"**. User A at 20 actions has z ≈ +11. User B at 70 has z ≈ +2.4. Same model, same threshold, correct answer for both.

This is the standard UEBA (User & Entity Behaviour Analytics) formulation. It is the answer to "why ML and not a threshold?", and it is what makes the project defensible. Everything downstream — the schema, the baseline table, the point-in-time correctness requirement, the cold-start policy — exists to support this.

## 0.2 Unit of analysis: the completed session

The brief never states what a single row fed to the model represents. This is the largest unstated decision in the project and everything follows from it.

| Candidate unit | Verdict |
|---|---|
| One raw event (a click) | Rejected. A single click has no behavioural signature. Nothing to learn. |
| One user-day rollup | Rejected as the primary unit. You would have to wait a day to demo anything. |
| **One completed session** | **Selected.** |

A session has natural boundaries (login → logout or idle timeout), a natural duration, and natural counts. It is the smallest object that carries behaviour. It also scores in under a millisecond, which makes a live viva demo possible.

**Session close rule:** explicit `LOGOUT` event, OR 30 minutes of inactivity, detected by a background sweeper running every 60 seconds.

A secondary user-day model is described in Future Scope and is deliberately **not** built.

## 0.3 Decisions that depart from the brief

| # | Brief said | Plan says | Why |
|---|---|---|---|
| 1 | Frontend: React / **Next.js** / TS | **React + TypeScript + Vite (SPA)** | There is no SSR requirement, no SEO requirement, no server-rendered data need. Next.js adds a second Node runtime to install, run, explain and debug on demo day. Vite is one dev server and one build command. |
| 2 | DB: **PostgreSQL** or lightweight | **SQLite via SQLAlchemy**, Postgres as a connection-string change | SQLite is a file. It ships in the repo, needs zero install on the examiner's machine, and cannot fail to start during the viva. SQLAlchemy keeps Postgres one env-var away if the rubric demands a server DB. This removes the single most common demo-day failure. |
| 3 | CIC-IDS2017 was previously discussed | **Rejected outright** | Its features are network-flow statistics (packet lengths, inter-arrival times, TCP flags, flow bytes/s). It has no user identity, no session semantics, no pages, no downloads. There is no honest mapping to web-application behaviour. Detail in §3.2. |
| 4 | "Anomaly Score: 0.91" | **Requires an explicit calibration step** | scikit-learn's `IsolationForest` does not emit a 0–1 score. `score_samples()` returns a negated normalised path length, roughly in `[−0.5, 0]`, unbounded and not a probability. A 0.91 must be *constructed*. See §4.6. |
| 5 | 13 candidate behavioural features listed | **Pruned to 18, with 4 rejected and 3 optional** | Several listed features are redundant, unmeasurable in a demo (`n_uploads` needs a whole upload path built for one column), or are not raw features at all — "recent activity vs historical activity" *is* the relative feature block, not an extra column. Isolation Forest also degrades with irrelevant dimensions (§4.3). |
| 6 | "You may suggest alternatives for comparison" | **Baseline comparison is mandatory, not optional** | Without a head-to-head against a static threshold rule and a per-user z-score rule, the question "why ML?" has no evidence behind it. This is the single most valuable experiment in the project and it goes in Phase 3, not at the end. |
| 7 | Alerts / dashboard "real time" | **HTTP polling, no WebSockets** | 5-second polling is visually indistinguishable in a demo and removes an entire class of connection-lifecycle bugs. |

## 0.4 What a reviewer should attack

I am listing these so the review is efficient. These are the genuinely soft points:

1. **Synthetic data circularity** (§3.4) — I write the generator *and* the detector. Mitigated by three specific measures, but it remains the project's biggest epistemic weakness.
2. **Point-in-time correctness of baselines** (§4.4) — if a session contributes to the baseline it is scored against, results are inflated and invalid. Easy to get wrong silently.
3. **`contamination` as hidden label leakage** (§4.7) — tuning it against labels invalidates the evaluation.
4. **MAD = 0 division** (§4.3) — a user whose download count is always exactly 2 produces MAD 0 and an infinite z-score. Real bug, real crash.
5. **Small-n baselines** (§4.5) — MAD over 5 sessions is noise. Requires shrinkage toward the population baseline.
6. **Explanation vs. explainability** (§6.4) — the per-feature deviation panel is a *proxy*, not a true model attribution. I say so rather than overclaim.

---

# SECTION 1 — FINAL SYSTEM ARCHITECTURE

## 1.1 Component diagram

```
+---------------------------------------------------------------------------+
| EVENT SOURCES                                                             |
|                                                                           |
|  +--------------------+   +----------------------+   +-----------------+  |
|  | demo-app (Flask)   |   | synthetic generator  |   | CERT replay     |  |
|  | real browser use   |   | (bulk history + live |   | (offline, for   |  |
|  | login/browse/dl    |   |  scenario injection) |   |  validation)    |  |
|  +---------+----------+   +----------+-----------+   +--------+--------+  |
+------------|-------------------------|-----------------------|------------+
             |    POST /api/v1/events (batched, validated)     |
             +-----------------+-------------------------------+
                               v
+---------------------------------------------------------------------------+
| BACKEND - FastAPI (single process, Python)                                |
|                                                                           |
|  +-----------------+                                                      |
|  | Ingest API      |--> events (append-only)                              |
|  +-----------------+                                                      |
|                                                                           |
|  +-------------------------------------------------------------------+    |
|  | BACKGROUND: idle-session sweeper (every 60s)                      |    |
|  |   1. find sessions idle > 30 min or with LOGOUT  -> close them    |    |
|  |   2. FeatureExtractor  --> session_features                       |    |
|  |        (imports the SAME code the training pipeline uses)         |    |
|  |   3. BaselineService: read user_baselines AS OF session start     |    |
|  |        (point-in-time; excludes the session being scored)         |    |
|  |   4. ScoringService: preprocessor -> IsolationForest ->           |    |
|  |        raw score -> ECDF calibration -> 0..1 -> band              |    |
|  |   5. write session_scores (+ top contributing factors JSON)       |    |
|  |   6. if band >= SLIGHTLY_UNUSUAL -> create alert                  |    |
|  |   7. update user_baselines with this now-historical session       |    |
|  +-------------------------------------------------------------------+    |
|                                                                           |
|  +-----------------+  +--------------+  +-----------+  +--------------+   |
|  | Read API        |  | Model API    |  | Alert API |  | Demo API     |   |
|  | stats/anomalies |  | card, train, |  | ack/notes |  | simulate,    |   |
|  | sessions/users  |  | versions,eval|  |           |  | reset        |   |
|  +-----------------+  +--------------+  +-----------+  +--------------+   |
|                                                                           |
|  In-process model registry: active bundle loaded ONCE at startup          |
+---------------+-----------------------------------+-----------------------+
                | SQLAlchemy                        | joblib load
                v                                   v
      +-------------------+              +-------------------------+
      | SQLite / Postgres |              | ml/artifacts/models/    |
      | 8 tables (see S7) |              | if_v3_20260901.joblib   |
      +-------------------+              |  {preproc, model,       |
                                         |   ecdf, thresholds,     |
                                         |   feature_spec_version} |
                                         +-----------^-------------+
                                                     | written by
                                         +-----------+-------------+
                                         | ml/ TRAINING PIPELINE   |
                                         | (offline, CLI)          |
                                         | generate -> features -> |
                                         | train -> calibrate ->   |
                                         | evaluate -> persist     |
                                         +-------------------------+
                | REST + JSON
                v
+---------------------------------------------------------------------------+
| FRONTEND - React + TypeScript + Vite (SPA), polling every 5s              |
|  Overview | Anomalies | Session Detail | Users | Model | Live Demo        |
+---------------------------------------------------------------------------+
```

## 1.2 The critical shared-code boundary

```
        ml/src/features/   <- ONE implementation of feature extraction
             ^                        ^
             |                        |
      training pipeline        backend scoring service
      (offline, batch)          (online, per session)
```

`ml/` is installed into the backend's environment as an editable local package (`pip install -e ./ml`). The backend **imports** feature extraction; it never reimplements it.

**Why this matters:** if training computes `actions_per_min = events / duration` and serving computes `events / max(duration, 1)`, every production score is silently wrong. This is called train/serve skew and it is the most common way real ML systems fail. A `feature_spec_version` string is stored in both the model artifact and every `session_features` row; the scoring service refuses to score if they disagree.

## 1.3 Request/data flow, end to end

| Step | Actor | Action | Latency |
|---|---|---|---|
| 1 | demo-app | user clicks → `POST /api/v1/events` (batch of 1–20) | ~5 ms |
| 2 | backend | Pydantic validation → insert into `events` | ~2 ms |
| 3 | sweeper | 30-min idle or LOGOUT → close session | ≤60 s lag |
| 4 | sweeper | extract 18 features | ~3 ms |
| 5 | sweeper | fetch point-in-time baseline, compute relative block | ~2 ms |
| 6 | sweeper | scale → `score_samples()` → ECDF → band | <1 ms |
| 7 | sweeper | write `session_scores`, maybe `alerts` | ~3 ms |
| 8 | sweeper | fold session into `user_baselines` | ~2 ms |
| 9 | frontend | poll picks it up | ≤5 s |

**Worst-case time from anomalous action to dashboard alert: ~65 seconds.** For the live demo, `POST /api/v1/demo/simulate` forces an immediate session close and score, bringing it under 2 seconds.

---

# SECTION 2 — TECHNOLOGY STACK AND JUSTIFICATION

| Layer | Choice | Justification | Rejected alternative & why |
|---|---|---|---|
| ML | **scikit-learn 1.5.x**, pandas 2.2.x, NumPy 2.x, joblib | `IsolationForest`, `OneClassSVM`, `LocalOutlierFactor` all live in one library with one API, so the comparison study in Phase 3 is ~20 lines. Universally recognised by examiners. | PyOD — broader algorithm set but an extra dependency for no capstone benefit. |
| Backend | **FastAPI + Uvicorn** | Same language as the model, so no cross-process serving, no gRPC, no ONNX export — the model is a Python object in memory. Pydantic validates the ingest endpoint for free, which matters because that endpoint accepts untrusted external data. Auto-generated OpenAPI docs at `/docs` are a free viva artifact. | Flask — no built-in validation, no schema docs. Django — ORM + admin + auth is far more framework than needed. |
| ORM | **SQLAlchemy 2.x** | Makes the SQLite→Postgres decision reversible via one connection string. | Raw SQL — locks you to one dialect and makes the swap a rewrite. |
| DB | **SQLite** (dev/demo), Postgres-ready | Zero install, file-based, committed to the repo as a seeded demo DB. Handles ~10⁵ sessions comfortably. Removes the highest-probability demo failure. | Postgres — needs a running server on the examiner's machine or a Docker daemon. Real risk, no capstone benefit. |
| Frontend | **React 18 + TypeScript + Vite** | TypeScript catches API-contract drift at compile time, which matters when the backend has ~18 endpoints. Vite dev server starts in <1 s. | Next.js — see §0.3. |
| Data fetching | **TanStack Query** | `refetchInterval: 5000` gives the entire live-alert feature in one config line, plus caching and loading states. | Manual `useEffect` + `setInterval` — reimplements this badly. |
| Charts | **Recharts** | Declarative React components; covers line, bar, area, pie, radar and scatter — every chart in §6. | Chart.js — imperative canvas API, awkward React lifecycle. D3 — far too low-level for this. |
| Demo app | **Flask + Jinja2** | Deliberately a *different, smaller* stack so it is visibly a separate monitored application rather than part of the platform. ~150 lines total. | Reusing FastAPI — blurs the boundary the architecture is meant to demonstrate. |
| Testing | **pytest**, FastAPI TestClient, **Vitest** + React Testing Library, **Playwright** (2 E2E flows only) | Standard. The ML-specific tests in §10 are the interesting part. | — |
| Explainability | Per-feature deviation attribution (core) + **SHAP TreeExplainer** (optional, Phase 8) | See §6.4 for the honest distinction between these two. | LIME — slower, less principled for tree ensembles. |

**Explicitly excluded:** Docker, Kubernetes, Kafka, Redis, Celery, MLflow, DVC, Airflow, WebSockets, microservices, cloud anything. Justification in §13.

**Python version note:** 3.13.0 is installed. scikit-learn ≥1.5.2 and pandas ≥2.2.3 ship 3.13 wheels, so this works. If any transitive dependency lacks a 3.13 wheel and tries to build from source (which needs a C compiler this machine may not have), fall back to Python 3.12. Decide this in Phase 1, not Phase 5.

---

# SECTION 3 — DATA STRATEGY

## 3.1 What data the model actually requires

Working backwards from §0.1 and §0.2, the pipeline needs an event stream where every event carries **at minimum**:

| Field | Required for | Non-negotiable? |
|---|---|---|
| `user_id` | The entire per-user baseline concept | **Yes.** Without stable user identity there is no "that user's normal", and the project collapses to global outlier detection. |
| `timestamp` | Duration, inter-event gaps, hour-of-day, ordering | **Yes.** |
| `session_id` (or derivable) | The unit of analysis | **Yes** (derivable from user + idle gap if absent). |
| `event_type` | Distinguishing page view from download from failed login | **Yes.** |
| `device_id` / user-agent hash | New-device and multi-device features | Strongly preferred. |
| `page_path` | Distinct-page counts | Preferred. |
| `bytes` / `status_code` | Optional refinements | Optional. |

And critically: **enough history per user** — roughly 20+ sessions per user before that user's baseline is statistically meaningful (§4.5).

This requirement list is the filter used to accept or reject every candidate dataset below. A dataset without stable per-user identity is disqualified regardless of popularity.

## 3.2 Public dataset audit

| Dataset | What it actually contains | Has `user_id`? | Verdict |
|---|---|---|---|
| **CIC-IDS2017** | Network flow records: fwd/bwd packet lengths, flow IAT, TCP flag counts, flow bytes/s. Labels are attack *categories*. | No — only IP pairs | **Reject.** These are transport-layer statistics. Mapping "Bwd Packet Length Std" to "user behaviour" would be dishonest. Also, using it drags the project into the attack-classifier category the brief explicitly forbids (§18). |
| **NSL-KDD / KDD Cup 99 / UNSW-NB15** | Same class of network-connection features, older. | No | **Reject.** Same reason. |
| **LANL Auth (2015)** | Authentication events, user↔computer, 58 days, real. Genuinely user-behavioural. | Yes (pseudonymised) | **Reject for primary use.** It is auth-only — no pages, no downloads, no session content. ~1.6 billion events. Too narrow and too large. |
| **NASA-HTTP / Calgary-HTTP / EPA-HTTP logs** | Real Apache access logs. Real HTTP request patterns, real timing. | No — IP only, no login | **Use as a calibration reference, not as training data.** Genuinely useful for making the generator's inter-arrival and session-length distributions realistic (§3.4). |
| **Loghub (HDFS, BGL, OpenStack)** | System/infrastructure logs. Suited to log-sequence anomaly detection (DeepLog-style). | No | **Reject.** Wrong problem shape. |
| **CMU/SEI CERT Insider Threat, r4.2** | 18 months of per-employee activity: `logon.csv`, `http.csv`, `file.csv`, `device.csv`, `email.csv`. ~1,000 users. Labelled insider-threat scenarios with named answer keys. | **Yes — stable, per-user, longitudinal** | **Accept as the external validation track.** See §3.3. |

## 3.3 CERT r4.2 — why it is the right secondary track

CERT is the only public dataset that satisfies the §3.1 filter. It is corporate-employee behaviour rather than web-app-user behaviour, but the behavioural semantics map cleanly and honestly:

| CERT event | Project event | Mapping honesty |
|---|---|---|
| `logon.csv` Logon/Logoff | `LOGIN` / `LOGOUT` | Direct. |
| `http.csv` URL visit | `PAGE_VIEW` | Direct. |
| `file.csv` file open/copy | `DOWNLOAD` | Good — a file copied to removable media is behaviourally the analogue of a bulk download. |
| `device.csv` USB connect | `DEVICE_ATTACH` | Feeds new-device / multi-device features. |
| `email.csv` | *(unused)* | No analogue. Dropped rather than forced. |

**What CERT buys the project:** independent, *real*, *labelled* behaviour. When an examiner says "your data is fake, so your results are meaningless" — which is the single most likely attack — the answer is a metrics table from a dataset neither you nor your generator produced.

**Honest caveats to state in the report, not hide:**
- CERT's labels are **scenario-level** (a named insider, a date range), not session-level. Converting them into per-session labels requires an explicit, documented rule (any session overlapping a labelled malicious window = positive). This rule inflates the positive count and must be disclosed.
- CERT anomalies are insider-threat scenarios (data exfiltration, after-hours snooping, disgruntled-employee behaviour). Three of the six scenarios in §3.5 have direct CERT analogues; the others do not. Report per-scenario, not aggregate.
- Full r4.2 is multi-gigabyte. **Use a sampled slice**: ~150 users × 6 months, retaining all labelled malicious users plus a random sample of benign ones. Document the sampling.

**Sequencing note:** CERT is Phase 7. It is the highest-credibility item but also the one to cut first if the schedule slips, because the project is still coherent without it. Do not let it block Phases 1–6.

## 3.4 The synthetic generator (primary track) — and its circularity problem

The primary training and demo data comes from a purpose-built generator, because no public dataset provides web-application sessions with user identity *and* controllable labelled behavioural anomalies.

### Design

**Personas.** ~200 users drawn from 4 persona classes with different behavioural parameters — this is what makes the §0.1 argument demonstrable:

| Persona | Share | Sessions/day | Pages/session | Downloads/session | Active hours |
|---|---|---|---|---|---|
| Light reader | 45% | 0.6 | Poisson(4) | Poisson(0.4) | 09–18, weekdays |
| Regular worker | 35% | 1.8 | Poisson(14) | Poisson(2) | 08–19, weekdays |
| Power user / analyst | 15% | 3.5 | Poisson(48) | Poisson(9) | 07–21, incl. Saturday |
| Night-shift ops | 5% | 1.2 | Poisson(20) | Poisson(3) | 22–06 |

Each individual user also gets per-user jitter on these parameters, so users within a persona are not identical.

**Temporal realism.** Session start times follow a diurnal intensity curve, weekday/weekend modulation, and a per-user preferred-hour distribution. Inter-event gaps are log-normal (matching real access-log behaviour: bursts of clicks separated by reading pauses), *not* uniform.

**Volume.** ~200 users × 45 days ≈ 12,000–15,000 sessions, ≈ 450,000 events. Large enough for meaningful evaluation, small enough that a full regenerate-and-retrain cycle takes under two minutes on a laptop.

**Anomaly injection rate:** ~3% of sessions, distributed across the six scenarios in §3.5. Injected as *behavioural* changes to a user's simulated actions, never as perturbations of a feature vector.

### The circularity problem, stated plainly

I write the generator. I write the detector. If the generator's notion of "anomalous" is the same as the detector's notion of "anomalous", high scores prove nothing. A sharp examiner will find this. Four concrete mitigations:

1. **Schema firewall.** The generator emits raw *events* conforming to the event schema in §7. It has no import of, and no knowledge of, the feature list or the model. Enforced by a lint rule: nothing under `ml/src/generator/` may import from `ml/src/features/` or `ml/src/models/`. This is testable and is tested (§10).
2. **Behavioural, not feature-space, injection.** A scenario is written as "this user logs in at 03:14 from an unseen device and downloads 40 documents over 90 minutes." It is *not* written as "set `z_downloads` to 12." The features are whatever falls out of simulating that behaviour.
3. **Distributional calibration against real logs.** Session length, requests per session, and inter-arrival gap distributions for the *normal* population are fitted to a real Apache access log (NASA-HTTP), not invented. The fitted parameters and a QQ-plot comparison go in the report. This means the "normal" the model learns is grounded in real traffic.
4. **The CERT track (§3.3)** is the independent check that does not depend on any of the above.

**Residual risk, disclosed:** even with all four, the generator embodies assumptions about what normal looks like. The correct claim in the report is *"the model detects the injected behavioural scenarios, and generalises to CERT's real labelled scenarios at rate X"* — not *"the model detects anomalies."*

## 3.5 Anomaly scenarios (the six that get built)

The brief lists ten examples. Ten separate scenario implementations is scope creep with heavy overlap. These six span the same behavioural space with no redundancy, and each maps to a distinct region of feature space:

| # | Scenario | Behaviour injected | Primary features driven | Brief items covered |
|---|---|---|---|---|
| S1 | **Bulk exfiltration** | 30–60 downloads in one session vs a user norm of 0–5 | `z_downloads`, `n_downloads`, `session_duration_min` | 3 |
| S2 | **Credential stuffing / brute force** | 15–40 `LOGIN_FAILED` then a success | `n_failed_logins`, `z_failed_logins` | 1, 5 |
| S3 | **Automated scraping** | 200+ distinct pages, near-constant ~0.4 s gaps | `n_distinct_pages`, `actions_per_min`, `std_inter_event_sec` (very low) | 2, 6, 9 |
| S4 | **Off-hours access** | Normal volume, but at 03:00 for a user who has never been active before 08:00 | `hour_rarity_for_user`, `hour_sin/cos` | 7 |
| S5 | **Account sharing / takeover** | Same account, 3–4 device fingerprints in one session, overlapping activity | `is_new_device`, `n_distinct_devices` | 8 |
| S6 | **Low-and-slow composite** | Every single feature only mildly elevated (~1.5–2σ): slightly more pages, slightly longer, slightly odd hour, one new device. **No individual feature crosses any sensible threshold.** | All, weakly | 4, 10 |

**S6 is the most important scenario in the project.** It is the one that a threshold rule provably cannot catch and a multivariate model can. If the Isolation Forest beats the rule baselines anywhere, it beats them here. The evaluation must report S6 recall separately and prominently — it is the empirical proof of the "why ML?" claim.

Conversely: expect the rule baseline to do *well* on S1 and S2, which are single-feature-dominant. Report that honestly. "IF wins on composite scenarios, ties on single-feature scenarios" is a credible, defensible result. "IF wins everything" would look fabricated.

## 3.6 Demo web application (Track C)

A ~150-line Flask app: login form, a document list, page navigation, file download links, logout. Every action fires `POST /api/v1/events`.

Its purpose is **not** to generate training data. It exists so that during the viva you can demonstrate that the pipeline consumes real HTTP traffic from a real browser, not a CSV replay. It closes the loop in the brief's Section 6 diagram.

## 3.7 Train / validation / test splitting

**Split by time, never randomly.** Behavioural data has temporal structure — user baselines evolve, and a random split lets a user's future sessions inform the baseline used to score their past sessions. That is leakage and it inflates every metric.

| Split | Days | Purpose | Labels used? |
|---|---|---|---|
| Baseline warm-up | 1–14 | Establish per-user baselines only. Not scored, not trained on. | No |
| **Train** | 15–35 | Fit preprocessor + Isolation Forest. | **No — training is unsupervised** |
| Validation | 36–42 | Select thresholds/bands, compare candidate models | Yes |
| Test | 43–49 | Final reported metrics. Touched **once**. | Yes |

Two rules stated explicitly for the reviewer:

- **Labels never enter training.** Isolation Forest is fit on the unlabelled train split. Labels exist solely for evaluation. This is a semi-supervised / one-class setting, not supervised classification.
- **The warm-up window exists because of §4.5.** Without it, every user in the first weeks of the train split is in cold start, and the relative feature block is mostly population fallback — which would make the training distribution unrepresentative of serving conditions.

---

# SECTION 4 — ML ARCHITECTURE

## 4.1 Why Isolation Forest

| Property | Relevance here |
|---|---|
| **Explicitly designed for anomaly detection** — isolates points via random splits, on the premise that anomalies need fewer splits to isolate. It models "different", not "which class". | Matches the problem statement directly. No need to enumerate attack types. |
| **No labels required** | Realistic. A production web app has no labelled anomaly log. |
| **Linear time, O(n·log n) with sub-sampling; sub-millisecond inference** | Live viva demo is possible; retraining on 15k sessions takes seconds. |
| **Handles moderate-dimensional numeric feature vectors** | Exactly the 18-feature vector in §4.3. |
| **Naturally multivariate** | This is what catches S6. A tree path can isolate a point that is only mildly unusual on each axis but jointly rare. A per-feature threshold rule structurally cannot do this. |
| **Simple to explain in a viva** | "Anomalies are easier to isolate with random cuts, so their average path length through the trees is shorter." One sentence, one diagram. |

**Honest weaknesses to state, not hide:**
- **Axis-parallel splits only.** IF cannot cleanly isolate anomalies defined by a diagonal relationship between two features. Partially mitigated by encoding known ratios (`actions_per_min`, `ratio_events_to_user_median`) as explicit features.
- **Degrades with irrelevant features.** Random split dimensions get wasted on noise axes. This is the formal reason for pruning to 18 features rather than including every idea in the brief.
- **Score is not a probability** and has no native interpretation. Hence §4.6.
- **No native feature attribution.** Hence §6.4.

Reference: Liu, Ting & Zhou, *"Isolation Forest"*, ICDM 2008 — cite it in the report; it is also the source of the `max_samples=256` default in §4.7.

## 4.2 Comparison models (mandatory, Phase 3)

Five models on identical features, identical splits, identical metrics:

| Model | Role | Expected outcome |
|---|---|---|
| **R1: Static global threshold** — flag if any raw count exceeds its global 99th percentile | The "why not just a rule?" baseline | Good on S1/S2, **fails S6 and S4** |
| **R2: Per-user z-score threshold** — flag if any `|z| > 3` | The stronger, fairer rule baseline | Good on S1/S2/S4, still fails S6 (no feature interaction) |
| **M1: Isolation Forest** | **Primary** | Target: best or joint-best PR-AUC; clear win on S6 |
| M2: One-Class SVM (RBF) | Classical comparison | Likely competitive but O(n²)-ish training; note the cost |
| M3: Local Outlier Factor (`novelty=True`) | Density-based comparison | Good on local anomalies; sensitive to `n_neighbors` |

**R2 is the honest baseline and the important one.** Beating R1 is easy and proves little — R1 is a strawman. Beating R2 requires genuine multivariate modelling, and that is what justifies the ML. If M1 does not beat R2 on S6, that is a finding to investigate and report, not to hide.

DBSCAN and an autoencoder are **excluded**: DBSCAN produces cluster labels, not per-point scores, and has no clean `predict` for new points; an autoencoder needs far more data than 15k sessions to beat a forest and adds a deep-learning dependency for likely-worse results. Both go in Future Scope.

## 4.3 Feature specification (18 features + 3 optional)

`feature_spec_version = "1.0.0"`. Unit: one completed session.

### Block A — Absolute session features (9)

| # | Feature | Definition | Rationale |
|---|---|---|---|
| A1 | `session_duration_min` | `(ended_at − started_at)` in minutes | Directly targets brief item 4 |
| A2 | `n_page_views` | count of `PAGE_VIEW` | Item 2 |
| A3 | `n_distinct_pages` | distinct `page_path` | Separates a scraper (many distinct) from a user refreshing one page. Correlated with A2 (~0.7) but the *residual* carries the signal |
| A4 | `n_downloads` | count of `DOWNLOAD` | Item 3 |
| A5 | `n_failed_logins` | count of `LOGIN_FAILED` | Item 5 |
| A6 | `total_events` | all events in session | Overall volume |
| A7 | `actions_per_min` | `total_events / max(duration_min, 1)` | Item 6. Explicit ratio — compensates for IF's axis-parallel limitation |
| A8 | `mean_inter_event_sec` | mean gap between consecutive events | Low = scripted |
| A9 | `std_inter_event_sec` | std-dev of those gaps | **Low std + low mean = machine.** Humans are irregular. This is the strongest single automation signal and it is not in the brief's list |

### Block B — Per-user relative features (5) — *the core of the design*

Each is a robust z-score against that user's point-in-time baseline:

```
z_x = (x − median_u(x)) / (1.4826 · MAD_u(x) + ε),   ε = 0.5,  clipped to [−20, +20]
```

| # | Feature | Base |
|---|---|---|
| B1 | `z_duration` | A1 |
| B2 | `z_page_views` | A2 |
| B3 | `z_downloads` | A4 |
| B4 | `z_failed_logins` | A5 |
| B5 | `z_actions_per_min` | A7 |

Three implementation details a reviewer should check:

- **`1.4826`** makes MAD a consistent estimator of σ for normally-distributed data, so z is interpretable on the familiar sigma scale.
- **Median/MAD rather than mean/std** because the baseline window may itself contain anomalies. A single 300-download session moves the mean and inflates the std enough to mask the *next* attack. The median and MAD are unaffected by up to 50% contamination. This is a deliberate robustness choice and a good viva answer.
- **`ε = 0.5` and clipping to ±20** handle the MAD = 0 case (§0.4 item 4). A user who downloads exactly 2 files every session has MAD 0; without ε this is a division by zero, and without clipping a single unusual session produces a z of 10⁶ that dominates every tree split. Both bugs are silent-but-fatal and both are unit-tested.

### Block C — Temporal and context features (4)

| # | Feature | Definition | Rationale |
|---|---|---|---|
| C1/C2 | `hour_sin`, `hour_cos` | `sin/cos(2π · hour / 24)` | Cyclic encoding. Raw `hour` would tell the model 23:00 and 00:00 are 23 units apart. Counts as two columns |
| C3 | `hour_rarity_for_user` | `1 − P(hour_bucket \| user)`, Laplace-smoothed over 6 four-hour buckets | Item 7. **Per-user**, so 03:00 is unremarkable for the night-shift persona and highly unusual for a 9-to-5 user. Drives S4 |
| C4 | `is_new_device` | 1 if `device_id` unseen for this user in the baseline window | Drives S5 |

**Total: 9 + 5 + 4 = 18 features.**

### Optional (add only if Phase 2 analysis justifies them)

`n_distinct_devices_in_session` (S5 reinforcement), `hours_since_last_session` (log1p), `is_weekend`.

### Rejected from the brief's list, with reasons

| Rejected | Reason |
|---|---|
| `n_uploads` | Requires building a whole file-upload path in the demo app to populate one column. Cost/benefit fails. |
| `number of devices` (lifetime) | A user attribute, not a session attribute. Belongs on the user profile page, not the feature vector. |
| "actions performed" | Undefined in the brief. Already covered by A6 and the per-type counts. |
| "recent activity vs historical activity" | **This is not a separate feature — it is Block B.** Listing it separately would double-count. |

### Feature pruning check (Phase 2 deliverable)

Compute the 18×18 Spearman correlation matrix. Any pair with |ρ| > 0.95 → drop one, document which and why. Report the variance each feature contributes. Since IF degrades with redundant dimensions, this is a real modelling step, not busywork, and the resulting figure goes in the report.

## 4.4 Point-in-time correctness — the subtlest correctness requirement

**The rule:** the baseline used to score session *S* must be computed **only** from that user's sessions that ended strictly before *S* started.

**Why it is easy to get wrong:** the natural implementation is `df.groupby('user_id')['n_downloads'].median()` over the whole frame. That includes *S itself* and every session after it. The consequence: an exfiltration session partially raises its own baseline, its z-score shrinks, and it scores as less anomalous. Meanwhile evaluation metrics look plausible, so the bug does not announce itself.

**Implementation:** `user_baselines` rows are versioned by `as_of` timestamp. The extractor requests `get_baseline(user_id, as_of=session.started_at)` and receives the trailing-window statistics as they stood at that instant. In the offline pipeline this is an expanding/rolling window computed in strict time order; online it is a natural consequence of the sweeper processing sessions as they close.

**Test:** construct a user whose last session is a 500-download outlier; assert the baseline returned for that session is identical to the baseline returned for the session before it. This test is in `ml/tests/test_leakage.py` and it is the most valuable test in the project.

**Window choice:** trailing 30 sessions or 30 days, whichever yields more, capped at 90 days. Rolling rather than expanding, so baselines adapt to genuine behaviour change (§12 concept drift). The window size is itself a documented hyperparameter with a sensitivity analysis in Phase 3.

## 4.5 Cold start and small-n shrinkage

A brand-new user has no baseline. A user with four sessions has a baseline made of noise — MAD over 4 points is not a usable scale estimate.

**Policy — shrinkage toward the population baseline:**

```
n     = number of prior sessions for this user
w     = n / (n + k)          with k = 10
stat  = w · user_stat + (1 − w) · population_stat
```

| n | w | Effective behaviour |
|---|---|---|
| 0 | 0.00 | Pure population baseline. Flag `is_cold_start=true`; UI shows "insufficient history — scored against population norms" |
| 5 | 0.33 | Mostly population |
| 10 | 0.50 | Even blend |
| 30 | 0.75 | Mostly personal |
| 90 | 0.90 | Essentially personal |

This is a simple James–Stein-style shrinkage estimator. It is standard practice, it degrades gracefully, and it gives a clean answer to the guaranteed viva question *"what happens when a new user signs up?"* — the answer is not "it breaks" and not "we ignore them", it is "they are scored against the population until they have earned a personal baseline, and the dashboard says so."

`k = 10` is chosen so w crosses 0.5 at n = 10, matching the minimum-history threshold. Sensitivity to k ∈ {5, 10, 20} is reported in Phase 3.

## 4.6 Anomaly score calibration — turning `score_samples()` into 0.91

`IsolationForest.score_samples(X)` returns the negated normalised mean path length. Lower (more negative) = more anomalous. Typical range ≈ [−0.5, −0.35]. It is **not** a probability, **not** bounded to [0,1], and its numeric value shifts with `n_estimators`, `max_samples` and the training set. Displaying it raw would be meaningless to an administrator.

**Chosen method — empirical CDF (percentile) mapping:**

1. At training time, compute `s_train = −score_samples(X_train)` for all training sessions.
2. Store `sorted(s_train)` inside the model artifact.
3. At scoring time: `calibrated = searchsorted(sorted_s_train, −score_samples(x)) / len(s_train)`, clipped to [0, 1].

**Precise interpretation, and this exact sentence goes in the report and on the dashboard tooltip:**

> An anomaly score of **0.91** means this session is more unusual than **91% of the sessions the model was trained on.**

That is a defensible, honest claim. It is *not* "91% probability of attack" and the report must not say so.

**Why not the alternatives:**

| Alternative | Rejected because |
|---|---|
| Min-max scaling of raw scores | One extreme outlier compresses everything else into a narrow band. Unstable across retrains. |
| Sigmoid / Platt scaling | Requires labels to fit → leakage, and no labels exist in production anyway. |
| Raw `decision_function` output | Not interpretable to a non-technical admin — the brief's §10 requirement. |
| `predict()`'s −1/+1 | Discards all magnitude information. The brief explicitly asks for more than NORMAL/ANOMALY. |

The ECDF is monotonic in the raw score, so ranking is preserved exactly — calibration changes presentation, never which sessions are considered more anomalous.

## 4.7 Thresholds and bands — derived, not invented

The brief warns against inventing thresholds. Two independent justifications are used together:

**Justification 1 — alert budget (the operational one).** An administrator can meaningfully review a bounded number of alerts per day. At ~350 sessions/day:

| Band | Calibrated score | Expected volume/day | Rationale |
|---|---|---|---|
| **Normal** | < 0.95 | ~332 | Not surfaced |
| **Slightly Unusual** | 0.95 – 0.99 | ~14 | Review queue — scanned, not investigated |
| **Highly Unusual** | ≥ 0.99 | ~3.5 | Investigate individually |

~3–4 deep investigations plus a scan queue per day is a realistic single-admin workload. This ties the threshold to a defensible operational constraint rather than a magic number. **This is the primary justification** and it is the answer to "why 0.99?"

**Justification 2 — validation-set confirmation.** On the labelled validation split, produce a table of precision / recall / alerts-per-day across candidate cut-points (0.90, 0.95, 0.97, 0.99, 0.995) and confirm the chosen band edges sit at a sensible point on the precision/recall trade-off. The full table goes in the report, so the choice is visibly a choice among alternatives, not a guess.

**`contamination` — the hidden threshold trap.** `IsolationForest(contamination=…)` sets `offset_`, which determines what `predict()` calls an anomaly. Tuning it against labels is label leakage through the back door and would invalidate the evaluation.

**Decision: set `contamination='auto'` and never call `predict()`.** All decisions come from `score_samples()` → ECDF → the bands above. This removes the leakage vector entirely and makes the threshold logic explicit, inspectable and reviewable, rather than buried in a sklearn parameter. This is worth stating in the viva unprompted.

## 4.8 Preprocessing

Pipeline order: **impute → transform → scale → model**, all inside one `sklearn.Pipeline` so it is fitted once and persisted as one object.

1. **Missing values.** A closed session with zero events of a type yields a count of 0, which is a true zero, not missing — do not impute it. Genuine NaN arises only from cold-start baselines (handled in §4.5) and division guards. Use `SimpleImputer(strategy='constant', fill_value=0)` as a safety net, and log any activation, because a firing imputer means an upstream bug.
2. **Skew.** Counts (A2, A3, A4, A6) are heavily right-skewed. Apply `log1p`. Without it, a single 500-download session dominates the feature range and IF's uniform random split points land almost entirely in empty space above the bulk of the data, wasting split capacity.
3. **Scaling — with a nuance a reviewer will probe.** Isolation Forest is tree-based, so its splits are invariant to *monotonic* rescaling; strictly speaking it does not need a scaler. Scaling is applied anyway for two concrete reasons: **(a)** the comparison models M2 (One-Class SVM) and M3 (LOF) are distance-based and are meaningless without it, and a fair comparison requires an identical preprocessing path; **(b)** IF draws split points **uniformly** between a feature's observed min and max, so a feature with extreme outliers has most of its split budget wasted on an empty tail — `RobustScaler` (median/IQR) compresses that tail and measurably improves split efficiency. **Use `RobustScaler`, not `StandardScaler`**, for the same contamination-resistance reason as §4.3.

   *Be ready for the question "why scale a tree model?" The correct answer is: not for correctness — for split efficiency and for baseline comparability.*

4. **Categoricals.** None survive into the feature vector. `event_type` becomes counts; hour becomes cyclic; device becomes a boolean. No one-hot encoding anywhere, which keeps dimensionality at 18.

## 4.9 Hyperparameters

| Parameter | Value | Justification |
|---|---|---|
| `n_estimators` | 200 | 100 (default) shows visible score variance between seeds on 15k samples; 200 stabilises it. Confirmed empirically in Phase 3 by scoring the same test set under 10 seeds and reporting score std-dev. |
| `max_samples` | 256 | The value recommended in Liu et al. (2008). Sub-sampling is central to IF: large samples cause *swamping* (normal points near a dense anomaly cluster look anomalous) and *masking* (anomaly clusters become dense enough to look normal). Small sub-samples are a feature, not a limitation. |
| `contamination` | `'auto'` | See §4.7. Never fitted from labels. |
| `max_features` | 1.0 | With only 18 curated features, sampling fewer per tree loses signal. |
| `bootstrap` | False | Sub-sampling without replacement is the paper's formulation. |
| `random_state` | 42 | Reproducibility. Every reported number must be regenerable. |
| `n_jobs` | −1 | Free speedup. |

Tuning is deliberately minimal. Extensive hyperparameter search against labels is another leakage path. Report a small sensitivity study (`n_estimators` ∈ {100, 200, 400}, `max_samples` ∈ {128, 256, 512}) on the **validation** split, and freeze before touching test.

## 4.10 Model persistence

One `joblib` artifact per version, containing everything needed to reproduce a score:

```python
{
  "pipeline":             Pipeline([imputer, log1p, RobustScaler, IsolationForest]),
  "sorted_train_scores":  np.ndarray,      # the ECDF, for §4.6
  "thresholds":           {"slightly": 0.95, "highly": 0.99},
  "feature_spec_version": "1.0.0",
  "feature_names":        [...18 names, order-critical...],
  "sklearn_version":      "1.5.2",
  "trained_at":           "2026-09-01T10:22:11Z",
  "training_stats":       {"n_sessions": 8400, "n_users": 200, "date_range": [...]},
  "population_baseline":  {...},           # for cold-start fallback, §4.5
  "metrics":              {...}            # evaluation snapshot
}
```

Path: `ml/artifacts/models/if_v{n}_{YYYYMMDD}.joblib`. The active version is a row in the `models` table, so the backend can be pointed at a different model without a code change, and historical sessions can be re-scored under a new model for comparison.

**Three guards, all of which have bitten real systems:**
- **Version pinning.** Unpickling a sklearn estimator across minor versions produces `InconsistentVersionWarning` and can silently misbehave. Assert the stored `sklearn_version` matches at load; refuse to start if not.
- **Feature order.** `feature_names` is stored and asserted at scoring time. A reordered feature vector produces confidently wrong scores with no error.
- **Load once.** The bundle is loaded into FastAPI application state at startup (lifespan handler), not per request.

## 4.11 Evaluation

**Accuracy is not reported, and the report says why.** With ~3% anomalies, a model predicting "normal" for everything achieves 97% accuracy while detecting nothing. Stating this explicitly is a cheap and effective viva point.

### Primary metrics

| Metric | Why |
|---|---|
| **PR-AUC (Average Precision)** | **The headline number.** The correct threshold-free metric for rare-positive detection. Unlike ROC-AUC it does not flatter a model on imbalanced data, because its baseline is the positive rate (0.03) rather than 0.5. |
| **ROC-AUC** | Reported for comparability with published work, annotated as optimistic under this imbalance. |
| **Precision@k / Recall@k**, k = 5, 10, 20 alerts/day | The operationally meaningful figure. "Of the 10 sessions we surface daily, how many matter?" |
| **Per-scenario recall (S1–S6)** | **The most informative table in the report.** Aggregate recall hides everything. A breakdown showing where IF wins (S6) and where a rule ties it (S1, S2) is far more credible and far more interesting than one number. |
| **False positive rate** at each band | Converts directly to admin workload. |
| **Confusion matrix** at the chosen operating point | Expected by the rubric; include it, but as a supporting table rather than the headline. |

### The comparison table — the report's centrepiece

|  | PR-AUC | ROC-AUC | P@10 | S1 | S2 | S3 | S4 | S5 | **S6** |
|---|---|---|---|---|---|---|---|---|---|
| R1 static threshold | | | | | | | | | |
| R2 per-user z-rule | | | | | | | | | |
| **M1 Isolation Forest** | | | | | | | | | |
| M2 One-Class SVM | | | | | | | | | |
| M3 LOF | | | | | | | | | |

Plus the same table computed on the **CERT** slice, for the three scenarios with real analogues.

### Stability

Report mean ± std of PR-AUC across 10 random seeds. A single-seed number is not evidence, and an examiner who has run a forest before knows it.

---

# SECTION 5 — BACKEND ARCHITECTURE

## 5.1 Layering

```
api/v1/*.py        HTTP only: routing, Pydantic validation, status codes.
                   No business logic, no ORM queries.
        |
        v
services/*.py      All business logic. Framework-agnostic, no FastAPI imports.
                   Directly unit-testable without HTTP.
        |
        v
db/models.py       SQLAlchemy ORM. No logic.
        |
        v
ml/ (imported)     Feature extraction + scoring. Shared with training (§1.2).
```

The rule that matters: **`services/` must not import FastAPI, and `api/` must not import SQLAlchemy models directly.** This keeps the ML-adjacent logic testable in isolation and keeps the HTTP layer thin, which is what makes §10's test strategy cheap.

## 5.2 Endpoints

### Ingestion

| Method | Path | Body / Params | Notes |
|---|---|---|---|
| `POST` | `/api/v1/events` | `{events: [Event, …]}`, 1–500 per batch | Idempotent on client-supplied `event_id` (UUID). Duplicate → 200, ignored. Opens a session if none is active for the user. |
| `POST` | `/api/v1/sessions/{session_id}/close` | — | Explicit close; triggers immediate feature extraction + scoring. |

`Event` schema: `{event_id, user_id, session_id?, event_type, timestamp, page_path?, device_id?, bytes?, status_code?, metadata?}`.

`event_type` ∈ `{LOGIN_SUCCESS, LOGIN_FAILED, LOGOUT, PAGE_VIEW, DOWNLOAD, DEVICE_ATTACH, API_CALL}` — a closed enum, validated by Pydantic. Unknown types are rejected with 422 rather than silently ingested, because a typo'd event type would quietly zero out a feature.

### Dashboard reads

| Method | Path | Params | Returns |
|---|---|---|---|
| `GET` | `/api/v1/stats/overview` | `from`, `to` | Totals, normal/slightly/highly counts, alert rate, active users, mean score |
| `GET` | `/api/v1/stats/timeseries` | `bucket=hour\|day`, `from`, `to` | Session and anomaly counts per bucket |
| `GET` | `/api/v1/stats/feature-distribution` | `feature`, `from`, `to` | Histogram bins + this-session marker; powers the detail-page context chart |
| `GET` | `/api/v1/anomalies` | `from`,`to`,`band`,`user_id`,`min_score`,`scenario`,`sort`,`page`,`size` | Paginated anomaly table. Server-side filter/sort/paginate — never ship 12k rows to the browser |
| `GET` | `/api/v1/sessions/{id}` | — | **The detail payload:** all 18 features, the point-in-time baseline each was compared against, per-feature deviation, score, band, `top_factors`, `is_cold_start`, and the full event timeline |
| `GET` | `/api/v1/users` | `sort`,`page`,`size` | User list with session count, mean score, anomaly count |
| `GET` | `/api/v1/users/{id}/profile` | — | Baseline stats, persona-visible summary, score history for the sparkline |

### Model management

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/v1/model/active` | Model card: version, algorithm, hyperparams, training stats, thresholds, metrics |
| `GET` | `/api/v1/model/versions` | All trained versions |
| `GET` | `/api/v1/model/{version}/evaluation` | PR-curve points, ROC points, per-scenario recall, comparison table — feeds the Model page charts |
| `POST` | `/api/v1/model/train` | Kicks off retraining via `BackgroundTasks`; returns a job id. Retraining ~15k sessions takes seconds, but keeping it async avoids an HTTP timeout as data grows |
| `POST` | `/api/v1/model/activate/{version}` | Hot-swap the active model. Enables the "re-score history under v2" demo |

### Alerts

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/v1/alerts` | `status=open\|acknowledged`, paginated |
| `POST` | `/api/v1/alerts/{id}/acknowledge` | `{note?}`. Turns the dashboard from a viewer into an admin tool |

### Demo control

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/v1/demo/simulate` | `{scenario: "S1".."S6", user_id}` — injects the scenario, force-closes and scores immediately. **The single most important endpoint for the viva.** |
| `POST` | `/api/v1/demo/reset` | Restore the seeded demo DB. Lets you re-run the demo cleanly if a question derails it |

### Conventions

- All list endpoints paginate: `{items, total, page, size}`. No unbounded responses.
- Errors: RFC 7807-ish `{detail, code}`. 422 from Pydantic passes through unchanged.
- All timestamps UTC ISO-8601 with `Z`. Formatting to local time is the frontend's job. Mixing this up produces off-by-5:30 hour features on this machine (IST), which would wreck C1–C3 — worth a test.
- `/api/v1/` prefix from day one, so versioning is not a retrofit.

## 5.3 Authentication

Single admin API key via `X-API-Key`, checked by a FastAPI dependency, value from `.env`. Applied to every route except `/health` and the ingest endpoint (which uses a separate write-only key).

**Deliberately not built:** user registration, roles, sessions, password reset, OAuth. This is a monitoring tool with exactly one operator.

Say this explicitly in the viva rather than letting it be found: *"authentication is a single API key, which is appropriate for a single-operator internal tool; multi-user RBAC is listed in future scope."* A stated, justified limitation reads as engineering judgement. An unstated one reads as an oversight.

## 5.4 The background sweeper

```python
@asynccontextmanager
async def lifespan(app):
    app.state.model = load_active_model()      # once, not per request
    task = asyncio.create_task(sweeper_loop()) # every 60s
    yield
    task.cancel()
```

`sweeper_loop` per tick:
1. `SELECT * FROM sessions WHERE is_closed = 0 AND last_event_at < now() - 30min`
2. For each: close → extract features → point-in-time baseline → score → persist → maybe alert → update baseline.
3. Wrap each session in its own try/except. **One malformed session must not kill the loop** — a crashed sweeper is a silently dead system, which is worse than a wrong score.
4. Log per-tick: sessions closed, scored, errored.

**Concurrency note for SQLite:** SQLite has single-writer semantics. The sweeper and the ingest endpoint both write. Enable WAL mode (`PRAGMA journal_mode=WAL`) so readers do not block the writer, and keep sweeper transactions short (one session per transaction, not one per tick). At demo scale this is entirely sufficient; at genuine production write rates it is the first thing that would need Postgres. Worth knowing as a viva answer.

---

# SECTION 6 — FRONTEND ARCHITECTURE

## 6.1 Pages

| # | Route | Purpose |
|---|---|---|
| 1 | `/` **Overview** | The brief's §10 dashboard. KPI tiles, anomalies-over-time, band distribution, top anomalous users, recent alerts |
| 2 | `/anomalies` **Anomaly Explorer** | Filterable, sortable, paginated table → detail |
| 3 | `/sessions/:id` **Session Detail** | **The page that carries the project.** Explains one ML decision to a non-technical person |
| 4 | `/users` + `/users/:id` **Users** | Per-user baseline, history, score trend. Where the §0.1 two-user argument is demonstrated |
| 5 | `/model` **Model & Evaluation** | Model card, PR/ROC curves, comparison table, per-scenario recall, retrain button |
| 6 | `/demo` **Live Simulator** | Scenario buttons + live feed. For the viva |

**Page 5 is not optional.** Without it the project is a dashboard that happens to contain a model. With it, the model's quality is visible, inspectable and defensible — that is the difference between a software project and an ML project. If the schedule slips, cut polish from pages 1 and 4 before cutting page 5.

## 6.2 Session Detail — the layout that matters

```
+--------------------------------------------------------------------------+
| Session #8842   user_1042   2026-09-01 03:14 - 04:47 UTC   [Acknowledge]  |
+--------------------------------------------------------------------------+
|                                                                          |
|   ANOMALY SCORE          WHY THIS WAS FLAGGED                            |
|                                                                          |
|      /--------\          Downloads        47  | usual 3     +14.2 sigma  |
|     |  0.91    |         ============================================    |
|     |          |         Session length   92m | usual 11m    +8.1 sigma  |
|     |  HIGHLY  |         =============================                   |
|     | UNUSUAL  |         Access hour    03:14 | never before 08:00       |
|      \--------/          ====================                            |
|                          New device       yes | 1 known device           |
|   More unusual than      ==========                                      |
|   91% of sessions        Pages viewed      12 | usual 9       +0.4 sigma |
|   the model trained on   ==                                              |
|                                                                          |
+--------------------------------------------------------------------------+
| BEHAVIOUR vs THIS USER'S NORMAL     |  EVENT TIMELINE                    |
|        (radar chart, 2 overlays)    |  03:14 LOGIN   new device fp_9931  |
|                                     |  03:15 PAGE    /documents          |
|                                     |  03:16 DOWNLOAD q3-financials.pdf  |
|                                     |  03:16 DOWNLOAD payroll-2026.xlsx  |
|                                     |  ... 45 more downloads             |
+--------------------------------------------------------------------------+
```

The "why" panel is the brief's §10 requirement made concrete: every row is *number, this user's normal, deviation*, sorted by contribution, in plain language. An administrator with no ML background reads it without training. Note that the last row (Pages viewed, +0.4σ) is shown deliberately — displaying a *non*-contributing feature demonstrates the ranking is real rather than cherry-picked.

## 6.3 Components

`KpiTile` · `ScoreGauge` · `BandBadge` · `FeatureDeviationBars` · `AnomalyTable` · `EventTimeline` · `TimeSeriesChart` · `BandDonut` · `RadarComparison` · `FilterBar` · `ModelCard` · `PrCurveChart` · `ScenarioRecallTable` · `AlertFeed` · `ColdStartNotice` · `ScenarioLauncher`

`src/types/api.ts` holds TypeScript interfaces mirroring the Pydantic schemas. Hand-maintained (~15 interfaces) rather than auto-generated from OpenAPI — codegen tooling is one more thing to install, explain and debug for a contract this small.

## 6.4 Explainability — the honest version

**Always-on: per-feature deviation attribution.** Computed at scoring time and stored in `session_scores.top_factors`. For each feature: `(value − baseline_median) / (1.4826·MAD + ε)`, ranked by |deviation|, top 5 kept with human-readable phrasing.

**Be precise about what this is.** It is a **marginal, model-agnostic description of how unusual each feature was** — it explains the *input*, not the *model*. It does not decompose the Isolation Forest's actual decision and it cannot show that two mildly-odd features were jointly damning. For S1 (one dominant feature) it is essentially exact. For S6 (the composite scenario) it under-explains by construction: it will show five features each at ~1.8σ and cannot express why their *combination* scored 0.97.

Claiming this is "the model's explanation" would be wrong, and it is exactly the kind of overclaim an examiner enjoys puncturing. Call it a deviation report.

**Optional (Phase 8): SHAP `TreeExplainer`.** Works on `IsolationForest` and yields genuine additive attributions of the model's own output, including interaction effects. Computed **on demand** in the detail view only, never for every session (it is orders of magnitude slower than scoring). Displayed beside the deviation report so the difference between "what was unusual" and "what drove the model" is visible.

If SHAP is built, S6 is where it earns its place, and that side-by-side comparison on the S6 example is a genuinely strong viva moment. If time runs short, cut it and state the limitation. A well-articulated limitation costs almost nothing; an overclaim that gets caught costs a lot.

## 6.5 Alerting

TanStack Query with `refetchInterval: 5000` on the alerts and overview queries. New high-band alerts appear in the feed with a brief highlight animation and a badge count in the nav.

**No WebSockets, no SSE, no toast library, no browser notifications, no email/SMS.** Polling every 5 s is visually identical in a demo and has no connection lifecycle to manage.

---

# SECTION 7 — DATABASE DESIGN

## 7.1 Entity–relationship

```
users 1----N sessions 1----N events
              |
              +----1 session_features
              |
              +----N session_scores >----1 models
              |
              +----N alerts

users 1----N user_baselines   (versioned by as_of)
```

## 7.2 Tables

**`users`** — `user_id` PK, `created_at`, `role`, `persona` (nullable, synthetic only), `is_demo`
Deliberately thin. Everything behavioural is derived, never stored here.

**`events`** — append-only, the raw ground truth
`event_id` PK (client UUID, idempotency), `user_id` FK, `session_id` FK, `event_type`, `timestamp`, `page_path`, `device_id`, `bytes`, `status_code`, `metadata` JSON
Indexes: `(session_id)`, `(user_id, timestamp)`. Largest table (~450k rows).
Never updated or deleted, so any feature can be recomputed from scratch when the spec changes — this is what makes `feature_spec_version` bumps safe.

**`sessions`** — `session_id` PK, `user_id` FK, `started_at`, `last_event_at`, `ended_at`, `is_closed`, `closed_reason` (`logout` | `idle_timeout` | `forced`), `n_events`
Index `(is_closed, last_event_at)` — the sweeper's hot query. `last_event_at` is denormalised so the sweeper does not aggregate `events` on every tick.

**`session_features`** — `session_id` PK/FK, 18 named numeric columns, `feature_spec_version`, `is_cold_start`, `computed_at`
**Named columns, not a JSON blob.** Enables `GET /stats/feature-distribution` to run as plain SQL, makes the schema self-documenting, and lets the DB type-check. The cost is a migration when the feature list changes — acceptable, and `events` being append-only makes recomputation trivial.

**`session_scores`** — `score_id` PK, `session_id` FK, `model_version` FK, `raw_score`, `calibrated_score`, `band`, `top_factors` JSON, `scored_at`
Unique on `(session_id, model_version)`. **N scores per session, not 1** — this is what allows re-scoring history under a new model and showing v1 vs v2 side by side. Cheap now, impossible to retrofit later.

**`user_baselines`** — `(user_id, as_of)` composite PK, `n_sessions_in_window`, `window_start`, `stats` JSON (median + MAD per baselined feature), `is_cold_start`, `shrinkage_weight`
`stats` is JSON here, unlike `session_features`, because it is never filtered or aggregated in SQL — only fetched whole by key. Different access pattern, different choice; the asymmetry is deliberate and worth explaining if asked.
The `as_of` key is what makes §4.4 point-in-time correctness enforceable at the storage layer rather than by convention.

**`models`** — `model_version` PK, `algorithm`, `trained_at`, `n_training_sessions`, `hyperparams` JSON, `feature_spec_version`, `artifact_path`, `metrics` JSON, `thresholds` JSON, `is_active`
Partial unique index so exactly one row has `is_active = 1`.

**`alerts`** — `alert_id` PK, `session_id` FK, `band`, `created_at`, `status`, `acknowledged_by`, `acknowledged_at`, `note`
Separate from `session_scores` because an alert has a *workflow* (open → acknowledged) while a score is an immutable fact. Conflating them would mean mutating a model output, which is exactly the kind of thing that makes results unreproducible.

**`labels`** *(evaluation only — never joined during scoring)* — `session_id` FK, `is_anomaly`, `scenario` (S1–S6 or `cert:<name>`), `source` (`synthetic` | `cert`)

**A deliberately separate table.** Keeping labels out of `session_features` and `session_scores` makes accidental leakage structurally harder: no query in the scoring path touches this table, and that is easy to verify by grep. Populated by the generator and the CERT loader; read only by `ml/src/evaluation/`.

Nine tables. Each justified above; none speculative.

## 7.3 Schema management

`Base.metadata.create_all()` plus a `scripts/seed_db.py`, **not Alembic**. Alembic is correct for a system with production data to preserve; here the database is regenerable from the generator in under two minutes. Adding a migration framework would be ceremony with no benefit and one more tool to explain.

---

# SECTION 8 — FOLDER STRUCTURE

```
webapp-anomaly-detection/
├── README.md                     # setup, run, demo instructions
├── .gitignore
├── .env.example
│
├── docs/
│   ├── ARCHITECTURE_PLAN.md      # this document
│   ├── data-dictionary.md        # every event field, every table column
│   ├── feature-spec.md           # the 18 features, formal definitions, v1.0.0
│   ├── model-card.md             # algorithm, data, metrics, limitations, intended use
│   ├── evaluation-report.md      # generated: all tables and figures from §4.11
│   └── demo-script.md            # the minute-by-minute viva runbook (§11)
│
├── ml/                           # installable package: pip install -e ./ml
│   ├── pyproject.toml
│   ├── src/anomaly_ml/
│   │   ├── generator/
│   │   │   ├── personas.py       # the 4 persona classes, §3.4
│   │   │   ├── scenarios.py      # S1..S6 behavioural injections
│   │   │   ├── calibration.py    # fit distributions to NASA-HTTP log
│   │   │   └── generate.py       # CLI entrypoint
│   │   ├── features/
│   │   │   ├── spec.py           # FEATURE_NAMES, FEATURE_SPEC_VERSION
│   │   │   ├── session_features.py   # blocks A + C
│   │   │   ├── baseline.py       # median/MAD, shrinkage, point-in-time
│   │   │   └── relative.py       # block B
│   │   ├── models/
│   │   │   ├── isolation_forest.py
│   │   │   ├── comparison.py     # R1, R2, M2, M3
│   │   │   └── calibration.py    # ECDF, bands
│   │   ├── evaluation/
│   │   │   ├── metrics.py        # PR-AUC, P@k, FPR
│   │   │   ├── scenario_recall.py
│   │   │   └── plots.py
│   │   ├── external/
│   │   │   └── cert_loader.py    # CERT r4.2 -> project event schema
│   │   └── pipelines/
│   │       ├── train.py          # the one command that produces a model
│   │       ├── evaluate.py
│   │       └── score_batch.py
│   ├── data/
│   │   ├── raw/                  # gitignored
│   │   ├── processed/            # gitignored
│   │   └── external/             # CERT slice, NASA log — gitignored, documented
│   ├── artifacts/
│   │   ├── models/               # *.joblib, versioned
│   │   ├── reports/              # metrics JSON
│   │   └── figures/              # PR curves, correlation heatmap, QQ plots
│   ├── notebooks/
│   │   ├── 01_eda.ipynb
│   │   ├── 02_feature_analysis.ipynb      # correlation pruning, §4.3
│   │   ├── 03_model_comparison.ipynb      # the §4.11 table
│   │   └── 04_threshold_selection.ipynb   # the §4.7 justification
│   └── tests/
│       ├── test_features.py
│       ├── test_baseline.py
│       ├── test_leakage.py       # the most important test in the project
│       ├── test_calibration.py
│       └── test_generator_isolation.py    # enforces the §3.4 schema firewall
│
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py               # FastAPI app, lifespan, model load
│   │   ├── config.py             # pydantic-settings from .env
│   │   ├── deps.py               # DB session, API-key auth
│   │   ├── db/
│   │   │   ├── session.py
│   │   │   ├── models.py         # the 9 tables
│   │   │   └── init_db.py
│   │   ├── schemas/              # Pydantic request/response
│   │   ├── api/v1/
│   │   │   ├── events.py  anomalies.py  sessions.py
│   │   │   ├── users.py   stats.py      model.py
│   │   │   └── alerts.py  demo.py       health.py
│   │   ├── services/
│   │   │   ├── session_assembler.py
│   │   │   ├── baseline_service.py
│   │   │   ├── scoring_service.py
│   │   │   ├── alert_service.py
│   │   │   └── stats_service.py
│   │   └── background/
│   │       └── sweeper.py
│   └── tests/
│       ├── test_ingest.py  test_sweeper.py
│       ├── test_scoring.py test_endpoints.py
│
├── frontend/
│   ├── package.json  vite.config.ts  tsconfig.json
│   └── src/
│       ├── main.tsx  App.tsx
│       ├── api/client.ts  api/queries.ts
│       ├── types/api.ts
│       ├── components/  (§6.3)
│       ├── pages/       Overview  Anomalies  SessionDetail
│       │                Users  Model  LiveDemo
│       ├── hooks/  lib/  (formatting, band colours)
│       └── __tests__/
│
├── demo-app/                     # the monitored application (Flask)
│   ├── app.py  requirements.txt
│   └── templates/  static/
│
└── scripts/
    ├── setup.ps1                 # venv, installs, DB init — Windows-first
    ├── seed_demo.py              # 45 days of history into the demo DB
    ├── run_all.ps1               # backend + frontend + demo-app in one command
    └── reset_demo.py
```

**Note on `run_all.ps1`:** three services must be running for the demo. A single script that starts all three and waits removes the risk of a forgotten terminal during the viva. Write it in Phase 6, not the night before.

---

# SECTION 9 — DEVELOPMENT PHASES

## 9.1 The sequencing decision that matters

**The ML comes before the backend, not after it.**

The conventional order (setup → backend → frontend → "add ML") is wrong here for one reason: **the riskiest thing in this project is that Isolation Forest fails to beat the R2 per-user z-score rule.** If that happens, the project's central claim collapses and the design needs rethinking. That must be discovered in week 4, when there is time to respond, not in week 10 when the frontend is already built on top of it.

So Phase 3 (ML core, including the comparison study) is the **go/no-go gate**. Everything after it is engineering around a validated result.

## 9.2 Phases

| Phase | Work | Days | Exit criterion (binary — met or not met) |
|---|---|---|---|
| **0 — Spec lock** | Write `feature-spec.md`, `data-dictionary.md`, finalise the event schema and DB schema. **No code.** | 3 | The 18 features have written formal definitions. A reviewer could implement them without asking a question. |
| **1 — Setup + generator** | Repo, venv, `pip install -e ./ml`, DB schema + `create_all`, personas, temporal model, NASA-log calibration. | 7 | `python -m anomaly_ml.generator.generate` emits 45 days / 200 users / ~450k events. EDA notebook shows four visibly distinct persona distributions. |
| **2 — Features + baselines** | Blocks A/B/C, median/MAD, shrinkage, point-in-time baselines, correlation pruning. | 7 | 18-column feature matrix built. **`test_leakage.py` passes.** Correlation heatmap produced and any |ρ|>0.95 pair resolved. |
| **3 — ML CORE ⚑ GATE** | Train IF; ECDF calibration; band derivation; implement R1, R2, M2, M3; full metric suite; per-scenario recall; seed stability; sensitivity studies. | 10 | **The §4.11 comparison table is filled in.** M1 beats R2 on S6. If it does not → stop and diagnose before proceeding. |
| **4 — Backend** | FastAPI, 9 tables, ingest, session assembler, sweeper, scoring service, all endpoints, API-key auth. | 10 | Events POSTed → session auto-closes → score appears in DB within 60 s. All endpoints return correct shapes under `/docs`. |
| **5 — Frontend** | Six pages, all components, TanStack Query, Recharts. | 10 | All six pages render live backend data. Detail page shows the deviation panel. |
| **6 — Demo app + integration** | Flask demo app instrumented; `/demo/simulate`; `seed_demo.py`; `run_all.ps1`. | 6 | Browser action in demo-app → visible on dashboard. All six scenarios fire from the simulator. One command starts everything. |
| **7 — CERT validation** | Load r4.2 slice, map to schema, run pipeline, produce the second metrics table. | 5 | CERT metrics table exists with honest per-scenario breakdown. **Cuttable — see §9.3.** |
| **8 — Testing + SHAP** | Full test suite per §10; optional SHAP in detail view. | 7 | Test suite green. Edge cases from §10.5 covered. |
| **9 — Docs + viva prep** | `model-card.md`, `evaluation-report.md`, `demo-script.md`, README, final report, rehearsals. | 7 | Demo runs end-to-end three times without intervention. |

**Total ≈ 72 working days (~11–12 weeks at 6 days/week).**

## 9.3 Cut order if the schedule slips

Decide this now, while it is a calm engineering judgement rather than a panic:

1. **SHAP** (Phase 8) — the deviation report already explains the results; cut and state the limitation.
2. **CERT validation** (Phase 7) — highest credibility per day spent, but the project is coherent without it. Cut it and strengthen §3.4's circularity disclosure instead.
3. **Users page polish** (Phase 5) — keep the page (the two-user comparison lives there), drop the charts.
4. **M2 One-Class SVM / M3 LOF** (Phase 3) — keep R1, R2 and M1. **Never cut R2** — it is the entire "why ML?" argument.

**Never cut:** the comparison study (R1/R2 vs M1), `test_leakage.py`, Session Detail, the Model page, or `/demo/simulate`.

## 9.4 Critical path

```
Phase 0 -> 1 -> 2 -> 3 (GATE) -> 4 -> 6 -> 9
                          |        |
                          |        +-> 5 (frontend, parallel with 6 if possible)
                          +-> 7 (CERT, parallel with 4/5)
                                   +-> 8
```

Phases 5 and 7 can run alongside 4 if you have the bandwidth. Phases 0–3 are strictly serial.

---

# SECTION 10 — TESTING STRATEGY

## 10.1 ML tests (`ml/tests/`) — the ones with real content

| Test | Asserts | Why it exists |
|---|---|---|
| `test_leakage.py` ⚑ | Baseline for session *N* is byte-identical whether or not sessions ≥ *N* exist in the frame | **The single most important test.** Guards §4.4. Without it, inflated metrics look completely plausible |
| `test_generator_isolation.py` | No module under `generator/` imports from `features/` or `models/` (AST walk over the source tree) | Mechanically enforces the §3.4 schema firewall so circularity cannot creep back in |
| `test_features.py` | Hand-built 12-event session → exact expected 18-vector | Catches silent arithmetic drift |
| `test_mad_zero.py` | Constant-value user → finite z-score, no `ZeroDivisionError`, no `inf` | §0.4 item 4 |
| `test_shrinkage.py` | n=0 → w=0; n=10 → w=0.5; monotonic in n | §4.5 |
| `test_calibration.py` | ECDF output ∈ [0,1]; monotonic in raw score; min → ~0, max → ~1 | §4.6 |
| `test_determinism.py` | Same seed + same data → identical scores across two runs | Every reported number must be regenerable |
| `test_scenario_detection.py` | Each of S1–S6 injected → score above its expected band | Behavioural regression |
| `test_metrics_regression.py` | PR-AUC on the frozen test set ≥ (recorded − 0.05) | Stops a refactor quietly degrading the model |
| `test_feature_order.py` | Shuffled feature order → scoring raises, does not silently score | §4.10 guard |

## 10.2 Backend tests (`backend/tests/`)

- **Ingest:** valid batch → 201 + rows; duplicate `event_id` → 200, no duplicate; unknown `event_type` → 422; timestamp in the future → 422; batch of 501 → 422.
- **Session assembler:** events with no `session_id` → new session opened; a 31-minute gap → old session closed, new one opened.
- **Sweeper:** idle session closed with `closed_reason='idle_timeout'`; **a session that raises during scoring does not stop the loop and the next session still scores** (this is the test that matters — it guards against the silently-dead-sweeper failure mode).
- **Scoring service:** known feature vector → expected band; missing model artifact → clean 503, not a 500 traceback.
- **Endpoints:** every route's response shape; pagination boundaries (page 0, page beyond end, size > max); filters compose correctly; missing/wrong API key → 401.

## 10.3 Frontend tests

- **Vitest + RTL:** `ScoreGauge` renders correct band colour per threshold; `FeatureDeviationBars` sorts by |deviation| descending; `BandBadge` maps score→label at the exact boundaries (0.9499 / 0.95 / 0.9899 / 0.99); `AnomalyTable` renders an empty state rather than crashing on `[]`.
- **Playwright, two flows only:** (1) Overview loads → click a row in the anomaly table → Session Detail shows a score and a deviation panel. (2) Live Demo → trigger S1 → alert appears in the feed within 10 s.

Two E2E flows, not twenty. They cover the demo path, which is the only path that must not break.

## 10.4 System test

`scripts/system_test.py`: reset DB → seed 45 days → POST an S1 event burst → wait 65 s → assert `GET /api/v1/anomalies?band=highly` contains that session with score ≥ 0.99 and `top_factors[0].feature == "n_downloads"`.

This exercises every component in one script and is the thing to run before the viva.

## 10.5 Edge cases (explicit checklist)

| Case | Expected behaviour |
|---|---|
| Brand-new user, first session | Population baseline, `is_cold_start=true`, UI notice shown |
| User with exactly 1 prior session | MAD undefined → shrinkage w=0.09 → effectively population |
| Constant-behaviour user (MAD = 0) | ε floor + clip; finite z |
| Session with 0 events after login | Duration ~0, `actions_per_min` guarded by `max(duration,1)`; scored, not crashed |
| Session spanning midnight | `hour_sin/cos` from **start** hour (documented choice); duration correct across the boundary |
| Session spanning a DST change | All internal timestamps UTC; no DST in IST, but the code must not assume local time anywhere |
| Out-of-order event arrival | Features computed from sorted timestamps, not arrival order |
| Duplicate `event_id` | Idempotent, ignored |
| 12-hour session (forgotten tab) | Closed by idle timeout at last activity, not at 12 h — verify `ended_at` uses `last_event_at` |
| Model artifact missing/corrupt | Startup fails loudly with a clear message; do not start and serve wrong scores |
| `sklearn` version mismatch on unpickle | Refuse to load (§4.10) |
| Empty DB, first frontend load | Empty states everywhere, no crashes, no NaN in KPI tiles |
| Feature spec version mismatch | Scoring refuses; log tells you to recompute features |

---

# SECTION 11 — DEMO SCENARIO

Target: **12 minutes**, from `docs/demo-script.md`, rehearsed three times.

The structure front-loads ML credibility, then proves the system is live, then closes on honesty. `run_all.ps1` is already running before you start speaking.

| Time | Segment | What you show | What you say |
|---|---|---|---|
| **0:00–1:30** | **Established system** | Overview page with 45 days loaded: 12,847 sessions · 12,398 normal · 449 flagged · 200 users. Anomalies-over-time chart. | "This isn't a notebook — it's a running system with six weeks of monitored history." |
| **1:30–4:00** | **The ML case, up front** | Model page. Algorithm, hyperparameters, training size. Then the comparison table and per-scenario recall. | "Isolation Forest reaches PR-AUC 0.8x. A static threshold rule gets 0.5x. More importantly — look at S6, the composite scenario: the rule catches N%, the model catches M%. That gap is the reason this is a machine learning project." |
| **4:00–6:30** | **⚑ The two-user proof** | Users page. Open **user_0031** (light reader, baseline 4 actions) — a 20-action session, flagged **Highly Unusual, 0.97**. Then **user_0177** (power user, baseline 50) — a 70-action session, **Normal, 0.61**. Then user_0177 at 240 actions → **Highly Unusual**. | "Same model. Same threshold. 20 actions is an anomaly for one user and completely normal for the other. No fixed threshold can do that. This is what the per-user baseline features buy us." |
| **6:30–9:00** | **Live end-to-end** | Switch to the demo web app in a second browser tab. Log in as a normal user, view three pages, download one file, log out. Dashboard: session appears, **Normal, 0.42**. Then hit `Simulate S1` on the Live Demo page. Watch the alert land. | "Real browser, real HTTP, real ingestion — not a CSV replay. Now the same account behaving very differently." |
| **9:00–11:00** | **⚑ Explanation** | Session Detail for the new alert. Score gauge 0.91, band, deviation panel: *Downloads 47 vs usual 3 (+14.2σ) · Session 92 min vs usual 11 (+8.1σ) · Access hour 03:14, never before 08:00 · New device*. Radar chart. Event timeline. Click **Acknowledge**, add a note. | "The score is calibrated: 0.91 means more unusual than 91% of training sessions. And the admin gets a plain-English reason, not a number. Note the last row — pages viewed was only +0.4σ, so it isn't driving this. The ranking is real." |
| **11:00–12:00** | **Honest close** | CERT validation table (if built). Then the limitations slide. | "We validated on the CMU CERT insider-threat dataset — real, labelled, not ours. And to be clear about scope: this detects statistical deviation, not malice. A user who legitimately starts a new project will be flagged. It is a triage tool for an administrator, not an automated blocker." |

**Rules for demo day:**
- **Never type into the demo app to trigger an anomaly.** Use `/demo/simulate`. Typing 47 downloads live is a guaranteed failure.
- Have `/demo/reset` ready if a question derails the state.
- The seeded DB is committed to the repo. If everything else fails, the dashboard still has six weeks of data to discuss.
- Segments 4:00–6:30 and 9:00–11:00 are the two that win the viva. If time is cut, cut segment 1 and the CERT table, never those.

---

# SECTION 12 — RISKS, WEAKNESSES, AND VIVA EXPOSURE

Ordered by how likely they are to be attacked.

### R1 — Synthetic data circularity ⚑ *highest*
**Attack:** "You generated the anomalies and then detected them. That proves nothing."
**Reality:** Legitimate. It is the project's core epistemic weakness.
**Mitigation:** The four measures in §3.4 (schema firewall — mechanically tested; behavioural rather than feature-space injection; distribution calibration against a real access log; the CERT track).
**Answer to give:** *"Correct, which is why the generator is architecturally forbidden from importing the feature code — there's a test that enforces it — the normal-behaviour distributions are fitted to a real Apache log rather than invented, and we validate on CERT, which we didn't produce. The synthetic data lets us measure per-scenario recall with ground truth; CERT tells us it generalises."*

### R2 — Isolation Forest may not beat the R2 rule ⚑
**Attack:** "Your z-score rule does almost as well. Why the model?"
**Mitigation:** Discovered at the Phase 3 gate, not at the end. The relative-feature design plus S6 is the structural reason it should win.
**If it genuinely doesn't:** report it honestly with analysis. A well-analysed negative result on S1/S2 plus a clear win on S6 is a *better* project than a suspiciously uniform sweep. Do not tune until the numbers look good — that is overfitting to the test set and it is detectable.

### R3 — Point-in-time leakage
Silent, plausible-looking, invalidates everything. Guarded by `test_leakage.py` and the `as_of`-keyed baseline table. Mentioning this unprompted in the viva is a strong signal of maturity.

### R4 — "Boiling the frog" / adversarial baseline drift
Rolling baselines adapt to genuine behaviour change — which means a patient attacker can shift their own baseline gradually and never trigger a flag. **Real, known, unfixed limitation.** State it. The mitigation (a long-term baseline held alongside the short-term one, flagging divergence between them) belongs in Future Scope, not this build.

### R5 — Concept drift
Baselines and the model go stale. Handled by rolling windows plus scheduled retraining. No automated drift detection is built — say so.

### R6 — Anomaly ≠ attack ⚑
**Must be stated before an examiner states it.** The system detects statistical deviation. A user starting a new project, an auditor doing a legitimate bulk export, a developer testing — all get flagged. Precision at the Highly Unusual band is the number that quantifies this, and it should be reported without spin. Framing the output as a **triage queue for a human administrator**, never an automated action, makes this a design decision rather than a flaw.

### R7 — CERT label granularity
Scenario-level labels forced into session-level ones by an explicit rule that inflates positives. Disclose the rule.

### R8 — Explanation vs. explainability
See §6.4. The deviation report describes inputs, not the model's decision. Say "deviation report", not "the model's explanation".

### R9 — Small-n statistical validity
MAD over <10 sessions is noise. Handled by shrinkage (§4.5), but a user with 3 sessions is genuinely being scored against the population, and the UI must say so rather than implying a personal baseline exists.

### R10 — Scope
Six pages + generator + demo app + two data tracks + a comparison study is a lot for one semester. §9.3 fixes the cut order in advance.

### R11 — OneDrive ⚑ *practical, and specific to this machine*
The project path is `OneDrive\Documents\Implemetation\ML`. OneDrive sync will attempt to sync `venv/` (~thousands of files) and `node_modules/` (~tens of thousands). This causes file locks during `pip install` and `npm install`, corrupted virtualenvs, and severe I/O slowdowns — a well-known and genuinely disruptive failure.
**Do this in Phase 1, before anything else:** either move the repo outside OneDrive (`C:\dev\webapp-anomaly-detection`), or right-click `venv` and `node_modules` → **Always keep on this device** off / exclude them from sync. Moving it out is safer. Keep git as the backup mechanism, not OneDrive.

### R12 — Python 3.13 wheel availability
Minor. If a dependency has no 3.13 wheel and needs a C compiler, fall back to 3.12. Resolve in Phase 1.

### R13 — SQLite write concurrency
The sweeper and ingest both write. Handled with WAL mode and short transactions; sufficient at demo scale. Knowing *why* it is sufficient, and what would break first at scale, is the right viva answer.

## 12.1 Questions to prepare verbatim

1. Why Isolation Forest and not a supervised classifier? → *No labels in production; a classifier can only detect anomaly types it has seen; the goal is deviation from normal, not classification of known attacks.*
2. Why not just a threshold? → *Segment 4:00–6:30 of the demo. Then S6.*
3. What is `contamination` set to and why? → §4.7, including the leakage argument for `'auto'`.
4. Why scale features for a tree model? → §4.8 item 3: not for correctness — for split efficiency and baseline comparability.
5. What does 0.91 mean? → §4.6, exact sentence.
6. How did you choose 0.99? → §4.7, alert budget first, validation table second.
7. Why median and MAD instead of mean and standard deviation? → Contamination resistance; one bad session masks the next attack under mean/std.
8. What happens to a brand-new user? → §4.5 shrinkage, with the UI notice.
9. Why is accuracy not in your report? → 97% by predicting nothing.
10. How do you know you haven't leaked labels? → Unsupervised training, separate `labels` table, temporal split, `test_leakage.py`.
11. Would this work on a real application? → *The event schema is generic; instrumentation is one HTTP POST per action. What would need revalidation is the baseline window length and the band thresholds, which are application-specific.*

---

# SECTION 13 — WHAT NOT TO BUILD

| Not building | Why |
|---|---|
| WebSockets / SSE | 5 s polling is visually identical; removes connection-lifecycle bugs |
| Docker / Compose / K8s | SQLite + two `pip install`s. Docker adds a daemon dependency on demo day for zero benefit |
| Kafka / Redis / Celery / RabbitMQ | `asyncio.create_task` + a 60 s loop does the job at this scale |
| MLflow / DVC / W&B | A `models` table and versioned `.joblib` files is model registry enough for one model |
| Alembic | DB is regenerable in two minutes (§7.3) |
| Full auth / RBAC / registration | One operator, one API key (§5.3) |
| Email / SMS / Slack alerting | An external dependency that can fail live, for a feature that adds no ML content |
| Deep learning (LSTM / autoencoder) | Needs far more than 15k sessions to beat a forest; adds a heavy dependency; Future Scope |
| DBSCAN | No per-point anomaly score, no clean `predict` for unseen points |
| A second user-day model | Splits the project's focus for a marginal scenario class |
| Geo-IP / threat-intel lookups | External API that can rate-limit or go down mid-demo |
| Graph / sequence models over event order | An entire second research direction |
| Auto-remediation (blocking users) | Turns a false positive into a locked-out user. Also invites "what's your false positive rate?" as a hostile question rather than a metric |
| Multi-tenant / multi-application support | Pure complexity, zero ML content |
| 10 separate anomaly modules | The brief's own boundary. One system, six scenarios, one feature space |
| Automated retraining schedules | A manual `POST /model/train` button demos identically and has no cron to explain |
| File uploads in the demo app | Built solely to populate one rejected feature (§4.3) |

**The general test:** *does this add ML content, or does it add surface area?* If it adds surface area, it is a Future Scope bullet, and a well-justified Future Scope section scores better than a half-finished feature.

---

# SECTION 14 — CLAIMS THE PROJECT CAN AND CANNOT MAKE

Precision here is worth marks and costs nothing.

**Can claim:**
- Learns per-user behavioural baselines and detects statistically significant deviation from them.
- Scores every session on a calibrated 0–1 scale with a stated, precise interpretation.
- Detects six distinct behavioural anomaly classes, with measured per-class recall.
- Outperforms both a static-threshold and a per-user z-score rule on composite anomalies (S6), with evidence.
- Provides a plain-language deviation report for each alert.
- Validated on both purpose-built synthetic data and a real, independent labelled dataset (CERT r4.2).
- Ingests live traffic from a real instrumented web application.

**Cannot claim, and the report must not imply:**
- That it detects attacks, intrusions, malware, or "cyber threats" generally. It detects deviation.
- That the anomaly score is a probability of malicious intent.
- That it would work unchanged on any web application. Thresholds and window lengths are application-specific and would need revalidation.
- That it detects anomalies it was never shown a behavioural analogue of.
- That it is production-ready. It is single-tenant, single-operator, single-node, with a static model.
- That synthetic-data results transfer directly to production rates. CERT bounds this, but does not eliminate it.

---

*End of plan v1.0. Prepared for independent technical review prior to implementation.*
