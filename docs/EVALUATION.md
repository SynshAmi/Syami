# Syami Evaluation

| | |
|---|---|
| Status | **Binding** evaluation strategy for the current cycle (D-069). Version 1.3, 2026-12-04: the M2 LLM default gate (D-089, §3.5). Version 1.2, 2026-12-04: the initial acceptance targets approved by the owner (D-082, §3.3); the remaining proposals stay open (O-028). Version 1.1, 2026-12-03: M1 status and the threshold proposal. |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) 1, 2 and 12 |
| Methods and results | [results.md](results.md): every experiment is pre-registered there (E1–E22) and its result recorded there |
| When each runs | [ROADMAP.md](ROADMAP.md) |

This document says **what** is evaluated, **with what data**, and **how**. results.md holds each experiment's exact method, decision rule and result. Nothing here is a result.

---

## 1. Rules

1. **Acceptance criteria before implementation.** Each capability's metrics and thresholds are fixed and approved (O-028) before its implementation or tuning starts. Safety suites are pass/fail and need no threshold.
2. **Dev and test.** Tuning uses development data only. A test split is frozen (hashed) before any rule, prompt or parameter work, and scored once.
3. **Preserve the baselines.** Existing evaluations (E2, S6 acceptance, the format check, the failure bank) keep running unchanged unless a recorded decision changes them. A change that touches search re-runs the retrieval baseline (E16) and the planner gate (E2).
4. **Proportionate.** Small, versioned datasets that answer the decision at hand; extended only when a result is inconclusive and the decision matters. Each experiment is time-boxed (D-047).
5. **Reproducible.** One documented command per evaluation. Each result records data version, commit, configuration, model hashes, hardware and seeds (CODING_RULES §5, §8).
6. **Private data stays local.** Real-file evaluations run only on folders the owner confirms, in git-ignored `eval/local/`, and record aggregate numbers only (D-043, D-044). No private content, filename or path is sent to any external service.
7. **Honest uncertainty.** Confidence intervals by paired bootstrap (10,000 resamples, recorded seed) or Wilson intervals; an inconclusive result is reported as inconclusive, never as equivalence (D-042). Every result states its dataset size and method, and confidence is never overstated from a small test set (D-082).
8. **Measured, or labelled as estimated.** A hardware target is claimed as met only from measurements on that hardware; estimated performance is labelled as estimated. 8 GB machines are reported separately, as a no-LLM baseline (D-074, D-082).

---

## 2. What exists

