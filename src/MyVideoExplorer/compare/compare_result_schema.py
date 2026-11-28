from __future__ import annotations

COMPARE_RESULT_SCHEMA: tuple[tuple[str, str], ...] = (
    ("row_id", "BIGINT PRIMARY KEY"),
    ("local_file_path", "TEXT"),
    ("compare_file_path", "TEXT"),
    ("local_title", "TEXT"),
    ("compare_title", "TEXT"),
    ("match_score", "INTEGER"),
    ("status", "TEXT"),
    ("confidence", "DOUBLE"),
    ("local_width", "INTEGER"),
    ("local_height", "INTEGER"),
    ("local_codec", "TEXT"),
    ("local_bitrate", "BIGINT"),
    ("local_audio_channels", "INTEGER"),
    ("local_audio_bitrate", "BIGINT"),
    ("local_has_subtitles", "BOOLEAN"),
    ("local_file_size", "BIGINT"),
    ("compare_width", "INTEGER"),
    ("compare_height", "INTEGER"),
    ("compare_codec", "TEXT"),
    ("compare_bitrate", "BIGINT"),
    ("compare_audio_channels", "INTEGER"),
    ("compare_audio_bitrate", "BIGINT"),
    ("compare_has_subtitles", "BOOLEAN"),
    ("compare_file_size", "BIGINT"),
)

COMPARE_RESULT_COLUMNS = tuple(name for name, _ in COMPARE_RESULT_SCHEMA)
COMPARE_RESULT_VALUE_COLUMNS = COMPARE_RESULT_COLUMNS[1:]
COMPARE_RESULT_PROJECTION = ", ".join(COMPARE_RESULT_COLUMNS)
COMPARE_RESULT_COLUMN_INDEX = {
    column: index for index, column in enumerate(COMPARE_RESULT_COLUMNS)
}

CREATE_COMPARE_RESULTS_SQL = (
    "CREATE TABLE compare_results ("
    + ", ".join(f"{name} {sql_type}" for name, sql_type in COMPARE_RESULT_SCHEMA)
    + ")"
)
INSERT_COMPARE_RESULTS_SQL = (
    f"INSERT INTO compare_results ({COMPARE_RESULT_PROJECTION}) "
    f"VALUES ({', '.join('?' for _ in COMPARE_RESULT_COLUMNS)})"
)
