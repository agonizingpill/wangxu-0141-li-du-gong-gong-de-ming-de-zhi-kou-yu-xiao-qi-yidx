CREATE TABLE repair_notices_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    period INTEGER NOT NULL CHECK(period BETWEEN 1 AND 1000000000),
    issued_on TEXT NOT NULL,
    grouping TEXT NOT NULL CHECK(grouping IN ('street','work')),
    member_count INTEGER NOT NULL CHECK(member_count >= 0),
    household_count INTEGER NOT NULL CHECK(household_count >= 0),
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES repair_notices_revisions (ref, revision)
);
CREATE INDEX repair_notices_unwithdrawn_reference ON repair_notices_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX repair_notices_by_period ON repair_notices_revisions (period, ref, revision DESC);
CREATE VIEW repair_notices_current AS
    SELECT r.* FROM repair_notices_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM repair_notices_revisions AS v WHERE v.ref=r.ref
    );

CREATE TABLE repair_notice_members (
    ref TEXT NOT NULL,
    revision INTEGER NOT NULL,
    slip_ref TEXT NOT NULL,
    slip_revision INTEGER NOT NULL,
    household TEXT NOT NULL,
    group_key TEXT NOT NULL,
    PRIMARY KEY (ref, revision, slip_ref),
    FOREIGN KEY (ref, revision) REFERENCES repair_notices_revisions (ref, revision),
    FOREIGN KEY (slip_ref, slip_revision) REFERENCES readbacks_revisions (ref, revision)
);
CREATE INDEX repair_notice_members_by_notice ON repair_notice_members (ref, revision);
