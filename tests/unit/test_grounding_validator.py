import pytest
from syami.application.search.llm_planning import GroundingValidator
from syami.domain.search import (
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


def test_inferred_extension_and_path_rejected():
    """'Find my notes about Java' — no inferred extension or path allowed."""
    query = "Find my notes about Java"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Java",
        semantic_text="Java",
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            ),
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".md",
                confidence=MetadataConfidence.LOW,
                enforcement=MetadataEnforcement.SOFT_ONLY,
            ),
            MetadataPredicate(
                field="path_prefix",
                operator="contains",
                canonical_value="notes",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.SOFT_ONLY,
            ),
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.metadata_predicates) == 0
    assert validated_plan.topical_text == "Java"
    assert any("Dropped ungrounded extension predicate: '.pdf'" in c for c in corrections)
    assert any("Dropped ungrounded extension predicate: '.md'" in c for c in corrections)
    assert any("Dropped generic folder word 'notes'" in c for c in corrections)


def test_explicitly_supported_extension_preserved():
    """'Find only PDFs about Java' — explicitly supported PDF restriction preserved as mandatory."""
    query = "Find only PDFs about Java"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Java",
        semantic_text="Java",
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.HIGH,
                enforcement=MetadataEnforcement.MANDATORY,
            )
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.metadata_predicates) == 1
    pred = validated_plan.metadata_predicates[0]
    assert pred.field == "extension"
    assert pred.canonical_value == ".pdf"
    assert pred.enforcement == MetadataEnforcement.MANDATORY


def test_hedged_extension_enforcement_demoted():
    """'Find my notes about Kalman filters, I think it was a Word document' — hedged enforcement demoted."""
    query = "Find my notes about Kalman filters, I think it was a Word document"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Kalman filters",
        semantic_text="Kalman filters",
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".docx",
                confidence=MetadataConfidence.HIGH,
                enforcement=MetadataEnforcement.MANDATORY,
            )
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.metadata_predicates) == 1
    pred = validated_plan.metadata_predicates[0]
    assert pred.canonical_value == ".docx"
    # Must be demoted from MANDATORY to SOFT_ONLY due to "I think" hedging
    assert pred.enforcement == MetadataEnforcement.SOFT_ONLY
    assert pred.confidence == MetadataConfidence.LOW


def test_unresolved_temporal_reference_drops_invented_dates():
    """'Find the compiler design notes I used last semester' — unresolved temporal reference prevents date filters."""
    query = "Find the compiler design notes I used last semester"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="compiler design",
        semantic_text="compiler design",
        metadata_predicates=[
            MetadataPredicate(
                field="created_at",
                operator="gte",
                canonical_value="2023-01-01T00:00:00Z",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            )
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    # Date predicate must be dropped because 'last semester' cannot be resolved to fixed dates
    assert len(validated_plan.metadata_predicates) == 0
    assert any("Unresolved temporal reference: 'last semester'" in d for d in validated_plan.diagnostics)


def test_resolvable_temporal_reference_accepted():
    """'Find my Java notes from last week' — resolvable temporal reference is accepted."""
    query = "Find my Java notes from last week"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Java",
        semantic_text="Java",
        metadata_predicates=[
            MetadataPredicate(
                field="modified_at",
                operator="between",
                canonical_value=[1700000000, 1700604800],
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            )
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.metadata_predicates) == 1
    assert validated_plan.metadata_predicates[0].field == "modified_at"


def test_invented_date_without_temporal_cues_rejected():
    """'Find documents about transformers' — no invented date allowed."""
    query = "Find documents about transformers"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="transformers",
        semantic_text="transformers",
        metadata_predicates=[
            MetadataPredicate(
                field="modified_at",
                operator="gte",
                canonical_value="2024-01-01",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            )
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.metadata_predicates) == 0
    assert any("no temporal cues in query" in c for c in corrections)


def test_filename_preserved_without_fabricated_metadata():
    """'Find the file named Sonique Backend Architecture.md' — filename probe preserved, fake metadata dropped."""
    query = "Find the file named Sonique Backend Architecture.md"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text=None,
        semantic_text=None,
        identity_probes=[
            IdentityProbe(
                raw_value="Sonique Backend Architecture.md",
                normalized_value="sonique_backend_architecture.md",
                kind=IdentityKind.FILENAME,
            )
        ],
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",  # fabricated extension
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            )
        ],
        mode=SearchMode.IDENTITY_DOMINANT,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.identity_probes) == 1
    assert validated_plan.identity_probes[0].raw_value == "Sonique Backend Architecture.md"
    assert len(validated_plan.metadata_predicates) == 0
    assert validated_plan.mode == SearchMode.IDENTITY_DOMINANT


