"""Motor de flujos de trabajo tipo SAP PM.

* Estatus de sistema por documento (CRTD, REL, INPR, TECO, CLSD…) y de usuario (PEND.APROB, RECHAZ, APROB).
* Estrategias de liberación: la primera definición activa (por ``sequence``) cuyas condiciones se
  cumplen exige aprobación por niveles. Un documento con flujo pendiente o rechazado no puede avanzar.
* Si el monto de un documento ya liberado aumenta, se exige liberarlo de nuevo (como SAP).
"""
from datetime import datetime, timedelta
from decimal import Decimal

from flask import url_for

from app import db
from app.blueprints.workflows.models import (DOC_TYPES, PRIORITY_RANK, WorkflowAction, WorkflowDefinition,
                                             WorkflowInstance, WorkflowStep)

EVENT_TYPE = 'workflow_approval'

# ---------------------------------------------------------------------------
# Estatus tipo SAP
# ---------------------------------------------------------------------------
STATUS_INFO = {
    'CRTD': ('Creado (sin liberar)', 'secondary'),
    'REL': ('Liberado', 'primary'),
    'INPR': ('En ejecución', 'info'),
    'TECO': ('Cierre técnico', 'success'),
    'CLSD': ('Cerrado', 'dark'),
    'CNCL': ('Cancelado', 'danger'),
    'APRB': ('Aprobado', 'primary'),
    'DLFL': ('Borrado', 'danger'),
    'OSNO': ('Aviso abierto', 'warning'),
    'NOPR': ('Aviso en tratamiento', 'info'),
    'ORAS': ('Orden asignada', 'primary'),
    'NOCO': ('Aviso concluido', 'success'),
    'PEND.APROB': ('Pendiente de aprobación', 'warning'),
    'RECHAZ': ('Rechazado en aprobación', 'danger'),
    'APROB': ('Aprobado en flujo', 'success'),
}


def latest_instance(doc_type, doc_id):
    return (WorkflowInstance.query.filter_by(doc_type=doc_type, doc_id=doc_id)
            .order_by(WorkflowInstance.id.desc()).first())


def system_status(doc_type, obj):
    """Devuelve (estatus_de_sistema, estatus_de_usuario) como listas de códigos."""
    if obj is None:
        return [], []
    inst = latest_instance(doc_type, obj.id) if doc_type in DOC_TYPES else None
    blocked = bool(inst and inst.state in ('pending', 'rejected'))
    user = []
    if inst:
        user.append({'pending': 'PEND.APROB', 'rejected': 'RECHAZ', 'approved': 'APROB'}.get(inst.state, ''))
    user = [u for u in user if u]
    system = []
    if doc_type == 'work_order':
        status = obj.status or 'open'
        if status == 'cancelled':
            system = ['CNCL']
        elif status == 'closed':
            system = ['TECO', 'CLSD']
        elif status == 'completed':
            system = ['TECO']
        elif status == 'in_progress' or obj.start_date:
            system = ['REL', 'INPR']
        else:
            system = ['CRTD'] if blocked else ['REL']
    elif doc_type == 'incident':
        system = [{'new': 'OSNO', 'review': 'NOPR', 'converted': 'ORAS', 'closed': 'NOCO',
                   'discarded': 'NOCO'}.get(obj.status, 'OSNO')]
    elif doc_type == 'external_service':
        if getattr(obj, 'is_deleted', False):
            system = ['DLFL']
        elif obj.status == 'finalizado':
            system = ['TECO']
        elif blocked:
            system = ['CRTD']
        elif obj.start_date and obj.start_date <= datetime.utcnow().date():
            system = ['APRB', 'INPR']
        else:
            system = ['APRB']
    return system, user


def status_badges(doc_type, obj):
    system, user = system_status(doc_type, obj)
    return [(code, *STATUS_INFO.get(code, (code, 'secondary')), 'sistema') for code in system] + \
           [(code, *STATUS_INFO.get(code, (code, 'secondary')), 'usuario') for code in user]


# ---------------------------------------------------------------------------
# Datos del documento para evaluar condiciones
# ---------------------------------------------------------------------------
def doc_amount(doc_type, obj):
    """(monto en moneda base o None, nota)."""
    from app.services import money
    if doc_type == 'external_service':
        if obj.cost is None:
            return Decimal(0), ''
        conv = money.to_base(obj.cost, obj.currency_code, on_date=obj.start_date,
                             stored_rate=obj.exchange_rate_to_base)
        if not conv.ok:
            return None, f'Falta tasa {obj.currency_code}→{money.base_code()} para {obj.start_date}'
        return conv.amount, '' if conv.method == 'same' else f'{money.fmt(obj.cost, obj.currency_code)} · {conv.label}'
    if doc_type == 'work_order':
        try:
            from app.services.costs import order_cost
            total = order_cost(obj).total
            return total.amount, total.note()
        except Exception:
            return Decimal(0), ''
    return None, ''


