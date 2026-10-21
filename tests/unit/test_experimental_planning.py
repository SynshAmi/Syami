from datetime import datetime
import unittest

from syami.application.search.experimental_planning import (
    ExperimentalQueryPlanner,
    plan_query_experimental,
)
from syami.domain.search import (
    IdentityKind,
    ImpliedSort,
    MetadataConfidence,
    MetadataEnforcement,
    MetadataPrecision,
    SearchMode,
)


class TestExperimentalQueryPlanner(unittest.TestCase):

    def setUp(self):
        # Anchor reference time to 2026-09-12 12:00:00 UTC (Saturday)
        self.ref_time = datetime(2026, 9, 12, 12, 0, 0).timestamp()
        self.planner = ExperimentalQueryPlanner(reference_time=self.ref_time)

    # ------------------------------------------------------------------
    # A. Multiword Filenames & Windows Paths with Spaces
    # ------------------------------------------------------------------

    def test_windows_path_with_spaces_and_extension(self):
        query = r"Find C:\Users\Student\Documents\Java Notes.pdf"
        plan = self.planner.plan(query)

        # Probes must contain full path and correct filename/stem
        path_probe = next((p for p in plan.identity_probes if p.kind == IdentityKind.PATH), None)
        fn_probe = next((p for p in plan.identity_probes if p.kind == IdentityKind.FILENAME), None)
        stem_probe = next((p for p in plan.identity_probes if p.kind == IdentityKind.STEM), None)

        self.assertIsNotNone(path_probe)
        self.assertEqual(path_probe.raw_value, r"C:\Users\Student\Documents\Java Notes.pdf")
        self.assertIn("c:/users/student/documents/java notes.pdf", path_probe.normalized_value)

        self.assertIsNotNone(fn_probe)
        self.assertEqual(fn_probe.raw_value, "Java Notes.pdf")
        self.assertEqual(fn_probe.normalized_value, "java notes.pdf")

        self.assertIsNotNone(stem_probe)
        self.assertEqual(stem_probe.raw_value, "Java Notes")
        self.assertEqual(stem_probe.normalized_value, "java_notes")

        # Identity dominant query: topical text should be None
        self.assertIsNone(plan.topical_text)
        self.assertEqual(plan.mode, SearchMode.IDENTITY_DOMINANT)

    def test_windows_path_with_spaces_in_directory_name(self):
        query = r"locate C:\Users\John Doe\My Projects\Final Report.docx"
        plan = self.planner.plan(query)

        path_probe = next(p for p in plan.identity_probes if p.kind == IdentityKind.PATH)
        self.assertEqual(path_probe.raw_value, r"C:\Users\John Doe\My Projects\Final Report.docx")
        fn_probe = next(p for p in plan.identity_probes if p.kind == IdentityKind.FILENAME)
        self.assertEqual(fn_probe.raw_value, "Final Report.docx")

    def test_multiword_filename_with_conversational_scaffolding(self):
        query = "Find Transformers Notes.pdf, the one containing the section about attention mechanisms"
        plan = self.planner.plan(query)

        # Must cleanly extract 'Transformers Notes.pdf' probe
        fn_probe = next((p for p in plan.identity_probes if p.kind == IdentityKind.FILENAME), None)
        stem_probe = next((p for p in plan.identity_probes if p.kind == IdentityKind.STEM), None)
        self.assertIsNotNone(fn_probe)
        self.assertEqual(fn_probe.raw_value, "Transformers Notes.pdf")
        self.assertEqual(fn_probe.normalized_value, "transformers notes.pdf")
        self.assertIsNotNone(stem_probe)
        self.assertEqual(stem_probe.normalized_value, "transformers_notes")

        # Topical text must be distilled to 'attention mechanisms' without conversational filler
        self.assertIsNotNone(plan.topical_text)
        self.assertEqual(plan.topical_text, "attention mechanisms")
        self.assertEqual(plan.mode, SearchMode.STANDARD)

    def test_named_file_syntax(self):
        query = "Find the file named Sonique Backend Architecture.md"
        plan = self.planner.plan(query)

        fn_probe = next((p for p in plan.identity_probes if p.kind == IdentityKind.FILENAME), None)
        self.assertIsNotNone(fn_probe)
        self.assertEqual(fn_probe.raw_value, "Sonique Backend Architecture.md")
        self.assertEqual(fn_probe.normalized_value, "sonique backend architecture.md")

        # Command prefix and marker stripped: pure identity
        self.assertIsNone(plan.topical_text)
        self.assertEqual(plan.mode, SearchMode.IDENTITY_DOMINANT)

    def test_adversarial_filename_backward_scan_boundary(self):
        """Counterexample: scanning backward must NOT absorb 'notes about' into the filename."""
        query = "Find notes about transformers.pdf"
        plan = self.planner.plan(query)

        fn_probe = next(p for p in plan.identity_probes if p.kind == IdentityKind.FILENAME)
        # Must be 'transformers.pdf', NOT 'notes about transformers.pdf'
        self.assertEqual(fn_probe.raw_value, "transformers.pdf")
        self.assertEqual(fn_probe.normalized_value, "transformers.pdf")

    def test_adversarial_conjunction_before_filename(self):
        """Counterexample: conjunction 'and' must terminate filename backward boundary."""
        query = "notes on deep learning and transformers.pdf"
        plan = self.planner.plan(query)

        fn_probe = next(p for p in plan.identity_probes if p.kind == IdentityKind.FILENAME)
        self.assertEqual(fn_probe.raw_value, "transformers.pdf")
        self.assertIn("deep learning", plan.topical_text.lower())

    def test_multiple_candidate_filenames(self):
        query = "compare model1.py and model2.py"
        plan = self.planner.plan(query)

        fn_probes = [p.raw_value for p in plan.identity_probes if p.kind == IdentityKind.FILENAME]
        self.assertIn("model1.py", fn_probes)
        self.assertIn("model2.py", fn_probes)
        self.assertEqual(len(fn_probes), 2)

    # ------------------------------------------------------------------
    # B. Natural-Language Folder References
    # ------------------------------------------------------------------

    def test_natural_language_folder_inside_with_spaces(self):
        query = "Find the notes about Docker inside my college projects folder"
        plan = self.planner.plan(query)

        loc_preds = [p for p in plan.metadata_predicates if p.field == "path_prefix"]
        self.assertEqual(len(loc_preds), 1)
        self.assertEqual(loc_preds[0].canonical_value, "college projects")
        self.assertEqual(loc_preds[0].confidence, MetadataConfidence.MEDIUM)
        self.assertEqual(loc_preds[0].enforcement, MetadataEnforcement.STRICT_PREFERRED)

        # Topic must be preserved separately without folder pollution
        self.assertEqual(plan.topical_text, "Docker")

    def test_natural_language_folder_variations(self):
        # 'under our shared directory'
        plan1 = self.planner.plan("search for invoices under our shared directory")
        loc_preds1 = [p for p in plan1.metadata_predicates if p.field == "path_prefix"]
        self.assertEqual(len(loc_preds1), 1)
        self.assertEqual(loc_preds1[0].canonical_value, "shared")
        self.assertEqual(plan1.topical_text, "invoices")

        # 'in research papers folder'
        plan2 = self.planner.plan("notes on attention in research papers folder")
        loc_preds2 = [p for p in plan2.metadata_predicates if p.field == "path_prefix"]
        self.assertEqual(len(loc_preds2), 1)
        self.assertEqual(loc_preds2[0].canonical_value, "research papers")
        self.assertEqual(plan2.topical_text, "attention")

    def test_adversarial_folder_near_misses(self):
        # 1. 'notes about folder permissions' -> 'folder' is a topic word, NOT a path constraint
        plan1 = self.planner.plan("notes about folder permissions")
        loc_preds1 = [p for p in plan1.metadata_predicates if p.field == "path_prefix"]
        self.assertEqual(len(loc_preds1), 0)
        self.assertIn("folder permissions", plan1.topical_text)

        # 2. 'projects about docker' -> 'projects' is topic, no preposition
        plan2 = self.planner.plan("projects about docker")
        loc_preds2 = [p for p in plan2.metadata_predicates if p.field == "path_prefix"]
        self.assertEqual(len(loc_preds2), 0)

        # 3. 'notes inside folder' -> missing folder name
        plan3 = self.planner.plan("notes inside folder")
        loc_preds3 = [p for p in plan3.metadata_predicates if p.field == "path_prefix"]
        self.assertEqual(len(loc_preds3), 0)

    # ------------------------------------------------------------------
    # C. Conversational Scaffolding
    # ------------------------------------------------------------------

    def test_conversational_scaffolding_q6(self):
        query = "Can you find the document in which I studied operating system deadlocks?"
        plan = self.planner.plan(query)

        self.assertEqual(plan.topical_text, "operating system deadlocks")
        self.assertEqual(plan.semantic_text, "operating system deadlocks")
        self.assertEqual(len(plan.identity_probes), 0)
        self.assertEqual(len(plan.metadata_predicates), 0)

    def test_conversational_scaffolding_q18(self):
        query = "Find the compiler design notes I used last semester"
        plan = self.planner.plan(query)

        self.assertEqual(plan.topical_text, "compiler design")
        # Unresolved temporal reference diagnostic must be logged
        self.assertTrue(any("last semester" in d for d in plan.diagnostics))

    def test_polite_command_heads(self):
        query = "Could you please show me files discussing distributed consensus"
        plan = self.planner.plan(query)
        self.assertEqual(plan.topical_text, "distributed consensus")

    # ------------------------------------------------------------------
    # D. Qualitative Size Language
    # ------------------------------------------------------------------

    def test_qualitative_size_large_pdfs_q16(self):
        query = "Find large PDFs about distributed systems modified last week"
        plan = self.planner.plan(query)

        # Size predicate check (existing 5MB SOFT_ONLY rule)
        size_preds = [p for p in plan.metadata_predicates if p.field == "size"]
        self.assertEqual(len(size_preds), 1)
        self.assertEqual(size_preds[0].operator, "gte")
        self.assertEqual(size_preds[0].canonical_value, 5 * 1024 * 1024)
        self.assertEqual(size_preds[0].confidence, MetadataConfidence.LOW)
        self.assertEqual(size_preds[0].enforcement, MetadataEnforcement.SOFT_ONLY)

        # File type predicate check
        ext_preds = [p for p in plan.metadata_predicates if p.field == "extension"]
        self.assertEqual(len(ext_preds), 1)
        self.assertEqual(ext_preds[0].canonical_value, ".pdf")

        # Modified_at predicate check
        date_preds = [p for p in plan.metadata_predicates if p.field == "modified_at"]
        self.assertEqual(len(date_preds), 1)

        # Topical text must NOT contain 'large'
        self.assertEqual(plan.topical_text, "distributed systems")

    def test_adversarial_size_topic_large_language_models(self):
        """Crucial test: 'large language models' must NOT trigger a size predicate."""
        query = "Find notes about large language models"
        plan = self.planner.plan(query)

        size_preds = [p for p in plan.metadata_predicates if p.field == "size"]
        self.assertEqual(len(size_preds), 0)
        self.assertIn("large language models", plan.topical_text)

    def test_qualitative_size_small_documents(self):
        query = "Find small documents on python scripting"
        plan = self.planner.plan(query)

        size_preds = [p for p in plan.metadata_predicates if p.field == "size"]
        self.assertEqual(len(size_preds), 1)
        self.assertEqual(size_preds[0].operator, "lte")
        self.assertEqual(size_preds[0].canonical_value, 100 * 1024)
        self.assertEqual(plan.topical_text, "python scripting")


if __name__ == "__main__":
    unittest.main()
