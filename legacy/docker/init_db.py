from app import create_app, db
from werkzeug.security import generate_password_hash
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.user import User
from app.models.areas import Area, AreaResponsible
from app.models.setting import Setting
import os

app = create_app()

# ============================================
# CONFIGURACIONES GENERALES POR DEFECTO
# ============================================
DEFAULT_SETTINGS = {
    'timezone': 'America/Mexico_City',
    'date_format': '%d/%m/%Y',
    'datetime_format': '%d/%m/%Y %H:%M',
    'company_name': 'Sistema de Mantenimiento',
}

# ============================================
# DATOS DE MONEDAS POR DEFECTO
# ============================================
DEFAULT_CURRENCIES = [
    {
        'code': 'MXN',
        'name': 'Peso Mexicano',
        'symbol': '$',
        'decimal_places': 2,
        'decimal_separator': '.',
        'thousands_separator': ',',
        'is_active': True
    },
    {
        'code': 'USD',
        'name': 'Dolar Estadounidense',
        'symbol': 'US$',
        'decimal_places': 2,
        'decimal_separator': '.',
        'thousands_separator': ',',
        'is_active': True
    },
    {
        'code': 'EUR',
        'name': 'Euro',
        'symbol': '€',
        'decimal_places': 2,
        'decimal_separator': '.',
        'thousands_separator': ',',
        'is_active': True
    },
    {
        'code': 'BTC',
        'name': 'Bitcoin',
        'symbol': '₿',
        'decimal_places': 8,
        'decimal_separator': '.',
        'thousands_separator': ' ',
        'is_active': False
    },
    {
        'code': 'JPY',
        'name': 'Yen Japones',
        'symbol': '¥',
        'decimal_places': 0,
        'decimal_separator': '.',
        'thousands_separator': ',',
        'is_active': False
    },
    {
        'code': 'GBP',
        'name': 'Libra Esterlina',
        'symbol': '£',
        'decimal_places': 2,
        'decimal_separator': '.',
        'thousands_separator': ',',
        'is_active': False
    },
    {
        'code': 'CAD',
        'name': 'Dolar Canadiense',
        'symbol': 'C$',
        'decimal_places': 2,
        'decimal_separator': '.',
        'thousands_separator': ',',
        'is_active': False
    }
]

