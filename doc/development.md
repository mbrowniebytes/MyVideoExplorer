# Development

MyVideoExplorer uses Python 3.15, PySide6 6.12, DuckDB, pytest-qt, Ruff, and ty.
Use Python 3.15 or newer for development and releases.

## Setup and installation

1. Install Python 3.15+, Git, and an IDE such as PyCharm or VS Code.
2. Clone the repository.
3. Create and activate a virtual environment:

```text
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Git Bash users can activate with:

```text
source .venv/Scripts/activate
```

Install the project and development dependency group with
[pip](https://pip.pypa.io/en/stable/getting-started/):

```text
python -m pip install -e .
python -m pip install --group dev
```

Or install both together:

```text
python -m pip install --group dev -e .
```

Upgrade pip:

```text
python -m pip install --upgrade pip
```

List outdated top-level packages and their dependencies:

```text
python -m pip list --outdated
python -m pip install -U [pkg]
```

The package is installed editable from `src/`. The `myvideoexplorer` console
script and `python -m MyVideoExplorer` both use `MyVideoExplorer.main:main`.

If source package layout changes do not appear in the environment, reinstall:

```text
python -m pip install -e . --force-reinstall
```

## Git configuration

Configure a GitHub noreply email and Windows line-ending behavior:

~[user dir]/.gitconfig
```text
[user]
    name = [your GitHub name]
    email = [your GitHub noreply email]
[core]
    autocrlf = input
```

## Repository structure

```text
MyVideoExplorer/
├── asset/                         # Icons and bundled fonts
├── cfg/                           # Runtime configuration
├── db/                            # Runtime DuckDB databases and backups
├── doc/                           # Development, changelog, reviews, AI guides
├── log/                           # Runtime application logs
├── src/MyVideoExplorer/
│   ├── app/                       # Lifecycle, composition, state, signals
│   ├── app_loading/               # Startup splash/loading UI
│   ├── app_operations/            # Search/playlist worker coordination
│   ├── compare/                   # Media comparison feature
│   ├── db/                        # Repositories, migrations, scanners, workers
│   ├── file_list/                 # Table-based media view
│   ├── folder_filter/             # Folder/filter logic
│   ├── folder_list/               # Folder list
│   ├── folder_nav/                # Folder navigation
│   ├── image_list/                # Thumbnail/poster view
│   ├── lang/                      # UI language definitions
│   ├── media_info/                # Metadata panel
│   ├── media_info_section/        # Metadata sections
│   ├── media_info_side/           # Side metadata panel
│   ├── media_info_tabs/           # Right-side tabbed workspace
│   ├── media_nav_search/          # Media search UI and criteria
│   ├── settings/                  # Settings models, defaults, persistence
│   ├── tag_cloud/                 # Tag browsing/filtering
│   ├── theme/                     # QSS, palettes, and styling
│   ├── utils/                     # Shared filesystem, media, text, UI helpers
│   ├── video_player/              # Qt video player integration
│   └── widgets/                   # Reusable Qt widgets
├── test/                          # pytest suite mirroring source packages
├── build/                         # Generated PyInstaller work files
├── dist/                          # Generated release output
├── main.spec                      # PyInstaller release specification
└── pyproject.toml                 # Package, dependencies, tools, pytest config
```

Runtime directories and generated output are not source. Do not add databases,
logs, `.venv`, `build/`, or `dist/` to source.

## Language catalog convention

`LangEn` intentionally centralizes feature-grouped English strings because
English is the only supported language. This is an explicit exception to the
one-primary-class-per-module convention; preserve the nested
`LangEn.ui.<feature>` attribute contract used by widgets and tests.

## Supported reusable widgets

`CollapsibleBoxWidget` is a titled optional-section container. Construct it
with the section label and initial collapsed state, add child widgets with
`add_widget()`, and call `apply_theme()` when applying application styling.
`LabelAngledWidget` is a compact rotated text label for badges or short
category markers; set its `angle` property and place it in a layout, relying on
its rotated size hints. The representative integration test is
`test/widgets/test_reusable_widgets_integration.py`.

## Run the application

```text
python -m MyVideoExplorer
myvideoexplorer
```

Startup flow:

1. `src/MyVideoExplorer/__main__.py` delegates to `main.py`.
2. `main.py` calls `app/app_main.py:run()`.
3. `run()` creates the Qt application, splash, container, and main window.
4. `AppContainer` composes dependencies and wires signals.
5. `AppBuilder` lays out the UI; `AppStateHandler` initializes state.

## Tests

Tests use pytest and pytest-qt and mirror `src/MyVideoExplorer/` under `test/`.
Name tests by behavior:

```text
test_{functionality}_{condition}_should_{expected_result}
```

Run the suite:

```text
QT_QPA_PLATFORM=offscreen python -m pytest

