from datetime import datetime
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopHistory, LineStopStatus
from app.models.user import User
from app.models.notification_rule import NotificationRule
from app.notifications_helper import create_notification
from app.email_dispatcher import send_email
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

def get_supervisors_by_area(area):
    """Retorna lista de usuarios con rol 'supervisor' que pertenecen al área dada."""
    return User.query.filter_by(role='supervisor', area=area, is_active=True).all()

def get_managers_by_area(area):
    """Retorna lista de usuarios con rol 'manager' (pueden ser globales o por área)."""
    if area:
        return User.query.filter_by(role='manager', area=area, is_active=True).all()
    return User.query.filter_by(role='manager', is_active=True).all()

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

def notify_users(users, event_type, title_template, message_template, link, related_id):
    """
    Envía notificaciones internas y correos (si Brevo activado) a una lista de usuarios.
    """
    from app.models.setting import Setting
    rule = get_notification_rule(event_type)
    if not rule:
        return
    for user in users:
        # Notificación interna
        create_notification(
            user_id=user.id,
            title=title_template,
            message=message_template.format(user_name=user.username),
            event_type=event_type,
            related_id=related_id,
            link=link
        )
        # Correo si la regla lo tiene habilitado
        from app.models.user_notification_preference import UserNotificationPreference
        pref = UserNotificationPreference.query.filter_by(user_id=user.id, rule_id=rule.id).first()
        if pref and pref.channel_email and Setting.get('brevo_enabled') == 'true':
            print(f"Enviar correo a {user.email} para evento {event_type}")

# ------------------------------
# Funciones principales
# ------------------------------

def create_line_stop(leader_id, area, initial_comment=None):
    """
    Crea un nuevo evento de paro de línea.
    Retorna el objeto LineStop creado.
    """
    line_stop = LineStop(
        area=area,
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

    # Notificar a supervisores del área
    supervisors = get_supervisors_by_area(area)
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
            related_id=line_stop.id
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
        # Notificar a gerentes
        managers = get_managers_by_area(line_stop.area)
        if managers:
            link = url_for('line_stops.detail', id=line_stop.id, _external=True)
            message = "Paro de línea confirmado por supervisor en área {area}. Tiempo acumulado: {elapsed} segundos."
            notify_users(
                users=managers,
                event_type='line_stop_confirmed',
                title_template="Paro confirmado - requiere acción gerencial",
                message_template=message,
                link=link,
                related_id=line_stop.id
            )
    else:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed
        # Notificar al líder que su paro fue descartado
        leader = User.query.get(line_stop.started_by_id)
        if leader:
            link = url_for('line_stops.detail', id=line_stop.id, _external=True)
            message = "Su reporte de paro en área {area} fue descartado por supervisor. Motivo: {comment}"
            create_notification(
                user_id=leader.id,
                title="Paro descartado",
                message=message.format(area=line_stop.area, comment=comment),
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

def get_line_stop_data(line_stop_id):
    """Obtiene los datos del evento incluyendo el tiempo transcurrido y las decisiones."""
    from app.blueprints.line_stops.models import LineStopHistory

    line_stop = LineStop.query.get_or_404(line_stop_id)
    elapsed = get_elapsed_seconds(line_stop)

    # Consultar historial ordenado
    history_entries = LineStopHistory.query.filter_by(line_stop_id=line_stop_id).order_by(LineStopHistory.timestamp).all()

    return {
        'id': line_stop.id,
        'area': line_stop.area,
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
        'history': [{'user': h.user.username, 'action': h.action, 'timestamp': h.timestamp, 'comment': h.comment, 'elapsed_seconds': h.elapsed_seconds}
                    for h in history_entries]
    }