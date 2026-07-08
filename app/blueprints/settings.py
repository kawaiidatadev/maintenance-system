# C:\Users\lmacias\PycharmProjects\pythonProject\app\blueprints\settings.py
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models.setting import Setting
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.user import User
from app.services.license_service import LicenseService
import pytz
import requests
import os
from datetime import datetime, date
from werkzeug.utils import secure_filename
from app.models.activation_code import ActivationCode
from app.models.currency import Currency

settings_bp = Blueprint('settings', __name__, url_prefix='/settings')


def admin_required(func):
    from functools import wraps
    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash('Acceso denegado. Se requieren permisos de administrador.', 'danger')
            return redirect(url_for('dashboard.index'))
        return func(*args, **kwargs)

    return decorated_view


@settings_bp.route('/')
@login_required
@admin_required
def index():
    # Configuración general
    timezone = Setting.get('timezone', 'America/Mexico_City')
    date_format = Setting.get('date_format', '%d/%m/%Y')
    datetime_format = Setting.get('datetime_format', '%d/%m/%Y %H:%M')
    company_name = Setting.get('company_name', 'Mi Empresa')
    company_logo = Setting.get('company_logo', '')

    # Obtener todas las reglas activas
    all_rules = NotificationRule.query.filter_by(is_active=True).all()

    # ============================================
    # SEPARAR REGLAS POR TIPO (CORREGIDO)
    # ============================================
    corrective_rules = []
    preventive_rules = []
    inventory_rules = []
    line_stop_rules = []

    for rule in all_rules:
        if rule.event_type.startswith('work_order_') or rule.event_type == 'equipment_life_critical':
            corrective_rules.append(rule)
        elif rule.event_type.startswith('preventive_'):
            preventive_rules.append(rule)
        elif rule.event_type.startswith('inventory_'):
            inventory_rules.append(rule)
        elif rule.event_type.startswith('line_stop_'):
            line_stop_rules.append(rule)

    print(
        f"📊 Reglas cargadas: Correctivas={len(corrective_rules)}, Preventivas={len(preventive_rules)}, Inventario={len(inventory_rules)}, Paros={len(line_stop_rules)}")

    # Preferencias de notificaciones del usuario actual
    user_prefs = {}
    for rule in all_rules:
        pref = UserNotificationPreference.query.filter_by(user_id=current_user.id, rule_id=rule.id).first()
        if not pref:
            pref = UserNotificationPreference(
                user_id=current_user.id,
                rule_id=rule.id,
                is_enabled=True,
                channel_in_app=True
            )
            db.session.add(pref)
            db.session.commit()
        user_prefs[rule.id] = pref

    # Lista de zonas horarias comunes
    timezones = [
        'America/Mexico_City', 'America/Monterrey', 'America/Chihuahua',
        'America/Tijuana', 'America/Cancun', 'America/Matamoros',
        'UTC', 'America/New_York', 'America/Los_Angeles'
    ]

    # Ejemplo de fecha actual para mostrar preview
    from app.utils import localize_datetime, format_datetime
    now_utc = datetime.utcnow()
    now_local = localize_datetime(now_utc)

    users = User.query.all()

    # Información de licencia para mostrar en el dashboard
    is_unlimited = LicenseService.is_unlimited()
    remaining_work_orders = LicenseService.get_remaining('work_orders')
    remaining_equipment = LicenseService.get_remaining('equipment')
    remaining_spare_parts = LicenseService.get_remaining('spare_parts')
    work_orders_percent = LicenseService.get_usage_percent('work_orders')

    # ============================================
    # CONFIGURACIÓN DE MONEDAS (NUEVO)
    # ============================================
    from app.models.currency import Currency
    currencies = Currency.query.order_by(Currency.code).all()
    base_currency_id = Setting.get('base_currency_id')
    force_currency = Setting.get('force_currency') == 'true'

    # Estado de forex-python y última actualización
    from app.utils.currency_utils import FOREX_AVAILABLE
    last_rate_update = Setting.get('last_rate_update')
    if last_rate_update:
        try:
            last_rate_update = datetime.fromisoformat(last_rate_update)
        except:
            last_rate_update = None

    # Monedas en uso (verificar en equipos, refacciones y servicios externos)
    from app.blueprints.spare_parts.models import SparePart
    from app.models.equipment import Equipment
    from app.blueprints.external_services.models import ExternalService

    currencies_in_use = set()
    # Refacciones
    used_currencies = db.session.query(SparePart.currency_code).filter(
        SparePart.currency_code.isnot(None)).distinct().all()
    for c in used_currencies:
        if c[0]:
            curr = Currency.query.filter_by(code=c[0]).first()
            if curr:
                currencies_in_use.add(curr.id)
    # Equipos
    used_currencies = db.session.query(Equipment.currency_code).filter(
        Equipment.currency_code.isnot(None)).distinct().all()
    for c in used_currencies:
        if c[0]:
            curr = Currency.query.filter_by(code=c[0]).first()
            if curr:
                currencies_in_use.add(curr.id)
    # Servicios externos
    used_currencies = db.session.query(ExternalService.currency_code).filter(
        ExternalService.currency_code.isnot(None)).distinct().all()
    for c in used_currencies:
        if c[0]:
            curr = Currency.query.filter_by(code=c[0]).first()
            if curr:
                currencies_in_use.add(curr.id)

    return render_template('settings/index.html',
                           timezone=timezone,
                           date_format=date_format,
                           datetime_format=datetime_format,
                           timezones=timezones,
                           corrective_rules=corrective_rules,
                           preventive_rules=preventive_rules,
                           inventory_rules=inventory_rules,
                           line_stop_rules=line_stop_rules,
                           user_prefs=user_prefs,
                           preview_date=now_local,
                           preview_datetime=now_local,
                           users=users,
                           company_name=company_name,
                           company_logo=company_logo,
                           is_unlimited=is_unlimited,
                           remaining_work_orders=remaining_work_orders,
                           remaining_equipment=remaining_equipment,
                           remaining_spare_parts=remaining_spare_parts,
                           work_orders_percent=work_orders_percent,
                           # Nuevas variables para monedas
                           currencies=currencies,
                           base_currency_id=int(base_currency_id) if base_currency_id else None,
                           force_currency=force_currency,
                           forex_available=FOREX_AVAILABLE,
                           last_rate_update=last_rate_update,
                           currencies_in_use=list(currencies_in_use))


