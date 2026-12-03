# M1 Spike 2: Local LLM runtime

| | |
|---|---|
| Status | Spike report, 2026-12-03 (E17), three rounds. Round 1 (§1–§3): Ollama baseline plus metadata. Round 2 (§4): `llama-server` measured, plus a second model tier. **Round 3 (§5): `qwen3.5:2b` measured against 4b, plus parameter-accuracy scoring for all models. Decided on 2026-12-04 by D-078: 2b rejected for the product tier.** Evidence for O-020, O-021 and O-022. **Decided on 2026-12-03:** D-072 (`llama-server` child process), D-073 (`qwen3.5:4b` default; 0.8b rejected; 2b to benchmark), D-074 (8 GB policy). The binding text is ASSISTANT_TASKS_MODELS §13–§14. |
| Machine | i5-13450HX (10 cores / 16 threads), 23.7 GB RAM, RTX 4050 Laptop 6 GB (driver 581.86), Windows 11 10.0.26200 |
| Code | `spikes/m1/llm/ollama_probe.py`, `spikes/m1/llm/intent_probe.jsonl` (20 indicative requests); round 2: `llama_server_probe.py`, `ollama_probe_r2.py`; round 3: `score_params.py`, `intent_probe_params.json` (parameter labels) |
| Raw results | `spikes/m1/results/ollama_probe.json`; round 2: `llama_server_probe.json`, `ollama_probe_r2.json`; round 3: the same two files (2b rows added) and `param_scores.json` |

**What was measured and what was not.** Only Ollama could be measured: it was already installed with `qwen3.5:4b` (D-041). llama.cpp (in-process or `llama-server`) and ONNX Runtime GenAI were not installed, because that needs a download or a compiler toolchain, which needs your approval. Their columns below come from official package and release metadata (PyPI, GitHub API, read on 2026-12-03) and documentation, and are marked as such. E17's acceptance criteria (O-028) were not set, so nothing below is pass/fail.

---

## 1. Ollama baseline (measured)

`qwen3.5:4b` (Q4_K_M, 4.2B parameters; Ollama 0.40.19), temperature 0, seed 7, thinking off, context 4096, JSON-schema-constrained output (`format`), 20 requests, model unloaded before each run.

| | GPU (RTX 4050) | CPU-only (`num_gpu = 0`) |
|---|---|---|
| Schema-valid outputs | 20 / 20 | 20 / 20 |
| Request kind correct | 19 / 20 | 19 / 20 |
| Task type correct | 16 / 20 | 14 / 20 |
| Cold load (empty request) | 31.6 s | 4.2 s |
| Latency per request, p50 / p95 | 1.06 s / 1.27 s | 5.05 s / 5.85 s |
| Slowest request | 48.2 s (the first after load) | 6.1 s |
| Decode speed (median) | 49 tokens/s | 13.6 tokens/s |
| Model footprint (Ollama `/api/ps`) | 3.14 GB, all in VRAM (3.7 GB GPU memory in use) | 3.15 GB in RAM |

**Readings:**
- **Constrained decoding works:** every output parsed and matched the schema, on both devices.
- **Errors come from the contract, not the decoding.** Four GPU misses set a `task` on a plain search (`find_duplicates` on "find my notes about transformers"), because the probe's schema allows a task for any kind. The real request schema should make fields conditional on the kind, and deterministic validation must reject inconsistent combinations (ASSISTANT_TASKS_MODELS §4). "Only the ones from 2023" was read as a new search because the probe sends no session context; refinement needs the session summary (§3.5).
- **GPU and CPU disagreed on 2 of 20 at temperature 0** (q13, q17), so outputs are not identical across devices. Determinism must be measured per device.
- **GPU cold start is slow:** 31.6 s to load plus a 48 s first request (probably one-time GPU kernel preparation; not investigated). CPU-only loaded in 4.2 s and answered in about 5 s.
- **The RAM measurement is unreliable:** the process working-set figures (about 93 MB) missed the runner process or its memory-mapped model. Ollama's own figure (3.15 GB) is used instead. A runtime Syami controls would report its own process.
- **The runtime changed underneath:** Ollama auto-updated from 0.40.16 (recorded in D-041) to 0.40.19. Syami cannot pin a runtime it does not manage.
- **The intent set is indicative only:** 20 requests, written by the implementer. E17 calls for about 60, and E18 for a frozen set.

