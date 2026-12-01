"""Contract tests of the version 1 plan types (moved from tests/unit/test_search_domain.py in S5)."""
import unittest

from experiments.legacy_plan import (
    IdentityKind,
    IdentityProbe,
    ImpliedSort,
    MetadataConfidence,
    MetadataEnforcement,
    MetadataPrecision,
    MetadataPredicate,
    SearchMode,
    SearchQueryPlan,
)


class TestLegacyPlanContracts(unittest.TestCase):

    def test_identity_enums_and_probe(self):
        self.assertEqual(IdentityKind.PATH.value, "path")
        self.assertEqual(IdentityKind.FILENAME.value, "filename")
        self.assertEqual(IdentityKind.STEM.value, "stem")
        self.assertEqual(IdentityKind.IDENTIFIER_SEQUENCE.value, "identifier_sequence")

        probe = IdentityProbe(
            raw_value="report.pdf",
            normalized_value="report.pdf",
            kind=IdentityKind.FILENAME,
            source_span=(0, 10),
            specificity=1.0,
            origin="query",
        )

        self.assertEqual(probe.raw_value, "report.pdf")
        self.assertEqual(probe.kind, IdentityKind.FILENAME)
        self.assertEqual(probe.source_span, (0, 10))
        self.assertEqual(probe.specificity, 1.0)

    def test_metadata_enums_and_predicate(self):
        self.assertEqual(MetadataConfidence.HIGH.value, "high")
        self.assertEqual(MetadataConfidence.MEDIUM.value, "medium")
        self.assertEqual(MetadataConfidence.LOW.value, "low")

        self.assertEqual(MetadataEnforcement.MANDATORY.value, "mandatory")
        self.assertEqual(MetadataEnforcement.STRICT_PREFERRED.value, "strict_preferred")
        self.assertEqual(MetadataEnforcement.SOFT_ONLY.value, "soft_only")

        self.assertEqual(MetadataPrecision.EXACT.value, "exact")
        self.assertEqual(MetadataPrecision.RANGE.value, "range")
        self.assertEqual(MetadataPrecision.FUZZY.value, "fuzzy")
        self.assertEqual(MetadataPrecision.SET.value, "set")

        predicate = MetadataPredicate(
            field="extension",
            operator="eq",
            canonical_value=".pdf",
            source_span=(0, 4),
            confidence=MetadataConfidence.HIGH,
            enforcement=MetadataEnforcement.MANDATORY,
            precision=MetadataPrecision.EXACT,
            raw_text="only PDFs",
        )

        self.assertEqual(predicate.field, "extension")
        self.assertEqual(predicate.operator, "eq")
        self.assertEqual(predicate.canonical_value, ".pdf")
        self.assertEqual(predicate.confidence, MetadataConfidence.HIGH)
        self.assertEqual(predicate.enforcement, MetadataEnforcement.MANDATORY)

    def test_search_query_plan_defaults_and_fields(self):
        plan = SearchQueryPlan(
            original_text="kalman filter pdf",
            normalized_text="kalman filter pdf",
            topical_text="kalman filter",
            semantic_text="kalman filter",
            quoted_phrases=["kalman filter"],
            identity_probes=[
                IdentityProbe(
                    raw_value="kalman",
                    normalized_value="kalman",
                    kind=IdentityKind.STEM,
                )
            ],
            metadata_predicates=[
                MetadataPredicate(
                    field="extension",
                    operator="eq",
                    canonical_value=".pdf",
                    confidence=MetadataConfidence.MEDIUM,
                    enforcement=MetadataEnforcement.STRICT_PREFERRED,
                )
            ],
            mode=SearchMode.STANDARD,
            implied_sort=ImpliedSort.RELEVANCE,
            diagnostics=["test diagnostic"],
        )

        self.assertEqual(plan.original_text, "kalman filter pdf")
        self.assertEqual(plan.topical_text, "kalman filter")
        self.assertEqual(len(plan.quoted_phrases), 1)
        self.assertEqual(len(plan.identity_probes), 1)
        self.assertEqual(len(plan.metadata_predicates), 1)
        self.assertEqual(plan.mode, SearchMode.STANDARD)
        self.assertEqual(plan.implied_sort, ImpliedSort.RELEVANCE)


if __name__ == "__main__":
    unittest.main()
