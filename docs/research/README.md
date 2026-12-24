# Cognify — Phase 1: Research & Discovery

> **Status:** Phase 1 (Research & Discovery). Draft for review.
> **Date:** 2026-12-16
> **Approval state:** Nothing in this folder is an approved product, technical or architectural decision. Under the phase-gate policy, approving Phase 1 does **not** authorize Phase 2.

## 1. Purpose

This folder holds the Phase 1 research for Cognify, a proposed provider-neutral middleware. Cognify would turn raw user instructions into context-enriched, validated, execution-ready instructions for downstream AI systems.

The aim is to understand the problem, the landscape, the methods and the limits **before** defining the product or its architecture.

## 2. Deliverables in this phase

The brief lists 18 deliverables. Some of them (PRD, requirements, architecture, roadmap) belong to later phases under its own phase-gate policy (§10). Writing them now would mean "prematurely finalizing" decisions, which the brief forbids. So this phase delivers the research-type documents. The later ones get **research inputs** here, but no decisions.

| # | Deliverable | Phase | Status | File |
|---|---|---|---|---|
| 1 | Project Vision & Problem Statement | 1 | Draft | [01-vision-and-problem-statement.md](01-vision-and-problem-statement.md) |
| 2 | Industry & Competitive Analysis | 1 | Draft | [02-industry-and-competitive-analysis.md](02-industry-and-competitive-analysis.md) |
| 3 | Existing Solutions & Technology Landscape | 1 | Draft | [03-technology-landscape.md](03-technology-landscape.md) |
| 4 | Context Engineering Research Report | 1 | Draft | [04-context-engineering.md](04-context-engineering.md) |
| 5 | Intent Understanding Research Report | 1 | Draft | [05-intent-understanding.md](05-intent-understanding.md) |
| 6 | Master Prompt Engineering Research | 1 | Draft | [06-master-prompt-engineering.md](06-master-prompt-engineering.md) |
| 7 | Universal Interoperability Research | 1 | Draft | [07-universal-interoperability.md](07-universal-interoperability.md) |
| 8 | Technical Feasibility Assessment | 3 | **Deferred.** Preliminary feasibility notes are in 04–10 | — |
| 9 | Performance & Cost Analysis (incl. §3.7 processing strategies) | 1 | Draft | [09-processing-performance-and-cost.md](09-processing-performance-and-cost.md) |
| 10 | Security & Reliability Assessment | 1 | Draft | [10-security-and-reliability.md](10-security-and-reliability.md) |
| 11 | Product Requirements Document | 2 | **Deferred.** Candidate capabilities in 01 §6 | — |
| 12 | Functional & Non-Functional Requirements | 2 | **Deferred.** Candidate NFRs in 09/10 | — |
| 13 | Use Case & Workflow Documentation | 2 | **Deferred.** Use-case fit analysis in 01 §5 | — |
| 14 | Architecture Alternatives & Trade-offs | 4 | **Deferred.** Architectural *forces* in 16 | — |
| 15 | Recommended High-Level Architecture | 4 | **Deferred** | — |
| 16 | Technical Decision Register | all | Started | [16-decision-register.md](16-decision-register.md) |
| 17 | Risks, Limitations & Open Questions | all | Started | [17-risks-limitations-open-questions.md](17-risks-limitations-open-questions.md) |
| 18 | Phased Development Roadmap | 5 | **Deferred.** Proposed next research steps in 17 §4 | — |

A full bibliography is in [SOURCES.md](SOURCES.md).

**Reviewer decision needed:** confirm this reading of the phase gate. If reviewers want draft versions of deliverables 11–15 and 18 inside Phase 1, that changes the scope (see open question OQ-01).

## 3. Methodology

### 3.1 Source priority
This follows the brief's §7: official docs, then original papers, framework docs, reputable engineering publications, OSS repositories, case studies, and community discussion.

### 3.2 Evidence tags
Every important claim carries one tag:

| Tag | Meaning |
|---|---|
| **[V]** | **Verified** this session (2026-12-16) by web search against a primary or reputable source. |
| **[K]** | **Known** from established literature in the researcher's training knowledge (up to mid-2026). Not re-checked this session. Usually a well-cited paper or official doc. |
| **[VR]** | **Vendor-reported.** The figure or claim comes from a party with a commercial interest and has no independent replication. |
| **[H]** | **Hypothesis or opinion** of this research team. To be tested, not relied on. |