# ============================================
# DATOS DE REGLAS DE NOTIFICACION (TODAS LAS NECESARIAS)
# ============================================
RULES_DATA = [
    # Correctivas
    ('OT asignada', 'Cuando se asigna una orden de trabajo a un tecnico', 'work_order_assigned', 1, 0, None, None, None, None, 1, '', None),
    ('OT completada', 'Cuando una orden de trabajo se marca como completada', 'work_order_completed', 1, 0, None, None, None, None, 1, '', None),
    ('OT vencida (7 dias sin iniciar)', 'Una orden lleva mas de 7 dias en estado "asignada" sin iniciarse', 'work_order_overdue', 1, 24, 2, 'supervisor', 7, 'days', 1, '', None),
    ('Equipo critico con vida util restante baja', 'Vida restante < 10% de la estimada', 'equipment_life_critical', 1, 168, None, None, 10, 'percent', 1, 'supervisor,admin', None),

    # Preventivas
    ('Mantenimiento preventivo proximo', 'Faltan 5 dias para el mantenimiento preventivo programado', 'preventive_due_soon', 1, 24, None, None, 5, 'days', 1, 'tecnico,supervisor', None),
    ('Tarea preventiva proxima a vencer', 'Notifica cuando una tarea preventiva este por vencer segun umbral', 'preventive_due_soon', 1, 24, None, None, 3, 'days', 1, 'tecnico,supervisor', None),
    ('Tarea preventiva vencida', 'Notifica cuando una tarea preventiva ya ha pasado su fecha', 'preventive_overdue', 1, 24, None, None, 0, 'days', 1, 'tecnico,supervisor', None),
    ('Ejecucion de preventivo completada', 'Notifica cuando se ejecuta y cierra una orden preventiva', 'preventive_executed', 1, 1, None, None, None, None, 1, 'supervisor,admin', None),
    ('Preventivo reprogramado', 'Notifica cuando se reprograma una tarea preventiva', 'preventive_rescheduled', 1, 1, None, None, None, None, 1, 'tecnico,supervisor', None),

    # Inventario
    ('Stock minimo alcanzado', 'Notifica cuando el stock actual es menor o igual al stock minimo', 'inventory_low_stock', 1, 24, None, None, None, None, 1, 'supervisor,admin', None),
    ('Punto de pedido alcanzado', 'Notifica cuando el stock actual es menor o igual al punto de pedido', 'inventory_reorder_point', 1, 24, None, None, None, None, 1, 'supervisor,admin', None),

    # ==========================================================
    # PAROS DE LINEA (todas las reglas)
    # ==========================================================
    # 1. Alertas programadas (scheduler)
    ('Paro pendiente sin confirmar', 'Notifica a supervisores cuando un paro lleva X minutos sin confirmar', 'line_stop_pending_timeout', 1, 1, None, None, 30, 'minutes', 1, 'supervisor', None),
    ('Paro confirmado sin resolver', 'Notifica a gerentes cuando un paro confirmado lleva X minutos sin resolver', 'line_stop_confirmed_timeout', 1, 1, None, None, 60, 'minutes', 1, 'manager', None),
    ('Escalacion paro pendiente', 'Escala a gerentes cuando un paro pendiente lleva X minutos sin atencion', 'line_stop_pending_escalation', 1, 2, None, None, 45, 'minutes', 1, 'manager', None),

    # 2. Eventos en tiempo real (acciones de usuarios)
    ('Paro iniciado', 'Cuando se crea un nuevo paro de linea', 'line_stop_started', 1, 1, None, None, None, None, 1, 'supervisor,manager', None),
    ('Paro creado (lider)', 'Cuando un lider crea un nuevo paro de linea', 'line_stop_created', 1, 1, None, None, None, None, 1, 'supervisor', None),
    ('Paro creado por supervisor', 'Cuando un supervisor crea un paro (auto-confirmado)', 'line_stop_supervisor_created', 1, 1, None, None, None, None, 1, 'manager,supervisor', None),

    # Decisiones del supervisor
    ('Paro confirmado por supervisor', 'Cuando un supervisor confirma un paro como real (notifica a gerentes)', 'line_stop_confirmed', 1, 1, None, None, None, None, 1, 'manager', None),
    ('Paro descartado por supervisor', 'Cuando un supervisor descarta un paro (notifica al lider)', 'line_stop_discarded', 1, 1, None, None, None, None, 1, 'line_leader', None),

    # Decisiones del gerente
    ('Paro confirmado por gerente', 'Cuando un gerente confirma un paro', 'line_stop_manager_confirmed', 1, 1, None, None, None, None, 1, 'supervisor,admin', None),
    ('Paro descartado por gerente', 'Cuando un gerente descarta un paro', 'line_stop_manager_discarded', 1, 1, None, None, None, None, 1, 'supervisor,admin', None),

    # Confirmacion oficial (todos los usuarios)
    ('Paro oficialmente confirmado', 'Cuando un gerente confirma oficialmente un paro (notifica a todos)', 'line_stop_official', 1, 1, None, None, None, None, 1, 'all', None),

    # Otros eventos
    ('Paro resuelto', 'Cuando se finaliza un paro de linea', 'line_stop_resolved', 1, 1, None, None, None, None, 1, 'supervisor,manager,admin', None),
    ('Paro cancelado', 'Cuando se cancela un paro pendiente', 'line_stop_cancelled', 1, 1, None, None, None, None, 1, 'supervisor,manager,admin', None),

    # Notificaciones especificas de la UI
    ('Paro confirmado por supervisor (UI)', 'Cuando un supervisor confirma un paro como real (notifica a todos)', 'line_stop_supervisor_confirmed', 1, 1, None, None, None, None, 1, 'all', None),
    ('Paro descartado por supervisor (UI)', 'Cuando un supervisor descarta un paro (notifica a todos)', 'line_stop_supervisor_discarded', 1, 1, None, None, None, None, 1, 'all', None),
]

# ============================================
# FUNCIONES DE INICIALIZACION
# ============================================

def seed_settings():
    """Inserta configuraciones generales por defecto si no existen."""
    for key, value in DEFAULT_SETTINGS.items():
        existing = Setting.get(key)
        if existing is None:
            Setting.set(key, value)
            print(f"Configuracion '{key}' = '{value}' insertada.")
        else:
            print(f"Configuracion '{key}' ya existe (valor actual: '{existing}'), no se modifico.")

def seed_currencies():
    """Inserta monedas por defecto si no existen."""
    from app.models.currency import Currency
    for curr_data in DEFAULT_CURRENCIES:
        existing = Currency.query.filter_by(code=curr_data['code']).first()
        if not existing:
            currency = Currency(
                code=curr_data['code'],
                name=curr_data['name'],
                symbol=curr_data['symbol'],
                decimal_places=curr_data['decimal_places'],
                decimal_separator=curr_data['decimal_separator'],
                thousands_separator=curr_data['thousands_separator'],
                is_active=curr_data['is_active']
            )
            db.session.add(currency)
            print(f"Moneda insertada: {curr_data['code']} - {curr_data['name']}")
        else:
            print(f"Moneda {curr_data['code']} ya existe, no se modifico")
    db.session.commit()

def seed_base_currency():
    """Configura la moneda base por defecto (MXN) si no existe."""
    base_currency_id = Setting.get('base_currency_id')
    if not base_currency_id:
        from app.models.currency import Currency
        mxn = Currency.query.filter_by(code='MXN', is_active=True).first()
        if mxn:
            Setting.set('base_currency_id', str(mxn.id))
            Setting.set('force_currency', 'true')
            print("Moneda base configurada: MXN (Peso Mexicano) y FORZAR activado")
        else:
            any_currency = Currency.query.filter_by(is_active=True).first()
            if any_currency:
                Setting.set('base_currency_id', str(any_currency.id))
                Setting.set('force_currency', 'true')
                print(f"Moneda base configurada: {any_currency.code} y FORZAR activado")

