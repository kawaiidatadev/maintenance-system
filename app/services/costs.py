"""Costos de mantenimiento en moneda base (o una moneda destino), siempre con ``app.services.money``.

Rubros de una OT:
  * parts     Refacciones y consumibles: ConsumptionRecord (precio y tasa del momento del consumo)
              o, para datos anteriores, movimientos de salida ligados a la OT o a su ejecución
              preventiva, valuados con el precio del artículo convertido a la fecha del movimiento.
  * external  Servicios externos vinculados (tasa registrada en el documento o la de su fecha).
  * downtime  Horas de paro × costo por hora del equipo (moneda del equipo, fecha de la OT).
  * labor     Mano de obra: horas hombre de la OT × costo por hora de quien la hizo (nómina vigente en esa fecha,
              ``app.services.payroll``). Sólo aparece si hay costos de nómina capturados.

Los montos sin tasa de cambio nunca se suman 1:1: quedan como faltantes en cada ``Total``.
"""
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_

from app import db
from app.services.money import D, Total, base_code, convert, fmt, fmt_conversion, to_base

RUBROS = OrderedDict([
    ('parts', 'Refacciones y consumibles'),
    ('external', 'Servicios externos'),
    ('downtime', 'Costo de paro'),
    ('labor', 'Mano de obra'),
])
TYPE_LABELS = {'corrective': 'Correctivo', 'preventive': 'Preventivo', 'external': 'Servicio externo sin OT'}


# ---------------------------------------------------------------------------
# Conversión de documentos individuales
# ---------------------------------------------------------------------------
def _part_price(part):
    if part is None:
        return None
    try:
        price = D(part.total_unit_cost)
    except Exception:
        price = None
    if not price:
        price = D(getattr(part, 'unit_price', None))
    return price


def consumption_conversion(record, target=None):
    """Valor de un ConsumptionRecord en moneda base (o ``target``)."""
    qty = D(record.quantity, Decimal(0))
    part = record.spare_part
    if record.unit_cost_base is not None and (target is None or target == base_code()):
        conv = to_base(qty * D(record.unit_cost_base), base_code())
        conv.method = 'stored' if record.currency_code and record.currency_code != base_code() else conv.method
        conv.original = qty * D(record.unit_cost or record.unit_cost_base)
        conv.from_code = record.currency_code or base_code()
        conv.rate = D(record.rate_to_base) or conv.rate
        return conv
    unit = D(record.unit_cost)
    code = record.currency_code or getattr(part, 'currency_code', None) or base_code()
    if unit is None:
        unit = _part_price(part) or Decimal(0)
        code = getattr(part, 'currency_code', None) or base_code()
    conv = to_base(qty * unit, code, on_date=record.created_at, stored_rate=record.rate_to_base)
    if target and target != base_code() and conv.ok:
        return convert(conv.amount, base_code(), target, on_date=record.created_at)
    return conv


def movement_conversion(movement, target=None):
    part = movement.spare_part if hasattr(movement, 'spare_part') else None
    if part is None:
        from app.blueprints.spare_parts.models import SparePart
        part = db.session.get(SparePart, movement.spare_part_id)
    qty = D(movement.quantity, Decimal(0))
    code = getattr(part, 'currency_code', None) or base_code()
    return convert(qty * (_part_price(part) or Decimal(0)), code, target or base_code(), on_date=movement.created_at)


def service_conversion(service, target=None):
    on_date = service.start_date or service.end_date or (service.created_at.date() if service.created_at else None)
    conv = to_base(D(service.cost, Decimal(0)), service.currency_code, on_date=on_date,
                   stored_rate=service.exchange_rate_to_base)
    if target and target != base_code() and conv.ok:
        return convert(conv.amount, base_code(), target, on_date=on_date)
    return conv


def downtime_conversion(hours, equipment, on_date=None, target=None):
    rate = D(getattr(equipment, 'downtime_cost', None)) if equipment else None
    if not hours or not rate:
        return None
    return convert(D(hours) * rate, getattr(equipment, 'currency_code', None) or base_code(),
                   target or base_code(), on_date=on_date)


# ---------------------------------------------------------------------------
# Costo de una OT
# ---------------------------------------------------------------------------
@dataclass
class CostLine:
    rubro: str
    description: str
    reference: str
    when: object
    conversion: object


@dataclass
class OrderCost:
    order: object
    currency: str
    totals: dict = field(default_factory=dict)
    lines: list = field(default_factory=list)

    def add(self, rubro, conv, description, reference, when):
        if conv is None:
            return
        self.totals[rubro].add(conv, reference)
        self.lines.append(CostLine(rubro, description, reference, when, conv))

    @property
    def total(self):
        combined = Total(self.currency)
        for t in self.totals.values():
            combined.amount += t.amount
            combined.count += t.count
            combined.missing.extend(t.missing)
            combined.approximate += t.approximate
        return combined


