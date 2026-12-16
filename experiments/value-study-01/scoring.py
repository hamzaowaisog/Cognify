"""Scores a model output against a task's checks. No LLM judge."""
import json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

_HARNESS = r'''
import importlib.util, json, sys, traceback
src_path, checks_path = sys.argv[1], sys.argv[2]
src = open(src_path, encoding="utf-8").read()
checks = json.load(open(checks_path, encoding="utf-8"))
res = {}
try:
    spec = importlib.util.spec_from_file_location("candidate", src_path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
except BaseException as e:
    print(json.dumps({"__load_error__": repr(e)[:300]})); sys.exit(0)
for name, code in checks:
    try:
        exec(code, {"m": m, "src": src})
        res[name] = True
    except BaseException as e:
        res[name] = False
print(json.dumps(res))
'''


def extract_code(text, func=None):
    """Pull Python source out of a model reply: the fenced block that defines `func`
    (longest if several), else the longest fenced block, else the whole reply."""
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text, re.S)
    if func:
        defs = [b for b in blocks if re.search(rf"^\s*def {re.escape(func)}\s*\(", b, re.M)]
        if defs:
            return max(defs, key=len)
    return max(blocks, key=len) if blocks else text


def score(task, output):
    """Return {"checks": {name: bool}, "kinds": {name: kind}, "error": str|None}."""
    kinds = {name: kind for kind, name, _ in task["checks"]}
    if task["kind"] == "code":
        return _score_code(task, output, kinds)
    res = {}
    for kind, name, expr in task["checks"]:
        try:
            res[name] = bool(eval(expr, {"re": re, "out": output}))
        except Exception:
            res[name] = False
    return {"checks": res, "kinds": kinds, "error": None}


def _score_code(task, output, kinds):
    code = extract_code(output, task.get("func"))
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "candidate.py")
        chk = os.path.join(d, "checks.json")
        harness = os.path.join(d, "harness.py")
        open(src, "w", encoding="utf-8").write(code)
        json.dump([(n, c) for _, n, c in task["checks"]], open(chk, "w", encoding="utf-8"))
        open(harness, "w", encoding="utf-8").write(_HARNESS)
        try:
            p = subprocess.run([sys.executable, "-I", harness, src, chk], cwd=d,
                               capture_output=True, text=True, timeout=20)
            data = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {"__load_error__": p.stderr[-300:]}
        except subprocess.TimeoutExpired:
            data = {"__load_error__": "timeout"}
        except Exception as e:
            data = {"__load_error__": repr(e)[:300]}
    if "__load_error__" in data:
        return {"checks": {n: False for n in kinds}, "kinds": kinds, "error": data["__load_error__"]}
    return {"checks": data, "kinds": kinds, "error": None}


def summarize(result):
    c, k = result["checks"], result["kinds"]
    stated = [v for n, v in c.items() if k[n] == "stated"]
    return {
        "pass": all(c.values()),
        "check_rate": sum(c.values()) / len(c),
        "stated_total": len(stated),
        "stated_pass": sum(stated),
    }
