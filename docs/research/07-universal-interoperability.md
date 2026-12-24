# 07 — Universal Interoperability Research

> Phase 1 deliverable 7 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

## 1. Standards landscape (verified status, Dec 2026)

| Standard | Governance | Status | What it standardizes | Relevance to Cognify |
|---|---|---|---|---|
| **Model Context Protocol (MCP)** | Agentic AI Foundation (AAIF), a Linux Foundation directed fund | Spec **2026-07-28**: stateless requests (each request carries version, client identity and capabilities in `_meta`); formal extensions (e.g. **Tasks**, for long-running work, contributed by AWS); mandatory `iss` check in authorization against mix-up attacks; feature lifecycle and deprecation policy (deprecated features supported ≥1 year) [V] | Agent ↔ tool, resource and prompt access | **Primary.** (1) Cognify *exposes* itself as an MCP server (tool: "compile request"; prompts; resources). (2) Cognify *consumes* MCP servers as context sources. |
| **Agent2Agent (A2A)** | Linux Foundation (launched Jun 2025) | **v1.0** stable; 150+ organizations; in Azure AI Foundry, Copilot Studio, Bedrock AgentCore [V/VR] | Agent ↔ agent tasks, messages, artifacts, agent cards | Secondary. Cognify as an A2A agent that receives a raw task and returns an enriched one, or as a pre-processor in A2A chains. |
| **Agent Skills (SKILL.md)** | AAIF (donated Oct 2026) | Open standard since Dec 2025; >70 platforms; 1M published [VR] | Packaged instructions, scripts and resources with progressive disclosure | Context source (read skills) **and** a distribution channel (ship Cognify guidance as a skill) |
| **AGENTS.md** | AAIF [V, secondary] | Widely used by coding agents | Project-context file | Context source |
| **OpenAI-compatible Chat Completions / Responses** | De facto (vendor) | Supported by most gateways and many providers [K] | LLM request/response wire format | Proxy-mode integration: Cognify as a drop-in endpoint that enriches and forwards |
| **JSON Schema** | IETF draft / community | Universal [K] | Data shapes | Contract and output specifications |
| **OpenTelemetry GenAI semantic conventions** | CNCF / OTel | Maturing [K] | Traces, metrics and attributes for LLM calls and agents | Observability of Cognify stages |
| **OAuth 2.1 / OIDC** | IETF | Used by MCP authorization [K] | Identity and delegation | Permission-aware retrieval *as the caller* |

**Consolidation note:** IBM's ACP merged into A2A in 2025 [K]. MCP and A2A are framed by the Linux Foundation as complementary [V]. The ecosystem has moved from "protocol wars" to a fairly stable MCP + A2A + Skills + AGENTS.md stack.

## 2. Integration modes (candidates, not decisions)

| Mode | How the caller uses Cognify | Best for | Trade-offs [H] |
|---|---|---|---|
| **M1: Library / SDK** | In-process call `compile(request, ctx) → contract + prompt` | App developers, lowest latency | Per-language SDKs. Version skew. |
| **M2: Service API** | HTTP/gRPC endpoint returns contract and rendered prompt(s) | Platform teams, polyglot stacks | Network hop. Needs ops. |
| **M3: MCP server** | Agents call a Cognify tool (e.g. "clarify and brief this task") or read Cognify resources | Agent harnesses (coding agents, desktop assistants) | The agent decides *when* to call it, so coverage isn't guaranteed |
| **M4: OpenAI-compatible proxy** | Point the base URL at Cognify; it enriches and forwards (optionally through a gateway) | Zero-code adoption for existing apps | Transparent rewriting may surprise users. Must handle streaming, tools, multi-turn. **Highest risk of silent intent drift.** |
| **M5: Gateway plugin** | Runs as a plugin or hook in LiteLLM, Kong, etc. | Organizations with a gateway already | Constrained by plugin APIs and latency budgets |
| **M6: A2A agent** | Receives an A2A task and returns an enriched task or artifact | Multi-agent enterprises | Smaller audience today |
| **M7: Agent Skill** | Guidance and scripts packaged as a skill | Harness users | Limited to what skills can do; may call M2/M3 |

**Preliminary view [H]:** M1/M2 as the core, M3 as the first ecosystem surface (largest agent reach), M4 as opt-in with explicit transparency. Recorded as **open decision D-P06**.

## 3. Compatibility with downstream system types (§3.6 of the brief)

| Target | What Cognify must provide | Integration path | Notes |
|---|---|---|---|
| Proprietary LLMs (OpenAI, Anthropic, Google…) | Rendered prompt per model profile; structured-output schema | M1/M2/M4 | Renderer profiles (06 §6) |
| Open-source LLMs (Llama, Qwen, Mistral, gpt-oss…) | Same, plus chat-template awareness; often weaker instruction-following | M1/M2/M4 | VH-3: biggest potential uplift |
| Single-agent systems | Contract with context pointers | M1/M3 | |
| Multi-agent systems | Contract with optional decomposition; per-sub-agent briefs | M2/M6 | Future tier |
| Autonomous agents | Non-interactive mode (no clarification); assumptions flagged; policies section | M2/M3 | Fail-fast on high-stakes ambiguity |
| Coding agents | Project-context recipes; pointers to files and conventions | **M3** (MCP) / M7 | Strongest near-term fit (01 §5) |
| Research agents | Scoped research brief (question, time range, source standards) | M3/M6 | Cognify scopes; the agent researches |
| RAG-based systems | Rewritten retrieval queries plus filters; requirement set | M1/M2 | Query rewriting is proven [K] |
| Workflow engines (n8n, Zapier, Temporal…) | Stateless API; JSON contract | M2 | Deterministic schemas matter |
| Enterprise AI platforms | Identity propagation, audit, tenancy | M2/M5 | Security requirements dominate (10) |
| Custom AI apps | SDK | M1 | |

## 4. What to standardize inside Cognify vs keep provider-specific

| Standardize (provider-neutral core) [H] | Keep provider- or target-specific (adapters) [H] |
|---|---|
| Intent / requirement representation | Prompt text formatting and ordering |
| Contract sections and semantics | Structured-output dialects and tool-call formats |
| Provenance and trust metadata | Caching directives (breakpoints, TTLs) |
| Context-source interface (aligned with MCP resources/tools) | Reasoning-effort knobs vs CoT text |
| Executor capability profile (agentic? tools? context size? interactive?) | Tokenizer-specific budgets |
| Trace / telemetry schema (aligned with OTel GenAI) | Vendor-specific safety settings |
| Policy section (least agency, data handling) | Authentication to specific providers (delegate to gateways) |

## 5. Interoperability risks

| Risk | Note |
|---|---|
| Protocol churn | MCP changed significantly in 2026 (stateless redesign) [V]. Adapters must be isolated and versioned. The MCP deprecation policy (≥1 year support) helps [V]. |
| Lowest-common-denominator contracts | A contract designed for "every" executor may serve none well. Executor profiles mitigate this. |
| Transparent proxy surprises | M4 changes what the user sent. This needs disclosure, opt-out, and the original kept in traces. |
| Cross-boundary identity | Retrieval must run with the *end user's* permissions, not Cognify's service identity (10). MCP's OAuth model helps but needs careful delegation design. |
