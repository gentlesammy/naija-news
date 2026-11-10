# Stage 3.4 clustering fixture

`corpus.json` is UTF-8 with LF line endings, enforced by the root `.gitattributes`.
`labelled.yaml` records the SHA-256 of those exact committed bytes. Preserve the
existing digest; do not recalculate it from a CRLF-converted checkout or archive.
No headline, label, split, or threshold changes are part of this portability fix.

`corpus.json` records 169 real headlines from the ten approved launch RSS feeds,
captured on 2026-11-05. Each record includes its original title, publisher,
article URL, feed URL, raw publication timestamp, normalized timestamp, and
capture time. The collector uses the application's SSRF-protected fetch and parse
stages. Collection was a manual development operation; pytest never fetches these
URLs. No article bodies or images are included.

`labelled.yaml` adds six archived flood headlines with direct publisher URLs,
explicit event groups, classification inputs, and 300 unordered cross-publisher
pairs: 200 development and 100 holdout. The splits share neither articles nor
event groups. Labels are first-pass editorial annotations prepared during this
implementation, **not independently human-adjudicated ground truth**. Direct
reporting and reactions to the same underlying event share an event group.
The ambiguous h0023/h0160 Kaduna attack pair is excluded rather than guessed.

Pairs include shared-actor/different-event negatives, generic political headings,
and recurring Lagos flood coverage. Positive sampling is capped at 40 pairs per
event; remaining pairs include explicit controls, shared-tag negatives, and
unrelated negatives. Selection uses a fixed random seed and never reads scores.
Several positive pairs share articles within a split, so pair counts are not
independent sample counts. The ADC verdict and Ronaldo retirement dominate the
development positives; this small snapshot is a regression gate, not a broad
estimate of production performance.

Primary categories match launch feed defaults: `business` for BusinessDay and
Nairametrics, `top-stories` for the others. Archived publishers outside the launch
set use Top Stories. Integrity checks compare these inputs with the seed file.
Tags come from the saved literal title lexicon, with no event-ID tags. These are
preclassified **component inputs**, separate from the production seed dictionary.
The fixture does not approve D18 drafts or measure end-to-end classifier quality.

Feed timestamps use the normal ingestion parser, including its documented
capture-time fallback/future-date clamp. Original timestamp strings are retained
for inspection. Archived items have day-level timestamp precision and use
midnight WAT; their widely separated recurrence dates do not depend on exact
publication hours. The three July 3 reports describe the same flooding event.

Archived sources:

- [Punch, April 22, 2024](https://punchng.com/motorists-residents-stranded-as-flood-overruns-lagos-ogun-roadways/)
- [Channels, June 6, 2024](https://www.channelstv.com/2024/06/06/gridlock-as-flood-takes-over-long-bridge-on-lagos-ibadan-expressway/)
- [Punch, July 3, 2024](https://punchng.com/flood-sacks-lagos-schools-homes/)
- [BusinessDay, July 3, 2024](https://businessday.ng/news/article/lamentations-as-flood-disrupts-business-activities-across-lagos/)
- [TheCable, July 3, 2024](https://www.thecable.ng/photos-commuters-stranded-homes-submerged-as-flood-ravages-lagos/)
- [Guardian, August 5, 2025](https://guardian.ng/news/nigeria/metro/ajah-ijede-lekki-others-submerged-after-downpour-in-lagos/)

## Reproduction and maintenance

From the repository root, use disposable PostgreSQL/Redis:

```powershell
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_clustering_quality.py', '--log-cli-level=WARNING')
./infra/scripts/test-backend.ps1 -PytestArgs @('tests/integration/test_clustering_plan.py', '--log-cli-level=WARNING')
```

Each quality case inserts the right-hand article, then submits the left-hand
input to the real proposal service. Metrics count only `join` as a predicted
match; suggestions and all candidate exclusions count as nonmatches. No duplicate
Python trigram implementation is used. The query-plan test uses explicitly
synthetic row-volume fixtures, separate from the real-headline quality gate.

The test writes full scores/failures to `quality.json` in pytest's temporary
directory and to the JUnit `clustering_quality` property when JUnit is requested.
The plan test similarly exports `candidate-plan.json` and `clustering_plan`.
Temporary container artifacts disappear with the isolated runner; use its logs
for summary metrics or a deliberately mounted test-artifact directory to retain
the full records.

`python build_clustering_fixture.py` from `backend/` rebuilds YAML offline from
the frozen corpus and explicit annotations. Its expected SHA-256 guards event
IDs against a changed corpus, and the integrity test checks the saved hash and
source fields. `python collect_clustering_headlines.py` refuses to overwrite the
snapshot. A deliberate refresh requires `--replace-snapshot`, re-reviewing every
event annotation/split, and explicitly updating the builder's expected hash.
Never refresh or relabel a held-out fixture simply to make a quality gate pass.

Tune settings against development only, freeze the selected settings, then
evaluate holdout. After inspecting holdout errors it is an exposed regression
set; future tuning needs a newly collected independent evaluation sample.

During implementation, the first held-out evaluation exposed an incorrect fixture
assumption that every feed defaulted to Top Stories. Correcting BusinessDay and
Nairametrics to Business changes candidate eligibility, not story labels or
scoring parameters. Both runs are disclosed in the Stage 3.4 evidence. The saved
set is now an exposed regression set; it is not presented as a new blind test.
