-- @migration
-- db: media
-- purpose: Track successful ffprobe completion independently of video streams
ALTER TABLE media_file ADD COLUMN IF NOT EXISTS ffprobe_scanned_at TIMESTAMPTZ;
UPDATE media_file
SET ffprobe_scanned_at = CURRENT_TIMESTAMP
WHERE id IN (
    SELECT media_file_id FROM media_file_video
    UNION
    SELECT media_file_id FROM media_file_audio
    UNION
    SELECT media_file_id FROM media_file_subtitle
);