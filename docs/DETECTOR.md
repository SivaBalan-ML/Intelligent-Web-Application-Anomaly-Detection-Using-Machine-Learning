# Anomaly Detector — Isolation Forest

**Phase 3, Steps 3–6.** The detector that consumes the frozen 32-feature matrix and produces per-session anomaly scores.

```bash
.venv\Scripts\python.exe -m scripts.train_detector      # train + persist
.venv\Scripts\python.exe -m scripts.evaluate_detector   # score + oracle eval
```

Read [`FEATURE_ANALYSIS.md`](FEATURE_ANALYSIS.md) first for the correlation and ablation findings that justify the input.

---

## What the detector is, and is not

It is an **unsupervised** Isolation Forest over the 32-feature session vector. It learns the shape of the *bulk* of behaviour and scores each session by how easily a random-split tree isolates it. It never sees a label during training.

It detects **behavioural deviation from the population and from each user's own baseline**. It is not an attack detector, an intrusion detector, or a malware classifier. A high score means "this session sits far from normal in feature space" — a reason to *look*, nothing more.

---

## Three layers of separation

The code keeps model input, evaluation labels, and diagnostics in physically different places:

| Layer | Where | Sees labels? |
|---|---|---|
| **Model input** | `detector.dataset.load_model_input` → `ModelInput.X` | **No** — returns features + metadata only |
| **Evaluation labels** | `detector.dataset.load_eval_labels` | The oracle; a *different function* returning a *different object* |
| **Diagnostics** | `detector.evaluation`, `scripts.evaluate_detector` | Joins the two by `session_id` **after** scoring |

There is no code path from training to a label. `test_training_ignores_scenario_labels` proves it: deleting every label leaves the trained model bit-for-bit identical.

---

## Isolation Forest configuration

Defined in `detector/model.py::DetectorConfig`, persisted inside the model bundle.

| Parameter | Value | Why |
|---|---|---|
| `n_estimators` | 300 | Enough trees that the score is stable seed-to-seed (Spearman ρ > 0.95 between seeds — `test_different_seed_can_differ_but_stays_close`). |
| `max_samples` | 256 | sklearn's recommended default. Isolation Forest is designed to sub-sample; larger samples swamp the short paths that isolate anomalies. |
| `contamination` | 0.038 | See below — the one number that looks like a threshold. |
| `random_state` | 42 | Explicit seed; training is reproducible. |
| `n_jobs` | 1 | Deterministic. Parallel trees can reorder floating-point sums and make scores non-reproducible. |

### The contamination number, explained rather than hidden

`contamination` is the only Isolation Forest parameter that resembles a threshold — it sets the cut-point of the boolean `predict()`. It is **not** a hidden magic number:

- It **defaults to the observed anomaly rate** in the synthetic data — 137 injected / 3,639 sessions ≈ **0.038** — not an arbitrary 0.1.
- It is a **constructor argument** (`--contamination` on the training script), so it is configurable and its provenance is documented in one place.
- **It does not affect the results this project reports.** The evaluation ranks sessions by the *continuous* `raw_score`; ROC AUC, average precision, and every per-scenario number are threshold-free. `contamination` moves only the `predict()` flag, which the evaluation deliberately does not use. That is the whole reason the headline metrics are ranking-based: no arbitrary cut-off drives them.

## Three scores, one model

