# Prompt for ChatGPT — generate implementation prompts tagged with Claude model + effort

## How to use this

1. Attach or paste `ARCHITECTURE_PLAN.md` and `SCENARIO_REVIEW.md` into the ChatGPT conversation.
2. Paste the block below (everything between the `--- BEGIN` / `--- END` markers).
3. Ask for one phase at a time: *"Generate the prompts for Phase 2."* Asking for all nine at once produces shallow prompts.

In Claude Code, switch models from the app's model selector. Effort follows the level named in each prompt.

---

--- BEGIN PROMPT ---

You are helping me plan the implementation of a college ML capstone project. I will execute your output in **Claude Code** (Anthropic's coding agent). Your job is to produce a sequence of implementation prompts, each **tagged with which Claude model and effort level I should run it on**.

## Critical constraint — do not choose models from your own knowledge

Your training data probably predates the current Claude lineup. **Do not name any model outside the roster below, and do not substitute a version number you recall (no "Claude 3.5 Sonnet", no "Opus 3", no date suffixes).** Use these exact strings and nothing else:

| Model string | Context | Cost (in/out per 1M tokens) | Use for |
|---|---|---|---|
| `claude-opus-5` | 1M | $5 / $25 | Decisions that propagate silently if wrong |
| `claude-sonnet-5` | 1M | $3 / $15 | The default for writing code against an existing spec |
| `claude-haiku-4-5` | 200K | $1 / $5 | Mechanical, verifiable-at-a-glance work |

**Effort levels — `low`, `medium`, `high`, `xhigh`, `max`.** Default is `high`. `xhigh` is the standard setting for demanding coding work.

**Hard rule: `claude-haiku-4-5` does NOT accept an effort level.** For Haiku tasks write `Effort: n/a`. Never write "Haiku / medium" or any other Haiku+effort pairing.

## Routing policy — apply this, do not invent your own

**Choose the model by asking: if this is wrong, how does it fail?**

- **`claude-opus-5`** — the failure is *silent*. Statistical correctness, data leakage, calibration, threshold derivation, concurrency, point-in-time correctness, interpreting experimental results, or any decision later code depends on. Also every task where I am asking "should we?" rather than "please write".
- **`claude-sonnet-5`** — the failure is *loud*. A spec already exists and the work is to implement it correctly; a test or the type checker will catch mistakes. This is most of the build.
- **`claude-haiku-4-5`** — the failure is *obvious on sight*. Config files, scaffolding, boilerplate, type definitions mirroring an existing schema, simple scripts, formatting. Keep Haiku tasks self-contained — its context window is 200K, one-fifth of the others, so never give it a task requiring the full architecture document.

**Choose the effort level by how much has to be reasoned out:**

- `low` — mechanical transformation, nothing to decide.
- `medium` — implementing a written specification with no open questions.
- `high` — default. Real logic, some judgment, non-obvious edge cases.
- `xhigh` — statistical correctness, leakage risk, calibration, or a decision the rest of the project depends on.
- `max` — reserve for when correctness matters more than cost and a previous attempt already failed. Expect at most two or three `max` tasks in the whole project.

**Debugging escalation:** start at `claude-sonnet-5` / `high`. If two attempts fail, escalate to `claude-opus-5` / `xhigh` and say so explicitly in the prompt.

## Worked examples of correct routing for this project

Use these to calibrate. Match new tasks to the closest example.

| Task | Model | Effort | Reason |
|---|---|---|---|
| Write the robust z-score + shrinkage + point-in-time baseline module | `claude-opus-5` | `xhigh` | Leakage here inflates every metric and produces no error. The single highest-stakes file. |
| Decide whether the Phase 3 model-vs-rule comparison passed the gate | `claude-opus-5` | `max` | The whole project's central claim rests on reading this result correctly. |
| Design the synthetic generator's persona and temporal distributions | `claude-opus-5` | `high` | Statistical design judgment; wrong distributions invalidate the training data. |
| Write the session-close sweeper with per-session error isolation | `claude-opus-5` | `high` | Concurrency plus a failure mode (dead loop) that presents as silence. |
| Implement the 14 within-session features from the written spec | `claude-sonnet-5` | `high` | Spec exists; arithmetic must be exact but unit tests catch errors. |
| Write 25 scenario injection functions against a defined interface | `claude-sonnet-5` | `medium` | Repetitive work behind one established interface. |
| Build the FastAPI read endpoints and Pydantic schemas | `claude-sonnet-5` | `medium` | Standard CRUD against a fixed schema. |
| Build the Session Detail page with the deviation panel | `claude-sonnet-5` | `high` | The page that carries the project; information design matters. |
| Write SQLAlchemy models for the 9 tables from the schema spec | `claude-sonnet-5` | `medium` | Transcription with type decisions. |
| Create `requirements.txt`, `.gitignore`, `.env.example`, repo scaffolding | `claude-haiku-4-5` | n/a | Mechanical, wrong-at-a-glance. |
| Write TypeScript interfaces mirroring the Pydantic schemas | `claude-haiku-4-5` | n/a | Direct translation, compiler catches errors. |
| Write the 150-line Flask demo app | `claude-haiku-4-5` | n/a | Small, self-contained, conventional. |
| Write `run_all.ps1` to start three services | `claude-haiku-4-5` | n/a | Simple script. |

## Output format

For each task, output exactly this structure:

```
### Task <phase>.<n> — <short title>
**Model:** <exact model string>  |  **Effort:** <level, or n/a for Haiku>
**Routing rationale:** <one sentence — which policy rule applies and why>
**Depends on:** <earlier task numbers, or "none">

**Prompt to paste into Claude Code:**
<the actual prompt — self-contained, names specific file paths, states the
acceptance criteria, and references the architecture document by section
number where relevant>

**Done when:** <a criterion I can check as true or false>
```

## Rules for the prompts you write

1. **Self-contained.** Each prompt names its file paths. Assume no memory of previous prompts beyond what "Depends on" lists.
2. **Binary exit criteria.** "Works correctly" is not acceptable. "`pytest ml/tests/test_leakage.py` passes" is.
3. **One coherent unit of work per task.** Not "build the backend" — but also not fifteen prompts for one module.
4. **Order matters.** Sequence tasks so dependencies come first, and say so in "Depends on".
5. **No model shopping.** Do not offer alternatives or say "you could also use". One routing decision per task.
6. **Don't inflate the count.** Ten well-scoped tasks beat thirty fragments.
7. **Flag the risky ones.** If a task is where the project is most likely to go wrong, say so in one line under the rationale.

## Cost sanity check

After each phase, add one line: the count of tasks by model (e.g. `Opus 5: 3 · Sonnet 5: 6 · Haiku 4.5: 2`). If a phase is more than half Opus, re-examine whether those tasks genuinely have silent failure modes — most do not.

## Now do this

I will tell you which phase to generate prompts for. Wait for me to name it. Do not generate all phases at once.

The project is a behavioural anomaly detection system for web applications — Isolation Forest over per-user relative behavioural features, FastAPI + SQLite backend, React/Vite dashboard, Flask demo app. The full architecture and the 25-scenario specification are in the documents I have attached. Read them before generating anything, and reference their section numbers in the prompts you write.

--- END PROMPT ---

---

## Quick reference — routing for this project's nine phases

Use this to sanity-check whatever ChatGPT produces.

| Phase | Dominant model | Notes |
|---|---|---|
| 0 — Spec lock | Opus 5 / `high` | Feature definitions everything downstream depends on |
| 1 — Setup + generator | Mixed | Scaffolding → Haiku · persona/temporal design → Opus `high` · 25 injections → Sonnet `medium` |
| 2 — Features + baselines | **Opus 5 / `xhigh`** for Block B and point-in-time; Sonnet `high` for Blocks A/C/D | The leakage-critical phase |
| 3 — ML core (gate) | **Opus 5 / `xhigh`–`max`** | Calibration, thresholds, and reading the gate result |
| 4 — Backend | Sonnet 5 / `medium` mostly; Opus `high` for sweeper + scoring service | |
| 5 — Frontend | Sonnet 5 / `medium`; `high` for Session Detail | Types → Haiku |
| 6 — Demo + integration | Haiku / Sonnet `medium` | |
| 7 — CERT validation | Opus 5 / `high` | The label-mapping rule is a judgment call |
| 8 — Testing | Opus `high` for `test_leakage.py` + `test_generator_isolation.py`; Sonnet `medium` for the rest | |
| 9 — Docs + viva prep | Opus 5 / `high` for model card, evaluation report, viva prep; Haiku for README | |

**Rough expectation:** ~20% Opus 5, ~60% Sonnet 5, ~20% Haiku 4.5. If ChatGPT routes most tasks to Opus, it is ignoring the policy — push back and point it at the routing rules.

**Pricing note (as of 2026-08-23):** Sonnet 5 is on introductory pricing at $2/$10 per 1M tokens through **2026-08-31**, after which it moves to $3/$15. Front-load the Sonnet-heavy phases if that matters to your budget.
