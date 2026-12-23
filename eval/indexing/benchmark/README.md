# Indexing benchmark

How the figures in `docs/results.md` D-138 were measured, and the data behind them (2026-12-23).

| File | What it is |
|---|---|
| `raw_2026-12-23.json` | Every run: per file its type, size, status and the second it became searchable. File names, paths and content hashes were removed |
| `results_2026-12-23.json` | The summary computed that day, with the search comparison (query, same first result, shared top five) |
| `summarise.py` | Recomputes the timings and memory from the raw data: `python summarise.py raw_2026-12-23.json` |
| `make_workloads.py` | Copies the test files. Sources are arguments; the 2026-12 runs used the owner's own folders, which are not included. Nine Syami documents in `text` have changed since |
| `run.py`, `bench.sh`, `queries/` | The driver, the sequence, and the search queries |

**Versions:** `base` = 595dd6e (before the indexing work), `d137` = bdbe054, `now` = 95f94fd (the same `src` as v1.0.0).
Runs named `s1` and `s2` were stopped after 3 minutes on purpose, to repeat the early phase.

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
