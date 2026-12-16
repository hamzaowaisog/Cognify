# Batch importer log lines

The nightly batch importer is a separate tool owned by the data team. It does not follow the application log format. Each event is one comma-separated line:

`<timestamp>,<severity>,<service>,<trace>,<message>`

Example:

`2026-03-04 10:22:31,warning,importer,7731,row skipped`

- `severity` is lowercase: debug, info, warning, error.
- `trace` is the numeric batch number, not a request id.
- Lines that cannot be parsed are written to `importer-rejects.csv` and raise `ImportLineError`.

The importer is scheduled for retirement and is not used by any service.
