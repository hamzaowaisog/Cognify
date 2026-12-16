# Cognify value study 01: results

Run: `20261216T115210Z` · suite: hard · targets: claude-haiku, claude-sonnet, claude-opus · enricher: claude-haiku-enricher · judge: None · repeats: 1 · tasks: 1

Models that actually answered: claude-haiku → claude-haiku-5-5; claude-sonnet → claude-sonnet-5-5; claude-opus → claude-opus-5-5

## Outcome by model and condition

| Model | Condition | Task pass | Check pass | Stated-constraint pass | Target tokens in/out | Added tokens (enricher) | Median latency, total s (enricher s) | Mean cost per request |
|---|---|---|---|---|---|---|---|---|
| claude-haiku | raw | 0% | 50% | n/a (0/0) | 636 / 808 | 0 | 5.99 (0.00) | $0.00053 |
| claude-sonnet | raw | 0% | 50% | n/a (0/0) | 614 / 294 | 0 | 4.52 (0.00) | $0.00539 |
| claude-opus | raw | 0% | 50% | n/a (0/0) | 609 / 522 | 0 | 8.12 (0.00) | $0.01530 |

## Task pass rate by task class (all models pooled)

| Class | raw |
|---|---|
| context_qa | 0% |

## Paired differences in task pass rate (95% bootstrap CI over tasks)

| Comparison | claude-haiku | claude-sonnet | claude-opus |
|---|---|---|---|

## Pre-registered decision rules

- **VH-1** (extraction gains ≥10 pts over raw on ≥2 of 3 models): n/a (None models).
- **Enrichment over plain retrieval** (≥10 pts over `context` on ≥2 of 3 models): n/a (None models).
- **Faithfulness gate** (stated-constraint pass no more than 5 pts below its baseline): PASS.

_16 tasks is a small sample: one task flipping moves a model's pass rate by about 6 points. Treat this as a signal check, not proof._
_All targets are one model family (claude). Any GO or NARROW above holds for that family only; it says nothing yet about other providers' models._

