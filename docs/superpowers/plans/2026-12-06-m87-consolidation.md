# M87 Consolidation Implementation Plan

**Goal** Reconstruct a small directly controlled group with sourced, dated financial inputs and explicit eliminations. Preserve a reported consolidated total as its own basis.

**Spec** MASTER_PLAN.md §33.1. Add `engines/consolidation.py` using `AccountingScopeMeta`. Verify control comes from a declared source, the input flow covers exactly the control window being attributed, and every included flow has the same currency, units and accounting framework. Use a separate equity-method bridge, since an associate's earnings and gross turnover have different treatment. [Ind AS 110](https://www.mca.gov.in/Ministry/pdf/IndAS110_2020_10112020.pdf) · [IAS 28 reference](https://www.ifrs.org/issued-standards/list-of-standards/ias-28-investments-in-associates-and-joint-ventures/)

1. Test mid-period acquisition and loss of control, changed ownership, intragroup sales, already consolidated totals, an associate, and incompatible or missing evidence.
2. Implement the offline bridge and preserve the supplied perimeter, flow intervals, accounting basis and reconciliation terms with the result. Require the caller to supply reviewed profit effects and matching equity-method amounts.
3. Run the complete checks, document the limits of the direct-member model and commit before continuing.

For reconstruction, provide the independently reviewed list of expected members and effective ownership windows. Supply each member's actual financial flow for its window, without spreading annual earnings by day. Declare the parent profit normalisation, including a zero adjustment if the parent result already excludes investee income that will be recognised separately. Use a stable elimination ID for each transaction or reviewed aggregate, and tie any non-controlling interest adjustment to an affected partially owned member within its control window.

A reported consolidated result is read from its own dated disclosure and included-member list. Supplemental member or associate figures never add to it. The associate bridge retains supplemental presentation revenue for inspection and contributes only the supported equity-method profit share to reconstructed group profit.

This core checks direct members, uses supplied effective interests and preserves evidence references and cutoff times. Automating indirect ownership, acquisition and disposal accounting, source validation and the comparison against real disclosures remain integration work.
