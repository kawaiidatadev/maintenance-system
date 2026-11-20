"""Almacenamiento de archivos de SAMI.

Las rutas guardadas en la BD siguen el formato histórico relativo a /static
(p. ej. ``uploads/equipment/foto.jpg``). Este módulo resuelve esas rutas al
lugar físico correcto:

* ``uploads/...``  -> ``UPLOAD_FOLDER`` (en Windows instalado: %PROGRAMDATA%/SAMI/uploads)
* cualquier otra   -> carpeta ``static`` del paquete (solo lectura)
"""
import os

from flask import current_app

UPLOADS_PREFIX = 'uploads'


def _normalize(rel_path):
    return (rel_path or '').replace('\\', '/').lstrip('/')


def upload_root():
    root = current_app.config.get('UPLOAD_FOLDER') or os.path.join(current_app.root_path, 'static', 'uploads')
    os.makedirs(root, exist_ok=True)
    return root


def upload_dir(*parts):
    """Devuelve (y crea) una subcarpeta dentro de uploads."""
    path = os.path.join(upload_root(), *parts)
    os.makedirs(path, exist_ok=True)
    return path


def static_path(rel_path, *more):
    """Ruta absoluta de un archivo referenciado de forma relativa a /static."""
    rel = _normalize(os.path.join(rel_path or '', *more) if more else rel_path)
    if rel == UPLOADS_PREFIX or rel.startswith(UPLOADS_PREFIX + '/'):
        sub = rel[len(UPLOADS_PREFIX):].lstrip('/')
        return os.path.join(upload_root(), *sub.split('/')) if sub else upload_root()
    return os.path.join(current_app.root_path, 'static', *rel.split('/'))


def relative_upload_path(abs_path):
    """Convierte una ruta absoluta dentro de uploads a 'uploads/...'."""
    rel = os.path.relpath(abs_path, upload_root()).replace('\\', '/')
    return f'{UPLOADS_PREFIX}/{rel}'
