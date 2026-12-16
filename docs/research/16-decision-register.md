# 16 — Technical Decision Register

> Living document · Started 2026-12-16 (Phase 1)
> **Status values:** `Accepted (process)` = a working rule for the research process, adopted for this phase. `Proposed` = a research recommendation awaiting review. **Not approved.** `Open` = undecided; research is ongoing. `Rejected` / `Superseded` = kept for history.
>
> Under the phase-gate policy, **no product, technical or architectural decision is approved in Phase 1.** Each `Proposed` entry needs explicit approval at the right phase gate.

## 1. Process decisions (Phase 1)

| ID | Decision | Status | Rationale | Revisit if |
|---|---|---|---|---|
| D-A01 | Phase 1 delivers research deliverables 1–7, 9, 10, 16, 17. Deliverables 8, 11–15 and 18 are deferred to their phases, with research inputs provided. | Accepted (process); **needs reviewer confirmation** (OQ-01) | The brief's §10 phase gate puts product definition, feasibility, architecture and roadmap in later phases. §11 forbids premature decisions. | Reviewers ask for drafts now |
| D-A02 | Research docs live in the repository under `docs/research/` as Markdown | Accepted (process) | Version-controlled, reviewable, a reference for later phases (brief §8) | Team prefers another doc system |
| D-A03 | Every important claim carries an evidence tag ([V]/[K]/[VR]/[H]) | Accepted (process) | Brief §7: record sources and separate facts from opinions | — |
| D-A04 | Vendor-reported benchmarks are labelled [VR] and not used as decision evidence without independent replication | Accepted (process) | Disputed benchmarks observed in memory layers and routers [V] | — |
| D-A05 | No implementation code, schemas, APIs or infrastructure configuration in Phase 1 | Accepted (process) | Brief §11 | — |

## 2. Proposed product and technical directions (awaiting review)

| ID | Proposal | Status | Evidence / rationale | Alternatives considered | Phase to decide |
|---|---|---|---|---|---|
| D-P01 | Position Cognify on **requirements and context quality**, not phrasing tricks | Proposed | Phrasing gains are fading on reasoning models [V: Wharton 2025]. Underspecification and context dominate [V: Yang et al.; Chroma]. | "Prompt beautifier" positioning (weak moat, absorbed by vendors) | 2 |
| D-P02 | **Intent fidelity** (no omission, no fabrication, no distortion) is a first-class, measured quality attribute | Proposed | The brief requires no unsupported requirements (§3.4). Rewriting risks drift [H]. | Implicit trust in the rewriter | 2 |
| D-P03 | Output = **canonical structured execution contract + per-target rendered prompts** (Option C) | Proposed | 06 §3 trade-off analysis. Precedents: POML's content/styling split [V], compiler IR / back end [K]. | A: prompt only. B: contract only. | 2 (scope), 4 (design) |
| D-P04 | **Adaptive tiered processing** with a bypass path; rule-based tiering first, learned routing only with evidence | Proposed | Latency reference ~1.8 s [V]. LLMRouterBench caution [V]. | Fixed full pipeline; learned router from day one | 3 |
| D-P05 | Context strategy: **hybrid retrieve-or-delegate**, based on the executor capability profile | **Open** | 04 §5 | Always retrieve; always delegate | 2/4 |
| D-P06 | Integration surfaces: core **library + service**; **MCP server** as the first ecosystem surface; OpenAI-compatible proxy opt-in only, with transparency | **Open** | 07 §2. MCP reach and maturity [V]. Proxy-mode drift risk [H]. | Proxy-first (zero-code, but opaque) | 2 |
| D-P07 | **Do not invent protocols.** Use MCP, A2A, JSON Schema, OTel GenAI, Agent Skills / AGENTS.md. | Proposed | 07 §1. Standards consolidated under LF/AAIF [V]. | Custom Cognify protocol | 2 |
| D-P08 | **Integrate, don't build** retrieval infrastructure, memory, gateways and internal prompt optimizers | Proposed | 03 §11. Mature ecosystems; avoids reinvention (brief §3.2). | Build in-house | 3 |
| D-P09 | Security principle: **intent only from trusted channels**; retrieved content supplies evidence, not instructions; provenance on all context | Proposed | CaMeL [V]. PoisonedRAG [V]. OWASP ASI01 [V]. | Detection-only filtering (insufficient [V]) | 2 (requirement), 4 (design) |
| D-P10 | **Explicit infer / retrieve / ask policy**, driven by cost of error; interaction mode declared by the caller | Proposed | 05 §3–4. 2026 clarification benchmarks [V]. | Always ask; never ask; delegate to the downstream model | 2 |
| D-P11 | Semantic caching only for **sub-results**, tenant-scoped, with bounded error (vCache-style), not whole contracts | Proposed | vCache [V]; false-positive evidence [V] | Whole-contract semantic cache | 3 |
| D-P12 | Compression never applies to requirements and constraints; only to evidence, with retention checks | Proposed | Compaction drops side constraints [V: arXiv 2608.11242] | Uniform compression | 3 |
| D-P13 | Run a **value-validation study** before Phase 2 product definition is finalized | Proposed (needs approval as a research spike) | Core value hypotheses (01 §4) are untested. This is the largest risk (R-01). | Proceed on assumption | Gate 1 → 2 |

## 3. Change log

| Date | Change |
|---|---|
| 2026-12-16 | Register created with D-A01–A05 and D-P01–P13 |
