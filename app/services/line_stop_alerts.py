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

# 🔥 Importar desde services.py (ya tiene la lógica de correo central y force_send_all)
from app.blueprints.line_stops.services import (
    get_user_email,
    get_link,
    format_elapsed_time,
    send_bulk_email
)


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

        # Envío de correo agrupado a supervisores (respetando preferencias de correo)
        context = {
            'area': stop.area,
            'stop_id': stop.id,
            'threshold_minutes': threshold_minutes,
            'link': url_for('line_stops.detail', id=stop.id, _external=True)
        }
        send_bulk_email(
            users=supervisors,
            subject=f"⏰ Paro de línea sin confirmar - Área: {stop.area}",
            template='email/line_stop_pending_timeout.html',
            context=context,
            event_type='line_stop_pending_timeout',
            force_send_all=False  # Respetar preferencias de correo
        )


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

        # Envío de correo agrupado a gerentes (respetando preferencias de correo)
        context = {
            'area': stop.area,
            'stop_id': stop.id,
            'threshold_minutes': threshold_minutes,
            'link': url_for('line_stops.detail', id=stop.id, _external=True)
        }
        send_bulk_email(
            users=managers,
            subject=f"⚠️ Paro de línea prolongado - Área: {stop.area}",
            template='email/line_stop_confirmed_timeout.html',
            context=context,
            event_type='line_stop_confirmed_timeout',
            force_send_all=False  # Respetar preferencias de correo
        )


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

        # Envío de correo agrupado a gerentes (respetando preferencias de correo)
        context = {
            'area': stop.area,
            'stop_id': stop.id,
            'threshold_minutes': threshold_minutes,
            'link': url_for('line_stops.detail', id=stop.id, _external=True)
        }
        send_bulk_email(
            users=managers,
            subject=f"🚨 ESCALACIÓN: Paro de línea sin atención - Área: {stop.area}",
            template='email/line_stop_pending_escalation.html',
            context=context,
            event_type='line_stop_pending_escalation',
            force_send_all=False  # Respetar preferencias de correo
        )


def escalate_by_position(now=None):
    """Escalamiento configurable (v2.21): cada puesto con «escalar a los N minutos» recibe aviso de los paros que
    siguen abiertos ese tiempo. Los puestos con función de líder o supervisor sólo ven los paros de sus áreas; los
    de gerencia o administración, todos. Cada persona recibe un aviso por paro (la regla limita la repetición)."""
    from app.blueprints.line_stops.catalog import LineStopPosition, default_position
    from app.blueprints.line_stops.membership import LineStopMember
    from app.blueprints.line_stops.services import send_bulk_email
    from app.models.areas import AreaResponsible
    rule = NotificationRule.query.filter_by(event_type='line_stop_position_escalation', is_active=True).first()
    if not rule:
        return 0
    now = now or datetime.utcnow()
    open_stops = LineStop.query.filter(LineStop.status.in_((LineStopStatus.PENDING, LineStopStatus.CONFIRMED))).all()
    sent = 0
    members = LineStopMember.query.filter(LineStopMember.is_active.is_(True)).all()
    for pos in LineStopPosition.query.filter(LineStopPosition.is_active.is_(True),
                                             LineStopPosition.escalate_minutes.isnot(None)).all():
        main = default_position(pos.function)
        is_default = main is not None and main.id == pos.id
        users = [m.user for m in members if m.user and m.user.is_active and
                 (m.position_id == pos.id or (m.position_id is None and is_default and m.module_role == pos.function))]
        if not users:
            continue
        for stop in open_stops:
            minutes = (now - stop.started_at).total_seconds() / 60.0
            if minutes < pos.escalate_minutes:
                continue
            targets = users
            if pos.function in ('line_leader', 'supervisor') and stop.area_id:
                # responsables del área del paro o de un área superior
                area_ids, current = set(), stop.area_ref
                while current is not None and current.id not in area_ids:
                    area_ids.add(current.id)
                    current = current.parent
                responsible = {r.user_id for r in AreaResponsible.query.filter(
                    AreaResponsible.area_id.in_(area_ids), AreaResponsible.is_active.is_(True)).all()}
                targets = [u for u in users if u.id in responsible]
            folio = stop.number or f'#{stop.id}'
            link = url_for('line_stops.detail', id=stop.id, _external=True)
            fresh = []
            for user in targets:
                notif = create_notification(
                    user_id=user.id,
                    title=f"⏱️ Paro {folio} lleva {int(minutes)} min abierto · {stop.area}",
                    message=f"Escalado a {pos.name}: el paro {folio} en {stop.area} sigue "
                            f"{'sin confirmar' if stop.status == LineStopStatus.PENDING else 'sin resolver'}.",
                    event_type='line_stop_position_escalation', related_id=stop.id, link=link)
                if notif is not None:
                    fresh.append(user)
            if fresh:
                sent += len(fresh)
                send_bulk_email(fresh, subject=f"⏱️ Paro {folio} escalado a {pos.name} · {stop.area}",
                                template='email/line_stop_pending_escalation.html',
                                context={'area': stop.area, 'stop_id': stop.id, 'link': link,
                                         'threshold_minutes': pos.escalate_minutes},
                                event_type='line_stop_position_escalation')
    return sent


