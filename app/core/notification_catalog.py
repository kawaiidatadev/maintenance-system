"""Catálogo único de avisos de SAMI (v2.21).

Cada aviso que el sistema puede generar está aquí: a qué módulo pertenece, qué significa, a quién le llega, si tiene
umbral (días, minutos, %) y cómo se entrega por defecto. Al arrancar, ``sync_rules()`` crea la regla de cada aviso que
falte en la base (antes varios avisos se generaban pero se perdían porque su regla no existía) y mantiene sus textos
al día. Lo que la empresa ajusta (activo, canales, umbral, repetición, copias) nunca se sobrescribe.

Entrega:
* **Campanita**: aviso dentro de SAMI.
* **Correo inmediato** o **resumen diario** (un solo correo al día con todo lo pendiente). El resumen evita saturar el
  buzón y el límite diario de envíos.
* **Obligatorio**: avisos de seguridad o del sistema que la persona no puede apagar en la campanita.
"""
from dataclasses import dataclass, field

MODULES = [
    ('ot', 'Órdenes de trabajo', 'fa-clipboard-list'),
    ('preventivo', 'Mantenimiento preventivo', 'fa-calendar-check'),
    ('avisos', 'Avisos de falla', 'fa-bell'),
    ('paros', 'Paros de línea', 'fa-stop-circle'),
    ('inventario', 'Inventario y compras', 'fa-boxes-stacked'),
    ('equipos', 'Equipos y herramientas', 'fa-cogs'),
    ('seguridad', 'Seguridad', 'fa-lock'),
    ('aprobaciones', 'Aprobaciones y responsables', 'fa-check-double'),
    ('personal', 'Personal y capacitación', 'fa-user-graduate'),
    ('sistema', 'Sistema', 'fa-server'),
]
MODULE_NAMES = {k: n for k, n, _ in MODULES}

EMAIL_MODES = {'immediate': 'Inmediato', 'digest': 'Resumen diario'}


@dataclass
class Event:
    key: str
    module: str
    name: str
    description: str
    who: str                                   # a quién le llega (texto para la pantalla)
    email_default: bool = True                 # correo encendido para quien no ha elegido
    email_mode: str = 'immediate'
    mandatory: bool = False                    # no se puede apagar en la campanita
    threshold: tuple = None                    # (etiqueta, unidad, valor por defecto)
    repeat_hours: int = 0                      # no repetir el mismo aviso del mismo registro antes de N horas
    target_roles: str = None                   # roles del sistema que lo reciben (cuando aplica)
    recipients_fixed: bool = False             # los destinatarios los decide el flujo (p. ej. por área)
    tags: list = field(default_factory=list)


