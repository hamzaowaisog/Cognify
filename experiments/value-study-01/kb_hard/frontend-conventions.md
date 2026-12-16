# Frontend conventions

These apply to the TypeScript web app only, not to backend Python.

- Amounts arriving from the API are converted to decimal strings such as "12.50" for display.
- Dates are shown as `DD MMM YYYY` in the user's time zone.
- Parsers in the web app throw a `ParseError` on bad input so the UI can show a message.
- npm packages are allowed after a licence check.
