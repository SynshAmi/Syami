# Syami — Query Understanding & Preparation Architecture

> **Document status (added 2026-11-30): supporting research, non-binding.**
> Binding behaviour is defined in [QUERY_ARCHITECTURE.md](../QUERY_ARCHITECTURE.md); decisions and evidence are recorded in [results.md](../results.md). The report's original text below is unchanged. It was renamed from `Syami — Query Understanding & Preparation Architecture.md`.
>
> **Where the binding decisions differ from this report:**
>
> | Report position | Binding decision | Record |
> |---|---|---|
> | An explicit cue in a file frame ("PDFs from last week") becomes a hard filter | Hard only for restrictive wording or operators; plain explicit mentions are strict-preferred. Every-explicit-cue-hard is evaluated as an alternative. | D-005, E3 |
> | `lexical_text` goes to SQLite FTS5 | Lexical engine is undecided: LanceDB FTS (provisional) vs SQLite FTS5 | P-002, E6 |
> | Relative dates apply to modified time | Dates default to created time; created vs modified is compared internally and clarified when results differ | D-011 |
> | "Slides" is a soft boost | "Slides"/"presentation" is a descriptive cue: strict-preferred `{.ppt, .pptx}`, hard only with restrictive wording | D-004, D-012 |
> | Ambiguity may be rendered as an optional refinement chip | Ask before searching when interpretations materially change top-10 membership | D-009 |
> | A hard constraint whose value is not indexed is demoted to soft with a warning | Hard constraints are never relaxed; zero results lead to an offered, opt-in broader search | D-014 |
> | `dense_text` vs original query listed as an open question | Planner topic is the provisional default; compared in E5 | P-001, E5 |
> | Recruit 5–10 people for task-based queries | LLM-generated queries from two models plus a handwritten slice | D-025 |
> | `file_id`, `folder_id` | These identifiers do not exist; documents use `documents.id`, and folders are path segments | — |
> | `dateparser` for temporal expressions | Not adopted; a tested grammar covers the agreed phrase set | D-027 |
>
> **Agreements:** immutable spans, the policy gate, tiers instead of model confidence, plan logging, degraded-plan fail-safe, deterministic-first with any model adjudicator gated by evidence (D-024), and the contract invariants in §4.

Nov 28, 2026 · @Suryansh

## Summary

**Recommendation:** a hybrid planner, shipped deterministic-first. A span-based rule annotator and a strict policy gate go in now. A local-model adjudicator is added later, only for ambiguous spans, and only if a measured experiment shows it retrieves better files without adding harmful filters.

- **Root cause of today's failures:** the planner maps keywords to filters before deciding each word's *role*. Fix that with immutable spans, segmentation, and a scope test (does this word modify the file or the topic?).
- **The safety mechanism is the gate, not the interpreter.** Only explicit, index-validated cues become hard filters. Descriptive cues become soft boosts. Ambiguous words stay in the topic text and are listed as unresolved.
- **Confidence is expressed as discrete evidence tiers**, not model-reported probabilities, which research shows are overconfident.
- **Evaluation scores retrieved files, not just plans:** harmful-filter rate and nDCG@10 per query stratum, against a no-planner baseline and an oracle plan.
- **Open:** no peer-reviewed evidence yet shows a small local LLM beating rules on file-search query scope. Experiments E1–E3 (section 7) answer that cheaply.

**Labels used in this doc:** a sentence with a linked source states an *established finding*. "Recommendation" marks a design choice made here. "Hypothesis" and "estimate" mark claims still to be measured.

## 1. Problem definition

The query-understanding layer turns one raw string into one immutable, typed **QueryPlan**. The plan says what the user explicitly constrained, what they are asking about, and what is still ambiguous. It decides nothing about which files win. Retrieval and ranking consume the plan; they never re-parse the raw string.

### Responsibilities and boundaries

| Concern | Query layer owns | Not owned (and who owns it) |
| --- | --- | --- |
| Raw input | Store the original string byte-for-byte, plus a normalized copy (Unicode NFC, whitespace collapse, smart-quote folding) | Spell-correction that changes words (deferred; would be a soft signal at most) |
| Tokens and spans | Tokenize once; every later annotation is a span over this token list, never an edit of the text | Chunking and document tokenization (indexer) |
| Explicit syntax | Paired quotes, `ext:pdf`, `-term`, `in:"C:\Projects"`, `after:2026-01-01` | Executing them (retrieval) |
| Constraint detection | Propose candidate constraints (type, time, location) with evidence span, cue type and confidence | Deciding whether a candidate is safe to apply as a filter — the **policy gate** in the same layer decides; retrieval only obeys |
| Topic text | The text sent to BM25/FTS5 and to the embedder, with reserved spans removed only when a constraint was accepted | Embedding the text, scoring, fusion (retrieval) |
| Ambiguity | Record every unresolved reading, with the default chosen and why | Asking the user (presentation layer may render a chip such as "Only PDFs?") |
| Sort intent | Detect explicit sort requests ("newest first", "sorted by date") | Ordering results (ranking) |
| Validation | Schema checks, value checks against the index (does that folder exist? any `.pptx` indexed?) | Index freshness, lifecycle (SQLite) |

The policy gate belongs here because the error it prevents — a wrong hard filter — is invisible downstream. Retrieval cannot recover a file the filter already excluded.

### Diagnosis of the current planner failures

