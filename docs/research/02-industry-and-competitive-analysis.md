# 02 — Industry & Competitive Analysis

> Phase 1 deliverable 2 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)
> Detailed per-solution evaluations are in [03-technology-landscape.md](03-technology-landscape.md). This document covers market structure, positioning and differentiation.

## 1. Industry context (late 2026)

- **From prompt engineering to context engineering to intent engineering.** In mid-2025 the industry's vocabulary moved from "prompt engineering" to "context engineering" [V: Anthropic Sept 2025; Mei et al. survey Jul 2025]. In 2026 some authors argue for a further "intent engineering" layer that encodes goals and trade-offs [V: Vishnyakova, arXiv 2603.09619, Mar 2026]. Cognify's thesis fits this trajectory.
- **Standardization under neutral governance.** MCP (now spec 2026-07-28, stateless, under the Linux Foundation's Agentic AI Foundation, AAIF), Agent Skills (donated to AAIF in Oct 2026; >70 platforms per Anthropic [VR]), AGENTS.md (AAIF), and A2A (Linux Foundation, v1.0, 150+ organizations [VR]) have consolidated the interoperability layer [V]. **Implication:** a new entrant should plug into these standards rather than define its own.
- **Gateway consolidation.** LLM gateways (LiteLLM, Portkey, Kong, Cloudflare, OpenRouter, Bifrost) have commoditized routing, fallback, caching and governance. Portkey was reported acquired by Palo Alto Networks in May 2026 [V, single secondary source]. **Implication:** "AI middleware" now means "gateway" to many buyers. Cognify must say clearly how it differs.
- **Security is now a buying criterion.** OWASP published a Top 10 for Agentic Applications (Dec 2025) with "Agent Goal Hijack" as ASI01 and a "least agency" principle. In the LLM Top 10 2026, prompt injection is still #1 and excessive agency moved up to #3 [V, secondary reporting]. Any layer that transforms instructions will be judged against these.
- **Model vendors absorb prompt-engineering value.** Reasoning models need less scaffolding [V: Wharton 2025]. Vendors ship their own prompt improvers [V], memory, and context management (server-side compaction, tool search, skills) [K]. **This is the single largest strategic threat**: the "bad prompt" part of the problem may shrink with each model generation [H].

## 2. Competitive map

There is no product that matches the full Cognify vision. The competitive pressure comes from **adjacent categories, each covering one slice**:

```
                         Per-request (online)
                                │
     Consumer prompt            │          Agent harnesses
     enhancers ●                │       ● (coding agents, deep research:
     (shallow rewriting)        │          internal context assembly)
                                │
 Single-provider ───────────────┼─────────────── Provider-neutral
                                │
     Vendor prompt              │       ● Gateways (routing / caching,
     improvers ●                │         no intent work)
     (dev-time)                 │       ● Context engines / memory layers
                                │         (retrieval, no intent work)
                                │       ● Offline optimizers (DSPy / GEPA)
                         Per-pipeline (offline)
```

**The empty quadrant [H]:** *online, per-request, provider-neutral, intent-aware* request compilation. Cognify's target position is there. An empty quadrant can mean an opportunity, or it can mean there is no demand. The value-validation study (17 §4) has to settle which.

### 2.1 Category summary

| Category | Representative players | Overlap with Cognify | Threat | Partner potential |
|---|---|---|---|---|
| Agent harnesses with built-in context assembly | Coding agents (Claude Code, Codex, Cursor, Copilot), deep-research agents [K] | High for their own domains | **High**: they own the user and do it natively | Medium: Cognify as an MCP server or skill inside them |
| Offline prompt optimizers | DSPy, GEPA, TextGrad, AdalFlow, PromptWizard [V/K] | Low (different time of use) | Low | **High**: use them to tune Cognify's internal prompts |
| Vendor prompt tools | Anthropic prompt improver, OpenAI prompt optimizer [V] | Medium (dev-time rewriting) | Medium | Low (single-provider) |
| Consumer prompt enhancers | Browser extensions [V/VR] | Medium (end-user rewriting) | Low–Medium | Low |
| LLM gateways | LiteLLM, Portkey, Kong AI, Cloudflare AI GW, OpenRouter, Bifrost [V/VR] | Low–Medium (proxy position, caching) | Medium: could add "prompt enhancement" plugins | **High**: deploy Cognify in front of or beside a gateway |
| Context engines (code) | Augment Context Engine MCP, Sourcegraph MCP [V/VR] | Medium (project context) | Medium | **High**: as context sources |
| Memory layers | Mem0, Zep/Graphiti, Letta, LangMem [V/VR] | Medium (conversational context) | Low–Medium | **High**: as context sources |
| RAG frameworks / platforms | LlamaIndex, Haystack, LangChain; managed RAG (Vertex AI Search, Bedrock KB, Azure AI Search) [K] | Medium (retrieval) | Low | **High**: as retrieval back-ends |
| Agent frameworks | LangGraph, CrewAI, Microsoft Agent Framework, OpenAI Agents SDK, Google ADK, Claude Agent SDK, Pydantic AI, Mastra [K] | Low–Medium | Low | High: as downstream executors |
| Prompt languages / templating | POML (Microsoft) [V], BAML, Prompty [K] | Medium (structured prompt format) | Low | Medium: possible contract or render targets |
| Observability / eval | Langfuse, Arize Phoenix, Braintrust, promptfoo, OTel GenAI [K] | Low | Low | High: tracing and evaluation |

## 3. Differentiation analysis

### 3.1 Candidate differentiators [H]

| Differentiator | Who lacks it today | Defensibility |
|---|---|---|
| **Explicit, verifiable intent.** Turn the raw request into a structured requirement set with fidelity checks (nothing added, nothing lost). | Nearly everyone. Agent harnesses keep intent implicit. | Medium: the method can be copied, but evaluation data and tuning build up. |
| **Cost-of-error-aware clarification policy** | Most systems either never ask or over-ask [V: 2026 benchmarks] | Medium |
| **Harness-independent context assembly with provenance and permissions** | Context engines are domain-specific. Harnesses are closed. | Medium–High if connectors and trust model are strong |
| **Model-agnostic contract plus per-model renderers** | Templating languages give format but no intelligence. Vendor tools are single-provider. | Medium |
| **Proportional processing** (bypass to deep, under a budget) | Most enhancers apply the same transform to everything | Low–Medium |
| **Security-first transformation layer** (structural injection defenses, provenance, least agency) | Not productized anywhere [V: Sophos 2026] | **High** if done credibly. Also a trust prerequisite. |

### 3.2 Things Cognify should *not* compete on [H]
- Model routing, fallbacks, key management, rate limiting: use a gateway.
- Generic vector storage and RAG plumbing: use existing frameworks or stores.
- Agent execution and tool orchestration: leave to agent frameworks.
- Prompt-dataset optimization: use DSPy/GEPA internally.

This follows the brief's principle "Do not assume Cognify needs to reinvent capabilities that already exist."

## 4. Strategic risks from the landscape

| Risk | Description | Mitigation direction [H] |
|---|---|---|
| **Absorption by model vendors** | Models get better at inferring intent. Vendors add native clarification and context management. | Focus on what vendors are structurally unlikely to do: cross-provider neutrality, organization-specific context and policies, independent audit and provenance. |
| **Absorption by agent harnesses** | Coding and research agents already assemble context. | Ship as an MCP server or Agent Skill *inside* harnesses instead of competing with them. |
| **Gateways add "prompt enhancement" plugins** | Gateways already sit on the request path. | Partner with gateways (as a plugin or sidecar). Compete on depth of intent and context work. |
| **No demand for a standalone layer** | Teams may prefer to build this into their own apps. | Offer a library or SDK as well as a service. Validate demand early. |
| **Benchmark vapor** | The field is full of vendor-reported numbers [V: memory-layer and router disputes]. | Publish a reproducible evaluation methodology. Make independent validation a differentiator. |

## 5. Market-evidence gaps

This research **did not** establish:
- Market size or willingness to pay for a request-compilation layer.
- Whether target users are developers embedding AI, platform teams, or end users. This is decision-critical; see OQ-02.
- Adoption data for consumer prompt enhancers beyond store listings.

These need primary research (user interviews, design-partner conversations) during Phase 2. That falls outside desk research.
