"""Consultas de datos del asistente: cada intención tiene palabras clave y una consulta fija (ORM, nunca SQL armado
con el texto del usuario) que respeta los permisos de quien pregunta.

Para agregar una pregunta nueva: una función que reciba (pregunta_sin_acentos, usuario) y regrese (texto, enlaces) o
None si no aplica, y una entrada en INTENTS con sus palabras clave.
"""
import re
from collections import Counter
from datetime import date, datetime, timedelta

from app.services.assistant_kb import fold

OPEN = ('open', 'assigned', 'in_progress')
STATUS = {'open': 'abierta', 'assigned': 'asignada', 'in_progress': 'en ejecución', 'completed': 'por validar', 'closed': 'cerrada',
          'cancelled': 'cancelada'}


def _can(user, module, action='ver'):
    try:
        return bool(user is None or user.can(module, action))
    except Exception:   # noqa: BLE001
        return False


def _url(endpoint, **kw):
    try:
        from flask import url_for
        return url_for(endpoint, **kw)
    except Exception:   # noqa: BLE001
        return None


def _who(u):
    return (u.full_name or u.username) if u else '—'


def _bullets(items):
    return '\n'.join('• ' + i for i in items)


def _month_bounds():
    now = datetime.utcnow()
    return datetime(now.year, now.month, 1), now


def _words(q):
    stop = {'como', 'donde', 'que', 'cual', 'cuales', 'para', 'por', 'con', 'una', 'uno', 'los', 'las', 'del', 'esta', 'este', 'hay',
            'tengo', 'quiero', 'puedo', 'sami', 'cuanto', 'cuanta', 'cuantos', 'cuantas', 'dime', 'muestrame', 'ver', 'el', 'la', 'de',
            'en', 'mi', 'mis', 'me', 'se', 'es', 'esta', 'estan', 'tiene', 'tienen', 'queda', 'quedan', 'hoy', 'ahorita', 'equipo',
            'refaccion', 'refacciones', 'existencia', 'stock', 'inventario', 'donde', 'ubicacion', 'guardada', 'guardado', 'esta'}
    return [w for w in re.findall(r'[\w\-/]{3,}', q) if w not in stop]


# ---------------------------------------------------------------------------------------------------------
# Órdenes de trabajo
# ---------------------------------------------------------------------------------------------------------
def order_by_folio(q, user):
    from app.models.work_order import WorkOrder
    m = re.search(r'\b((?:[a-z0-9]+-)*(?:ot|pre-g|mue|var)[- ]?\d{2,})\b', q)
    if not m or not _can(user, 'work_orders'):
        return None
    token = m.group(1).replace(' ', '').upper()
    o = WorkOrder.query.filter(WorkOrder.number.ilike(f'%{token}%')).first()
    if not o:
        return f'No encontré la orden {token}.', []
    text = (f'**{o.number}** · {STATUS.get(o.status, o.status)}{" · " + o.priority_level if o.priority_level else ""}\n'
            f'• Equipo: {o.equipment.code + " " + o.equipment.name if o.equipment else "—"}\n• Qué: {(o.problem_description or "")[:160]}\n'
            f'• Técnico: {_who(o.assigned_to)}\n• Creada: {o.created_at:%d/%m/%Y %H:%M}'
            + (f'\n• Terminada: {o.completion_date:%d/%m/%Y %H:%M}' if o.completion_date else '')
            + (f'\n• Para el: {o.priority_due_at:%d/%m/%Y %H:%M}' if o.priority_due_at and o.status in OPEN else ''))
    return text, [{'label': o.number, 'url': _url('work_orders.view_order', id=o.id)}]