def order_cost(order, target=None, include_downtime=True):
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.spare_parts.models import SparePartMovement
    from app.models.preventive_execution_log import PreventiveExecutionLog

    currency = target or base_code()
    result = OrderCost(order=order, currency=currency, totals={r: Total(currency) for r in RUBROS})

    records = ConsumptionRecord.query.filter(ConsumptionRecord.work_order_id == order.id).all()
    if records:
        for rec in records:
            name = f'{rec.spare_part.code} {rec.spare_part.name}' if rec.spare_part else 'Artículo'
            result.add('parts', consumption_conversion(rec, target), f'{name} × {D(rec.quantity):g}',
                       order.number, rec.created_at)
    else:
        log_ids = [l.id for l in PreventiveExecutionLog.query.filter_by(work_order_id=order.id).all()]
        conds = [SparePartMovement.work_order_id == order.id]
        if log_ids:
            conds.append(SparePartMovement.preventive_execution_log_id.in_(log_ids))
        movements = SparePartMovement.query.filter(SparePartMovement.movement_type == 'out', or_(*conds)).all()
        for mov in movements:
            result.add('parts', movement_conversion(mov, target), f'Artículo {mov.spare_part_id} × {D(mov.quantity):g}',
                       order.number, mov.created_at)

    services = ExternalService.query.filter(ExternalService.work_order_id == order.id,
                                            ExternalService.is_deleted.is_(False)).all()
    for svc in services:
        if svc.cost:
            result.add('external', service_conversion(svc, target), f'{svc.code} {svc.title}', svc.code,
                       svc.start_date or svc.created_at)

    try:
        from app.services.payroll import labor_conversion
        conv, description = labor_conversion(order, target)
        if conv is not None:
            result.add('labor', conv, description, order.number, order.completion_date or order.created_at)
    except Exception:   # noqa: BLE001 - sin tablas de nómina (base vieja) no hay mano de obra
        pass

    if include_downtime:
        when = order.completion_date or order.created_at
        conv = downtime_conversion(order.downtime_hours, order.equipment, when, target)
        if conv is not None:
            result.add('downtime', conv, f'{order.downtime_hours} h de paro', order.number, when)
    return result


# ---------------------------------------------------------------------------
# Agregados por periodo / equipo
# ---------------------------------------------------------------------------
@dataclass
class CostSummary:
    currency: str
    date_from: object = None
    date_to: object = None
    by_rubro: dict = field(default_factory=dict)
    by_equipment: dict = field(default_factory=dict)   # etiqueta -> {'rubros': {r: Total}, 'total': Total}
    by_type: dict = field(default_factory=dict)        # tipo -> Total
    by_month: dict = field(default_factory=dict)       # 'YYYY-MM' -> Total
    orders: list = field(default_factory=list)
    services_without_order: list = field(default_factory=list)
    rates: dict = field(default_factory=dict)          # (moneda, fecha, método) -> tasa
    total: Total = None

    def _bucket(self, mapping, key):
        if key not in mapping:
            mapping[key] = Total(self.currency)
        return mapping[key]

    def register(self, rubro, conv, equipment_label, work_type, when, reference):
        if conv is None:
            return
        self.by_rubro[rubro].add(conv, reference)
        eq = self.by_equipment.setdefault(equipment_label, {'rubros': {r: Total(self.currency) for r in RUBROS},
                                                            'total': Total(self.currency)})
        eq['rubros'][rubro].add(conv, reference)
        eq['total'].add(conv, reference)
        self._bucket(self.by_type, work_type).add(conv, reference)
        month = (when.strftime('%Y-%m') if hasattr(when, 'strftime') else 'Sin fecha')
        self._bucket(self.by_month, month).add(conv, reference)
        self.total.add(conv, reference)
        if conv.ok and conv.method not in ('same',):
            key = (conv.from_code, conv.rate_date.isoformat() if conv.rate_date else '', conv.label)
            self.rates[key] = conv.rate


def _in_range(when, date_from, date_to):
    if when is None:
        return date_from is None and date_to is None
    if isinstance(when, datetime):
        # Se guardan en UTC: lo que se cerró a las 19:00 cuenta en el día local, no en el siguiente
        try:
            from app.utils import localize_datetime
            when = localize_datetime(when).date()
        except Exception:
            when = when.date()
    if date_from and when < date_from:
        return False
    if date_to and when > date_to:
        return False
    return True


def _as_date(value):
    if value is None or isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()


