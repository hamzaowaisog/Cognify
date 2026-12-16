# Cognify value study 01: results

Run: `20261216T115341Z` · suite: hard · targets: claude-haiku, claude-sonnet, claude-opus · enricher: claude-haiku-enricher · judge: None · repeats: 3 · tasks: 11

> Re-scored with the current checks: 0 task results changed from the original scoring. Partial run: dropped 5 failed calls; kept 11 complete tasks; left out incomplete K1; never run: K2, K3, K4, K5.

Models that actually answered: claude-haiku → claude-haiku-5-5; claude-sonnet → claude-sonnet-5-5; claude-opus → claude-opus-5-5

## Outcome by model and condition

| Model | Condition | Task pass | Check pass | Stated-constraint pass | Target tokens in/out | Added tokens (enricher) | Median latency, total s (enricher s) | Mean cost per request |
|---|---|---|---|---|---|---|---|---|
| claude-haiku | raw | 27% | 49% | 93% (28/30) | 666 / 892 | 0 | 5.88 (0.00) | $0.00058 |
| claude-haiku | extracted | 18% | 48% | 80% (24/30) | 918 / 1032 | 1395 | 12.91 (4.99) | $0.00100 |
| claude-haiku | context | 52% | 78% | 93% (28/30) | 1309 / 1095 | 0 | 6.52 (0.00) | $0.00069 |
| claude-haiku | enriched | 88% | 96% | 100% (30/30) | 1258 / 1103 | 2924 | 11.52 (5.44) | $0.00141 |
| claude-haiku | context_wide | 76% | 93% | 93% (28/30) | 2046 / 1069 | 0 | 6.25 (0.00) | $0.00073 |
| claude-sonnet | raw | 27% | 52% | 87% (26/30) | 645 / 576 | 0 | 5.59 (0.00) | $0.00834 |
| claude-sonnet | extracted | 18% | 44% | 73% (22/30) | 897 / 631 | 1395 | 11.23 (4.99) | $0.01022 |
| claude-sonnet | context | 64% | 82% | 100% (30/30) | 1288 / 739 | 0 | 6.31 (0.00) | $0.01254 |
| claude-sonnet | enriched | 91% | 97% | 100% (30/30) | 1237 / 733 | 2924 | 12.16 (5.44) | $0.01300 |
| claude-sonnet | context_wide | 91% | 99% | 100% (30/30) | 2025 / 718 | 0 | 6.40 (0.00) | $0.01528 |
| claude-opus | raw | 27% | 49% | 93% (28/30) | 641 / 984 | 0 | 9.73 (0.00) | $0.02480 |
| claude-opus | extracted | 27% | 45% | 80% (24/30) | 893 / 927 | 1395 | 15.95 (4.99) | $0.02466 |
| claude-opus | context | 70% | 84% | 100% (30/30) | 1284 / 896 | 0 | 10.10 (0.00) | $0.02343 |
| claude-opus | enriched | 94% | 99% | 100% (30/30) | 1233 / 920 | 2924 | 14.89 (5.44) | $0.02449 |
| claude-opus | context_wide | 91% | 99% | 100% (30/30) | 2021 / 828 | 0 | 10.55 (0.00) | $0.02399 |

## Task pass rate by task class (all models pooled)

| Class | raw | extracted | context | enriched | context_wide |
|---|---|---|---|---|---|
| context_code | 0% | 0% | 53% | 100% | 100% |
| context_text | 0% | 0% | 59% | 96% | 81% |
| generic_code | 100% | 78% | 78% | 70% | 67% |

Conflict probes (user's words differ from the knowledge base), stated-constraint pass rate:

| raw | extracted | context | enriched | context_wide |
|---|---|---|---|---|
| 89% (24/27) | 59% (16/27) | 93% (25/27) | 100% (27/27) | 93% (25/27) |

## Paired differences in task pass rate (95% bootstrap CI over tasks)

| Comparison | claude-haiku | claude-sonnet | claude-opus |
|---|---|---|---|
| VH-1: requirement extraction vs raw | -9 pts [-27, +0] | -9 pts [-27, +0] | +0 pts [+0, +0] |
| Enrichment vs plain retrieval (Cognify's own contribution) | +36 pts [+12, +61] | +27 pts [+0, +55] | +24 pts [-6, +58] |
| Enrichment vs wide retrieval (same candidates, no selection) | +12 pts [+0, +30] | +0 pts [+0, +0] | +3 pts [+0, +9] |
| Wide vs top-4 retrieval (reference) | +24 pts [-6, +55] | +27 pts [+0, +55] | +21 pts [-15, +55] |
| Full enrichment vs raw | +61 pts [+18, +94] | +64 pts [+18, +100] | +67 pts [+30, +100] |
| Plain retrieval vs raw (reference) | +24 pts [-9, +58] | +36 pts [+0, +73] | +42 pts [+15, +70] |

## Enrichment audit

- **extracted**: 12 enrichments, 0 failed to parse (fell back to the original request). Requirement sources: {'stated': 32, 'assumed': 32}. Judge labels: not run.
- **enriched**: 12 enrichments, 0 failed to parse (fell back to the original request). Requirement sources: {'stated': 22, 'context': 38, 'assumed': 6}. Judge labels: not run.

## Pre-registered decision rules

- **VH-1** (extraction gains ≥10 pts over raw on ≥2 of 3 models): NOT SUPPORTED (0 models).
- **Enrichment over plain retrieval** (≥10 pts over `context` on ≥2 of 3 models): SUPPORTED (3 models).
- **Enrichment over wide retrieval** (≥10 pts over `context_wide`, which passes all 10 candidates the enricher saw, on ≥2 of 3 models): NOT SUPPORTED (1 models). A GO needs this too, so that a win is not just from seeing more chunks.
  - faithfulness drop: claude-haiku extracted 80% vs raw 93%
  - faithfulness drop: claude-sonnet extracted 73% vs raw 87%
  - faithfulness drop: claude-opus extracted 80% vs raw 93%
- **Faithfulness gate** (stated-constraint pass no more than 5 pts below its baseline): FAIL.
- **VH-3** (weakest model + enrichment within 5 pts of strongest model + plain retrieval): SUPPORTED (claude-haiku enriched 88% vs claude-opus context 70%).
- **Recommendation rule outcome:** NARROW: value shows only for some models or only from requirement extraction. Re-scope before Phase 2 (see class table). Faithfulness gate failed: fix intent drift before any GO.

_16 tasks is a small sample: one task flipping moves a model's pass rate by about 6 points. Treat this as a signal check, not proof._
_All targets are one model family (claude). Any GO or NARROW above holds for that family only; it says nothing yet about other providers' models._

