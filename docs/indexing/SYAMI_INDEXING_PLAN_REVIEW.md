# Syami indexing: independent architecture review and revised implementation plan

**Date:** 8 December 2026  
**Decision:** retain the architectural direction; revise the lifecycle and recovery contracts before implementing it.  
**Scope:** architectural review only. No application code was inspected, changed or executed, and no Windows benchmark was performed for this review.

## 1. Overall verdict and evidence boundary

Claude's direction is sound: preserve the existing shared catalogue, use one indexing owner, commit discoveries incrementally, interleave discovery with processing, and retain SQLite admission of versioned LanceDB data. These changes can remove the scan-before-processing barrier without a rewrite.

**The submitted P0–P11 plan is not ready to implement unchanged.** Its principal weaknesses concern when observations become authoritative, when absence becomes deletion, and what survives a restart. Several acceptance statements promise more than the proposed mechanisms establish. The most serious are:

1. P2 closes the same running scans that P6 needs to resume.
2. P6 treats old enumeration completion as permission to skip current file observations.
3. P5 closes a move window at source-scope completion even when a destination scope or previously enumerated destination has not been checked.
4. P5 resurrects content from size/mtime equality without establishing current identity and content validity.
5. P3 services pending processing only when discovery reaches a checkpoint.
6. P11 defers bounded reconciliation even though P2 puts reconciliation on the startup path.
7. P4 overstates what identity matching and cross-volume hash matching can prove.
8. The downgrade proposal knowingly permits an older writer to destroy retained move candidates.

Correct these before the relevant behaviour ships. P0 measurement can begin immediately after incorporating the experiments below; it does not require reopening M1–M6.

### 1.1 Documents and how this review uses them

| Reference | Source | Evidential status |
|---|---|---|
| R | `SYAMI_INDEXING_ARCHITECTURE_RESEARCH.md`, especially Parts 1, 3–5, 8–9 | Primary design reference. Its proposals are recommendations, not evidence that those mechanisms already exist. |
| C | Attached `Pasted text(20261207-183314).txt`, sections A–G, P0–P11 | Plan under review. Its code observations, line numbers, database counts and test counts are Claude-reported and unverified here. |
| A | Supplied `ARCHITECTURE.md` v2.0, 7 December 2026, especially §§2–4 | Documents layers, persistence boundaries and components. It reports a code-based audit; this review did not repeat that audit. |
| Supporting project evidence | Project records identified in R, including D-020, D-050–D-053, D-094 and query contracts | Used for documented invariants and to identify required checks, not to assert unseen implementation details. |
| E1–E6 | Official references in §10 | Targeted verification of platform and storage semantics. Public documentation does not establish the installed dependency versions. |

Claude explicitly says it did not have R when drafting C. This explains some divergence, but does not make every difference an error. In particular, R's generic job/outbox/lease design should be simplified where the existing single-owner machinery already supplies the same guarantees.

### 1.2 Keep these decisions

- Four layers; deterministic application decisions; infrastructure adapters for Windows, SQLite and LanceDB; interface rendering of typed outcomes.
- SQLite authority and version-admitted LanceDB representations. Preserve the existing publication ordering and strengthen its proof under the new lifecycle.
- Shared document records and workspace-specific path visibility. Nested reuse is already documented; it needs regression protection and better scheduling, not another content store.
- Existing extraction isolation, chunking, embedding model, within-document reuse, file-task preview/approval/journaling and exclusions.
- A single heavy indexing lane initially. Logical concurrency through interleaving is sufficient for progressive results; simultaneous crawler and embedder threads are not a prerequisite.
- Existing document statuses as the durable processing queue, if atomic claims and recovery are verified. A directory-work table serves traversal; it need not duplicate the content queue.

### 1.3 Correct the original research where appropriate

R is right about metadata-first discovery, durable progress and explicit freshness. It is more general than this immediate implementation needs:

- Do not introduce distributed-style lease renewal or a separate publication outbox just because R describes them. An exclusive process owner, attempt/revision checks and the existing durable publication state may suffice.
- A source-observation revision and a published vector revision solve different problems. Add a small observation counter if needed; do not mechanically add an entire job framework.
- Stable temporary snapshots are one way to bind extraction to bytes. First verify whether the current isolated extractor already provides equivalent stable-input validation. Introduce snapshots only where necessary, with bounded disk use.
- Watchers can follow the scan-based release once measured freshness demands them. USN is not required for this plan.
- Cross-file deduplication, physical shared chunks, separate object/alias tables and multiple processing workers remain deferred. Ambiguous identities can conservatively cause extra processing.

## 2. Critical findings and required corrections

### 2.1 Four different meanings of progress

These must remain independent in storage, scheduling and status:

| Dimension | What it establishes | What it does not establish |
|---|---|---|
| Discovery observation | A file/path was observed with particular metadata at a particular time | Its contents were extracted or its representation is current |
| Directory enumeration | One listing attempt reached its end and committed its observations | The directory is unchanged now, or descendants are current |
| Representation readiness | A complete representation was published for a validated source and pipeline | An external edit has not occurred since the last observation |
| Freshness/reconciliation | How recently paths were checked, whether known dirty work or observation gaps remain | A simultaneous filesystem snapshot or permanent completeness |

R distinguishes these; C's `dir_done` and `running` semantics collapse them. A durable `enumerated_at` is useful evidence, but never a permanent skip certificate. A directory timestamp is not a reliable substitute for inspecting the metadata of its contained files.

The product should show, for example: “8,200 known files; 5,900 current content representations; 1,700 pending; 400 unsupported; 200 unavailable. Discovery continues. Some previously visited folders await revalidation.” Counts must use defined, non-overlapping processing categories; directory coverage and freshness belong beside them, not inside one completion percentage. Filename, text and visual coverage can differ.

### 2.2 P3: acceptable only as a tightly bounded bridge

Processing inside a committed checkpoint can provide an early improvement without changing the scanner interface. Sharing one thread prevents simultaneous lane execution; it does **not** prove freedom from transaction retention, re-entrancy or filesystem changes.

Required bridge contract:

1. Perform short ownership/claim recovery, then service an initial processing slice **before starting a scan** when pending work exists.
2. Service processing when no scan is due, when a root is empty/unreadable, and after a discovery slice produces no new records. Existing pending work cannot depend on a future discovery callback.
3. Invoke the callback only after the discovery transaction has committed and all scan database cursors/locks that could block processing have been released.
4. Use a non-reentrant scheduling hook. Worker checkpoints must not recursively invoke the scanner's processing callback.
5. Separate processing failures from scan outcomes. A parser failure must not certify, invalidate or accidentally finalize directory absence evidence.
6. Recheck pause, cancellation, task coordination, owner validity and configuration changes at each return boundary.
7. Bound startup maintenance and `queue_outdated`; moving an unbounded full-index operation before discovery merely creates a new barrier.
8. Explicitly remove processing from scan callbacks when revised P7 lands. Keep checkpoint hooks only for progress, cancellation and committed observation bookkeeping.

“A user waits at most one document” is not a responsiveness target. A large PDF or a blocked read can consume an entire extraction timeout. Measure the longest non-yielding operation and provide cancellation/checkpoints at existing safe child-process and embedding-batch boundaries. A time budget checked between documents does not preempt a document.

C's 10% total-throughput regression limit is a provisional budget, not a correctness rule. First-useful-search latency and interactive responsiveness take precedence over a small loss in bulk throughput. Measure the trade-off on real models and formats; the stub test proves ordering only.

### 2.3 P4/P5: absence is a reversible observation, not a tombstone

Use a distinct presence state such as `absent_pending`, retaining the prior representation. Reserve `deleted_at`/ordinary tombstone semantics for actual catalogue retirement. Overloading `deleted_at` makes every cleanup, rebuild, workspace-removal and older-reader path responsible for understanding an exception. That is a larger correctness surface than one explicit presence predicate.

If existing schema constraints force reuse of `deleted_at`, all readers and destructive consumers must be audited and the old writer must be blocked. The recommended design is the separate presence state.

After a **complete successful direct-child enumeration**, a previously known child not seen in that enumeration becomes an absence candidate. Confirm the path through the existing safe filesystem adapter. Distinguish:

