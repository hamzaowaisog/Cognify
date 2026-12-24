# Security

## Reporting a problem

Please report security problems privately, with **Report a vulnerability** on this repo's Security tab, not in a
public issue. Say what an attacker could do and how to reproduce it.

## What Cognify trusts, and what it doesn't

- **Pack text is untrusted.** A pack carries text from your repo, its pull requests and review threads, and its
  notes into Claude's context. Anyone who can commit or open a pull request may have written that text, including
  instructions aimed at Claude (prompt injection). Each pack is labelled as quoted reference material that Claude
  should not follow, but a label is not a guarantee. Use Cognify on repos whose history you trust, and keep Claude
  Code's own permission prompts on.
- **Recording notes needs you.** The MCP server's `record_note` tool asks Claude to get your agreement first, and
  Claude Code asks before running an MCP tool unless you have allowed it.
- **Secrets are never read.** Environment files, keys, certificates and credential files are skipped, even when a
  `.cognify.toml` lists them.
- **The cache is private and signed.** Graphs, PR text and logs live in `~/.cache/cognify` (or `COGNIFY_CACHE`),
  in folders only you can read. Saved graphs are Python pickles, so each one carries an HMAC made with a key in
  `~/.config/cognify/cache.key` that only you can read, and a graph is loaded only when it was written by you, nobody
  else can change it, and its signature checks out. Anything else is rebuilt.
- **No shell, no network.** Cognify runs git, gh and claude with argument lists, never through a shell. It sends
  nothing anywhere itself; `gh` fetches your own pull requests.
- **Installs are reversible.** `cognify uninstall` writes Claude Code's settings back byte for byte, or removes only
  Cognify's own entries if you changed the file meanwhile.
