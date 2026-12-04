"""Respaldos (manuales y automáticos), restauración y restablecimiento a cero.

Formato del respaldo: ZIP con
  manifest.json          metadatos (fecha, tipo, motor, conteos por tabla)
  database/sami.db       copia consistente (API de respaldo de SQLite)   — motor SQLite
  database/data.json     exportación de todas las tablas                   — cualquier motor
  uploads/...            fotos, evidencias y documentos (opcional)
"""
import base64
import datetime as dt
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from decimal import Decimal

from flask import current_app

from app import db

APP_VERSION = '2.21.0'

# --- Clasificación de tablas para el restablecimiento -----------------------
# Siempre se conservan (salvo restablecimiento de fábrica): seguridad y configuración
KEEP_ALWAYS = {
    'users', 'profiles', 'profile_permissions', 'user_profiles', 'settings', 'currencies',
    'user_currency_preferences', 'exchange_rates', 'notification_rules', 'user_notification_preferences',
    'user_email_override', 'pdf_templates', 'pdf_template_configs', 'report_templates', 'report_config',
    'license_limits', 'activation_codes', 'audit_logs', 'login_attempts', 'areas', 'area_responsibles',
    'custom_alerts', 'custom_alert_recipients', 'alembic_version',
}
# Catálogos (datos maestros): se conservan al borrar sólo transacciones
CATALOG = {
    'equipment', 'systems', 'frequency_groups', 'frequency_group_equipments', 'preventive_activities',
    'activity_responsibles', 'standard_activities', 'group_documents', 'spare_parts', 'inventory_stocks',
    'equipment_spare_parts', 'activity_spare_parts', 'spare_part_documents', 'tools', 'activity_tools',
    'safety_procedures', 'safety_procedure_links', 'documents', 'document_versions', 'document_links',
    'equipment_qr_tokens', 'autonomous_activities', 'roadmap_tasks', 'roadmap_shared_users',
    'roadmap_change_logs', 'diagnostic_entries', 'implementation_steps', 'maintenance_audits', 'line_stop_members',
}
# Subcarpetas de uploads que pertenecen a catálogos / configuración
CATALOG_UPLOADS = {'equipment', 'tools', 'spare_parts', 'spare_part_docs', 'documents', 'frequency_docs',
                   'barcodes'}
CONFIG_UPLOADS = {'logo', 'reports_config', 'pdf_config', 'profiles'}

# Punto cero: sólo queda quién entra y cómo se ve el sistema; todo lo demás empieza vacío
KEEP_ZERO = KEEP_ALWAYS - {'areas', 'area_responsibles', 'custom_alerts', 'custom_alert_recipients', 'login_attempts'}
# Avances y objetivos guardados como ajustes que también vuelven a cero
ZERO_SETTINGS = ('metodo.target_availability', 'metodo.target_mttr', 'metodo.target_imc', 'metodo.target_ime',
                 'metodo.target_compliance')
# Respaldos que la limpieza automática nunca borra
PROTECTED_KINDS = ('punto-cero', 'pre-reset', 'pre-restore', 'manual')

SCOPES = {
    'transactions': ('Sólo movimientos e historial',
                     'Borra órdenes, ejecuciones, incidencias, paros, minutas, bloqueos, consumos, notificaciones '
                     'y bitácoras. Conserva equipos, grupos, actividades, inventario (catálogo), herramientas, '
                     'documentos, usuarios y configuración. Los programas preventivos se reinician desde hoy.'),
    'all_data': ('Todos los datos operativos',
                 'Además borra catálogos: equipos, grupos, actividades, refacciones, herramientas, documentos y '
                 'procedimientos. Conserva usuarios, perfiles y configuración.'),
    'factory': ('Restablecimiento de fábrica',
                'Deja el sistema como recién instalado: borra todo, incluidos usuarios y configuración. '
                'Sólo se conserva tu cuenta de administrador.'),
}


def backup_dir():
    from app.core.settings_schema import cfg
    folder = (cfg('backup.folder') or '').strip() or os.path.join(current_app.config['DATA_DIR'], 'respaldos')
    os.makedirs(folder, exist_ok=True)
    return folder