def period_costs(date_from=None, date_to=None, equipment_id=None, target=None):
    """Costos de OTs (no canceladas) y servicios externos sin OT del periodo."""
    from app.blueprints.external_services.models import ExternalService
    from app.models.work_order import WorkOrder

    date_from, date_to = _as_date(date_from), _as_date(date_to)
    currency = target or base_code()
    summary = CostSummary(currency=currency, date_from=date_from, date_to=date_to, total=Total(currency),
                          by_rubro={r: Total(currency) for r in RUBROS})
    query = WorkOrder.query.filter(WorkOrder.status != 'cancelled')
    if equipment_id:
        query = query.filter(WorkOrder.equipment_id == equipment_id)
    for order in query.all():
        when = order.completion_date or order.created_at
        if not _in_range(when, date_from, date_to):
            continue
        cost = order_cost(order, target)
        summary.orders.append(cost)
        label = f'{order.equipment.code} - {order.equipment.name}' if order.equipment else 'Sin equipo'
        for line in cost.lines:
            summary.register(line.rubro, line.conversion, label, order.work_type or 'corrective', when, order.number)

    services = ExternalService.query.filter(ExternalService.is_deleted.is_(False),
                                            ExternalService.work_order_id.is_(None))
    if equipment_id:
        services = services.filter(ExternalService.equipment_id == equipment_id)
    for svc in services.all():
        when = svc.start_date or svc.end_date or svc.created_at
        if not svc.cost or not _in_range(when, date_from, date_to):
            continue
        conv = service_conversion(svc, target)
        summary.services_without_order.append((svc, conv))
        label = f'{svc.equipment.code} - {svc.equipment.name}' if svc.equipment else 'Sin equipo'
        summary.register('external', conv, label, 'external', when, svc.code)
    return summary


def type_comparison(summary):
    """Preventivo vs correctivo con las OTs del periodo: cuántas, cuánto costaron, promedio por OT y qué parte fue
    costo de paro. El correctivo suele costar más por OT porque suma el paro (producción perdida), la urgencia y el
    daño colateral; el preventivo es trabajo planeado, normalmente sin paro o en una ventana acordada."""
    rows = OrderedDict()
    for oc in summary.orders:
        kind = oc.order.work_type or 'corrective'
        r = rows.setdefault(kind, {'type': kind, 'label': TYPE_LABELS.get(kind, kind), 'orders': 0, 'total': 0.0,
                                   'downtime': 0.0, 'parts': 0.0, 'labor': 0.0, 'external': 0.0, 'hours': 0.0,
                                   'downtime_hours': 0.0})
        r['orders'] += 1
        r['total'] += float(oc.total.amount)
        for key in ('downtime', 'parts', 'labor', 'external'):
            r[key] += float(oc.totals[key].amount)
        r['hours'] += float(oc.order.labor_hours or 0)
        r['downtime_hours'] += float(oc.order.downtime_hours or 0)
    out = []
    for kind in ('preventive', 'corrective'):
        if kind in rows:
            out.append(rows.pop(kind))
    out.extend(rows.values())
    for r in out:
        n = r['orders'] or 1
        r['avg'] = r['total'] / n
        r['avg_hours'] = r['hours'] / n
        r['downtime_share'] = (r['downtime'] / r['total']) if r['total'] else 0.0
    return out


def equipment_costs(equipment_id, date_from=None, date_to=None, target=None):
    return period_costs(date_from, date_to, equipment_id=equipment_id, target=target)


# ---------------------------------------------------------------------------
# Agregados para el tablero RAM (mismas claves que esperan las plantillas)
# ---------------------------------------------------------------------------
def _target_code(target_currency):
    if target_currency is None:
        from app.utils.currency_utils import get_user_currency
        try:
            cur = get_user_currency()
        except Exception:
            cur = None
        return cur.code if cur else base_code()
    return getattr(target_currency, 'code', target_currency) or base_code()


def ram_external_services(equipment_id, target_currency=None):
    from app.blueprints.external_services.models import ExternalService
    target = _target_code(target_currency)
    services = ExternalService.query.filter(ExternalService.equipment_id == equipment_id,
                                            ExternalService.status == 'finalizado',
                                            ExternalService.is_deleted.is_(False)).all()
    if not services:
        return None
    total = Total(target)
    rows = []
    for svc in services:
        conv = service_conversion(svc, target)
        total.add(conv, svc.code)
        rows.append((svc, conv))
    n = len(services)
    avg = total.amount / n if n else Decimal(0)
    rows.sort(key=lambda r: r[1].amount if r[1].ok else Decimal(0), reverse=True)
    return {
        'total_services': n,
        'total_cost': float(round(total.amount, 2)),
        'total_cost_formatted': fmt(total.amount, target) + (f' ({total.note()})' if total.note() else ''),
        'avg_cost': float(round(avg, 2)),
        'avg_cost_formatted': fmt(avg, target),
        'top_3_services': [{
            'code': s.code, 'title': s.title,
            'cost': float(c.amount) if c.ok else 0.0,
            'cost_formatted': fmt_conversion(c),
            'provider': s.provider_name or 'N/A',
        } for s, c in rows[:3]],
        'currency_code': target,
        'missing_note': total.note(),
    }


