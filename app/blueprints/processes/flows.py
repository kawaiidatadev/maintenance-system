"""Definiciones declarativas de los flujos de proceso interactivos.

Cada flujo tiene pasos; cada paso sabe:
  * quién lo realiza y qué hacer (explicación),
  * a qué pantalla ir (endpoint + argumentos a partir del registro),
  * si ya está completo para un registro concreto (check → (bool, evidencia)).
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app import db


@dataclass
class Step:
    title: str
    icon: str
    who: str
    description: str
    endpoint: str = ''
    args: object = None          # callable(record) -> dict  |  dict
    check: object = None         # callable(record) -> bool | (bool, str)
    optional: object = None      # callable(record) -> bool (paso no aplica)


@dataclass
class Flow:
    key: str
    title: str
    icon: str
    description: str
    record: str = None           # incident | schedule | work_order | equipment | None
    record_label: str = ''
    steps: list = field(default_factory=list)


def _fmt(dt):
    if not dt:
        return ''
    try:
        from app.utils import format_datetime
        return format_datetime(dt)
    except Exception:
        return dt.strftime('%d/%m/%Y %H:%M')


def _fmt_date(dt):
    if not dt:
        return ''
    try:
        from app.utils import format_date
        return format_date(dt)
    except Exception:
        return dt.strftime('%d/%m/%Y')


# ---------------------------------------------------------------------------
# Utilidades de consulta
# ---------------------------------------------------------------------------
def _incident_order(inc):
    if inc is None:
        return None
    if inc.work_order is not None:
        return inc.work_order
    from app.blueprints.incidents.models import IncidentHistory
    hist = (IncidentHistory.query.filter_by(incident_id=inc.id, action='converted')
            .order_by(IncidentHistory.created_at.desc()).first())
    return hist.work_order if hist else None


def _wo_procedures(order):
    if order is None:
        return []
    try:
        from app.blueprints.safety.services import procedures_for_work_order
        return procedures_for_work_order(order)
    except Exception:
        return []


def _wo_lockouts(order):
    if order is None:
        return []
    from app.blueprints.safety.models import SafetyLockout
    return SafetyLockout.query.filter(
        (SafetyLockout.work_order_id == order.id) |
        ((SafetyLockout.context_type == 'work_order') & (SafetyLockout.context_key == str(order.id)))
    ).order_by(SafetyLockout.applied_at.desc()).all()


def _schedule_procedures(schedule):
    try:
        from app.blueprints.safety.services import procedures_for_group
        group = schedule.group
        acts = [a for a in group.activities if a.is_active]
        return procedures_for_group(group, acts, schedule.equipment)
    except Exception:
        return []


def _schedule_lockout(schedule):
    from app.blueprints.safety.models import SafetyLockout
    from app.blueprints.safety.services import preventive_key
    return (SafetyLockout.query.filter_by(context_type='preventive',
                                          context_key=preventive_key(schedule.group_id, schedule.equipment_id))
            .order_by(SafetyLockout.applied_at.desc()).first())


def _schedule_last_order(schedule):
    from app.models.work_order import WorkOrder
    return (WorkOrder.query.filter_by(preventive_schedule_id=schedule.id, work_type='preventive')
            .order_by(WorkOrder.id.desc()).first())


def _since_cycle(schedule):
    """Inicio del ciclo actual: última ejecución o creación del programa."""
    return schedule.last_execution_date or schedule.created_at or (datetime.utcnow() - timedelta(days=365))


# ---------------------------------------------------------------------------
# Checks: Incidencia → OT → cierre
# ---------------------------------------------------------------------------
def inc_reported(inc):
    return True, f'{inc.number} reportada por {inc.reported_by.username if inc.reported_by else "—"} el {_fmt(inc.created_at)}'


def inc_reviewed(inc):
    from app.blueprints.incidents.models import IncidentHistory
    touched = IncidentHistory.query.filter(IncidentHistory.incident_id == inc.id,
                                           IncidentHistory.action.in_(('status', 'updated', 'converted'))).first()
    done = inc.status != 'new' or touched is not None
    return done, (f'Prioridad {inc.priority_label} · {inc.category} · estado "{inc.status_label}"' if done else '')


def inc_converted(inc):
    order = _incident_order(inc)
    if order:
        return True, f'Convertida en {order.number}'
    if inc.status in ('closed', 'discarded'):
        return True, f'No requirió OT ({inc.status_label}): {inc.resolution or ""}'
    return False, ''


def inc_assigned(inc):
    order = _incident_order(inc)
    if order and order.assigned_to_id:
        return True, f'Asignada a {order.assigned_to.username}'
    if inc.status in ('closed', 'discarded') and not order:
        return True, 'No aplica'
    return False, ''


def inc_started(inc):
    order = _incident_order(inc)
    if order and order.start_date:
        locks = _wo_lockouts(order)
        extra = f' · LOTO #{locks[0].id}' if locks else ''
        return True, f'Iniciada el {_fmt(order.start_date)}{extra}'
    if inc.status in ('closed', 'discarded') and not order:
        return True, 'No aplica'
    return False, ''


def inc_completed(inc):
    order = _incident_order(inc)
    if order and order.completion_date:
        return True, f'Completada el {_fmt(order.completion_date)}'
    if inc.status in ('closed', 'discarded') and not order:
        return True, 'No aplica'
    return False, ''


def inc_closed(inc):
    order = _incident_order(inc)
    if order and order.status == 'closed':
        return True, f'Cerrada el {_fmt(order.closed_at)}'
    if inc.status in ('closed', 'discarded'):
        return True, f'Incidencia {inc.status_label.lower()} el {_fmt(inc.closed_at)}'
    return False, ''


def _inc_wo_args(inc):
    order = _incident_order(inc)
    return {'id': order.id} if order else None


# ---------------------------------------------------------------------------
# Checks: Preventivo con QR y LOTO
# ---------------------------------------------------------------------------
def sch_scheduled(s):
    return True, f'{s.group.name} en {s.equipment.code} · próxima fecha {_fmt_date(s.next_due_date)}'


def sch_qr(s):
    from app.blueprints.qr.models import QRScanLog
    scan = (QRScanLog.query.filter(QRScanLog.equipment_id == s.equipment_id, QRScanLog.valid.is_(True),
                                   QRScanLog.scanned_at >= _since_cycle(s))
            .order_by(QRScanLog.scanned_at.desc()).first())
    if scan:
        return True, f'Escaneado por {scan.user.username if scan.user else "—"} el {_fmt(scan.scanned_at)}'
    return False, ''


def sch_qr_optional(s):
    try:
        from app.blueprints.qr.services import qr_required
        return not qr_required()
    except Exception:
        return True


def sch_lockout(s):
    lock = _schedule_lockout(s)
    if lock and lock.applied_at and lock.applied_at >= _since_cycle(s) - timedelta(days=1):
        return True, f'Bloqueo #{lock.id} por {lock.user.username if lock.user else "—"} ({len(lock.evidences_for("before"))} foto/s)'
    if lock and lock.status == 'applied':
        return True, f'Bloqueo #{lock.id} activo'
    return False, ''


def sch_no_procedures(s):
    return not _schedule_procedures(s)


def sch_checklist(s):
    order = _schedule_last_order(s)
    if order and s.last_execution_date and order.created_at and order.created_at >= s.last_execution_date - timedelta(minutes=5):
        acts = 0
        if isinstance(order.measurements, dict):
            acts = sum(1 for k, v in order.measurements.items() if not k.startswith('_') and v.get('completed'))
        return True, f'{acts} actividad(es) completadas en {order.number}'
    return False, ''


def sch_release(s):
    lock = _schedule_lockout(s)
    if lock and lock.status == 'released':
        return True, f'Liberado el {_fmt(lock.released_at)} ({len(lock.evidences_for("after"))} foto/s)'
    return False, ''


def sch_order(s):
    order = _schedule_last_order(s)
    if order:
        report = getattr(order, 'report', None)
        pdf = ' · PDF generado' if report else ''
        return True, f'{order.number} ({_fmt(order.completion_date)}){pdf}'
    return False, ''


def sch_next(s):
    if s.last_execution_date and s.next_due_date and s.next_due_date > s.last_execution_date:
        return True, f'Próxima fecha: {_fmt_date(s.next_due_date)}'
    return False, ''


def _sch_exec_args(s):
    return {'group_id': s.group_id, 'equipment_id': s.equipment_id}


def _sch_order_args(s):
    order = _schedule_last_order(s)
    return {'id': order.id} if order else None


def _sch_lock_args(s):
    lock = _schedule_lockout(s)
    return {'id': lock.id} if lock else None


# ---------------------------------------------------------------------------
# Checks: Orden correctiva
# ---------------------------------------------------------------------------
def wo_created(o):
    return True, f'{o.number} creada por {o.created_by.username if o.created_by else "—"} el {_fmt(o.created_at)}'


def wo_equipment(o):
    if o.equipment_id:
        return True, f'Equipo {o.equipment.code}'
    return False, 'Equipo por registrar' if o.needs_equipment_registration else ''


def wo_assigned(o):
    return (True, f'Asignada a {o.assigned_to.username}') if o.assigned_to_id else (False, '')


def wo_lockout(o):
    locks = _wo_lockouts(o)
    return (True, f'Bloqueo #{locks[0].id} ({locks[0].status})') if locks else (False, '')


def wo_no_procedures(o):
    return not _wo_procedures(o)


def wo_started(o):
    return (True, f'Iniciada el {_fmt(o.start_date)}') if o.start_date else (False, '')


def wo_parts(o):
    from app.blueprints.spare_parts.models import SparePartMovement
    count = SparePartMovement.query.filter_by(work_order_id=o.id, movement_type='out').count()
    if count:
        return True, f'{count} movimiento(s) de salida'
    if o.completion_date:
        return True, 'Sin refacciones consumidas'
    return False, ''


def wo_completed(o):
    return (True, f'Completada el {_fmt(o.completion_date)}') if o.completion_date else (False, '')


def wo_closed(o):
    if o.status == 'closed':
        return True, f'Cerrada por {o.closed_by.username if o.closed_by else "—"} el {_fmt(o.closed_at)}'
    if o.status == 'cancelled':
        return True, 'Cancelada'
    return False, ''


# ---------------------------------------------------------------------------
# Checks: Alta de equipo
# ---------------------------------------------------------------------------
def eq_data(e):
    missing = [label for label, value in (('ubicación', e.location), ('fabricante', e.manufacturer),
                                          ('modelo', e.model)) if not value]
    if not missing:
        return True, f'{e.code} · {e.location}'
    return False, 'Falta: ' + ', '.join(missing)


def eq_criticality(e):
    return (True, f'Criticidad {e.criticality}') if e.criticality else (False, '')


def eq_group(e):
    groups = [g for g in getattr(e, 'frequency_groups', []) if g.is_active]
    return (True, ', '.join(g.name for g in groups[:3])) if groups else (False, '')


def eq_qr(e):
    from app.blueprints.qr.models import EquipmentQRToken
    token = EquipmentQRToken.query.filter_by(equipment_id=e.id, is_active=True).first()
    return (True, f'Emitido el {_fmt(token.created_at)}') if token else (False, '')


def eq_documents(e):
    from app.blueprints.documents.models import Document, DocumentLink
    count = (Document.query.join(DocumentLink).filter(DocumentLink.equipment_id == e.id,
                                                      Document.is_active.is_(True),
                                                      Document.is_generated.is_(False)).count())
    return (True, f'{count} documento(s)') if count else (False, '')


def eq_plan(e):
    from app.blueprints.documents.models import Document
    doc = Document.query.filter_by(code=f'PLAN-{e.code}'[:60]).first()
    if doc and doc.current:
        return True, f'Versión {doc.current.version} del {_fmt(doc.current.uploaded_at)}'
    return False, ''


def _eq_plan_args(e):
    from app.blueprints.documents.models import Document
    doc = Document.query.filter_by(code=f'PLAN-{e.code}'[:60]).first()
    return {'id': doc.id} if doc else None


# ---------------------------------------------------------------------------
# Checks globales: puesta en marcha
# ---------------------------------------------------------------------------
def _setting(key, default=None):
    try:
        from app.models.setting import Setting
        return Setting.get(key, default)
    except Exception:
        return default


def g_company(_):
    name = _setting('company_name', '')
    if name and name != 'Sistema de Mantenimiento':
        return True, name
    return False, 'Aún con el nombre por defecto'


def g_ldap(_):
    try:
        from app.services.ldap_auth import LdapSettings
        settings = LdapSettings.load()
        if settings.enabled:
            return True, ', '.join(settings.servers) or 'Activo'
    except Exception:
        pass
    return False, ''


def g_profiles(_):
    try:
        from app.core.models import AuditLog, Profile
        reviewed = AuditLog.query.filter(AuditLog.category.in_(('profiles', 'permissions', 'users'))).first()
        custom = Profile.query.filter_by(is_system=False).count()
        if reviewed or custom:
            return True, f'{Profile.query.count()} perfiles'
    except Exception:
        pass
    return False, ''


def g_equipment(_):
    from app.models.equipment import Equipment
    n = Equipment.query.count()
    return (n > 0), (f'{n} equipo(s)' if n else '')


def g_groups(_):
    from app.models.frequency_group import FrequencyGroup
    n = FrequencyGroup.query.filter_by(is_active=True).count()
    return (n > 0), (f'{n} grupo(s)' if n else '')


def g_loto(_):
    from app.blueprints.safety.models import SafetyProcedure
    from app.blueprints.safety.services import DEFAULT_LOTO
    procs = SafetyProcedure.query.all()
    if len(procs) > 1:
        return True, f'{len(procs)} procedimientos'
    if procs and (procs[0].steps != DEFAULT_LOTO['steps'] or procs[0].name != DEFAULT_LOTO['name']):
        return True, 'Plantilla adaptada a la planta'
    return False, 'Sólo la plantilla genérica'


def g_consumables(_):
    from app.blueprints.spare_parts.models import SparePart
    n = SparePart.query.filter_by(item_type='consumable').count()
    return (n > 0), (f'{n} consumible(s)' if n else '')


def g_qr(_):
    from app.blueprints.qr.models import EquipmentQRToken
    n = EquipmentQRToken.query.filter_by(is_active=True).count()
    return (n > 0), (f'{n} equipo(s) con QR' if n else '')


def g_backup(_):
    try:
        from app.core.settings_schema import cfg
        if cfg('backup.enabled'):
            return True, f"Diario a las {cfg('backup.hour')}:00"
    except Exception:
        pass
    return False, ''


def g_tools(_):
    from app.blueprints.tools.models import Tool
    n = Tool.query.filter_by(is_active=True).count()
    return (n > 0), (f'{n} herramienta(s)' if n else '')


def g_tools_linked(_):
    from app.blueprints.tools.models import ActivityTool
    n = ActivityTool.query.count()
    return (n > 0), (f'{n} vínculo(s)' if n else '')


def g_parts_linked(_):
    from app.blueprints.spare_parts.models import ActivitySparePart
    n = ActivitySparePart.query.count()
    return (n > 0), (f'{n} vínculo(s)' if n else '')


def g_consumption(_):
    from app.blueprints.consumables.models import ConsumptionRecord
    n = ConsumptionRecord.query.count()
    return (n > 0), (f'{n} registro(s) de consumo' if n else '')


def g_loans(_):
    from app.blueprints.tools.models import ToolUsage
    n = ToolUsage.query.count()
    return (n > 0), (f'{n} registro(s) de uso' if n else '')


# ---------------------------------------------------------------------------
# Catálogo de flujos
# ---------------------------------------------------------------------------
FLOWS = [
    Flow('incident', 'De la incidencia al cierre', 'fa-exclamation-triangle',
         'Cómo una anomalía reportada por cualquier persona se revisa, se convierte en orden de trabajo y se cierra.',
         'incident', 'Incidencia', [
             Step('Reportar', 'fa-bullhorn', 'Cualquier usuario',
                  'Quien detecta la anomalía la reporta desde el celular con título, equipo o ubicación, prioridad y fotos. '
                  'Marcar "riesgo de seguridad" sube la prioridad automáticamente.',
                  'incidents.view', lambda i: {'id': i.id}, inc_reported),
             Step('Revisar y clasificar', 'fa-search', 'Supervisor',
                  'Mantenimiento confirma la prioridad y la categoría, pasa la incidencia a "En revisión" o la cierra si no procede.',
                  'incidents.view', lambda i: {'id': i.id}, inc_reviewed),
             Step('Convertir a OT', 'fa-exchange-alt', 'Supervisor',
                  'Si requiere intervención se convierte en orden de trabajo correctiva; las fotos pasan a la OT. '
                  'Si la OT aún no inicia, puede regresar a incidencia con motivo.',
                  'incidents.view', lambda i: {'id': i.id}, inc_converted),
             Step('Asignar técnico', 'fa-user-cog', 'Supervisor',
                  'La OT se asigna a un técnico; recibe notificación en la campana y por correo.',
                  'work_orders.view_order', _inc_wo_args, inc_assigned),
             Step('Iniciar (LOTO si aplica)', 'fa-lock', 'Técnico',
                  'Antes de iniciar, si el equipo tiene procedimientos de bloqueo/etiquetado, el sistema exige aplicarlos con foto.',
                  'work_orders.view_order', _inc_wo_args, inc_started),
             Step('Completar', 'fa-check', 'Técnico',
                  'Registra causa raíz, trabajo realizado y refacciones consumidas; libera el bloqueo con foto del retiro.',
                  'work_orders.complete_order', _inc_wo_args, inc_completed),
             Step('Cerrar', 'fa-flag-checkered', 'Supervisor',
                  'El supervisor valida y cierra la OT; se genera el PDF y se notifica al creador.',
                  'work_orders.view_order', _inc_wo_args, inc_closed),
         ]),
    Flow('preventive', 'Ejecución de un preventivo con QR y LOTO', 'fa-calendar-check',
         'Del programa por equipo a la orden preventiva cerrada, con presencia física y seguridad comprobadas.',
         'schedule', 'Programa (grupo · equipo)', [
             Step('Programado', 'fa-calendar-alt', 'Sistema',
                  'Cada equipo del grupo tiene su propio programa. El calendario muestra vencidos, próximos y en plazo.',
                  'preventive.calendar', None, sch_scheduled),
             Step('Escanear QR del equipo', 'fa-qrcode', 'Técnico',
                  'El técnico escanea la etiqueta QR con la cámara del teléfono para comprobar que está frente al equipo.',
                  'qr.scan', lambda s: {'equipment_id': s.equipment_id}, sch_qr, sch_qr_optional),
             Step('Bloqueo LOTO', 'fa-lock', 'Técnico',
                  'Confirma cada paso del procedimiento de bloqueo/etiquetado y sube foto de candados y tarjetas.',
                  'preventive.execute_group_for_equipment', _sch_exec_args, sch_lockout, sch_no_procedures),
             Step('Checklist y consumos', 'fa-tasks', 'Técnico',
                  'Ejecuta las actividades con cronómetro, registra mediciones, confirma herramientas y ajusta consumibles.',
                  'preventive.execute_group_for_equipment', _sch_exec_args, sch_checklist),
             Step('Retiro LOTO con foto', 'fa-lock-open', 'Técnico',
                  'Al terminar retira candados siguiendo los pasos de liberación y sube la foto del retiro.',
                  'safety.lockout_view', _sch_lock_args, sch_release, sch_no_procedures),
             Step('OT preventiva y PDF', 'fa-file-pdf', 'Sistema',
                  'Se genera la orden preventiva cerrada con su PDF, se descuentan consumibles y se notifica a supervisión.',
                  'work_orders.view_order', _sch_order_args, sch_order),
             Step('Próxima fecha', 'fa-redo', 'Sistema',
                  'Sólo el programa de este equipo se recalcula a partir de la fecha real de ejecución.',
                  'preventive.group_reschedule', lambda s: {'group_id': s.group_id}, sch_next),
         ]),
    Flow('work_order', 'Orden de trabajo correctiva', 'fa-clipboard-list',
         'Ciclo completo de una OT correctiva: creación, asignación, seguridad, ejecución, consumo y cierre.',
         'work_order', 'Orden de trabajo', [
             Step('Crear', 'fa-plus', 'Supervisor / líder', 'Se describe el problema y el equipo afectado.',
                  'work_orders.view_order', lambda o: {'id': o.id}, wo_created),
             Step('Identificar equipo', 'fa-microchip', 'Supervisor',
                  'Si el equipo no estaba registrado se da de alta y se vincula a la OT.',
                  'work_orders.edit_order', lambda o: {'id': o.id}, wo_equipment),
             Step('Asignar', 'fa-user-cog', 'Supervisor', 'Se asigna el técnico responsable.',
                  'work_orders.edit_order', lambda o: {'id': o.id}, wo_assigned),
             Step('Bloqueo LOTO', 'fa-lock', 'Técnico',
                  'Si el equipo u OT tienen procedimientos de seguridad, se aplica el bloqueo con evidencia antes de iniciar.',
                  'work_orders.view_order', lambda o: {'id': o.id}, wo_lockout, wo_no_procedures),
             Step('Iniciar', 'fa-play', 'Técnico', 'El técnico inicia la OT; arranca el tiempo de respuesta.',
                  'work_orders.view_order', lambda o: {'id': o.id}, wo_started),
             Step('Consumir refacciones', 'fa-boxes', 'Técnico',
                  'Al completar se eligen las refacciones y la ubicación de donde se toman; el inventario se descuenta.',
                  'work_orders.complete_order', lambda o: {'id': o.id}, wo_parts),
             Step('Completar', 'fa-check', 'Técnico', 'Causa raíz, trabajo realizado, tiempo de paro y retiro de LOTO.',
                  'work_orders.complete_order', lambda o: {'id': o.id}, wo_completed),
             Step('Cerrar', 'fa-flag-checkered', 'Supervisor', 'Revisión final y cierre con PDF.',
                  'work_orders.view_order', lambda o: {'id': o.id}, wo_closed),
         ]),
    Flow('equipment', 'Alta de un equipo nuevo', 'fa-microchip',
         'Todo lo necesario para que un equipo quede listo para mantenimiento: datos, criticidad, preventivos, QR y expediente.',
         'equipment', 'Equipo', [
             Step('Datos del equipo', 'fa-id-card', 'Supervisor', 'Código, nombre, ubicación, fabricante, modelo y serie.',
                  'equipment.edit_equipment', lambda e: {'id': e.id}, eq_data),
             Step('Evaluar criticidad', 'fa-chart-line', 'Supervisor',
                  'Seguridad, producción, calidad y mantenimiento definen la criticidad A/B/C y el modelo de mantenimiento.',
                  'criticality.index', None, eq_criticality),
             Step('Asignar a grupo preventivo', 'fa-layer-group', 'Supervisor',
                  'Agrega el equipo a uno o más grupos; se crea su programa individual automáticamente.',
                  'preventive.groups_list', None, eq_group),
             Step('Generar e imprimir QR', 'fa-qrcode', 'Supervisor',
                  'Emite el código QR del equipo e imprime la etiqueta para colocarla en sitio.',
                  'qr.equipment_qr', lambda e: {'equipment_id': e.id}, eq_qr),
             Step('Archivar documentos', 'fa-folder-open', 'Supervisor / técnico',
                  'Manuales, diagramas, fichas técnicas y procedimientos vinculados al equipo.',
                  'documents.equipment_documents', lambda e: {'equipment_id': e.id}, eq_documents),
             Step('Generar plan de mantenimiento', 'fa-magic', 'Supervisor',
                  'El sistema arma el plan PDF con grupos, actividades, refacciones, herramientas y seguridad, y lo versiona.',
                  'documents.equipment_documents', lambda e: {'equipment_id': e.id}, eq_plan),
         ]),
    Flow('startup', 'Puesta en marcha del sistema', 'fa-rocket',
         'Lista guiada para dejar SAMI configurado y operando en la planta.',
         None, '', [
             Step('Datos de la empresa', 'fa-building', 'Administrador',
                  'Nombre, logotipo y datos que aparecen en pantallas, correos y PDF.', 'config.branding', None, g_company),
             Step('Inicio de sesión con LDAP', 'fa-network-wired', 'Administrador',
                  'Conecta el Active Directory para que cada persona use su cuenta de Windows.', 'auth.ldap_test', None, g_ldap),
             Step('Perfiles y permisos', 'fa-id-badge', 'Administrador',
                  'Revisa qué puede ver y hacer cada perfil y asigna perfiles a los usuarios.', 'config.profiles', None, g_profiles),
             Step('Equipos', 'fa-microchip', 'Supervisor', 'Da de alta los equipos de la planta.',
                  'equipment.list_equipment', None, g_equipment),
             Step('Grupos preventivos', 'fa-layer-group', 'Supervisor',
                  'Define las rutinas (actividades y frecuencias) y asígnales equipos.', 'preventive.groups_list', None, g_groups),
             Step('Procedimiento LOTO de la planta', 'fa-lock', 'Seguridad',
                  'Sustituye o adapta la plantilla genérica de bloqueo/etiquetado.', 'safety.procedures', None, g_loto),
             Step('Consumibles', 'fa-oil-can', 'Almacén', 'Importa los consumibles desde Excel.',
                  'consumables.import_items', None, g_consumables),
             Step('Etiquetas QR', 'fa-qrcode', 'Supervisor', 'Genera e imprime las etiquetas QR de los equipos.',
                  'qr.labels', None, g_qr),
             Step('Respaldo automático', 'fa-history', 'Administrador',
                  'Verifica que el respaldo diario esté activo y en una carpeta segura.', 'config.backups', None, g_backup),
         ]),
    Flow('assets', 'Herramientas y consumibles', 'fa-wrench',
         'Desde el catálogo hasta el registro de consumo y uso en cada actividad.',
         None, '', [
             Step('Catálogo de herramientas', 'fa-th', 'Almacén / supervisor',
                  'Registra cada herramienta con foto, ubicación, cantidad y calibración.', 'tools.index', None, g_tools),
             Step('Vincular herramientas a actividades', 'fa-link', 'Supervisor',
                  'En cada actividad preventiva indica qué herramientas se necesitan.', 'preventive.groups_list', None,
                  g_tools_linked),
             Step('Alta de consumibles', 'fa-file-excel', 'Almacén', 'Importa consumibles y existencias iniciales.',
                  'consumables.import_items', None, g_consumables),
             Step('Vincular consumibles a actividades', 'fa-link', 'Supervisor',
                  'Define la cantidad de cada consumible por actividad para el descuento automático.',
                  'spare_parts.assign_activity', None, g_parts_linked),
             Step('Uso y préstamos', 'fa-hand-holding', 'Técnico',
                  'Al ejecutar, el técnico confirma herramientas; los préstamos se registran y devuelven.',
                  'tools.my_loans', None, g_loans),
             Step('Reporte de consumo', 'fa-chart-bar', 'Supervisor',
                  'Analiza consumo por actividad, equipo y periodo; exporta a Excel.', 'consumables.report', None,
                  g_consumption),
         ]),
]

FLOW_BY_KEY = {f.key: f for f in FLOWS}


# ---------------------------------------------------------------------------
# Registros de contexto
# ---------------------------------------------------------------------------
def _model_for(kind):
    if kind == 'incident':
        from app.blueprints.incidents.models import Incident
        return Incident
    if kind == 'schedule':
        from app.models.preventive_schedule import PreventiveSchedule
        return PreventiveSchedule
    if kind == 'work_order':
        from app.models.work_order import WorkOrder
        return WorkOrder
    if kind == 'equipment':
        from app.models.equipment import Equipment
        return Equipment
    return None


def record_label(kind, record):
    if record is None:
        return ''
    if kind == 'incident':
        return f'{record.number} · {record.title} ({record.status_label})'
    if kind == 'schedule':
        eq = record.equipment.code if record.equipment else '—'
        grp = record.group.name if record.group else '—'
        return f'{grp} · {eq} · {_fmt_date(record.next_due_date)}'
    if kind == 'work_order':
        return f'{record.number} · {(record.problem_description or "").strip().splitlines()[0][:60] if record.problem_description else ""} ({record.status})'
    if kind == 'equipment':
        return f'{record.code} · {record.name}'
    return str(record)


def recent_records(kind, limit=100):
    model = _model_for(kind)
    if model is None:
        return []
    if kind == 'schedule':
        from app.services import schedule_service
        return schedule_service.active_schedules_query().order_by(model.next_due_date.asc()).limit(limit).all()
    if kind == 'work_order':
        return model.query.filter_by(work_type='corrective').order_by(model.id.desc()).limit(limit).all()
    if kind == 'equipment':
        return model.query.order_by(model.code).limit(limit * 3).all()
    return model.query.order_by(model.id.desc()).limit(limit).all()


def get_record(kind, record_id):
    model = _model_for(kind)
    if model is None or not record_id:
        return None
    return db.session.get(model, record_id)


# ---------------------------------------------------------------------------
# Evaluación
# ---------------------------------------------------------------------------
def _norm(result):
    if isinstance(result, tuple):
        return bool(result[0]), (result[1] if len(result) > 1 else '') or ''
    return bool(result), ''


def evaluate(flow, record=None):
    """Devuelve la lista de pasos con estado (done/skipped/current/pending), evidencia y URL."""
    from flask import url_for
    from werkzeug.routing import BuildError

    needs_record = flow.record is not None
    steps = []
    for index, step in enumerate(flow.steps):
        skipped = False
        done = False
        evidence = ''
        error = ''
        if not needs_record or record is not None:
            try:
                if step.optional and step.optional(record):
                    skipped, evidence = True, 'No aplica'
                elif step.check:
                    done, evidence = _norm(step.check(record))
            except Exception as exc:  # un paso con error no rompe el flujo
                db.session.rollback()
                error = f'{exc.__class__.__name__}'
        url = None
        if step.endpoint:
            args = step.args(record) if callable(step.args) and (record is not None or not needs_record) else step.args
            if callable(step.args) and record is None and needs_record:
                args = None
            if args is not None or not callable(step.args):
                try:
                    url = url_for(step.endpoint, **(args or {}))
                except (BuildError, Exception):
                    url = None
        steps.append({'index': index, 'title': step.title, 'icon': step.icon, 'who': step.who,
                      'description': step.description, 'done': done, 'skipped': skipped,
                      'evidence': evidence, 'error': error, 'url': url, 'state': 'pending'})
    current = None
    for s in steps:
        if s['done'] or s['skipped']:
            s['state'] = 'skipped' if s['skipped'] else 'done'
        elif current is None:
            s['state'] = 'current'
            current = s['index']
    counted = [s for s in steps if not s['skipped']]
    completed = sum(1 for s in counted if s['done'])
    progress = round(100 * completed / len(counted)) if counted else 100
    return {'steps': steps, 'current': current if current is not None else len(steps) - 1,
            'completed': completed, 'total': len(counted), 'progress': progress,
            'finished': current is None and (record is not None or not needs_record)}