@settings_bp.route('/update', methods=['POST'])
@login_required
@admin_required
def update():
    # Configuración general
    timezone = request.form.get('timezone')
    date_format = request.form.get('date_format')
    datetime_format = request.form.get('datetime_format')

    Setting.set('timezone', timezone)
    Setting.set('date_format', date_format)
    Setting.set('datetime_format', datetime_format)

    # Preferencias de notificaciones y umbrales
    rules = NotificationRule.query.filter_by(is_active=True).all()
    for rule in rules:
        pref = UserNotificationPreference.query.filter_by(user_id=current_user.id, rule_id=rule.id).first()
        if not pref:
            pref = UserNotificationPreference(user_id=current_user.id, rule_id=rule.id)
            db.session.add(pref)

        pref.is_enabled = f'rule_{rule.id}_enabled' in request.form
        pref.channel_email = f'rule_{rule.id}_email' in request.form

        # Guardar umbral personalizado
        threshold_key = f'rule_{rule.id}_threshold'
        if threshold_key in request.form and request.form.get(threshold_key):
            new_threshold = request.form.get(threshold_key)
            if new_threshold and new_threshold != '':
                rule.threshold_value = float(new_threshold)
                db.session.add(rule)

    db.session.commit()
    flash('Configuración actualizada', 'success')
    return redirect(url_for('settings.index'))


@settings_bp.route('/preview', methods=['POST'])
@login_required
def preview():
    """Devuelve la fecha actual formateada según la configuración (para vista previa en tiempo real)"""
    data = request.get_json()
    timezone = data.get('timezone', 'America/Mexico_City')
    date_format = data.get('date_format', '%d/%m/%Y')
    datetime_format = data.get('datetime_format', '%d/%m/%Y %H:%M')

    now_utc = datetime.utcnow()
    try:
        tz = pytz.timezone(timezone)
        now_local = tz.localize(now_utc) if now_utc.tzinfo is None else now_utc.astimezone(tz)
    except:
        now_local = now_utc

    return jsonify({
        'success': True,
        'formatted_date': now_local.strftime(date_format),
        'formatted_datetime': now_local.strftime(datetime_format)
    })


