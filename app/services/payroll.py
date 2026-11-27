"""Mano de obra: horas de cada orden × costo por hora de quien la hizo (según la nómina vigente en esa fecha).

Horas de una OT, en este orden:
  0. Las horas por técnico (``WorkOrderLabor``): cada renglón se valúa con el costo de esa persona en esa fecha y,
     si es tiempo extra, con su factor de tiempo extra.
  1. Las horas hombre capturadas al terminarla (``labor_hours``).
  2. Para preventivos, la duración registrada en la ejecución del checklist.
  3. Lo que pasó entre el inicio y el fin de la OT, si es menos de una jornada larga (16 h); si fue más, no se
     adivina: la OT queda «sin horas» para que se capturen.
"""
from datetime import date, datetime
from decimal import Decimal

from app import db
from app.services.money import D, Total, base_code, convert

MAX_ELAPSED_HOURS = 16


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    return value or date.today()


def rate_for(user_id, on_date=None):
    from app.models.personnel import PayrollRate
    if not user_id:
        return None
    on_date = _as_date(on_date)
    return (PayrollRate.query.filter(PayrollRate.user_id == user_id, PayrollRate.is_active.is_(True),
                                     PayrollRate.valid_from <= on_date)
            .order_by(PayrollRate.valid_from.desc(), PayrollRate.id.desc()).first())


def current_rates():
    """Último registro vigente de cada persona (con usuario o sólo con nombre)."""
    from app.models.personnel import PayrollRate
    today = date.today()
    latest = {}
    for r in PayrollRate.query.filter(PayrollRate.is_active.is_(True), PayrollRate.valid_from <= today) \
            .order_by(PayrollRate.valid_from, PayrollRate.id).all():
        latest[('u', r.user_id) if r.user_id else ('n', (r.person_name or '').strip().lower())] = r
    return sorted(latest.values(), key=lambda r: r.label.lower())


def labor_entries(order):
    from app.models.personnel import WorkOrderLabor
    if not getattr(order, 'id', None):
        return []
    return WorkOrderLabor.query.filter_by(work_order_id=order.id).order_by(WorkOrderLabor.work_date, WorkOrderLabor.id).all()


def order_hours(order):
    """(horas, id de la persona, de dónde salió) de una OT."""
    person = order.assigned_to_id or order.closed_by_id
    entries = labor_entries(order)
    if entries:
        return sum(float(e.hours or 0) for e in entries), person, 'por técnico'
    if order.labor_hours:
        return float(order.labor_hours), person, 'capturadas'
    if order.work_type == 'preventive':
        from app.models.preventive_execution_log import PreventiveExecutionLog
        log = PreventiveExecutionLog.query.filter_by(work_order_id=order.id).first()
        if log and log.duration_minutes:
            return log.duration_minutes / 60.0, log.executed_by_id or person, 'checklist'
    if order.start_date and order.completion_date and order.completion_date > order.start_date:
        hours = (order.completion_date - order.start_date).total_seconds() / 3600.0
        if hours <= MAX_ELAPSED_HOURS:
            return hours, person, 'inicio-fin'
    return None, person, 'sin horas'


def labor_conversion(order, target=None):
    """(conversión, descripción) de la mano de obra de una OT, o (None, motivo) si no se puede valuar."""
    entries = labor_entries(order)
    if entries:
        target = target or base_code()
        total, parts, missing = D(0), [], 0
        for e in entries:
            rate = rate_for(e.user_id, e.work_date)
            if not rate:
                missing += 1
                continue
            amount = D(e.hours) * rate.hourly_cost * (D(rate.overtime_factor or 1) if e.overtime else D(1))
            conv = convert(amount, rate.currency_code or base_code(), target, on_date=e.work_date)
            if not conv.ok:
                missing += 1
                continue
            total += conv.amount
            parts.append(f'{rate.label} {float(e.hours):.1f} h' + (' extra' if e.overtime else ''))
        if not parts:
            return None, 'sin costo de nómina de quien la hizo'
        note = ' + '.join(parts) + (f' ({missing} renglón(es) sin costo de nómina)' if missing else '')
        return convert(total, target, target), note
    hours, person_id, how = order_hours(order)
    if not hours:
        return None, 'sin horas registradas'
    when = order.completion_date or order.start_date or order.created_at
    rate = rate_for(person_id, when)
    if not rate:
        return None, 'sin costo de nómina de quien la hizo'
    amount = D(hours) * rate.hourly_cost
    conv = convert(amount, rate.currency_code or base_code(), target or base_code(), on_date=_as_date(when))
    return conv, f'{rate.label}: {hours:.1f} h × {rate.hourly_cost:.2f} {rate.currency_code or base_code()}/h ({how})'


