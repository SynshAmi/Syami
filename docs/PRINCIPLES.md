# Syami Principles

These principles govern every Syami design, implementation and experiment decision. They rank above every other document ([ARCHITECTURE.md](ARCHITECTURE.md) maps them). Changing a principle requires a decision record in results.md. Last amended 2026-12-03 (D-059: principles 3, 5, 7, 8 and 11).

## The principles

1. **Evidence over intuition.** A consequential choice needs measured support. Before deciding, define the alternatives, the metrics, the test conditions and the decision rule, then compare the alternatives under the same conditions. If the evidence is inconclusive, the decision stays open; a guess is never recorded as a fact.

2. **Decision traceability.** Every decision and experiment is recorded in results.md: the question, alternatives, setup, results, rationale, limitations and follow-up. Binding documents cite the record that supports each non-obvious statement.

3. **Product usefulness.** Optimise for what people need from their files (finding the right one, understanding what is there, organising it safely) and for trusting the result, not for technically interesting components. The capability scope is agreed with the owner (D-059; [PRODUCT.md](PRODUCT.md)), and a capability counts as done only when it works reliably and its evaluation is recorded.

4. **Efficiency.** Weigh latency, memory, storage, operational complexity and development effort together. Add no service or dependency without a measured need; prefer an in-process solution before a separate one.

5. **Usability and transparency.** Search behaviour and actions must be understandable. Ask the user only about ambiguity that materially changes results, and ask before searching. Label every alternative, broadened or degraded result with the reason it appears. Every change to files is shown exactly and approved by the user before it runs, and reported from what actually happened. Nothing happens silently.

6. **Preserve user meaning.** Never add constraints or words the user did not express, never reinterpret an explicit statement, and never relax a hard constraint without the user's opt-in. An uncertain interpretation never becomes a hard constraint.

7. **Privacy and local-first operation.** File contents, filenames, paths, queries, conversations and indexes stay on the user's machine. AI capabilities run on local models, and there is no cloud fallback. No cloud inference, telemetry or external service without an explicit, recorded justification. The only network use is a download the user explicitly approves. Private file contents are never sent to external models, including for evaluation.

8. **Reliability and recoverability.** Protect the user's files and indexed data. Syami never overwrites a file and never deletes one permanently; its file operations are journaled and undoable where the filesystem allows, and their limits are stated. Only a *confirmed* removal deletes a record: a failed scan, an inaccessible directory, a locked file or a failure to open a store is uncertainty, not absence. Never overwrite or delete valid data because of a transient failure; write new data before retiring old. Copies are distinct files. Recovery behaviour is explicit and tested.

9. **Separation of authority.** SQLite is the authoritative source for file identity, metadata and lifecycle state. LanceDB holds derived search representations that can always be rebuilt from SQLite and the files. Displayed metadata comes from SQLite.

10. **Graceful degradation.** A failed component or channel must not corrupt data or produce misleading results. Degraded behaviour is reported to the user, and a failure is never presented as an empty result.

11. **Simplicity and scope control.** Choose the simplest approach that meets the requirements. Agreed capabilities are not cut for simplicity's sake; their design avoids speculative abstractions, generic frameworks and edge-case logic without evidence of a real need. Capabilities outside the agreed scope follow D-047.

12. **Reproducibility.** The same query, plan and index snapshot produce the same results. Experiments record data versions, code commit, configuration, hardware and random seeds; any model is pinned by file hash and settings.