On Windows, run Qt tests offscreen:

```text
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest
```

Use `tmp_path` for temporary files and databases, and `qtbot` for Qt widgets,
signals, and event-loop behavior.

Many tests were generated with Qwen, Junie, and Copilot; review generated tests
as carefully as other contributions.

## Performance test dataset

Generate mock catalog data from the repository root:

```text
python test/performance/generate_dataset.py --count 1000
python test/performance/generate_dataset.py --count 10000
```

The generator defaults to 10,000 movies; 1,000 is a quicker smoke-test size.
Generated database and media files go under ignored `tmp/performance/` and
should not be committed. Use `--force` to replace a dataset generated there.
See the [performance dataset guide](../test/performance/README.md) for details
and options.

## Quality tools and local CI

Run Ruff checks and formatting:

```text
ruff check
ruff check --fix
ruff check --unsafe-fixes
ruff format --check
ruff format
```

Run the type checker:

```text
ty check
```

Run all local CI checks:

```text
bash ci.sh
powershell -File ci.ps1
```

Run a targeted check:

```text
bash ci.sh test
bash ci.sh lint
powershell -File ci.ps1 typecheck
```

GitHub Actions runs the lint/type-check and cross-platform pytest suites in
`.github/workflows/ci.yaml`.

## Dependencies and lock file

Runtime and development dependencies are declared in `pyproject.toml`.

Refresh the experimental hash lock file only when intentionally validating lock
format:

```text
python -m pip lock -e .
```

Potential future install from the lock file:
```text
python -m pip install -r pylock.toml
```

The local CI scripts currently disable lock-file installation because hash
locked installs are not fully usable.

## Release build

The existing `main.spec` packages `src/MyVideoExplorer/main.py` and includes
README/docs, application assets, default settings, and DB migrations.

Before release:

1. Update the version in `pyproject.toml` (`YYYY.MM.DD.NNN`).
2. Update `doc/changelog.md`.
3. Confirm the default settings and bundled migrations are present.
4. Run lint, type checking, and tests.
5. Build with:

```text
python -m pip install --upgrade PyInstaller pyinstaller-hooks-contrib
```
```text
pyinstaller --clean --noconfirm main.spec
```

The release appears under `dist/MyVideoExplorer/`.

## Contributions

Use code completion, documentation, AI code generation, AI chat, AI analysis,
AI agents, code quality tools, tests, or any other tools you find useful. Directly
review every AI-generated result. Use clear, maintainable names and avoid emoji
in code.

Follow existing patterns or improve them where appropriate.

Keep pull requests small and focused.

## AI context

Project-specific AI instructions and guidelines are located in:
- `../AGENTS.md`
- `doc/quick-context.agent.md`
- `doc/python-best-practices.agent.md`
- `doc/maintainability-review.agent.md`
These files help AI agents understand the project architecture and follow development best practices.

AI tools used in the project include:
Qwen, Junie, Copilot, Lumo


## Documentation

- Keep `doc/quick-context.agent.md`, this guide, and
  `doc/python-best-practices.agent.md` synchronized when architecture or tool
  versions change.

