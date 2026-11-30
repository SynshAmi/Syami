"""Query-generation pack (D-025, D-044 option A).

Turns the synthetic corpus plan into requests that the owner runs through two
external models (neither a planner under test nor of its family). Each request
gives only the memory cues a user would plausibly have for its stratum; the
request -> target mapping stays in requests_index.json and is never shown to
the generators. Generated queries come back as JSON lines keyed by request_id.
"""
from collections import Counter
from datetime import datetime, timedelta
import json
from math import ceil
from pathlib import Path
import random
import re

from syami_eval.corpus import REFERENCE_TIME, SEED, CorpusDocument, TOPICS, plan_corpus

MODELS = 2
OVERGENERATION = 1.15
BATCH_SIZE = 40

# stratum -> (dev kept, test kept), from results.md "Datasets" (D-042).
ALLOCATION = {
    "explicit_restrictive": (15, 15), "plain_explicit": (25, 25), "descriptive": (25, 25),
    "ambiguous": (30, 30), "paraphrase": (25, 25), "pure_topical": (25, 25), "hedged": (20, 15),
    "temporal": (15, 15), "folder": (15, 15), "quotes_identity": (15, 15),
    "clarification_needed": (15, 15), "out_of_scope": (10, 10),
}

GUIDANCE = {
    "explicit_restrictive": "Restrict the search to this file type explicitly, either in words (e.g. 'only ...') or with operator syntax such as type:pdf or ext:docx.",
    "plain_explicit": "Mention the file type naturally, without saying 'only'.",
    "descriptive": "Say it was a presentation, deck or slides, without naming a file extension.",
    "hedged": "Mention the file type but sound unsure about it (e.g. 'I think', 'maybe').",
    "ambiguous": "Use the subject naturally. The subject contains a word that is also a file type or a time word; do not explain or avoid it.",
    "paraphrase": "Describe the situation or purpose indirectly and conversationally. Avoid the subject's exact title words.",
    "pure_topical": "Only the subject, as a few keywords. No file type, dates, folders or names.",
    "temporal": "Mention when the file was made or changed, as a user would remember it.",
    "folder": "Mention the folder it is in.",
    "quotes_identity": "Either quote the remembered phrase in quotation marks, or name the file.",
    "clarification_needed": "Mention timing loosely (e.g. 'from last week', 'recent') without saying whether you mean created or modified.",
    "out_of_scope": "Either use a negation (e.g. 'not the PDF one') or include a realistic typo.",
}


def _ext_name(fmt: str) -> str:
    return {"pdf": "PDF", "docx": "Word document", "pptx": "PowerPoint presentation",
            "txt": "text file", "md": "Markdown file"}[fmt]


def _relative_dates(doc: CorpusDocument) -> str:
    profile = doc.date_profile
    if profile == "created_previous_week":
        return "created last week (the previous Monday-to-Sunday week)"
    if profile == "created_this_week":
        return "created earlier this week"
    if profile == "modified_previous_week_created_long_ago":
        return "created over a year ago, last edited last week"
    if profile == "created_march_2026":
        return "created in March this year"
    created = datetime.fromisoformat(doc.created)
    months = max(1, round((REFERENCE_TIME - created).days / 30))
    return f"created roughly {months} months ago"


def _summary(doc: CorpusDocument) -> str:
    return doc.paragraphs[0] if doc.paragraphs else doc.topic_name


def _cues(doc: CorpusDocument, stratum: str) -> dict[str, str]:
    cues = {"about": f"{doc.topic_name}: {_summary(doc)}"}
    if stratum in ("explicit_restrictive", "plain_explicit", "hedged", "ambiguous", "out_of_scope"):
        cues["file_type"] = _ext_name(doc.format)
    if stratum == "descriptive":
        cues["file_type"] = "presentation slides"
    if stratum in ("temporal", "clarification_needed"):
        cues["when"] = _relative_dates(doc)
    if stratum == "folder":
        cues["folder"] = doc.folder.split("/")[-1]
    if stratum == "quotes_identity":
        cues["remembered_phrase"] = f"the {doc.phrase}"
        cues["filename"] = Path(doc.relpath).name
    if stratum == "pure_topical":
        cues = {"about": doc.topic_name}
    return cues


def _eligible(doc: CorpusDocument, stratum: str) -> bool:
    if doc.copy_of:
        return False
    if stratum == "descriptive":
        return doc.format == "pptx"
    if stratum == "ambiguous":
        return doc.topic in {t[0] for t in TOPICS[:5]}
    if stratum == "temporal":
        return doc.date_profile != "ordinary"
    if stratum == "clarification_needed":
        return doc.date_profile in ("modified_previous_week_created_long_ago", "created_previous_week")
    if stratum == "quotes_identity":
        # A twin shares its source's phrase; quotes must point to one document.
        # (Sources of twins are excluded in build_requests.)
        return doc.content_twin_of is None
    return True


