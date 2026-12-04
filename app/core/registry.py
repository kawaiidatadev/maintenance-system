"""Registro central de módulos de SAMI.

Cada módulo declara sus blueprints (lógica separada por paquete), las acciones que admite
y los permisos por defecto de cada perfil base. A partir de aquí se construyen la matriz de
permisos, el control de acceso por petición y el menú de navegación.
"""
from dataclasses import dataclass, field

ACTIONS = {
    'ver': 'Ver',
    'crear': 'Crear',
    'editar': 'Editar / ejecutar',
    'eliminar': 'Eliminar',
    'aprobar': 'Aprobar / cerrar',
    'exportar': 'Exportar / imprimir',
    'configurar': 'Configurar',
}


@dataclass
class Module:
    key: str
    name: str
    icon: str
    segment: str
    blueprints: tuple = ()
    actions: tuple = ('ver', 'crear', 'editar', 'eliminar', 'aprobar', 'exportar', 'configurar')
    description: str = ''
    endpoints: tuple = ()  # endpoints sueltos que pertenecen al módulo


SEGMENTS = {
    'operacion': ('Operación', 'fa-industry'),
    'mantenimiento': ('Mantenimiento', 'fa-tools'),
    'activos': ('Activos e inventario', 'fa-boxes'),
    'seguridad': ('Seguridad industrial', 'fa-hard-hat'),
    'analisis': ('Análisis y reportes', 'fa-chart-line'),
    'sistema': ('Sistema', 'fa-cogs'),
}

