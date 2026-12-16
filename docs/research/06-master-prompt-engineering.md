# 06 — Master Prompt Engineering Research

> Phase 1 deliverable 6 · Draft · 2026-12-16 · Evidence tags: see [README §3.2](README.md#32-evidence-tags)

## 1. What still matters in prompt engineering (late 2026)

The brief lists many techniques. The evidence below sorts them into those that still reliably matter, those with fading value, and those that depend on the model.

| Technique | Status | Evidence |
|---|---|---|
| **Clear task and success-criteria specification** | Still matters, and probably matters most | Underspecification causes regressions [V: Yang et al.]. Vendor docs consistently put clarity first [K]. |
| **Relevant context, well placed** | Still matters | Lost in the Middle [K]. Context rot [V]. |
| **Structure / delimiters** (XML tags, markdown sections) separating instructions from data | Still matters, for both quality and security | Vendor guidance [K]. Spotlighting reduces indirect injection [K: Hines et al. 2024, arXiv 2403.14720]. |
| **Output format specification / structured outputs** | Still matters. Constrained decoding is now native on major APIs. | [K] |
| **Few-shot examples** | Task-dependent. Helps format adherence. Can cause "ruts" (copying patterns). | [K: Manus 2025; The Prompt Report, arXiv 2406.06608] |
| **Role prompting** ("You are an expert…") | Weak or mixed evidence of accuracy gains on modern models | [K: The Prompt Report and follow-up studies] |
| **Explicit chain-of-thought** | **Fading** for reasoning models (+2.9 to 3.1%, or −3.3%, at significant time and token cost). Still helps some non-reasoning models. | [V: Wharton GAIL, Jun 2025] |
| **Emotional or incentive phrasing** ("tip $200") | Unreliable | [K: mixed results across studies] |
| **Formatting choices** (separators, casing, ordering) | Can swing results substantially. Model-specific. | [K: Sclar et al., ICLR 2024] |

**Conclusion [H]:** a "master prompt" generator should spend its effort on **specification quality** (task, requirements, constraints, success criteria, output format) and **context curation**. Stylistic "prompt tricks" should be limited to small, **model-specific renderers** that are evaluated per model and easy to update when models change.

## 2. Methodologies investigated (§3.5 of the brief)

| Methodology | Role in Cognify (candidate) | Notes |
|---|---|---|
| Context-aware instruction generation | Core | Driven by 04/05 outputs |
| Dynamic prompt templates | Renderer layer | Template engines (Jinja-style, POML templating) [V: POML]. Templates per task type × model family. |
| Structured instruction compilation | Core concept | Analogy to compilers: front end (intent and context IR), back end (per-model renderer). DSPy signatures are the closest prior art [K]. |
| Role and task specification | Contract fields | Role is weak on its own. Task specification is strong. |
| Requirement decomposition | From 05 | Atomic requirements are easier to verify |
| Execution planning | Optional contract section | Only for executors that benefit. Capable agents may plan better themselves [H]. |
| Constraint injection | Contract field plus renderer placement | Place hard constraints prominently (start and end) [K: Lost in the Middle] |
| Output specification | Contract field → JSON Schema / structured output | Native constrained decoding where available [K] |
| Prompt validation | Pre-flight checks | See §5 |
| Context compression | Applied only to evidence, never to requirements | 2026 studies show compaction drops side constraints [V: arXiv 2608.11242] |
| Model-specific adaptation | Renderer profiles | Formatting sensitivity [K]. Vendor-specific best practices. Cache-friendly ordering. |

## 3. Single master prompt vs. structured execution contract vs. both

The brief asks this explicitly. Here is the comparison.

### Option A: a single master prompt (natural-language text)

| Advantages | Disadvantages |
|---|---|
| Universal: any LLM accepts text | Opaque: hard to validate, diff or audit |
| Simple integration (just replace the prompt) | Model-specific by construction, so neutrality is lost or quality is lost |
| Lets the prompt be optimized end to end | No machine-readable hooks for downstream validation, routing or tooling |
| | Mixes instructions and data, which weakens injection defenses |
| | Hard for agent frameworks to consume selectively (e.g. constraints only) |

### Option B: a structured execution contract only (typed data)

| Advantages | Disadvantages |
|---|---|
| Inspectable, diffable, testable, auditable | Downstream systems must understand the format, which raises adoption friction |
| Model-agnostic | Plain LLM APIs still need a prompt, so someone has to render it |
| Separates instructions, data and provenance, which supports security | Risk of yet another standard (fragmentation) |
| Enables output validation against acceptance criteria | |
| Agent frameworks can map fields to their own constructs | |

### Option C: contract plus rendered prompt(s) (combination)

| Advantages | Disadvantages |
|---|---|
| Canonical, model-agnostic contract **and** ready-to-use prompts | Two artifacts to keep consistent |
| Renderers carry the model-specific tuning that measurably matters [K: Sclar] | Renderer maintenance across model families |
| Callers choose their integration depth: drop-in prompt, or full contract | Needs a renderer-quality evaluation per model |
| Mirrors proven separations: compiler IR / back end; POML content / styling [V] | |

**Preliminary recommendation [H]:** research and prototype **Option C** in a later phase. The contract is the source of truth. Renderers are thin, versioned and evaluated. This is recorded as **proposed decision D-P03** in [16](16-decision-register.md) and is *not approved*.

### Should the contract be a new standard?

**Research view [H]:** not initially. It should be **expressible in existing standards** where possible:
- Output specs as **JSON Schema** (native structured outputs).
- Delivery to agents as an **A2A Message/Task payload** or **MCP tool result / resource** (see 07).
- Rendering into **POML** or plain text/markdown for LLM APIs.
- Possibly expose it as an **Agent Skill**-style package for harnesses.

Standardization can be revisited once there is adoption evidence.

## 4. Contract content (conceptual sections, not a schema)

Building on the intent representation (05 §6):

| Section | Purpose | Notes |
|---|---|---|
| Header | Contract version, request id, tenant, target executor profile, interaction mode | Needed for observability and adapters |
| Original request | Verbatim user input | Fidelity anchor |
| Objective | One-line goal | |
| Requirements / constraints | Atomic, with provenance and priority | Never compressed |
| Assumptions / open questions | Inferred values with rationale and confidence | Overridable |
| Context | Evidence items: content or pointer, source, timestamp, trust level, relevance score | Untrusted items marked as **data, never instructions** |
| Plan (optional) | Suggested decomposition | For executors that want it |
| Output specification | Format, schema, acceptance criteria | Enables validation |
| Policies | Safety, privacy and tool-use limits passed downstream | "Least agency" [V: OWASP agentic] |
| Trace | How it was produced (stages run, models used, costs) | Observability, audit |

## 5. Prompt / contract validation (candidates)

| Check | Type | Purpose |
|---|---|---|
| Schema validation | Deterministic | Contract well-formed |
| Fidelity check (05 §5) | LLM (small) | No fabricated or missing requirements |
| Contradiction check | LLM or rules | Requirements and constraints don't conflict |
| Token budget check | Deterministic | Fits the target model's context and the cost budget |
| Injection screen on context | Classifier + structural | Untrusted content flagged and isolated (10) |
| Sensitive-data scan | Deterministic + classifier | PII or secrets handling per policy |
| Renderer conformance | Deterministic | The rendered prompt contains all must-requirements |
| Post-execution validation (optional) | LLM judge / schema | Output meets acceptance criteria. Closes the loop. |

## 6. Model-specific adaptation: what differs between models (examples)

These are the dimensions renderer profiles would need to capture [K, from vendor documentation; verify per model in Phase 3]:
- Preferred structure (XML-tag conventions vs markdown headings).
- System vs user message placement of instructions.
- Native structured-output and tool-calling formats.
- Reasoning-effort controls (reasoning models) vs explicit CoT (non-reasoning models).
- Prompt-caching mechanics (explicit cache breakpoints vs automatic prefix caching) and minimum cacheable lengths.
- Context window, and degradation behaviour at length.

**[H]:** renderer profiles should be **data, not code** (declarative and versioned), so they can be updated when models change without redeploying core logic.

## 7. Feasibility notes (preliminary)

| Question | Preliminary answer |
|---|---|
| Can we generate a contract per request cheaply? | Probably, using one small-model structured-output call for simple cases. Escalate for complex ones (09). |
| Does a generic contract lose quality vs hand-tuned prompts? | **Unknown.** This is value hypothesis VH-4 and needs testing. |
| Can renderers keep up with model churn? | Only if they are declarative and evaluated automatically. GEPA-style offline tuning per model is a plausible maintenance strategy [V: GEPA]. |
