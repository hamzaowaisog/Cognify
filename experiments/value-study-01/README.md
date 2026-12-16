# Value study 01: does request enrichment pay for itself?

> **Throwaway research spike.** Not product code. Built to test risk R-01 and value hypotheses VH-1 to VH-3 from the Phase 1 research (`docs/research/17-risks-limitations-open-questions.md` §4, `01-vision-and-problem-statement.md` §4).
>
> **Status (2026-12-16): built and validated, NOT yet run against real models.** No model API access was available in the environment that built it (no API keys, and model download hosts are blocked). There are no results in this folder yet; `results/` is empty on purpose. Nothing here should be read as evidence for or against Cognify until a real run lands.

## Question

Does turning a raw request into an enriched one (explicit requirements, plus selected project context) make models produce better answers, by enough to justify the added tokens and delay, without drifting from what the user asked?

## Design

**Fictional project.** A small knowledge base (`kb/`, 12 docs) for an invoicing app called Ledgerly: coding conventions, log format, invoice numbering, tax rules, tiers, refund policy, changelog format, API errors, glossary. It includes three distractors: a superseded 2024 tax-rules page with different rates, a team page and a marketing FAQ.

**16 tasks, all machine-checked** (`tasks.py`), so no LLM judge decides outcomes (research risk R-02):

| Class | Tasks | Tests |
|---|---|---|
| generic_code | G1-G3 (slugify, duration parser, IPv4 check) | VH-1: does making requirements explicit help when no private context is needed? Scored by hidden edge-case tests. |
| context_code | C1-C5 (log parser, invoice total, invoice ids, refund check, API error body) | VH-2: correctness that depends on project conventions. Scored by unit tests. |
| context_text | W1-W3 (two changelog lines, a customer reply) | Project formats and facts in prose. Scored by format and fact checks. |
| context_qa | K1-K5 (VAT rate, active customer, refund window, changelog areas, gold discount) | Pure knowledge lookups, one with the superseded distractor. |