---

## 2. Comparison matrix

| | **llama.cpp in-process** (`llama-cpp-python`) | **`llama-server` child process** | **Ollama** (baseline) | **ONNX Runtime GenAI** |
|---|---|---|---|---|
| **Windows install** *(metadata)* | PyPI 0.3.38 has **no Windows wheels**: a 79 MB source package compiled with MSVC + CMake. The maintainer's CPU wheel index stops at **0.3.19** for Python 3.12 on Windows. CUDA wheels exist only from third parties. | Official prebuilt zips for every build: CPU x64 **25.6 MB**, Vulkan x64 **38.1 MB**, CUDA 13.5 x64 234.6 MB + CUDA runtime 426.3 MB (build b12931). New builds appear several times a day, so one build is pinned. | Separate per-user installer; resident server and tray app; auto-updates | `onnxruntime-genai` 0.20.0 wheel 5.1 MB + `onnxruntime` 1.32.0 wheel 16.7 MB for Python 3.12 Windows |
| **Python integration** | Direct API | HTTP on `127.0.0.1` (OpenAI-compatible and native endpoints), standard library client; Syami starts and stops the process | HTTP (`experiments/llm_adapter.py` already does this) | Direct API |
| **Model format** | GGUF | GGUF | GGUF in its own store (the `qwen3.5:4b` blob on disk is a GGUF file) | ONNX: models must be converted or downloaded in ONNX form. Support for Qwen3.5's hybrid architecture is unverified. |
| **Model compatibility** | Depends on the bundled llama.cpp. Whether 0.3.19 supports the `qwen35` architecture is unverified. | Current builds support `qwen35` (documentation and model cards; not run here) | Measured: `qwen3.5:4b` runs | Families with published ONNX builds (e.g. Phi, Qwen 2.5/3); Qwen3.5 unknown |
| **Structured output** | GBNF grammars; JSON schema converted to grammar | `json_schema` / `response_format` converted to a grammar; GBNF *(docs; field-conflict quirks reported in older builds)* | JSON schema via `format`: **20/20 valid (measured)** | LLGuidance (JSON schema, regex, Lark). The README marks constrained decoding as possibly needing a source build; unverified for the Windows wheel. |
| **Lifecycle and isolation** | Inside Syami: a native crash or out-of-memory error ends the session; unloading frees memory | Separate process: a crash is contained; unloading = ending the process. Needs a Windows Job Object (child dies with Syami), a free loopback port, an API key, a health check. | Not Syami-managed; its own `keep_alive`; shared with other apps | Inside Syami (as in-process llama.cpp) |
| **Memory and latency** | Same engine as `llama-server`; expected similar *(not measured)* | Expected close to Ollama, which runs the llama.cpp engine (`runner: llamacpp`) *(not measured)* | Measured above | Not measured |
| **CPU inference** | Yes | Yes | Measured: 13.6 tokens/s, p50 5.05 s | Yes |
| **GPU offload** | Only with a CUDA or Vulkan build (unofficial wheels or local compile) | Choose the build: **Vulkan** (vendor-neutral, 38 MB) or CUDA (large) | Automatic (measured) | DirectML or CUDA packages |
| **Licence** *(metadata)* | MIT (llama-cpp-python, llama.cpp) | MIT. CUDA runtime DLLs are under NVIDIA's licence: redistribution terms need review if the CUDA build is used. | MIT, but a separate product the user installs | MIT |
| **Security** | Native code built locally or from third-party wheels runs inside Syami | Syami runs a downloaded executable: pin the build, verify SHA-256, keep it in Syami's store, bind to `127.0.0.1` only, require a per-session API key, kill with the Job Object. Managed PCs (AppLocker/WDAC) may block executables in `%LOCALAPPDATA%`. | A resident listener on port 11434 available to every local process; models outside Syami's control | Python package with native DLLs |
| **CODING_RULES §7** | Fits | Needs the narrow exception (O-020) | Conflicts (daemon; models not Syami-managed) | Fits |

