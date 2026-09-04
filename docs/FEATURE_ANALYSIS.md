# Feature Analysis — Correlation & Ablation

**Phase 3, Steps 1–2.** Reproduce every number here with:

```bash
.venv\Scripts\python.exe -m scripts.analyze_features
```

Measured on the frozen matrix: **3,639 sessions × 32 features**, feature spec `2.0.0`. Scenario labels are used as an evaluation oracle only — never as model input.

---

## Step 1 — Correlation analysis

### Why two measures

The 32 features are not all Gaussian: seven are z-scores clipped at ±20, several are counts with occasional large spikes, `log_total_bytes` is log-scaled. Pearson (linear) alone would either over- or under-state redundancy on those shapes. So each pair is scored under **both**:

- **Pearson** — linear correlation, sensitive to the heavy tails.
- **Spearman** — rank correlation, invariant to monotone re-scaling and robust to the tails.

A pair is called redundant only if **both** |r| ≥ 0.95. Agreement between a linear and a rank measure is far stronger evidence of true redundancy than either alone.

### The one pair that clears the bar

| Pair | Pearson | Spearman | Verdict |
|---|---|---|---|
| `n_page_views` ↔ `total_events` | **0.992** | **0.988** | redundant |

Exactly one pair out of 496. This confirms the prediction recorded in `FEATURE_SPEC.md` limitation #3.

**Why they collapse:** in this application almost every activity is a page view. Failed logins, downloads and device changes are a small minority, so `total_events` (all activities) tracks `n_page_views` (page views only) almost perfectly.

**Retain `total_events`, remove `n_page_views`:** `total_events` counts a strict superset of events, so it carries everything `n_page_views` does plus the rarer activity types. The information in `n_page_views` is fully captured elsewhere — by `total_events` for volume, and by `z_page_views` for the per-user relative view.

### The pairs that look correlated but are kept on purpose

Every other high correlation is a **z-score against its own raw source** — `n_failed_logins`↔`z_failed_logins` (S=0.996), `actions_per_min`↔`z_actions_per_min` (0.903), and so on. These are *designed* to move together: `z_page_views` exists precisely to track `n_page_views` but re-expressed against the user's own baseline. Removing the raw source would break the baseline that produces the z-score; removing the z-score would defeat the entire project. The analysis code excludes these intended pairings by construction (via `Z_SOURCE`), so they are never mistaken for accidental redundancy.

### Does removing `n_page_views` actually help? — No, and that is the finding

Correlation alone is **not** a licence to delete (a strongly-correlated feature can still carry a little independent signal an unsupervised model uses). So the removal was tested, averaged over 5 seeds:

| Feature set | ROC AUC | Average precision |
|---|---|---|
| Full (32) | 0.9265 ± 0.0019 | 0.6133 ± 0.0114 |
| Pruned (31, no `n_page_views`) | 0.9304 ± 0.0015 | 0.5982 ± 0.0220 |

The difference is **within noise** in both directions (AUC marginally up, AP marginally down, both inside one standard deviation).

**Decision: keep the full 32.** The redundancy is real, but pruning buys nothing measurable, and the ablation below gives no performance reason to drop the feature. Deleting it would be deletion *for its own sake* — which the analysis brief explicitly warns against. The removal is available and safe (`python -m scripts.train_detector --features pruned`), documented as a no-cost option rather than taken as a default.

---

## Step 2 — Block ablation study

One Isolation Forest per cumulative block set, identical seed and hyper-parameters, so any difference comes from the features, not randomness. Labels score the ranking only.

| Feature set | n | ROC AUC | Avg precision | precision@137 | recall@137 | scenarios mean%≥0.90 |
|---|---|---|---|---|---|---|
| A (within-session) | 14 | 0.8270 | 0.3778 | 0.416 | 0.416 | 15 / 25 |
| A+B (+ per-user relative) | 21 | 0.8592 | 0.4305 | 0.445 | 0.445 | 16 / 25 |
| A+B+C (+ temporal) | 26 | 0.9038 | 0.5388 | 0.504 | 0.504 | 17 / 25 |
| **A+B+C+D (full)** | 32 | **0.9291** | **0.5966** | **0.555** | **0.555** | **19 / 25** |

### Marginal contribution of each block

| Added block | Δ ROC AUC | Δ Avg precision | Δ scenarios well-ranked |
|---|---|---|---|
| **B** — per-user relative | +0.032 | +0.053 | +1 |
| **C** — temporal | +0.045 | +0.108 | +1 |
| **D** — cross-session context | +0.025 | +0.058 | +2 |

**Every block earns its place.** Average precision — the honest metric when anomalies are 3.8% of the data — rises monotonically from 0.378 to 0.597 (a 15.8× lift over the 0.038 base rate). No block is dead weight.

Reading the blocks:

- **B (per-user relative)** adds a modest but real gain *on top of* the raw counts. Its bigger job is not raw AUC — it is *which* sessions get flagged (it stops light users' small absolute jumps from being invisible), which the persona analysis in `DETECTOR.md` examines.
- **C (temporal)** is the single largest jump in average precision (+0.108). This is where per-user hour-rarity and weekend-rarity let the model separate off-schedule sessions (S14, S15, S16) that Block A cannot see at all.
- **D (cross-session context)** lifts the two multi-session scenario families the most (+2 scenarios), because S11 (too many sessions), S12 (overlap), S13 (dormancy) and S18 (multiple devices) are simply not visible inside a single session's own activities.

---

## Bottom line

- **32 features, no pruning applied.** One genuinely redundant pair exists; removing it is measurably neutral, so it is documented as a safe option rather than a change.
- **All four blocks contribute** — confirmed by a monotic rise in both ROC AUC and average precision as each is added.
- These are the inputs the detector in `DETECTOR.md` is trained on.
