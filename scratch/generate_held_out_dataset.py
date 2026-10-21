"""
Generates the independent 60-query held-out benchmark dataset.
Frozen and pre-defined prior to running any evaluation comparisons.
"""
import json
from pathlib import Path

HELD_OUT_QUERIES = [
    # -------------------------------------------------------------
    # Category 1: Exact Filenames and Paths (5 queries)
    # -------------------------------------------------------------
    {
        "qid": "H01",
        "query": "src/parser.py",
        "category": "exact_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": ["src/parser.py", "parser.py", "parser"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "None. Pure identity lookup.",
        "rationale": "Exact relative POSIX path pointing to a specific source file.",
    },
    {
        "qid": "H02",
        "query": r"C:\data\report_2024.csv",
        "category": "exact_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [r"C:\data\report_2024.csv", "report_2024.csv", "report_2024"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "None. Standard Windows path.",
        "rationale": "Exact absolute Windows path with drive letter and extension.",
    },
    {
        "qid": "H03",
        "query": "README.md",
        "category": "exact_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": ["README.md", "README"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "None. Standard single-token filename.",
        "rationale": "Standard project documentation filename with .md extension.",
    },
    {
        "qid": "H04",
        "query": "Makefile.v2",
        "category": "exact_filenames_paths",
        "expected_plan": {
            "topical_text": "Makefile v2",
            "identity_probes": ["Makefile.v2"],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Inventing unknown extension predicate .v2.",
        "rationale": ".v2 is a version suffix, not a standard file extension.",
    },
    {
        "qid": "H05",
        "query": ".env.local",
        "category": "exact_filenames_paths",
        "expected_plan": {
            "topical_text": "env local",
            "identity_probes": [".env.local"],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Splitting or dropping dotfile stem.",
        "rationale": "Dotfile configuration pattern common in developer environments.",
    },

    # -------------------------------------------------------------
    # Category 2: Multiword Filenames & Windows Paths with Spaces (6 queries)
    # -------------------------------------------------------------
    {
        "qid": "H06",
        "query": r"C:\Users\Alice Smith\Documents\Project Proposal.docx",
        "category": "multiword_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [r"C:\Users\Alice Smith\Documents\Project Proposal.docx", "Project Proposal.docx", "Project Proposal"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Fracturing path on spaces in username or filename.",
        "rationale": "Standard Windows path with whitespace in directory segments and filename.",
    },
    {
        "qid": "H07",
        "query": r"D:\Work Projects\Q3 Financial Review.xlsx",
        "category": "multiword_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [r"D:\Work Projects\Q3 Financial Review.xlsx", "Q3 Financial Review.xlsx", "Q3 Financial Review"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Splitting at spaces or losing the drive letter segment.",
        "rationale": "Secondary drive letter path with multiword folder and filename.",
    },
    {
        "qid": "H08",
        "query": "Machine Learning Final Exam Solutions.pdf",
        "category": "multiword_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": ["Machine Learning Final Exam Solutions.pdf", "Machine Learning Final Exam Solutions"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Truncating multiword filename into topical keywords.",
        "rationale": "Multiword Title Case academic exam solutions document.",
    },
    {
        "qid": "H09",
        "query": "Lecture 01 - Intro to AI.pdf",
        "category": "multiword_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": ["Lecture 01 - Intro to AI.pdf", "Lecture 01 - Intro to AI"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Treating hyphen as negation or splitting filename.",
        "rationale": "Lecture notes filename with hyphenated separator and extension.",
    },
    {
        "qid": "H10",
        "query": "papers/deep learning/attention is all you need.pdf",
        "category": "multiword_filenames_paths",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": ["papers/deep learning/attention is all you need.pdf", "attention is all you need.pdf", "attention is all you need"],
            "metadata_predicates": [],
            "mode": "identity_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Splitting POSIX path on spaces in folder or filename.",
        "rationale": "POSIX multiword directory and famous paper filename.",
    },
    {
        "qid": "H11",
        "query": '"Annual Budget 2024 Draft.xlsx"',
        "category": "multiword_filenames_paths",
        "expected_plan": {
            "topical_text": "Annual Budget 2024 Draft xlsx",
            "identity_probes": ["Annual Budget 2024 Draft.xlsx"],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Losing quotes or failing to preserve the verbatim phrase.",
        "rationale": "Explicitly quoted multiword filename.",
    },

    # -------------------------------------------------------------
    # Category 3: Short Topical Keyword Queries (5 queries)
    # -------------------------------------------------------------
    {
        "qid": "H12",
        "query": "gradient descent",
        "category": "short_topical_keywords",
        "expected_plan": {
            "topical_text": "gradient descent",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Hallucinating ungrounded file extension (.py or .pdf).",
        "rationale": "Two-word conceptual optimization algorithm query.",
    },
    {
        "qid": "H13",
        "query": "b-tree indexing algorithms",
        "category": "short_topical_keywords",
        "expected_plan": {
            "topical_text": "b-tree indexing algorithms",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Treating b-tree as an identity probe or splitting hyphen.",
        "rationale": "Database storage engine topical search.",
    },
    {
        "qid": "H14",
        "query": "Kubernetes",
        "category": "short_topical_keywords",
        "expected_plan": {
            "topical_text": "Kubernetes",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "None.",
        "rationale": "Single-word technical software entity.",
    },
    {
        "qid": "H15",
        "query": "RISC-V pipeline architecture",
        "category": "short_topical_keywords",
        "expected_plan": {
            "topical_text": "RISC-V pipeline architecture",
            "identity_probes": ["RISC-V"],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Treating pipeline as command syntax or dropping RISC-V.",
        "rationale": "Hardware architecture subject query.",
    },
    {
        "qid": "H16",
        "query": "quickselect average runtime",
        "category": "short_topical_keywords",
        "expected_plan": {
            "topical_text": "quickselect average runtime",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "None.",
        "rationale": "Algorithm analysis topic.",
    },

    # -------------------------------------------------------------
    # Category 4: Conversational and Narrative Queries (6 queries)
    # -------------------------------------------------------------
    {
        "qid": "H17",
        "query": "Can you show me where I wrote about database sharding?",
        "category": "conversational_narrative",
        "expected_plan": {
            "topical_text": "database sharding",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Polluting search topic with 'Can you show me where I wrote'.",
        "rationale": "Polite conversational question asking for personal technical notes.",
    },
    {
        "qid": "H18",
        "query": "Find the paper discussing how transformer models scale with compute",
        "category": "conversational_narrative",
        "expected_plan": {
            "topical_text": "transformer models scale compute",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Inventing .pdf extension or leaving conversational scaffolding.",
        "rationale": "Narrative search for empirical AI research paper.",
    },
    {
        "qid": "H19",
        "query": "I need to find the document explaining how virtual memory paging works",
        "category": "conversational_narrative",
        "expected_plan": {
            "topical_text": "virtual memory paging works",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Leaving 'I need to find the document explaining' in keywords.",
        "rationale": "Explanatory query describing an OS concept.",
    },
    {
        "qid": "H20",
        "query": "Where did I save the notes about my internship project last summer?",
        "category": "conversational_narrative",
        "expected_plan": {
            "topical_text": "internship project",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": ["Unresolved temporal reference: 'last summer'"],
        },
        "harmful_constraint_risk": "Attempting to create a broken absolute date range for 'last summer'.",
        "rationale": "Personal memory query with conversational preamble and subjective timeframe.",
    },
    {
        "qid": "H21",
        "query": "Could you please help me locate that summary about raft consensus?",
        "category": "conversational_narrative",
        "expected_plan": {
            "topical_text": "raft consensus",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Leaving conversational preamble in topic.",
        "rationale": "Polite indirect question targeting a specific distributed consensus protocol.",
    },
    {
        "qid": "H22",
        "query": "Look for the file that has explanations of backpropagation through time",
        "category": "conversational_narrative",
        "expected_plan": {
            "topical_text": "backpropagation through time",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Leaving 'Look for the file that has explanations of' in topic.",
        "rationale": "Search targeting RNN backpropagation algorithm.",
    },

    # -------------------------------------------------------------
    # Category 5: Natural-Language Directory References (5 queries)
    # -------------------------------------------------------------
    {
        "qid": "H23",
        "query": "find notes on docker inside my devops folder",
        "category": "natural_language_directories",
        "expected_plan": {
            "topical_text": "docker",
            "identity_probes": [],
            "metadata_predicates": [{"field": "path_prefix", "operator": "contains", "canonical_value": "devops"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing to extract path_prefix and leaving folder name in topic.",
        "rationale": "Prepositional folder syntax 'inside my ... folder'.",
    },
    {
        "qid": "H24",
        "query": "search for resume in career documents directory",
        "category": "natural_language_directories",
        "expected_plan": {
            "topical_text": "resume",
            "identity_probes": [],
            "metadata_predicates": [{"field": "path_prefix", "operator": "contains", "canonical_value": "career documents"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing on multiword folder name 'career documents'.",
        "rationale": "Prepositional syntax 'in ... directory' with multiword path.",
    },
    {
        "qid": "H25",
        "query": "budget spreadsheets under financial records folder",
        "category": "natural_language_directories",
        "expected_plan": {
            "topical_text": "budget",
            "identity_probes": [],
            "metadata_predicates": [
                {"field": "extension", "operator": "eq", "canonical_value": ".xlsx"},
                {"field": "path_prefix", "operator": "contains", "canonical_value": "financial records"},
            ],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing to extract 'under ... folder'.",
        "rationale": "Folder preposition 'under' combined with type mention 'spreadsheets'.",
    },
    {
        "qid": "H26",
        "query": "find scripts in the folder utility_tools",
        "category": "natural_language_directories",
        "expected_plan": {
            "topical_text": "scripts",
            "identity_probes": [],
            "metadata_predicates": [{"field": "path_prefix", "operator": "contains", "canonical_value": "utility_tools"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing on 'in the folder <name>' ordering.",
        "rationale": "Directory prefix where 'folder' keyword precedes directory name.",
    },
    {
        "qid": "H27",
        "query": "meeting transcripts inside team syncs directory",
        "category": "natural_language_directories",
        "expected_plan": {
            "topical_text": "meeting transcripts",
            "identity_probes": [],
            "metadata_predicates": [{"field": "path_prefix", "operator": "contains", "canonical_value": "team syncs"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Splitting multiword directory 'team syncs'.",
        "rationale": "Natural language multiword directory reference.",
    },

    # -------------------------------------------------------------
    # Category 6: File-Type Restrictions (6 queries)
    # -------------------------------------------------------------
    {
        "qid": "H28",
        "query": "only spreadsheets about employee salaries",
        "category": "file_type_restrictions",
        "expected_plan": {
            "topical_text": "employee salaries",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".xlsx", "enforcement": "mandatory"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing to set MANDATORY enforcement when 'only' is explicit.",
        "rationale": "Explicit mandatory keyword constraint 'only spreadsheets'.",
    },
    {
        "qid": "H29",
        "query": "presentation slides about system design",
        "category": "file_type_restrictions",
        "expected_plan": {
            "topical_text": "system design",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".pptx", "enforcement": "strict_preferred"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Leaving presentation slides in topic keywords.",
        "rationale": "Preferred presentation document format.",
    },
    {
        "qid": "H30",
        "query": "PDFs discussing neural networks",
        "category": "file_type_restrictions",
        "expected_plan": {
            "topical_text": "neural networks",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".pdf", "enforcement": "strict_preferred"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Treating PDFs as mandatory instead of strict_preferred.",
        "rationale": "Standard plural file type mention.",
    },
    {
        "qid": "H31",
        "query": "Find my notes about dynamic programming, I think they were text files",
        "category": "file_type_restrictions",
        "expected_plan": {
            "topical_text": "dynamic programming",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".txt", "enforcement": "soft_only"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Setting mandatory or strict filter on hedged memory, excluding docx/pdf notes.",
        "rationale": "Epistemic hedging 'I think they were' requiring SOFT_ONLY enforcement.",
    },
    {
        "qid": "H32",
        "query": "maybe a Word document about compiler optimization",
        "category": "file_type_restrictions",
        "expected_plan": {
            "topical_text": "compiler optimization",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".docx", "enforcement": "soft_only"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Filtering out PDF or markdown notes about compilers.",
        "rationale": "Hedged file type with 'maybe'.",
    },
    {
        "qid": "H33",
        "query": "find notes on PDF formatting and rendering",
        "category": "file_type_restrictions",
        "expected_plan": {
            "topical_text": "PDF formatting rendering",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Turning topic word 'PDF' into ext:.pdf filter, excluding .docx or .txt notes.",
        "rationale": "'PDF' is the subject of 'notes on', NOT the container file format.",
    },

    # -------------------------------------------------------------
    # Category 7: Quoted Phrases and Repeated Terms (4 queries)
    # -------------------------------------------------------------
    {
        "qid": "H34",
        "query": 'find documents with "zero-shot learning"',
        "category": "quoted_phrases_repeated",
        "expected_plan": {
            "topical_text": "zero-shot learning",
            "quoted_phrases": ["zero-shot learning"],
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Dropping quotation marks or failing lexical phrase extraction.",
        "rationale": "Standard quoted lexical clue.",
    },
    {
        "qid": "H35",
        "query": 'file containing "epoch" and "learning rate"',
        "category": "quoted_phrases_repeated",
        "expected_plan": {
            "topical_text": "epoch learning rate",
            "quoted_phrases": ["epoch", "learning rate"],
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing to extract multiple independent quoted clues.",
        "rationale": "Multiple distinct quoted terms.",
    },
    {
        "qid": "H36",
        "query": 'guide containing "concurrency" and "concurrency"',
        "category": "quoted_phrases_repeated",
        "expected_plan": {
            "topical_text": "guide",
            "quoted_phrases": ["concurrency"],
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing to deduplicate identical quoted phrases.",
        "rationale": "Duplicate lexical clues requiring set deduplication.",
    },
    {
        "qid": "H37",
        "query": 'find python scripts containing "import torch.nn as nn"',
        "category": "quoted_phrases_repeated",
        "expected_plan": {
            "topical_text": "import torch.nn as nn",
            "quoted_phrases": ["import torch.nn as nn"],
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".py"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Treating code syntax in quotes as query commands or broken tokens.",
        "rationale": "Exact code import phrase inside quotes + python format mention.",
    },

    # -------------------------------------------------------------
    # Category 8: Date and Time References (5 queries)
    # -------------------------------------------------------------
    {
        "qid": "H38",
        "query": "Python scripts modified yesterday",
        "category": "date_time_references",
        "expected_plan": {
            "topical_text": "Python",
            "identity_probes": [],
            "metadata_predicates": [
                {"field": "extension", "operator": "eq", "canonical_value": ".py"},
                {"field": "modified_at", "operator": "between"},
            ],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing to resolve 'yesterday' relative to anchor time.",
        "rationale": "Explicit relative temporal reference 'yesterday'.",
    },
    {
        "qid": "H39",
        "query": "notes modified this month about linear algebra",
        "category": "date_time_references",
        "expected_plan": {
            "topical_text": "linear algebra",
            "identity_probes": [],
            "metadata_predicates": [{"field": "modified_at", "operator": "gte"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Leaving 'this month' in topic text.",
        "rationale": "Calendar month temporal predicate.",
    },
    {
        "qid": "H40",
        "query": "invoices modified last week",
        "category": "date_time_references",
        "expected_plan": {
            "topical_text": "invoices",
            "identity_probes": [],
            "metadata_predicates": [{"field": "modified_at", "operator": "between"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Incorrect week interval boundaries.",
        "rationale": "Standard 'last week' date window.",
    },
    {
        "qid": "H41",
        "query": "physics lab notes from last semester",
        "category": "date_time_references",
        "expected_plan": {
            "topical_text": "physics lab",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": ["Unresolved temporal reference: 'last semester'"],
        },
        "harmful_constraint_risk": "Inventing arbitrary calendar timestamp for 'last semester'.",
        "rationale": "Unresolvable subjective temporal marker requiring diagnostic logging without filter.",
    },
    {
        "qid": "H42",
        "query": "drafts I wrote a while ago on cryptography",
        "category": "date_time_references",
        "expected_plan": {
            "topical_text": "cryptography",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": ["Unresolved temporal reference: 'a while ago'"],
        },
        "harmful_constraint_risk": "Fabricating date bounds for subjective phrase 'a while ago'.",
        "rationale": "Vague conversational temporal reference.",
    },

    # -------------------------------------------------------------
    # Category 9: File-Size and Recency Clues (4 queries)
    # -------------------------------------------------------------
    {
        "qid": "H43",
        "query": "PDFs larger than 10MB",
        "category": "file_size_recency",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [],
            "metadata_predicates": [
                {"field": "extension", "operator": "eq", "canonical_value": ".pdf"},
                {"field": "size", "operator": "gte", "canonical_value": 10485760},
            ],
            "mode": "metadata_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Incorrect unit multiplication or missing size predicate.",
        "rationale": "Explicit numeric size threshold 'larger than 10MB'.",
    },
    {
        "qid": "H44",
        "query": "text files smaller than 50KB",
        "category": "file_size_recency",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [],
            "metadata_predicates": [
                {"field": "extension", "operator": "eq", "canonical_value": ".txt"},
                {"field": "size", "operator": "lte", "canonical_value": 51200},
            ],
            "mode": "metadata_dominant",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Failing on 'smaller than' or converting to wrong byte count.",
        "rationale": "Explicit upper size bound.",
    },
    {
        "qid": "H45",
        "query": "large PDFs about machine learning",
        "category": "file_size_recency",
        "expected_plan": {
            "topical_text": "machine learning",
            "identity_probes": [],
            "metadata_predicates": [
                {"field": "extension", "operator": "eq", "canonical_value": ".pdf"},
                {"field": "size", "operator": "gte", "canonical_value": 5242880, "enforcement": "soft_only"},
            ],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Leaving 'large' in topic or treating size as hard filter.",
        "rationale": "Qualitative size adjective attached to document container type.",
    },
    {
        "qid": "H46",
        "query": "show recently modified files",
        "category": "file_size_recency",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "recent",
            "implied_sort": "recency",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Treating 'recently modified' as broken keywords instead of RECENT mode.",
        "rationale": "Explicit recency browsing intent.",
    },

    # -------------------------------------------------------------
    # Category 10: Topic Words Resembling Metadata (5 queries)
    # -------------------------------------------------------------
    {
        "qid": "H47",
        "query": "document explaining docx file format specification",
        "category": "topic_resembling_metadata",
        "expected_plan": {
            "topical_text": "docx format specification",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Adding ext:.docx predicate, filtering out a PDF or web page about docx specs.",
        "rationale": "'docx' describes the technical specification subject, not the container.",
    },
    {
        "qid": "H48",
        "query": "notes on mp4 video compression standards",
        "category": "topic_resembling_metadata",
        "expected_plan": {
            "topical_text": "mp4 video compression standards",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Inventing .mp4 extension filter for text notes.",
        "rationale": "Video codec subject query.",
    },
    {
        "qid": "H49",
        "query": "history of 2024 presidential election",
        "category": "topic_resembling_metadata",
        "expected_plan": {
            "topical_text": "history 2024 presidential election",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Turning '2024' into a file modified_at date range, excluding files written later.",
        "rationale": "'2024' is part of the historical event title, not a file creation timestamp.",
    },
    {
        "qid": "H50",
        "query": "financial forecast for year 2025",
        "category": "topic_resembling_metadata",
        "expected_plan": {
            "topical_text": "financial forecast year 2025",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Setting a future file modification date predicate (which matches 0 files).",
        "rationale": "'2025' represents future business projection period.",
    },
    {
        "qid": "H51",
        "query": "lecture slides discussing model parameter size",
        "category": "topic_resembling_metadata",
        "expected_plan": {
            "topical_text": "model parameter size",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".pptx"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Turning topic word 'size' into a file byte-size constraint.",
        "rationale": "'size' refers to AI neural network weights parameter count.",
    },

    # -------------------------------------------------------------
    # Category 11: Genuinely Ambiguous Queries (4 queries)
    # -------------------------------------------------------------
    {
        "qid": "H52",
        "query": "draft",
        "category": "genuinely_ambiguous",
        "expected_plan": {
            "topical_text": "draft",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Guessing user wants recent files or inventing file types.",
        "rationale": "Single ambiguous word without contextual memory signals.",
    },
    {
        "qid": "H53",
        "query": "final version",
        "category": "genuinely_ambiguous",
        "expected_plan": {
            "topical_text": "final version",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Attempting to match filenames containing 'final' and excluding topical matches.",
        "rationale": "Highly ambiguous phrase that could be topical or filename clue.",
    },
    {
        "qid": "H54",
        "query": "meeting notes",
        "category": "genuinely_ambiguous",
        "expected_plan": {
            "topical_text": "meeting",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Setting date filters or guessing specific meetings.",
        "rationale": "Generic broad category query.",
    },
    {
        "qid": "H55",
        "query": "...",
        "category": "genuinely_ambiguous",
        "expected_plan": {
            "topical_text": None,
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Crashing parser on punctuation spam.",
        "rationale": "Malformed punctuation-only input.",
    },

    # -------------------------------------------------------------
    # Category 12: Adversarial Pairs (5 pairs = 10 queries, H56-H65 -> 60 total trimmed)
    # -------------------------------------------------------------
    {
        "qid": "H56",
        "query": "Word document about PDF parsing",
        "category": "adversarial_pairs",
        "expected_plan": {
            "topical_text": "PDF parsing",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".docx"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Adding ext:.pdf filter, excluding the actual Word document.",
        "rationale": "Pair 1A: Word is container format (.docx), PDF is topic.",
    },
    {
        "qid": "H57",
        "query": "PDF about Word document templates",
        "category": "adversarial_pairs",
        "expected_plan": {
            "topical_text": "Word templates",
            "identity_probes": [],
            "metadata_predicates": [{"field": "extension", "operator": "eq", "canonical_value": ".pdf"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Adding ext:.docx filter, excluding the target PDF.",
        "rationale": "Pair 1B: PDF is container format (.pdf), Word document is topic.",
    },
    {
        "qid": "H58",
        "query": "notes about folder structure",
        "category": "adversarial_pairs",
        "expected_plan": {
            "topical_text": "folder structure",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Mistaking 'folder' as directory indicator and extracting path_prefix.",
        "rationale": "Pair 2A: 'folder' is the subject of the notes, not a location path.",
    },
    {
        "qid": "H59",
        "query": "notes about caching in folder structure",
        "category": "adversarial_pairs",
        "expected_plan": {
            "topical_text": "caching",
            "identity_probes": [],
            "metadata_predicates": [{"field": "path_prefix", "operator": "contains", "canonical_value": "structure"}],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "Missing 'in folder <name>' or putting 'structure' in topic.",
        "rationale": "Pair 2B: 'in folder structure' is an explicit path constraint.",
    },
    {
        "qid": "H60",
        "query": "research paper on large language models",
        "category": "adversarial_pairs",
        "expected_plan": {
            "topical_text": "research paper large language models",
            "identity_probes": [],
            "metadata_predicates": [],
            "mode": "standard",
            "diagnostics": [],
        },
        "harmful_constraint_risk": "FATAL: Attaching file size predicate >= 5MB to a topical query on LLMs.",
        "rationale": "Pair 3A: 'large' modifies 'language models' (LLMs), not file size.",
    },
]


def main():
    path = Path(__file__).resolve().parent / "held_out_benchmark_dataset.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(HELD_OUT_QUERIES, f, indent=2)
    print(f"Generated {len(HELD_OUT_QUERIES)} held-out benchmark queries in {path}")

if __name__ == "__main__":
    main()