def doc_priority(doc_type, obj):
    """Prioridad: la de la incidencia de origen; si no, por criticidad del equipo (A alta, B media, C baja)."""
    if doc_type == 'work_order':
        try:
            from app.blueprints.incidents.models import Incident
            inc = Incident.query.filter_by(work_order_id=obj.id).first()
            if inc:
                return inc.priority
        except Exception:
            pass
        crit = (obj.equipment.criticality or '').upper() if obj.equipment else ''
        return {'A': 'high', 'B': 'medium', 'C': 'low'}.get(crit, 'medium')
    if doc_type == 'external_service':
        crit = (obj.equipment.criticality or '').upper() if getattr(obj, 'equipment', None) else ''
        return {'A': 'high', 'B': 'medium', 'C': 'low'}.get(crit)
    return None


def doc_label(doc_type, obj):
    if doc_type == 'work_order':
        return f'{obj.number} · {(obj.problem_description or "").strip()[:80]}'
    if doc_type == 'external_service':
        return f'{obj.code} · {obj.title[:80]}'
    return f'{doc_type} #{obj.id}'


def doc_url(doc_type, doc_id):
    try:
        if doc_type == 'work_order':
            return url_for('work_orders.view_order', id=doc_id)
        if doc_type == 'external_service':
            return url_for('external_services.view_service', id=doc_id)
    except Exception:
        return None
    return None


def load_doc(doc_type, doc_id):
    if doc_type == 'work_order':
        from app.models.work_order import WorkOrder
        return db.session.get(WorkOrder, doc_id)
    if doc_type == 'external_service':
        from app.blueprints.external_services.models import ExternalService
        return db.session.get(ExternalService, doc_id)
    return None


def matches(definition, doc_type, obj, amount=None):
    if definition.doc_type != doc_type or not definition.steps:
        return False
    if doc_type == 'work_order' and getattr(obj, 'work_type', 'corrective') != 'corrective' and not definition.work_type:
        return False  # por defecto sólo correctivas
    if definition.work_type and getattr(obj, 'work_type', None) != definition.work_type:
        return False
    if definition.min_amount is not None:
        if amount is None:  # monto desconocido (falta tasa): por seguridad, requiere aprobación
            pass
        elif amount < Decimal(str(definition.min_amount)):
            return False
    if definition.min_priority:
        prio = doc_priority(doc_type, obj)
        if PRIORITY_RANK.get(prio or '', 0) < PRIORITY_RANK.get(definition.min_priority, 0):
            return False
    if definition.equipment_criticality:
        allowed = {c.strip().upper() for c in definition.equipment_criticality.split(',') if c.strip()}
        equipment = getattr(obj, 'equipment', None)
        if not equipment or (equipment.criticality or '').upper() not in allowed:
            return False
    return True


def find_definition(doc_type, obj, amount=None):
    for definition in (WorkflowDefinition.query.filter_by(doc_type=doc_type, is_active=True)
                       .order_by(WorkflowDefinition.sequence, WorkflowDefinition.id)):
        if matches(definition, doc_type, obj, amount):
            return definition
    return None


# ---------------------------------------------------------------------------
# Aprobadores
# ---------------------------------------------------------------------------
def _profile_key(user):
    from app.core.models import UserProfile
    link = UserProfile.query.filter_by(user_id=user.id).first()
    if link and link.profile and link.profile.is_active:
        return link.profile.key
    return user.role


def step_approvers(step):
    from app.models.user import User
    if step is None:
        return []
    if step.approver_user_id:
        user = db.session.get(User, step.approver_user_id)
        return [user] if user and user.is_active else []
    if step.approver_profile:
        return [u for u in User.query.filter_by(is_active=True).all() if _profile_key(u) == step.approver_profile]
    return []


def is_approver(instance, user):
    if instance.state != 'pending' or not user or not getattr(user, 'is_authenticated', True):
        return False
    if user.role == 'admin':
        return True
    if instance.delegated_to_id and instance.delegated_to_id == user.id:
        return True
    step = instance.current_step
    if step is None:
        return False
    if step.approver_user_id:
        return step.approver_user_id == user.id
    return bool(step.approver_profile) and _profile_key(user) == step.approver_profile


