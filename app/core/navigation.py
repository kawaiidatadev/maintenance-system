"""Menú lateral jerárquico: segmento → sección → subsección, filtrado por permisos."""
from dataclasses import dataclass, field

from flask import request, url_for
from werkzeug.routing import BuildError

from app.core.help import AREAS, menu_help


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


# Áreas de trabajo, como en un sistema de mantenimiento clásico: lo que hago hoy, las órdenes, el preventivo, los
# equipos, lo que se mide, el almacén, el personal, los indicadores y la configuración. La barra lateral sólo muestra
# el área activa. Las claves internas ('ejecutar', 'planificar', 'mejorar') se conservan aunque cambie la etiqueta.
MENU = [
    ('inicio', 'Inicio', 'fa-house', [
        I('Tablero', 'fa-gauge-high', 'dashboard.index', 'dashboard'),
        I('Tableros por nivel', 'fa-chart-line', module='dashboard', children=[
            I('Dirección', 'fa-chart-line', 'tableros.direction', 'metodo'),
            I('Supervisión', 'fa-clipboard-list', 'tableros.supervision', 'work_orders'),
            I('Tablero del técnico', 'fa-helmet-safety', 'tableros.technician', 'dashboard'),
            I('Capacidad del personal', 'fa-people-carry-box', 'tableros.capacity', 'work_orders'),
            I('Catálogo de indicadores', 'fa-book', 'tableros.catalog', 'dashboard'),
        ]),
        I('Notificaciones', 'fa-bell', 'notifications.index', 'notifications'),
        I('Guía y método', 'fa-route', module='dashboard', children=[
            I('Guía de implantación', 'fa-route', 'implantacion.index', 'implantacion'),
            I('Auditoría y punto de partida', 'fa-clipboard-list', 'implantacion.audit', 'implantacion'),
            I('Mapa del ciclo', 'fa-map-signs', 'metodo.index', 'metodo'),
            I('Diagramas de decisión', 'fa-project-diagram', 'metodo.trees', 'metodo'),
            I('Flujos paso a paso', 'fa-shoe-prints', 'processes.index', 'processes'),
            I('Flujo de documentos (buscar por código)', 'fa-sitemap', 'processes.documents_search', 'processes'),
            I('Preventivo vs correctivo', 'fa-chart-column', 'processes.type_costs', 'processes'),
        ]),
        I('Mi perfil', 'fa-user-circle', 'admin.profile'),
        I('Otros equipos y celular', 'fa-mobile-screen', 'auth.devices'),
        I('Glosario y ayuda', 'fa-book-open', 'config.help_center', 'dashboard'),
    ]),
    ('trabajo', 'Mi trabajo', 'fa-circle-play', [
        I('Por hacer hoy', 'fa-circle-play', 'tableros.today', 'dashboard'),
        I('Mi capacitación', 'fa-graduation-cap', 'capacitacion.mine', 'training'),
        I('Preventivos por ejecutar', 'fa-play', 'preventive.tasks', 'preventive'),
        I('Autónomo pendiente', 'fa-broom', 'autonomous.pending', 'autonomous'),
        I('Reportar una falla', 'fa-bullhorn', 'incidents.create', 'incidents', 'crear'),
        I('Escanear QR', 'fa-camera', 'qr.scan', 'equipment'),
        I('Mis préstamos de herramienta', 'fa-hand-holding', 'tools.my_loans', 'tools'),
        I('Mis pendientes de minutas', 'fa-clock', 'minutes.pending_minutes', 'minutes', badge='minutes_pending_tasks'),
    ]),
    ('ejecutar', 'Órdenes', 'fa-clipboard-list', [
        I('1 · Avisos', 'fa-bullhorn', module='incidents', children=[
            I('Por atender', 'fa-inbox', 'incidents.index', 'incidents'),
            I('Mis reportes', 'fa-user', 'incidents.index', 'incidents', mine='1', status='all'),
            I('Historial', 'fa-history', 'incidents.index', 'incidents', status='all'),
        ]),
        I('2 · Prioridades', 'fa-sort-amount-down', module='metodo', children=[
            I('Tablero de prioridades', 'fa-table-columns', 'metodo.priorities', 'metodo'),
            I('Asignar con el diagrama', 'fa-project-diagram', 'metodo.diagram', 'metodo', key='prioridad'),
        ]),
        I('3 · Órdenes de trabajo', 'fa-clipboard-list', module='work_orders', children=[
            I('Todas las órdenes', 'fa-list', 'work_orders.list_orders', 'work_orders'),
            I('Nueva orden', 'fa-plus', 'work_orders.create_order', 'work_orders', 'crear'),
            I('¿En qué paso está?', 'fa-route', 'metodo.diagram', 'metodo', key='flujo_ot'),
            I('Aprobaciones', 'fa-check-double', 'workflows.inbox', 'workflows'),
            I('Documentos en flujo', 'fa-stream', 'workflows.documents', 'workflows'),
        ]),
        I('4 · Trabajo seguro', 'fa-lock', module='safety', children=[
            I('Bloqueos activos', 'fa-lock', 'safety.lockouts', 'safety', status='applied'),
            I('Procedimientos', 'fa-list-ol', 'safety.procedures', 'safety'),
            I('Nuevo procedimiento', 'fa-plus', 'safety.procedure_create', 'safety', 'crear'),
            I('Histórico', 'fa-history', 'safety.lockouts', 'safety'),
        ]),
        I('Paros de línea', 'fa-stop-circle', module='line_stops', children=[
            I('Paros', 'fa-list', 'line_stops.list_stops', 'line_stops'),
            I('Alertas', 'fa-bell', 'line_stops.list_alerts', 'line_stops', 'configurar'),
            I('Miembros y puestos', 'fa-user-tag', 'line_stops.members', 'line_stops', 'configurar'),
            I('Puestos y causas', 'fa-sitemap', 'line_stops.config', 'line_stops', 'configurar'),
        ]),
        I('Servicios externos', 'fa-truck', 'external_services.list_services', 'external_services'),
        I('Minutas', 'fa-comments', module='minutes', children=[
            I('Todas', 'fa-list', 'minutes.list_minutes', 'minutes'),
            I('Mis minutas', 'fa-user', 'minutes.my_minutes', 'minutes'),
            I('Nueva', 'fa-plus', 'minutes.create', 'minutes', 'crear'),
            I('Eliminadas', 'fa-trash-alt', 'minutes.deleted_minutes', 'minutes', 'eliminar'),
        ]),
    ]),
    ('planificar', 'Preventivo', 'fa-calendar-check', [
        I('Cómo funciona el preventivo', 'fa-route', 'preventive.how_it_works', 'preventive'),
        I('Calendario', 'fa-calendar-alt', 'preventive.calendar', 'preventive'),
        I('Programa por gama', 'fa-tasks', 'preventive.dashboard', 'preventive'),
        I('Plan de mantenimiento', 'fa-drafting-compass', module='preventive', action='crear', children=[
            I('1 · Tareas estándar', 'fa-book', 'preventive.catalog', 'preventive', 'crear'),
            I('2 · Gamas de mantenimiento', 'fa-layer-group', 'preventive.groups_list', 'preventive', 'crear'),
            I('Mapa estructural de gamas', 'fa-diagram-project', 'preventive.structure_map', 'preventive'),
            I('Nueva gama', 'fa-plus', 'preventive.group_create', 'preventive', 'crear'),
            I('Planes archivados', 'fa-file-lines', 'documents.index', 'documents', section='plans'),
        ]),
        I('Ventanas de mantenimiento', 'fa-calendar-week', 'metodo.windows', 'metodo'),
        I('Mantenimiento autónomo', 'fa-broom', module='autonomous', children=[
            I('Historial', 'fa-history', 'autonomous.history', 'autonomous'),
            I('Actividades', 'fa-cog', 'autonomous.activities', 'autonomous', 'crear'),
        ]),
    ]),
    ('activos', 'Equipos', 'fa-microchip', [
        I('Jerarquía de la planta', 'fa-sitemap', 'assets.hierarchy', 'equipment'),
        I('Zonas y ubicaciones técnicas', 'fa-diagram-project', 'assets.area_map', 'equipment'),
        I('Catálogo de datos técnicos', 'fa-list-check', 'assets.tech_specs', 'equipment'),
        I('Lista de equipos', 'fa-list', 'equipment.list_equipment', 'equipment'),
        I('Árbol por sistema', 'fa-diagram-project', 'equipment.tree_view', 'equipment'),
        I('Sistemas', 'fa-diagram-project', 'equipment.systems', 'equipment'),
        I('Carga masiva (Excel)', 'fa-file-excel', 'carga.index', 'equipment'),
        I('Análisis del equipo', 'fa-scale-balanced', module='equipment', children=[
            I('Criticidad y modelo (diagrama)', 'fa-project-diagram', 'metodo.diagram', 'metodo', key='analisis_equipo'),
            I('Resumen de criticidad', 'fa-chart-line', 'criticality.index', 'equipment'),
            I('Estrategia por modo de fallo', 'fa-shield-alt', 'metodo.diagram', 'metodo', key='estrategia_fallo'),
        ]),
        I('Códigos QR', 'fa-qrcode', module='equipment', children=[
            I('Etiquetas y llave de ejecución', 'fa-print', 'qr.labels', 'equipment', 'exportar', roles=('admin', 'supervisor')),
            I('Bitácora de escaneos', 'fa-history', 'qr.scans', 'equipment', roles=('admin', 'supervisor')),
        ]),
        I('Documentación', 'fa-archive', module='documents', children=[
            I('Archivo', 'fa-folder-open', 'documents.index', 'documents'),
            I('Archivar documento', 'fa-file-upload', 'documents.create', 'documents', 'crear'),
            I('Carga masiva', 'fa-upload', 'documents.bulk_upload', 'documents', 'crear'),
        ]),
    ]),
    ('mediciones', 'Mediciones', 'fa-ruler-combined', [
        I('Resumen de mediciones', 'fa-ruler-combined', 'mediciones.index', 'measurements'),
        I('Muestreos con límites', 'fa-chart-area', 'mediciones.sampling', 'measurements'),
        I('Nuevo muestreo', 'fa-plus', 'mediciones.plan_create', 'measurements', 'crear'),
        I('Variables de proceso', 'fa-temperature-half', 'mediciones.variables', 'measurements'),
        I('Tiempo operativo mensual', 'fa-business-time', 'mediciones.operating', 'measurements'),
        I('Lecturas de horómetro', 'fa-gauge', 'mediciones.readings', 'measurements'),
        I('Unidades de medida', 'fa-ruler', 'config.units', 'settings'),
    ]),
    ('almacen', 'Almacén', 'fa-boxes-stacked', [
        I('Existencias', 'fa-boxes', 'spare_parts.inventory', 'spare_parts'),
        I('Clasificar repuesto (diagrama)', 'fa-project-diagram', 'metodo.diagram', 'metodo', key='repuesto'),
        I('Nueva refacción', 'fa-plus', 'spare_parts.create', 'spare_parts', 'crear'),
        I('Reservas y faltantes', 'fa-truck-ramp-box', 'spare_parts.shortages', 'spare_parts'),
        I('Kits de refacciones', 'fa-toolbox', 'spare_parts.kits', 'spare_parts'),
        I('Conteo físico', 'fa-clipboard-check', 'spare_parts.inventory_count', 'spare_parts', 'editar'),
        I('Compras', 'fa-truck-field', module='purchasing', children=[
            I('Órdenes de compra', 'fa-file-invoice', 'compras.orders', 'purchasing'),
            I('Nueva orden de compra', 'fa-plus', 'compras.order_create', 'purchasing', 'crear'),
            I('Proveedores', 'fa-truck-field', 'compras.suppliers', 'purchasing'),
            I('Integración con ERP', 'fa-right-left', 'compras.erp', 'purchasing'),
        ]),
        I('Movimientos', 'fa-exchange-alt', module='spare_parts', children=[
            I('Registrar movimiento', 'fa-arrow-right', 'spare_parts.add_movement', 'spare_parts', 'crear', part_id=0),
            I('Historial', 'fa-history', 'spare_parts.movements_list', 'spare_parts'),
            I('Transferencias', 'fa-random', 'spare_parts.transfer', 'spare_parts', 'editar'),
        ]),
        I('Consumibles', 'fa-oil-can', module='spare_parts', children=[
            I('Resumen', 'fa-list', 'consumables.index', 'spare_parts'),
            I('Consumo de materiales', 'fa-chart-bar', 'consumables.report', 'spare_parts'),
            I('Importar desde Excel', 'fa-file-excel', 'consumables.import_items', 'spare_parts', 'crear'),
            I('Vincular a actividades', 'fa-link', 'spare_parts.assign_activity', 'spare_parts', 'editar'),
        ]),
        I('Ubicaciones', 'fa-warehouse', module='spare_parts', children=[
            I('Mapa de ubicaciones', 'fa-sitemap', 'spare_parts.location_map', 'spare_parts'),
            I('Administrar', 'fa-cog', 'spare_parts.locations_admin', 'spare_parts', 'configurar'),
        ]),
        I('Equipo de protección personal', 'fa-helmet-safety', 'epp.index', 'ppe'),
        I('Herramientas', 'fa-wrench', module='tools', children=[
            I('Catálogo', 'fa-th', 'tools.index', 'tools'),
            I('Nueva herramienta', 'fa-plus', 'tools.create', 'tools', 'crear'),
        ]),
    ]),
    ('personal', 'Personal', 'fa-people-group', [
        I('Costos y nómina', 'fa-sack-dollar', 'personal.index', 'personnel'),
        I('Capacitación', 'fa-graduation-cap', 'capacitacion.index', 'training', 'crear'),
        I('Agregar persona o sueldo', 'fa-user-plus', 'personal.rate_create', 'personnel', 'crear'),
        I('Usuarios', 'fa-users', 'config.users', 'settings', 'configurar'),
        I('Perfiles y permisos', 'fa-id-badge', 'config.profiles', 'settings', 'configurar'),
        I('Zonas y responsables', 'fa-map-location-dot', 'admin.areas', 'line_stops', 'configurar'),
        I('Entrega de pendientes', 'fa-right-left', 'config.handover', 'settings', 'configurar', roles=('admin',)),
        I('Sucesión de administradores', 'fa-people-arrows', 'config.succession', 'settings', 'configurar', roles=('admin',)),
    ]),
    ('mejorar', 'Indicadores', 'fa-chart-line', [
        I('Indicadores', 'fa-tachometer-alt', 'metodo.kpis', 'metodo'),
        I('Presupuesto contra real', 'fa-scale-balanced', 'compras.budget', 'purchasing'),
        I('Confiabilidad', 'fa-heartbeat', 'ram_dashboard.index', 'ram'),
        I('Análisis de fallos', 'fa-microscope', 'metodo.analyses', 'metodo'),
        I('Análisis RCM / FMEA', 'fa-diagram-project', 'reliability.index', 'reliability'),
        I('Causa del fallo (diagrama)', 'fa-project-diagram', 'metodo.diagram', 'metodo', key='causa_fallo'),
        I('¿Requiere análisis? (diagrama)', 'fa-project-diagram', 'metodo.diagram', 'metodo', key='necesidad_analisis'),
        I('Ayuda al diagnóstico', 'fa-stethoscope', 'metodo.diagnostics', 'metodo'),
        I('Reportes', 'fa-file-lines', module='informes', children=[
            I('Reportes en Excel', 'fa-file-excel', 'informes.index', 'informes'),
            I('Órdenes en PDF', 'fa-file-pdf', 'reports.index', 'reports'),
        ]),
        I('Roadmap', 'fa-road', 'roadmap.index', 'roadmap', roles=('admin', 'supervisor')),
    ]),
    ('administrar', 'Configuración', 'fa-gear', [
        I('Personalización', 'fa-palette', 'config.branding', 'settings', 'configurar'),
        I('Documentos PDF', 'fa-file-pdf', 'reports.pdf_documents', 'reports', roles=('admin',)),
        I('Correo electrónico', 'fa-envelope-open-text', 'config.email_test', 'settings'),
        I('Notificaciones y avisos', 'fa-bell', 'settings.index', 'settings', 'configurar', roles=('admin',)),
        I('Reglas de aprobación', 'fa-stamp', 'workflows.definitions', 'workflows', 'configurar'),
        I('Monedas y tasas de cambio', 'fa-coins', 'config.exchange_rates', 'settings'),
        I('Datos y seguridad', 'fa-shield-halved', module='settings', action='configurar', children=[
            I('Respaldos', 'fa-history', 'config.backups', 'settings', 'configurar'),
            I('Conexiones e infraestructura', 'fa-network-wired', 'config.connections', 'settings'),
            I('Punto cero', 'fa-power-off', 'config.zero_point', 'settings', 'configurar', roles=('admin',)),
            I('Conexión y pendientes', 'fa-plug', 'config.sync', 'settings', 'configurar'),
            I('Estados y etiquetas', 'fa-tags', 'config.tags', 'settings'),
            I('Listas de valores', 'fa-list-check', 'config.catalog_lists', 'settings'),
            I('Asistente de IA', 'fa-robot', 'config.assistant', 'settings'),
            I('Entornos', 'fa-database', 'environments.index', 'settings', 'configurar'),
            I('Bitácora de auditoría', 'fa-clipboard-check', 'config.audit', 'settings', 'configurar'),
        ]),
        I('Todas las configuraciones', 'fa-sliders-h', 'config.index', 'settings'),
    ]),
]

