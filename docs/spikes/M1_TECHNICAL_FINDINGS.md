# M1 Technical Findings

| | |
|---|---|
| Status | M1 spike results, 2026-12-03, **three rounds** (round 3: §16 Unicode; the 2B benchmark in M1_LLM_RUNTIME.md §5; O-031/O-033 in M1_FILESYSTEM_SAFETY.md §12–§13). Round 1: §1–§7. **Round 2: §8–§14**; its decision table (§12) and approval list (§13) supersede §5–§6. **The owner's CLI check and the decisions taken (D-071–D-077) are in §15; the decisions after the owner's review of all three rounds (D-078–D-088, 2026-12-04) are listed in §15.5.** **Nothing here is a decision.** Recommendations need the owner's approval; open questions stay open until decided (CODING_RULES §2–§3). |
| Detailed reports | [M1_FILESYSTEM_SAFETY.md](M1_FILESYSTEM_SAFETY.md) (spikes 1 and 3), [M1_LLM_RUNTIME.md](M1_LLM_RUNTIME.md) (spike 2) |
| Code and raw results | `spikes/m1/` (see `spikes/README.md`); raw JSON in `spikes/m1/results/` |
| Machine | Windows 11 Home 10.0.26200; i5-13450HX, 23.7 GB RAM, RTX 4050 Laptop 6 GB; NTFS, one volume (C:); `LongPathsEnabled = 0`; Python 3.12.10 (python.org) |

---

## 1. What was performed (round 1)

| Spike | Performed | Not performed (needs approval or hardware) |
|---|---|---|
| 1 Windows filesystem safety | 11 Recycle Bin scenarios and a 6-run long-path probe through a ctypes `IFileOperation` binding; 16 rename/copy/name scenarios; all on disposable files | Second volume, removable and network drives, OneDrive placeholders, a disabled or full Recycle Bin (test plans in the filesystem report §8) |
| 2 LLM runtime | Ollama baseline with the installed `qwen3.5:4b`: 20 indicative requests, GPU and CPU-only; release and package metadata for llama.cpp, llama-cpp-python, ONNX Runtime GenAI | Running llama.cpp or ONNX Runtime GenAI (needs a download or a compiler); a second model tier; 8 GB / 16 GB profiles |
| 3 Operation consistency | Journal + executor + recovery prototype; crash injected at 14 step boundaries across rename, copy and cross-volume move; a batch with skips; undo; journaling cost | Real cross-volume copy (one volume only); folder copy under crash injection |
| 4 CLI | Disposable Rich-only REPL mock-up, recorded in scripted mode; console configuration checked | prompt_toolkit (not installed); interactive runs in Windows Terminal and the legacy console (need a person at the keyboard) |
| 5 Model management | MiniLM cache facts; SHA-256 throughput on a 2.65 GB model file; memory-mapped file locking; path budget; TLS trust behaviour; release digests | Downloading any model or runtime |

**Side effects on this machine:**
- Disposable files briefly entered the Recycle Bin and were restored or removed; 0 remain.
- Two disposable 1 KB files were permanently deleted on purpose (R5, R6) to demonstrate the hazard.
- Ollama loaded and unloaded `qwen3.5:4b`; no model is left loaded.
- Read-only metadata requests went to PyPI and GitHub, containing package names only.
- No package, model or runtime was installed or downloaded, and no settings were changed.

---

## 2. Key findings (round 1)

*Round 2 qualifies item 1: the refusing sink does not stop the permanent deletion of an item larger than the Recycle Bin (filesystem report §11.4). Item 8's TLS failure is explained in §10.*

1. **The usual "send to Recycle Bin" call can silently delete permanently.** On a path the bin cannot serve, `SHFileOperationW(FOF_ALLOWUNDO | FOF_NOCONFIRMATION)` and `IFileOperation` both deleted a file permanently and reported success. A progress sink that refuses any item the shell will not recycle prevented it every time. This is the mechanism Syami needs (filesystem report §1–§2).
2. **Undo of a recycle is feasible but rests on an undocumented layout.** Moving the item back from `$Recycle.Bin` with a no-replace move restored files and folders exactly and refused to overwrite. The shell's `undelete` verb also worked but left an orphaned record.
3. **Three standard-library calls are unsafe for user files:** `os.replace`, `shutil.move` (it silently overwrote an existing file) and copies onto an existing path. Windows also silently turns `name.` and `name ` into `name`.
4. **The proposed journal state machine held at every crash point (14 of 14).** No data loss, no partial file under a final name, a consistent report. One gap: a crash between recycling and journaling loses the bin path, so the journal must record `recycle_started` first.
5. **Constrained JSON output from a 4B local model was 20/20 valid** on GPU and CPU. Accuracy problems came from the request schema, not the decoding. CPU-only latency was about 5 s per request; GPU about 1 s after a slow first load (31.6 s plus a 48 s first request).
6. **llama.cpp's official Windows binaries are small and pinnable.** CPU 25.6 MB, Vulkan 38.1 MB, with SHA-256 digests in the release metadata. `llama-cpp-python` has no Windows wheels on PyPI, and its CPU wheel index lags 19 releases behind.
7. **Rich alone can render the conversation, results, previews and progress**, but previews must fold long paths (Rich truncates by default) and filenames must be escaped (they would be parsed as markup).
8. **A loaded model file cannot be deleted, renamed or replaced on Windows**, so updates and removal must unload first. Python's default TLS failed to verify GitHub on this machine, so the downloader needs an explicit trust store.

---

## 3. Spike 4: CLI interaction (Rich, prompt_toolkit)

**Evidence.** `spikes/m1/cli/rich_repl_demo.py` (scripted recording in `spikes/m1/results/cli_demo.txt` / `.html`):
- a conversational turn;
- a numbered clarification;
- a result table with handle `R1` that says it is ranked and not complete;
- a reference follow-up ("move the first two");
- an operation preview stating nothing has changed yet;
- a typed `yes` confirmation, a progress bar and a report.

