from flask import current_app
from app import db
from app.models.license_limit import LicenseLimit

class LicenseService:
    # Límites por defecto para versión gratuita
    DEFAULT_LIMITS = {
        'work_orders': 50,
        'equipment': 20,
        'spare_parts': 100,
        'preventive_groups': 10,
        'line_stops': 30,
        'users': 5,
    }

    @classmethod
    def init_default_limits(cls):
        """Inicializa los límites por defecto (ejecutar al crear la BD)"""
        for limit_type, max_value in cls.DEFAULT_LIMITS.items():
            existing = LicenseLimit.query.filter_by(limit_type=limit_type).first()
            if not existing:
                limit = LicenseLimit(limit_type=limit_type, max_records=max_value)
                db.session.add(limit)
        db.session.commit()
        print("✅ Límites de licencia inicializados")

    @classmethod
    def is_unlimited(cls):
        """Verifica si la licencia es ilimitada"""
        # Si algún límite tiene max_records = 0, asumimos que es ilimitado
        # Para simplificar: si work_orders es 0, todo es ilimitado
        limit = LicenseLimit.query.filter_by(limit_type='work_orders').first()
        return limit and limit.max_records == 0

    @classmethod
    def can_create(cls, entity_type):
        """Verifica si se puede crear un nuevo registro"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if not limit:
            return True, None
        if limit.max_records == 0:  # Ilimitado
            return True, None
        if limit.current_count >= limit.max_records:
            remaining = limit.max_records - limit.current_count
            return False, f"⚠️ Límite de {limit.max_records} {entity_type.replace('_', ' ')} alcanzado. Actualiza a versión ilimitada."
        return True, None

    @classmethod
    def increment_count(cls, entity_type):
        """Incrementa el contador al crear"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if limit and limit.max_records > 0:
            limit.current_count += 1
            db.session.commit()

    @classmethod
    def decrement_count(cls, entity_type):
        """Decrementa el contador al eliminar"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if limit and limit.current_count > 0:
            limit.current_count -= 1
            db.session.commit()

    @classmethod
    def get_remaining(cls, entity_type):
        """Devuelve cuántos registros quedan disponibles"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if not limit or limit.max_records == 0:
            return float('inf')
        return max(0, limit.max_records - limit.current_count)

    @classmethod
    def get_usage_percent(cls, entity_type):
        """Devuelve porcentaje de uso (0-100)"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if not limit or limit.max_records == 0:
            return 0
        if limit.max_records == 0:
            return 0
        return int((limit.current_count / limit.max_records) * 100)

    @classmethod
    def get_usage_percentage(cls, entity_type):
        """Alias de get_usage_percent para compatibilidad"""
        return cls.get_usage_percent(entity_type)

    @classmethod
    def upgrade_to_unlimited(cls):
        """Actualiza a versión ilimitada"""
        limits = LicenseLimit.query.all()
        for limit in limits:
            limit.max_records = 0
        db.session.commit()
        current_app.logger.info("🎉 Licencia actualizada a versión ILIMITADA")

    @classmethod
    def get_max_limit(cls, entity_type):
        """Devuelve el límite máximo para un tipo de entidad"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if not limit:
            return 0
        return limit.max_records

    @classmethod
    def get_current_count(cls, entity_type):
        """Devuelve el contador actual para un tipo de entidad"""
        limit = LicenseLimit.query.filter_by(limit_type=entity_type).first()
        if not limit:
            return 0
        return limit.current_count