MODULES = [
    Module('dashboard', 'Tablero', 'fa-home', 'operacion', ('dashboard', 'tableros'), ('ver',), 'Indicadores generales'),
    Module('incidents', 'Incidencias', 'fa-exclamation-triangle', 'operacion', ('incidents',),
           description='Reporte de anomalías y conversión a OT'),
    Module('line_stops', 'Paros de línea', 'fa-stop-circle', 'operacion', ('line_stops',),
           description='Paros, escalamiento, áreas y responsables',
           endpoints=('admin.areas', 'admin.create_area', 'admin.view_area', 'admin.edit_area',
                      'admin.toggle_area', 'admin.delete_area', 'admin.area_responsibles',
                      'admin.add_area_responsible', 'admin.remove_area_responsible')),
    Module('minutes', 'Minutas', 'fa-comments', 'operacion', ('minutes',), description='Juntas y tareas'),
    Module('work_orders', 'Órdenes de trabajo', 'fa-clipboard-list', 'mantenimiento', ('work_orders', 'attachments'),
           description='Correctivos: creación, asignación, ejecución y cierre'),
    Module('preventive', 'Preventivos', 'fa-calendar-check', 'mantenimiento', ('preventive',),
           description='Grupos, programas por equipo, checklist y calendario'),
    Module('autonomous', 'Mantenimiento autónomo', 'fa-broom', 'mantenimiento', ('autonomous',)),
    Module('external_services', 'Servicios externos', 'fa-truck', 'mantenimiento', ('external_services',)),
    Module('implantacion', 'Guía de implantación', 'fa-route', 'operacion', ('implantacion',), ('ver', 'crear', 'editar'),
           'Ruta paso a paso, auditoría y punto de partida'),
    Module('metodo', 'Gestión integral (método)', 'fa-sitemap', 'mantenimiento', ('metodo',),
           ('ver', 'crear', 'editar', 'eliminar', 'aprobar', 'exportar'),
           'Diagramas de decisión: criticidad, prioridades, fallos, repuestos, ventanas e indicadores'),
    Module('processes', 'Flujos de proceso', 'fa-project-diagram', 'mantenimiento', ('processes',), ('ver',),
           'Guías interactivas paso a paso'),
    Module('workflows', 'Aprobaciones (flujos de trabajo)', 'fa-check-double', 'mantenimiento', ('workflows',),
           ('ver', 'aprobar', 'configurar'), 'Liberación y aprobaciones por niveles, estatus tipo SAP'),
    Module('equipment', 'Equipos', 'fa-microchip', 'activos', ('equipment', 'criticality', 'qr', 'assets'),
           description='Equipos, criticidad y códigos QR'),
    Module('spare_parts', 'Inventario', 'fa-boxes', 'activos', ('spare_parts', 'consumables'),
           description='Refacciones, consumibles, movimientos y ubicaciones'),
    Module('tools', 'Herramientas', 'fa-wrench', 'activos', ('tools',)),
    Module('purchasing', 'Compras y proveedores', 'fa-truck-field', 'activos', ('compras',),
           ('ver', 'crear', 'editar', 'eliminar', 'aprobar', 'exportar', 'configurar'),
           'Proveedores, órdenes de compra ligeras, presupuesto e intercambio con el ERP'),
    Module('measurements', 'Mediciones', 'fa-ruler-combined', 'mantenimiento', ('mediciones',),
           ('ver', 'crear', 'editar', 'eliminar', 'exportar', 'configurar'),
           'Muestreos con límites (Cp/Cpk), tiempo operativo mensual y lecturas de horómetro'),
    Module('training', 'Capacitación', 'fa-graduation-cap', 'sistema', ('capacitacion',),
           ('ver', 'crear', 'editar', 'exportar'), 'Cursos, sesiones, asistencia, evaluación y vigencia de la formación'),
    Module('personnel', 'Personal y nómina', 'fa-people-group', 'sistema', ('personal',),
           ('ver', 'crear', 'editar', 'exportar'), 'Costo por hora del personal para la mano de obra de las órdenes'),
    Module('documents', 'Documentación', 'fa-archive', 'activos', ('documents',)),
    Module('ppe', 'Equipo de protección personal', 'fa-helmet-safety', 'seguridad', ('epp',),
           ('ver', 'crear', 'editar', 'eliminar', 'exportar'), 'Catálogo de EPP, dónde se exige y entregas al personal'),
    Module('safety', 'Seguridad LOTO', 'fa-lock', 'seguridad', ('safety',),
           description='Procedimientos de bloqueo y evidencias'),
    Module('reports', 'Reportes PDF', 'fa-file-pdf', 'analisis', ('reports',)),
    Module('informes', 'Reportes informativos', 'fa-file-excel', 'analisis', ('informes',), ('ver', 'exportar'),
           'Consultas en Excel de sólo lectura (costos, órdenes, preventivos, inventario…)'),
    Module('reliability', 'Análisis RCM / FMEA', 'fa-diagram-project', 'analisis', ('reliability',),
           ('ver', 'crear', 'editar', 'eliminar', 'aprobar', 'exportar'),
           'Funciones, fallas funcionales, modos de falla, riesgo y tareas propuestas por equipo y componente'),
    Module('ram', 'Confiabilidad (RAM)', 'fa-heartbeat', 'analisis', ('ram_dashboard',), ('ver', 'exportar')),
    Module('roadmap', 'Roadmap', 'fa-road', 'analisis', ('roadmap',)),
    Module('notifications', 'Notificaciones', 'fa-bell', 'sistema', ('notifications',), ('ver', 'editar', 'configurar')),
    Module('settings', 'Configuración', 'fa-sliders-h', 'sistema', ('settings', 'admin', 'config', 'environments'),
           ('ver', 'editar', 'configurar'), 'Centro de configuración, usuarios, perfiles y datos'),
]

MODULE_BY_KEY = {m.key: m for m in MODULES}

# Endpoints accesibles para cualquier usuario autenticado (perfil propio, preferencias, QR de presencia)
PUBLIC_ENDPOINTS = {
    'static', 'auth.login', 'auth.logout', 'auth.devices', 'auth.assume', 'root', 'admin.profile', 'notifications.index',
    'notifications.preferences', 'qr.landing', 'qr.scan', 'qr.verify', 'qr.equipment_hub',
    'dashboard.index', 'config.access_denied', 'config.sync', 'config.help_center', 'config.connections_status',
}

ALL = ('ver', 'crear', 'editar', 'eliminar', 'aprobar', 'exportar', 'configurar')
OPERATE = ('ver', 'crear', 'editar', 'exportar')
READ = ('ver', 'exportar')