| Output | Meaning |
|---|---|
| `raw_score` | `−score_samples()`. Higher = more anomalous (sklearn's own score runs the other way; the sign is flipped so the number matches intuition). This drives all evaluation. |
| `anomaly_score` | `raw_score` mapped to 0–1 by the **empirical CDF of the training scores**. A percentile, not a probability: 0.98 = "more anomalous than 98% of training sessions". **Monotonic in `raw_score`, so it never changes the ranking** — only makes the number readable. `test_anomaly_score_is_in_unit_interval_and_monotonic` enforces this. |
| `band` | Display sugar for a future dashboard (`NORMAL` / `SLIGHTLY_UNUSUAL` / `HIGHLY_UNUSUAL`). Not used by the evaluation. |

The 0–1 calibration is trained on the training scores themselves and frozen into the bundle, so the same session gets the same 0–1 number at inference — exactly as it would in production.

---

## Training artifact format

`artifacts/isolation_forest.joblib`, a single joblib bundle:

```
config               DetectorConfig (feature names + order, spec version, hyper-params, seed)
forest               the fitted sklearn IsolationForest
train_scores_sorted  sorted training raw scores  (the frozen ECDF calibration)
trained_at           UTC timestamp
n_train_sessions     row count trained on
```

**Feature ordering is part of the model.** A tree ensemble is meaningless if columns arrive in a different order at inference. The exact ordered feature list lives inside the bundle and is re-checked on every `raw_score` / `predict` call:

- `test_detector_rejects_wrong_feature_order` — swapping two columns raises, it does not silently mis-score.
- `test_detector_rejects_wrong_column_count` — a dropped column raises.
- On `load`, a `feature_spec_version` mismatch refuses the model rather than scoring against a stale contract.

---

## Inference flow

```
session_features table
   └─ load_model_input(db)                # features only, canonical order
        └─ AnomalyDetector.load()          # frozen forest + frozen ECDF
             ├─ raw_score(X, names)         # order re-checked
             ├─ anomaly_score(X, names)     # frozen ECDF → 0..1
             └─ predict(X, names)           # boolean (uses contamination)
                  └─ anomaly_results table  # one row per (session, model_version)
```

Inference **never refits** anything — not the population artifacts, not the forest, not the calibration. `test_training_does_not_refit_population_artifacts` and `test_save_load_round_trip_produces_identical_scores` (identical to 10 decimals through save/load) hold this line.

---

## Evaluation methodology

The labels are joined in **after** scoring, to answer one question: *do the sessions we deliberately made unusual receive higher scores than ordinary ones?* Everything is **ranking-based** — no threshold is optimised.

### 1. Overall ranking — full model, 32 features, seed 42

| Metric | Value | Reading |
|---|---|---|
| **ROC AUC** | **0.929** | P(a random anomaly outranks a random normal session). 0.5 = useless. |
| **Average precision** | **0.597** | Area under precision–recall. Base rate 0.038 → **15.8× lift**. The honest metric when anomalies are rare. |

### 3. Top-K — an analyst reviewing the top *k*

| k | precision@k | recall@k |
|---|---|---|
| 50 | 0.800 | 0.292 |
| 100 | 0.690 | 0.504 |
| 137 (= #anomalies) | 0.555 | 0.555 |
| 200 | 0.445 | 0.650 |

Reviewing the top 100 of 3,639 sessions surfaces **half of all injected anomalies at 69% precision** — the practical way such a system is used.

### 4. Score distributions (0–1)

| group | n | mean | p50 | p90 |
|---|---|---|---|---|
| normal | 3,502 | 0.484 | 0.483 | 0.873 |
| anomalous | 137 | **0.913** | **0.973** | 0.996 |

The anomalous median (0.973) sits above the normal p90 (0.873): the distributions are well separated, with the expected tail overlap.

### 2 & 5. Per-scenario detectability

Mean percentile-rank of each scenario's sessions within the full ordering (percentile is stable even at n = 3, where a per-scenario AUC would not be). **19 of 25 scenarios reach mean percentile ≥ 0.90.**

**Strongest (≥ 0.98):** S04 repeated-page (0.999), S06 rapid burst (0.997), S09 failed logins (0.997), S03 unique pages (0.996), S25 cold-start deviation (0.994), S02 downloads (0.991). These are large single-session deviations — exactly what Isolation Forest isolates most easily.

**Hardest (mean < 0.80) — reported honestly, not hidden:**

| Scenario | mean% | Why it is hard |
|---|---|---|
| S16 Sudden Change in Working Hours | 0.717 | A *gradual* schedule drift. `schedule_shift_hours` captures the trend, but each individual session is only mildly off, so per-session isolation is weak. This is the scenario the Phase 2 brief flagged as inherently subtle. |
| S14 Unusual Login Time | 0.738 | A one-hour-off login for a user with a broad hour distribution barely moves `hour_rarity`. Correctly so — it *should* be a weak signal, not a false alarm. |
| S05 Unusual Data Volume | 0.794 | Bytes are collinear with download count; on this data the deviation is often within the user's own spread. |
| S23 Multi-Behaviour Deviation | 0.805 | Deliberately spread thin across many features so no single one spikes — designed to be caught by the *combination*, which is near the model's resolution limit. |

These are genuine limitations of an unsupervised single-session model, not bugs. S16 and S24 (low-and-slow, which the model *does* reach at 0.961) are the composite/gradual scenarios the architecture always expected to be hardest.

### 6. Do legitimate persona differences stay low-scored? — a real caveat

The per-user normalisation aims to make a heavy user and a light user's *normal* sessions score similarly. Measured on normal sessions only:

| persona | normal sessions | mean 0–1 score | p90 |
|---|---|---|---|
| moderate | 1,213 | 0.373 | 0.809 |
| heavy | 1,661 | 0.474 | 0.859 |
| night_shift | 150 | 0.671 | 0.902 |
| light | 478 | **0.740** | 0.931 |

**This is not flat, and the honest reading matters.** Block B removed almost all of the raw 9.5× volume spread (a heavy user is *not* scored as anomalous for being heavy — 0.474 is moderate). But **light and night_shift users' normal sessions still score higher than the mid-range.** Two causes, both understood:

1. **Sparse-population personas sit in low-density regions of feature space.** Light users (few, small sessions) and night_shift users (only 7% of the population) are genuinely rarer, and Isolation Forest scores rarity. Per-user *relative* features fix the within-user comparison; they cannot make a globally rare behaviour look common, because `hour_sin`/`hour_cos` and several Block A raw features are absolute by design (FEATURE_SPEC limitation #5).
2. **Cold-start sessions concentrate in the lighter personas**, and those are scored against mostly-population norms.

The gap is real but **bounded and directionally correct** — no persona's normal sessions are pushed into the anomalous band's core (all means < 0.75, well below the anomalous median of 0.973). It is a documented residual, and the concrete next step is in the limitations below.

---

## Reproducibility & leakage protection (Step 6)

Nine detector-layer tests in `tests/test_detector.py`, none duplicating Phase 2's feature-level guards:

| # | Guarantee | Test |
|---|---|---|
| 6.1 | Retraining never refits the frozen population artifacts | `test_training_does_not_refit_population_artifacts` |
| 6.3 | Training never reads a label (deleting all labels → identical model) | `test_training_ignores_scenario_labels` |
| 6.4 | Inference uses the frozen model; save/load is identical to 1e-10 | `test_save_load_round_trip_produces_identical_scores`, `test_scoring_the_same_matrix_twice_is_identical` |
| 6.5 | Feature order/count cannot silently change | `test_detector_rejects_wrong_feature_order`, `test_detector_rejects_wrong_column_count` |
| 6.6 | Same seed + data → identical model; different seeds → stable ranking (ρ > 0.95) | `test_same_seed_same_data_gives_identical_models`, `test_different_seed_can_differ_but_stays_close` |
| Step 5 | The User A / User B property, end-to-end through the real forest | `test_same_absolute_volume_is_ranked_by_who_did_it` |

Steps 6.2 (future sessions can't alter historical feature values) and label-separation *in the feature matrix* are already covered by `tests/test_leakage.py` from Phase 2 and are not repeated.

### Step 5 — the central property, through the whole stack

Phase 2 proved the z-score arithmetic. Step 5 proves it **survives the Isolation Forest**: a light user and a heavy user each perform the *same* 25-page session; the detector scores the light user's higher, decided purely by each user's own history. No threshold is asserted — only the ranking, exactly as in Phase 2.

---

## Limitations

1. **Synthetic labels.** Every metric measures separation of *injected* patterns from a *generated* baseline. It is evidence the representation carries signal — **not** a real-world detection rate. Real behaviour is messier and unlabelled.
2. **Residual persona sensitivity.** Light and night_shift normal sessions score above mid-range (0.740 / 0.671). Bounded and understood, but not eliminated. The next step is a **per-user or per-persona score calibration** (convert raw scores to per-user percentiles before banding), which would flatten this without touching the model — a Phase 4 concern, not a feature-layer change.
3. **Single-session resolution.** Gradual scenarios (S16 schedule drift, S14 mild time shift) are near the model's limit *by construction*. Catching them reliably would need explicit trend features or a sequence model — a different model class, deliberately out of scope.
4. **Contamination is display-only here.** The 0.038 default is defensible and configurable, but any deployment that relied on `predict()` (rather than the ranking) would need to tune it to its own tolerance for review volume.
5. **No temporal validation split.** The forest trains on all sessions and is evaluated on the same set. For an unsupervised model with no label-driven fitting this does not overfit *labels*, but a stricter protocol would fit on an early window and score a later one. The frozen-artifact design already supports this; wiring a train/score time split is a clean Phase 4 addition.
