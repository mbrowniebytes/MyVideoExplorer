# Performance test dataset

Generate mock catalog data from the repository root with the project's Python
environment:

```powershell
python test/performance/generate_dataset.py --count 1000
python test/performance/generate_dataset.py --count 10000
```

The default is 10,000 movies. Each entry adds a media database row and a
directory containing an empty `movie.mp4` placeholder, valid `movie.nfo` XML,
and a tiny `poster.jpg`. The generated DuckDB database and media files live in
`tmp/performance/`, which is ignored by Git. No generated data needs to be
committed. Use `--force` to replace an existing dataset created by this tool;
the generator refuses to replace unrecognized output directories. Use
`--output PATH` to select a different location.

## Open review hypothesis profiles

Create the two named fixtures used by the open-review benchmark:

```powershell
python test/performance/generate_dataset.py --count 1000 --output tmp/performance/review-hypotheses-1k
python test/performance/generate_dataset.py --count 10000 --output tmp/performance/review-hypotheses-10k
```

Then profile media history/tag reads and writes, tag counts and catalog rename,
broad search materialization, settings filter import/export, ffprobe aggregate
refreshes, and delayed accessibility-worker refreshes:

```powershell
python test/performance/benchmark_open_review_findings.py --counts 1000 10000
```

The benchmark updates tags and ffprobe rows in these generated databases and
creates task-specific filter/media-database copies in temporary directories;
do not point `--dataset-root` at real user data. It prints a JSON report and
cleans up its temporary copies. Timings use synthetic metadata, empty media
placeholders, and local storage, so they are repeatable scaling evidence rather
than production-library guarantees.

To benchmark title matching separately from database loading, run this from the
repository root after generating the dataset:

```powershell
python -c "import time; from pathlib import Path; from MyVideoExplorer.compare.compare_service import CompareService; service = CompareService(); files = service._load_media_files(Path('tmp/performance/media.db')); start = time.perf_counter(); results = service._fuzzy_match_titles(files, files); print(f'{len(files)} files: {time.perf_counter() - start:.3f}s, {len(results)} results')"
```

This compares the generated catalog with itself and isolates matching time; its
synthetic titles and years are useful for repeatable scaling checks but do not
replace measurements against a representative user library.
