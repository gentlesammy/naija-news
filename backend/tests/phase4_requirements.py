"""Stable acceptance IDs mapped to concrete integration cases, including variants."""

_HTTP = "test_public_openapi.py::"
SUCCESS_OPERATIONS = (
    "articles-list",
    "articles-detail",
    "categories",
    "tags-list",
    "tags-detail",
    "publishers-list",
    "publishers-detail",
    "stories-list",
    "stories-detail",
    "updates",
    "liveness",
    "readiness",
)

PHASE4_REQUIREMENTS = {
    "filter-index-migration": (
        "test_public_acceptance.py::test_filter_index_migration_round_trip_preserves_assignments",
    ),
    "public-disclosure": (
        "test_public_endpoints.py::test_all_public_routes_and_nested_fields",
        "test_public_endpoints.py::test_hidden_articles_and_inactive_nested_tags_never_leak",
        "test_public_projections.py::test_filters_and_nested_tag_visibility",
    ),
    "chronological-traversal": (
        "test_public_endpoints.py::test_500_article_traversal_excludes_concurrent_and_backdated_arrivals",
        "test_public_endpoints.py::test_article_cursor_scope_and_utc_equivalence",
        "test_public_endpoints.py::test_future_and_wrong_generation_article_cursors",
    ),
    "rank-and-live-coverage": (
        "test_stories_and_updates.py::test_five_outlets_outrank_singleton_with_live_distinct_counts",
        "test_stories_and_updates.py::test_rank_snapshot_freezes_order_and_scores_while_hiding_members",
        "test_stories_and_updates.py::test_story_filters_apply_to_same_public_member",
        "test_stories_and_updates.py::test_coverage_pages_locked_lead_fallback_and_story_cursor_binding",
    ),
    "committed-cache-and-rollback": (
        "test_public_response_cache.py::test_cache_hit_version_race_does_not_return_the_discarded_payload",
        "test_public_response_cache.py::test_committed_save_changes_next_article_read_and_rollback_does_not",
        "test_public_response_cache.py::test_metadata_commit_changes_embedded_data_but_unrelated_scope_keeps_validator",
        "test_public_response_cache.py::test_warm_metadata_reads_do_not_query_or_commit",
    ),
    "bounded-freshness-and-navigation": (
        "test_public_response_cache.py::test_lost_invalidation_and_repeated_304_cannot_extend_old_data",
        "test_public_response_cache.py::test_story_freshness_is_capped_at_epoch_boundary",
        "test_public_response_cache.py::test_cached_snapshot_cannot_bypass_missing_state_or_expired_cursor",
        "test_public_response_cache.py::test_cached_article_cursor_rechecks_database_generation",
    ),
    "snapshot-transaction-isolation": (
        *(
            "test_public_acceptance.py::test_snapshot_retry_restarts_the_owning_transaction"
            f"[{change}-{isolation}]"
            for change in ("rename", "insert")
            for isolation in ("READ COMMITTED", "REPEATABLE READ")
        ),
        "test_public_acceptance.py::test_active_writer_cannot_publish_a_navigation_snapshot",
    ),
    "accurate-updates": (
        "test_public_arrivals.py::test_independent_writers_cannot_publish_out_of_commit_order",
        "test_public_arrivals.py::test_first_publication_rollback_and_reenable",
        "test_stories_and_updates.py::test_polling_count_uses_arrivals_and_surviving_visibility",
        "test_stories_and_updates.py::test_article_baseline_rollback_and_metadata_only_changes",
        "test_stories_and_updates.py::test_reset_expiry_invalid_query_and_no_store_errors",
    ),
    "shared-rate-policy": (
        "test_public_rate_limits.py::test_quota_is_shared_across_apps_endpoints_and_methods",
        "test_public_rate_limits.py::test_concurrent_workers_cannot_each_spend_a_full_quota",
        "test_public_rate_limits.py::test_actual_default_is_120_and_invalid_news_paths_count",
        "test_public_rate_limits.py::test_peer_identity_ignores_forwarded_headers_and_separates_ips",
        "test_public_rate_limits.py::test_limiter_outages_fail_closed_and_recover[incr]",
        "test_public_rate_limits.py::test_limiter_outages_fail_closed_and_recover[get_expiry]",
        "test_public_rate_limits.py::test_exempt_paths_work_during_limiter_outage",
    ),
    "cors-and-conditional-security": (
        "test_public_rate_limits.py::test_cached_and_conditional_reads_still_consume_quota",
        "test_public_response_cache.py::test_conditional_get_and_head_keep_cors_and_age[weak]",
        "test_public_response_cache.py::test_conditional_get_and_head_keep_cors_and_age[strong]",
        "test_public_response_cache.py::test_conditional_get_and_head_keep_cors_and_age[multiple]",
        "test_public_response_cache.py::test_conditional_get_and_head_keep_cors_and_age[wildcard]",
    ),
    "bounded-query-counts": (
        _HTTP + "test_public_page_query_count_does_not_grow_with_limit",
        "test_public_projections.py::test_read_queries_are_constant_and_do_not_autoflush",
        "test_stories_and_updates.py::test_polling_is_one_read_only_sql_statement",
    ),
    "runtime-openapi-success": tuple(
        _HTTP + f"test_runtime_success_matches_openapi[{name}]" for name in SUCCESS_OPERATIONS
    ),
    "runtime-openapi-protocol": tuple(
        _HTTP + f"test_head_and_304_match_openapi_protocol[{name}]"
        for name in SUCCESS_OPERATIONS[:9]
    )
    + tuple(
        _HTTP + f"test_uncacheable_head_matches_openapi_protocol[{name}]"
        for name in SUCCESS_OPERATIONS[9:]
    ),
    "runtime-openapi-problems": tuple(
        _HTTP + f"test_runtime_problems_match_openapi[{name}]"
        for name in ("cursor", "limit", "repeated", "unknown", "missing", "update-version")
    )
    + tuple(
        _HTTP + f"test_security_problems_match_openapi[{name}]" for name in ("quota", "storage")
    )
    + tuple(
        _HTTP + f"test_readiness_problem_matches_openapi[{name}]" for name in ("database", "redis")
    ),
}
