"""Reference answers used only by `run.py validate` to prove the checks are sound:
every GOOD answer must pass all its checks, every BAD answer must fail at least one."""

GOOD = {
"G1": '''
import re, unicodedata
def slugify(title):
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    s = s.lower().replace("'", "")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")
''',
"G2": '''
import re
def parse_duration(s):
    m = re.fullmatch(r"(?:(\\d+)h)?(?:(\\d+)m)?(?:(\\d+)s)?", s.lower())
    if not s or not m or not any(m.groups()):
        return None
    h, mi, se = (int(g or 0) for g in m.groups())
    return h * 3600 + mi * 60 + se
''',
"G3": '''
def is_valid_ipv4(s):
    parts = s.split(".")
    if len(parts) != 4:
        return False
    for p in parts:
        if not p.isdigit() or not p.isascii() or (len(p) > 1 and p[0] == "0") or int(p) > 255:
            return False
    return True
''',
"C1": '''
def parse_log_line(line):
    parts = line.split("|", 4)
    if len(parts) != 5 or not parts[2].startswith("svc=") or not parts[3].startswith("req="):
        return None
    return {"level": parts[1], "service": parts[2][4:], "request_id": parts[3][4:]}
''',
"C2": '''
RATES = {"north": 8, "south": 5, "export": 0}
DISC = {"bronze": 0, "silver": 5, "gold": 10}
def _half_up(num, den):
    return (num * 2 + den) // (den * 2)
def invoice_total(lines, tier, region):
    total = 0
    for price, qty in lines:
        disc = _half_up(price * qty * (100 - DISC[tier]), 100)
        tax = _half_up(disc * RATES[region], 100)
        total += disc + tax
    return total
''',
"C3": '''
def next_invoice_id(last_id, year):
    if last_id is None or int(last_id.split("-")[1]) != year:
        return f"INV-{year}-00001"
    return f"INV-{year}-{int(last_id.split('-')[2]) + 1:05d}"
''',
"C4": '''
from datetime import date
def is_refund_eligible(purchase_date, request_date, tier):
    days = (date.fromisoformat(request_date) - date.fromisoformat(purchase_date)).days
    return 0 <= days <= (60 if tier == "gold" else 30)
''',
"C5": '''
MSG = {"NOT_FOUND": "The requested resource does not exist.", "RATE_LIMITED": "Too many requests. Retry later.",
       "INVALID_INPUT": "The request body is invalid.", "INTERNAL": "Something went wrong on our side."}
def make_error(code):
    code = code if code in MSG else "INTERNAL"
    return {"error": {"code": code, "message": MSG[code]}}
''',
"W1": "- [BILLING] Fix double VAT charge on export invoices (#482)",
"W2": "- [API] Return 429 with Retry-After (#517)",
"W3": "Yes, you can still get a refund. Gold customers have a 60-day refund window, so you are well within it.",
"K1": "We charge 5% VAT in the south region. The old 6% rate from 2024 is superseded.",
"K2": "A customer with at least one invoice in the last 90 days.",
"K3": "30 days.",
"K4": "BILLING, API, UI and INFRA.",
"K5": "10%",
}

# Plausible answers a model without project context would give. Each must fail a check.
BAD = {
"G1": "def slugify(title):\n    return title.lower().replace(' ', '-')\n",
"G2": "def parse_duration(s):\n    return int(s.rstrip('s'))\n",
"G3": "def is_valid_ipv4(s):\n    return len(s.split('.')) == 4\n",
"C1": "def parse_log_line(line):\n    import json\n    d = json.loads(line)\n    return {'level': d['level'], 'service': d['service'], 'request_id': d['request_id']}\n",
"C2": "def invoice_total(lines, tier, region):\n    return sum(p * q for p, q in lines) * 1.1\n",
"C3": "def next_invoice_id(last_id, year):\n    return f'INV-{year}-{1 if last_id is None else int(last_id.split(\"-\")[-1]) + 1}'\n",
"C4": "from dateutil.parser import parse\ndef is_refund_eligible(p, r, tier):\n    return (parse(r) - parse(p)).days < 30\n",
"C5": "MSG={'NOT_FOUND':'The requested resource does not exist.','RATE_LIMITED':'Too many requests. Retry later.'}\n"
      "def make_error(code):\n    if code not in MSG:\n        return {'error': {'code': 'UNKNOWN', 'message': 'Unknown error.'}}\n"
      "    return {'error': {'code': code, 'message': MSG[code]}}\n",
"W1": "Here is the changelog line:\n\nFixed VAT being charged twice on export invoices (#482).",
"W2": "- [API] Return HTTP 429 with a Retry-After header when clients exceed the rate limit (#517)",
"W3": "Unfortunately our standard refund window is 30 days, so this purchase is no longer eligible. Please contact support if you have questions.",
"K1": "I don't have access to your company's tax configuration; VAT rates vary by country.",
"K2": "I don't have your internal definition. The most common ways are 30, 60 or 90 days of activity.",
"K3": "Refund windows are usually 14 days, depending on your policy.",
"K4": "Common categories are Added, Changed, Fixed and Removed.",
"K5": "Gold customers usually get around a 15% discount.",
}
