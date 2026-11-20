from collections import OrderedDict

from app import db
from app.blueprints.tools.models import ActivityTool, Tool, ToolUsage


def tools_for_activities(activities):
    """Herramientas requeridas por un conjunto de actividades, agregadas por herramienta.

    Incluye también el texto libre histórico (PreventiveActivity.tools_required).
    """
    result = OrderedDict()
    legacy = []
    ids = [a.id for a in activities]
    if ids:
        links = ActivityTool.query.filter(ActivityTool.activity_id.in_(ids)).all()
        by_activity = {a.id: a for a in activities}
        for link in links:
            tool = link.tool
            if not tool or not tool.is_active:
                continue
            entry = result.setdefault(tool.id, {'tool': tool, 'quantity': 0, 'activities': []})
            entry['quantity'] = max(entry['quantity'], link.quantity or 1)
            entry['activities'].append(by_activity[link.activity_id].name)
    for act in activities:
        try:
            for item in act.get_tools():
                text = item if isinstance(item, str) else (item.get('name') if isinstance(item, dict) else None)
                if text and text not in legacy:
                    legacy.append(text)
        except Exception:
            if act.tools_required and act.tools_required not in legacy:
                legacy.append(act.tools_required)
    return {'tools': list(result.values()), 'legacy': legacy}


def record_usage_from_form(form, user_id, work_order_id=None, execution_log_id=None):
    """Registra confirmaciones del checklist: campos required_tool_ids y tool_ok_<id>."""
    ids = [int(x) for x in form.getlist('required_tool_ids') if str(x).isdigit()]
    for tool_id in ids:
        confirmed = form.get(f'tool_ok_{tool_id}') == '1'
        db.session.add(ToolUsage(tool_id=tool_id, user_id=user_id,
                                 usage_type='confirmed' if confirmed else 'not_available',
                                 work_order_id=work_order_id, execution_log_id=execution_log_id,
                                 notes=(form.get(f'tool_note_{tool_id}') or '')[:300] or None))
    return len(ids)


def checkout(tool, user_id, quantity=1, notes=None, work_order_id=None):
    quantity = max(1, int(quantity or 1))
    if tool.available_quantity < quantity:
        raise ValueError(f'Sólo hay {tool.available_quantity} disponible(s).')
    usage = ToolUsage(user_id=user_id, usage_type='checkout', quantity=quantity, notes=notes,
                      work_order_id=work_order_id)
    tool.usages.append(usage)  # mantiene la relación en memoria para recalcular disponibilidad
    db.session.flush()
    if tool.available_quantity <= 0:
        tool.status = 'in_use'
    db.session.commit()
    return usage


def checkin(usage, condition=None):
    from datetime import datetime
    usage.returned_at = datetime.utcnow()
    usage.returned_condition = condition or 'OK'
    tool = usage.tool
    db.session.flush()
    if tool.status == 'in_use' and tool.available_quantity > 0:
        tool.status = 'available'
    if condition and condition.lower().startswith(('dañ', 'dan', 'repar')):
        tool.status = 'repair'
    db.session.commit()


def suggest_code():
    last = Tool.query.filter(Tool.code.like('HER-%')).order_by(Tool.id.desc()).first()
    try:
        n = int(last.code.split('-')[1]) + 1 if last else 1
    except (IndexError, ValueError):
        n = Tool.query.count() + 1
    code = f'HER-{n:04d}'
    while Tool.query.filter_by(code=code).first():
        n += 1
        code = f'HER-{n:04d}'
    return code
