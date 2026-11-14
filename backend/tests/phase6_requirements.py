"""Mandatory publisher-image retirement acceptance on disposable real services."""

PHASE6_REQUIREMENTS = {
    "category-only-ingestion-and-http": (
        "test_image_retirement.py::test_fixture_ingestion_to_http_uses_categories_without_images",
    ),
    "populated-image-schema-retirement": (
        "test_image_retirement.py::test_image_retirement_populated_round_trip",
    ),
    "lead-selection-and-manual-locks": (
        "test_image_retirement.py::test_bounded_lead_reconciliation_preserves_manual_choices[False]",
        "test_image_retirement.py::test_bounded_lead_reconciliation_preserves_manual_choices[True]",
        "test_image_retirement.py::test_reconciliation_is_bounded_and_rollback_discards_invalidation",
        "test_atomic_assignment.py::test_locked_membership_and_manual_lead_survive_metadata_repair",
        "test_atomic_assignment.py::test_unexpected_unique_violation_is_not_a_duplicate",
    ),
    "retention-without-image-storage": (
        "test_retention.py::test_retention_reports_retired_images_as_zero",
        "test_stage38_retention.py::test_dry_run_is_select_only_and_preserves_versions_until_real_prune",
    ),
}
