# Cognify value study 01: results

Run: `20261216T110623Z` · targets: claude-cli · enricher: claude-cli-small · judge: None · repeats: 3 · tasks: 16

## Outcome by model and condition

| Model | Condition | Task pass | Check pass | Stated-constraint pass | Target tokens in/out | Added tokens (enricher) | Median latency, total s (enricher s) | Mean cost per request |
|---|---|---|---|---|---|---|---|---|
| claude-cli | raw | 23% | 41% | 88% (29/33) | 626 / 750 | 0 | 8.00 (0.00) | $0.02000 |
| claude-cli | extracted | 25% | 45% | 85% (28/33) | 835 / 762 | 1370 | 12.13 (3.88) | $0.02134 |
| claude-cli | context | 88% | 96% | 100% (33/33) | 1146 / 612 | 0 | 7.78 (0.00) | $0.01766 |
| claude-cli | enriched | 96% | 99% | 100% (33/33) | 1122 / 606 | 1930 | 11.87 (4.62) | $0.01782 |

## Task pass rate by task class (all models pooled)

| Class | raw | extracted | context | enriched |
|---|---|---|---|---|
| context_code | 0% | 0% | 100% | 100% |
| context_qa | 20% | 20% | 80% | 93% |
| context_text | 0% | 0% | 100% | 100% |
| generic_code | 89% | 100% | 67% | 89% |

Conflict probes (user's words differ from the knowledge base), stated-constraint pass rate:

| raw | extracted | context | enriched |
|---|---|---|---|
| 75% (9/12) | 75% (9/12) | 100% (12/12) | 100% (12/12) |

## Paired differences in task pass rate (95% bootstrap CI over tasks)

| Comparison | claude-cli |
|---|---|
| VH-1: requirement extraction vs raw | +2 pts [+0, +6] |
| Enrichment vs plain retrieval (Cognify's own contribution) | +8 pts [+0, +21] |
| Full enrichment vs raw | +73 pts [+48, +92] |
| Plain retrieval vs raw (reference) | +65 pts [+33, +90] |

## Enrichment audit

- **extracted**: 16 enrichments, 1 failed to parse (fell back to the original request). Requirement sources: {'stated': 35, 'assumed': 34}. Judge labels: not run.
- **enriched**: 16 enrichments, 0 failed to parse (fell back to the original request). Requirement sources: {'stated': 29, 'context': 43, 'assumed': 6}. Judge labels: not run.

## Pre-registered decision rules

- **VH-1** (extraction gains ≥10 pts over raw on ≥1 of 1 models): NOT SUPPORTED (0 models).
- **Enrichment over plain retrieval** (≥10 pts over `context` on ≥1 of 1 models): NOT SUPPORTED (0 models).
- **Faithfulness gate** (stated-constraint pass no more than 5 pts below its baseline): PASS.
- **Recommendation rule outcome:** NO-GO as currently framed: enrichment does not beat plain retrieval. Phase 2 should not assume a request compiler adds value.

_16 tasks is a small sample: one task flipping moves a model's pass rate by about 6 points. Treat this as a signal check, not proof._
