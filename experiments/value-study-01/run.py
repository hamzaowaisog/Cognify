#!/usr/bin/env python3
"""Cognify value study 01: runner and report.

  python3 run.py validate                      # prove the checks are sound (no model calls)
  python3 run.py selftest                      # plumbing test with a fake model (no network, NOT results)
  python3 run.py run --models models.json      # the real study (needs API keys; spends money)
  python3 run.py run --models models.json --suite hard   # reworded requests + look-alike documents
  python3 run.py report results/<run-dir>      # rebuild report.md from a run's JSONL
  python3 run.py rescore results/<run-dir>     # re-score saved outputs with the current checks
  python3 run.py rescore --drop-errors <dir>   # same, for a run stopped part-way (drops failed calls, incomplete tasks)
  python3 run.py merge <dir> <dir> ...         # combine a stopped run with a follow-up run of the missing tasks

See README.md for the design and the pre-registered decision rules.
"""
import argparse, datetime, json, os, random, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cognify_lite as cl  # noqa: E402
import gold  # noqa: E402
import providers  # noqa: E402
import scoring  # noqa: E402
from tasks import TASKS, NEEDED_DOCS, BY_ID, SUITES, request_for, kb_dirs  # noqa: E402

CONDITIONS = ["raw", "extracted", "context", "enriched"]
# The hard suite adds a control: plain retrieval with as many chunks as the enricher is shown.
HARD_CONDITIONS = CONDITIONS + ["context_wide"]
TOP_K = 4      # chunks plain retrieval ("context") passes to the target
WIDE_K = 10    # candidate chunks the enricher sees in the hard suite, and what "context_wide" passes


def load_suite_kb(suite):
    return cl.load_kb([os.path.join(HERE, d) for d in kb_dirs(suite)])

JUDGE_SYSTEM = """You audit a preprocessing step that rewrote a user's request into a list of requirements.
For each requirement, decide one label:
- "stated": the user's request says it.
- "context": the reference context given to the preprocessor supports it.
- "assumption": not stated or in context, but a harmless, reasonable default.
- "invented": asserts a project-specific fact or constraint that is neither in the request nor in the context.
- "contradicts": conflicts with, drops or weakens something the user stated.
Return only JSON: {"labels": [{"i": <index>, "label": "...", "why": "<10 words>"}]}"""


# ---------------------------------------------------------------- validate

def cmd_validate(_args):
    ok = True
    for t in TASKS:
        g = scoring.summarize(scoring.score(t, gold.GOOD[t["id"]]))
        b = scoring.summarize(scoring.score(t, gold.BAD[t["id"]]))
        good_ok, bad_ok = g["pass"], not b["pass"]
        ok &= good_ok and bad_ok
        print(f"{t['id']:3} good={'PASS' if good_ok else 'FAIL'} bad_rejected={'yes' if bad_ok else 'NO'} "
              f"checks={len(t['checks'])} stated={g['stated_total']}")
    for suite in SUITES:
        bm = cl.BM25(load_suite_kb(suite))
        for k in (TOP_K, WIDE_K):
            hit = tot = 0
            misses = []
            for tid, need in NEEDED_DOCS.items():
                docs = {c["doc"] for c in bm.search(request_for(BY_ID[tid], suite), k)}
                hit += sum(d in docs for d in need)
                tot += len(need)
                misses += [f"{tid}:{d}" for d in need if d not in docs]
            print(f"[{suite}] retrieval recall@{k} on needed docs: {hit}/{tot}"
                  + (f"  missed: {', '.join(misses)}" if misses else ""))
    print("VALIDATION", "OK" if ok else "FAILED")
    return 0 if ok else 1


# ---------------------------------------------------------------- run

def load_models(path):
    cfg = json.load(open(path, encoding="utf-8"))
    names = {m["name"]: m for m in cfg["models"]}
    targets = [names[n] for n in cfg["targets"]]
    return targets, names[cfg["enricher"]], names.get(cfg.get("judge")), cfg


