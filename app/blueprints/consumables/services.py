from collections import OrderedDict, defaultdict
from datetime import datetime
from decimal import Decimal

from app import db
from app.blueprints.consumables.models import ConsumptionRecord

IMPORT_COLUMNS = ['codigo', 'nombre', 'tipo', 'descripcion', 'unidad', 'categoria', 'marca', 'modelo',
                  'proveedor', 'no_parte_proveedor', 'precio_unitario', 'almacen', 'ubicacion',
                  'stock_inicial', 'stock_minimo', 'stock_maximo', 'punto_pedido']


def _unit_cost(part):
    try:
        return Decimal(str(part.total_unit_cost or 0))
    except Exception:
        try:
            return Decimal(str(part.unit_price or 0))
        except Exception:
            return None


def record_distributed(spare_part_id, quantity, activities, user_id, execution_log_id=None, work_order_id=None,
                       equipment_id=None, work_type='preventive'):
    """Registra el consumo repartido entre las actividades que usan la refacción
    (proporcional a la cantidad requerida por cada actividad)."""
    from app.blueprints.spare_parts.models import SparePart
    part = db.session.get(SparePart, spare_part_id)
    quantity = Decimal(str(quantity))
    users = []
    for act in activities or []:
        for link in act.spare_parts_links:
            if link.spare_part_id == spare_part_id:
                users.append((act, Decimal(str(link.quantity_required or 1))))
    cost = _unit_cost(part) if part else None
    pricing = _pricing(part, cost)
    if not users:
        db.session.add(ConsumptionRecord(spare_part_id=spare_part_id, quantity=quantity, equipment_id=equipment_id,
                                         execution_log_id=execution_log_id, work_order_id=work_order_id,
                                         work_type=work_type, unit_cost=cost, user_id=user_id, **pricing))
        return
    total_required = sum(q for _, q in users) or Decimal(1)
    assigned = Decimal(0)
    for idx, (act, req) in enumerate(users):
        share = quantity - assigned if idx == len(users) - 1 else (quantity * req / total_required).quantize(Decimal('0.001'))
        assigned += share
        db.session.add(ConsumptionRecord(spare_part_id=spare_part_id, quantity=share, activity_id=act.id,
                                         group_id=act.group_id, equipment_id=equipment_id,
                                         execution_log_id=execution_log_id, work_order_id=work_order_id,
                                         work_type=work_type, unit_cost=cost, user_id=user_id, **pricing))


def _pricing(part, cost):
    """Moneda del precio y su equivalente en moneda base a la fecha del consumo (money: nunca 1:1)."""
    from app.services.money import base_code, to_base
    code = (getattr(part, 'currency_code', None) or base_code()) if part else base_code()
    if cost is None:
        return {'currency_code': code, 'rate_to_base': None, 'unit_cost_base': None}
    conv = to_base(cost, code)
    return {'currency_code': code, 'rate_to_base': conv.rate if conv.ok else None,
            'unit_cost_base': conv.amount if conv.ok else None}


