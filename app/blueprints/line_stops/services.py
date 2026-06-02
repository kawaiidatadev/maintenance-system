from datetime import datetime
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopHistory, LineStopStatus
from app.models.user import User
from app.models.areas import Area, AreaResponsible
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference  # ← Import añadido
from app.notifications_helper import create_notification
from app.email_dispatcher import send_email_to_multiple_recipients
from flask import url_for, current_app
from flask_login import current_user
import json


# ------------------------------
# Funciones auxiliares
# ------------------------------

def get_elapsed_seconds(line_stop):
    """Calcula los segundos transcurridos desde el inicio hasta ahora (si no está resuelto) o el total almacenado."""
    if line_stop.status in [LineStopStatus.RESOLVED, LineStopStatus.DISCARDED]:
        return line_stop.total_duration_seconds or 0
    now = datetime.utcnow()
    return int((now - line_stop.started_at).total_seconds())


def get_area_by_name(area_name):
    """Obtiene un área por su nombre (único)"""
    return Area.query.filter_by(name=area_name, is_active=True).first()


def get_area_by_id(area_id):
    """Obtiene un área por su ID"""
    return Area.query.get(area_id)


def get_supervisors_by_area(area_id):
    """Retorna lista de usuarios activos con posición 'supervisor' en el área dada."""
    responsables = AreaResponsible.query.filter_by(
        area_id=area_id,
        position='supervisor',
        is_active=True
    ).all()
    return [r.user for r in responsables if r.user and r.user.is_active]


def get_managers_by_area_hierarchy(area_id):
    """
    Retorna lista de usuarios activos con posición 'manager' en el área dada y en sus áreas padres.
    Escalación jerárquica completa hacia arriba.
    """
    managers = set()
    area = get_area_by_id(area_id)
    current = area

    while current:
        responsables = AreaResponsible.query.filter_by(
            area_id=current.id,
            position='manager',
            is_active=True
        ).all()
        for resp in responsables:
            if resp.user and resp.user.is_active:
                managers.add(resp.user)
        current = current.parent

    return list(managers)


def get_line_leaders_by_area(area_id):
    """Retorna lista de usuarios activos con posición 'line_leader' en el área dada."""
    responsables = AreaResponsible.query.filter_by(
        area_id=area_id,
        position='line_leader',
        is_active=True
    ).all()
    return [r.user for r in responsables if r.user and r.user.is_active]


def add_history_entry(line_stop_id, user_id, user_role, action, decision=None, comment=None, elapsed_seconds=None):
    """Registra una entrada en el historial del evento."""
    if elapsed_seconds is None:
        line_stop = LineStop.query.get(line_stop_id)
        elapsed_seconds = get_elapsed_seconds(line_stop) if line_stop else 0
    history = LineStopHistory(
        line_stop_id=line_stop_id,
        user_id=user_id,
        user_role=user_role,
        action=action,
        decision=decision,
        comment=comment,
        timestamp=datetime.utcnow(),
        elapsed_seconds=elapsed_seconds
    )
    db.session.add(history)
    db.session.commit()


def get_notification_rule(event_type):
    """Obtiene la regla de notificación activa para un tipo de evento."""
    return NotificationRule.query.filter_by(event_type=event_type, is_active=True).first()


def get_user_email(user):
    """Retorna el correo alternativo si existe, sino el principal."""
    from app.models.user_email_override import UserEmailOverride
    override = UserEmailOverride.query.filter_by(user_id=user.id).first()
    if override and override.alternative_email:
        return override.alternative_email
    return user.email


def format_elapsed_time(seconds):
    """Formatea segundos a formato HH:MM:SS"""
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def get_link(endpoint, **kwargs):
    """
    Genera un enlace completo usando la BASE_URL configurada.
    """
    base_url = current_app.config.get('BASE_URL', 'http://10.2.0.112:5000')
    return f"{base_url}{url_for(endpoint, **kwargs)}"


