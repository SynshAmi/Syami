"""Gold plans for the E2 failure bank: H-002's nine reproductions plus the 60 H-001 queries.

Labelled from eval/LABELLING_GUIDE.md before any planner v2 rule was written (D-042, D-055), with
the reference time of the run each query comes from. Written to failure_bank.jsonl; the file's
SHA-256 is recorded in docs/results.md (D-055). Development and regression use only.

Run from the repository root: .venv\\Scripts\\python eval\\data\\failure_bank\\build_failure_bank.py
"""
import json
from pathlib import Path

H002_TIME = "2026-11-30T12:00:00+05:30"  # H-002 verification run (a Monday)
H001_TIME = "2026-09-12T12:00:00+05:30"  # experiments/held_out_benchmark/run_held_out_benchmark.py (a Saturday)

PDF, WORD, SLIDES, TEXT, SHEET, PY = [".pdf"], [".docx", ".doc"], [".pptx", ".ppt"], [".txt"], \
    [".xlsx", ".xls", ".csv"], [".py"]


def c(field, value, span, interpretation="explicit", restrictiveness="plain", **extra):
    enforcement = {"restrictive": "hard", "plain": "strict_preferred", "hedged": "soft"}[restrictiveness]
    if interpretation == "vague":
        enforcement = "soft"
    return {"field": field, "value": value, "span": span, "interpretation": interpretation,
            "restrictiveness": restrictiveness, "enforcement": enforcement, **extra}


def a(span, reading, reason="part of the topic"):
    return {"span": span, "readings": ["topic", reading], "chosen": "topic", "reason": reason}


def mb(n):
    return n * 1024 * 1024


# (id, category, query, topic_tokens, quoted, identity, constraints, ambiguities, clarification)
H002 = [
    ("F01", "h002", "presentation slides about system design", ["system", "design"], [], [],
     [c("type", SLIDES, "presentation slides", "descriptive")], [], False),
    ("F02", "h002", "PDF about Word document templates", ["word", "document", "templates"], [], [],
     [c("type", PDF, "PDF")], [a("Word document", "type=word", "topic of the PDF")], False),
    ("F03", "h002", "I'm looking for my friend's notes on calculus", ["friend's", "calculus"], [], [], [], [], False),
    ("F04", "h002", "word embeddings tutorial", ["word", "embeddings", "tutorial"], [], [], [],
     [a("word", "type=word")], False),
    ("F05", "h002", "text classification survey", ["text", "classification", "survey"], [], [], [],
     [a("text", "type=text")], False),
    ("F06", "h002", "latest research on transformers", ["latest", "research", "transformers"], [], [], [],
     [a("latest", "recency")], False),
    ("F07", "h002", "notes on A/B testing", ["a/b", "testing"], [], [], [], [], False),
    ("F08", "h002", "files created last month", [], [], [],
     [c("created", ["2026-10-01", "2026-10-31"], "last month", field_stated=True)], [], False),
    ("F09", "h002", "IT policy for remote work", ["it", "policy", "remote", "work"], [], [], [], [], False),
]

