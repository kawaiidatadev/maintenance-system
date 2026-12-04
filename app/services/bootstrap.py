"""Inicialización de la base de datos de SAMI.

* ``ensure_schema()``  crea las tablas faltantes (idempotente, no altera tablas existentes).
* ``initialize()``     siembra configuración, monedas, reglas, áreas, el administrador
                       inicial y el roadmap. Idempotente: puede ejecutarse en cada arranque.
"""
from datetime import date, datetime

from app import db

# Reglas de notificación de los módulos nuevos del roadmap
# (name, description, event_type, is_active, freq_h, esc_level, esc_role, threshold, unit, email, roles, extra)
NEW_RULES = [
    ('Paro escalado por tiempo (por puesto)', 'Avisa a las personas de un puesto cuando un paro sigue abierto el '
     'tiempo configurado para ese puesto (Paros de línea › Puestos y causas)', 'line_stop_position_escalation',
     1, 24, None, None, None, None, 1, None, None),
    ('Incidencia reportada', 'Cuando cualquier usuario reporta una incidencia', 'incident_created',
     1, 1, None, None, None, None, 1, 'supervisor,admin', None),
    ('Incidencia convertida a OT', 'Cuando una incidencia se convierte en orden de trabajo', 'incident_converted',
     1, 1, None, None, None, None, 1, 'tecnico,supervisor', None),
    ('Bloqueo LOTO abierto', 'Cuando un técnico aplica candados/etiquetas antes de intervenir un equipo',
     'safety_lockout_applied', 1, 1, None, None, None, None, 0, 'supervisor', None),
]


# ---------------------------------------------------------------------------
# Roadmap 2026 (fuente: tabla roadmap_tasks del respaldo del 05/08/2026)
# Estado actualizado tras la implementación de noviembre 2026.
# ---------------------------------------------------------------------------
_DONE = ('Completado', 100)
_OPS = 'Funcionalidad lista en el sistema; falta la carga/actividad física en planta.'

