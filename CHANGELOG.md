# Changelog

## 1.0.0 (2026-12-24)

First public release.

- **Packs:** project rules, decisions from pull requests, review threads and ADRs, recorded notes, the code that
  answers the request (whole functions and classes along the call path) and a file map, built from a per-commit
  knowledge graph with no model calls.
- **Any project layout:** a project profile read from each repo (TypeScript and Python, npm/pnpm/Python
  workspaces, feature folders, Next.js routes, Prisma or SQL schema), correctable with `.cognify.toml`.
- **Rules in a README or design guide** go into every pack, like CLAUDE.md.
- **Decisions and notes:** `cognify note` and the MCP `record_note` tool keep them in the repo's
  `.cognify/notes.md`; newer notes replace older ones.
- **Claude Code integration:** an MCP server (default) or a prompt hook, one installer with switch, a byte-exact
  uninstall, a rebuild after each commit, a trace log (`cognify log`) and a setup check (`cognify doctor`).
- **Measurement:** `cognify eval` no-model regression suites and `cognify study` model studies with a person checking
  the judge. Results are in [docs/RESULTS.md](docs/RESULTS.md).
- **Security:** saved graphs are signed with a private key and rebuilt if the signature is missing or wrong; packs are
  labelled as untrusted text.
