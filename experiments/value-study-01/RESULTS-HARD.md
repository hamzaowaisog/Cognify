# Value study 01, hard suite: results (partial)

Run `results/20261216T115341Z`, made by Mirru on 16 Dec 2026: hard suite, three Claude sizes through the signed-in Claude Code CLI (the report confirms Haiku 5.5, Sonnet 5.5 and Opus 5.5 answered), Haiku as the enricher, 5 conditions, 3 repeats. The 5-hour Claude limit stopped it partway through K1.

Scored with `run.py rescore --drop-errors` (`report.rescored.md`): the 5 failed calls are dropped rather than counted as failures, and only tasks with every model × condition × repeat are kept. That leaves **11 of 16 tasks**: G1–G3, C1–C5, W1–W3. K1 is left out (incomplete) and K2–K5 never ran, so the knowledge questions, including the K5 conflict probe, are missing.

## Short answer

When the right documents are hard to find, giving Claude more retrieved text gets almost all of the benefit. Cognify-style enrichment beats the usual top-4 retrieval by a wide margin on all three sizes, but it does not beat simply passing the top 10 chunks, except on Haiku, where it fixed two changelog tasks. Extracting requirements without context made answers worse. By the pre-registered rules this is **NARROW, not GO**, and it holds for Claude only.

The one result that points somewhere useful is cost: Haiku with enrichment came within 3 points of Opus with wide retrieval at about a seventeenth of the API-equivalent cost.

## Results on the 11 complete tasks

Task pass rate (33 answers per model and condition: 11 tasks × 3 repeats):

| Condition | Haiku | Sonnet | Opus |
|---|---|---|---|
| raw | 27% | 27% | 27% |
| extracted (requirements, no context) | 18% | 18% | 27% |
| context (top-4 chunks) | 52% | 64% | 70% |
| enriched (enricher picks from top 10) | 88% | 91% | 94% |
| context_wide (all top-10 chunks, no picking) | 76% | 91% | 91% |

On the 8 context-dependent tasks alone (24 answers per model), enriched and context_wide were both perfect on Sonnet and Opus (24/24). On Haiku, enriched scored 23/24 and context_wide 19/24; the whole gap is W1 and W2, where Haiku given ten chunks, including the mobile release-notes look-alike, got the changelog format or length wrong.

Paired differences (95% bootstrap CI over tasks):

| Comparison | Haiku | Sonnet | Opus |
|---|---|---|---|
| enriched − context | +36 [+12, +61] | +27 [0, +55] | +24 [−6, +58] |
| enriched − context_wide | +12 [0, +30] | 0 [0, 0] | +3 [0, +9] |
| context_wide − context | +24 [−6, +55] | +27 [0, +55] | +21 [−15, +55] |
| extracted − raw | −9 [−27, 0] | −9 [−27, 0] | 0 [0, 0] |

Cost and latency per request (API-equivalent cost as reported by Claude Code, enricher included): Haiku enriched $0.0014 and 11.5 s; Opus context_wide $0.0240 and 10.6 s; Opus enriched $0.0245 and 14.9 s. The enricher adds about 5 seconds.

## Pre-registered decision rules

| Rule | Outcome |
|---|---|
| VH-1: extraction ≥10 pts over raw on ≥2 of 3 | Not supported (it lost points) |
| Enrichment ≥10 pts over context on ≥2 of 3 | Supported (3 of 3) |
| Enrichment ≥10 pts over context_wide on ≥2 of 3 (needed for GO on this suite) | Not supported (Haiku only) |
| Faithfulness gate | Fails, on `extracted` only (Haiku 80% vs 93%, Sonnet 73% vs 87%, Opus 80% vs 93%). `enriched` kept 100% of stated constraints on all three. |
| VH-3: weakest + enrichment within 5 pts of strongest + plain retrieval | Supported: Haiku enriched 88% vs Opus context 70%, and also vs Opus context_wide 91% |
| Outcome | NARROW; single family, so for Claude only |

## What went wrong in the extracted condition

Requirement extraction without context hurt in two ways, and both come from the enricher's *assumed* or reworded requirements rather than from it dropping the user's words:

- **An example became a limit (G2).** The user wrote "strings like '1h30m'". The extraction turned that into a stated requirement to support hours and minutes, so models dropped seconds and other units. The same enrichment is shared by every model and repeat, which is why G2 failed in the same way everywhere.
- **Caution made code useless (C1, C5).** Assumed requirements such as "the defined codes must come from the user; don't invent them" led models to return empty tables or ask for the format. The user's own rule (unknown codes become INTERNAL) was followed in the code, but nothing could run against it, so the stated checks failed.

With context (the enriched condition) neither problem appeared on C1 or C5. G2 still suffered in `enriched`, for the same example-as-limit reason.

## What this means for Phase 2

On Claude, the big lever is retrieval breadth: when the right document is not in the top 4, passing the top 10 fixes nearly everything on Sonnet and Opus. A request compiler's value is narrower than the Phase 1 framing assumed:

1. **Context selection helps small models among look-alike documents.** It was the only clear win over wide retrieval, and it was on Haiku.
2. **Small model plus enrichment is a real cost option.** Haiku enriched landed close to Opus with wide retrieval at a small fraction of the cost, with similar latency.
3. **Standalone requirement extraction should not ship as is.** It narrowed examples into limits and made models over-cautious. If kept, it needs a rule against turning examples into constraints, and fewer assumed requirements.

So a re-scoped Phase 2, if any, would be about context packaging for cheaper models, not about rewriting requests for strong ones.

## Limits

- Partial: 11 of 16 tasks. The knowledge questions (K1–K5) and the K5 conflict probe are missing, so conflict results come from C5 and W2 only.
- One enrichment per task, shared by all models and repeats, so enricher variation is not sampled; G2's result rests on one enrichment.
- One model family; the three sizes are not independent tests of the idea.
- Claude Code's harness wraps each call; this measures the tool, not bare models.
- The look-alike documents and reworded requests were written by the same author as the enricher prompt.
- Small sample; confidence intervals are wide.

## To finish the run

After the limit resets, run only the missing tasks, then merge the two runs and score them together:

```bash
python3 run.py run --models models.claude-sizes.json --suite hard --tasks K1,K2,K3,K4,K5 --repeats 3
python3 run.py merge results/20261216T115341Z results/<new-run-dir>
python3 run.py rescore results/<merged-dir>
```

That is 225 target calls plus 10 enricher calls.
