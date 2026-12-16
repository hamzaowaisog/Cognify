# 01 — Project Vision & Problem Statement

> Phase 1 deliverable 1 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

## 1. Vision (as briefed)

The brief describes Cognify as a provider-neutral middleware that sits between user input and AI execution:

```
Raw Input → Intent Understanding → Context Discovery → Context Intelligence
          → Instruction Engineering → Validated Execution Contract → AI Execution
```

The user should not need prompt-engineering skill. Cognify bridges what people naturally say and what AI systems need.

## 2. Problem-space investigation (§3.1 of the brief)

### 2.1 Why do poorly structured prompts produce unreliable outputs?

The evidence points to four distinct mechanisms. They matter because each one calls for a different remedy.

| Mechanism | Evidence | What fixes it |
|---|---|---|
| **Underspecification.** Essential requirements are missing, so several valid but inconsistent outputs exist. | LLMs guess unstated requirements correctly only ~41% of the time by default. Underspecified prompts are **2× more likely to regress** after a model or prompt change, sometimes losing >20% accuracy. Simply *adding* requirements doesn't reliably help, because constraints compete and instruction-following is limited. [V: Yang et al., "What Prompts Don't Say", arXiv 2505.13360, ACL Findings 2026] | Requirements discovery, then *selective* specification. Not "more text". |
| **Surface sensitivity.** Semantically equal prompts give different results. | Formatting-only changes moved accuracy by up to 76 points on some tasks (LLaMA-2-13B) [K: Sclar et al., ICLR 2024, arXiv 2310.11324]. The effect is smaller but present for frontier models [K: He et al. 2024, "Does Prompt Formatting Have Any Impact on LLM Performance?"]. | Model-specific rendering and evaluation. |
| **Missing context.** The model lacks facts it needs, such as a project's state, the user's prior decisions, or current events. | The core motivation for RAG [K: Lewis et al. 2020, arXiv 2005.11401]. Vendors now frame "context engineering" as the main lever for agents [V: Anthropic, "Effective context engineering for AI agents", Sept 2025]. | Context discovery and retrieval. |
| **Polluted or excessive context.** Irrelevant, distracting or badly placed information. | Accuracy falls when relevant facts sit mid-context [K: Liu et al., "Lost in the Middle", TACL 2024]. Irrelevant context distracts models [K: Shi et al. 2023, arXiv 2302.00093]. Reliability drops with input length even on simple tasks, and faster as distractors increase and query–target similarity falls (18 models, 194k calls) [V: Chroma, "Context Rot", Jul 2025]. Reasoning degrades with input length well below the context limit [K: Levy et al. 2024, arXiv 2402.14848]. | Relevance scoring, compression, ordering. **Less** context, not more. |

**Key insight [H]:** the brief's vision emphasizes *adding* things (context, structure, requirements). Half of the evidence shows that *removing* and *selecting* matters just as much. A Cognify that enriches indiscriminately would make the fourth mechanism worse.

### 2.2 What limits current LLM interaction patterns?

- **One-shot, unstructured requests.** Chat interfaces encourage short, context-free prompts. The model has to guess or ask, and models rarely ask even when they detect ambiguity [V: "Knowing but Not Showing", arXiv 2605.25284, May 2026].
- **Context fragmented across tools.** Project knowledge, conversation history and organizational rules live in different systems. Each agent or harness rebuilds its own context pipeline, so the work is duplicated and inconsistent [H, consistent with the rise of AGENTS.md, Agent Skills and MCP as shared context formats; V].
- **Prompt knowledge is tacit and model-specific.** What works changes with every model generation. For example, explicit CoT prompting brings small gains (+2.9–3.1%) or even losses (−3.3%) on reasoning models [V: Meincke et al., Wharton GAIL "Prompting Science Report 2", Jun 2025].
- **No contract between requester and executor.** There is usually no explicit statement of success criteria, constraints or the expected output, so outputs can't be validated against intent [H].

### 2.3 How much does output quality depend on prompt vs. model vs. context?

**No study has decomposed this cleanly, and the answer depends on the task [H].** The available evidence suggests:

- **Prompt-wording effects are large for weaker models and shrinking for frontier and reasoning models.** The CoT result above and vendor guidance that newer models need less scaffolding [K] point this way. Formatting sensitivity persists, though [K].
- **Context effects stay large wherever the task depends on information outside the model**: private data, recent events, project state. No phrasing can stand in for missing facts [K: RAG literature].
- **Requirement effects are large for open-ended tasks** like writing, design and code, where many outputs are "valid" but only some match intent [V: Yang et al.].
- **Model capability dominates for hard reasoning.** A better prompt can't make a weak model solve problems beyond its ability [K: general benchmark evidence].