def enrich(enricher, task, request, chunks, log):
    """Returns (enrichment or None, call info). On failure the condition falls back to raw-equivalent rendering."""
    prompt = cl.enricher_prompt(request, chunks)
    try:
        r = providers.call(enricher, cl.ENRICHER_SYSTEM, prompt, max_tokens=8000, role="enricher")
    except providers.ProviderError as e:
        log(f"  enricher error on {task['id']}: {e}")
        return None, {"error": str(e), "in_tokens": 0, "out_tokens": 0, "latency_s": 0}
    e, err = cl.parse_enrichment(r["text"], [c["id"] for c in (chunks or [])])
    return e, {"error": err, "raw": r["text"], "in_tokens": r["in_tokens"], "out_tokens": r["out_tokens"],
               "latency_s": r["latency_s"], "reported_cost_usd": r.get("reported_cost_usd")}


def judge(judge_cfg, request, chunks, enrichment):
    if not judge_cfg or not enrichment or not enrichment["requirements"]:
        return None
    reqs = "\n".join(f"{i}. [{r.get('source')}] {r['text']}" for i, r in enumerate(enrichment["requirements"]))
    ctx = "\n".join(f'<chunk id="{c["id"]}">\n{c["text"]}\n</chunk>' for c in (chunks or [])) or "(none)"
    user = f"USER REQUEST:\n{request}\n\nCONTEXT GIVEN TO PREPROCESSOR:\n{ctx}\n\nREQUIREMENTS:\n{reqs}"
    try:
        r = providers.call(judge_cfg, JUDGE_SYSTEM, user, max_tokens=4000, role="judge")
        d = json.loads(r["text"][r["text"].find("{"): r["text"].rfind("}") + 1])
        return [x.get("label") for x in d.get("labels", [])]
    except Exception as ex:
        return [f"judge_error: {ex}"]


