# Syami: Independent Storage Architecture Research and Optimisation

**Architecture decision report — 8 December 2026**  
**Scope:** storage efficiency, retrieval quality, incremental publication and recovery. No Syami source code was inspected or modified, and no implementation or Syami benchmark was performed for this review.

## Decision

**Retain SQLite + LanceDB. Correct the publication and maintenance patterns, then optimise the stored representation. The supplied evidence does not justify replacing the database.**

The strongest evidence is Syami's own experiment: the same 1,500-document, 6,948-chunk workload occupies approximately **21.9 MB after full cleanup**, compared with **1,278.8 MB originally** and **195.5 MB under Group 0**. These measurements implicate commit history, maintenance and fragment/manifest growth before they implicate the irreducible retrieval payload. They do not establish the footprint of a production collection or prove that cleanup can safely achieve that size during concurrent use.

Group 1 is necessary, but insufficient. Batching should substantially reduce commit overhead; it cannot guarantee a small live index, bounded retained history, safe cleanup with readers, or bounded memory for a single large document. Several recovery details also need correction before implementation.

The smallest useful package is:

1. **Complete a corrected Group 1:** one indexing owner, readers that do not mutate LanceDB, claim-aware publication, real microbatches and a destination-aware recovery journal.
2. **Separate reclamation from expensive rewriting:** measure and independently schedule version pruning, fragment compaction and FTS maintenance. Keep conservative retention until reader safety is demonstrated.
3. **Reduce live representation cost:** remove unnecessary repeated metadata, verify existing text encoding, and benchmark explicit float16 base vectors. Preserve chunk coverage, structural anchors and existing ranking while doing so.
4. **Qualify the result against realistic collections:** measure all storage categories, retrieval quality, partial-search latency, crash recovery and operation across more than one retention window.

**Under 1 GB is a defensible target for some large personal collections, not a universal promise.** The illustrative model in §6 gives approximately **0.50 GB for 50,000 mixed files** and **0.98 GB for 100,000 mixed files** after successful float16 and text-storage optimisation. The latter has almost no margin. The same assumptions give **9.53 GB for one million mixed files**, and long-document collections are substantially larger. These are calculations, not benchmark results or file-count limits. Every eligible file remains in the eventual indexing plan.

## Evidence and scope

This report distinguishes four evidence classes:

| Label | Meaning |
|---|---|
| **[D]** | Behaviour or measurement reported in supplied project documentation; not independently verified in the repository |
| **[E]** | External primary documentation, original research or public dependency source inspected for this review |
| **[T]** | Transparent theoretical calculation, with assumptions stated |
| **[H]** | Proposal or hypothesis requiring a Syami experiment |

The primary supplied sources are **GROUP_0_COMPLETION_REPORT.md** [D0] and **GROUP_1_IMPLEMENTATION_PLAN.md** [D1]. Earlier Syami architecture research [D2] and SETUP.md [D3] provide context. Group 1 explicitly says it is **not implemented**. Its internal `[C]` labels report its author's code inspection; they do not become independent code verification in this report. The S0 audit, raw experiment outputs, actual dependency lockfile, current table schemas and the detailed Group 2 plan were not supplied here.

The working LanceDB version is **0.37.1**, identified by the earlier project documentation. Group 0 uses the shorter label “0.37.” The actual installed wheel and lockfile still require verification. To avoid relying solely on current documentation, this review inspected the public source commit identified by PyPI's 0.37.1 publication provenance: **`b89f87f206abd79a069833cee01f0c029ddb1397`**. Its Cargo.lock resolves the Rust Lance components to **10.0.0**. This is dependency-source research, not inspection of Syami. [E; R1–R5]

## 1. Current architecture and storage diagnosis

### 1.1 Preserve the existing separation

SQLite owns file identity, lifecycle, live representation pointers, workspace membership and visibility. LanceDB holds derived text/vector retrieval representations. The documented shared-index design already avoids re-extracting and re-embedding a file merely because another logical workspace includes it. Preserve that design and the four layers. Workspace membership is not a reason to duplicate chunks or vectors. [D; D0–D2]

The architecture description also includes filename vectors, content chunks, FTS, and visual indexing. Earlier documentation describes the visual representation in SQLite; this review does **not** assume that CLIP vectors have already moved into LanceDB. Storage accounting must cover whichever engine actually holds each channel. Confirm the current schemas and channel eligibility rules before changing them. [D; D2, D3]

Distinguish five kinds of space:

| Category | Examples | Appropriate control |
|---|---|---|
| Live retrieval payload | Current text, current vectors, lexical postings, ANN structures | Representation design and encoding |
| Authoritative catalogue | File records, paths, memberships, lifecycle, revision and job state | Lean schema, indexes selected by query plans, bounded completed-job retention |
| Obsolete but retained storage | Previous table versions, superseded data/index files, inactive rebuild stores | Reader-safe garbage collection and explicit lifecycle |
| Operational peak | New compaction output, rebuild destination, publication staging, SQLite WAL, parser scratch | Bounded units, admission checks, maintenance scheduling |
| Installation and models | Python/PyTorch, MiniLM, CLIP, optional Qwen and inference runtime | Packaging and explicit model management; account separately |

A smaller raw vector does not address all five categories. Conversely, removing an old manifest does not necessarily reclaim a data file still referenced by another version.

### 1.2 What the measurements establish

| Supplied variant | Reported size | Multiple of 21.9 MB cleaned reference |
|---|---:|---:|
| Original implementation | 1,278.8 MB | 58.4× |
| Optimisation disabled, individual writes | 453.3 MB | 20.7× |
| Group 0, one-hour retention | 195.5 MB | 8.9× |
| Group 0, retention experimentally scaled to 20 seconds | 58.7 MB | 2.7× |
| Fully cleaned compacted variants | ≈21.9 MB | 1.0× |

**[D, T; D0]** Ratios are calculated from the supplied figures. The report's MB convention and exact accounting boundary must be checked before byte-for-byte comparisons with later experiments.

Group 0 reduces the original reported footprint by approximately **84.7%**. The remaining gap between 195.5 MB and 21.9 MB is about **88.8% of the Group 0 footprint**. This is a much larger immediate opportunity than halving vectors. However, 21.9 MB is a cleaned reference, not evidence that an actively written, safely retained production index can always occupy 21.9 MB.

The disabled-optimisation experiment reportedly contained **424.8 MB of manifests within 453.3 MB total**. Group 0 still used four LanceDB commits per document. These observations support the diagnosis that tiny commits and accumulating version metadata are major causes. [D; D0, D1]

The cleaned payload is already meaningful. At 384 dimensions:

- 6,948 float32 chunk vectors require **10.672 MB** of raw values.
- If there is one float32 filename vector per document, 1,500 names add **2.304 MB**.
- Together they require **12.976 MB**, before text, indexes, IDs and catalogue storage.
- Converting both sets to float16 saves **6.488 MB** of raw values, not half of the entire 21.9 MB index. Under the simplifying assumption that everything else is unchanged, that reference becomes roughly **15.4 MB**. [T]

The reports also cite an **18.3 MB batched S0 result**, including a proposed Group 1 acceptance target. Because the supplied raw S0 material is absent, its relationship to the 21.9 MB cleaned variant is unresolved. Differences could include schema, FTS state, measured directories, maintenance timing or workload. Do not combine them into a claimed storage reduction until their scopes match. [D, H]

### 1.3 Why retention can dominate even after batching

Immutable versions share unchanged files, so history is not automatically “number of versions × full dataset size.” Nevertheless, repeated rewrites can keep substantial superseded data alive. Total retained history depends on **bytes rewritten during the retention interval**, not just the current row count. [E; R2, R4, R6]

For illustration, at five documents per second, upkeep every 250 documents runs 72 times in an hour. If every run rewrote an entire 1 GB structure, the retained rewritten output could approach 72 GB before reclamation. That is a deliberately conditional calculation, **not a claim that LanceDB's compactor rewrites the whole dataset every time**. Actual fragment selection and FTS merge behaviour must be measured. It explains why a fixed document cadence cannot establish a storage bound. [T, H]

## 2. Independent assessment of Group 0

**Verdict: retain it as an interim improvement, but do not treat it as storage qualification for full-system indexing.**

| Group 0 change or claim | Assessment | Required follow-up |
|---|---|---|
| Removes optimisation from per-document writes | Correct and strongly supported by the reported experiment | Preserve this separation |
| Upkeep every 250 published documents | Reasonable temporary relief, not a scale-independent policy | Replace with measured fragment, unindexed-row, rewrite and reclaim signals |
| One-hour snapshot floor | Safer than immediate deletion, but neither a size bound nor a proof that every reader is safe | Verify reader lifetimes, snapshot refresh and cleanup protocol |
| Configurable physical free-space reserve | Appropriate emergency protection; must not become an index quota | Test real disk-full failures after a successful preflight |
| Storage reporting and cached directory walk | Useful observability | Distinguish allocated/logical/reclaimable bytes; page incomplete walks |
| Lifecycle and concurrent-search experiments | Useful evidence at the tested scale | Repeat with realistic extraction, longer retention exposure and larger catalogues |
| Kill experiments | Better than exception-only tests | Remove manual lease-expiry intervention and kill inside actual writes/maintenance |

**[D, H; D0]**

Three qualifications matter:

