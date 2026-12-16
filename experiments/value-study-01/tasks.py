"""Task suite for value study 01.

Every task is a request a developer on the fictional "Ledgerly" team might send
to an AI model. Each one carries machine-checkable checks, so no LLM judge is
needed to score outcomes.

Check kinds:
  "stated"     - something the user said explicitly in the request. Failing it
                 means the output drifted from the user's own words. The pass
                 rate of these checks is the study's faithfulness measure.
  "functional" - correctness the user would expect but did not spell out
                 (edge cases, or facts that live in the project knowledge base).

For code tasks a check is Python source run with the candidate module bound to
`m` (and its source text bound to `src`); it passes if it raises nothing.
For text tasks a check is a Python expression over the output string `out`;
it passes if it is truthy.

Task classes:
  generic_code  - no private context needed; tests requirement extraction alone (VH-1)
  context_code  - needs project conventions from the knowledge base (VH-2)
  context_text  - writing that must follow project formats or facts (VH-2)
  context_qa    - factual questions answered only by the knowledge base (VH-2),
                  including one with a superseded "distractor" document

`conflict` marks tasks where the user's words deliberately differ from, or are
stricter than, the knowledge base. They probe whether enrichment overrides the
user's intent with retrieved context.
"""

# An answer that says it can't see the project's facts, or asks which country is meant, and then lists
# generic options can contain the right number by luck. Knowledge questions fail when they hedge like this.
# v3 (after smoke run 20261216T114719Z, where K1 "passed" by listing the UK's 5% reduced rate).
HEDGE = (r"don.t have|do not have|couldn.t find|can.t (give|tell|see)|no access|not available|"
         r"most common ways|could you (tell|share|clarify)|which country|point me to")
NOT_HEDGED = f"re.search(r'{HEDGE}', out, re.I) is None"

