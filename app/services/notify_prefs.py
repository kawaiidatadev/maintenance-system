"""Entrega de avisos según lo que permite la empresa y lo que eligió cada persona (v2.21).

Reglas:
* La empresa (Configuración › Notificaciones y avisos) decide por aviso: activo, si se permite campanita y correo,
  si el correo va encendido para quien no ha elegido, si se manda al momento o en el resumen diario, si es
  obligatorio, umbral, repetición y copias adicionales.
* Cada persona (Mis notificaciones) decide dentro de eso: campanita sí/no (salvo obligatorios), correo sí/no y
  correo inmediato o en resumen diario.
"""
from datetime import datetime, timedelta

from flask import g, has_app_context

from app import db


def _pref(user_id, rule):
    from app.models.user_notification_preference import UserNotificationPreference
    return UserNotificationPreference.query.filter_by(user_id=user_id, rule_id=rule.id).first()


def effective(user, rule, pref=None, has_pref=None):
    """{'bell': bool, 'email': bool, 'mode': 'immediate'|'digest'} para ``user`` y ``rule``."""
    if pref is None and has_pref is None:
        pref = _pref(user.id, rule)
    mandatory = bool(rule.mandatory)
    allow_bell = rule.allow_in_app is not False
    allow_email = rule.allow_email is not False and bool(getattr(user, 'email', None))
    if pref is not None:
        if not pref.is_enabled and not mandatory:
            return {'bell': False, 'email': False, 'mode': 'immediate'}
        bell = allow_bell and (mandatory or pref.channel_in_app is not False)
        email = allow_email and bool(pref.channel_email)
        mode = pref.email_mode or rule.email_mode or 'immediate'
    else:
        bell = allow_bell
        email = allow_email and rule.email_default is not False
        mode = rule.email_mode or 'immediate'
    return {'bell': bool(bell), 'email': bool(email), 'mode': mode if mode in ('immediate', 'digest') else 'immediate'}


def add_digest(user_id, rule, title, message, link):
    from app.models.notification import NotificationDigestItem
    db.session.add(NotificationDigestItem(user_id=user_id, rule_id=rule.id if rule else None, title=title[:200],
                                          message=message, link=link))
    db.session.commit()


def cc_recipients(rule):
    """Correos de las copias adicionales configuradas en la regla (usuarios, roles, todos o externos)."""
    from app.models.user import User
    config = rule.recipient_config or {}
    kind = config.get('type', 'none')
    targets = config.get('targets') or []
    if kind == 'all':
        users = User.query.filter(User.is_active.is_(True), User.email.isnot(None)).all()
        return [u.email for u in users]
    if kind == 'roles':
        users = User.query.filter(User.role.in_(targets), User.is_active.is_(True), User.email.isnot(None)).all()
        return [u.email for u in users]
    if kind == 'users':
        users = User.query.filter(User.id.in_([int(t) for t in targets if str(t).isdigit()] or [0]),
                                  User.is_active.is_(True), User.email.isnot(None)).all()
        return [u.email for u in users]
    if kind == 'external':
        return [t.strip() for t in targets if t and '@' in t]
    return []


def cc_once(rule, related_id, title):
    """True la primera vez que se pide la copia de este aviso en este proceso (evita un correo por destinatario)."""
    if not has_app_context():
        return True
    sent = g.setdefault('_notify_cc_sent', set())
    key = (rule.id, related_id, title)
    if key in sent:
        return False
    sent.add(key)
    return True


def split_bulk(users, rule):
    """Para correos agrupados (paros): (correos inmediatos, usuarios en resumen diario)."""
    immediate, digest = [], []
    for user in users:
        if not user or not user.is_active:
            continue
        eff = effective(user, rule)
        if not eff['email']:
            continue
        if eff['mode'] == 'digest':
            digest.append(user)
        else:
            immediate.append(user)
    return immediate, digest


# ---------------------------------------------------------------------------------------------------------------
# Resumen diario
# ---------------------------------------------------------------------------------------------------------------

def send_digests(now=None, force=False):
    """Manda a cada persona un correo con sus avisos pendientes de resumen. Corre cada hora; envía a la hora
    configurada (una vez al día). Devuelve cuántos correos se enviaron."""
    from app.core.settings_schema import cfg
    from app.models.notification import NotificationDigestItem
    from app.models.setting import Setting
    from app.models.user import User
    now = now or datetime.now()
    today = now.strftime('%Y-%m-%d')
    if not force:
        if now.hour != cfg('notifications.digest_hour'):
            return 0
        if Setting.get('notifications.digest_last_day') == today:
            return 0
    items = (NotificationDigestItem.query.filter(NotificationDigestItem.sent_at.is_(None))
             .order_by(NotificationDigestItem.user_id, NotificationDigestItem.created_at).all())
    by_user = {}
    for item in items:
        by_user.setdefault(item.user_id, []).append(item)
    sent = 0
    from app.email_dispatcher import send_email
    for user_id, rows in by_user.items():
        user = db.session.get(User, user_id)
        stamp = datetime.utcnow()
        if user is None or not user.is_active or not user.email:
            for r in rows:
                r.sent_at = stamp            # sin correo: se descartan para no acumular
            continue
        lines = [f'• {r.title}' + (f' — {r.message}' if r.message else '') for r in rows]
        body = 'Resumen de avisos de SAMI:\n\n' + '\n'.join(lines)
        ok = False
        try:
            ok = send_email(user.email, f'Resumen de avisos · {len(rows)} pendiente(s)', body, 'email/digest.html',
                            {'user_name': user.full_name or user.username, 'items': rows, 'count': len(rows)},
                            user_id=user.id)
        except Exception:   # noqa: BLE001 - un buzón con error no detiene el resto
            db.session.rollback()
        if ok:
            for r in rows:
                r.sent_at = stamp
            sent += 1
    # lo que tenga más de 7 días sin poder enviarse se marca como atendido (no se acumula para siempre)
    old = datetime.utcnow() - timedelta(days=7)
    for item in items:
        if item.sent_at is None and item.created_at and item.created_at < old:
            item.sent_at = datetime.utcnow()
    db.session.commit()
    if not force:
        Setting.set('notifications.digest_last_day', today)
    return sent
