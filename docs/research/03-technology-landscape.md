# 03 — Existing Solutions & Technology Landscape

> Phase 1 deliverable 3 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

This document evaluates existing solutions against the brief's §3.2 criteria. To keep it readable, each category gets one comparison table and a "relevance to Cognify" verdict. **Performance and cost figures are vendor- or author-reported unless stated otherwise.** Versions and prices change often. Check them before any Phase 3 decision.

Abbreviations used in the tables: **PI** = provider independence, **Ext** = extensibility.

---

## 1. Prompt optimization systems

| Solution | Core function / approach | Context mgmt | Prompt construction | PI | Ext | Performance / cost | Limitations | Opportunity |
|---|---|---|---|---|---|---|---|---|
| **DSPy** (Stanford) [K: arXiv 2310.03714] | Declarative "signatures" and modules. Optimizers compile prompts and few-shot examples against a metric. | Only what the pipeline is given | Compiled from signature plus optimized instructions and examples | High (multi-provider) | High (Python, custom modules) | The optimization run costs many LLM calls. Inference cost is unchanged. | Needs a dataset and a metric. Offline. Python-centric. | **Use internally** to tune Cognify's own extraction and rendering prompts. |
| **GEPA** [V: arXiv 2507.19457, ICLR 2026 oral] | Reflective, evolutionary prompt optimization with a Pareto front. Natural-language reflection over trajectories. | — | Evolves instructions | High | High (`dspy.GEPA`, standalone lib) | Authors report beating MIPROv2 by >10% and RL (GRPO) with far fewer rollouts [V, author-reported] | Needs evaluation feedback. Results are mostly author-reported. | **Strong candidate** for offline tuning of Cognify components. |
| **TextGrad** [K: arXiv 2406.07496] | "Textual gradients": LLM feedback propagated through a computation graph | — | Iteratively refined | High | Medium | Expensive optimization loops | Research-grade. Offline. | Reference technique |
| **OPRO / APE** [K: arXiv 2309.03409 / 2211.01910] | The LLM proposes and scores instructions | — | Generated instructions | High | Low (methods, not products) | — | Task-level only | Background technique |
| **BPO** (black-box prompt optimization) [K: arXiv 2311.04155] | A trained rewriter model turns user prompts into ones the LLM serves better, with no change to the target model | None | Per-request rewrite | High | Low | One extra small-model call | Trained for general alignment preferences, not context or intent | **Closest research analogue** to per-request enhancement. Shows feasibility. |
| **Anthropic prompt improver** [V] | Console feature that rewrites a prompt with structure, CoT and examples. Iterative feedback. | — | Templated restructure | Low (Claude) | Low | Reported +30% on one classification test [VR] | Dev-time. No automated benchmark testing [V: The Decoder]. | Reference for "best practice" rewriting |
| **OpenAI prompt optimizer** [V] | Dashboard optimizer. Dataset-backed version being deprecated. | — | Rewrite | Low (OpenAI) | Low | — | Dev-time. Single-provider. | Reference |
| **Microsoft EnhanceMyPrompt** [V: CIKM 2025] | Rewrites Copilot chat queries. User can edit or pick placeholders. | Limited | Per-request rewrite with placeholders | Low (product-internal) | — | ~1.8 s per query [V] | Single product | **Evidence for UX pattern** (editable enhanced prompt) and a latency reference point |
| **Consumer prompt enhancers** [V/VR] | Browser extensions that rewrite before sending to ChatGPT, Claude, etc. Some ask follow-up questions. | None | Generic rewrite | High at the UI level | Low | e.g. $9/mo tier [VR] | No real context. Privacy unverified. Shallow. | Shows end-user demand exists, at least in a niche |

**Verdict:** offline optimizers are **complementary**: Cognify should use them, not compete with them. Per-request rewriters prove the concept but have little context or intent depth. That depth is where Cognify could differentiate.

---

## 2. Context engineering frameworks & context management platforms

