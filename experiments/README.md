# Experiments

Code kept for reproducibility of earlier experiments. **Not part of the Syami product**: nothing under `src/syami` imports from here.

| File | What it is | Record |
|---|---|---|
| `b1_planning.py` | The version 1 deterministic planner (B1), replaced in production by planner v2 in S5; kept as E2's baseline | E2, D-055 |
| `legacy_plan.py` | Version 1 plan types (`SearchQueryPlan` and its parts), moved out of `syami.domain.search` in S5 | D-055 |
| `experimental_planning.py` | Experimental deterministic planner (subclass of the B1 planner) | H-001 |
| `llm_planning.py` | LLM planner prototype (local Ollama) with `GroundingValidator`. No LLM is selected for Syami (D-024). | H-001 |
| `tests/` | Their unit tests; run with the main suite | — |

The 60-query benchmark scripts are in `held_out_benchmark/` (`scratch/` until 2026-12-25, the path the decision log H-001 uses). Run them from the repository root as modules, so that `experiments` is importable:

```text
.venv\Scripts\python -m experiments.held_out_benchmark.run_held_out_benchmark      # needs a local Ollama with qwen3.5:4b
.venv\Scripts\python -m experiments.held_out_benchmark.analyze_held_out_benchmark
```

`run_held_out_benchmark` overwrites `held_out_benchmark/held_out_benchmark_results.json`, the verified H-001 record. Copy that file first if you re-run it.