def seed_notification_rules():
    """Inserta reglas de notificacion por defecto si no existen."""
    for name, description, event_type, is_active, throttling_hours, escalation_hours, escalation_target_role, threshold_value, threshold_unit, is_customizable, target_roles, recipient_config in RULES_DATA:
        existing = NotificationRule.query.filter_by(event_type=event_type).first()
        if not existing:
            rule = NotificationRule(
                name=name,
                description=description,
                event_type=event_type,
                is_active=is_active,
                throttling_hours=throttling_hours,
                escalation_hours=escalation_hours,
                escalation_target_role=escalation_target_role,
                threshold_value=threshold_value,
                threshold_unit=threshold_unit,
                is_customizable=is_customizable,
                target_roles=target_roles,
                recipient_config=recipient_config
            )
            db.session.add(rule)
            print(f"Regla insertada: {event_type}")
    db.session.commit()
    print("Reglas de notificacion insertadas/verificadas")

def seed_user_preferences(user_id):
    """Crea preferencias de notificacion para un usuario para todas las reglas."""
    rules = NotificationRule.query.all()
    for rule in rules:
        pref = UserNotificationPreference.query.filter_by(user_id=user_id, rule_id=rule.id).first()
        if not pref:
            pref = UserNotificationPreference(
                user_id=user_id,
                rule_id=rule.id,
                is_enabled=True,
                channel_in_app=True,
                channel_email=True
            )
            db.session.add(pref)
    db.session.commit()
    print(f"Preferencias de notificacion creadas para usuario {user_id}")

def seed_areas():
    """Inserta areas de ejemplo si la tabla esta vacia (opcional)."""
    if Area.query.count() == 0:
        prod = Area(name='Produccion', is_active=True)
        db.session.add(prod)
        db.session.commit()
        subareas = ['Pruebas', 'Arneses', 'Tarjetas y ensambles', 'SMT', 'Ensambles mecanicos', 'Almacen', 'Mantenimiento']
        for name in subareas:
            area = Area(name=name, parent_id=prod.id, is_active=True)
            db.session.add(area)
        db.session.commit()
        print("Areas de ejemplo insertadas")
    else:
        print("Ya existen areas, no se insertaron las de ejemplo")

def assign_initial_responsibles(admin_user):
    """Asigna supervisores/gerentes/lideres de ejemplo (opcional)."""
    if admin_user and AreaResponsible.query.count() == 0:
        areas = Area.query.all()
        for area in areas:
            resp_mgr = AreaResponsible(area_id=area.id, user_id=admin_user.id, position='manager', is_active=True)
            db.session.add(resp_mgr)
            resp_sup = AreaResponsible(area_id=area.id, user_id=admin_user.id, position='supervisor', is_active=True)
            db.session.add(resp_sup)
        db.session.commit()
        print("Responsables de areas asignados al admin")
    else:
        print("No se asignaron responsables (ya existen o admin no encontrado)")

# ============================================
# EJECUCION PRINCIPAL
# ============================================
with app.app_context():
    # 1. Crear tablas (si no existen)
    db.create_all()
    print("Tablas creadas/actualizadas exitosamente")

    # ============================================================
    # REGISTRAR TIPOS DE PDF (debe ir despues de db.create_all)
    # ============================================================
    try:
        from app.services.pdf_registry import register_pdf_types
        register_pdf_types()
        print("Tipos de PDF registrados correctamente")
    except Exception as e:
        print(f"Error al registrar tipos de PDF (no critico): {e}")

    # 2. Inicializar limites de licencia
    from app.services.license_service import LicenseService
    LicenseService.init_default_limits()
    print("Limites de licencia inicializados (version gratuita)")

    # 3. Insertar configuraciones generales
    seed_settings()

    # 4. Insertar monedas por defecto
    seed_currencies()

    # 5. Configurar moneda base por defecto
    seed_base_currency()

    # 6. Insertar reglas de notificacion
    seed_notification_rules()

    # ============================================
    # 7. CREAR USUARIO ADMINISTRADOR SOLO SI NO HAY NINGUN USUARIO
    # ============================================
    # Verificar si hay usuarios en el sistema
    if User.query.count() == 0:
        admin_username = os.environ.get('ADMIN_USER', 'admin')
        admin_password = os.environ.get('ADMIN_PASS', 'sistemamtto')
        admin_email = os.environ.get('ADMIN_EMAIL', 'admin@sistemamtto.com')

        admin = User(
            username=admin_username,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
            role='admin',
            is_active=True
        )
        db.session.add(admin)
        db.session.commit()
        print(f"Usuario administrador '{admin_username}' creado (primera instalacion).")

        # 8. Crear preferencias de notificacion para el admin
        seed_user_preferences(admin.id)

        # 9. Asignar responsables al admin
        assign_initial_responsibles(admin)
    else:
        print("Ya existen usuarios en el sistema. No se crea/modifica ningun administrador.")

    # 10. Poblar areas si esta vacio (esto se hace siempre, independientemente del admin)
    seed_areas()

    print("\nInicializacion completa. Base de datos lista.")