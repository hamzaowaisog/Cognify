# 04 — Context Engineering Research Report

> Phase 1 deliverable 4 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

## 1. Definitions

The brief asks for the difference between context **retrieval**, **understanding** and **reasoning**. The working definitions below are proposed [H]. They are synthesized from the RAG and context-engineering literature.

| Term | Definition | Example | Typical technique |
|---|---|---|---|
| **Context retrieval** | Finding candidate information that *might* be relevant | Fetch the 20 chunks most similar to "retry logic in uploader" | Search: lexical, dense, hybrid, graph, tool calls |
| **Context understanding** | Judging what each candidate *means for this request*: relevance, freshness, authority, trust, conflicts | "Chunk 7 describes the old uploader, deprecated in v3, so it is stale" | Reranking, metadata reasoning, LLM relevance judgments, provenance checks |
| **Context reasoning** | Deriving *new* facts or requirements that no single item states | "The team uses exponential backoff elsewhere, and the uploader is called from a cron job, so retries must be idempotent and bounded" | LLM inference across items, constraint derivation |

**Why the distinction matters [H].** Most existing systems stop at retrieval and dump top-k results into the prompt. The "context rot" and distraction evidence [V: Chroma 2025; K: Shi et al. 2023] shows that unfiltered retrieval can *hurt*. Cognify's possible value-add sits in the understanding and reasoning stages. Those are also the most expensive and the riskiest: reasoning can invent facts. Every derived fact needs to be marked as *derived*, with its supporting sources.

## 2. Context quality criteria

A 2026 paper proposes five context quality criteria: **relevance, sufficiency, isolation, economy, provenance** [V: Vishnyakova, arXiv 2603.09619]. We adopt them as a working evaluation frame and add two that this research shows are needed [H]:

| Criterion | Meaning for Cognify | How to measure (candidate) |
|---|---|---|
| Relevance | Every included item helps the task | Ablation: does removing the item change the output? Judge-scored relevance. |
| Sufficiency | Nothing needed is missing | Requirement coverage. Downstream failures traced to missing facts. |
| Isolation | Context from one tenant, user or task doesn't leak into another | Permission tests. Cross-tenant canaries. |
| Economy | Minimum tokens for maximum signal | Tokens per accepted output |
| Provenance | Every item traceable to a source, time and trust level | % of items with complete provenance metadata |
| **Freshness** (added) | Information is current enough for the task | Age of item vs task's freshness requirement |
| **Trust** (added) | Untrusted content is labelled and can't act as instructions | Injection test suite pass rate. See 10. |

## 3. Context dimensions (§3.3 of the brief)

For each dimension below: what it is, how to discover it, how to retrieve it, how to evaluate it, how to synthesize it, and the main risks.

### A. Real-world context
*(current events, industry practice, real-world constraints, geography, external knowledge)*

| Aspect | Findings |
|---|---|
| Discovery | Triggered by temporal markers ("latest", "2026"), named entities, or domain classification. Most requests do **not** need it [H]. Cheap triage decides. |
| Retrieval | Web search APIs, news APIs, domain data providers. Model parametric knowledge, which has a cutoff and may be stale. |
| Evaluation | Source authority, publication date, agreement across sources. Search snippets differ from full pages (observed in this very research pass). |
| Synthesis | Short cited summaries with dates. Avoid pasting raw pages. |
| Risks | **Highest injection risk** (open web content) [V: OWASP]. Cost and latency of search. Licensing and ToS of sources. Geographic and locale ambiguity. |
| Feasibility note | Technically mature (search APIs). Cost and trust are the constraints. **[H]:** advanced tier, off by default, opt-in per deployment. |

### B. Research context
*(papers, technical docs, authoritative information, comparisons, evidence)*