@settings_bp.route('/update_general', methods=['POST'])
@login_required
@admin_required
def update_general():
    """Actualiza la configuración general vía AJAX"""
    data = request.get_json()

    timezone = data.get('timezone')
    date_format = data.get('date_format')
    datetime_format = data.get('datetime_format')
    company_name = data.get('company_name', '')

    Setting.set('timezone', timezone)
    Setting.set('date_format', date_format)
    Setting.set('datetime_format', datetime_format)
    Setting.set('company_name', company_name)

    return jsonify({'success': True})


# ========== CONFIGURACIÓN DE CORREO BREVO ==========
@settings_bp.route('/get_brevo_config', methods=['GET'])
@login_required
@admin_required
def get_brevo_config():
    return jsonify({
        'success': True,
        'enabled': Setting.get('brevo_enabled', 'false') == 'true',
        'api_key': Setting.get('brevo_api_key', ''),
        'from_email': Setting.get('brevo_from_email', ''),
        'from_name': Setting.get('brevo_from_name', ''),
        'central_email': Setting.get('central_notification_email', '')
    })


@settings_bp.route('/update_brevo_config', methods=['POST'])
@login_required
@admin_required
def update_brevo_config():
    data = request.get_json()
    Setting.set('brevo_enabled', 'true' if data.get('enabled') else 'false')
    Setting.set('brevo_api_key', data.get('api_key', ''))
    Setting.set('brevo_from_email', data.get('from_email', ''))
    Setting.set('brevo_from_name', data.get('from_name', 'Sistema de Mantenimiento'))
    Setting.set('central_notification_email', data.get('central_email', ''))
    return jsonify({'success': True})


@settings_bp.route('/test_brevo', methods=['POST'])
@login_required
@admin_required
def test_brevo():
    """Prueba la configuración de Brevo con validaciones de dominio"""
    data = request.get_json()
    api_key = data.get('api_key')
    from_email = data.get('from_email')
    from_name = data.get('from_name', 'Prueba Brevo')
    to_email = current_user.email

    if not api_key or not from_email:
        return jsonify({'success': False, 'error': 'Faltan API key o correo remitente'})

    # Validar dominio del destinatario (solo verificación básica)
    recipient_domain = to_email.split('@')[-1].lower()
    public_providers = ['gmail.com', 'outlook.com', 'hotmail.com', 'yahoo.com', 'protonmail.com', 'icloud.com']
    is_public = recipient_domain in public_providers

    warning_msg = None
    if not is_public:
        warning_msg = f"⚠️ El dominio {recipient_domain} es corporativo. Para que los correos lleguen, debes configurar los registros SPF y DKIM de Brevo en tu dominio. De lo contrario, podrían ir a spam o ser rechazados."

    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": api_key,
        "content-type": "application/json"
    }
    payload = {
        "sender": {"name": from_name, "email": from_email},
        "to": [{"email": to_email}],
        "subject": "Prueba de correo desde el sistema",
        "textContent": "Si recibes esto, la configuración de Brevo es correcta."
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=30)
        if r.status_code == 201:
            msg = f'✅ Correo enviado a {to_email}'
            if warning_msg:
                msg += f'\n\n{warning_msg}'
            return jsonify({'success': True, 'message': msg})
        else:
            error_text = r.text
            if 'sender not allowed' in error_text.lower() or 'from' in error_text.lower():
                error_msg = "❌ El correo remitente no está autorizado en Brevo. Debes verificarlo en 'Remitentes y dominios'."
            elif 'domain not verified' in error_text.lower():
                error_msg = "❌ El dominio del remitente no está verificado en Brevo. Agrega y verifica tu dominio en 'Remitentes y dominios'."
            elif 'authentication' in error_text.lower():
                error_msg = "❌ Error de autenticación. Verifica tu API key."
            else:
                error_msg = f'Error {r.status_code}: {error_text}'

            if warning_msg:
                error_msg += f"\n\n{warning_msg}"
            return jsonify({'success': False, 'error': error_msg})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ========== CONFIGURACIÓN DE DESTINATARIOS POR REGLA ==========