1. **Preflight free-space checks are not reservations.** Group 0's estimates—such as a 64 MB publication floor, a multiple of Arrow bytes, and maintenance space estimated from live size—can be wrong, and another process can consume disk after the check. The reserve does not mathematically bound an underestimated operation. Preserve enough operational headroom for SQLite state changes, use bounded staging, handle ENOSPC at every write boundary, and test convergence after space becomes available.
2. **A delete is not always free.** Logical LanceDB deletion can produce transaction metadata and deletion structures. Filesystem unlink of an already proven obsolete file has different requirements. “Deletes remain allowed under pressure” needs operation-specific treatment rather than an assumption that every deletion consumes negligible space.
3. **Reclamation should not always require compaction first.** If low space blocks a combined maintenance operation that would reclaim history, the application can become unable to free its own reclaimable space. Investigate a supported cleanup-only path. Never work around this by deleting Lance files manually.

The supplied kill tests explicitly expired 30-minute leases before resuming. They therefore do not establish unattended recovery latency. The report also does not demonstrate a termination inside a Lance append or compaction. Its test suite contains the same seven pre-existing failures; the indexing tests are useful, but this is not a completely green full-suite result. [D; D0]

The storage walk's 300,000-entry reporting cap is an **observability limitation**, not permission to impose an indexing cap. A resumable accounting walk should eventually complete and label interim totals as partial.

## 3. Group 1: what it fixes and what must change

### 3.1 Expected value

Single-writer ownership, non-mutating readers, compare-and-set publication and a durable publication journal address real correctness risks described by the plan. They are also prerequisites for safe batching and predictable maintenance. [D, H; D1]

At ideal batches of 64 documents, 1,500 documents need 24 batches. Four commits per batch would mean approximately **96 commits instead of 6,000**, a 62.5× reduction. This is a commit-count calculation, **not a promised storage or latency speedup**. First-result publication, time limits, large documents, checkpoint flushing and worker batch sizes will lower the effective batch size. [T]

Group 1 should therefore materially reduce manifests and tiny fragments. It does not reduce the number of current chunk vectors, remove duplicated text, establish a safe retention interval, or bound repeated FTS rewrites.

### 3.2 Corrections required before implementation

| Area | Problem in the proposed plan | Required revision |
|---|---|---|
| **G1.0 journal schema** | `batch_version`, document IDs and timestamp do not identify the target store or publication mode | Record destination index/store ID, active-versus-building mode, affected channels, per-document attempt/source/pipeline identity, and a completion manifest sufficient for safe replay |
| **G1.1 ownership** | “Holds the lock, or no process holds it” permits a check-then-act race for migrations | Acquire the lock before schema or index mutation. Verify every write path, including repair, registry transitions, visual writes and maintenance |
| **G1.2 reader behaviour** | Read-only Lance access is correct; startup FTS creation can still be an unbounded operation | Queue heavy repair, expose channel degradation, and allow already-valid channels to serve queries |
| **G1.3 CAS** | Attempt identity is necessary but not the same as source or policy generation | Guard the exact source revision and eligibility state. Apply equivalent guards to stale failure, requeue, repair and scope-change paths |
| **G1.4 bounds** | “Large document published alone” contradicts hard row/byte bounds | Stream large representations into bounded non-live staging; admit only a complete document revision. Bound staging RAM and disk separately |
| **G1.4 timer** | Two seconds checked only between worker steps cannot bound latency during a long extraction | Define the timer as cooperative or provide a publisher tick independent of long work. Measure prepared-to-visible latency separately from extraction latency |
| **G1.4 effective batching** | Flush at every checkpoint and worker-batch end may prevent batches approaching 64 | Measure actual batch distributions. Define checkpoint frequency without sacrificing pause responsiveness |
| **G1.4 atomicity language** | CAS may reject a subset; “all documents in the batch live” is too strong | State that one SQLite transaction admits the successful subset. Each admitted document/channel must be complete; failed attempts remain non-live |
| **G1.4 maintenance counter** | Changing 250 documents to 250 batches changes frequency by up to 64× | Make the temporary policy explicit and measure it; move to separate fragment/FTS/reclaim triggers |
| **G1.5 replay** | A building index commits `rebuild_items`, not the active document pointers | Replay against the recorded destination and its authoritative publication state. Never infer validity from the active store alone |
| **G1.5 bounded startup** | Targeted journal replay can be bounded; whole-index FTS creation and combined optimisation are not necessarily bounded | Separate essential recovery from resumable maintenance. Bound outstanding journal/staging work through backpressure |
| **G1.6 cleanup** | One writer does not mean no readers or no open old snapshots | Add reader-aware cleanup eligibility; do not enable aggressive deletion solely because ownership is exclusive |
| **G1.7 WAL** | Checkpoint scheduling cannot repair an SQLite engine defect | Verify the runtime SQLite version and use a fixed release if affected by the documented WAL-reset bug; retain checkpoint discipline as operational management |

**[D, E, H; D1, R2, R4, R7]**

Do not equate atomic SQLite admission with a transaction across two Lance tables and SQLite. Search must retrieve from compatible table views and validate candidates against authoritative live versions and workspace eligibility. An older read handle can temporarily omit newly admitted content; it must never cause stale or unauthorised content to be accepted. Test both omission/refresh latency and incorrect admission.

The journal need not duplicate all prepared text and vectors in SQLite. It needs enough identity and completeness information to determine what is live, what can be retired, and what must be retried. For oversized documents, bounded staged pieces may require a compact manifest or ordinal/count record. Keep this narrow; do not introduce a general distributed transaction framework.

**Retirement is per channel and destination.** Filename and content live versions can differ. A broad delete based on only one version pointer can destroy a valid representation. The same caution applies when observers change scopes while the owner is publishing. Workspace removal must remove visibility without prematurely destroying a shared representation needed elsewhere.

### 3.3 SQLite version issue

The Group 1 material identifies SQLite **3.49.1**. SQLite's official WAL documentation reports the WAL-reset bug fixed in **3.51.3**, with fixes also in **3.44.6** and **3.50.7**. Confirm the runtime library actually loaded by the distributed Python build. Changing auto-checkpoint policy is not an adequate substitute for an engine fix. Observers can still be SQLite writers even if they never write LanceDB. [D, E; D1, R7]

Checkpointing should use short transactions, observe busy readers, and avoid treating an unsuccessful truncation as corruption. A large WAL is a storage category to monitor, not a reason to forcibly remove a live WAL file.

### 3.4 Group 1 acceptance should be comparative

Retain the 18.3 MB S0 reference only after reproducing its exact schema and measurement boundary. Report both batch latency and amortised per-document publication cost; a five-millisecond amortised target is not a five-millisecond user-visible publication guarantee. Test for at least two retention intervals, with updates and searches, rather than ending before old versions become eligible for cleanup.

The full-system storage release gate must include the minimum maintenance work otherwise deferred to Group 2. The detailed Group 2 plan was not supplied; this report does not assume that it already solves those issues.

## 4. External findings and pinned-engine capabilities

### 4.1 Lessons from mature search systems

| System or research | Relevant approach | What transfers to Syami | Limits of the comparison |
|---|---|---|---|
| **Windows Search** [R8] | Separate gathering/filtering from property and inverted indexes | Asynchronous stages and selective stored properties; index useful content without copying original files | Does not establish the cost of dense embeddings or Syami's formats |
| **Everything** [R9] | Its central performance proposition is efficient filesystem name/metadata search | Compact identity/path catalogue and prompt metadata results | Filename-index size is not a valid target for complete semantic passage search |
| **Recoll/Xapian** [R10] | Configurable extracted-text retention for previews and query snippets | Decide text retention based on product needs; measure text separately from postings | Published historic benchmarks are lexical, version-specific and corpus-dependent |
| **DocFetcher/Lucene** [R11] | Local content search over selected files; inverted-index architecture | Desktop deployment and incremental content indexing are established patterns | Its public size guidance is not a semantic-index benchmark or a guarantee |
| **Lucene stored fields** [R12] | Block compression of retrievable stored fields | Compress stored text while retaining practical random access | Transferring the principle does not require adding Lucene to Syami |
| **SQLite FTS5** [R13] | External-content tables avoid an extra stored-text copy in FTS | A possible future lexical/text layer if measured duplication warrants it | External content needs consistency management; reduced detail can disable phrase/NEAR capabilities |
| **Product quantisation** [R14] | Encode subvectors using learned codebooks for approximate distance evaluation | Useful ANN representation when latency and scale justify it | A compressed secondary index does not necessarily remove original vectors |
| **Matryoshka representation learning** [R15] | Train representations to remain useful at shorter prefixes | A possible future model choice with explicit dimension/quality trade-offs | Arbitrarily truncating MiniLM dimensions does not inherit this property |

**[E]** Adoption priority: publication and compression principles now; alternate retrieval engines or model families only after measurement.

Recoll's historical performance page illustrates why source-file gigabytes are a poor predictor: one PDF corpus of roughly 30 GB produced a roughly 1.2 GB lexical index, while a different approximately 41 GB HTML corpus produced a roughly 30 GB index. The software versions and workloads differ, and neither includes Syami's dense vectors. Use the contrast to motivate measurement of **extracted text, token count and chunks**, not to forecast Syami from a universal percentage of source bytes. [E; R10]

### 4.2 What the 0.37.1 dependency source establishes

