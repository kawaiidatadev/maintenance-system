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
from app.models.user_notification_preference import UserNotificationPreference
from app.models.setting import Setting
from app.notifications_helper import create_notification
from app.email_dispatcher import send_email_to_multiple_recipients
from app.blueprints.line_stops.services import get_user_email, get_link, format_elapsed_time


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
        current = current.parent
    return list(managers)


def was_recently_notified(stop_id, event_type, hours=1):
    """Verifica si ya se envió una notificación para este paro en las últimas X horas"""
    from app.models.notification import Notification
    rule = NotificationRule.query.filter_by(event_type=event_type, is_active=True).first()
    if not rule:
        return False
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    recent = Notification.query.filter(
        Notification.related_id == stop_id,
        Notification.rule_id == rule.id,
        Notification.created_at >= cutoff
    ).first()
    return recent is not None


def send_bulk_email(recipients, subject, template, context, rule_event_type):
    """
    Envía un correo agrupado a una lista de destinatarios, respetando sus preferencias de canal_email.
    Además, siempre incluye el correo central configurado en Brevo.
    """
    if not recipients:
        return
    rule = NotificationRule.query.filter_by(event_type=rule_event_type, is_active=True).first()
    if not rule:
        return

    # Filtrar solo usuarios que tienen channel_email activo para esta regla
    email_recipients = []
    for user in recipients:
        pref = UserNotificationPreference.query.filter_by(user_id=user.id, rule_id=rule.id).first()
        if pref and pref.channel_email:
            email = get_user_email(user)
            if email and email not in email_recipients:
                email_recipients.append(email)

    # ========== AGREGAR CORREO CENTRAL (si existe) ==========
    central_email = Setting.get('central_notification_email', '')
    if central_email and central_email not in email_recipients:
        email_recipients.append(central_email)
        print(f"📧 Correo central '{central_email}' añadido automáticamente a alerta '{rule_event_type}'.")

    if email_recipients and Setting.get('brevo_enabled') == 'true':
        try:
            send_email_to_multiple_recipients(
                to_emails=email_recipients,
                subject=subject,
                template=template,
                context=context
            )
            print(f"📧 Correo agrupado enviado a {len(email_recipients)} destinatarios para evento '{rule_event_type}'")
        except Exception as e:
            print(f"❌ Error enviando correo agrupado para {rule_event_type}: {e}")


def check_pending_stops():
    """Paros en estado PENDING que superan el umbral de tiempo"""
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
        if was_recently_notified(stop.id, 'line_stop_pending_timeout', hours=1):
            print(f"⏭️ Saltando notificación para paro #{stop.id} (ya notificado recientemente)")
            continue
        supervisors = get_supervisors_for_area(stop.area)
        if not supervisors:
            continue
        # Notificaciones internas individuales
        for sup in supervisors:
            create_notification(
                user_id=sup.id,
                title=f"⏰ Paro de línea sin confirmar - Área: {stop.area}",
                message=f"El paro #{stop.id} en el área '{stop.area}' lleva {threshold_minutes} minutos sin confirmación.",
                event_type='line_stop_pending_timeout',
                related_id=stop.id,
                link=url_for('line_stops.detail', id=stop.id, _external=True)
            )
        # Envío de correo agrupado a supervisores
        context = {
            'area': stop.area,
            'stop_id': stop.id,
            'threshold_minutes': threshold_minutes,
            'link': url_for('line_stops.detail', id=stop.id, _external=True)
        }
        send_bulk_email(supervisors,
                        subject=f"⏰ Paro de línea sin confirmar - Área: {stop.area}",
                        template='email/line_stop_pending_timeout.html',
                        context=context,
                        rule_event_type='line_stop_pending_timeout')


def check_confirmed_stops():
    """Paros confirmados sin resolver que superan umbral"""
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
        if was_recently_notified(stop.id, 'line_stop_confirmed_timeout', hours=1):
            print(f"⏭️ Saltando notificación para paro #{stop.id} (ya notificado recientemente)")
            continue
        managers = get_managers_for_area(stop.area)
        if not managers:
            continue
        # Notificaciones internas individuales
        for mgr in managers:
            create_notification(
                user_id=mgr.id,
                title=f"⚠️ Paro de línea prolongado - Área: {stop.area}",
                message=f"El paro #{stop.id} fue confirmado hace más de {threshold_minutes} minutos y no se ha resuelto.",
                event_type='line_stop_confirmed_timeout',
                related_id=stop.id,
                link=url_for('line_stops.detail', id=stop.id, _external=True)
            )
        # Envío de correo agrupado a gerentes
        context = {
            'area': stop.area,
            'stop_id': stop.id,
            'threshold_minutes': threshold_minutes,
            'link': url_for('line_stops.detail', id=stop.id, _external=True)
        }
        send_bulk_email(managers,
                        subject=f"⚠️ Paro de línea prolongado - Área: {stop.area}",
                        template='email/line_stop_confirmed_timeout.html',
                        context=context,
                        rule_event_type='line_stop_confirmed_timeout')


def escalate_pending_stops():
    """Escalación: notificar a gerentes si el paro sigue sin atención"""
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
        if was_recently_notified(stop.id, 'line_stop_pending_escalation', hours=2):
            print(f"⏭️ Saltando escalación para paro #{stop.id} (ya notificado recientemente)")
            continue
        managers = get_managers_for_area(stop.area)
        if not managers:
            continue
        # Notificaciones internas individuales
        for mgr in managers:
            create_notification(
                user_id=mgr.id,
                title=f"🚨 ESCALACIÓN: Paro de línea sin atención - Área: {stop.area}",
                message=f"El paro #{stop.id} en '{stop.area}' lleva {threshold_minutes} minutos sin confirmación.",
                event_type='line_stop_pending_escalation',
                related_id=stop.id,
                link=url_for('line_stops.detail', id=stop.id, _external=True)
            )
        # Envío de correo agrupado a gerentes
        context = {
            'area': stop.area,
            'stop_id': stop.id,
            'threshold_minutes': threshold_minutes,
            'link': url_for('line_stops.detail', id=stop.id, _external=True)
        }
        send_bulk_email(managers,
                        subject=f"🚨 ESCALACIÓN: Paro de línea sin atención - Área: {stop.area}",
                        template='email/line_stop_pending_escalation.html',
                        context=context,
                        rule_event_type='line_stop_pending_escalation')


def run_all_line_stop_alerts():
    """Función principal ejecutada por el scheduler"""
    try:
        check_pending_stops()
        check_confirmed_stops()
        escalate_pending_stops()
    except Exception as e:
        print(f"[{datetime.now()}] ❌ Error en verificaciones de paros: {e}")