def _is_sqlite():
    return db.engine.url.get_backend_name() == 'sqlite'


def _sqlite_path():
    return db.engine.url.database


def _json_default(value):
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return {'__b64__': base64.b64encode(value).decode()}
    return str(value)


def _table_counts():
    counts = {}
    for table in db.metadata.sorted_tables:
        try:
            counts[table.name] = db.session.execute(db.select(db.func.count()).select_from(table)).scalar()
        except Exception:
            db.session.rollback()
    return counts


def export_json():
    data = {}
    for table in db.metadata.sorted_tables:
        try:
            rows = db.session.execute(table.select()).mappings().all()
        except Exception:
            db.session.rollback()
            continue
        data[table.name] = [dict(r) for r in rows]
    return json.dumps(data, default=_json_default, ensure_ascii=False)


def create_backup(kind='manual', user=None, include_files=None, notes=''):
    """Crea un respaldo y devuelve la ruta del ZIP."""
    from app.core.settings_schema import cfg
    include_files = cfg('backup.include_files') if include_files is None else include_files
    stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
    final = os.path.join(backup_dir(), f'SAMI_respaldo_{stamp}_{kind}.zip')
    partial = final + '.partial'
    manifest = {
        'app': 'SAMI', 'version': APP_VERSION, 'kind': kind, 'created_at': dt.datetime.now().isoformat(),
        'created_by': getattr(user, 'username', None), 'engine': db.engine.url.get_backend_name(),
        'includes_files': bool(include_files), 'notes': notes, 'tables': _table_counts(),
    }
    db.session.commit()
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(partial, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            if _is_sqlite():
                copy = os.path.join(tmp, 'sami.db')
                src = sqlite3.connect(_sqlite_path())
                dst = sqlite3.connect(copy)
                with dst:
                    src.backup(dst)
                src.close()
                dst.close()
                zf.write(copy, 'database/sami.db')
            zf.writestr('database/data.json', export_json())
            if include_files:
                root = current_app.config['UPLOAD_FOLDER']
                for base, _, files in os.walk(root):
                    for name in files:
                        full = os.path.join(base, name)
                        zf.write(full, os.path.join('uploads', os.path.relpath(full, root)))
            zf.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    os.replace(partial, final)
    return final


def list_backups():
    items = []
    folder = backup_dir()
    for name in sorted(os.listdir(folder), reverse=True):
        if not (name.startswith('SAMI_respaldo_') and name.endswith('.zip')):
            continue
        path = os.path.join(folder, name)
        info = {'filename': name, 'size': os.path.getsize(path),
                'modified': dt.datetime.fromtimestamp(os.path.getmtime(path)), 'manifest': {}}
        try:
            with zipfile.ZipFile(path) as zf:
                info['manifest'] = json.loads(zf.read('manifest.json'))
        except Exception:
            info['manifest'] = {'kind': 'desconocido', 'error': True}
        items.append(info)
    return items


def safe_backup_path(filename):
    name = os.path.basename(filename or '')
    path = os.path.join(backup_dir(), name)
    if not (name.startswith('SAMI_respaldo_') and name.endswith('.zip') and os.path.isfile(path)):
        raise FileNotFoundError(name)
    return path


def cleanup():
    """Aplica la retención: borra respaldos más viejos que N días, conservando al menos 'keep_min'."""
    from app.core.settings_schema import cfg
    keep_min = cfg('backup.keep_min')
    limit = dt.datetime.now() - dt.timedelta(days=cfg('backup.retention_days'))
    backups = list_backups()
    removed = 0
    for info in backups[keep_min:]:
        if any(info['filename'].endswith(f'_{k}.zip') for k in PROTECTED_KINDS):
            continue
        if info['modified'] < limit:
            try:
                os.remove(os.path.join(backup_dir(), info['filename']))
                removed += 1
            except OSError:
                pass
    return removed


def scheduled_backup_check():
    """Job horario: respalda una vez al día a la hora configurada."""
    from app.core.settings_schema import cfg
    if not cfg('backup.enabled'):
        return None
    now = dt.datetime.now()
    if now.hour != cfg('backup.hour'):
        return None
    today = now.strftime('%Y%m%d')
    if any(b['filename'].startswith(f'SAMI_respaldo_{today}') and b['filename'].endswith('_auto.zip')
           for b in list_backups()):
        return None
    try:
        path = create_backup('auto')
    except Exception as exc:   # noqa: BLE001 - se avisa a los administradores (v2.21)
        db.session.rollback()
        try:
            from app.services.extra_alerts import backup_failed
            backup_failed(exc)
        except Exception:   # noqa: BLE001
            db.session.rollback()
        return None
    cleanup()
    try:
        from app.core.access import audit
        audit('backup', 'Respaldo automático', os.path.basename(path))
    except Exception:
        db.session.rollback()
    return path


# --- Restauración ------------------------------------------------------------
def _coerce(column, value):
    if value is None:
        return None
    if isinstance(value, dict) and '__b64__' in value:
        return base64.b64decode(value['__b64__'])
    try:
        python_type = column.type.python_type
    except NotImplementedError:
        return value
    if python_type is dt.datetime and isinstance(value, str):
        return dt.datetime.fromisoformat(value)
    if python_type is dt.date and isinstance(value, str):
        return dt.date.fromisoformat(value[:10])
    if python_type is Decimal and value is not None:
        return Decimal(str(value))
    return value


def _fk_checks(enabled):
    backend = db.engine.url.get_backend_name()
    if backend == 'mysql':
        db.session.execute(db.text(f'SET FOREIGN_KEY_CHECKS={1 if enabled else 0}'))


def import_json(payload):
    data = json.loads(payload)
    _fk_checks(False)
    for table in reversed(db.metadata.sorted_tables):
        db.session.execute(table.delete())
    for table in db.metadata.sorted_tables:
        rows = data.get(table.name) or []
        cols = {c.name: c for c in table.columns}
        clean = [{k: _coerce(cols[k], v) for k, v in row.items() if k in cols} for row in rows]
        if clean:
            db.session.execute(table.insert(), clean)
    _fk_checks(True)
    db.session.commit()


def restore_backup(filename, user=None, restore_files=True):
    path = safe_backup_path(filename)
    pre = create_backup('pre-restore', user, include_files=True, notes=f'Antes de restaurar {os.path.basename(path)}')
    with zipfile.ZipFile(path) as zf, tempfile.TemporaryDirectory() as tmp:
        names = set(zf.namelist())
        if _is_sqlite() and 'database/sami.db' in names:
            extracted = zf.extract('database/sami.db', tmp)
            db.session.remove()
            db.engine.dispose()
            src = sqlite3.connect(extracted)
            dst = sqlite3.connect(_sqlite_path())
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
        elif 'database/data.json' in names:
            import_json(zf.read('database/data.json'))
        else:
            raise ValueError('El respaldo no contiene base de datos.')
        if restore_files and any(n.startswith('uploads/') for n in names):
            root = current_app.config['UPLOAD_FOLDER']
            _clear_folder(root)
            for name in names:
                if name.startswith('uploads/') and not name.endswith('/'):
                    target = os.path.normpath(os.path.join(root, name[len('uploads/'):]))
                    if not target.startswith(os.path.normpath(root)):
                        continue  # evita rutas fuera de uploads
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with zf.open(name) as fsrc, open(target, 'wb') as fdst:
                        shutil.copyfileobj(fsrc, fdst)
    return pre


def _clear_folder(root, keep=()):
    if not os.path.isdir(root):
        return
    for entry in os.listdir(root):
        if entry in keep:
            continue
        full = os.path.join(root, entry)
        try:
            shutil.rmtree(full) if os.path.isdir(full) else os.remove(full)
        except OSError:
            pass


# --- Restablecer a cero -----------------------------------------------------
def tables_for_scope(scope):
    names = {t.name for t in db.metadata.sorted_tables}
    if scope == 'transactions':
        return names - KEEP_ALWAYS - CATALOG
    if scope == 'all_data':
        return names - KEEP_ALWAYS
    if scope == 'factory':
        return names
    if scope == 'zero':
        return names - KEEP_ZERO
    raise ValueError('Alcance inválido')


# Punto cero selectivo: grupos que el administrador puede conservar o borrar
ZERO_SELECT = (
    ('equipos', 'Equipos, ubicaciones y plan de mantenimiento',
     ('equipment', 'systems', 'asset_locations', 'frequency_groups', 'preventive_activities', 'preventive_schedules', 'standard_activities')),
    ('trabajo', 'Avisos, órdenes, paros, servicios, minutas y bloqueos',
     ('incidents', 'work_orders', 'line_stops', 'external_services', 'minutes', 'safety_lockouts')),
    ('almacen', 'Almacén, herramientas, compras y EPP',
     ('spare_parts', 'spare_part_movements', 'tools', 'consumption_records', 'suppliers', 'purchase_orders', 'ppe_items')),
    ('mediciones', 'Mediciones, variables y tiempo operativo',
     ('sampling_plans', 'process_variables', 'equipment_operating_months', 'equipment_reading')),
    ('personal', 'Nómina, capacitación y horas por técnico', ('payroll_rates', 'courses', 'work_order_labor')),
    ('metodo', 'Análisis, diagnóstico, ventanas y guía de implantación',
     ('failure_analyses', 'diagnostic_entries', 'method_decisions', 'maintenance_windows', 'implementation_steps', 'maintenance_audits')),
    ('organizacion', 'Zonas, responsables, documentos y notificaciones',
     ('areas', 'area_responsibles', 'line_stop_members', 'documents', 'notifications')),
)
# Opcionales que normalmente se conservan
ZERO_EXTRAS = (
    ('usuarios', 'Usuarios (excepto tú): se dan de baja, no se borran, para conservar quién hizo qué en la bitácora'),
    ('personalizacion', 'Personalización: nombre, logo, colores y textos de la empresa'),
    ('listas', 'Listas de valores (fabricantes, marcas, proveedores escritos, modos de falla…)'),
)
BRANDING_PREFIXES = ('company', 'ui.', 'login.')


def zero_plan(delete_keys):
    """Tablas que se borran al elegir esos grupos. Todo lo que depende (por llave foránea) de algo que se borra
    también se borra, para no dejar registros huérfanos; las tablas sin grupo propio siguen a la primera tabla
    agrupada que referencian. Devuelve (tablas a borrar, {grupo: tablas})."""
    allowed = tables_for_scope('zero')
    by_table = {t.name: t for t in db.metadata.sorted_tables}
    owner = {}
    for key, _label, tables in ZERO_SELECT:
        for t in tables:
            owner[t] = key
    # Asignar cada tabla sin grupo al grupo de la primera tabla que referencia (varias pasadas por cadenas)
    for _ in range(4):
        for name, table in by_table.items():
            if name in owner or name not in allowed:
                continue
            for fk in table.foreign_keys:
                target = fk.column.table.name
                if target in owner:
                    owner[name] = owner[target]
                    break
    delete = {t for t, k in owner.items() if k in delete_keys and t in allowed}
    delete |= {t for t in allowed if t not in owner and len(delete_keys) == len(ZERO_SELECT)}   # historial suelto: sólo si se borra todo
    changed = True
    while changed:                      # cierre: lo que apunta a algo que se borra, también se borra
        changed = False
        for name, table in by_table.items():
            if name in delete or name not in allowed:
                continue
            if any(fk.column.table.name in delete for fk in table.foreign_keys):
                delete.add(name)
                changed = True
    groups = {}
    for t in delete:
        groups.setdefault(owner.get(t, 'historial'), []).append(t)
    return delete, groups


def reset_data(scope, user, zero_stock=False, tables=None, extras=()):
    """Borra datos según el alcance. Siempre crea antes un respaldo completo (si falla, no borra nada).

    ``tables``: en el punto cero selectivo, las tablas elegidas (``zero_plan``); ``extras``: 'usuarios',
    'personalizacion', 'listas'."""
    backup_path = create_backup('punto-cero' if scope == 'zero' else 'pre-reset', user, include_files=True,
                                notes=f'Antes de restablecer: {scope}')
    with zipfile.ZipFile(backup_path) as zf:     # sin respaldo legible no se borra nada
        if zf.testzip() is not None:
            raise RuntimeError('El respaldo previo no es válido; no se borró nada.')
    to_delete = set(tables) if tables is not None else tables_for_scope(scope)
    admin_id, admin_username = user.id, user.username
    admin_row = None
    if scope == 'factory':
        from app.models.user import User
        admin = db.session.get(User, admin_id)
        admin_row = {c.name: getattr(admin, c.name) for c in User.__table__.columns}

    _fk_checks(False)
    for table in reversed(db.metadata.sorted_tables):
        if table.name in to_delete:
            db.session.execute(table.delete())
    if scope == 'zero':
        from app.models.setting import Setting
        db.session.execute(db.delete(Setting).where(Setting.setting_key.in_(ZERO_SETTINGS)))
        if 'personalizacion' in extras:
            from sqlalchemy import or_
            db.session.execute(db.delete(Setting).where(or_(*[Setting.setting_key.like(p + '%') for p in BRANDING_PREFIXES]),
                                                       Setting.setting_key != 'company_logo_keep'))
            db.session.execute(db.delete(Setting).where(Setting.setting_key.in_(('company_name', 'company_logo', 'ui.favicon'))))
        if 'listas' in extras:
            from app.core.catalogs import CatalogValue
            db.session.execute(db.delete(CatalogValue))
        if 'usuarios' in extras:
            from datetime import datetime as _dt
            from app.models.user import User
            db.session.execute(db.update(User).where(User.id != admin_id, User.deleted_at.is_(None))
                               .values(is_active=False, deleted_at=_dt.utcnow()))
    if scope == 'transactions':
        from app.blueprints.metodo.models import DiagnosticEntry
        db.session.execute(db.update(DiagnosticEntry).values(source_work_order_id=None))
        from app.blueprints.safety.models import SafetyProcedureLink
        db.session.execute(db.delete(SafetyProcedureLink).where(SafetyProcedureLink.work_order_id.isnot(None)))
        if zero_stock:
            from app.blueprints.spare_parts.models import InventoryStock
            db.session.execute(db.update(InventoryStock).values(current_stock=0))
    if admin_row:
        from app.models.user import User
        db.session.execute(User.__table__.insert(), [admin_row])
    _fk_checks(True)
    db.session.commit()

    root = current_app.config['UPLOAD_FOLDER']
    partial = tables is not None and set(tables) != tables_for_scope(scope)
    if partial:
        pass            # punto cero selectivo: se conservan los archivos (fotos, documentos) de lo que se conserva
    elif scope == 'transactions':
        _clear_folder(root, keep=CATALOG_UPLOADS | CONFIG_UPLOADS)
    elif scope in ('all_data', 'zero'):
        _clear_folder(root, keep=CONFIG_UPLOADS)
    else:
        _clear_folder(root)

    from app.services.bootstrap import initialize
    from app.services.schedule_service import sync_all_groups
    if scope == 'factory':
        initialize(with_roadmap=True)
        from app.core.access import assign_profile
        from app.core.models import Profile
        from app.models.user import User
        admin = db.session.get(User, admin_id)
        assign_profile(admin, Profile.query.filter_by(key='admin').first())
        db.session.commit()
    else:
        sync_all_groups()
    from app.core.access import audit
    if scope == 'zero' and _is_sqlite():
        db.session.commit()
        with db.engine.connect() as conn:
            conn.exec_driver_sql('VACUUM')
    audit('reset', f'Restablecimiento: {SCOPES[scope][0] if scope in SCOPES else "Punto cero"}', f'Respaldo previo: {os.path.basename(backup_path)}',
          user=db.session.get(__import__('app.models.user', fromlist=['User']).User, admin_id))
    return backup_path, admin_username
