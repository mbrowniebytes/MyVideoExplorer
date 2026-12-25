from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict
from xml.etree import ElementTree as ET

from PySide6.QtGui import QColor, QImage

from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class _MovieMetadata(TypedDict):
    title: str
    year: int
    plot: str
    score: str
    rated: str
    runtime: int
    tags: list[str]
    genres: list[str]
    directors: list[str]
    actors: list[str]


_DATASET_MARKER = ".myvideoexplorer-performance-dataset.json"
_DATASET_FORMAT = "myvideoexplorer-performance-dataset-v1"
_DEFAULT_COUNT = 10_000
_DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "tmp" / "performance"


def _positive_int(value: str) -> int:
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("count must be greater than zero")
    return count


def _poster_jpeg() -> bytes:
    image = QImage(1, 1, QImage.Format.Format_RGB32)
    image.fill(QColor("#444444"))
    with TemporaryDirectory(prefix="mve-performance-poster-") as temp_dir:
        poster_path = Path(temp_dir) / "poster.jpg"
        if not image.save(str(poster_path)):
            raise OSError("Unable to encode the test poster as JPEG.")
        return poster_path.read_bytes()


def _movie_metadata(index: int) -> _MovieMetadata:
    year = 1980 + index % 46
    title = f"Performance Movie {index:05d}"
    return {
        "title": title,
        "year": year,
        "plot": f"Mock plot for {title}.",
        "score": f"{6 + index % 40 / 10:.1f}",
        "rated": "PG-13",
        "runtime": 90 + index % 60,
        "tags": ["performance", f"batch-{index % 10}"],
        "genres": ["Drama", "Science Fiction" if index % 2 else "Adventure"],
        "directors": [f"Director {index % 100:03d}"],
        "actors": [f"Actor {index % 500:03d}"],
    }


def _write_movie_nfo(folder: Path, metadata: _MovieMetadata) -> None:
    movie = ET.Element("movie")
    for field, value in (
        ("title", metadata["title"]),
        ("year", metadata["year"]),
        ("plot", metadata["plot"]),
        ("mpaa", metadata["rated"]),
        ("runtime", metadata["runtime"]),
    ):
        ET.SubElement(movie, field).text = str(value)
    ET.SubElement(movie, "rating").text = str(metadata["score"])
    for genre in metadata["genres"]:
        ET.SubElement(movie, "genre").text = genre
    for tag in metadata["tags"]:
        ET.SubElement(movie, "tag").text = tag
    for director in metadata["directors"]:
        ET.SubElement(movie, "director").text = director
    for name in metadata["actors"]:
        actor = ET.SubElement(movie, "actor")
        ET.SubElement(actor, "name").text = name

    ET.indent(movie, space="  ")
    ET.ElementTree(movie).write(
        folder / "movie.nfo", encoding="utf-8", xml_declaration=True
    )


def _clear_previous_dataset(output: Path) -> None:
    marker = output / _DATASET_MARKER
    if not marker.is_file() or marker.is_symlink():
        raise FileExistsError(
            f"Refusing to replace unrecognized output directory: {output}"
        )
    try:
        marker_data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid dataset marker at '{marker}': {error}") from error
    if marker_data.get("format") != _DATASET_FORMAT:
        raise FileExistsError(
            f"Refusing to replace unrecognized output directory: {output}"
        )

    media_dir = output / "media"
    if media_dir.is_symlink():
        raise ValueError(f"Refusing to replace symlink: {media_dir}")
    if media_dir.exists():
        if not media_dir.is_dir():
            raise ValueError(f"Refusing to replace unexpected path: {media_dir}")
        shutil.rmtree(media_dir)

    for database_path in (output / "media.db", output / "media.db.wal"):
        if database_path.is_symlink():
            raise ValueError(f"Refusing to replace symlink: {database_path}")
        if database_path.exists():
            if not database_path.is_file():
                raise ValueError(
                    f"Refusing to replace unexpected path: {database_path}"
                )
            database_path.unlink()


def generate_dataset(
    output_path: Path, count: int = _DEFAULT_COUNT, *, replace_existing: bool = False
) -> tuple[Path, Path, Path]:
    """Create a media database and matching mock movie folders."""
    if count < 1:
        raise ValueError("count must be greater than zero")

    unresolved_output = output_path.expanduser()
    if unresolved_output.is_symlink():
        raise ValueError(f"Refusing to write through a symlink: {unresolved_output}")
    output = unresolved_output.resolve()
    if output.exists() and not output.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {output}")

    if output.exists() and any(output.iterdir()):
        if not replace_existing:
            raise FileExistsError(
                f"Output directory is not empty; use --force for a generated "
                f"dataset: {output}"
            )
        _clear_previous_dataset(output)

    output.mkdir(parents=True, exist_ok=True)
    marker = output / _DATASET_MARKER
    marker.write_text(
        json.dumps({"format": _DATASET_FORMAT, "count": count}, indent=2) + "\n",
        encoding="utf-8",
    )

    media_dir = output / "media"
    media_dir.mkdir()
    poster_data = _poster_jpeg()
    media_records: list[dict[str, object]] = []

    for index in range(1, count + 1):
        metadata = _movie_metadata(index)
        movie_dir = media_dir / f"movie-{index:05d}"
        movie_dir.mkdir()
        video_path = movie_dir / "movie.mp4"
        video_path.touch()
        (movie_dir / "poster.jpg").write_bytes(poster_data)
        _write_movie_nfo(movie_dir, metadata)
        media_records.append(
            {
                "file_path": FileUtils.normalize_path(video_path),
                "type": "video",
                "metadata": metadata,
            }
        )

    database_path = output / "media.db"
    db_util = DbScanUtil(FileUtils.normalize_path(database_path))
    db_util.save_media(
        media_records,
        FileUtils.normalize_path(media_dir),
        stats={
            "media_path": FileUtils.normalize_path(media_dir),
            "subfolders_count": count,
            "files_count": count * 3,
            "images_count": count,
            "videos_count": count,
            "nfo_count": count,
            "other_count": 0,
            "last_scanned": dt.datetime.now(dt.UTC),
        },
        require_files=True,
    )
    return output, database_path, media_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate mock media data for performance testing."
    )
    parser.add_argument(
        "--count",
        type=_positive_int,
        default=_DEFAULT_COUNT,
        help=f"number of mock movies to create (default: {_DEFAULT_COUNT})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_OUTPUT,
        help=f"output directory (default: {_DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace generated files in a directory created by this tool",
    )
    args = parser.parse_args()

    try:
        output, database_path, media_dir = generate_dataset(
            args.output, args.count, replace_existing=args.force
        )
    except FileExistsError as error:
        parser.error(str(error))

    print(f"Created {args.count:,} mock movies.")
    print(f"Output: {output}")
    print(f"Database: {database_path}")
    print(f"Media folders: {media_dir}")


if __name__ == "__main__":
    main()
