"""Utilidades compartidas por los módulos del roadmap (incidencias, herramientas,
seguridad, documentación, QR y consumibles)."""
import hashlib
import mimetypes
import os
import uuid
from functools import wraps

from flask import abort, current_app, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename

from app import db
from app.storage import relative_upload_path, upload_dir

IMAGE_EXT = {'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'heic'}
DOC_EXT = IMAGE_EXT | {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'xlsm', 'csv', 'ppt', 'pptx', 'txt',
                       'dwg', 'dxf', 'zip', 'rar', '7z', 'mp4', 'mov'}

MANAGER_ROLES = ('admin', 'supervisor')


def roles_required(*roles):
    """Restringe una vista a ciertos roles (admin siempre pasa)."""
    allowed = set(roles) | {'admin'}

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role not in allowed:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def is_manager(user=None):
    user = user or current_user
    return bool(user and user.is_authenticated and user.role in MANAGER_ROLES)


class UploadError(ValueError):
    pass


def save_upload(file_storage, *subdirs, allowed=DOC_EXT):
    """Guarda un archivo subido en uploads/<subdirs>/ con nombre único.

    Devuelve dict con relative_path ('uploads/...'), original_name, size, mime y sha256.
    """
    if not file_storage or not file_storage.filename:
        raise UploadError('No se seleccionó archivo.')
    original = file_storage.filename
    ext = original.rsplit('.', 1)[-1].lower() if '.' in original else ''
    if allowed is DOC_EXT:
        try:
            from app.core.settings_schema import cfg
            configured = {e.strip().lower().lstrip('.') for e in (cfg('files.allowed_extensions') or '').split()}
            allowed = configured or DOC_EXT
        except Exception:
            pass
    if allowed and ext not in allowed:
        raise UploadError(f'Tipo de archivo no permitido: .{ext or "?"}')
    safe = secure_filename(original) or f'archivo.{ext}'
    stored = f'{uuid.uuid4().hex[:12]}_{safe}'
    folder = upload_dir(*subdirs)
    abs_path = os.path.join(folder, stored)
    file_storage.save(abs_path)
    digest = hashlib.sha256()
    with open(abs_path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(65536), b''):
            digest.update(chunk)
    return {
        'relative_path': relative_upload_path(abs_path),
        'original_name': original,
        'stored_name': stored,
        'size': os.path.getsize(abs_path),
        'mime': file_storage.mimetype or mimetypes.guess_type(original)[0] or 'application/octet-stream',
        'sha256': digest.hexdigest(),
    }


def is_image(path_or_name):
    return (path_or_name or '').rsplit('.', 1)[-1].lower() in IMAGE_EXT


def notify_roles(roles, title, message, event_type, related_id=None, endpoint=None, exclude_user_id=None,
                 **endpoint_kwargs):
    """Notificación in-app (y correo según preferencias) a los usuarios activos de ciertos roles."""
    from app.models.user import User
    from app.notifications_helper import create_notification
    if isinstance(roles, str):
        roles = [r.strip() for r in roles.split(',') if r.strip()]
    link = None
    if endpoint:
        try:
            link = url_for(endpoint, _external=True, **endpoint_kwargs)
        except Exception:
            link = None
    users = User.query.filter(User.role.in_(roles), User.is_active.is_(True)).all()
    for user in users:
        if exclude_user_id and user.id == exclude_user_id:
            continue
        try:
            create_notification(user_id=user.id, title=title, message=message, event_type=event_type,
                                related_id=related_id, link=link)
        except Exception:
            current_app.logger.exception('No se pudo crear la notificación')
            db.session.rollback()


def rule_roles(event_type, default):
    from app.models.notification_rule import NotificationRule
    rule = NotificationRule.query.filter_by(event_type=event_type, is_active=True).first()
    if rule and rule.target_roles:
        return rule.target_roles
    return default if rule else ''