| Capability | Evidence from the inspected release | Decision for Syami |
|---|---|---|
| Batch append | Table append accepts batches; publication still creates table versions | Use bounded batches; measure commits and fragments rather than assuming row count predicts overhead |
| `optimize()` | Python's native bridge executes **Compact → Prune → Index** | It is not a cleanup-only operation; index maintenance can create newly obsolete files after the prune step |
| Cleanup-only | `cleanup_old_versions()` exists in the Python wrapper but routes through `to_lance()` and optional **pylance** | A narrow, compatible pylance bridge is a plausible experiment; absence from the default installation is not absence of the capability |
| Separate compaction | The deprecated wrapper similarly delegates to pylance; Rust exposes distinct optimisation actions | Do not assume the ordinary Python `optimize` API exposes all Rust controls |
| Float16 base column | Schema helpers accept an explicit Arrow value type; floating-list inference commonly targets float32 | Specify and verify fixed-size-list float16 explicitly; inspect persisted schema and round-trip types |
| Scalar/PQ indexes | IVF and compressed-index configurations exist, including IVF-PQ and scalar-quantised choices | These are retrieval-index choices, not proof of replacement of the base vector column |
| Native FTS | Native FTS configuration and positional options are present; the old Tantivy option is rejected | Do not recommend Tantivy-specific tuning for this release. Preserve the settings required by Syami's phrase behaviour |
| Snapshot cleanup | Retention and unverified-file options exist | Safe eligibility depends on live readers, pending operations and store references, not elapsed time alone |

**[E; R1–R5]** These are source-level capabilities. Windows wheel behaviour, actual Syami schema, API compatibility and quality still require execution tests.

The release's Python optional dependency permits a broad pylance range, while its test configuration pins pylance 10.0.0. Do not install an arbitrary newest pylance merely because a lower-bound dependency accepts it. Qualify a matching version, wheel availability, installation size and file-format interoperability. This is substantially smaller in scope than replacing the storage engine, but still a packaging decision.

### 4.3 Text encoding is not necessarily uncompressed today

The Lance 10.0.0 format documentation describes FSST for strings and configurable general compression, with support depending on layout and file-format version. It documents FSST in 2.1 layouts and additional choices in later layouts. Some newer features require 2.3. The actual file-format version and field metadata written by Syami are unknown. [E; R5]

Therefore:

- Inspect actual encodings and allocated bytes before proposing “compress text.” Existing FSST savings may already be present in the 21.9 MB reference.
- Test supported field-level settings on a copied store using the pinned stack; measure encode time, snippet-read latency and FTS behaviour.
- Do not assume Arrow schema metadata is preserved through every Syami adapter.
- Do not opt into a newer file format merely because its documentation exists. Confirm read, append, compaction, rebuild and downgrade behaviour first.
- Treat additional zstd/LZ4 savings as **incremental over existing encoding**, not as a second application of the same advertised ratio.

### 4.4 Cleanup safety and maintenance policy

Use three independent decisions:

1. **Prune:** Are obsolete versions/files old enough and no longer needed by permitted readers, builds or rollback policy?
2. **Compact:** Are fragment/deletion overhead and observed query costs worth the bytes rewritten and temporary output?
3. **Maintain FTS/ANN:** Are the unindexed tail and query costs large enough to justify index work?

A single owner is necessary but does not establish that an observer has released an old snapshot. Initially keep the conservative retention floor, bound query lifetimes, refresh handles, and test a reader spanning maintenance. Before shortening retention, either establish enforceable reader-lifetime and refresh guarantees or introduce a small cross-process read/maintenance coordination mechanism. Include inactive indexes referenced by a query or rebuild. Never delete files by guessing which filenames look old. [E, H; R2, R4, R6]

Unverified-file cleanup deserves a separate gate: no other writer or background engine operation can still be producing those files. Ownership must cover all participating paths. Heavy compaction should not be smuggled into startup merely to obtain this cleanup option.

## 5. Optimisation techniques ranked by impact

### 5.1 Recommended order

| Rank | Technique | Expected effect | Quality and operational cost | Evidence / timing |
|---:|---|---|---|---|
| 1 | Real batching, one publisher, no per-document maintenance | Removes the measured dominant commit/manifest amplification | No intended ranking change; requires publication/recovery correctness | **[D, T, H] Essential now** |
| 2 | Safe reclamation separated from compaction/FTS | Reduces retained obsolete bytes and avoids rewrite feedback | Reader lifetime, low-space and crash behaviour must be proven | **[D, E, H] Essential now** |
| 3 | Lean per-row schema and bounded auxiliary state | Reduces metadata duplication, completed-job/journal accumulation and unnecessary projections | Query/filter requirements must survive; on-disk gain depends on existing encoding | **[E, H] Audit now; migrate only material waste** |
| 4 | Explicit float16 **base vectors** | Halves raw values for each converted vector channel | Small numerical change expected, but quality and engine compatibility require testing | **[E, T, H] First vector experiment** |
| 5 | Verify/tune lossless text encoding | Potentially substantial where retained text is large | Additional CPU and random-access costs; existing encoding may already do much of this | **[E, H] First text experiment** |
| 6 | Eliminate genuinely duplicate stored text/metadata | Useful if full text plus chunks or multiple copies exist | Must retain snippets, structural anchors and lexical coverage | **[H] Schema-dependent** |
| 7 | Tune chunk overlap and structure-aware boundaries | Proportional savings in vector count and repeated text | Passage retrieval, boundary queries and long-document recall can regress | **[T, H] Quality-gated later** |
| 8 | Int8 base representation / shorter trained embeddings | Further reduction after float16 | Calibration, distance semantics, model/schema migration and quality risks | **[E, T, H] Conditional** |
| 9 | Text-once plus offset references, possibly FTS5 | May reduce repeated text and simplify some lexical storage | Cross-store lookup and publication complexity; not a free change under existing Lance FTS | **[E, H] Only if text dominates** |
| 10 | Cross-file deduplication or binary/PQ-only representation | Potentially large on selected corpora | Identity, ranking, reconstruction and quality costs can exceed savings | **[E, H] Defer absent evidence** |

### 5.2 Embedding arithmetic and practical implications

Raw values per **384-dimensional** vector, excluding row IDs, indexes, alignment, history and text:

| Representation | Bytes/vector | Per million vectors | Reduction versus float32 | Practical qualification |
|---|---:|---:|---:|---|
| Float32 | 1,536 | 1.536 GB | — | Current baseline |
| Float16 | 768 | 0.768 GB | 2× | Direct base-column saving if actually persisted as float16 |
| Int8 scalar | 384, plus calibration metadata | 0.384 GB, plus metadata | Approximately 4× | Must preserve scale/offset and correct distance calculation |
| Binary, one bit/dimension | 48 | 0.048 GB | 32× | Different similarity representation; quality must be independently established |
| PQ, 24 subvectors × 8 bits | 24, plus codebooks and IDs | 0.024 GB of codes | 64× **for codes alone** | In LanceDB, adding this index does not remove base vectors |
| 192-dimensional float16 | 384 | 0.384 GB | 4× | Requires a validated dimensionality-reduction/model strategy |

**[T; E: R3, R14–R17]** A 512-dimensional visual vector uses 2,048 bytes at float32 or 1,024 at float16. Verify Syami's actual CLIP output dimension and storage type; the projection below assumes 512.

**Float16 recommendation.** Keep embedding inference and normalisation unchanged initially; cast the finished vector for persistence. Explicitly declare the Arrow fixed-size-list value type, then verify stored dtype, query compatibility, distance semantics, index construction and rebuild round trips. Do not assume a Python list of half-precision numbers survives schema inference. Benchmark content, filename and visual channels separately. An experiment that changes only content vectors must not claim savings for the other channels. [E, H; R2, R3]

**Int8 caution.** Sentence Transformers documents scalar quantisation and calibration ranges. A per-batch calibration scheme would make independently encoded vectors inconsistent unless the search implementation understands those scales. Store a versioned calibration policy, choose representative local calibration data, and test outliers and updates. A packed uint8 binary column is not automatically an int8 cosine-vector implementation. The pinned engine's scalar ANN configuration is not proof that an int8 base column supports the desired query semantics. [E, H; R3, R16]

**PQ caution.** The inspected IVF-PQ documentation describes compressed copies of vectors. If the original float32 column remains, total storage is roughly **base vectors + codes + IDs/codebooks + other indexes**, not 1/64 of the original database. PQ may improve query latency and memory use, but it is not the first storage remedy. Faiss documents similarly distinct formulas for vector values and index overhead. [E; R3, R14, R17]

**Binary caution.** Binary candidate generation followed by float rescoring retains the float storage unless those originals are removed or reconstructed. Recomputing candidate vectors from sources increases latency and fails when a source is offline or changed. Sign-binarising existing MiniLM embeddings may work for some queries; it is not a demonstrated equivalent to the current retrieval system. Do not make it the default simply to satisfy a storage target. [E, H; R16]

**Smaller models and dimensions.** A smaller model with the same 384-dimensional output reduces model installation/RAM, not per-vector storage. Shorter vectors require a different output dimension or a trained projection. Matryoshka training can make prefixes useful, but the current MiniLM model is not established here as Matryoshka-trained. PCA is an experiment requiring representative fitting, a persisted transform and held-out quality evaluation; arbitrary dimension truncation is not an architectural recommendation. [E, H; R15, R18]