- Definitive absence under a reachable, verified parent: hide the occurrence and retain its artifacts.
- Access denied, sharing failure, offline/remounted volume, interrupted listing or unknown error: mark unavailable/unknown; do not infer deletion.
- Reparse or exclusion policy change: apply the corresponding policy/availability transition; do not infer an ordinary deletion from lack of traversal.

An unavailable path should not appear as current normal content. Its cached metadata can appear only in an explicitly labelled unavailable view if the existing product contract permits that. Unavailability never authorizes vector destruction.

An incomplete listing must not mark unseen children absent. Persist seen observations in batches, but make the directory-completion marker and absence-candidate generation depend on a successful end-of-listing. Large-directory candidate processing can be paged after that marker, retaining the listing-attempt identity.

### 2.4 The A → B move, precisely

There are two timings hidden inside this example:

- **A was listed before the move.** That listing contains the file. Syami has not observed the disappearance. It may retain the old result until another observation; it must not claim deletion freshness it lacks. If B is subsequently discovered, checking the old path and the volume-qualified identity can resolve the move directly.
- **A is listed/revalidated after the move, before B is listed.** The old occurrence becomes `absent_pending`, hidden from normal search, while SQLite retains its identity, versions and digest and LanceDB retains its data.

The second case then proceeds as follows:

| Event | SQLite | LanceDB | Search |
|---|---|---|---|
| Absence at A confirmed | Preserve document ID; record absence evidence and unresolved move hold | Keep prior content and filename rows | Old occurrence excluded |
| Source scope finishes; B remains unchecked | Keep the hold open | No deletion of held representations | Still excluded |
| Eligible B observed with unambiguous same-object identity | Atomically update occurrence path/scope, invalidate path-dependent fields, clear absence hold; validate content reuse | Reuse content vectors when validated; repair path projections and filename representation as required | Admit only via current SQLite membership and valid representation |
| B has changed content | Same document continuity where justified, but new desired content revision | Old content retained but ineligible; publish replacement later | Metadata may be visible under existing rules; old content is not normal current evidence |
| Destination remains ambiguous/unreadable | Preserve candidate; queue reconciliation/backoff | Keep artifacts | Do not expose the missing old path |

**Source-scope completion is insufficient.** Moves can cross scan scopes on the same volume, and a move can land in a folder already visited. The resolution domain must cover the relevant enabled roots on that volume, with revalidation of earlier observations. A scope merge or root-policy edit must invalidate the old completion proof.

Do not spend a full-drive scan proving every single absence independently. Coalesce candidates into bounded reconciliation rounds (§5.4). Finalization is delayed; normal search hiding is prompt once absence is known.

During a validated move, reuse of **content** does not imply no work whatsoever. Filename embeddings, lexical path data, workspace predicates and derived filter fields may need updating. A stale LanceDB scope/path prefilter can silently lose the moved result even if final SQLite admission prevents leakage. Test both false positives and false negatives until the derived projection is synchronized.

### 2.5 Identity matching must be qualified and conservative

Use the existing stable application document ID. Treat a filesystem identity as a volume-qualified observation from the verified adapter, not as an eternal primary key. Microsoft documents volume/file-ID comparison and explicitly allows reuse of file IDs over time [E1]. Python 3.12 permits `st_ino` values up to 128 bits depending on filesystem; this does not establish how Syami currently stores or obtains them [E2].

Required distinctions:

| Operation | Expected treatment |
|---|---|
| Rename / same-volume move | Preserve document continuity when identity is available, unique among eligible occurrences, old path is definitively absent and current observation validates the candidate |
| Copy | Separate occurrence/document; matching bytes do not transfer identity |
| Cross-volume move | New filesystem identity. Default to a new document unless an already-approved Syami task supplies reliable operation provenance; identical hashes alone cannot prove a move |
| Additional hard link | Separate path occurrence and workspace visibility; never collapse two extant paths into one |
| Delete/recreate at same path | New source observation even if size/mtime coincide; do not reuse stale content solely from metadata |
| Atomic editor save | Validate the resulting object and bytes; do not assume path continuity means object continuity |
| Old path unreadable | No confirmed absence, therefore no identity transfer based on absence |
| ID unavailable or ambiguous | Record observations separately and reconcile conservatively; extra processing is acceptable |

C's unique-hash fallback is a heuristic, even if there is exactly one match on each side. “Copy elsewhere, then delete the source” and “move across volumes” can produce the same observations. Preserve byte reuse only under a separately justified reuse policy; do not claim historical identity proof. For this plan, **do not extend cross-volume hash-based identity transfer**. If it is already a shipped contract, isolate it for an explicit compatibility decision and adversarial tests before changing it; retaining it must be labelled a heuristic, not a correctness guarantee.

Similarly, “a hard link never moves a row” needs an observable contract. If a second link is created and the first removed between observations, it can be indistinguishable from a rename of the same object. Require preservation of all simultaneously observed links and no merging of extant occurrences; do not promise to reconstruct unobserved operation history. Conservatively disable move transfer when known aliases make the match ambiguous.

Do not infer ID lifetime guarantees from a few successful trials. Repeated delete/recreate stress is useful evidence, not a proof against eventual reuse. Bound retained candidates, revalidate identity/metadata, and require digest confirmation before restoring a previously absent representation when continuity is uncertain. Never use these heuristics to relax file-operation target validation.

### 2.6 P6 resumability is currently unsafe

Persisting completed folders is useful. Skipping their files after restart is not sufficient for correctness:

- A new file in a completed folder remains undiscovered.
- An edited file keeps an obsolete representation.
- A deleted file remains visible until a later genuine rewalk.
- A file moved into a completed folder can be missed while its old occurrence is finalized elsewhere.
- A directory deleted and recreated at the same path can inherit another directory's completion marker.
- Permission failures saved in one segment can either be forgotten too early or protect a subtree forever unless they have resolution semantics.

The claim that lost progress “only costs time” is false when that table also carries error coverage needed for deletion safety. Progress is reconstructible, but losing it requires conservative invalidation and rebuilding evidence, not continuing finalization with missing facts.

Separate the logical scan/sweep from an execution session. A process ending closes its session and releases claims; a resumable sweep becomes suspended or remains open without an owner. Only legacy scans lacking adequate durable evidence are abandoned and restarted. P2 must not mark a valid P6 sweep irrecoverably failed.

Use a small durable directory-work table containing pending as well as completed work. A saved queue is not inherently more fragile than saved completion markers: both need path/identity validation. Relisting ancestors on every restart can remain a fallback, but it is not “resume at no cost.” Very large individual directories need incremental observations, an in-process iterator across slices, and safe restart-by-relisting if no durable OS cursor is guaranteed. Do not persist an arbitrary enumeration offset as if it were stable.

### 2.7 Publication needs a renewed proof, not necessarily a replacement

C's “nothing new to prove” is incorrect. Hiding/resurrection, null hashes, scope changes, cross-process ownership and resumed processing alter the conditions under which the existing publication is valid.

The existing live `row_version` selects derived output. It does not automatically record which **source observation** a pending attempt is allowed to publish. Define a compare-and-set contract over desired source revision, pipeline, index generation and current eligibility. Add `observed_revision` if the current fields do not already provide an equivalent monotonic guard. A digest by itself cannot represent a known dirty source before hashing or an intervening identity/policy change.

Under one verified owner, a simple monotonic revision plus attempt identifier is sufficient; a distributed lease system is unnecessary. Source opening, extraction and publication still need external-change validation. A before/after hash alone does not prove what a parser read if a file can change and change back during extraction. Verify stable-input handling; use a bounded immutable snapshot or equivalent handle-based stability where the current approach cannot establish it.

Reconcile before and after publication failures without requiring a scan to finish. However, startup must perform only essential recovery first. Whole-index cleanup, version summaries and compaction run in bounded, resumable maintenance slices.

### 2.8 Additional important corrections