ROADMAP = [
    {
        'title': 'Reprogramación de mantenimientos por grupo', 'category': 'General', 'priority': 'Alta',
        'start': '2026-08-10', 'due': '2026-09-15', 'state': _DONE,
        'description': 'Ejecución y programación independiente por equipo manteniendo la agrupación; '
                       'reprogramación individual y masiva con histórico y notificaciones.',
        'notes': 'Módulo: Preventivos › Administrar actividades › Reprogramar. Decisión documentada en docs/decisiones/agrupacion-preventivos.md',
        'children': [
            ('Análisis de estrategia de agrupación', 'Alta', '2026-08-10', '2026-08-20', _DONE,
             'Se mantiene el grupo como plantilla (actividades, frecuencia, responsables) y cada equipo tiene su propio programa.'),
            ('Desarrollo de interfaz de reprogramación', 'Alta', '2026-08-21', '2026-09-05', _DONE,
             'Reprogramación individual, masiva (fecha fija o desplazamiento en días) y notificaciones.'),
            ('Pruebas en equipos críticos', 'Media', '2026-09-06', '2026-09-15', _DONE,
             'Cubierto por pruebas automáticas (tests/test_roadmap_modules.py). Validar en planta con equipos críticos reales.'),
        ],
    },
    {
        'title': 'Registro y gestión de consumibles en actividades', 'category': 'Inventario', 'priority': 'Alta',
        'start': '2026-08-06', 'due': '2026-10-31', 'state': ('En progreso', 80),
        'description': 'Alta masiva de consumibles, vínculo a actividades, descuento automático y reportes de consumo.',
        'notes': 'Módulo: Inventario › Consumibles. ' + _OPS,
        'children': [
            ('Alta de consumibles en sistema', 'Alta', '2026-08-06', '2026-08-31', ('En progreso', 50),
             'Importación masiva desde Excel disponible (Inventario › Consumibles › Importar). ' + _OPS),
            ('Clasificación y orden físico de consumibles', 'Media', '2026-09-01', '2026-09-30', ('Pendiente', 0),
             'Actividad física en almacén. El sistema soporta ubicaciones y etiquetas con código de barras/QR.'),
            ('Vinculación de consumibles a actividades', 'Alta', '2026-10-01', '2026-10-31', _DONE,
             'Cantidades por actividad, descuento automático al ejecutar y reporte de consumo por actividad/periodo.'),
        ],
    },
    {
        'title': 'Implementación de QR por equipo (llave de ejecución)', 'category': 'QR', 'priority': 'Alta',
        'start': '2026-08-15', 'due': '2026-11-30', 'state': ('En progreso', 85),
        'description': 'QR único con token por equipo; escanear el QR es requisito para ejecutar actividades.',
        'notes': 'Módulo: Equipos › Códigos QR. ' + _OPS,
        'children': [
            ('Generación de códigos QR', 'Alta', '2026-08-15', '2026-09-15', _DONE,
             'Token de autenticación por equipo, regenerable; hoja de etiquetas en PDF.'),
            ('Impresión y colocación de QR', 'Media', '2026-09-16', '2026-10-31', ('Pendiente', 0),
             'Imprimir la hoja de etiquetas (PDF) en material durable y colocarla en cada equipo.'),
            ('Desarrollo de app de escaneo', 'Alta', '2026-11-01', '2026-11-30', _DONE,
             'Escaneo con la cámara nativa del teléfono o desde el escáner web; registro auditable de escaneos.'),
        ],
    },
    {
        'title': 'Archivo digital de documentación de mantenimiento', 'category': 'Documentación', 'priority': 'Alta',
        'start': '2026-08-20', 'due': '2026-12-15', 'state': ('En progreso', 85),
        'description': 'Archivo tipo "locker" con secciones, versionado, buscador y planes de mantenimiento automáticos.',
        'notes': 'Módulo: Documentación. ' + _OPS,
        'children': [
            ('Diseño de estructura de archivo', 'Alta', '2026-08-20', '2026-09-20', _DONE,
             'Secciones: Equipos, Procedimientos, Planes, Normas, Seguridad, Manuales, Otros. Metadatos y etiquetas.'),
            ('Migración de documentación existente', 'Media', '2026-09-21', '2026-11-15', ('En progreso', 30),
             'Carga masiva disponible. ' + _OPS),
            ('Generación automática de planes de mantenimiento', 'Media', '2026-11-16', '2026-12-15', _DONE,
             'Plan PDF por equipo generado desde grupos, actividades, refacciones, herramientas y seguridad; se versiona en el archivo.'),
        ],
    },
    {
        'title': 'Integración de procedimientos de seguridad OSHA', 'category': 'Seguridad', 'priority': 'Alta',
        'start': '2026-08-10', 'due': '2026-10-15', 'state': ('En progreso', 90),
        'description': 'Checklist LOTO obligatorio con evidencia fotográfica antes y después de intervenir.',
        'notes': 'Módulo: Seguridad (LOTO). ' + _OPS,
        'children': [
            ('Digitalización del procedimiento OSHA', 'Alta', '2026-08-10', '2026-08-25', ('En progreso', 50),
             'El sistema incluye una plantilla LOTO (29 CFR 1910.147). Cargar el procedimiento propio de la planta.'),
            ('Asociación OSHA a actividades', 'Alta', '2026-08-26', '2026-09-20', _DONE,
             'Procedimientos asignables a grupos preventivos, actividades y órdenes correctivas.'),
            ('Implementación de evidencias fotográficas', 'Alta', '2026-09-21', '2026-10-15', _DONE,
             'Fotos obligatorias de bloqueo (antes) y retiro (después); evidencias adicionales opcionales.'),
        ],
    },
    {
        'title': 'Gestión y asignación de herramientas', 'category': 'Herramientas', 'priority': 'Media',
        'start': '2026-09-01', 'due': '2026-12-31', 'state': ('En progreso', 80),
        'description': 'Catálogo con fotos, vínculo a actividades, confirmación de disponibilidad y registro de uso.',
        'notes': 'Módulo: Inventario › Herramientas. ' + _OPS,
        'children': [
            ('Diseño del catálogo de herramientas', 'Media', '2026-09-01', '2026-09-30', _DONE,
             'Campos: código, nombre, descripción, categoría, foto, ubicación, estado y cantidad.'),
            ('Alta de herramientas existentes', 'Media', '2026-10-01', '2026-11-30', ('Pendiente', 0), _OPS),
            ('Vinculación herramientas-actividades', 'Media', '2026-12-01', '2026-12-31', _DONE,
             'Se muestran al ejecutar la actividad; el técnico confirma disponibilidad y queda registro de uso.'),
        ],
    },
    {
        'title': 'Sistema de incidencias y conversión a OT', 'category': 'Incidencias', 'priority': 'Alta',
        'start': '2026-08-20', 'due': '2026-11-30', 'state': _DONE,
        'description': 'Reporte rápido, priorización, conversión incidencia ↔ OT con historial completo.',
        'notes': 'Módulo: Mantenimiento › Incidencias.',
        'children': [
            ('Diseño de flujo de incidencias', 'Alta', '2026-08-20', '2026-09-20', _DONE,
             'Nueva → En revisión → Convertida a OT / Cerrada / Descartada.'),
            ('Desarrollo de interfaz de incidencias', 'Alta', '2026-09-21', '2026-10-31', _DONE,
             'Reporte móvil con foto, listado con filtros y detalle con historial.'),
            ('Conversión incidencia ↔ OT', 'Alta', '2026-11-01', '2026-11-30', _DONE,
             'Conversión a OT (admin/supervisor) y regreso de OT no iniciada a incidencia, con trazabilidad.'),
        ],
    },
]


