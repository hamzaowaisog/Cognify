# Value study 01: results

> A later run on the hard suite with three Claude sizes is written up in `RESULTS-HARD.md`. Its outcome is NARROW: enrichment beats top-4 retrieval but not wide retrieval, except on Haiku.

Run `results/20261216T110623Z`, made by Mirru on 16 Dec 2026 through the signed-in Claude Code CLI. 16 tasks, 4 conditions, 3 repeats, 192 target calls, 0 call errors.

## Short answer

On Claude Code, almost all of the gain comes from giving the model the right context. Cognify-style enrichment on top of plain retrieval adds little, and extracting requirements without context adds nothing. By the study's own pre-registered rules this is a **NO-GO for the request compiler as currently framed**, with one large caveat: only one of the three required models ran, so the result is incomplete and the weak-model question (VH-3) is untested.

## What ran

| Role | Configured as | Notes |
|---|---|---|
| Target | `claude-cli` (Claude Code, `claude -p`, default model) | The model Claude Code chose was not recorded; the parser now saves it for later runs (`served_model`). |
| Enricher | `claude-cli-small` (Claude Code with Haiku) | One enrichment per task and condition, shared across repeats. |
| Judge | none | Requirement-faithfulness labels were not produced. |
| Codex | did not run | Smoke tests said "Not logged in. Run `codex login`". |
| Gemini | did not run | "Not running in a trusted directory" (exit 55), then exit 1 after `--skip-trust`. |

Conditions: **raw** (request only), **extracted** (request + extracted requirements, no context), **context** (request + top-4 BM25 chunks), **enriched** (request + requirements + enricher-selected chunks with provenance). The comparison that tests Cognify itself is enriched vs context.

## Results

Two versions are shown. The **registered** report is exactly what the harness produced (`report.md`). The **corrected** report (`report.rescored.md`, made with `run.py rescore`, no new model calls) uses three scoring fixes found while reading the outputs, listed below. The corrected numbers are the better estimate; both lead to the same conclusion.

| Condition | Task pass, registered | Task pass, corrected | Stated-constraint pass, corrected | Median latency (enricher part) | Mean API-equivalent cost |
|---|---|---|---|---|---|
| raw | 23% | 19% (9/48) | 91% (30/33) | 8.0 s | $0.0200 |
| extracted | 25% | 19% (9/48) | 85% (28/33) | 12.1 s (3.9 s) | $0.0213 |
| context | 88% | 94% (45/48) | 100% (33/33) | 7.8 s | $0.0177 |
| enriched | 96% | 98% (47/48) | 100% (33/33) | 11.9 s (4.6 s) | $0.0178 |

Paired differences in task pass rate, corrected (95% bootstrap CI over tasks):

| Comparison | Registered | Corrected |
|---|---|---|
| VH-1: extracted − raw | +2 pts [0, +6] | +0 pts [0, 0] |
| Enrichment over retrieval: enriched − context | +8 pts [0, +21] | +4 pts [0, +12] |
| enriched − raw | +73 pts | +79 pts [+56, +100] |
| context − raw (reference) | +65 pts | +75 pts [+44, +100] |

By task class (corrected, raw / extracted / context / enriched): context-dependent code 0 / 0 / 100 / 100, context-dependent text 0 / 0 / 100 / 100, knowledge questions 0 / 0 / 100 / 100, generic code 100 / 100 / 67 / 89. The only task where enrichment beat context was G2, a generic task where the retrieved chunks seem to have pulled the model away from the requested uppercase output (context failed 3/3, enriched 1/3).

Conflict probes (C5, W2, K5, where the user's words differ from the knowledge base): stated-constraint pass 75% raw, 75% extracted, 100% context, 100% enriched. On C5 the enricher explicitly flagged the conflict and kept the user's choice.

## Pre-registered decision rules

| Rule | Registered | Corrected |
|---|---|---|
| VH-1: extraction ≥10 pts over raw on ≥2 of 3 models | Not supported | Not supported |
| Enrichment ≥10 pts over context on ≥2 of 3 models | Not supported | Not supported |
| Faithfulness gate (stated pass within 5 pts of baseline) | Pass | Fails on `extracted` only (85% vs 91%) |
| VH-3: weakest model with enrichment within 5 pts of strongest with context | Not testable (one model) | Not testable |
| Outcome | NO-GO as framed | NO-GO as framed |

The corrected faithfulness "fail" comes from two checks on one task (C1, extracted, repeats 1 and 2). The extractor copied the user's words faithfully, but it also added an *assumed* requirement to return `None` for lines that don't match the format. Without the knowledge base the model guessed the wrong log format, so it returned `None` for the test line and missed the required dict keys. That is a real example of an assumed requirement changing behaviour, but at 2 of 33 checks it is weak evidence either way. The enriched condition passed every stated check.

## Scoring fixes made after the run

These were found by reading outputs, not by looking for a better result; one of them lowered the raw and extracted scores.

1. **Code extraction (G3, raw, repeat 1).** The scorer took the longest fenced block, which was a usage example rather than the function. It now prefers the block that defines the requested function. One result changed from fail to pass.
2. **K1 deprecated-rate check.** Answers that gave the correct 5% rate and also mentioned that the old 6% rate was superseded were marked wrong. Mentioning 6% is now allowed when the same sentence says it is old or superseded. Four results changed from fail to pass.
3. **K2 lucky passes.** Without context the model said it didn't know the internal definition, then listed common options including 90 days, which passed. Hedged answers now fail. Six results changed from pass to fail.

4. **Hedged guesses on K1 and K3 (added later, after a hard-suite smoke test).** An answer that asked which country was meant and then listed several countries' rates "passed" K1 because the UK's reduced rate is 5%. K1 and K3 now fail hedged answers too, as K2 does. Re-scoring this run with it changed nothing.

`run.py validate` passes with the fixes (every gold answer passes, every bad answer is rejected).

## What this means for Phase 2

The study does not support building Phase 2 around the claim that a request compiler improves answers on a strong model. Plain retrieval did nearly all the work, enrichment added about 4 points on one task, and it cost about 4 seconds more per request (CLI startup included) for roughly the same price. Extraction alone, the cheapest form of the idea, did nothing.

The question the study was designed to answer is not fully answered yet. Three things could still change the picture: a weaker or local target model (VH-3), harder retrieval (here BM25 already found every needed document, 17/17), and a second and third model family. If enrichment matters, it is most likely to show up there.

## Limits

- One target model instead of three; the design's rules assume three, so the verdicts above apply the "≥2 of 3" thresholds to one model.
- The Claude Code default model for this run is unknown.
- Retrieval was easy, which favours the context condition and leaves enrichment little room.
- 16 tasks; confidence intervals are wide.
- CLI mode measures the tool and its harness, not the bare model, and latency includes CLI startup.
- No judge model, so requirement faithfulness was measured only through the stated checks.

## Suggested next run

1. Codex and Gemini aren't available, so the next run uses three Claude sizes instead (`models.claude-sizes.json`; README "Claude-only version"). That tests the weak-versus-strong question within one family; other families can be added later.
2. Run the hard suite (`--suite hard`, added after this run; see README "The hard suite"). It adds look-alike documents and reworded requests, so choosing the right context is itself difficult, plus a `context_wide` control.
3. Turn on the judge to label requirement sources.

## Files

- `results/20261216T110623Z/report.md` — registered report, unchanged.
- `results/20261216T110623Z/report.rescored.md` and `rows.rescored.jsonl` — corrected scoring of the same outputs.
- `results/20261216T110623Z/rows.jsonl`, `enrichment.jsonl`, `log.txt`, `meta.json` — raw run data.
