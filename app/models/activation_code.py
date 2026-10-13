from app import db
from datetime import datetime, timedelta
import secrets


class ActivationCode(db.Model):
    __tablename__ = 'activation_codes'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    is_used = db.Column(db.Boolean, default=False)
    used_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=True)

    used_by = db.relationship('User', foreign_keys=[used_by_user_id])

    @classmethod
    def generate(cls, expires_days=30):
        """Genera un nuevo código único de activación"""
        code = secrets.token_urlsafe(8)[:12]
        expires_at = datetime.utcnow() + timedelta(days=expires_days)
        activation = cls(code=code, expires_at=expires_at)
        db.session.add(activation)
        db.session.commit()
        return code

    @classmethod
    def generate_bulk(cls, count=1000, expires_days=30):
        """Genera múltiples códigos de activación de una vez."""
        codes = []
        for _ in range(count):
            code = secrets.token_urlsafe(8)[:12]
            expires_at = datetime.utcnow() + timedelta(days=expires_days)
            codes.append(cls(code=code, expires_at=expires_at))

        db.session.bulk_save_objects(codes)
        db.session.commit()
        return len(codes)

    @classmethod
    def validate_and_use(cls, code, user_id):
        """Valida un código y lo marca como usado si es correcto"""
        activation = cls.query.filter_by(code=code, is_used=False).first()
        if not activation:
            return False, "Código inválido o ya usado"

        if activation.expires_at and activation.expires_at < datetime.utcnow():
            return False, "El código ha expirado"

        activation.is_used = True
        activation.used_by_user_id = user_id
        activation.used_at = datetime.utcnow()
        db.session.commit()
        return True, "Código válido"

    @classmethod
    def activate_license(cls, code, user):
        """
        Valida el código y activa la licencia del usuario por 30 días.
        Este método es el principal para usar desde el panel de administración.
        """
        from datetime import datetime, timedelta

        activation = cls.query.filter_by(code=code, is_used=False).first()
        if not activation:
            return False, "Código inválido o ya usado"

        if activation.expires_at and activation.expires_at < datetime.utcnow():
            return False, "El código ha expirado"

        # Marcar código como usado
        activation.is_used = True
        activation.used_by_user_id = user.id
        activation.used_at = datetime.utcnow()

        # Activar licencia del usuario (30 días a partir de hoy)
        user.license_type = 'unlimited'
        user.license_expires_at = datetime.utcnow() + timedelta(days=30)

        db.session.commit()

        fecha_formateada = user.license_expires_at.strftime('%d/%m/%Y')
        return True, f"Licencia activada correctamente por 30 días (hasta {fecha_formateada})"