@settings_bp.route('/get_recipient_config/<int:rule_id>', methods=['GET'])
@login_required
@admin_required
def get_recipient_config(rule_id):
    from app.models.notification_rule import NotificationRule
    rule = NotificationRule.query.get_or_404(rule_id)

    if rule.event_type.startswith('line_stop_'):
        return jsonify({
            'success': False,
            'message': 'Los destinatarios son automáticos según el área.'
        }), 400

    config = rule.recipient_config if rule.recipient_config else None
    return jsonify({'success': True, 'config': config})


@settings_bp.route('/save_recipient_config', methods=['POST'])
@login_required
@admin_required
def save_recipient_config():
    from app.models.notification_rule import NotificationRule
    data = request.get_json()
    rule_id = data.get('rule_id')
    config = data.get('config')
    rule = NotificationRule.query.get_or_404(rule_id)

    # 🔴 Bloquear configuración manual para reglas de paros de línea
    if rule.event_type.startswith('line_stop_'):
        return jsonify({
            'success': False,
            'error': 'Las notificaciones de paros de línea utilizan destinatarios automáticos por área.'
        }), 400

    rule.recipient_config = config
    db.session.commit()
    return jsonify({'success': True})


@settings_bp.route('/get_email_stats', methods=['GET'])
@login_required
@admin_required
def get_email_stats():
    """Devuelve estadísticas de correos enviados hoy"""
    today_count = int(Setting.get('brevo_today_count', '0'))
    daily_limit = 300
    remaining = max(0, daily_limit - today_count)
    return jsonify({
        'success': True,
        'today_count': today_count,
        'daily_limit': daily_limit,
        'remaining': remaining,
        'percentage': round((today_count / daily_limit) * 100, 1) if daily_limit > 0 else 0
    })


@settings_bp.route('/check_counter', methods=['GET'])
@login_required
@admin_required
def check_counter():
    """Verifica el estado del contador (para depuración)"""
    return jsonify({
        'today_count': Setting.get('brevo_today_count', '0'),
        'last_date': Setting.get('brevo_last_date', ''),
        'current_date': date.today().isoformat()
    })


@settings_bp.route('/upload_logo', methods=['POST'])
@login_required
@admin_required
def upload_logo():
    print("=== DEBUG: upload_logo called ===")
    print("Request files:", request.files)

    if 'logo' not in request.files:
        print("No file part")
        flash('No se seleccionó ningún archivo', 'danger')
        return redirect(url_for('settings.index'))

    file = request.files['logo']
    print("File name:", file.filename)

    if file.filename == '':
        print("Empty filename")
        flash('No se seleccionó ningún archivo', 'danger')
        return redirect(url_for('settings.index'))

    allowed = {'png', 'jpg', 'jpeg', 'gif', 'svg'}
    ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    if not ext or ext not in allowed:
        print(f"Invalid extension: {ext}")
        flash('Formato no permitido. Use PNG, JPG, GIF o SVG', 'danger')
        return redirect(url_for('settings.index'))

    filename = secure_filename(f"logo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}")
    upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'logo')
    os.makedirs(upload_folder, exist_ok=True)

    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)
    print(f"File saved to: {filepath}")

    Setting.set('company_logo', f'uploads/logo/{filename}')
    print(f"Setting saved: company_logo = {Setting.get('company_logo')}")

    flash('Logo actualizado correctamente', 'success')
    return redirect(url_for('settings.index'))


# ============================================
# 🔥 RUTAS DE LICENCIA Y UPGRADE (NUEVAS)
# ============================================