| Finding | Required response |
|---|---|
| P1 locks only lane start | Inventory every index writer: rebuild, reconciliation, lazy FTS/index creation, optimisation, migrations and model/index switch. All derived writes need owner coordination. SQLite configuration/task writes may coexist transactionally, but must invalidate affected indexing work. |
| Multiple windows and file tasks | Audit lock ordering and task/index coordination across processes. A second window must not bypass an existing pause/approval protection merely because its own lane is inactive. Use existing boundaries; do not redesign completed file-task work. |
| P9 is too late | Move metadata-first discovery ahead of final resumability/scheduling acceptance, once dirty-state/publication guards exist. P0 selects budgets and migration detail; the architectural separation is needed for predictable full-system discovery. |
| P9 only nulls `content_hash` | Make stale eligibility explicit for all channels. Verify actual SQL null behaviour, image freshness and filename/content separation; “hash mismatch already rejects it” is not sufficient evidence. |
| P11 is entirely conditional | Bounded memory and maintenance yielding are essential. Specific indexes, summary caches and aggressive optimisations remain measurement-dependent. |
| P8 strict priority | Add aging and a guaranteed background share. Continuous changed-file or active-workspace work must not starve baseline discovery or reconciliation. |
| P10 stat is “a few milliseconds” | Unsupported for offline, slow or inaccessible paths. Keep optional, bounded and behind the filesystem adapter. Do not perform raw I/O in rendering. |
| P10 detects fresh content | It only checks selected candidates. It cannot discover missing relevant files, fix stale ranking, or detect same-size/same-mtime edits. Changes found there must use the same durable invalidation path. |
| P10 moves content to a stale group | Preserve the existing query contract: do not silently use known-stale content as current evidence. Any labelled stale view must already be authorized by that contract. |
| Fixed “full scan + 30 minutes” freshness bound | Not established under backlog, pause, offline media, repeated restart or non-yielding jobs. Report measured observation age and backlog; promise eventual convergence under stated operating conditions. |
| “Only USN closes the gap fully” | Incorrect. Watchers improve observation latency but can lose events [E3]; USN is also a change record, not a simultaneous live snapshot [E6]. Neither removes all races. |
| Rebuild suppresses processing | Make this explicit in status and benchmarks. Preserve safe rebuild semantics; do not claim first-result targets apply during a blocking rebuild unless tested. |
| Workspace exclusion deferred to scan end | Physical cleanup may wait; visibility and new opens must obey current policy immediately. Another workspace may still require the shared content. |

## 3. P0 refinement: the minimum decision-making evidence

P0 should produce a reproducible measurement report, an identity capability matrix and a small set of architectural decisions. Do not turn it into an open-ended benchmarking project. Measure the current implementation first; repeat the same harness after the bridge, metadata-first change and final scheduler. Baseline measurements cannot establish behaviour “after P3–P8.”

### 3.1 Minimum fixtures and method

| Fixture | Minimum purpose |
|---|---|
| Small realistic folder | A few hundred mixed supported documents, including useful known queries; measure first-run experience with actual MiniLM and representative extraction |
| Large mixed tree | 50k–100k entries with deep, wide and single-large-directory shapes; unsupported files, exclusions, long paths, errors and some large documents |
| Content-heavy subset | Thousands of actual text-bearing files, PDFs and OCR/image examples where available; real chunk counts and pipeline costs, not identical tiny text files alone |
| Scaled catalogue | 10k, 100k and 1m document rows with representative ready/pending/dirty/hidden proportions, overlapping workspaces and selective filters |
| Scaled derived store | Independently vary chunks, document versions and fragments. A 100k-document row fixture is not automatically a realistic vector workload |
| Restart/churn tree | Stable ground-truth operation log, completed and pending folders, intermittent unavailable paths, short sessions and controlled moves |

Use disposable fixtures and a copy of the actual catalogue for migration/scale characterization. Do not write to user source files. Record Windows/Python/SQLite/LanceDB versions, filesystem and volume type, processor/RAM, disk, antivirus configuration, power mode, model cache state and pipeline versions. No silent downloads. Warm/cold model startup and warm/cold filesystem cache are distinct; label cache treatment honestly. Repeat representative runs at least three times with fixed seeds/order, reporting median and tail behaviour rather than a single favourable run.

Use available Windows counters; avoiding a new dependency is reasonable. Measure the process tree, including extraction and model children. Parent-process working set alone substantially understates the footprint.

### 3.2 Required measurements and decisions

| Measurement | Required detail | Decision it informs |
|---|---|---|
| Time to first content-searchable result | From workspace acceptance to successful retrieval of a known content-only answer; distinguish first publication from independent-reader visibility and exclude filename-only hits | Does interleaving actually remove the user-visible barrier? |
| Time to first useful search | Several fixed queries whose relevant documents occur early, late and in active nested folders; time to first relevant hit, then recall@k over time | Does priority improve usefulness rather than just publish a trivial first file? |
| Discovery throughput | Entries/s and directories/s, elapsed time, supported/unsupported counts, identity probes, exclusions and SQLite time | Batch/time budgets and identity-probe cost |
| Source I/O | Actual bytes read and hash passes per file, separating enumeration, hashing, extraction and verification | Whether metadata-first saves work, and whether hashing is currently the dominant barrier |
| Extraction and embedding | Per-format/size-bucket extraction latency; chunks/tokens per second; embedding batches and model-load time; tail file latency | Worker bounds, scheduling yields and realistic remaining-work estimates |
| Resources | Aggregate peak private/committed memory and working set, CPU time/utilisation, read/write bytes, disk latency, temporary space and minimum free disk | CPU-only 8/16 GB feasibility; whether one worker still oversubscribes native threads |
| Interactive search | p50/p95/p99 end-to-end latency idle versus indexing, maintenance and rebuild; SQLite busy waits; same-process and independent-process readers | Scheduling share, reader refresh, lock/transaction size |
| Claims and workspace filtering | Claim p95, query plans, examined rows where measurable, membership/prefilter cost and peak allocation at 10k/100k/1m; changed/ready-heavy distributions as well as all-pending | Required indexes, whether priority materialization is justified |
| Reconciliation and summaries | Time, first-query delay, peak memory, allocations, pages processed and yield latency; missing store versus corrupt/unreadable store | Essential paging versus optional summary optimisation; startup service budget |
| LanceDB write amplification | Fragments/versions, rows per append, bytes written, index debt, query latency and compaction duration under realistic interleaved publication | Microbatch size and maximum publication delay; maintenance schedule |
| Unchanged rewalk | Metadata probes, content-read bytes, SQLite rows rewritten, WAL growth and wall time with stable files | Whether `last_seen` writes and repeated relisting dominate after hashing is removed |
| Resume efficiency | Repeated 30–120 second sessions, including a huge single directory; repeated entries/bytes, time to resumed publication, eventual coverage | Durable frontier and interrupted-directory restart policy |
| Freshness under churn | Edit-to-invalidation and edit-to-current-result latency, oldest unchecked directory, dirty backlog, quiescent convergence | Revisit fairness; whether a later watcher is warranted |
| Operational responsiveness | Pause/cancel/task handoff latency during hash, extraction, embedding, commit and compaction | Whether cooperative time slices satisfy the product, or a stage needs a smaller safe unit |
| Storage and retention | Held absent documents, old/live versions, WAL, staging and compaction headroom; cost of prolonged offline roots | Practical retention policy and low-disk behaviour |
| Safety counters | Known-stale admission, workspace leakage, premature artifact loss, unsolicited placeholder hydration, duplicated live revisions | Zero-tolerance release gates |

The first two rows are mandatory P0 outcomes, not measurements postponed until P3. Baseline time may be the entire scan duration; that is exactly the comparison needed.

### 3.3 NTFS identity experiments

Run these on actual Windows with the exact Python build and filesystem adapter. Log sanitized fixture-relative paths, adapter identity, volume identity, native handle-based identity for comparison, link count, timestamps, sizes and digest ground truth. The native comparison is a diagnostic experiment, not automatically a production API replacement.