def consume_from_any(spare_part_id, quantity, reference, performed_by_id, preventive_execution_log_id=None,
                     work_order_id=None):
    """Descuenta el consumo tomando de los almacenes con más existencia. Devuelve lo realmente descontado."""
    from app.blueprints.spare_parts.models import InventoryStock
    from app.blueprints.spare_parts.services import consume_spare_part
    remaining = Decimal(str(quantity))
    taken = Decimal(0)
    stocks = sorted(InventoryStock.query.filter_by(spare_part_id=spare_part_id).all(),
                    key=lambda s: Decimal(str(s.current_stock or 0)), reverse=True)
    for stock in stocks:
        available = Decimal(str(stock.current_stock or 0))
        if remaining <= 0 or available <= 0:
            continue
        qty = min(available, remaining)
        if consume_spare_part(spare_part_id=spare_part_id, quantity=qty, warehouse=stock.warehouse,
                              reference=reference, preventive_execution_log_id=preventive_execution_log_id,
                              work_order_id=work_order_id, performed_by_id=performed_by_id):
            remaining -= qty
            taken += qty
    db.session.commit()
    return taken


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------
def report(date_from=None, date_to=None, group_by='activity', spare_part_id=None, equipment_id=None,
           work_type=None, consumables_only=False):
    from app.blueprints.spare_parts.models import SparePart
    query = ConsumptionRecord.query.join(SparePart, SparePart.id == ConsumptionRecord.spare_part_id)
    if date_from:
        query = query.filter(ConsumptionRecord.created_at >= date_from)
    if date_to:
        query = query.filter(ConsumptionRecord.created_at < date_to)
    if spare_part_id:
        query = query.filter(ConsumptionRecord.spare_part_id == spare_part_id)
    if equipment_id:
        query = query.filter(ConsumptionRecord.equipment_id == equipment_id)
    if work_type in ('preventive', 'corrective'):
        query = query.filter(ConsumptionRecord.work_type == work_type)
    if consumables_only:
        query = query.filter(SparePart.item_type == 'consumable')
    records = query.order_by(ConsumptionRecord.created_at).all()

    def key_of(r):
        if group_by == 'part':
            return (f'{r.spare_part.code} - {r.spare_part.name}',)
        if group_by == 'equipment':
            return (f'{r.equipment.code} - {r.equipment.name}' if r.equipment else 'Sin equipo',)
        if group_by == 'month':
            return (r.created_at.strftime('%Y-%m'),)
        label = r.activity.name if r.activity else ('Correctivo' if r.work_type == 'corrective' else 'Sin actividad')
        group = r.group.name if r.group else ''
        return (f'{label}' + (f' ({group})' if group else ''),)

    from app.services.costs import consumption_conversion
    from app.services.money import Total, base_code
    rows = OrderedDict()
    for r in records:
        k = key_of(r)[0]
        row = rows.setdefault(k, {'key': k, 'parts': defaultdict(lambda: [Decimal(0), '']), 'quantity': Decimal(0),
                                  'cost_total': Total(base_code()), 'events': set()})
        qty = Decimal(str(r.quantity or 0))
        row['quantity'] += qty
        row['cost_total'].add(consumption_conversion(r), f'consumo {r.id}')
        part_row = row['parts'][f'{r.spare_part.code} - {r.spare_part.name}']
        part_row[0] += qty
        part_row[1] = r.spare_part.unit or ''
        row['events'].add(r.execution_log_id or f'wo{r.work_order_id}' or r.id)
    result = []
    for row in rows.values():
        row['events'] = len(row['events'])
        row['parts'] = sorted(((name, float(q), unit) for name, (q, unit) in row['parts'].items()),
                              key=lambda x: -x[1])
        row['quantity'] = float(row['quantity'])
        total = row.pop('cost_total')
        row['cost'] = float(total.amount)
        row['cost_note'] = total.note()
        result.append(row)
    result.sort(key=lambda r: -r['cost'] if group_by != 'month' else r['key'])
    return result, records


def report_total(records):
    """Costo total en moneda base de los consumos (con faltantes por falta de tasa)."""
    from app.services.costs import consumption_conversion
    from app.services.money import Total, base_code
    total = Total(base_code())
    for r in records:
        total.add(consumption_conversion(r), f'consumo {r.id}')
    return total


