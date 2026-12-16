# Release process: changelog entries

Each merged ticket gets one changelog line in this exact format:

`- [AREA] Summary (#TICKET)`

- AREA is one of: BILLING, API, UI, INFRA.
- Summary is in the imperative mood ("Fix", "Add", "Remove"), with no trailing period.
- The whole line is at most 72 characters.