def _d(value):
    return datetime.strptime(value, '%Y-%m-%d').date() if value else None


def ensure_schema():
    """Importa todos los modelos y crea las tablas que falten."""
    import app.models  # noqa: F401
    import app.models.areas  # noqa: F401
    import app.models.setting  # noqa: F401
    import app.models.preventive_schedule  # noqa: F401
    import app.models.preventive_activity  # noqa: F401
    import app.models.frequency_group  # noqa: F401
    import app.models.group_document  # noqa: F401
    import app.models.pdf_template  # noqa: F401
    import app.models.pdf_template_config  # noqa: F401
    import app.models.report_template  # noqa: F401
    import app.models.user_email_override  # noqa: F401
    import app.roadmap.models  # noqa: F401
    import app.blueprints.spare_parts.models  # noqa: F401
    import app.blueprints.line_stops.models  # noqa: F401
    import app.blueprints.autonomous.models  # noqa: F401
    import app.blueprints.external_services.models  # noqa: F401
    import app.blueprints.incidents.models  # noqa: F401
    import app.blueprints.tools.models  # noqa: F401
    import app.blueprints.safety.models  # noqa: F401
    import app.blueprints.documents.models  # noqa: F401
    import app.blueprints.qr.models  # noqa: F401
    import app.blueprints.consumables.models  # noqa: F401
    import app.core.models  # noqa: F401
    import app.core.catalogs  # noqa: F401
    import app.core.states  # noqa: F401
    import app.blueprints.assets.models  # noqa: F401
    import app.blueprints.reliability.models  # noqa: F401
    import app.blueprints.preventive.plan_versions  # noqa: F401
    import app.blueprints.spare_parts.reservations  # noqa: F401
    try:
        import app.blueprints.line_stops.membership  # noqa: F401
    except ImportError:
        pass
    try:
        import app.blueprints.workflows.models  # noqa: F401
    except ImportError:
        pass
    db.create_all()
    from app.core.schema_migrations import ensure_columns
    ensure_columns()


def seed_new_rules():
    from app.models.notification_rule import NotificationRule
    columns = ['name', 'description', 'event_type', 'is_active', 'throttling_hours',
               'escalation_hours', 'escalation_target_role', 'threshold_value', 'threshold_unit',
               'is_customizable', 'target_roles', 'recipient_config']
    for row in NEW_RULES:
        data = dict(zip(columns, row))
        if NotificationRule.query.filter_by(event_type=data['event_type']).first():
            continue
        rule = NotificationRule()
        for key, value in data.items():
            if hasattr(rule, key):
                setattr(rule, key, value)
        db.session.add(rule)
    db.session.commit()


