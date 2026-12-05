# Issuer accounting reconciliation (M86, L02, L05)

`src/sanjaya/engines/accounting.py` is an offline arithmetic contract for the first M86, L02
and L05 acceptance cases. It reconciles synthetic statement terms, computes an owner-earnings
interval, compares headline earnings with diluted per-share earnings, and flags a possible
operating-to-investing cash reclassification. It does not authenticate a filing or replace an
independent statement reconciliation.

## Scope metadata

Every bridge takes `AccountingScopeMeta`. The record is frozen and carries:

| Field | Meaning |
| --- | --- |
| `issuer_id` | Reporting entity identifier used by the caller. It is not validated as an ISIN. |
| `basis` | `consolidated` or `standalone`. A comparison across bases needs a separate reconciliation. |
| `currency`, `unit_scale` | Currency and the scale of every amount in the bridge. |
| `period_start`, `period_end` | The reporting period. |
| `known_at` | When the caller knew the source version; it cannot precede `period_end`. |
| `source_vintage` | Version label for the filing or extract. |
| `framework` | Applicable accounting framework, for example `Ind AS`. |
| `sector` | `industrial`, `services`, `bank`, `nbfc` or `insurer`; it selects applicability. |
| `rounding_tolerance` | Declared non-negative absolute residual tolerance. |

`known_at` is a knowledge-time gate, not proof that the source was licensed or that the
framework applied to the issuer on that date. The caller supplies those facts. NaN and
infinity are rejected before arithmetic, rather than being allowed to turn a residual into a
false match.

## Bridges

Each bridge returns one of four statuses: `reconciled`, `unexplained_residual`,
`insufficient_evidence` or `inapplicable`. A reconciled result carries its `AccountingScopeMeta`,
the expected closing amount, the reported amount, the residual, the tolerance and the input
terms. Missing terms produce `insufficient_evidence`; they are never treated as zero.

| Bridge | Equation | Applicability |
| --- | --- | --- |
| Cash | opening cash + operating + investing + financing + FX = closing cash | All sectors |
| Equity | opening equity + earnings + OCI + owner contributions - distributions + other changes = closing equity | All sectors |
| Retained earnings | opening retained earnings + profit - dividends + prior-period adjustments + other changes = closing retained earnings | All sectors |
| PP&E | opening net PP&E + additions + acquisitions - disposals - depreciation - impairment + FX and other = closing net PP&E | All sectors, where the disclosures permit |
| Debt | opening debt + borrowings - repayments + FX and other = closing debt | Industrial, services and NBFC; inapplicable to banks and insurers |

### Cash example

With opening cash 100, operating cash 30, investing cash -18, financing cash -5 and an
exchange effect of 2, the expected closing is 109:

```text
100 + 30 - 18 - 5 + 2 = 109
```

Passing an exchange effect of zero instead leaves a residual of 2. Passing `None` leaves the
term missing and returns `insufficient_evidence`; the two cases are deliberately different.

### Equity and debt examples

Opening equity 100 plus earnings 12 less distributions 4 gives expected closing equity 108.
Opening retained earnings 100 plus profit 12 less dividends 4 plus a prior-period adjustment 1
gives expected closing retained earnings 109. Opening net PP&E 100 plus additions 20 and
acquisitions 5, less disposals 8, depreciation 10 and impairment 2, plus other changes 1 gives
expected closing net PP&E 106. Opening debt 50 plus borrowings 10 less repayments 5 plus other
changes 2 gives expected closing debt 57. The PP&E bridge uses net carrying amounts; additions
exclude acquisitions, and the caller must not count the same amount twice. The debt bridge returns `inapplicable` for a bank or insurer rather than
pretending that the industrial roll-forward is a complete sector equation.

## Owner earnings (L02)

`compute_owner_earnings` keeps reported earnings, eligible non-cash addbacks, the maintenance
capital-spending interval and the required working-capital change separate. It computes:

```text
gross = reported earnings + eligible non-cash addbacks - required working-capital change
owner earnings = gross - maintenance capital spending, using the interval endpoints
```

The documented synthetic case — earnings 100, addbacks 20, maintenance 25–40 and working
capital 5 — returns the interval 75–90. If maintenance capital spending is unknown, the
status is `insufficient_evidence`; depreciation is not substituted silently. The statutory
accounts are unchanged: the result is an analytical interval, not a filed number.

The industrial formula is `inapplicable` to banks, NBFCs and insurers. Those sectors need
their own equations; treating a lender as an industrial cash generator would be false
precision.

## Per-share and cash-classification checks (L05)

`check_earnings_vs_per_share_dilution` compares total earnings growth with the change in
diluted per-share earnings. Prior earnings 100 on 100 diluted shares gives EPS 1; current
earnings 110 on 125 diluted shares gives EPS 0.88. The check flags that EPS fell even though
headline earnings rose. A clean control with 110 earnings on 110 shares keeps EPS at 1 and
does not flag. The check uses caller-supplied prior and current earnings and diluted share
counts. It does not reconstruct weighted-average shares for unequal issue dates, splits, bonus
issues, treasury shares, losses or compound instruments; those L05 cases remain open.

`detect_cash_reclassification` flags an offsetting shift from operating to investing cash
when total cash flow remains fixed within the declared tolerance. A 12 outflow moved from
operations to investing leaves total cash unchanged and changes apparent operating cash flow
by 12. The result requires review and records any `classification_evidence` supplied by the
caller; absent evidence is reported as “not supplied”. It is a review prompt, not an
accusation of misconduct.

## Limits

- The module is arithmetic and eligibility logic. It does not parse XBRL or annual reports, authenticate a source, apply a corporate action, or connect to E2/E12.
- It implements cash, equity, retained-earnings, PP&E and debt bridges. Actual-versus-forecast provenance, bank/insurer-specific equations, E2/E12 integration and a statement parser remain future work.
- `AccountingScopeMeta` records the caller’s reporting basis and knowledge time; it does not prove them. A common unit, scope or period error in the inputs can still reconcile.
- A rounding tolerance is a declared materiality choice. It is not a claim that a residual within tolerance is economically harmless.
- The fixtures are synthetic. No real filing, licensed statement or independent reference calculation has been used.

## Tests

`tests/unit/test_accounting.py` contains 31 tests. They cover the documented cash, equity,
retained-earnings, PP&E and debt cases; missing and non-finite terms; tolerance boundaries; the
L02 interval, missing maintenance and lender applicability; the L05 EPS case, clean controls
and offsetting cash reclassification with and without evidence.

```text
uv run --no-sync pytest tests/unit/test_accounting.py -q
```

Method references: [Ind AS 7](https://www.mca.gov.in/Ministry/pdf/IndAS7_2020_10112020.pdf)
and [Ind AS 33](https://www.mca.gov.in/Ministry/pdf/IndAS33_2020_10112020.pdf), used as
method evidence only. Applicability to a particular filing date and issuer still needs the
verification required by Chapter 33.4.