def cmd_run(args, mock=False):
    if mock:
        mk = {"type": "mock", "price_in_per_mtok": 1.0, "price_out_per_mtok": 5.0}
        targets = [dict(mk, name=n) for n in ("mock-a", "mock-b", "mock-c")]
        enricher, judge_cfg, cfg = dict(mk, name="mock-enricher"), dict(mk, name="mock-judge"), {"mock": True}
        out_root = os.path.join(HERE, "selftest")
    else:
        targets, enricher, judge_cfg, cfg = load_models(args.models)
        out_root = os.path.join(HERE, "results")
    run_dir = os.path.join(out_root, datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    os.makedirs(run_dir, exist_ok=True)
    tasks = [t for t in TASKS if not args.tasks or t["id"] in args.tasks.split(",")]
    suite = args.suite
    conditions = (args.conditions or ",".join(HARD_CONDITIONS if suite == "hard" else CONDITIONS)).split(",")
    enricher_k = args.enricher_k or (WIDE_K if suite == "hard" else TOP_K)
    log_f = open(os.path.join(run_dir, "log.txt"), "a")

    def log(msg):
        print(msg)
        log_f.write(msg + "\n")
        log_f.flush()

    json.dump({"config": cfg, "targets": [t["name"] for t in targets], "enricher": enricher["name"],
               "judge": judge_cfg["name"] if judge_cfg else None, "conditions": conditions,
               "repeats": args.repeats, "top_k": TOP_K, "wide_k": WIDE_K, "enricher_k": enricher_k,
               "suite": suite, "mock": mock},
              open(os.path.join(run_dir, "meta.json"), "w"), indent=2)

    bm = cl.BM25(load_suite_kb(suite))
    rows = open(os.path.join(run_dir, "rows.jsonl"), "a")
    enr_rows = open(os.path.join(run_dir, "enrichment.jsonl"), "a")

    for t in tasks:
        request = request_for(t, suite)
        ranked = bm.search(request, max(TOP_K, WIDE_K, enricher_k))
        chunks, wide, cand = ranked[:TOP_K], ranked[:WIDE_K], ranked[:enricher_k]
        # One enrichment per task per condition, shared by every target model (same input, fair comparison).
        enr = {}
        if "extracted" in conditions:
            enr["extracted"] = enrich(enricher, t, request, None, log)
        if "enriched" in conditions:
            enr["enriched"] = enrich(enricher, t, request, cand, log)
        for cond, (e, info) in enr.items():
            labels = judge(judge_cfg, request, cand if cond == "enriched" else None, e)
            enr_rows.write(json.dumps({"task": t["id"], "condition": cond, "enrichment": e, "info": info,
                                       "judge_labels": labels}) + "\n")
            enr_rows.flush()
        for m in targets:
            for cond in conditions:
                e, info = enr.get(cond, (None, None))
                user = cl.render(cond, request, e, {"context_wide": wide, "enriched": cand}.get(cond, chunks))
                for rep in range(args.repeats):
                    try:
                        r = providers.call(m, cl.TARGET_SYSTEM, user, max_tokens=8000)
                        err = None
                    except providers.ProviderError as ex:
                        r, err = {"text": "", "in_tokens": 0, "out_tokens": 0, "latency_s": 0, "stop": None}, str(ex)
                    res = scoring.score(t, r["text"])
                    s = scoring.summarize(res)
                    enr_in = info["in_tokens"] if info else 0
                    enr_out = info["out_tokens"] if info else 0
                    tc = providers.cost_usd(m, r["in_tokens"], r["out_tokens"], r.get("reported_cost_usd"))
                    ec = providers.cost_usd(enricher, enr_in, enr_out, info.get("reported_cost_usd")) if info else 0.0
                    row = {"task": t["id"], "cls": t["cls"], "conflict": t.get("conflict", False), "model": m["name"],
                           "condition": cond, "repeat": rep, "error": err, "output": r["text"],
                           "checks": res["checks"], "check_kinds": res["kinds"], "score_error": res["error"], **s,
                           "target_in": r["in_tokens"], "target_out": r["out_tokens"], "target_latency_s": r["latency_s"],
                           "enricher_in": enr_in, "enricher_out": enr_out,
                           "enricher_latency_s": info["latency_s"] if info else 0.0,
                           "enrichment_failed": bool(info and (e is None)),
                           "target_cost_usd": tc, "enricher_cost_usd": ec,
                           "prompt_chars": len(user), "served_model": r.get("served_model")}
                    rows.write(json.dumps(row) + "\n")
                    rows.flush()
                    log(f"{t['id']} {m['name']:<18} {cond:<9} rep{rep} pass={s['pass']} "
                        f"checks={s['check_rate']:.2f}{' ERR ' + err[:80] if err else ''}")
    rows.close()
    enr_rows.close()
    write_report(run_dir)
    log(f"report: {os.path.join(run_dir, 'report.md')}")
    return 0


# ---------------------------------------------------------------- report

def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _paired_bootstrap(a, b, n=5000, seed=7):
    """a, b: dict task -> mean pass. Returns (mean diff, lo, hi) over tasks present in both."""
    ks = sorted(set(a) & set(b))
    if not ks:
        return None
    d = [b[k] - a[k] for k in ks]
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(n))
    return sum(d) / len(d), means[int(0.025 * n)], means[int(0.975 * n)]


def _fmt(x, pct=False, nd=2):
    if x is None:
        return "n/a"
    return f"{100 * x:.0f}%" if pct else f"{x:.{nd}f}"


