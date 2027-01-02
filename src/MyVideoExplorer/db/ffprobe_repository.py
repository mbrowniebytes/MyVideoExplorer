from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from MyVideoExplorer.db import db_migrations, db_query
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats


class FfprobeRepository:
    """Own ffprobe metadata schema reads and writes."""

    def __init__(
        self,
        db_path: str,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.db_path = db_path
        self.db_service = db_service or MediaDatabaseService()

    def ensure_schema(self) -> None:
        db_migrations.DbMigrations(
            self.db_path,
            db_service=self.db_service,
        ).run_migrations()

    def list_video_files(
        self, video_extensions: Sequence[str]
    ) -> list[tuple[int, str]]:
        with self.db_service.connect(self.db_path) as connection:
            rows = connection.execute(
                db_query.DbQuery.MediaFile.SELECT_VIDEO_FILES,
                (list(video_extensions),),
            ).fetchall()
        return [(int(row[0]), str(row[1])) for row in rows]

    def get_scanned_file_ids(self) -> set[int]:
        with self.db_service.connect(self.db_path) as connection:
            rows = connection.execute(
                db_query.DbQuery.FfprobeVideo.SELECT_SCANNED_IDS
            ).fetchall()
        return {int(row[0]) for row in rows}

    def get_stats(self) -> FfprobeStats:
        with self.db_service.connect(self.db_path) as connection:
            row = connection.execute(db_query.DbQuery.FfprobeStats.SELECT).fetchone()
        if row is None:
            raise RuntimeError(f"No ffprobe statistics returned for {self.db_path}")
        return FfprobeStats(*row)

    def replace_probe_result(
        self,
        media_file_id: int,
        video_rows: list[tuple[Any, ...]],
        audio_rows: list[tuple[Any, ...]],
        subtitle_rows: list[tuple[Any, ...]],
    ) -> None:
        id_generator = SnowflakeIdGenerator()
        video_rows = [(id_generator.generate(), *row) for row in video_rows]
        audio_rows = [(id_generator.generate(), *row) for row in audio_rows]
        subtitle_rows = [(id_generator.generate(), *row) for row in subtitle_rows]

        with self.db_service.connect(self.db_path) as connection:
            try:
                connection.begin()
                connection.execute(
                    db_query.DbQuery.FfprobeVideo.DELETE_BY_FILE,
                    (media_file_id,),
                )
                connection.execute(
                    db_query.DbQuery.FfprobeAudio.DELETE_BY_FILE,
                    (media_file_id,),
                )
                connection.execute(
                    db_query.DbQuery.FfprobeSubtitle.DELETE_BY_FILE,
                    (media_file_id,),
                )
                for row in video_rows:
                    connection.execute(db_query.DbQuery.FfprobeVideo.UPSERT, row)
                for row in audio_rows:
                    connection.execute(db_query.DbQuery.FfprobeAudio.UPSERT, row)
                for row in subtitle_rows:
                    connection.execute(db_query.DbQuery.FfprobeSubtitle.UPSERT, row)
                connection.execute(
                    "UPDATE media_file SET ffprobe_scanned_at = CURRENT_TIMESTAMP "
                    "WHERE id = ?",
                    (media_file_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def delete_meta_for_file(self, media_file_id: int) -> None:
        with self.db_service.connect(self.db_path) as connection:
            try:
                connection.begin()
                connection.execute(
                    db_query.DbQuery.FfprobeVideo.DELETE_BY_FILE,
                    (media_file_id,),
                )
                connection.execute(
                    db_query.DbQuery.FfprobeAudio.DELETE_BY_FILE,
                    (media_file_id,),
                )
                connection.execute(
                    db_query.DbQuery.FfprobeSubtitle.DELETE_BY_FILE,
                    (media_file_id,),
                )
                connection.execute(
                    "UPDATE media_file SET ffprobe_scanned_at = NULL WHERE id = ?",
                    (media_file_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
