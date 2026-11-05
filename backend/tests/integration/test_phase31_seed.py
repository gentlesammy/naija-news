"""Seed identity and editorial-preservation regressions for Phase 3.1."""

from pathlib import Path

import pytest

from app.extensions import db
from app.models.tags import Tag, TagAlias
from app.services.seed import seed_tags_and_aliases

pytestmark = pytest.mark.integration


def test_seed_rejects_conflicting_normalized_aliases_before_inserting(
    integration_app: object, clean_database: None, tmp_path: Path
) -> None:
    source = tmp_path / "tags.yaml"
    source.write_text(
        "- slug: first\n  name: First\n  aliases: ['Ọ̀yọ́']\n"
        "- slug: second\n  name: Second\n  aliases: ['oyo']\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="alias"):
        seed_tags_and_aliases(source)
    assert db.session.execute(db.select(db.func.count(Tag.id))).scalar_one() == 0


def test_seed_normalizes_deduplicates_and_preserves_editorial_changes(
    integration_app: object, clean_database: None, tmp_path: Path
) -> None:
    source = tmp_path / "tags.yaml"
    source.write_text(
        "- slug: oyo\n  name: Oyo\n  kind: place\n"
        "  aliases: ['Ọ̀yọ́', 'oyo', {alias: 'OYO STATE', is_ambiguous: true}]\n"
        "- slug: cbn\n  name: CBN\n  kind: organisation\n"
        "  aliases: [{alias: CBN, is_acronym: true}]\n",
        encoding="utf-8",
    )
    assert seed_tags_and_aliases(source) == (2, 3)
    db.session.commit()
    aliases = {a.alias: a for a in db.session.execute(db.select(TagAlias)).scalars()}
    assert aliases["oyo state"].is_ambiguous is True
    assert aliases["cbn"].is_acronym is True
    assert aliases["oyo"].is_acronym is False
    cbn = aliases["cbn"].tag
    cbn.name = "Manually edited name"
    cbn.is_active = False
    aliases["cbn"].is_acronym = False
    db.session.commit()
    assert seed_tags_and_aliases(source) == (0, 0)
    db.session.commit()
    db.session.expire_all()
    assert cbn.name == "Manually edited name"
    assert cbn.is_active is False
    assert aliases["cbn"].is_acronym is False


@pytest.mark.parametrize(
    "alias_yaml",
    [
        "{alias: CBN, is_acronym: 'false'}",
        "{alias: CBN, is_acronim: true}",
        "''",
        "123",
        "'---'",
        "'" + "a" * 151 + "'",
    ],
)
def test_seed_rejects_invalid_aliases(
    integration_app: object, clean_database: None, tmp_path: Path, alias_yaml: str
) -> None:
    source = tmp_path / "tags.yaml"
    source.write_text(
        f"- slug: invalid\n  name: Invalid\n  aliases: [{alias_yaml}]\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="alias"):
        seed_tags_and_aliases(source)
    assert db.session.execute(db.select(db.func.count(Tag.id))).scalar_one() == 0


def test_seed_rejects_alias_owned_by_existing_tag(
    integration_app: object, clean_database: None, tmp_path: Path
) -> None:
    tag = Tag(slug="existing", name="Existing", kind="place")
    db.session.add(TagAlias(tag=tag, alias="oyo"))
    db.session.commit()
    source = tmp_path / "tags.yaml"
    source.write_text("- slug: other\n  name: Other\n  aliases: ['Ọ̀yọ́']\n", encoding="utf-8")
    with pytest.raises(ValueError, match="another tag"):
        seed_tags_and_aliases(source)
    assert db.session.execute(db.select(db.func.count(Tag.id))).scalar_one() == 1


def test_review_drafts_are_separate_valid_and_insert_only(
    integration_app: object, clean_database: None
) -> None:
    seeds_dir = Path(__file__).resolve().parents[2] / "seeds"
    tag_count, alias_count = seed_tags_and_aliases()
    assert tag_count == 81
    assert alias_count >= 200
    db.session.commit()
    # Draft additions are only read when explicitly supplied to the service.
    added, _ = seed_tags_and_aliases(seeds_dir / "review" / "phase3_tags.proposed.yaml")
    assert added == 69
    db.session.commit()
    assert db.session.execute(db.select(db.func.count(Tag.id))).scalar_one() == 150
    assert seed_tags_and_aliases(seeds_dir / "review" / "phase3_tags.proposed.yaml") == (0, 0)
    # Proposed annotations do not silently rewrite existing editorial metadata.
    assert seed_tags_and_aliases(seeds_dir / "review" / "phase3_alias_metadata.proposed.yaml") == (
        0,
        0,
    )
    cbn = db.session.execute(db.select(TagAlias).where(TagAlias.alias == "cbn")).scalar_one()
    assert cbn.is_acronym is False
