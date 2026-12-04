"""Avisos de los módulos nuevos (v2.21): OT vencida por prioridad, calibraciones, herramientas prestadas, compras y
respaldo fallido. Todos pasan por ``create_notification`` y respetan la configuración de la empresa y de cada persona.
"""
from datetime import date, datetime, timedelta

from flask import url_for

from app import db


def _rule(event_type):
    from app.models.notification_rule import NotificationRule
    return NotificationRule.query.filter_by(event_type=event_type, is_active=True).first()


def _users_by_roles(roles_text):
    from app.models.user import User
    roles = [r.strip() for r in (roles_text or '').split(',') if r.strip()]
    if not roles:
        return []
    return User.query.filter(User.role.in_(roles), User.is_active.is_(True)).all()


def _link(endpoint, **kwargs):
    try:
        return url_for(endpoint, _external=True, **kwargs)
    except Exception:   # noqa: BLE001 - sin contexto de petición
        return None


def _send(user_ids, title, message, event_type, related_id=None, link=None):
    from app.notifications_helper import create_notification
    sent = 0
    for uid in {u for u in user_ids if u}:
        try:
            if create_notification(user_id=uid, title=title, message=message, event_type=event_type,
                                   related_id=related_id, link=link) is not None:
                sent += 1
        except Exception:   # noqa: BLE001 - un aviso fallido no detiene los demás
            db.session.rollback()
    return sent


def check_sla_overdue(now=None):
    """OT abiertas que pasaron la fecha límite de su prioridad."""
    from app.models.work_order import WorkOrder
    rule = _rule('work_order_sla_overdue')
    if rule is None:
        return 0
    now = now or datetime.utcnow()
    supervisors = [u.id for u in _users_by_roles(rule.target_roles or 'supervisor')]
    sent = 0
    for wo in WorkOrder.query.filter(WorkOrder.priority_due_at.isnot(None), WorkOrder.priority_due_at < now,
                                     WorkOrder.status.notin_(('completed', 'closed', 'cancelled'))).all():
        late = now - wo.priority_due_at
        hours = int(late.total_seconds() // 3600)
        text = f'{hours} h' if hours < 48 else f'{hours // 24} días'
        level = f' {wo.priority_level}' if getattr(wo, 'priority_level', None) else ''
        sent += _send([wo.assigned_to_id] + supervisors, f'OT{level} vencida: {wo.number}',
                      f'La OT {wo.number} pasó su fecha límite hace {text} y sigue abierta.',
                      'work_order_sla_overdue', related_id=wo.id, link=_link('work_orders.view_order', id=wo.id))
    return sent


def check_tool_calibrations(today=None):
    from app.blueprints.tools.models import Tool
    rule = _rule('tool_calibration_due')
    if rule is None:
        return 0
    today = today or date.today()
    days = int(rule.threshold_value if rule.threshold_value is not None else 7)
    limit = today + timedelta(days=days)
    users = [u.id for u in _users_by_roles(rule.target_roles or 'supervisor,admin')]
    sent = 0
    for tool in Tool.query.filter(Tool.requires_calibration.is_(True), Tool.calibration_due.isnot(None),
                                  Tool.calibration_due <= limit, Tool.status != 'retired').all():
        left = (tool.calibration_due - today).days
        when = f'vence en {left} día(s)' if left >= 0 else f'venció hace {-left} día(s)'
        sent += _send(users, f'Calibración: {tool.code}', f'{tool.code} · {tool.name}: la calibración {when} '
                      f'({tool.calibration_due:%d/%m/%Y}).', 'tool_calibration_due', related_id=tool.id,
                      link=_link('tools.view', id=tool.id))
    return sent


def check_tool_checkouts(now=None):
    from app.blueprints.tools.models import Tool, ToolUsage
    rule = _rule('tool_checkout_overdue')
    if rule is None:
        return 0
    now = now or datetime.utcnow()
    days = float(rule.threshold_value if rule.threshold_value is not None else 3)
    cutoff = now - timedelta(days=days)
    supervisors = [u.id for u in _users_by_roles(rule.target_roles or 'supervisor')]
    sent = 0
    for usage in ToolUsage.query.filter(ToolUsage.usage_type == 'checkout', ToolUsage.returned_at.is_(None),
                                        ToolUsage.created_at <= cutoff).all():
        tool = db.session.get(Tool, usage.tool_id)
        if tool is None:
            continue
        held = (now - usage.created_at).days
        sent += _send([usage.user_id] + supervisors, f'Herramienta sin devolver: {tool.code}',
                      f'{tool.code} · {tool.name} lleva {held} día(s) prestada.', 'tool_checkout_overdue',
                      related_id=usage.id, link=_link('tools.view', id=tool.id))
    return sent


def run_all():
    for check in (check_sla_overdue, check_tool_calibrations, check_tool_checkouts):
        try:
            check()
        except Exception as exc:   # noqa: BLE001
            db.session.rollback()
            print(f'[{datetime.now()}] ⚠️ Error en {check.__name__}: {exc}')


# --- Avisos por evento ------------------------------------------------------------------------------------------

def purchase_requested(po, actor_id=None):
    rule = _rule('purchase_requested')
    if rule is None:
        return 0
    users = [u.id for u in _users_by_roles(rule.target_roles or 'admin,supervisor') if u.id != actor_id]
    who = po.requested_by.username if getattr(po, 'requested_by', None) else 'alguien'
    return _send(users, f'Compra solicitada: {po.number}', f'{who} solicitó la orden de compra {po.number}'
                 + (f' para la OT {po.work_order.number}' if getattr(po, 'work_order', None) else '') + '.',
                 'purchase_requested', related_id=po.id, link=_link('compras.order_view', po_id=po.id))


def purchase_received(po, actor_id=None):
    if _rule('purchase_received') is None:
        return 0
    users = [po.requested_by_id]
    wo = getattr(po, 'work_order', None)
    if wo is not None:
        users.append(wo.assigned_to_id)
    users = [u for u in users if u and u != actor_id]
    state = 'completa' if po.status == 'recibida' else 'parcial'
    return _send(users, f'Material recibido: {po.number}', f'Se registró la recepción {state} de {po.number}'
                 + (f' (OT {wo.number})' if wo is not None else '') + '.', 'purchase_received', related_id=po.id,
                 link=_link('compras.order_view', po_id=po.id))


def backup_failed(error):
    rule = _rule('backup_failed')
    if rule is None:
        return 0
    users = [u.id for u in _users_by_roles(rule.target_roles or 'admin')]
    return _send(users, 'El respaldo automático falló', f'No se pudo generar el respaldo del día: {str(error)[:300]}',
                 'backup_failed', link=_link('config.backups') or None)