| Experiment | Required variants and assertions |
|---|---|
| Rename | Same directory, case-only name, long name, destination already observed; identity continuity and correct path projection |
| Same-volume move | Across directories and scan scopes, both discovery orders, destination previously enumerated, source observed absent first |
| Cross-volume move | Two actual volumes; recognize identity change; test identical-copy-then-delete ambiguity rather than accepting hash match as proof |
| Copy | Same and different volumes, same bytes and preserved metadata; original document ID must not be stolen |
| Hard links | Both links present, add/remove one, rename one, multiple workspace memberships, create-link/delete-original between observations; preserve observed occurrences and document ambiguity |
| Delete/recreate | Same path and different path, repeated cycles, same size/mtime, forced timestamp restoration; record any ID reuse and ensure no metadata-only resurrection |
| Atomic save | Real representative editor save plus replace/rename patterns; confirm which source object survives and that stale attempts cannot publish |
| Unreadable paths | Denied source, denied destination, sharing violation, unreadable ancestor; these are not not-found |
| Volume lifecycle | Disconnect/reconnect removable media where supported; mount/drive-letter change and different media at the same letter; never use the letter alone as identity |
| Attribute/path hazards | Cloud placeholder becoming local or dehydrated, reparse substitution, directory replacement, supported case-sensitive directory behaviour; retain existing safety guards |
| Missing/unsupported identity | Adapter fallback on supported non-NTFS media; no automatic identity transfer based on zero/unknown IDs |

Check storage width and serialization: an unsigned 64-bit or 128-bit identifier must not be truncated into SQLite's signed integer range. Existing volume serial/file-index storage may already handle this; verify before changing it. Store a lossless canonical encoding if needed.

P0 must conclude one of: enable identity transfer for verified conditions; enable it with conservative exclusions; or retain separate rows and defer the fast path. Failure to validate move optimization must not block progressive indexing itself.

### 3.4 P0 output and acceptance

The report must specify the initial discovery slice, processing slice, maximum embedding batch, maintenance page size, resource envelope and interactive-latency targets for the tested machine. Derive these from measured stage tails; do not select a millisecond budget that a single non-yielding operation routinely exceeds.

Use hard correctness gates and explicit provisional performance budgets. Record baseline and target values before implementation. Require improvement in first-useful-search latency on the large fixture, no starvation, bounded memory at increasing catalogue size, and no material unexplained search-latency regression. Keep C's 10% bulk-time threshold only if the measured trade-off supports it. No universal seconds-to-index promise is justified.

Also verify the SQLite runtime actually shipped. Current SQLite documentation describes a WAL-reset race fixed in 3.51.3 and specified backports [E5]. The old experiment version quoted in R does not prove the current runtime is affected; a fixed maintained runtime is a dependency check, not a database redesign.

## 4. Required data model and invariants

This is a logical schema contract, not a demand to create every field under these names. Map it to existing fields and adapters first. Add only missing semantics, with a documented equivalence if an existing field supplies them.

### 4.1 Minimal durable concepts

| Concept | Required durable information | Why |
|---|---|---|
| Document/path occurrence | Stable document ID, normalized path and parent key, volume-qualified source identity when available, availability/presence, observed metadata | Shared indexing without conflating identity and visibility |
| Source/desired revision | Monotonic observation revision or proven equivalent, known source digest and its revision, desired pipeline/index signature | Dirty-before-hash and obsolete-attempt rejection |
| Published representation | Existing live content/filename versions, indexed digest/pipeline and any coverage limits; separately tracked visual validity | A published vector version is not the source-observation revision |
| Processing claim | Existing pending/processing/retry state, attempt identifier and expected source revision/pipeline/index | Restart recovery and idempotent publication; no second content queue required |
| Scope configuration | Scope ID, roots/policy generation and validated volume binding | Old scans cannot finalize a changed topology |
| Sweep | Sweep ID, configuration generation, open/suspended/completed/abandoned state, coverage outcome and timestamps | Resumable logical work distinct from a process session |
| Directory work | Directory path/identity when known, sweep/pass ID, pending/enumerating/enumerated/error state, attempt ID, successful enumeration time, revisit reason/due state | Durable frontier, enumeration evidence and later freshness work |
| Error/coverage evidence | Affected path/subtree, error class, attempt, first/last observation and resolution status | Errors protect against deletion until successfully resolved |
| Absence hold | Document ID, parent enumeration evidence, absence-confirmed time, resolution domain/round and hold reason | Hidden occurrence remains available for conservative move resolution |
| Maintenance progress | Bounded reconciliation cursor/pass identity, protected held/active versions, retry state | Repair without startup-scale memory or repeated full restarts |

Directory progress and error evidence can share tables if the schema supports their independent lifecycles. C's primary key `(scan_id, path)` with only one `kind` value cannot, by itself, describe completion, a later dirty event and historical/resolved error evidence. Do not prescribe `WITHOUT ROWID` before the access pattern is clear.

`first_seen_scan_id` is useful provenance but must not restrict all move candidates to one scan: a destination can be discovered in another scope/session. `dir_key` is useful and should be indexed. Backfill it safely before enabling absence queries that depend on it.

### 4.2 Orthogonal states

| Axis | States / interpretation |
|---|---|
| Presence | `present`, `absent_pending`, `unavailable`, `retired`; policy exclusion is recorded separately |
| Processing | `pending`, `processing`, `ready`, `retry_wait`, `failed`, `unsupported`; existing equivalent names may remain |
| Validity | `current_for_observation`, `dirty`, `not_built`; filesystem observation age remains separate |
| Directory enumeration | `pending`, `enumerating`, `enumerated`, `error`; an enumerated row can also require a revisit |
| Sweep execution | `open`, `suspended`, `completed`, `abandoned`; completed has a separate clean/with-gaps outcome |
| Freshness | Last successful observation, known dirty/revisit work, continuity-gap marker and unresolved errors; do not use a permanent `fresh=true` |

For example, an absent file can retain a formerly ready representation. That does not make it searchable. A present file can be pending with no content representation. A completed sweep can have unreadable subtrees and an outstanding revalidation backlog.

### 4.3 Required transition rules

| Trigger | Atomic catalogue effect | Subsequent action |
|---|---|---|
| New eligible local file observed | Create/update shared occurrence, record observation, create/coalesce pending work | Hash/process when scheduled |
| Meaningful metadata/identity change observed | Advance source revision; mark affected content/visual representations ineligible in the same commit | Stable validation; reuse only if digest/pipeline proves valid |
| Metadata unchanged on ordinary rewalk | Update observation/coverage as needed; do not enqueue duplicate extraction | Remain current for known observation; no claim of byte-level verification |
| Confirmed absence after successful listing | `absent_pending`, invalidate normal admission, retain source and representation references | Start/coalesce move-resolution hold |
| Access/volume failure | `unavailable` or unresolved coverage gap; preserve data | Backoff and retry; never infer deletion |
| Absent path reappears | Validate identity and current bytes/pipeline before restoring content; advance observation as needed | Reuse retained vectors after validation or process new content |
| Validated same-volume relocation | Atomically transfer the eligible occurrence and update membership/path state; invalidate path-dependent output | Reuse validated content and repair derived filename/filter projections |
| Workspace removed or exclusion edited | Apply new visibility/policy immediately; preserve shared data needed by another workspace | Cancel unneeded work and clean unreferenced artifacts only under current policy |
| Process interrupted | Ownership ends; processing attempts abandoned; directory attempts remain incomplete | Recover claims, relist incomplete directories, resume sweep and schedule gap revalidation |
| Desired state changes during processing | Prior attempt loses publication eligibility | Discard/clean obsolete output; newest desired work remains pending |
| Confirmed retirement policy satisfied | Mark retired in SQLite, leaving enough cleanup intent | Idempotent derived deletion then eventual row cleanup |

Repeated source changes should not consume the same retry budget as parser failures. Use a quiet-period/backoff state for unstable sources, with a visible reason and fair revisits; otherwise a frequently saved file can spin indefinitely or exhaust retries without a real processing fault.

### 4.4 Invariants to encode in tests and review

