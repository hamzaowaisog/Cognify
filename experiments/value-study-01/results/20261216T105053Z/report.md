# Cognify value study 01: results

Run: `20261216T105053Z` · targets: claude-cli, codex-cli, gemini-cli · enricher: claude-cli-small · judge: codex-cli · repeats: 1 · tasks: 1

**3 target calls failed** and are scored as failures. See log.txt.

## Outcome by model and condition

| Model | Condition | Task pass | Check pass | Stated-constraint pass | Target tokens in/out | Added tokens (enricher) | Median latency, total s (enricher s) | Mean cost per request |
|---|---|---|---|---|---|---|---|---|
| claude-cli | raw | 0% | 50% | n/a (0/0) | 0 / 0 | 0 | 0.00 (0.00) | n/a (no price set) |
| codex-cli | raw | 0% | 50% | n/a (0/0) | 0 / 0 | 0 | 0.00 (0.00) | n/a (no price set) |
| gemini-cli | raw | 0% | 50% | n/a (0/0) | 0 / 0 | 0 | 0.00 (0.00) | n/a (no price set) |

## Task pass rate by task class (all models pooled)

| Class | raw |
|---|---|
| context_qa | 0% |

## Paired differences in task pass rate (95% bootstrap CI over tasks)

| Comparison | claude-cli | codex-cli | gemini-cli |
|---|---|---|---|

## Pre-registered decision rules

- **VH-1** (extraction gains ≥10 pts over raw on ≥2 of 3 models): n/a (None models).
- **Enrichment over plain retrieval** (≥10 pts over `context` on ≥2 of 3 models): n/a (None models).
- **Faithfulness gate** (stated-constraint pass no more than 5 pts below its baseline): PASS.

_16 tasks is a small sample: one task flipping moves a model's pass rate by about 6 points. Treat this as a signal check, not proof._
