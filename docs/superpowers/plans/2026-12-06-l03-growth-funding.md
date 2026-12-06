# L03 Growth Funding Implementation Plan

**Goal** Check the plan's steady-state industrial growth identity using explicit reinvestment, cash and timing evidence.

**Spec** MASTER_PLAN.md §34.2 L03. Use annual NOPAT and an incremental return measured on the funding of the next annual growth step. Compare the required reinvestment to the stated reinvestment and report cash remaining or additional funding required.

1. Test the 100 / 4% / 10% reference case and its zero-reinvestment counterexample, cash funding gaps, incompatible timing, lender cases and future assumptions.
2. Implement the arithmetic in `engines/growth_funding.py`. Keep unsupported cases and missing disclosures visible.
3. Verify and commit the synthetic contract before starting L04. Forecast integration and independent real-data validation remain open.
