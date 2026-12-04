"""Esquema declarativo del Centro de configuración.

Segmento → sección → campos. Cada campo se guarda en la tabla ``settings`` con su clave.
``cfg(clave)`` devuelve el valor ya convertido a su tipo (o el valor por defecto).
"""
from dataclasses import dataclass, field


@dataclass
class Field:
    key: str
    label: str
    type: str = 'text'          # text | int | bool | select | textarea | color | password
    default: object = ''
    help: str = ''
    choices: tuple = ()         # ((valor, etiqueta), …) para select
    min: int = None
    max: int = None
    show_if: str = ''           # «clave=valor[,valor]»: el campo sólo se muestra si otro ajuste tiene ese valor
    doc_url: str = ''           # documentación oficial (dónde obtener la clave, modelos)


@dataclass
class Section:
    key: str
    title: str
    icon: str
    description: str = ''
    fields: list = field(default_factory=list)
    link: str = ''              # endpoint de una pantalla dedicada (en lugar de / además de campos)
    danger: bool = False


TIMEZONES = (('America/Mexico_City', 'Ciudad de México'), ('America/Monterrey', 'Monterrey'),
             ('America/Tijuana', 'Tijuana'), ('America/Cancun', 'Cancún'), ('America/Bogota', 'Bogotá'),
             ('America/Lima', 'Lima'), ('America/Santiago', 'Santiago'), ('America/New_York', 'Nueva York'),
             ('Europe/Madrid', 'Madrid'), ('UTC', 'UTC'))
PRIORITIES = (('low', 'Baja'), ('medium', 'Media'), ('high', 'Alta'), ('critical', 'Crítica'))

