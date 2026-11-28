-- @migration
-- db: media
-- purpose: Record file modification time for scan metadata invalidation
ALTER TABLE media_file ADD COLUMN IF NOT EXISTS file_mtime_ns BIGINT;