### 5.3 Chunking: remove waste without erasing retrieval opportunities

Keep structure-first chunking initially. It provides page, slide, paragraph or section locality, which a single document centroid cannot preserve for multi-topic files. Document summaries or selected “important” chunks may be useful additional representations, but they are not complete substitutes for indexing every eligible passage.

The current MiniLM model card specifies default truncation beyond **256 word pieces**. Increasing chunks to 512 or 1,000 tokens without an explicit, validated strategy can silently discard the tail from the embedding input. Measure actual tokenizer lengths, including headings prepended to chunks. Character counts alone are insufficient. [E; R18]

Audit the following before changing chunk sizes:

- Distribution of chunks per file, tokens per chunk, repeated headings, empty/near-empty chunks and overlap bytes.
- Whether every chunk repeats long paths, full filenames, workspace lists, model names or verbose JSON.
- Whether exact unchanged chunks are already reused computationally. Earlier documentation describes within-document exact-text reuse; do not claim it as a new saving or assume it deduplicates physical rows. [D; D2]
- Whether one extracted document is stored in full **and** again as chunks, or only the chunks are retained.
- OCR noise and repeated page headers: removing them may improve retrieval, but tables, slide titles and legal identifiers can also look repetitive. Test structure and content preservation.

A compact row can contain document ID, representation version, chunk ordinal/ID, vector, searchable text and minimal structural locator. SQLite can hold authoritative path and lifecycle metadata. Keep filter columns in Lance when they materially improve prefiltering; removing every duplicate field can make query execution worse. Integer IDs can be useful, but string dictionary encoding may already reduce repeated bytes. Measure allocated data rather than multiplying raw JSON string lengths. [H]

### 5.4 Text once, chunks by offsets: useful option, not the first migration

Storing one canonical extracted-text object and referencing ranges is technically sound if all of the following are specified:

1. The text object belongs to a particular **source and extraction revision**.
2. Offsets use a defined unit, such as UTF-8 byte offsets; normalisation is deterministic and versioned.
3. A structural map links text ranges to pages, slides, paragraphs and sections. Extracted-text offsets are not byte offsets into the original PDF or DOCX.
4. Snippet reads remain efficient, for example through independently compressed blocks and an offset table.
5. Lexical indexing can consume the full text while result assembly retrieves the corresponding passage.

The last point is important: the existing Lance FTS indexes stored fields. This review did not establish a pinned API that lets it replace chunk text with an arbitrary external-content offset reference. Keeping Lance chunk text for FTS **and** adding a canonical full-text store can increase storage. Adopting SQLite FTS5 external content is possible, but moves lexical storage, scoring and lifecycle responsibilities and requires a measured justification. [E, H; R2, R13]

If overlap is 15%, removing overlap duplication saves only **1 − 1/1.15 ≈ 13% of uncompressed stored chunk text**, not 13% of the whole index. Existing compression can make the incremental saving smaller. Avoid a new text subsystem to solve a small fraction of storage unless it also delivers an independently valuable retrieval or update improvement. [T]

### 5.5 Reconstructing passages from source references

Retaining only source path plus locator minimises stored text, but makes snippet generation depend on current file access, parser availability and source-version consistency. Re-extracting a long PDF or rerunning OCR can be far more expensive than reading a compressed passage. A moved, offline or modified source can no longer reproduce the indexed text reliably.

**Recommendation:** retain enough extracted text for reliable lexical retrieval and passage display. Do not retain original documents, page rasterisations or large preview artifacts merely because extraction produced them. Keep optional preview/OCR scratch caches bounded and disposable. Source reconstruction may serve exceptional previews, with explicit stale/unavailable handling; it should not become the default path for every search result. [H]

### 5.6 Deduplication boundaries

Continue shared reuse for the **same file across workspaces**. Distinct files with identical content remain distinct file identities and search results unless the product explicitly groups duplicates. Physical cross-file text/vector sharing needs reference counting, versioned ownership, deletion rules, workspace filtering and result fan-out. Near-duplicate merging adds relevance and provenance risks.

Do not introduce cross-file deduplication in the initial storage programme. Measure exact duplicate-byte and duplicate-chunk rates first. If the upper bound on removable payload is small, there is no case. If it is large, treat deduplication as a separate design with location-preserving result semantics; do not silently index only one copy. [H]

## 6. Quantitative storage projections

### 6.1 Interpretation and units

All numbers in this section are **[T, H] calculations**, not Syami measurements. **GB = 1,000,000,000 bytes; MB = 1,000,000 bytes.** The source experiments' unit convention was not established. Results are rounded to avoid suggesting benchmark precision.

File count alone is inadequate. A collection of short notes and photographs differs radically from the same number of long PDFs. The model therefore varies text volume, chunks and visual representations. It explicitly includes non-content files as catalogue entries; their unsupported/inaccessible state must remain visible. These profiles are illustrative workload definitions, **not claims about the distribution of users' files**.

| Profile | Illustrative mix | Chunks per discovered file, averaged over all files | Unique extracted UTF-8 bytes/file | Visual vectors/file |
|---|---|---:|---:|---:|
| Light | 20% short text documents averaging 6 chunks; 30% images, of which 10% require OCR averaging 10 chunks; 50% other files | 1.5 | 1,000 | 0.30 |
| Mixed | 50% documents averaging 8 chunks; 20% images, of which 25% require OCR averaging 4 chunks; 30% other files | 4.2 | 3,150 | 0.20 |
| Document-rich | 70% documents averaging 40 chunks; 10% images, half requiring OCR averaging 40 chunks; 20% other files | 30 | 20,000 | 0.10 |

“Other” means files without an applicable content extractor in this workload, not files discarded to meet a budget. If additional formats become eligible, update the model and index them. Scanned document text is included in extracted text and chunks. The mix must be instantiated with a long-tailed distribution of document lengths, not identical synthetic files. Binary source sizes can range from kilobytes to hundreds of megabytes without proportionate extracted-text growth; measure extraction cost separately.

For conservative capacity planning, the model includes **one filename vector per discovered file**. Whether the current system actually generates this for every metadata-only or unsupported file is an open schema/eligibility question. It is an accounting assumption, not a recommendation to add unnecessary filename embeddings.

### 6.2 Explicit model

Let `N` be discovered files, `C` content chunks, `U` unique extracted UTF-8 bytes and `I` visual items.

| Component | Model | Assumption to validate |
|---|---|---|
| Metadata and compact locators, `M` | `800N + 100C` bytes | Catalogue rows, indexes, ordinary membership and chunk provenance; many aliases/workspaces add cost |
| Stored chunk text, `X` | `U × 1.15 × 0.40` | 15% repeated overlap; resulting encoded text is 40% of uncompressed bytes; **no second full-text copy** |
| Base vectors, `V` | `2 × [384(C + N) + 512I]` | Float16 for content, names and visual vectors; independent quality gates |
| FTS, `P` | `0.50U` | Planning allowance for dictionary/postings/positions, including a rough name-search allowance; highly corpus-dependent |
| Optional content ANN, `A` | `48C + 2 MB` | Illustrative 24-byte PQ code + ID/routing allowance; small fixed codebook/centroid allowance |
| Fixed overhead, `O` | `20 MB` | Schemas, routine journals and allocation slack; not measured |
| Live store, `L` | `M + X + V + P + A + O` | Current data only |
| Normal retained history, `H` | `0.10L` | **Engineering budget after successful maintenance**, not a guarantee from one-hour retention |
| Steady persistent index, `S` | `L + H` | After ordinary checkpoint/maintenance convergence |
| Illustrative bounded compaction peak | `S + 0.25L + 128 MB` | Rewrite output for a quarter of live bytes, plus 32 MB WAL and 96 MB other scratch/staging |
| Full side-by-side rebuild peak | `S + L + 128 MB` | Same-size replacement; no simultaneous independent compaction |

The 0.40 text factor, FTS factor, metadata allowances, history ratio and peak budgets are **hypotheses**. None is a measured guarantee. The ANN allowance is included for planning, not an instruction to build ANN for every small workspace. Actual partition counts, auxiliary indexes, HNSW edges, filename ANN, and centroids can require more. The 2 MB fixed allowance is especially tentative at tens of millions of chunks.

If the engine cannot restrict an individual compaction to the assumed amount, use the measured peak, potentially close to another full live store. During format migration the formula is **old store + new store + operational scratch**, and their sizes may differ. A configured 10 GB free-space reserve is capacity kept available; it is not another 10 GB of index files.

### 6.3 Results across collection sizes

| Profile | Files | Chunks | Steady index, GB | Illustrative compaction peak, GB | Full rebuild peak, GB |
|---|---:|---:|---:|---:|---:|
| Light | 10,000 | 15,000 | 0.071 | 0.215 | 0.263 |
| Light | 100,000 | 150,000 | 0.487 | 0.726 | 1.058 |
| Light | 500,000 | 750,000 | 2.339 | 2.999 | 4.594 |
| Light | 1,000,000 | 1,500,000 | 4.654 | 5.840 | 9.014 |
| Mixed | 10,000 | 42,000 | 0.119 | 0.274 | 0.356 |
| Mixed | 100,000 | 420,000 | 0.975 | 1.325 | 1.989 |
| Mixed | 500,000 | 2,100,000 | 4.778 | 5.992 | 9.250 |
| Mixed | 1,000,000 | 4,200,000 | 9.533 | 11.827 | 18.327 |
| Document-rich | 10,000 | 300,000 | 0.556 | 0.810 | 1.190 |
| Document-rich | 100,000 | 3,000,000 | 5.343 | 6.685 | 10.328 |
| Document-rich | 500,000 | 15,000,000 | 26.617 | 32.794 | 50.942 |
| Document-rich | 1,000,000 | 30,000,000 | 53.210 | 65.431 | 101.710 |

