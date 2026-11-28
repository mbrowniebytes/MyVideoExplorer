-- @migration
-- db: filter_catalog
-- purpose: Track one-time filter catalog data migrations

CREATE TABLE IF NOT EXISTS filter_data_migrations (
    migration_key TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);