def my_orders(q, user):
    from app.models.work_order import WorkOrder
    if user is None or not _can(user, 'work_orders'):
        return None
    rows = WorkOrder.query.filter(WorkOrder.assigned_to_id == user.id, WorkOrder.status.in_(OPEN)).order_by(WorkOrder.priority_due_at.asc().nullslast()).all()
    if not rows:
        return 'No tienes órdenes abiertas asignadas. Revisa tus preventivos en **Mi trabajo**.', [{'label': 'Mi trabajo', 'url': _url('tableros.today')}]
    return (f'Tienes {len(rows)} orden(es) abiertas:\n' + _bullets(f'{o.number} · {STATUS.get(o.status)} · {o.equipment.code if o.equipment else ""} · {(o.problem_description or "")[:60]}' for o in rows[:10]),
            [{'label': 'Mi trabajo', 'url': _url('tableros.today')}] + [{'label': o.number, 'url': _url('work_orders.view_order', id=o.id)} for o in rows[:3]])


def late_orders(q, user):
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return None
    rows = WorkOrder.query.filter(WorkOrder.status.in_(OPEN), WorkOrder.priority_due_at < datetime.utcnow()).order_by(WorkOrder.priority_due_at).limit(12).all()
    if not rows:
        return 'No hay órdenes atrasadas: todas las abiertas están dentro de su fecha objetivo. 👍', []
    return (f'Órdenes atrasadas ({len(rows)}):\n' + _bullets(f'{o.number} · {o.priority_level or ""} · {o.equipment.code if o.equipment else ""} · debía estar el {o.priority_due_at:%d/%m %H:%M} · {_who(o.assigned_to)}' for o in rows),
            [{'label': o.number, 'url': _url('work_orders.view_order', id=o.id)} for o in rows[:3]])


def unassigned_orders(q, user):
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return None
    rows = WorkOrder.query.filter(WorkOrder.status.in_(OPEN), WorkOrder.assigned_to_id.is_(None)).order_by(WorkOrder.created_at).limit(12).all()
    if not rows:
        return 'Todas las órdenes abiertas tienen técnico asignado.', []
    return (f'Órdenes sin técnico ({len(rows)}):\n' + _bullets(f'{o.number} · {o.priority_level or "—"} · {o.equipment.code if o.equipment else ""} · {(o.problem_description or "")[:60]}' for o in rows),
            [{'label': 'Supervisión', 'url': _url('tableros.supervision')}])


def orders_to_validate(q, user):
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return None
    rows = WorkOrder.query.filter_by(status='completed').order_by(WorkOrder.completion_date).limit(12).all()
    if not rows:
        return 'No hay órdenes terminadas esperando validación.', []
    return (f'Órdenes terminadas por validar y cerrar ({len(rows)}):\n' + _bullets(f'{o.number} · {o.equipment.code if o.equipment else ""} · terminó {_who(o.assigned_to)}' for o in rows),
            [{'label': o.number, 'url': _url('work_orders.view_order', id=o.id)} for o in rows[:3]])


def open_orders(q, user):
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return None
    rows = WorkOrder.query.filter(WorkOrder.status.in_(OPEN)).all()
    if not rows:
        return 'No hay órdenes abiertas.', []
    c = Counter(o.status for o in rows)
    prio = Counter(o.priority_level or 'sin prioridad' for o in rows)
    top = sorted(rows, key=lambda o: (o.priority_due_at is None, o.priority_due_at or datetime.max))[:6]
    return (f'Hay **{len(rows)} órdenes abiertas** ({", ".join(f"{n} {STATUS[s]}" for s, n in c.items())}). Por prioridad: '
            + ', '.join(f'{k}: {v}' for k, v in sorted(prio.items())) + '.\nLas más urgentes:\n'
            + _bullets(f'{o.number} · {o.priority_level or ""} · {o.equipment.code if o.equipment else ""} · {(o.problem_description or "")[:55]}' for o in top),
            [{'label': 'Todas las órdenes', 'url': _url('work_orders.list_orders')}])


def technician_load(q, user):
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return None
    rows = WorkOrder.query.filter(WorkOrder.status.in_(OPEN), WorkOrder.assigned_to_id.isnot(None)).all()
    if not rows:
        return 'Ningún técnico tiene órdenes abiertas.', []
    c = Counter(_who(o.assigned_to) for o in rows)
    return 'Órdenes abiertas por técnico:\n' + _bullets(f'{name}: {n}' for name, n in c.most_common(12)), [{'label': 'Supervisión', 'url': _url('tableros.supervision')}]


