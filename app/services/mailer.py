"""Envío de correo con el proveedor configurado: SMTP de la empresa (Outlook / Microsoft 365 /
Exchange), Brevo (opcional) o desactivado.

Configuración › Operación › Correo electrónico. Valores típicos:
  * Microsoft 365 / Outlook empresarial: smtp.office365.com · 587 · STARTTLS · usuario = correo completo
  * Exchange local (relay interno):       servidor-exchange · 25 · sin cifrado o STARTTLS · sin usuario
La contraseña SMTP se guarda cifrada (Fernet) con la clave secreta del sistema.

``post()`` imita a ``requests.post`` hacia la API de Brevo para que las funciones existentes de
app/email_dispatcher.py (que arman el mensaje en formato Brevo) funcionen sin reescribirse.
"""
import base64
import hashlib
import mimetypes
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from flask import current_app

PROVIDERS = (('smtp', 'SMTP de la empresa (Outlook / Microsoft 365 / Exchange)'),
             ('brevo', 'Brevo (servicio externo)'),
             ('disabled', 'Desactivado'))
ENC_PREFIX = 'enc:'


# ---------------------------------------------------------------------------
# Secretos cifrados
# ---------------------------------------------------------------------------
def _fernet():
    from cryptography.fernet import Fernet
    key = hashlib.sha256((current_app.config.get('SECRET_KEY') or 'sami').encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value):
    if not value:
        return ''
    if value.startswith(ENC_PREFIX):
        return value
    return ENC_PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value):
    if not value:
        return ''
    if not value.startswith(ENC_PREFIX):
        return value
    try:
        return _fernet().decrypt(value[len(ENC_PREFIX):].encode()).decode()
    except Exception:
        current_app.logger.error('No se pudo descifrar la contraseña SMTP (¿cambió SECRET_KEY?)')
        return ''


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
def _setting(key, default=None):
    from app.models.setting import Setting
    value = Setting.get(key)
    return default if value in (None, '') else value


def provider():
    """Proveedor activo. Compatibilidad: si nunca se eligió y Brevo estaba activo, sigue Brevo."""
    chosen = _setting('email.provider')
    if chosen in ('smtp', 'brevo', 'disabled'):
        return chosen
    return 'brevo' if (_setting('brevo_enabled', 'false') or '').lower() == 'true' else 'disabled'


def mail_enabled():
    return provider() != 'disabled'


def sender_email():
    if provider() == 'smtp':
        return _setting('smtp.from_email') or _setting('smtp.username')
    return _setting('brevo_from_email')


def sender_name():
    if provider() == 'smtp':
        return _setting('smtp.from_name', 'Sistema de Mantenimiento')
    return _setting('brevo_from_name', 'Sistema de Mantenimiento')


def credential():
    """Valor 'verdadero' cuando el proveedor está listo para enviar (la API key en Brevo)."""
    if provider() == 'smtp':
        return 'smtp' if _setting('smtp.host') and sender_email() else None
    return _setting('brevo_api_key')


def limit_reached(today_count, brevo_limit):
    """El límite diario sólo aplica al plan de Brevo."""
    return provider() == 'brevo' and today_count >= brevo_limit


def smtp_settings():
    return {
        'host': _setting('smtp.host', ''),
        'port': int(_setting('smtp.port', 587) or 587),
        'security': _setting('smtp.security', 'starttls'),
        'username': _setting('smtp.username', ''),
        'password': decrypt_secret(_setting('smtp.password', '')),
        'from_email': sender_email() or '',
        'from_name': sender_name(),
        'reply_to': _setting('smtp.reply_to', ''),
        'timeout': int(_setting('smtp.timeout', 30) or 30),
        'verify_cert': (_setting('smtp.verify_cert', 'true') or 'true').lower() == 'true',
    }


# ---------------------------------------------------------------------------
# Envío SMTP
# ---------------------------------------------------------------------------
class MailError(RuntimeError):
    pass


def _connect(cfg):
    context = ssl.create_default_context()
    if not cfg['verify_cert']:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    if cfg['security'] == 'ssl':
        server = smtplib.SMTP_SSL(cfg['host'], cfg['port'], timeout=cfg['timeout'], context=context)
    else:
        server = smtplib.SMTP(cfg['host'], cfg['port'], timeout=cfg['timeout'])
        server.ehlo()
        if cfg['security'] == 'starttls':
            server.starttls(context=context)
            server.ehlo()
    if cfg['username']:
        server.login(cfg['username'], cfg['password'])
    return server


