# Syami Query Planning & Hybrid Router Feasibility — Evaluation Handoff

> **Document status (added 2026-11-30): historical record, non-binding.**
> Its open decisions are resolved in [results.md](../results.md): deterministic planner first, no LLM selected (D-024); no orchestration framework adopted. The benchmark aggregates in §3 were recomputed from `scratch/held_out_benchmark_results.json` and match (H-001). The benchmark scorer has known weaknesses listed in H-001, so its accuracy figures are not a basis for decisions. The text below is unchanged.

---

## 1. Executive Context & Purpose

This document serves as the formal engineering handoff for the query-planning and hybrid-router feasibility investigation in **Syami**.

Over the recent experimental cycles, we evaluated whether local LLM inference (`qwen3.5:4b` via Ollama) should replace or supplement Syami's deterministic query planner (`QueryPlanner`). We constructed an isolated experimental deterministic planner with targeted fixes, evaluated both against a frozen **60-query held-out benchmark**, and measured plan correctness, harmful constraint rates, and latency.

This handoff records the empirical findings, the state of all preserved artifacts, and the open architectural questions to be reviewed in our next session with **Claude Code**.

---

## 2. Architectures Evaluated

```mermaid
flowchart TD
    UserQuery["User Natural Language Query"] --> A["Approach A: Production Deterministic Planner<br/>(QueryPlanner in planning.py)"]
    UserQuery --> B["Approach B: Experimental Deterministic Planner<br/>(ExperimentalQueryPlanner in experimental_planning.py)"]
    UserQuery --> C["Approach C: Grounded LLM Planner<br/>(LLMQueryPlanner + GroundingValidator in llm_planning.py)"]

    A --> OutA["Output: SearchQueryPlan<br/>(Baseline ~0.79 ms, 68.3% accuracy)"]
    B --> OutB["Output: SearchQueryPlan<br/>(Improved ~0.89 ms, 78.3% accuracy)"]
    C --> OutC["Output: SearchQueryPlan<br/>(Local Qwen3.5 4B ~6,303 ms, 75.0% accuracy)"]
```