def import_template():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = 'Consumibles'
    ws.append(IMPORT_COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F4E78')
    ws.append(['CON-0001', 'Grasa EP2 cartucho 400 g', 'consumible', 'Grasa de litio', 'pieza', 'Lubricantes',
               'Mobil', 'Mobilux EP2', 'Proveedor SA', 'MX-123', 145.50, 'General', 'A-01-03', 24, 6, 48, 10])
    ws.append(['REF-0101', 'Rodamiento 6204-2RS', 'refaccion', '', 'pieza', 'Rodamientos', 'SKF', '6204-2RS',
               '', '', 98, 'General', 'B-02-01', 10, 4, 20, 5])
    for col, width in zip('ABCDEFGHIJKLMNOPQ', (12, 32, 12, 30, 10, 16, 12, 14, 18, 18, 14, 12, 12, 12, 12, 12, 12)):
        ws.column_dimensions[col].width = width
    notes = wb.create_sheet('Instrucciones')
    for line in ['Una fila por artículo. "codigo" y "nombre" son obligatorios.',
                 'tipo: consumible | refaccion (por defecto consumible).',
                 'Si el código ya existe se actualizan sus datos; el stock NO se modifica (usa movimientos).',
                 'stock_inicial sólo aplica a artículos nuevos y se registra como movimiento de entrada.']:
        notes.append([line])
    return wb


def _num(value):
    if value in (None, ''):
        return None
    try:
        return float(str(value).replace(',', '').strip())
    except ValueError:
        return None


def import_workbook(file_storage, user_id):
    """Importa/actualiza artículos desde Excel. Devuelve (creados, actualizados, errores)."""
    from openpyxl import load_workbook
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.blueprints.spare_parts.services import add_stock

    wb = load_workbook(file_storage, data_only=True, read_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return 0, 0, ['El archivo está vacío.']
    headers = [str(h or '').strip().lower().replace(' ', '_') for h in rows[0]]
    if 'codigo' not in headers or 'nombre' not in headers:
        return 0, 0, ['La primera fila debe tener al menos las columnas "codigo" y "nombre".']
    created = updated = 0
    errors = []
    for line_no, values in enumerate(rows[1:], start=2):
        data = dict(zip(headers, values))
        code = str(data.get('codigo') or '').strip()
        name = str(data.get('nombre') or '').strip()
        if not code and not name:
            continue
        if not code or not name:
            errors.append(f'Fila {line_no}: código y nombre son obligatorios.')
            continue
        tipo = str(data.get('tipo') or 'consumible').strip().lower()
        item_type = 'spare' if tipo.startswith('ref') else 'consumable'
        part = SparePart.query.filter_by(code=code[:50]).first()
        is_new = part is None
        if is_new:
            part = SparePart(code=code[:50], name=name[:200], item_type=item_type, is_active=True)
            db.session.add(part)
        part.name = name[:200]
        part.item_type = item_type
        for col, attr, size in (('descripcion', 'description', None), ('unidad', 'unit', 20),
                                ('categoria', 'category', 50), ('marca', 'brand', 100), ('modelo', 'model', 100),
                                ('proveedor', 'supplier', 200), ('no_parte_proveedor', 'supplier_part_number', 100)):
            value = data.get(col)
            if value not in (None, ''):
                setattr(part, attr, str(value)[:size] if size else str(value))
        price = _num(data.get('precio_unitario'))
        if price is not None:
            part.unit_price = Decimal(str(price))
        try:
            db.session.flush()
        except Exception as exc:
            db.session.rollback()
            errors.append(f'Fila {line_no}: {exc.__class__.__name__}')
            continue
        from app.core.settings_schema import cfg
        default_wh = cfg('inventory.default_warehouse') or 'General'
        warehouse = str(data.get('almacen') or default_wh).strip()[:50] or default_wh
        stock = InventoryStock.query.filter_by(spare_part_id=part.id, warehouse=warehouse).first()
        if not stock:
            stock = InventoryStock(spare_part_id=part.id, warehouse=warehouse, current_stock=0)
            db.session.add(stock)
        if data.get('ubicacion') not in (None, ''):
            stock.location_shelf = str(data['ubicacion'])[:50]
        for col, attr in (('stock_minimo', 'minimum_stock'), ('stock_maximo', 'maximum_stock'),
                          ('punto_pedido', 'reorder_point')):
            value = _num(data.get(col))
            if value is not None:
                setattr(stock, attr, Decimal(str(value)))
        db.session.commit()
        initial = _num(data.get('stock_inicial'))
        if is_new and initial and initial > 0:
            add_stock(part.id, initial, warehouse, 'Importación inicial', 'Stock inicial por importación Excel',
                      user_id)
            db.session.commit()
        created += 1 if is_new else 0
        updated += 0 if is_new else 1
    return created, updated, errors