# Área a la que pertenece cada módulo cuando la pantalla no está en el menú
BLUEPRINT_AREA = {
    'dashboard': 'inicio', 'tableros': 'inicio', 'implantacion': 'inicio', 'notifications': 'inicio', 'equipment': 'activos', 'criticality': 'activos',
    'qr': 'activos', 'documents': 'activos', 'preventive': 'planificar', 'mediciones': 'mediciones', 'personal': 'personal', 'autonomous': 'planificar', 'incidents': 'ejecutar',
    'work_orders': 'ejecutar', 'attachments': 'ejecutar', 'workflows': 'ejecutar', 'safety': 'ejecutar', 'line_stops': 'ejecutar',
    'external_services': 'ejecutar', 'minutes': 'ejecutar', 'spare_parts': 'almacen', 'consumables': 'almacen', 'tools': 'almacen',
    'metodo': 'mejorar', 'ram_dashboard': 'mejorar', 'informes': 'mejorar', 'processes': 'inicio', 'roadmap': 'mejorar',
    'assets': 'activos', 'carga': 'activos', 'sencillo': 'inicio', 'reliability': 'mejorar', 'config': 'administrar', 'settings': 'administrar', 'environments': 'administrar', 'admin': 'administrar', 'reports': 'administrar',
}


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
        score = _match(url, path)
        best = max([score] + [c['score'] for c in children])
        result.append({'label': item.label, 'icon': item.icon, 'url': url, 'children': children,
                       'badge': item.badge, 'help': menu_help(item.endpoint, item.label), 'score': best, 'own': score})
    return result


