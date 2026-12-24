# Cognify

Cognify gives a prompt the project context it needs before Claude sees it: past decisions from pull requests and
review threads, the project's rules and conventions, recorded notes, the code that answers the request, and a map of
related files. Even a short, lazy prompt then gets an answer that fits the project.

It reads your repo's git history and PR text, builds a small knowledge graph per commit (no database, no model calls,
nothing sent anywhere by Cognify itself), and plugs into [Claude Code](https://claude.com/claude-code) as an MCP server (the
default) or as a prompt hook.

> **Status: v1.0.0, early.** Cognify works with Claude Code only for now, and has been measured on two projects (see
> [Results](#results)). It is released so that real use can show where it helps and where it doesn't. Issues and
> pull requests are welcome.

## Install

Cognify needs Python 3.10 or later, git, and Claude Code. The GitHub CLI (`gh`) is optional; with it, Cognify also
reads your pull requests and review threads.

```
uv tool install git+https://github.com/hamzaowaisog/cognify@v1.0.0
# or
pipx install git+https://github.com/hamzaowaisog/cognify@v1.0.0
```

See [docs/INSTALL.md](docs/INSTALL.md) for installing from a clone, upgrading and removing it.

## Quick start

In the project you work on:

```
cognify init           # builds the graph for the last commit and fetches PR text with gh (a few seconds)
cognify status         # what Cognify found: languages, modules, schema, rules, decisions
cognify pack "how is the loan limit checked when a book is borrowed?"   # the pack a prompt would get
cognify install        # adds Cognify to Claude Code as an MCP server, for this project only
cognify doctor         # checks the setup and says what to fix
```

Then use Claude Code as usual. With the MCP server, Claude calls Cognify's `project_context` tool when a prompt is
about the project. `cognify install --hook` puts in a prompt hook instead, which adds a pack to every project prompt
and skips general ones. Only one of the two is on at a time; `cognify switch` swaps them and `cognify uninstall`
leaves Claude Code's settings exactly as they were.

## What goes into a pack

- **Rules:** `CLAUDE.md`-style rule files that Claude Code doesn't load itself (`AGENTS.md`, `docs/conventions.md`,
  `CONTRIBUTING.md`, design and style guides, README sections headed rules or conventions).
- **Decisions:** ADRs, merged pull requests and their review threads, and notes you record with `cognify note`
  (kept in your repo's `.cognify/notes.md`, newest replacing older ones).
- **Code:** whole functions, classes and methods that answer the request, following the call path from controller to
  service to helper, plus routes and role checks for "who can..." questions.
- **A file map** of related files that didn't fit as code.

Each pack fits Claude Code's limits: about 2,000 tokens for the hook, 6,000 for the MCP server.

## Commands

| command | what it does |
|---|---|
| `cognify init` | builds the graph for the last commit and fetches PR text with `gh` |
| `cognify pack "prompt"` | prints the pack a prompt would get, and whether the hook would skip it |
| `cognify install [--hook]` | adds the MCP server (default) or the prompt hook for this project |
| `cognify switch` | swaps the MCP server and the hook |
| `cognify uninstall` | removes whichever is installed, leaving Claude Code's settings as before |
| `cognify doctor` | checks Python, Claude Code, the integration, the graph, PR text and notes |
| `cognify note [--decision] [--about A,B] [--replaces ID] "text"` | records a decision or note in `.cognify/notes.md` |
| `cognify status` | the project profile Cognify found and which integration is on |
| `cognify log` | what Cognify added, prompt by prompt |
| `cognify eval SUITE --repo PATH` | no-model regression checks against a suite's frozen numbers |
| `cognify study ...` | a model study comparing Cognify's packs with plain wide search ([docs/study.md](docs/study.md)) |

Every command takes `--repo PATH` (default: the current folder).

## How Cognify reads a project

At each commit Cognify works out a project profile from the file list and a few small files, so it works on a NestJS
and Next.js monorepo, a single Next.js app with Supabase, or a Python package without setup. It finds languages
(TypeScript, Python), workspaces (npm, pnpm, Python), modules (feature folders, Next.js routes, a name shared across
layers), schema (Prisma or SQL migrations, including money fields), rules and decisions.

A `.cognify.toml` at the repo's root corrects what it found. Every key is optional:

```toml
languages = ["typescript", "python"]
include   = ["scripts/*.ts"]             # files to read that would be left out
exclude   = ["src/generated/", "*.gen.ts"]
rules     = ["docs/style.md"]            # files to treat as rules
decisions = ["docs/rfcs/"]               # files to treat as decisions
always    = ["docs/style.md"]            # rule files to put in every pack
schema    = ["db/schema.sql"]

[modules]
billing = ["src/pay/", "src/invoices/"]
```

Environment files, keys and credentials are never read, even when listed.

## Where Cognify keeps things

The graph, PR text and a trace log live in `~/.cache/cognify/`, readable by you only. Cognify writes into your repo
only when you ask: `.cognify/notes.md` when you record a note, and hook entries in the git-ignored
`.claude/settings.local.json` when you choose the hook. Cognify sends nothing anywhere itself; its only network call is `gh`
fetching your own pull requests. The packs go to Claude as part of your prompt, like any other context.

## Results

Cognify was built in milestones, and checked with blind model studies along the way. In each study the same prompts
were answered four ways (the short prompt alone, with wide keyword search over the repo, with Cognify's pack, and a
careful expert prompt alone) by Claude Haiku, Sonnet and Opus, and a blind Opus judge scored each answer against a
checklist. The two projects were private, so they are described here with made-up names.

| study | project | lazy | wide search | Cognify | expert prompt |
|---|---|---|---|---|---|
| 1 | "Ridgeway Traders", a NestJS + Next.js trading app (Sonnet) | 27 | 71 | **89** | 78 |
| 2 | "Potluck", a small Next.js + Supabase web app (Sonnet) | 8 | 63 | 63 | 12 |

Share of must-have checklist items passed (%). Full numbers for all three models are in
[docs/RESULTS.md](docs/RESULTS.md).

In short: project context is most of the value, lifting short prompts by about 45 to 55 points on every model. On the
larger project, Cognify's graph beat wide search by 13 to 18 points. On the small app it tied wide search, because a
plain keyword search already reached the project's rules there. A person's marks agreed with the judge on only about
half the items in study 2, so treat the judge's numbers as indicative.

## Limitations

- Claude Code only. The MCP server could serve other clients, but only Claude Code has been tested.
- Reads TypeScript and Python best; other languages are read as text.
- Measured on two projects with one judge model. The gain over plain search depends on project size and how much is
  written down.
- Packs carry text from your repo and pull requests into Claude's context. Use it on repos whose history you trust
  (see [SECURITY.md](SECURITY.md)).
- macOS and Linux. Windows is untested.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Tests and CI use only a made-up project ("Shelfwise", a library-lending app
built by `tests/demo/make_repo.py`), so please keep data from real projects out of issues and pull requests.

## License

[Apache License 2.0](LICENSE).
