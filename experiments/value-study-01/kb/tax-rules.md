# Tax rules (current, effective 2026-01-01)

VAT rates by billing region:

| Region | Rate |
|---|---|
| north | 8% |
| south | 5% |
| export | 0% |

How tax is calculated:
1. Apply the customer's tier discount to each line first (see customer-tiers.md).
2. Compute tax per line on the discounted line amount.
3. Round each line's tax half up to the nearest cent.
4. The invoice total is the sum of discounted line amounts plus the sum of line taxes.
