-- @migration
-- db: media
-- purpose: Repair metadata columns required by folder filtering in existing media databases

ALTER TABLE media_file
ADD COLUMN IF NOT EXISTS qty_played INTEGER DEFAULT 0;

ALTER TABLE media_file
ADD COLUMN IF NOT EXISTS last_played DATE;

ALTER TABLE media_file
ADD COLUMN IF NOT EXISTS user_tags VARCHAR[] DEFAULT [];