| Finding | Consequence |
|---|---|
| Rich (MIT, 15.0.0) is already installed, but only as a dependency of `typer` (via `huggingface-hub`/`transformers`), not declared by Syami | Using it means declaring it (D-038 pins); approval needed (O-023) |
| Tables truncate cells with `…` by default | Previews must use folding (`overflow="fold"`); a preview that hides part of a path is not an exact preview |
| Text from files is parsed as markup unless escaped | Every filename, path and file-derived string goes through `rich.markup.escape`; tested with the name `[red]not markup[/] notes.txt` |
| Console here: modern host (`ForceV2 = 1`), Windows Terminal installed and the default (delegation "let Windows decide"), code page 65001 | Unicode and colour expected to work; the legacy console must still degrade cleanly (Rich detects it) |
| Rich's `Console.input` is a plain line reader: no history, no editing, no completion, no multi-line input | That gap is what prompt_toolkit (BSD-3-Clause, 3.0.53, pure Python, ~0.4 MB, one dependency `wcwidth` MIT) adds. It supports the Windows console API and VT mode *(documentation; not run)*. |
| Progress bars and prompts must not interleave | Use Rich's `Progress` for execution only; keep confirmation and input outside live displays (as in the mock-up) |

**Recommendation (O-023).**
- Declare **Rich** now; it is already in the environment and covers output.
- Add **prompt_toolkit** for the input line (history, editing, Ctrl+C handling, slash-command completion) after a short interactive check in Windows Terminal and the legacy console. It is small and permissive, but it is a new package and needs approval.
- Without it, the REPL works with plain `input()` and has no history.

**Not verified:** behaviour in the legacy console and Ctrl+C during a model load. Both need a person at the keyboard: run `.venv\Scripts\python spikes\m1\cli\rich_repl_demo.py` in each host.

---

## 4. Spike 5: model management and packaging

