# Results

Cognify v1 was checked with two model studies on two private projects, described here with made-up names, and with
no-model regression suites that run in CI on a made-up project. The raw study data (prompts, answers, packs) stays
private because it holds those projects' code.

## How a study works

The same 16 tasks are answered in four conditions:

- **lazy:** a short prompt, as people type it, with no context.
- **wide:** the same short prompt plus the top keyword (BM25) chunks from the repo and its PR text, 12,000 tokens.
- **Cognify:** the same short prompt plus Cognify's pack, also 12,000 tokens.
- **expert:** a careful, well-structured prompt with no added context.

Tasks cover replays of real past fixes, follow-up questions, traps (where a plausible answer breaks a project rule),
needles (a fact written down in one place) and code reviews. Each answer comes from a bare `claude -p` with no tools
and no settings, by Claude Haiku, Sonnet and Opus, twice. A blind Opus judge scores each answer against a checklist
fixed before the run; exact facts are checked by code. Scores below are the share of must-have checklist items
passed, in percent. Brackets are 95% intervals from resampling the tasks.

## Study 1: "Ridgeway Traders" (GO)

A NestJS + Next.js business app (orders, invoices, stock), with merged
pull requests, review threads and ADRs. Expert prompts were written by a model after reading the
repo.

| model | lazy | wide | Cognify | expert | Cognify - wide |
|---|---|---|---|---|---|
| Haiku | 16 | 63 | 77 | 75 | +13 [+5, +24] |
| Sonnet | 27 | 71 | 89 | 78 | +18 [+7, +30] |
| Opus | 30 | 75 | 89 | 82 | +13 [+4, +24] |

Cognify's packs held 96% of the facts the tasks needed, wide search 70%. Rule breaks per answer: lazy 0.53 to 0.88,
wide 0.06 to 0.09, Cognify 0.00 to 0.03. Haiku with Cognify scored about like Opus with the expert prompt.

Cognify did best where the answer is a written rule or decision, and worst where the answer is new design work or
careful code reading. Nobody checked the judge by hand in this study, which is a limitation.

## Study 2: "Potluck" (not passed)

A small Next.js + Supabase web app with its rules in the README. Here a person typed both the short and the careful prompts
before seeing any pack, and marked 20 answers by hand to check the judge.

| model | lazy | wide | Cognify | expert | Cognify - wide |
|---|---|---|---|---|---|
| Haiku | 10 | 63 | 66 | 12 | +2 [-5, +9] |
| Sonnet | 8 | 63 | 63 | 12 | +0 [-6, +7] |
| Opus | 11 | 66 | 67 | 13 | +1 [-5, +8] |

The pass bar was +10 points over wide search on two of three models, 90% of needed facts in the packs, and 85%
agreement between the judge and the person. Cognify missed all three: +0 to +2 points, 88% of needed facts (wide
66%), and 54% agreement after the person re-marked the items they differed on. With the person's marks in place of
the judge's, Cognify's lead over wide search was +8, +3 and +5.

What it shows: context is still most of the value (wide and Cognify both beat lazy by about 55 points). On a small
app with its rules in the README, plain keyword search already reaches the rules, so the graph adds little. Cognify
had fewer rule breaks than wide on Sonnet and Opus. The careful prompts scored like the short ones because they were
well structured but carried no project facts.

## Regression suites

`cognify eval` re-measures, with no model calls, the needed facts in each pack, the files a real fix touched, diff
hunks covered, the code that answers a request, recorded notes reaching the right packs, the hook's skip on general
prompts, that an updated graph equals a fresh build, and a fingerprint of exactly what each pack holds. A suite passes
only when every number matches its frozen baseline. CI runs the suites in `tests/demo/`, `tests/demo-code/` and
`tests/demo-notes/` on the made-up Shelfwise repo.

## What would help next

Results from more projects, especially larger ones with long PR histories, and from real daily use. If you try
Cognify, an issue saying where its pack helped or missed is the most useful feedback.