These figures expose the core product trade-off. Tens of gigabytes can result from **legitimate passage coverage**, even after correcting amplification. The response should be transparent capacity forecasting and further measured efficiency work, not concealing pending documents or pretending document summaries provide equivalent coverage.

### 6.4 Component breakdown for the mixed profile

Values below are decimal MB. “History” is the modelled 10% retained allowance.

| Files | Metadata | Encoded text | Base vectors | FTS | ANN | Fixed | History | Total steady |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10,000 | 12.2 | 14.5 | 42.0 | 15.8 | 4.0 | 20.0 | 10.8 | 119.3 |
| 100,000 | 122.0 | 144.9 | 419.8 | 157.5 | 22.2 | 20.0 | 88.6 | 975.0 |
| 500,000 | 610.0 | 724.5 | 2,099.2 | 787.5 | 102.8 | 20.0 | 434.4 | 4,778.4 |
| 1,000,000 | 1,220.0 | 1,449.0 | 4,198.4 | 1,575.0 | 203.6 | 20.0 | 866.6 | 9,532.6 |

For 100,000 mixed files, vector values alone contain 520,000 MiniLM vectors and 20,000 assumed 512-dimensional visual vectors. At float32 they occupy **839.68 MB**; at float16, **419.84 MB**. That difference is material, but the remaining categories still determine whether the complete index crosses 1 GB.

### 6.5 Sensitivity and attainable savings

Holding the mixed 100,000-file profile and other allowances fixed:

| Variant | Calculated steady storage | Interpretation |
|---|---:|---|
| Float32, uncompressed repeated text | 1.676 GB | Hypothetical inefficient live representation, not the current measured store |
| Float16, uncompressed repeated text | 1.214 GB | Vector change alone saves about 0.462 GB including proportional history |
| Float16, text factor 0.40 | 0.975 GB | Combined target model |
| Float16 + encoded text, without the modelled ANN | 0.951 GB | Useful if exact search meets latency requirements |
| Int8 for all vector channels + encoded text | 0.744 GB | Hypothetical base-int8 design, not achieved by enabling Lance scalar ANN |

Additional sensitivities:

- Leaving filename and visual vectors at float32 while converting only content vectors adds about **0.107 GB** to the 0.975 GB result. This crosses 1 GB.
- One extra chunk per file at 100,000 files adds approximately **0.101 GB** including metadata, vector, ANN and proportional history, even before additional text/postings.
- Each additional 1 GB of unique extracted text adds about **0.96 GB live** under the chosen text/FTS factors, before any extra chunks.
- Holding everything else fixed, text factors of 0.25–0.65 yield approximately **0.915–1.075 GB** for the mixed 100,000-file case. FTS factors of 0.25–0.80 yield approximately **0.888–1.079 GB** instead. Varying both broadens the range further.
- The 10% history allowance fails if maintenance repeatedly rewrites large structures inside the retention window. Replace it with measured retained bytes; do not hide the discrepancy in “temporary” storage if it remains during ordinary use.

The reasonable product objective is an **efficiency curve**: bounded live overhead per file/chunk, modest normal history, and explicit maintenance peaks. Under this model, mixed storage grows by about **9.5 KB per additional discovered file** at the stated average content density. This is a workload-specific slope, not a storage quota or universal bound.

### 6.6 Models and total installed storage

SETUP.md reports approximately **1.3 GB for the environment**, **90 MB for MiniLM**, **0.6 GB optional visual model**, and **2.6 GB optional language model**. [D; D3]

| Installation profile | Documented fixed footprint before user index | With the illustrative 0.975 GB mixed index |
|---|---:|---:|
| Environment + text model | ≈1.39 GB | ≈2.37 GB |
| Plus visual model | ≈1.99 GB | ≈2.97 GB |
| Plus visual and language models | ≈4.59 GB | ≈5.57 GB |

These are approximate documented sums, not measured installed totals. Add application/runtime files omitted from the setup estimate, optional pylance, download/installer caches and operational scratch where applicable. Do not count a shared model cache twice; conversely, do not assume there are no duplicate copies. Downloads remain explicit and local processing remains mandatory. The **1 GB index target does not imply a sub-1-GB installed application**.

## 7. LanceDB versus alternative architectures

| Architecture | Storage opportunity | Retrieval / concurrency / reliability | Windows and maintenance considerations | Verdict |
|---|---|---|---|---|
| **Optimised SQLite + LanceDB** | Removes measured amplification; explicit float16 and lean records; native text encoding | Existing retrieval and lifecycle can remain; still needs publication journal and reader-safe maintenance | Existing Python/Windows integration; qualification work is incremental | **Recommended** |
| **SQLite + FTS5 + sqlite-vec** | One database can simplify atomic catalogue/lexical/vector updates; FTS external content avoids redundant text; typed compact vectors | Evaluate established exact-KNN paths at target scale; ANN availability/maturity must be version-qualified; different scoring and query plans | FTS5 is mature; sqlite-vec describes itself as pre-v1 and changing. Verify the exact Windows wheel and extension-loading policy | Benchmark only if optimised Lance still misses the target materially |
| **SQLite FTS5/text + Lance vectors** | Separates text/lexical encoding from vector storage without replacing vector engine | Adds another derived representation and cross-store lifecycle; moves phrase/tokenisation/ranking semantics | Less replacement than an all-engine change, but still a significant migration | Conditional on demonstrated text/FTS duplication |
| **DuckDB + FTS/VSS** | Columnar compression can be attractive | Version-qualified VSS persistence is experimental; documented FTS indexes are not automatically updated with source-table changes | Strong analytical ecosystem does not remove incremental desktop recovery work | Not a better default for this workload |
| **Qdrant-family local deployment** | Quantisation and configurable vector storage can help | Quantisation may coexist with originals; assess exact deployment mode, filters and lexical requirements | Server, Python-local and newer embedded offerings have different capabilities; not interchangeable Windows drop-ins | No demonstrated advantage sufficient to justify migration |
| **SQLite + custom flat/ANN vector files, e.g. Faiss/USearch** | Tight control over vector format and mmap; little unavoidable engine metadata | Syami must own crash-safe writes, deletes, versioning, filtering, rebuilds and lexical integration | Qualify wheels/CPU instruction support and upgrade durability; much more lifecycle code | Defer; attractive theoretical byte counts are insufficient evidence |

**[E, H; R13, R17, R19–R22]** DuckDB findings refer specifically to the official VSS 2.0 documentation and FTS 1.5 documentation consulted, not an assertion that all future versions have the same limitations. Likewise, sqlite-vec's current source contains evolving capabilities; benchmark a pinned release rather than extrapolating from a development branch.

SQLite's single-file transaction model could remove some cross-store coordination **if every representation truly resides in the same transaction**. This is a real advantage. It does not eliminate index-build costs, WAL growth, extension compatibility, search latency or the need to port current ranking. An exact scan can be storage-efficient and still exceed acceptable latency with millions of vectors.

Do not compare a fully indexed Lance store against a SQLite file containing only raw embeddings, no FTS, no equivalent filters and no update history. A fair experiment must use equal text coverage, precision, lexical features, ANN recall where applicable, result semantics and interruption guarantees.

**Reconsideration gate:** after corrected batching/maintenance and representation experiments, prototype the smallest alternative only if it plausibly offers a substantial measured benefit—for example at least 30% lower complete steady storage or a decisive reliability simplification—while satisfying the same latency, quality and recovery criteria. The 30% figure is a proposed decision threshold, not a research result. A few percent smaller is unlikely to pay for a storage migration.

## 8. Recommended target architecture

### 8.1 Keep the existing ownership boundaries

| Layer | Responsibility |
|---|---|
| Domain | Identity, workspace visibility, representation completeness/currentness and safety invariants; no engine APIs |
| Application | Progressive work scheduling, resource admission, batch/publication lifecycle, reconciliation and maintenance policy |
| Infrastructure | SQLite transactions, Lance adapters/encodings, Windows locking, extraction, model invocation and measured storage accounting |
| Interface | Search, pause/resume, storage forecasts and truthful channel-specific coverage |

Use one shared per-user catalogue and retrieval store. Workspaces reference eligible files; they do not own copies of the payload. Keep physical content sharing across different files out of this design. Preserve deterministic file-operation validation, previews and explicit approval independently of indexing ownership.

### 8.2 Data and publication contracts

The minimum logical records are:

- **File record:** stable internal ID, current locations/identity evidence, observed revision, eligibility and lifecycle.
- **Workspace visibility:** roots/exclusions or materialised membership as already designed, with a policy generation that can invalidate an in-flight result.
- **Representation descriptor:** source revision, extraction/chunking/model configuration, storage dtype/encoding, destination index ID, expected chunk count or equivalent completeness manifest, and per-channel live version.
- **Durable work:** desired representation/revision, attempt identity, priority and retry state.
- **Publication journal:** destination/mode, attempt and channel manifest, batch version and recovery state; bounded by publisher backpressure.
- **Maintenance state:** reclaim/fragment/FTS backlog and resumable work, plus references that protect a store from deletion.