def test_topic_not_converted_to_identity_probe():
    """'Find notes about operating system deadlocks' — topic words must not become filename/stem probes."""
    query = "Find notes about operating system deadlocks"
    unvalidated_plan = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="operating system deadlocks",
        semantic_text="operating system deadlocks",
        identity_probes=[
            IdentityProbe(
                raw_value="notes",
                normalized_value="notes",
                kind=IdentityKind.FILENAME,
            ),
            IdentityProbe(
                raw_value="operating system deadlocks",
                normalized_value="operating_system_deadlocks",
                kind=IdentityKind.FILENAME,
            ),
            IdentityProbe(
                raw_value="deadlocks",
                normalized_value="deadlocks",
                kind=IdentityKind.STEM,
            ),
        ],
        mode=SearchMode.STANDARD,
    )

    validated_plan, corrections = GroundingValidator.validate_plan(query, unvalidated_plan)

    assert len(validated_plan.identity_probes) == 0
    assert validated_plan.topical_text == "operating system deadlocks"
    assert validated_plan.mode == SearchMode.STANDARD


def test_genuine_quotes_and_smart_quotes_preserved():
    """Genuine quotes in query (straight or curly) must be preserved in quoted_phrases."""
    # Straight quotes
    query1 = 'Find the document containing "what is IOC in Spring" and "what is dependency injection"'
    unvalidated1 = SearchQueryPlan(
        original_text=query1,
        normalized_text=query1,
        quoted_phrases=["what is IOC in Spring", "what is dependency injection"],
    )
    validated1, _ = GroundingValidator.validate_plan(query1, unvalidated1)
    assert validated1.quoted_phrases == ["what is IOC in Spring", "what is dependency injection"]

    # Curly / Smart quotes
    query2 = 'Find the document containing “what is IOC in Spring” and “what is dependency injection”'
    unvalidated2 = SearchQueryPlan(
        original_text=query2,
        normalized_text=query2,
        quoted_phrases=["what is IOC in Spring", "what is dependency injection"],
    )
    validated2, _ = GroundingValidator.validate_plan(query2, unvalidated2)
    assert validated2.quoted_phrases == ["what is IOC in Spring", "what is dependency injection"]


def test_fabricated_quotes_rejected():
    """Quoted phrases not actually quoted in the user query must be dropped."""
    query = "Find the file named Sonique Backend Architecture.md"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        quoted_phrases=["Sonique Backend Architecture.md"],
        identity_probes=[
            IdentityProbe(
                raw_value="Sonique Backend Architecture.md",
                normalized_value="sonique_backend_architecture.md",
                kind=IdentityKind.FILENAME,
            )
        ],
        mode=SearchMode.IDENTITY_DOMINANT,
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.quoted_phrases) == 0
    assert any("not enclosed in quotation marks" in c for c in corrections)
    assert len(validated.identity_probes) == 1


def test_multiword_windows_path_preserved():
    """r'Find C:\\Users\\Student\\Documents\\Java Notes.pdf' — multiword Windows path probe preserved."""
    query = r"Find C:\Users\Student\Documents\Java Notes.pdf"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        identity_probes=[
            IdentityProbe(
                raw_value=r"C:\Users\Student\Documents\Java Notes.pdf",
                normalized_value=r"c:\users\student\documents\java notes.pdf",
                kind=IdentityKind.PATH,
            )
        ],
        mode=SearchMode.IDENTITY_DOMINANT,
    )
    validated, _ = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.identity_probes) == 1
    assert validated.identity_probes[0].kind == IdentityKind.PATH
    assert validated.identity_probes[0].raw_value == r"C:\Users\Student\Documents\Java Notes.pdf"


