"""
Servicio de alertas automáticas para paros de línea
Ejecutado por el scheduler para detectar paros que exceden tiempos umbral
"""

from datetime import datetime, timedelta
from flask import url_for
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopStatus
from app.models.notification_rule import NotificationRule
from app.models.areas import Area, AreaResponsible
from app.models.user import User
from app.notifications_helper import create_notification


def get_area_by_name(area_name):
    """Obtiene el objeto Area por su nombre (case-insensitive)"""
    if not area_name:
        return None
    return Area.query.filter(db.func.lower(Area.name) == db.func.lower(area_name), Area.is_active == True).first()


def get_supervisors_for_area(area_name):
    """
    Obtiene todos los supervisores asignados al área (directamente)
    """
    area = get_area_by_name(area_name)
    if not area:
        return []

    responsables = AreaResponsible.query.filter_by(
        area_id=area.id,
        position='supervisor',
        is_active=True
    ).all()

    supervisors = []
    for resp in responsables:
        if resp.user and resp.user.is_active:
            supervisors.append(resp.user)
    return supervisors


def get_managers_for_area(area_name):
    """
    Obtiene todos los gerentes asignados al área o a áreas superiores (padres)
    Escalación jerárquica hacia arriba
    """
    area = get_area_by_name(area_name)
    if not area:
        return []

    managers = set()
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


def check_pending_stops():
    """
    Paros en estado PENDING que superan el umbral de tiempo
    Notifica a los supervisores del área
    """
    rule = NotificationRule.query.filter_by(event_type='line_stop_pending_timeout', is_active=True).first()
    if not rule or not rule.threshold_value:
        return

    threshold_minutes = int(rule.threshold_value)
    cutoff = datetime.utcnow() - timedelta(minutes=threshold_minutes)

    stops = LineStop.query.filter(
        LineStop.status == LineStopStatus.PENDING,
        LineStop.started_at <= cutoff
    ).all()

    for stop in stops:
        supervisors = get_supervisors_for_area(stop.area)
        if not supervisors:
            continue

        for supervisor in supervisors:
            create_notification(
                user_id=supervisor.id,
                title=f"⏰ Paro de línea sin confirmar - Área: {stop.area}",
                message=f"El paro #{stop.id} en el área '{stop.area}' lleva {threshold_minutes} minutos sin confirmación.",
                event_type='line_stop_pending_timeout',
                related_id=stop.id,
                link=url_for('line_stops.detail', id=stop.id, _external=True)
            )


def check_confirmed_stops():
    """
    Paros en estado CONFIRMED que superan el umbral de tiempo
    Notifica a los gerentes del área (escalamiento)
    """
    rule = NotificationRule.query.filter_by(event_type='line_stop_confirmed_timeout', is_active=True).first()
    if not rule or not rule.threshold_value:
        return

    threshold_minutes = int(rule.threshold_value)
    cutoff = datetime.utcnow() - timedelta(minutes=threshold_minutes)

    stops = LineStop.query.filter(
        LineStop.status == LineStopStatus.CONFIRMED,
        LineStop.supervisor_decided_at <= cutoff
    ).all()

    for stop in stops:
        managers = get_managers_for_area(stop.area)
        if not managers:
            continue

        for manager in managers:
            create_notification(
                user_id=manager.id,
                title=f"⚠️ Paro de línea prolongado - Área: {stop.area}",
                message=f"El paro #{stop.id} en '{stop.area}' fue confirmado hace más de {threshold_minutes} minutos y no se ha resuelto.",
                event_type='line_stop_confirmed_timeout',
                related_id=stop.id,
                link=url_for('line_stops.detail', id=stop.id, _external=True)
            )


def escalate_pending_stops():
    """
    Escalación: si un paro pendiente no es atendido por supervisores en un tiempo adicional,
    notificar también a gerentes
    """
    rule = NotificationRule.query.filter_by(event_type='line_stop_pending_escalation', is_active=True).first()
    if not rule or not rule.threshold_value:
        return

    threshold_minutes = int(rule.threshold_value)
    cutoff = datetime.utcnow() - timedelta(minutes=threshold_minutes)

    stops = LineStop.query.filter(
        LineStop.status == LineStopStatus.PENDING,
        LineStop.started_at <= cutoff
    ).all()

    for stop in stops:
        managers = get_managers_for_area(stop.area)
        if not managers:
            continue

        for manager in managers:
            create_notification(
                user_id=manager.id,
                title=f"🚨 ESCALACIÓN: Paro de línea sin atención - Área: {stop.area}",
                message=f"El paro #{stop.id} en '{stop.area}' lleva {threshold_minutes} minutos sin confirmación. Los supervisores no han actuado. Se requiere atención inmediata.",
                event_type='line_stop_pending_escalation',
                related_id=stop.id,
                link=url_for('line_stops.detail', id=stop.id, _external=True)
            )


def run_all_line_stop_alerts():
    """Función principal ejecutada por el scheduler"""
    print(f"[{datetime.now()}] 🔔 Ejecutando verificaciones de alertas de paros...")

    try:
        check_pending_stops()
        check_confirmed_stops()
        escalate_pending_stops()
        print(f"[{datetime.now()}] ✅ Verificaciones de paros completadas")
    except Exception as e:
        print(f"[{datetime.now()}] ❌ Error en verificaciones de paros: {e}")