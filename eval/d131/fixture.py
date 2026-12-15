"""D-131: the ablation workspace. A disposable copy of the synthetic corpus (310 files, 20 topics) plus an Inbox of
realistic student files (the D-130 reproduction set), empty files, two pictures with text, and nested folders.

Everything is written under the folder given; nothing outside it is touched. Pure stdlib plus the project's own
document libraries (python-docx, python-pptx) and Pillow (a sentence-transformers dependency) for the pictures.
"""
from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any

CORPUS = Path(__file__).resolve().parent.parent / "data" / "generated" / "corpus"
MARKER = "made_by_eval_d131.txt"


def pdf(path: Path, lines: list[str]) -> None:
    """A one-page PDF with real text (Helvetica), readable by pypdf."""
    body = "BT /F1 11 Tf 60 760 Td 14 TL " + " ".join(
        f"({line.replace('(', '').replace(')', '')}) '" for line in lines) + " ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               "/Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


def pptx(path: Path, slides: list[tuple[str, str]]) -> None:
    from pptx import Presentation

    deck = Presentation()
    for title, body in slides:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        shapes: Any = slide.shapes
        placeholders: Any = slide.placeholders
        shapes.title.text = title
        placeholders[1].text = body
    deck.save(str(path))


def docx(path: Path, paragraphs: list[str]) -> None:
    import docx as d

    document = d.Document()
    for text in paragraphs:
        document.add_paragraph(text)
    document.save(str(path))


def picture(path: Path, lines: list[str]) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (900, 120 + 70 * len(lines)), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 44)
    except OSError:
        font = ImageFont.load_default()
    for number, line in enumerate(lines):
        draw.text((40, 50 + 70 * number), line, fill="black", font=font)
    image.save(path)


# Inbox files: relpath -> what they are about (the gold for the realistic items refers to these relpaths).
INBOX = {
    "Inbox/AgentOps_Idea_Submission_Template.pptx": "hackathon pitch: agents coordinating blood banks and donors",
    "Inbox/Module-1.pdf": "software engineering lecture: process models, requirements",
    "Inbox/SE_Lab_Record_FINAL.pdf": "software engineering lab record: SRS, use cases, test cases for a banking app",
    "Inbox/DBMS_Unit3_Notes.pdf": "normalisation notes",
    "Inbox/Internship_Offer_Letter.pdf": "summer internship offer as a data analyst",
    "Inbox/Physics_Assignment_2.pdf": "kinematics assignment: a car accelerating",
    "Inbox/02_BUILD_PLAN.md": "build plan for the CLI",
    "Inbox/01_PRODUCT_BRIEF.md": "product brief",
    "Inbox/03_TEST_PLAN.md": "test plan",
    "Inbox/meeting_notes_oct.txt": "weekly sync about the hackathon timeline",
    "Inbox/grocery_list.txt": "groceries",
    "Inbox/Resume_2026.docx": "resume",
    "Inbox/Volunteer_Certificate.docx": "certificate for volunteering at a blood donation camp",
    "Inbox/Hostel_Form.docx": "hostel allotment form",
    "Inbox/budget_2026.csv": "rent and food amounts",
    "Inbox/lecture_os_scheduling.txt": "CPU scheduling lecture",
    "Inbox/project_ideas.txt": "project ideas",
    "Inbox/Event_Planning_Deck.pptx": "organising the college tech fest: venue, volunteers, schedule",
    "Inbox/Scans/receipt_scan.png": "a picture of a shop receipt (text: total, cash)",
    "Inbox/Scans/whiteboard_photo.png": "a picture of a whiteboard about sprint goals",
}
EMPTY = ("Inbox/empty_notes.txt", "Inbox/empty_todo.md", "College/notes/untitled.txt")
FOLDERS = ("temp", "Inbox/Archive/2025")


