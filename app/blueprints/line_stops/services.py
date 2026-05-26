from datetime import datetime
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopHistory, LineStopStatus
from app.models.user import User
from app.models.areas import Area, AreaResponsible
from app.models.notification_rule import NotificationRule
from app.notifications_helper import create_notification
from app.email_dispatcher import send_email_to_multiple_recipients
from flask import url_for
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
        current = current.parent  # Subir al área padre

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


def notify_users(users, event_type, title_template, message_template, link, related_id, elapsed_seconds=0,
                 area_name=None):
    """
    Envía notificaciones internas y correos (si Brevo activado) a una lista de usuarios.
    Incluye el tiempo transcurrido en el mensaje.
    """
    from app.models.setting import Setting
    rule = get_notification_rule(event_type)
    if not rule:
        return

    recipients = []
    for user in users:
        # Notificación interna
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

        # Preparar correo
        email = get_user_email(user)
        if email:
            recipients.append(email)

    # Enviar correo único a todos los destinatarios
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


# ------------------------------
# Funciones principales
# ------------------------------

def create_line_stop(leader_id, area, area_id=None, initial_comment=None):
    """
    Crea un nuevo evento de paro de línea.
    Retorna el objeto LineStop creado.
    """
    line_stop = LineStop(
        area=area,
        area_id=area_id,  # NUEVO: guardar la referencia al área
        started_by_id=leader_id,
        initial_comment=initial_comment,
        status=LineStopStatus.PENDING
    )
    db.session.add(line_stop)
    db.session.commit()

    # Registrar historial
    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=leader_id,
        user_role='line_leader',
        action='start',
        comment=initial_comment
    )

    # Notificar a supervisores del área usando area_id
    if area_id:
        supervisors = get_supervisors_by_area(area_id)
        if supervisors:
            link = url_for('line_stops.detail', id=line_stop.id, _external=True)
            message = "Se ha iniciado un paro de línea en {area}. Líder: {leader}. Tiempo actual: 0 segundos."
            title = "Nuevo paro de línea"
            notify_users(
                users=supervisors,
                event_type='line_stop_started',
                title_template=title,
                message_template=message,
                link=link,
                related_id=line_stop.id,
                area_name=area
            )
    return line_stop


def supervisor_decision(line_stop_id, user_id, is_real, comment):
    """
    Registra la decisión del supervisor.
    Si is_real es True: el estado pasa a CONFIRMED y se notifica a gerentes.
    Si is_real es False: el estado pasa a DISCARDED y se finaliza el evento.
    """
    line_stop = LineStop.query.get_or_404(line_stop_id)
    if line_stop.status != LineStopStatus.PENDING:
        raise ValueError("El evento ya ha sido procesado")

    user = User.query.get(user_id)
    if user.role != 'supervisor':
        raise PermissionError("Solo los supervisores pueden tomar esta decisión")

    line_stop.supervisor_decision = is_real
    line_stop.supervisor_comment = comment
    line_stop.supervisor_decided_at = datetime.utcnow()
    line_stop.supervisor_id = user_id

    elapsed = get_elapsed_seconds(line_stop)

    if is_real:
        line_stop.status = LineStopStatus.CONFIRMED
        # Notificar a gerentes (incluyendo jerarquía)
        if line_stop.area_id:
            managers = get_managers_by_area_hierarchy(line_stop.area_id)
            if managers:
                link = url_for('line_stops.detail', id=line_stop.id, _external=True)
                title = "⚠️ Paro confirmado - requiere acción gerencial"
                message = "Paro de línea confirmado por supervisor en área {area}. Tiempo acumulado: {elapsed}."
                notify_users(
                    users=managers,
                    event_type='line_stop_confirmed',
                    title_template=title,
                    message_template=message,
                    link=link,
                    related_id=line_stop.id,
                    elapsed_seconds=elapsed,
                    area_name=line_stop.area
                )
    else:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed
        # Notificar al líder que su paro fue descartado
        leader = User.query.get(line_stop.started_by_id)
        if leader and leader.is_active:
            link = url_for('line_stops.detail', id=line_stop.id, _external=True)
            create_notification(
                user_id=leader.id,
                title="❌ Paro descartado",
                message=f"Su reporte de paro en área {line_stop.area} fue descartado por supervisor. Motivo: {comment}",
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
    return line_stop


def manager_decision(line_stop_id, user_id, is_real, comment):
    """
    Registra la decisión del gerente.
    Si is_real es True: el paro queda oficialmente confirmado y continúa abierto.
    Si is_real es False: el paro se descarta (estado DISCARDED) y se finaliza.
    """
    line_stop = LineStop.query.get_or_404(line_stop_id)
    if line_stop.status != LineStopStatus.CONFIRMED:
        raise ValueError("El evento debe estar confirmado por supervisor para que el gerente decida")

    user = User.query.get(user_id)
    if user.role != 'manager':
        raise PermissionError("Solo los gerentes pueden tomar esta decisión")

    line_stop.manager_decision = is_real
    line_stop.manager_comment = comment
    line_stop.manager_decided_at = datetime.utcnow()
    line_stop.manager_id = user_id

    elapsed = get_elapsed_seconds(line_stop)

    if not is_real:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed
    else:
        # El paro sigue abierto, esperando resolución
        line_stop.status = LineStopStatus.CONFIRMED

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
    return line_stop


def resolve_line_stop(line_stop_id, user_id, comment):
    """
    Finaliza el paro (línea volvió a operar). Puede ser llamado por líder, supervisor o gerente.
    Marca el estado como RESOLVED, calcula la duración total y registra el cierre.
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
    return line_stop


def cancel_line_stop(line_stop_id, user_id, comment):
    """
    Cancela un paro pendiente (solo el líder que lo inició o admin).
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
    return line_stop


def get_line_stop_data(line_stop_id):
    """Obtiene los datos del evento incluyendo el tiempo transcurrido y las decisiones."""
    from app.blueprints.line_stops.models import LineStopHistory

    line_stop = LineStop.query.get_or_404(line_stop_id)
    elapsed = get_elapsed_seconds(line_stop)

    # Consultar historial ordenado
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