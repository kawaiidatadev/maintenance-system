from app import create_app, db
from werkzeug.security import generate_password_hash
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.user import User
from app.models.areas import Area, AreaResponsible
from app.models.setting import Setting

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
# DATOS DE REGLAS DE NOTIFICACIÓN (TODAS LAS NECESARIAS)
# ============================================
RULES_DATA = [
    # Correctivas
    ('OT asignada', 'Cuando se asigna una orden de trabajo a un técnico', 'work_order_assigned', 1, 0, None, None, None, None, 1, '', None),
    ('OT completada', 'Cuando una orden de trabajo se marca como completada', 'work_order_completed', 1, 0, None, None, None, None, 1, '', None),
    ('OT vencida (7 días sin iniciar)', 'Una orden lleva más de 7 días en estado "asignada" sin iniciarse', 'work_order_overdue', 1, 24, 2, 'supervisor', 7, 'days', 1, '', None),
    ('Equipo crítico con vida útil restante baja', 'Vida restante < 10% de la estimada', 'equipment_life_critical', 1, 168, None, None, 10, 'percent', 1, 'supervisor,admin', None),

    # Preventivas
    ('Mantenimiento preventivo próximo', 'Faltan 5 días para el mantenimiento preventivo programado', 'preventive_due_soon', 1, 24, None, None, 5, 'days', 1, 'tecnico,supervisor', None),
    ('Tarea preventiva próxima a vencer', 'Notifica cuando una tarea preventiva esté por vencer según umbral', 'preventive_due_soon', 1, 24, None, None, 3, 'days', 1, 'tecnico,supervisor', None),
    ('Tarea preventiva vencida', 'Notifica cuando una tarea preventiva ya ha pasado su fecha', 'preventive_overdue', 1, 24, None, None, 0, 'days', 1, 'tecnico,supervisor', None),
    ('Ejecución de preventivo completada', 'Notifica cuando se ejecuta y cierra una orden preventiva', 'preventive_executed', 1, 1, None, None, None, None, 1, 'supervisor,admin', None),
    ('Preventivo reprogramado', 'Notifica cuando se reprograma una tarea preventiva', 'preventive_rescheduled', 1, 1, None, None, None, None, 1, 'tecnico,supervisor', None),

    # Inventario
    ('Stock mínimo alcanzado', 'Notifica cuando el stock actual es menor o igual al stock mínimo', 'inventory_low_stock', 1, 24, None, None, None, None, 1, 'supervisor,admin', None),
    ('Punto de pedido alcanzado', 'Notifica cuando el stock actual es menor o igual al punto de pedido', 'inventory_reorder_point', 1, 24, None, None, None, None, 1, 'supervisor,admin', None),

    # ==========================================================
    # PAROS DE LÍNEA (todas las reglas, incluyendo las que faltaban)
    # ==========================================================
    # 1. Alertas programadas (scheduler)
    ('Paro pendiente sin confirmar', 'Notifica a supervisores cuando un paro lleva X minutos sin confirmar', 'line_stop_pending_timeout', 1, 1, None, None, 30, 'minutes', 1, 'supervisor', None),
    ('Paro confirmado sin resolver', 'Notifica a gerentes cuando un paro confirmado lleva X minutos sin resolver', 'line_stop_confirmed_timeout', 1, 1, None, None, 60, 'minutes', 1, 'manager', None),
    ('Escalación paro pendiente', 'Escala a gerentes cuando un paro pendiente lleva X minutos sin atención', 'line_stop_pending_escalation', 1, 2, None, None, 45, 'minutes', 1, 'manager', None),

    # 2. Eventos en tiempo real (acciones de usuarios)
    ('Paro iniciado', 'Cuando se crea un nuevo paro de línea', 'line_stop_started', 1, 1, None, None, None, None, 1, 'supervisor,manager', None),
    ('Paro creado (líder)', 'Cuando un líder crea un nuevo paro de línea', 'line_stop_created', 1, 1, None, None, None, None, 1, 'supervisor', None),
    ('Paro creado por supervisor', 'Cuando un supervisor crea un paro (auto-confirmado)', 'line_stop_supervisor_created', 1, 1, None, None, None, None, 1, 'manager,supervisor', None),

    # Decisiones del supervisor
    ('Paro confirmado por supervisor', 'Cuando un supervisor confirma un paro como real (notifica a gerentes)', 'line_stop_confirmed', 1, 1, None, None, None, None, 1, 'manager', None),
    ('Paro descartado por supervisor', 'Cuando un supervisor descarta un paro (notifica al líder)', 'line_stop_discarded', 1, 1, None, None, None, None, 1, 'line_leader', None),

    # Decisiones del gerente
    ('Paro confirmado por gerente', 'Cuando un gerente confirma un paro', 'line_stop_manager_confirmed', 1, 1, None, None, None, None, 1, 'supervisor,admin', None),
    ('Paro descartado por gerente', 'Cuando un gerente descarta un paro', 'line_stop_manager_discarded', 1, 1, None, None, None, None, 1, 'supervisor,admin', None),

    # Confirmación oficial (todos los usuarios)
    ('Paro oficialmente confirmado', 'Cuando un gerente confirma oficialmente un paro (notifica a todos)', 'line_stop_official', 1, 1, None, None, None, None, 1, 'all', None),

    # Otros eventos
    ('Paro resuelto', 'Cuando se finaliza un paro de línea', 'line_stop_resolved', 1, 1, None, None, None, None, 1, 'supervisor,manager,admin', None),
    ('Paro cancelado', 'Cuando se cancela un paro pendiente', 'line_stop_cancelled', 1, 1, None, None, None, None, 1, 'supervisor,manager,admin', None),

    # Notificaciones específicas de la UI (no usadas en código pero pueden servir)
    ('Paro confirmado por supervisor (UI)', 'Cuando un supervisor confirma un paro como real (notifica a todos)', 'line_stop_supervisor_confirmed', 1, 1, None, None, None, None, 1, 'all', None),
    ('Paro descartado por supervisor (UI)', 'Cuando un supervisor descarta un paro (notifica a todos)', 'line_stop_supervisor_discarded', 1, 1, None, None, None, None, 1, 'all', None),
]