@settings_bp.route('/upgrade')
@login_required
def upgrade():
    """Página de información de upgrade y activación de licencia"""
    from app.services.license_service import LicenseService
    from app.models.license_limit import LicenseLimit

    # Obtener límites actuales
    work_order_limit = LicenseLimit.query.filter_by(limit_type='work_orders').first()
    equipment_limit = LicenseLimit.query.filter_by(limit_type='equipment').first()
    spare_parts_limit = LicenseLimit.query.filter_by(limit_type='spare_parts').first()

    # Verificar si es ilimitado
    is_unlimited = work_order_limit and work_order_limit.max_records == 0

    # Calcular restantes
    remaining = {
        'work_orders': LicenseService.get_remaining('work_orders'),
        'equipment': LicenseService.get_remaining('equipment'),
        'spare_parts': LicenseService.get_remaining('spare_parts'),
    }

    return render_template('settings/upgrade.html',
                           remaining=remaining,
                           is_unlimited=is_unlimited,
                           work_order_max=work_order_limit.max_records if work_order_limit else 50)


@settings_bp.route('/activate-with-code', methods=['POST'])
@login_required
def activate_with_code():
    """
    El usuario ingresa el código de activación que recibió después de pagar.
    Este código valida y activa la licencia ilimitada.
    """
    code = request.form.get('activation_code', '').strip()

    if not code:
        flash('Debes ingresar el código de activación', 'warning')
        return redirect(url_for('settings.upgrade'))

    # Validar y usar el código
    valid, message = ActivationCode.validate_and_use(code, current_user.id)
    if not valid:
        flash(message, 'danger')
        return redirect(url_for('settings.upgrade'))

    # Activar licencia ilimitada
    from app.services.license_service import LicenseService
    LicenseService.upgrade_to_unlimited()

    # Registrar el pago manualmente (opcional)
    # Esto es opcional porque el código ya fue validado
    try:
        from app.models.payment import Payment
        payment = Payment(
            user_id=current_user.id,
            amount=15000,
            status='approved',
            payment_id='code_' + code[:8] + '_' + str(datetime.utcnow().timestamp()),
            approved_at=datetime.utcnow()
        )
        db.session.add(payment)
        db.session.commit()
    except Exception as e:
        current_app.logger.warning(f"No se pudo registrar el pago: {e}")

    flash('✅ ¡Licencia activada correctamente! Ahora todo es ilimitado.', 'success')
    return redirect(url_for('dashboard.index'))


@settings_bp.route('/activate-unlimited', methods=['POST'])
@login_required
def activate_unlimited():
    """
    Activar versión ilimitada manualmente (para uso del administrador)
    """
    from app.services.license_service import LicenseService
    from app.models.license_limit import LicenseLimit

    # Verificar si ya es ilimitado
    work_order_limit = LicenseLimit.query.filter_by(limit_type='work_orders').first()
    if work_order_limit and work_order_limit.max_records == 0:
        flash('⚠️ Tu licencia ya es ilimitada. No es necesario activar nuevamente.', 'info')
        return redirect(url_for('dashboard.index'))

    # Activar licencia
    LicenseService.upgrade_to_unlimited()

    # Registrar el pago manualmente
    try:
        from app.models.payment import Payment
        payment = Payment(
            user_id=current_user.id,
            amount=15000,
            status='approved',
            payment_id='manual_' + str(datetime.utcnow().timestamp()),
            approved_at=datetime.utcnow()
        )
        db.session.add(payment)
        db.session.commit()
    except Exception as e:
        current_app.logger.warning(f"No se pudo registrar el pago: {e}")

    flash('✅ ¡Felicidades! Tu licencia ahora es ILIMITADA.', 'success')
    return redirect(url_for('settings.upgrade'))


@settings_bp.route('/license-info', methods=['GET'])
@login_required
@admin_required
def license_info():
    """Endpoint para obtener información de la licencia (para AJAX)"""
    return jsonify({
        'success': True,
        'is_unlimited': LicenseService.is_unlimited(),
        'limits': {
            'work_orders': {
                'max': LicenseService.get_max_limit('work_orders'),
                'current': LicenseService.get_current_count('work_orders'),
                'remaining': LicenseService.get_remaining('work_orders')
            },
            'equipment': {
                'max': LicenseService.get_max_limit('equipment'),
                'current': LicenseService.get_current_count('equipment'),
                'remaining': LicenseService.get_remaining('equipment')
            },
            'spare_parts': {
                'max': LicenseService.get_max_limit('spare_parts'),
                'current': LicenseService.get_current_count('spare_parts'),
                'remaining': LicenseService.get_remaining('spare_parts')
            }
        }
    })


# ========== GESTIÓN DE MONEDAS ==========

