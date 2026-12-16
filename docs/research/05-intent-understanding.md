# 05 — Intent Understanding & Requirement Extraction Research Report

> Phase 1 deliverable 5 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

## 1. Goal

Determine the actual objective behind a natural-language request, and extract its explicit and implicit requirements, **without introducing unsupported requirements** (brief §3.4).

That last clause defines the central quality property, which we call **intent fidelity** [H]:
- **No omission:** every requirement the user stated is preserved.
- **No fabrication:** every added requirement is either (a) explicitly marked as an *assumption* with a rationale, or (b) backed by retrieved context with provenance.
- **No distortion:** the meaning of stated requirements isn't changed by paraphrase.

## 2. Sub-capabilities and evidence

| Sub-capability | What it means | State of the art / evidence | Feasibility notes [H] |
|---|---|---|---|
| **Intent classification** | Task type (code, write, analyse, research, transform, chat…) and domain | Mature. Small LLMs or fine-tuned classifiers do this cheaply. Embedding classifiers work for a fixed taxonomy [K]. | High. Taxonomy design is the hard part. Keep it small and extensible. |
| **Semantic understanding** | What the request *means* (entities, actions, objects, scope) | LLMs are strong here. Coreference to conversation history is a known weak point [K]. | High with a context link (04 §D). |
| **Requirement extraction** | Turn the request into atomic, checkable requirements | Requirements-aware prompt optimization gives +4.8% over baselines [V: Yang et al. 2025/2026]. Instruction decomposition benchmarks such as IFEval show models handle atomic constraints well but fail at combinations [K: arXiv 2311.07911]. | Medium–High. Output should be a list of atomic items with source spans. |
| **Implicit requirement identification** | What any competent executor would assume (e.g. "write code" implies "it compiles and follows repo style") | LLMs guess unstated requirements correctly ~41% of the time by default, and fragilely [V: Yang et al.]. Task-specific guidelines boost downstream performance 15–82% on average in one 2026 study [V: arXiv 2607.14105]. | **The highest-value and highest-risk area.** Implicit requirements should come from *context* (repo conventions, org policies, prior decisions) where possible, not from model priors alone. |
| **Ambiguity detection** | Several plausible interpretations exist | Models *can* detect ambiguity when asked but default to answering in QA. Retrieved context makes them *less* likely to ask [V: arXiv 2605.25284]. CLAMBER: models ask poor clarifying questions and misjudge their knowledge boundaries [V: arXiv 2405.12063]. AmbigQA formalized multiple interpretations [K: arXiv 2004.10645]. | Medium. Use an *explicit* ambiguity-detection step separate from answering. Don't rely on the downstream model to ask. |
| **Constraint identification** | Hard limits: format, length, technology, budget, deadline, policy | Mature for explicit constraints. Implicit ones come from context. | High (explicit) / Medium (implicit) |
| **Dependency discovery** | What must exist or happen first (data, access, prior steps) | Planning literature, ReAct / plan-and-execute [K] | Medium. Often needs project context. |
| **Missing-information detection** | Slots a task needs that are absent | Slot filling (classic dialogue systems) plus task recipes (04 §E). QuestBench frames this as finding the minimal necessary question [V: arXiv 2503.22674]. | Medium–High with recipes, lower for open-ended tasks |
| **Goal decomposition** | Break a goal into sub-goals | Mature in agent frameworks (planner agents) [K] | High. But decomposition should be *optional* in the contract to avoid over-constraining capable executors. |
| **Expected outcome identification** | What "done" looks like: deliverable type, format, acceptance criteria | Rarely explicit in user requests. Key to validating output [H]. | Medium. Often worth asking about if high-stakes and unclear. |

## 3. Inference vs. retrieval vs. clarification: evidence