This specifies contracts, not a requirement to introduce a new table for every bullet. Reuse existing fields and completed M1–M6 mechanisms wherever they already establish the invariant.

Publication remains **write new derived data → validate completeness and current eligibility → commit authoritative live pointers → retire obsolete versions → close journal**. Use deterministic per-document/revision/ordinal identifiers or an equivalent tested idempotency strategy. A shared batch version is acceptable only when document identity and destination disambiguate it.

| Interruption point | Search admission | Recovery requirement |
|---|---|---|
| Before append | Existing valid representation only | Requeue orphaned claim |
| During bounded staging or after one table append | New incomplete representation is non-live | Replay/remove only the journalled attempt in the correct destination |
| After complete derived writes but before SQLite commit | New rows remain non-live | Retry or retire; no inference that presence means published |
| After SQLite commits successful CAS subset | Admit those complete live revisions only | Preserve them, remove failed attempts and obsolete versions per channel |
| During retirement or journal removal | Already committed live data remains valid | Repeat idempotently; deletion must not broaden on retry |
| During build or active-index switch | Queries use the selected validated store | Recover building-state records separately; protect the old store while referenced |

Reader-safe physical reclamation follows this logical lifecycle; it is not the same operation as changing a SQLite live pointer.

### 8.3 Progressive coverage without a quota

Maintain **orthogonal counts**, not one misleading “indexed files” number:

| Coverage dimension | Meaning |
|---|---|
| Discovered | A file/location was observed; discovery may still be incomplete |
| Metadata available | Name/path/type/other permitted metadata can participate in applicable search |
| Current searchable text | A complete text representation and usable lexical path exist for the observed revision |
| Current semantic representation | Required text vectors for that revision are published and queryable |
| OCR/visual state | Required, pending, complete, failed or unavailable, tracked per channel |
| Unsupported/inaccessible | Known reason; distinct from successfully indexed and from pending work |
| Freshness | When observed/reconciled, and whether a later change has invalidated currentness |

These categories overlap: an image can have metadata, visual vectors and pending OCR. Do not sum them as mutually exclusive file totals. A completed directory enumeration is an observation, not permanent freshness. Changed files remain queued until their new representation is valid; any optional last-known result display must be explicitly labelled rather than counted as current coverage.

Metadata, extraction, lexical indexing, embedding and OCR can progress in separate bounded units. Prioritise useful selected folders and explicit user requests, with ageing or fairness so low-priority eligible content is not postponed indefinitely. Search may use available channels and report gaps. If lexical-first publication requires separate version pointers that are not yet present, treat that as a deliberate lifecycle change rather than assuming it is free.

There is **no stop-at-1-GB rule**. Show a range based on observed bytes per chunk/file/format, pending content estimates and maintenance backlog. Warn when the likely footprint exceeds the aspirational target, continue coverage while real free space permits, and pause safely only when actual disk pressure requires it. Unsupported or inaccessible files retain explicit reasons. No silent cloud hydration, link traversal, mandatory-exclusion bypass or indexing of Syami's own data directory is introduced.

### 8.4 Resource consequences of storage choices

| Choice | CPU / RAM implications | Recommended handling |
|---|---|---|
| Float16 persistence | Smaller disk/page-cache demand; CPU kernels may convert to float32 or lack fast half arithmetic | Keep model inference unchanged; benchmark query RSS and CPU instead of assuming 2× faster search |
| Int8 | Calibration and possible dequantisation/rescoring; SIMD availability matters | Validate Windows CPU-only path and independent channel quality |
| PQ/ANN | Training/build workspace and index memory; codebook lookup can reduce search work | Build only when exact search latency requires it; budget build peak separately |
| Text compression | Encode CPU versus lower I/O; block size affects snippet reads | Prefer measured moderate settings, not maximum compression by default |
| Larger batches | Fewer commits but more prepared data and delayed visibility | Bound rows, bytes, document count and cooperative age; prioritise first useful result |
| Compaction/rebuild | Simultaneous old/new files, CPU and disk pressure | Serialize expensive maintenance, pause new heavy work under pressure, keep queries responsive |

For 8 GB machines, start with one heavy extraction/embedding unit, one publisher and small streaming buffers; optional models must not all remain resident simply because they are installed. On 16/32 GB systems, increase concurrency only when benchmarks show a benefit and disk contention remains controlled. Arrow bytes are not total RSS: account for Python objects, parser buffers, model tensors, mmap pages and conversion copies. A GPU is optional; reduced persistent precision does not require GPU inference. [H]

## 9. Validation and benchmark requirements

### 9.1 Measure equivalent complete systems

Freeze the corpus, extraction settings, chunker, model hash, query set and FTS semantics before each comparison. Record Windows build, filesystem, drive type, CPU/RAM, Python, actual SQLite runtime, LanceDB/pylance/PyArrow versions and table file format. Use real normalised model outputs: random vectors may compress and rank differently. Keep private corpora and aggregate measurements local.

Use these workload families:

| Workload | Purpose |
|---|---|
| Original 1,500-document / 6,948-chunk S0 fixture | Reproduce supplied storage and batch results with matching scope |
| Few-hundred-file small workspace | Time to first content result, first-run responsiveness, first-result flush |
| Mixed 10k and 100k real or representative files | Primary capacity/quality target; realistic lengths, formats, OCR and visuals |
| Metadata catalogues at 500k and 1m plus progressively populated content stores | Query plans, claim latency, membership cost and eventual large-store behaviour; label partial population explicitly |
| Document-rich long-tail corpus | Huge PDFs/slides, OCR-heavy files, many small sections, large single-document staging |
| Repeated update/delete/recreate and overlapping workspaces | Incremental amplification, identity/visibility, zero duplicate processing for shared files |
| At least two real retention intervals | History equilibrium, maintenance debt and sustained indexing/search contention |

Small qualification fixtures are appropriate during engineering. They are not product limits. Do not extrapolate a metadata-only million-row test into a million-file full-content storage claim.

### 9.2 Storage and performance KPIs

| KPI | Measurement |
|---|---|
| Complete persistent footprint | SQLite DB/indexes, WAL separately, all active/inactive Lance stores, data, manifests, FTS/ANN, journals and retained history |
| Allocated versus logical bytes | Filesystem allocation as well as file lengths; avoid double counting shared files/hard links |
| Live/obsolete/unverified bytes | Engine-supported attribution where possible; label estimates, not exact reclaim promises |
| Storage efficiency | Bytes/file, bytes/chunk, bytes/UTF-8 text byte, vector payload versus total, and normal-history/live ratio |
| Write amplification | Bytes written and bytes rewritten per new/changed content byte; commits/document; manifest and fragment counts |
| Effective batching | Distributions of docs/rows/Arrow bytes per flush and reason for flush |
| User usefulness | Time to first **content-searchable** result; time to first answerable query in a fixed query set; lexical/semantic/OCR coverage over time |
| Pipeline throughput | Discovery entries/s, extracted text bytes/s by format, tokens/chunks embedded/s, prepared-to-visible latency |
| Concurrent search | p50/p95/p99 end-to-end latency, stale omissions until refresh, typed degradation and error count |
| SQLite scaling | Claim/CAS and membership-query latency, query plans at 10k–1m files, busy time, WAL growth/checkpoint duration |
| Reconciliation | Version-summary scan time/RSS, work per cycle, unchanged-file rewalk cost, startup time until useful search |
| Resource use | Peak private bytes/RSS, CPU duty cycle, disk read/write volume, model memory, battery/thermal observations where available |
| Recovery | Time to resume useful search and pending work after real termination; duplicate compute; orphan and history convergence |

Report final steady state, maximum observed retained state during sustained use, and peak during maintenance separately. An index that needs hours of exceptional cleanup to reach the advertised size has not met a normal-usage footprint target.

### 9.3 Retrieval-quality gates

Use a fixed held-out set covering filename memory, exact phrases, rare identifiers, numbers, broad semantic questions, multi-topic long documents, OCR noise, slides/tables, and queries near chunk boundaries. Evaluate document recall and passage/page/slide localisation, not merely vector-neighbour agreement.

Compare float16 against float32 **without changing ANN settings or chunking first**. Then isolate ANN approximation from base-vector encoding. For int8, separate calibration documents from evaluation documents and include new out-of-range content. For chunk changes, measure lost topics and boundary passages, not just average chunk count.

Proposed acceptance targets, to be agreed against Syami's existing evaluation protocol:

- Lossless metadata/text changes preserve returned text, structural anchors, phrase behaviour and relevant-document coverage exactly, subject to deterministic ordering rules.
- Float16 shows no material regression; an initial non-inferiority gate could be no more than **1 percentage point** loss in overall Recall@k/nDCG and **2 points** in adequately sampled important subsets, with paired uncertainty estimates. These are proposed tolerances, not established model guarantees.
- No new workspace leakage, stale-version admission or missing-file concealment.
- Search p95 during indexing and maintenance remains within an agreed user-facing target and does not materially regress against the same hardware baseline.

Reject a compression variant that fails quality. Do not compensate by quietly excluding difficult files or reporting only easy queries.

