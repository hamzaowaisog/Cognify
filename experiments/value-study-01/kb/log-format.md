# Application log format

Every service writes one log line per event, pipe-delimited, with exactly five fields:

`<timestamp>|<level>|svc=<service>|req=<request_id>|msg=<message>`

Example:

`2026-03-04T10:22:31Z|WARN|svc=billing|req=ab12f9|msg=retrying charge`

- `level` is one of DEBUG, INFO, WARN, ERROR.
- `request_id` is lowercase hex, 6 to 12 characters.
- The message may itself contain `|`; only the first four pipes are separators.