def pending_for(user):
    items = WorkflowInstance.query.filter_by(state='pending').order_by(WorkflowInstance.created_at).all()
    return [i for i in items if is_approver(i, user)]


# ---------------------------------------------------------------------------
# Ciclo de vida
# ---------------------------------------------------------------------------
def _ensure_rule():
    from app.models.notification_rule import NotificationRule
    if not NotificationRule.query.filter_by(event_type=EVENT_TYPE).first():
        rule = NotificationRule(name='Aprobación requerida (flujo de trabajo)',
                                description='Documento pendiente de liberación/aprobación o resultado del flujo',
                                event_type=EVENT_TYPE, is_active=True, throttling_hours=0,
                                target_roles='', is_customizable=True)
        db.session.add(rule)
        db.session.commit()


def _notify(users, title, message, instance):
    from app.notifications_helper import create_notification
    try:
        _ensure_rule()
        link = None
        try:
            link = url_for('workflows.inbox', _external=True)
        except Exception:
            pass
        for user in {u.id: u for u in users if u}.values():
            create_notification(user_id=user.id, title=title, message=message, event_type=EVENT_TYPE,
                                related_id=instance.id, link=link)
    except Exception:
        db.session.rollback()


def _audit(action, details):
    try:
        from app.core.access import audit
        audit('workflows', action, details)
    except Exception:
        db.session.rollback()


def _log(instance, user, action, comment=None, target=None):
    db.session.add(WorkflowAction(instance_id=instance.id, level=instance.current_level,
                                  user_id=getattr(user, 'id', None), action=action, comment=comment,
                                  target_user_id=getattr(target, 'id', None)))


def start_if_required(doc_type, obj, user=None):
    """Inicia el flujo si alguna estrategia activa aplica. Devuelve la instancia (nueva o vigente) o None."""
    if obj is None or doc_type not in DOC_TYPES:
        return None
    seed_examples()
    current = latest_instance(doc_type, obj.id)
    if current and current.state == 'pending':
        return current
    amount, note = doc_amount(doc_type, obj)
    if current and current.state == 'approved':
        # Re-liberación sólo si el monto aumentó respecto de lo aprobado
        if amount is None or current.amount_base is None or amount <= Decimal(str(current.amount_base)):
            return None
    definition = find_definition(doc_type, obj, amount)
    if definition is None:
        return None
    instance = WorkflowInstance(doc_type=doc_type, doc_id=obj.id, definition_id=definition.id, state='pending',
                                current_level=definition.steps[0].level, amount_base=amount, amount_note=note[:200] if note else None,
                                doc_label=doc_label(doc_type, obj)[:200], requested_by_id=getattr(user, 'id', None),
                                level_started_at=datetime.utcnow())
    db.session.add(instance)
    db.session.flush()
    _log(instance, user, 'restart' if current and current.state == 'approved' else 'start',
         f'Estrategia "{definition.name}" ({definition.conditions_text})')
    db.session.commit()
    _notify(step_approvers(instance.current_step), f'🔔 Aprobación requerida: {instance.doc_label[:60]}',
            f'{DOC_TYPES[doc_type]} requiere tu aprobación (nivel {instance.current_level}: '
            f'{instance.current_step.name}).', instance)
    _audit('Flujo iniciado', f'{instance.doc_label} · {definition.name}')
    return instance


def can_proceed(doc_type, obj):
    """False si el documento tiene una aprobación pendiente o fue rechazado."""
    if obj is None:
        return True
    inst = latest_instance(doc_type, obj.id)
    return not (inst and inst.state in ('pending', 'rejected'))


class WorkflowError(ValueError):
    pass


def approve(instance, user, comment=None):
    if not is_approver(instance, user):
        raise WorkflowError('No eres aprobador del nivel actual de este documento.')
    step = instance.current_step
    _log(instance, user, 'approve', comment)
    db.session.flush()
    approvals = {a.user_id for a in instance.actions if a.action == 'approve' and a.level == instance.current_level}
    required = step.required_approvals if step else 1
    if user.role != 'admin' and len(approvals) < required:
        db.session.commit()
        return instance
    levels = [s.level for s in instance.definition.steps] if instance.definition else []
    higher = [lv for lv in levels if lv > instance.current_level]
    if higher:
        instance.current_level = min(higher)
        instance.delegated_to_id = None
        instance.level_started_at = datetime.utcnow()
        db.session.commit()
        _notify(step_approvers(instance.current_step), f'🔔 Aprobación requerida: {instance.doc_label[:60]}',
                f'Pasó al nivel {instance.current_level}: {instance.current_step.name}.', instance)
    else:
        instance.state = 'approved'
        instance.closed_at = datetime.utcnow()
        db.session.commit()
        _notify([instance.requested_by], f'✅ Aprobado: {instance.doc_label[:60]}',
                'El documento fue liberado y puede continuar.', instance)
    _audit('Aprobación', f'{instance.doc_label} · nivel {step.level if step else "?"} · {user.username}')
    return instance