def notify_users(users, event_type, title_template, message_template, link, related_id, elapsed_seconds=0, area_name=None):
    """
    Envía notificaciones internas y correos a una lista de usuarios.
    """
    from app.models.setting import Setting
    rule = get_notification_rule(event_type)
    if not rule:
        print(f"⚠️ Regla '{event_type}' no encontrada")
        return

    recipients = []
    for user in users:
        formatted_message = message_template.format(
            user_name=user.username,
            elapsed=format_elapsed_time(elapsed_seconds),
            area=area_name or ''
        )
        create_notification(
            user_id=user.id,
            title=title_template,
            message=formatted_message,
            event_type=event_type,
            related_id=related_id,
            link=link
        )
        email = get_user_email(user)
        if email:
            recipients.append(email)

    if recipients and Setting.get('brevo_enabled') == 'true' and rule:
        from app.models.user_notification_preference import UserNotificationPreference
        any_pref = UserNotificationPreference.query.filter_by(rule_id=rule.id).first()
        if any_pref and any_pref.channel_email:
            context = {
                'elapsed_time': format_elapsed_time(elapsed_seconds),
                'area': area_name or '',
                'link': link,
                'event_type': event_type
            }
            send_email_to_multiple_recipients(
                to_emails=recipients,
                subject=title_template,
                template=f'email/{event_type}.html',
                context=context
            )


def notify_specific_user(user_id, title, message, event_type, related_id, link):
    """Notifica a un usuario específico."""
    user = User.query.get(user_id)
    if user and user.is_active:
        print(f"📢 Notificando a usuario específico: {user.username}")
        create_notification(
            user_id=user_id,
            title=title,
            message=message,
            event_type=event_type,
            related_id=related_id,
            link=link
        )


# ------------------------------
# Funciones principales
# ------------------------------

def create_line_stop(leader_id, area, area_id=None, initial_comment=None):
    """
    Crea un nuevo evento de paro de línea.
    - Si el creador es supervisor: el paro se confirma automáticamente y se notifica a gerentes.
    - Si el creador es líder/otro: se notifica a supervisores.
    """
    user = User.query.get(leader_id)
    user_role = user.role if user else 'desconocido'
    user_name = user.username if user else 'Desconocido'

    print("\n" + "=" * 70)
    print(f"🔍 CREATE_LINE_STOP - Iniciando paro")
    print(f"   Usuario: {user_name} (ID: {leader_id}, Rol: {user_role})")
    print(f"   Área: {area} (ID: {area_id})")
    print(f"   Comentario: {initial_comment}")
    print("=" * 70)

    line_stop = LineStop(
        area=area,
        area_id=area_id,
        started_by_id=leader_id,
        initial_comment=initial_comment,
        status=LineStopStatus.PENDING
    )
    db.session.add(line_stop)
    db.session.commit()

    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=leader_id,
        user_role=user_role,
        action='start',
        comment=initial_comment
    )

    link = get_link('line_stops.detail', id=line_stop.id)

    # ============================================
    # CASO 1: El creador es SUPERVISOR
    # ============================================
    if user_role == 'supervisor':
        print(f"\n📢 El creador es SUPERVISOR - Confirmando automáticamente el paro")

        line_stop.status = LineStopStatus.CONFIRMED
        line_stop.supervisor_decision = True
        line_stop.supervisor_comment = "Confirmado automáticamente (creado por supervisor)"
        line_stop.supervisor_decided_at = datetime.utcnow()
        line_stop.supervisor_id = leader_id
        db.session.commit()

        # Notificar directamente a GERENTES
        managers = get_managers_by_area_hierarchy(area_id) if area_id else []
        if managers:
            print(f"📢 NOTIFICANDO A {len(managers)} GERENTES:")
            for mgr in managers:
                print(f"   → Gerente: {mgr.username}")
                create_notification(
                    user_id=mgr.id,
                    title=f"⚠️ PARO CREADO POR SUPERVISOR EN {area}",
                    message=f"Supervisor {user_name} ha iniciado un paro (automáticamente confirmado). Requiere su atención.",
                    event_type='line_stop_supervisor_created',
                    related_id=line_stop.id,
                    link=link
                )
        else:
            print(f"   ⚠️ No hay gerentes asignados al área {area}")

        # También notificar a otros supervisores del área
        other_supervisors = []
        if area_id:
            all_supervisors = get_supervisors_by_area(area_id)
            other_supervisors = [s for s in all_supervisors if s.id != leader_id]

        if other_supervisors:
            print(f"📢 NOTIFICANDO A OTROS {len(other_supervisors)} SUPERVISORES:")
            for sup in other_supervisors:
                print(f"   → Supervisor: {sup.username}")
                create_notification(
                    user_id=sup.id,
                    title=f"🛑 PARO CREADO POR SUPERVISOR EN {area}",
                    message=f"Supervisor {user_name} ha iniciado un paro en el área {area}. Ya está confirmado automáticamente.",
                    event_type='line_stop_supervisor_created',
                    related_id=line_stop.id,
                    link=link
                )

    # ============================================
    # CASO 2: El creador NO es supervisor (líder, admin, etc.)
    # ============================================
    else:
        supervisors = []
        if area_id:
            responsables = AreaResponsible.query.filter_by(
                area_id=area_id,
                position='supervisor',
                is_active=True
            ).all()
            supervisors = [resp.user for resp in responsables if resp.user and resp.user.is_active]

        if supervisors:
            print(f"\n📢 NOTIFICANDO A {len(supervisors)} SUPERVISORES:")
            for sup in supervisors:
                print(f"   → Supervisor: {sup.username}")
                create_notification(
                    user_id=sup.id,
                    title=f"🛑 NUEVO PARO EN {area} - REQUIERE SU ATENCIÓN",
                    message=f"{user_name} ({user_role}) ha iniciado un paro en el área {area}. Comentario: {initial_comment or 'Sin comentario'}",
                    event_type='line_stop_created',
                    related_id=line_stop.id,
                    link=link
                )
        else:
            print(f"\n   ⚠️ No hay supervisores asignados al área {area}")

    print("\n" + "=" * 70)
    print(f"✅ Paro creado exitosamente. ID: {line_stop.id}, Estado: {line_stop.status.value}")
    print("=" * 70 + "\n")

    return line_stop


