# app/blueprints/line_stops/services.py

from datetime import datetime
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopHistory, LineStopStatus, CustomAlert, \
    CustomAlertRecipient
from app.models.user import User
from app.models.areas import Area, AreaResponsible
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.setting import Setting
from app.notifications_helper import create_notification
from app.email_dispatcher import send_email_to_multiple_recipients
from flask import url_for, current_app
from flask_login import current_user
import json
from app.blueprints.line_stops.membership import ls_role, member_ids  # roles propios del módulo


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


def get_all_descendant_ids(area_id):
    """
    Retorna todos los IDs de áreas descendientes de un área dada (incluyendo la propia).
    """
    result = [area_id]
    area = get_area_by_id(area_id)
    if area:
        for child in area.children:
            if child.is_active:
                result.extend(get_all_descendant_ids(child.id))
    return result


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


def get_users_by_area_and_roles(area_id, roles=None):
    """
    Retorna todos los usuarios activos de un área que tienen roles específicos.
    Si roles es None, retorna todos los usuarios del área.
    """
    if roles is None:
        roles = ['line_leader', 'supervisor', 'manager']

    responsables = AreaResponsible.query.filter_by(
        area_id=area_id,
        is_active=True
    ).filter(AreaResponsible.position.in_(roles)).all()

    active_members = set(member_ids())
    users = set()
    for resp in responsables:
        if resp.user and resp.user.is_active and resp.user_id in active_members:
            users.add(resp.user)
    return list(users)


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
    base_url = current_app.config.get('BASE_URL', 'http://localhost:5000')
    return f"{base_url}{url_for(endpoint, **kwargs)}"


def send_bulk_email(users, subject, template, context, event_type, force_send_all=False):
    """
    Envía un único correo agrupado a los usuarios.
    - El correo central (si existe) se coloca como destinatario principal (To).
    - Los demás usuarios van en copia (CC).
    - El correo central SIEMPRE se incluye si está configurado.
    Retorna True si el correo se envió exitosamente, False en caso contrario.
    """
    if not users:
        print(f"⚠️ No hay usuarios para enviar correo en '{event_type}'")
        return False

    rule = get_notification_rule(event_type) if event_type else None
    if event_type and rule is None:
        from app.models.notification_rule import NotificationRule as _NR
        if _NR.query.filter_by(event_type=event_type, is_active=False).first():
            return False      # la empresa apagó este aviso
    if rule is not None and rule.allow_email is False:
        return False
    email_recipients = []  # Estos irán en CC
    central_email = Setting.get('central_notification_email', '')

    print(f"\n📧 Preparando correo para evento '{event_type}'")
    print(f"   Asunto: {subject}")
    print(f"   Template: {template}")
    print(f"   Usuarios disponibles: {len(users)}")

    # 🔥 Recopilar destinatarios (excepto el central, que irá en To)
    for user in users:
        if not user.is_active:
            continue

        if force_send_all:
            email = get_user_email(user)
            if email and email not in email_recipients and email != central_email:
                email_recipients.append(email)
                print(f"   + {user.username} ({email}) - forzado (CC)")
        else:
            if rule:
                from app.services.notify_prefs import add_digest, effective
                eff = effective(user, rule)       # lo que permite la empresa y eligió la persona (v2.21)
                if eff['email'] and eff['mode'] == 'digest':
                    add_digest(user.id, rule, subject, f"Área: {context.get('area', '')}", context.get('link'))
                elif eff['email']:
                    email = get_user_email(user)
                    if email and email not in email_recipients and email != central_email:
                        email_recipients.append(email)
                        print(f"   + {user.username} ({email}) - por preferencia (CC)")
            else:
                email = get_user_email(user)
                if email and email not in email_recipients and email != central_email:
                    email_recipients.append(email)
                    print(f"   + {user.username} ({email}) - sin regla (CC)")

    # 🔥 Determinar el destinatario principal (To)
    to_emails = []
    if central_email:
        to_emails = [central_email]
        print(f"📧 Correo central '{central_email}' como destinatario principal (To)")
    else:
        # Si no hay central, el primer destinatario de la lista será To
        if email_recipients:
            to_emails = [email_recipients.pop(0)]
            print(f"📧 No hay correo central, usando '{to_emails[0]}' como destinatario principal (To)")

    # Si no hay destinatarios en CC y no hay To, fallar
    if not to_emails and not email_recipients:
        print(f"ℹ️ No hay destinatarios para '{event_type}'")
        return False

    # Si no hay To pero hay CC, mover el primer CC a To
    if not to_emails and email_recipients:
        to_emails = [email_recipients.pop(0)]
        print(f"📧 No hay correo central, usando '{to_emails[0]}' como destinatario principal (To)")

    if not __import__('app.services.mailer', fromlist=['x']).mail_enabled():
        print(f"ℹ️ Brevo no está habilitado, no se envió correo para '{event_type}'")
        return False

    print(
        f"\n📤 Enviando correo a {len(to_emails)} destinatario(s) principal(es) (To) y {len(email_recipients)} en copia (CC)...")
    print(f"   To: {', '.join(to_emails)}")
    print(f"   CC: {', '.join(email_recipients) if email_recipients else 'Ninguno'}")

    try:
        success = send_email_to_multiple_recipients(
            to_emails=to_emails,
            cc_emails=email_recipients if email_recipients else None,
            subject=subject,
            template=template,
            context=context
        )
        if success:
            print(f"✅ Correo agrupado enviado exitosamente para evento '{event_type}'")
            return True
        else:
            print(f"❌ Falló el envío de correo agrupado para evento '{event_type}'")
            return False
    except Exception as e:
        print(f"❌ Error enviando correo agrupado para {event_type}: {e}")
        import traceback
        traceback.print_exc()
        return False


