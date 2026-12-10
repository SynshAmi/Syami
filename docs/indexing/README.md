# Indexing and storage work (S0–S8)

Research, plans and evidence behind the indexing pipeline's storage safety, single-owner model, durable
traversal and scale tuning. The current behaviour is described in [../ARCHITECTURE.md](../ARCHITECTURE.md) and
[../TECHNICAL_OVERVIEW.md](../TECHNICAL_OVERVIEW.md); these files explain why it is that way and what was measured.
Code comments and tests cite them by name (for example "SYAMI_INDEXING_PLAN_REVIEW.md, P11").

| Document | What it is |
|---|---|
| [SYAMI_STORAGE_ARCHITECTURE_RESEARCH.md](SYAMI_STORAGE_ARCHITECTURE_RESEARCH.md) | Independent research on storage write amplification and options |
| [SYAMI_INDEXING_PLAN_REVIEW.md](SYAMI_INDEXING_PLAN_REVIEW.md) | Independent architecture review and the S0–S8 plan (P0–P11) that the work followed |
| [S0_AUDIT.md](S0_AUDIT.md), [S0_STORAGE_INVESTIGATION.md](S0_STORAGE_INVESTIGATION.md), [S0_STORAGE_ARCHITECTURE_PROPOSAL.md](S0_STORAGE_ARCHITECTURE_PROPOSAL.md) | S0: lifecycle audit, write-amplification investigation, storage proposal |
| [S0_P0_RESULTS.md](S0_P0_RESULTS.md) | S0: P0 baseline measurements, identity matrix and budgets |
| [GROUP_0_COMPLETION_REPORT.md](GROUP_0_COMPLETION_REPORT.md) | Group 0: storage safety (free-space reserve, accounting) |
| [SYAMI_GROUP_1_REPOSITORY_AUDIT.md](SYAMI_GROUP_1_REPOSITORY_AUDIT.md) | Source-backed audit before Group 1 |
| [GROUP_1_REVISED_IMPLEMENTATION_PLAN.md](GROUP_1_REVISED_IMPLEMENTATION_PLAN.md) | Group 1 plan as implemented (supersedes [GROUP_1_IMPLEMENTATION_PLAN.md](GROUP_1_IMPLEMENTATION_PLAN.md), kept for history) |
| [G1_0_COMPLETION_REPORT.md](G1_0_COMPLETION_REPORT.md) … [G1_5_COMPLETION_REPORT.md](G1_5_COMPLETION_REPORT.md) | Group 1 stage reports: crash-test harness (G1.0), one index owner (G1.1), attempt guards and the schema upgrade with its backup (G1.2–G1.3), start-up recovery (G1.4), batched publication behind a flag, off by default (G1.5) |
| [S8_RESULTS.md](S8_RESULTS.md) | S8: scale acceptance, measured tuning (schema 14), limits and what was not measured |
| [V1_RELEASE_PLAN.md](V1_RELEASE_PLAN.md) | The remaining steps to V1 as planned on 2026-12-09 (history; the release steps are now in [../DEVELOPMENT.md](../DEVELOPMENT.md)) |

The benchmark scripts are in `eval/indexing/` (see its README); every benchmark runs inside its disk guard.
