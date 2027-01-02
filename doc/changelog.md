## Change Log

---

### 2027-01-00

- settings
  - filters
    - fix import filters
    - fix refresh all filters
  - media
    - compare
      - update rankings
      - rankings user editable
- media
  - do not show meta section if no movie
  - do not show nfo section if no nfo data
- media list
  - optimize sorting
  - add asc/dec
- internal:
  - add json msgspec for faster, better defined import/export
  - add defusedxml for better movie.nfo exception handling
  - convert/cast before saving to db
  - update to python 3.15, pyside6 6.12, duckdb 2.0, and other packages
  - large internal folder/file/code re-organizations, optimizations
    - light internal optimizations (copilot)
    - light internal optimizations (lumo)
    - light internal optimizations (qwen)
    - large internal optimizations (junie)
      - more processes separated from ui thread
      - more focused classes
  - add performance tests
  - more tests, optimize tests
  - update docs

release - [MyVideoExplorer-20270100-0.009](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20270100-0.009)

### 2026-11-16

- folder nav
  - filters
    - filter select box is now a combobox
    - move filter criteria from an inline table to filter criteria dialog
    - quick edit filter button in filter criteria dialog
    - display counts of filtered media folders
  - add clear filter button
  - add quick search
    - similar criteria as filter 
    - able to save as a filter
    - from media or settings -> tags, when click a tag, quick search by that tag
  - show media ancestor even if empty
  - restore tooltip info
  - reselect folder nav media on search or filter, if possible
  - add additional sorting
  - change the media filters from buttons to a checkbox combobox
- settings 
  - names
    - unique per type
    - different rules per type normalized, enforced to no slashes, quotes, non ascii chars
  - media
    - performance! scan media speed and save to db greatly increased
    - add Scan All button
    - add Meta scan
      - use ffmpeg
      - scan for video meta info, bitrate, codec, resolution, etc
    - add Compare db
      - compare local media db to a temp imported media db
  - app
    - add Scan Media Timeout
    - on App launch, META and NFO can be Collapsed/Expanded
  - filters
    - sortable list of filters
    - editing filter criteria is now a dialog
    - new filters
      - last played date
      - qty played
    - add sorting, Default, Manual, A-Z, Z-A, Last Played, Qty Played
  - tags
    - re-position tag icons
    - size scales with qty
  - filters, tags
    - delete button disabled, hover for 2.5s to enable
    - if more than 10 movies, show delete confirmation  
  - video player, new settings
    - in addition to system associated player, options to add custom player
    - add additional play buttons on media
    - handle multiple videos in folder eg tv episodes
- fixes
  - re-select prior media on app launch
  - potential support launching either system associated media player vlc or mpc-qt
  - minor ui consistencies, button icons, button positions, dialog positions
- internal:
  - optimize filter and scan sql 
  - parse and store media Year in db
  - use file name for media db title instead of nfo
  - filters config moved to db to support counts
  - make backups of tags db and filters db
  - db ids changed from autoincrement ids or uuids to timestamp/snowflake ids
  - normalize all paths as posix and consolidate to file_utils
  - add new widget checkbox combobox
  - fix filter db error when scan all media
  - update ai docs in doc/ and .junie/

release - [MyVideoExplorer-20261116-0.008](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20261116-0.008)

### 2026-10-06

- movie info
  - add META column
    - track times video played
    - track last video played
      - to clear, delete date or right click -> clear date
    - intent is for future filtering
  - add Tags
    - add Tags to Media, and Settings
    - able to name, color tags
    - able to sort by name and qty
    - intent is for future filtering
  - able to collapse NFO and META columns

- internal:
  - add basic db/models/ for query results
  - fix play video using associated mpc-qt 

release - [MyVideoExplorer-20261006-0.007](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20261006-0.007)

### 2026-09-27

- internal:
  - explicit add pytz to build
  - fix dup app resize on startup
  - create app_setttings if doesnt exist
  - ruff formatting

release - [MyVideoExplorer-20260927-0.006 ](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20260927-0.006)

### 2026-09-25

- add [duckdb](https://duckdb.org/) support
  - loading from db is faster and allows for more future filtering, local media tracking
  - add setting to load from db or filesystem
  - per media config
    - add a Scan button, saving to db/[media].db in duckdb format
    - add folder and file stats
    - fix when add new media config do not auto refresh folder nav
    - adjust layout
    - add basic validation for saving to db
  - add db migration process
- add loading screen option
- fix load app window size settings

- internal:
  - fix launch of code from cli, using proper python module layout
  - add more typing for ide
  - remove excessive hasattr checks
  - refactors into smaller, more focused modules
  - better SignalPayload usage
  - for qt, for performance, add parent to more widgets
  - on app launch, fix flicker of few widgets initialization
  - add basic db data checks
  - remove more packages from build, reducing build size
  - update pyside6, ruff, ty, pyinstaller, etc
  - move backups to cfg/backups/, db/backups/
  - several more ruff checks, formatting
  - cleanup docs

release - [MyVideoExplorer-20260925-0.005 ](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20260925-0.005)

### 2026-08-07

- fix app launch of last size, last pos
- update screenshot
- internal:
    - remove black, mypy in favor of existing ruff and new ty
    - code quality ty checks


release - [MyVideoExplorer-20260807-0.004 ](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20260807-0.004)

### 2026-07-14

- better handling of initial launch with no Media Folders
- on app start or Folder refresh, add an option in App Settings to auto select the Prior Folder or the First Folder
- add new cfg/settings_state.json
- to the Folder list, add Forward, Backward, and Random buttons
- add Font selection in UI Settings
- add Launch App Size selection in App Settings
- add Launch App Position selection in App Settings
- add checkbox styling
- internal:
    - remove structlog in favor of std logger
    - remove BaseWidget
    - on save settings, do not create a backup if settings have not changed from last backup
    - font refresh fix
    - code quality ruff checks
    - optimize build spec resulting in a slightly smaller build, using less memory

release - [MyVideoExplorer-20260714-0.003 ](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20260714-0.003)

---

### 2026-06-24

- handle network shares
- show loading media folder
- auto select first folder
- display media icon in folder list
- tweak scroll bars, title style
- auto select poster first
- optimize code, signals
- better thread scanning of media folders
- connect filter settings
- fix widget flicker/reinitialize when scroll quickly
- better app error handling
- better theme/font size handling
- add app icons
- add font loading
- code quality ruff checks
- re-format w/ PyCharm
- update readme

release - [MyVideoExplorer-20260624-0.002 ](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20260624-0.002)

---

### 2026-06-15

- initial release

release - [MyVideoExplorer-20260615-0.001 ](https://github.com/mbrowniebytes/MyVideoExplorer/releases/tag/20260615-0.001)