def reject(instance, user, comment):
    if not (comment or '').strip():
        raise WorkflowError('El motivo del rechazo es obligatorio.')
    if not is_approver(instance, user):
        raise WorkflowError('No eres aprobador del nivel actual de este documento.')
    _log(instance, user, 'reject', comment)
    instance.state = 'rejected'
    instance.closed_at = datetime.utcnow()
    db.session.commit()
    _notify([instance.requested_by], f'⛔ Rechazado: {instance.doc_label[:60]}', f'Motivo: {comment}', instance)
    _audit('Rechazo', f'{instance.doc_label} · {user.username}: {comment}')
    return instance


def delegate(instance, user, target):
    step = instance.current_step
    if not is_approver(instance, user):
        raise WorkflowError('No eres aprobador del nivel actual.')
    if step and not step.allow_delegation and user.role != 'admin':
        raise WorkflowError('Este nivel no permite delegar.')
    if target is None or not target.is_active:
        raise WorkflowError('Usuario destino inválido.')
    instance.delegated_to_id = target.id
    _log(instance, user, 'delegate', None, target)
    db.session.commit()
    _notify([target], f'🔔 Te delegaron una aprobación: {instance.doc_label[:60]}',
            f'{user.username} te delegó el nivel {instance.current_level}.', instance)
    return instance


def comment(instance, user, text):
    if not (text or '').strip():
        raise WorkflowError('Escribe un comentario.')
    _log(instance, user, 'comment', text)
    db.session.commit()


def restart(doc_type, obj, user):
    """Volver a solicitar liberación de un documento rechazado (tras corregirlo)."""
    inst = latest_instance(doc_type, obj.id)
    if inst and inst.state == 'rejected':
        inst.state = 'cancelled'
        db.session.commit()
    return start_if_required(doc_type, obj, user)


def escalate_overdue():
    """Para el scheduler: avisa a administradores de niveles que exceden sus días de escalamiento."""
    from app.models.user import User
    now = datetime.utcnow()
    count = 0
    for inst in WorkflowInstance.query.filter_by(state='pending').all():
        step = inst.current_step
        if not step or not step.escalate_days or inst.escalated_level == inst.current_level:
            continue
        if inst.level_started_at and now - inst.level_started_at >= timedelta(days=step.escalate_days):
            inst.escalated_level = inst.current_level
            _log(inst, None, 'escalate', f'Sin respuesta en {step.escalate_days} día(s)')
            db.session.commit()
            admins = User.query.filter_by(role='admin', is_active=True).all()
            _notify(admins + step_approvers(step), f'⏰ Aprobación vencida: {inst.doc_label[:60]}',
                    f'El nivel {inst.current_level} ({step.name}) lleva más de {step.escalate_days} día(s).', inst)
            count += 1
    return count


# ---------------------------------------------------------------------------
# Estrategias de ejemplo (inactivas)
# ---------------------------------------------------------------------------
def seed_examples():
    from app.models.setting import Setting
    try:
        if Setting.get('workflows.examples_seeded'):
            return
        if not WorkflowDefinition.query.first():
            ext = WorkflowDefinition(name='Servicio externo de alto monto', doc_type='external_service',
                                     description='Servicios externos de $20,000 MXN o más requieren doble aprobación.',
                                     is_active=False, sequence=10, min_amount=Decimal('20000'))
            ext.steps = [WorkflowStep(level=1, name='Visto bueno del supervisor', approver_profile='supervisor',
                                      escalate_days=2),
                         WorkflowStep(level=2, name='Autorización de administración', approver_profile='admin',
                                      escalate_days=3)]
            ot = WorkflowDefinition(name='Liberación de OT de prioridad alta', doc_type='work_order',
                                    description='OTs correctivas de prioridad alta (o equipo crítico A) se liberan '
                                                'por el supervisor antes de iniciarse.',
                                    is_active=False, sequence=10, min_priority='high', work_type='corrective')
            ot.steps = [WorkflowStep(level=1, name='Liberación del supervisor', approver_profile='supervisor',
                                     escalate_days=1)]
            db.session.add_all([ext, ot])
            db.session.commit()
        Setting.set('workflows.examples_seeded', '1')
    except Exception:
        db.session.rollback()