def seed_roadmap(owner_id=None, force=False):
    """Carga el roadmap si la tabla está vacía (o force=True reemplaza estados)."""
    from app.roadmap.models import RoadmapTask
    if RoadmapTask.query.count() and not force:
        return 0
    created = 0
    for epic in ROADMAP:
        status, progress = epic['state']
        parent = RoadmapTask.query.filter_by(title=epic['title'], parent_id=None).first()
        if not parent:
            parent = RoadmapTask(title=epic['title'], created_by=owner_id)
            db.session.add(parent)
            created += 1
        parent.description = epic['description']
        parent.category = epic['category']
        parent.priority = epic['priority']
        parent.status, parent.progress = status, progress
        parent.responsible = 'Admin'
        parent.start_date, parent.due_date = _d(epic['start']), _d(epic['due'])
        parent.completion_date = date.today() if status == 'Completado' else None
        parent.notes = epic['notes']
        db.session.flush()
        for title, priority, start, due, (c_status, c_progress), notes in epic['children']:
            child = RoadmapTask.query.filter_by(title=title, parent_id=parent.id).first()
            if not child:
                child = RoadmapTask(title=title, parent_id=parent.id, created_by=owner_id)
                db.session.add(child)
                created += 1
            child.category = epic['category']
            child.priority = priority
            child.status, child.progress = c_status, c_progress
            child.responsible = 'Admin'
            child.start_date, child.due_date = _d(start), _d(due)
            child.completion_date = date.today() if c_status == 'Completado' else None
            child.notes = notes
            child.description = child.description or notes
    db.session.commit()
    return created


def create_admin(username, password, email=None):
    """Sólo pruebas/desarrollo. En una instalación real no hay usuarios hasta que alguien entra por LDAP."""
    from werkzeug.security import generate_password_hash
    from app.models.user import User
    from app.services import seed_data
    if User.query.count():
        return None
    admin = User(username=username, email=email or f'{username}@sami.local',
                 password_hash=generate_password_hash(password), role='admin', is_active=True)
    db.session.add(admin)
    db.session.commit()
    seed_data.seed_user_preferences(admin.id)
    seed_data.assign_initial_responsibles(admin)
    return admin


def ensure_base_catalogs():
    """Base recién creada (p. ej. al abrir Pruebas o Capacitación por primera vez): carga los catálogos mínimos que
    el instalador sí carga en Producción (monedas, moneda base, ajustes, reglas de aviso y límites). Sólo actúa si
    no hay ninguna moneda, así que en una base con datos no cambia nada. Devuelve True si sembró."""
    from app.models.currency import Currency
    if Currency.query.first() is not None:
        return False
    from app.services import seed_data
    from app.services.license_service import LicenseService
    LicenseService.init_default_limits()
    seed_data.seed_settings()
    seed_data.seed_currencies()
    seed_data.seed_base_currency()
    seed_data.seed_notification_rules()
    db.session.commit()
    return True


def initialize(admin_user=None, admin_pass=None, admin_email=None, with_roadmap=True, examples=True):
    """Siembra completa e idempotente. ``examples=False``: sin zonas de ejemplo ni roadmap (instalación nueva)."""
    from app.services import seed_data
    from app.services.license_service import LicenseService
    from app.models.user import User

    ensure_schema()
    try:
        from app.services.pdf_registry import register_pdf_types
        register_pdf_types()
    except Exception as exc:  # no crítico
        print(f'Aviso: tipos de PDF no registrados: {exc}')
    LicenseService.init_default_limits()
    seed_data.seed_settings()
    seed_data.seed_currencies()
    seed_data.seed_base_currency()
    seed_data.seed_notification_rules()
    seed_new_rules()
    from app.services.units import seed_units
    seed_units()
    if examples:
        seed_data.seed_areas()

    from app.core.access import assign_profile, seed_profiles
    seed_profiles()
    admin = None
    if admin_user and admin_pass:
        admin = create_admin(admin_user, admin_pass, admin_email)
        if admin:
            from app.core.models import Profile
            assign_profile(admin, Profile.query.filter_by(key='admin').first())
            db.session.commit()

    from app.blueprints.safety.services import seed_default_procedure
    seed_default_procedure()

    if with_roadmap and examples:
        owner = admin or User.query.filter_by(role='admin').order_by(User.id).first()
        seed_roadmap(owner.id if owner else None)
    return admin
