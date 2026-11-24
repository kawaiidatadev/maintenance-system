"""Menú lateral jerárquico: segmento → sección → subsección, filtrado por permisos."""
from dataclasses import dataclass, field

from flask import request, url_for
from werkzeug.routing import BuildError


@dataclass
class Item:
    label: str
    icon: str = ''
    endpoint: str = ''
    args: dict = field(default_factory=dict)
    module: str = ''
    action: str = 'ver'
    children: list = field(default_factory=list)
    roles: tuple = ()      # restricción adicional por rol base (opcional)
    badge: str = ''        # nombre de variable de contexto para un contador


def I(label, icon='', endpoint='', module='', action='ver', children=None, roles=(), badge='', **args):
    return Item(label, icon, endpoint, args, module, action, children or [], roles, badge)


MENU = [
    ('operacion', 'Operación', 'fa-industry', [
        I('Tablero', 'fa-home', 'dashboard.index', 'dashboard'),
        I('Incidencias', 'fa-exclamation-triangle', module='incidents', children=[
            I('Abiertas', 'fa-inbox', 'incidents.index', 'incidents'),
            I('Reportar incidencia', 'fa-bullhorn', 'incidents.create', 'incidents', 'crear'),
            I('Mis reportes', 'fa-user', 'incidents.index', 'incidents', mine='1', status='all'),
            I('Historial completo', 'fa-history', 'incidents.index', 'incidents', status='all'),
        ]),
        I('Paros de línea', 'fa-stop-circle', module='line_stops', children=[
            I('Paros', 'fa-list', 'line_stops.list_stops', 'line_stops'),
            I('Alertas personalizadas', 'fa-bell', 'line_stops.alerts_list', 'line_stops', 'configurar'),
            I('Configuración del módulo', 'fa-sliders-h', module='line_stops', action='configurar', children=[
                I('Miembros y roles del módulo', 'fa-user-tag', 'line_stops.members', 'line_stops', 'configurar'),
                I('Áreas y responsables', 'fa-sitemap', 'admin.areas', 'line_stops', 'configurar'),
            ]),
        ]),
        I('Minutas', 'fa-comments', module='minutes', children=[
            I('Todas las minutas', 'fa-list', 'minutes.list_minutes', 'minutes'),
            I('Mis minutas', 'fa-user', 'minutes.my_minutes', 'minutes'),
            I('Mis pendientes', 'fa-clock', 'minutes.pending_minutes', 'minutes', badge='minutes_pending_tasks'),
            I('Nueva minuta', 'fa-plus', 'minutes.create', 'minutes', 'crear'),
            I('Eliminadas', 'fa-trash-alt', 'minutes.deleted_minutes', 'minutes', 'eliminar'),
        ]),
    ]),
    ('mantenimiento', 'Mantenimiento', 'fa-tools', [
        I('Órdenes de trabajo', 'fa-clipboard-list', module='work_orders', children=[
            I('Todas las órdenes', 'fa-list', 'work_orders.list_orders', 'work_orders'),
            I('Nueva orden correctiva', 'fa-plus', 'work_orders.create_order', 'work_orders', 'crear'),
        ]),
        I('Preventivos', 'fa-calendar-check', module='preventive', children=[
            I('Calendario y planificador', 'fa-calendar-alt', 'preventive.calendar', 'preventive'),
            I('Actividades por equipo', 'fa-tasks', 'preventive.dashboard', 'preventive'),
            I('Programación', 'fa-stream', 'preventive.tasks', 'preventive'),
            I('Planeación', 'fa-drafting-compass', module='preventive', action='crear', children=[
                I('Grupos y reprogramación', 'fa-layer-group', 'preventive.groups_list', 'preventive', 'crear'),
                I('Nuevo grupo', 'fa-plus', 'preventive.group_create', 'preventive', 'crear'),
                I('Actividades estándar', 'fa-book', 'preventive.catalog', 'preventive', 'crear'),
            ]),
        ]),
        I('Mantenimiento autónomo', 'fa-broom', module='autonomous', children=[
            I('Pendientes', 'fa-clock', 'autonomous.pending', 'autonomous'),
            I('Historial', 'fa-history', 'autonomous.history', 'autonomous'),
            I('Gestionar actividades', 'fa-cog', 'autonomous.activities', 'autonomous', 'crear'),
            I('Nueva actividad', 'fa-plus', 'autonomous.activity_create', 'autonomous', 'crear'),
        ]),
        I('Servicios externos', 'fa-truck', 'external_services.list_services', 'external_services'),
        I('Gestión integral', 'fa-sitemap', module='metodo', children=[
            I('Mapa del proceso', 'fa-map-signs', 'metodo.index', 'metodo'),
            I('Diagramas de decisión', 'fa-project-diagram', 'metodo.trees', 'metodo'),
            I('Tablero de prioridades', 'fa-sort-amount-down', 'metodo.priorities', 'metodo'),
            I('Ventanas de mantenimiento', 'fa-calendar-week', 'metodo.windows', 'metodo'),
            I('Análisis de fallos', 'fa-microscope', 'metodo.analyses', 'metodo'),
            I('Ayuda al diagnóstico', 'fa-stethoscope', 'metodo.diagnostics', 'metodo'),
            I('Indicadores (KPI)', 'fa-tachometer-alt', 'metodo.kpis', 'metodo'),
        ]),
        I('Flujos de proceso', 'fa-project-diagram', 'processes.index', 'processes'),
        I('Aprobaciones', 'fa-check-double', module='workflows', children=[
            I('Mi bandeja de aprobación', 'fa-inbox', 'workflows.inbox', 'workflows'),
            I('Documentos en flujo', 'fa-stream', 'workflows.documents', 'workflows'),
            I('Estrategias de liberación', 'fa-sitemap', 'workflows.definitions', 'workflows', 'configurar'),
        ]),
    ]),
    ('activos', 'Activos e inventario', 'fa-boxes', [
        I('Equipos', 'fa-microchip', module='equipment', children=[
            I('Gestión de equipos', 'fa-list', 'equipment.list_equipment', 'equipment'),
            I('Árbol por sistema', 'fa-sitemap', 'equipment.tree_view', 'equipment'),
            I('Criticidad', 'fa-chart-line', 'criticality.index', 'equipment'),
            I('Códigos QR', 'fa-qrcode', module='equipment', children=[
                I('Escanear QR', 'fa-camera', 'qr.scan', 'equipment'),
                I('Etiquetas y llave de ejecución', 'fa-print', 'qr.labels', 'equipment', 'exportar',
                  roles=('admin', 'supervisor')),
                I('Bitácora de escaneos', 'fa-history', 'qr.scans', 'equipment', roles=('admin', 'supervisor')),
            ]),
        ]),
        I('Inventario', 'fa-boxes', module='spare_parts', children=[
            I('Existencias', 'fa-eye', 'spare_parts.inventory', 'spare_parts'),
            I('Nueva refacción', 'fa-plus', 'spare_parts.create', 'spare_parts', 'crear'),
            I('Movimientos', 'fa-exchange-alt', module='spare_parts', children=[
                I('Registrar movimiento', 'fa-arrow-right', 'spare_parts.add_movement', 'spare_parts', 'crear', part_id=0),
                I('Historial', 'fa-history', 'spare_parts.movements_list', 'spare_parts'),
                I('Transferencias', 'fa-random', 'spare_parts.transfer', 'spare_parts', 'editar'),
            ]),
            I('Consumibles', 'fa-oil-can', module='spare_parts', children=[
                I('Resumen', 'fa-list', 'consumables.index', 'spare_parts'),
                I('Importar desde Excel', 'fa-file-excel', 'consumables.import_items', 'spare_parts', 'crear'),
                I('Vincular a actividades', 'fa-link', 'spare_parts.assign_activity', 'spare_parts', 'editar'),
            ]),
            I('Ubicaciones', 'fa-warehouse', module='spare_parts', children=[
                I('Mapa de ubicaciones', 'fa-sitemap', 'spare_parts.location_map', 'spare_parts'),
                I('Administrar ubicaciones', 'fa-cog', 'spare_parts.locations_admin', 'spare_parts', 'configurar'),
            ]),
            I('Ayuda', 'fa-question-circle', 'spare_parts.help', 'spare_parts'),
        ]),
        I('Herramientas', 'fa-wrench', module='tools', children=[
            I('Catálogo', 'fa-th', 'tools.index', 'tools'),
            I('Mis préstamos', 'fa-hand-holding', 'tools.my_loans', 'tools'),
            I('Nueva herramienta', 'fa-plus', 'tools.create', 'tools', 'crear'),
        ]),
        I('Documentación', 'fa-archive', module='documents', children=[
            I('Archivo', 'fa-folder-open', 'documents.index', 'documents'),
            I('Archivar documento', 'fa-file-upload', 'documents.create', 'documents', 'crear'),
            I('Carga masiva', 'fa-upload', 'documents.bulk_upload', 'documents', 'crear'),
            I('Planes de mantenimiento', 'fa-calendar-check', 'documents.index', 'documents', section='plans'),
        ]),
    ]),
    ('seguridad', 'Seguridad industrial', 'fa-hard-hat', [
        I('Bloqueo / etiquetado', 'fa-lock', module='safety', children=[
            I('Procedimientos', 'fa-list-ol', 'safety.procedures', 'safety'),
            I('Bloqueos activos', 'fa-lock', 'safety.lockouts', 'safety', status='applied'),
            I('Registro histórico', 'fa-history', 'safety.lockouts', 'safety'),
            I('Nuevo procedimiento', 'fa-plus', 'safety.procedure_create', 'safety', 'crear'),
        ]),
    ]),
    ('analisis', 'Análisis y reportes', 'fa-chart-line', [
        I('Reportes informativos (Excel)', 'fa-file-excel', 'informes.index', 'informes'),
        I('Confiabilidad (RAM)', 'fa-heartbeat', 'ram_dashboard.index', 'ram'),
        I('Reportes PDF de órdenes', 'fa-file-pdf', 'reports.index', 'reports'),
        I('Consumo de materiales', 'fa-chart-bar', 'consumables.report', 'spare_parts'),
        I('Roadmap', 'fa-road', 'roadmap.index', 'roadmap', roles=('admin', 'supervisor')),
    ]),
    ('sistema', 'Sistema', 'fa-cogs', [
        I('Centro de configuración', 'fa-sliders-h', module='settings', children=[
            I('Inicio', 'fa-th-large', 'config.index', 'settings'),
            I('Usuarios', 'fa-users', 'config.users', 'settings', 'configurar'),
            I('Perfiles y permisos', 'fa-id-badge', 'config.profiles', 'settings', 'configurar'),
            I('Correo electrónico', 'fa-envelope-open-text', 'config.email_test', 'settings'),
            I('Configuración PDF', 'fa-file-pdf', module='reports', action='ver', roles=('admin',), children=[
                I('Todos los documentos', 'fa-th-list', 'reports.pdf_documents', 'reports', roles=('admin',)),
                I('Orden de trabajo (correctivo)', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='work_order'),
                I('Orden de trabajo preventivo', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='preventive_work_order'),
                I('Minuta', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='minute_report'),
                I('Paro de línea', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='line_stop_report'),
                I('Servicio externo', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='external_service_report'),
                I('Incidencia', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='incident_report'),
                I('Bloqueo LOTO', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='lockout_report'),
                I('Plan de mantenimiento', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='maintenance_plan'),
                I('Análisis de fallo', 'fa-file-pdf', 'reports.config', 'reports', roles=('admin',), template_key='failure_analysis'),
            ]),
            I('Tasas de cambio', 'fa-exchange-alt', 'config.exchange_rates', 'settings'),
            I('Entornos y bases de datos', 'fa-database', 'environments.index', 'settings', 'configurar'),
            I('Respaldos', 'fa-history', 'config.backups', 'settings', 'configurar'),
            I('Bitácora de auditoría', 'fa-clipboard-check', 'config.audit', 'settings', 'configurar'),
        ]),
        I('Notificaciones', 'fa-bell', 'notifications.index', 'notifications'),
        I('Mi perfil', 'fa-user-circle', 'admin.profile'),
    ]),
]


def _visible(item, user, can):
    if item.roles and user.role not in item.roles:
        return False
    if item.module and not can(user, item.module, item.action):
        return False
    return True


def _build(items, user, can, path):
    result = []
    for item in items:
        if not _visible(item, user, can):
            continue
        url = None
        if item.endpoint:
            try:
                url = url_for(item.endpoint, **item.args)
            except BuildError:
                continue
        children = _build(item.children, user, can, path)
        if item.children and not children and not url:
            continue
        active = bool(url) and (url.split('?')[0] == path or (len(url) > 1 and path.startswith(url.split('?')[0] + '/')))
        result.append({'label': item.label, 'icon': item.icon, 'url': url, 'children': children,
                       'badge': item.badge, 'active': active or any(c['active'] or c['open'] for c in children),
                       'open': any(c['active'] or c['open'] for c in children)})
    return result


def build_menu(user, can):
    if not user or not user.is_authenticated:
        return []
    path = request.path
    menu = []
    for key, label, icon, items in MENU:
        children = _build(items, user, can, path)
        if children:
            menu.append({'key': key, 'label': label, 'icon': icon, 'children': children,
                         'open': any(c['active'] or c['open'] for c in children)})
    return menu