**Implication [H]:** Cognify's value is highest when (a) the task needs external or private context, (b) the task is open-ended with implicit requirements, or (c) the request will run on several models, or on weaker or cheaper ones. Value is lowest for well-specified, self-contained requests to frontier models.

### 2.4 What does context engineering already solve?

Context engineering emerged as a named discipline in mid-2025 [V: Anthropic Sept 2025; K: LangChain, Manus blogs, Jun–Jul 2025; V: Mei et al. survey, arXiv 2507.13334, 1,400+ papers]. It now covers:

- **Write / select / compress / isolate** strategies for agent context [K: LangChain "Context Engineering for Agents", 2025].
- Just-in-time retrieval through tools instead of preloading [V: Anthropic 2025].
- Memory layers for conversations (Mem0, Zep, Letta) [V/VR].
- Codebase context engines exposed through MCP (Augment Context Engine MCP, GA Feb 2026; Sourcegraph MCP) [V/VR].
- Shared project-context files (AGENTS.md) and capability packages (Agent Skills, >70 platforms per Anthropic) [V/VR].

**But** context engineering mostly lives *inside* agent harnesses. Each harness implements it its own way. It is mostly aimed at agents, not at the request itself, and it rarely tackles *intent* explicitly. A March 2026 paper argues that context engineering is "necessary but not terminal" and proposes *intent engineering* as a higher layer [V: Vishnyakova, arXiv 2603.09619]. That matches Cognify's thesis closely and is evidence that the gap is recognized in the literature.

### 2.5 Limits of existing prompt-optimization tools

