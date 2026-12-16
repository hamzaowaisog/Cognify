# Cognify value study 01: results

Run: `20261216T110551Z` · targets: claude-cli · enricher: claude-cli-small · judge: None · repeats: 1 · tasks: 1

## Outcome by model and condition

| Model | Condition | Task pass | Check pass | Stated-constraint pass | Target tokens in/out | Added tokens (enricher) | Median latency, total s (enricher s) | Mean cost per request |
|---|---|---|---|---|---|---|---|---|
| claude-cli | raw | 0% | 50% | n/a (0/0) | 860 / 354 | 0 | 7.89 (0.00) | $0.01395 |
| claude-cli | enriched | 100% | 100% | n/a (0/0) | 1261 / 196 | 2053 | 7.72 (3.51) | $0.01447 |

## Task pass rate by task class (all models pooled)

| Class | raw | enriched |
|---|---|---|
| context_qa | 0% | 100% |

## Paired differences in task pass rate (95% bootstrap CI over tasks)

| Comparison | claude-cli |
|---|---|
| Full enrichment vs raw | +100 pts [+100, +100] |

## Enrichment audit

- **enriched**: 1 enrichments, 0 failed to parse (fell back to the original request). Requirement sources: {'stated': 1, 'context': 1, 'assumed': 1}. Judge labels: not run.

## Pre-registered decision rules

- **VH-1** (extraction gains ≥10 pts over raw on ≥1 of 1 models): n/a (None models).
- **Enrichment over plain retrieval** (≥10 pts over `context` on ≥1 of 1 models): n/a (None models).
- **Faithfulness gate** (stated-constraint pass no more than 5 pts below its baseline): PASS.

_16 tasks is a small sample: one task flipping moves a model's pass rate by about 6 points. Treat this as a signal check, not proof._
