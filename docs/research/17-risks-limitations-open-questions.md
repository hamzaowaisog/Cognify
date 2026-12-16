# 17 — Risks, Limitations & Open Questions

> Living document · Started 2026-12-16 (Phase 1)

## 1. Risk register

Likelihood (L) and impact (I) use the scale H / M / L. These are research-team judgements [H].

| ID | Risk | L | I | Evidence | Mitigation direction |
|---|---|---|---|---|---|
| **R-01** | **Core value unproven.** Enrichment may not improve outcomes enough to justify its latency and cost, especially on frontier models. | M | **H** | Phrasing gains are shrinking [V: Wharton]; no direct study of per-request enrichment uplift across models | Value-validation study (§4) before committing to product scope |
| **R-02** | **Evaluation difficulty.** No ground truth for "better request"; LLM judges are biased | H | H | Judge distortion of routing headroom [V: arXiv 2605.07395]; disputed vendor benchmarks [V] | Design the evaluation methodology first: task suites with verifiable outcomes, human review samples, multiple judges |
| R-03 | **Absorption** by model vendors and agent harnesses | H | H | Vendor prompt tools [V]; native context engineering in harnesses [V: Anthropic] | Neutrality, org context, audit and security as differentiators; ship *inside* harnesses through MCP and Skills |
| R-04 | **Intent drift / over-specification** degrades outputs | M | H | Competing constraints hurt instruction-following [V: Yang et al.] | Fidelity checks, assumption labelling, minimal specification |
| R-05 | **Security**: Cognify becomes an injection and poisoning amplifier | M | **H** | PoisonedRAG [V]; OWASP ASI01 [V]; no production structural defenses [V] | D-P09 principles; security review at each phase |
| R-06 | **Latency** unacceptable for interactive use | M | M | ~1.8 s reference [V] | Tiering and bypass (D-P04); speculative execution |
| R-07 | **Model and protocol churn** breaks renderers and adapters | H | M | MCP stateless redesign in 2026 [V]; formatting sensitivity [K] | Declarative renderer profiles; versioned adapters; automated regression |
| R-08 | **Privacy / compliance**: Cognify concentrates sensitive context | M | H | — | Redaction, residency options, retention controls, permission-aware retrieval |
| R-09 | **Scope creep** into agent framework, gateway or RAG platform | H | M | The brief's broad vision lists many areas | Explicit non-goals (01 §6); "integrate, don't build" (D-P08) |
| R-10 | **Clarification fatigue** | M | M | ClarEval cognitive tax [V] | Cost-of-error policy, batching, defaults |
| R-11 | **Research staleness**: the field moves monthly | H | L–M | Many sources < 12 months old | Date-stamp findings; re-verify before each phase gate |
| R-12 | **Unclear target user** leads to an unfocused product | M | H | Not resolved by desk research | Primary user research in Phase 2 (OQ-02) |

## 2. Known limitations of this research

1. Desk research only. Snippet- and abstract-level reading for many sources. No experiments.
2. Claims tagged [K] were not re-verified this session. They are mostly well-established papers.
3. No primary market research (interviews, surveys, design partners).
4. No multilingual or cross-cultural analysis of intent extraction.
5. Pricing and adoption figures are dated snapshots, often from secondary sources.
6. Coverage of non-English and regional providers (and of some open-source ecosystems) is thin.

## 3. Open questions

| ID | Question | Why it matters | How to resolve | Owner / phase |
|---|---|---|---|---|
| **OQ-01** | Do reviewers accept the phase-gate reading (D-A01), or do they want draft PRD and architecture docs in Phase 1? | Scope of this phase | Reviewer decision | Stakeholders · now |
| **OQ-02** | Who is the primary user: app developers, platform/AI-infra teams, agent-harness builders, or end users? | Drives integration mode, UX, pricing, everything | User interviews, design partners | Phase 2 |
| OQ-03 | Interactive (can ask) vs non-interactive (API/agent) as the primary mode? | Clarification policy design | Follows from OQ-02 | Phase 2 |
| OQ-04 | Hosted service, self-hosted, or both? On-prem / data-residency needs? | Security, cost, architecture | User research | Phase 2 |
| OQ-05 | Acceptable latency and cost overhead per use case? | NFR targets (09 §6) | User research plus value study | Phase 2 |
| OQ-06 | Which task classes go into the value-validation study? | Study design | Proposed: coding briefs, enterprise knowledge tasks, research scoping, RAG query rewriting | Before study |
| OQ-07 | How do we calibrate "confidence of inference" for the ask/infer decision? | 05 §4 policy | Literature plus experiments | Phase 3 |
| OQ-08 | How are trust tiers for context sources defined, and which tiers may contribute requirements? | Security vs usefulness (10 §6) | Threat modelling plus user input | Phase 2/4 |
| OQ-09 | Context recipes: hand-authored, generated, or learned? Who maintains them? | Extensibility model | Prototype comparison | Phase 3 |
| OQ-10 | Should the execution contract become a published open spec (e.g. via AAIF) eventually? | Ecosystem strategy | Revisit after adoption evidence | Later |
| OQ-11 | Multilingual intent extraction quality? | Market reach | Targeted research | Phase 2/3 |
| OQ-12 | Does Cognify validate downstream *outputs* against acceptance criteria (closing the loop), or only prepare inputs? | Scope; big value lever, but scope creep | Product discussion | Phase 2 |
| OQ-13 | Licensing model (open-source core vs proprietary)? | Adoption in a standards-driven ecosystem | Business decision | Phase 2 |

## 4. Recommended next steps (proposed; each needs approval)

1. **Review this Phase 1 package.** Confirm or adjust OQ-01 and the proposed directions D-P01–P13.
2. **Approve a bounded value-validation study (D-P13)** as a *research spike*. This is disposable experiment code, not product code. It would:
   - pick 3–4 task classes (OQ-06) with verifiable outcomes;
   - compare raw request vs. requirement-extracted vs. requirement + context-enriched, across ≥3 models (frontier, mid, open-source);
   - measure success rate, intent fidelity, added latency and added cost;
   - test VH-1 to VH-4 from 01 §4.
3. **Primary user research** for OQ-02 to OQ-05 (5–10 interviews with potential users from each candidate segment).
4. **Design the evaluation methodology** (R-02) before any product work, since everything else depends on being able to measure "better".
5. Only then: **Phase 2 (Product Definition)**, which produces deliverables 11–13 using the evidence above.
