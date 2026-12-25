# Spikes

Time-boxed technical experiments (ROADMAP M1 and later spikes). **Not part of the Syami product:** nothing under `src/syami` imports from here, pytest does not collect it, and the code is disposable.

| Folder | Spike | Report |
|---|---|---|
| `m1/fsops/` | Windows filesystem safety: Recycle Bin (ctypes `IFileOperation` + refusing sink, bin capacity query), rename/copy/name semantics; round 3: bin size accounting on C: (`probe_bin_accounting.py`) | docs/spikes/M1_FILESYSTEM_SAFETY.md (internal record, not published) |
| `m1/journal/` | Operation journal, crash injection, recovery, undo (fake bin by default; real Recycle Bin with `SYAMI_SPIKE_RECYCLE=real`) | same |
| `m1/xdrive/` | Round 2: disposable VHDX (elevated setup/teardown), volume identity guard, cross-volume suite, bin-capacity probe | same, §11 |
| `m1/llm/` | Local LLM runtime: Ollama baseline (rounds 1–2), `llama-server` child process (round 2), `qwen3.5:2b` and parameter scoring (round 3: `score_params.py`, `intent_probe_params.json`) | docs/spikes/M1_LLM_RUNTIME.md (internal record, not published) |
| `m1/cli/` | Rich-only REPL mock-up (round 1); Rich + prompt_toolkit input line and self-test (round 2); Unicode diagnosis (round 3: `conpty_unicode_probe.py` drives a pseudoconsole, `wt_glyph_check.py` captures one Windows Terminal window) | docs/spikes/M1_TECHNICAL_FINDINGS.md (internal record, not published) §3, §9, §16 |
| `m1/models/` | Model-store facts (read-only) | same, §4 |
| `m1/resources/` | Syami's own process footprint (Python, torch, MiniLM) for the hardware profiles | same, §11 |
| `m1/results/` | Raw JSON results and the CLI recording; user name, SID and private paths redacted | — |

**Safety:**
- Round-1 scripts work on disposable files under `%TEMP%\syami_m1_*` and remove them.
- The Recycle Bin scripts put items in the current user's bin briefly and take them out again. Two scenarios permanently delete a disposable 1 KB file on purpose, to demonstrate a hazard.
- Round-2 cross-volume scripts run **only** on a VHDX created by `m1/xdrive/vhd_setup.ps1`. Every destructive step first re-identifies the volume (volume GUID + disk number) through `volguard.py`.
- **Nothing outside the spike folders is downloaded or installed by these scripts.** Round-2 downloads were approved separately and lived in `%LOCALAPPDATA%\Syami-M1-spike` until it was removed on 2026-12-25 (llama.cpp binaries, the prompt_toolkit wheels, server logs) and in Ollama's own store (`qwen3.5:0.8b`; round 3: `qwen3.5:2b`).
- Round-3 `wt_glyph_check.py` opens one new Windows Terminal window, captures only that window, and lets it close itself; it changes no settings and types nothing.

Run commands are in each script's docstring and in M1_TECHNICAL_FINDINGS.md §7 and §14.
