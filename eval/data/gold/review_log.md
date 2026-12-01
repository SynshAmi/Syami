# Gold-plan review log (D-042)

Disputed or corrected labels from the owner's reviews: query id, issue, resolution.
A corrected pattern is applied to every query that has it (LABELLING_GUIDE).

## 2026-12-02 · E2 failure bank (eval/data/failure_bank/)

Sample: 14 of 69 entries (20.3 %), one from each of the 13 categories plus a second
file-type entry: F09, H05, H11, H15, H20, H25, H28, H31, H36, H40, H45, H51, H54, H56.

| Query id | Issue | Resolution |
|---|---|---|
| H11 | `"Annual Budget 2024 Draft.xlsx"` was labelled as a quoted phrase (hard must-contain on file text) with its words as topic, following QUERY_ARCHITECTURE §8. The user is naming a file; a file whose text does not contain its own name would be excluded. | Owner: a filename-identity lookup. Relabelled as identity only (no quoted phrase, no topic), with the D-007 amendment (QUERY_ARCHITECTURE §8) for a query that is entirely one quoted filename with a known extension or one quoted path. A quoted filename inside a longer query remains a phrase for now. Pattern check: no other failure-bank or S3a gold query is a quoted filename or path. |
| Other 13 | None | Accepted as labelled in this review. This records the outcome of this sample, not a permanent policy; any of these labels can be revisited later. |
