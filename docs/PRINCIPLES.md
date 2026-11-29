# Syami Principles

These principles govern every Syami design, implementation and experiment decision. They rank above [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md), [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [CODING_RULES.md](CODING_RULES.md) and [results.md](results.md). Changing a principle requires a decision record in results.md.

## The principles

1. **Evidence over intuition.** A consequential choice needs measured support. Before deciding, define the alternatives, the metrics, the test conditions and the decision rule, then compare the alternatives under the same conditions. If the evidence is inconclusive, the decision stays open; a guess is never recorded as a fact.

2. **Decision traceability.** Every decision and experiment is recorded in results.md: the question, alternatives, setup, results, rationale, limitations and follow-up. Binding documents cite the record that supports each non-obvious statement.

3. **Product usefulness.** Optimise for finding the right file and trusting the answer, not for technically interesting components. V1 is a deliberately narrow feature set that works reliably.

4. **Efficiency.** Weigh latency, memory, storage, operational complexity and development effort together. Add no service or dependency without a measured need; prefer an in-process solution before a separate one.

5. **Usability and transparency.** Search behaviour must be understandable. Ask the user only about ambiguity that materially changes results, and ask before searching. Label every alternative, broadened or degraded result with the reason it appears. Nothing happens silently.

6. **Preserve user meaning.** Never add constraints or words the user did not express, never reinterpret an explicit statement, and never relax a hard constraint without the user's opt-in. An uncertain interpretation never becomes a hard constraint.

7. **Privacy and local-first operation.** File contents, queries and indexes stay on the user's machine. No cloud inference, telemetry or external service without an explicit, recorded justification. Private file contents are never sent to external models, including for evaluation.

8. **Reliability and recoverability.** Protect indexed data. Only a *confirmed* removal deletes a record: a failed scan, an inaccessible directory, a locked file or a failure to open a store is uncertainty, not absence. Never overwrite or delete valid data because of a transient failure; write new data before retiring old. Copies are distinct files. Recovery behaviour is explicit and tested.

9. **Separation of authority.** SQLite is the authoritative source for file identity, metadata and lifecycle state. LanceDB holds derived search representations that can always be rebuilt from SQLite and the files. Displayed metadata comes from SQLite.

10. **Graceful degradation.** A failed component or channel must not corrupt data or produce misleading results. Degraded behaviour is reported to the user, and a failure is never presented as an empty result.

11. **Simplicity and scope control.** Choose the simplest approach that meets measured requirements. Add no edge-case logic, format, operator or feature without evidence of a real need.

12. **Reproducibility.** The same query, plan and index snapshot produce the same results. Experiments record data versions, code commit, configuration, hardware and random seeds; any model is pinned by file hash and settings.