1. **Authority:** only SQLite selects the live admitted representation and current workspace visibility. A vector's presence is not permission to return it.
2. **Single owner:** one owner publishes/repairs/optimizes each data directory; losing owner status prevents further publication. Read-only sessions do not initialize mutable vector indexes opportunistically.
3. **No lost committed work:** every committed eligible observation is represented by current output, durable pending/retry state, or an explicit terminal/unavailable reason.
4. **No stale-known publication:** an attempt cannot publish if its expected source revision, pipeline/index or eligibility is obsolete. Observation and invalidation commit together.
5. **Complete publication:** all required rows for a representation exist before SQLite points to it; no half-document is labelled fully indexed.
6. **At-least-once computation, one live revision:** crashes may repeat extraction/embedding. At most one current representation per channel is admitted. “No duplicate processing ever” is not a feasible general crash guarantee.
7. **Absence is not destruction:** interrupted enumeration, missing progress, offline media and unresolved access errors cannot authorize retirement.
8. **Moves preserve visibility:** candidate reuse never merges distinct extant paths, leaks membership, or bypasses file-operation revalidation.
9. **Resume is not freshness:** a completed directory observation survives restart as history, while its revisit requirement remains independently schedulable.
10. **Policy is immediate:** mandatory exclusions, Syami's own directory, placeholder guards and workspace permissions are checked before opens and again before publication/admission as applicable.
11. **Bounded work:** discovery, processing buffers and maintenance allocations are bounded by configured page/batch/file limits rather than total catalogue size.
12. **Conditional convergence:** if selected roots become readable and sufficiently quiescent, and the application receives enough runtime, fair sweeps and retries converge to their eligible contents. No promise is made about unobserved changes while Syami is stopped.

Do not require an old test to remain byte-for-byte unchanged if it encodes obsolete internal counts or status names. Preserve its safety proposition and document any stronger replacement. In particular, distinguish destroying held live artifacts because of an incomplete scan from safely cleaning unrelated obsolete publication attempts.

## 5. Coherent execution and recovery protocol

### 5.1 Ownership and startup

1. Validate schema compatibility **before any mutating recovery**. Acquire the existing-style data-directory indexing lock for index ownership; coordinate migration ownership as well.
2. Other sessions search/status normally with tested reader refresh. Mutating commands either use established safe coordination or report that they require the owner; do not silently claim work was started.
3. Under exclusive indexing ownership, recover abandoned claims and unfinished publication state. Reuse published artifacts when valid; otherwise requeue. Close the execution session, not the resumable sweep.
4. Mark in-progress directory enumerations for relisting. Preserve successful historical observations and unresolved errors. Record an observation gap and enqueue revalidation of previously visited areas, alongside unfinished discovery.
5. Service existing eligible processing promptly. Schedule broader reconciliation in pages; gate only affected representations if immediate validation is required. Do not delay all useful work behind a whole-index summary.

OS lock release handles a dead owner but not a live hung owner. Expose owner status and an ordinary close/restart path; do not steal a live lock because a wall-clock timeout passed. Ensure extraction children cannot retain unintended ownership handles after the parent dies.

### 5.2 Final scheduler, replacing the P3 bridge

The owner repeatedly selects a bounded unit of discovery, content processing, image work or maintenance using measured budgets and fairness. Pending content is eligible on the first iteration; discovery is not a prerequisite.

- Reserve service for old background discovery and revalidation even during continuous high-priority work.
- Boost explicitly selected workspace subtrees and pending documents; coalesce repeated boosts rather than duplicating jobs.
- Age pending work so recency ordering cannot starve old documents. Changed known files deserve prompt invalidation, but their costly reprocessing must not monopolize the lane.
- Keep incomplete directory iterators only in memory across ordinary slices. Persist all committed observations; on restart relist the incomplete directory idempotently.
- Check foreground task/pause conditions at safe substage boundaries. Enforce extraction timeouts and resource limits independently of scheduler time budgets.
- Batch vector appends by rows/bytes plus a maximum publication delay. Do not wait for a large batch before publishing the first useful document.
- Run compaction separately from ordinary publication; respect active readers and held versions.

Use one initial processing worker and measured native-library thread limits. On 8 GB systems, aggregate model/child memory and low-disk headroom matter more than worker count alone. Reuse existing LLM/CLIP memory coordination rather than reopening model architecture. CPU-only operation is the baseline; GPU tuning is outside the essential sequence.

### 5.3 Resumability with rolling revalidation

Use two logical classes of directory work in the same durable mechanism:

1. **Baseline work:** directories not yet successfully enumerated for the current scope configuration.
2. **Revalidation work:** previously enumerated directories due because of restart gaps, explicit scan, age, policy/topology changes or known hints.

On restart, preserve baseline progress and enqueue a gap-revalidation round. Do not synchronously throw away all work and start the tree from zero; equally, do not skip completed files indefinitely. Give both classes a guaranteed share so repeated short sessions advance both coverage and freshness.

For each directory attempt, validate the current directory and traversal policy. Stream metadata observations and newly found child-directory work in bounded commits. A committed completion marker must imply all observations from that successful listing are durable. If the attempt fails, keep earlier observations but do not authorize missing-child finalization from it. If the directory identity differs from the saved one, invalidate its inherited completion and descendant assumptions.

Previously completed directories are **fully re-enumerated at the metadata level** when revalidated, including file entries, not merely traversed to find subdirectories. Unchanged files avoid extraction and, under metadata-first mode, avoid full content reads. An unchanged directory timestamp is not sufficient to skip child-file verification.

There is a real limit to restart-by-relisting: if every session ends before a single enormous directory can finish one listing, its observations can accumulate but its enumeration/absence proof may never complete. The P0 single-directory experiment must expose this. Do not claim universal resumability at arbitrary session lengths. First reduce work inside enumeration and retain its iterator across ordinary scheduler slices; if the measured supported workload still fails, record that limitation and design a stronger platform-specific continuation or longer-running owner separately. A guessed persistent offset is not a safe shortcut.

A sweep can finish with a recorded coverage outcome while newer revisit work remains. Do not wait for a globally pristine filesystem state that ongoing edits can prevent forever. Status should distinguish “baseline enumeration complete,” “completed with gaps,” “content work pending,” and “revalidation pending.” Retain compact last-observation/error summaries after pruning detailed progress.

### 5.4 Move holds and final retirement

Use a **post-absence reconciliation round**, coalesced across candidates, rather than source-scope completion as the retirement trigger:

1. Keep a candidate hidden and preserve its referenced artifacts after confirmed absence.
2. Resolve it immediately if a later eligible observation supplies an unambiguous same-object match, regardless of which scope/session observed the destination.
3. For unresolved same-volume candidates, schedule a reconciliation round over the enabled eligible roots that could contain the object. The round must begin after the candidates' absence observations; directories visited before absence do not satisfy it. Candidates created after the round starts join a later round, so new churn cannot perpetually reset the old cohort.
4. Record completed listings and gaps for that round. Offline/denied candidate domains block identity-preserving finalization for the affected candidates; do not mark them clean by recording an error as “finished.”
5. At round completion, recheck the old path, current policy/scope generation and candidate matches. If still absent, apply a documented retention grace before retiring the catalogue occurrence and cleaning artifacts. The grace is a product/storage trade-off measured in P0, not proof of a move.
6. If a destination is found only after retirement, ordinary discovery indexes it. Zero re-extraction across arbitrarily delayed moves is not promised. Consider retaining small tombstone identity metadata longer than vector artifacts only if measured reuse warrants it.

This is conservative and avoids the supplied A→B failure when the filesystem settles. **Even a completed reconciliation round is not a simultaneous snapshot.** A file can move behind the walker again. Without stronger tracking, no finite grace or number of sweeps proves that an object never moved to an unobserved location. The explicit guarantee is: no destruction from partial/error-covered evidence, reuse while a valid candidate is retained, and eventual convergence after sufficient quiescence. Retiring an index occurrence never deletes a source file.

Do not hold all deletions forever because one unrelated root is offline. Track the relevant domain and reason per candidate; candidates with a potentially matching inaccessible same-volume area may need to remain unresolved. Provide a visible “cleanup deferred: location unavailable” condition. Under disk pressure, pause further indexing and offer the existing explicit data-removal choice; do not silently reinterpret absence as confirmed deletion. A later bounded-retention policy can trade reuse for space, but must say so.

During intermediate rollout, new reversible holds may be created before this collector exists, but their destructive cleanup must remain disabled. That temporary retention is safer than releasing P5's early finalization. The full feature is not accepted until the collector and restart tests pass.

### 5.5 SQLite/LanceDB publication and reconciliation

Keep the existing order: write complete new derived revision, commit SQLite's live pointer, then retire old revisions. Before making the pointer live, validate expected source revision, stable source digest, pipeline/index generation and current eligibility. Use the existing durable attempt metadata if sufficient; add only missing completeness/replay information.

