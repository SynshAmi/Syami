"""Gold-plan drafting aid for S3a milestone 4 (eval/LABELLING_GUIDE.md).

Drafts one gold record per generated query from (a) what the generation request
told the model the user remembers (the target's real type, folder, dates) and
(b) the query's own words. Every draft is provisional until the owner's
review; uncertain or consequential cases are flagged with reasons.

This is evaluation tooling only. It must never be used as, or copied into, a
planner: gold drafting precedes planner rule work (D-042).
"""
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
import json
from pathlib import Path
import random
import re
from typing import Any

from syami_eval.corpus import REFERENCE_TIME, plan_corpus

REF_DAY = REFERENCE_TIME.date()
PREVIOUS_WEEK = ["2026-11-16", "2026-11-22"]  # Monday-Sunday before the Thursday reference
TRAILING_WEEK = ["2026-11-19", "2026-11-26"]
THIS_WEEK = ["2026-11-23", "2026-11-26"]
MARCH = ["2026-03-01", "2026-03-31"]

FAMILY = {"pdf": [".pdf"], "word": [".docx", ".doc"], "presentation": [".pptx", ".ppt"],
          "text": [".txt"], "markdown": [".md"]}
DOC_FAMILY = {"pdf": "pdf", "docx": "word", "pptx": "presentation", "txt": "text", "md": "markdown"}
TYPE_MENTIONS = [  # (regex, family, interpretation); longest first
    (r"word (?:documents?|docs?|files?)", "word", "explicit"), (r"docx|\.doc\b", "word", "explicit"),
    (r"powerpoint|pptx?", "presentation", "explicit"),
    (r"slide ?decks?|slides|decks?|presentations?", "presentation", "descriptive"),  # singular "slide" is content
    (r"text files?|txt", "text", "explicit"), (r"markdown(?: files?)?|md files?", "markdown", "explicit"),
    (r"pdfs?", "pdf", "explicit"), (r"(?<=in )word|(?<=as )word|(?<=a )word\b(?! embeddings)", "word", "explicit"),
]
OPERATOR = re.compile(r"\b(type|ext):\.?(pdf|docx?|pptx?|txt|md|markdown)\b", re.I)
FOLDER_OPERATOR = re.compile(r"\b(?:folder|in):(\"[^\"]+\"|\S+)", re.I)
FOREIGN_OPERATOR = re.compile(r"\b(filetype|file|kind|before|after|name|date):\S+", re.I)
HEDGE = re.compile(r"\b(i think|think it was|maybe|perhaps|probably|might|i guess|not sure|could be|pretty sure|"
                   r"i believe|possibly|was it)\b", re.I)
RESTRICT = re.compile(r"\b(only|just|strictly)\b", re.I)
NEGATION = re.compile(r"\b(not|without|except)\b", re.I)
FIELD_CREATED = re.compile(r"\b(created|made|wrote|written|started)\b", re.I)
FIELD_MODIFIED = re.compile(r"\b(modified|edited|changed|updated|saved)\b", re.I)
VAGUE_TIME = re.compile(r"(?<!least )\b(recent(?:ly)?|latest|newest|a while ago|over a year ago|months? ago|years? ago|"
                        r"few days ago|some time ago)\b", re.I)
TOPIC_FORMAT_WORD = {"word_embeddings": ("word", "embeddings"), "pdf_parsing": ("pdf", "parsing"),
                     "presentation_skills": ("presentation", "skills"),
                     "text_classification": ("text", "classification"), "markdown_syntax": ("markdown", "syntax")}
RECENCY = re.compile(r"(?<!least )\b(recent(?:ly)?|latest|newest)\b", re.I)
SCAFFOLD = re.compile(r"\b(?:where|when|what) (?:did|do|have) i (?:write|wrote|written|put|save|saved|mention|mentioned|"
                      r"note|noted)(?: down| about)?\b|\bin it\b", re.I)
PROXY_WINDOW = ("date field unstated: clarification drafted by comparing the topic's documents by created vs "
                "modified date, not by D-009's top-10 test (confirm with a retrieval run)")