SEGMENTS = [
    ('general', 'General', 'fa-building', [
        Section('empresa', 'Empresa', 'fa-industry', 'Datos que aparecen en pantallas, correos y PDF', [
            Field('company_name', 'Nombre de la empresa', default='Sistema de Mantenimiento'),
            Field('company.plant', 'Planta / sitio', default=''),
            Field('company.address', 'Dirección', default=''),
            Field('company.phone', 'Teléfono', default=''),
            Field('company.maintenance_email', 'Correo del área de mantenimiento', default=''),
        ], link='config.branding'),
        Section('regional', 'Regional', 'fa-globe-americas', 'Zona horaria y formatos', [
            Field('timezone', 'Zona horaria', 'select', 'America/Mexico_City', choices=TIMEZONES),
            Field('date_format', 'Formato de fecha', 'select', '%d/%m/%Y',
                  choices=(('%d/%m/%Y', '31/12/2026'), ('%Y-%m-%d', '2026-12-31'), ('%d-%b-%Y', '31-Dic-2026'))),
            Field('datetime_format', 'Formato de fecha y hora', 'select', '%d/%m/%Y %H:%M',
                  choices=(('%d/%m/%Y %H:%M', '31/12/2026 14:30'), ('%Y-%m-%d %H:%M', '2026-12-31 14:30'),
                           ('%d/%m/%Y %I:%M %p', '31/12/2026 02:30 PM'))),
            Field('calendar.week_start', 'La semana inicia en', 'select', '1', choices=(('1', 'Lunes'), ('0', 'Domingo'))),
        ]),
        Section('tasas', 'Monedas y tasas de cambio', 'fa-coins',
                'Moneda base, monedas activas, actualización automática y captura manual por fecha', [
            Field('money.tax_rate', 'IVA para servicios externos y órdenes de compra (%)', 'int', 16, min=0, max=40,
                  help='Se desglosa en los PDF de servicios externos y órdenes de compra. 0 = sin desglose de IVA.'),
            Field('money.words_in_tables', 'Mostrar la cantidad en letra también dentro de las tablas', 'bool', True,
                  help='En fichas y totales siempre se muestra; en tablas largas puede apagarse (queda al pasar el ratón).'),
        ], link='config.exchange_rates'),
        Section('apariencia', 'Apariencia', 'fa-palette', 'Aspecto de la interfaz', [
            Field('ui.primary_color', 'Color principal', 'color', '#1f4e78'),
            Field('ui.sidebar_collapsed', 'Menú lateral contraído por defecto', 'bool', False),
            Field('ui.show_process_tips', 'Mostrar ayudas de flujo en las pantallas', 'bool', True),
        ]),
        Section('asistente', 'Asistente de IA', 'fa-robot',
                'Burbuja de chat, proveedor de IA (opcional) y conexión MCP con Claude', [
            Field('ai.chat_enabled', 'Mostrar la burbuja del asistente en todas las pantallas', 'bool', True),
            Field('ai.provider', 'Inteligencia artificial', 'select', 'local', choices=(
                ('local', 'Sin inteligencia artificial (SAMI contesta con sus datos)'),
                ('openai', 'GPT (OpenAI)'),
                ('anthropic', 'Claude (Anthropic)'))),
            Field('ai.openai_api_key', 'Clave de API de OpenAI', 'password', '', show_if='ai.provider=openai',
                  doc_url='https://platform.openai.com/api-keys'),
            Field('ai.openai_model', 'Modelo de GPT', default='', show_if='ai.provider=openai',
                  doc_url='https://platform.openai.com/docs/models'),
            Field('ai.openai_organization', 'Organización de OpenAI (opcional)', default='', show_if='ai.provider=openai',
                  doc_url='https://platform.openai.com/settings/organization/general'),
            Field('ai.anthropic_api_key', 'Clave de API de Claude', 'password', '', show_if='ai.provider=anthropic',
                  doc_url='https://console.anthropic.com/settings/keys'),
            Field('ai.anthropic_model', 'Modelo de Claude', default='claude-opus-5-5', show_if='ai.provider=anthropic',
                  doc_url='https://docs.anthropic.com/en/docs/about-claude/models'),
            Field('ai.share_data', 'Enviar a la IA un resumen de los datos que el usuario puede ver', 'bool', True,
                  show_if='ai.provider=openai,anthropic'),
            Field('ai.timeout', 'Tiempo de espera (segundos)', 'int', 60, min=10, max=300, show_if='ai.provider=openai,anthropic'),
            Field('ai.mcp_enabled', 'Permitir el servidor MCP (Claude Desktop y otros clientes)', 'bool', False),
        ], link='config.assistant'),
    ]),
    ('acceso', 'Seguridad y acceso', 'fa-user-shield', [
        Section('usuarios', 'Usuarios', 'fa-users', 'Alta, perfiles, estado y origen de la cuenta',
                link='config.users'),
        Section('perfiles', 'Perfiles y permisos', 'fa-id-badge', 'Matriz de permisos por módulo y acción',
                link='config.profiles'),
        Section('ldap', 'LDAP / Active Directory', 'fa-network-wired',
                'Inicio de sesión con la cuenta de red. Al guardar aquí, estos valores sustituyen a sami.env.', [
            Field('ldap.enabled', 'Usar LDAP / Active Directory', 'bool', True),
            Field('auth.local_accounts', 'Permitir cuentas propias de SAMI (usuario y contraseña, sin LDAP)', 'bool', False),
            Field('ldap.server', 'Servidor(es) LDAP', default='',
                  help='Varios separados por coma (respaldo automático). Ej.: ldap://dc01.empresa.local'),
            Field('ldap.base_dn', 'Base DN', default='', help='Ej.: DC=empresa,DC=local'),
            Field('ldap.upn_suffix', 'Sufijo UPN', default='', help='Ej.: empresa.local'),
            Field('ldap.netbios', 'Dominio NetBIOS', default='', help='Ej.: EMPRESA'),
            Field('ldap.use_ssl', 'Usar LDAPS (SSL)', 'bool', False),
            Field('ldap.timeout', 'Tiempo de espera (s)', 'int', 5, min=1, max=60),
            Field('ldap.allowed_group', 'Grupo autorizado para entrar', default='',
                  help='Vacío = cualquier usuario del dominio.'),
            Field('ldap.role_groups', 'Grupo de AD → perfil', 'textarea', 'admin:SAMI-Admins\nsupervisor:SAMI-Supervisores',
                  help='Una línea por regla: clave_de_perfil:Nombre-del-grupo. La primera coincidencia gana.'),
            Field('ldap.default_profile', 'Perfil para usuarios sin grupo', 'select', 'tecnico', choices='profiles'),
            Field('ldap.auto_create', 'Dar de alta automáticamente al primer inicio', 'bool', True),
            Field('ldap.sync_roles', 'Actualizar el perfil en cada inicio según grupos', 'bool', True),
        ], link='auth.ldap_test'),
        Section('sucesion', 'Sucesión de administradores', 'fa-people-arrows',
                'Qué pasa si quien administra SAMI deja la empresa', link='config.succession'),
        Section('sucesion_plazo', 'Plazo de sucesión', 'fa-hourglass-half', 'Cuándo se considera ausente a un administrador', [
            Field('succession.inactive_days', 'Días sin entrar para considerarlo ausente', 'int', 45, min=0, max=730),
        ]),
        Section('entrega', 'Entrega de pendientes', 'fa-right-left', 'Pasar el trabajo abierto de una persona a otra',
                link='config.handover'),
        Section('dispositivos', 'Acceso desde otros equipos y celular', 'fa-mobile-screen', 'Dirección, código QR y modo de acceso',
                link='auth.devices'),
        Section('movil', 'App del técnico (celular)', 'fa-mobile-screen-button',
                'Vinculación con QR de un solo uso, trabajo sin red y sincronización automática', [
            Field('movil.pair_minutes', 'Minutos de vigencia del QR de vinculación', 'int', 10, min=2, max=120,
                  help='Cada QR sirve una sola vez; si no se lee en este tiempo, vence y hay que generar otro.'),
        ], link='movil.pair'),
        Section('sesiones', 'Sesiones', 'fa-key', 'Políticas de acceso', [
            Field('security.session_minutes', 'Cerrar sesión por inactividad (minutos)', 'int', 480, min=5, max=10080),
            Field('security.remember_days', 'Duración de "Recordarme" (días)', 'int', 14, min=1, max=365),
            Field('security.max_login_attempts', 'Intentos fallidos antes de bloquear', 'int', 5, min=3, max=50),
            Field('security.lockout_minutes', 'Minutos de bloqueo tras exceder intentos', 'int', 15, min=1, max=1440),
        ]),
        Section('auditoria', 'Bitácora de auditoría', 'fa-clipboard-check', 'Quién cambió qué y cuándo',
                link='config.audit'),
    ]),
    ('operacion', 'Operación', 'fa-industry', [
        Section('incidencias', 'Incidencias', 'fa-exclamation-triangle', 'Reporte y atención de anomalías', [
            Field('incidents.default_priority', 'Prioridad por defecto', 'select', 'medium', choices=PRIORITIES),
            Field('incidents.safety_escalates', 'Riesgo de seguridad sube la prioridad a Alta', 'bool', True),
            Field('incidents.require_photo', 'Exigir foto al reportar', 'bool', False),
            Field('incidents.categories', 'Categorías', 'textarea',
                  'Mecánica\nEléctrica\nNeumática / Hidráulica\nSeguridad\nCalidad\nInfraestructura\nLimpieza / Orden\nOtro',
                  help='Una por línea.'),
        ]),
        Section('paros', 'Paros de línea: áreas y responsables', 'fa-stop-circle',
                'Estructura de áreas y responsables usada por el escalamiento de paros', link='admin.areas'),
        Section('paros_flujo', 'Paros de línea: causas, puestos y confirmación', 'fa-sitemap',
                'Causas del paro, nombres y orden de los puestos, escalamiento por tiempo', [
            Field('line_stops.require_confirmation', 'El supervisor confirma cada paro', 'bool', True,
                  help='Si se desactiva, todo paro queda confirmado al iniciarse (empresas sin paso de validación).'),
            Field('line_stops.auto_incident', 'Paro por causa de mantenimiento genera el aviso a mantenimiento', 'bool', True,
                  help='El aviso queda ligado al paro; al convertirlo en OT, la OT recibe las horas de paro.'),
        ], link='line_stops.config'),
    ]),
    ('mantenimiento', 'Mantenimiento', 'fa-tools', [
        Section('preventivos', 'Preventivos', 'fa-calendar-check', 'Programación y reprogramación', [
            Field('preventive.tolerance_default', 'Tolerancia por defecto (días)', 'int', 2, min=0, max=60),
            Field('preventive.allow_tech_postpone', 'Técnicos pueden posponer', 'bool', True),
            Field('preventive.max_postpone_days', 'Máximo de días por reprogramación', 'int', 60, min=1, max=365),
            Field('preventive.require_reason', 'Motivo obligatorio al reprogramar', 'bool', True),
        ]),
        Section('sin_responsable', 'Registros sin responsable', 'fa-user-clock',
                'Recordatorio periódico de órdenes, gamas y equipos que esperan responsable', [
            Field('alerts.unassigned_every', 'Recordar cada', 'select', '1',
                  choices=(('0', 'Nunca (sólo el aviso en pantalla)'), ('1', 'Todos los días'), ('2', 'Cada 2 días'),
                           ('3', 'Cada 3 días'), ('7', 'Cada semana'))),
            Field('alerts.unassigned_header', 'Mostrar el aviso en el encabezado', 'bool', True),
        ]),
        Section('sin_responsable', 'Registros sin responsable', 'fa-user-clock',
                'Recordatorio periódico de órdenes, gamas y equipos que esperan responsable', [
            Field('alerts.unassigned_every', 'Recordar cada', 'select', '1',
                  choices=(('0', 'Nunca (sólo el aviso en pantalla)'), ('1', 'Todos los días'), ('2', 'Cada 2 días'),
                           ('3', 'Cada 3 días'), ('7', 'Cada semana'))),
            Field('alerts.unassigned_header', 'Mostrar el aviso en el encabezado', 'bool', True),
        ]),
        Section('metodo', 'Gestión integral (método)', 'fa-sitemap',
                'Tiempos de respuesta por prioridad, disparadores de análisis de fallo y objetivos de indicadores', [
            Field('metodo.due_p0', 'P0 Emergencia: horas para atender', 'int', 1, min=0, max=48),
            Field('metodo.due_p1', 'P1 Urgente: horas', 'int', 8, min=1, max=168),
            Field('metodo.due_p2', 'P2 Corto plazo: horas', 'int', 72, min=1, max=720),
            Field('metodo.due_p3', 'P3 Medio plazo: horas', 'int', 336, min=1, max=4320),
            Field('metodo.due_p4', 'P4 Largo plazo / parada: horas (si no hay ventana)', 'int', 2160, min=1, max=8760),
            Field('metodo.review_seg', 'SEG En seguimiento: revisar cada (horas)', 'int', 168, min=1, max=4320),
            Field('metodo.repeat_count', 'Avería repetitiva: n.º de correctivos del equipo', 'int', 3, min=2, max=50),
            Field('metodo.repeat_days', 'Avería repetitiva: en los últimos (días)', 'int', 90, min=7, max=730),
            Field('metodo.long_downtime_h', 'Paro largo: horas de paro o más', 'int', 4, min=1, max=720),
            Field('metodo.high_cost', 'Coste alto: importe en moneda base (0 = no usar)', 'int', 0, min=0, max=100000000),
            Field('metodo.operating_hours_day', 'Horas de operación por día (para disponibilidad y MTBF)', 'int', 24, min=1, max=24),
            Field('metodo.target_availability', 'Objetivo: disponibilidad por averías (%)', 'int', 95, min=1, max=100),
            Field('metodo.target_mttr', 'Objetivo: MTTR máximo (horas)', 'int', 4, min=1, max=720),
            Field('metodo.target_imc', 'Objetivo: índice de correctivo máximo (%)', 'int', 30, min=1, max=100),
            Field('metodo.target_ime', 'Objetivo: índice de emergencias máximo (%)', 'int', 10, min=1, max=100),
            Field('metodo.target_compliance', 'Objetivo: cumplimiento de la planificación (%)', 'int', 90, min=1, max=100),
        ]),
        Section('calendario', 'Calendario', 'fa-calendar-alt', 'Planificador de mantenimiento', [
            Field('calendar.default_view', 'Vista inicial', 'select', 'dayGridMonth',
                  choices=(('dayGridMonth', 'Mes'), ('timeGridWeek', 'Semana'), ('listMonth', 'Agenda'),
                           ('timeline', 'Línea de tiempo por equipo'))),
            Field('calendar.show_work_orders', 'Mostrar órdenes correctivas abiertas', 'bool', True),
            Field('calendar.show_incidents', 'Mostrar incidencias abiertas', 'bool', True),
            Field('calendar.drag_reschedule', 'Reprogramar arrastrando (supervisores)', 'bool', True),
            Field('calendar.timeline_weeks', 'Semanas en la línea de tiempo', 'int', 12, min=4, max=52),
            Field('calendar.daily_capacity', 'Capacidad diaria (actividades) para el mapa de carga', 'int', 6, min=1, max=100),
        ]),
        Section('qr', 'QR / llave de ejecución', 'fa-qrcode', 'Comprobación de presencia física', [
            Field('qr_required_for_execution', 'Exigir QR para ejecutar preventivos', 'bool', False),
            Field('qr_scan_valid_minutes', 'Vigencia del escaneo (minutos)', 'int', 60, min=5, max=720),
            Field('qr_base_url', 'URL base para etiquetas', default='', help='Ej.: http://servidor:5000'),
        ], link='qr.labels'),
        Section('correo', 'Correo electrónico (SMTP / Outlook)', 'fa-envelope-open-text',
                'Proveedor de envío: servidor de la empresa (SMTP) o Brevo, y correo de prueba', [
            Field('email.provider', 'Proveedor de envío', 'select', 'disabled',
                  choices=(('smtp', 'SMTP de la empresa (Outlook / Microsoft 365 / Exchange)'),
                           ('brevo', 'Brevo (servicio externo)'), ('disabled', 'Desactivado'))),
            Field('smtp.host', 'Servidor SMTP', default='smtp.office365.com',
                  help='Microsoft 365: smtp.office365.com · Exchange local: nombre del servidor de relay.'),
            Field('smtp.port', 'Puerto', 'int', 587, min=1, max=65535, help='587 STARTTLS · 465 SSL · 25 relay interno'),
            Field('smtp.security', 'Cifrado', 'select', 'starttls',
                  choices=(('starttls', 'STARTTLS (recomendado)'), ('ssl', 'SSL/TLS directo'), ('none', 'Sin cifrado (sólo relay interno)'))),
            Field('smtp.username', 'Usuario', default='', help='En Microsoft 365 es el correo completo. Vacío si el relay no pide autenticación.'),
            Field('smtp.password', 'Contraseña', 'password', '', help='Se guarda cifrada. Déjalo vacío para conservar la actual.'),
            Field('smtp.from_email', 'Correo remitente', default='', help='Debe ser la cuenta del usuario o un buzón en el que tenga permiso "Enviar como".'),
            Field('smtp.from_name', 'Nombre del remitente', default='SAMI · Mantenimiento'),
            Field('smtp.reply_to', 'Responder a (opcional)', default=''),
            Field('smtp.timeout', 'Tiempo de espera (s)', 'int', 30, min=5, max=120),
            Field('smtp.verify_cert', 'Verificar certificado del servidor', 'bool', True,
                  help='Desactívalo sólo si el servidor interno usa un certificado propio.'),
        ], link='config.email_test'),
        Section('notificaciones', 'Notificaciones y avisos', 'fa-bell', 'Qué avisos se generan, sus umbrales y a quién llegan por correo', [
            Field('notifications.digest_hour', 'Hora del resumen diario por correo', 'int', 7, min=0, max=23,
                  help='A esta hora se manda, una vez al día, el correo con los avisos marcados como «Resumen diario».'),
        ], link='settings.index'),
        Section('flujos', 'Flujos de trabajo y aprobaciones', 'fa-check-double',
                'Reglas que piden autorización según documento, monto y prioridad', link='workflows.definitions'),
    ]),
    ('activos', 'Activos e inventario', 'fa-boxes', [
        Section('inventario', 'Inventario', 'fa-warehouse', 'Existencias y consumos', [
            Field('inventory.default_warehouse', 'Almacén por defecto', default='General'),
            Field('inventory.block_insufficient_stock', 'Impedir cerrar actividades sin existencia suficiente', 'bool', True),
        ]),
        Section('unidades', 'Unidades de medida y mediciones', 'fa-ruler-combined',
                'Unidades estandarizadas y foto obligatoria en actividades de medición', [
            Field('measurement.photo_required', 'Exigir foto en las actividades de medición', 'bool', True),
        ], link='config.units'),
        Section('erp', 'Integración con ERP (SAP Business One)', 'fa-right-left',
                'Qué sistema es el oficial de compras, artículos y proveedores, y la conexión al Service Layer', [
            Field('erp.mode', 'Sistema oficial de compras y artículos', 'select', 'none', choices=(
                ('none', 'Sin ERP: SAMI lleva proveedores y compras ligeras'),
                ('sap_b1', 'SAP Business One (SAMI exporta solicitudes y consumos)'))),
            Field('erp.b1_service_layer_url', 'Dirección del Service Layer', default=''),
            Field('erp.b1_company_db', 'Base de datos de la empresa (CompanyDB)', default=''),
            Field('erp.b1_username', 'Usuario de SAP Business One', default=''),
            Field('erp.b1_password', 'Contraseña', 'password', ''),
            Field('erp.b1_verify_cert', 'Verificar certificado del servidor', 'bool', True),
            Field('erp.warehouse_map', 'Equivalencia de almacenes (SAMI=ERP)', 'textarea', ''),
        ], link='compras.erp'),
        Section('herramientas', 'Herramientas', 'fa-wrench', 'Préstamos y confirmación', [
            Field('tools.max_loan_days', 'Días máximos de préstamo', 'int', 7, min=1, max=365),
            Field('tools.require_confirmation', 'Exigir confirmar todas las herramientas al ejecutar', 'bool', False),
        ]),
        Section('documentos', 'Documentos y archivos', 'fa-archive', 'Límites de carga', [
            Field('files.max_upload_mb', 'Tamaño máximo por archivo (MB)', 'int', 32, min=1, max=500),
            Field('files.allowed_extensions', 'Extensiones permitidas', 'textarea',
                  'jpg jpeg png gif webp bmp heic pdf doc docx xls xlsx xlsm csv ppt pptx txt dwg dxf zip rar 7z mp4 mov',
                  help='Separadas por espacio.'),
        ]),
    ]),
    ('seguridad_ind', 'Seguridad industrial', 'fa-hard-hat', [
        Section('loto', 'Bloqueo / etiquetado (LOTO)', 'fa-lock', 'Reglas globales de evidencia', [
            Field('safety.force_photo_before', 'Foto obligatoria al bloquear (todos los procedimientos)', 'bool', False),
            Field('safety.force_photo_after', 'Foto obligatoria al retirar (todos los procedimientos)', 'bool', False),
            Field('safety.max_lockout_hours', 'Alertar bloqueos abiertos por más de (horas)', 'int', 12, min=1, max=720),
        ], link='safety.procedures'),
    ]),
    ('pdf', 'Documentos PDF', 'fa-file-pdf', [
        Section('pdf_general', 'Formato general', 'fa-file-alt', 'Aplica a planes, etiquetas, incidencias y bloqueos', [
            Field('pdf.paper', 'Tamaño de papel', 'select', 'Letter', choices=(('Letter', 'Carta'), ('A4', 'A4'), ('Legal', 'Oficio'))),
            Field('pdf.primary_color', 'Color de encabezados', 'color', '#1f4e78'),
            Field('pdf.header_text', 'Texto de encabezado', default='', help='Vacío = nombre de la empresa.'),
            Field('pdf.footer_text', 'Texto de pie de página', default='Documento generado por SAMI · PAGI'),
            Field('pdf.show_logo', 'Mostrar logotipo', 'bool', True),
            Field('pdf.document_code_prefix', 'Prefijo de código documental', default='SAMI'),
        ]),
        Section('pdf_plan', 'Plan de mantenimiento', 'fa-calendar-check', 'Contenido del plan generado', [
            Field('pdf.plan_include_parts', 'Incluir refacciones/consumibles', 'bool', True),
            Field('pdf.plan_include_tools', 'Incluir herramientas', 'bool', True),
            Field('pdf.plan_include_safety', 'Incluir seguridad (LOTO)', 'bool', True),
            Field('pdf.plan_include_schedule', 'Incluir fechas programadas', 'bool', True),
        ]),
        Section('pdf_labels', 'Etiquetas QR', 'fa-qrcode', 'Hoja de etiquetas', [
            Field('pdf.labels_cols', 'Columnas por hoja', 'int', 3, min=1, max=6),
            Field('pdf.labels_rows', 'Filas por hoja', 'int', 4, min=1, max=10),
            Field('pdf.labels_caption', 'Leyenda', default='Escanea para ejecutar mantenimiento'),
            Field('pdf.labels_show_name', 'Mostrar nombre del equipo', 'bool', True),
        ]),
        Section('pdf_templates', 'Plantillas de órdenes, minutas y paros', 'fa-th-large',
                'Encabezados, logotipos y campos por tipo de documento', link='reports.pdf_documents'),
    ]),
    ('datos', 'Datos y mantenimiento del sistema', 'fa-database', [
        Section('respaldos', 'Respaldos', 'fa-history', 'Automáticos, manuales y restauración', [
            Field('backup.enabled', 'Respaldo automático diario', 'bool', True),
            Field('backup.hour', 'Hora del respaldo (0-23)', 'int', 2, min=0, max=23),
            Field('backup.retention_days', 'Conservar respaldos (días)', 'int', 30, min=1, max=3650),
            Field('backup.keep_min', 'Conservar al menos (cantidad)', 'int', 7, min=1, max=365),
            Field('backup.include_files', 'Incluir archivos (fotos, documentos)', 'bool', True),
            Field('backup.folder', 'Carpeta de respaldos', default='',
                  help='Vacío = <carpeta de datos>\\respaldos. Puede ser otra ruta de red.'),
        ], link='config.backups'),
        Section('restablecer', 'Restablecer a cero', 'fa-radiation', 'Borrar datos para dejar el sistema en limpio',
                [Field('reset.enabled', 'Habilitar la función de restablecer', 'bool', False,
                       help='Control de doble paso: debe activarse aquí antes de poder usarse.')],
                link='config.reset', danger=True),
        Section('entornos', 'Entornos y bases de datos', 'fa-database',
                'Producción, Pruebas y Capacitación: cambiar, copiar datos y estado', link='environments.index'),
        Section('sistema', 'Información del sistema', 'fa-info-circle', 'Versión, rutas y base de datos',
                link='config.system_info'),
    ]),
]

