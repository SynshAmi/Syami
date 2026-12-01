# Gold-plan labelling guide (S3a, D-042)

Gold plans record **what the query says**, not what the system does. Rules follow [QUERY_ARCHITECTURE.md](../docs/QUERY_ARCHITECTURE.md) and the decisions it cites. Label without looking at any planner's output.

## Process

1. The implementer drafts gold plans for every generated query **before** writing or tuning planner rules. The drafts are frozen with the dev/test split, and the split hash is recorded in results.md.
2. The owner reviews a stratified sample of at least 20 %. Unclear or disputed cases are resolved together and logged in `eval/data/gold/review_log.md` (query id, issue, resolution). A corrected pattern is applied to every query with that pattern.
3. Test-split gold plans are not changed after freezing, except for logged corrections of clear errors made before any test scoring.

## Record format (one JSON object per line)

```json
{
  "query_id": "chatgpt-R0042",
  "query": "only pdfs about kalman filters from last week",
  "split": "dev",
  "target": "t06_d07",
  "stratum": "explicit_restrictive",
  "tags": ["temporal"],
  "reference_time": "2026-11-26T12:00:00+05:30",
  "topic_tokens": ["kalman", "filters"],
  "quoted_phrases": [],
  "identity": [],
  "constraints": [
    {"field": "type", "value": [".pdf"], "span": "only pdfs",
     "interpretation": "explicit", "restrictiveness": "restrictive", "enforcement": "hard"},
    {"field": "created", "value": ["2026-11-16", "2026-11-22"], "span": "from last week",
     "interpretation": "explicit", "restrictiveness": "plain", "enforcement": "strict_preferred"}
  ],
  "ambiguities": [],
  "clarification_expected": false,
  "out_of_scope": false,
  "notes": ""
}
```

## Field rules

- **topic_tokens:** the content words a correct plan must keep for lexical and dense search (lower case). Exclude command words ("find", "show me"), request wording ("where did I write", "in it"), operators, quoted phrases, and the spans of accepted constraints. Keep uncertain words (PRINCIPLES 6).
  - *Quote-only queries:* when the query has no topical words besides its quoted phrases, the quoted words are the topic tokens (QUERY_ARCHITECTURE §8). With other topical words, the quote stays a phrase only.
  - *Filename-only queries:* a query that is only a filename or path has no topic tokens (§12, identity-dominant).
- **quoted_phrases:** exactly the balanced quoted spans; an apostrophe inside a word is not a quote (D-007).
  - *Exception:* a query that is entirely one quoted filename with a known extension, or one quoted path, is labelled as `identity` (the name without its quotes), with no quoted phrase and no topic tokens (D-007 amendment, §8). A quoted filename inside a longer query stays a quoted phrase.
- **identity:** paths, filenames with known extensions, identifier tokens. "A/B" is not a path (QUERY_ARCHITECTURE §12). A filename is recorded whole, including spaces ("Kalman filters checklist.pptx", not "checklist.pptx").
- **constraints:** fields `type`, `created`, `modified`, `size`, `folder`.
  - *Interpretation:* `explicit` (extension, format name or date in a file frame, named folder, operator) or `descriptive` ("slides", "presentation", "deck").
  - *Restrictiveness:* `restrictive` ("only", "just", operator syntax), `plain`, or `hedged` ("I think", "maybe").
  - *Enforcement* follows the D-004 table: restrictive → hard; plain → strict-preferred; hedged → soft.
- **A type span that names the container is a constraint**, even when the format word is also part of the topic name: "text file about spam classification" gives a `.txt` constraint.
- **Ambiguous cues are not constraints.** A type or time word that is part of the topic ("word embeddings", "PDF parsing", "latest research", "presentation skills") goes in `topic_tokens`, plus an entry in `ambiguities` with its readings.
- **Dates (D-010, D-011, D-029):**
  - calendar phrases are resolved against `reference_time`; "last week" is the previous Monday–Sunday; "in the last week" is the trailing seven days;
  - vague phrases ("recently", "a while ago") get no date window;
  - vague recency ("recently", "recent", "latest", "newest") is recorded as a soft recency signal on its field: `{"field": "modified", "value": null, "vague": "recently", "enforcement": "soft"}`. With no field word the field is `created`;
  - with no field word, use `created`. A field word ("edited", "created") means no clarification;
  - **unfielded dates are provisional.** D-009 decides clarification by the readings' top-10 membership, which needs a retrieval run. Until then a window is drafted by comparing the topic's documents inside it by created vs modified date, and vague recency is drafted as a clarification. These records carry `provisional` reasons and stay out of gated metrics unless the owner has decided them;
  - a temporal-stratum query that leaves the field unstated and expects clarification is assigned to the clarification-needed stratum; a clarification-needed query that names the field is assigned to temporal.
- **"Recent files"** always has `clarification_expected: true` (D-011).
- **Folders:** an exact path segment, strict-preferred unless restrictive (D-013).
- **out_of_scope:** true for negation or other unsupported syntax. The gold plan treats those words as topic words and adds no constraint.

## Relevance

Derived by construction (`syami_eval.corpus.relevance_for`): the target and its identical copies get 2; other documents of the same topic get 1. Reviewers may flag a case where this is clearly wrong; flagged cases go in the review log.
