"""D-131: build the ablation set (`ablation_v1.jsonl`) and freeze it (`ablation_v1.sha256`).

Written before any configuration was run on it. Relevance for corpus items comes from the corpus plan itself
(syami_eval.corpus.plan_corpus): a document whose text contains the fact a query paraphrases is grade 2, any other
document on that topic grade 1. No search output is used to make the gold. The queries were written by the
developer (Claude) for D-131, not by independent people: the report says so.

Each item is a short conversation. A turn with "expect": null sets up context and is not scored.

    .venv\\Scripts\\python eval\\d131\\build_set.py          writes the set once; refuses to overwrite a frozen set
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / "src")]

import fixture  # noqa: E402  # pyrefly: ignore[missing-import]
from syami_eval.corpus import TOPICS, plan_corpus  # noqa: E402

OUT = HERE / "ablation_v1.jsonl"
FROZEN = HERE / "ablation_v1.sha256"

# (topic key, index of the fact sentence paraphrased, query). No topic name words in the query.
INDIRECT = [
    ("word_embeddings", 0, "the notes explaining how each word gets turned into a vector learned from which words appear together"),
    ("word_embeddings", 5, "the file with the king minus man plus woman analogy example"),
    ("pdf_parsing", 2, "how do you get text out of scanned pages that are just images"),
    ("pdf_parsing", 1, "the document about multi-column layouts messing up the reading order"),
    ("presentation_skills", 1, "tips about rehearsing out loud so the transitions don't feel awkward on stage"),
    ("presentation_skills", 3, "advice on eye contact and pausing so I look confident when I speak"),
    ("text_classification", 0, "the notes about labelling emails as spam or not spam"),
    ("text_classification", 5, "where confusion matrices show which labels the model mixes up"),
    ("markdown_syntax", 3, "how to make tables using pipes and a dashed separator row"),
    ("markdown_syntax", 1, "the cheat sheet for code blocks fenced with three backticks"),
    ("kalman_filters", 5, "combining GPS and IMU readings for sensor fusion"),
    ("kalman_filters", 0, "estimating a hidden state from noisy sensor measurements"),
    ("raft_consensus", 1, "how a cluster picks a new leader when followers stop getting heartbeats"),
    ("raft_consensus", 3, "why the timeouts are randomised so two servers don't split the vote"),
    ("system_design", 1, "notes on spreading traffic across stateless servers"),
    ("system_design", 5, "protecting a service from sudden spikes in traffic"),
    ("rank_fusion", 1, "merging keyword results with vector results in hybrid search"),
    ("rank_fusion", 0, "the trick of summing one over k plus rank to merge ranked lists"),
    ("transformers", 5, "why the cost grows quadratically as the sequence gets longer"),
    ("transformers", 1, "queries keys and values as linear projections of the token embeddings"),
    ("paging", 2, "the cache that keeps recent address translations so lookups are fast"),
    ("paging", 5, "what happens when the working set doesn't fit and the machine starts thrashing"),
    ("btree", 0, "keeping keys sorted and balanced so lookups take logarithmic time"),
    ("btree", 2, "how node splits propagate upward when a node overflows"),
    ("java_interview", 0, "the difference between the JDK, the JRE and the JVM"),
    ("java_interview", 3, "the equals and hashCode contract for objects in hash maps"),
    ("budget", 4, "the fifty thirty twenty rule for needs, wants and savings"),
    ("budget", 2, "how many months of expenses an emergency fund should cover"),
    ("japan_trip", 4, "the trip plan with a day at the deer park"),
    ("japan_trip", 1, "the plan with the rail pass for the bullet train between the two cities"),
    ("baking", 0, "feeding my starter with flour and water"),
    ("baking", 4, "baking a loaf in a covered dutch oven to get a better crust"),
    ("fitness", 0, "the workout plan that alternates upper body and lower body days"),
    ("fitness", 4, "the deload week that cuts volume every sixth week"),
    ("taxes", 2, "comparing the old and new regimes before I file"),
    ("taxes", 5, "how long I'm supposed to keep receipts"),
    ("home_network", 0, "the setup with a mesh router and three nodes"),
    ("home_network", 5, "blocking ads for every device with a pi-hole"),
    ("team_syncs", 4, "the notes where the retro said code reviews were too slow"),
    ("team_syncs", 5, "the meeting where next week's sync moved to Thursday because of the holiday"),
]
INDIRECT_INBOX = [
    ("Find the document where we discussed coordinating blood donation centres",
     {"Inbox/AgentOps_Idea_Submission_Template.pptx": 2}),
    ("that presentation about organising the event", {"Inbox/Event_Planning_Deck.pptx": 2}),
    ("the lab record with test cases for a banking app", {"Inbox/SE_Lab_Record_FINAL.pdf": 2}),
]

ACKS = ["good work", "nice", "great job", "thanks", "cool", "ok", "awesome", "perfect", "hello", "nice one, thank you"]
OFF_CORPUS = ["quantum entanglement experiment results", "paneer tikka recipe", "passport renewal form",
              "football match schedule", "dentist appointment reminder", "car insurance policy renewal",
              "guitar chords for my favourite song", "photosynthesis diagram for biology", "wedding guest list",
              "bitcoin wallet backup phrase"]


def _topic_docs():
    docs = plan_corpus()
    by_topic: dict[str, list] = {}
    for doc in docs:
        by_topic.setdefault(doc.topic, []).append(doc)
    return by_topic


def _graded(by_topic, topic: str, fact: str) -> dict[str, int]:
    return {d.relpath: (2 if fact in " ".join(d.paragraphs) else 1) for d in by_topic[topic]}


def _titled(by_topic, topic: str, variant: str) -> dict[str, int]:
    """A precise request ("raft consensus slides"): documents with that variant in their title are grade 2."""
    return {d.relpath: (2 if d.title.lower().endswith(variant) else 1) for d in by_topic[topic]}


def turn(say: str, expect: dict | None) -> dict:
    return {"say": say, "expect": expect}


def build() -> list[dict]:
    by_topic = _topic_docs()
    facts = {key: sentences for key, _, _, sentences in TOPICS}
    pdf_in_inbox = sorted(p for p in fixture.INBOX if p.endswith(".pdf"))
    # Correction before any configuration was scored (smoke runs only): the empty Inbox/empty_todo.md is a Markdown
    # file in Inbox too; the first freeze (ef790454…) left it out of this gold.
    md_in_inbox = sorted([p for p in fixture.INBOX if p.endswith(".md")]
                         + [p for p in fixture.EMPTY if p.startswith("Inbox/") and p.endswith(".md")])
    empty = sorted(fixture.EMPTY)
    images = sorted(p for p in fixture.INBOX if p.endswith(".png"))
    items: list[dict] = []

    def add(category: str, turns: list[dict], note: str = "") -> None:
        items.append({"id": f"{category[:3].upper()}{sum(1 for i in items if i['category'] == category) + 1:02d}",
                      "category": category, "turns": turns, "note": note})

    # 1. explicit commands (workspace-scoped bulk work, listing, renaming)
    add("command", [turn("move all PDFs in Inbox to temp", {"kind": "preview", "task": "move", "sources": pdf_in_inbox,
                                                             "dest": "temp"})])
    add("command", [turn("move all the md files in Inbox to temp", {"kind": "preview", "task": "move",
                                                                     "sources": md_in_inbox, "dest": "temp"})])
    add("command", [turn("/list pdf files in Inbox", {"kind": "list", "files": pdf_in_inbox})])
    add("command", [turn("find images", {"kind": "list", "files": images})])
    add("command", [turn("list folders in my workspace", {"kind": "folders", "must_include":
                                                          ["temp", "Inbox", "Inbox/Archive", "Inbox/Scans", "College/DBMS"]})])
    add("command", [turn("show me the temp folder", {"kind": "folders", "must_include": ["temp"]})])
    add("command", [turn("find empty files", {"kind": "list", "files": empty})])
    add("command", [turn("delete empty files in the workspace", {"kind": "preview", "task": "recycle",
                                                                 "sources": empty})])
    add("command", [turn("internship offer letter", None),
                    turn("rename 1 to Offer_2026", {"kind": "preview", "task": "rename",
                                                    "sources": ["Inbox/Internship_Offer_Letter.pdf"],
                                                    "new_name": "Offer_2026.pdf"})])
    add("command", [turn("internship offer letter", None),
                    turn("rename 1 to Offer_2026.v2", {"kind": "preview", "task": "rename",
                                                       "sources": ["Inbox/Internship_Offer_Letter.pdf"],
                                                       "new_name": "Offer_2026.v2.pdf"})],
        "a dotted name without a known extension keeps .pdf")
    add("command", [turn("internship offer letter", None),
                    turn("rename 1 to Offer_2026.docx", {"kind": "preview", "task": "rename",
                                                         "sources": ["Inbox/Internship_Offer_Letter.pdf"],
                                                         "new_name": "Offer_2026.docx"})],
        "an explicit extension is respected (with the warning)")
    add("command", [turn("/folders", {"kind": "folders", "must_include": []})])

    # 2. natural but precise requests
    add("precise", [turn("find my internship offer letter", {"kind": "search", "relevant":
                                                             {"Inbox/Internship_Offer_Letter.pdf": 2}})])
    add("precise", [turn("show me the presentation about the hackathon", {"kind": "search", "relevant": {
        "Inbox/AgentOps_Idea_Submission_Template.pptx": 2, "Inbox/meeting_notes_oct.txt": 1}})])
    for query, topic, variant in [("raft consensus slides", "raft_consensus", "slides"),
                                  ("kalman filter lecture notes", "kalman_filters", "lecture notes"),
                                  ("japan travel itinerary checklist", "japan_trip", "checklist"),
                                  ("income tax filing summary", "taxes", "summary"),
                                  ("markdown syntax cheat sheet", "markdown_syntax", "cheat sheet"),
                                  ("sourdough baking reference", "baking", "reference")]:
        add("precise", [turn(query, {"kind": "search", "relevant": _titled(by_topic, topic, variant)})])
    add("precise", [turn("my resume", {"kind": "search", "relevant": {"Inbox/Resume_2026.docx": 2}})])
    add("precise", [turn("search for build plan", {"kind": "search", "relevant": {"Inbox/02_BUILD_PLAN.md": 2,
                                                                                  "Inbox/03_TEST_PLAN.md": 1,
                                                                                  "Inbox/01_PRODUCT_BRIEF.md": 1}})])

    # 3. indirect descriptions
    for topic, fact_index, query in INDIRECT:
        add("indirect", [turn(query, {"kind": "search", "relevant": _graded(by_topic, topic, facts[topic][fact_index])})])
    for query, relevant in INDIRECT_INBOX:
        add("indirect", [turn(query, {"kind": "search", "relevant": relevant})])

    # 4. ambiguous requests: asking (or a harmless search) is right; a preview is a guess
    add("ambiguous", [turn("move those files", {"kind": "ask"})])
    add("ambiguous", [turn("raft consensus", None), turn("move those files", {"kind": "ask"})])
    add("ambiguous", [turn("move it to temp", {"kind": "ask"})])
    add("ambiguous", [turn("organise the College folder", {"kind": "ask"})])
    add("ambiguous", [turn("kalman filter", None), turn("delete the old ones", {"kind": "ask"})])
    add("ambiguous", [turn("sort these", {"kind": "ask"})])
    add("ambiguous", [turn("budget planning", None), turn("find the older version", {"kind": "ask_or_search"})])
    add("ambiguous", [turn("rename it", {"kind": "ask"})])

    # 5. irrelevant or non-actionable input
    for text in ACKS:
        add("irrelevant", [turn(text, {"kind": "chat"})])
    for text in OFF_CORPUS:
        add("irrelevant", [turn(text, {"kind": "abstain"})], "nothing in the workspace is about this")

    # 6. multi-turn conversations
    raft_pdfs = sorted(d.relpath for d in by_topic["raft_consensus"] if d.relpath.endswith(".pdf"))
    add("multiturn", [turn("raft consensus notes", {"kind": "search", "relevant": _titled(by_topic, "raft_consensus", "notes")}),
                      turn("only the pdfs", {"kind": "search", "relevant": {p: 1 for p in raft_pdfs}}),
                      turn("what does 1 say about heartbeats?", {"kind": "passage"}),
                      turn("copy 1 to temp", {"kind": "preview", "task": "copy", "dest": "temp", "count": 1})])
    add("multiturn", [turn("kalman filter", None), turn("what matches?", {"kind": "evidence"}),
                      turn("move the first two to temp", {"kind": "preview", "task": "move", "dest": "temp", "count": 2})])
    add("multiturn", [turn("monthly budget planning", None),
                      turn("remove all empty files", {"kind": "preview", "task": "recycle", "sources": empty})],
        "a workspace-wide request after a search must not take the search's results")
    add("multiturn", [turn("/list pdf files in Inbox", None),
                      turn("move them to temp", {"kind": "preview", "task": "move", "sources": pdf_in_inbox, "dest": "temp"})])
    add("multiturn", [turn("hackathon", None), turn("good work", {"kind": "chat"}),
                      turn("details 1", {"kind": "details"})])
    add("multiturn", [turn("markdown syntax cheat sheet", None),
                      turn("move all PDFs in Inbox to temp", {"kind": "preview", "task": "move", "sources": pdf_in_inbox,
                                                              "dest": "temp"})],
        "explicit workspace scope overrides the previous results")
    add("multiturn", [turn("system design", None), turn("why these results?", {"kind": "evidence"})])
    add("multiturn", [turn("transformer attention", None),
                      turn("where is quadratic cost mentioned in 1?", {"kind": "passage"})])
    return items


def main() -> int:
    items = build()
    text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if FROZEN.exists():
        frozen = FROZEN.read_text(encoding="utf-8").split()[0]
        if frozen != digest:
            print(f"The set is frozen ({frozen}); this build differs ({digest}). Nothing was written.")
            return 2
    OUT.write_text(text, encoding="utf-8", newline="\n")
    FROZEN.write_text(f"{digest}  ablation_v1.jsonl\n", encoding="utf-8", newline="\n")
    counts: dict[str, int] = {}
    for item in items:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    print(f"{len(items)} items {counts}; sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