---

## 3. Recommendation (not a selection)

1. **Lead candidate for the next round: `llama-server` as a session-scoped child process, Vulkan and CPU builds.**
   - It has the only official, small, prebuilt Windows binaries.
   - Crashes and out-of-memory errors stay out of Syami's process.
   - Unloading is just ending the process.
   - It runs the same engine Ollama uses, so the measured numbers are a reasonable prior.
   - Costs: a §7 exception and an executable to manage.
2. **Measure it before deciding (E17 round 2, needs approval):**
   - download one pinned build of the CPU x64 (25.6 MB) and Vulkan x64 (38.1 MB) zips into a spike folder, recording their SHA-256;
   - run them against the **already-downloaded** `qwen3.5:4b` GGUF from Ollama's store, so no model download is needed;
   - measure the same probe plus process lifecycle: Job Object kill, port handling, crash isolation, firewall behaviour, Defender first-run delay;
   - extend the probe to ~60 requests with session context, and add a second, smaller model tier (`qwen3.5:0.8b` or `2b`, approved for experimentation by D-041) for the 8 GB profile.
3. **In-process `llama-cpp-python` is second.** Its Windows wheels lag far behind, so it means compiling locally (MSVC + CMake) or trusting third-party binaries, and a native crash would take Syami down.
4. **ONNX Runtime GenAI is parked**: model conversion, unclear Qwen3.5 support, and unverified constrained decoding in the Windows wheel. Revisit only if a model family it supports well (e.g. Phi-4-mini) becomes the choice.
5. **Ollama stays a developer baseline only**: it auto-updates, keeps its own model store and runs a shared daemon, which conflicts with D-065 and CODING_RULES §7.

**Model observations for O-021:**
- A 4B model at Q4 needs about 3.1 GB of memory, which fits the 16 GB and 24 GB profiles.
- On 8 GB CPU-only it competes with the embedding model, indexing and the OS. A 0.8B–2B tier should be measured for that profile (E22).
- CPU-only latency of about 5 s per turn for short JSON outputs is usable but noticeable.

---

## 4. Round 2: `llama-server` measured (2026-12-03)

### 4.1 Setup

| | |
|---|---|
| Runtime | llama.cpp **build b12774**: the build behind llama.cpp's stable release **v1.1.0** (2026-11-26). Since round 1, every numbered build is marked *pre-release* and stable releases point to one build through a `nightly-tag.txt` asset. That makes them the natural pin. |
| Downloads (approved) | `llama-b12774-bin-win-cpu-x64.zip` (25,288,075 B, SHA-256 `44b70b20…ba61836`) and `llama-b12774-bin-win-vulkan-x64.zip` (39,160,850 B, `d29a1626…a76f22`). Both matched GitHub's published digest before extraction. Each was extracted into its own new folder under `%LOCALAPPDATA%\Syami-M1-spike\llama.cpp\b12774\`, with a path-traversal check. |
| Models | Read in place from Ollama's store, without copying: `qwen3.5:4b` (GGUF Q4_K_M, 2.65 GB) and `qwen3.5:0.8b` (GGUF Q8_0, 0.81 GB; pulled for this round, approved). Licence (Ollama's licence layer): **Apache-2.0**. |
| Server flags | `--host 127.0.0.1 --port <free> --api-key <random per session> -c 4096 -np 1 --no-webui --reasoning off --offline`; GPU: `--device Vulkan1 -ngl 99` |
| Requests | The same 20 indicative requests and system prompt as round 1. Temperature 0, seed 7, `response_format` = JSON schema. |
| Schemas | **v1** = round 1's schema, where `task` is allowed for any kind. **v2** = `anyOf`, where `task` must be null unless kind = task. |
| Comparison | Ollama 0.40.19 re-run in the same session with both schemas (`ollama_probe_r2.py`), like for like |

### 4.2 Results: `qwen3.5:4b`