All four failures share one root cause: the planner matches keywords to constraints without first deciding each word's *role* in the query. The IR literature calls this role assignment *query tagging*: labelling each query term with a category that matches the backend's schema ([Li, Wang & Acero, SIGIR 2009](https://doi.org/10.1145/1571941.1572039)). Deciding which words form one unit is *query segmentation* ([Bergsma & Wang, EMNLP-CoNLL 2007](https://aclanthology.org/D07-1086/)).

| Query | What went wrong | Missing step |
| --- | --- | --- |
| presentation slides about system design | Text corrupted, most likely by deleting matched substrings from a mutable string | Annotate immutable spans; derive topic text last |
| word embeddings tutorial | `word` fired a DOCX rule although it heads the noun phrase "word embeddings" | Segmentation and role assignment before constraint mapping |
| latest research on transformers | `latest` read as file recency, though it modifies "research" | Scope test: does the temporal word modify the *file* or the *topic*? |
| it's Suryansh's report | `'` treated as a quote delimiter | Quote detection that requires paired delimiters at word boundaries |

### Why time and type still matter

Dropping recency and type handling is not the fix. In Microsoft's Stuff I've Seen desktop-search study, users treated time and people as important retrieval cues ([Dumais et al., SIGIR 2003](https://doi.org/10.1145/860435.860451)). In later talks, Dumais reported that sorting by date was by far the most used sort order, even among users whose default was best-match ranking ([Dumais, HCIR 2008 slides](https://www.microsoft.com/en-us/research/uploads/prod/2015/04/Thinking-Outside-of-the-Search-Box.pdf)). The goal is to support these intents when the user expresses them, not to guess them from ambiguous wording.

## 2. Candidate architectures

All three candidates can be built locally, and all three share the same front (tokenizer, explicit-syntax parser) and the same back (validator, policy gate). They differ only in who assigns roles to ambiguous words: rules, a local LLM, or rules first with a narrowly scoped model for flagged spans.

### A. Deterministic span annotator

**Components.** (1) A tokenizer that keeps character offsets and treats `'` inside a word as part of the word. (2) An explicit-syntax parser for paired quotes and operators (`ext:`, `in:`, `before:`, `-term`); Windows users already know this pattern from Advanced Query Syntax, with operators such as `kind:presentations` and `modified:last week` ([Microsoft AQS reference](https://learn.microsoft.com/en-us/windows/win32/lwef/-search-2x-wds-aqsreference)). (3) Lexicon matchers for type, time and location cues, each tagged with a *cue strength* (explicit extension, type noun, ambiguous word). (4) A temporal tagger. Rule-based temporal taggers are a proven approach: HeidelTime achieved the top extraction F-score in TempEval-2 ([Strötgen & Gertz, SemEval 2010](https://aclanthology.org/S10-1071/)), and SUTime is likewise deterministic and rule-based ([Chang & Manning, LREC 2012](https://aclanthology.org/L12-1122/)). In Python, `dateparser` handles relative dates and exposes `PREFER_DATES_FROM`, `RELATIVE_BASE` and `STRICT_PARSING` settings ([docs](https://dateparser.readthedocs.io/en/stable/settings.html)). (5) Scope rules that decide whether a cue modifies the *file* or the *topic*. (6) The policy gate.

**Strengths.** Fully deterministic, so every plan is reproducible and unit-testable. No model files and no extra memory. Every decision traces to a rule and a span.

**Failure modes.** Coverage: paraphrases such as "the deck I made for the investor meeting" need rules nobody wrote. Rules interact; each new rule can break an old case, which is why a regression suite (section 5) matters more here than for any other option. Note that TempEval-style taggers find and normalize time expressions; they do not decide whether the expression constrains the file, the topic, or neither. That scope decision is the hard part, and no off-the-shelf tagger does it.

### B. Local-LLM structured extraction

**Components.** A small instruction-tuned model served in-process or through llama.cpp, prompted with the plan schema and few-shot examples, decoding under a grammar. llama.cpp converts a subset of JSON Schema to its GBNF grammar format ([llama.cpp grammars README](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)). Outlines implements regex- and CFG-guided generation with little overhead per token ([Willard & Louf, arXiv 2023](https://arxiv.org/abs/2307.09702)). Output then goes through the same validator and policy gate.

**Strengths.** Handles paraphrase and context without hand-written rules. This is the pattern behind LangChain's self-query retriever, where an LLM writes a structured query with metadata filters from the natural-language query ([LangChain docs](https://python.langchain.com/docs/how_to/self_query)).

**Failure modes.** A grammar guarantees the JSON is *well-formed*, not that it is *right*: a valid `{"file_type": "docx"}` for "word embeddings tutorial" passes any schema. The self-query pattern is built to *produce* filters, which is the opposite bias from Syami's conservative-filtering principle. Model confidence is a weak gate: LLMs asked to state their confidence tend to be overconfident, and sampling-consistency methods do better ([Xiong et al., ICLR 2024](https://arxiv.org/abs/2306.13063)). Output can also change with model version, quantization or sampling settings, which breaks reproducibility unless decoding is greedy and the model file is pinned.

### C. Hybrid: rules first, model only for flagged spans

**Components.** Approach A runs on every query. When it meets an ambiguous cue ("latest", "word", "slides" with no other evidence), it marks the span `unresolved` and records the competing readings. An optional adjudicator then answers a *closed* question per flagged span, for example "In this query, does `latest` restrict file dates? (yes / no / unclear)". The answer is constrained to an enum, so the model can neither invent spans nor add constraints. The adjudicator can be a local LLM using choice-constrained decoding (Outlines supports a `choice` generator), or a small encoder classifier trained on Syami's own annotated queries.

**Strengths.** The model only touches ambiguous spans; explicit and unambiguous queries never pay its latency or variance. The model cannot introduce a constraint that has no lexical cue. And it can be switched off with no loss of correctness, only coverage.

**Failure modes.** Two moving parts and two sets of tests. If the rules fail to *flag* an ambiguous span, the model never sees it, so rule recall on ambiguity bounds the system.

### Comparison

|  | A. Deterministic | B. Local LLM | C. Hybrid |
| --- | --- | --- | --- |
| Harmful-filter risk | Low if the gate is conservative; errors are systematic and fixable | Highest; schema-valid wrong filters | Low; model limited to closed choices on cue spans |
| Paraphrase coverage | Weakest | Strongest (hypothesis for small models) | Between A and B |
| Reproducibility | Exact | Only with pinned model and greedy decoding | Exact for unflagged queries |
| Privacy | Fully local, no model | Local if model runs in-process; query text sits in model memory only | Same as B, for flagged queries only |
| Implementation cost | Low to medium; ongoing rule upkeep | Medium; model packaging, prompt and schema upkeep | Highest of the three, but each part is small |
| Added latency per query (estimate, not measured) | Sub-millisecond to a few ms | Hundreds of ms to seconds on CPU for a 0.5–4B model generating \~50–150 tokens | \~0 for unflagged; a single short constrained answer for flagged |
| Added memory (estimate) | Negligible | Roughly 0.5–3 GB for a quantized 0.5–4B model | Same as B when enabled; a small encoder is far smaller |

The latency and memory rows are order-of-magnitude estimates from typical quantized model sizes. They must be measured on Syami's target hardware before any decision (section 5).

**Not proposed as defaults.** *LLM query expansion* (Query2doc, HyDE) generates pseudo-documents to enrich the query. Query2doc reports 3–15% BM25 gains on MS-MARCO and TREC DL ([Wang, Yang & Wei, EMNLP 2023](https://aclanthology.org/2023.emnlp-main.585/)), and HyDE reports strong zero-shot dense retrieval ([Gao et al., ACL 2023](https://aclanthology.org/2023.acl-long.99/)). Both results used large hosted models on web-scale benchmarks, and both *add* words the user never typed. That conflicts with meaning preservation, so expansion stays an ablation, not part of the plan. *Learned taggers* (CRFs, GLiNER-style span models) are well established for query tagging ([Li et al., SIGIR 2009](https://doi.org/10.1145/1571941.1572039); [Zaratiana et al., NAACL 2024](https://aclanthology.org/2024.naacl-long.300/)), but they need labelled queries that Syami does not yet have. The evaluation set from section 5 is what would make them viable.

## 3. Recommended architecture

**Recommendation: build C (hybrid), but ship it as A first.** Build the deterministic annotator and policy gate now. Define the adjudicator as an interface that returns `unresolved` by default, and enable a model behind it only if the section 5 experiment shows it improves retrieval without increasing harmful filters. This is a recommendation, not an established finding. Its rationale: the expensive failure (a wrong hard filter) is controlled by the gate, not by the interpreter, and the gate is identical across all three options. So the cheapest interpreter that passes the gate's tests is the right starting point, and a model is added only for the residue the tests show it fixes.

&#91;embedded content: query-preparation pipeline · 10 stages, 1 gate\]

Stages 1–6 run on every query. Stage 7 is dashed because it starts disabled. Whatever runs before it, only stage 8 can turn a cue into a hard filter.

### Stages

1. **Capture.** Store `raw` exactly. Derive `normalized` (Unicode NFC, smart quotes folded to ASCII, whitespace collapsed). Record `reference_time` and time zone so relative dates are reproducible in tests.
2. **Tokenize with offsets.** Every later stage annotates `[start, end)` spans over this token list; no stage edits text. This alone removes the corrupted-topic failure.
3. **Explicit syntax.** A double quote opens a phrase only if it is balanced. A single quote counts as a delimiter only at a word boundary *and* when balanced (`'system design'`); inside a word (`it's`, `Suryansh's`) it is part of the token. Unbalanced quotes are treated as literal characters with a warning. Operators (`ext:`, `in:`, `after:`, `before:`, `-term`) become explicit constraints.
4. **Segmentation.** Group content words into candidate phrases. Use a small multiword lexicon plus *corpus evidence from the user's own index*: if the bigram "word embeddings" occurs in indexed text (an FTS5 phrase count), treat it as one topical unit. Bergsma & Wang used corpus-count features of this kind for query segmentation; using the local index as the corpus is a hypothesis to test.
5. **Cue detection.** Find candidate constraint cues and give each a tier:
   - **Tier 1, explicit:** operator syntax; extension tokens (`pdf`, `.docx`, `pptx`); a format or app name in a file frame ("PDFs", "PowerPoint files", "Word documents"); an absolute or relative date in a file frame ("files from last week", "modified in March"); a folder that exists in SQLite, in a location frame ("in Downloads").
   - **Tier 2, descriptive:** type nouns that suggest but do not fix a format ("slides", "deck", "presentation", "spreadsheet", "paper"); recency words attached to a file noun ("my latest slides", "recent files").
   - **Tier 3, ambiguous:** words that are type or time cues only in some readings ("word" alone, "document", "report", "notes", "latest" or "new" attached to a topical noun, a bare year).
6. **Scope resolution.** For each cue, decide whether it modifies the *file* or the *topic*. File frames are possessives ("my"), file nouns ("files", "docs"), and verbs of creation or editing ("I wrote", "modified"). Topic frames are "on/about X" complements and noun phrases with a topical head ("research", "tutorial", "paper on"). A cue whose scope is unclear stays Tier 3.
7. **Adjudication (optional, off by default).** Each Tier 3 span may go to the adjudicator as a closed question with a fixed enum answer. The answer may move a span between `topic`, `soft` and `unresolved`. It may never create a Tier 1 constraint.
8. **Policy gate.** A constraint becomes *hard* only if it is Tier 1, its value validates against the index (the folder exists; that file type is indexed; the date range is well-formed), and no other cue contradicts it. Tier 2 becomes a *soft* signal. Tier 3 stays topic text and is listed under `ambiguities`.
9. **Topic derivation.** Topic text is the token list minus spans consumed by *accepted hard* constraints and their frame words ("files", "from"). Soft and ambiguous spans stay in the topic text, so their meaning is never lost.
10. **Validate and emit.** Schema-validate the plan. On any exception or failed check, emit a *degraded* plan: topic text equals the normalized query, no constraints, and `degraded: true`. This fails safe: no filter, nothing hidden.

### Confidence handling

Use discrete evidence tiers, not floating-point confidence. Tiers are auditable (each one names a rule and a span) and testable. Verbalized LLM confidence is a poor substitute, since models tend to report high confidence regardless ([Xiong et al., ICLR 2024](https://arxiv.org/abs/2306.13063)). There is precedent for scoring candidate interpretations and discarding ones below a threshold: Sarkas et al. score structured annotations of web queries with a generative model and use a dynamic threshold to drop misinterpretations ([SIGMOD 2010](https://doi.org/10.1145/1807167.1807251)). If a learned adjudicator is added later, calibrate its scores on held-out Syami queries before using any threshold.

### Plan schema

```json
{
  "schema_version": 1,
  "planner_version": "qp-0.3.0",
  "raw": "...",
  "normalized": "...",
  "reference_time": "2026-11-28T14:54:00+05:30",
  "tokens": [{"i": 0, "text": "...", "start": 0, "end": 4}],
  "topic": {
    "lexical_text": "...",
    "dense_text": "...",
    "phrases": [{"text": "...", "span": [0, 2], "source": "quote | segment"}],
    "excluded_terms": []
  },
  "constraints": [{
    "field": "file_type | modified | created | location",
    "op": "in | between | under",
    "value": "...",
    "strength": "hard | soft",
    "evidence": {"span": [0, 1], "tier": 1, "rule": "ext_token", "source": "syntax | rule | adjudicator"}
  }],
  "sort": null,
  "ambiguities": [{
    "span": [0, 1], "text": "...",
    "readings": ["topic", "file_type=docx"],
    "chosen": "topic",
    "reason": "tier3_no_file_frame"
  }],
  "warnings": [],
  "degraded": false
}
```

### Example plans (abridged)

**"word embeddings tutorial"**: "word" is Tier 3 (no file frame) and "word embeddings" is a corpus phrase. No constraint.

```json
{"topic": {"lexical_text": "word embeddings tutorial", "phrases": [{"text": "word embeddings", "source": "segment"}]},
 "constraints": [],
 "ambiguities": [{"text": "word", "readings": ["topic", "file_type=docx"], "chosen": "topic", "reason": "tier3_in_phrase"}]}
```

**"latest research on transformers"**: "latest" modifies "research", a topical head. It stays in the topic text; no recency filter or sort.

```json
{"topic": {"lexical_text": "latest research on transformers"},
 "constraints": [], "sort": null,
 "ambiguities": [{"text": "latest", "readings": ["topic", "sort=modified_desc"], "chosen": "topic", "reason": "modifies_topical_head"}]}
```

**"presentation slides about system design"**: "presentation slides" is a Tier 2 type cue, so it becomes a *soft* boost. It is not a hard filter, because slides are often exported as PDF.

```json
{"topic": {"lexical_text": "presentation slides about system design", "phrases": [{"text": "system design", "source": "segment"}]},
 "constraints": [{"field": "file_type", "op": "in", "value": ["pptx"], "strength": "soft", "evidence": {"tier": 2, "rule": "type_noun_head"}}]}
```

**"pdfs from last week about reciprocal rank fusion"**: two Tier 1 cues in file frames, both validated. Both become hard, and their spans leave the topic text.

```json
{"topic": {"lexical_text": "reciprocal rank fusion"},
 "constraints": [
   {"field": "file_type", "op": "in", "value": ["pdf"], "strength": "hard", "evidence": {"tier": 1, "rule": "format_plural"}},
   {"field": "modified", "op": "between", "value": ["2026-11-16", "2026-11-22"], "strength": "hard", "evidence": {"tier": 1, "rule": "relative_date_file_frame"}}]}
```

**"it's Suryansh's 'system design' report"**: apostrophes inside words stay in tokens; the balanced single quotes form a phrase. "report" is Tier 3.

```json
{"topic": {"lexical_text": "it's Suryansh's system design report", "phrases": [{"text": "system design", "source": "quote"}]},
 "constraints": [],
 "ambiguities": [{"text": "report", "readings": ["topic", "file_type=docx|pdf"], "chosen": "topic"}]}
```

"Last week" is shown as the previous Monday-to-Sunday calendar week. Whether it should mean that or the trailing 7 days is a product decision; pin it in tests either way.

## 4. Downstream contract

Retrieval receives one `QueryPlan` and obeys it literally. It never re-reads `raw`, never adds a filter, and never drops a hard constraint silently. Every plan field falls into exactly one of four classes, and each class has one fixed retrieval behaviour.

| Plan field | Class | Retrieval behaviour |
| --- | --- | --- |
| `constraints[strength=hard]` | Hard constraint | Restrict the candidate set *before* scoring. A file that fails it can never appear. |
| `constraints[strength=soft]` | Soft signal | Adjust the score of candidates that already matched the topic; never remove a candidate. |
| `topic.lexical_text`, `topic.phrases`, `excluded_terms` | Topic text | `lexical_text` goes to SQLite FTS5 (BM25), with phrases as phrase queries and excluded terms as `NOT`. `dense_text` goes to `all-MiniLM-L6-v2`. |
| `ambiguities` | Unresolved | No effect on filtering or scoring by default. The presentation layer may offer a one-tap refinement ("Only Word documents?"). |
| `sort` | Hard if explicit, else absent | An explicit sort replaces rank order. A soft recency signal is a bounded boost, not a sort. |

### Hard constraints

This is the same split search engines make between scoring and filtering: in Elasticsearch, a clause in *filter context* answers yes or no and does not affect the score ([Elasticsearch docs](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-filter-context)). For vector search, apply the filter *before* the nearest-neighbour search. In LanceDB, pre-filtering applies the `where(...)` condition before the vector search; post-filtering runs the vector search first and filters afterwards, so it can return fewer than `limit` rows ([LanceDB filtering docs](https://docs.lancedb.com/search/filtering)). Set `prefilter=True` explicitly rather than relying on a default.

SQLite stays authoritative. Two options for executing hard filters, to settle by measurement:

- **Denormalize** `file_type`, `modified_at` and `folder_id` onto LanceDB chunk rows, refreshed by the same lifecycle job that writes chunks. Fast filters; needs a consistency check against SQLite.
- **Resolve in SQLite first**, then pass `file_id IN (...)` to LanceDB. Always consistent; may be slow when the ID set is large.

### Soft signals

Apply soft signals *after* fusion of the lexical and dense lists, as a bounded multiplier or additive term capped so that a soft match cannot outrank a much better topical match. Reciprocal Rank Fusion, which Syami already plans to use, combines rankings without training and outperformed Condorcet fusion and individual learned rankers in TREC experiments ([Cormack, Clarke & Büttcher, SIGIR 2009](https://doi.org/10.1145/1571941.1572114)). The boost size is a parameter to tune on the evaluation set, not a constant to guess.

### Uncertain, unsupported or empty

| Situation | Behaviour |
| --- | --- |
| Constraint on a field Syami does not index (author, page count) | The gate demotes it to topic text and adds `warning: unsupported_field`. Retrieval never sees it as a constraint. |
| Hard constraint value not in the index (no `.pptx` files indexed) | The gate demotes it to soft and adds a warning, so the user is told rather than shown an empty list. |
| Hard constraints match zero files | Return zero results plus `relaxation_available: true`. If relaxed results are shown, they go in a separate, labelled group ("No PDFs from last week; 6 matches in other types"), never mixed in silently. |
| Plan is `degraded` | Run topic-only search and mark the response as degraded for logging. |

### Invariants (each one is a contract test)

- Retrieval output, given the same plan and index snapshot, is deterministic.
- Every result satisfies every hard constraint.
- Removing all soft signals changes only order, never membership.
- Every response logs the plan alongside the result list, so evaluation can attribute errors to planning or to retrieval.

## 5. Evaluation plan

The experiment holds retrieval fixed and swaps only the planner, then scores each planner twice: on its plans against gold plans, and on the files it actually retrieves against graded relevance judgments. The primary safety metric is the rate of harmful hard constraints. The primary quality metric is retrieval effectiveness per query stratum. Plan accuracy is reported but never used alone.

### Collections

- **Synthetic pseudo-desktop (shareable, used in CI).** Follow Kim & Croft's method of building a reusable collection that has the properties of a real desktop and validating it against real queries ([CIKM 2009](https://doi.org/10.1145/1645953.1646117)). Use public PDF, DOCX, PPTX, TXT and Markdown files across 20–30 topics. Plant *collisions* on purpose: a word-embeddings tutorial as both PDF and DOCX; transformer papers with spread-out modification dates; system-design slides as both PPTX and an exported PDF; a file whose title contains "latest". Set file timestamps deliberately so date filters have known answers.
- **Owner collection (private, local only).** Run the same harness on a real Windows profile. Results and judgments never leave the machine; only aggregate metrics are recorded.

### Query set

Aim for 300–500 queries, split once into dev (rule writing) and a frozen test set. Rules overfit dev queries quickly, so the test set must never be read while writing rules.

- **Task-based natural queries.** Recruit 5–10 people, show each a file, and later ask them to find it in their own words. This follows the task-based PIM evaluation approach of [Elsweiler & Ruthven (SIGIR 2007)](https://doi.org/10.1145/1277741.1277748), and it produces the short, underspecified queries real users write.
- **Failure bank.** Every planner bug ever found, including the four in section 1. These must pass forever.
- **Contrast pairs.** Minimal pairs that differ only in role: "word embeddings tutorial" vs "Word documents about embeddings"; "latest research on transformers" vs "my latest files on transformers".
- **Strata.** Tag every query as explicit-constraint, descriptive-constraint, ambiguous, or pure-topical, and report every metric per stratum.

### Annotation rules

1. Annotate what the user *said*, not what is likely. A hard constraint goes in the gold plan only when two annotators independently mark it as explicit.
2. For an ambiguous query, annotators mark every plausible reading, and votes give a distribution over readings. This mirrors NTCIR Temporalia-2, which asked systems for a probability distribution over temporal intent classes rather than a single label ([Joho et al., NTCIR-12](https://research.nii.ac.jp/ntcir/workshop/OnlineProceedings12/pdf/ntcir/OVERVIEW/01-NTCIR12-OV-TEMPORALIA-JohoH.pdf)).
3. Gold hard constraints for an ambiguous query are the *intersection* of its readings (the conservative set). Relevance is judged per reading and averaged with the vote weights.
4. Relevance is graded 0/1/2 per query–file pair, pooled from the top 20 of every system under test plus the known-item target.
5. Double-annotate at least 20% of queries, report Cohen's kappa on constraint labels, resolve disagreements in a logged adjudication pass, and version the guidelines.

### Metrics

| Metric | Level | Definition | Why it matters |
| --- | --- | --- | --- |
| Harmful constraint rate | Plan | Share of queries whose plan has a hard constraint absent from the gold hard set | Primary safety metric |
| Excluded-relevant rate | Retrieval | Share of queries where a gold-relevant file is removed by the plan's hard filters | Measures harm in files, not labels |
| Missed explicit constraint rate | Plan | Share of queries missing a gold hard constraint | Cost of being too conservative |
| Hard-constraint precision and recall | Plan | Exact field + value match | Diagnostic |
| Topic token recall | Plan | Share of gold topic tokens present in `lexical_text` | Meaning preservation |
| Ambiguity flag recall | Plan | Share of gold-ambiguous spans listed under `ambiguities` | Bounds what the adjudicator can fix |
| nDCG@10 | Retrieval | Graded gain, discounted by rank ([Järvelin & Kekäläinen, TOIS 2002](https://doi.org/10.1145/582415.582418)) | Primary quality metric |
| Recall@50 | Retrieval | Share of relevant files in the top 50 | Wrong filters show up here first |
| MRR, Success@1 and @5 | Retrieval | Rank of the known-item target | Re-finding is the main desktop task |
| Planning latency p50 and p95 | Resource | Wall time per plan, cold and warm, 5+ repeats | User-visible cost |
| Peak memory, model load time, disk footprint | Resource | Measured on the target Windows machine, CPU-only and with GPU if present | Local-first budget |

Use a paired randomization or bootstrap test over queries for significance. Smucker, Allan & Carterette found little practical difference between randomization, bootstrap and t tests on TREC runs, and found Wilcoxon and sign tests weaker and prone to false detections ([CIKM 2007](https://doi.org/10.1145/1321440.1321528)).

### Baselines and ablations

| Run | Purpose |
| --- | --- |
| B0: no planner (normalized query straight to hybrid retrieval) | The floor any planner must beat; it has zero harmful filters by construction |
| B1: current planner | Measures how much the rewrite fixes |
| A: deterministic annotator + gate | Candidate |
| B: local LLM + grammar + gate, two model sizes, greedy decoding | Candidate |
| C: A + LLM adjudicator; C′: A + small classifier adjudicator, if data allows | Candidate |
| Oracle: gold plan | Upper bound; the gap to it attributes errors to planning vs retrieval |

Ablations: gate off (apply LLM constraints raw, to measure what the gate prevents); soft signals off; corpus-phrase segmentation off; `dense_text` = original query vs derived topic text; local Query2doc-style expansion on; LanceDB pre-filter vs post-filter.

### Acceptance criteria (proposed thresholds; set the final ones before running)

- Harmful constraint rate ≤ 1% on test, and 0 on the failure bank.
- Excluded-relevant rate ≤ 1%.
- Topic token recall ≥ 99%.
- nDCG@10 no worse than B0 on any stratum beyond its 95% confidence interval, and better on the explicit-constraint stratum.
- A model-based option (B, C or C′) is adopted over A only if it improves nDCG@10 or Recall@50 on the descriptive or ambiguous strata with p < 0.05, does not raise the harmful constraint rate, and stays within a latency and memory budget fixed in advance (for example, p95 added latency ≤ 300 ms and ≤ 1.5 GB extra RAM; these are product choices, not findings).

### Regression testing

- **Golden plan tests.** Parametrized pytest cases loaded from a JSONL file: query → expected constraints and ambiguities. Assert on those fields, not the full JSON, so harmless schema growth does not break tests.
- **Contrast-pair tests**, run as pairs.
- **Property tests** (Hypothesis): random quotes and apostrophes never crash the planner; topic tokens are always a subset of raw tokens; every plan validates; the same input always gives the same plan.
- **Retrieval regression in CI** on the synthetic collection: fail the build if the harmful constraint rate rises or nDCG@10 drops beyond a set tolerance.
- **Model pinning.** For any model run, record the model file hash, quantization, prompt version and decoding settings with every result.

## 6. Implementation roadmap

Phase 1 can start now: it does not depend on the LLM decision or on ranking being finished. It does depend on Phase 0, because without a working topic-only baseline (B0) nothing can be measured.

&#91;embedded content: implementation roadmap · 5 phases, 1 adoption decision\]

The model decision sits at Phase 3 and nowhere earlier. Phases 0–2 deliver a safe, testable planner whatever that decision turns out to be.

### Prerequisites and dependencies

- **End-to-end topic search (B0):** SQLite FTS5 and LanceDB retrieval fused with RRF, returning file-level results. Every metric in section 5 depends on this.
- **Filterable metadata** (`file_type`, `modified_at`, `folder_id`) reachable at query time, by one of the two options in section 4.
- **Plan logging:** the plan and result list written locally for each query, opt-in and rotated, since it contains query text.
- **Synthetic collection v0** with about 100 judged queries, enough for Phase 1 development; grow it to the full set in Phase 3.

### Risks

| Risk | Mitigation |
| --- | --- |
| Rules overfit the dev queries | Frozen test split; rules are written against dev only |
| Scope rules grow hard to maintain | Every rule has an id and at least one test. If rule count keeps rising without metric gains, move to a learned tagger trained on the annotated set |
| Synthetic collection is unrepresentative | Re-run the harness on the owner collection before any adoption decision, as Kim & Croft validated generated queries against real ones |
| Soft-boost weights overfit a small set | Keep to one or two parameters; report confidence intervals |
| Local LLM packaging on Windows (CPU instruction sets, GPU drivers, multi-GB downloads) | Confine to Phase 3; run the model in a separate process so failures fall back to A |

### Deferred until the evidence exists

- LLM query expansion (Query2doc, HyDE): adds unsaid words; ablation only.
- Spelling correction: changes words; soft signal at most, and only after it is evaluated.
- Person and author constraints: need indexed metadata Syami does not have yet.
- Conversational refinement ("only the PDFs"): needs a session model; the `ambiguities` field already prepares for it.
- Any cloud inference.

## 7. Evidence and open questions

The evidence firmly supports the *components* of the design: query tagging, rule-based temporal tagging, filter-vs-score separation, pre-filtering, rank fusion, and desktop-search evaluation methods. It does **not** yet tell us whether a small local LLM interprets file-search queries better than rules. I found no peer-reviewed evaluation of sub-4B local models on query scope disambiguation for desktop search. The LLM self-query pattern is documented in framework guides, not evaluated in papers. That gap is why the recommendation defers the model decision to a measured experiment.

### Strongest supporting sources

| Claim used in this design | Source | Type |
| --- | --- | --- |
| Query tagging maps query terms to backend schema categories | Li, Wang & Acero, SIGIR 2009 | Peer-reviewed |
| Interpretations can be scored and low-likelihood ones discarded by threshold | Sarkas, Paparizos & Tsaparas, SIGMOD 2010 | Peer-reviewed |
| Query segmentation is learnable from corpus-derived features | Bergsma & Wang, EMNLP-CoNLL 2007 | Peer-reviewed |
| Rule-based temporal taggers perform at the state of the art for extraction | Strötgen & Gertz, SemEval 2010; Chang & Manning, LREC 2012 | Peer-reviewed |
| Temporal intent can be modelled as a distribution over classes | Joho et al., NTCIR-12 Temporalia-2 overview | Peer-reviewed evaluation campaign |
| Time is a key re-finding cue on the desktop | Dumais et al., SIGIR 2003 | Peer-reviewed |
| Date was the most used sort order in Stuff I've Seen | Dumais, HCIR 2008 talk slides | Talk slides, not peer-reviewed |
| Verbalized LLM confidence is overconfident | Xiong et al., ICLR 2024 | Peer-reviewed |
| Grammar-constrained decoding is practical with low overhead | Willard & Louf, arXiv 2023 | Preprint |
| Filters are yes/no and do not affect score | Elasticsearch reference | Vendor documentation |
| Pre-filtering vs post-filtering semantics in LanceDB | LanceDB filtering docs | Vendor documentation |
| RRF beats individual systems and Condorcet fusion | Cormack, Clarke & Büttcher, SIGIR 2009 | Peer-reviewed (short paper) |
| Reusable pseudo-desktop collections are a valid test bed | Kim & Croft, CIKM 2009 | Peer-reviewed |
| Task-based re-finding evaluation | Elsweiler & Ruthven, SIGIR 2007 | Peer-reviewed |
| Randomization, bootstrap and t tests agree; Wilcoxon and sign tests are weaker | Smucker, Allan & Carterette, CIKM 2007 | Peer-reviewed |

### Open questions

1. How often do real Syami queries contain any constraint cue? Stuff I've Seen reported short queries and few advanced operators. If cues are rare, a model's possible benefit is small, whatever its accuracy.
2. Does corpus evidence from the user's own index reliably separate "word embeddings" from "Word document"? This is untested.
3. Can a 0.5–4B local model beat scope rules on contrast pairs? No source answers this for file search.
4. What are real latency and memory costs on the target Windows hardware?
5. Should `dense_text` be the original query or the derived topic text? Short frame words may shift MiniLM embeddings in either direction.
6. Which timestamp does "files from last week" mean: modified, created, or opened? And does "last week" mean the calendar week or the trailing 7 days?
7. How should a "slides" boost treat slide decks exported to PDF, which are slides in every sense except extension?
8. Do users find a separate group of relaxed results helpful after a zero-result filter, or confusing?

### Experiments to run before committing

| # | Experiment | Answers | Cost |
| --- | --- | --- | --- |
| E1 | Cue-frequency audit on the task-based query set | Q1; sizes the possible benefit of any model | Low |
| E2 | Rules vs local LLM on 100 contrast pairs, plan-level only | Q3, cheaply, before full retrieval evaluation | Low |
| E3 | Resource profiling of two model sizes on the target PC | Q4 | Low |
| E4 | Corpus-phrase segmentation on/off | Q2 | Medium |
| E5 | `dense_text` = original query vs topic text | Q5 | Medium |
| E6 | Gate on/off for model planners | How much harm the gate prevents | Medium |
| E7 | Full A / B / C comparison against acceptance criteria | The adoption decision | High |

Run E1–E3 first. If E1 shows cues are rare, or E2 shows no gain on contrast pairs, skip the model work in E7 and stay with A.

## References

Each entry's title, authors and venue were checked against its publisher or index page (ACL Anthology, ACM DOI, arXiv, vendor docs) during this research. Peer-reviewed work is listed first, then preprints, evaluation campaigns, talks and documentation.

| Title | Authors | Venue, date | Type |
| --- | --- | --- | --- |
| [Extracting Structured Information from User Queries with Semi-Supervised Conditional Random Fields](https://doi.org/10.1145/1571941.1572039) | Xiao Li, Ye-Yi Wang, Alex Acero | SIGIR 2009, pp. 572–579 | Peer-reviewed |
| [Structured Annotations of Web Queries](https://doi.org/10.1145/1807167.1807251) | Nikos Sarkas, Stelios Paparizos, Panayiotis Tsaparas | SIGMOD 2010, pp. 771–782 | Peer-reviewed |
| [Learning Noun Phrase Query Segmentation](https://aclanthology.org/D07-1086/) | Shane Bergsma, Qin Iris Wang | EMNLP-CoNLL 2007, pp. 819–826 | Peer-reviewed |
| [HeidelTime: High Quality Rule-Based Extraction and Normalization of Temporal Expressions](https://aclanthology.org/S10-1071/) | Jannik Strötgen, Michael Gertz | SemEval 2010, pp. 321–324 | Peer-reviewed |
| [SUTime: A Library for Recognizing and Normalizing Time Expressions](https://aclanthology.org/L12-1122/) | Angel X. Chang, Christopher D. Manning | LREC 2012, pp. 3735–3740 | Peer-reviewed |
| [Survey of Temporal Information Retrieval and Related Applications](https://doi.org/10.1145/2619088) | Ricardo Campos, Gaël Dias, Alípio M. Jorge, Adam Jatowt | ACM Computing Surveys 47(2), 2014 | Peer-reviewed survey |
| [Stuff I've Seen: A System for Personal Information Retrieval and Re-Use](https://doi.org/10.1145/860435.860451) | Susan Dumais, Edward Cutrell, JJ Cadiz, Gavin Jancke, Raman Sarin, Daniel C. Robbins | SIGIR 2003, pp. 72–79 | Peer-reviewed |
| [Retrieval Experiments Using Pseudo-Desktop Collections](https://doi.org/10.1145/1645953.1646117) | Jinyoung Kim, W. Bruce Croft | CIKM 2009, pp. 1297–1306 | Peer-reviewed |
| [Towards Task-Based Personal Information Management Evaluations](https://doi.org/10.1145/1277741.1277748) | David Elsweiler, Ian Ruthven | SIGIR 2007, pp. 23–30 | Peer-reviewed |
| [Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods](https://doi.org/10.1145/1571941.1572114) | Gordon V. Cormack, Charles L. A. Clarke, Stefan Büttcher | SIGIR 2009, pp. 758–759 | Peer-reviewed (short paper) |
| [Cumulated Gain-Based Evaluation of IR Techniques](https://doi.org/10.1145/582415.582418) | Kalervo Järvelin, Jaana Kekäläinen | ACM TOIS 20(4), 2002 | Peer-reviewed |
| [A Comparison of Statistical Significance Tests for Information Retrieval Evaluation](https://doi.org/10.1145/1321440.1321528) | Mark D. Smucker, James Allan, Ben Carterette | CIKM 2007, pp. 623–632 | Peer-reviewed |
| [Can LLMs Express Their Uncertainty? An Empirical Evaluation of Confidence Elicitation in LLMs](https://arxiv.org/abs/2306.13063) | Miao Xiong et al. | ICLR 2024 | Peer-reviewed |
| [GLiNER: Generalist Model for Named Entity Recognition using Bidirectional Transformer](https://aclanthology.org/2024.naacl-long.300/) | Urchade Zaratiana, Nadi Tomeh, Pierre Holat, Thierry Charnois | NAACL 2024, pp. 5364–5376 | Peer-reviewed |
| [Query2doc: Query Expansion with Large Language Models](https://aclanthology.org/2023.emnlp-main.585/) | Liang Wang, Nan Yang, Furu Wei | EMNLP 2023, pp. 9414–9423 | Peer-reviewed |
| [Precise Zero-Shot Dense Retrieval without Relevance Labels (HyDE)](https://aclanthology.org/2023.acl-long.99/) | Luyu Gao, Xueguang Ma, Jimmy Lin, Jamie Callan | ACL 2023, pp. 1762–1777 | Peer-reviewed |
| [Efficient Guided Generation for Large Language Models](https://arxiv.org/abs/2307.09702) | Brandon T. Willard, Rémi Louf | arXiv, July 2023 | Preprint |
| [Overview of NTCIR-12 Temporal Information Access (Temporalia-2) Task](https://research.nii.ac.jp/ntcir/workshop/OnlineProceedings12/pdf/ntcir/OVERVIEW/01-NTCIR12-OV-TEMPORALIA-JohoH.pdf) | Hideo Joho, Adam Jatowt, Roi Blanco, Haitao Yu, et al. | NTCIR-12, 2016 | Evaluation campaign overview |
| [Thinking Outside of the Search Box](https://www.microsoft.com/en-us/research/uploads/prod/2015/04/Thinking-Outside-of-the-Search-Box.pdf) | Susan Dumais | HCIR 2008 talk | Talk slides |
| [Advanced Query Syntax](https://learn.microsoft.com/en-us/windows/win32/lwef/-search-2x-wds-aqsreference) | Microsoft | Microsoft Learn | Documentation |
| [Query and filter context](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-filter-context) | Elastic | Elasticsearch reference | Documentation |
| [Metadata Filtering in LanceDB](https://docs.lancedb.com/search/filtering) | LanceDB | LanceDB docs | Documentation |
| [GBNF Guide](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md) | ggml-org | llama.cpp repository | Documentation |
| [dateparser settings](https://dateparser.readthedocs.io/en/stable/settings.html) | Scrapinghub / dateparser maintainers | Read the Docs | Documentation |
| [How to do "self-querying" retrieval](https://python.langchain.com/docs/how_to/self_query) | LangChain | LangChain docs | Documentation |