def supervisor_decision(line_stop_id, user_id, is_real, comment):
    """
    Registra la decisión del supervisor.
    - Si CONFIRMA: notifica a GERENTES usando 'line_stop_confirmed'
    - Si DESCARTAA: notifica al LÍDER usando 'line_stop_discarded'
    """
    line_stop = LineStop.query.get_or_404(line_stop_id)
    user = User.query.get(user_id)

    print("\n" + "=" * 70)
    print(f"🔍 SUPERVISOR_DECISION")
    print(f"   Supervisor: {user.username} (ID: {user_id})")
    print(f"   Paro ID: {line_stop_id}, Área: {line_stop.area}")
    print(f"   Decisión: {'CONFIRMAR' if is_real else 'DESCARTAR'}")
    print(f"   Comentario: {comment}")
    print("=" * 70)

    if line_stop.status != LineStopStatus.PENDING:
        raise ValueError("El evento ya ha sido procesado")

    if user.role != 'supervisor':
        raise PermissionError("Solo los supervisores pueden tomar esta decisión")

    line_stop.supervisor_decision = is_real
    line_stop.supervisor_comment = comment
    line_stop.supervisor_decided_at = datetime.utcnow()
    line_stop.supervisor_id = user_id

    elapsed = get_elapsed_seconds(line_stop)
    link = get_link('line_stops.detail', id=line_stop.id)

    if is_real:
        line_stop.status = LineStopStatus.CONFIRMED

        # NOTIFICACIÓN SOLO A GERENTES
        managers = []
        if line_stop.area_id:
            managers = get_managers_by_area_hierarchy(line_stop.area_id)

        if managers:
            print(f"\n📢 NOTIFICANDO A {len(managers)} GERENTES (line_stop_confirmed):")
            for mgr in managers:
                print(f"   → Gerente: {mgr.username}")
                create_notification(
                    user_id=mgr.id,
                    title=f"⚠️ PARO CONFIRMADO EN {line_stop.area}",
                    message=f"Supervisor {user.username} ha CONFIRMADO el paro #{line_stop.id}. Motivo: {comment}",
                    event_type='line_stop_confirmed',
                    related_id=line_stop.id,
                    link=link
                )
        else:
            print(f"\n   ⚠️ No hay gerentes asignados para el área {line_stop.area}")

    else:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed

        # NOTIFICACIÓN SOLO AL LÍDER
        print(f"\n📢 NOTIFICANDO AL LÍDER ({line_stop.started_by_id}) (line_stop_discarded):")
        notify_specific_user(
            user_id=line_stop.started_by_id,
            title=f"❌ PARO DESCARTADO - {line_stop.area}",
            message=f"Supervisor {user.username} ha DESCARTADO su paro #{line_stop.id}. Motivo: {comment}",
            event_type='line_stop_discarded',
            related_id=line_stop.id,
            link=link
        )

    db.session.commit()
    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=user_id,
        user_role='supervisor',
        action='supervisor_decision',
        decision=is_real,
        comment=comment,
        elapsed_seconds=elapsed
    )

    print("\n" + "=" * 70)
    print(f"✅ Decisión de supervisor registrada")
    print("=" * 70 + "\n")

    return line_stop


