-- P6 design evidence only: fictional data, no production inference.
-- Eleven rows: expected is an independently specified oracle. faulty_value
-- demonstrates a plausible calculation error; NULL means undefined.
WITH intervals(name, lower_value, upper_value, observed, alpha, expected) AS (
    VALUES ('narrow interval hit', 9.0, 11.0, 10.0, 0.2, 2.0),
           ('wide interval hit', 0.0, 20.0, 10.0, 0.2, 20.0),
           ('narrow interval upper miss', 9.0, 11.0, 15.0, 0.2, 42.0),
           ('narrow interval lower miss', 9.0, 11.0, 5.0, 0.2, 42.0)
),
family(input_position, claim_id, p, expected, expected_reject) AS (
    VALUES (1, 'b', 0.03, 0.06, 0), (2, 'a', 0.01, 0.03, 1),
           (3, 'c', 0.04, 0.06, 0)
),
ranked AS (
    SELECT claim_id, p,
           ROW_NUMBER() OVER (ORDER BY p, claim_id) AS rank,
           COUNT(*) OVER () AS family_size
    FROM family
),
holm AS (
    SELECT claim_id,
           MIN(1.0, MAX((family_size + 1 - rank) * p) OVER (
               ORDER BY rank ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
           )) AS adjusted
    FROM ranked
),
regimes(name, eligible, issued, resolved_issued, contained) AS (
    VALUES ('calm', 80, 80, 80, 80), ('stress', 20, 0, 0, 0)
),
all_issued_regimes(name, resolved_issued, contained) AS (
    VALUES ('calm', 80, 80), ('stress', 20, 0)
),
special_sets(kind, valid_issued, contained, score_status) AS (
    VALUES ('empty', 1, 0, 'undefined'), ('whole_line', 1, 1, 'infinite'),
           ('point_hit', 1, 1, 'finite'), ('abstained', 0, NULL, 'absent'),
           ('invalid', 0, NULL, 'invalid')
),
results(test_name, expected, reference_value, faulty_value) AS (
    SELECT name, expected,
           (upper_value - lower_value) + (2.0 / alpha) *
               (MAX(lower_value - observed, 0.0) + MAX(observed - upper_value, 0.0)),
           -- Coverage-only miss loss ignores interval width and miss distance.
           CASE WHEN observed BETWEEN lower_value AND upper_value THEN 0.0 ELSE 1.0 END
    FROM intervals
    UNION ALL
    -- Compare the full adjusted vector and decision mask by stable identity
    -- after ranking a deliberately permuted input. Zero mismatches is correct.
    SELECT 'Holm family values and decisions', 0.0,
           SUM(CASE WHEN ABS(h.adjusted - f.expected) > 1e-12
                    OR (h.adjusted <= 0.05) != f.expected_reject THEN 1 ELSE 0 END),
           SUM(CASE WHEN ABS(f.p - f.expected) > 1e-12
                    OR (f.p <= 0.05) != f.expected_reject THEN 1 ELSE 0 END)
    FROM family AS f JOIN holm AS h ON f.claim_id = h.claim_id
    UNION ALL
    -- Exact ONLY for two independent tests with true nulls and size 0.05.
    -- This is not the probability for nested cumulative real-market readouts.
    SELECT 'two independent null looks', 0.0975, 1.0 - 0.95 * 0.95, 0.05
    UNION ALL
    SELECT 'forecast issuance fraction', 0.8,
           SUM(issued) * 1.0 / SUM(eligible),
           SUM(contained) * 1.0 / SUM(resolved_issued)
    FROM regimes
    UNION ALL
    -- Correct regime filtering versus misleading pooled inclusion.
    SELECT 'stress inclusion when all issued', 0.0,
           SUM(CASE WHEN name = 'stress' THEN contained ELSE 0 END) * 1.0 /
               SUM(CASE WHEN name = 'stress' THEN resolved_issued ELSE 0 END),
           SUM(contained) * 1.0 / SUM(resolved_issued)
    FROM all_issued_regimes
    UNION ALL
    SELECT 'stress inclusion when none issued', NULL,
           contained * 1.0 / NULLIF(resolved_issued, 0),
           COALESCE(contained * 1.0 / NULLIF(resolved_issued, 0), 0.0)
    FROM regimes WHERE name = 'stress'
    UNION ALL
    SELECT 'special sets issuance', 0.6,
           SUM(valid_issued) * 1.0 / COUNT(*),
           SUM(valid_issued) * 1.0 / SUM(valid_issued)
    FROM special_sets
    UNION ALL
    -- Must report inclusion 2/3 but block scalar ranking due to undefined loss.
    -- Faulty policy ranks whichever finite-score output happens to remain.
    SELECT 'special sets ranking and inclusion', 0.0,
           CASE WHEN SUM(CASE WHEN valid_issued = 1 AND score_status = 'undefined'
                              THEN 1 ELSE 0 END) > 0
                     AND ABS(SUM(contained) * 1.0 / SUM(valid_issued) - 2.0 / 3) < 1e-12
                     AND SUM(CASE WHEN score_status = 'infinite' THEN 1 ELSE 0 END) = 1
                THEN 0.0 ELSE 1.0 END,
           CASE WHEN SUM(CASE WHEN score_status = 'finite' THEN 1 ELSE 0 END) > 0
                THEN 1.0 ELSE 0.0 END
    FROM special_sets
)
SELECT test_name, expected, reference_value, faulty_value
FROM results
ORDER BY test_name;