# ---------------------------------------------------------------------------------------------------------
# Preventivo y autónomo
# ---------------------------------------------------------------------------------------------------------
def preventives(q, user):
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services.schedule_service import active_schedules_query
    if not _can(user, 'preventive'):
        return None
    now = datetime.utcnow()
    today_end = datetime(now.year, now.month, now.day) + timedelta(days=1)
    if 'semana' in q or 'proxim' in q:
        end, label = today_end + timedelta(days=6), 'en los próximos 7 días'
        rows = active_schedules_query().filter(PreventiveSchedule.next_due_date >= today_end, PreventiveSchedule.next_due_date < end)
    elif 'hoy' in q:
        rows, label = active_schedules_query().filter(PreventiveSchedule.next_due_date < today_end), 'para hoy (incluye vencidos)'
    else:
        rows, label = active_schedules_query().filter(PreventiveSchedule.next_due_date < now), 'vencidos'
    rows = rows.order_by(PreventiveSchedule.next_due_date).limit(15).all()
    if not rows:
        return f'No hay preventivos {label}. 👍', [{'label': 'Calendario', 'url': _url('preventive.calendar')}]
    return (f'Preventivos {label} ({len(rows)}):\n' + _bullets(f'{s.equipment.code} · {s.group.name} · {s.next_due_date:%d/%m/%Y}' for s in rows if s.equipment and s.group),
            [{'label': f'▶ Ejecutar {s.equipment.code}', 'url': _url('preventive.execute_group_for_equipment', group_id=s.group_id, equipment_id=s.equipment_id)}
             for s in rows[:3] if s.equipment] + [{'label': 'Mi trabajo', 'url': _url('tableros.today')}])


def autonomous_pending(q, user):
    if not _can(user, 'autonomous'):
        return None
    from app.blueprints.autonomous.services import get_pending_activities
    rows = get_pending_activities()
    if not rows:
        return 'No hay revisiones de autónomo pendientes.', []
    return (f'Autónomo pendiente ({len(rows)}):\n' + _bullets(f'{a.name}{" · " + a.equipment.code if a.equipment else ""}' for a, _ in rows[:12]),
            [{'label': 'Autónomo pendiente', 'url': _url('autonomous.pending')}])


# ---------------------------------------------------------------------------------------------------------
# Almacén y herramientas
# ---------------------------------------------------------------------------------------------------------
def _find_parts(q, limit=5):
    from app.blueprints.spare_parts.models import SparePart
    for w in sorted(_words(q), key=len, reverse=True):
        if w in {'material', 'materiales', 'minimo', 'almacen', 'comprar', 'falta', 'faltan', 'bajo', 'consumo', 'gasto', 'mes'}:
            continue
        parts = SparePart.query.filter(SparePart.name.ilike(f'%{w}%') | SparePart.code.ilike(f'%{w}%')).limit(limit).all()
        if parts:
            return parts
    return []


def stock(q, user):
    from app.blueprints.spare_parts.models import InventoryStock
    if not _can(user, 'spare_parts'):
        return None
    parts = _find_parts(q)
    if parts:
        lines, links = [], []
        for p in parts:
            stocks = InventoryStock.query.filter_by(spare_part_id=p.id).all()
            total = sum(float(s.current_stock or 0) for s in stocks)
            where = ', '.join(f'{s.warehouse or "General"}{" (" + s.location_shelf + ")" if s.location_shelf else ""}: {float(s.current_stock or 0):g}' for s in stocks) or 'sin existencias registradas'
            lines.append(f'{p.code} · {p.name}: **{total:g} {p.unit or ""}** — {where}')
            links.append({'label': p.code, 'url': _url('spare_parts.view', id=p.id)})
        return 'Existencias:\n' + _bullets(lines), links[:3]
    return low_stock(q, user)