def manager_decision(line_stop_id, user_id, is_real, comment):
    """
    Registra la decisión del gerente.
    - Si CONFIRMA: notifica a TODOS usando 'line_stop_official'
    - Si DESCARTAA: notifica al LÍDER y al SUPERVISOR usando 'line_stop_manager_discarded'
    """
    line_stop = LineStop.query.get_or_404(line_stop_id)
    user = User.query.get(user_id)

    print("\n" + "=" * 70)
    print(f"🔍 MANAGER_DECISION")
    print(f"   Gerente: {user.username} (ID: {user_id})")
    print(f"   Paro ID: {line_stop_id}, Área: {line_stop.area}")
    print(f"   Decisión: {'CONFIRMAR' if is_real else 'DESCARTAR'}")
    print(f"   Comentario: {comment}")
    print("=" * 70)

    if line_stop.status != LineStopStatus.CONFIRMED:
        raise ValueError("El evento debe estar confirmado por supervisor")

    if user.role != 'manager':
        raise PermissionError("Solo los gerentes pueden tomar esta decisión")

    line_stop.manager_decision = is_real
    line_stop.manager_comment = comment
    line_stop.manager_decided_at = datetime.utcnow()
    line_stop.manager_id = user_id

    elapsed = get_elapsed_seconds(line_stop)
    link = get_link('line_stops.detail', id=line_stop.id)

    if not is_real:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed

        # NOTIFICACIÓN AL LÍDER Y SUPERVISOR
        print(f"\n📢 NOTIFICANDO AL LÍDER Y SUPERVISOR - PARO DESCARTADO (line_stop_manager_discarded)")

        notify_specific_user(
            user_id=line_stop.started_by_id,
            title=f"❌ PARO DESCARTADO POR GERENTE - {line_stop.area}",
            message=f"Gerente {user.username} ha DESCARTADO el paro #{line_stop.id}. Motivo: {comment}",
            event_type='line_stop_manager_discarded',
            related_id=line_stop.id,
            link=link
        )

        if line_stop.supervisor_id:
            notify_specific_user(
                user_id=line_stop.supervisor_id,
                title=f"❌ PARO DESCARTADO POR GERENTE - {line_stop.area}",
                message=f"Gerente {user.username} ha DESCARTADO el paro #{line_stop.id}. Motivo: {comment}",
                event_type='line_stop_manager_discarded',
                related_id=line_stop.id,
                link=link
            )
    else:
        line_stop.status = LineStopStatus.CONFIRMED

        # NOTIFICACIÓN A TODOS LOS USUARIOS
        print(f"\n📢 NOTIFICANDO A TODOS LOS USUARIOS - PARO OFICIAL (line_stop_official)")

        all_users = User.query.filter_by(is_active=True).all()
        print(f"   Total usuarios: {len(all_users)}")

        for target_user in all_users:
            create_notification(
                user_id=target_user.id,
                title=f"✅ PARO OFICIALMENTE CONFIRMADO - {line_stop.area}",
                message=f"Gerente {user.username} ha CONFIRMADO oficialmente el paro #{line_stop.id}. Tiempo: {format_elapsed_time(elapsed)}",
                event_type='line_stop_official',
                related_id=line_stop.id,
                link=link
            )

    db.session.commit()
    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=user_id,
        user_role='manager',
        action='manager_decision',
        decision=is_real,
        comment=comment,
        elapsed_seconds=elapsed
    )

    print("\n" + "=" * 70)
    print(f"✅ Decisión de gerente registrada")
    print("=" * 70 + "\n")

    return line_stop