| Finding | Source |
|---|---|
| Ambiguity detection and effective clarification are **distinct capabilities**. Searching repeatedly instead of asking often performs **worse than a direct guess**. | [V: DiscoBench, arXiv 2606.27669, Jun 2026] |
| Excessive or fragmented questioning imposes a "cognitive tax". Over-asking is a cost. | [V: ClarEval, arXiv 2603.00187, 2026] |
| Multi-turn clarification behaviour varies by user persona. When to ask versus answer is the key decision. | [V: ClarifyMT-Bench, arXiv 2512.21120] |
| Models seldom ask spontaneously even when they recognize ambiguity | [V: arXiv 2605.25284] |
| Users value controls to steer enhancement (dynamic refinement controls beat a static list, n=16) | [V: Microsoft Dynamic Prompt Middleware, CHIWORK '25] |
| Editable enhanced prompts with placeholders were deployed in Copilot (EnhanceMyPrompt) | [V: CIKM 2025] |

## 4. Proposed decision policy: infer, retrieve or ask (hypothesis)

The research points to a policy driven by **expected cost**, not by ambiguity alone [H]:

```
For each missing or ambiguous element e:
  p_infer   = confidence that the inferred value is right (from model + context)
  C_wrong   = cost if wrong (task stakes × reversibility × downstream cost)
  C_ask     = user-effort cost of asking (interaction mode, prior questions asked)
  C_fetch   = latency/cost of retrieval; p_fetch = chance retrieval resolves it

  if a retrievable source likely holds e and C_fetch is small → RETRIEVE
  elif (1 − p_infer) × C_wrong  >  C_ask                    → ASK (batch questions)
  else                                                      → INFER, record as an explicit ASSUMPTION
```

Supporting principles:
1. **Batch questions.** Ask once, with the minimum set of high-value questions (QuestBench, ClarEval).
2. **Offer defaults.** Every question carries a proposed default, so "just go" is always possible (EnhanceMyPrompt's placeholder pattern).
3. **Assumptions are first-class.** Inferred values go in an `assumptions` section of the contract, so the executor and the user can see them, override them, and audit them.
4. **Interaction mode matters.** In non-interactive mode (API, batch, autonomous agent) Cognify can't ask. It must infer and flag, or fail fast if `C_wrong` is too high. The mode should be declared by the caller.
5. **Never let retrieved text decide intent alone.** Retrieved content can *inform* intent but must not *override* what the user explicitly said (see 10 on injection). This also counters the finding that retrieval suppresses asking.

Calibration of `p_infer` is itself an open problem. LLM self-reported confidence is poorly calibrated [K]. Candidates include sampling agreement (self-consistency), verbalized confidence checked against held-out data, and learned estimators. See OQ-07.

## 5. Preserving intent: fidelity mechanisms (candidates)

| Mechanism | Description | Cost | Evidence status |
|---|---|---|---|
| **Verbatim pass-through** | The original request always travels in the contract, unmodified | ~0 | Design principle [H] |
| **Source-span linking** | Each extracted requirement cites the span of the user's text, or the context item, it came from | Low | Common in extraction work [K]. Not evaluated for this use. |
| **Round-trip check** | A separate model call compares requirements with the original: anything unsupported? anything missing? | One small-model call | Analogous to faithfulness checks in summarization [K] |
| **Assumption labelling** | Unsupported but useful additions are labelled `assumption` with a rationale | ~0 | Design principle [H] |
| **User review (interactive)** | Show the enriched request and let the user edit it | User time | Supported by EnhanceMyPrompt and Dynamic Prompt Middleware [V] |
| **Regression tests** | A fixed suite of requests with gold requirement sets | Dev-time | Needed to measure fidelity [H] |

## 6. Candidate intermediate representation (research sketch, not a schema)

To make intent explicit and checkable, the research suggests a structured representation with these **conceptual** fields. This is a sketch to support Phase 2 discussion, not a data model.

- `original_request`: verbatim
- `task`: type, domain, one-line objective
- `requirements[]`: each with id, text, kind (explicit / implicit / derived), source (user span / context item id), priority (must / should)
- `constraints[]`: hard limits, same provenance fields
- `assumptions[]`: inferred values, rationale, confidence, overridable
- `open_questions[]`: unresolved ambiguities and their proposed defaults
- `expected_outcome`: deliverable type, format, acceptance criteria
- `dependencies[]`, `sub_goals[]` (optional)

See 06 for how this relates to the execution contract.

## 7. Risks specific to intent understanding

| Risk | Description |
|---|---|
| Over-specification | Cognify adds so many requirements that the downstream model's instruction-following degrades (competing constraints) [V: Yang et al.]. |
| Paternalism | Cognify "corrects" the user's intent toward what it thinks is better. |
| Taxonomy brittleness | Fixed intent taxonomies fail on novel tasks. A fallback "general" path is needed. |
| Ambiguity false positives | Asking about things that don't matter erodes trust and speed. |
| Language and cultural variation | Extraction quality may vary across languages and domains. Not researched in this pass. See OQ-11. |
