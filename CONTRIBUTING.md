# Contributing to Cognify

Thanks for helping. Cognify is young, so reports of where a pack helped or missed on a real project are as valuable
as code.

## Reporting

- **A pack that missed something:** open an issue with the prompt, what the answer needed, and what the pack held
  (`cognify pack "your prompt"`). Describe your project in general terms and leave out private code.
- **A bug:** include `cognify --version`, `cognify doctor` output, your OS and Python version, and the steps.
- **A security problem:** see [SECURITY.md](SECURITY.md) and report it privately.

## Developing

```
git clone https://github.com/hamzaowaisog/cognify
cd cognify
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check src tests
.venv/bin/pytest -q
```

CI also runs the no-model regression suites on a made-up project:

```
python tests/demo/make_repo.py /tmp/shelfwise
cognify eval tests/demo --repo /tmp/shelfwise
cognify eval tests/demo-code --repo /tmp/shelfwise
```

A suite passes only when every frozen number reproduces. If your change is meant to change packs, say so in the pull
request, show the before and after numbers, and refreeze with `--freeze` (or `--freeze-new` for new measures only).

## Guidelines

- Keep the engine, CLI and hook on the standard library. The `mcp` package is for the MCP server only.
- Tests use only made-up projects (Shelfwise in `tests/demo/`, and small repos built inside tests). Never add data
  from a real project, yours or anyone else's.
- One change per pull request, with a test. Explain the user-visible effect first.
- Python 3.10 or later; `ruff check` must pass.

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