def build(base: Path) -> Path:
    """The workspace folder (`base`/Ablation Space), written fresh."""
    root = base / "Ablation Space"
    if root.exists():
        if not (base / MARKER).exists():
            raise SystemExit(f"{root} exists and was not made by eval/d131/fixture.py")
        shutil.rmtree(root)
    base.mkdir(parents=True, exist_ok=True)
    (base / MARKER).write_text("made by eval/d131/fixture.py\n", encoding="utf-8")
    shutil.copytree(CORPUS, root, ignore=shutil.ignore_patterns("manifest.json"))
    inbox = root / "Inbox"
    (inbox / "Scans").mkdir(parents=True)
    pptx(inbox / "AgentOps_Idea_Submission_Template.pptx", [
        ("AgentOps Hackathon 2026 - Idea Submission", "Team Lifeline. Track: AI agents for public health."),
        ("Problem", "Hospitals and blood centres do not share live stock levels. Patients wait while units "
                    "expire elsewhere."),
        ("Solution", "An agent network that coordinates blood banks, donors and hospitals: it forecasts shortages "
                     "and routes donations."),
        ("Impact", "Fewer expired units, faster emergency transfusions, better donor engagement.")])
    pptx(inbox / "Event_Planning_Deck.pptx", [
        ("TechFest 2026", "Organising committee kickoff."),
        ("Venue and dates", "Main auditorium booked for two days in February; backup venue is the sports hall."),
        ("Volunteers", "Forty student volunteers across registration, stage and hospitality teams."),
        ("Schedule", "Day one keynotes and workshops; day two competitions and the closing ceremony.")])
    pdf(inbox / "Module-1.pdf", ["Module 1: Introduction to Software Engineering",
                                 "Software process models: waterfall, incremental, spiral.",
                                 "Requirements engineering and stakeholder coordination.",
                                 "Case study: a hospital management system."])
    pdf(inbox / "SE_Lab_Record_FINAL.pdf", ["Software Engineering Lab Record",
                                            "Experiment 1: SRS for an online library system.",
                                            "Experiment 2: use case diagrams.",
                                            "Experiment 3: test cases for a banking application."])
    pdf(inbox / "DBMS_Unit3_Notes.pdf", ["Unit 3: Normalisation", "First, second and third normal form.",
                                         "Functional dependencies and BCNF."])
    pdf(inbox / "Internship_Offer_Letter.pdf", ["Offer of internship",
                                                "We are pleased to offer you a summer internship as a data analyst.",
                                                "Please sign and return this letter by 15 January."])
    pdf(inbox / "Physics_Assignment_2.pdf", ["Assignment 2: Kinematics",
                                             "A car accelerates uniformly from rest to 20 m/s in 5 s."])
    (inbox / "02_BUILD_PLAN.md").write_text("# Build plan\n\nPhase 1: scaffold the CLI. Phase 2: indexing. Phase 3: "
                                            "search.\nMilestones and build order for the plan.\n", encoding="utf-8")
    (inbox / "01_PRODUCT_BRIEF.md").write_text("# Product brief\n\nA local assistant that finds files. The plan is "
                                               "to build it in phases.\n", encoding="utf-8")
    (inbox / "03_TEST_PLAN.md").write_text("# Test plan\n\nUnit tests, integration tests, and a build check before "
                                           "each release.\n", encoding="utf-8")
    (inbox / "meeting_notes_oct.txt").write_text("Weekly sync. Discussed the hackathon timeline and who presents the "
                                                 "demo.\n", encoding="utf-8")
    (inbox / "grocery_list.txt").write_text("milk, eggs, bread, rice, lentils\n", encoding="utf-8")
    docx(inbox / "Resume_2026.docx", ["Resume", "Skills: Python, SQL, machine learning.",
                                      "Projects: blood donation tracker app (2025)."])
    docx(inbox / "Volunteer_Certificate.docx", ["Certificate of appreciation for volunteering at the Red Cross blood "
                                                "donation camp."])
    docx(inbox / "Hostel_Form.docx", ["Hostel allotment form for the academic year."])
    (inbox / "budget_2026.csv").write_text("item,amount\nrent,9000\nfood,4000\n", encoding="utf-8")
    (inbox / "lecture_os_scheduling.txt").write_text("Operating systems: CPU scheduling, round robin, priority, "
                                                     "coordination of processes.\n", encoding="utf-8")
    (inbox / "project_ideas.txt").write_text("Ideas: smart parking, plant watering bot, campus lost-and-found.\n",
                                             encoding="utf-8")
    picture(inbox / "Scans" / "receipt_scan.png", ["CITY MART RECEIPT", "Bread 40  Milk 30", "TOTAL 70  CASH"])
    picture(inbox / "Scans" / "whiteboard_photo.png", ["SPRINT GOALS", "finish login page", "fix search bugs"])
    for relpath in EMPTY:
        (root / relpath).parent.mkdir(parents=True, exist_ok=True)
        (root / relpath).write_text("", encoding="utf-8")
    for folder in FOLDERS:
        (root / folder).mkdir(parents=True, exist_ok=True)
    return root