def month_summary(year, month, target=None):
    """Nómina del mes contra lo cargado a órdenes: cuánto del costo del personal llegó a las OTs."""
    from app.models.work_order import WorkOrder
    from app.services.operating import month_bounds
    start, end = month_bounds(year, month)
    target = target or base_code()
    rates = current_rates()
    people = {}
    for r in rates:
        key = r.user_id or f'n:{r.id}'
        conv = convert(r.monthly_cost, r.currency_code or base_code(), target, on_date=(end.date()))
        people[key] = {'rate': r, 'payroll': conv, 'hours': 0.0, 'orders': 0, 'charged': Total(target), 'no_hours': 0}
    orders = WorkOrder.query.filter(WorkOrder.status != 'cancelled', WorkOrder.completion_date >= start,
                                    WorkOrder.completion_date < end).all()
    unassigned = 0
    for o in orders:
        entries = labor_entries(o)
        if entries:            # horas por técnico: cada persona suma lo suyo
            touched = set()
            for e in entries:
                entry = people.get(e.user_id)
                if entry is None:
                    continue
                entry['hours'] += float(e.hours or 0)
                if e.user_id not in touched:
                    entry['orders'] += 1
                    touched.add(e.user_id)
                rate = rate_for(e.user_id, e.work_date)
                if rate:
                    amount = D(e.hours) * rate.hourly_cost * (D(rate.overtime_factor or 1) if e.overtime else D(1))
                    entry['charged'].add(convert(amount, rate.currency_code or base_code(), target, on_date=e.work_date), o.number)
            if not touched:
                unassigned += 1
            continue
        hours, person_id, _ = order_hours(o)
        entry = people.get(person_id)
        if entry is None:
            unassigned += 1
            continue
        entry['orders'] += 1
        if not hours:
            entry['no_hours'] += 1
            continue
        entry['hours'] += hours
        conv, _ = labor_conversion(o, target)
        if conv is not None:
            entry['charged'].add(conv, o.number)
    payroll_total, charged_total = Total(target), Total(target)
    rows = []
    for entry in people.values():
        r = entry['rate']
        payroll_total.add(entry['payroll'], r.label)
        charged_total.amount += entry['charged'].amount
        entry['utilization'] = round(100.0 * entry['hours'] / r.hours_per_month, 1) if r.hours_per_month else None
        rows.append(entry)
    rows.sort(key=lambda e: e['rate'].label.lower())
    return {'rows': rows, 'payroll': payroll_total, 'charged': charged_total, 'currency': target,
            'orders': len(orders), 'unassigned': unassigned,
            'indirect': payroll_total.amount - charged_total.amount if payroll_total.amount else Decimal(0)}