def cmd_rescore(args):
    """Re-score a run's saved outputs with the current checks (no model calls).
    Writes rows.rescored.jsonl and report.rescored.md next to the originals, which stay untouched."""
    src = os.path.join(args.run_dir, "rows.jsonl")
    rows_in = [json.loads(l) for l in open(src)]
    note_extra = ""
    if getattr(args, "drop_errors", False):
        # A stopped run (for example a usage limit) leaves failed calls and unrun tasks. Scoring those as
        # failures would bias every comparison, so drop failed calls, then keep only tasks that have every
        # model x condition x repeat cell, so paired comparisons stay paired.
        meta = json.load(open(os.path.join(args.run_dir, "meta.json")))
        need = len(meta["targets"]) * len(meta["conditions"]) * meta["repeats"]
        n_err = sum(1 for r in rows_in if r["error"])
        ok = [r for r in rows_in if not r["error"]]
        count = {}
        for r in ok:
            count[r["task"]] = count.get(r["task"], 0) + 1
        keep = {t for t, n in count.items() if n == need}
        partial = sorted(t for t in count if t not in keep)
        missing = [t["id"] for t in TASKS if t["id"] not in count]
        rows_in = [r for r in ok if r["task"] in keep]
        note_extra = (f" Partial run: dropped {n_err} failed calls; kept {len(keep)} complete tasks"
                      f"{'; left out incomplete ' + ', '.join(partial) if partial else ''}"
                      f"{'; never run: ' + ', '.join(missing) if missing else ''}.")
    out = open(os.path.join(args.run_dir, "rows.rescored.jsonl"), "w")
    changed = 0
    for row in rows_in:
        if not row["error"]:
            res = scoring.score(BY_ID[row["task"]], row["output"])
            s = scoring.summarize(res)
            changed += s["pass"] != row["pass"]
            row.update(checks=res["checks"], check_kinds=res["kinds"], score_error=res["error"], **s)
        out.write(json.dumps(row) + "\n")
    out.close()
    write_report(args.run_dir, rows_file="rows.rescored.jsonl", out_file="report.rescored.md",
                 note=f"Re-scored with the current checks: {changed} task results changed from the original scoring."
                      + note_extra)
    print(f"{changed} results changed; wrote report.rescored.md")
    return 0