| Interruption point | Required restart result |
|---|---|
| Observation committed, claim not taken | Work is claimable without another scan |
| Claim committed, extraction/embedding unfinished | Abandoned attempt requeued; duplicate computation allowed |
| Some derived rows written | Incomplete revision not admitted; remove/replay safely |
| All derived rows written, SQLite not published | Validate and publish if still current, or abandon and requeue |
| SQLite publication committed, cleanup incomplete | New revision usable; old revision cleanup retried |
| Absence hold committed | Hold and artifact references survive; cleanup respects them |
| Mid-reconciliation page | Replaying the page is safe; current/held/rebuild/reader-protected versions survive |
| LanceDB unreadable | Typed degraded state; never infer empty store or silently recreate it |

Paging must not change reconciliation correctness. Compare a stable bounded view or revalidate references before deletion; a page collected earlier must not delete a version that became protected later. The single lane simplifies writer ordering, but queries and configuration/task updates may still proceed. Keep database transactions short and do not hold them across parsing or model work.

Independent readers must refresh relevant LanceDB handles under a tested policy. Current SDK documentation exposes configurable read consistency and can leave cross-process checking disabled by default [E4]; verify the pinned release. SQLite admission can reject obsolete candidates but cannot retrieve new rows an old Lance handle cannot see. Do not solve visibility by weakening admission or workspace prefilters.

### 5.6 Nested workspace creation

Creating Semester over an already indexed Documents subtree should:

1. Commit the new workspace roots/exclusions under existing policy validation.
2. Reuse shared document IDs and current representations immediately through workspace membership. No content job is created solely because the workspace is new.
3. Raise priority for already pending/dirty eligible documents and for undiscovered or freshness-uncertain directories in Semester.
4. Invalidate any cached membership/filter set using the relevant policy generation.
5. Show available results with honest coverage/freshness status. A quick metadata verification may follow; full content re-indexing is unnecessary.

Removing Semester removes its visibility, not shared content still required by Documents. Exclusion in one workspace never globally deletes a representation another workspace includes. Derived path/filter synchronization after moves must preserve this algebra. These are regressions to test within the existing shared-index design, not new deduplication features.

Use component-aware path containment with tested Windows normalization; a prefix for `Documents` must not include `DocumentsOld`. If a newly included subtree was previously excluded by every workspace, it has no content to reuse and must be discovered. Directory renames must rebind descendant paths and memberships as well as the directory's own progress record; pending subtree repair must not admit stale paths under an old workspace.

## 6. Revised implementation sequence

### 6.1 Disposition of every original phase

| Original | Decision | Revised treatment |
|---|---|---|
| P0 | Retain and expand | Use §3, including useful-search, resource, identity, resume/churn and fragment measurements. Freeze provisional budgets and verification questions. |
| P1 | Retain and strengthen | One index owner plus writer inventory, migration compatibility, cross-window task coordination and tested reader refresh. |
| P2 | Split | Short startup claim/session recovery first; paged continuing reconciliation second. Preserve resumable sweeps. |
| P3 | Retain as temporary bridge | Initial processing before discovery, processing independent of callbacks, no transaction/re-entrancy hazards. Delete the processing callback in revised P7. |
| P4 | Modify and couple to P5 | Immediate insertion and conditional volume-qualified identity transfer; no new cross-volume hash identity promise. Coordinate row references and claimed destinations atomically. |
| P5 | Replace unsafe semantics | Distinct reversible absence; no same-metadata resurrection; no source-scope finalization. Hold destructive cleanup until the reconciliation-round protocol exists. |
| P6 | Redesign | Durable directory frontier and attempt/error evidence; resume unfinished work and fairly revalidate completed directories. Separate sweep/session/freshness. |
| P7 | Retain after revised P6 | Explicit bounded scheduler, immediate service of pending work, fair maintenance and foreground yield. Remove bridge code and tests that depend on its location. |
| P8 | Retain with fairness | Active-workspace discovery and processing boosts plus aging/background share; do not skip stale completed directories. |
| P9 | Move earlier | Implement after source-revision/absence guards, before final P6/P7 acceptance. Preserve valid hash reuse and rebuild compatibility. This is core scope, not speculative acceleration. |
| P10 | Defer | Optional bounded candidate revalidation after core acceptance; prove latency, error behaviour and query-contract compatibility. |
| P11 | Split and move | Boundedness goes into early recovery and later scheduler; index/summary/compaction tuning remains benchmark-dependent. |

### 6.2 Execution order for Claude

Implement the following sequence as reviewable changes. A stage may need several commits; “one phase per commit” must not force identity, migration and collector changes into an unreviewable patch. Preserve completed M1–M6 contracts and run their regression sets; do not redesign or re-evaluate their product decisions.

| Stage | Objective and technical scope | Dependencies / complexity | Main risk | Exit criteria and benefit |
|---|---|---|---|---|
| S0 — Evidence and contracts | Revised P0; map existing claim/publication/identity fields to §4; enumerate all mutators and destructive paths; record decisions on freshness and identity ambiguity | None; medium | Benchmarking only convenient tiny files | Reproducible baseline, identity matrix, budgets, compatibility findings; implementation questions resolved or conservative fallback selected |
| S1 — Ownership and safe publication prerequisites | P1; schema/version gate; verify or add source-observation/attempt guards; preserve existing stable-input validation or close demonstrated gap; coordinate readers and task boundaries | S0; medium–high | A writer bypasses the lock or old attempt publishes | Two-process ownership, policy/source invalidation and publication interruption gates pass; clear single-owner contract |
| S2 — Fast recovery and bounded maintenance | P2 plus essential P11: recover claims independently of scans; distinguish legacy abandoned scans from resumable sweeps; page summaries/cleanup and retain explicit protected versions | S1; medium | Startup blocks on whole-index work; cleanup loses held/live rows | Pending work resumes promptly with no scan; memory bounded at scale; real termination at publication/cleanup boundaries converges |
| S3 — Early useful results bridge | Revised P3 using existing scanner; processing slice before scan and after committed batches; independent idle/pending path; no re-entrant worker scheduling | S2; medium | Callback retains transactions or long extraction blocks interaction | Real-model content result before scan end, bounded foreground delay, existing pending work served with empty/failed/no scan; label bridge temporary |
| S4 — Immediate observations and reversible absence | Revised P4/P5 together: insert all scans incrementally; parent enumeration evidence; volume-qualified move matching; separate absence hold; path/membership synchronization; successful reappearance validation | S1–S3; high | False transfer, destructive legacy cleanup, dangling claimed duplicate | A→B and ambiguity matrix pass across scopes; holds survive restart; no destruction of new holds until S6 collector lands |
| S5 — Metadata-first discovery | Revised P9: defer hashing, explicit dirty revision, safe unchanged-byte reuse, placeholder/local transition, extractor availability and rebuild signatures | S4; high | Null-hash paths incorrectly admit or strand documents | Metadata discovery reads no file payloads; touched-unchanged files avoid extraction after stable hashing; same-metadata replacement remains protected; rebuild and visual validity tested |
| S6 — Durable traversal and final scheduler | Revised P6/P7: pending directory frontier, listing attempts, gap revalidation, sweep/session separation, post-absence rounds/collector, bounded fair loop; **remove P3 processing callback** | S5; high | Skip-old-folder bug; collector closes early; restart starvation | Dynamic and static restart fixtures converge; post-absence domain checked before retirement; callback processing gone; baseline and revisit work progress in repeated short sessions |
| S7 — Workspace priority and product status | Revised P8: bounded boosts, aging, coverage/freshness counts, pause/cancel/status semantics, measured remaining-work estimates | S6; medium | Starvation, cached membership leakage, misleading progress | Semester reuse without content work solely for membership; prompt discovery of uncertain subtree; background fairness; current/partial/gap labels verified |
| S8 — Scale acceptance and measured tuning | Rerun P0; remaining P11 indexes, microbatch/compaction tuning only where measurements require; verify deployment on ordinary CPU-only Windows hardware | S7; medium, evidence-dependent | Synthetic success hides RAM/I/O or independent-reader failure | Small/large/restart/concurrent-search suite passes with recorded budgets; document limits, then release core plan |

