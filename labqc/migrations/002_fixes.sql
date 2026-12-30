-- Whether the lab gave the target itself or it came from the first 20 results.
ALTER TABLE target ADD COLUMN assigned INTEGER NOT NULL DEFAULT 0;

-- What the lab did about a rejected run. Rows are only added, never changed.
CREATE TABLE fix (
    test        TEXT NOT NULL,
    measured_at TEXT NOT NULL,
    cause       TEXT NOT NULL,
    action      TEXT NOT NULL,
    initials    TEXT NOT NULL,
    fixed_at    TEXT NOT NULL,
    PRIMARY KEY (test, measured_at)
);
