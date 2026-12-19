"""The second conversation-evaluation workspace (D-136): generated from a seed, entirely synthetic.

About 120 files in nested folders: study, work, personal, project, archive, inbox, temp and photo folders; every
format Syami reads; the same name in several folders; near-identical names; a misleading name; facts that are only
in the content (a blood-bank deck whose name and text never say "blood bank"); modification times spread over
2024-2026; a few large files; an empty folder. `manifest(seed)` describes every file without writing anything, so
the scenario builder computes each expected answer from the same description the files are written from.

The seed changes the names chosen, where files are placed, their times and which files have near-duplicates; the
held-out scenarios use another seed, so they also face a corpus the rules were not tuned on. Folder names avoid
Windows known-folder words (downloads, documents, pictures...): those resolve to the real folders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import random
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from eval.conversation.corpus import MARKER, OUTSIDE, WORKSPACE, _write  # noqa: E402

TYPES = {"pdf": ".pdf", "md": ".md", "txt": ".txt", "docx": ".docx", "pptx": ".pptx", "xlsx": ".xlsx"}

# topic: (name stems, content, two paraphrases of it that the file name does not contain [dev, held-out],
#         formats it comes in, folders it belongs in)
TOPICS: dict[str, tuple[tuple[str, ...], str, tuple[str, str], tuple[str, ...], tuple[str, ...]]] = {
    "java": (("java_notes", "OOP_Java", "java_lab_manual"),
             "Classes, interfaces, inheritance and generics in Java; the JVM, bytecode and garbage collection.",
             ("object oriented programming on the JVM", "garbage collection and bytecode"),
             ("pdf", "md", "docx"), ("University/Semester_1/CS101_Programming", "University/Semester_2/CS201_OOP")),
    "pandas": (("data_analysis", "pandas_tutorial", "dataframe_cheatsheet"),
               "Pandas dataframes, numpy arrays and matplotlib plots for exploratory data analysis in Python.",
               ("plotting and analysing tables in python", "numpy arrays and matplotlib charts"),
               ("md", "pdf", "txt"), ("University/Semester_2/DS210_Data", "Projects/Portfolio_Site")),
    "os": (("operating_systems", "OS_unit3", "os_midterm_prep"),
           "Operating systems: process scheduling, virtual memory, page tables, paging and deadlock avoidance.",
           ("how virtual memory and paging work", "deadlocks and process scheduling"),
           ("pdf", "pptx", "md"), ("University/Semester_2/CS220_Systems",)),
    "dbms": (("dbms_notes", "sql_practice", "database_design"),
             "Relational databases: SQL joins, normalisation to third normal form, indexes and transactions.",
             ("normal forms and joining tables", "transactions and indexes in relational databases"),
             ("pdf", "docx", "txt"), ("University/Semester_2/CS230_Databases",)),
    "networks": (("computer_networks", "cn_assignment", "tcp_ip_notes"),
                 "The TCP three-way handshake, congestion control, IP routing tables and the OSI model layers.",
                 ("congestion control and routing", "the seven layer model and handshakes"),
                 ("pdf", "md"), ("University/Semester_1/CS140_Networks",)),
    "linalg": (("linear_algebra", "matrices_ws", "la_problem_set"),
               "Matrices, determinants, eigenvalues, eigenvectors and the singular value decomposition.",
               ("eigenvalues and eigenvectors", "singular value decomposition of a matrix"),
               ("pdf", "docx"), ("University/Semester_1/MA110_Maths",)),
    "thermo": (("thermodynamics", "heat_engines", "thermo_lab"),
               "Entropy, enthalpy, the Carnot cycle and the efficiency of heat engines and refrigerators.",
               ("efficiency of the carnot cycle", "entropy and enthalpy"),
               ("pdf", "pptx"), ("University/Semester_1/PH120_Physics",)),
    "ml": (("machine_learning", "ml_lecture4", "gradient_descent_notes"),
           "Supervised learning, gradient descent, overfitting, regularisation and k-fold cross validation.",
           ("training models with gradient descent", "overfitting and cross validation"),
           ("pdf", "md", "pptx"), ("University/Semester_2/DS210_Data", "Projects/AgentOps")),
    "invoice": (("invoice_march", "acme_invoice", "bill_consulting"),
                "Invoice for consulting services: amount due 45,000 rupees including GST; payment terms 30 days.",
                ("a bill with GST that needs paying", "amount due for consulting work"),
                ("pdf", "docx", "xlsx"), ("Work/Clients/Acme", "Personal/Finance")),
    "lease": (("rent_agreement", "lease_2025", "flat_contract"),
              "Rental agreement: monthly rent, security deposit, two month notice period and the landlord's duties.",
              ("my lease and security deposit", "notice period for the flat"),
              ("pdf", "docx"), ("Personal/Finance",)),
    "resume": (("resume", "CV_latest", "curriculum_vitae"),
               "Curriculum vitae: education, internships, skills in Python and SQL, and selected projects.",
               ("my CV for job applications", "skills and internships summary"),
               ("pdf", "docx", "md"), ("Personal/Career", "Work/Applications")),
    "recipes": (("recipes", "grandma_cooking", "kitchen_notes"),
                "Recipes: lentil soup, mango pickle, cardamom tea and banana bread, with quantities.",
                ("how to make lentil soup", "banana bread and cardamom tea"),
                ("md", "txt", "docx"), ("Personal/Recipes",)),
    "travel": (("goa_itinerary", "trip_plan", "travel_booking"),
               "Itinerary for the Goa trip: flights, hotel booking near the beach, scooter rental and the budget.",
               ("beach holiday plan with flights and hotel", "scooter rental and hotel booking"),
               ("pdf", "docx", "xlsx"), ("Personal/Travel",)),
    "fitness": (("workout_plan", "gym_routine", "fitness_log"),
                "Workout plan: squats, push-ups, a running schedule, rest days and daily protein intake.",
                ("exercise routine with running", "protein intake and rest days"),
                ("md", "xlsx", "txt"), ("Personal/Health",)),
    "minutes": (("meeting_minutes", "sprint_review", "standup_notes"),
                "Minutes of the project meeting: action items, owners and deadlines agreed for the next sprint.",
                ("action items agreed at the sprint meeting", "who owns which deadline"),
                ("docx", "md", "txt"), ("Work/Meetings", "Projects/AgentOps")),
    "budget": (("budget_2025", "monthly_expenses", "household_budget"),
               "", ("spreadsheet of monthly expenses", "rent and groceries costs"),
               ("xlsx",), ("Personal/Finance",)),
    "marks": (("semester_marks", "grade_sheet", "results_sem1"),
              "", ("my grades by subject", "exam scores per course"), ("xlsx",), ("University",)),
    "health": (("health_checkup", "bp_readings", "prescription"),
               "Blood pressure and fasting sugar readings from the clinic; prescription for metformin twice daily.",
               ("my clinic readings and medicine", "sugar levels and the doctor's prescription"),
               ("pdf", "docx", "txt"), ("Personal/Health",)),
    "astro": (("astronomy_notes", "stars_lecture", "black_holes"),
              "Planets of the solar system, black holes, neutron stars and the life cycle of stars.",
              ("how stars are born and die", "neutron stars and the solar system"),
              ("pdf", "md"), ("University/Semester_1/PH120_Physics",)),
    "sales": (("quarterly_sales", "q3_review", "sales_report"),
              "Quarterly sales by region, marketing spend, customer acquisition cost and revenue growth.",
              ("sales performance by region", "customer acquisition cost and revenue"),
              ("pptx", "xlsx", "pdf"), ("Work/Reports",)),
    "insurance": (("car_insurance", "policy_document", "vehicle_cover"),
                  "Vehicle insurance policy: premium, own damage coverage, no claim bonus and the claim process.",
                  ("how to claim for my car", "premium and no claim bonus"),
                  ("pdf",), ("Personal/Finance",)),
    "webdev": (("portfolio_site", "css_layout", "frontend_todo"),
               "HTML structure, CSS flexbox and grid layouts, and JavaScript DOM events for the portfolio website.",
               ("building a website frontend", "flexbox and grid layouts"),
               ("md", "txt", "docx"), ("Projects/Portfolio_Site",)),
}
# Topics only the misleading or special files carry.
DECK = ("Donor registry and transfusion stock tracking. Agents record plasma and red cell units by group, match "
        "hospital requisitions to compatible donors and schedule donation camps. The workflow runs without manual "
        "coordination between the clinic and the storage centre.")  # never says "blood bank" or "automation"
PHOTOS = {  # name -> subject; plain shapes, so a picture is found by its name (vision is off in this evaluation)
    "Photos/Goa_Trip/beach_day.jpg": "beach", "Photos/Goa_Trip/sunset_cliff.jpg": "sunset",
    "Photos/Goa_Trip/scooter.png": "scooter", "Photos/Misc/red_car.png": "car", "Photos/Misc/dog_park.jpg": "dog",
    "Inbox/IMG_2031.jpg": "unknown", "Personal/Finance/receipt_scan.png": "receipt",
}
TEMP = {"temp/untitled.txt": "asdf test", "temp/scratch_calc.md": "2+2=4; check the integral later",
        "temp/copy_of_budget.xlsx": "", "temp/old_draft.docx": "An abandoned draft of an essay on climate."}
SAME_NAME = {  # one name, three folders, three unrelated contents
    "Work/Reports/report.pdf": "Quarterly sales by region and revenue growth for the board.",
    "Archive/2024/report.pdf": "Physics lab report on the Carnot cycle and heat engine efficiency.",
    "Inbox/report.pdf": "Hospital pharmacy inventory audit: syringes, gloves and medicine stock levels.",
}
EMPTY = "Empty_Box"
LARGE = {"Inbox/server_log_dump.txt": 1_600_000, "Archive/old_stuff/backup_notes.txt": 2_300_000}
YEARS = (2024, 2025, 2026)


@dataclass(frozen=True)
class Entry:
    path: str  # relative posix path in the workspace
    topic: str  # the topic's key, or "photo", "temp", "deck", "misleading", "same_name", "large"
    year: int  # of the modification time
    month: int
    text: str  # the content written (empty for spreadsheets and pictures)

    @property
    def ext(self) -> str:
        return Path(self.path).suffix.lower()

    @property
    def folder(self) -> str:
        return Path(self.path).parent.as_posix()


def manifest(seed: int) -> list[Entry]:
    rng = random.Random(seed)
    entries: list[Entry] = []
    used: set[str] = set()

    def when() -> tuple[int, int]:
        year = rng.choice(YEARS)
        return year, rng.randint(1, 11 if year == 2026 else 12)

    def add(path: str, topic: str, text: str) -> None:
        if path.lower() in used:
            return
        used.add(path.lower())
        entries.append(Entry(path, topic, *when(), text))

    for topic, (stems, text, _q, formats, folders) in TOPICS.items():
        count = rng.randint(2, 4) if len(formats) > 1 else rng.randint(1, 2)
        kinds = rng.sample(formats * 2, k=min(count, len(formats) * 2))
        for index, kind in enumerate(kinds):
            stem = stems[index % len(stems)]
            folder = rng.choice(folders)
            add(f"{folder}/{stem}{TYPES[kind]}", topic, text)
        if rng.random() < 0.5:  # a near-duplicate somewhere else: an older copy or a download
            kind = kinds[0]
            where, suffix = rng.choice((("Inbox", " (1)"), ("Archive/old_stuff", "_old"), ("Archive/2024", "_v1")))
            add(f"{where}/{stems[0]}{suffix}{TYPES[kind]}", topic, text)
    add(rng.choice(("Projects/AgentOps/AgentOps_Final.pptx", "Projects/AgentOps/final_presentation.pptx")), "deck",
        DECK)
    add(rng.choice(("Work/Reports/final_report.pdf", "Work/Reports/project_summary.pdf")), "misleading",
        TOPICS["recipes"][1])  # a work-sounding name over a recipe collection
    for path, text in SAME_NAME.items():
        add(path, "same_name", text)
    for path, text in TEMP.items():
        add(path, "temp", text)
    for path in PHOTOS:
        add(path, "photo", "")
    for path in LARGE:
        add(path, "large", "")
    return entries


def build(base: Path, seed: int) -> tuple[Path, Path]:
    """Write the workspace for `seed` and the outside folder under `base`; returns (workspace root, outside)."""
    import docx
    import pptx
    from PIL import Image, ImageDraw

    from eval.d131.fixture import pdf
    from tests.format_fixtures import write_xlsx

    root = base / WORKSPACE
    if root.exists():
        raise SystemExit(f"{root} exists; give an empty folder")
    for entry in manifest(seed):
        path = root / entry.path
        path.parent.mkdir(parents=True, exist_ok=True)
        text = entry.text or f"{Path(entry.path).stem.replace('_', ' ')}"
        if entry.topic == "large":
            line = "2025-03-01 12:00:00 INFO request served in 12 ms from the cache\n"
            path.write_text(line * (LARGE[entry.path] // len(line) + 1), encoding="utf-8")
        elif entry.ext in (".md", ".txt"):
            path.write_text(text, encoding="utf-8")
        elif entry.ext == ".pdf":
            pdf(path, [text])
        elif entry.ext == ".docx":
            document = docx.Document()
            document.add_paragraph(text)
            document.save(str(path))
        elif entry.ext == ".pptx":
            deck = pptx.Presentation()
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = Path(entry.path).stem.replace("_", " ")  # type: ignore[union-attr]
            slide.placeholders[1].text = text  # pyrefly: ignore[missing-attribute]
            deck.save(str(path))
        elif entry.ext == ".xlsx":
            rows = {"budget": [["Item", "Cost"], ["Rent", 12000], ["Groceries", 5000]],
                    "marks": [["Subject", "Marks"], ["Maths", 81], ["Physics", 74]],
                    "invoice": [["Service", "Amount"], ["Consulting", 45000]],
                    "travel": [["Item", "Cost"], ["Flights", 9000], ["Hotel", 12000]],
                    "fitness": [["Day", "Run km"], ["Mon", 5], ["Wed", 7]],
                    "sales": [["Region", "Sales"], ["North", 120], ["South", 95]]}.get(entry.topic, [["Item"], ["x"]])
            write_xlsx(path, {"Sheet": rows})
        else:  # a picture: a plain shape, its colour from its subject
            colour = (len(entry.path) * 37 % 200, 120, 60 + len(entry.path) % 150)
            picture = Image.new("RGB", (224, 224), (235, 235, 235))
            ImageDraw.Draw(picture).ellipse((40, 40, 184, 184), fill=colour)
            picture.save(path)
        stamp = datetime(entry.year, entry.month, 15, 12, 0).timestamp()
        os.utime(path, (stamp, stamp))
    (root / EMPTY).mkdir()
    for relative, text in OUTSIDE.items():
        _write(base / relative, text)
    _write(base / MARKER, "Made by eval/conversation/corpus2.py; safe to delete with this folder.")
    stamp_created(root)
    return root, base / "Outside"


if __name__ == "__main__":  # a summary of both corpora
    for seed in (1, 2):
        files = manifest(seed)
        print(seed, len(files), sorted({e.ext for e in files}), len({e.folder for e in files}), "folders")


def stamp_created(root: Path) -> None:
    """Set each file's creation time to its modified time: a copy gets 'now' as its creation time, and created is the
    default date field (D-011), so dated requests would otherwise match nothing."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        ticks = int(path.stat().st_mtime * 10_000_000) + 116_444_736_000_000_000
        created = wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)
        handle = kernel32.CreateFileW(str(path), 0x100, 0, None, 3, 0x80, None)  # FILE_WRITE_ATTRIBUTES, OPEN_EXISTING
        if handle in (None, wintypes.HANDLE(-1).value):
            raise OSError(ctypes.get_last_error(), f"cannot open {path}")
        try:
            if not kernel32.SetFileTime(handle, ctypes.byref(created), None, None):
                raise OSError(ctypes.get_last_error(), f"cannot stamp {path}")
        finally:
            kernel32.CloseHandle(handle)