def _match(url, path):
    """Qué tan bien corresponde un enlace del menú a la pantalla actual (0 = nada)."""
    if not url:
        return 0
    base, _, query = url.partition('?')
    if base == path:
        if query:
            from urllib.parse import parse_qsl
            return len(base) * 10 + 5 if all(request.args.get(k) == v for k, v in parse_qsl(query)) else 0
        return len(base) * 10 + 2
    return len(base) * 10 if len(base) > 1 and path.startswith(base.rstrip('/') + '/') else 0


def _flag(items, best):
    for item in items:
        item['open'] = any(c['score'] == best for c in item['children']) and best > 0
        item['active'] = best > 0 and item['own'] == best
        _flag(item['children'], best)


def _first_url(items):
    for item in items:
        url = item['url'] or _first_url(item['children'])
        if url:
            return url
    return None


def build_menu(user, can):
    if not user or not user.is_authenticated:
        return []
    path = request.path
    menu = []
    for key, label, icon, items in MENU:
        children = _build(items, user, can, path)
        if children:
            menu.append({'key': key, 'label': label, 'icon': icon, 'children': children, 'help': AREAS[key], 'url': _first_url(children),
                         'score': max(c['score'] for c in children)})
    best = max([m['score'] for m in menu] or [0])
    current = next((m['key'] for m in menu if best > 0 and m['score'] == best), None)
    if current is None:
        current = BLUEPRINT_AREA.get((request.endpoint or '').split('.')[0])
    if current not in {m['key'] for m in menu} and menu:
        current = menu[0]['key']
    for m in menu:
        m['open'] = m['key'] == current
        _flag(m['children'], best if m['open'] else 0)
    return menu


def iter_items(items=None):
    """(etiqueta, endpoint) de todas las opciones del menú que abren una pantalla sin parámetros (para el asistente)."""
    for item in MENU if items is None else items:
        if isinstance(item, tuple):          # área de trabajo: (clave, etiqueta, icono, opciones)
            yield from iter_items(item[-1])
            continue
        if item.endpoint and not item.args:
            yield item.label, item.endpoint
        if item.children:
            yield from iter_items(item.children)
