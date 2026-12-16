# 09 — Processing Strategies, Performance & Cost Analysis

> Phase 1 deliverable 9, covering brief §3.7 and §3.8 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

## 1. The core economic tension

Cognify adds work *before* the real task runs. Every added stage costs **latency** (the user waits) and **money** (tokens and compute). The value has to exceed both. Some reference points:

| Reference | Figure |
|---|---|
| Query enhancement in a production assistant | ~1.8 s per query [V: Microsoft EnhanceMyPrompt, CIKM 2025] |
| Gateway overhead (self-reported, unverified) | from <1 ms to 100–150 ms depending on product [VR] |
| Cached-input price on major providers | ~90% below base input on Anthropic. Varies on OpenAI and Gemini, and write premiums exist on some [V, secondary sources; verify on official pages] |

**[H]:** a fixed pipeline that runs every stage (intent → retrieval → reasoning → rendering → validation) with mid-size LLMs on every request would likely add **several seconds** and a **noticeable fraction of the downstream call's cost**. That is acceptable for an expensive agent task and unacceptable for a quick question. **Processing must therefore be proportional.**

## 2. Processing strategy options (§3.7)

| Strategy | Strengths | Weaknesses | Best fit |
|---|---|---|---|
| **Deterministic processing** (rules, regex, parsers, schema checks) | ~0 cost, microseconds, predictable, testable | Brittle on natural language | Normalization, PII scans, budget checks, triage signals, schema validation |
| **Lightweight LLM calls** (small or fast models, structured output) | Cheap, fast (sub-second typical), good at classification and extraction | Weaker reasoning; calibration issues | Intent classification, requirement extraction for simple requests, fidelity checks |
| **Advanced reasoning models** | Best at implicit requirements, conflicts, planning | Slow (seconds to tens of seconds), expensive | Complex, high-stakes, ambiguous requests only |
| **Retrieval-based processing** | Grounds in facts; scales with data, not model size | Index cost; retrieval noise; latency per source | Context dimensions A–E (04) |
| **Multiple specialized models** | Each stage uses the best-fit model | Ops complexity; more failure points | Mature deployments |
| **Hybrid pipelines** | Combine the above | Design complexity | **Likely default** [H] |
| **Dynamic model selection** (routing) | Saves cost when routing works | LLMRouterBench (Jan 2026): many routers, including commercial ones, don't reliably beat a simple best-single-model baseline [V] | Start with *rule-based tiering*; consider learned routing only with evidence |
| **Multi-stage reasoning** | Higher quality on hard tasks | Latency compounds | Deep tier only |

## 3. Proposed adaptive tiering (hypothesis to validate)

```
Tier 0  BYPASS     deterministic triage says "simple and self-contained"
                   → pass through (optionally light normalization). Budget: ~ms
Tier 1  LIGHT      one small-model structured call: classify + extract requirements
                   + detect ambiguity; no retrieval or cached context only. Budget: sub-second
Tier 2  STANDARD   Tier 1 + targeted retrieval (1–3 sources, parallel, timeouts)
                   + synthesis + fidelity check. Budget: ~1–3 s
Tier 3  DEEP       reasoning model, multi-source/agentic retrieval, conflict resolution,
                   decomposition, clarification round. Budget: seconds–tens of seconds,
                   used for long-running agent tasks where it is a small % of total
```

Escalation signals (candidates): ambiguity score, task stakes (declared or inferred), required context dimensions, executor type (autonomous agents justify more preparation), caller-declared budget, user tier.

Principles:
1. **The caller can cap the tier** (latency or cost budget) and can force bypass.
2. **Triage must be nearly free.** If triage costs as much as Tier 1, the tiering is pointless (VH-5).
3. **Measure "uplift per millisecond"** per tier and task class, and retire tiers that don't pay.

## 4. Optimization techniques (§3.8)

| Technique | Evidence | Applicability to Cognify | Caveats |
|---|---|---|---|
| **Token optimization** (concise contracts, pointers over payloads) | [V: Anthropic 2025] | High | Don't trim requirements |
| **Context compression** (LLMLingua family, summarization) | Up to 18% end-to-end speed-up when well matched [V: arXiv 2604.02985]. Compactors drop side constraints [V: arXiv 2608.11242]. | Medium: evidence sections only | Verify constraint retention |
| **Provider prompt caching** | ~90% discount on cached reads (Anthropic; others vary) [V] | High: stable prefixes (system instructions, org policies, renderer boilerplate) first, variable content last [K: Manus 2025] | Needs a minimum prefix length. TTLs. Write premiums. |
| **Semantic caching** of Cognify outputs | vCache (ICLR 2026): fixed similarity thresholds give high error rates; learned per-prompt thresholds give up to 12.5× higher hit rates and 26× lower error [V]. A banking test reported up to 99% false positives at a 0.7 threshold [V, InfoQ]. | **Use with caution.** Two requests that look alike can have different intent or context. Cache *sub-results* (classification, retrieval for stable sources) rather than whole contracts. | False positives directly cause intent drift. Must be tenant-scoped (isolation). |
| **Retrieval optimization** | Hybrid search + reranking [K]. Contextual retrieval [K]. | High | Index maintenance cost |
| **Processing budgets** | Design principle | High: per-request token and latency budgets with graceful degradation | |
| **Model selection strategies** | RouteLLM: >2× cost reduction claims [V]. LLMRouterBench caution [V]. FrugalGPT cascades [K: arXiv 2305.05176]. | Medium: start with fixed per-tier models | |
| **Latency reduction** | Parallel retrieval, streaming, speculative bypass (start downstream while enriching, cancel if needed) [H] | High | Speculation wastes cost |
| **Repeated context reuse** | Session-level caching of resolved context and decisions | High in conversations | Staleness |
| **Prompt deduplication** | Detect identical or near-identical requests within a session or tenant | Medium | Same false-positive concerns as semantic caching |
| **Context relevance scoring** | Rerankers, LLM judges, learned scorers [K] | High: core of "context understanding" (04 §1) | Scorer cost vs benefit |

## 5. Cost model sketch (for Phase 3 validation)

These are variables to measure, not estimates:

```
Cost_cognify(request) = Σ_stages [tokens_in × p_in + tokens_out × p_out] (per tier's model)
                      + retrieval_cost (API calls, vector queries)
                      + infra_cost (amortized)
Value(request)        = Δ success_rate × value_of_success
                      − Δ rework/retries avoided (negative cost)
                      + Δ downstream tokens saved (smaller, focused context; cheaper model enabled — VH-3)
Proceed if E[Value] > Cost_cognify + latency_penalty
```

**[H]:** Cognify can *reduce* total cost in two ways. It can trim bloated downstream context, and it can let cheaper downstream models succeed (VH-3). If either holds, it may pay for itself. That claim must be proven empirically.

## 6. Candidate non-functional targets (inputs for Phase 2, not requirements)

| Attribute | Candidate target (to be set with users) |
|---|---|
| Added latency, Tier 0 | p95 < 50 ms |
| Added latency, Tier 1 | p95 < 1 s |
| Added latency, Tier 2 | p95 < 3 s |
| Cost overhead | Configurable cap per request; default ≤ X% of the downstream call (X to be set) |
| Degradation | On timeout or failure, pass the original request through with a warning. Never block. |
| Cache safety | Semantic-cache error rate bounded (vCache-style) and tenant-isolated |

These numbers are placeholders for discussion. No user research supports them yet (OQ-05).
