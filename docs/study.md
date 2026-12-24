# Running a model study

`cognify study` asks whether a short prompt with Cognify's pack beats the same prompt with plain wide search, on your
own project. It is how the numbers in [RESULTS.md](RESULTS.md) were made.

A study is one JSON file kept outside your repo, because it holds your prompts and describes your project: its
tasks, the facts each task needs, a checklist per task, and for each task a quick prompt and a careful prompt that a
person typed before seeing any pack. `tests/test_study.py` builds a small example study on the made-up Shelfwise
repo that shows the format.

## Steps

```
S=~/.cognify/studies/myproject/study.json
R=~/code/myproject                       # your project's clone, with the study's commits fetched
cognify study check $S --repo $R         # builds every pack, no model calls; needed facts per pack
cognify study run   $S --repo $R         # answers, then the blind judge, then the report
cognify study marks $S                   # picks 20 answers for a person to mark
cognify study report $S                  # agreement between the person and the judge, and the final numbers
```

`run` asks Claude Code for every answer (by default 16 tasks x 4 conditions x Haiku, Sonnet and Opus x 2 repeats =
384 answers), then an Opus judge marks each against its checklist. Three calls run at once (`--jobs`). It takes a few
hours on your Claude plan. If it stops, for example at a usage limit, run the same command again: it carries on with
the unfinished run (`--new` starts a fresh one). `--no-judge` gets the answers only; `cognify study judge $S` judges
them later.

Each call is `claude -p --model <model> --tools "" --strict-mcp-config --disable-slash-commands --setting-sources ""
--no-session-persistence` from an empty temporary folder, so Claude Code reads nothing of yours by itself: no repo, no
CLAUDE.md, no Cognify hook or MCP server.

`marks` writes `marks.md` (each picked answer with its checklist) and `marks.csv` in the run's folder, with the
condition and model hidden. Put `y` or `n` in the `mine` column for each item; your marks override the judge's in the
report.

Runs are written under the study file's folder. They hold your project's text, so keep them out of public repos.