def test_path_probe_without_separators_rejected():
    """A path probe lacking slashes or colons must be rejected."""
    query = "Find my notes about transformers"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        identity_probes=[
            IdentityProbe(
                raw_value="transformers",
                normalized_value="transformers",
                kind=IdentityKind.PATH,
            )
        ],
        mode=SearchMode.STANDARD,
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.identity_probes) == 0
    assert any("lacking path separators" in c for c in corrections)


def test_generic_folder_words_rejected_as_path_prefix():
    """'folder', 'directory', 'notes' must never become path_prefix."""
    query = "Find documents about transformers inside the folder"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        metadata_predicates=[
            MetadataPredicate(
                field="path_prefix",
                operator="contains",
                canonical_value="folder",
                confidence=MetadataConfidence.LOW,
                enforcement=MetadataEnforcement.SOFT_ONLY,
            ),
            MetadataPredicate(
                field="path_prefix",
                operator="contains",
                canonical_value="documents",
                confidence=MetadataConfidence.LOW,
                enforcement=MetadataEnforcement.SOFT_ONLY,
            ),
        ],
        mode=SearchMode.STANDARD,
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 0
    assert any("generic folder word" in c for c in corrections)


def test_valid_folder_context_accepted():
    """'Find notes about Docker inside my college projects folder' — valid folder context accepted."""
    query = "Find notes about Docker inside my college projects folder"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        metadata_predicates=[
            MetadataPredicate(
                field="path_prefix",
                operator="contains",
                canonical_value="college projects",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            )
        ],
        mode=SearchMode.STANDARD,
    )
    validated, _ = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 1
    assert validated.metadata_predicates[0].canonical_value == "college projects"


def test_metadata_dominant_without_predicates_reverts_to_standard():
    """METADATA_DOMINANT mode reverts to STANDARD and restores topical text if all predicates dropped."""
    query = "Find my notes about Java"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text=None,
        semantic_text=None,
        mode=SearchMode.METADATA_DOMINANT,
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.MANDATORY,
            )
        ],
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert validated.mode == SearchMode.STANDARD
    assert len(validated.metadata_predicates) == 0
    assert validated.topical_text is not None
    assert "Java" in validated.topical_text


def test_identity_dominant_without_probes_reverts_to_standard():
    """IDENTITY_DOMINANT mode reverts to STANDARD and restores topical text if all probes dropped."""
    query = "Find my notes about Java multithreading"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text=None,
        semantic_text=None,
        mode=SearchMode.IDENTITY_DOMINANT,
        identity_probes=[
            IdentityProbe(
                raw_value="notes",
                normalized_value="notes",
                kind=IdentityKind.FILENAME,
            )
        ],
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert validated.mode == SearchMode.STANDARD
    assert len(validated.identity_probes) == 0
    assert validated.topical_text is not None
    assert "Java multithreading" in validated.topical_text


def test_implied_sort_grounding():
    """Implied sort must be grounded in explicit query clues or revert to relevance."""
    # Query lacking size clues
    q1 = "Find notes about Java"
    u1 = SearchQueryPlan(original_text=q1, normalized_text=q1, implied_sort=ImpliedSort.SIZE)
    v1, _ = GroundingValidator.validate_plan(q1, u1)
    assert v1.implied_sort == ImpliedSort.RELEVANCE

    # Query with explicit size clues
    q2 = "Find large PDFs about distributed systems"
    u2 = SearchQueryPlan(
        original_text=q2,
        normalized_text=q2,
        implied_sort=ImpliedSort.SIZE,
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.HIGH,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            )
        ],
    )
    v2, _ = GroundingValidator.validate_plan(q2, u2)
    assert v2.implied_sort == ImpliedSort.SIZE


