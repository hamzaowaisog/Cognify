# Installing Cognify

## What you need

- Python 3.10 or later
- git
- [Claude Code](https://claude.com/claude-code), signed in (`claude` on your PATH)
- Optional: the [GitHub CLI](https://cli.github.com/) (`gh`), signed in, so Cognify can read your pull requests and
  review threads. Without it, packs carry code, rules, ADRs and notes, but no PR history.

macOS and Linux are tested. Windows is not yet.

## Install the command

With [uv](https://docs.astral.sh/uv/):

```
uv tool install git+https://github.com/hamzaowaisog/cognify@v1.0.0
```

Or with [pipx](https://pipx.pypa.io/):

```
pipx install git+https://github.com/hamzaowaisog/cognify@v1.0.0
```

Or from a clone, in a virtual environment:

```
git clone https://github.com/hamzaowaisog/cognify
cd cognify
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

Check it with `cognify --help`. Cognify's only dependency is the official MCP Python SDK (`mcp`), used by the MCP
server.

## Set it up in a project

```
cd your-project
cognify init        # build the graph for the last commit; fetch PR text with gh
cognify install     # MCP server for this project (or: cognify install --hook)
cognify doctor      # check the setup
```

`cognify install` adds the MCP server to Claude Code for this folder only (`claude mcp add --scope local`). The hook
goes into the git-ignored `.claude/settings.local.json`. Cognify refuses to install one while the other is on.

After each commit the graph is rebuilt by itself: the MCP server watches the last commit, and the hook adds a small
Claude Code hook that starts a rebuild in the background when a command moved it.

## Upgrade

```
uv tool upgrade cognify        # or: pipx upgrade cognify
```

A new version rebuilds its graphs by itself the first time it runs.

## Remove

```
cognify uninstall              # in each project where it is installed
uv tool uninstall cognify      # or: pipx uninstall cognify
rm -rf ~/.cache/cognify ~/.config/cognify
```

`cognify uninstall` leaves Claude Code's settings exactly as they were before install. `cognify doctor` prints a
settings fingerprint you can compare before install and after uninstall. Recorded notes in `.cognify/notes.md` are
part of your repo and stay until you delete them.

## Settings

| variable | what it does |
|---|---|
| `COGNIFY_CACHE` | where graphs, PR text and logs are kept (default `~/.cache/cognify`) |
| `COGNIFY_TOML` | a `.cognify.toml` kept outside the repo |
| `COGNIFY_PRS` | a PR text file to use instead of the one `cognify init` fetches |
| `COGNIFY_OFF=1` | switches the prompt hook off without uninstalling it |
| `COGNIFY_SUITES` | where `cognify eval` looks for suites by name (default `~/.cognify/suites`) |