@settings_bp.route('/currencies')
@login_required
@admin_required
def get_currencies():
    """Lista todas las monedas"""
    currencies = Currency.query.order_by(Currency.code).all()
    return jsonify({
        'success': True,
        'currencies': [{
            'id': c.id,
            'code': c.code,
            'name': c.name,
            'symbol': c.symbol,
            'decimal_places': c.decimal_places,
            'decimal_separator': c.decimal_separator,
            'thousands_separator': c.thousands_separator,
            'is_active': c.is_active
        } for c in currencies]
    })


@settings_bp.route('/currencies/<int:id>')
@login_required
@admin_required
def get_currency(id):
    currency = Currency.query.get_or_404(id)
    return jsonify({
        'success': True,
        'currency': {
            'id': currency.id,
            'code': currency.code,
            'name': currency.name,
            'symbol': currency.symbol,
            'decimal_places': currency.decimal_places,
            'decimal_separator': currency.decimal_separator,
            'thousands_separator': currency.thousands_separator,
            'is_active': currency.is_active
        }
    })


@settings_bp.route('/currencies', methods=['POST'])
@login_required
@admin_required
def create_currency():
    data = request.get_json()
    # Validaciones
    if not data.get('code') or not data.get('name') or not data.get('symbol'):
        return jsonify({'success': False, 'error': 'Faltan campos obligatorios'}), 400
    # Verificar duplicado
    if Currency.query.filter_by(code=data['code'].upper()).first():
        return jsonify({'success': False, 'error': 'El código de moneda ya existe'}), 400
    currency = Currency(
        code=data['code'].upper(),
        name=data['name'],
        symbol=data['symbol'],
        decimal_places=data.get('decimal_places', 2),
        decimal_separator=data.get('decimal_separator', '.'),
        thousands_separator=data.get('thousands_separator', ','),
        is_active=data.get('is_active', True)
    )
    db.session.add(currency)
    db.session.commit()
    return jsonify({'success': True})


@settings_bp.route('/currencies/<int:id>', methods=['PUT'])
@login_required
@admin_required
def update_currency(id):
    currency = Currency.query.get_or_404(id)
    data = request.get_json()
    # Validar código único (excluyendo el actual)
    if data.get('code') and data['code'].upper() != currency.code:
        if Currency.query.filter_by(code=data['code'].upper()).first():
            return jsonify({'success': False, 'error': 'El código de moneda ya existe'}), 400
        currency.code = data['code'].upper()
    currency.name = data.get('name', currency.name)
    currency.symbol = data.get('symbol', currency.symbol)
    currency.decimal_places = data.get('decimal_places', currency.decimal_places)
    currency.decimal_separator = data.get('decimal_separator', currency.decimal_separator)
    currency.thousands_separator = data.get('thousands_separator', currency.thousands_separator)
    currency.is_active = data.get('is_active', currency.is_active)
    db.session.commit()
    return jsonify({'success': True})


@settings_bp.route('/currencies/<int:id>', methods=['DELETE'])
@login_required
@admin_required
def delete_currency(id):
    currency = Currency.query.get_or_404(id)
    # No permitir eliminar si es la moneda base configurada
    base_id = Setting.get('base_currency_id')
    if base_id and int(base_id) == id:
        return jsonify({'success': False, 'error': 'No se puede eliminar la moneda base del sistema'}), 400
    # Verificar si algún usuario la tiene como preferencia (opcional)
    db.session.delete(currency)
    db.session.commit()
    return jsonify({'success': True})


@settings_bp.route('/set_base_currency', methods=['POST'])
@login_required
@admin_required
def set_base_currency():
    data = request.get_json()
    currency_id = data.get('currency_id')
    force = data.get('force', False)
    if currency_id:
        currency = Currency.query.get(currency_id)
        if not currency:
            return jsonify({'success': False, 'error': 'Moneda no válida'}), 400
        Setting.set('base_currency_id', str(currency_id))
    else:
        Setting.set('base_currency_id', '')
    Setting.set('force_currency', 'true' if force else 'false')
    return jsonify({'success': True})


