# Generated-query validation (S3a milestone 4, 2026-11-30)

**Inputs:**
- `eval/data/generated_queries/`: byte-identical copies of `astra_response/` (ChatGPT) and `opus_response/` (Claude), checked by SHA-256.
- Pack: `eval/generation_pack/`, 279 requests.

## 1. Structural check (existing validator, unchanged)

Command:

```
.venv\Scripts\python eval\validate_generated_queries.py
```

Result: exit code 0. ChatGPT 279 of 279, Claude 279 of 279, no problems. No missing, extra, duplicate, empty, malformed or overlong entries.

## 2. Guidance compliance (separate analysis; not part of the validator)

Each query was checked against its own request's guidance with per-stratum heuristics, and every flagged query was read by hand.

| | ChatGPT | Claude |
|---|---|---|
| Flagged by heuristics | 8 | 12 |
| Genuinely non-compliant after reading | **0** | **4** |
| Median words per query | 8 | 7 |
| Questions | 0 | 3 |
| Operator use | 7 | 9 (1 unsupported: `filetype:pdf`) |
| Median query–target word overlap | 0.71 | 0.75 |

**The four Claude non-compliances:**
- R0250, R0254, R0258 (clarification-needed): the query names the date field ("updated/edited recently"). They are reassigned to temporal.
- R0011 (explicit-restrictive): uses `filetype:pdf`, which is not a V1 operator. By contract it stays literal text, and the query is reassigned to out-of-scope.

**Heuristic false positives** (all read and judged compliant): one-word filename queries; hedges and type words the patterns missed ("perhaps", "was it a", "think it was", "saved as Markdown", "in word"); "presentation skills" as a pure-topic query.

**Comparison:**
- 21 queries are identical across the two models; median word-set similarity per request is 0.45.
- Both models follow the guidance closely and keep queries short.
- Structural and compliance passes do not make the two sets equivalent in realism or difficulty; no such claim is made.

**Limitation (D-025 bias control):** query–target word overlap is high everywhere, including paraphrase (median 0.56 ChatGPT, 0.71 Claude). Each request's "about" cue quoted a document sentence, so these queries favour lexical retrieval more than real paraphrases would. Every E15 and E5 result is reported by overlap band, and handwritten queries remain the realism check.

## 3. Usability

**Usable.** 537 distinct queries after removing the 21 cross-model duplicates; 4 were reassigned, none dropped.

Kept per stratum (dev/test): ambiguous 35/35, clarification-needed 15/18, descriptive 29/30, explicit-restrictive 18/17, folder 18/17, hedged 24/18, out-of-scope 12/13, paraphrase 30/30, plain-explicit 30/29, pure-topical 24/23, quotes/identity 17/16, temporal 21/18.

- Every E2- or E15-gated stratum has at least 20 test queries.
- The three LLM-relevant strata hold 95 test queries (base minimum 80).
- Pure-topical is 23 test / 24 dev, against an allocation target of 25: the duplicates removed were mostly short topic-only queries.

## 3a. Frozen set (2026-12-01, dataset `s3a-m4-v1`)

After the owner's review, 31 kept records are provisional and excluded from gated metrics: unfielded-date clarifications decided by a proxy, and one deferred last-opened query. Their drafts and reasons are preserved. 506 gated records remain, including all 95 LLM-relevant test queries.

The split hash and per-stratum gated counts are in `docs/results.md` D-046, and every file hash is in `FROZEN.json`.

## 4. Proposed validator extension (not applied)

The smallest useful extension: run the per-stratum guidance checks inside `validate_generated()` as **warnings** (never errors), and report them alongside the structural problems, so future packs get the same review.