| Category | Examples | Limitation relevant to Cognify |
|---|---|---|
| Offline dataset-driven optimizers | DSPy (MIPROv2, GEPA), TextGrad, OPRO, APE, PromptWizard | Need a dataset and a metric. They optimize a *fixed task's* prompt, not each new, unseen request. Valuable *inside* Cognify (to tune its own internal prompts), not as a replacement. [V: GEPA, ICLR 2026; K: others] |
| Vendor prompt improvers | Anthropic Console prompt improver, OpenAI prompt optimizer | Tied to one platform. Developer-time, not runtime. OpenAI is deprecating its dataset-backed optimizer [V]. |
| Consumer "prompt enhancers" | Browser extensions (e.g. "Prompt Enhancer", PractiqAI) | Shallow rewriting with no project, organization or permission context. No validation. Privacy claims unverified [V/VR]. |
| Research prompt rewriters | BPO (black-box prompt optimization) [K: arXiv 2311.04155]; Microsoft EnhanceMyPrompt (~1.8 s per query) [V]; Microsoft Dynamic Prompt Middleware [V: CHIWORK '25, n=16] | Show the idea is feasible and that users value controls. Narrow scope (one product or a general chat). Little context discovery. |

### 2.6 What remains unsolved

1. **Per-request requirement discovery that keeps intent intact** (no added, no lost requirements) [V: Yang et al. call for "proactive requirements discovery"].
2. **Deciding when to ask versus infer versus retrieve**, calibrated to the cost of error [V: DiscoBench, ClarEval, 2026].
3. **Portable context assembly** across sources, with provenance and permission awareness, that doesn't depend on any single harness [H].
4. **Model-agnostic task specification** with model-specific rendering [H].
5. **Security for the transformation layer itself.** No production-grade structural prompt-injection defense (CaMeL-style) exists yet [V: Sophos 2026].
6. **Evaluation**: measuring whether an enriched request is *better* without a per-task ground truth [H]. See 17, R-02.

### 2.7 Where a generalized middleware adds value (and where it doesn't)

See §5 below.

## 3. Problem statement (proposed)

> AI systems increasingly depend on receiving complete requirements and relevant, trustworthy context. But users naturally give short, underspecified requests, and the knowledge that would complete them is scattered across projects, conversations, documents and the outside world. Today each AI application rebuilds its own context pipeline, prompt know-how is tacit and model-specific, and nothing makes explicit *what the user actually wants* in a form that can be checked. The result is unreliable, inconsistent outputs that regress when models change.
>
> **Cognify's opportunity** is to provide an independent, provider-neutral layer that turns a raw request into a *faithful, explicit and verifiable* specification of intent, enriched with only the context that is relevant, permitted and traceable. It must do this at a cost and latency proportionate to the request, and without becoming a new attack surface.

The qualities named in that statement, *faithful, relevant, permitted, traceable, proportionate, secure*, are proposed as the core quality attributes. They should be evaluated in Phase 2 [H].

## 4. Value hypotheses to test

These are **hypotheses**, not facts. Each needs empirical validation (see 17 §4).

| ID | Hypothesis | How it could be falsified |
|---|---|---|
| VH-1 | Requirement extraction plus explicit specification improves output acceptance on open-ended tasks. | No significant gain over the raw prompt on a held-out task set across at least 3 models. |
| VH-2 | Context assembly improves correctness on tasks that depend on private or project context. | The host system's native retrieval already matches it. |
| VH-3 | The benefit is larger for cheaper or weaker models, so Cognify plus a cheap model can match a frontier model alone for some task classes. | No narrowing of the gap. |
| VH-4 | A model-agnostic contract rendered per model performs as well as hand-tuned per-model prompts. | Clear regression against per-model prompts. |
| VH-5 | Adaptive processing keeps median added latency below a threshold users will accept (to be set; e.g. <500 ms on the bypass path). | The triage overhead itself exceeds the budget. |
| VH-6 | A calibrated clarification policy improves outcomes *net of* user effort. | Users abandon or rate the questions as burdensome. |

## 5. Use-case fit analysis

The use cases below are scored on the drivers from §2.3. These are inputs to Phase 2, not requirements.

### 5.1 Likely to benefit most [H]
| Use case | Why |
|---|---|
| **Coding-agent task briefs** ("add retries to the uploader") | Heavy project context, implicit constraints (conventions, tests), high cost of misreading intent. Partly served already by coding-agent harnesses, so Cognify must interoperate (e.g. as an MCP server) rather than replace them. |
| **Enterprise knowledge tasks** (reports, analyses over internal data) | Needs permission-aware retrieval and provenance. Requirements are often implicit (format, audience, policy). |
| **Multi-model or multi-agent pipelines** | One contract consumed by several executors, which is where provider neutrality pays off. |
| **Delegation to cheaper models** | VH-3: a better spec might let cheaper models succeed. |
| **Research requests** | Need scoping (time range, source quality) and clarification of the question. Deep-research products already do some of this internally. |

### 5.2 Probably not worth the extra layer [H]
| Use case | Why |
|---|---|
| Simple, well-specified, self-contained queries ("convert 5 km to miles") | No missing context. Added latency and cost buy nothing. A bypass path is needed. |
| Latency-critical interactive features (autocomplete, voice turn-taking) | Sub-second budgets leave no room for enrichment. |
| Fixed production pipelines with stable prompts | Offline optimization (DSPy/GEPA) plus evals fits better than per-request enrichment. |
| Creative open play where ambiguity is the point | Adding requirements may reduce output diversity the user wants. |
| Regulated outputs where rewriting creates liability | Any transformation must be auditable. May be acceptable only with strict provenance and user confirmation. |

## 6. Candidate capability map (input to Phase 2, not requirements)

This separates **essential**, **advanced** and **future** candidates, as the brief asks (§4). These are a starting point for Phase 2 discussion. **None is approved.**

| Tier | Candidate capability |
|---|---|
| **Essential candidates** | Input normalization. Intent and task-type classification. Requirement and constraint extraction with fidelity checks. Ambiguity detection with an infer/retrieve/ask policy. Pluggable context retrieval with provenance. Relevance selection and compression. Structured execution-contract output. At least one rendered prompt format. Bypass path for simple requests. Trace or explanation of every transformation. |
| **Advanced candidates** | Model-specific renderers. Conversational and project memory. Permission-aware multi-source retrieval. Semantic caching with verified thresholds. Adaptive model selection for internal steps. Contract validation against downstream output. Offline self-tuning of internal prompts (GEPA-style). |
| **Future possibilities** | Real-world or current-events grounding at scale. Organizational "intent engineering" (goal and trade-off policies). Multi-agent task decomposition. Learned clarification policies. Marketplace of context connectors. |

### Explicit non-goal candidates [H]
- Cognify **does not execute tasks** (it is not an agent framework) and **does not route or proxy model traffic** as a core function (that is a gateway's job, which it could integrate with).
- Cognify **does not replace host-native retrieval** where the host already does it well. It should be able to delegate to it.
- Cognify **does not train foundation models**.
