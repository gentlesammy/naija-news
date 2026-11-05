"""Build a deterministic labelled fixture from the saved headline-only corpus.

No network or model scores are used here. Event labels/lexicon below are explicit
first-pass editorial annotations, not independently human-adjudicated truth.
Run manually from backend after reviewing corpus.json; never called by pytest.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import random
from pathlib import Path

import yaml

from app.core.text import contains_phrase, normalise_text

ROOT = Path(__file__).resolve().parent / "tests/fixtures/clustering"
EXPECTED_CORPUS_SHA256 = "d83d610d104a191d434bccf388eb3eb4b9c325ef2d25db444263b4c7081606ba"

# A group identifies the underlying event, including direct reporting/reactions.
EVENTS = {
    "adc-court-verdict": [
        2,
        5,
        32,
        33,
        34,
        51,
        55,
        67,
        76,
        77,
        85,
        92,
        102,
        112,
        122,
        123,
        130,
        163,
        166,
        168,
    ],
    "ronaldo-portugal-retirement": [4, 6, 7, 16, 35, 101, 114, 128, 167],
    "wike-billboard-prices": [1, 71],
    "eisenkot-netanyahu-endorsement": [10, 45],
    "mc-oluomo-english-lessons": [15, 38],
    "nile-police-partnership": [21, 132],
    "adamawa-roasted-meat-killing": [29, 126],
    "kebbi-rescue-livestock": [37, 104],
    "france-union-strike": [42, 75],
    "otu-obi-convoy-attack": [43, 90, 164],
    "europe-flight-bomb-alerts": [68, 84],
    "tinubu-akwa-ibom-visit": [74, 80, 98],
    "ubec-out-of-school-children": [79, 109],
    "nnpp-oyo-candidate": [81, 105],
    "wema-hackaholics-finalists": [89, 147],
    "tinubu-us-taxi-claim": [99, 107],
}
HOLDOUT_EVENTS = {
    "wike-billboard-prices",
    "eisenkot-netanyahu-endorsement",
    "france-union-strike",
    "otu-obi-convoy-attack",
    "europe-flight-bomb-alerts",
    "tinubu-akwa-ibom-visit",
    "ubec-out-of-school-children",
    "nnpp-oyo-candidate",
}
# Shared people/topics are deliberate hard negatives, not event-ID tags.
LEXICON = {
    "atiku": ["atiku"],
    "adc": ["adc"],
    "apc": ["apc"],
    "david-mark": ["david mark", "mark led"],
    "court": ["court", "judgment", "judgement", "ruling"],
    "inec": ["inec"],
    "wike": ["wike"],
    "abuja": ["abuja", "fct"],
    "rivers": ["rivers"],
    "tinubu": ["tinubu"],
    "akwa-ibom": ["akwa ibom", "land of promise"],
    "university": ["university", "uniabuja", "universities"],
    "strike": ["strike", "strike threat"],
    "advertising": ["billboard", "billboards"],
    "pdp": ["pdp"],
    "ronaldo": ["ronaldo"],
    "portugal": ["portugal"],
    "barcelona": ["barcelona"],
    "raphinha": ["raphinha"],
    "kane": ["kane"],
    "bayern": ["bayern"],
    "israel": ["israel"],
    "netanyahu": ["netanyahu"],
    "eisenkot": ["eisenkot"],
    "mc-oluomo": ["mc oluomo"],
    "english-lessons": ["english lessons", "english classes"],
    "nile-university": ["nile university"],
    "police": ["police"],
    "cybersecurity": ["cybersecurity"],
    "adamawa": ["adamawa"],
    "kebbi": ["kebbi"],
    "livestock": ["livestock"],
    "army": ["army", "troops"],
    "delta": ["delta"],
    "kaduna": ["kaduna"],
    "kano": ["kano"],
    "france": ["france"],
    "labour": ["workers", "trade unions"],
    "peter-obi": ["obi"],
    "bassey-otu": ["otu"],
    "cross-river": ["cross river"],
    "ndc": ["ndc"],
    "europe": ["europe", "european"],
    "aviation": ["aviation", "airline", "airlines", "flights"],
    "bomb-alerts": ["bomb alerts", "bomb threats"],
    "ubec": ["ubec"],
    "school-access": ["out of school children"],
    "nnpp": ["nnpp"],
    "oyo": ["oyo"],
    "adedapo": ["adedapo"],
    "wema": ["wema bank"],
    "hackaholics": ["hackaholics"],
    "usa": ["us", "america"],
    "lagos": ["lagos"],
    "flooding": ["flood", "flooding", "floods"],
    "ogun": ["ogun"],
    "kwara": ["kwara"],
    "osun": ["osun"],
}
ARCHIVES = [
    (
        "a001",
        "punch",
        "2024-04-22",
        "Motorists, residents stranded as flood overruns Lagos, Ogun roadways",
        "https://punchng.com/motorists-residents-stranded-as-flood-overruns-lagos-ogun-roadways/",
        "lagos-flood-april-2024",
    ),
    (
        "a002",
        "channels-tv",
        "2024-06-06",
        "Gridlock As Flood Takes Over Long Bridge On Lagos-Ibadan Expressway",
        "https://www.channelstv.com/2024/06/06/gridlock-as-flood-takes-over-long-bridge-on-lagos-ibadan-expressway/",
        "lagos-flood-june-2024",
    ),
    (
        "a003",
        "punch",
        "2024-07-03",
        "Flood sacks Lagos schools, homes",
        "https://punchng.com/flood-sacks-lagos-schools-homes/",
        "lagos-flood-july-2024",
    ),
    (
        "a004",
        "businessday",
        "2024-07-03",
        "Lamentations as flood disrupts business activities across Lagos",
        "https://businessday.ng/news/article/lamentations-as-flood-disrupts-business-activities-across-lagos/",
        "lagos-flood-july-2024",
    ),
    (
        "a005",
        "thecable",
        "2024-07-03",
        "PHOTOS: Commuters stranded, homes submerged as flood ravages Lagos",
        "https://www.thecable.ng/photos-commuters-stranded-homes-submerged-as-flood-ravages-lagos/",
        "lagos-flood-july-2024",
    ),
    (
        "a006",
        "guardian",
        "2025-08-05",
        "Ajah, Ijede, Lekki, others submerged after downpour in Lagos",
        "https://guardian.ng/news/nigeria/metro/ajah-ijede-lekki-others-submerged-after-downpour-in-lagos/",
        "lagos-flood-august-2025",
    ),
]


def build() -> None:
    corpus_bytes = (ROOT / "corpus.json").read_bytes()
    if hashlib.sha256(corpus_bytes).hexdigest() != EXPECTED_CORPUS_SHA256:
        raise ValueError("Corpus changed; review event IDs and labels before updating its hash.")
    corpus = json.loads(corpus_bytes)
    publishers = yaml.safe_load((ROOT.parents[2] / "seeds/publishers.yaml").read_text())
    defaults = {p["slug"]: p["feeds"][0]["default_category_slug"] for p in publishers}
    events = {f"h{number:04d}": event for event, numbers in EVENTS.items() for number in numbers}
    articles = []
    for source in corpus["articles"]:
        event = events.get(source["id"], "single-" + source["id"])
        split = "holdout" if event in HOLDOUT_EVENTS else "development"
        if (
            event.startswith("single-")
            and int(hashlib.sha256(event.encode()).hexdigest()[:4], 16) % 3 == 0
        ):
            split = "holdout"
        # Keep known Wike controls in the billboard evaluation split and the
        # Sokoto rally/roundup controls in the verdict development split.
        if source["id"] in ("h0024", "h0121"):
            split = "holdout"
        if source["id"] in ("h0100", "h0065"):
            split = "development"
        articles.append(
            {
                "id": source["id"],
                "publisher": source["publisher"],
                "title": source["title"],
                "url": source["url"],
                "published_at": source["published_at"],
                "event": event,
                "split": split,
                "timestamp_precision": "feed-or-capture-fallback",
            }
        )
    for article_id, publisher, day, title, url, event in ARCHIVES:
        articles.append(
            {
                "id": article_id,
                "publisher": publisher,
                "title": title,
                "url": url,
                "published_at": day + "T00:00:00+01:00",
                "event": event,
                "split": "holdout",
                "timestamp_precision": "day; normalized to midnight WAT",
            }
        )
    for article in articles:
        normalized = normalise_text(article["title"])
        article["primary_category"] = defaults.get(article["publisher"], "top-stories")
        article["tags"] = sorted(
            tag
            for tag, aliases in LEXICON.items()
            if any(contains_phrase(normalized, normalise_text(a)) for a in aliases)
        )
    rng = random.Random(3401)  # noqa: S311 - Fixed offline sampling, not security randomness.
    pairs = []
    uncertain = {frozenset(("h0023", "h0160"))}  # Insufficient evidence whether one Kaduna attack.
    controls = [
        ("h0100", "h0130"),
        ("h0065", "h0168"),
        ("h0024", "h0071"),
        ("h0121", "h0071"),
        ("a001", "a004"),
        ("a002", "a003"),
        ("a003", "a006"),
    ]
    for split, target in (("development", 200), ("holdout", 100)):
        subset = [a for a in articles if a["split"] == split]
        positives = []
        negatives = []
        for left, right in itertools.combinations(subset, 2):
            if (
                left["publisher"] == right["publisher"]
                or frozenset((left["id"], right["id"])) in uncertain
            ):
                continue
            pair = {
                "left": left["id"],
                "right": right["id"],
                "same_story": left["event"] == right["event"],
                "split": split,
            }
            (positives if pair["same_story"] else negatives).append(pair)
        rng.shuffle(positives)
        per_event: dict[str, int] = {}
        selected = []
        by_id = {a["id"]: a for a in subset}
        for pair in positives:
            event = by_id[pair["left"]]["event"]
            if per_event.get(event, 0) < 40:
                selected.append(pair)
                per_event[event] = per_event.get(event, 0) + 1
        # Guarantee explicitly reviewed controls; then sample tag-sharing hard
        # negatives and unrelated controls without consulting similarity scores.
        forced = [
            p
            for p in negatives
            if (p["left"], p["right"]) in controls or (p["right"], p["left"]) in controls
        ]
        remaining = [p for p in negatives if p not in forced]
        rng.shuffle(remaining)
        hard = [
            p for p in remaining if set(by_id[p["left"]]["tags"]) & set(by_id[p["right"]]["tags"])
        ]
        easy = [p for p in remaining if p not in hard]
        needed = target - len(selected) - len(forced)
        selected.extend(forced + hard[: needed // 2])
        remaining_count = target - len(selected)
        selected.extend((easy + hard[needed // 2 :])[:remaining_count])
        if len(selected) != target:
            raise ValueError("Insufficient independent pairs for fixture split")
        pairs.extend(selected)
    fixture = {
        "schema_version": 1,
        "corpus_sha256": hashlib.sha256(corpus_bytes).hexdigest(),
        "label_method": "Explicit first-pass event groups; not independently human-adjudicated.",
        "tag_method": (
            "Fixed literal entity/topic lexicon over titles; preclassified component inputs, "
            "not the production seed dictionary."
        ),
        "split_method": (
            "Event/article-disjoint; 200 development and 100 holdout pairs. "
            "No model scores used for pair selection."
        ),
        "lexicon": LEXICON,
        "articles": articles,
        "pairs": pairs,
    }
    (ROOT / "labelled.yaml").write_text(
        yaml.safe_dump(fixture, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


if __name__ == "__main__":
    build()