| Solution | Approach | Context methodology | PI | Limitations | Opportunity |
|---|---|---|---|---|---|
| **Anthropic context-engineering guidance** [V, Sept 2025] | Practices: "smallest high-signal token set", just-in-time retrieval through tools, compaction, structured note-taking, sub-agents | Attention budget, context rot | Guidance only | Not a product | Principles to adopt |
| **LangChain / LangGraph context strategies** [K, 2025] | Write (scratchpads, memory), select (retrieval), compress (summarize, trim), isolate (sub-agents, sandboxes) | Taxonomy plus primitives | High | Framework-bound | Useful **taxonomy** for Cognify's context pipeline |
| **Manus "Context Engineering" lessons** [K, Jul 2025] | KV-cache-aware prompt layout, file system as external memory, keep errors in context, avoid few-shot ruts | Cache-stable prefixes | n/a | Single-agent experience report | Cache-aware ordering informs rendering design |
| **Augment Context Engine MCP** [V/VR, GA Feb 2026] | Proprietary semantic code indexing exposed as an MCP server to any agent | Semantic code search, multi-repo | High (MCP) | Proprietary. Code only. | **Context source** through MCP |
| **Sourcegraph MCP** [V/VR] | Code search, navigation, history, Deep Search over repositories through MCP | Structural plus search | High | Code only | **Context source** |
| **AGENTS.md** [V] | Plain-markdown project-context file read by coding agents. Governed by AAIF. | Static, human-written | High | Static. No retrieval. | **Context source** and a format Cognify could read |
| **Agent Skills (SKILL.md)** [V] | Folders of instructions, scripts and resources loaded on demand. >70 platforms; 1M published per Anthropic [VR]. | Progressive disclosure | High (open standard, AAIF) | Capability packaging, not retrieval | **Both** a context source and a possible distribution channel (Cognify as a skill) |
| **Context engineering survey** [V: arXiv 2507.13334] | Taxonomy of retrieval, generation, processing and management across 1,400+ papers | — | — | Academic | Reference taxonomy |

---

## 3. Memory layers (conversational context)

| Solution | Architecture | PI | Reported performance | Limitations | Opportunity |
|---|---|---|---|---|---|
| **Mem0** [K: arXiv 2504.19413; V/VR] | Vector-first fact extraction and retrieval (graph variant available) | High | Self-reported 93.4% LongMemEval [VR]. Independent evaluations cite ~49% [V, via secondary source]. | **Benchmarks disputed** | Memory source / adapter |
| **Zep / Graphiti** [K: arXiv 2501.13956] | Temporal knowledge graph | High | LoCoMo claims disputed between vendors (84% vs 58% vs 75%) [V] | Disputed benchmarks. Graph ops complexity. | Memory source; temporal-validity concept is useful |
| **Letta (MemGPT)** [K: arXiv 2310.08560] | OS-like tiered memory. The agent manages its own context. | High | — | An agent runtime, not just a layer ("bring the agent to it") [V] | Conceptual reference |
| **Vendor memory** (ChatGPT, Claude memory) [K] | Product-internal | Low | — | Closed | Out of scope |

**Verdict:** memory is a **context source**, not a core competency. Benchmark disputes [V] mean Cognify should stay memory-agnostic behind an adapter interface [H].

---

## 4. RAG architectures

| Pattern | Key reference | Strength | Weakness | Relevance |
|---|---|---|---|---|
| Classic dense RAG | [K: Lewis et al. 2020] | Simple, mature | Weak at multi-hop or global questions. Retrieval noise. | Baseline retrieval |
| Hybrid (BM25 + dense) + reranking | [K: industry practice] | Robust recall and precision | More components | Likely default for document context [H] |
| Contextual retrieval | [K: Anthropic, Sept 2024] | Chunk-level context prepended before embedding. Reported large drop in retrieval failures [VR]. | Indexing cost | Indexing technique for Cognify-managed corpora |
| Query rewriting / HyDE | [K: Ma et al. 2023, arXiv 2305.14283; Gao et al. 2022, arXiv 2212.10496] | Better retrieval from vague queries | Extra LLM call. Hallucinated hypotheses. | **Directly relevant**: intent understanding feeds retrieval queries. |
| Self-RAG / CRAG | [K: arXiv 2310.11511 / 2401.15884] | The model critiques and corrects retrieval | Complexity, latency | Retrieval-quality evaluation ideas |
| GraphRAG / LightRAG | [K: Edge et al. 2024, arXiv 2404.16130] | Global, thematic questions over corpora | Expensive indexing | Optional, for corpus-level questions |
| RAPTOR | [K: arXiv 2401.18059] | Hierarchical summaries | Indexing cost | Option for long documents |
| Agentic retrieval (tools, just-in-time) | [V: Anthropic 2025] | Retrieves only what's needed, iteratively | Multiple calls, latency | Fits the "complex" tier of processing |

