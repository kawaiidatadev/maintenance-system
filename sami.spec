# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: SAMI.exe (carpeta, sin consola). Construir con build_installer.ps1
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

hidden = (collect_submodules('app') + collect_submodules('waitress') + collect_submodules('ldap3') + collect_submodules('cheroot')
          + collect_submodules('pymysql') + collect_submodules('apscheduler') + collect_submodules('anthropic')
          + ['sqlalchemy.dialects.sqlite', 'sqlalchemy.dialects.mysql', 'logging.handlers', 'config', 'data_paths',
             'sami_launcher'])

datas = [
    ('app/templates', 'app/templates'),
    # Sólo lo que es del programa: NUNCA app/static/uploads ni barcodes (fotos y documentos reales)
    ('app/static/css', 'app/static/css'),
    ('app/static/js', 'app/static/js'),
    ('app/static/img', 'app/static/img'),
    ('app/static/vendor', 'app/static/vendor'),
    ('app/static/splash', 'app/static/splash'),     # pantalla de arranque de la ventana propia (v2.22)
    ('app/static/favicon.ico', 'app/static'),
    ('app/roadmap/templates', 'app/roadmap/templates'),
    ('logo.ico', '.'),
]
datas += collect_data_files('barcode')
datas += collect_data_files('fpdf')
datas += collect_data_files('certifi')
datas += collect_data_files('tzdata')
datas += collect_data_files('pytz')
datas += copy_metadata('APScheduler')
datas += copy_metadata('cheroot')

a = Analysis(
    ['sami_server.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    excludes=['tkinter', 'pytest', 'IPython', 'matplotlib', 'pandas', 'scipy', 'weasyprint', 'PyQt5', 'PySide6'],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='SAMI',
    icon='logo.ico',
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='SAMI')