def low_stock(q, user):
    from app.blueprints.spare_parts.models import InventoryStock
    if not _can(user, 'spare_parts'):
        return None
    rows = InventoryStock.query.filter(InventoryStock.minimum_stock > 0, InventoryStock.current_stock < InventoryStock.minimum_stock).limit(15).all()
    if not rows:
        return 'Ninguna refacción está por debajo de su mínimo.', [{'label': 'Existencias', 'url': _url('spare_parts.inventory')}]
    return ('Refacciones por debajo del mínimo (para comprar):\n' + _bullets(f'{s.spare_part.code} · {s.spare_part.name}: {float(s.current_stock or 0):g} de mínimo {float(s.minimum_stock or 0):g}' for s in rows if s.spare_part),
            [{'label': 'Reservas y faltantes', 'url': _url('spare_parts.shortages')}])


def consumption(q, user):
    from app import db
    from sqlalchemy import func
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.models import SparePart
    if not _can(user, 'spare_parts'):
        return None
    start, now = _month_bounds()
    rows = (db.session.query(SparePart.code, SparePart.name, SparePart.unit, func.sum(ConsumptionRecord.quantity))
            .join(ConsumptionRecord, ConsumptionRecord.spare_part_id == SparePart.id)
            .filter(ConsumptionRecord.created_at >= start).group_by(SparePart.id)
            .order_by(func.sum(ConsumptionRecord.quantity).desc()).limit(10).all())
    if not rows:
        return 'Este mes todavía no hay consumos de material registrados.', []
    return ('Lo que más se ha consumido este mes:\n' + _bullets(f'{c} · {n}: {float(qty):g} {u or ""}' for c, n, u, qty in rows),
            [{'label': 'Consumo de materiales', 'url': _url('consumables.report')}])


def tools_out(q, user):
    from app.blueprints.tools.models import Tool, ToolUsage
    if not _can(user, 'tools'):
        return None
    if 'calibr' in q:
        rows = Tool.query.filter(Tool.requires_calibration.is_(True), Tool.calibration_due.isnot(None),
                                 Tool.calibration_due <= date.today() + timedelta(days=30)).order_by(Tool.calibration_due).all()
        if not rows:
            return 'Ninguna herramienta tiene la calibración vencida ni por vencer en 30 días.', []
        return ('Calibraciones vencidas o por vencer (30 días):\n' + _bullets(f'{t.code} · {t.name}: {t.calibration_due:%d/%m/%Y}' + (' (vencida)' if t.calibration_due < date.today() else '') for t in rows),
                [{'label': 'Herramientas', 'url': _url('tools.index')}])
    rows = ToolUsage.query.filter(ToolUsage.usage_type == 'checkout', ToolUsage.returned_at.is_(None)).order_by(ToolUsage.created_at).all()
    if not rows:
        return 'No hay herramientas prestadas en este momento.', []
    from app.blueprints.tools.models import Tool as T
    names = {t.id: t for t in T.query.filter(T.id.in_([r.tool_id for r in rows]))}
    return ('Herramientas prestadas:\n' + _bullets(f'{names[r.tool_id].code} · {names[r.tool_id].name}: {_who(r.user)} desde {r.created_at:%d/%m %H:%M}' for r in rows if r.tool_id in names),
            [{'label': 'Herramientas', 'url': _url('tools.index')}])


# ---------------------------------------------------------------------------------------------------------
# Equipos, fallas, paros, servicios
# ---------------------------------------------------------------------------------------------------------
def find_equipment(q, user, limit=3):
    from sqlalchemy import func, or_
    from app.models.equipment import Equipment
    if not _can(user, 'equipment'):
        return []
    found = []
    for w in sorted(_words(q), key=len, reverse=True):
        for e in Equipment.query.filter(or_(Equipment.code.ilike(f'%{w}%'), Equipment.name.ilike(f'%{w}%'))).order_by(func.length(Equipment.code)).limit(limit):
            if e not in found:
                found.append(e)
        if found:
            break
    return found[:limit]


