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
    """
    Crea una notificación usando el event_type (debe existir en notification_rules).
    Solo se envía correo para eventos NO preventivos.

    🔥 IMPORTANTE: Para event_type='activity_responsible_assigned', la notificación
    se envía SIEMPRE al usuario asignado, sin importar su rol.
    """
    print(f"\n🔔 CREATE_NOTIFICATION llamado:")
    print(f"   user_id: {user_id}")
    print(f"   event_type: {event_type}")
    print(f"   title: {title[:50]}..." if len(title) > 50 else f"   title: {title}")

    # Buscar la regla
    rule = NotificationRule.query.filter_by(event_type=event_type, is_active=True).first()
    if not rule:
        print(f"   ❌ Regla no encontrada para event_type: {event_type}")
        return

    print(f"   ✅ Regla encontrada: {rule.name} (ID: {rule.id})")

    # ============================================
    # 🔥 EXCEPCIÓN: activity_responsible_assigned
    # Siempre se envía al usuario asignado, sin importar su rol
    # ============================================
    if event_type == 'activity_responsible_assigned':
        print(f"   🔥 Notificación directa a usuario asignado (sin filtro de roles)")
        # Saltamos la verificación de preferencias y throttling
        # porque es una notificación directa

        # Crear notificación in-app directamente
        notif = Notification(
            user_id=user_id,
            rule_id=rule.id,
            title=title,
            message=message,
            link=link,
            related_id=related_id,
            last_sent_at=datetime.utcnow()
        )

        db.session.add(notif)
        db.session.commit()

        print(f"   ✅ Notificación creada en BD (ID: {notif.id})")

        # Enviar correo si el usuario tiene email y lo permite
        user = User.query.get(user_id)
        if user and user.email:
            # Verificar si el usuario tiene preferencias de correo
            pref = UserNotificationPreference.query.filter_by(
                user_id=user_id,
                rule_id=rule.id
            ).first()

            # Si no hay preferencias, crear por defecto (con email habilitado)
            if not pref:
                pref = UserNotificationPreference(
                    user_id=user_id,
                    rule_id=rule.id,
                    is_enabled=True,
                    channel_in_app=True,
                    channel_email=True
                )
                db.session.add(pref)
                db.session.commit()

            # Enviar correo si está habilitado
            if pref.channel_email:
                print(f"   📧 Enviando correo a {user.email}")
                try:
                    # Usar plantilla genérica para esta notificación
                    send_email(
                        user.email,
                        title,
                        message,
                        None,  # Sin plantilla específica (usa genérica)
                        {
                            'user_name': user.username,
                            'link': link or url_for('preventive.tasks', _external=True)
                        },
                        user_id=user.id
                    )
                except Exception as e:
                    print(f"   ⚠️ Error enviando correo: {str(e)}")

        return notif

    # ============================================
    # FLUJO NORMAL PARA LAS DEMÁS NOTIFICACIONES
    # ============================================

    # Verificar preferencias del usuario
    pref = UserNotificationPreference.query.filter_by(
        user_id=user_id,
        rule_id=rule.id
    ).first()

    # Si no hay preferencias, crearlas por defecto
    if not pref:
        print(f"   ⚠️ No hay preferencias para usuario {user_id}, regla {rule.id} - creando predeterminadas")

        pref = UserNotificationPreference(
            user_id=user_id,
            rule_id=rule.id,
            is_enabled=True,
            channel_in_app=True,
            channel_email=True
        )

        db.session.add(pref)
        db.session.commit()

        print(f"   ✅ Preferencias creadas: is_enabled={pref.is_enabled}")

    if not pref.is_enabled:
        print(f"   ⚠️ Usuario {user_id} tiene deshabilitadas las notificaciones para esta regla (is_enabled=False)")
        return

    print(f"   ✅ Preferencias: is_enabled={pref.is_enabled}, "
          f"channel_in_app={pref.channel_in_app}, "
          f"channel_email={pref.channel_email}")

    # Throttling: no repetir en menos de throttling_hours
    if rule.throttling_hours and rule.throttling_hours > 0:
        last_notif = Notification.query.filter_by(
            user_id=user_id,
            rule_id=rule.id,
            related_id=related_id
        ).order_by(Notification.created_at.desc()).first()

        if (last_notif and
                last_notif.created_at > datetime.utcnow() - timedelta(hours=rule.throttling_hours)):
            print(f"   ⏱️ Throttling activo: última notificación fue a las {last_notif.created_at}")
            return

        print(f"   ✅ Throttling pasado: última notificación hace más de {rule.throttling_hours} horas")

    # ============================================
    # CREAR EL LINK USANDO url_for CON _external=True
    # ============================================
    if link is None and related_id is not None:
        # Generar enlace automáticamente según el tipo de evento
        if event_type == 'work_order_assigned' or event_type == 'work_order_completed' or event_type == 'work_order_overdue':
            try:
                link = url_for('work_orders.view_order', id=related_id, _external=True)
            except:
                # Fallback si falla url_for
                link = f"/work-orders/{related_id}"
        elif event_type == 'equipment_life_critical':
            try:
                link = url_for('equipment.view_equipment', id=related_id, _external=True)
            except:
                link = f"/equipment/{related_id}"
        elif event_type.startswith('line_stop_'):
            try:
                link = url_for('line_stops.detail', id=related_id, _external=True)
            except:
                link = f"/line-stops/{related_id}"
        elif event_type.startswith('preventive_'):
            try:
                link = url_for('preventive.tasks', _external=True)
            except:
                link = "/preventive/tasks"
        elif event_type.startswith('inventory_'):
            try:
                link = url_for('spare_parts.inventory', _external=True)
            except:
                link = "/spare-parts/inventory"
    elif link is not None and not link.startswith('http'):
        # Si el link es relativo, convertirlo a absoluto usando url_for con _external
        try:
            # Si el link es una ruta Flask, intentar usar url_for
            if link.startswith('/'):
                # Extraer el endpoint de la URL (aproximado)
                # Esto es un fallback, lo ideal es que se pase el link ya completo
                pass
        except:
            pass

    print(f"   🔗 Link generado: {link}")

    # Crear notificación in-app
    notif = Notification(
        user_id=user_id,
        rule_id=rule.id,
        title=title,
        message=message,
        link=link,
        related_id=related_id,
        last_sent_at=datetime.utcnow()
    )

    db.session.add(notif)
    db.session.commit()

    print(f"   ✅ Notificación creada en BD (ID: {notif.id})")

    # ============================================
    # DETERMINAR SI DEBE ENVIARSE CORREO
    # ============================================
    if event_type.startswith('preventive_'):
        print(f"   📧 Evento preventivo '{event_type}' - No se envía correo (se envía aparte con PDF)")
        return notif

    # ============================================
    # EVITAR CORREO INDIVIDUAL PARA TODOS LOS EVENTOS DE PAROS DE LÍNEA
    # ============================================
    if event_type.startswith('line_stop_'):
        print(
            f"   📧 Evento de paro '{event_type}' - No se envía correo individual (se envía agrupado desde services.py)")
        return notif

    # ============================================
    # PREPARAR DATOS PARA CORREO
    # ============================================
    template_name = None

    user_obj = User.query.get(user_id)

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

    # ============================================
    # ENVIAR CORREO
    # ============================================
    if pref.channel_email:
        user = User.query.get(user_id)

        print(f"   📧 Usuario tiene email habilitado: channel_email={pref.channel_email}")

        if rule.recipient_config and rule.recipient_config.get('type') != 'none':
            config = rule.recipient_config
            recipients = []

            if config['type'] == 'all':
                all_users = User.query.filter(User.email.isnot(None)).all()
                recipients = [u.email for u in all_users]

            elif config['type'] == 'roles':
                roles = config.get('targets', [])
                users_in_roles = User.query.filter(
                    User.role.in_(roles),
                    User.email.isnot(None)
                ).all()
                recipients = [u.email for u in users_in_roles]

            elif config['type'] == 'users':
                user_ids = config.get('targets', [])
                users_list = User.query.filter(
                    User.id.in_(user_ids),
                    User.email.isnot(None)
                ).all()
                recipients = [u.email for u in users_list]

            elif config['type'] == 'external':
                recipients = config.get('targets', [])

            if recipients:
                print(f"   📧 Enviando correo a {len(recipients)} destinatarios")

                send_email(
                    recipients,
                    title,
                    message,
                    template_name,
                    template_data,
                    user_id=None
                )

                return notif

        else:
            if user and user.email:
                print(f"   📧 Enviando correo individual a {user.email}")

                send_email(
                    user.email,
                    title,
                    message,
                    template_name,
                    template_data,
                    user_id=user.id
                )

    else:
        print(f"   📧 Usuario NO tiene email habilitado (channel_email=False)")

    print(f"   ✅ CREATE_NOTIFICATION finalizado exitosamente")

    return notif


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