"""Literal entity matching and independent ambiguity evidence."""

import pytest

from app.core.entries import TagAssignment
from app.services.tags import AliasRule, match_aliases


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Credo won the race", ()),
        ("Edo votes today", (1,)),
        ("ADO EKITI meets Ọ̀yọ́", (2, 3)),
        ("Tinubus", ()),
        ("Tinubu's meeting with CBN", (4, 5)),
    ],
)
def test_boundaries_accents_and_acronyms(text: str, expected: tuple[int, ...]) -> None:
    aliases = [
        AliasRule(1, "edo", True),
        AliasRule(2, "ado-ekiti"),
        AliasRule(3, "oyo", True),
        AliasRule(4, "tinubu"),
        AliasRule(5, "cbn", True),
    ]
    assert tuple(t.tag_id for t in match_aliases(text, None, aliases)) == expected


def test_short_aliases_require_explicit_acronym_eligibility() -> None:
    assert match_aliases("CBN Edo", None, [AliasRule(1, "CBN"), AliasRule(2, "Edo")]) == ()


def test_alias_deduplication_summary_matching_and_manual_preservation() -> None:
    aliases = [AliasRule(1, "tinubu"), AliasRule(1, "bola tinubu"), AliasRule(2, "abuja")]
    result = match_aliases(
        "Bola Tinubu meets Tinubu",
        "In Abuja",
        aliases,
        existing_tags=(TagAssignment(1, "manual"), TagAssignment(3, "manual")),
    )
    assert result == (
        TagAssignment(1, "manual"),
        TagAssignment(2, "alias_match"),
        TagAssignment(3, "manual"),
    )


def test_ambiguous_matches_do_not_validate_each_other() -> None:
    aliases = [AliasRule(1, "delta", is_ambiguous=True), AliasRule(2, "senate", is_ambiguous=True)]
    assert match_aliases("Delta senate", None, aliases) == ()
    assert tuple(
        t.tag_id
        for t in match_aliases("Delta senate Tinubu", None, [*aliases, AliasRule(3, "tinubu")])
    ) == (1, 2, 3)


def test_another_alias_or_manual_tag_is_not_independent_evidence() -> None:
    aliases = [AliasRule(1, "delta", is_ambiguous=True), AliasRule(1, "delta state")]
    assert match_aliases("Delta", None, aliases, existing_tags=(TagAssignment(2, "manual"),)) == (
        TagAssignment(2, "manual"),
    )
    assert match_aliases("Delta State", None, aliases) == (TagAssignment(1, "alias_match"),)


def test_aliases_do_not_span_fields_or_execute_patterns() -> None:
    assert (
        match_aliases("Central Bank", "of Nigeria", [AliasRule(1, "central bank of nigeria")]) == ()
    )
    assert match_aliases("tax unrelated reform", None, [AliasRule(1, "tax.*reform")]) == ()
    assert match_aliases("anything", None, [AliasRule(1, ".*", True)]) == ()