def equipment_status(q, user):
    from app.models.work_order import WorkOrder
    eqs = find_equipment(q, user)
    if not eqs:
        return None
    lines, links = [], []
    for e in eqs:
        open_n = WorkOrder.query.filter(WorkOrder.equipment_id == e.id, WorkOrder.status.in_(OPEN)).count()
        last = WorkOrder.query.filter(WorkOrder.equipment_id == e.id).order_by(WorkOrder.created_at.desc()).limit(3).all()
        fails = WorkOrder.query.filter(WorkOrder.equipment_id == e.id, WorkOrder.work_type == 'corrective',
                                       WorkOrder.created_at >= datetime.utcnow() - timedelta(days=90)).count()
        txt = (f'**{e.code} · {e.name}**: {e.status or "—"}, criticidad {e.criticality or "—"}, {open_n} OT abiertas, {fails} correctivos en 90 días'
               + (f', horómetro {e.last_counter_value:g} h' if e.last_counter_value else '') + '.')
        if last:
            txt += ' Últimas órdenes: ' + '; '.join(f'{o.number} ({STATUS.get(o.status, o.status)}) {(o.problem_description or "")[:40]}' for o in last)
        lines.append(txt)
        links.append({'label': e.code, 'url': _url('equipment.view_equipment', id=e.id)})
    return '\n'.join(lines), links


def worst_equipment(q, user):
    from app import db
    from sqlalchemy import func
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return None
    rows = (db.session.query(Equipment.code, Equipment.name, func.count(WorkOrder.id), func.coalesce(func.sum(WorkOrder.downtime_hours), 0))
            .join(WorkOrder, WorkOrder.equipment_id == Equipment.id)
            .filter(WorkOrder.work_type == 'corrective', WorkOrder.created_at >= datetime.utcnow() - timedelta(days=90))
            .group_by(Equipment.id).order_by(func.count(WorkOrder.id).desc()).limit(8).all())
    if not rows:
        return 'No hay correctivos en los últimos 90 días.', []
    return ('Equipos con más fallas (90 días):\n' + _bullets(f'{c} · {n}: {k} fallas, {float(h or 0):.1f} h de paro' for c, n, k, h in rows),
            [{'label': 'Confiabilidad', 'url': _url('ram_dashboard.index')}])


def incidents(q, user):
    from app.blueprints.incidents.models import OPEN_STATUSES, Incident
    if not _can(user, 'incidents'):
        return None
    rows = Incident.query.filter(Incident.status.in_(OPEN_STATUSES)).order_by(Incident.created_at.desc()).limit(12).all()
    if not rows:
        return 'No hay avisos esperando atención.', []
    return (f'Avisos sin atender ({len(rows)}):\n' + _bullets(f'{i.number} · {i.title} · {i.equipment.code if i.equipment else (i.location or "")}' + (' · afecta producción' if i.affects_production else '') for i in rows),
            [{'label': 'Avisos por atender', 'url': _url('incidents.index')}])


def line_stops(q, user):
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    if not _can(user, 'line_stops'):
        return None
    active = LineStop.query.filter(LineStop.resolved_at.is_(None), LineStop.status.in_((LineStopStatus.PENDING, LineStopStatus.CONFIRMED))).limit(8).all()
    start, _ = _month_bounds()
    month = LineStop.query.filter(LineStop.started_at >= start).count()
    text = (('Paros activos:\n' + _bullets(f'{s.area} · desde {s.started_at:%d/%m %H:%M} · {s.initial_comment or ""}' for s in active)) if active else 'No hay paros de línea activos.')
    return text + f'\nEste mes van {month} paro(s) registrados.', [{'label': 'Paros de línea', 'url': _url('line_stops.list_stops')}]


def external_services(q, user):
    from app.blueprints.external_services.models import ExternalService
    if not _can(user, 'external_services'):
        return None
    rows = ExternalService.query.filter(ExternalService.status == 'en_proceso', ExternalService.is_deleted.is_(False)).order_by(ExternalService.created_at).limit(12).all()
    if not rows:
        return 'No hay servicios externos en proceso.', []
    return (f'Servicios externos en proceso ({len(rows)}):\n' + _bullets(f'{s.code} · {s.title} · {s.provider_name or ""}' for s in rows),
            [{'label': 'Servicios externos', 'url': _url('external_services.list_services')}])


