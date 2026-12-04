from app import db
from app.models.notification import Notification
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.user import User
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.email_dispatcher import send_email
from app.utils import format_datetime, format_date
from datetime import datetime, timedelta
from flask import url_for
from flask_login import current_user


def _mail_card(event_type, related_id, link):
    """Tarjeta común del correo (misma estructura que en pantalla). None si no aplica."""
    try:
        from app.core import status_catalog as sc
        if event_type.startswith('work_order_') and related_id:
            from app.models.work_order import WorkOrder
            o = WorkOrder.query.get(related_id)
            if not o:
                return None
            label, meaning, who, nxt = sc.info('work_order', o.status)
            icon = {'vencido': '⚠️', 'completado': '✅', 'en_curso': '🛠️', 'en_espera': '⏳', 'cancelado': '⛔'}.get(meaning, '🕒')
            due = o.priority_due_at.strftime('%d/%m/%Y %H:%M') if getattr(o, 'priority_due_at', None) else None
            eq = f'{o.equipment.code} · {o.equipment.name}' if o.equipment else ''
            return {'title': f'OT {o.number}', 'subtitle': eq, 'status': label, 'icon': icon,
                    'responsible': sc.person(o.assigned_to) if o.assigned_to else None, 'next': nxt and f'{nxt} ({who})',
                    'due': due, 'link': link, 'action': 'Abrir la orden'}
    except Exception:   # noqa: BLE001
        return None
    return None


def create_notification(user_id, title, message, event_type, related_id=None, link=None):
    """Crea un aviso para ``user_id`` según el catálogo (v2.21).

    * La regla del aviso debe existir y estar activa (el catálogo la crea al arrancar).
    * Campanita y correo según lo que permite la empresa y lo que eligió la persona (``notify_prefs.effective``).
    * Correo inmediato o al resumen diario; las copias adicionales de la regla se mandan una sola vez por aviso.
    * Paros de línea y preventivos mandan su correo agrupado aparte (con su plantilla o PDF).
    Devuelve la notificación creada, o None si no aplica (apagado, repetido o sin regla).
    """
    from app.services import notify_prefs

    rule = NotificationRule.query.filter_by(event_type=event_type).first()
    if rule is None:
        from app.core.notification_catalog import event as catalog_event, sync_rules
        if catalog_event(event_type):
            sync_rules()
            rule = NotificationRule.query.filter_by(event_type=event_type).first()
    if rule is None or not rule.is_active:
        return None
    user_obj = User.query.get(user_id)
    if user_obj is None or not user_obj.is_active:
        return None

    eff = notify_prefs.effective(user_obj, rule)
    if not eff['bell'] and not eff['email']:
        return None

    # No repetir el mismo aviso del mismo registro antes de N horas
    if rule.throttling_hours and rule.throttling_hours > 0:
        last_notif = Notification.query.filter_by(user_id=user_id, rule_id=rule.id, related_id=related_id)             .order_by(Notification.created_at.desc()).first()
        if last_notif and last_notif.created_at > datetime.utcnow() - timedelta(hours=rule.throttling_hours):
            return None

    if link is None and related_id is not None:
        link = _default_link(event_type, related_id)

    notif = Notification(user_id=user_id, rule_id=rule.id, title=title, message=message, link=link,
                         related_id=related_id, last_sent_at=datetime.utcnow(), in_app=eff['bell'],
                         is_read=not eff['bell'])
    db.session.add(notif)
    db.session.commit()

    # Paros de línea y preventivos: el correo se manda agrupado desde su módulo
    if event_type.startswith('preventive_') or event_type.startswith('line_stop_') or event_type == 'custom_alert':
        return notif

    template_data = {'user_name': user_obj.username, 'link': link}
    template_data['card'] = _mail_card(event_type, related_id, link)
    template_name = None


    template_data = {
        'user_name': user_obj.username if user_obj else 'Usuario',
        'link': link
    }
    template_data['card'] = _mail_card(event_type, related_id, link)

    if event_type == 'work_order_assigned' and related_id:
        order = WorkOrder.query.get(related_id)

        if order:
            template_data.update({
                'order_number': order.number,
                'equipment_name': order.equipment.name if order.equipment else 'No especificado',
                'equipment_location': order.equipment.location if order.equipment else 'No especificada',
                'problem_description': order.problem_description,
                'assigned_date': format_datetime(order.assigned_at or order.created_at)
            })

            template_name = 'email/work_order_assigned.html'

            print(f"   📧 Preparando correo para work_order_assigned")

    elif event_type == 'work_order_completed' and related_id:
        order = WorkOrder.query.get(related_id)

        if order:
            template_data.update({
                'order_number': order.number,
                'equipment_name': order.equipment.name if order.equipment else 'No especificado',
                'technician_name': current_user.username if current_user.is_authenticated else 'Técnico',
                'resolution': order.resolution or 'No especificada',
                'downtime_hours': order.downtime_hours or 0
            })

            template_name = 'email/work_order_completed.html'

            print(f"   📧 Preparando correo para work_order_completed")

    elif event_type == 'work_order_overdue' and related_id:
        order = WorkOrder.query.get(related_id)

        if order:
            from datetime import date

            overdue_days = (
                        date.today() - order.assigned_at.date()).days if order.assigned_at else rule.threshold_value or 7

            template_data.update({
                'order_number': order.number,
                'equipment_name': order.equipment.name if order.equipment else 'No especificado',
                'assigned_date': format_date(order.assigned_at or order.created_at),
                'overdue_days': overdue_days
            })

            template_name = 'email/work_order_overdue.html'

            print(f"   📧 Preparando correo para work_order_overdue")

    elif event_type == 'equipment_life_critical' and related_id:
        eq = Equipment.query.get(related_id)

        if eq:
            template_data.update({
                'equipment_code': eq.code,
                'equipment_name': eq.name,
                'estimated_life_hours': eq.estimated_life_hours or 0,
                'total_operating_hours': eq.total_operating_hours or 0,
                'life_remaining_hours': eq.life_remaining_hours or 0,
                'equipment_location': eq.location or 'No especificada'
            })

            template_name = 'email/equipment_life_critical.html'

            print(f"   📧 Preparando correo para equipment_life_critical")


    if eff['email']:
        if eff['mode'] == 'digest':
            notify_prefs.add_digest(user_id, rule, title, message, link)
        else:
            try:
                send_email(user_obj.email, title, message, template_name, template_data, user_id=user_obj.id)
            except Exception as exc:   # noqa: BLE001 - el correo nunca impide el aviso en pantalla
                print(f"   ⚠️ Error enviando correo: {exc}")

    # Copias adicionales configuradas en la regla: una sola vez por aviso (no una por destinatario)
    if rule.recipient_config and rule.allow_email is not False and notify_prefs.cc_once(rule, related_id, title):
        extra = [e for e in notify_prefs.cc_recipients(rule) if e and e != user_obj.email]
        if extra:
            try:
                send_email(extra, title, message, template_name, template_data, user_id=None)
            except Exception as exc:   # noqa: BLE001
                print(f"   ⚠️ Error enviando copia: {exc}")
    return notif


