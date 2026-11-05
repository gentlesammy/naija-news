"""Clustering threshold boundaries and fail-fast quality configuration."""

from dataclasses import replace
from datetime import datetime

import pytest

from app import create_app
from app.config import ConfigError
from app.errors import ValidationFailed
from app.services.clustering import (
    ClusteringInput,
    ClusteringSettings,
    ScoredCandidate,
    combine_score,
    proposal_for,
    propose_cluster,
)

SETTINGS = ClusteringSettings(0.6, 0.4, 0.30, 0.25, 36, 500)


@pytest.mark.parametrize(
    "score,action", [(0.30, "join"), (0.299999, "suggest"), (0.25, "suggest"), (0.249999, "new")]
)
def test_proposal_boundaries(score: float, action: str) -> None:
    candidate = ScoredCandidate(1, 2, 0.5, 0.5, score)
    proposal = proposal_for(candidate, 1, SETTINGS)
    assert proposal.action == action
    assert proposal.best_candidate == candidate


def test_weighted_score_and_float_boundary() -> None:
    assert combine_score(0.5, 0.25, SETTINGS) == 0.4
    assert combine_score(0.75, 0.0, SETTINGS) == 0.45
    assert combine_score(0.5, 0.0, SETTINGS) == 0.30
    assert proposal_for(None, 0, SETTINGS).action == "new"
    assert combine_score(0, 1, replace(SETTINGS, title_weight=0.5, tag_weight=0.5)) == 0.5


@pytest.mark.parametrize(
    "key,value",
    [
        ("CLUSTERING_TITLE_WEIGHT", -0.1),
        ("CLUSTERING_TAG_WEIGHT", 0.5),
        ("CLUSTERING_JOIN_THRESHOLD", 1.1),
        ("CLUSTERING_SUGGESTION_THRESHOLD", 0.8),
        ("CLUSTERING_WINDOW_HOURS", 0),
        ("CLUSTERING_SCORE_HALF_LIFE_HOURS", float("nan")),
        ("CLUSTERING_BATCH_SIZE", 0),
        ("CLUSTERING_BATCH_SIZE", True),
    ],
)
def test_invalid_clustering_config_fails_startup(key: str, value: object) -> None:
    with pytest.raises(ConfigError, match=r"[Cc][Ll][Uu][Ss][Tt][Ee][Rr][Ii][Nn][Gg]"):
        create_app("testing", overrides={key: value})


def test_naive_timestamp_is_rejected_before_any_query() -> None:
    with pytest.raises(ValidationFailed, match="timezone-aware"):
        propose_cluster(ClusteringInput(1, 1, "headline", datetime(2026, 11, 5)))