@settings_bp.route('/get_base_currency', methods=['GET'])
@login_required
@admin_required
def get_base_currency():
    base_currency_id = Setting.get('base_currency_id')
    return jsonify({
        'success': True,
        'base_currency_id': int(base_currency_id) if base_currency_id else None
    })


@settings_bp.route('/currencies/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_currency_page():
    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        name = request.form.get('name', '').strip()
        symbol = request.form.get('symbol', '').strip()
        decimal_places = int(request.form.get('decimal_places', 2))
        decimal_separator = request.form.get('decimal_separator', '.')
        thousands_separator = request.form.get('thousands_separator', ',')
        is_active = 'is_active' in request.form

        if not code or not name or not symbol:
            flash('Código, nombre y símbolo son obligatorios', 'danger')
            return redirect(url_for('settings.create_currency_page'))

        if Currency.query.filter_by(code=code).first():
            flash('El código de moneda ya existe', 'danger')
            return redirect(url_for('settings.create_currency_page'))

        currency = Currency(
            code=code,
            name=name,
            symbol=symbol,
            decimal_places=decimal_places,
            decimal_separator=decimal_separator,
            thousands_separator=thousands_separator,
            is_active=is_active
        )
        db.session.add(currency)
        db.session.commit()
        flash(f'Moneda {code} creada correctamente', 'success')
        return redirect(url_for('settings.index') + '#currencies')

    return render_template('settings/currency_form.html', title='Nueva moneda', currency=None)


@settings_bp.route('/currencies/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_currency_page(id):
    currency = Currency.query.get_or_404(id)

    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        name = request.form.get('name', '').strip()
        symbol = request.form.get('symbol', '').strip()
        decimal_places = int(request.form.get('decimal_places', 2))
        decimal_separator = request.form.get('decimal_separator', '.')
        thousands_separator = request.form.get('thousands_separator', ',')
        is_active = 'is_active' in request.form

        if not code or not name or not symbol:
            flash('Código, nombre y símbolo son obligatorios', 'danger')
            return redirect(url_for('settings.edit_currency_page', id=id))

        if code != currency.code and Currency.query.filter_by(code=code).first():
            flash('El código de moneda ya existe', 'danger')
            return redirect(url_for('settings.edit_currency_page', id=id))

        currency.code = code
        currency.name = name
        currency.symbol = symbol
        currency.decimal_places = decimal_places
        currency.decimal_separator = decimal_separator
        currency.thousands_separator = thousands_separator
        currency.is_active = is_active
        db.session.commit()
        flash(f'Moneda {code} actualizada correctamente', 'success')
        return redirect(url_for('settings.index') + '#currencies')

    return render_template('settings/currency_form.html', title='Editar moneda', currency=currency)


# ============================================
# 🔥 NUEVA RUTA: ACTUALIZAR TASAS DE CAMBIO
# ============================================
@settings_bp.route('/update_exchange_rates', methods=['POST'])
@login_required
@admin_required
def update_exchange_rates():
    """
    Actualiza todas las tasas de cambio usando forex-python.
    Solo para administradores.
    """
    from app.utils.currency_utils import update_all_exchange_rates, FOREX_AVAILABLE

    if not FOREX_AVAILABLE:
        return jsonify({
            'success': False,
            'error': 'forex-python no está disponible. Instala con: pip install forex-python'
        }), 400

    try:
        update_all_exchange_rates()
        # Guardar fecha de última actualización
        Setting.set('last_rate_update', datetime.now().isoformat())
        return jsonify({
            'success': True,
            'message': 'Tasas de cambio actualizadas correctamente.'
        })
    except Exception as e:
        current_app.logger.error(f"Error actualizando tasas: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@settings_bp.route('/currency_info/<code>')
@login_required
@admin_required
def get_currency_info(code):
    """Obtiene información de una moneda por su código ISO 4217"""
    from app.models.currency import Currency
    currency = Currency.query.filter_by(code=code.upper()).first()
    if currency:
        return jsonify({
            'success': True,
            'name': currency.name,
            'symbol': currency.symbol,
            'decimal_places': currency.decimal_places,
            'decimal_separator': currency.decimal_separator,
            'thousands_separator': currency.thousands_separator
        })
    return jsonify({'success': False, 'error': 'Moneda no encontrada'}), 404