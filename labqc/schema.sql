CREATE TABLE IF NOT EXISTS control_result (
    test        TEXT NOT NULL,
    level       INTEGER NOT NULL,
    lot         TEXT NOT NULL,
    measured_at TEXT NOT NULL,
    value       REAL NOT NULL,
    PRIMARY KEY (test, level, measured_at)
);

-- The mean and SD each lot is judged against: the assigned ones, or its first 20 results.
CREATE TABLE IF NOT EXISTS target (
    test  TEXT NOT NULL,
    level INTEGER NOT NULL,
    lot   TEXT NOT NULL,
    mean  REAL NOT NULL,
    sd    REAL NOT NULL CHECK (sd > 0),
    PRIMARY KEY (test, level, lot)
);

-- One row per test, level, lot and month, for reports.
DROP VIEW IF EXISTS monthly_summary;
CREATE VIEW monthly_summary AS
WITH monthly AS (
    SELECT test, level, lot, substr(measured_at, 1, 7) AS month,
           count(*) AS results, avg(value) AS mean,
           -- SQLite has no standard deviation function.
           CASE WHEN count(*) > 1 THEN
               sqrt(max(0, (sum(value * value) - count(*) * avg(value) * avg(value))
                    / (count(*) - 1)))
           END AS sd
    FROM control_result
    GROUP BY test, level, lot, month
)
SELECT m.test, m.level, m.lot, m.month, m.results,
       round(m.mean, 3) AS mean,
       round(100 * m.sd / m.mean, 2) AS cv_percent,
       round(100 * (m.mean - t.mean) / t.mean, 2) AS drift_percent
FROM monthly AS m
LEFT JOIN target AS t USING (test, level, lot);