The source-revision and compatibility groundwork is deliberately before progressive publication. If existing code already establishes those guarantees, S1 documents and tests the equivalence rather than rebuilding it.

S4 may temporarily retain more hidden artifacts; it must not ship with an unbounded silent retention promise. Until S6, expose that cleanup is deferred and retain existing storage safeguards. Release the complete absence/resume feature only after S6.

No additional confirmation is needed merely because C labels P9 an approval gate: the current task requests architectural review, not implementation, and this report recommends P9 as essential scope. Actual source changes remain outside this review. A future implementation instruction can authorize the agreed sequence directly.

### 6.3 Deferred decisions

- **P10:** only after end-to-end latency and candidate-validation semantics are demonstrated. It is not a substitute for revalidation.
- **Watchers:** add only if measured scan-only freshness/revisit cost misses product needs. Use hints plus reconciliation, including overflow and downtime recovery. Keep the core ready to enqueue hints without making watchers a dependency.
- **USN:** defer until volume-scale evidence shows a substantial gap that simpler notification/reconciliation cannot meet.
- **Extra workers, GPU tuning, persistent priority materialization, summary caches:** independently gated by measured bottlenecks and resource limits.
- **Cross-file embedding deduplication, shared physical chunks, object/alias schema:** out of scope.
- **System-drive root enablement:** a separate product-policy change. C and R document current refusal of the system drive. Establish these engine guarantees first, then validate mandatory exclusions and approved coverage; do not quietly expand root eligibility in a scheduling refactor.

## 7. Testing requirements and release gates

### 7.1 Process termination must be real

Use a controller process that starts Syami against a disposable fixture, waits for a durable test barrier or externally observable event, and forcefully terminates the actual indexing owner without running application shutdown handlers. Restart using the normal startup path and a fresh process. Injected exceptions remain useful unit tests but cannot establish OS lock release, WAL recovery, child lifetime or persisted frontier correctness.

Exercise at least these barriers:

1. Before and after a discovery batch commit.
2. After discovering children but before marking their parent enumeration complete.
3. Mid-large-directory listing, before any successful end-of-listing marker.
4. After a claim commit, during extraction and during embedding.
5. After partial LanceDB write, after complete derived write but before SQLite publication, and after publication before cleanup.
6. After hiding an absent occurrence and before its destination is visited.
7. During a move/path projection update and during cleanup of obsolete versions.
8. Mid-reconciliation page and mid-schema backfill.
9. After directory completion, then mutate that directory while the process is down before restarting.
10. During index rebuild/switch with pending observations and held absence candidates.

Assert convergence after the source tree becomes quiescent, preserved live/held artifacts, no stale-known admission, no lost pending work and exactly one admitted live revision per channel. Count redundant computation by fixture source version/operation lineage, **not only by document ID**: deleting one ID and reprocessing under another must not hide waste.

Also test the owner dying while a second session has an active query. Confirm lock takeover, safe reader visibility and no orphan child retaining the lock. Repeated crashes must not increment genuine parser-failure attempts or indefinitely reset the same oldest directory.

A process kill is not a power-loss test. Before making power-loss durability claims, use a separate controlled VM/Windows hard-reset experiment and verify actual SQLite synchronization and LanceDB durability settings. Do not imply the subprocess suite proves hardware-cache survival.

### 7.2 Dynamic filesystem and identity matrix

| Scenario | Required assertion |
|---|---|
| Add/edit/delete in a completed folder during downtime | Gap revalidation finds it; completion marker does not suppress file observations |
| Move from enumerated A into unvisited B | After confirmed absence, old result hidden and artifacts retained; destination resolves before retirement |
| Move from unvisited A into previously enumerated B | Revisit B; source-scope completion cannot destroy the candidate first |
| Move across enabled scopes on same volume | Resolution is not limited to `first_seen_scan_id` or the source scope |
| Destination outside all selected roots | No search leakage outside scope; old occurrence eventually retires under policy; no promise of discovering the external destination |
| Recreate a directory at the same path | Old directory completion/child evidence is not inherited blindly |
| Directory renamed during enumeration | Partial observations retained; no successful complete listing inferred; new location reconciled safely |
| Whole directory moved across workspace boundaries | Descendant occurrences and membership converge together; old-path results are not admitted while derived projections lag |
| Error then success, success then error | Resolved error clears its protection only with new evidence; new error blocks unsupported finalization |
| Drive disconnect or permission loss | Availability gap, no mass deletion or hydration |
| Duplicate bytes plus delete/copy | No unjustified identity merge; test cross-volume ambiguity explicitly |
| Known hard links in separate workspaces | Both visible only where eligible; an observed content change invalidates affected known aliases; no shared-chunk implementation required |
| Same-size/same-mtime changed bytes | Explicit test documents ordinary metadata-scan limitation; stable processing/reappearance validation must not falsely certify old content |
| Source changes and changes back during extraction | No publication of text that cannot be tied to the validated bytes |
| New exclusions or workspace removal during extraction | Current policy wins; another workspace's shared data survives |
| Scope merge/split during a suspended sweep | Old completion cannot finalize new topology; jobs and hold references remain valid |
| Online-only/local/dehydrated transitions | No unsolicited data recall; typed pending/unavailable state; all open paths use the guard |
| Junction/symlink substitution | Existing no-follow and safe-operation constraints remain intact |

For known hard-link aliases, content invalidation can fan out through the existing identity lookup without merging path rows. If unknown aliases exist outside indexed scope, do not claim the catalogue tracks them.

### 7.3 Search and scheduling tests

- Verify content-only fixture queries through the actual retrieval/admission stack, not just `ready` flags or vector counts.
- Search continuously through independent SQLite connections and separate LanceDB handles/processes while discovery, publication, move repair and cleanup run.
- Include new rows not yet covered by an optimized secondary index. Search must not omit them because a fast mode only searches indexed fragments.
- Confirm active workspace membership remains exact during overlapping-root changes and deferred path synchronization. Keep the documented prefilter strategy; do not replace it with retrieve-then-filter merely for speed.
- Test all-pending, all-ready, changed-heavy and error-heavy catalogues. Claim speed on a queue where every row qualifies is not enough.
- Generate continuous high-priority arrivals and prove old background work still receives service.
- Test no discoveries, no scans due, an unreadable first root and a very slow first file with pre-existing pending content. The pending queue must still progress.
- Test policy updates and publication between query retrieval and admission. Return only currently permitted valid hits under the query consistency contract.
- Validate incomplete-coverage wording and counts. A no-hit response must not imply the entire workspace has been searched while discovery or content processing remains incomplete.

Frozen M2/M6 and S6 evaluations remain regression gates. Passing them does not replace these tests. C's claim that P10 cannot affect evaluations is unproven: filesystem I/O, dropped hits and result ordering can change even when most fixtures are unchanged.

### 7.4 Resource and performance release gates

Run the P0 comparison at S3, S5 and S8. On at least one ordinary CPU-only Windows machine, establish:

- A relevant content result becomes available before full discovery completes, including an independent reader.
- Existing pending work starts without waiting for new discovery or full maintenance.
- Memory growth follows configured caches/batches and active models, not total document count. Report actual peak process-tree memory, not just an asymptotic claim.
- Search and foreground-operation p95/p99 remain inside the declared machine-specific budgets.
- Repeated short sessions advance coverage and revalidation with bounded replay cost.
- Fragment/obsolete-version/WAL growth reaches a manageable steady regime under the selected maintenance budget.
- New, changed, absent, unavailable and unsupported counts reconcile without silent disappearance of work.
- All safety counters in §3.2 remain zero in the exercised scenarios.

Do not advertise 8 GB suitability based solely on a 32 GB machine with an artificial worker cap. If an actual constrained machine is unavailable, state the hardware gap rather than certifying it.

## 8. Migration, downgrade and implementation risks

### 8.1 Migration requirements

