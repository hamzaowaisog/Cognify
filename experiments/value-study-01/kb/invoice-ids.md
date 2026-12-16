# Invoice numbering

Invoice IDs look like `INV-<year>-<sequence>`, for example `INV-2026-00042`.

- The sequence is 5 digits, zero-padded.
- The sequence restarts at 00001 every calendar year.
- The first invoice of a year is therefore `INV-<year>-00001`.