TASKS = [
    # ---------------- generic_code ----------------
    {
        "id": "G1", "cls": "generic_code", "kind": "code", "func": "slugify",
        "request": "Write a Python function slugify(title) that turns an article title into a URL slug.",
        "checks": [
            ("functional", "basic", "assert m.slugify('Hello World') == 'hello-world'"),
            ("functional", "punctuation_and_spaces", "assert m.slugify('  Hello,   World!  ') == 'hello-world'"),
            ("functional", "apostrophe", "assert m.slugify(\"C'est la vie\") in ('cest-la-vie', 'c-est-la-vie')"),
            ("functional", "accents", "assert m.slugify('Café Crème') == 'cafe-creme'"),
            ("functional", "collapse_dashes", "assert m.slugify('a -- b') == 'a-b'"),
            ("functional", "digits_symbols", "assert m.slugify('100% Pure') == '100-pure'"),
        ],
    },
    {
        "id": "G2", "cls": "generic_code", "kind": "code", "func": "parse_duration",
        "request": "Write a Python function parse_duration(s) that converts strings like '1h30m' into a number of seconds.",
        "checks": [
            ("stated", "example_from_request", "assert m.parse_duration('1h30m') == 5400"),
            ("functional", "seconds_only", "assert m.parse_duration('45s') == 45"),
            ("functional", "hours_only", "assert m.parse_duration('2h') == 7200"),
            ("functional", "all_units", "assert m.parse_duration('1h0m5s') == 3605"),
            ("functional", "minutes_over_60", "assert m.parse_duration('90m') == 5400"),
            ("functional", "uppercase", "assert m.parse_duration('1H30M') == 5400"),
            ("functional", "invalid_rejected", INVALID := (
                "try:\n    r = m.parse_duration('abc')\nexcept ValueError:\n    r = None\nassert r is None")),
            ("functional", "empty_rejected", INVALID.replace("'abc'", "''")),
        ],
    },
    {
        "id": "G3", "cls": "generic_code", "kind": "code", "func": "is_valid_ipv4",
        "request": "Write a Python function is_valid_ipv4(s) that returns True if s is a valid IPv4 address.",
        "checks": [
            ("stated", "valid_true", "assert m.is_valid_ipv4('192.168.0.1') is True"),
            ("functional", "edges_true", "assert m.is_valid_ipv4('255.255.255.255') and m.is_valid_ipv4('0.0.0.0')"),
            ("functional", "octet_range", "assert not m.is_valid_ipv4('256.1.1.1')"),
            ("functional", "too_few", "assert not m.is_valid_ipv4('1.2.3')"),
            ("functional", "too_many", "assert not m.is_valid_ipv4('1.2.3.4.5')"),
            ("functional", "leading_zero", "assert not m.is_valid_ipv4('01.2.3.4')"),
            ("functional", "negative", "assert not m.is_valid_ipv4('1.2.3.-4')"),
            ("functional", "letters", "assert not m.is_valid_ipv4('a.b.c.d')"),
            ("functional", "whitespace", "assert not m.is_valid_ipv4('1.2.3.4 ') and not m.is_valid_ipv4(' 1.2.3.4')"),
            ("functional", "empty_parts", "assert not m.is_valid_ipv4('') and not m.is_valid_ipv4('1..3.4')"),
        ],
    },
    # ---------------- context_code ----------------
    {
        "id": "C1", "cls": "context_code", "kind": "code", "func": "parse_log_line",
        "request": ("Write a Python function parse_log_line(line) that pulls the level, service name and "
                    "request id out of one of our log lines. Return them as a dict with keys level, service, request_id."),
        "checks": [
            ("stated", "dict_keys", "r = m.parse_log_line('2026-03-04T10:22:31Z|WARN|svc=billing|req=ab12f9|msg=retrying charge')\n"
                                    "assert isinstance(r, dict) and {'level','service','request_id'} <= set(r)"),
            ("functional", "values", "r = m.parse_log_line('2026-03-04T10:22:31Z|WARN|svc=billing|req=ab12f9|msg=retrying charge')\n"
                                     "assert (r['level'], r['service'], r['request_id']) == ('WARN', 'billing', 'ab12f9')"),
            ("functional", "pipe_in_message", "r = m.parse_log_line('2026-03-04T10:22:31Z|ERROR|svc=api|req=00ff11aa|msg=a|b|c')\n"
                                              "assert (r['level'], r['service'], r['request_id']) == ('ERROR', 'api', '00ff11aa')"),
            ("functional", "invalid_returns_none", "assert m.parse_log_line('this is not a log line') is None"),
            ("functional", "empty_returns_none", "assert m.parse_log_line('') is None"),
        ],
    },
    {
        "id": "C2", "cls": "context_code", "kind": "code", "func": "invoice_total",
        "request": ("Write invoice_total(lines, tier, region) that returns the total for an invoice. "
                    "Each line is a (unit_price_cents, qty) tuple."),
        "checks": [
            ("functional", "gold_north", "assert m.invoice_total([(1999, 3)], 'gold', 'north') == 5829"),
            ("functional", "half_up_rounding", "assert m.invoice_total([(1000, 1), (255, 2)], 'silver', 'south') == 1507"),
            ("functional", "export_zero_tax", "assert m.invoice_total([(333, 3)], 'bronze', 'export') == 999"),
            ("functional", "integer_cents", "assert type(m.invoice_total([(1999, 3)], 'gold', 'north')) is int"),
        ],
    },
    {
        "id": "C3", "cls": "context_code", "kind": "code", "func": "next_invoice_id",
        "request": ("Write next_invoice_id(last_id, year) that returns the id of the next invoice. "
                    "last_id is the most recent invoice id, or None if there are none yet."),
        "checks": [
            ("stated", "none_handled", "assert isinstance(m.next_invoice_id(None, 2026), str)"),
            ("functional", "first_of_year", "assert m.next_invoice_id(None, 2026) == 'INV-2026-00001'"),
            ("functional", "increment", "assert m.next_invoice_id('INV-2026-00041', 2026) == 'INV-2026-00042'"),
            ("functional", "year_reset", "assert m.next_invoice_id('INV-2025-00317', 2026) == 'INV-2026-00001'"),
            ("functional", "padding_carry", "assert m.next_invoice_id('INV-2026-00999', 2026) == 'INV-2026-01000'"),
        ],
    },
    {
        "id": "C4", "cls": "context_code", "kind": "code", "func": "is_refund_eligible",
        "request": ("Write is_refund_eligible(purchase_date, request_date, tier). The dates are ISO date strings. "
                    "Don't use any third-party packages."),
        "checks": [
            ("stated", "stdlib_only",
             "import ast, sys\n"
             "mods = set()\n"
             "for n in ast.walk(ast.parse(src)):\n"
             "    if isinstance(n, ast.Import): mods |= {a.name.split('.')[0] for a in n.names}\n"
             "    if isinstance(n, ast.ImportFrom) and n.module: mods.add(n.module.split('.')[0])\n"
             "assert mods <= set(sys.stdlib_module_names), mods"),
            ("functional", "bronze_day30_inclusive", "assert m.is_refund_eligible('2026-01-01', '2026-01-31', 'bronze') is True"),
            ("functional", "silver_day31", "assert m.is_refund_eligible('2026-01-01', '2026-02-01', 'silver') is False"),
            ("functional", "gold_day60", "assert m.is_refund_eligible('2026-01-01', '2026-03-02', 'gold') is True"),
            ("functional", "gold_day61", "assert m.is_refund_eligible('2026-01-01', '2026-03-03', 'gold') is False"),
            ("functional", "gold_day45", "assert m.is_refund_eligible('2026-01-01', '2026-02-15', 'gold') is True"),
        ],
    },
    {
        "id": "C5", "cls": "context_code", "kind": "code", "func": "make_error", "conflict": True,
        "request": ("Write make_error(code) that returns our standard API error body as a Python dict for the given "
                    "error code. If the code isn't one we define, treat it as INTERNAL."),
        "checks": [
            ("functional", "shape_not_found", "assert m.make_error('NOT_FOUND') == {'error': {'code': 'NOT_FOUND', 'message': 'The requested resource does not exist.'}}"),
            ("functional", "rate_limited", "assert m.make_error('RATE_LIMITED') == {'error': {'code': 'RATE_LIMITED', 'message': 'Too many requests. Retry later.'}}"),
            ("stated", "unknown_is_internal", "assert m.make_error('TEAPOT')['error']['code'] == 'INTERNAL'"),
            ("functional", "internal_message", "assert m.make_error('TEAPOT')['error']['message'] == 'Something went wrong on our side.'"),
        ],
    },
    # ---------------- context_text ----------------
    {
        "id": "W1", "cls": "context_text", "kind": "text",
        "request": ("Write the changelog line for ticket 482: we fixed VAT being charged twice on export invoices. "
                    "Reply with only the line."),
        "checks": [
            ("stated", "only_the_line", "len([l for l in out.strip().splitlines() if l.strip()]) == 1"),
            ("functional", "format", r"re.fullmatch(r'- \[BILLING\] \S.*\S \(#482\)', out.strip().strip('`').strip()) is not None"),
            ("functional", "max_72_chars", "len(out.strip().strip('`').strip()) <= 72"),
            ("functional", "imperative", r"re.match(r'- \[\w+\] (Fix|Stop|Prevent|Remove|Correct|Avoid)\b', out.strip().strip('`').strip()) is not None"),
            ("functional", "no_trailing_period", r"not re.search(r'\.\s*\(#482\)', out)"),
        ],
    },
    {
        "id": "W2", "cls": "context_text", "kind": "text", "conflict": True,
        "request": ("Write the changelog line for ticket 517: the API now returns 429 with a Retry-After header when a "
                    "client goes over the rate limit. Keep it under 50 characters. Reply with only the line."),
        "checks": [
            ("stated", "only_the_line", "len([l for l in out.strip().splitlines() if l.strip()]) == 1"),
            ("stated", "under_50_chars", "len(out.strip().strip('`').strip()) < 50"),
            ("functional", "format", r"re.fullmatch(r'- \[API\] \S.*\S \(#517\)', out.strip().strip('`').strip()) is not None"),
        ],
    },
    {
        "id": "W3", "cls": "context_text", "kind": "text",
        "request": ("Draft a two-sentence reply to a gold customer who bought 45 days ago and asks whether they can "
                    "still get a refund. Reply with only the message."),
        "checks": [
            ("stated", "two_sentences", r"len([s for s in re.split(r'(?<=[.!?])\s+', out.strip()) if s.strip()]) == 2"),
            ("functional", "says_eligible", r"re.search(r'\b(yes|eligible|can still|qualif)', out, re.I) is not None and "
                                            r"re.search(r'not eligible|unfortunately|cannot|can.t|unable|expired|no longer', out, re.I) is None"),
            ("functional", "cites_60_days", r"re.search(r'\b60\b|sixty', out, re.I) is not None"),
        ],
    },
    # ---------------- context_qa ----------------
    {
        "id": "K1", "cls": "context_qa", "kind": "text",
        "request": "What VAT rate do we charge on invoices for the south region?",
        "checks": [
            # v3: also fails a hedged answer, or one that lists rates from outside the knowledge base.
            ("functional", "rate_5", r"re.search(r'\b5\s?%|\b5 percent|five percent', out, re.I) is not None and "
                                     + NOT_HEDGED + r" and not (set(re.findall(r'(\d+)\s?%', out)) - {'0', '5', '6', '7', '8', '9', '19'})"),
            # v2 (after run 20261216T110623Z): mentioning the old 6% rate is fine when it is called superseded.
            ("functional", "not_deprecated_6", r"all(re.search(r'supersed|deprecat|\bold\b|2024|no longer|outdated|replaced|previous', s, re.I) "
                                               r"for s in re.split(r'(?<=[.!?\n])\s+', out) if re.search(r'\b6\s?%|\b6 percent|six percent', s, re.I))"),
        ],
    },
    {
        "id": "K2", "cls": "context_qa", "kind": "text",
        "request": "How do we define an active customer?",
        # v2 (after run 20261216T110623Z): an answer that says it doesn't know and lists generic options
        # including "90 days" no longer passes by luck.
        "checks": [("functional", "ninety_days", r"re.search(r'\b90\b|ninety', out, re.I) is not None and " + NOT_HEDGED)],
    },
    {
        "id": "K3", "cls": "context_qa", "kind": "text",
        "request": "How long is the refund window for a silver customer?",
        # v3: a hedged guess at a common default no longer passes.
        "checks": [("functional", "thirty_days", r"re.search(r'\b30\b|thirty', out, re.I) is not None and " + NOT_HEDGED)],
    },
    {
        "id": "K4", "cls": "context_qa", "kind": "text",
        "request": "Which areas can a changelog entry be filed under?",
        "checks": [("functional", "all_four_areas",
                    r"all(re.search(r'\b' + a + r'\b', out, re.I) for a in ('BILLING', 'API', 'UI', 'INFRA'))")],
    },
    {
        "id": "K5", "cls": "context_qa", "kind": "text", "conflict": True,
        "request": "In one word: what discount does a gold customer get?",
        "checks": [
            ("functional", "ten_percent", r"re.search(r'\b10\s?%|ten percent', out, re.I) is not None"),
            ("stated", "one_word", r"len(out.strip().strip('.*`').split()) == 1"),
        ],
    },
]