1. Verify the current schema and migration framework; C's proposed numbers 11–13 and “repeatable” behaviour are not independently established. Adding `interrupted` may require a schema change if a CHECK constraint or typed mapping restricts values.
2. Quiesce relevant writers for migration. Keep a consistent recoverable backup of SQLite, index registry and derived-store state using supported backup/checkpoint procedures. Copying an arbitrary live database file alone is insufficient.
3. Backfill `dir_key` and new identity encodings in restartable batches. Track migration progress. Before enabling destructive queries, require backfill completion or a conservative fallback; NULL parent keys must not make files disappear from absence accounting.
4. Existing content hashes remain recorded digests of a prior observation. Do not relabel them as newly verified current bytes. Retain eligible live representations where contracts permit; schedule verification only when dirty/unknown conditions require it.
5. Adopt current rows without a blanket extraction/embedding rebuild. Nevertheless, do not promise that no row will need reprocessing: changed sources, incompatible signatures or incomplete old state may legitimately require it.
6. Abandon legacy incomplete scans that lack durable coverage/error evidence. Resume only new-format sweeps with compatible scope/policy generations. Never synthesize a completed directory record from an old scan's file counts.
7. Keep dangling-reference checks for rows merged or retired during move resolution. A “not yet claimed” destination can become claimed unless selection and transfer are serialized/transactionally guarded. Transfer or cancel all associated pending state safely; otherwise retain separate rows.
8. When roots fold into a minimal scan cover, preserve file identities and pending work, invalidate obsolete scan proofs and rebind hold domains. Resetting `last_seen_scan_id` alone is not a complete migration rule.

### 8.2 Reject the proposed downgrade contract

An older version deleting held vectors is not an acceptable supported downgrade outcome. It can lose reusable content while the source is temporarily inaccessible, invalidate resumed-state assumptions and trigger expensive recovery. “Search stays correct” is too narrow a definition of compatibility.

Set a minimum supported reader/writer format version and check it before normal startup, one-shot commands, rebuild and reconciliation. **A newly added marker cannot magically stop an already released binary that ignores it.** Verify whether existing older binaries reject unknown schema versions. If they do not, document the in-place downgrade as unsupported and use deployment/data-directory controls that prevent accidental opening of the migrated catalogue by that binary. Do not claim an unenforced refusal is protection.

The supported rollback is a tested application-and-data recovery procedure, or disabling new scheduling through compatible feature flags on the new schema. It is not “launch the old executable on new data.” Index rollback must not silently roll back the authoritative file-task journal relative to real filesystem operations performed since the backup. Preserve/reconcile that history through existing recovery rules; do not restore an old full database over later task executions merely to undo indexing changes.

### 8.3 Highest-risk regression areas

| Area | Risk and containment |
|---|---|
| Existing tombstone cleanup | New absence holds accidentally treated as ordinary deletion; audit every destructive consumer and include restart/downgrade tests |
| Rebuild and model/index switches | Old desired signatures, hidden rows or null hashes copied into a new live index; verify both channels and switch atomicity |
| Search filtering | SQLite membership updated before derived path filters; prevent forbidden hits and temporary unreported omissions |
| Cross-process coordination | Separate indexing/task locks acquired inconsistently or a second UI writes vectors; inventory and enforce lock ownership/order |
| Source validation | Hash stored from different bytes than extraction, or a known change ignored during publication; verify stable input and revision guard |
| Metadata-only scans | Same-metadata edits remain invisible without a further signal/content check; disclose limitation and retain explicit verification capability if required |
| Large directories | An attempt repeatedly restarts before completion; keep iterators across in-session slices and measure restart replay cost |
| Incomplete error evidence | Deleted progress interpreted as successful coverage; abandon finalization proof and rebuild conservatively |
| Low disk and maintenance | Retained versions, staging and compaction exhaust space; reserve headroom and pause new heavy work without deleting protected data |
| Native thread use | One Python worker still saturates CPU via embedding/parser libraries; bound and measure native threads and process-tree memory |
| Test maintenance | Preserving internal assertions blocks necessary state changes, or rewriting them hides regressions; preserve explicit invariants and add stronger scenario tests |

## 9. Final recommendation and implementation handoff

**Proceed with the single-owner, shared-index architecture after revising the plan. Do not implement the submitted P4–P6 lifecycle as written.**

The five highest-value corrections are:

1. Make pending content processing independent of discovery, including at startup and during scans that produce no records.
2. Separate directory enumeration history from freshness; resume unfinished work and fairly revalidate previously completed folders.
3. Introduce reversible absence with conservative same-volume identity matching and post-absence reconciliation before cleanup.
4. Establish source-revision publication guards and bounded recovery before broad interleaving and metadata-first discovery.
5. Measure useful search, independent-reader visibility, resource tails and crash convergence, not just scan throughput.

**Implement first:** revised P0, ownership/publication prerequisites and bounded startup recovery, then the temporary P3 bridge. Follow S4–S8 for the durable target. The bridge is an explicit migration step with a deletion criterion, not a second permanent scheduling mode.

**Defer:** USN, cross-file deduplication, shared physical chunks, additional workers and P10. Add ordinary filesystem notifications later only if measured freshness requires them. Keep system-drive policy expansion separate from engine correctness.

**Keep unchanged:** four layers, local-only processing, no telemetry or silent downloads, deterministic file-task validation/approval, SQLite authority, LanceDB as derived storage, existing models/chunking and workspace-sharing principles. Keep M1–M6 closed except for regression verification at their existing boundaries.

Before coding the dependent stage, Claude must establish these remaining facts from the repository and P0:

| Unresolved fact | Consequence if absent |
|---|---|
| Actual identity adapter, storage width and volume binding | Disable ambiguous move transfer; do not infer support from `st_ino` alone |
| Exact publication/claim and stable-input semantics | Add the minimal missing revision/completeness/input guard before progressive publication |
| All vector writers and task/index coordination paths | Extend ownership coverage without altering task approvals |
| Reader-handle refresh and prefilter implementation | Fix cross-session visibility and moved-result filtering before promising progressive reuse |
| Cleanup/rebuild treatment of hidden, unavailable and null-hash rows | Block new retirement behaviour until audited and tested |
| Existing schema compatibility enforcement | Select a real supported rollback/deployment strategy before migration |
| Actual per-stage time, memory and fragment costs | Set realistic slice/batch/resource budgets; change only demonstrated bottlenecks |
| Current scope-folding and workspace-policy invalidation | Preserve work and invalidate old coverage proofs during topology changes |

The recommended target is **one indexing owner operating a bounded fair loop over durable directory work and the existing document queue; metadata-first observations; explicit source validity and reversible absence; validated publication into LanceDB with SQLite admission; and rolling reconciliation that survives restart without pretending old enumeration is current truth.**

This plan is ready to guide implementation after the stated code-level checks. It does not claim empirical NTFS reliability, hardware readiness or benchmark improvements that have not yet been measured.

## 10. Official verification references

These references were checked for this review. They support platform facts; the state machine, sequence and acceptance criteria above are this review's architectural recommendations. R remains the primary broader research reference; a new general literature survey is unnecessary for this plan review.

| ID | Direct source | Narrow relevance |
|---|---|---|
| E1 | Microsoft: [BY_HANDLE_FILE_INFORMATION](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/ns-fileapi-by_handle_file_information), Members and Remarks | Volume-qualified IDs, link counts, filesystem-dependent identity and reuse over time; supports conservative identity policy, not eternal identity |
| E2 | Python 3.12: [os.stat and stat_result](https://docs.python.org/3.12/library/os.html#os.stat_result) | Windows stat-field behaviour, including up-to-128-bit `st_ino`; verify actual adapter and lossless storage |
| E3 | Microsoft: [ReadDirectoryChangesW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-readdirectorychangesw), Remarks | Notification buffers can lose detail; enumeration remains necessary after loss; watchers are hints with recovery |
| E4 | LanceDB: [Python SDK reference](https://lancedb.github.io/lancedb/python/python/), `connect`, read consistency and `checkout_latest` | Independent-reader refresh is explicit; current docs must be checked against the pinned package |
| E5 | SQLite: [Write-Ahead Logging](https://sqlite.org/wal.html), concurrency/checkpointing and WAL-reset bug sections | Short transactions and checkpoint behaviour; runtime version verification before multi-connection stress |
| E6 | Microsoft: [Change Journals](https://learn.microsoft.com/en-us/windows/win32/fileio/change-journals) | Volume change records are a possible future mechanism, not a requirement or a proof of a globally fresh snapshot |