# ---------------------------------------------------------------------------------------------------------
# Indicadores y costos
# ---------------------------------------------------------------------------------------------------------
def kpis(q, user):
    if not _can(user, 'metodo'):
        return None
    from app.blueprints.metodo.services import kpis as calc, targets
    start, now = _month_bounds()
    d, t = calc(start, now, with_costs=False), targets()
    fmt = lambda v, s='': f'{v}{s}' if v is not None else 'sin datos'  # noqa: E731
    return ('Indicadores del mes:\n' + _bullets([
        f'Disponibilidad: {fmt(d["availability"], " %")} (meta {t["availability"]} %)',
        f'MTBF: {fmt(d["mtbf"], " h")} · MTTR: {fmt(d["mttr"], " h")} (meta {t["mttr"]} h)',
        f'Fallas: {d["failures"]} · horas de paro: {d["downtime"]}',
        f'Cumplimiento: {fmt(d["compliance"], " %")} (meta {t["compliance"]} %)',
        f'Órdenes generadas: {d["generated"]}, terminadas: {d["finished"]}, abiertas: {d["open"]}',
    ]), [{'label': 'Indicadores', 'url': _url('metodo.kpis')}])


def costs(q, user):
    if not (_can(user, 'informes') or _can(user, 'metodo')):
        return None
    from app.services.costs import RUBROS, period_costs
    from app.services.money import fmt
    start, now = _month_bounds()
    s = period_costs(start.date(), now.date())
    lines = [f'{RUBROS[k]}: {fmt(v.amount, s.currency)}' for k, v in s.by_rubro.items() if v.amount]
    top = sorted(s.by_equipment.items(), key=lambda kv: kv[1]['total'].amount, reverse=True)[:3]
    text = f'Costo de mantenimiento del mes: **{fmt(s.total.amount, s.currency)}**\n' + _bullets(lines or ['Sin costos registrados todavía.'])
    if top:
        text += '\nEquipos que más costaron: ' + '; '.join(f'{k} ({fmt(v["total"].amount, s.currency)})' for k, v in top)
    return text, [{'label': 'Indicadores', 'url': _url('metodo.kpis')}, {'label': 'Reportes en Excel', 'url': _url('informes.index')}]


def payroll(q, user):
    if not _can(user, 'personnel'):
        return None
    from app.services.money import fmt
    from app.services.payroll import month_summary
    now = datetime.utcnow()
    s = month_summary(now.year, now.month)
    return (f'Personal del mes: nómina {fmt(s["payroll"].amount, s["currency"])}, cargado a órdenes {fmt(s["charged"].amount, s["currency"])} '
            f'({len(s["rows"])} personas con costo).', [{'label': 'Costos y nómina', 'url': _url('personal.index')}])


# ---------------------------------------------------------------------------------------------------------
# Mediciones
# ---------------------------------------------------------------------------------------------------------
def sampling(q, user):
    if not _can(user, 'measurements'):
        return None
    from app.models.measurement import SamplingPlan
    plans = SamplingPlan.query.filter_by(is_active=True).all()
    if not plans:
        return 'Todavía no hay muestreos con límites.', [{'label': 'Nuevo muestreo', 'url': _url('mediciones.plan_create')}]
    lines, links = [], []
    for p in plans:
        last = p.last_study()
        flag = ' · **por tomar**' if p.is_due() else ''
        lines.append(f'{p.name}: ' + (f'Cpk {last.cpk:.2f} ({last.result_info[0]}, {last.taken_at:%d/%m})' if last and last.cpk is not None else 'sin tomas') + flag)
    bad = [p for p in plans if p.last_study() and p.last_study().result == 'no_capaz']
    head = f'{len(bad)} muestreo(s) no capaces. ' if bad else 'Todos los muestreos con su última toma capaz o aceptable. '
    return head + 'Último resultado de cada uno:\n' + _bullets(lines[:12]), [{'label': 'Muestreos', 'url': _url('mediciones.sampling')}]


