"""Category precedence, deterministic selection, and literal matching."""

import pytest

from app.core.entries import CategoryAssignment
from app.errors import Conflict, NotFound
from app.services.categories import CategoryMappingRule, CategoryRule, select_categories

CATEGORIES = (
    CategoryRule(1, "top-stories"),
    CategoryRule(2, "politics", 10, ("election", "lp")),
    CategoryRule(3, "economy", 20, ("naira", "interest rate")),
    CategoryRule(4, "sports", 30, ("football",)),
    CategoryRule(5, "tech", 40, ("tax.*reform", ".*")),
)


@pytest.mark.parametrize("level,expected", [("global", 4), ("publisher", 3), ("feed", 2)])
def test_scope_precedence(level: str, expected: int) -> None:
    rules = [CategoryMappingRule("global", None, "metro", 4)]
    if level in ("publisher", "feed"):
        rules.append(CategoryMappingRule("publisher", 20, "metro", 3))
    if level == "feed":
        rules.append(CategoryMappingRule("feed", 10, "metro", 2))
    rules.extend(
        [
            CategoryMappingRule("feed", 99, "metro", 5),
            CategoryMappingRule("publisher", 99, "metro", 5),
        ]
    )
    result = select_categories(
        "",
        [" METRO "],
        feed_id=10,
        publisher_id=20,
        default_category_id=None,
        categories=CATEGORIES,
        mappings=rules,
    )
    assert result.categories == (CategoryAssignment(expected, "feed"),)


@pytest.mark.parametrize("scope,scope_id", [("feed", 10), ("publisher", 20)])
def test_ignored_mapping_stops_less_specific_and_slug_fallback(scope: str, scope_id: int) -> None:
    result = select_categories(
        "",
        ["sports"],
        feed_id=10,
        publisher_id=20,
        default_category_id=None,
        categories=CATEGORIES,
        mappings=[
            CategoryMappingRule("global", None, "sports", 4),
            CategoryMappingRule(scope, scope_id, "sports", None, True),
        ],
    )
    assert result.categories == (CategoryAssignment(1, "feed"),)
    assert result.flags == ("uncategorised",)
    assert result.unmapped_labels == ()


def test_default_then_mappings_then_keywords_and_stable_order() -> None:
    labels = ["second", "first", "unmapped!", "FIRST", "unmapped", ""]
    mappings = [
        CategoryMappingRule("global", None, "first", 2),
        CategoryMappingRule("global", None, "second", 4),
    ]
    for ordering in (labels, list(reversed(labels))):
        result = select_categories(
            "Naira football election",
            ordering,
            feed_id=10,
            publisher_id=20,
            default_category_id=3,
            categories=list(reversed(CATEGORIES)),
            mappings=list(reversed(mappings)),
        )
        assert result.categories == (CategoryAssignment(3, "feed"), CategoryAssignment(2, "feed"))
        assert result.unmapped_labels == ("unmapped",)


def test_duplicate_categories_keep_feed_provenance_without_consuming_a_slot() -> None:
    result = select_categories(
        "Naira football",
        ["economy", "ECONOMY"],
        feed_id=10,
        publisher_id=20,
        default_category_id=3,
        categories=CATEGORIES,
        mappings=[],
    )
    assert result.categories == (CategoryAssignment(3, "feed"), CategoryAssignment(4, "keyword"))


@pytest.mark.parametrize(
    "title,expected",
    [
        ("Interest rates rise", 1),
        ("Interest rate rises", 3),
        ("helpful footballer", 1),
        ("Football match", 4),
        ("tax unrelated reform", 1),
        ("tax.*reform", 5),
        ("Everything", 1),
    ],
)
def test_keyword_boundaries_and_literal_patterns(title: str, expected: int) -> None:
    result = select_categories(
        title,
        [],
        feed_id=10,
        publisher_id=20,
        default_category_id=None,
        categories=CATEGORIES,
        mappings=[],
    )
    assert result.categories[0].category_id == expected


def test_slug_fallback_manual_provenance_and_unknown_labels() -> None:
    result = select_categories(
        "Football",
        ["Politics", "Unknown label"],
        feed_id=10,
        publisher_id=20,
        default_category_id=2,
        categories=CATEGORIES,
        mappings=[],
        existing_categories=(CategoryAssignment(2, "manual"), CategoryAssignment(3, "manual")),
    )
    assert result.categories == (
        CategoryAssignment(2, "manual"),
        CategoryAssignment(4, "keyword"),
        CategoryAssignment(3, "manual"),
    )
    assert result.unmapped_labels == ("unknown label",)


def test_only_top_stories_default_is_flagged() -> None:
    result = select_categories(
        "No matching keywords",
        [],
        feed_id=10,
        publisher_id=20,
        default_category_id=1,
        categories=CATEGORIES,
        mappings=[],
    )
    assert result.flags == ("uncategorised",)


def test_mapping_label_normalization() -> None:
    result = select_categories(
        "",
        ["Ọ̀yọ́ news"],
        feed_id=10,
        publisher_id=20,
        default_category_id=None,
        categories=CATEGORIES,
        mappings=[CategoryMappingRule("global", None, "Oyo-News", 2)],
    )
    assert result.categories == (CategoryAssignment(2, "feed"),)


def test_missing_configuration_and_ambiguous_mappings_fail_explicitly() -> None:
    with pytest.raises(NotFound, match="Top Stories"):
        select_categories(
            "",
            [],
            feed_id=10,
            publisher_id=20,
            default_category_id=None,
            categories=[],
            mappings=[],
        )
    with pytest.raises(NotFound, match="default category"):
        select_categories(
            "",
            [],
            feed_id=10,
            publisher_id=20,
            default_category_id=999,
            categories=CATEGORIES,
            mappings=[],
        )
    with pytest.raises(Conflict):
        select_categories(
            "",
            ["metro"],
            feed_id=10,
            publisher_id=20,
            default_category_id=None,
            categories=CATEGORIES,
            mappings=[
                CategoryMappingRule("global", None, "metro", 2),
                CategoryMappingRule("global", None, "METRO", 3),
            ],
        )
