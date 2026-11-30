"""Synthetic evaluation corpus (IMPLEMENTATION_PLAN S3a task 2; results.md "Datasets").

A modest, controlled document set built deterministically from a seed. Text is
written for this purpose (no downloads, no private content); it reads less
naturally than real documents, which the local-file evaluation offsets (D-043).

Each document records its topic, collision group and dev/test split, so graded
relevance can be derived by construction (target and its identical copies = 2,
same topic = 1) and the split is fixed before any query exists (D-042).
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import random
import shutil
import sys

SEED = 20261130
# Reference time for all relative dates: a Thursday, so "this week", the previous
# calendar week and the trailing seven days all differ (D-010 boundary cases).
REFERENCE_TIME = datetime(2026, 11, 26, 12, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
FORMATS = ["pdf"] * 5 + ["docx"] * 3 + ["pptx"] * 3 + ["txt"] * 2 + ["md"] * 2
VARIANTS = [
    "lecture notes", "summary", "cheat sheet", "project report", "overview",
    "worked examples", "reading list", "draft", "checklist", "case study",
    "slides", "meeting notes", "FAQ", "reference", "study guide",
]
PEOPLE = ["Ananya", "Rohan", "Meera", "Kabir", "Ishaan", "Priya", "Arjun", "Diya", "Vikram", "Sana"]
PHRASE_WORDS = [
    ("amber", "copper", "silent", "northern", "hollow", "velvet", "crimson", "quiet", "golden", "frozen"),
    ("lighthouse", "harbor", "orchard", "lantern", "compass", "meadow", "glacier", "archive", "garden", "bridge"),
    ("protocol", "principle", "method", "rule", "pattern", "approach", "heuristic", "checklist", "trick", "model"),
]

# (key, display name, folder, sentences). Topics 1-5 deliberately contain
# file-type words ("word", "PDF", "presentation", "text", "markdown") for the
# ambiguous stratum.
TOPICS = [
    ("word_embeddings", "Word embeddings", "College/NLP", [
        "Word embeddings map each word to a dense vector learned from co-occurrence statistics.",
        "Word2vec trains embeddings with skip-gram or continuous bag-of-words objectives.",
        "GloVe factorises a global word co-occurrence matrix to produce embeddings.",
        "Cosine similarity between embeddings captures semantic relatedness between words.",
        "Subword embeddings such as fastText handle rare and misspelled words.",
        "Analogy tasks like king minus man plus woman test the geometry of the embedding space."]),
    ("pdf_parsing", "PDF parsing", "Work/DocPipeline", [
        "PDF parsing extracts text by interpreting content streams and font encodings.",
        "Multi-column layouts make reading order in PDF parsing difficult.",
        "Scanned PDFs contain images of text and need OCR before parsing.",
        "Text extraction from PDF tables requires detecting cell boundaries.",
        "Embedded fonts with custom encodings can produce garbled extracted text.",
        "The parser keeps page numbers so that extracted passages can be cited."]),
    ("presentation_skills", "Presentation skills", "Personal/Career", [
        "Good presentation skills start with a clear message the audience can repeat.",
        "Rehearsing aloud reveals transitions that feel awkward on stage.",
        "Each slide should support one idea rather than repeat the speaker's words.",
        "Eye contact and pauses make a presentation feel confident.",
        "Answering questions calmly matters as much as the prepared talk.",
        "Timing the talk prevents rushing through the final section."]),
    ("text_classification", "Text classification", "College/NLP", [
        "Text classification assigns labels such as spam or not spam to documents.",
        "Bag-of-words features with logistic regression form a strong baseline.",
        "Fine-tuned transformers usually outperform classical text classifiers.",
        "Class imbalance requires careful choice of precision and recall metrics.",
        "Tokenisation and lowercasing are typical preprocessing steps.",
        "Confusion matrices show which classes the classifier mixes up."]),
    ("markdown_syntax", "Markdown syntax", "Work/Docs", [
        "Markdown syntax uses hash marks for headings and asterisks for emphasis.",
        "Fenced code blocks in Markdown start and end with three backticks.",
        "Links in Markdown put the text in brackets and the address in parentheses.",
        "Tables in Markdown use pipes and a dashed separator row.",
        "Task lists in Markdown use brackets with an x for completed items.",
        "Many renderers extend Markdown with footnotes and diagrams."]),
    ("kalman_filters", "Kalman filters", "College/Robotics", [
        "A Kalman filter estimates hidden state from noisy measurements.",
        "The predict step propagates the state estimate and its covariance.",
        "The update step weighs the measurement using the Kalman gain.",
        "The extended Kalman filter linearises nonlinear models around the estimate.",
        "Process noise and measurement noise covariances must be tuned.",
        "Sensor fusion of GPS and IMU data is a classic Kalman filter application."]),
    ("raft_consensus", "Raft consensus", "College/Distributed Systems", [
        "Raft is a consensus algorithm designed to be easier to understand than Paxos.",
        "A Raft leader is elected when followers stop receiving heartbeats.",
        "Log entries are committed once a majority of servers have replicated them.",
        "Election timeouts are randomised to avoid split votes.",
        "Raft guarantees that committed entries are never lost.",
        "Membership changes use joint consensus to stay safe."]),
    ("system_design", "System design", "Work/Interviews", [
        "System design interviews start by clarifying requirements and scale.",
        "A load balancer spreads traffic across stateless application servers.",
        "Caching hot reads in memory reduces database load.",
        "Sharding splits data across machines by a partition key.",
        "Message queues decouple producers from slow consumers.",
        "Rate limiting protects services from traffic spikes."]),
    ("rank_fusion", "Reciprocal rank fusion", "Work/Search", [
        "Reciprocal rank fusion combines ranked lists by summing one over k plus rank.",
        "Hybrid search fuses lexical BM25 results with dense vector results.",
        "The constant k of sixty dampens the influence of top ranks.",
        "Fusion needs no score normalisation because it uses ranks only.",
        "Evaluation with nDCG at ten compares fused and single rankings.",
        "Duplicate documents across lists receive a combined score."]),
    ("transformers", "Transformer attention", "College/Deep Learning", [
        "Self-attention lets every token attend to every other token in the sequence.",
        "Queries, keys and values are linear projections of the token embeddings.",
        "Multi-head attention learns several attention patterns in parallel.",
        "Positional encodings give the transformer information about token order.",
        "Layer normalisation and residual connections stabilise training.",
        "Attention cost grows quadratically with sequence length."]),
    ("paging", "Virtual memory paging", "College/Operating Systems", [
        "Paging divides virtual memory into fixed-size pages mapped to frames.",
        "The page table translates virtual page numbers to physical frames.",
        "A translation lookaside buffer caches recent page table entries.",
        "A page fault occurs when a page is not resident in memory.",
        "LRU replacement evicts the page that was used least recently.",
        "Thrashing happens when the working set does not fit in memory."]),
    ("btree", "B-tree indexing", "College/DBMS", [
        "A B-tree keeps keys sorted and balanced for logarithmic lookups.",
        "B+ trees store all records in the leaves linked for range scans.",
        "Node splits propagate upward when a node overflows.",
        "Database indexes trade write cost for faster reads.",
        "A clustered index determines the physical order of rows.",
        "Fan-out keeps B-trees shallow even for millions of keys."]),
    ("java_interview", "Java interview questions", "Personal/Career", [
        "What is the difference between the JDK, the JRE and the JVM.",
        "Inversion of control in Spring hands object creation to the container.",
        "Dependency injection supplies an object's collaborators from outside.",
        "The equals and hashCode contract matters for objects in hash maps.",
        "Checked exceptions must be declared or handled by the caller.",
        "Garbage collection reclaims objects that are no longer reachable."]),
    ("budget", "Monthly budget planning", "Personal/financial records", [
        "The monthly budget sets aside rent, groceries and savings first.",
        "Tracking every expense for a month shows where money actually goes.",
        "An emergency fund should cover three to six months of expenses.",
        "Subscriptions that are rarely used are the easiest costs to cut.",
        "The fifty thirty twenty rule splits income into needs, wants and savings.",
        "Annual expenses are divided by twelve and saved monthly."]),
    ("japan_trip", "Japan travel itinerary", "Personal/Travel", [
        "The Japan itinerary starts with four days in Tokyo.",
        "A Japan Rail Pass covers the shinkansen between Tokyo and Kyoto.",
        "Kyoto days include Fushimi Inari early in the morning.",
        "Osaka is planned for street food around Dotonbori.",
        "A day trip to Nara visits the deer park and Todai-ji.",
        "Hotel bookings and train times are listed for each day."]),
    ("baking", "Sourdough baking", "Personal/Recipes", [
        "A sourdough starter needs regular feeding with flour and water.",
        "The dough rests for an autolyse before salt is added.",
        "Stretch and folds build strength during bulk fermentation.",
        "Cold retarding the shaped loaf overnight improves flavour.",
        "Baking in a covered Dutch oven traps steam for a better crust.",
        "Hydration of seventy-five percent gives an open crumb."]),
    ("fitness", "Strength training plan", "Personal/Fitness", [
        "The training plan alternates upper body and lower body days.",
        "Progressive overload adds weight or repetitions each week.",
        "Squats, deadlifts and bench presses are the main compound lifts.",
        "Rest days are scheduled to allow recovery.",
        "A deload week reduces volume every sixth week.",
        "Protein intake is tracked to support muscle growth."]),
    ("taxes", "Income tax filing", "Personal/financial records", [
        "The tax filing checklist lists salary statements and investment proofs.",
        "Deductions for insurance premiums reduce taxable income.",
        "The new and old tax regimes are compared before filing.",
        "Advance tax is due in quarterly instalments for other income.",
        "Refund status can be tracked after the return is processed.",
        "Receipts are kept for at least six years."]),
    ("home_network", "Home network setup", "Personal/Home", [
        "The home network uses a mesh router with three nodes.",
        "A separate guest network isolates visitors' devices.",
        "Static IP reservations are set for the printer and the NAS.",
        "WPA3 is enabled where devices support it.",
        "The router firmware is updated every quarter.",
        "A Pi-hole blocks ads for every device on the network."]),
    ("team_syncs", "Team sync meeting notes", "Work/team syncs", [
        "The weekly team sync reviews progress against the sprint goal.",
        "Blockers are recorded with an owner and a due date.",
        "The release checklist was reviewed before the demo.",
        "Action items from the previous sync are checked first.",
        "The retrospective noted that code reviews were too slow.",
        "Next week's sync moves to Thursday because of the holiday."]),
]

EXTRA_FOLDERS = ["Downloads", "Desktop", "Documents/notes", "College/notes", "college projects"]


@dataclass
class CorpusDocument:
    doc_id: str
    relpath: str
    format: str
    topic: str
    topic_name: str
    title: str
    folder: str
    created: str  # ISO 8601 with offset
    modified: str
    phrase: str  # distinctive phrase present in the text (quote stratum)
    code: str  # identifier present in the text
    group: str  # collision group: documents in one group share a split
    split: str = ""
    copy_of: str | None = None  # identical bytes of another document
    content_twin_of: str | None = None  # same text, another format
    date_profile: str = "ordinary"
    paragraphs: list[str] = field(default_factory=list)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _week_start(moment: datetime) -> datetime:
    day = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return day - timedelta(days=day.weekday())


def plan_corpus(seed: int = SEED, reference: datetime = REFERENCE_TIME) -> list[CorpusDocument]:
    """Plan every document (content, location, dates, groups, split) without writing files."""
    rng = random.Random(seed)
    this_week = _week_start(reference)
    previous_week = this_week - timedelta(days=7)
    docs: list[CorpusDocument] = []
    phrases_used: set[str] = set()

    for topic_index, (key, name, folder, sentences) in enumerate(TOPICS):
        variants = rng.sample(VARIANTS, len(FORMATS))
        for doc_index, fmt in enumerate(FORMATS):
            doc_id = f"t{topic_index + 1:02d}_d{doc_index + 1:02d}"
            variant = variants[doc_index]
            title = f"{name} {variant}"
            while True:
                phrase = " ".join(rng.choice(words) for words in PHRASE_WORDS)
                if phrase not in phrases_used:
                    phrases_used.add(phrase)
                    break
            code = f"{key[:3].upper()}{rng.randint(100, 999)}"
            person = rng.choice(PEOPLE)
            body = rng.sample(sentences, k=min(len(sentences), rng.randint(4, 6)))
            paragraphs = [
                " ".join(body[i:i + 2]) for i in range(0, len(body), 2)
            ] + [
                f"This {variant} follows {person}'s explanation of the {phrase}.",
                f"Reference code {code} identifies this document.",
            ]

            target_folder = folder if rng.random() > 0.2 else rng.choice(EXTRA_FOLDERS)
            stem = title.replace(" ", "_") if rng.random() < 0.3 else title
            if doc_index == 3:
                stem = f"{code}_{variant.split()[0]}"  # identifier-like filename
            relpath = f"{target_folder}/{stem}.{fmt}"

            # Dates: ordinary docs spread over two years; a few controlled profiles.
            created = reference - timedelta(days=rng.randint(30, 700), hours=rng.randint(0, 23))
            modified = created + timedelta(days=rng.randint(0, 20))
            profile = "ordinary"
            if doc_index == 6:  # created in the previous calendar week
                created = previous_week + timedelta(days=rng.randint(0, 6), hours=10)
                modified = created + timedelta(hours=2)
                profile = "created_previous_week"
            elif doc_index == 7 and reference - this_week >= timedelta(days=1):
                created = this_week + timedelta(hours=9)  # trailing 7 days, not previous week
                modified = created + timedelta(hours=1)
                profile = "created_this_week"
            elif doc_index == 9:  # created long ago, modified last week (created/modified divergence)
                created = reference - timedelta(days=rng.randint(300, 600))
                modified = previous_week + timedelta(days=rng.randint(0, 6), hours=15)
                profile = "modified_previous_week_created_long_ago"
            elif doc_index == 12:
                created = datetime(2026, 3, rng.randint(2, 27), 11, tzinfo=reference.tzinfo)
                modified = created + timedelta(days=1)
                profile = "created_march_2026"
            modified = min(modified, reference - timedelta(minutes=5))

            docs.append(CorpusDocument(
                doc_id=doc_id, relpath=relpath, format=fmt, topic=key, topic_name=name,
                title=title, folder=target_folder, created=_iso(created), modified=_iso(modified),
                phrase=phrase, code=code, group=doc_id, date_profile=profile, paragraphs=paragraphs,
            ))

    by_id = {d.doc_id: d for d in docs}
    for topic_index in range(len(TOPICS)):
        prefix = f"t{topic_index + 1:02d}_"
        pdf, docx, pptx, pdf_export = (by_id[prefix + s] for s in ("d01", "d06", "d09", "d02"))
        # A twin shares its source's text, so it also shares the phrase and code in it.
        for twin, source in ((docx, pdf), (pdf_export, pptx)):  # PDF/DOCX pair; slides exported to PDF
            twin.paragraphs = list(source.paragraphs)
            twin.phrase, twin.code = source.phrase, source.code
            twin.content_twin_of, twin.group = source.doc_id, source.group

    # Identical copies: ten documents copied into Downloads with a " (1)" suffix.
    copies = []
    for source in rng.sample([d for d in docs if d.content_twin_of is None], 10):
        stem = Path(source.relpath).stem
        copies.append(CorpusDocument(
            **{**asdict(source), "doc_id": source.doc_id + "_copy",
               "relpath": f"Downloads/{stem} (1).{source.format}",
               "folder": "Downloads", "copy_of": source.doc_id, "group": source.group,
               "date_profile": "copy"},
        ))
    docs.extend(copies)

    # Group-aware split: every collision group goes to one side (D-042).
    groups = sorted({d.group for d in docs})
    rng.shuffle(groups)
    side = {g: ("dev" if i % 2 == 0 else "test") for i, g in enumerate(groups)}
    for d in docs:
        d.split = side[d.group]
    return docs


def relevance_for(target: CorpusDocument, docs: list[CorpusDocument]) -> dict[str, int]:
    """Graded relevance by construction: target and identical copies 2, same topic 1."""
    relevance = {}
    for d in docs:
        if d.doc_id == target.doc_id or d.copy_of == target.doc_id or target.copy_of == d.doc_id:
            relevance[d.doc_id] = 2
        elif d.topic == target.topic:
            relevance[d.doc_id] = 1
    return relevance


# --- writers -------------------------------------------------------------------

def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text: str, width: int = 90) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    return lines + ([current] if current else [])


def write_pdf(path: Path, title: str, paragraphs: list[str]) -> None:
    """Minimal single-page text PDF (Helvetica), readable by pypdf."""
    lines = [title, ""] + [line for p in paragraphs for line in _wrap(p) + [""]]
    content = "BT /F1 11 Tf 50 790 Td 14 TL\n" + "\n".join(
        f"({_pdf_escape(line)}) Tj T*" for line in lines
    ) + "\nET"
    stream = content.encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def write_docx(path: Path, title: str, paragraphs: list[str]) -> None:
    from docx import Document

    document = Document()
    document.add_heading(title, level=1)
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    document.save(str(path))


def write_pptx(path: Path, title: str, paragraphs: list[str]) -> None:
    from pptx import Presentation

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    slide.shapes.title.text = title
    for index, paragraph in enumerate(paragraphs, start=1):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = f"{title} ({index})"
        slide.placeholders[1].text = paragraph
    deck.save(str(path))


def write_text(path: Path, title: str, paragraphs: list[str], markdown: bool) -> None:
    head = f"# {title}\n\n" if markdown else f"{title}\n\n"
    path.write_text(head + "\n\n".join(paragraphs) + "\n", encoding="utf-8")


def _set_times(path: Path, created: datetime, modified: datetime) -> None:
    os.utime(path, (modified.timestamp(), modified.timestamp()))
    if sys.platform != "win32":
        return  # creation time cannot be set portably
    import ctypes
    from ctypes import wintypes

    def filetime(moment: datetime) -> wintypes.FILETIME:
        value = int((moment.timestamp() + 11644473600) * 10_000_000)
        return wintypes.FILETIME(value & 0xFFFFFFFF, value >> 32)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(str(path), 0x100, 0x7, None, 3, 0x80, None)  # FILE_WRITE_ATTRIBUTES
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateFileW failed", str(path))
    try:
        c, m = filetime(created), filetime(modified)
        if not kernel32.SetFileTime(handle, ctypes.byref(c), None, ctypes.byref(m)):
            raise OSError(ctypes.get_last_error(), "SetFileTime failed", str(path))
    finally:
        kernel32.CloseHandle(handle)


def build_corpus(out_dir: Path, seed: int = SEED, reference: datetime = REFERENCE_TIME) -> list[CorpusDocument]:
    """Write the corpus and manifest.json into a new or empty directory."""
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"{out_dir} is not empty; choose a new directory.")
    docs = plan_corpus(seed, reference)
    written: dict[str, Path] = {}
    for d in sorted(docs, key=lambda x: x.copy_of is not None):  # originals before copies
        path = out_dir / d.relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        if d.copy_of:
            shutil.copyfile(written[d.copy_of], path)
        elif d.format == "pdf":
            write_pdf(path, d.title, d.paragraphs)
        elif d.format == "docx":
            write_docx(path, d.title, d.paragraphs)
        elif d.format == "pptx":
            write_pptx(path, d.title, d.paragraphs)
        else:
            write_text(path, d.title, d.paragraphs, markdown=d.format == "md")
        written[d.doc_id] = path
        _set_times(path, datetime.fromisoformat(d.created), datetime.fromisoformat(d.modified))
    manifest = {
        "seed": seed,
        "reference_time": _iso(reference),
        "documents": [{k: v for k, v in asdict(d).items() if k != "paragraphs"} for d in docs],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return docs