_EMAIL_RE = None
PLACEHOLDER_DOMAINS = ('ldap.local', 'sami.local', 'test.local', 'localhost', 'example.com', 'example.invalid')


def clean_recipients(*lists):
    """Une, limpia y valida destinatarios. Devuelve (válidos sin repetir, [(correo, motivo)] descartados).

    Se descartan los que no tienen formato de correo y los de dominios de relleno (las cuentas de red sin correo en
    el directorio reciben uno ficticio «usuario@ldap.local» que ningún servidor acepta)."""
    import re
    global _EMAIL_RE
    if _EMAIL_RE is None:
        _EMAIL_RE = re.compile(r'^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]{2,}$')
    seen, valid, dropped = set(), [], []
    for lst in lists:
        for raw in lst or []:
            email = (raw or '').strip().strip('<>').lower()
            if not email or email in seen:
                continue
            seen.add(email)
            domain = email.rsplit('@', 1)[-1]
            if not _EMAIL_RE.match(email):
                dropped.append((email, 'no tiene formato de correo'))
            elif domain in PLACEHOLDER_DOMAINS or domain.endswith('.invalid') or domain.endswith('.local') and domain.count('.') == 1:
                dropped.append((email, 'es un correo de relleno (la cuenta no tiene correo real)'))
            else:
                valid.append(email)
    return valid, dropped


def _report_failures(subject, failed):
    """Un solo aviso con todos los destinatarios a los que no se pudo enviar (no uno por cada correo)."""
    if not failed:
        return
    text = '; '.join(f'{e} ({why})' for e, why in failed)[:900]
    try:
        current_app.logger.warning(f'Correo «{subject}»: no se envió a {text}')
        from app.models.user import User
        from app.notifications_helper import create_notification
        for admin in User.query.filter_by(role='admin', is_active=True).limit(5):
            create_notification(user_id=admin.id, title='Correos no entregados',
                                message=f'«{(subject or "")[:80]}» no llegó a: {text}', event_type='mail_failed')
    except Exception:   # noqa: BLE001 - el aviso de fallo nunca debe tumbar el envío
        pass


def send_smtp(to, subject, html, cc=None, attachments=None, sender=None, text=None):
    """Envía por SMTP a todos los destinatarios válidos. ``attachments`` = [(nombre, bytes)].

    Un destinatario inválido o rechazado ya no impide que les llegue a los demás: primero se intenta el envío
    conjunto; si el servidor rechaza a alguno se reintenta uno por uno, y los fallos se reúnen en un solo aviso.
    Lanza MailError sólo si no se pudo enviar a nadie."""
    cfg = smtp_settings()
    if not cfg['host'] or not cfg['from_email']:
        raise MailError('Falta configurar el servidor SMTP o el correo remitente.')
    to, dropped = clean_recipients(to)
    cc, dropped_cc = clean_recipients([c for c in (cc or []) if (c or '').strip().lower() not in to])
    dropped += dropped_cc
    if not to and cc:
        to, cc = cc, []
    if not to:
        _report_failures(subject, dropped)
        raise MailError('No hay destinatarios válidos' + (f' ({len(dropped)} descartado(s))' if dropped else '') + '.')
    msg = EmailMessage()
    name, email = sender or (cfg['from_name'], cfg['from_email'])
    msg['From'] = formataddr((name or '', cfg['from_email'] or email))
    msg['To'] = ', '.join(to)
    if cc:
        msg['Cc'] = ', '.join(cc)
    if cfg['reply_to']:
        msg['Reply-To'] = cfg['reply_to']
    msg['Subject'] = subject or '(sin asunto)'
    msg['Message-ID'] = make_msgid(domain=(cfg['from_email'].split('@')[-1] or 'sami.local'))
    msg.set_content(text or 'Este mensaje requiere un cliente de correo con HTML.')
    msg.add_alternative(html or '', subtype='html')
    for filename, content in attachments or []:
        ctype = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
        maintype, subtype = ctype.split('/', 1)
        msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=filename)
    recipients = to + list(cc or [])
    failed = list(dropped)
    try:
        server = _connect(cfg)
        try:
            try:
                refused = server.send_message(msg, to_addrs=recipients) or {}
                failed += [(e, f'rechazado por el servidor ({code})') for e, (code, _) in refused.items()]
                delivered = [r for r in recipients if r not in refused]
            except (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError, smtplib.SMTPSenderRefused):
                # Uno solo con problema hizo fallar el conjunto: se reintenta uno por uno
                delivered = []
                for r in recipients:
                    try:
                        server.rset()
                        server.send_message(msg, to_addrs=[r])
                        delivered.append(r)
                    except smtplib.SMTPServerDisconnected:
                        server = _connect(cfg)
                        try:
                            server.send_message(msg, to_addrs=[r])
                            delivered.append(r)
                        except smtplib.SMTPException as exc:
                            failed.append((r, getattr(exc, 'smtp_error', b'') and str(exc)[:80] or 'rechazado'))
                    except smtplib.SMTPException as exc:
                        failed.append((r, str(exc)[:80] or 'rechazado'))
        finally:
            try:
                server.quit()
            except Exception:
                pass
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError(f'El servidor rechazó el usuario/contraseña ({exc.smtp_code}). En Microsoft 365 la '
                        f'cuenta debe tener habilitado "SMTP AUTH".') from exc
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        raise MailError(f'No se pudo enviar por SMTP: {exc}') from exc
    _report_failures(subject, failed)
    if not delivered:
        raise MailError('El servidor no aceptó a ningún destinatario: ' + '; '.join(f'{e} ({w})' for e, w in failed)[:300])
    return {'delivered': delivered, 'failed': failed}


