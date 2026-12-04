from app import db
from datetime import datetime

class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user = db.relationship('User', foreign_keys=[user_id])
    rule_id = db.Column(db.Integer, db.ForeignKey('notification_rules.id'))
    rule = db.relationship('NotificationRule', foreign_keys=[rule_id])
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    link = db.Column(db.String(500))
    related_id = db.Column(db.Integer)
    last_sent_at = db.Column(db.DateTime)
    in_app = db.Column(db.Boolean, default=True)   # v2.21: False = sólo se envió por correo (no va a la campanita)

    def mark_as_read(self):
        self.is_read = True
        db.session.commit()

    @property
    def local_link(self):
        """El enlace como ruta de SAMI («/line-stops/5»): sin el equipo ni el puerto de quien lo creó (v2.23)."""
        return local_link(self.link)

    def __repr__(self):
        return f'<Notification {self.title}>'


def local_link(link):
    """Convierte un enlace guardado en una ruta de esta misma aplicación.

    Los avisos guardan el enlace completo de quien los generó (``http://localhost:5000/...`` desde el programador de
    tareas, ``https://SERVIDOR:5443/...`` desde otra PC). Abierto desde otro puerto, entorno o equipo llevaba a otro
    lado. Si la ruta existe en SAMI se usa sólo la ruta; un enlace de otro sitio se respeta tal cual."""
    from urllib.parse import urlsplit
    if not link:
        return None
    link = str(link).strip()
    if link.startswith('/') and not link.startswith('//'):
        return link
    parts = urlsplit(link)
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        return None                       # javascript:, mailto:, rutas raras: no se abren desde un aviso
    path = (parts.path or '/') + (f'?{parts.query}' if parts.query else '') + (f'#{parts.fragment}' if parts.fragment else '')
    try:
        from flask import current_app, request
        from werkzeug.exceptions import MethodNotAllowed, NotFound
        from werkzeug.routing import RequestRedirect
        root = request.script_root if request else ''
        bare = parts.path[len(root):] if root and parts.path.startswith(root) else parts.path
        try:
            current_app.url_map.bind('localhost').match(bare or '/')
            return path
        except (RequestRedirect, MethodNotAllowed):
            return path
        except NotFound:
            host = (parts.hostname or '').lower()
            if host in ('localhost', '127.0.0.1', '::1') or host == (request.host.split(':')[0].lower() if request else ''):
                return path
            return link
    except RuntimeError:                  # fuera de una petición
        return path


class NotificationDigestItem(db.Model):
    """Aviso que espera el resumen diario por correo (v2.21)."""
    __tablename__ = 'notification_digest_items'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    rule_id = db.Column(db.Integer, db.ForeignKey('notification_rules.id'))
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text)
    link = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sent_at = db.Column(db.DateTime, index=True)

    user = db.relationship('User', foreign_keys=[user_id])
    rule = db.relationship('NotificationRule', foreign_keys=[rule_id])
