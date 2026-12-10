# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['src/MyVideoExplorer/main.py'],
    pathex=['./'],
    binaries=[],
    datas=[
        ( 'README.md', './' ),
        ( 'doc/', 'doc/' ),
        ( 'asset/app.png', 'asset/' ),
        ( 'asset/fonts/', 'asset/fonts/' ),
        ( 'src/MyVideoExplorer/settings/cfg/defaults*.json', 'MyVideoExplorer/settings/cfg/' ),
        ( 'src/MyVideoExplorer/db/migrations/*.sql', 'MyVideoExplorer/db/migrations/' ),
    ],
    hiddenimports=[
        'uuid',
        '_uuid',
        'duckdb',
        'zoneinfo',
        'msgspec',
        'psutil',
        'pytz',
        'rapidfuzz',
        'qtawesome',
        'PySide6.QtAsyncio',
        'PySide6.QtAsyncio.events',
        'PySide6.QtAsyncio.futures',
        'PySide6.QtAsyncio.tasks',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        'PySide6.Qt3DAnimation',
        'PySide6.Qt3DCore',
        'PySide6.Qt3DExtras',
        'PySide6.Qt3DInput',
        'PySide6.Qt3DLogic',
        'PySide6.Qt3DRender',
        'PySide6.QtAxContainer',
        'PySide6.QtBluetooth',
        'PySide6.QtCanvasPainter',
        'PySide6.QtCharts',
        'PySide6.QtConcurrent',
        'PySide6.QtDataVisualization',
        'PySide6.QtDBus',
        'PySide6.QtDesigner',
        'PySide6.QtGraphs',
        'PySide6.QtGraphsWidgets',
        'PySide6.QtHelp',
        'PySide6.QtHttpServer',
        'PySide6.QtLabsStyleKit',
        'PySide6.QtLocation',
        'PySide6.QtMultimedia',
        'PySide6.QtMultimediaWidgets',
        'PySide6.QtNetworkAuth',
        'PySide6.QtNfc',
        'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.QtPositioning',
        'PySide6.QtPrintSupport',
        'PySide6.QtQml',
        'PySide6.QtQmlFeatures',
        'PySide6.QtQuick',
        'PySide6.QtQuick3D',
        'PySide6.QtQuickControls2',
        'PySide6.QtQuickTest',
        'PySide6.QtQuickWidgets',
        'PySide6.QtRemoteObjects',
        'PySide6.QtScxml',
        'PySide6.QtSensors',
        'PySide6.QtSerialBus',
        'PySide6.QtSerialPort',
        'PySide6.QtSpatialAudio',
        'PySide6.QtStateMachine',
        'PySide6.QtSvg',
        'PySide6.QtSvgWidgets',
        'PySide6.QtTest',
        'PySide6.QtTextToSpeech',
        'PySide6.QtUiTools',
        'PySide6.QtWebChannel',
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebSockets',
        'PySide6.QtWebView',
        'PySide6.QtXml',
        'curses',
        'dbm',
        'distutils',
        'doctest',
        'ftplib',
        'http',
        'lib2to3',
        'msilib',
        'nntplib',
        'pydoc',
        'pydoc_data',
        'setuptools',
        'smtplib',
        'sqlite3',
        'telnetlib',
        'test',
        'tkinter',
        'unittest',
        'wsgiref',
        'xmlrpc',
    ],
)

# -- start additional removals from build

# --- Strip unused Qt binaries & data that excludes can't touch ---
EXCLUDED_BINARIES = (
    'Qt63DAnimation',
    'Qt6AxContainer',
    'Qt6Bluetooth',
    'Qt6Canvas3D',
    'Qt6Charts',
    'Qt6DataVisualization',
    'Qt6DBus',
    'Qt6Designer',
    'Qt6Graphs',
    'Qt6Help',
    'Qt6HttpServer',
    'Qt6Location',
    'Qt6Multimedia',
    'Qt6NetworkAuth',
    'Qt6Nfc',
    'Qt6OpenGL',
    'Qt6Pdf',
    'Qt6Positioning',
    'Qt6PrintSupport',
    'Qt6Qml',
    'Qt6QmlMeta',
    'Qt6Quick',
    'Qt6Quick3D',
    'Qt6RemoteObjects',
    'Qt6Scxml',
    'Qt6Sensors',
    'Qt6SerialBus',
    'Qt6SerialPort',
    'Qt6SpatialAudio',
    'Qt6StateMachine',
    'Qt6Test',
    'Qt6TextToSpeech',
    'Qt6WebChannel',
    'Qt6WebEngine',
    'Qt6WebSockets',
    'Qt6Xml',
    'Qt63D',
)
EXCLUDED_BINARIES = tuple(b.lower() for b in EXCLUDED_BINARIES)

# Languages to KEEP in Qt translations (None = remove all)
KEEP_LANGS = ('en',)

# Folder prefixes to drop entirely (QML + leftover Qt data)
EXCLUDED_DATA_PREFIXES = (
    'pyside6/qml/',
    'pyside6/qt/qml/',
)

def _keep(item):
    """Filter predicate for a.binaries and a.datas tuples."""
    path = item[0].replace('\\', '/')
    path_lower = path.lower()

    name = path_lower.rsplit('/', 1)[-1]
    if name.startswith(EXCLUDED_BINARIES):
        return False

    if any(path_lower.startswith(prefix) for prefix in EXCLUDED_DATA_PREFIXES):
        return False

    if 'translations' in path_lower and path_lower.endswith('.qm'):
        if KEEP_LANGS is None:
            return False
        return any(f'_{lang}.' in path_lower for lang in KEEP_LANGS)

    return True

a.binaries = [x for x in a.binaries if _keep(x)]
a.datas = [x for x in a.datas if _keep(x)]

# -- end additional removals from build

pyz = PYZ(
    a.pure,
    a.zipped_data,
    cipher=None
)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    exclude_binaries=True,
    name='MyVideoExplorer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[
        'qwindows.dll',
    ],
    console=False,
    icon='asset/app.ico',
    onefile=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[
        'qwindows.dll',
    ],
    name='MyVideoExplorer',
)