### 3.3 Limits of this research pass
- **Time-boxed desk research.** Searches returned snippets and abstracts, not full texts. Numbers from papers are quoted as their authors report them.
- **No experiments yet.** Cognify's core value claim, that enrichment improves downstream outcomes enough to justify its cost, has **not** been tested empirically. This is the largest open risk. See 17, R-01.
- **Fast-moving field.** Several sources are less than 12 months old. Prices, versions and adoption figures change monthly. Each one carries a date.
- **Vendor bias.** Many comparisons (gateways, memory layers, context engines) come from vendor blogs. They are tagged [VR] and given little weight.

## 4. Executive summary of findings

1. **The problem is real, but narrower than "bad prompts".** Underspecified prompts are measurably fragile: they are about 2× more likely to regress when the model or prompt changes [V: Yang et al., ACL Findings 2026]. Models are highly sensitive to surface formatting [K: Sclar et al., ICLR 2024]. Performance degrades as context grows and fills with distractors [V: Chroma "Context Rot", 2025]. At the same time, frontier and reasoning models increasingly absorb generic prompt-engineering tricks. Explicit chain-of-thought prompting now adds little for reasoning models [V: Wharton GAIL, 2025]. **Implication [H]:** Cognify's lasting value lies in *requirements and context*, meaning what the model is told and given. It does not lie in *phrasing*, meaning how the instruction is worded.

2. **No direct competitor fills the exact niche, but every edge is crowded.** Gateways handle routing and caching. Context engines handle code retrieval. Memory layers handle conversation history. Offline prompt optimizers (DSPy/GEPA) tune fixed pipelines from datasets. Consumer "prompt enhancers" do shallow per-request rewriting. Vendor tools are tied to one provider. Agent harnesses (coding agents, Deep Research) do context assembly internally. **The open space [H]:** an online, per-request, provider-neutral *request compiler*. It would combine intent and requirements extraction, context assembly with provenance, and a validated execution contract, and be embeddable through existing standards (MCP, OpenAI-compatible APIs).

3. **Rewriting introduces a new failure mode: intent drift.** Any enrichment layer can add requirements the user never stated, or drop ones they did. Fidelity to the original intent has to be a first-class, measurable property. **[H]:** the original input should always travel verbatim alongside any enrichment.

4. **Clarification is a policy problem, not a capability problem.** Models often *recognize* ambiguity but default to answering. Retrieved context makes them *less* likely to ask [V: arXiv 2605.25284, 2026]. Too many questions impose a real cognitive cost [V: ClarEval, 2026]. Cognify needs an explicit **infer / retrieve / ask** policy, weighted by the cost of being wrong.

5. **Output format: recommend researching a "contract + renderers" approach [H].** The canonical output would be a structured, inspectable execution contract that is independent of any model. Target-specific prompts would be *rendered* from it by adapters. This keeps provider neutrality without giving up the model-specific prompt optimizations that measurably matter.

6. **Do not invent protocols.** MCP (spec 2026-07-28, now stateless, under the Linux Foundation's AAIF) [V], A2A v1.0 [V], Agent Skills / AGENTS.md [V], OpenAI-compatible chat APIs [K], and OpenTelemetry GenAI conventions [K] already cover transport, discovery, context packaging and observability. Cognify should *consume and expose* these standards, not compete with them.

7. **Processing must be adaptive, or the economics fail.** A fixed multi-stage LLM pipeline on every request would add seconds of latency. A comparable query-enhancement system reports about 1.8 s [V: Microsoft EnhanceMyPrompt, CIKM 2025]. It would also add cost that trivial requests can't justify. **[H]:** use a tiered pipeline: deterministic triage, then a small-model classifier, then escalation only for complex or ambiguous requests, plus a pass-through bypass. Routing research warns that learned routers often fail to beat simple baselines [V: LLMRouterBench, 2026]. Start simple.

8. **Cognify concentrates security risk.** A layer that reads untrusted context *and writes the instructions* the downstream model will follow is a prime prompt-injection and context-poisoning target. Five poisoned documents can steer RAG answers about 90% of the time [V: PoisonedRAG, USENIX Sec 2025]. Retrieved content must never become instructions. The design needs provenance on every context item, permission-aware retrieval under the *caller's* identity, and structural defenses (CaMeL / design patterns) rather than detection alone [V].

9. **The decisive next step is empirical, not architectural.** Before Phase 2, we recommend a bounded **value-validation study**: does enrichment measurably improve outcomes, on which task types, across which models, and at what cost? See 17 §4. This would be a research spike, not product code, and would itself need approval.