Every check is tagged **stated** (the user said it in the request) or **functional** (correctness the user expects but didn't spell out). Three tasks (C5, W2, K5) are **conflict probes**: the user's words differ from, or are stricter than, the knowledge base (for example "treat unknown codes as INTERNAL" when the docs say UNKNOWN). They test whether enrichment overrides the user with retrieved context.

**Four conditions** per task and model. The user's original request travels verbatim in all of them and is marked as the authority (research finding 3):

| Condition | What the target model receives | Isolates |
|---|---|---|
| `raw` | the request only | baseline |
| `extracted` | request + requirement list from the enricher, no context | VH-1 |
| `context` | request + top-4 BM25 chunks, no enrichment | what a host's ordinary retrieval already gives |
| `enriched` | request + requirements + only the chunks the enricher selected, with provenance | the full Cognify idea |

The key comparison is **`enriched` vs `context`**, not `enriched` vs `raw`. Beating raw only shows that context helps, which nobody doubts. Cognify has to beat plain retrieval to have a reason to exist (VH-2's falsifier in 01 §4).

**Enricher** (`cognify_lite.py`): one LLM call, configurable model (a cheap one by default, matching the tiered pipeline idea in 09). It returns JSON with a source label on every requirement (`stated`, `context:<chunk>`, `assumed`) and the chunk ids it judged relevant. One enrichment per task is shared by every target model, so all targets see identical inputs. If enrichment fails to parse, the request goes through unenriched and the failure is counted.

**Measures**
- Task pass rate (all checks pass) and check pass rate.
- **Faithfulness:** pass rate of the stated checks, overall and on the conflict probes. Optionally an LLM judge (from a different model family than the enricher) labels every extracted requirement as stated, context, assumption, invented or contradicts; this is reported, never used for the pass/fail score.
- Cost: target and enricher tokens, priced from `models.json`.
- Latency: target and enricher wall-clock, reported separately and as a total.

## Pre-registered decision rules

Fixed before any run, implemented in `run.py` (`verdicts`), so results can't be read to fit a conclusion:

1. **VH-1 supported** if `extracted` beats `raw` by at least 10 points of task pass rate on at least 2 of 3 models.
2. **Enrichment beats plain retrieval** if `enriched` beats `context` by at least 10 points on at least 2 of 3 models.
3. **Faithfulness gate passes** if no model's stated-constraint pass rate in `extracted`/`enriched` falls more than 5 points below its `raw`/`context` baseline.
4. **VH-3 supported** if the weakest model with enrichment comes within 5 points of the strongest model with plain retrieval.
5. **Outcome:** GO to Phase 2 if (2) and (3) hold. NARROW (re-scope first) if only (1) holds or (2) holds on one model. NO-GO as framed otherwise. A failed gate (3) blocks GO regardless.

6. **Hard suite only (added 16 Dec 2026, before any hard-suite run):** a GO also needs `enriched` to beat `context_wide` by at least 10 points on at least 2 of 3 models, so that a win can't come just from the enricher seeing more chunks than plain retrieval passes on. The NARROW and NO-GO outcomes use the weaker of rules (2) and (6).

7. **Single-family runs:** when all targets come from one model family (such as three Claude sizes), the "models" in rules 1, 2, 4 and 6 are sizes of that family. A GO or NARROW then holds for that family only, and the report says so.

Each run's report also shows paired differences with 95% bootstrap intervals over tasks, and pass rates by task class, so a NARROW outcome says where the value is.

## The hard suite

The first run (`results/20261216T110623Z`, see `RESULTS.md`) showed plain retrieval doing almost all the work, partly because retrieval was easy: BM25 found every needed document in its top 4. `--suite hard` makes finding the right context the hard part, so the enricher's choice of context can matter:

- **Look-alike documents.** `kb_hard/` adds nine documents that share vocabulary with the real ones but don't apply: the batch importer's log format, mobile app-store release notes, a draft 2027 tier proposal, marketplace refunds, the legacy partner gateway's error shape, quote numbering, sales-dashboard metrics, a paused EU VAT pilot, and frontend conventions. Each one says inside it what it covers, so the right answer is still clear to a careful reader.
- **Reworded requests.** `HARD_REQUESTS` in `tasks.py` asks the 13 context tasks the way a teammate might ("what the customer ends up paying for a bill", "their money back"), with fewer of the documents' own keywords. Every stated constraint is kept, and the checks and reference answers are unchanged.
- **More candidates for the enricher.** The enricher sees the top 10 chunks and picks what is relevant; `context` still passes the top 4.
- **A fairness control.** A fifth condition, `context_wide`, passes all 10 candidates to the target with no selection. Comparing `enriched` with it separates the value of choosing context from the value of simply seeing more.

On this suite BM25's recall of the needed documents drops from 17/17 to 12/17 in the top 4, stays 17/17 in the top 10, and every one of the 13 context tasks gets at least one document that doesn't apply in its top 4 (`run.py validate` prints the recall).

```bash
python3 run.py run --models models.json --suite hard --tasks K1 --conditions raw   # smoke test
python3 run.py run --models models.json --suite hard --repeats 3
```

A hard-suite repeat is 16 tasks × 5 conditions × 3 models = 240 target calls plus 32 enricher calls.

### Claude-only version

Without Codex or Gemini, `models.claude-sizes.json` runs three Claude sizes (Haiku, Sonnet, Opus) as the three targets through the signed-in Claude Code CLI, with Haiku as the enricher. The sizes stand in for the weak-versus-strong question.

```bash
python3 run.py run --models models.claude-sizes.json --suite hard --tasks K1 --conditions raw   # smoke test: each size answers once
python3 run.py run --models models.claude-sizes.json --suite hard --repeats 3
```

What a Claude-only run can tell us:
- Whether enrichment beats plain retrieval, and beats simply passing more chunks, when finding the right context is hard.
- Whether a small model with enrichment catches up with a large model with plain retrieval (VH-3), which is the cheapest-model use case for Cognify.
- Whether the effect changes with model size, and whether enrichment drifts from what the user asked.

What it can't tell us:
- Whether the result holds for other providers' models. Models from one family share training and habits, so three Claude sizes are not three independent tests; treat agreement across them as weaker evidence than agreement across families.
- Anything about bare models: Claude Code adds its own harness around each call.
- Whether Haiku as both the enricher and the weakest target flatters or hurts that pairing; a later run could swap the enricher.

## Running it

Python 3.10+, standard library only.

```bash
cd experiments/value-study-01
python3 run.py validate          # checks are sound: reference answers pass, plausible wrong answers fail, retrieval recall
python3 run.py selftest          # end-to-end plumbing with a fake model; writes selftest/ (git-ignored), NOT results
cp models.example.json models.json   # fill in model ids; keys go in environment variables
export ANTHROPIC_API_KEY=... OPENAI_API_KEY=... GEMINI_API_KEY=...
python3 run.py run --models models.json --repeats 3
python3 run.py report results/<run-dir>   # rebuild the report from rows.jsonl
python3 run.py rescore results/<run-dir>  # re-score saved outputs with the current checks (writes report.rescored.md)
```

Providers supported: Anthropic Messages API, any OpenAI-compatible chat endpoint (OpenAI, Groq, Together, OpenRouter, or a local Ollama / llama.cpp server), Gemini, and signed-in coding CLIs (see below). A run writes `rows.jsonl` (every output and check), `enrichment.jsonl`, `log.txt` and `report.md` to `results/<timestamp>/`.

### Running through CLI subscriptions instead of API keys

`models.cli.example.json` runs every call through coding CLIs you are already signed in to (Claude Code, Codex, Gemini CLI, and a slot for a Grok CLI), as one-shot child processes. Calls then count against your subscription usage instead of a paid API key. This has to run on your own computer, where those CLIs are installed and signed in.

```bash
cp models.cli.example.json models.json
python3 run.py run --models models.json --tasks K1 --conditions raw   # smoke test: each CLI answers once
python3 run.py run --models models.json --repeats 3
```

What changes in CLI mode:
- **You measure the tool, not the bare model.** Each CLI wraps the model in its own system prompt, tools and user-level settings (for example a personal CLAUDE.md). That answers "does enrichment help the tools people actually use?" well, but cross-model comparisons get noisier. Each call runs in a fresh empty folder so the CLI has no project files to read and nothing to change.
- **Latency includes CLI start-up** (often a few seconds). Compare added latency within one tool, not across tools.
- **Cost** is null for subscriptions. Claude Code reports an API-equivalent cost, which the report shows; that is what the same calls would cost on the API, not what you are billed.
- **Usage limits:** one repeat is about 256 calls (192 target, 32 enricher, 32 judge), which can use a noticeable part of a plan's limits.
- **Flags drift between CLI versions.** If a smoke test fails, adjust that model's `cmd` template; placeholders are `{system}`, `{prompt}`, `{model}` and `{outfile}`.
- **This is fine for a personal experiment, not a product design.** Consumer subscriptions are generally meant for personal use. Before Cognify itself routes other people's requests through a subscription CLI, check each provider's terms.

**Size of a run:** 16 tasks × 4 conditions × 3 models = 192 target calls per repeat, plus 32 enricher calls (and 32 judge calls if a judge is set). At list prices this is a few dollars per repeat with a frontier model in the mix; a local open model costs nothing.

## Known limitations

- **Small and synthetic.** 16 tasks on a made-up project. One task flipping moves a model's pass rate by about 6 points. This is a signal check before Phase 2, not a benchmark.
- **Same author for tasks and enricher prompt.** The enricher prompt was written alongside the tasks, which may flatter it. A stronger follow-up would use tasks written by someone else.
- **Retrieval is easy in the base suite.** BM25 reaches 17/17 recall on the needed docs there, so the base suite can't show value from smarter context selection. The hard suite addresses this, though its look-alikes and rewordings were written by the same author as the enricher prompt.
- **Some checks are heuristics** (W3's tone and sentence count, K3 could be guessed since 30 days is a common default).
- **Interactive clarification (VH-6) and per-model renderers (VH-4) are out of scope.**