def variables(q, user):
    if not _can(user, 'measurements'):
        return None
    from app.models.measurement import ProcessVariable
    from app.services.variables import due_variables, recent_out_of_range
    eqs = find_equipment(q, user)
    if eqs:
        vs = ProcessVariable.query.filter(ProcessVariable.equipment_id.in_([e.id for e in eqs]), ProcessVariable.is_active.is_(True)).all()
        if vs:
            lines = []
            for v in vs[:12]:
                r = v.last_reading()
                lines.append(f'{v.equipment.code} · {v.name}: ' + (f'{r.checked:.{v.decimals}f} {v.unit_code} ({r.taken_at:%d/%m})' + (' **fuera de rango**' if r.out_of_range else '') if r else 'sin lecturas'))
            return 'Últimas lecturas:\n' + _bullets(lines), [{'label': eqs[0].code, 'url': _url('mediciones.variables_equipment', equipment_id=eqs[0].id)}]
    bad = recent_out_of_range(30, 10)
    due = due_variables()
    text = (('Fuera de rango en 30 días:\n' + _bullets(f'{r.variable.equipment.code} · {r.variable.name}: {r.checked:.{r.variable.decimals}f} {r.variable.unit_code} ({r.taken_at:%d/%m})' for r in bad))
            if bad else 'Ninguna variable salió de rango en los últimos 30 días.')
    if due:
        text += '\nRondas por tomar: ' + ', '.join(e.code for e in due)
    return text, [{'label': 'Variables de proceso', 'url': _url('mediciones.variables')}]


def operating_time(q, user):
    if not _can(user, 'measurements'):
        return None
    from app.services.operating import months_missing, previous_month, records
    y, m = previous_month()
    recs = records(y, m)
    missing = months_missing(y, m)
    avail = [r.availability for r in recs.values() if r.availability is not None]
    text = f'Tiempo operativo de {m:02d}/{y}: {len(recs)} equipo(s) capturados, {len(missing)} pendientes.'
    if avail:
        text += f' Disponibilidad promedio {sum(avail) / len(avail):.1f} %.'
    return text, [{'label': 'Tiempo operativo', 'url': _url('mediciones.operating', periodo=f'{y:04d}-{m:02d}')}]


def hour_meter(q, user):
    eqs = find_equipment(q, user)
    if not eqs:
        return None
    from app.models.equipment_reading import EquipmentReading
    lines = []
    for e in eqs:
        r = EquipmentReading.query.filter_by(equipment_id=e.id).order_by(EquipmentReading.reading_date.desc()).first()
        lines.append(f'{e.code}: ' + (f'{r.reading_value:g} h el {r.reading_date:%d/%m/%Y}' if r else 'sin lecturas'))
    return 'Última lectura de horómetro:\n' + _bullets(lines), [{'label': 'Lecturas de horómetro', 'url': _url('mediciones.readings')}]