H001 = [
    ("H01", "exact_filenames_paths", "src/parser.py", [], [], ["src/parser.py"], [], [], False),
    ("H02", "exact_filenames_paths", "C:\\data\\report_2024.csv", [], [], ["C:\\data\\report_2024.csv"], [], [], False),
    ("H03", "exact_filenames_paths", "README.md", [], [], ["README.md"], [], [], False),
    ("H04", "exact_filenames_paths", "Makefile.v2", [], [], ["Makefile.v2"], [], [], False),
    ("H05", "exact_filenames_paths", ".env.local", [], [], [".env.local"], [], [], False),
    ("H06", "multiword_filenames_paths", "C:\\Users\\Alice Smith\\Documents\\Project Proposal.docx", [], [],
     ["C:\\Users\\Alice Smith\\Documents\\Project Proposal.docx"], [], [], False),
    ("H07", "multiword_filenames_paths", "D:\\Work Projects\\Q3 Financial Review.xlsx", [], [],
     ["D:\\Work Projects\\Q3 Financial Review.xlsx"], [], [], False),
    ("H08", "multiword_filenames_paths", "Machine Learning Final Exam Solutions.pdf", [], [],
     ["Machine Learning Final Exam Solutions.pdf"], [], [], False),
    ("H09", "multiword_filenames_paths", "Lecture 01 - Intro to AI.pdf", [], [], ["Lecture 01 - Intro to AI.pdf"], [], [], False),
    ("H10", "multiword_filenames_paths", "papers/deep learning/attention is all you need.pdf", [], [],
     ["papers/deep learning/attention is all you need.pdf"], [], [], False),
    # A query that is only a quoted filename names a file: identity, no phrase, no topic (owner review
    # 2026-12-02, D-007 amendment, QUERY_ARCHITECTURE §8; eval/data/gold/review_log.md).
    ("H11", "multiword_filenames_paths", "\"Annual Budget 2024 Draft.xlsx\"", [], [],
     ["Annual Budget 2024 Draft.xlsx"], [], [], False),
    ("H12", "short_topical_keywords", "gradient descent", ["gradient", "descent"], [], [], [], [], False),
    ("H13", "short_topical_keywords", "b-tree indexing algorithms", ["b-tree", "indexing", "algorithms"], [], [], [], [], False),
    ("H14", "short_topical_keywords", "Kubernetes", ["kubernetes"], [], [], [], [], False),
    ("H15", "short_topical_keywords", "RISC-V pipeline architecture", ["risc-v", "pipeline", "architecture"], [], [], [], [], False),
    ("H16", "short_topical_keywords", "quickselect average runtime", ["quickselect", "average", "runtime"], [], [], [], [], False),
    ("H17", "conversational_narrative", "Can you show me where I wrote about database sharding?", ["database", "sharding"],
     [], [], [], [], False),
    ("H18", "conversational_narrative", "Find the paper discussing how transformer models scale with compute",
     ["paper", "transformer", "models", "scale", "compute"], [], [], [], [], False),
    ("H19", "conversational_narrative", "I need to find the document explaining how virtual memory paging works",
     ["virtual", "memory", "paging", "works"], [], [], [], [], False),
    # "last summer" is vague: no window is invented (D-010).
    ("H20", "conversational_narrative", "Where did I save the notes about my internship project last summer?",
     ["internship", "project", "summer"], [], [], [], [], False),
    ("H21", "conversational_narrative", "Could you please help me locate that summary about raft consensus?",
     ["summary", "raft", "consensus"], [], [], [], [], False),
    ("H22", "conversational_narrative", "Look for the file that has explanations of backpropagation through time",
     ["explanations", "backpropagation", "time"], [], [], [], [], False),
    ("H23", "natural_language_directories", "find notes on docker inside my devops folder", ["docker"], [], [],
     [c("folder", "devops", "inside my devops folder")], [], False),
    ("H24", "natural_language_directories", "search for resume in career documents directory", ["resume"], [], [],
     [c("folder", "career documents", "in career documents directory")], [], False),
    ("H25", "natural_language_directories", "budget spreadsheets under financial records folder", ["budget"], [], [],
     [c("type", SHEET, "spreadsheets", "descriptive"),
      c("folder", "financial records", "under financial records folder")], [], False),
    ("H26", "natural_language_directories", "find scripts in the folder utility_tools", ["scripts"], [], [],
     [c("folder", "utility_tools", "in the folder utility_tools")], [], False),
    ("H27", "natural_language_directories", "meeting transcripts inside team syncs directory", ["meeting", "transcripts"],
     [], [], [c("folder", "team syncs", "inside team syncs directory")], [], False),
    ("H28", "file_type_restrictions", "only spreadsheets about employee salaries", ["employee", "salaries"], [], [],
     [c("type", SHEET, "only spreadsheets", "descriptive", "restrictive")], [], False),
    ("H29", "file_type_restrictions", "presentation slides about system design", ["system", "design"], [], [],
     [c("type", SLIDES, "presentation slides", "descriptive")], [], False),
    ("H30", "file_type_restrictions", "PDFs discussing neural networks", ["neural", "networks"], [], [],
     [c("type", PDF, "PDFs")], [], False),
    ("H31", "file_type_restrictions", "Find my notes about dynamic programming, I think they were text files",
     ["dynamic", "programming"], [], [], [c("type", TEXT, "text files", restrictiveness="hedged")], [], False),
    ("H32", "file_type_restrictions", "maybe a Word document about compiler optimization", ["compiler", "optimization"],
     [], [], [c("type", WORD, "Word document", restrictiveness="hedged")], [], False),
    ("H33", "file_type_restrictions", "find notes on PDF formatting and rendering", ["pdf", "formatting", "rendering"],
     [], [], [], [a("PDF", "type=pdf")], False),
    ("H34", "quoted_phrases_repeated", "find documents with \"zero-shot learning\"", ["zero-shot", "learning"],
     ["zero-shot learning"], [], [], [], False),
    ("H35", "quoted_phrases_repeated", "file containing \"epoch\" and \"learning rate\"", ["epoch", "learning", "rate"],
     ["epoch", "learning rate"], [], [], [], False),
    ("H36", "quoted_phrases_repeated", "guide containing \"concurrency\" and \"concurrency\"", ["guide"],
     ["concurrency"], [], [], [], False),
    ("H37", "quoted_phrases_repeated", "find python scripts containing \"import torch.nn as nn\"", ["import", "torch", "nn"],
     ["import torch.nn as nn"], [], [c("type", PY, "python scripts")], [], False),
    ("H38", "date_time_references", "Python scripts modified yesterday", [], [], [],
     [c("type", PY, "Python scripts"), c("modified", ["2026-09-11", "2026-09-11"], "yesterday", field_stated=True)],
     [], False),
    ("H39", "date_time_references", "notes modified this month about linear algebra", ["linear", "algebra"], [], [],
     [c("modified", ["2026-09-01", "2026-09-12"], "this month", field_stated=True)], [], False),
    ("H40", "date_time_references", "invoices modified last week", ["invoices"], [], [],
     [c("modified", ["2026-08-31", "2026-09-06"], "last week", field_stated=True)], [], False),
    ("H41", "date_time_references", "physics lab notes from last semester", ["physics", "lab", "semester"], [], [], [], [], False),
    ("H42", "date_time_references", "drafts I wrote a while ago on cryptography", ["drafts", "cryptography"], [], [], [], [], False),
    ("H43", "file_size_recency", "PDFs larger than 10MB", [], [], [],
     [c("type", PDF, "PDFs"), c("size", {"op": ">", "bytes": mb(10)}, "larger than 10MB")], [], False),
    ("H44", "file_size_recency", "text files smaller than 50KB", [], [], [],
     [c("type", TEXT, "text files"), c("size", {"op": "<", "bytes": 50 * 1024}, "smaller than 50KB")], [], False),
    ("H45", "file_size_recency", "large PDFs about machine learning", ["machine", "learning"], [], [],
     [c("type", PDF, "PDFs"), c("size", None, "large", "vague", vague="large")], [], False),
    ("H46", "file_size_recency", "show recently modified files", [], [], [],
     [c("modified", None, "recently", "vague", vague="recently", field_stated=True)], [], False),
    ("H47", "topic_resembling_metadata", "document explaining docx file format specification",
     ["docx", "format", "specification"], [], [], [], [a("docx", "type=word")], False),
    ("H48", "topic_resembling_metadata", "notes on mp4 video compression standards",
     ["mp4", "video", "compression", "standards"], [], [], [], [a("mp4", "type=mp4")], False),
    ("H49", "topic_resembling_metadata", "history of 2024 presidential election",
     ["history", "2024", "presidential", "election"], [], [], [], [a("2024", "created=2024")], False),
    ("H50", "topic_resembling_metadata", "financial forecast for year 2025", ["financial", "forecast", "year", "2025"],
     [], [], [], [a("year 2025", "created=2025")], False),
    ("H51", "topic_resembling_metadata", "lecture slides discussing model parameter size",
     ["lecture", "model", "parameter", "size"], [], [], [c("type", SLIDES, "slides", "descriptive")], [], False),
    ("H52", "genuinely_ambiguous", "draft", ["draft"], [], [], [], [], False),
    ("H53", "genuinely_ambiguous", "final version", ["final", "version"], [], [], [], [], False),
    ("H54", "genuinely_ambiguous", "meeting notes", ["meeting"], [], [], [], [], False),
    ("H55", "genuinely_ambiguous", "...", [], [], [], [], [], False),
    ("H56", "adversarial_pairs", "Word document about PDF parsing", ["pdf", "parsing"], [], [],
     [c("type", WORD, "Word document")], [a("PDF", "type=pdf", "topic of the document")], False),
    ("H57", "adversarial_pairs", "PDF about Word document templates", ["word", "document", "templates"], [], [],
     [c("type", PDF, "PDF")], [a("Word document", "type=word", "topic of the PDF")], False),
    ("H58", "adversarial_pairs", "notes about folder structure", ["folder", "structure"], [], [], [], [], False),
    ("H59", "adversarial_pairs", "notes about caching in folder structure", ["caching", "folder", "structure"],
     [], [], [], [], False),
    ("H60", "adversarial_pairs", "research paper on large language models",
     ["research", "paper", "large", "language", "models"], [], [], [], [], False),
]


def records():
    for rows, reference in ((H002, H002_TIME), (H001, H001_TIME)):
        for qid, category, query, topic, quoted, identity, constraints, ambiguities, clarify in rows:
            yield {"query_id": qid, "query": query, "split": "dev", "stratum": "failure_bank", "category": category,
                   "reference_time": reference, "topic_tokens": topic, "quoted_phrases": quoted,
                   "identity": identity, "constraints": constraints, "ambiguities": ambiguities,
                   "clarification_expected": clarify, "out_of_scope": False}


if __name__ == "__main__":
    out = Path(__file__).with_name("failure_bank.jsonl")
    lines = [json.dumps(r, ensure_ascii=False) for r in records()]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(lines)} records -> {out}")