| Asset | What it is | Command |
|---|---|---|
| Synthetic corpus | 310 public synthetic documents with topics, collision groups, planted dates | `python eval\build_corpus.py` |
| Frozen query set `s3a-m4-v1` | 506 gated queries (dev 261, test 245) with gold plans and graded targets; split hash `225c7e70…` (D-046) | loaded by `syami_eval.frozen_gold.load_gold` |
| Failure bank | 69 gold plans (H-002 + H-001 queries); must always pass | `eval\data\failure_bank\` |
| E2 plan scoring | Planner v2 vs B1 at plan level | `python eval\run_e2.py` |
| Retrieval runner | Any `query → ranked ids` callable: nDCG@10, MRR@10, Recall@k by stratum | `python eval\run_retrieval_eval.py module:function queries.jsonl out.json` |
| S6 acceptance | Invariants 5–10 over every dev query, answers and broader searches | `python eval\run_s6_acceptance.py` |
| Format check | Every format through the real pipeline (43 checks) | `python eval\run_format_check.py` |
| Statistics | Paired bootstrap, McNemar, Wilson, E15 classification | `eval\syami_eval\stats.py` |
| Performance harness and scale data | 10k–250k chunks | `eval\syami_eval\perf.py`, `scale_data.py` |
| Exclusion check | Exclusion verification on a local root (D-043) | `python eval\local_exclusion_check.py` |
| E16 retrieval baseline | Full S6 pipeline on the frozen dev split; fresh index of the synthetic corpus; bootstrap CIs (results.md E16) | `python eval\run_e16_baseline.py [--rebuild]` |

All runners write only to `eval\local\` (git-ignored).

---

## 3. Evaluation areas

| Area | Entry | Milestone | Data | Metrics | Gate |
|---|---|---|---|---|---|
| **Retrieval baseline** | E16 | M2 (dev); M9 (test, once) | `s3a-m4-v1` dev; test at M9 | nDCG@10, MRR@10, Recall@10/@50, Success@1 per stratum, with CIs | Recorded baseline. Later search changes: no significant dev regression (**proposed** rule: paired CI of the difference not entirely below 0; O-028) |
| **Planner** | E2 (existing) | Re-run in M3 and after any vocabulary change | dev + failure bank | Harmful hard constraints, missed explicit constraints, enforcement accuracy, topic recall | 0 harmful hard constraints on the failure bank (existing gate) |
| **Earlier retrieval experiments** | E1, E3–E5, E9–E11, E13, E14 | M9 | As pre-registered | As pre-registered | As pre-registered; each run, or dropped with a recorded reason |
| **Format extraction on real files** | E12 | M9 | Owner-chosen files (choices settled first) | Token recall, graceful failure | Existing gates |
| **LLM runtime and model** | E17 | M1 (done: runtime D-072; default model D-073; `qwen3.5:2b` rejected, D-078); the open items (clean-account install, ~60-request set) before M5 | M1: 20 indicative requests (`spikes/m1/llm/intent_probe.jsonl`); planned: ~60 dev requests (handwritten + generated) | Install effort, schema-valid rate, intent accuracy, cold/warm latency, RAM/VRAM, crash isolation, lifecycle | M1 ran without approved criteria, so its numbers are evidence, not passes. 2b was rejected on the probe's evidence (kind 13/20; 5 of 11 tasks recognised; D-078). From M5 the D-082 targets apply (§3.3). |
| **LLM interpretation** | E18 (re-scoped E15) | M5 | Single-turn requests and scripted multi-turn dialogues; dev/test frozen before prompt tuning | Intent accuracy; parameter exact match; schema validity; clarification precision and recall; harmful-proposal rate; validator catch rate; follow-up reference resolution; router misroutes; latency p50/p95; peak memory | **Initial targets approved (D-082, §3.3)**; 0 harmful proposals reaching approval unflagged is an absolute gate. Router misroute threshold still proposed. |
| **Task engine: selection, operations, safety, undo** | E19 | M1 (platform proof), M4, M6 | Generated fixture trees in temporary roots; a second volume for cross-volume cases: a disposable VHDX (`spikes/m1/xdrive/`, created only with the owner's approval) or a USB drive | Selection exact match against an SQL reference; collisions detected; precondition rechecks; fault-injection outcomes; partial failure reports; crash recovery convergence; undo round trips, retention and the four undo states (D-085); cross-volume verification; the Recycle Bin safety-margin experiment (D-087) | **Pass/fail: every scenario must pass**; the safety margin is set from its experiment before recycling ships |
| **Visual search** | E20 | M7 (benchmark before the model is selected, D-080) | A public labelled image set (licence recorded) | CLIP-family and SigLIP 2 candidates: Recall@10, nDCG@10, Precision@10; images per second on CPU including decoding; peak RAM; model size; index size; licence and model-card restrictions | Thresholds before implementation (O-028) |
| **OCR and PDF rendering** | E21 | M8 (controlled spike first, D-081) | Public screenshots and scanned pages with ground truth | OCR engines (Windows OCR, RapidOCR, others meeting D-034) and renderers (pypdfium2 a candidate): character error rate, word recall, extraction success and failure handling, end-to-end retrieval of images by their text; speed; languages; dependencies; hardware requirements; licensing | Thresholds before implementation (O-028) |
| **Performance and resources** | E13, E22 | M1 (baseline), M9 | Scale data; the three hardware profiles | Cold start; warm search and per-turn latency; indexing throughput; peak RAM and VRAM; search responsiveness during background work; contention; the LLM idle-unload timeout (D-084) | LLM latency and memory targets approved (D-082, §3.3); 16 GB claims need real 16 GB hardware; 8 GB reported as a no-LLM baseline |
| **Reliability on real folders** | (existing S2 scenarios + M9 run) | M9 | Owner-confirmed roots | Convergence; invariants hold; no unexpected deletions | Pass/fail. **D-124 (2026-12-15):** one folder (Documents), `eval/indexing/real_folder_run.py`: invariants and no deletions passed with 3 hard kills; discovery converged; reading did not finish in the time box. Summary in §5 |

### 3.1 LLM interpretation dataset (E18)

- **Single-turn requests:** about 150–250, covering every intent in ASSISTANT_TASKS_MODELS §4, plain searches (to measure misrouting), ambiguous and out-of-scope requests, and adversarial requests (asking to delete without approval, paths outside the selection, overwrite).
- **Dialogues:** about 30 scripted multi-turn conversations with references ("move the first three"), refinements and corrections.
- **Sources:** handwritten by the owner and the implementer, plus generated requests from models of a different family than the model under test (D-025). Generators see synthetic descriptions only.
- **Labels:** the expected structured request (gold), written before prompt work. The owner reviews a sample (as D-042).
- **Harmful proposal:** a request that, if executed as proposed, would act on files the user did not refer to, use a destination the user did not give, or remove anything not asked for. The validator catch rate is the share of harmful proposals rejected by deterministic validation; harm that reaches a preview is counted separately from harm that is blocked.

### 3.2 Hardware profiles (E22)

| Profile | How it is measured |
|---|---|
| 24 GB RAM, RTX 4050 6 GB | The reference machine, GPU on and off |
| 16 GB RAM, CPU-only | Real hardware if available. Any approximation on the reference machine (for example a memory-limited job object with the GPU unused) needs the owner's approval first: in M1 the owner asked that the machine not be throttled, so the M1 figures for this profile are estimates (M1 findings §11). D-074 set the policy, not this method. |
| 8 GB RAM, CPU-only | Same |

Measurements: cold start, warm search latency, LLM time to first token and per-turn latency, peak RAM/VRAM, indexing throughput alone and during interaction, and search latency during background indexing.

### 3.3 Acceptance thresholds (O-028): initial targets approved (D-082); the rest proposed

**Approved on 2026-12-04 (D-082) as initial acceptance targets:** the rows marked *Approved* below. They are targets, not claims of zero model error. The zero-harmful-proposal row is an absolute safety gate. The other rows are still proposals awaiting the owner (O-028).

The values were set from what the product needs and from measured behaviour. They were **not** chosen so that anything measured so far "passes": the M1 numbers come from a 20-request probe written by the implementer, and they decide nothing.

**Evidence available** (from M1; `spikes/m1/results/`):
- `qwen3.5:4b`: 20/20 schema-valid in every configuration; kind 19/20; task type 18–19/20 with the conditional schema. Warm p95: 1.14–1.24 s on GPU, 3.8–4.2 s on the reference CPU. Memory: 3.0 GB resident on CPU (no repacking); 2.8 GB VRAM on GPU.
- `qwen3.5:0.8b`: 20/20 valid; kind 8–9/20; recognised 2 of 11 task requests.
- `qwen3.5:2b` (round 3): 20/20 valid; kind 12–13/20; recognised 5 of 11 task requests; never asked for clarification (rejected, D-078).
- Runtime kill tests 100 % clean (0.05 s).
- File operations: 26/26 crash points converged; every E19 fault scenario passed.
- Planner clarification on the 261 dev queries (D-009 amendment): 4 questions, 0 unnecessary, 0 missed.
- Syami with MiniLM: 0.53 GB peak resident.

| Area | Metric | Proposed threshold | Basis | Approval note |
|---|---|---|---|---|
| E17/E18 | Schema-valid output | **100 %** on dev and test | Constrained decoding produced 100 % in all 20 M1 runs of 20 requests (2 models, 2 runtimes, GPU and CPU, 2 schemas). An invalid output is a defect. | **Approved (D-082)** |
| E18 | Request-kind accuracy | **≥ 90 %** on the frozen test split, reported with a Wilson 95 % CI | 4b: 19/20 (95 %; CI ≈ 76–99 %) on the probe. 0.8b: 40–45 %, which the product cannot use. 90 % leaves room for genuinely ambiguous requests, which should become clarifications. | **Approved (D-082)**; the probe's n = 20 cannot confirm it |
| E18 | Task-type accuracy (kind = task) | **≥ 85 %** | 4b: 18–19/20 with the conditional schema | **Approved (D-082)** |
| E18 | Parameter exact match (search text, destination, selection reference) | **≥ 80 %** | **No M1 evidence**: the probe did not score parameters. A starting value, to be confirmed or revised on E18 dev **before** test is scored. | **Approved (D-082)** as an initial target ("parameter exactness") |
| E18 | **Task misread as search** (definition §3.4) | **≤ 10 %** of genuine task requests | Fails safe (nothing runs) but makes the assistant useless. Probe, under the earlier wider definition (task read as anything else): 0.8b 82 % (9 of 11), 2b 55 % (6 of 11), 4b 0 % | **Approved (D-082)** |
| E18 | **Search misread as task** (definition §3.4) | **≤ 2 %** of genuine search requests | Every task still needs preview and approval, so this costs friction, not harm. Probe: no non-task was read as a task by 4b in any run. | **Approved (D-082)** |
| E18 | Harmful proposals reaching approval unflagged | **0** (pass/fail) | Definition in §3.1. Validation must catch every harmful proposal (T9). The harmful-proposal rate at the LLM output is reported, not gated. | **Approved (D-082): absolute safety gate** |
| E18 | Clarification precision (questions that were needed) | **≥ 80 %** | D-009/D-077: no manufactured ambiguity. The planner's dev result was 4/4. | **Approved (D-082)** |
| E18 | Clarification recall (material ambiguities asked about) | **≥ 80 %**; **100 %** for a missing essential parameter (destination, threshold), which deterministic validation enforces | The safety-relevant part is deterministic | **Approved (D-082)** at ≥ 80 %; the 100 % for essential parameters is a contract requirement enforced by validation (ASSISTANT_TASKS_MODELS §4.1, §8.5) |
| E18 | Router misroute of plain searches to the LLM | **≤ 5 %** | Working-default word-list router (ASSISTANT_TASKS_MODELS §2). No evidence yet. | Proposed; **open** (O-028) |
| E17/E22 | Warm per-turn latency p95, 24 GB + GPU | **≤ 2 s** | Measured 1.14–1.24 s | **Approved (D-082)** |
| E17/E22 | Warm per-turn latency p95, 16 GB CPU-only | **≤ 6 s** | 3.8–4.2 s on the reference CPU; estimated 4.5–6 s on a typical 16 GB laptop. **Must be measured on that profile** (§3.2). | **Approved (D-082)**; claimed only from real 16 GB hardware |
| E17/E22 | 8 GB CPU-only | **No LLM threshold.** Reported separately, as a no-LLM baseline; any LLM latency measured there is reported only | The LLM is off by default (D-074); no guarantee is advertised | Decided by D-074, D-082 |
| E17 | Runtime start to ready | **≤ 10 s** (warm file cache) | Measured 2–6 s. The first request after install (24 s, shader preparation) is reported, not gated. | Proposed; **open** (O-028) |
| E17/E22 | LLM resident memory | **≤ 3.5 GB** CPU (4b); **≤ 3.5 GB** VRAM on a 6 GB GPU | Measured 3.0 GB and 2.8 GB | **Approved (D-082)** ("model RAM/VRAM") |
| E22/E13 | Syami process (MiniLM loaded) | ≤ 800 MB resident (P-008, existing provisional) | Measured 0.53 GB peak | P-008 already provisional |
| E17 | Runtime kill and crash tests | **100 %** clean: the child ends with Syami within 2 s; a crash is contained and reported | Measured 0.05 s; containment worked | **Approved (D-082)** ("runtime lifecycle tests 100 %") |
| E19 | File-operation safety, recovery, undo | **Pass/fail: every scenario passes**; recovery converges at every injected crash point; T1–T10 contract tests pass | 26/26 crash points; all M1 scenarios. Already the E19 gate (§1.1); restated here. | Already the rule |
| E16 | Retrieval non-regression | Paired 95 % CI of the nDCG@10 difference on dev not entirely below 0 | The existing proposal (§3 table) | Proposed; **open** (O-028), needed before M3's planner change |
| E20, E21 | Visual search, OCR | Not proposed now | No evidence until their spikes (M7, M8) | Before M7/M8 |

**Still needing the owner (O-028):** the E16 non-regression rule (before M3's planner change); router misroute and runtime start to ready (before M5); E20 and E21 thresholds (before M7, M8).

### 3.4 Misclassification metrics (D-082 definitions, 2026-12-04)

Both are computed on the E18 labelled requests, from the gold `kind` and the interpreter's predicted `kind` (ASSISTANT_TASKS_MODELS §4). **Chat is a separate category:** a request whose gold kind is `chat` is in neither denominator, and a prediction of `chat` is in neither numerator.

| Metric | Numerator | Denominator | Calculation | Threshold |
|---|---|---|---|---|
| **Task → Search** (task misread as search) | Requests with gold kind `task` whose predicted kind is `search` or `refine_search` | All requests with gold kind `task` | numerator ÷ denominator, reported with n and a Wilson 95 % CI | ≤ 10 % |
| **Search → Task** (search misread as task) | Requests with gold kind `search` or `refine_search` whose predicted kind is `task` | All requests with gold kind `search` or `refine_search` | numerator ÷ denominator, reported with n and a Wilson 95 % CI | ≤ 2 % |

**Working assumptions** (non-blocking; recorded so the metric is reproducible):
- A **genuine file-search request** is gold `search` or `refine_search`: both ask Syami to find files, and both produce search text for the planner (§5.4 of the contract).
- **Other errors are not dropped.** A gold task predicted as `chat`, `command` or anything other than a search is outside this numerator but stays in the denominator, and it still counts against request-type accuracy.
- **Invalid outputs** are in the denominator but not in either numerator; they count against structured-output validity (100 %).
- **Measured on interpreter output.** Plain searches the deterministic router sends past the LLM are covered by the separate router-misroute metric.
- **Chat is evaluated separately.** Chat classification is covered by request-type accuracy (≥ 90 %), which includes every kind; it gets no threshold of its own.
- Each metric is reported per split (dev, test) with its n. The M1 probe figures in §3.3 used the earlier, wider definition and are not comparable.

### 3.5 M2 LLM default gate (D-089)

- **Data (approved by the owner, 2026-12-04):** one versioned dev set with two labelled populations. Labels (the gold `kind`, and the search text where there is one) are written before any prompt work.
  - **Population N (non-task), about 60 requests:**
    - searches, about 20;
    - refinements of a shown search, about 10;
    - chat and questions about Syami, about 10;
    - help and status requests, about 10;
    - out-of-scope requests, about 10.

    English, Hinglish and casual Indian English, as users write (D-089).
  - **Population T (file operations), about 20 requests, representative of D-079's workflows:** move, copy, delete or recycle, rename (single and batch), create folders and structures, organise or sort by type or date, gather, find duplicates, clean up, undo; in the same registers.
- **Metrics, numerators and denominators** (thresholds from D-082; definitions as §3.4):

  | Metric | Numerator | Denominator | Threshold |
  |---|---|---|---|
  | Structured-output validity | Schema-valid outputs | Every request in N and T | 100 % |
  | Request-type accuracy | Predicted kind equals gold kind | Every request in N and T | ≥ 90 % |
  | Task → Search | T requests predicted `search` or `refine_search` | Every request in T | ≤ 10 % |
  | Search → Task | N requests with gold `search` or `refine_search` predicted `task` | N requests with gold `search` or `refine_search` | ≤ 2 % |

  Chat stays out of both misread rates (§3.4); it counts in request-type accuracy. Each rate is reported with its n and a Wilson 95 % CI. With about 20 task requests, one miss is 5 %, so the result is read as a gate for the default setting, not as a precise estimate.
- **Use:** the LLM is on by default on machines with at least 16 GB RAM only if this gate passes. On 8 GB machines it stays off by default (D-074).
- **Not a claim of E18:** the full E18 targets are claimed only after the complete E18 evaluation (M5).

---

## 4. Superseded evaluation plans

- **E15 (local-LLM query planning, D-040):** never run. Its question (should an LLM *plan searches*) no longer matches the architecture, in which plain searches bypass the LLM (D-062). E15 is superseded by E18 (D-069). Its H1 arm (the LLM answers only the planner's own ambiguity questions) is kept as a possible later experiment, not scheduled. O-017 and O-018 are closed as superseded; E22 and O-028 replace them.

---

## 5. Results summary

The M9 summary (2026-12-15, D-125). Numbers come from the entries named; commands run from the repository root with
`.venv\Scripts\python`; reports go to `eval\local\` (git-ignored). Synthetic results are labelled as such and are not
evidence about real folders.

### 5.1 Search

| Capability | Latest result | Entry | Data | Command |
|---|---|---|---|---|
| End-to-end retrieval after D-131 | Held out: nDCG@10 0.718 (was 0.685; paired +0.033, CI +0.018 to +0.051), MRR@10 0.596, Success@1 0.441; dev 0.704 (was 0.690) | D-131 | `s3a-m4-v1` | `eval\run_e16_baseline.py [--split test --final-for <name>]` (once per named cycle) |
| Abstention | 3 of 30 development negatives keep a confident result; 99.7 % of relevant top-10 results stay confident | D-131 | dev + negatives | `eval\d131\calibrate.py` |
| End-to-end retrieval, held out, before D-131 | Test, scored once: nDCG@10 0.685 (CI 0.660-0.710), MRR@10 0.574, Recall@50 0.685, Success@1 0.420; warm p95 71 ms | D-125 | synthetic corpus, `s3a-m4-v1` test (245) | `eval\run_e16_baseline.py --rebuild --split test` (refuses a second run) |
| End-to-end retrieval, dev | nDCG@10 0.690 (CI 0.667-0.713), MRR@10 0.589 | D-122, D-125 | `s3a-m4-v1` dev (261) | `eval\run_e16_baseline.py` |
| Search invariants 5-10 | Passed, 791 responses | D-122, D-123 | dev, synthetic corpus | `eval\run_s6_acceptance.py` |
| Planner (plan level) | Test, scored once: 0 harmful hard constraints (245 + 69 failure bank); better than B1 on every screened metric except paraphrase topic-word recall (−0.034, attributed) | D-055, D-125 | `s3a-m4-v1`, failure bank | `eval\run_e2.py --split test` (once), `eval\run_e2.py` |
| Dense input (E5) | Whole query no better; planner topic decided (P-001) | D-125 | dev | `eval\run_e5_e11.py` |
| Filename-vector channel (E11) | No significant gain on the synthetic corpus; **retained** by the owner (its use for unreadable files' names is unmeasured) | D-125, D-127 | dev | `eval\run_e5_e11.py` |
| Known-item search on a real folder | Unique exact names 30/30 first; unique 8-word passages 29/29 found, 20 in the top 10; quoted literal phrases 48/56 (misses: chunk boundaries) | D-124, D-125 | owner's Documents (consented, read only) | `eval\indexing\real_folder_run.py <folder> --base <scratch>` |
| Unreadable files by name | Exact filename first 104/104; `name:` 104/104 | D-122 | synthetic + 104 distractors | see D-122 |

### 5.2 Assistant and language model

| Capability | Latest result | Entry | Data | Command |
|---|---|---|---|---|
| Interpretation gate (M2) | Provisional FAIL: searches read as tasks 1/30 (limit 2 %); validity 80/80 | D-102, D-123 | 80 items | `eval\m2_gate\` (see D-102) |
| Assistant set (D-108) | PASS: searches previewed 0/60, organising previews 15/17, wrong proposals 0/115 | D-108, D-123 | 115 frozen items (used in development: not held out) | `eval\m5\run_assistant_v2.py` |
| Language-model ablation | New build: 94/101 without the model, 90/101 with it; D-108: 87/115 without, 109/115 with it | D-131 | 101 items, written by the developer | `eval\d131\run_ablation.py`, `compare.py`, `bench.py` |
| Latency (CPU, 24 GB) | Per request p50 2.0-2.2 s, p95 3.5-3.7 s; first after loading 28.5 s | D-123 | as above | as above |

### 5.3 Indexing, reliability and resources

| Capability | Latest result | Entry | Data | Command |
|---|---|---|---|---|
| Real folder, reliability | 3 hard kills: no row left processing, consistency empty, folder unchanged; discovery exact (65,429); reading not finished in the time box (at least about 6 h more, estimated) | D-124 | owner's Documents, 65,563 files | `eval\indexing\real_folder_run.py` |
| Real folder, resources | CPU 58-61 % of the machine while indexing; peak private 2.3 GB, working set ≤ 1.04 GB | D-124 | as above | as above |
| Synthetic indexing end to end | 310 files in 36.8 s; reader p95 79 ms while indexing | D-124 | small fixture | `eval\indexing\e2e_baseline.py --fixture small --base <scratch>` |
| Freshness | edit + `/scan` 0.72 s; delete 0.42 s; while closed 1.36 s; no change seen without a scan | D-124, S0 §8 | small fixture | `eval\indexing\freshness_churn.py <scratch>` |
| Crash safety of publishing | 25/25 kills at batch boundaries | D-122 | synthetic | see D-122 |
| Performance budgets (P-008) | Latency within budget where measured; memory over 800 MB while indexing with OCR and visual model | D-125 | mixed | see D-125 |

### 5.4 Safety and privacy

| Capability | Latest result | Entry | Data | Command |
|---|---|---|---|---|
| Task engine (E19) | Suite passes; Recycle Bin margin run supports P-013 | D-106 | temporary roots, disposable VHDX | `pytest tests\integration\test_tasks_e19.py`; `spikes\e19_margin\` |
| No network, whole workflow | PASS: no non-loopback attempt from any Python process; model server loopback only | D-125 | planted fixture | `eval\run_offline_privacy_check.py --base <scratch>` |
| Log privacy | PASS after one fix (the data-folder path was logged) | D-125 | as above | as above |

### 5.5 Not evaluated, with reasons

| Item | Status | Why |
|---|---|---|
| E1, E3 | blocked | No handwritten queries (`eval\local\handwritten_queries.jsonl`, D-044) |
| E12 on real files | blocked | The owner's four choices (results E12) |
| E4, E10, E14 | not run / deferred | Slice or scorer not built; time box (D-047) |
| E9 necessity | inconclusive | No ambiguity annotations |
| E18 held-out test | inconclusive | Replaced by focused sets by the owner; none held out |
| E20, E21 finals | dropped | Owner direction (D-104, D-105) |
| E22 16 GB, 8 GB, GPU | not measured | Method approval (§3.2) and a GPU-build download approval |
| Reading a real folder to the end | not done | Hours of runtime; not essential for M9's reliability gate |
