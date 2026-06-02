from functools import wraps
from flask import flash, redirect, url_for, request, current_app
from flask_login import current_user
from app.services.license_service import LicenseService


def check_limit(entity_type, redirect_url=None):
    """
    Decorador para verificar límite antes de crear un registro.
    Uso: @check_limit('work_orders', redirect_url='work_orders.list')
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Si es ilimitado, pasar directamente
            if LicenseService.is_unlimited():
                return f(*args, **kwargs)

            can_create, message = LicenseService.can_create(entity_type)
            if not can_create:
                flash(message, 'warning')
                if redirect_url:
                    return redirect(url_for(redirect_url))
                return redirect(request.referrer or url_for('dashboard.index'))
            return f(*args, **kwargs)

        return decorated_function

    return decorator