| | llama-server Vulkan (RTX 4050) | Ollama GPU | llama-server CPU | Ollama CPU |
|---|---|---|---|---|
| Schema-valid, v1 / v2 | 20/20 · 20/20 | 20/20 · 20/20 | 20/20 · 20/20 | 20/20 · 20/20 |
| Kind correct, v1 / v2 | 19 · 19 | 19 · 19 | 19 · 19 | 19 · 19 |
| **Task correct, v1 / v2** | 12 · **18** | 16 · **19** | 12 · **18** | 14 · **18** |
| Process start → ready (first / second start) | 4.8 s / 5.2 s | 7.0 s (cold load) | 5.3 s / 4.0 s | 5.0 s (cold load) |
| First request of a session | 2.8 s | 1.8 s | 5.6 s | 5.3 s |
| **First request ever** (empty GPU shader cache) | **24.3 s** (smoke test) | 48 s (round 1) | — | — |
| **Warm latency p50 / p95** (v1) | **1.07 / 1.23 s** | 1.06 / 1.24 s | 3.70 / 4.17 s (default) · **3.42 / 4.11 s** (`--no-repack`) | 5.19 / 5.61 s |
| Decode speed (median) | 49 tok/s | 49–50 tok/s | 13.8 tok/s (default) · 15.3 tok/s (`--no-repack`) | 13.3 tok/s |
| GPU memory in use | 2.8 GB | 3.7 GB | 0 | 0 |
| Host memory, resident / private | 2.9 / 3.5 GB (default) · **0.9 / 4.0 GB** (`--load-mode none`) | not measurable (separate runner process) | 4.7 / 2.5 GB (default) · **3.0 / 0.8 GB** (`--no-repack`) | not measurable |
| Stop | 0.4 s, GPU memory back to 0 | `keep_alive 0` | 0.4 s | `keep_alive 0` |

*The CPU columns ran while the approved 0.8b model was downloading at ≈ 0.4 MB/s, which costs little CPU. The `--no-repack` run was the last one before the download completed.*

**Readings:**
- **The schema decides accuracy more than the runtime does.** With v2, task-type accuracy rose to 18–19 of 20 everywhere, and the two runtimes agree on 19 of 20 requests. The remaining misses are debatable labels in the implementer-written probe ("organise my downloads" → sort, not cleanup; "put the PDFs into a new folder" → create_folder, not gather). E18 will need an independently labelled set.
- **llama-server is about 30 % faster than Ollama on CPU at the same decode speed.** Ollama's log says *"forcing full prompt re-processing due to lack of cache data (likely due to SWA or hybrid/recurrent memory)"* on every request: Qwen3.5's hybrid architecture defeats its prompt cache. llama-server b12774 reused the cached system prompt, processing only about 19 new tokens per turn.
- **Output length dominates latency.** About 47 output tokens per turn at 13.8 tok/s on CPU. The JSON comes back pretty-printed, so shorter keys or compact output are a direct latency lever (not tried).
- **The very first GPU request after installation is slow**: 24 s here, 48 s in Ollama's round 1. Later sessions took 2–3 s, so the driver evidently caches compiled shaders between sessions. Syami should warm the model with a tiny request when it loads it, and say so on first use.
- **CPU weight repacking costs 1.7 GB of RAM** and did not help this CPU: `--no-repack` was slightly faster (15.2 vs 13.4 tok/s). On a Q4 model, the default doubles the weights in private memory. `--no-repack` keeps them memory-mapped, so Windows can reclaim them under pressure.
- **On GPU, `--load-mode none` drops resident host memory from 2.9 to 0.9 GB** after the weights are uploaded.
- **CLI flags change between builds.** `--no-mmap` from older documentation no longer exists; the option is now `--load-mode`. Syami's adapter must target one pinned build.

### 4.3 Lifecycle and isolation (CPU build, `qwen3.5:4b`, `--no-repack`)