# ---------------------------------------------------------------------------------------------------------
# Enrutador: (función, palabras que suman, palabras obligatorias (alguna))
# ---------------------------------------------------------------------------------------------------------
INTENTS = [
    (order_by_folio, (), ()),                      # se activa con un folio, va primero
    (my_orders, ('mis ordenes', 'mis ot', 'me toca', 'tengo asignad', 'asignadas a mi', 'mi trabajo'), ('mis ', 'me toca', 'a mi', 'mi trabajo', 'tengo')),
    (late_orders, ('atrasad', 'vencid', 'fuera de tiempo', 'retras', 'tarde'), ('orden', ' ot', 'ot ', 'trabajo')),
    (unassigned_orders, ('sin asignar', 'sin tecnico', 'nadie', 'sin responsable'), ('sin asignar', 'sin tecnico', 'sin responsable', 'nadie')),
    (orders_to_validate, ('por validar', 'por cerrar', 'terminadas', 'pendientes de cerrar'), ('validar', 'cerrar', 'terminad')),
    (technician_load, ('carga', 'por tecnico', 'cada tecnico', 'quien tiene mas', 'tecnicos'), ('tecnico', 'carga')),
    (preventives, ('preventiv', 'vencid', 'hoy', 'semana', 'atrasad', 'pendient', 'toca'), ('preventiv',)),
    (autonomous_pending, ('autonom', 'pendient', 'operador'), ('autonom',)),
    (consumption, ('consum', 'gasto', 'gastamos', 'se uso', 'mas se usa'), ('consum', 'gastamos', 'se uso', 'mas se usa')),
    (low_stock, ('bajo minimo', 'por debajo', 'comprar', 'faltan', 'falta', 'reordenar', 'agotad'), ('minimo', 'comprar', 'falta', 'agotad', 'reorden')),
    (stock, ('existenc', 'stock', 'queda', 'cuanto hay', 'cuanta hay', 'cuantos hay', 'inventario', 'donde esta', 'ubicacion', 'refacc', 'pieza', 'grasa', 'aceite', 'filtro'),
     ('existenc', 'stock', 'queda', 'cuanto hay', 'cuanta hay', 'cuantos hay', 'inventario', 'refacc', 'pieza', 'grasa', 'aceite', 'filtro', 'material')),
    (tools_out, ('herramient', 'prestad', 'quien tiene', 'calibr'), ('herramient', 'calibr', 'prestad')),
    (incidents, ('aviso', 'incidenc', 'reportad', 'falla reportada', 'sin atender'), ('aviso', 'incidenc', 'reportad')),
    (line_stops, ('paro', 'parada', 'detenid', 'linea parada'), ('paro', 'parada', 'detenid')),
    (external_services, ('servicio externo', 'proveedor', 'externo', 'contratist'), ('extern', 'proveedor', 'contratist')),
    (worst_equipment, ('mas falla', 'mas fallan', 'peores', 'top', 'reincid', 'problematic', 'mas paros'), ('mas falla', 'mas fallan', 'peores', 'top', 'reincid', 'problematic', 'mas paros')),
    (kpis, ('indicador', 'kpi', 'mtbf', 'mttr', 'disponibilidad', 'cumplimiento', 'como vamos', 'resumen del mes'),
     ('indicador', 'kpi', 'mtbf', 'mttr', 'disponibilidad', 'cumplimiento', 'como vamos')),
    (costs, ('costo', 'gasto', 'dinero', 'cuanto gast', 'cuanto cuesta', 'presupuest'), ('costo', 'gast', 'dinero', 'cuesta', 'presupuest')),
    (payroll, ('nomina', 'sueldo', 'costo por hora', 'mano de obra'), ('nomina', 'sueldo', 'costo por hora', 'mano de obra')),
    (sampling, ('muestreo', 'cpk', 'capaz', 'capacidad'), ('muestreo', 'cpk', 'capaz', 'capacidad de proceso')),
    (variables, ('temperatur', 'variable', 'fuera de rango', 'voltaje', 'presion', 'humedad', 'ronda'), ('temperatur', 'variable', 'fuera de rango', 'voltaje', 'presion', 'humedad', 'ronda')),
    (operating_time, ('tiempo operativo', 'horas operativ', 'horas trabajad'), ('tiempo operativo', 'horas operativ', 'horas trabajad')),
    (hour_meter, ('horometro', 'lectura'), ('horometro',)),
    (open_orders, ('orden', ' ot', 'ot ', 'abiert', 'pendient', 'trabajo'), ('orden', ' ot', 'ot ', 'ordenes')),
]


def answer(question, user=None):
    """(texto, enlaces) de la consulta de datos que mejor corresponde, o None."""
    q = ' ' + fold(question) + ' '
    q = re.sub(r'[¿?¡!.,;:()«»"]', ' ', q)
    hit = order_by_folio(q, user)
    if hit:
        return hit
    best, best_score = None, 0
    for func, words, need in INTENTS[1:]:
        if need and not any(n in q for n in need):
            continue
        score = sum(1 for w in words if w in q) + (2 if need else 0)
        if score > best_score:
            best, best_score = func, score
    if best is None:
        return None
    try:
        return best(q, user)
    except Exception:   # noqa: BLE001 - una consulta que falla no tumba al asistente
        from app import db
        db.session.rollback()
        return None
