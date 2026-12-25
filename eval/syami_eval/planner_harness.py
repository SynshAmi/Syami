"""Planner-adapter harness for E2 and E15 (S3a task 9).

Any planner is plugged in as an adapter with a `name`, `pins` (model, prompt
and decoding settings, or a code version) and `plan(query, reference_time) -> dict`.
Each call records latency, resident memory, timeouts, failures and fallbacks.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
from enum import Enum
import json
from pathlib import Path
import time
from typing import Any, Protocol

from syami_eval.perf import gpu_memory_used_mb, latency_summary, process_memory_mb, process_rss_mb


class PlannerAdapter(Protocol):
    name: str
    pins: dict[str, Any]

    def plan(self, query: str, reference_time: datetime) -> dict[str, Any]: ...


def to_plain(value: Any) -> Any:
    """Convert dataclasses and enums to JSON-serialisable values."""
    if is_dataclass(value):
        return {k: to_plain(v) for k, v in asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


def _commit() -> str:
    import subprocess

    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, timeout=10, check=False).stdout.strip()
    except OSError:
        return "unknown"


class DeterministicPlannerAdapter:
    """B1: the version 1 planner, kept in experiments/ as E2's baseline (S5)."""

    name = "B1"

    def __init__(self) -> None:
        self.pins = {"planner": "experiments.b1_planning.QueryPlanner", "commit": _commit()}

    def plan(self, query: str, reference_time: datetime) -> dict[str, Any]:
        from experiments.b1_planning import QueryPlanner

        return to_plain(QueryPlanner(reference_time=reference_time.timestamp()).plan(query))


class PlannerV2Adapter:
    """D1: planner v2, the production planner (S5)."""

    name = "D1"

    def __init__(self) -> None:
        from syami.application.search.planning import PLANNER_VERSION

        self.pins = {"planner": "syami.application.search.planning.QueryPlanner", "version": PLANNER_VERSION,
                     "commit": _commit()}

    def plan(self, query: str, reference_time: datetime) -> dict[str, Any]:
        from syami.application.search.planning import QueryPlanner

        return QueryPlanner(reference_time=reference_time).plan(query).to_dict()


@dataclass
class PlannerCall:
    query_id: str
    plan: dict[str, Any] | None
    latency_ms: float
    error: str | None = None
    timed_out: bool = False
    fallback_used: bool = False


def run_planner(
    adapter: PlannerAdapter,
    queries: list[dict[str, Any]],
    timeout_s: float | None = None,
    fallback: PlannerAdapter | None = None,
    external_process: str | None = None,
) -> tuple[list[PlannerCall], dict[str, Any]]:
    """Run an adapter over queries ({query_id, query, reference_time}).

    On timeout or error the fallback adapter's plan is used and the event counted.
    `external_process` (e.g. 'ollama.exe') adds that process's memory to the summary.
    """
    calls: list[PlannerCall] = []
    executor = ThreadPoolExecutor(max_workers=1)
    rss_before, gpu_before = process_rss_mb(), gpu_memory_used_mb()
    try:
        for item in queries:
            reference = datetime.fromisoformat(item["reference_time"])
            start = time.perf_counter()
            plan, error, timed_out = None, None, False
            future = executor.submit(adapter.plan, item["query"], reference)
            try:
                plan = future.result(timeout=timeout_s)
            except FutureTimeout:
                timed_out, error = True, f"timeout after {timeout_s}s"
                executor.shutdown(wait=False, cancel_futures=True)
                executor = ThreadPoolExecutor(max_workers=1)
            except Exception as exc:  # recorded per call, never hidden
                error = f"{type(exc).__name__}: {exc}"
            latency = (time.perf_counter() - start) * 1000
            fallback_used = False
            if plan is None and fallback is not None:
                plan, fallback_used = fallback.plan(item["query"], reference), True
            calls.append(PlannerCall(item["query_id"], plan, latency, error, timed_out, fallback_used))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    latencies = [c.latency_ms for c in calls]
    summary = {
        "adapter": adapter.name,
        "pins": adapter.pins,
        "queries": len(calls),
        "latency": latency_summary(latencies) if latencies else None,
        "errors": sum(1 for c in calls if c.error and not c.timed_out),
        "timeouts": sum(1 for c in calls if c.timed_out),
        "fallbacks": sum(1 for c in calls if c.fallback_used),
        "harness_rss_mb": {"before": rss_before, "after": process_rss_mb()},
        "gpu_memory_used_mb": {"before": gpu_before, "after": gpu_memory_used_mb()},
    }
    if external_process:
        summary["external_process_mb"] = {external_process: process_memory_mb(external_process)}
    return calls, summary


def write_results(out_dir: Path, calls: list[PlannerCall], summary: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = out_dir / f"planner_{summary['adapter']}_{stamp}"
    with open(f"{base}.jsonl", "w", encoding="utf-8") as handle:
        for call in calls:
            handle.write(json.dumps(asdict(call), ensure_ascii=False) + "\n")
    Path(f"{base}.summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return Path(f"{base}.summary.json")


def load_h001_queries(dataset_path: Path) -> list[dict[str, Any]]:
    """The 60 H-001 queries (dev / failure bank only), with that run's reference time."""
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    reference = datetime(2026, 9, 12, 12, 0).astimezone().isoformat()  # as in experiments/held_out_benchmark/run_held_out_benchmark.py
    return [{"query_id": d["qid"], "query": d["query"], "reference_time": reference} for d in data]