def _default_link(event_type, related_id):
    endpoints = [(('work_order_assigned', 'work_order_completed', 'work_order_overdue', 'work_order_sla_overdue'),
                  'work_orders.view_order', {'id': related_id}, f'/work-orders/{related_id}'),
                 (('equipment_life_critical',), 'equipment.view_equipment', {'id': related_id}, f'/equipment/{related_id}')]
    for events, endpoint, kwargs, fallback in endpoints:
        if event_type in events:
            try:
                return url_for(endpoint, _external=True, **kwargs)
            except Exception:   # noqa: BLE001
                return fallback
    prefixes = [('line_stop_', 'line_stops.detail', {'id': related_id}, f'/line-stops/{related_id}'),
                ('preventive_', 'preventive.tasks', {}, '/preventive/tasks'),
                ('inventory_', 'spare_parts.inventory', {}, '/spare-parts/inventory')]
    for prefix, endpoint, kwargs, fallback in prefixes:
        if event_type.startswith(prefix):
            try:
                return url_for(endpoint, _external=True, **kwargs)
            except Exception:   # noqa: BLE001
                return fallback
    return None


def notify_all_users(title, message, event_type, related_id=None, link=None):
    """Envía notificación interna a TODOS los usuarios activos."""
    from app.models.user import User
    users = User.query.filter_by(is_active=True).all()

    print(f"\n📢 NOTIFY_ALL_USERS - {event_type}")
    print(f"   Título: {title}")
    print(f"   Mensaje: {message}")
    print(f"   Total usuarios activos: {len(users)}")

    for user in users:
        print(f"   → Notificando a: {user.username} (rol: {user.role})")
        create_notification(
            user_id=user.id,
            title=title,
            message=message,
            event_type=event_type,
            related_id=related_id,
            link=link
        )