| Topic | Evidence | Implication |
|---|---|---|
| **Catalog pinning** | The cached MiniLM is revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`: 11 files, 91.6 MB, weights `model.safetensors` (no pickle files in the cache) | A catalog entry pins repository + revision + each file's SHA-256 and size. sentence-transformers can load from a plain local folder, so the Hugging Face cache is not needed after migration. |
| **Integrity cost** | SHA-256 of a 2.65 GB GGUF took 3.1 s (857 MB/s; file possibly in the OS cache); the digest matched the blob's name | Verifying at install is cheap. Re-verifying at every load is optional; a manifest with size and mtime plus on-demand re-verification is enough. |
| **Runtime binaries** | GitHub release metadata publishes `sha256:` digests per asset (e.g. `llama-b12931-bin-win-cpu-x64.zip`) | Pin build + digest in the catalog; verify before extracting |
| **TLS trust** | Python's default trust failed for `api.github.com` ("unable to get issuer certificate") while `huggingface.co` worked; `certifi` (installed transitively, 2026.07.22) verified GitHub | The downloader must use an explicit trust store. Options: the `certifi` bundle (already present, not declared), or the Windows store via `truststore` (a new package). An owner decision. |
| **Loaded files are locked** | Deleting or renaming a memory-mapped file: WinError 32; replacing it: WinError 5; fine after unmapping | Update = install the new revision beside the old, switch the manifest, unload, then remove the old (write new before retiring old, as D-050). Removal requires unloading first. |
| **Location** | `%LOCALAPPDATA%\Syami\models` is 42 characters here; a plausible file path is 146 of 260. `%LOCALAPPDATA%` is not under OneDrive on this machine and does not roam. Python is the python.org build, so no Store-app virtualisation. 84.8 GB free. | Location is suitable. Keep folder names short (model id + short revision), and use `\\?\` paths since long paths are disabled by default. A future MSIX-packaged build would virtualise `AppData` writes: re-check then. |
| **Executables in user folders** | Not testable here | Managed PCs (AppLocker/WDAC) can block executables under `%LOCALAPPDATA%`. Files downloaded by Syami get no Mark-of-the-Web, so no SmartScreen prompt, but Defender scans them on first run. Degrade to "assistant unavailable" with a clear reason if the runtime cannot start. |
| **Consent data** | The catalog fields above give every value the consent screen needs: download size, disk size, RAM/VRAM estimate (from E17/E22 measurements), licence, source | No extra service needed |
| **Future standalone executable** | — | The catalog ships inside the executable. Models and runtimes stay downloads into `%LOCALAPPDATA%\Syami\models`, never bundled. Whether the small CPU `llama-server` build (25.6 MB) is bundled or downloaded is a later packaging decision. |

**Recommended lifecycle** (for M2, subject to review):
1. Download into `<store>\.incoming\<file>.partial`, resuming with HTTP Range.
2. Verify SHA-256 against the catalog, then publish by a no-replace rename into `<store>\<model>\<revision>\`.
3. Write a manifest of verified files and sizes.
4. Load only from the manifest.
5. Unload before an update or removal.
6. Remove by recycling or deleting the revision folder. Syami's own model files are not user files; **working default:** delete them directly after the user confirms removal.

---

## 5. Decision table (O-020 to O-032), round 1 (superseded by §12)

| ID | Question | M1 evidence | Recommendation (not a decision) | Ready to decide? |
|---|---|---|---|---|
| O-020 | LLM runtime; §7 exception; downloaded executable | Ollama measured; llama.cpp binaries small, pinnable, digests published; llama-cpp-python wheels lag; ONNX Runtime GenAI needs conversion | Approve E17 round 2: download one pinned `llama-server` build (CPU + Vulkan, ~64 MB) and measure it against the GGUF already on disk. Decide after that. | **No**: needs round 2 |
| O-021 | Model and tiers | 4B Q4 = 3.1 GB, ~1 s GPU / ~5 s CPU per request, 20/20 schema-valid | Measure a 0.8B or 2B tier for 8 GB machines in round 2 (download approved for experimentation by D-041) | No |
| O-022 | Minimum hardware; default tier | Only the 24 GB profile measured | Proposed: 8 GB CPU-only as the minimum, with a small tier as its default; a constrained-memory measurement method is still needed (EVALUATION §3.2) | No |
| O-023 | Rich and prompt_toolkit | Rich works for all output; filename escaping and path folding needed; prompt_toolkit not run | Declare Rich; approve prompt_toolkit after an interactive check | Rich: **yes**; prompt_toolkit: after the check |
| O-024 | File-operation and Recycle Bin mechanism; restore for undo | Refusing sink works (R1–R10); restore by validated `$R` move works and never overwrites; shell verb leaves orphans | Standard library + ctypes `IFileOperation` with the refusing sink; restore by validated `$R` move with "restore it yourself" fallback; never `SHFileOperationW`, `shutil.move`, `os.replace` | **Yes** for same-volume and recycle; cross-volume after the second-volume test |
| O-025 | Tasks outside selected folders; existing destination folders; rename patterns | Folder moves are all-or-nothing on one volume; no-replace primitives behave as needed | Not settled by evidence. Proposed: an existing destination folder may be used (never replaced or merged), and explicitly named outside folders are listed read-only for the preview | Owner choice |
| O-026 | Visual model | Not in M1 scope | — | M7 |
| O-027 | OCR engine, PDF rendering | Not in M1 scope | — | M8 |
| O-028 | Acceptance thresholds | Measurements now exist for proposing E17 and E22 budgets | Proposed E17 round-2 criteria: schema validity 100 % on the probe set; CPU-only p95 ≤ 8 s on the 16 GB profile; clean child shutdown in 100 % of kill tests; values for the owner to set | Owner |
| O-029 | Opening files from results | Not tested | Keep the working proposal: non-executable types via the default application; executables and scripts never launched | Owner |
| O-030 | Background work in-session only | Not tested | No new evidence | M2 |
| O-031 | Undo retention | Recycle undo depends on the bin, which Windows or Storage Sense can empty | Keep journal rows for N days (owner choice); undo always rechecks the bin | Owner |
| O-032 | VERITAS copy location | — | — | Owner |

---

## 6. Recommendations requiring your approval, round 1 (superseded by §13)

1. **Adopt the filesystem strategy** in the filesystem report §9 for M4: no-replace primitives, publish-after-verify copies, the refusing-sink Recycle Bin call, validated `$R` restore with a manual fallback, and the never-use list. (O-024)
2. **Accept the journal state machine and its requirements** (filesystem report §6–§7), including `recycle_started` before every recycle and recovery that never continues a destructive step. (ASSISTANT_TASKS_MODELS §11)
3. **Approve E17 round 2:**
   - download one pinned `llama.cpp` release (CPU x64 and Vulkan x64 zips, about 64 MB) into a spike folder, verified against GitHub's SHA-256;
   - run `llama-server` with the existing `qwen3.5:4b` GGUF;
   - optionally download `qwen3.5:0.8b` (1.32 GB, already approved for experimentation by D-041) for the small tier. (O-020, O-021)
4. **Declare Rich** as a runtime dependency (MIT, 15.0.0, already installed). Approve a short interactive check of **prompt_toolkit** (BSD-3-Clause, about 0.4 MB plus `wcwidth`) in an isolated environment before deciding on it. (O-023)
5. **Choose the downloader's TLS trust:** the `certifi` bundle (already installed, would be declared), or the Windows store via `truststore` (a new package).
6. **Provide a test volume** (a USB drive or permission to create a VHD as administrator) so cross-volume moves, removable-drive refusal and disk-full behaviour can be tested before M4 relies on them.
7. **Set E17/E22 acceptance thresholds** (O-028) before round 2 runs.

---

## 7. Reproducing

From the repository root, with the project environment:

```text
.venv\Scripts\python spikes\m1\fsops\run_recycle_spike.py     # Recycle Bin scenarios (uses the real Recycle Bin briefly)
.venv\Scripts\python spikes\m1\fsops\probe_long_path.py 6     # long-path recycling, repeated
.venv\Scripts\python spikes\m1\fsops\run_fsops_spike.py       # rename, copy, names, fingerprints
.venv\Scripts\python spikes\m1\journal\run_crash_spike.py     # crash matrix, batch, undo, journal cost
.venv\Scripts\python spikes\m1\llm\ollama_probe.py both       # needs Ollama with qwen3.5:4b; ~10 minutes
.venv\Scripts\python spikes\m1\models\model_store_probe.py    # model-store facts (read-only)
.venv\Scripts\python spikes\m1\cli\rich_repl_demo.py [--script]
```

Each writes JSON to `spikes/m1/results/` with private paths redacted. The Recycle Bin scripts clean up their own entries (`spikes/m1/fsops/cleanup_bin.py` removes only entries whose original path contains `syami_m1_`).

---

## 8. Round 2 (2026-12-03): what was performed

The owner authorised a temporary VHDX for cross-volume tests and approved these downloads:
- llama.cpp b12774, CPU and Vulkan builds;
- `qwen3.5:0.8b` through Ollama;
- prompt_toolkit with wcwidth.

`truststore` was **not** approved; its column below is desk research. Sections 9–13 hold the results; the detailed reports have new sections: [M1_FILESYSTEM_SAFETY.md](M1_FILESYSTEM_SAFETY.md) §11 and [M1_LLM_RUNTIME.md](M1_LLM_RUNTIME.md) §4.

| Area | Performed | Not performed |
|---|---|---|
| Cross-volume file operations | VHDX with 4 volumes (NTFS ×3, exFAT). 14 scenarios plus a 12-point crash matrix with the real Recycle Bin; bin-capacity probe; full cleanup verification | Removable, network and OneDrive paths; a disabled bin; power loss |
| LLM runtime | `llama-server` b12774 CPU and Vulkan with `qwen3.5:4b` and `qwen3.5:0.8b`; Ollama re-run like for like. Two schemas, memory options, lifecycle (Job Object, port, key, crash, restart), minimal file set, signing, licences | ONNX Runtime GenAI (parked in round 1); in-process `llama-cpp-python` (needs a compiler); the ~60-request set; a clean Windows account |
| CLI | prompt_toolkit input-line prototype and a 12-item self-test; redirected-output encoding | Interactive checks in Windows Terminal and the legacy console (need a person) |
| TLS | Root cause of round 1's failure, found with read-only probes | Installing `truststore` (not approved) |
| Hardware profiles | Syami's own footprint (Python, torch, MiniLM); LLM memory per configuration; memory bandwidth | Measurements on 8 GB and 16 GB machines; the current machine was not throttled (owner instruction) |

**Side effects on this machine (all intended):**
- **VHDX:** created, attached, used, detached and deleted, with two UAC prompts. Elevated disk, partition and volume snapshots before and after are identical; the temporary folder was removed (M1_FILESYSTEM_SAFETY §11.5).
- **`%LOCALAPPDATA%\Syami-M1-spike\` (new, about 290 MB), outside the repository:**
  - the two verified llama.cpp zips and their extracted folders;
  - a 47 MB minimal CPU set;
  - the prompt_toolkit and wcwidth wheels and their install folder (`pt`);
  - `llama-server` logs, which contain local paths.

  Nothing there is used by Syami. It can be deleted whole once M1 is closed.
- **Ollama:** the model store gained `qwen3.5:0.8b` (1.32 GB; `ollama rm qwen3.5:0.8b` removes it). Models were loaded and unloaded; none is left loaded.
- **Network (no private data sent):**
  - read-only metadata and TLS handshakes: GitHub API and releases, PyPI, registry.ollama.ai, Hugging Face;
  - the approved downloads.
- **Read-only:** registry reads of the certificate stores and the per-volume Recycle Bin settings.
- **Left untouched:**
  - the C: Recycle Bin (3 items before and after);
  - Windows, OneDrive and Recycle Bin settings;
  - the project `.venv`;
  - production code.

---

## 9. Round 2: CLI (spike 4)

**Setup.** prompt_toolkit 3.0.53 and wcwidth 0.9.5 (approved for this round) were downloaded from PyPI as the exact pure-Python wheels and checked against PyPI's SHA-256:
- prompt_toolkit `01c0891d…31492f2`;
- wcwidth `ef205150…1365d6`.

They were installed with `--no-deps --no-index` into `%LOCALAPPDATA%\Syami-M1-spike\pt`, outside the project. The prototype puts that folder on its import path. The project `.venv` is unchanged. This replaces the "throwaway venv" proposed in the approval request: the isolation is the same, and Rich from the project environment stays importable.

**Licences, checked per file in the installed distributions:**
- prompt_toolkit: BSD-3-Clause (`licenses/LICENSE`, plus `AUTHORS.rst`).
- wcwidth: MIT, with Markus Kuhn's attribution for the original wcwidth tables inside the same file.
- No native code: no `.pyd` or `.dll`. Note that wcwidth 0.9.5 also publishes compiled wheels; Syami should pin the `py3-none-any` file.

**Prototype.** `spikes/m1/cli/ptk_repl_demo.py` reuses round 1's Rich session and replaces only the input line. Its `--selftest` drives prompt_toolkit through pipe input with no screen, so it checks behaviour, not rendering. Results are in `spikes/m1/results/ptk_selftest.json`.

| Check | Result |
|---|---|
| History persisted to a file and recalled with Up | Yes |
| Tab completion of slash commands (`/he` → `/help`) | Yes |
| Ctrl+C on a half-typed line | Clears the line; the session continues |
| Ctrl+C on an empty line / Ctrl+D | `KeyboardInterrupt` / `EOFError`; the REPL turns the first into a hint and leaves on the second |
| Unicode and emoji (`Résumé 東京 📄`) | Returned exactly |
| Markup-like input (`[red]x[/]`) | Returned literally |
| A 331-character path with brackets and spaces | Returned exactly |
| Bracketed multi-line paste | One input, newline kept |
| Output device without a console | `NoConsoleScreenBufferError` (expected): prompt_toolkit needs a real Windows console or Windows Terminal |

Two checks failed at first: Up-arrow recall, and completion returning `/he`. Both were test artefacts. prompt_toolkit loads history and computes completions asynchronously, so keys sent all at once arrive before either is ready. Sent at typing speed, both pass.

**New finding: redirected output is not UTF-8.**
- With stdout redirected or piped, Python 3.12 on Windows encodes output as cp1252.
- Both `print` and Rich raised `UnicodeEncodeError` on `東京.txt`. Rich also fell back to its legacy-console renderer when piped from Git Bash.
- Syami's REPL and its `--json` mode (D-021) must force UTF-8 at start-up: `sys.stdout.reconfigure(encoding="utf-8")` or Python's UTF-8 mode.
- Existing code is not affected: there is no CLI yet.

**Still not verified (needs a person at the keyboard).**
- Rendering, colour and resizing in Windows Terminal and in the legacy console (`conhost.exe`).
- Ctrl+C during a long model load.
- IME input.
- Progress redraw next to the prompt.

To check them:
```text
set PYTHONPATH=%LOCALAPPDATA%\Syami-M1-spike\pt
.venv\Scripts\python spikes\m1\cli\ptk_repl_demo.py
```

**Recommendation (O-023).**
- Declare **Rich**.
- Adopt **prompt_toolkit only for the input line** (`PromptSession`, file history, a completer, a Ctrl+C binding), not for full-screen layout. Rich stays responsible for all output, printed between prompts.
- Final approval after the interactive check above.

---

## 10. Round 2: TLS trust for downloads

**Round-1 symptom.** `urllib` with Python's default trust failed for `api.github.com`: "unable to get issuer certificate".

**Round-2 investigation (read-only; nothing was installed or changed).**

| Observation | Evidence |
|---|---|
| The chain GitHub serves did not vary | 16 connections over 90 s: always `*.github.com` → *Sectigo Public Server Authentication CA DV E36* → *Sectigo Public Server Authentication Root E46*, cross-signed by → *USERTrust ECC Certification Authority* |
| Python's result varied **per process** | Over the same 16 rounds, about 40 % of fresh processes failed. Within one process the result never changed: 30/30 failed in one, 40/40 succeeded in another. |
| It depends on Python's hash seed | 8 seeds × 2 runs: seeds 3 and 6 always succeeded, the other 6 always failed. The order of the certificates Python loads from the Windows store changes with the seed. |
| The certificate store did not change | No store entry has a registry timestamp after 2026-11-25. The lazy-root-download theory (Windows adds a root when Schannel first needs it) does not apply here. |
| The trigger | The current user's *intermediate* ("CA") store holds a *USERTrust ECC Certification Authority* certificate issued by *AAA Certificate Services* (valid 2019–2028, added 2026-07-30). *AAA Certificate Services* is in none of the machine's root stores. |
| The mechanism | `ssl.create_default_context()` loads both the CA and ROOT stores as trusted. When the AAA-issued certificate is loaded before the self-signed USERTrust ECC root, OpenSSL builds the chain through it and then cannot find AAA, so it fails. Windows itself would fetch AAA on demand; OpenSSL cannot. |
| Confirmation under a failing seed | Python's default trust: fail. ROOT store only: ok. CA + ROOT without that one certificate: ok. `certifi`: ok. |

*Inferred, not inspected:* the seed dependence probably comes from how CPython de-duplicates the certificates it enumerates. The CPython source was not read. Reproduce with `spikes/m1/models/tls_trust_probe.py`.

**What this means.**
- The default trust is **non-deterministic** on any machine with this common store layout, so a downloader would fail at random.
- It fails closed: never insecure, just unreliable.
- Disabling verification is never an option (CODING_RULES; owner instruction).

| | `certifi` | `truststore` | Standard library, ROOT store only |
|---|---|---|---|
| Fixes this failure | Yes (measured) | Yes *(documented; not installed, by owner choice)* | Yes (measured) |
| Trust source | Mozilla's root bundle, shipped as a file | The Windows certificate verifier (`CertGetCertificateChain`): the same decisions as Edge and Schannel, including enterprise roots, roots fetched on demand, the Disallowed store, revocation per policy | Whatever roots happen to be installed locally; misses roots Windows would fetch on demand |
| Corporate TLS-inspection proxies | **Fails** (the proxy's root is only in the Windows store) | Works | Works if the proxy root is in ROOT |
| Updates | The bundle ages with each Syami release; distrusted CAs are only removed by updating | Follows Windows Update | Follows the local store |
| Package | 2026.07.22, already installed transitively (via `httpx`, which `huggingface-hub` uses), not declared; **MPL-2.0** (file-level, allowed by D-034) | 0.10.5, MIT, pure Python, 19 KB, no dependencies, Python ≥ 3.10; a **new package** | Nothing to add; custom code |
| Packaging (future executable) | Ships a data file; freezing tools handle it | No data file | No data file |

**Recommendation (owner decision).**
- Use **`truststore`** for Syami's own downloads, the model catalog and runtime binaries. It makes Syami trust exactly what Windows trusts, which fits a Windows-first product and keeps working behind corporate proxies.
- The alternative, if no new package is wanted, is declaring **`certifi`**: proven here, already present, and MPL-2.0 is allowed.
- Either way the choice is explicit and verification stays on.
- `huggingface-hub` (the existing MiniLM download) already uses `certifi` through `httpx` and is unaffected by this decision.

**Owner decision (2026-12-03, D-076):** `certifi`, not `truststore`. `truststore` is added only for a new technical reason, such as corporate TLS inspection.

---

## 11. Round 2: hardware profiles (E22)

**Method.**
- Measured on this machine: i5-13450HX (10 cores / 16 threads), 2 × 12 GB DDR5-4800 dual-channel (≈ 77 GB/s theoretical), RTX 4050 Laptop 6 GB.
- The 8 GB and 16 GB profiles were **not** simulated, by owner instruction: no throttling and no memory limits. Their rows are **estimates**, built from the measured component footprints plus stated assumptions.

**Measured components** (`spikes/m1/results/footprint_probe.json`, `llama_server_probe.json`):

| Component | Resident (working set) | Private / commit | Notes |
|---|---|---|---|
| Python + Syami search and indexing modules | 40 MB | 0.5 GB commit | pyarrow and LanceDB reserve memory they do not touch |
| + torch | 192 MB | 0.66 GB | import 1.7 s (warm cache) |
| + MiniLM loaded, one query | 437 MB | 1.44 GB | load 6.8 s warm, **16.7 s with a cold file cache** |
| + 256 chunks embedded (indexing-like) | 530 MB peak | 1.63 GB | 1.6 s for 256 chunks |
| `qwen3.5:4b` CPU, llama-server default | 4.7 GB | 2.5 GB | weight repacking duplicates the weights |
| `qwen3.5:4b` CPU, `--no-repack` | 3.0 GB, of which ≈ 2.2 GB are memory-mapped model pages Windows can reclaim | 0.8 GB | 15.2 tok/s; ≈ 3.3 s per turn |
| `qwen3.5:4b` GPU, `--load-mode none` | 0.9 GB host (peak 1.2) | 4.0 GB commit | 2.8 GB VRAM; ≈ 1.05 s per turn |
| `qwen3.5:0.8b` CPU, `--no-repack` | 1.0 GB | 0.5 GB | 43 tok/s; ≈ 1.27 s per turn; **intent accuracy too low** (kind 9/20) |

**Bandwidth model for the estimates.**
- CPU token generation is bound by memory bandwidth. Here the 4b model (2.65 GB of weights) decoded at 15.2 tok/s ≈ 40 GB/s effective, about 52 % of theoretical bandwidth.
- Assumed for the estimates: the same 52 % efficiency; ≈ 47 output tokens per turn (measured); prompt processing ≈ 0.3–0.5 s per turn with the cached system prompt (measured here; slower on fewer cores).
- Windows 11 with a browser and a few apps is assumed to occupy 3–5 GB. This was **not** measured here: this machine had 6.2 GB free of 23.7 GB with the owner's applications running.

| Profile | Memory budget for Syami (estimate) | `qwen3.5:4b` | Basis |
|---|---|---|---|
| **24 GB + RTX 4050 6 GB** | ample | **Measured:** ≈ 1.05 s per turn, 2.8 GB VRAM, 0.9 GB host RAM, plus Syami 0.5 GB | this machine |
| **16 GB, CPU-only** | ≈ 11–13 GB free for apps | Fits: ≈ 3.5 GB with Syami. **Estimated** ≈ 4.5–6 s per turn on dual-channel DDR4-3200 (≈ 27 GB/s effective → ≈ 10 tok/s); ≈ 3.3 s on this machine's DDR5 | measured footprint; bandwidth estimate |
| **8 GB, CPU-only** | ≈ 3–5 GB free for apps | **Tight.** 3.5 GB with Syami leaves little room, and under pressure Windows pages out the mapped model, causing multi-second stalls. **Estimated** ≈ 9–11 s per turn on single-channel DDR4-3200 (≈ 13 GB/s effective → ≈ 5 tok/s). | estimate |

**Reading.**
- On the 8 GB profile the choice is between an assistant that is **slow and tight** (4b: ≈ 3.5 GB with Syami, ≈ 10 s per turn estimated) and one that is **fast but does not understand file tasks** (0.8b: ≈ 1.5 GB with Syami, ≈ 3–4 s per turn estimated at ≈ 16 tok/s, kind 9/20 measured).
- Neither is a good default for 8 GB yet. Options, for the owner (O-022):
  1. On 8 GB, make the LLM optional and off by default: deterministic fast path and structured syntax only, with the 4b model available on request with a clear memory warning.
  2. Measure `qwen3.5:2b` first. That needs approving a 2.68 GB download.
  3. Raise the minimum to 16 GB for the assistant (search stays available on 8 GB).
- **Not measured:** real 8 GB and 16 GB machines, contention with indexing (the embedder and the LLM loaded together), and Windows' own memory use. The approximation method in EVALUATION §3.2 remains to be applied in M9.

---

## 12. Decision table after round 2 (O-020 to O-032)

Supersedes §5. These were the recommendations as written before the owner's review. **Outcomes: §15.5** (D-071–D-077); the open questions are listed in results.md.

| ID | Question | Evidence now | Recommendation | Ready to decide? |
|---|---|---|---|---|
| **O-020** | LLM runtime; CODING_RULES §7 exception; downloaded executable | llama-server b12774 measured on CPU and GPU against Ollama: same accuracy, ≈ 30 % faster on CPU, crash containment, kill-on-close, loopback + key, 47 MB minimal set, unsigned binaries, licence notices to ship (LLM report §4) | `llama-server` child process, CPU + Vulkan builds, pinned to a stable-release build, with the adapter conditions in LLM report §4.6; grant the narrow §7 exception | **Yes** |
| **O-021** | Model(s) and tiers | `qwen3.5:4b`: kind 19/20, task 18–19/20 (v2). `qwen3.5:0.8b`: kind 9/20, fails to recognise tasks. Both Apache-2.0. | `qwen3.5:4b` (Q4_K_M) as the default tier; reject 0.8b as interpreter; measure `qwen3.5:2b` (2.68 GB download, needs approval) before deciding the low-memory tier | **Partly**: 4b yes; small tier no |
| **O-022** | Minimum hardware; default tier | 24 GB GPU measured; 16 GB and 8 GB estimated from measured footprints (§11) | 16 GB CPU-only: the 4b model is fine (≈ 3.5 GB with Syami, ≈ 4.5–6 s per turn, estimated). 8 GB: LLM optional and off by default until a small tier passes the thresholds; search works without it. | **Owner choice** among §11's three options |
| **O-023** | Rich and prompt_toolkit | Rich covers output (round 1). prompt_toolkit input line passes the 12-item self-test; both licences checked; redirected output must be forced to UTF-8 | Declare Rich now; approve prompt_toolkit (BSD-3-Clause) + wcwidth (MIT, pure wheel) for the input line after the 5-minute interactive check (§9) | Rich: **yes**; prompt_toolkit: after the interactive check |
| **O-024** | File-operation and Recycle Bin mechanism; restore for undo | Rounds 1–2: same-volume, cross-volume (file and folder), the real bin on second volumes, 26 crash points, validated restore. **Correction:** the refusing sink misses over-capacity items; recycling can evict older bin items. | Adopt the filesystem report §9 (items 1–10), including the bin-capacity pre-check and the eviction warning; recycle refused on network and removable drives by a drive-type pre-check until tested | **Yes** |
| — | Journal design (ASSISTANT_TASKS_MODELS §11) | State machine incl. `recycle_started`; 14/14 single-volume + 12/12 cross-volume crash points; batches; undo after recovery | Adopt filesystem report §6–§7 plus round 2's additions (partial cleanup on every failure, source re-hash before recycling, `trace` of states). Limit: tested by killing the process, not by power loss | **Yes**, with the power-loss test planned for M4 |
| — | Downloader TLS trust (D-065) | Root cause found: Python's default Windows trust is non-deterministic here; `certifi`, `truststore` (documented) or ROOT-only all avoid it | `truststore` (MIT, new package) for Syami's own downloads; `certifi` (MPL-2.0, already present) if no new package is wanted; never disable verification | **Owner choice** |
| O-025 | Tasks outside selected folders; existing destination folders; rename patterns | No new evidence (round 2 tested no-replace and collisions only) | Unchanged from §5 | Owner |
| O-026 / O-027 | Visual model; OCR | Out of M1 scope | — | M7 / M8 |
| O-028 | Acceptance thresholds | E17 and E22 measurements now exist | E17 proposal in LLM report §4.6; E19 stays "every scenario passes"; E22: budgets from §11 | Owner, before M2 |
| O-029 | Opening files | Not tested | Unchanged | Owner |
| O-030 | Background work in-session only | Not tested | Unchanged | M2 |
| O-031 | Undo retention | **New:** a recycled item can be evicted early when later recycles overflow the bin, not just by age or Storage Sense | Keep journal rows N days (owner); undo always rechecks the bin; the eviction warning (O-024) reduces surprise | Owner |
| O-032 | VERITAS copy location | — | — | Owner |

---

## 13. Recommendations requiring your approval (round 2)

Supersedes §6.
1. **O-024 + journal:** adopt the file-operation strategy (filesystem report §9 items 1–10) and the journal design (§6–§7, round-2 additions) as the basis for M4.
2. **O-020:** select `llama-server` (pinned stable-release build, CPU + Vulkan) as the runtime under the adapter conditions in LLM report §4.6, and grant the CODING_RULES §7 child-process exception.
3. **O-021:** adopt `qwen3.5:4b` as the default model tier. Optionally approve downloading `qwen3.5:2b` (2.68 GB from registry.ollama.ai, SHA-256 checked) to settle the low-memory tier.
4. **O-022:** choose the 8 GB policy among §11's options (recommended: the LLM optional and off by default on 8 GB).
5. **O-023:** declare Rich now. Run the 5-minute interactive prompt_toolkit check (§9), then approve prompt_toolkit 3.0.53 and wcwidth 0.9.5 (pure wheel) as dependencies.
6. **TLS:** choose `truststore` (new, MIT) or `certifi` (declared, MPL-2.0) for Syami's downloader.
7. **O-028:** set the E17 thresholds (proposal in LLM report §4.6) and the E22 budgets before M2/M5 rely on them.
8. **Housekeeping:** confirm whether `%LOCALAPPDATA%\Syami-M1-spike` (≈ 290 MB) and the `qwen3.5:0.8b` model (1.32 GB in Ollama) should be removed now or kept until M5. Nothing is removed without your say-so.

---

## 14. Reproducing round 2

From the repository root, with the project environment. Round 1's commands are in §7.

```text
:: Cross-volume suite. Needs administrator rights for setup and teardown only.
mkdir %TEMP%\syami_m1_vhd
powershell -NoProfile -ExecutionPolicy Bypass -File spikes\m1\xdrive\vhd_setup.ps1 -Root %TEMP%\syami_m1_vhd      (elevated)
.venv\Scripts\python spikes\m1\xdrive\run_xdrive_spike.py %TEMP%\syami_m1_vhd\identity.json
.venv\Scripts\python spikes\m1\xdrive\probe_bin_capacity.py %TEMP%\syami_m1_vhd\identity.json nuke
powershell -NoProfile -ExecutionPolicy Bypass -File spikes\m1\xdrive\vhd_teardown.ps1 -Root %TEMP%\syami_m1_vhd   (elevated)