def notify_users(users, event_type, title_template, message_template, link, related_id, elapsed_seconds=0,
                 area_name=None):
    """
    Envía notificaciones internas y correos a una lista de usuarios (versión antigua, preservada para compatibilidad).
    """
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
    if recipients and __import__('app.services.mailer', fromlist=['x']).mail_enabled() and rule:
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

def create_line_stop(leader_id, area, area_id=None, initial_comment=None, cause_key=None, trigger_type=None,
                     trigger_id=None, machine_state=None):
    """
    Crea un nuevo evento de paro de línea.
    - Causa y detonante (v2.21): si la causa es de mantenimiento y no hay ya una OT o aviso que lo atienda,
      se genera el aviso a mantenimiento ligado al paro.
    - Si el creador es supervisor (o la empresa no usa confirmación): el paro se confirma automáticamente y se
      notifica a gerentes y líderes.
    - Si el creador es líder/otro: se notifica a supervisores y líderes.
    """
    from app.blueprints.line_stops.causes import apply_cause, create_incident_for_stop
    from app.core.settings_schema import cfg
    user = User.query.get(leader_id)
    user_role = ls_role(user) if user else 'desconocido'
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
    cause = apply_cause(line_stop, cause_key, trigger_type, trigger_id, machine_state, user)  # valida antes de guardar
    db.session.add(line_stop)
    db.session.commit()
    incident = None
    try:
        incident = create_incident_for_stop(line_stop, user)
    except Exception as exc:  # noqa: BLE001 - el paro ya quedó registrado; el aviso se puede levantar a mano
        db.session.rollback()
        print(f"⚠️ No se pudo generar el aviso a mantenimiento del paro {line_stop.id}: {exc}")
    if cause is not None:
        initial_comment = f"[{cause.name}] {initial_comment or ''}".strip()
        if line_stop.trigger_label:
            initial_comment += f" · {line_stop.trigger_label}"
        if incident is not None:
            initial_comment += f" · Aviso a mantenimiento {incident.number}"

    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=leader_id,
        user_role=user_role,
        action='start',
        comment=initial_comment
    )

    link = get_link('line_stops.detail', id=line_stop.id)

    # Obtener todos los líderes y supervisores del área (sin excluir a nadie)
    leaders = []
    supervisors = []
    if area_id:
        leaders = get_line_leaders_by_area(area_id)
        supervisors = get_supervisors_by_area(area_id)

    # ============================================
    # CASO 1: El creador es SUPERVISOR
    # ============================================
    auto_confirm = user_role == 'supervisor' or not cfg('line_stops.require_confirmation')
    if auto_confirm:
        print(f"\n📢 El creador es SUPERVISOR - Confirmando automáticamente el paro")

        line_stop.status = LineStopStatus.CONFIRMED
        line_stop.supervisor_decision = True
        line_stop.supervisor_comment = ("Confirmado automáticamente (creado por supervisor)" if user_role == 'supervisor'
                                        else "Confirmado automáticamente (la empresa no usa confirmación de paros)")
        line_stop.supervisor_decided_at = datetime.utcnow()
        line_stop.supervisor_id = leader_id
        db.session.commit()

        # Destinatarios: gerentes + líderes + supervisores (todos)
        managers = get_managers_by_area_hierarchy(area_id) if area_id else []
        all_recipients = list(set(leaders + supervisors + managers))

        if all_recipients:
            print(f"\n📢 NOTIFICANDO A {len(all_recipients)} USUARIOS (gerentes, líderes, supervisores):")
            for recipient in all_recipients:
                print(f"   → {recipient.username} ({ls_role(recipient)})")
                create_notification(
                    user_id=recipient.id,
                    title=f"⚠️ PARO CREADO POR SUPERVISOR EN {area}",
                    message=f"Supervisor {user_name} ha iniciado un paro (automáticamente confirmado). Requiere atención.",
                    event_type='line_stop_supervisor_created',
                    related_id=line_stop.id,
                    link=link
                )
            # Correo agrupado
            context = {
                'area': area,
                'created_by': user_name,
                'comment': initial_comment or '',
                'link': link,
                'stop_id': line_stop.id
            }
            send_bulk_email(all_recipients,
                            subject=f"⚠️ PARO CREADO POR SUPERVISOR EN {area}",
                            template='email/line_stop_supervisor_created.html',
                            context=context,
                            event_type='line_stop_supervisor_created')
        else:
            print(f"   ⚠️ No hay usuarios asignados al área {area}")

    # ============================================
    # CASO 2: El creador NO es supervisor (líder, admin, etc.)
    # ============================================
    else:
        # Destinatarios: líderes + supervisores (todos, incluido el creador si es líder)
        all_recipients = list(set(leaders + supervisors))

        if all_recipients:
            print(f"\n📢 NOTIFICANDO A {len(all_recipients)} USUARIOS (líderes y supervisores):")
            for recipient in all_recipients:
                print(f"   → {recipient.username} ({ls_role(recipient)})")
                create_notification(
                    user_id=recipient.id,
                    title=f"🛑 NUEVO PARO EN {area} - REQUIERE SU ATENCIÓN",
                    message=f"{user_name} ({user_role}) ha iniciado un paro en el área {area}. Comentario: {initial_comment or 'Sin comentario'}",
                    event_type='line_stop_created',
                    related_id=line_stop.id,
                    link=link
                )
            # Correo agrupado
            context = {
                'area': area,
                'created_by': user_name,
                'comment': initial_comment or '',
                'link': link,
                'stop_id': line_stop.id,
                'role': user_role
            }
            send_bulk_email(all_recipients,
                            subject=f"🛑 NUEVO PARO EN {area} - REQUIERE ATENCIÓN",
                            template='email/line_stop_created.html',
                            context=context,
                            event_type='line_stop_created')
        else:
            print(f"\n   ⚠️ No hay líderes ni supervisores asignados al área {area}")

    print("\n" + "=" * 70)
    print(f"✅ Paro creado exitosamente. ID: {line_stop.id}, Estado: {line_stop.status.value}")
    print("=" * 70 + "\n")

    return line_stop