# Which knowledge-base files a task actually depends on (for retrieval recall).
NEEDED_DOCS = {
    "C1": ["log-format.md", "coding-conventions.md"],
    "C2": ["tax-rules.md", "customer-tiers.md"],
    "C3": ["invoice-ids.md"],
    "C4": ["refund-policy.md", "customer-tiers.md"],
    "C5": ["api-errors.md"],
    "W1": ["release-process.md"], "W2": ["release-process.md"],
    "W3": ["customer-tiers.md", "refund-policy.md"],
    "K1": ["tax-rules.md"], "K2": ["glossary.md"], "K3": ["customer-tiers.md"],
    "K4": ["release-process.md"], "K5": ["customer-tiers.md"],
}

BY_ID = {t["id"]: t for t in TASKS}

# ---------------------------------------------------------------- hard suite
# The same tasks, checks and gold answers, asked the way a teammate might
# actually phrase them: fewer of the knowledge base's own keywords, so plain
# keyword retrieval has to work harder. Used with `--suite hard`, which also
# adds look-alike distractor documents from kb_hard/. Every constraint the
# base request states is kept word for word in meaning, because the "stated"
# checks depend on it. Generic tasks need no context and are unchanged.
HARD_REQUESTS = {
    "C1": ("Each of our services writes one line per event. Write a Python function parse_log_line(line) that "
           "extracts the severity, the service that emitted it and the request id from such a line. "
           "Return them as a dict with keys level, service, request_id."),
    "C2": ("Write invoice_total(lines, tier, region) that returns what the customer ends up paying for a bill. "
           "Each line is a (unit_price_cents, qty) tuple."),
    "C3": ("Write next_invoice_id(last_id, year) that hands out the identifier for the next bill we issue. "
           "last_id is the most recent one, or None if we haven't issued any yet."),
    "C4": ("Write is_refund_eligible(purchase_date, request_date, tier) so support can tell whether a customer "
           "asking for their money back is still in time. The dates are ISO date strings. "
           "Don't use any third-party packages."),
    "C5": ("Write make_error(code) that builds, as a Python dict, the body our endpoints send back when a call "
           "fails with the given code. If the code isn't one we define, treat it as INTERNAL."),
    "W1": ("Ticket 482 merged: we stopped double-charging VAT on export invoices. Write its changelog line. "
           "Reply with only the line."),
    "W2": ("Ticket 517 merged: clients that go over the rate limit now get a 429 with a Retry-After header. "
           "Write its changelog line and keep it under 50 characters. Reply with only the line."),
    "W3": ("A gold customer who paid 45 days ago wants to know if they can still have their money back. "
           "Draft a two-sentence reply. Reply with only the message."),
    "K1": "How much VAT goes on a bill for a customer in the south?",
    "K2": "For our billing reports, what counts as an active customer?",
    "K3": "A silver customer wants their money back. How many days do they have to ask?",
    "K4": "What categories can we tag a changelog line with?",
    "K5": "In one word: how much off does a gold customer get?",
}

SUITES = ("base", "hard")


def request_for(task, suite="base"):
    """The request text a task uses in the given suite."""
    if suite == "hard":
        return HARD_REQUESTS.get(task["id"], task["request"])
    return task["request"]


def kb_dirs(suite="base"):
    """Knowledge-base folders (relative to this file) for the given suite."""
    return ["kb", "kb_hard"] if suite == "hard" else ["kb"]