EVENTS = [
    # --- Órdenes de trabajo
    Event('work_order_assigned', 'ot', 'Te asignaron una OT', 'Cuando una orden de trabajo se asigna a un técnico.',
          'El técnico asignado', recipients_fixed=True),
    Event('work_order_completed', 'ot', 'OT terminada', 'Cuando el técnico termina una OT correctiva.',
          'Quien creó la OT', recipients_fixed=True),
    Event('work_order_overdue', 'ot', 'OT asignada sin iniciar', 'Una OT lleva demasiado tiempo asignada sin iniciarse.',
          'El técnico asignado y supervisores', threshold=('Días sin iniciar', 'días', 7), repeat_hours=24),
    Event('work_order_sla_overdue', 'ot', 'OT vencida según su prioridad',
          'Una OT abierta pasó la fecha límite que le da su prioridad (P1, P2…).',
          'El técnico asignado y supervisores', repeat_hours=24, target_roles='supervisor'),
    # --- Preventivo
    Event('preventive_due_soon', 'preventivo', 'Preventivo próximo', 'Faltan pocos días para un mantenimiento programado.',
          'Técnicos y supervisores', email_mode='digest', threshold=('Días de anticipación', 'días', 3),
          repeat_hours=24, target_roles='tecnico,supervisor'),
    Event('preventive_overdue', 'preventivo', 'Preventivo vencido', 'Un mantenimiento programado pasó su fecha.',
          'Supervisores y administradores', repeat_hours=24, target_roles='supervisor,admin'),
    Event('preventive_executed', 'preventivo', 'Preventivo ejecutado', 'Se registró la ejecución de un preventivo.',
          'Supervisores', email_default=False, target_roles='supervisor'),
    Event('preventive_rescheduled', 'preventivo', 'Preventivo reprogramado', 'Alguien movió la fecha de un preventivo.',
          'Supervisores', email_mode='digest', target_roles='supervisor'),
    Event('activity_responsible_assigned', 'preventivo', 'Te nombraron responsable de una actividad',
          'Cuando te asignan como responsable de una actividad preventiva.', 'La persona nombrada', recipients_fixed=True),
    # --- Avisos de falla
    Event('incident_created', 'avisos', 'Aviso de falla reportado',
          'Cualquier persona (o un paro de línea) reporta una falla a mantenimiento.',
          'Supervisores y administradores', target_roles='supervisor,admin'),
    Event('incident_converted', 'avisos', 'Aviso convertido en OT', 'Mantenimiento convirtió un aviso en orden de trabajo.',
          'Técnicos y supervisores', email_default=False, target_roles='tecnico,supervisor'),
    # --- Paros de línea (destinatarios por área y puesto del módulo)
    Event('line_stop_created', 'paros', 'Paro iniciado', 'Se inició un paro de línea.', 'Líderes y supervisores del área',
          recipients_fixed=True),
    Event('line_stop_supervisor_created', 'paros', 'Paro iniciado por supervisor (ya confirmado)',
          'El supervisor inició el paro o la empresa no usa confirmación.', 'Líderes, supervisores y gerentes del área',
          recipients_fixed=True),
    Event('line_stop_confirmed', 'paros', 'Paro confirmado', 'El supervisor confirmó que el paro es real.',
          'Líderes, supervisores y gerentes del área', recipients_fixed=True),
    Event('line_stop_discarded', 'paros', 'Paro descartado', 'El supervisor descartó el paro.', 'Quien lo inició y el área',
          recipients_fixed=True),
    Event('line_stop_official', 'paros', 'Paro confirmado oficialmente', 'Gerencia confirmó oficialmente el paro.',
          'Personas del área', recipients_fixed=True),
    Event('line_stop_manager_discarded', 'paros', 'Paro descartado por gerencia', 'Gerencia descartó el paro.',
          'Personas del área', recipients_fixed=True),
    Event('line_stop_cancelled', 'paros', 'Paro cancelado', 'Quien lo inició canceló el paro.', 'Supervisores y gerentes',
          recipients_fixed=True),
    Event('line_stop_resolved', 'paros', 'Paro resuelto', 'La línea volvió a operar.', 'Personas del módulo',
          email_mode='digest', recipients_fixed=True),
    Event('line_stop_pending_timeout', 'paros', 'Paro sin confirmar', 'Un paro sigue sin confirmar después del tiempo límite.',
          'Supervisores del área', threshold=('Minutos sin confirmar', 'minutos', 15), recipients_fixed=True),
    Event('line_stop_confirmed_timeout', 'paros', 'Paro confirmado sin resolver',
          'Un paro confirmado sigue sin resolverse después del tiempo límite.', 'Supervisores y gerentes del área',
          threshold=('Minutos sin resolver', 'minutos', 60), recipients_fixed=True),
    Event('line_stop_pending_escalation', 'paros', 'Escalamiento a gerencia', 'Un paro sin atención se escala a gerencia.',
          'Gerentes', threshold=('Minutos para escalar', 'minutos', 30), recipients_fixed=True),
    Event('line_stop_position_escalation', 'paros', 'Escalamiento por puesto',
          'Un paro sigue abierto el tiempo configurado para un puesto (Paros de línea › Puestos y causas).',
          'Personas del puesto (y de sus áreas)', repeat_hours=24, recipients_fixed=True),
    Event('line_stop_manual_escalation', 'paros', 'Aviso al siguiente nivel',
          'Alguien pulsó «Notificar al siguiente nivel» en un paro: avisa al puesto superior de la jerarquía.',
          'Personas del siguiente puesto (y de sus áreas)', recipients_fixed=True),
    Event('custom_alert', 'paros', 'Alerta personalizada de paros', 'Se cumplió una alerta configurada en Paros › Alertas.',
          'Destinatarios de la alerta', recipients_fixed=True),
    # --- Inventario y compras
    Event('inventory_low_stock', 'inventario', 'Existencia en mínimo', 'Una refacción llegó a su existencia mínima.',
          'Almacén y supervisores', email_mode='digest', repeat_hours=24, target_roles='admin,supervisor'),
    Event('inventory_reorder_point', 'inventario', 'Punto de pedido', 'Una refacción llegó a su punto de pedido.',
          'Almacén y supervisores', email_mode='digest', repeat_hours=24, target_roles='admin,supervisor'),
    Event('emergency_part_used', 'inventario', 'Se usó una refacción de emergencia',
          'Se dio salida a una refacción de uso temporal: hay que programar su reemplazo.',
          'Administradores y quien creó la OT', recipients_fixed=True),
    Event('purchase_requested', 'inventario', 'Compra solicitada', 'Se solicitó una orden de compra para que se ordene al proveedor.',
          'Compras (administradores y supervisores)', target_roles='admin,supervisor'),
    Event('purchase_received', 'inventario', 'Material recibido', 'El almacén recibió material de una orden de compra.',
          'Quien la solicitó y el técnico de la OT ligada', recipients_fixed=True),
    # --- Equipos y herramientas
    Event('equipment_life_critical', 'equipos', 'Vida útil baja de un equipo', 'La vida útil restante de un equipo bajó del umbral.',
          'Supervisores y administradores', email_mode='digest', threshold=('Vida restante menor a', '%', 10),
          repeat_hours=168, target_roles='supervisor,admin'),
    Event('tool_calibration_due', 'equipos', 'Calibración por vencer', 'Una herramienta o instrumento está por vencer su calibración.',
          'Supervisores y administradores', email_mode='digest', threshold=('Días de anticipación', 'días', 7),
          repeat_hours=168, target_roles='supervisor,admin'),
    Event('tool_checkout_overdue', 'equipos', 'Herramienta prestada sin devolver',
          'Una herramienta lleva demasiados días prestada.', 'Quien la tiene y supervisores',
          threshold=('Días prestada', 'días', 3), repeat_hours=24, target_roles='supervisor'),
    # --- Seguridad
    Event('safety_lockout_applied', 'seguridad', 'Bloqueo LOTO aplicado', 'Un técnico aplicó candados y etiquetas antes de intervenir.',
          'Supervisores', mandatory=True, target_roles='supervisor'),
    # --- Aprobaciones y responsables
    Event('workflow_approval', 'aprobaciones', 'Aprobación pendiente', 'Un documento espera tu aprobación o liberación.',
          'Aprobadores del flujo', recipients_fixed=True),
    Event('unassigned_reminder', 'aprobaciones', 'Registros sin responsable', 'Resumen de registros que esperan responsable.',
          'Supervisores y administradores', email_mode='digest', recipients_fixed=True),
    # --- Personal
    Event('training_scheduled', 'personal', 'Capacitación programada', 'Te convocaron a una sesión de capacitación.',
          'Las personas convocadas', recipients_fixed=True),
    # --- Sistema
    Event('mail_failed', 'sistema', 'Correos no entregados', 'El servidor de correo rechazó o no entregó mensajes.',
          'Administradores', mandatory=True, email_default=False, repeat_hours=6, recipients_fixed=True),
    Event('backup_failed', 'sistema', 'Respaldo automático fallido', 'El respaldo diario no se pudo generar.',
          'Administradores', mandatory=True, repeat_hours=12, target_roles='admin'),
    Event('admin_succession', 'sistema', 'Sucesión de administradores', 'Cambió quién administra SAMI.',
          'Administradores', mandatory=True, recipients_fixed=True),
]
BY_KEY = {e.key: e for e in EVENTS}


