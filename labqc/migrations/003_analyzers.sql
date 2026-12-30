-- The same test can run on more than one analyzer. Results from before this have an empty name.
DROP VIEW monthly_summary;

CREATE TABLE new_result (
    test        TEXT NOT NULL,
    analyzer    TEXT NOT NULL,
    level       INTEGER NOT NULL,
    lot         TEXT NOT NULL,
    measured_at TEXT NOT NULL,
    value       REAL NOT NULL,
    PRIMARY KEY (test, analyzer, level, measured_at)
);
INSERT INTO new_result SELECT test, '', level, lot, measured_at, value FROM control_result;
DROP TABLE control_result;
ALTER TABLE new_result RENAME TO control_result;

CREATE TABLE new_target (
    test     TEXT NOT NULL,
    analyzer TEXT NOT NULL,
    level    INTEGER NOT NULL,
    lot      TEXT NOT NULL,
    mean     REAL NOT NULL,
    sd       REAL NOT NULL CHECK (sd > 0),
    assigned INTEGER NOT NULL,
    PRIMARY KEY (test, analyzer, level, lot)
);
INSERT INTO new_target SELECT test, '', level, lot, mean, sd, assigned FROM target;
DROP TABLE target;
ALTER TABLE new_target RENAME TO target;

CREATE TABLE new_fix (
    test        TEXT NOT NULL,
    analyzer    TEXT NOT NULL,
    measured_at TEXT NOT NULL,
    cause       TEXT NOT NULL,
    action      TEXT NOT NULL,
    initials    TEXT NOT NULL,
    fixed_at    TEXT NOT NULL,
    PRIMARY KEY (test, analyzer, measured_at)
);
INSERT INTO new_fix SELECT test, '', measured_at, cause, action, initials, fixed_at FROM fix;
DROP TABLE fix;
ALTER TABLE new_fix RENAME TO fix;

-- One row per test, analyzer, level, lot and month, for reports.
CREATE VIEW monthly_summary AS
WITH monthly AS (
    SELECT test, analyzer, level, lot, substr(measured_at, 1, 7) AS month,
           count(*) AS results, avg(value) AS mean,
           -- SQLite has no standard deviation function.
           CASE WHEN count(*) > 1 THEN
               sqrt(max(0, (sum(value * value) - count(*) * avg(value) * avg(value))
                    / (count(*) - 1)))
           END AS sd
    FROM control_result
    GROUP BY test, analyzer, level, lot, month
)
SELECT m.test, m.analyzer, m.level, m.lot, m.month, m.results,
       round(m.mean, 3) AS mean,
       round(100 * m.sd / m.mean, 2) AS cv_percent,
       round(100 * (m.mean - t.mean) / t.mean, 2) AS drift_percent
FROM monthly AS m
LEFT JOIN target AS t USING (test, analyzer, level, lot);