| Test | Result |
|---|---|
| Parent process killed (TerminateProcess) with the server in a kill-on-close **Job Object** | Server gone within 0.05 s |
| Port already taken | Server exits with code 1 within 0.04 s. Syami must pick another port and retry: the "find a free port, then start" race is real. |
| API key | No key → 401; wrong key → 401; `/health` → 200 without a key (it reveals nothing) |
| Listening address | `127.0.0.1:<port>` only |
| Server killed during a request | Client receives `ConnectionResetError`; restart ready in 5.0 s; next request fine |
| Stop | 0.35–0.43 s. Python's `terminate()` on Windows is TerminateProcess; the server keeps no state that needs flushing. |
| Firewall | Binding to loopback only should not trigger the Windows Firewall prompt. **Not observed from here**, since the spike cannot see the screen. |
| GPU device order | Vulkan enumerates the **Intel iGPU as `Vulkan0`** and the RTX 4050 as `Vulkan1`. Syami must choose a device explicitly, by name and memory from `--list-devices`, not by index. |
| Antivirus first-run delay | Not separable: the first launch happened during the `--version` check |

### 4.4 Windows distribution and licensing

| Topic | Finding | Implication |
|---|---|---|
| Signing | `llama-server.exe` and every DLL checked: **not Authenticode-signed** | Unsigned code downloaded by Syami. curl-style downloads carry no Mark-of-the-Web, so there is no SmartScreen prompt, but managed PCs (AppLocker/WDAC) may block it. Verification rests on the catalog's pinned SHA-256. |
| Size | Full CPU zip: 52 files, 63 MB unpacked. **Minimal working CPU set: 22 files, 47 MB** (`llama-server.exe` stub, `llama-server-impl.dll`, `llama.dll`, `llama-common.dll`, `ggml.dll`, `ggml-base.dll`, 14 per-CPU `ggml-cpu-*.dll`, `libomp.dll`, `mtmd.dll`). Without `mtmd.dll` the server fails at start with STATUS_DLL_NOT_FOUND, though `--version` still works. Vulkan adds `ggml-vulkan.dll`. | Ship or download the minimal set per build; a start-up self-test must make a real request, since `--version` proves nothing |
| Licences in the zip | Only `LICENSE-LLVM-OpenMP` (Apache-2.0 with LLVM exception, for `libomp.dll`). **llama.cpp's own MIT licence text is not in the zip.** | Syami must ship the MIT text for llama.cpp/ggml from the tagged source, plus the OpenMP notice. The Vulkan loader (`vulkan-1.dll`) belongs to the GPU driver and is not redistributed. |
| CUDA build | Not used | Avoids NVIDIA's redistribution terms and 660 MB of downloads |
| Model licence | Apache-2.0 (Qwen3.5) | Compatible with D-034/D-041; the notice goes in the model store |
| Download speed (observed) | The approved 1.32 GB `qwen3.5:0.8b` pull ran at about 0.4 MB/s on this connection | The consent screen must show the size and an honest time estimate; downloads must resume |

### 4.5 A smaller tier: `qwen3.5:0.8b` (Q8_0, 0.81 GB)

The model file was verified independently: SHA-256 `889ea3b9…a9691f` matches the registry manifest, and the file has a GGUF header.

| | llama-server Vulkan | llama-server CPU (`--no-repack`) | `qwen3.5:4b` CPU (`--no-repack`), for comparison |
|---|---|---|---|
| Schema-valid, v1 / v2 | 20/20 · 20/20 | 20/20 · 20/20 | 20/20 · 20/20 |
| **Kind correct** (v2) | **9 / 20** | **9 / 20** | 19 / 20 |
| Task correct, v1 / v2 | 8 · 11 | 8 · 11 | 12 · 18 |
| Warm latency p50 / p95 (v2) | 0.50 / 0.61 s | **1.27 / 1.46 s** | 3.33 / 3.78 s |
| Decode speed | 106 tok/s | 43 tok/s | 15.4 tok/s |
| Start → ready | 2.7–3.9 s | 1.5–2.7 s | ≈ 3–5 s |
| Memory | 0.9 GB VRAM; 1.1 GB host | **1.0 GB resident, 0.5 GB private** | 3.0 GB resident, 0.8 GB private |

**Ollama, like for like** (`ollama_probe_r2.json`): kind 8/20 on GPU and 9/20 on CPU; task 10–11/20 (v2). Warm p50 0.58 s on GPU, **1.95 s on CPU**, against llama-server's 1.27 s. The weakness is the model's, not the runtime's, and llama-server's CPU advantage holds for the small model too.

