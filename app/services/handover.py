"""Entrega de pendientes: pasar el trabajo abierto de una persona a otra.

Sólo se mueve lo pendiente o vigente. El historial (quién ejecutó, aprobó, reportó o cerró) no se toca:
sigue a nombre de quien lo hizo.
"""
from app import db


def _work_orders(uid):
    from app.models.work_order import WorkOrder
    return WorkOrder.query.filter(WorkOrder.assigned_to_id == uid, WorkOrder.closed_at.is_(None),
                                  WorkOrder.status.notin_(('completed', 'closed', 'cancelled')))


def _groups(uid):
    from app.models.frequency_group import FrequencyGroup
    return FrequencyGroup.query.filter_by(assigned_to_id=uid, is_active=True)


def _activities(uid):
    from app.models.activity_responsible import ActivityResponsible
    return ActivityResponsible.query.filter_by(user_id=uid)


def _areas(uid):
    from app.models.areas import AreaResponsible
    return AreaResponsible.query.filter_by(user_id=uid, is_active=True)


def _minute_tasks(uid):
    from app.blueprints.minutes.models import MinuteTask, TaskResponsible
    return (TaskResponsible.query.join(MinuteTask, MinuteTask.id == TaskResponsible.task_id)
            .filter(TaskResponsible.user_id == uid, MinuteTask.status != 'completed',
                    MinuteTask.is_deleted.isnot(True)))


def _approval_steps(uid):
    from app.blueprints.workflows.models import WorkflowStep
    return WorkflowStep.query.filter_by(approver_user_id=uid)


def _approvals(uid):
    from app.blueprints.workflows.models import WorkflowInstance
    return WorkflowInstance.query.filter_by(delegated_to_id=uid, state='pending')


def _alerts(uid):
    from app.blueprints.line_stops.models import CustomAlertRecipient
    return CustomAlertRecipient.query.filter_by(user_id=uid)


# clave, etiqueta, explicación, consulta, columna, columnas que no deben repetirse para el receptor
KINDS = [
    ('work_orders', 'Órdenes de trabajo abiertas', 'Asignadas a esta persona y sin cerrar.', _work_orders,
     'assigned_to_id', ()),
    ('groups', 'Grupos preventivos', 'Grupos activos donde es la persona responsable.', _groups,
     'assigned_to_id', ()),
    ('activities', 'Actividades preventivas', 'Actividades donde aparece como responsable.', _activities,
     'user_id', ('activity_id',)),
    ('areas', 'Responsable de área', 'Líder, supervisor o gerente de un área.', _areas,
     'user_id', ('area_id', 'position')),
    ('minute_tasks', 'Tareas de minutas', 'Compromisos de reuniones sin terminar.', _minute_tasks,
     'user_id', ('task_id',)),
    ('approval_steps', 'Niveles de aprobación', 'Flujos donde es quien debe aprobar.', _approval_steps,
     'approver_user_id', ()),
    ('approvals', 'Aprobaciones delegadas', 'Solicitudes pendientes que le delegaron.', _approvals,
     'delegated_to_id', ()),
    ('alerts', 'Alertas de paros', 'Alertas personalizadas que recibe.', _alerts,
     'user_id', ('alert_id',)),
]




def pending(user):
    """[{key, label, help, count}] de lo que tiene a su nombre."""
    rows = []
    for key, label, help_text, query, _, _ in KINDS:
        rows.append({'key': key, 'label': label, 'help': help_text, 'count': query(user.id).count()})
    return rows


def loans(user):
    """Herramienta prestada: no se traspasa sola, alguien tiene que devolverla físicamente."""
    from app.blueprints.tools.models import ToolUsage
    return ToolUsage.query.filter_by(user_id=user.id, usage_type='checkout', returned_at=None).all()


def transfer(source, target, keys):
    """Pasa a ``target`` lo elegido. Devuelve {clave: cantidad}."""
    moved = {}
    for key, _, _, query, column, unique in KINDS:
        if key not in keys:
            continue
        count = 0
        for row in query(source.id).all():
            if unique:
                same = {c: getattr(row, c) for c in unique}
                if type(row).query.filter_by(**{column: target.id}, **same).first():
                    db.session.delete(row)  # la otra persona ya lo tenía: no se duplica
                    count += 1
                    continue
            setattr(row, column, target.id)
            count += 1
        moved[key] = count
    db.session.commit()
    return moved