### Approach A: Production Deterministic Planner (`QueryPlanner`)
- **Location:** [`src/syami/application/search/planning.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/src/syami/application/search/planning.py)
- **Design:** Hand-crafted, regex-based, bounded, zero-latency planner.
- **Strengths:** Sub-millisecond execution ($0.79\text{ ms}$ median); zero hallucinations; handles exact basenames, simple extensions, explicit dates, and quoted lexical clues flawlessly.
- **Observed Failures in Baseline:** Fractures paths with spaces (`C:\Users\Student\Documents\Java Notes.pdf`); treats entire sentences as filenames when ending in an extension (`Find the file named Sonique Backend Architecture.md`); drops conversational relative clauses into topic text; misses natural-language folder prepositions.

### Approach B: Experimental Deterministic Planner (`ExperimentalQueryPlanner`)
- **Location:** [`src/syami/application/search/experimental_planning.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/src/syami/application/search/experimental_planning.py)
- **Unit Test Suite:** [`tests/unit/test_experimental_planning.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/tests/unit/test_experimental_planning.py) (16 unit tests, 100% passing)
- **Design:** An isolated subclass of `QueryPlanner` incorporating 4 targeted fixes:
  1. *Windows & POSIX paths with spaces:* Bounded path regex preserving drive letters, spaces, and extension boundaries.
  2. *Named & multiword filenames:* Structured boundary scanner enforcing Title Case/ID tokens before extension, guarding whole-query matching against sentence text.
  3. *Natural-language folder syntax:* Extracts multiword folder constraints from `inside/in/under [the/my] <folder> folder/directory` without polluting topic text.
  4. *Conversational scaffolding removal:* Extended command heads (`Can you find`, `Could you please show me`) and past-tense study clauses (`in which I studied`, `I used`).
  5. *Qualitative size container predicates:* Extends `large/small` to match file types (`large PDFs`) using the existing 5MB `SOFT_ONLY` proxy while protecting non-container phrases (`large language models`).

### Approach C: Grounded LLM Planner (`LLMQueryPlanner` + `GroundingValidator`)
- **Location:** [`src/syami/application/search/llm_planning.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/src/syami/application/search/llm_planning.py)
- **Unit Test Suite:** [`tests/unit/test_grounding_validator.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/tests/unit/test_grounding_validator.py) (24 unit tests, 100% passing)
- **Model:** Local `qwen3.5:4b` running under Ollama (`think: false`).
- **Design:** Dense grounded system prompt generating structured JSON adhering to `SearchQueryPlan`. Followed by `GroundingValidator`, which enforces literal substring grounding on all metadata predicates, drops ungrounded identity probes, and downgrades speculative temporal markers.

---

## 3. Held-Out Benchmark & Empirical Findings

### 3.1 Benchmark Dataset Location & Structure
- **Dataset File:** [`scratch/held_out_benchmark_dataset.json`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/scratch/held_out_benchmark_dataset.json) (60 queries across 12 categories, pre-defined before evaluation).
- **Evaluation Runner:** [`scratch/run_held_out_benchmark.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/scratch/run_held_out_benchmark.py) (reproducible, self-contained).
- **Statistical Analyzer:** [`scratch/analyze_held_out_benchmark.py`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/scratch/analyze_held_out_benchmark.py).
- **Machine-Readable Results:** [`scratch/held_out_benchmark_results.json`](file:///c:/1st%20year%20learning%20programs/AI%20File%20Management/Syami/scratch/held_out_benchmark_results.json) (180 KB, complete plan outputs and timings).

### 3.2 Measured Aggregate Results ($N = 60$)

| Evaluation Metric | Baseline Deterministic (A) | Experimental Deterministic (B) | Grounded LLM (C) |
| :--- | :---: | :---: | :---: |
| **Plan Correctness Rate** | 41 / 60 (68.3%) | **47 / 60 (78.3%)** | 45 / 60 (75.0%) |
| **Harmful Restrictive Constraints** | 6 | 6 | **1** |
| **Median End-to-End Latency** | **0.79 ms** | **0.89 ms** | 6,303.7 ms (~6.3 s) |
| **p90 End-to-End Latency** | **1.86 ms** | **3.40 ms** | 6,718.3 ms (~6.7 s) |
| **Maximum Observed Latency** | 10.27 ms | 9.27 ms | 7,787.8 ms (~7.8 s) |
| **Token / Inference Cost** | 0 tokens | 0 tokens | ~930 prompt / 125 eval tokens |

### 3.3 Category Breakdown (Accuracy)

| Category | Queries | Baseline Det (A) | Experimental Det (B) | Grounded LLM (C) |
| :--- | :---: | :---: | :---: | :---: |
| Exact Filenames & Paths | 5 | 3 / 5 (60%) | 3 / 5 (60%) | 3 / 5 (60%) |
| Multiword Names & Paths with Spaces | 6 | 5 / 6 (83%) | 5 / 6 (83%) | 5 / 6 (83%) |
| Short Topical Keywords | 5 | 4 / 5 (80%) | 4 / 5 (80%) | 4 / 5 (80%) |
| Conversational & Narrative Queries | 6 | 4 / 6 (67%) | **6 / 6 (100%)** | **6 / 6 (100%)** |
| Natural-Language Directory References | 5 | 0 / 5 (0%) | **3 / 5 (60%)** | **3 / 5 (60%)** |
| File-Type Restrictions | 6 | 4 / 6 (67%) | 4 / 6 (67%) | 4 / 6 (67%) |
| Quoted Phrases & Repeated Terms | 4 | 3 / 4 (75%) | 3 / 4 (75%) | **4 / 4 (100%)** |
| Date & Time References | 5 | 4 / 5 (80%) | 4 / 5 (80%) | 4 / 5 (80%) |
| File-Size & Recency Clues | 4 | 3 / 4 (75%) | **4 / 4 (100%)** | 2 / 4 (50%) |
| Topic Words Resembling Metadata | 5 | **4 / 5 (80%)** | **4 / 5 (80%)** | 1 / 5 (20%) |
| Genuinely Ambiguous Queries | 4 | **4 / 4 (100%)** | **4 / 4 (100%)** | **4 / 4 (100%)** |
| Adversarial Pairs | 5 | 3 / 5 (60%) | 3 / 5 (60%) | **5 / 5 (100%)** |

---

## 4. Why LLM Integration Remains Under Consideration

Despite the Grounded LLM's 6.3-second latency and lower aggregate accuracy (75% vs. 78.3%), LLM planning demonstrated a clear capability in **one specific linguistic area**:

### Semantic Role Disambiguation (Container vs. Topic)
In English queries mentioning file types, deterministic keyword regexes cannot discern whether a word describes the document container or the subject matter:
- **Query H56:** `"Word document about PDF parsing"`
  - *Expected:* Container is Word (`ext:.docx`), topic is `"PDF parsing"`.
  - *Deterministic:* Emits `ext:.pdf` (harmful filter that completely excludes the target `.docx` file from SQLite candidate retrieval).
  - *Grounded LLM:* Correctly emits `ext:.docx` and leaves `"PDF parsing"` in topical text.
- **Query H57:** `"PDF about Word document templates"`
  - *Expected:* Container is PDF (`ext:.pdf`), topic is `"Word document templates"`.
  - *Deterministic:* Emits `ext:.docx` (harmful filter).
  - *Grounded LLM:* Correctly emits `ext:.pdf`.
- **Query H33:** `"find notes on PDF formatting and rendering"`
  - *Deterministic:* Emits `ext:.pdf`.
  - *Grounded LLM:* Correctly recognizes that `"PDF"` is the object of preposition `"on"`, avoiding any format filter.

---

## 5. Known Limitations & Unresolved Evaluation Concerns

1. **Synthetic vs. Production Distribution:** The 60-query benchmark deliberately contains 10 adversarial queries (16.7% of the set). In typical desktop file search, container-topic collisions represent $< 1\%$ of queries.
2. **Plan Correctness vs. Retrieval Ranking:** Our benchmark evaluates structural field matching (`SearchQueryPlan`). A query with minor conversational noise in `topical_text` often retrieves the correct file via dense `SentenceTransformer` vectors in LanceDB, whereas an erroneous mandatory metadata filter causes fatal zero-candidate elimination.
3. **Hardware Latency Bound:** All benchmarks were measured on a dedicated RTX 4050 GPU. On CPU-only client machines, local LLM inference degrades to 15–30 seconds per query.
4. **Qualitative Size Heuristics:** In `planning.py`, qualitative size (`large`) defaults to $5\text{MB}$ with `MetadataEnforcement.SOFT_ONLY`. While `SOFT_ONLY` prevents candidate filtering, the $5\text{MB}$ number is an internal proxy without user-objective ground truth.

---

## 6. Open Decisions for Future Sessions (Revisiting with Claude Code)

When resuming this work with **Claude Code**, address these architectural decision points:

1. **Promotion of Targeted Deterministic Improvements:**
   - Should the validated logic in `experimental_planning.py` be merged into production `planning.py`?
   - *Rationale:* It boosts deterministic accuracy from 68.3% to 78.3% at $0.89\text{ ms}$ latency with zero new dependencies.
2. **Deterministic Preposition Rule vs. LLM Fallback:**
   - Can the 3 remaining semantic role failures (`H33`, `H56`, `H57`) be resolved deterministically by checking if an extension keyword is preceded by `about`, `on`, `discussing`, or `explaining`?
   - If yes, deterministic accuracy reaches **> 83%**, eliminating the final justification for an LLM query planner.
3. **Decoupled Assistant Mode vs. Inline Search Router:**
   - Should Ollama / LLM inference be excluded entirely from the primary search pipeline and reserved exclusively for an explicit conversational agent mode (e.g. `/ask` or a document Q&A sidebar) where 6-second response times are expected?
4. **Feasibility of LangChain or Lightweight Frameworks:**
   - Would incorporating LangChain, LlamaIndex, or Outlines provide cleaner structured outputs, or would it introduce unnecessary dependency bloat compared to Syami's native Python design?

---

## 7. Artifact Manifest & Verification

### Preserved Production Code (Untouched)
- `src/syami/application/search/planning.py`
- `src/syami/domain/search.py`
- `docs/QUERY_ARCHITECTURE.md`
- `tests/unit/test_query_planner.py`

### Preserved Experimental Code & Benchmarks
- `src/syami/application/search/experimental_planning.py` (Experimental planner)
- `tests/unit/test_experimental_planning.py` (16 unit tests)
- `src/syami/application/search/llm_planning.py` (LLM planner + GroundingValidator)
- `tests/unit/test_grounding_validator.py` (24 unit tests)
- `scratch/held_out_benchmark_dataset.json` (60-query benchmark dataset)
- `scratch/held_out_benchmark_results.json` (Complete results across all 3 models)
- `scratch/generate_held_out_dataset.py` (Dataset generator)
- `scratch/run_held_out_benchmark.py` (Benchmark test runner)
- `scratch/analyze_held_out_benchmark.py` (Statistical analysis script)

### Cleaned Temporary Artifacts
- `scratch/test_experimental_logic.py` (Deleted — scratch prototype)
- `scratch/run_full_comparison_benchmark.py` (Deleted — superseded by 60-query runner)
- `scratch/__pycache__/` (Deleted)