def seed_settings():
    """Inserta configuraciones generales por defecto si no existen."""
    for key, value in DEFAULT_SETTINGS.items():
        existing = Setting.get(key)
        if existing is None:
            Setting.set(key, value)
            print(f"✅ Configuración '{key}' = '{value}' insertada.")
        else:
            print(f"⚠️ Configuración '{key}' ya existe (valor actual: '{existing}'), no se modificó.")

def seed_notification_rules():
    """Inserta reglas de notificación por defecto si no existen."""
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
            print(f"📌 Regla insertada: {event_type}")
        else:
            # Opcional: actualizar si cambian los valores por defecto (evitamos duplicados)
            pass
    db.session.commit()
    print("✅ Reglas de notificación insertadas/verificadas")

def seed_user_preferences(user_id):
    """Crea preferencias de notificación para un usuario para todas las reglas."""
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
    print(f"✅ Preferencias de notificación creadas para usuario {user_id}")

def seed_areas():
    """Inserta áreas de ejemplo si la tabla está vacía (opcional)."""
    if Area.query.count() == 0:
        prod = Area(name='Producción', is_active=True)
        db.session.add(prod)
        db.session.commit()
        subareas = ['Pruebas', 'Arneses', 'Tarjetas y ensambles', 'SMT', 'Ensambles mecánicos', 'Almacén', 'Mantenimiento']
        for name in subareas:
            area = Area(name=name, parent_id=prod.id, is_active=True)
            db.session.add(area)
        db.session.commit()
        print("✅ Áreas de ejemplo insertadas")
    else:
        print("⚠️ Ya existen áreas, no se insertaron las de ejemplo")

def assign_initial_responsibles():
    """Asigna supervisores/gerentes/líderes de ejemplo (opcional)."""
    admin_user = User.query.filter_by(username='admin').first()
    if admin_user and AreaResponsible.query.count() == 0:
        areas = Area.query.all()
        for area in areas:
            # Asignar al admin como gerente y supervisor de cada área (solo para que exista alguien)
            resp_mgr = AreaResponsible(area_id=area.id, user_id=admin_user.id, position='manager', is_active=True)
            db.session.add(resp_mgr)
            resp_sup = AreaResponsible(area_id=area.id, user_id=admin_user.id, position='supervisor', is_active=True)
            db.session.add(resp_sup)
        db.session.commit()
        print("✅ Responsables de áreas asignados al admin")
    else:
        print("⚠️ No se asignaron responsables (ya existen o admin no encontrado)")

# ============================================
# EJECUCIÓN PRINCIPAL
# ============================================
with app.app_context():
    # 1. Crear tablas (si no existen)
    db.create_all()
    print("✅ Tablas creadas/actualizadas exitosamente")

    # ============================================
    # 1.5 INICIALIZAR LÍMITES DE LICENCIA (NUEVO)
    # ============================================
    from app.services.license_service import LicenseService

    LicenseService.init_default_limits()
    print("✅ Límites de licencia inicializados (versión gratuita)")

    # 2. Insertar configuraciones generales
    seed_settings()

    # 3. Insertar reglas de notificación
    seed_notification_rules()

    # 4. Crear usuario administrador si no existe
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(
            username='admin',
            email='admin@sistema.com',
            password_hash=generate_password_hash('sistemabea'),
            role='admin',
            is_active=True
        )
        db.session.add(admin)
        db.session.commit()
        print("✅ Usuario administrador creado")
    else:
        print("⚠️ Usuario admin ya existe")

    # 5. Crear preferencias de notificación para el admin
    seed_user_preferences(admin.id)

    # 6. (Opcional) Poblar áreas si está vacío
    seed_areas()

    # 7. (Opcional) Asignar responsables al admin
    assign_initial_responsibles()

    print("\n🎉 Inicialización completa. Base de datos lista.")