def event(key):
    return BY_KEY.get(key)


def sync_rules():
    """Crea las reglas que falten y mantiene al día nombre, descripción y módulo de las existentes."""
    from app import db
    from app.models.notification_rule import NotificationRule
    existing = {r.event_type: r for r in NotificationRule.query.all()}
    created = 0
    for ev in EVENTS:
        rule = existing.get(ev.key)
        if rule is None:
            rule = NotificationRule(event_type=ev.key, is_active=True, is_customizable=not ev.recipients_fixed,
                                    throttling_hours=ev.repeat_hours, target_roles=ev.target_roles,
                                    allow_in_app=True, allow_email=True, email_default=ev.email_default,
                                    email_mode=ev.email_mode, mandatory=ev.mandatory)
            if ev.threshold:
                rule.threshold_value, rule.threshold_unit = ev.threshold[2], ev.threshold[1]
            db.session.add(rule)
            created += 1
        rule.name, rule.description, rule.module = ev.name, ev.description, ev.module
        # valores nuevos (columnas 2.21) en reglas anteriores: se llenan una vez con lo recomendado
        if rule.allow_in_app is None:
            rule.allow_in_app = True
        if rule.allow_email is None:
            rule.allow_email = True
        if rule.email_default is None:
            rule.email_default = ev.email_default
        if rule.email_mode is None:
            rule.email_mode = ev.email_mode
        if rule.mandatory is None:
            rule.mandatory = ev.mandatory
        if ev.threshold and rule.threshold_value is None:
            rule.threshold_value, rule.threshold_unit = ev.threshold[2], ev.threshold[1]
    db.session.commit()
    return created


def grouped_rules(active_only=False):
    """[(módulo, nombre, icono, [(evento, regla)])] en el orden del catálogo (sólo avisos vigentes)."""
    from app.models.notification_rule import NotificationRule
    rules = {r.event_type: r for r in NotificationRule.query.all()}
    out = []
    for key, name, icon in MODULES:
        items = [(ev, rules[ev.key]) for ev in EVENTS if ev.module == key and ev.key in rules
                 and (rules[ev.key].is_active or not active_only)]
        if items:
            out.append((key, name, icon, items))
    return out