PROXY_VAGUE = ("date field unstated with vague recency: the contract does not define when a no-window reading "
               "is material (D-010); drafted as a clarification")
GENERIC = set("""a an the of on in to for and or with my me i is was it its that this these those from about any
some find where what which how do does did can could you show get look looking search need want open
file files document documents doc docs notes note thing stuff one ones there here please help i'm im
had have has be been were are am at by as into our we your so like also then than just only""".split())


@dataclass
class GoldRecord:
    query_id: str
    model: str
    request_id: str
    query: str
    split: str
    target: str
    stratum: str
    requested_stratum: str
    reference_time: str
    topic_tokens: list[str]
    quoted_phrases: list[str]
    identity: list[str]
    constraints: list[dict[str, Any]]
    ambiguities: list[dict[str, Any]]
    clarification_expected: bool
    out_of_scope: bool
    warnings: list[str] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)
    duplicate_of: str | None = None
    provisional: list[str] = field(default_factory=list)  # not gold until resolved; kept out of gated metrics


def _enforcement(restrictiveness: str) -> str:
    return {"restrictive": "hard", "plain": "strict_preferred", "hedged": "soft"}[restrictiveness]


def _period(stamp: str, window: list[str]) -> bool:
    day = date.fromisoformat(stamp[:10])
    return date.fromisoformat(window[0]) <= day <= date.fromisoformat(window[1])


_TOPIC_DOCS: dict[str, list] = {}


def _topic_docs(topic: str) -> list:
    if not _TOPIC_DOCS:
        for d in plan_corpus():
            _TOPIC_DOCS.setdefault(d.topic, []).append(d)
    return _TOPIC_DOCS[topic]


def _readings_differ(target, window: list[str]) -> bool:
    """Draft-only stand-in for D-009/D-011: do the created and modified readings select different documents?

    The contract compares the readings' top-10 result membership, which needs a retrieval run. The draft
    compares the target topic's documents inside the window by each date; such records are provisional.
    """
    docs = _topic_docs(target.topic)
    return {d.doc_id for d in docs if _period(d.created, window)} != \
        {d.doc_id for d in docs if _period(d.modified, window)}