def ram_inventory(equipment_id, target_currency=None):
    """Consumos del equipo (correctivos y preventivos) valuados a su fecha."""
    from app.blueprints.spare_parts.models import SparePart, SparePartMovement
    from app.models.preventive_execution_log import PreventiveExecutionLog
    from app.models.work_order import WorkOrder
    target = _target_code(target_currency)
    wo_ids = [w.id for w in WorkOrder.query.filter(WorkOrder.equipment_id == equipment_id).all()]
    log_ids = [l.id for l in PreventiveExecutionLog.query.filter_by(equipment_id=equipment_id).all()]
    conds = []
    if wo_ids:
        conds.append(SparePartMovement.work_order_id.in_(wo_ids))
    if log_ids:
        conds.append(SparePartMovement.preventive_execution_log_id.in_(log_ids))
    if not conds:
        return None
    movements = SparePartMovement.query.filter(SparePartMovement.movement_type == 'out', or_(*conds)).all()
    if not movements:
        return None
    per_part = OrderedDict()
    total = Total(target)
    for mov in movements:
        conv = movement_conversion(mov, target)
        total.add(conv, f'mov {mov.id}')
        entry = per_part.setdefault(mov.spare_part_id, {'qty': Decimal(0), 'total': Total(target)})
        entry['qty'] += D(mov.quantity, Decimal(0))
        entry['total'].add(conv)
    items = []
    for part_id, entry in per_part.items():
        part = db.session.get(SparePart, part_id)
        if not part:
            continue
        price = _part_price(part) or Decimal(0)
        code = part.currency_code or base_code()
        items.append({
            'name': part.name, 'code': part.code,
            'total_used': float(round(entry['qty'], 1)),
            'unit_price': float(round(price, 2)),
            'unit_price_formatted': fmt(price, code),
            'total_cost': float(round(entry['total'].amount, 2)),
            'total_cost_formatted': fmt(entry['total'].amount, target) +
            (' (sin tasa)' if entry['total'].missing else ''),
        })
    items.sort(key=lambda x: x['total_used'], reverse=True)
    return {
        'total_items_used': len(items),
        'total_units': float(round(sum(e['qty'] for e in per_part.values()), 1)),
        'total_cost': float(round(total.amount, 2)),
        'total_cost_formatted': fmt(total.amount, target) + (f' ({total.note()})' if total.note() else ''),
        'top_items': items[:5],
        'currency_code': target,
        'missing_note': total.note(),
    }


def ram_financial_summary(equipment, work_orders, external_services, inventory, target_currency=None):
    """Suma rubros ya expresados en la moneda destino (el paro viene en moneda del equipo)."""
    target = _target_code(target_currency)
    downtime_total = Decimal(0)
    notes = []
    if work_orders and work_orders.get('total_cost'):
        conv = convert(D(work_orders['total_cost']), equipment.currency_code or base_code(), target)
        if conv.ok:
            downtime_total = conv.amount
        else:
            notes.append(f"costo de paro {fmt(work_orders['total_cost'], equipment.currency_code)} sin tasa")
    ext = D(external_services['total_cost']) if external_services else Decimal(0)
    inv = D(inventory['total_cost']) if inventory else Decimal(0)
    for block in (external_services, inventory):
        if block and block.get('missing_note'):
            notes.append(block['missing_note'])
    grand = downtime_total + ext + inv
    annual = Decimal(0)
    per_failure = Decimal(0)
    if work_orders and work_orders.get('total_orders'):
        per_failure = downtime_total / work_orders['total_orders']
        annual = per_failure * D(work_orders.get('failures_per_year') or 0)
    base = grand if grand > 0 else Decimal(1)
    return {
        'work_orders': work_orders,
        'external_services': external_services,
        'inventory': inventory,
        'grand_total': float(round(grand, 2)),
        'grand_total_formatted': fmt(grand, target) + (f" ({'; '.join(notes)})" if notes else ''),
        'annualized_cost': float(round(annual, 2)),
        'annualized_cost_formatted': fmt(annual, target),
        'cost_distribution': {
            'ordenes_trabajo': float(round(downtime_total / base * 100, 1)),
            'servicios_externos': float(round(ext / base * 100, 1)),
            'refacciones': float(round(inv / base * 100, 1)),
        },
        'cost_per_failure': float(round(per_failure, 2)),
        'cost_per_failure_formatted': fmt(per_failure, target),
        'currency_code': target,
        'missing_notes': notes,
    }