Frameworks (LlamaIndex, Haystack, LangChain) and managed services (Vertex AI Search, Bedrock Knowledge Bases, Azure AI Search) provide these [K]. **Cognify should integrate with them, not rebuild them [H].**

---

## 5. Agent orchestration frameworks

| Framework | Notes [K unless marked] | Relevance |
|---|---|---|
| LangGraph | Graph-based stateful agents. Wide adoption. | Downstream executor. Could host Cognify as a node. |
| CrewAI | Role-based multi-agent | Downstream executor |
| Microsoft Agent Framework (Semantic Kernel + AutoGen convergence, 2025) | Enterprise .NET/Python | Downstream executor |
| OpenAI Agents SDK, Google ADK, Claude Agent SDK | Vendor SDKs, multi-provider to varying degrees | Downstream executors |
| Pydantic AI, Mastra (TS) | Typed, developer-centric | Downstream executors |

**Verdict:** these are *consumers* of Cognify's output. Integration means (a) a library call or a node or step in the framework, (b) an MCP tool, or (c) an OpenAI-compatible proxy. See 07.

---

## 6. Prompt compilation & structured prompt languages

| Solution | Approach | Relevance |
|---|---|---|
| **POML** (Microsoft, Aug 2025, MIT) [V: arXiv 2508.13948] | HTML-like markup (`<role>`, `<task>`, `<example>`, `<document>`), a CSS-like styling layer that separates content from presentation, templating, SDKs for Python and JS | **Highly relevant**: its content/presentation split is the same idea as "contract + renderers". Candidate render target or inspiration. |
| **BAML** (BoundaryML) [K] | A DSL for typed LLM functions with schema-aligned parsing | Relevant for structured outputs and the contract's typing |
| **Prompty** (Microsoft) [K] | Prompt asset file format (YAML front matter plus template) | Possible export format |
| **DSPy signatures** [K] | Typed input/output declarations compiled into prompts | Conceptual model for a "task signature" in the contract |
| **Structured outputs / JSON Schema** (OpenAI, Anthropic, Gemini, Outlines, etc.) [K] | Constrained decoding against schemas | Contract output specs should be expressible as JSON Schema |

---

## 7. Agent interoperability

Covered in depth in [07](07-universal-interoperability.md). In summary: **MCP** (2026-07-28 spec, stateless, Tasks extension, AAIF) [V]. **A2A** v1.0 (Linux Foundation, 150+ organizations, in Azure AI Foundry and Bedrock AgentCore [VR]) [V]. **Agent Skills**, **AGENTS.md** (AAIF) [V]. **OpenAI-compatible Chat Completions / Responses** as de facto wire formats [K]. **OpenTelemetry GenAI** semantic conventions [K].

---

## 8. Context compression & management