### 9.4 Real interruption and pressure tests

Use real Windows processes and the actual storage engines, not only mocks or injected exceptions. Instrument deterministic pause barriers, then terminate the owner at each of these points:

1. Journal committed, before any append.
2. During an append and after chunks but before names.
3. After complete derived writes, before SQLite CAS commit.
4. After SQLite commit with a mixture of successful and rejected CAS attempts.
5. During retirement and before journal deletion.
6. During oversized-document staging.
7. During FTS creation, compaction and version pruning.
8. During a building-index publication and active-index switch.
9. During startup replay, then repeat the interruption.

Restart without manually expiring claims or editing databases. Assert current live data survives, failed/non-live attempts are not admitted, retry work is retained, readers refresh correctly and cleanup converges. Distinguish process-termination testing from power-loss durability; if claiming the latter, add a disposable VM/storage power-failure test with the relevant filesystem and flush semantics.

Also test:

- Two windows racing for ownership; an observer taking over after a kill; extraction children not retaining ownership.
- A reader held across pruning/compaction; missing and unreadable indexes producing typed degradation without destructive recreation.
- Actual disk exhaustion **after** preflight succeeds, including append, SQLite journal/CAS, logical delete, compaction and rebuild. A disposable bounded test volume is preferable to endangering the user's disk.
- A single file exceeding the normal batch row/byte budget; it must eventually complete through bounded work, not be silently skipped.
- Workspace exclusion/removal and source modification during preparation/publication; another workspace still retaining the file.
- Repeated crashes and failed cleanup: journal, stage and orphan counts must not grow without an eventual recovery path.
- Real deletion/recreate, rename, move and unreadable-source cases where representation reuse interacts with current identity rules. This review does not replace the separate NTFS identity qualification already called for in the indexing plan.

## 10. Migration complexity and implementation risks

### 10.1 Keep lifecycle changes separate from representation changes

First qualify ownership/CAS/batching using the current schema and model. Then test encoding changes. A combined migration to new chunking, new embeddings, new FTS and new engine would make quality and recovery regressions difficult to diagnose.

For an encoding/schema migration:

1. Version the representation specification, including model, normalisation, dimension, dtype, calibration if any, chunk/extractor signature and lexical settings.
2. Build a derived replacement under the existing guarded rebuild machinery. Bounded conversion can reuse compatible stored float32 vectors; re-embedding should not be required merely to cast them to float16.
3. Validate row/completeness counts, current source revisions, channel coverage, query equivalence/quality and storage peaks.
4. Atomically select the validated destination in SQLite. Continue to protect the prior store while active readers or an explicit rollback policy reference it.
5. Reclaim it only through the owner after those protections expire. Report rollback storage separately.

If disk cannot accommodate old + new + scratch, pause the migration and retain a usable old index. An in-place conversion that destroys the only usable representation before the replacement is verified is not justified by the storage target. A future bounded in-place migration would need its own recovery design.

### 10.2 Specific risks

| Risk | Mitigation / evidence required |
|---|---|
| Older application opens an incompatible schema or file format | Verify existing newer-schema refusal across all entry points; test both SQLite and Lance format downgrade behaviour |
| Shared-file reuse broken by dtype/schema migration | Keep file identity and membership unchanged; change representation version only |
| Wrong-store journal replay | Destination-aware journal and active/building tests |
| Lower row count mistaken for better coverage | Track expected chunks/source revision and format-specific completeness |
| Text offsets detached from extraction output | Bind to immutable extraction revision and explicit offset units |
| Dictionary/compression changes silently ignored | Inspect persisted field/schema/format and measured data bytes |
| Pruning races with readers | Reader protection protocol and real multi-process tests |
| Compaction is blocked by its own free-space requirement | Cleanup-only experiment and accurate peak forecasting; safe low-space pause |
| Smaller vectors cause ranking drift or unsupported queries | Channel-specific quality and API compatibility gates |
| Reconciliation still scans the entire store at each cycle | Profile at scale; page or target work if measured dominant, while retaining an occasional safety audit |
| New optional pylance package creates format/version conflicts | Pin a qualified compatible pair, test Windows packaging and rollback; measure installed size |
| Logs, failed builds or job history become a hidden second index | Explicit bounded diagnostic retention and lifecycle for derived leftovers; never delete required recovery records |

Preserve M1–M6 functionality and existing file-operation safety. This programme changes indexing storage and its publication lifecycle; it does not authorise rewriting deterministic file-task execution.

## 11. Staged implementation roadmap

All stages below are proposals. Complexity is relative: **low** is a narrow adapter/configuration change, **medium** spans several components, **high** changes publication or recovery contracts.

| Stage | Objective and changes | Dependencies / complexity | Measurable acceptance and product benefit |
|---|---|---|---|
| **S0: establish the byte budget** | Reproduce S0; inventory actual schemas/versions/encodings; measure all storage categories and corpus distributions; freeze quality baseline | Current docs and controlled Windows fixtures; **low–medium** | Explain the 18.3/21.9 MB scope difference; account for complete allocated bytes; publish first-result/latency/quality baseline. Prevents optimising the wrong category |
| **S1: corrected Group 1** | One owner, reader discipline, CAS, destination-aware journal, bounded microbatch publication and oversized-document staging, targeted recovery; qualify fixed SQLite runtime | S0 and design corrections in §3; **high** | Real kill/restart matrix passes without manual repair; no incorrect admission; actual commits/document falls substantially; effective batch sizes recorded; useful result appears after the first completed eligible document |
| **S2: minimum safe maintenance** | Separate prune/compact/FTS decisions; qualify cleanup-only route; define reader protection; instrument rewritten/reclaimed bytes; avoid heavy startup barrier | S1; **medium–high** | At least two retention intervals with concurrent queries and churn; history converges; no reader failures; measured peak fits resource policy. Proposed goal: ordinary storage within 25% of measured current live state on the agreed steady workload |
| **S3: compact live representation** | Audit repeated fields; test explicit float16 per channel; test incremental lossless text encoding; remove proven duplicate storage | S0 quality baseline, S1/S2 stable; **medium** | Persisted dtype/encoding verified; quality gates pass; matched-corpus bytes saved reported; migration/rebuild/rollback tests pass. Primary path toward the 1 GB target |
| **S4: full-scale qualification** | Test mixed and document-rich profiles, overlapping workspaces, OCR/visual lanes, 8/16/32 GB hardware, storage forecasts and partial coverage UI | S1–S3; **medium** | Measured curve replaces planning assumptions; no silent omissions; bounded buffers/temp; latency and recovery budgets met; actual steady and peak sizes published |
| **S5: conditional optimisation** | Tune overlap/chunking, int8 or shorter representations, text-once/FTS5, or a minimal alternative-engine prototype | Only a measured unresolved bottleneck; **medium–high** | Demonstrable net storage benefit with equal coverage, quality and reliability. Stop if complexity exceeds benefit |

S2's 25% target is a **proposed operational budget**, not a law of immutable storage. A temporary high-churn or rebuild interval may exceed it and should be reported separately. If normal use cannot stay near it, fix the maintenance policy or revise the product forecast before claiming success.

Essential work is **S0–S2 and qualification of existing behaviour**. Float16 and text tuning in S3 are the highest-value representation experiments, but ship only if their gates pass. S5 is optional. USN integration, cross-file deduplication, physical shared-chunk storage and a database replacement are not prerequisites for this storage programme.

## 12. Repository-level questions and final recommendation

### 12.1 Facts still requiring verification

1. What exact LanceDB, pylance, PyArrow and SQLite runtime versions are installed on the target Windows distribution? Does the lockfile match the documented 0.37.1?
2. What are the actual chunk, filename, visual and FTS schemas, stored dtypes and file-format versions? Which fields carry encoding metadata?
3. Does the 21.9 MB figure include SQLite, FTS, filenames, visuals, every active/inactive store and allocated-space overhead? Why is the batched 18.3 MB figure smaller?
4. How much extracted text is retained, where, and how many times? Are previews, OCR images, full extracted documents or parser scratch retained after processing?
5. What are chunk/token/overlap distributions, long-document tails and exact duplicate rates? Are any chunks truncated by the actual model/tokenizer settings?
6. Which files receive filename vectors and which receive content/OCR/visual representations? What is the actual CLIP dimension and persistence path?
7. Are current text fields already FSST/general-compressed, and how much additional lossless compression is achievable?
8. Which FTS positional/tokenisation settings implement existing phrase and all-words behaviour? What is the storage and query cost of the unindexed tail?
9. What ANN indexes, if any, are currently built? Do compressed secondary indexes coexist with full base vectors? What are their actual file sizes and rebuild costs?
10. Can the proposed checkpoint/worker boundaries achieve useful microbatch sizes? What happens when a single document exceeds all ordinary limits?
11. Does every publication/repair/delete path obey ownership and generation guards, including visual indexing, rebuilds and observer scope changes?
12. How are readers refreshed and how long can they retain an old table or inactive store? What makes a file provably safe to reclaim?
13. Does the journal distinguish active/building destinations and every channel's live pointer? Is outstanding journal/staging work actually bounded after failures?
14. What is the installed footprint and Windows compatibility of a matching pylance cleanup-only adapter? Does it preserve the table formats in use?
15. What are the real compaction/FTS rewrite and temporary-space distributions under sustained initial indexing and ordinary updates?
16. How quickly can the application resume without manually expiring leases, and how expensive are reconciliation/version-summary operations at target scale?
17. What corpus should define the product's “representative large personal collection,” and which existing evaluation thresholds define acceptable retrieval quality?

