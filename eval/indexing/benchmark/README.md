# Indexing benchmark

How indexing speed was measured for v1.0.0, the results, and the data behind them (2026-12-23).

| File | What it is |
|---|---|
| `raw_2026-12-23.json` | Every run: per file its type, size, status and the second it became searchable. File names, paths and content hashes were removed |
| `results_2026-12-23.json` | The summary computed that day, with the search comparison (query, same first result, shared top five) |
| `summarise.py` | Recomputes the timings and memory from the raw data: `python summarise.py raw_2026-12-23.json` |
| `make_workloads.py` | Copies the test files. Sources are arguments; the 2026-12 runs used the owner's own folders, which are not included. Nine Syami documents in `text` have changed since |
| `run.py`, `bench.sh`, `queries/` | The driver, the sequence, and the search queries |

**Versions:** `base` = 595dd6e (before the indexing work), `d137` = bdbe054, `now` = 95f94fd (the same `src` as v1.0.0).
Runs named `s1` and `s2` were stopped after 3 minutes on purpose, to repeat the early phase.

## Results

| Workload | Files | Measure | 595dd6e | bdbe054 | now |
|---|---|---|---|---|---|
| Mixed | 1,011 | total time | 1,104 s | 1,076 s | 1,082 s |
| Mixed | 1,011 | half of the files searchable | 891 s | 43–45 s (3 runs) | 45 s (3 runs) |
| Mixed | 1,011 | all photos visually searchable | 1,098 s | 26–48 s (3 runs) | 26 s (3 runs) |
| Mixed | 1,011 | 90% of code files searchable | 1,081 s | 1,043 s | 176 s |
| Mixed | 1,011 | large JSON, median | 369 s | 424 s | 552 s (last, by design) |
| PDF/Office | 1,205 | total time | not rerun | 72.7 s | 62.7 s |
| Images | 420 | total time | not rerun | 66.5 s | 64.5 s |
| Text/Markdown | 1,263 | total time | not rerun | 238 s | 240 s |
| Text A/B | 500 | total time (2 runs each) | not rerun | 74.6 s | 74.6 s |

Throughput now: PDF/Office 19.2, images 6.5, text 5.3, mixed 0.93 files/s. Peak extra memory (system-wide, so noisy):
documents 1.0, images 1.1, text 0.8, mixed 1.2–1.6 GB; bdbe054 mixed 1.3–2.0 GB. Coverage: the same files completed and
failed (one Word lock file) in every full run. Search: the same top five for all 34 queries against bdbe054, and for
the 8 mixed queries against 595dd6e.

The last change left total time as it was and brought code files forward. The PDF/Office difference is a single run each and
is not claimed as a gain.

**Reading the numbers**
- "Half searchable" means half of all files in the folder have been read and can be found by content. It is **not** the
  time to index the folder: on the mixed folder half takes about 45 s and everything about 18 minutes.
- Compare versions run on the same day only. The same code was about 30% faster on 2026-12-23 than on 2026-12-22.
- Expect spread between sessions. A check of these scripts later the same day, on freshly copied files, took 101 s for the
  500-file text set (74.6 s in all four recorded runs) and 66.5 s for the images (64.5 s recorded). That check is not in the data.
- Memory is the system-wide peak above the start, so other programs add noise.
- PDF/Office, images and text are single runs per version. Mixed has one full run per version; its early phase and the
  500-file text set were repeated.
- Machine: i5-13450HX, 23.7 GB RAM, Windows 11, embedding on the CPU.

To rerun: build the workloads outside the repository, `%TEMP%` and `%LOCALAPPDATA%` (Syami never indexes the last two),
unpack the versions as described in `bench.sh`, close other programs, and run one benchmark at a time.