def parse_workbook(stream):
    """Sueldos desde Excel: Usuario (o Nombre), Puesto, Sueldo mensual, Moneda, Prestaciones %, Otros fijos,
    Horas al mes, Vigente desde. Devuelve una lista de diccionarios."""
    import openpyxl
    from app.services.operating import _norm, _num
    names = {
        'usuario': ('usuario', 'user', 'cuenta'), 'nombre': ('nombre', 'persona', 'empleado', 'nombre completo'),
        'puesto': ('puesto', 'cargo', 'categoria', 'categoría'),
        'sueldo': ('sueldo mensual', 'sueldo', 'salario', 'salario mensual', 'nomina', 'nómina'),
        'moneda': ('moneda', 'divisa'), 'prestaciones': ('prestaciones %', 'prestaciones', 'carga social', 'factor de prestaciones'),
        'otros': ('otros fijos', 'bonos', 'otros'), 'horas': ('horas al mes', 'horas mensuales', 'horas pagadas'),
        'desde': ('vigente desde', 'desde', 'fecha', 'vigencia'),
    }
    index = {_norm(a): k for k, al in names.items() for a in al}
    wb = openpyxl.load_workbook(stream, data_only=True, read_only=True)
    rows = list(wb.worksheets[0].iter_rows(values_only=True))
    header, mapping = None, {}
    for i, row in enumerate(rows[:10]):
        found = {index[_norm(c)]: j for j, c in enumerate(row) if _norm(c) in index}
        if 'sueldo' in found and ('usuario' in found or 'nombre' in found):
            header, mapping = i, found
            break
    if header is None:
        raise ValueError('El archivo necesita las columnas «Usuario» o «Nombre» y «Sueldo mensual».')
    out = []
    for row in rows[header + 1:]:
        get = lambda k: row[mapping[k]] if k in mapping and mapping[k] < len(row) else None  # noqa: E731
        salary = _num(get('sueldo'))
        if salary is None:
            continue
        since = get('desde')
        if isinstance(since, datetime):
            since = since.date()
        elif since not in (None, ''):
            try:
                since = datetime.strptime(str(since)[:10], '%Y-%m-%d').date()
            except ValueError:
                try:
                    since = datetime.strptime(str(since)[:10], '%d/%m/%Y').date()
                except ValueError:
                    since = None
        out.append({'usuario': (str(get('usuario')).strip() if get('usuario') else ''),
                    'nombre': (str(get('nombre')).strip() if get('nombre') else ''),
                    'puesto': (str(get('puesto')).strip() if get('puesto') else ''), 'sueldo': salary,
                    'moneda': (str(get('moneda')).strip().upper()[:3] if get('moneda') else ''),
                    'prestaciones': _num(get('prestaciones')), 'otros': _num(get('otros')), 'horas': _num(get('horas')),
                    'desde': since})
    return out


def import_rows(rows, user_id=None):
    from app.models.personnel import PayrollRate
    from app.models.user import User
    users = {u.username.lower(): u for u in User.query.all()}
    by_name = {(u.full_name or '').strip().lower(): u for u in users.values() if u.full_name}
    saved, notes = 0, []
    for i, r in enumerate(rows, start=1):
        user = users.get(r['usuario'].lower()) if r['usuario'] else None
        if user is None and r['nombre']:
            user = by_name.get(r['nombre'].lower())
        if r['usuario'] and user is None:
            notes.append(f'Fila {i}: el usuario «{r["usuario"]}» no existe; se guardó sólo con el nombre.')
        if r['sueldo'] <= 0:
            notes.append(f'Fila {i}: sueldo en cero o negativo; se omitió.')
            continue
        pct = r['prestaciones']
        if pct is not None and 0 < pct < 1:
            pct = pct * 100            # 0.35 en Excel con formato de porcentaje
        db.session.add(PayrollRate(user_id=user.id if user else None, person_name=None if user else (r['nombre'] or r['usuario']),
                                   position=r['puesto'] or None, monthly_salary=Decimal(str(r['sueldo'])),
                                   currency_code=r['moneda'] or base_code(), burden_pct=pct if pct is not None else 35.0,
                                   extra_monthly=Decimal(str(r['otros'])) if r['otros'] else None,
                                   hours_per_month=r['horas'] or 192.0, valid_from=r['desde'] or date.today(),
                                   created_by_id=user_id))
        saved += 1
    db.session.commit()
    return saved, notes