def build_requests(seed: int = SEED) -> tuple[list[dict], list[dict]]:
    """Return (requests for the generators, index mapping request -> target)."""
    rng = random.Random(seed + 1)
    docs = plan_corpus(seed)
    twinned_sources = {d.content_twin_of for d in docs if d.content_twin_of}
    requests, index = [], []
    counter = 0
    for stratum, (dev_need, test_need) in ALLOCATION.items():
        for split, need in (("dev", dev_need), ("test", test_need)):
            count = ceil(need * OVERGENERATION / MODELS)
            pool = [d for d in docs if d.split == split and _eligible(d, stratum)
                    and not (stratum == "quotes_identity" and d.doc_id in twinned_sources)]
            if len(pool) < count:
                raise ValueError(f"Only {len(pool)} eligible documents for {stratum}/{split}")
            for doc in rng.sample(pool, count):
                counter += 1
                request_id = f"R{counter:04d}"
                requests.append({"request_id": request_id, "stratum": stratum,
                                 "guidance": GUIDANCE[stratum], "file": _cues(doc, stratum)})
                index.append({"request_id": request_id, "stratum": stratum, "split": split,
                              "target": doc.doc_id})
    order = list(range(len(requests)))
    rng.shuffle(order)  # mix strata within batches
    return [requests[i] for i in order], [index[i] for i in order]


PROMPT = """You are helping build a test set for a personal file-search tool.

For each request below, write ONE search query that a real person might type to find
a file on their own laptop. You are given what the person remembers about the file
("file") and how to phrase the query ("guidance").

Rules:
- Write like a real user: usually 3 to 15 words, informal, varied wording.
- Use only the remembered details given; do not invent other details.
- Do not copy the description sentence word for word (except a remembered phrase,
  which must stay exact when you quote it).
- Follow the guidance for each request.
- Vary style across requests (some terse keywords, some full sentences or questions).

Output: one JSON object per line, nothing else, in the same order as the requests:
{"request_id": "R0001", "query": "..."}
"""

README = """# Query-generation pack (S3a, D-044)

Synthetic document descriptions only: no private file contents. Run these through
**two different external models** that are neither the planner under test nor of its
model family (not Qwen), e.g. ChatGPT and Gemini.

1. Open a new chat with model A. Paste `prompt.md`, then the contents of
   `batch_01.jsonl`. Save the model's reply (JSON lines only) as
   `eval/data/generated_queries/<model>_batch_01.jsonl`, e.g. `chatgpt_batch_01.jsonl`.
2. Repeat for every batch file, using a fresh chat per batch if the model starts to
   drift or repeat itself.
3. Repeat steps 1-2 with model B.
4. Run `.venv\\Scripts\\python eval\\validate_generated_queries.py` and fix any
   reported problems (missing or duplicate request ids, empty queries).

Do not edit the queries to make them "better"; realistic imperfections are wanted.
Record the exact model names/versions in `eval/data/generated_queries/MODELS.txt`.
"""


def write_pack(out_dir: Path, seed: int = SEED) -> dict:
    requests, index = build_requests(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "prompt.md").write_text(PROMPT, encoding="utf-8")
    (out_dir / "README.md").write_text(README, encoding="utf-8")
    for start in range(0, len(requests), BATCH_SIZE):
        batch = requests[start:start + BATCH_SIZE]
        lines = "\n".join(json.dumps(r, ensure_ascii=False) for r in batch) + "\n"
        (out_dir / f"batch_{start // BATCH_SIZE + 1:02d}.jsonl").write_text(lines, encoding="utf-8")
    (out_dir / "requests_index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return {"requests": len(requests), "batches": ceil(len(requests) / BATCH_SIZE),
            "by_split": dict(Counter(i["split"] for i in index))}


def validate_generated(pack_dir: Path, generated_dir: Path) -> dict:
    """Check generated query files against the pack; returns a summary with problems."""
    index = {i["request_id"]: i for i in json.loads((pack_dir / "requests_index.json").read_text(encoding="utf-8"))}
    by_model: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for path in sorted(generated_dir.glob("*_batch_*.jsonl")):
        model = path.name.split("_batch_")[0]
        answers = by_model.setdefault(model, {})
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                problems.append(f"{path.name}:{number} is not JSON")
                continue
            request_id, query = item.get("request_id"), (item.get("query") or "").strip()
            if request_id not in index:
                problems.append(f"{path.name}:{number} unknown request_id {request_id!r}")
            elif request_id in answers:
                problems.append(f"{path.name}:{number} duplicate {request_id}")
            elif not query or len(query) > 300:
                problems.append(f"{path.name}:{number} empty or overlong query")
            else:
                answers[request_id] = query
    for model, answers in by_model.items():
        missing = len(set(index) - set(answers))
        if missing:
            problems.append(f"{model}: {missing} requests unanswered")
    if len(by_model) < MODELS:
        problems.append(f"expected answers from {MODELS} models, found {len(by_model)}")
    return {"models": {m: len(a) for m, a in by_model.items()}, "problems": problems}


def word_overlap(query: str, text: str) -> float:
    """Share of query words (3+ letters) that appear in the text; reported by stratum (D-025)."""
    words = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3}
    if not words:
        return 0.0
    vocabulary = set(re.findall(r"[a-z0-9]+", text.lower()))
    return len(words & vocabulary) / len(words)
