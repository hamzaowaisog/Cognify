# Ledgerly coding conventions

## Language and dependencies
All backend code is Python 3.11. Use only the standard library; third-party packages need an architecture review and are not allowed in utility functions.

## Money
Money is always an integer number of cents. Never use floats for money, not even temporarily. Functions that take or return amounts use cents.

## Parsers
Every `parse_*` function returns `None` when its input is invalid. Parsers never raise exceptions on bad input.

## Dates and times
Dates are ISO 8601 strings (`YYYY-MM-DD`). Timestamps are ISO 8601 in UTC with a trailing `Z`.
