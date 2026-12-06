# L04 Valuation Basis Implementation Plan

**Goal** Discount an explicit series of annual cash flows only against a valuation rate expressed on the same claimant, cash unit, currency and price basis.

**Spec** MASTER_PLAN.md §34.2 L04. Keep mandate hurdle rates separate from valuation rate estimates. Make a single explicit Fisher conversion available for discount rates. Keep dated tax assumptions and an optional enterprise-to-equity bridge visible to reviewers.

1. Test enterprise PV 100 from a one-year 110 cash flow at 10%, the equity bridge, and refusal of incompatible bases, timestamps, periods and tax evidence. Cover a real-to-nominal rate conversion and refusal of a second conversion.
2. Implement the offline case and result in `engines/valuation_basis.py`. Use exact fractions for discount factors and comparisons with explicit output rounding. Apply no assumption by implication.
3. Verify and commit the synthetic contract. Valuation engine integration and real forecast admission remain open.

## Arithmetic and evidence

For a forecast amount `C` paid after `n` full annual periods, rolling its present value forward at annual rate `r` gives `PV × (1 + r)^n = C`. The implementation solves each dated flow for `PV` and sums the results. The reference uses `110 / 1.10 = 100`.

One unit of real purchasing power compounded at real rate `r` grows by `1 + r`. Nominal prices grow by `1 + π` over that same period, where `π` is inflation. The nominal growth factor is the product. Recover the real factor by division and subtract one to return to a rate. The conversion retains both original rate and inflation source clocks. The annual cash-flow input already specifies its price basis, so the discount operation applies no second inflation adjustment.

An enterprise present value covers operating assets before financial claims. In the fixture, add 10 excess cash and 5 non-operating assets, then subtract 20 debt, 3 non-controlling interests and 2 other claims to reach equity value 90. Tax assumptions accompany after-tax forecasts as dated metadata. The calculation does not levy tax again. Cross-currency conversions, stubs, mid-year timing and terminal values remain outside this first annual contract.