WAITING_FUNCTION = {LineStopStatus.PENDING: 'supervisor', LineStopStatus.CONFIRMED: 'manager'}


def _position_users(pos, stop, members=None):
    """Personas activas del puesto; los puestos de líder o supervisor, sólo los responsables del área del paro."""
    from app.blueprints.line_stops.catalog import default_position
    from app.blueprints.line_stops.membership import LineStopMember
    members = members if members is not None else LineStopMember.query.filter(LineStopMember.is_active.is_(True)).all()
    main = default_position(pos.function)
    is_default = main is not None and main.id == pos.id
    users = [m.user for m in members if m.user and m.user.is_active and
             (m.position_id == pos.id or (m.position_id is None and is_default and m.module_role == pos.function))]
    if pos.function in ('line_leader', 'supervisor') and stop.area_id:
        area_ids, current = set(), stop.area_ref
        while current is not None and current.id not in area_ids:
            area_ids.add(current.id)
            current = current.parent
        responsible = {r.user_id for r in AreaResponsible.query.filter(
            AreaResponsible.area_id.in_(area_ids), AreaResponsible.is_active.is_(True)).all()}
        users = [u for u in users if u.id in responsible]
    return users


def _reached_level(stop):
    """Nivel al que ya se escaló este paro (0 si nunca)."""
    import re
    from app.blueprints.line_stops.models import LineStopHistory
    reached = 0
    for h in LineStopHistory.query.filter_by(line_stop_id=stop.id, action='escalate').all():
        found = re.search(r'\[nivel (\d+)\]', h.comment or '')
        if found:
            reached = max(reached, int(found.group(1)))
    return reached


def next_escalation(stop):
    """Siguiente puesto de la jerarquía para este paro (None si ya se llegó al más alto).

    Se parte del puesto que debe atender ahora (supervisor si está pendiente, gerente si está confirmado) o del
    último nivel ya avisado; el siguiente es el puesto activo de nivel inmediato superior."""
    from app.blueprints.line_stops.catalog import default_position, positions
    waiting = default_position(WAITING_FUNCTION.get(stop.status, 'manager'))
    base = max(waiting.level if waiting else 0, _reached_level(stop))
    candidates = sorted((p for p in positions() if p.level and p.level > base and p.function != 'viewer'),
                        key=lambda p: (p.level, p.id))
    return candidates[0] if candidates else None


def escalate_now(stop, actor, comment=''):
    """Avisa ya al siguiente puesto (botón «Notificar al siguiente nivel»). Devuelve (puesto, personas avisadas)."""
    from app.blueprints.line_stops.membership import ls_role
    from app.blueprints.line_stops.services import add_history_entry, send_bulk_email
    pos = next_escalation(stop)
    if pos is None:
        return None, []
    users = _position_users(pos, stop)
    folio = stop.number or f'#{stop.id}'
    link = url_for('line_stops.detail', id=stop.id, _external=True)
    note = f' Comentario: {comment}' if comment else ''
    fresh = []
    for user in users:
        notif = create_notification(
            user_id=user.id,
            title=f"⬆️ Paro {folio} escalado a {pos.name} · {stop.area}",
            message=f"{actor.username} pide tu atención: el paro {folio} en {stop.area} sigue "
                    f"{'sin aceptar' if stop.status == LineStopStatus.PENDING else 'sin resolver'}.{note}",
            event_type='line_stop_manual_escalation', related_id=stop.id, link=link)
        if notif is not None:
            fresh.append(user)
    if fresh:
        send_bulk_email(fresh, subject=f"⬆️ Paro {folio} escalado a {pos.name} · {stop.area}",
                        template='email/line_stop_pending_escalation.html',
                        context={'area': stop.area, 'stop_id': stop.id, 'link': link, 'threshold_minutes': None},
                        event_type='line_stop_manual_escalation')
    names = ', '.join(u.username for u in users) or 'nadie (sin personas en el puesto)'
    add_history_entry(stop.id, actor.id, ls_role(actor), 'escalate',
                      comment=f'Escalado a {pos.name} [nivel {pos.level}]: {names}.{note}')
    return pos, users


def run_all_line_stop_alerts():
    """Función principal ejecutada por el scheduler"""
    try:
        check_pending_stops()
        check_confirmed_stops()
        escalate_pending_stops()
        escalate_by_position()
    except Exception as e:
        print(f"[{datetime.now()}] ❌ Error en verificaciones de paros: {e}")