| Technique | Reference | Reported result | Caveat |
|---|---|---|---|
| LLMLingua / LongLLMLingua / LLMLingua-2 | [K: arXiv 2310.05736, 2310.06839; V: 2403.12968] | Up to ~20× compression with modest loss (authors) [K]. Up to 18% end-to-end speed-up when well matched [V: arXiv 2604.02985]. | Token-level salience **can drop constraints**. 2026 agent studies use it only as a baseline and find it loses execution state [V: arXiv 2608.11242, 2608.06503]. |
| LLM summarization / compaction | [V: multiple 2026 papers] | Widely used in agent harnesses | "Lost in Context Compaction": compactors drop side constraints [V: arXiv 2608.11242] |
| Selective retrieval instead of compression | [V: Anthropic 2025] | Avoids loading in the first place | Needs good relevance scoring |
| Provider prompt caching | [V: secondary sources] | Cached reads ~90% cheaper on major providers. Write premiums vary. | Needs stable prefixes. Prices change. |

**Key finding for Cognify:** compression is risky precisely for the thing Cognify cares about most, which is *requirements and constraints*. **[H]:** never compress the requirement or constraint section of a contract. Compress only supporting evidence, and verify constraint retention.

---

## 9. LLM middleware & gateway platforms

| Gateway | Deployment | Notable features | Limitations / notes |
|---|---|---|---|
| **LiteLLM** [V/VR] | OSS, self-hosted | 100+ providers, OpenAI-compatible API, budgets, fallbacks, exact and semantic caching | Ops burden. Performance claims vary [VR]. |
| **Portkey** [V/VR] | Managed or hybrid | Governance, guardrails, routing | Semantic-cache availability disputed across sources. Reported acquired by Palo Alto Networks (May 2026) [V, single source]. |
| **OpenRouter** [V/VR] | Hosted marketplace | Large model catalog, unified billing | No self-hosting. Its router did not beat the best single model in LLMRouterBench [V]. |
| **Kong AI Gateway, Cloudflare AI Gateway, Bifrost** [V/VR] | Various | Plugins for routing and semantic caching | — |
| **Routers:** RouteLLM [V: arXiv 2406.18665], Not Diamond, Martian [K] | Libraries or services | Strong/weak model routing; >2× cost reduction claimed (RouteLLM) | LLMRouterBench (Jan 2026): many routers, including commercial ones, fail to reliably beat simple baselines [V] |

**Verdict:** gateways own the *transport* path. Cognify owns the *meaning* of the request. **Relationship [H]:** Cognify runs before or beside the gateway, as a plugin, sidecar or upstream service. It should not re-implement gateway features.

---

## 10. Multi-agent reasoning systems

| Pattern | Reference | Relevance |
|---|---|---|
| Orchestrator–worker (lead agent plus sub-agents) | [K: Anthropic multi-agent research system, Jun 2025] | Sub-agents isolate context. Cognify's contract could brief sub-agents. |
| Debate / multi-agent verification | [K: Du et al. 2023] | Possible validation technique, but costly |
| ReAct / plan-and-execute | [K: arXiv 2210.03629] | Downstream agent loops consume Cognify's plan section |

**Verdict:** multi-agent decomposition is a **future-tier** capability for Cognify. The contract format should leave room for sub-task decomposition without requiring it [H].

---

## 11. Overall "build / integrate / ignore" view (preliminary, not a decision)

| Capability | Recommendation [H] | Rationale |
|---|---|---|
| Intent and requirement extraction | **Build** (core) | No reusable product exists. This is the differentiator. |
| Clarification policy | **Build** (core) | Same |
| Execution contract format | **Build**, aligned with JSON Schema, POML ideas, A2A/MCP data types | Differentiator, but interoperable |
| Prompt rendering per model | **Build thin**, reuse templating (POML, Jinja-like) | Low novelty |
| Retrieval / RAG | **Integrate** (frameworks, vector stores, managed search) | Mature |
| Code context | **Integrate** (context engines via MCP) | Mature, specialized |
| Memory | **Integrate** (adapter for Mem0, Zep, etc.) | Disputed space. Stay neutral. |
| Model access, routing, caching of completions | **Integrate** (gateways) | Commoditized |
| Internal prompt tuning | **Integrate** (DSPy/GEPA) | Mature, effective |
| Observability | **Integrate** (OTel GenAI, Langfuse/Phoenix) | Standardized |
| Security guardrails | **Build** the structural parts (provenance, isolation). **Integrate** detectors. | Core trust property |