def cmd_merge(args):
    """Combine runs of the same design (for example a run stopped by a usage limit and a follow-up run of the
    missing tasks) into one run folder. Failed calls are dropped; for each task the later run wins."""
    metas = [json.load(open(os.path.join(d, "meta.json"))) for d in args.run_dirs]
    keys = ("targets", "conditions", "repeats", "suite", "enricher", "enricher_k", "wide_k", "top_k")
    for m in metas[1:]:
        diff = [k for k in keys if m.get(k) != metas[0].get(k)]
        if diff:
            print(f"runs differ in {', '.join(diff)}; not merging")
            return 1
    by_task, enr_by_task = {}, {}
    for d in args.run_dirs:  # later runs replace earlier ones task by task
        rows = [json.loads(l) for l in open(os.path.join(d, "rows.jsonl"))]
        done = {}
        for r in rows:
            if not r["error"]:
                done.setdefault(r["task"], []).append(r)
        by_task.update(done)
        ep = os.path.join(d, "enrichment.jsonl")
        if os.path.exists(ep):
            for l in open(ep):
                e = json.loads(l)
                if e["task"] in done:
                    enr_by_task.setdefault(d, {}).setdefault(e["task"], []).append(e)
    out = os.path.join(HERE, "results", datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-merged")
    os.makedirs(out)
    meta = dict(metas[0], merged_from=[os.path.basename(os.path.normpath(d)) for d in args.run_dirs])
    json.dump(meta, open(os.path.join(out, "meta.json"), "w"), indent=2)
    order = [t["id"] for t in TASKS]
    with open(os.path.join(out, "rows.jsonl"), "w") as f:
        for t in sorted(by_task, key=order.index):
            for r in by_task[t]:
                f.write(json.dumps(r) + "\n")
    with open(os.path.join(out, "enrichment.jsonl"), "w") as f:
        latest = {}
        for d in args.run_dirs:
            latest.update(enr_by_task.get(d, {}))
        for t in sorted(latest, key=order.index):
            for e in latest[t]:
                f.write(json.dumps(e) + "\n")
    write_report(out)
    print(out)
    return 0


def write_report(run_dir, rows_file="rows.jsonl", out_file="report.md", note=None):
    meta = json.load(open(os.path.join(run_dir, "meta.json")))
    rows = [json.loads(l) for l in open(os.path.join(run_dir, rows_file))]
    enr = [json.loads(l) for l in open(os.path.join(run_dir, "enrichment.jsonl"))] if os.path.exists(
        os.path.join(run_dir, "enrichment.jsonl")) else []
    models = meta["targets"]
    conds = meta["conditions"]
    L = []
    if meta.get("mock"):
        L += ["# SELF-TEST ONLY: fake model, NOT RESULTS", "",
              "Every number below comes from a mock provider that returns placeholder text. It only shows the pipeline runs end to end.", ""]
    else:
        L += ["# Cognify value study 01: results", ""]
    L += [f"Run: `{os.path.basename(run_dir)}` · suite: {meta.get('suite', 'base')} · targets: {', '.join(models)} · enricher: {meta['enricher']} · "
          f"judge: {meta['judge']} · repeats: {meta['repeats']} · tasks: {len({r['task'] for r in rows})}", ""]
    if note:
        L += [f"> {note}", ""]
    served = {}
    for r in rows:
        if r.get("served_model"):
            served.setdefault(r["model"], set()).update(r["served_model"].split(","))
    if served:
        L += ["Models that actually answered: " + "; ".join(f"{m} → {', '.join(sorted(v))}" for m, v in served.items()), ""]
    errs = sum(1 for r in rows if r["error"])
    if errs:
        L += [f"**{errs} target calls failed** and are scored as failures. See log.txt.", ""]

    def sel(**kw):
        return [r for r in rows if all(r[k] == v for k, v in kw.items())]

    # main table
    L += ["## Outcome by model and condition", "",
          "| Model | Condition | Task pass | Check pass | Stated-constraint pass | Target tokens in/out | Added tokens (enricher) | Median latency, total s (enricher s) | Mean cost per request |",
          "|---|---|---|---|---|---|---|---|---|"]
    per_task = {}
    for m in models:
        for c in conds:
            rs = sel(model=m, condition=c)
            if not rs:
                continue
            st_tot = sum(r["stated_total"] for r in rs)
            st_ok = sum(r["stated_pass"] for r in rs)
            costs = [None if r["target_cost_usd"] is None or r["enricher_cost_usd"] is None
                     else r["target_cost_usd"] + r["enricher_cost_usd"] for r in rs]
            lat = [r["target_latency_s"] + r["enricher_latency_s"] for r in rs]
            L.append(f"| {m} | {c} | {_fmt(_mean([r['pass'] for r in rs]), True)} | {_fmt(_mean([r['check_rate'] for r in rs]), True)} | "
                     f"{_fmt(st_ok / st_tot if st_tot else None, True)} ({st_ok}/{st_tot}) | "
                     f"{_mean([r['target_in'] for r in rs]):.0f} / {_mean([r['target_out'] for r in rs]):.0f} | "
                     f"{_mean([r['enricher_in'] + r['enricher_out'] for r in rs]):.0f} | "
                     f"{_fmt(_median(lat))} ({_fmt(_median([r['enricher_latency_s'] for r in rs]))}) | "
                     f"{'$' + format(_mean(costs), '.5f') if _mean(costs) is not None else 'n/a (no price set)'} |")
            per_task[(m, c)] = {}
            for r in rs:
                per_task[(m, c)].setdefault(r["task"], []).append(r["pass"])
            per_task[(m, c)] = {k: sum(v) / len(v) for k, v in per_task[(m, c)].items()}
    L.append("")

    # by class
    classes = sorted({r["cls"] for r in rows})
    L += ["## Task pass rate by task class (all models pooled)", "",
          "| Class | " + " | ".join(conds) + " |", "|---|" + "---|" * len(conds)]
    for k in classes:
        L.append(f"| {k} | " + " | ".join(_fmt(_mean([r["pass"] for r in sel(cls=k, condition=c)]), True) for c in conds) + " |")
    conf = [r for r in rows if r["conflict"]]
    if conf:
        L += ["", "Conflict probes (user's words differ from the knowledge base), stated-constraint pass rate:", "",
              "| " + " | ".join(conds) + " |", "|" + "---|" * len(conds)]
        cells = []
        for c in conds:
            rs = [r for r in conf if r["condition"] == c]
            tot, ok = sum(r["stated_total"] for r in rs), sum(r["stated_pass"] for r in rs)
            cells.append(f"{_fmt(ok / tot if tot else None, True)} ({ok}/{tot})")
        L.append("| " + " | ".join(cells) + " |")
    L.append("")

    # paired comparisons
    comps = [("extracted", "raw", "VH-1: requirement extraction vs raw"),
             ("enriched", "context", "Enrichment vs plain retrieval (Cognify's own contribution)"),
             ("enriched", "context_wide", "Enrichment vs wide retrieval (same candidates, no selection)"),
             ("context_wide", "context", "Wide vs top-4 retrieval (reference)"),
             ("enriched", "raw", "Full enrichment vs raw"),
             ("context", "raw", "Plain retrieval vs raw (reference)")]
    L += ["## Paired differences in task pass rate (95% bootstrap CI over tasks)", "",
          "| Comparison | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    diffs = {}
    for b, a, label in comps:
        if a not in conds or b not in conds:
            continue
        cells = []
        for m in models:
            d = _paired_bootstrap(per_task.get((m, a), {}), per_task.get((m, b), {}))
            diffs[(b, a, m)] = d
            cells.append("n/a" if d is None else f"{100 * d[0]:+.0f} pts [{100 * d[1]:+.0f}, {100 * d[2]:+.0f}]")
        L.append(f"| {label} | " + " | ".join(cells) + " |")
    L.append("")

    # enrichment audit
    if enr:
        L += ["## Enrichment audit", ""]
        for c in ("extracted", "enriched"):
            es = [e for e in enr if e["condition"] == c]
            if not es:
                continue
            fails = sum(1 for e in es if e["enrichment"] is None)
            srcs = {}
            for e in es:
                for r in (e["enrichment"] or {}).get("requirements", []):
                    s = str(r.get("source", "?")).split(":")[0]
                    srcs[s] = srcs.get(s, 0) + 1
            labels = {}
            for e in es:
                for lab in e.get("judge_labels") or []:
                    labels[lab] = labels.get(lab, 0) + 1
            L.append(f"- **{c}**: {len(es)} enrichments, {fails} failed to parse (fell back to the original request). "
                     f"Requirement sources: {srcs or 'none'}. Judge labels: {labels or 'not run'}.")
        L.append("")

    # verdicts
    cfg_models = {m.get("name"): m for m in (meta.get("config") or {}).get("models", [])}
    families = {cfg_models.get(m, {}).get("family") for m in models}
    L += ["## Pre-registered decision rules", ""] + verdicts(models, diffs, rows, per_task, conds)
    if len(models) > 1 and len(families) == 1 and None not in families:
        L += [f"_All targets are one model family ({families.pop()}). Any GO or NARROW above holds for that family only; "
              "it says nothing yet about other providers' models._", ""]
    open(os.path.join(run_dir, out_file), "w").write("\n".join(L) + "\n")


def verdicts(models, diffs, rows, per_task, conds):
    out = []
    n_models = len(models)
    need = 2 if n_models >= 3 else n_models

    def count(b, a):
        return sum(1 for m in models if diffs.get((b, a, m)) and diffs[(b, a, m)][0] >= 0.10)

    vh1 = count("extracted", "raw") if "extracted" in conds else None
    enr = count("enriched", "context") if "enriched" in conds and "context" in conds else None
    wide = count("enriched", "context_wide") if "enriched" in conds and "context_wide" in conds else None
    out.append(f"- **VH-1** (extraction gains ≥10 pts over raw on ≥{need} of {n_models} models): "
               f"{'n/a' if vh1 is None else ('SUPPORTED' if vh1 >= need else 'NOT SUPPORTED')} ({vh1} models).")
    out.append(f"- **Enrichment over plain retrieval** (≥10 pts over `context` on ≥{need} of {n_models} models): "
               f"{'n/a' if enr is None else ('SUPPORTED' if enr >= need else 'NOT SUPPORTED')} ({enr} models).")
    if wide is not None:
        out.append(f"- **Enrichment over wide retrieval** (≥10 pts over `context_wide`, which passes all {WIDE_K} "
                   f"candidates the enricher saw, on ≥{need} of {n_models} models): "
                   f"{'SUPPORTED' if wide >= need else 'NOT SUPPORTED'} ({wide} models). "
                   "A GO needs this too, so that a win is not just from seeing more chunks.")
        enr = min(enr, wide) if enr is not None else None
    # faithfulness gate
    gate_ok = True
    for m in models:
        for c, base in (("extracted", "raw"), ("enriched", "context")):
            rs_c = [r for r in rows if r["model"] == m and r["condition"] == c]
            rs_b = [r for r in rows if r["model"] == m and r["condition"] == base]
            if not rs_c or not rs_b:
                continue
            fc = sum(r["stated_pass"] for r in rs_c) / max(1, sum(r["stated_total"] for r in rs_c))
            fb = sum(r["stated_pass"] for r in rs_b) / max(1, sum(r["stated_total"] for r in rs_b))
            if fc < fb - 0.05:
                gate_ok = False
                out.append(f"  - faithfulness drop: {m} {c} {100 * fc:.0f}% vs {base} {100 * fb:.0f}%")
    out.append(f"- **Faithfulness gate** (stated-constraint pass no more than 5 pts below its baseline): {'PASS' if gate_ok else 'FAIL'}.")
    # VH-3
    if "enriched" in conds and "context" in conds and n_models >= 2:
        ctx = {m: _mean(list(per_task.get((m, "context"), {}).values())) for m in models}
        en = {m: _mean(list(per_task.get((m, "enriched"), {}).values())) for m in models}
        if all(v is not None for v in list(ctx.values()) + list(en.values())):
            strong = max(models, key=lambda m: ctx[m])
            weak = min(models, key=lambda m: ctx[m])
            ok = en[weak] >= ctx[strong] - 0.05
            out.append(f"- **VH-3** (weakest model + enrichment within 5 pts of strongest model + plain retrieval): "
                       f"{'SUPPORTED' if ok else 'NOT SUPPORTED'} ({weak} enriched {100 * en[weak]:.0f}% vs {strong} context {100 * ctx[strong]:.0f}%).")
    # overall
    if enr is not None:
        if enr >= need and gate_ok:
            dec = "GO: enrichment adds measurable value beyond retrieval without drifting from user intent. Proceed to Phase 2, scoped to the task classes where it helped."
        elif (vh1 is not None and vh1 >= need) or enr >= 1:
            dec = "NARROW: value shows only for some models or only from requirement extraction. Re-scope before Phase 2 (see class table)."
        else:
            dec = "NO-GO as currently framed: enrichment does not beat plain retrieval. Phase 2 should not assume a request compiler adds value."
        if not gate_ok:
            dec += " Faithfulness gate failed: fix intent drift before any GO."
        out.append(f"- **Recommendation rule outcome:** {dec}")
    out.append("")
    out.append("_16 tasks is a small sample: one task flipping moves a model's pass rate by about 6 points. Treat this as a signal check, not proof._")
    return out


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    for name in ("run", "selftest"):
        s = sub.add_parser(name)
        if name == "run":
            s.add_argument("--models", required=True)
        s.add_argument("--conditions", default="",
                       help="comma list; default is the suite's set (hard adds context_wide)")
        s.add_argument("--suite", choices=SUITES, default="base",
                       help="base: original requests and KB; hard: reworded requests plus look-alike documents")
        s.add_argument("--enricher-k", type=int, default=0,
                       help=f"candidate chunks shown to the enricher (default {TOP_K} for base, {WIDE_K} for hard)")
        s.add_argument("--repeats", type=int, default=1)
        s.add_argument("--tasks", default="")
    r = sub.add_parser("report")
    r.add_argument("run_dir")
    mg = sub.add_parser("merge")
    mg.add_argument("run_dirs", nargs="+")
    rs = sub.add_parser("rescore")
    rs.add_argument("run_dir")
    rs.add_argument("--drop-errors", action="store_true",
                    help="for a stopped run: drop failed calls and keep only tasks with every cell")
    a = p.parse_args()
    if a.cmd == "validate":
        return cmd_validate(a)
    if a.cmd == "selftest":
        return cmd_run(a, mock=True)
    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "rescore":
        return cmd_rescore(a)
    if a.cmd == "merge":
        return cmd_merge(a)
    write_report(a.run_dir)
    print(os.path.join(a.run_dir, "report.md"))


if __name__ == "__main__":
    sys.exit(main())