| Aspect | Findings |
|---|---|
| Discovery | Domain or task classification ("compare", "evidence", "best practice"). |
| Retrieval | Scholarly APIs (arXiv, Semantic Scholar, Crossref), official documentation sites, curated corpora. Docs-retrieval MCP servers exist in the ecosystem [K]. |
| Evaluation | Source hierarchy (the brief's §7 is itself a usable authority ranking), recency, peer-review status, conflicting evidence. |
| Synthesis | Evidence tables with claims, sources and confidence. Deep-research agents do this today [K]. |
| Risks | Latency (multi-step). Hallucinated citations. Over-trusting preprints. |
| Feasibility note | Feasible, but a "research agent" is a product of its own. **[H]:** Cognify should *scope* research requests (clarify question, time range, source standards) and *delegate* the research to a downstream research agent, not do it inline. |

### C. Project context
*(codebases, docs, requirements, architecture, history, dependencies, decisions)*

| Aspect | Findings |
|---|---|
| Discovery | Workspace binding: which repo, project or tenant is in scope. Entity linking (file, module and ticket names in the request). |
| Retrieval | Context engines via MCP (Augment, Sourcegraph) [V/VR]. AGENTS.md and Agent Skills files [V]. Issue trackers and wikis via MCP connectors [K]. VCS history. Hybrid search over docs. |
| Evaluation | Recency (commit dates), authority (ADR vs chat message), deprecation status, ownership. |
| Synthesis | A "project brief" section: relevant conventions, constraints, prior decisions, pointers (file paths) rather than full file contents. Just-in-time loading by the executor [V: Anthropic 2025]. |
| Risks | Permission leakage across repos or tenants. Stale docs that contradict code. Huge corpora. Poisoned repo content (e.g. malicious instructions in a README or dependency) [K: Greshake et al. 2023]. |
| Feasibility note | **High feasibility through integration.** This is a strong value area (01 §5). **[H]:** pass *pointers plus summaries*, and let downstream agents fetch full content, rather than inlining code. |

### D. Conversational context
*(previous interactions, user instructions, established decisions, history)*

| Aspect | Findings |
|---|---|
| Discovery | Session ID or user ID. References in the request ("like before", "the second option"). Coreference resolution. |
| Retrieval | Session history window. Memory layers (Mem0, Zep, Letta) [V/VR]. Explicit decision logs. |
| Evaluation | Recency. Whether a later statement supersedes an earlier one (temporal validity; Zep's graph models this explicitly [K]). User-stated vs inferred. |
| Synthesis | "Established decisions and preferences" section. Resolve references to concrete values. |
| Risks | Stale or wrong memories persisting. Privacy (sensitive personal data). Cross-user leakage. Memory poisoning (an attacker plants a "preference") [K]. |
| Feasibility note | Feasible. Benchmarks are disputed [V], so stay adapter-based. **[H]:** essential for reference resolution; memory *storage* belongs to an advanced tier. |

### E. Task-specific context
*(extra information needed depending on domain and objective)*

| Aspect | Findings |
|---|---|
| Discovery | Task-type classification maps to a **context recipe**: e.g. "SQL query → schema plus dialect plus sample rows"; "email draft → recipient, tone, prior thread". |
| Retrieval | Recipe-driven calls to registered sources. Schema introspection tools. |
| Evaluation | Recipe completeness. Missing required slots trigger the infer/retrieve/ask policy (05 §4). |
| Synthesis | Fill structured slots in the contract. |
| Risks | Recipe explosion (too many task types). Over-fitting to known tasks. |
| Feasibility note | **[H]:** recipes are a promising extensibility mechanism (declarative, testable, shareable, conceptually similar to Agent Skills). Open question: author recipes by hand, generate them, or learn them? See OQ-09. |

## 4. The context pipeline (conceptual, not an architecture)

The research suggests a generic flow. It is listed here to support analysis, and the brief explicitly says such areas are not predetermined modules.

```
request ─► scope binding ─► need analysis ─► source selection ─► retrieval
        (tenant, user,     (which dimensions, (registry +       (parallel,
         workspace, perms)  which slots)       permissions)       budgeted)
                                                                     │
   contract ◄── synthesis ◄── reasoning ◄── understanding ◄──────────┘
   section     (summarize,   (derive,       (rerank, dedupe,
               cite, order)   mark derived)  freshness, trust, conflicts)
```

Findings that shape this flow:
1. **Need analysis comes before retrieval.** Most requests need zero or one dimension. Retrieving everything "just in case" costs tokens and pollutes context [V: context rot].
2. **Retrieval should be budgeted and parallel**, with per-source timeouts [H].
3. **Understanding is where quality is won.** Reranking and conflict detection matter more than retrieval recall once recall is reasonable [K: RAG practice, Self-RAG/CRAG].
4. **Placement matters.** Put critical information at the start or end, not the middle [K: Lost in the Middle]. Keep stable prefixes stable to benefit from provider prompt caching [K: Manus 2025; V: caching discounts].
5. **Pointers over payloads** for agentic executors that can fetch on their own [V: Anthropic 2025]. Full payloads are for non-agentic executors (a plain LLM call).

## 5. Discovery vs. retrieval: who does what?

A recurring design tension [H]:

| Option | Description | Pro | Con |
|---|---|---|---|
| **Cognify retrieves** | Cognify calls sources and inlines the results | Works with "dumb" executors (plain LLM API) | Duplicates what agent harnesses do. Latency. Permission complexity. |
| **Cognify delegates** | Cognify outputs *retrieval instructions and pointers*. The executor fetches. | No duplication. Respects executor permissions. | Needs a capable (agentic) executor |
| **Hybrid** | Cognify retrieves small, high-value context (decisions, constraints, schema) and delegates bulk content | Balanced | Two code paths |

**Preliminary view [H]:** hybrid, picked per executor capability (declared in an executor profile). Recorded as **open decision D-P05** in [16](16-decision-register.md).

## 6. Open research questions (context)

- How do we evaluate *sufficiency* without a ground truth? (Candidate: downstream failure attribution plus judge models. Both are noisy.)
- How do we detect conflicts between sources reliably and cheaply?
- What is the right granularity of provenance (document, chunk, sentence)?
- Can context recipes be learned from traces safely?

These are tracked in [17](17-risks-limitations-open-questions.md).
