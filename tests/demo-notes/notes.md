# Cognify notes

Made-up decisions and notes for the Shelfwise test project (tests only), with one replaced decision.

## d0 · decision · 2026-01-03 · Late fees are charged per week
about: loans

A loan's late fee is charged once per week late.

## d1 · decision · 2026-01-05 · Late fees are charged per day and rounded once
about: loans, lateFee
replaces: d0

A late fee is the daily fee times the days late, rounded once with roundMoney() when it is charged; never round each
day's fee. The total due adds the rounded late fee to what was due before.

## d2 · decision · 2026-01-06 · A member can never approve their own damaged return
about: book-returns

Damaged returns wait for a librarian's approval, and the member who returned the book can't approve it, whatever
their role.

## n1 · note · 2026-01-07 · Catalog search results are cached for five minutes
about: catalog-search

Search results are cached for five minutes, so a new book can take that long to show up in search.