def draft(query: str, request: dict, target, model: str, split: str) -> GoldRecord:
    q = query.strip()
    low = q.lower()
    consumed: list[tuple[int, int]] = []
    reasons: list[str] = []
    warnings: list[str] = []
    constraints: list[dict[str, Any]] = []
    ambiguities: list[dict[str, Any]] = []
    stratum = request["stratum"]

    # Quoted phrases and identity.
    quoted = re.findall(r'"([^"]+)"', q) + re.findall(r"(?<![\w])'([^']+)'(?![\w])", q)
    for match in re.finditer(r'"[^"]+"|(?<![\w])\'[^\']+\'(?![\w])', q):
        consumed.append(match.span())
    identity = []
    cue_name = (request.get("file") or {}).get("filename")
    if cue_name and cue_name.lower() in low:
        start = low.index(cue_name.lower())
        identity.append(q[start:start + len(cue_name)])  # the whole filename, spaces included
        consumed.append((start, start + len(cue_name)))
    for match in re.finditer(r"\b[\w\-]+\.(?:pdf|docx?|pptx?|txt|md)\b", q, re.I):
        if not any(a <= match.start() < b for a, b in consumed):
            identity.append(match.group(0))
            consumed.append(match.span())
    for match in SCAFFOLD.finditer(low):
        consumed.append(match.span())  # "where did i write": request wording, not topic

    # Unsupported operators stay literal text (D-008).
    literal: list[tuple[int, int]] = []  # never read as constraints, but their words stay topic
    for match in FOREIGN_OPERATOR.finditer(q):
        warnings.append(f"unsupported operator '{match.group(0)}' kept as text")
        reasons.append("unsupported operator: contract keeps it as literal text (no constraint)")
        literal.append(match.span())

    hedged = bool(HEDGE.search(q))
    topic_pair = TOPIC_FORMAT_WORD.get(target.topic)

    # Type operators.
    for match in OPERATOR.finditer(q):
        family = {"pdf": "pdf", "doc": "word", "docx": "word", "ppt": "presentation", "pptx": "presentation",
                  "txt": "text", "md": "markdown", "markdown": "markdown"}[match.group(2).lower()]
        constraints.append({"field": "type", "value": FAMILY[family], "span": match.group(0),
                            "interpretation": "explicit", "restrictiveness": "restrictive", "enforcement": "hard"})
        consumed.append(match.span())

    # Type words.
    taken: list[tuple[int, int]] = []
    for pattern, family, interpretation in TYPE_MENTIONS:
        for match in re.finditer(rf"\b(?:{pattern})\b", low):
            span = match.span()
            if any(a <= span[0] < b or a < span[1] <= b for a, b in taken + consumed + literal):
                continue
            taken.append(span)
            word = match.group(0)
            after = low[span[1]:span[1] + 20].split()
            before = low[max(0, span[0] - 25):span[0]]
            if topic_pair and word.startswith(topic_pair[0]) and after[:1] == [topic_pair[1]]:
                ambiguities.append({"span": word, "readings": ["topic", f"type={family}"], "chosen": "topic",
                                    "reason": "part of the topic name"})
                continue
            topic_family = topic_pair[0] if topic_pair else None
            container_frame = re.search(r"\b(a|an|the|as|in|only|just|maybe|probably|guess|saved|written)\s*$",
                                        before.strip() + " ") or \
                re.match(r"\s*(files?|documents?|docs?|version|copy)\b", low[span[1]:span[1] + 12]) or \
                re.search(r"\b(files?|documents?|docs?)$", word)  # "text file": the span names the container
            if topic_family == family and not container_frame:
                ambiguities.append({"span": word, "readings": ["topic", f"type={family}"], "chosen": "topic",
                                    "reason": f"subject of a {target.topic_name} document"})
                reasons.append(f"ambiguous: '{word}' read as topic")
                continue
            if target.topic == "presentation_skills" and family == "presentation" and word.startswith("presentation"):
                ambiguities.append({"span": word, "readings": ["topic", "type=presentation"], "chosen": "topic",
                                    "reason": "part of the topic name"})
                continue
            if re.search(r"\b(not|without|except)\b[\w\s]{0,12}$", before):
                warnings.append(f"negated type '{word}' kept as text (negation unsupported, D-008)")
                reasons.append("negation: no constraint; words stay topic")
                continue
            after_text = low[span[1]:span[1] + 8]
            restrictiveness = "restrictive" if (RESTRICT.search(before[-15:]) or RESTRICT.match(after_text.strip())) \
                else ("hedged" if hedged else "plain")
            if restrictiveness == "restrictive" and hedged:
                reasons.append("both restrictive and hedged wording")
            constraints.append({"field": "type", "value": FAMILY[family], "span": q[span[0]:span[1]],
                                "interpretation": interpretation, "restrictiveness": restrictiveness,
                                "enforcement": _enforcement(restrictiveness)})
            consumed.append(span)
            if family != DOC_FAMILY[target.format]:
                reasons.append(f"type '{word}' differs from the target's real type ({target.format})")

    merged: list[dict[str, Any]] = []
    for c in constraints:
        same = next((m for m in merged if m["field"] == "type" == c["field"] and m["value"] == c["value"]), None)
        if same is None:
            merged.append(c)
            continue
        same["span"] = f"{same['span']} {c['span']}"
        if c["interpretation"] == "explicit":
            same["interpretation"] = "explicit"
        rank = {"restrictive": 0, "hedged": 1, "plain": 2}
        if rank[c["restrictiveness"]] < rank[same["restrictiveness"]]:
            same["restrictiveness"] = c["restrictiveness"]
            same["enforcement"] = _enforcement(c["restrictiveness"])
    constraints = merged
    if topic_pair and re.search(rf"\b{topic_pair[0]}\s+{topic_pair[1]}\b", low) and \
            not any(a["span"].startswith(topic_pair[0]) for a in ambiguities):
        ambiguities.append({"span": topic_pair[0], "readings": ["topic", f"type={topic_pair[0]}"], "chosen": "topic",
                            "reason": "part of the topic name"})

    families = {tuple(c["value"]) for c in constraints if c["field"] == "type"}
    if len(families) > 1:
        reasons.append("several different file types stated")

    # Dates.
    windows = [
        (r"\b(?:in the last week|in the past week|past week|last 7 days|last seven days)\b", TRAILING_WEEK),
        (r"\b(?:earlier this week|this week)\b", THIS_WEEK),
        (r"\blast week\b", PREVIOUS_WEEK),
        (r"\b(?:in )?march(?: this year| 2026)?\b", MARCH),
    ]
    for pattern, window in windows:
        match = re.search(pattern, low)
        if not match or any(a <= match.start() < b for a, b in consumed):
            continue
        consumed.append(match.span())
        if FIELD_MODIFIED.search(low):
            field_name, field_given = "modified", True
        elif FIELD_CREATED.search(low):
            field_name, field_given = "created", True
        else:
            field_name, field_given = "created", False
        restrictiveness = "restrictive" if RESTRICT.search(low[max(0, match.start() - 15):match.start()]) \
            else ("hedged" if hedged and not constraints else "plain")
        constraints.append({"field": field_name, "value": window, "span": q[match.start():match.end()],
                            "interpretation": "explicit", "restrictiveness": restrictiveness,
                            "enforcement": _enforcement(restrictiveness), "field_stated": field_given})
        break
    vague = VAGUE_TIME.search(low)
    if vague:
        reasons.append(f"vague time '{vague.group(0)}': no window (D-010)")
    recency = RECENCY.search(low)
    fixed_recent = bool(re.search(r"\b(recent|latest|newest) (files?|documents?|stuff)\b", low)) and not identity
    if recency and not any(c["field"] in ("created", "modified") for c in constraints):
        field_given = bool(FIELD_MODIFIED.search(low) or FIELD_CREATED.search(low))
        constraints.append({"field": "modified" if FIELD_MODIFIED.search(low) else "created", "value": None,
                            "vague": recency.group(0), "span": q[recency.start():recency.end()],
                            "interpretation": "vague", "restrictiveness": "plain", "enforcement": "soft",
                            "field_stated": field_given})
        consumed.append(recency.span())
        reasons.append("vague recency: soft recency signal, no window (D-010)")

    clarification = fixed_recent
    provisional: list[str] = []
    for c in constraints:
        if c["field"] in ("created", "modified") and not c.get("field_stated"):
            if c["value"] is None:
                clarification = True
                provisional.append(PROXY_VAGUE)
            else:
                clarification = clarification or _readings_differ(target, c["value"])
                provisional.append(PROXY_WINDOW)
    if clarification:
        reasons.append("clarification expected (created vs modified)")

    # Folders.
    folder_name = target.folder.split("/")[-1].lower()
    for match in FOLDER_OPERATOR.finditer(q):
        constraints.append({"field": "folder", "value": match.group(1).strip('"'), "span": match.group(0),
                            "interpretation": "explicit", "restrictiveness": "restrictive", "enforcement": "hard"})
        consumed.append(match.span())
    framed = re.search(rf"\b(?:in|inside|under|from)\s+(?:the\s+|my\s+)?{re.escape(folder_name)}(?:\s+(?:folder|directory))?\b"
                       rf"|\b{re.escape(folder_name)}\s+(?:folder|directory)\b", low)
    if framed and not any(c["field"] == "folder" for c in constraints):
        restrictiveness = "restrictive" if RESTRICT.search(low[max(0, framed.start() - 15):framed.start()]) else "plain"
        constraints.append({"field": "folder", "value": folder_name, "span": q[framed.start():framed.end()],
                            "interpretation": "explicit", "restrictiveness": restrictiveness,
                            "enforcement": _enforcement(restrictiveness)})
        consumed.append(framed.span())

    # Topic tokens: content words outside consumed spans.
    kept = []
    for match in re.finditer(r"[a-z0-9][a-z0-9+\-']*", low):
        if any(a <= match.start() < b for a, b in consumed):
            continue
        token = match.group(0).strip("'")
        if token in GENERIC or (HEDGE.search(token) and len(token) < 8) or token in {"think", "guess", "maybe", "perhaps", "probably"}:
            continue
        if re.fullmatch(r"(created|made|modified|edited|changed|updated|saved|wrote|written|ago)", token):
            continue
        if token in ("recently", "recent") and not low[max(0, match.start() - 6):match.start()].endswith("least "):
            continue
        kept.append(token)
    if not kept and quoted and not identity:  # QUERY_ARCHITECTURE section 8: quotes form the topic text
        kept = [w for phrase in quoted for w in re.findall(r"[a-z0-9][a-z0-9+\-']*", phrase.lower()) if w not in GENERIC]

    out_of_scope = stratum == "out_of_scope" or bool(NEGATION.search(low) and warnings)
    if stratum == "out_of_scope":
        reasons.append("out-of-scope probe (negation or typo)")
    if any(c["enforcement"] == "hard" for c in constraints):
        reasons.append("hard constraint (excludes files)")
    if len(q.split()) == 1 and not identity:
        reasons.append("single-word query")

    realised = stratum
    if stratum == "clarification_needed" and any(c.get("field_stated") for c in constraints) or \
            (stratum == "clarification_needed" and FIELD_MODIFIED.search(low)):
        realised = "temporal"
        reasons.append("requested clarification_needed, but the query names the date field: reassigned to temporal")
    if stratum == "temporal" and clarification and not any(c.get("field_stated") for c in constraints):
        realised = "clarification_needed"
        reasons.append("requested temporal, but the query leaves the date field unstated and the readings differ: "
                       "reassigned to clarification_needed")
    if stratum == "explicit_restrictive" and FOREIGN_OPERATOR.search(q) and not constraints:
        realised = "out_of_scope"
        reasons.append("reassigned explicit_restrictive -> out_of_scope (unsupported operator)")

    return GoldRecord(
        query_id=f"{model}-{request['request_id']}", model=model, request_id=request["request_id"], query=q,
        split=split, target=target.doc_id, stratum=realised, requested_stratum=stratum,
        reference_time=REFERENCE_TIME.isoformat(), topic_tokens=kept, quoted_phrases=quoted,
        identity=identity, constraints=constraints, ambiguities=ambiguities,
        clarification_expected=clarification, out_of_scope=out_of_scope, warnings=warnings,
        review_reasons=sorted(set(reasons)), provisional=provisional,
    )


