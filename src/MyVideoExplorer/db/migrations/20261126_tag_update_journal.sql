-- @migration
-- db: tag_catalog
-- purpose: Persist recoverable cross-database tag updates

CREATE TABLE IF NOT EXISTS tag_update_journal (
    operation_id VARCHAR PRIMARY KEY,
    payload VARCHAR NOT NULL
);