def test_empty_query_safe_handling():
    """Empty query should pass safely without raising unhandled exceptions."""
    query = ""
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text=None,
        semantic_text=None,
    )
    validated, _ = GroundingValidator.validate_plan(query, unvalidated)
    assert validated.original_text == ""
    assert validated.mode == SearchMode.STANDARD


# ==============================================================================
# Finalized Policy Tests (6 Core Cases)
# ==============================================================================

def test_policy_ordinary_language_pdf_request():
    """'Find my PDFs about Java' — clear, ordinary-language file-type request accepted as strict_preferred."""
    query = "Find my PDFs about Java"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Java",
        semantic_text="Java",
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
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 1
    pred = validated.metadata_predicates[0]
    assert pred.field == "extension"
    assert pred.canonical_value == ".pdf"
    assert pred.enforcement == MetadataEnforcement.STRICT_PREFERRED
    assert validated.topical_text == "Java"


def test_policy_explicit_mandatory_pdf_request():
    """'Find only PDFs about Java' — explicit restrictive language 'only' receives mandatory enforcement."""
    query = "Find only PDFs about Java"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Java",
        semantic_text="Java",
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.HIGH,
                enforcement=MetadataEnforcement.MANDATORY,
            )
        ],
        mode=SearchMode.STANDARD,
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 1
    pred = validated.metadata_predicates[0]
    assert pred.field == "extension"
    assert pred.canonical_value == ".pdf"
    assert pred.enforcement == MetadataEnforcement.MANDATORY


def test_policy_topical_filetype_mention_rejected_as_predicate():
    """'Find my notes about PDF formatting' — file-type word in topic phrase must not become an extension predicate."""
    query = "Find my notes about PDF formatting"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="PDF formatting",
        semantic_text="PDF formatting",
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
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    # The .pdf predicate MUST be dropped because PDF is part of the topic 'about PDF formatting'
    assert len(validated.metadata_predicates) == 0
    assert any("Dropped topical mention of '.pdf'" in c for c in corrections)
    assert validated.topical_text == "PDF formatting"


def test_policy_container_preserved_and_topical_mention_dropped():
    """'Find my Word document about PDF parsing' — Word doc container kept, topical PDF rejected."""
    query = "Find my Word document about PDF parsing"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="PDF parsing",
        semantic_text="PDF parsing",
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".docx",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            ),
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.MEDIUM,
                enforcement=MetadataEnforcement.STRICT_PREFERRED,
            ),
        ],
        mode=SearchMode.STANDARD,
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 1
    pred = validated.metadata_predicates[0]
    assert pred.field == "extension"
    assert pred.canonical_value == ".docx"
    assert any("Dropped topical mention of '.pdf'" in c for c in corrections)
    assert validated.topical_text == "PDF parsing"


def test_policy_hedged_filetype_recollection():
    """'Find Java notes, I think they were PDFs' — hedged recollection preserved with low confidence / soft_only."""
    query = "Find Java notes, I think they were PDFs"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="Java",
        semantic_text="Java",
        metadata_predicates=[
            MetadataPredicate(
                field="extension",
                operator="eq",
                canonical_value=".pdf",
                confidence=MetadataConfidence.HIGH,
                enforcement=MetadataEnforcement.MANDATORY,
            )
        ],
        mode=SearchMode.STANDARD,
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 1
    pred = validated.metadata_predicates[0]
    assert pred.canonical_value == ".pdf"
    assert pred.confidence == MetadataConfidence.LOW
    assert pred.enforcement == MetadataEnforcement.SOFT_ONLY


def test_policy_absent_filetype_invented_by_llm_rejected():
    """'Find documents about transformers' where LLM invents an extension — rejected completely."""
    query = "Find documents about transformers"
    unvalidated = SearchQueryPlan(
        original_text=query,
        normalized_text=query,
        topical_text="transformers",
        semantic_text="transformers",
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
    )
    validated, corrections = GroundingValidator.validate_plan(query, unvalidated)
    assert len(validated.metadata_predicates) == 0
    assert any("not in query or invalid file extension" in c for c in corrections)
    assert validated.topical_text == "transformers"

