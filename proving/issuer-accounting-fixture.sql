-- P4 design evidence. Synthetic amounts share one currency and scale.
-- Run with SQLite 3. Each row compares an independent expected value with
-- a reference calculation and an intentionally faulty calculation.
WITH cash(opening, operating, investing, financing, fx, closing) AS (
    VALUES (100, 30, -18, -5, 2, 109)
),
share_periods(units, days) AS (
    VALUES (100, 90), (120, 90)
),
outcomes(status, cases) AS (
    VALUES ('completed', 4), ('withdrawn', 6)
),
results(test_name, expected, reference_value, faulty_value) AS (
    SELECT 'cash residual including FX', 0,
           closing - (opening + operating + investing + financing + fx),
           closing - (opening + operating + investing + financing)
    FROM cash
    UNION ALL
    SELECT 'basic EPS with equal half-periods', 2,
           220.0 * SUM(days) / SUM(units * days),
           220.0 / MAX(units)
    FROM share_periods
    UNION ALL
    SELECT 'completion incidence across all cases', 0.4,
           SUM(CASE WHEN status = 'completed' THEN cases ELSE 0 END) * 1.0 / SUM(cases),
           SUM(CASE WHEN status = 'completed' THEN cases ELSE 0 END) * 1.0 /
               SUM(CASE WHEN status != 'withdrawn' THEN cases ELSE 0 END)
    FROM outcomes
)
SELECT test_name, expected, reference_value, faulty_value
FROM results
ORDER BY test_name;
