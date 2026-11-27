"""Presupuesto de mantenimiento contra el costo real.

El costo real sale siempre de ``app.services.costs`` (mismos rubros y conversión de moneda que los reportes de costos);
el presupuesto es un monto anual por alcance (toda la planta, centro de costo, ubicación técnica o equipo) y rubro.
El avance esperado es lineal en el año: a mitad de año se espera haber gastado la mitad.
"""
from datetime import date

from app import db
from app.services.money import D, Total, base_code, convert


def _equipment_matcher(budget):
    """Función equipo → bool para el alcance del presupuesto."""
    scope, value = budget.scope, (budget.scope_value or '').strip()
    if scope == 'total' or not value:
        return lambda eq, order=None: True
    if scope == 'equipment':
        return lambda eq, order=None: eq is not None and str(eq.id) == value
    if scope == 'cost_center':
        def match(eq, order=None):
            cc = (getattr(order, 'cost_center', None) or (eq.cost_center if eq is not None else None) or '').strip().upper()
            return cc == value.upper()
        return match
    if scope == 'location':
        from app.blueprints.assets.models import AssetLocation
        loc = db.session.get(AssetLocation, int(value)) if value.isdigit() else None
        ids = set(loc.descendants_ids()) if loc else set()
        return lambda eq, order=None: eq is not None and eq.location_id in ids
    return lambda eq, order=None: False


def actual_for(budget, summary):
    """Costo real (Total) de un presupuesto dentro de un resumen de ``period_costs``."""
    match = _equipment_matcher(budget)
    total = Total(summary.currency)
    for cost in summary.orders:
        order = cost.order
        if not match(order.equipment, order):
            continue
        for line in cost.lines:
            if budget.rubro in ('total', line.rubro):
                total.add(line.conversion, order.number)
    if budget.rubro in ('total', 'external'):
        for svc, conv in summary.services_without_order:
            if match(svc.equipment):
                total.add(conv, svc.code)
    return total


def report(year, target=None):
    from app.models.purchasing import Budget
    from app.services.costs import period_costs
    target = target or base_code()
    start, end = date(year, 1, 1), date(year, 12, 31)
    today = date.today()
    elapsed = 1.0 if today > end else 0.0 if today < start else ((today - start).days + 1) / ((end - start).days + 1)
    budgets = Budget.query.filter_by(year=year).order_by(Budget.scope, Budget.scope_value, Budget.rubro).all()
    summary = period_costs(start, end, target=target) if budgets else None
    rows, planned, spent = [], D(0), D(0)
    for b in budgets:
        conv = convert(b.amount, b.currency_code or base_code(), target, on_date=start)
        amount = conv.amount if conv.ok else None
        actual = actual_for(b, summary)
        expected = amount * D(elapsed) if amount is not None else None
        pct = float(actual.amount / amount * 100) if amount else None
        if pct is None:
            level = 'secondary'
        elif expected and actual.amount > expected * D('1.1'):
            level = 'danger'
        elif expected and actual.amount > expected:
            level = 'warning'
        else:
            level = 'success'
        rows.append({'budget': b, 'amount': amount, 'actual': actual, 'expected': expected, 'pct': pct, 'level': level,
                     'scope_label': scope_label(b)})
        if amount is not None and b.scope == 'total' and b.rubro == 'total':
            planned += amount
            spent += actual.amount
    return {'year': year, 'rows': rows, 'currency': target, 'elapsed_pct': round(elapsed * 100, 0), 'planned': planned, 'spent': spent,
            'summary': summary}


def scope_label(b):
    from app.models.purchasing import BUDGET_SCOPES
    name = dict(BUDGET_SCOPES).get(b.scope, b.scope)
    if b.scope == 'equipment' and (b.scope_value or '').isdigit():
        from app.models.equipment import Equipment
        e = db.session.get(Equipment, int(b.scope_value))
        return f'{name}: {e.code} · {e.name}' if e else name
    if b.scope == 'location' and (b.scope_value or '').isdigit():
        from app.blueprints.assets.models import AssetLocation
        loc = db.session.get(AssetLocation, int(b.scope_value))
        return f'{name}: {loc.code} · {loc.name}' if loc else name
    if b.scope == 'cost_center':
        return f'{name}: {b.scope_value}'
    return name