### 12.2 Final architecture decision

**Keep SQLite authoritative and LanceDB derived. Optimise the current write lifecycle and data model.**

The reasons are concrete:

- The measured excess is largely removable lifecycle overhead in the existing engine; changing engines before fixing this would bypass the strongest evidence.
- The existing stack already supports batching and an explicit float16 representation path worth testing. A compatible cleanup-only bridge is narrower than a storage replacement.
- SQLite + LanceDB preserves documented retrieval, workspace reuse and rebuild foundations. Alternatives would have to re-establish equivalent Windows packaging, lexical semantics, admission, recovery and quality.
- A different engine cannot eliminate the raw cost of millions of useful passage representations. Compression and representation choices remain necessary whichever database is selected.

The smallest high-impact implementation set is **corrected Group 1 + reader-safe, separately triggered maintenance + measured lean schema/text encoding + quality-gated float16 base vectors**. Keep structure-aware passage coverage, shared reuse across workspaces and honest channel-specific progress. Do not add ANN for the purpose of claiming a false whole-index compression ratio, and do not add cross-file deduplication without a measured opportunity.

Adopt **under 1 GB as a qualified workload target**, with measured assumptions and a forecast range. Aim to remain comfortably below it on the chosen normal-use corpus; the illustrative 100,000-file mixed case is too close to the boundary to call comfortable. For larger or document-rich collections, publish a reasonable storage-efficiency curve and continue eventual coverage. If these changes still fail on the agreed representative workload, the evidence will then support a focused alternative-engine or representation experiment.

## References and provenance

All external sources were consulted for this review on **8 December 2026**. Current web documentation can change; immutable release source is used where version specificity matters. External performance claims are not presented as Syami benchmarks.

### Supplied project documents

- **[D0]** [GROUP_0_COMPLETION_REPORT.md](https://chatgpt.com/library?file_id=libfile_f711928a4fb481d1a5c879191e1653fd&account_id=e839a037-c3d1-4843-8d0d-8ff000b3ba4b). Implemented-behaviour report, experiments and limitations dated 2026-12-08.
- **[D1]** [GROUP_1_IMPLEMENTATION_PLAN.md](https://chatgpt.com/library?file_id=libfile_56dc397a3b1481d1854fb4e6f0c6e019&account_id=e839a037-c3d1-4843-8d0d-8ff000b3ba4b). Proposed ownership, CAS, batching and recovery; explicitly not implemented.
- **[D2]** [SYAMI_INDEXING_ARCHITECTURE_RESEARCH.md](https://chatgpt.com/library?file_id=libfile_ce2ffb0f970c81d18b6d493823086bfd&account_id=e839a037-c3d1-4843-8d0d-8ff000b3ba4b). Earlier documentation-based architectural research; secondary project context, not new implementation evidence.
- **[D3]** [SETUP.md](https://chatgpt.com/library?file_id=libfile_aa0f2608b00081d1acb2f49fd388ab1e&account_id=e839a037-c3d1-4843-8d0d-8ff000b3ba4b). Documented model/environment footprint, Windows setup and current first-indexing behaviour.

### Primary technical references

- **[R1] LanceDB 0.37.1 release and provenance.** [PyPI release](https://pypi.org/project/lancedb/0.37.1/); [Cargo.lock at publishing commit](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/Cargo.lock); [Python package configuration](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/python/pyproject.toml). Establishes the researched release and dependency versions; not proof of Syami's installed environment.
- **[R2] LanceDB 0.37.1 table API implementation.** [table.py](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/python/python/lancedb/table.py); [schema helpers](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/python/python/lancedb/pydantic.py). Batch/FTS APIs, cleanup delegation, schema inference and explicit vector value types.
- **[R3] LanceDB 0.37.1 index configuration.** [index.py](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/python/python/lancedb/index.py). IVF-PQ, scalar/index variants and FTS options; distinguishes compressed index copies from the base column.
- **[R4] LanceDB 0.37.1 native maintenance implementation.** [Python native bridge](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/python/src/table.rs); [Rust table API](https://github.com/lancedb/lancedb/blob/b89f87f206abd79a069833cee01f0c029ddb1397/rust/lancedb/src/table.rs). Compact/Prune/Index action ordering and separate underlying actions.
- **[R5] Lance 10.0.0 format documentation.** [Encoding specification at v10.0.0](https://github.com/lance-format/lance/blob/v10.0.0/docs/src/format/file/encoding.md); [data types at v10.0.0](https://github.com/lance-format/lance/blob/v10.0.0/docs/src/guide/data_types.md). FSST, general compression, layout/version restrictions and supported types. The Lance package version and on-disk format version are different identifiers.
- **[R6] Lance read/write and version maintenance guide.** [Official guide](https://lance.org/guide/read_and_write/). Snapshot/version handling and cleanup caveats; current guide used for principles, with release source above used for pinned API claims.
- **[R7] SQLite write-ahead logging.** [Official WAL documentation](https://sqlite.org/wal.html). Reader/checkpoint behaviour and WAL-reset bug/fixed releases. Check the actual runtime library, not only the Python version.
- **[R8] Microsoft Windows Search.** [Indexing process overview](https://learn.microsoft.com/en-us/windows/win32/search/-search-indexing-process-overview); [performance and index-size guidance](https://learn.microsoft.com/en-us/troubleshoot/windows-client/shell-experience/windows-search-performance-issues). Gathering/filtering, property/inverted-index architecture and allocation considerations.
- **[R9] voidtools Everything.** [Official support documentation](https://www.voidtools.com/support/everything/). Filename/metadata-search architecture and product behaviour; not a dense semantic passage-index size comparison.
- **[R10] Recoll.** [Configuration reference, including `indexStoreDocText`](https://www.recoll.org/manpages/recoll.conf.5.html); [historical performance measurements](https://www.recoll.org/pages/perfs.html). The cited performance page includes Recoll 1.22.3/Xapian 1.2.22-era results; these are historical lexical-index workloads.
- **[R11] DocFetcher.** [Official project](https://docfetcher.sourceforge.io/); [official FAQ](https://sourceforge.net/p/docfetcher/wiki/FAQ/). Local content search and size guidance; no uncontrolled comparison is treated as evidence of semantic-index equivalence.
- **[R12] Apache Lucene 9.4.0.** [Lucene90StoredFieldsFormat](https://lucene.apache.org/core/9_4_0/core/org/apache/lucene/codecs/lucene90/Lucene90StoredFieldsFormat.html). Compressed stored-field blocks and random-access design; architectural precedent, not a proposed dependency.
- **[R13] SQLite FTS5.** [Official FTS5 reference](https://www.sqlite.org/fts5.html). External-content/contentless tables, detail/column-size options and their retrieval consequences. Feature availability must match the deployed SQLite version.
- **[R14] Jégou, Douze and Schmid, “Product Quantization for Nearest Neighbor Search,” IEEE TPAMI, 2011.** [DOI: 10.1109/TPAMI.2010.57](https://doi.org/10.1109/TPAMI.2010.57); [indexed abstract](https://pubmed.ncbi.nlm.nih.gov/21088323/). Original method for compact vector codes and approximate distance computation. No paper-specific benchmark is projected onto Syami.
- **[R15] Kusupati et al., “Matryoshka Representation Learning,” NeurIPS 2022.** [Original paper, arXiv version](https://arxiv.org/html/2205.13147v4). Training representations for useful nested dimensions; not evidence that arbitrary pretrained embeddings can be safely truncated.
- **[R16] Sentence Transformers embedding quantisation.** [Official guide](https://www.sbert.net/examples/sentence_transformer/applications/embedding-quantization/README.html). Scalar/binary quantisation, calibration and rescoring trade-offs.
- **[R17] Faiss index storage formulas.** [Official Faiss wiki](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes). Flat, scalar, PQ and graph index byte formulas; useful for raw/index-overhead accounting.
- **[R18] all-MiniLM-L6-v2 model card.** [Official model repository](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). Output dimension and default input truncation; verify the actual Syami tokenizer/configuration separately.
- **[R19] sqlite-vec.** [Project repository and stability notice](https://github.com/asg017/sqlite-vec); [KNN documentation](https://alexgarcia.xyz/sqlite-vec/features/knn.html). Version-dependent compact-vector and query capabilities; a pinned Windows evaluation is required.
- **[R20] DuckDB vector and lexical extensions.** [VSS 2.0 documentation](https://duckdb.org/docs/2.0/core_extensions/vss); [FTS 1.5 documentation](https://duckdb.org/docs/1.5/core_extensions/full_text_search). Version-qualified persistence/update limitations, not a statement about every future release.
- **[R21] Qdrant quantisation.** [Official quantisation documentation](https://qdrant.tech/documentation/manage-data/quantization/). Quantised representations, originals and configuration trade-offs; evaluate the exact deployment mode and datatype rather than assuming all modes replace base vectors.
- **[R22] USearch.** [Original project and implementation documentation](https://github.com/unum-cloud/usearch). Compact vector search and mapped-storage options; an index library still needs application-level lifecycle, filtering and lexical integration.