# Permisos por defecto de los perfiles base (equivalentes a los roles históricos)
DEFAULT_PROFILES = {
    'admin': ('Administrador', 'Acceso total', {m.key: ALL for m in MODULES}),
    'supervisor': ('Supervisor de mantenimiento', 'Gestiona órdenes, preventivos, inventario y seguridad', {
        **{m.key: ('ver', 'crear', 'editar', 'eliminar', 'aprobar', 'exportar') for m in MODULES},
        'settings': ('ver',), 'notifications': ('ver', 'editar'), 'roadmap': ('ver', 'crear', 'editar'),
        'personnel': ('ver', 'exportar'),
    }),
    'manager': ('Gerente', 'Consulta global y aprobación de paros', {
        **{m.key: READ for m in MODULES},
        'line_stops': ('ver', 'crear', 'editar', 'aprobar', 'exportar'), 'incidents': ('ver', 'crear', 'aprobar'),
        'notifications': ('ver', 'editar'), 'settings': (),
    }),
    'line_leader': ('Líder de línea', 'Reporta paros e incidencias', {
        'dashboard': ('ver',), 'incidents': OPERATE, 'line_stops': OPERATE, 'minutes': OPERATE,
        'autonomous': OPERATE, 'processes': ('ver',), 'equipment': READ, 'documents': READ, 'metodo': ('ver',),
        'notifications': ('ver', 'editar'), 'safety': READ, 'work_orders': ('ver', 'crear'), 'measurements': ('ver', 'crear'),
        'training': ('ver',), 'ppe': ('ver',),
    }),
    'tecnico': ('Técnico', 'Ejecuta órdenes y preventivos', {
        'dashboard': ('ver',), 'incidents': OPERATE, 'work_orders': OPERATE, 'preventive': OPERATE,
        'autonomous': OPERATE, 'external_services': READ, 'processes': ('ver',), 'equipment': READ,
        'metodo': ('ver', 'crear', 'editar'), 'reliability': ('ver', 'crear', 'editar'),
        'spare_parts': OPERATE, 'tools': OPERATE, 'documents': OPERATE, 'safety': OPERATE + ('aprobar',),
        'minutes': OPERATE, 'line_stops': OPERATE, 'reports': READ, 'ram': READ,
        'notifications': ('ver', 'editar'), 'measurements': OPERATE, 'purchasing': ('ver', 'crear'), 'ppe': ('ver',),
        'training': ('ver',),
    }),
    'viewer': ('Visualizador', 'Sólo consulta', {
        **{m.key: READ for m in MODULES}, 'settings': (), 'roadmap': (), 'personnel': (),
    }),
}

# Inferencia de la acción a partir del nombre del endpoint (peticiones que modifican datos)
_ACTION_HINTS = (
    ('eliminar', ('delete', 'remove', 'retire', 'archive', 'unlink', 'hard_delete', 'purge')),
    ('aprobar', ('convert', 'close', 'confirm', 'approve', 'status', 'finalize', 'discard', 'official',
                 'from_work_order', 'release', 'reschedule')),
    ('configurar', ('settings', 'config', 'permission', 'profile_perm', 'ldap', 'backup', 'reset', 'restore')),
    ('crear', ('create', 'new', 'add', 'import', 'upload', 'bulk', 'copy', 'generate')),
    ('exportar', ('export', 'download', 'pdf', 'labels', 'print', '.ics')),
)


def module_for_endpoint(endpoint):
    if not endpoint:
        return None
    for module in MODULES:
        if endpoint in module.endpoints:
            return module
    blueprint = endpoint.split('.', 1)[0] if '.' in endpoint else None
    for module in MODULES:
        if blueprint in module.blueprints:
            return module
    return None


def action_for_request(endpoint, method):
    name = (endpoint or '').split('.', 1)[-1].lower()
    if method in ('GET', 'HEAD', 'OPTIONS'):
        if any(h in name for h in ('export', 'download', 'pdf', 'labels', 'ics')):
            return 'exportar'
        return 'ver'
    for action, hints in _ACTION_HINTS:
        if any(h in name for h in hints):
            return action
    return 'editar'