def supervisor_decision(line_stop_id, user_id, is_real, comment):
    """
    Registra la decisión del supervisor.
    - Si CONFIRMA: notifica a líderes, supervisores (todos) y gerentes.
    - Si DESCARTAA: notifica al LÍDER y al SUPERVISOR que lo descartó (y a líderes? mejor notificar a todos igualmente)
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
    if ls_role(user) not in ('supervisor', 'manager', 'admin'):
        raise PermissionError("Solo supervisión, gerencia o administración pueden tomar esta decisión")

    line_stop.supervisor_decision = is_real
    line_stop.supervisor_comment = comment
    line_stop.supervisor_decided_at = datetime.utcnow()
    line_stop.supervisor_id = user_id

    elapsed = get_elapsed_seconds(line_stop)
    link = get_link('line_stops.detail', id=line_stop.id)

    if is_real:
        line_stop.status = LineStopStatus.CONFIRMED
        # Obtener todos los involucrados: líderes, supervisores y gerentes
        leaders = get_line_leaders_by_area(line_stop.area_id) if line_stop.area_id else []
        supervisors = get_supervisors_by_area(line_stop.area_id) if line_stop.area_id else []
        managers = get_managers_by_area_hierarchy(line_stop.area_id) if line_stop.area_id else []
        all_recipients = list(set(leaders + supervisors + managers))

        if all_recipients:
            print(
                f"\n📢 NOTIFICANDO A {len(all_recipients)} USUARIOS (líderes, supervisores, gerentes) - PARO CONFIRMADO")
            for recipient in all_recipients:
                create_notification(
                    user_id=recipient.id,
                    title=f"⚠️ PARO CONFIRMADO EN {line_stop.area}",
                    message=f"Supervisor {user.username} ha CONFIRMADO el paro #{line_stop.id}. Motivo: {comment}",
                    event_type='line_stop_confirmed',
                    related_id=line_stop.id,
                    link=link
                )
            # Correo agrupado
            context = {
                'area': line_stop.area,
                'supervisor': user.username,
                'comment': comment,
                'link': link,
                'stop_id': line_stop.id
            }
            send_bulk_email(all_recipients,
                            subject=f"⚠️ PARO CONFIRMADO EN {line_stop.area}",
                            template='email/line_stop_confirmed.html',
                            context=context,
                            event_type='line_stop_confirmed')
        else:
            print(f"\n   ⚠️ No hay usuarios asignados al área {line_stop.area}")

    else:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed
        # Notificar a todos los líderes, supervisores y gerentes también (para que sepan que fue descartado)
        leaders = get_line_leaders_by_area(line_stop.area_id) if line_stop.area_id else []
        supervisors = get_supervisors_by_area(line_stop.area_id) if line_stop.area_id else []
        managers = get_managers_by_area_hierarchy(line_stop.area_id) if line_stop.area_id else []
        all_recipients = list(set(leaders + supervisors + managers))

        if all_recipients:
            print(f"\n📢 NOTIFICANDO A {len(all_recipients)} USUARIOS - PARO DESCARTADO POR SUPERVISOR")
            for recipient in all_recipients:
                create_notification(
                    user_id=recipient.id,
                    title=f"❌ PARO DESCARTADO - {line_stop.area}",
                    message=f"Supervisor {user.username} ha DESCARTADO el paro #{line_stop.id}. Motivo: {comment}",
                    event_type='line_stop_discarded',
                    related_id=line_stop.id,
                    link=link
                )
            context = {
                'area': line_stop.area,
                'supervisor': user.username,
                'comment': comment,
                'link': link,
                'stop_id': line_stop.id
            }
            send_bulk_email(all_recipients,
                            subject=f"❌ PARO DESCARTADO - {line_stop.area}",
                            template='email/line_stop_discarded.html',
                            context=context,
                            event_type='line_stop_discarded')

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
    - Si CONFIRMA: notifica a TODOS los usuarios.
    - Si DESCARTAA: notifica al LÍDER y al SUPERVISOR (y también a líderes y supervisores? mejor a todos)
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
    if ls_role(user) not in ('manager', 'admin'):
        raise PermissionError("Solo gerencia o administración pueden tomar esta decisión")

    line_stop.manager_decision = is_real
    line_stop.manager_comment = comment
    line_stop.manager_decided_at = datetime.utcnow()
    line_stop.manager_id = user_id

    elapsed = get_elapsed_seconds(line_stop)
    link = get_link('line_stops.detail', id=line_stop.id)

    if not is_real:
        line_stop.status = LineStopStatus.DISCARDED
        line_stop.total_duration_seconds = elapsed
        # Notificar a todos los líderes, supervisores y gerentes
        leaders = get_line_leaders_by_area(line_stop.area_id) if line_stop.area_id else []
        supervisors = get_supervisors_by_area(line_stop.area_id) if line_stop.area_id else []
        managers = get_managers_by_area_hierarchy(line_stop.area_id) if line_stop.area_id else []
        all_recipients = list(set(leaders + supervisors + managers))

        if all_recipients:
            print(f"\n📢 NOTIFICANDO A {len(all_recipients)} USUARIOS - PARO DESCARTADO POR GERENTE")
            for recipient in all_recipients:
                create_notification(
                    user_id=recipient.id,
                    title=f"❌ PARO DESCARTADO POR GERENTE - {line_stop.area}",
                    message=f"Gerente {user.username} ha DESCARTADO el paro #{line_stop.id}. Motivo: {comment}",
                    event_type='line_stop_manager_discarded',
                    related_id=line_stop.id,
                    link=link
                )
            context = {
                'area': line_stop.area,
                'manager': user.username,
                'comment': comment,
                'link': link,
                'stop_id': line_stop.id
            }
            send_bulk_email(all_recipients,
                            subject=f"❌ PARO DESCARTADO POR GERENTE - {line_stop.area}",
                            template='email/line_stop_manager_discarded.html',
                            context=context,
                            event_type='line_stop_manager_discarded')
    else:
        line_stop.status = LineStopStatus.CONFIRMED
        # NOTIFICACIÓN A TODOS LOS USUARIOS ACTIVOS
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
        # Correo agrupado a todos los usuarios
        context = {
            'area': line_stop.area,
            'manager': user.username,
            'comment': comment,
            'link': link,
            'stop_id': line_stop.id,
            'duration': format_elapsed_time(elapsed)
        }
        send_bulk_email(all_users,
                        subject=f"✅ PARO OFICIALMENTE CONFIRMADO - {line_stop.area}",
                        template='email/line_stop_official.html',
                        context=context,
                        event_type='line_stop_official')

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
    if ls_role(user) not in allowed_roles:
        raise PermissionError("No tiene permiso para finalizar este paro")

    elapsed = get_elapsed_seconds(line_stop)
    line_stop.total_duration_seconds = elapsed
    line_stop.status = LineStopStatus.RESOLVED
    line_stop.resolved_at = datetime.utcnow()
    line_stop.resolved_by_id = user_id
    line_stop.resolution_comment = comment
    line_stop.downtime_hours = round(elapsed / 3600.0, 2)
    from app.blueprints.line_stops.causes import on_stop_resolved
    on_stop_resolved(line_stop)        # la OT ligada recibe las horas de paro si no tiene

    db.session.commit()
    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=user_id,
        user_role=ls_role(user),
        action='resolve',
        comment=comment,
        elapsed_seconds=elapsed
    )

    link = get_link('line_stops.detail', id=line_stop.id)
    print(f"\n📢 NOTIFICANDO A TODOS - PARO RESUELTO (line_stop_resolved)")

    rule = get_notification_rule('line_stop_resolved')
    all_users = User.query.filter_by(is_active=True).all()
    email_recipients = []

    for target_user in all_users:
        create_notification(
            user_id=target_user.id,
            title=f"✅ PARO RESUELTO - {line_stop.area}",
            message=f"{user.username} ha RESUELTO el paro #{line_stop.id}. Duración: {format_elapsed_time(elapsed)}",
            event_type='line_stop_resolved',
            related_id=line_stop.id,
            link=link
        )
        if rule:
            pref = UserNotificationPreference.query.filter_by(user_id=target_user.id, rule_id=rule.id).first()
            if pref and pref.channel_email:
                email = get_user_email(target_user)
                if email and email not in email_recipients:
                    email_recipients.append(email)

    if email_recipients and rule:
        context = {
            'area': line_stop.area,
            'duration': format_elapsed_time(elapsed),
            'resolved_by': user.username,
            'comment': comment,
            'link': link,
            'stop_id': line_stop.id
        }
        send_bulk_email(all_users,
                        subject=f"✅ PARO RESUELTO - {line_stop.area}",
                        template='email/line_stop_resolved.html',
                        context=context,
                        event_type='line_stop_resolved')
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
    if line_stop.started_by_id != user_id and ls_role(user) != 'admin':
        raise PermissionError("No tiene permiso para cancelar este paro")

    elapsed = get_elapsed_seconds(line_stop)
    line_stop.status = LineStopStatus.DISCARDED
    line_stop.total_duration_seconds = elapsed
    line_stop.resolution_comment = comment or "Cancelado por el líder"
    db.session.commit()

    add_history_entry(
        line_stop_id=line_stop.id,
        user_id=user_id,
        user_role=ls_role(user),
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
        all_recipients = list(set(supervisors + managers))

        for recipient in all_recipients:
            if recipient.id not in notified_users:
                notified_users.add(recipient.id)
                create_notification(
                    user_id=recipient.id,
                    title=f"🛑 PARO CANCELADO - {line_stop.area}",
                    message=f"{user.username} ha CANCELADO el paro #{line_stop.id}. Motivo: {comment or 'Cancelado por el líder'}",
                    event_type='line_stop_cancelled',
                    related_id=line_stop.id,
                    link=link
                )
        # Correo agrupado a supervisores+gerentes
        context = {
            'area': line_stop.area,
            'cancelled_by': user.username,
            'comment': comment or '',
            'link': link,
            'stop_id': line_stop.id
        }
        send_bulk_email(all_recipients,
                        subject=f"🛑 PARO CANCELADO - {line_stop.area}",
                        template='email/line_stop_cancelled.html',
                        context=context,
                        event_type='line_stop_cancelled')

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