class _Response:
    def __init__(self, status_code, text=''):
        self.status_code = status_code
        self.text = text

    def json(self):
        return {'message': self.text}


def post(url, json=None, headers=None, timeout=30, **kwargs):
    """Sustituto de ``requests.post`` para la API de Brevo usada por email_dispatcher."""
    if provider() == 'brevo':
        import requests
        payload = dict(json or {})
        for key in ('to', 'cc', 'bcc'):
            if payload.get(key):
                valid, dropped = clean_recipients([x.get('email') for x in payload[key]])
                payload[key] = [x for x in payload[key] if (x.get('email') or '').strip().lower() in valid]
                _report_failures(payload.get('subject'), dropped)
                if not payload[key]:
                    payload.pop(key)
        if not payload.get('to'):
            return _Response(400, 'No hay destinatarios válidos')
        return requests.post(url, json=payload, headers=headers, timeout=timeout, **kwargs)
    if provider() == 'disabled':
        return _Response(503, 'Envío de correo desactivado')
    payload = json or {}
    attachments = [(a.get('name') or 'adjunto', base64.b64decode(a.get('content') or b''))
                   for a in payload.get('attachment') or []]
    sender = payload.get('sender') or {}
    try:
        send_smtp(to=[t.get('email') for t in payload.get('to') or []],
                  cc=[c.get('email') for c in payload.get('cc') or []] or None,
                  subject=payload.get('subject'), html=payload.get('htmlContent'),
                  text=payload.get('textContent'), attachments=attachments,
                  sender=(sender.get('name'), sender.get('email')) if sender else None)
        return _Response(201, 'enviado por SMTP')
    except MailError as exc:
        current_app.logger.error(str(exc))
        return _Response(500, str(exc))


def send_test(to_email):
    """Correo de prueba con el proveedor activo. Devuelve (ok, mensaje)."""
    from datetime import datetime
    html = (f'<p>Correo de prueba de <strong>SAMI</strong> enviado el {datetime.now():%d/%m/%Y %H:%M}.</p>'
            f'<p>Proveedor: {dict(PROVIDERS).get(provider())}.</p>')
    if provider() == 'disabled':
        return False, 'El envío de correo está desactivado.'
    if provider() == 'smtp':
        try:
            send_smtp([to_email], 'SAMI · correo de prueba', html)
            return True, f'Correo de prueba enviado a {to_email} por SMTP.'
        except MailError as exc:
            return False, str(exc)
    response = post('https://api.brevo.com/v3/smtp/email',
                    json={'sender': {'name': sender_name(), 'email': sender_email()}, 'to': [{'email': to_email}],
                          'subject': 'SAMI · correo de prueba', 'htmlContent': html},
                    headers={'api-key': credential() or '', 'content-type': 'application/json'}, timeout=30)
    ok = response.status_code in (200, 201)
    return ok, (f'Correo de prueba enviado a {to_email} por Brevo.' if ok else f'Brevo respondió {response.status_code}: {response.text[:200]}')