def resolve_line_stop(line_stop_id, user_id, comment):
    """
    Finaliza el paro (línea volvió a operar).
    NOTIFICACIÓN: A TODOS LOS USUARIOS usando 'line_stop_resolved'
    ENVÍO DE CORREO: UN SOLO CORREO agrupado a los usuarios con email habilitado.
    """
    line_stop = LineStop.query.get_or_404(line_stop_id)
    if line_stop.status in [LineStopStatus.RESOLVED, LineStopStatus.DISCARDED]:
        raise ValueError("El evento ya está cerrado")

    user = User.query.get(user_id)
    allowed_roles = ['line_leader', 'supervisor', 'manager', 'admin']
    if user.role not in allowed_roles:
        raise PermissionError("No tiene permiso para finalizar este paro")

    elapsed = get_elapsed_seconds(line_stop)
    line_stop.total_duration_seconds = elapsed
    line_stop.status = LineStopStatus.RESOLVED
    line_stop.resolved_at = datetime.utcnow()
    line_stop.resolved_by_id = user_id
    line_stop.resolution_comment = comment

    db.session.commit()
    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=user_id,
        user_role=user.role,
        action='resolve',
        comment=comment,
        elapsed_seconds=elapsed
    )

    link = get_link('line_stops.detail', id=line_stop.id)
    print(f"\n📢 NOTIFICANDO A TODOS - PARO RESUELTO (line_stop_resolved)")

    # Obtener regla de notificación (para saber si enviar correo)
    rule = NotificationRule.query.filter_by(event_type='line_stop_resolved', is_active=True).first()
    all_users = User.query.filter_by(is_active=True).all()

    email_recipients = []  # Lista de emails únicos para correo agrupado

    for target_user in all_users:
        # Crear notificación interna (ya no enviará correo por modificación en notifications_helper)
        create_notification(
            user_id=target_user.id,
            title=f"✅ PARO RESUELTO - {line_stop.area}",
            message=f"{user.username} ha RESUELTO el paro #{line_stop.id}. Duración: {format_elapsed_time(elapsed)}",
            event_type='line_stop_resolved',
            related_id=line_stop.id,
            link=link
        )
        # Recolectar emails de usuarios que tienen canal_email activo para esta regla
        if rule:
            pref = UserNotificationPreference.query.filter_by(user_id=target_user.id, rule_id=rule.id).first()
            if pref and pref.channel_email:
                email = get_user_email(target_user)
                if email and email not in email_recipients:
                    email_recipients.append(email)

    # Enviar un único correo a todos los destinatarios que lo deseen
    if email_recipients and rule:
        from app.models.setting import Setting
        if Setting.get('brevo_enabled') == 'true':
            context = {
                'area': line_stop.area,
                'duration': format_elapsed_time(elapsed),
                'resolved_by': user.username,
                'comment': comment,
                'link': link,
                'stop_id': line_stop.id
            }
            try:
                send_email_to_multiple_recipients(
                    to_emails=email_recipients,
                    subject=f"✅ PARO RESUELTO - {line_stop.area}",
                    template='email/line_stop_resolved.html',
                    context=context
                )
                print(f"📧 Correo agrupado enviado a {len(email_recipients)} destinatarios")
            except Exception as e:
                print(f"❌ Error enviando correo agrupado: {e}")
    else:
        print("ℹ️ No hay destinatarios para correo o Brevo deshabilitado")

    return line_stop