:: LLM. Needs the llama.cpp b12774 zips in %LOCALAPPDATA%\Syami-M1-spike\llama.cpp\b12774\{cpu,vulkan}
:: and the Ollama models qwen3.5:4b and qwen3.5:0.8b.
.venv\Scripts\python spikes\m1\llm\llama_server_probe.py perf <model> <cpu|vulkan>
.venv\Scripts\python spikes\m1\llm\llama_server_probe.py lifecycle
.venv\Scripts\python spikes\m1\llm\ollama_probe_r2.py <model> <gpu|cpu>

:: CLI. Needs prompt_toolkit and wcwidth in %LOCALAPPDATA%\Syami-M1-spike\pt.
.venv\Scripts\python spikes\m1\cli\ptk_repl_demo.py --selftest
set PYTHONPATH=%LOCALAPPDATA%\Syami-M1-spike\pt && .venv\Scripts\python spikes\m1\cli\ptk_repl_demo.py   (interactive)

:: Footprint
.venv\Scripts\python spikes\m1\resources\footprint_probe.py

:: Round 1's crash matrix, re-run with the extended journal prototype
.venv\Scripts\python spikes\m1\journal\run_crash_spike.py
```

The TLS diagnosis, read-only: `.venv\Scripts\python spikes\m1\models\tls_trust_probe.py` writes `spikes/m1/results/tls_trust_probe.json`. `spikes/m1/results/` holds the raw JSON for everything else.

---

## 15. The owner's interactive CLI check (2026-12-03), and decisions taken

### 15.1 Environment and results

The owner ran `spikes/m1/cli/ptk_repl_demo.py` in **Windows Terminal** with Windows PowerShell 5.1. The footer reported prompt_toolkit 3.0.53, UTF-8, `legacy_windows=False` and truecolor. The legacy console was not tried.

| Passed | Partial or failed (investigated below) |
|---|---|
| Launch; normal input and output; command-suggestion menu; Tab completion; the search clarification exchange; the result table at normal width; `[red]not markup[/] notes.txt` shown literally; brackets, braces, quotes, backticks and symbols; long input wrapping; Home, End and arrow keys; history (Up); Ctrl+R reverse search; Ctrl+C clearing a line; Ctrl+C on an empty line showing the exit hint; Ctrl+D deleting the character under the cursor (`abc`, Home, Ctrl+D → `bc`, on a repeated try); `/exit` | A. narrow-window table; B. Japanese and emoji shown as `?`; C. the mock reply after a multi-line paste; D. the rename command; E. legacy console not run; F. Ctrl+C during the progress bar |

Not reported either way: the move preview, the `no`/`yes` approval, and the progress run (steps 6–8 of the check).

### 15.2 Investigation (read-only; no file or dependency changed)

| Finding | Evidence | Established | Inferred / unverified |
|---|---|---|---|
| **A. Narrow table** | The prototype's table, rendered by Rich at fixed widths of 100, 60, 50 and 40 columns in memory | **Rich never exceeds the width it is given:** every line was at most 60, 50 or 40 columns. At 50 and 40 columns, Rich **cut the Date and Matched columns with `…`**, the default for columns without an overflow policy, and folded names mid-word ("attention-is-all-you-nee / d.pdf"). | The right-hand clipping the owner saw means the table was wider than the visible window: either the window was resized after rendering, or the detected width differed. Not reproducible without a console. |
| **B. Unicode** (*superseded by §16, which locates the cause*) | The prototype's history file stores exactly what prompt_toolkit received: `find Résumé 東京 notes ?? Ελληνικά Привет` | **`東京` arrived intact** (U+6771 U+4EAC), so its `?` on screen is a **display** problem, not encoding, input or understanding. **The emoji 📄 (U+1F4C4) arrived as two ASCII `?`** (0x3F 0x3F): it was lost **on input**. Greek and Cyrillic were fine both ways. | **CJK:** Windows Terminal uses its default font (Cascadia Mono, no CJK glyphs) and relies on font fallback. CJK fonts are installed (Yu Gothic, MS Gothic, Microsoft YaHei), so the cause is the terminal's fallback or prompt_toolkit's drawing of wide characters; undetermined. **Emoji:** prompt_toolkit 3.0.53 merges UTF-16 surrogate pairs in its Windows input reader, so each half was probably replaced by `?` upstream, in the console input path (PowerShell 5.1 host, ConPTY, VT input mode). Not proven. |
| **C. Multi-line paste** | `rich_repl_demo.py`, `clarify_and_search` | The two lines arrived as **one input** (bracketed paste works). The reply's "notes about transformers" is **canned text**: the mock-up prints it for every input starting with `find`. That is mock behaviour, not a retrieval defect. | — |
| **D. Rename** | `Session.run` branches only on `find` and `move`; anything else gets one fixed help reply | The prototype implements no rename and no handling of unsupported commands | — |
| **E. Legacy console** | Not run | **Unverified** | — |
| **F. Ctrl+C during progress** | Known since round 2 | Unhandled in the mock-up: it ends with a Python error, and no file is involved | — |

**Optional checks** that would settle B (2 minutes, same Windows Terminal tab):
1. Paste `東京 📄` at the plain PowerShell prompt. If both show, the terminal and its fonts are fine, and the CJK problem is in prompt_toolkit's output.
2. Run `.venv\Scripts\python -c "print('東京 📄')"`. This tests Python's console output.
3. Run the prototype in PowerShell 7 or `cmd.exe`. This tests whether the PowerShell 5.1 host is the input-side culprit.

### 15.3 Product requirements recorded (D-077)

- **Result actions:** open, show in File Explorer, details, through document ids (ASSISTANT_TASKS_MODELS §5.5; the type and executable policy stays O-029).
- **Clarification only when material** (§4.1). The built planner was checked on the owner's examples:
  - "find my notes about transformers": no date constraint and no ambiguity;
  - "recently modified": the modified field;
  - "created last month": the created field;
  - "from last week": created by default (D-011), with the field ambiguity recorded and asked only if material (D-009);
  - "recently updated … from last month": modified for "recently", created by default for "last month", asked only if material.

  Whether "updated" should also set the field for "last month" is a planner-semantics question for the D-055 review at M3. It is not changed here.
- **Rendering** (§17): width-adaptive tables without clipping, a per-column overflow policy, a details view, escaping, graceful glyph fallback with identity never based on display text, UTF-8 when redirected, Ctrl+C during progress.
- **Conversational quality** (§17).

### 15.4 Is the legacy-console check still worth doing before closing M1?

**Not as a closure condition.**
- Windows Terminal is the default console on Windows 11, and it passed.
- Rich detects the legacy console and degrades.
- The prototype is disposable. Checking it now would test the mock-up, not the product.

**Recommended instead:** an acceptance item in M2, where the real REPL runs once in `conhost.exe` (and once on Windows 10 if available) before M2 closes. ROADMAP M1's checklist lists the check as optional.

### 15.5 Decisions taken on this report (2026-12-03)

| Recommendation (§13) | Outcome |
|---|---|
| 1. File-operation strategy + journal | **Decided, D-071**, with the owner's Recycle Bin policy: stop, explain, offer safe alternatives, act only on explicit approval, never a silent permanent deletion, fail safe when unpredictable. Sub-question O-033 **decided 2026-12-04, D-087** (refuse); undo retention **D-085** (30 days). |
| 2. `llama-server` runtime, §7 exception | **Decided, D-072** |
| 3. `qwen3.5:4b` default; `qwen3.5:2b` download | **Decided, D-073**: 4b default, 0.8b rejected, 2b benchmark authorised. Round 3 ran it (M1_LLM_RUNTIME.md §5); **2b rejected 2026-12-04, D-078**. |
| 4. 8 GB policy | **Decided, D-074**: the core without the LLM; on 8 GB the LLM is optional and off by default |
| 5. Rich and prompt_toolkit | **Decided, D-075** |
| 6. TLS trust | **Decided, D-076**: `certifi` |
| 7. O-028 thresholds | Initial targets **approved 2026-12-04, D-082**; the remaining proposals stay open (EVALUATION §3.3) |
| 8. Housekeeping (spike folder, 0.8b and 2b models) | Not decided; nothing removed. D-078 keeps rejecting the 2b tier separate from removing its weights. |
| Other open questions (2026-12-04) | D-079 (O-025 direction), D-080 (O-026), D-081 (O-027), D-083 (O-029), D-084 (O-030), D-086 (O-032: VERITAS copy removed), D-088 (project scope and architecture direction) |

---

## 16. Round 3: Unicode root cause (supersedes §15.2 row B)

**Method:**
- `spikes/m1/cli/conpty_unicode_probe.py` creates a Windows pseudoconsole (ConPTY, the layer Windows Terminal uses), with no window and no settings changed;
- it writes `A東京B📄CΩ` into the input as the UTF-8 a terminal sends, and checks each stage separately;
- `spikes/m1/cli/wt_glyph_check.py` opens one Windows Terminal window (PowerShell 5.1, as in the owner's check) and captures what it draws (`spikes/m1/results/wt_glyphs.png`).

Results reproduced three times (`spikes/m1/results/conpty_unicode_probe.json`).

| Stage | 東京 (CJK, in the BMP) | 📄 (U+1F4C4, outside the BMP) | Evidence |
|---|---|---|---|
| Console code pages | Input and output 437. **Not a factor:** every path measured uses the UTF-16 console APIs, and Python's console I/O is Unicode. | same | I1 |
| Console host → key events (`ReadConsoleInputW`) | Arrives on **key-down** events | Arrives as a synthesized **Alt+Numpad** sequence: Alt down, numpad 6/3, then the character on the **Alt key-up** event, once per UTF-16 surrogate (U+D83D, then U+DCC4). **No key-down event carries it.** | I1b, both input modes |
| prompt_toolkit 3.0.53 Windows input | Intact | **Dropped.** Both of its readers keep only key-down events (`input/win32.py` lines 337 and 682: `... and ev.KeyDown`), so the surrogates never reach its existing surrogate-merging code. | I2, typed and bracketed paste |
| Python `input()` (`ReadConsoleW`, line mode) | Intact | **Intact** | I3 |
| Output: `print`, Rich, prompt_toolkit's echo → terminal stream | Intact | Intact (`print`, Rich) | O1–O3 |
| Windows Terminal drawing (Cascadia Mono + font fallback) | **Drawn correctly** (CJK fonts installed; fallback works) | **Drawn correctly** (Segoe UI Emoji) | `wt_glyphs.png`: `print`, Rich and a prompt_toolkit line pre-filled with the text all render correctly |

**Root causes.**
1. **Emoji (input loss), located exactly.** The console host delivers characters outside the BMP as Alt+Numpad sequences, with the character on key-*up* events. prompt_toolkit ignores key-up events. The emoji is therefore lost inside the REPL's input reader, not in the terminal, the fonts, the encoding, Rich, or Syami.
   - In the owner's Windows Terminal session it became `??` rather than disappearing. Windows Terminal ships its own console host (OpenConsole), which may substitute `?` itself.
   - That variant is **not reproduced**, because WT's console host cannot be driven without typing into a visible window. The loss is real either way.
2. **Japanese: no loss found at any stage.**
   - The owner's own history file shows `東京` arrived intact.
   - On this machine Windows Terminal draws it correctly from all three output paths.
   - The `?` in the owner's screenshot is **not reproduced and not explained** by any measured stage.

   Suggested re-check (1 minute): run `.venv\Scripts\python spikes\m1\cli\wt_glyph_check.py out.png`. Then, in the prototype, type or paste `東京` and screenshot the line. If `東京` still shows as `?` there but not in the check window, the difference lies in that tab's profile (font, renderer) or in how the text was entered.

**Recommended corrections (not implemented; for M2's REPL):**
1. **Input:** accept a character carried on an Alt key-up event (`VK_MENU` with a non-zero Unicode character), which is Windows' documented Alt+Numpad convention, and pass it to prompt_toolkit's existing surrogate merge. Do it as a small, tested adapter around prompt_toolkit's Windows input, and report it upstream. 3.0.53 is the latest release. The pseudoconsole probe gives an automated regression test.
   - Rejected alternative: falling back to line-mode input, which loses history, editing and completion.
2. **Defensive (already D-077):** a `?` in a typed path is never treated as part of a filename. Result references by number avoid typing names at all.
3. **Output:** no change needed in Windows Terminal. Keep forcing UTF-8 for redirected output (D-077).
4. **Legacy console:** still unverified. `conhost.exe` windows have no font fallback, so CJK and emoji probably draw as boxes there (inferred). Identity never depends on display (D-077).
