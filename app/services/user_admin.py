"""Eliminación controlada de usuarios (sólo administradores).

* Sin historial: se borra la cuenta y sus preferencias.
* Con historial (órdenes, avisos, ejecuciones, firmas…): se retira. Desaparece de listas y selectores y no puede
  entrar, pero los registros conservan quién los hizo. Un administrador puede restaurarla.

En ambos casos hay que entregar antes los pendientes abiertos, y nunca se elimina a la última persona
administradora ni a uno mismo.
"""
from datetime import datetime

from app import db

# Datos propios de la cuenta: no son historial de la operación
PERSONAL = {
    'user_profiles': 'user_id', 'notifications': 'user_id', 'user_notification_preferences': 'user_id',
    'user_email_override': 'user_id', 'user_currency_preferences': 'user_id', 'roadmap_shared_users': 'user_id',
    'admin_successors': 'user_id', 'line_stop_members': 'user_id', 'custom_alert_recipients': 'user_id',
}
LABELS = {
    'work_orders': 'Órdenes de trabajo', 'incidents': 'Avisos', 'incident_history': 'Historial de avisos',
    'preventive_execution_log': 'Preventivos ejecutados', 'schedule_history': 'Cambios de programa',
    'spare_part_movements': 'Movimientos de almacén', 'attachments': 'Archivos de órdenes', 'minutes': 'Minutas',
    'audit_logs': 'Bitácora', 'line_stops': 'Paros de línea', 'line_stop_history': 'Historial de paros',
    'safety_lockouts': 'Bloqueos de seguridad', 'workflow_actions': 'Aprobaciones', 'documents': 'Documentos',
    'document_versions': 'Versiones de documentos', 'external_services': 'Servicios externos',
    'qr_scan_logs': 'Escaneos QR', 'tool_usages': 'Uso de herramientas', 'failure_analyses': 'Análisis de fallos',
    'roadmap_tasks': 'Roadmap', 'method_decisions': 'Decisiones con diagrama',
}


class UserAdminError(ValueError):
    pass


def _references(user):
    """(tabla, columna) -> cantidad, de todo lo que apunta a la persona fuera de sus datos propios."""
    from app.models.user import User
    found = {}
    for table in db.metadata.sorted_tables:
        for column in table.columns:
            if not any(fk.column.table is User.__table__ for fk in column.foreign_keys):
                continue
            if PERSONAL.get(table.name) == column.name or table is User.__table__:
                continue
            n = db.session.execute(db.select(db.func.count()).select_from(table).where(column == user.id)).scalar()
            if n:
                found[(table.name, column.name)] = n
    return found


def history(user):
    """[(etiqueta, cantidad)] para mostrar antes de eliminar."""
    totals = {}
    for (table, _), n in _references(user).items():
        label = LABELS.get(table, table.replace('_', ' ').capitalize())
        totals[label] = totals.get(label, 0) + n
    return sorted(totals.items(), key=lambda x: -x[1])


def check(user, actor):
    """Motivo por el que no se puede eliminar, o None."""
    from app.services import succession
    if not actor or actor.role != 'admin':
        return 'Sólo un administrador puede eliminar usuarios.'
    if user.id == actor.id:
        return 'No puedes eliminar tu propia cuenta.'
    if succession.is_last_admin(user):
        return 'Es la única persona administradora: nombra antes a otra.'
    if user.deleted_at:
        return 'Ya está eliminada.'
    return None


def open_work(user):
    from app.services import handover
    return sum(r['count'] for r in handover.pending(user))


def delete(user, actor):
    """Elimina o retira. Devuelve 'borrada' o 'retirada'."""
    from app.core.access import audit
    from app.services import handover
    reason = check(user, actor)
    if reason:
        raise UserAdminError(reason)
    if open_work(user):
        raise UserAdminError('Tiene pendientes abiertos: entrégalos primero a otra persona.')
    if handover.loans(user):
        raise UserAdminError('Tiene herramienta prestada sin devolver.')
    name, refs = user.username, _references(user)
    for table, column in PERSONAL.items():
        t = db.metadata.tables.get(table)
        if t is not None and not (refs and table in ('user_profiles', 'user_email_override', 'user_currency_preferences')):
            db.session.execute(t.delete().where(t.c[column] == user.id))
    if refs:
        user.is_active = False
        user.deleted_at = datetime.utcnow()
        result = 'retirada'
        db.session.commit()
    else:
        db.session.expire(user)
        db.session.delete(user)
        db.session.commit()
        result = 'borrada'
    audit('users', f'Cuenta {result}', name + (f' · conserva {sum(refs.values())} registros' if refs else ''), actor)
    return result


def restore(user, actor):
    from app.core.access import audit
    if actor.role != 'admin':
        raise UserAdminError('Sólo un administrador puede restaurar usuarios.')
    user.deleted_at = None
    user.is_active = True
    db.session.commit()
    audit('users', 'Cuenta restaurada', user.username, actor)