FIELDS = {f.key: f for _, _, _, sections in SEGMENTS for s in sections for f in s.fields}
SECTIONS = {s.key: (seg_key, s) for seg_key, _, _, sections in SEGMENTS for s in sections}


def _convert(field, raw):
    if raw is None:
        return field.default
    if field.type == 'bool':
        return str(raw).strip().lower() in ('1', 'true', 'yes', 'si', 'sí', 'on')
    if field.type == 'int':
        try:
            value = int(str(raw).strip())
        except ValueError:
            return field.default
        if field.min is not None:
            value = max(field.min, value)
        if field.max is not None:
            value = min(field.max, value)
        return value
    return raw


from app.core.help.settings_help import apply as _apply_help  # noqa: E402
_apply_help(FIELDS)


# Si no se ha guardado desde el Centro de configuración, se muestra lo que dejó el instalador (sami.env / sami_shared.env).
# El producto no trae datos de ninguna empresa: cada instalación propone los suyos.
ENV_FALLBACK = {'ldap.server': 'LDAP_SERVER', 'ldap.base_dn': 'LDAP_BASE_DN', 'ldap.upn_suffix': 'LDAP_UPN_SUFFIX',
                'ldap.netbios': 'LDAP_NETBIOS_DOMAIN'}


def cfg(key, default=None):
    """Valor tipado de una configuración (con su valor por defecto del esquema)."""
    import os
    from app.models.setting import Setting
    field = FIELDS.get(key)
    try:
        raw = Setting.get(key)
    except Exception:
        raw = None
    if raw is None and key in ENV_FALLBACK:
        raw = os.environ.get(ENV_FALLBACK[key]) or None
    if field is None:
        return raw if raw is not None else default
    if raw in (None, '') and field.type not in ('text', 'textarea'):
        return field.default if default is None else default
    if raw is None:
        return field.default if default is None else default
    return _convert(field, raw)


def is_set(key):
    from app.models.setting import Setting
    try:
        return Setting.get(key) is not None
    except Exception:
        return False