DISPUTED_PREFIXES = ("type '", "several different", "both restrictive", "unsupported operator", "requested ",
                     "reassigned", "ambiguous: 'markdown'", "single-word")


def draft_all(pack_dir: Path, generated_dir: Path) -> list[GoldRecord]:
    requests = {}
    for path in sorted(pack_dir.glob("batch_*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            requests[item["request_id"]] = item
    index = {i["request_id"]: i for i in json.loads((pack_dir / "requests_index.json").read_text(encoding="utf-8"))}
    docs = {d.doc_id: d for d in plan_corpus()}
    records, seen = [], {}
    for path in sorted(generated_dir.glob("*_batch_*.jsonl")):
        model = path.name.split("_batch_")[0]
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            rid = item["request_id"]
            record = draft(item["query"], requests[rid], docs[index[rid]["target"]], model, index[rid]["split"])
            key = (rid, re.sub(r"\s+", " ", record.query.lower()))
            if key in seen:
                record.duplicate_of = seen[key]  # identical text from the other model: not counted twice
            else:
                seen[key] = record.query_id
            records.append(record)
    return records


def review_sample(records: list[GoldRecord], fraction: float = 0.2, seed: int = 11) -> tuple[list[GoldRecord], list[GoldRecord]]:
    """(disputed cases, stratified sample of at least `fraction` of the rest per stratum and model)."""
    rng = random.Random(seed)
    live = [r for r in records if r.duplicate_of is None]
    disputed = [r for r in live if any(reason.startswith(DISPUTED_PREFIXES) for reason in r.review_reasons)]
    disputed_ids = {r.query_id for r in disputed}
    groups: dict[tuple[str, str], list[GoldRecord]] = defaultdict(list)
    for r in live:
        if r.query_id not in disputed_ids:
            groups[(r.requested_stratum, r.model)].append(r)
    sample = []
    for key in sorted(groups):
        members = groups[key]
        sample.extend(rng.sample(members, max(1, -(-len(members) * int(fraction * 100) // 100))))
    return disputed, sample


def _plan_text(r: GoldRecord) -> str:
    parts = []
    for c in r.constraints:
        if c["value"] is None:
            value = f"recent ('{c['vague']}', no window)"
        else:
            value = ",".join(c["value"]) if isinstance(c["value"], list) else c["value"]
        parts.append(f"{c['field']}={value} ({c['enforcement']})")
    plan = "; ".join(parts) or "no constraints"
    if r.ambiguities:
        plan += "; ambiguous: " + ", ".join(a["span"] for a in r.ambiguities)
    if r.clarification_expected:
        plan += "; ask created/modified"
    if r.identity:
        plan += f"; identity: {', '.join(r.identity)}"
    if r.quoted_phrases:
        plan += "; quotes: " + ", ".join(f'"{p}"' for p in r.quoted_phrases)
    return plan + f"; topic: {' '.join(r.topic_tokens) or '(none)'}"


def write_outputs(records: list[GoldRecord], out_dir: Path, verdicts: dict[str, dict] | None = None) -> dict[str, Any]:
    """Write gold_drafts.jsonl and review_sample.md; `verdicts` (query_id -> verdict, reason) fills the last column."""
    verdicts = verdicts or {}
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "gold_drafts.jsonl", "w", encoding="utf-8") as handle:
        for r in records:
            handle.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")
    disputed, sample = review_sample(records)
    shown = {r.query_id for r in disputed + sample}
    corrected = [r for r in records if r.query_id in verdicts and r.query_id not in shown and r.duplicate_of is None]
    lines = ["# Gold-plan review (S3a milestone 4)", "",
             "Drafts are provisional. Mark each row `ok` or describe the fix in the last column.",
             "Not frozen: the split hash is recorded only after this review is approved.",
             "Verdicts come from `review_verdicts.json`: `owner` marks the owner's decisions; `rule` marks records "
             "corrected by a labelling-guide rule, pending the owner's confirmation.", ""]
    for title, rows in (("Part A: disputed and consequential cases (please review all)", disputed),
                        ("Part B: stratified 20 % sample", sample),
                        ("Part C: corrected records outside Parts A and B", corrected)):
        lines += [f"## {title}", "", "| id | stratum | query | drafted plan | reasons | verdict |", "|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda x: (x.requested_stratum, x.query_id)):
            stratum = r.stratum if r.stratum == r.requested_stratum else f"{r.requested_stratum} → {r.stratum}"
            query = r.query.replace("|", "\\|")
            v = verdicts.get(r.query_id)
            verdict = f"**{v['verdict']}** ({v['source']}): {v['reason']}" if v else ""
            if r.provisional:
                verdict = f"**PROVISIONAL** ({'; '.join(r.provisional)}) {verdict}".strip()
            lines.append(f"| {r.query_id} | {stratum} | {query} | {_plan_text(r).replace('|', '/')} | "
                         f"{'; '.join(r.review_reasons)} | {verdict} |")
        lines.append("")
    (out_dir / "review_sample.md").write_text("\n".join(lines), encoding="utf-8")
    return {"records": len(records), "duplicates": sum(1 for r in records if r.duplicate_of),
            "disputed": len(disputed), "sample": len(sample), "corrected_outside": len(corrected),
            "provisional": sum(1 for r in records if r.provisional and r.duplicate_of is None)}
