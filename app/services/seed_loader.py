"""Carga de los datos iniciales (migrados del sistema anterior) en una instalación NUEVA.

El instalador incluye <app>/seed/sami.db y <app>/seed/uploads/ (generados con
tools/migrate_legacy.py; NO se versionan en git porque son datos reales). Sólo se cargan si la
carpeta de datos todavía no tiene base de datos: nunca se sobrescribe información existente.
"""
import os
import shutil
import sqlite3


def load_seed(seed_dir, data_dir, db_filename='sami.db'):
    """Copia la base y los archivos semilla si no hay base en ``data_dir``. Devuelve True si cargó."""
    seed_db = os.path.join(seed_dir or '', 'sami.db')
    target_db = os.path.join(data_dir, db_filename)
    if not seed_dir or not os.path.isfile(seed_db) or os.path.exists(target_db):
        return False
    os.makedirs(data_dir, exist_ok=True)
    src = sqlite3.connect(seed_db)
    dst = sqlite3.connect(target_db)
    with dst:
        src.backup(dst)          # copia consistente (también funciona sobre rutas de red)
    src.close()
    dst.close()
    seed_uploads = os.path.join(seed_dir, 'uploads')
    if os.path.isdir(seed_uploads):
        shutil.copytree(seed_uploads, os.path.join(data_dir, 'uploads'), dirs_exist_ok=True)
    return True


def ensure_installer_admin(username, password, email=None):
    """Garantiza que la cuenta capturada en el instalador exista como administrador
    (con datos migrados ya hay usuarios y create_admin no la crearía)."""
    if not username or not password:
        return None
    from sqlalchemy import func
    from werkzeug.security import generate_password_hash
    from app import db
    from app.core.access import assign_profile
    from app.core.models import Profile
    from app.models.user import User
    user = User.query.filter(func.lower(User.username) == username.lower()).first()
    if user:
        return user  # ya existía en los datos migrados: se respeta su contraseña
    email = email or f'{username}@sami.local'
    if User.query.filter(func.lower(User.email) == email.lower()).first():
        email = f'{username}.instalador@sami.local'
    user = User(username=username, email=email, role='admin', is_active=True,
                password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.flush()
    profile = Profile.query.filter_by(key='admin').first()
    if profile:
        assign_profile(user, profile)
    db.session.commit()
    return user