def cancel_line_stop(line_stop_id, user_id, comment):
    """
    Cancela un paro pendiente (solo el líder que lo inició o admin).
    NOTIFICACIÓN: A SUPERVISORES Y GERENTES usando 'line_stop_cancelled'
    """
    line_stop = LineStop.query.get_or_404(line_stop_id)
    if line_stop.status != LineStopStatus.PENDING:
        raise ValueError("Solo se puede cancelar un paro pendiente")

    user = User.query.get(user_id)
    if line_stop.started_by_id != user_id and user.role != 'admin':
        raise PermissionError("No tiene permiso para cancelar este paro")

    elapsed = get_elapsed_seconds(line_stop)
    line_stop.status = LineStopStatus.DISCARDED
    line_stop.total_duration_seconds = elapsed
    line_stop.resolution_comment = comment or "Cancelado por el líder"
    db.session.commit()

    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=user_id,
        user_role=user.role,
        action='cancel',
        comment=comment,
        elapsed_seconds=elapsed
    )

    link = get_link('line_stops.detail', id=line_stop.id)
    print(f"\n📢 NOTIFICANDO A SUPERVISORES Y GERENTES - PARO CANCELADO (line_stop_cancelled)")

    notified_users = set()

    if line_stop.area_id:
        supervisors = get_supervisors_by_area(line_stop.area_id)
        managers = get_managers_by_area_hierarchy(line_stop.area_id)

        for sup in supervisors:
            if sup.id not in notified_users:
                notified_users.add(sup.id)
                create_notification(
                    user_id=sup.id,
                    title=f"🛑 PARO CANCELADO - {line_stop.area}",
                    message=f"{user.username} ha CANCELADO el paro #{line_stop.id}. Motivo: {comment or 'Cancelado por el líder'}",
                    event_type='line_stop_cancelled',
                    related_id=line_stop.id,
                    link=link
                )

        for mgr in managers:
            if mgr.id not in notified_users:
                notified_users.add(mgr.id)
                create_notification(
                    user_id=mgr.id,
                    title=f"🛑 PARO CANCELADO - {line_stop.area}",
                    message=f"{user.username} ha CANCELADO el paro #{line_stop.id}. Motivo: {comment or 'Cancelado por el líder'}",
                    event_type='line_stop_cancelled',
                    related_id=line_stop.id,
                    link=link
                )

    return line_stop


def get_line_stop_data(line_stop_id):
    """Obtiene los datos del evento incluyendo el tiempo transcurrido y las decisiones."""
    from app.blueprints.line_stops.models import LineStopHistory

    line_stop = LineStop.query.get_or_404(line_stop_id)
    elapsed = get_elapsed_seconds(line_stop)

    history_entries = LineStopHistory.query.filter_by(line_stop_id=line_stop_id).order_by(
        LineStopHistory.timestamp).all()

    return {
        'id': line_stop.id,
        'area': line_stop.area,
        'area_id': line_stop.area_id,
        'started_by': line_stop.started_by.username if line_stop.started_by else None,
        'started_at': line_stop.started_at,
        'initial_comment': line_stop.initial_comment,
        'status': line_stop.status.value,
        'supervisor_decision': line_stop.supervisor_decision,
        'supervisor_comment': line_stop.supervisor_comment,
        'manager_decision': line_stop.manager_decision,
        'manager_comment': line_stop.manager_comment,
        'resolved_at': line_stop.resolved_at,
        'resolved_by': line_stop.resolved_by.username if line_stop.resolved_by else None,
        'resolution_comment': line_stop.resolution_comment,
        'elapsed_seconds': elapsed,
        'history': [{'user': h.user.username, 'action': h.action, 'timestamp': h.timestamp, 'comment': h.comment,
                     'elapsed_seconds': h.elapsed_seconds}
                    for h in history_entries]
    }