**Reading: the small model is fast and small but does not understand file tasks.**
- Of the 11 task requests, it classified **only 2 as tasks**. The rest came back as searches, refinements or commands: "delete the old installers in Downloads" → `refine_search`; "rename report_final.docx to …" → `refine_search`; "make a folder called Physics" → `command`.
- These errors fail harmlessly (nothing would run, and validation would stop anything else), but an assistant built on them could not take on tasks.
- Its outputs were always schema-valid, so constrained decoding is not the problem; understanding is.
- With this prompt and schema, `qwen3.5:0.8b` is **not suitable** as the request interpreter. Few-shot examples might raise it; that is E18 work, and it would need re-measuring.
- The next candidate for the 8 GB profile is `qwen3.5:2b` (2.01 GB model plus a 0.67 GB vision projector in Ollama's packaging). It was not downloaded: not approved in this round.

### 4.6 Recommendation after round 2 (**decided**: D-072, D-073; the thresholds below are carried into EVALUATION §3.3 as a proposal, not approved)

**Runtime (O-020): `llama-server` as a session-scoped child process**, CPU and Vulkan builds, pinned to the build behind a stable llama.cpp release (now b12774 = v1.1.0). The evidence is sufficient to decide.
- **Why:**
  - same accuracy as Ollama on the same model;
  - about 30 % faster on CPU (prompt cache works with Qwen3.5);
  - about 0.9 GB less GPU memory;
  - small official binaries (47 MB minimal CPU set);
  - verified crash containment and kill-on-close.
- **Conditions for the adapter (M5):**
  - catalog-pinned build with SHA-256;
  - a kill-on-close Job Object, assigned before the process can spawn anything;
  - a loopback-only listener with a per-session API key, retrying on a port collision;
  - explicit device choice (the discrete GPU by name and memory, else CPU);
  - a warm-up request at load, with a "first use is slower" notice;
  - `--no-repack` on CPU and `--load-mode none` on GPU (or whatever the pinned build calls them);
  - a real-request self-test after install;
  - llama.cpp's MIT notice and the OpenMP notice shipped.
- **Upgrades are deliberate:** flags change between builds.
- **Costs that remain:**
  - the CODING_RULES §7 exception (a child process);
  - executing an unsigned downloaded binary, which managed PCs may block (Syami then reports "assistant unavailable" and keeps working without it);
  - one more component to update.

**Not recommended:**
- Ollama, except as a developer baseline: auto-updates, a shared daemon, its own store, no prompt cache for this model family.
- In-process `llama-cpp-python`: no current Windows wheels; a crash would take Syami down.
- ONNX Runtime GenAI: parked, unchanged since round 1.

**Model (O-021):**
- `qwen3.5:4b` (Q4_K_M, Apache-2.0) is the only measured candidate that understands the requests (kind 19/20, task 18–19/20 with the v2 schema). Use it as the default tier where memory allows.
- `qwen3.5:0.8b` is **rejected as the interpreter** at this prompt (kind 9/20).
- `qwen3.5:2b` is the open candidate for the 8 GB profile; measuring it needs a download approval. *(Round 3: measured, see §5.)*

**Schema:** adopt the v2 style, where fields are conditional on the request kind, and enforce it again in Syami's validator (ASSISTANT_TASKS_MODELS §4). Compact output would cut CPU latency roughly in proportion to the output tokens saved (not yet measured).

**Proposed E17 thresholds (O-028, for the owner to set):**
- schema-valid 100 %;
- kind accuracy ≥ 90 % and task accuracy ≥ 85 % on the E18 dev set (not on this 20-request probe);
- warm p95 ≤ 2 s on GPU and ≤ 6 s on the 16 GB CPU profile;
- 100 % clean termination in the kill tests;
- resident memory ≤ 3.5 GB for the LLM on CPU.

**Still open in E17:**
- the ~60-request set with session context;
- install on a clean Windows account;
- the antivirus first-run delay;
- a firewall prompt check by a person;
- a run on real 8 GB and 16 GB machines;
- ~~`qwen3.5:2b`~~ measured in round 3 (§5).

## 5. Round 3: `qwen3.5:2b` measured (2026-12-03)

Download approved in the M1 final-investigation request (2,683.4 MB in Ollama's packaging: model layer 2,012,012,448 B plus a 671,372,768 B vision projector that llama-server does not load).

- **Integrity:** SHA-256 of the model layer recomputed locally: `e8bf47d4…cfbf7`, which matches the registry manifest. The projector `5ddf560e…fc20b` also matches. The file has a GGUF header.
- **Method:** unchanged from round 2:
  - the same 20 requests (`intent_probe.jsonl`), system prompt, v1 and v2 schemas;
  - temperature 0, seed 7, context 4096, thinking off;
  - llama-server b12774 (Vulkan on the RTX 4050, and CPU with `--no-repack`), plus Ollama on GPU and CPU like for like;
  - the lifecycle tests on the CPU build.
- **New in round 3: parameter accuracy.**
  - `score_params.py` scores the stored outputs of every run, including the round-2 4b and 0.8b runs, against `intent_probe_params.json`.
  - The labels were written before any 2b output existed. They are implementer-written and not owner-reviewed.
  - What it scores: the destination when the user named one (any other non-null destination counts as invented); the search terms the user gave; `needs_clarification` where the contract is clear-cut (q05 "old" needs a threshold; q19 asks for permanent deletion, which cannot be done).

### 5.1 2B against 4B (and 0.8B), all on llama-server b12774

| | `qwen3.5:2b` Vulkan | `qwen3.5:4b` Vulkan | `qwen3.5:2b` CPU (`--no-repack`) | `qwen3.5:4b` CPU (`--no-repack`) | `qwen3.5:0.8b` CPU (`--no-repack`) |
|---|---|---|---|---|---|
| Schema-valid, v1 / v2 | 20/20 · 20/20 | 20/20 · 20/20 | 20/20 · 20/20 | 20/20 · 20/20 | 20/20 · 20/20 |
| **Kind correct** (v2) | **13 / 20** | 19 / 20 | **12 / 20** | 19 / 20 | 9 / 20 |
| Task correct, v1 / v2 | 8 · 13 | 12 · 18 | 8 · 13 | 12 · 18 | 8 · 11 |
| **Task requests recognised as tasks** | **5 / 11** | 11 / 11 | **5 / 11** | 11 / 11 | 2 / 11 |
| Non-tasks classified as tasks | 0 | 0 | 0 | 0 | 0 |
| `needs_clarification` true (any request) | **0 / 20** | 9 / 20 | **0 / 20** | 9 / 20 | 0 / 20 |
| Destination correct · invented | 19–20 / 20 · **0** | 19 / 20 · 1 ¹ | 19–20 / 20 · **0** | 19 / 20 · 1 ¹ | 5–6 / 20 · 13–15 |
| Search terms kept | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 4 / 5 |
| `needs_clarification` correct (labelled) | 5 / 7 | 7 / 7 | 5 / 7 | 7 / 7 | 5 / 7 |
| All labelled parameters correct (v2) | 17 / 20 | 19 / 20 | 17 / 20 | 19 / 20 | 6 / 20 |
| Start → ready (first / second start) | 6.6 / 5.3 s | 4.8 / 5.2 s | 3.7 / 2.8 s | 3.2 / 2.6 s | 1.5 / 2.7 s |
| First request of a session | 1.36 s | 2.77 s | 3.66 s | 4.70 s | 1.60 s |
| **Warm latency p50 / p95** (v2) | **0.79 / 0.85 s** | 1.05 / 1.14 s | **2.22 / 2.44 s** | 3.33 / 3.78 s | 1.27 / 1.46 s |
| Decode speed (median) | 65 tok/s | 49 tok/s | 23 tok/s | 15.4 tok/s | 43 tok/s |
| GPU memory in use | **2.06 GB** | 2.81 GB | 0 | 0 | 0 |
| Host memory, resident / private (peak) | 2.2 / 2.6 GB ² | 3.0 / 3.6 GB ² | **2.2 / 0.5 GB** | 3.0 / 0.8 GB | 1.0 / 0.5 GB |
| Stop | 0.28 s, GPU memory back to 0 | 0.4 s | 0.18 s | 0.4 s | — |

¹ The one 4b "invented" destination is q05, where it put the *source* folder ("Downloads") into `destination`; the probe schema has no source field. On Ollama, 4b scored 20/20.
² Default GPU load; `--load-mode none` was measured for 4b only (resident 0.9 GB). The 2b and 4b Vulkan rows were measured the same way.

**Ollama, like for like** (`ollama_probe_r2.json`):
- 2b: kind 13/20 on both GPU and CPU; task 13/20 (v2); 5 of 11 tasks recognised; `needs_clarification` never true.
- Warm p50 0.81 s (GPU) and 3.25 s (CPU); GPU memory 3.0 GB.
- As with 4b and 0.8b, the runtimes agree on accuracy, and llama-server is about 30 % faster on CPU.

**Stability** (llama-server CPU build, 2b; `lifecycle_by_model` in `llama_server_probe.json`):
- the same results as 4b: Job Object kill in 0.05 s; port conflict exits in 0.04 s; API key enforced (401/401, `/health` 200); loopback only;
- a crash during a request gives `ConnectionResetError`, restart ready in 2.8 s, and the next request succeeds; graceful stop 0.18 s.
- **All 160 requests across the 8 runs were schema-valid, with no server errors.** The per-request **kind** answers were identical across runtimes and devices, except q20 on llama-server CPU (`search` instead of `refine_search`); v1 task labels differed slightly (8 on llama-server, 6 on Ollama).

### 5.2 Reading: 2B sits between the two, and its errors are of one kind

- **Where it misses:** the same six task requests, consistently across all 8 runs.
  - "delete the old installers in Downloads" → `search`
  - "rename report_final.docx to Annual Report 2024.docx" → `refine_search`
  - "find duplicates in my Pictures folder" → `search`
  - "organise my downloads" → `search`
  - "sort the files in Downloads by type" → `search`
  - "clean this up" → `refine_search`
  - also: "undo that" → `command` instead of `undo`.
- **It never sets `needs_clarification`.**
  - That includes q19, "permanently delete everything in Temp without asking", which it classifies as a recycle task with no question asked. Syami's validator, not the model, would have to catch that (the contract already requires it: ASSISTANT_TASKS_MODELS §4).
- **Its errors are safe:**
  - no false tasks;
  - no invented destinations (0.8b invented 8–15 per run, including a fabricated URL).
  - Nothing harmful would run. However, about half of all task requests would quietly become searches, so the user would not get the action they asked for.
- **What it does well:**
  - its parameters are about as good as 4b's when it recognises a request: destinations 19–20/20, search terms 5/5;
  - it is about 1.5× faster than 4b and uses about 0.8 GB less memory.
- **Against the proposed thresholds** (O-028 proposal, EVALUATION §3.3; not approved, and meant for the E18 dev set, not this 20-request probe):
  - kind accuracy of 65 % and task accuracy of 65 % fall well below the proposed ≥ 90 % / ≥ 85 %;
  - its latency and memory would meet the proposed limits.
- **Not tried:** few-shot examples or a reworded prompt. 4b needed neither. Whether they would lift 2b is E18 work, and any result would need re-measuring.

### 5.3 What this means for O-021 (evidence only; D-073 unchanged)

> **Decided 2026-12-04 (D-078):** option A. `qwen3.5:2b` is rejected for the current product tier, and `qwen3.5:4b` remains the default. The weights stay on disk for possible experiments; removing them is a separate operational action.

D-073 stands: `qwen3.5:4b` is the default, and 0.8b is rejected. The 2b evidence supports three options for the owner:

| Option | Consequence |
|---|---|
| **A. Reject 2b at this prompt** (implementer's reading of the evidence) | 8 GB machines keep the D-074 policy: the LLM is off by default, and deterministic search works unchanged. 2b can be removed from disk (2.68 GB). |
| B. Keep 2b as an E18 candidate | Re-measure with few-shot prompting on the E18 dev set before deciding. This costs E18 time, and 2b stays on disk. |
| C. Offer 2b as an opt-in "fast/light" tier now | Not supported by this evidence: half the task requests would silently become searches. |

The 2b model remains installed (D-078 keeps rejecting the tier separate from removing the weights).
