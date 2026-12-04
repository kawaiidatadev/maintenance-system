"""Proveedores y compras ligeras.

* Proveedores: maestro con código, identificación fiscal, contacto y código del ERP. Con movimientos no se borra.
* Órdenes de compra: borrador → solicitada → ordenada → recibida (parcial o total) o cancelada. Se arman a mano o
  desde los faltantes de almacén; recibir genera las entradas de almacén ligadas a la OC. Nunca se borran.
  Si la empresa compra desde un ERP (ajuste «erp.mode» = sap_b1), la OC se exporta como solicitud y la compra
  formal ocurre en el ERP.
"""
import io
from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db

compras_bp = Blueprint('compras', __name__, url_prefix='/compras')


def _int(name, default=None):
    try:
        return int(request.values.get(name) or default)
    except (TypeError, ValueError):
        return default


def _float(name):
    raw = (request.form.get(name) or '').replace(',', '').strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def erp_mode():
    from app.models.setting import Setting
    return (Setting.get('erp.mode') or 'none').strip() or 'none'


# ---------------------------------------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------------------------------------
@compras_bp.route('/proveedores')
@login_required
def suppliers():
    from sqlalchemy import or_
    from app.models.supplier import Supplier
    q = (request.args.get('q') or '').strip()
    query = Supplier.query
    if request.args.get('ver') != 'todos':
        query = query.filter_by(is_active=True)
    if q:
        like = f'%{q}%'
        query = query.filter(or_(Supplier.code.ilike(like), Supplier.name.ilike(like), Supplier.tax_id.ilike(like), Supplier.supplies.ilike(like)))
    from app.blueprints.spare_parts.models import SparePart
    pending_texts = SparePart.query.filter(SparePart.supplier.isnot(None), SparePart.supplier_id.is_(None)).count()
    return render_template('compras/suppliers.html', rows=query.order_by(Supplier.name).all(), q=q, ver=request.args.get('ver') or '',
                           pending_texts=pending_texts)


def _supplier_from_form(s):
    from app.models.supplier import Supplier
    s.name = (request.form.get('name') or '').strip()[:200]
    from app.core.record_codes import take
    code, code_error = take('supplier', request.form, s)
    s.code = code or s.code
    for f, n in (('tax_id', 30), ('contact_name', 120), ('email', 120), ('phone', 40), ('supplies', 200), ('external_code', 60)):
        setattr(s, f, (request.form.get(f) or '').strip()[:n] or None)
    s.currency_code = request.form.get('currency_code') or None
    s.lead_time_days = _int('lead_time_days')
    s.notes = (request.form.get('notes') or '').strip() or None
    errors = []
    if not s.name:
        errors.append('Escribe el nombre del proveedor.')
    if code_error:
        errors.append(code_error)
    from app.services.masters import find_supplier
    same = find_supplier(s.name)
    if same and same.id != s.id:
        errors.append(f'Ya existe un proveedor con ese nombre ({same.code}).')
    return errors


@compras_bp.route('/proveedores/nuevo', methods=['GET', 'POST'])
@login_required
def supplier_create():
    from app.models.currency import Currency
    from app.models.supplier import Supplier
    from app.services.masters import next_supplier_code
    s = Supplier(code=next_supplier_code())
    if request.method == 'POST':
        errors = _supplier_from_form(s)
        if not errors:
            db.session.add(s)
            db.session.commit()
            flash(f'Proveedor {s.code} · {s.name} registrado.', 'success')
            return redirect(url_for('compras.supplier_view', supplier_id=s.id))
        for e in errors:
            flash(e, 'danger')
    return render_template('compras/supplier_form.html', s=s, currencies=Currency.query.filter_by(is_active=True).all())


@compras_bp.route('/proveedores/<int:supplier_id>/editar', methods=['GET', 'POST'])
@login_required
def supplier_edit(supplier_id):
    from app.models.currency import Currency
    from app.models.supplier import Supplier
    s = Supplier.query.get_or_404(supplier_id)
    if request.method == 'POST':
        errors = _supplier_from_form(s)
        if not errors:
            db.session.commit()
            flash('Proveedor actualizado.', 'success')
            return redirect(url_for('compras.supplier_view', supplier_id=s.id))
        db.session.rollback()
        for e in errors:
            flash(e, 'danger')
    return render_template('compras/supplier_form.html', s=s, currencies=Currency.query.filter_by(is_active=True).all())


@compras_bp.route('/proveedores/<int:supplier_id>')
@login_required
def supplier_view(supplier_id):
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.spare_parts.models import SparePart
    from app.models.purchasing import PurchaseOrder
    from app.models.supplier import Supplier
    s = Supplier.query.get_or_404(supplier_id)
    return render_template('compras/supplier_view.html', s=s,
                           parts=SparePart.query.filter_by(supplier_id=s.id).order_by(SparePart.code).all(),
                           services=ExternalService.query.filter_by(supplier_id=s.id).order_by(ExternalService.created_at.desc()).limit(50).all(),
                           orders=PurchaseOrder.query.filter_by(supplier_id=s.id).order_by(PurchaseOrder.created_at.desc()).limit(50).all())


@compras_bp.route('/proveedores/<int:supplier_id>/baja', methods=['POST'])
@login_required
def supplier_deactivate(supplier_id):
    """Un proveedor con movimientos no se borra: se inactiva (deja de ofrecerse en las listas)."""
    from app.models.supplier import Supplier
    s = Supplier.query.get_or_404(supplier_id)
    usage = s.usage()
    if not usage and request.form.get('borrar') == '1':
        db.session.delete(s)
        db.session.commit()
        flash(f'Proveedor {s.code} borrado (no tenía movimientos).', 'info')
        return redirect(url_for('compras.suppliers'))
    s.is_active = not s.is_active
    db.session.commit()
    flash('Proveedor reactivado.' if s.is_active else 'Proveedor inactivado; su historial se conserva.', 'info')
    return redirect(url_for('compras.supplier_view', supplier_id=s.id))


@compras_bp.route('/proveedores/desde-textos', methods=['POST'])
@login_required
def suppliers_from_texts():
    from app.services.masters import link_supplier_texts
    created, linked = link_supplier_texts(current_user)
    flash(f'Se crearon {created} proveedor(es) y se ligaron {linked} registro(s) a partir de los textos (se respaldó antes).', 'success')
    return redirect(url_for('compras.suppliers'))


# ---------------------------------------------------------------------------------------------------------
# Órdenes de compra
# ---------------------------------------------------------------------------------------------------------
def _next_po_number():
    from app.core.record_codes import next_code
    return next_code('purchase_order')


@compras_bp.route('/ordenes')
@login_required
def orders():
    from app.models.purchasing import PO_FLOW, PO_STATUSES, PurchaseOrder
    status = request.args.get('estado') or ''
    q = PurchaseOrder.query
    if status:
        q = q.filter_by(status=status)
    view = request.args.get('vista') or 'tarjetas'
    rows = q.order_by(PurchaseOrder.created_at.desc()).limit(300).all()
    lanes = [(key, label, who, [o for o in rows if o.status == key]) for key, label, who, _a in PO_FLOW]
    cancelled = [o for o in rows if o.status == 'cancelada']
    return render_template('compras/orders.html', rows=rows, status=status, statuses=PO_STATUSES, mode=erp_mode(),
                           view=view, lanes=lanes, cancelled=cancelled, flow=PO_FLOW)


def _lines_from_form(po):
    from app.models.purchasing import PurchaseOrderLine
    po.lines.clear()
    parts = request.form.getlist('line_part')
    descs = request.form.getlist('line_desc')
    qtys = request.form.getlist('line_qty')
    prices = request.form.getlist('line_price')
    for i in range(max(len(parts), len(descs))):
        try:
            qty = float((qtys[i] if i < len(qtys) else '') or 0)
        except ValueError:
            qty = 0
        if qty <= 0:
            continue
        pid = parts[i] if i < len(parts) else ''
        try:
            price = float((prices[i] if i < len(prices) else '') or 0) or None
        except ValueError:
            price = None
        po.lines.append(PurchaseOrderLine(spare_part_id=int(pid) if pid and pid.isdigit() else None,
                                          description=((descs[i] if i < len(descs) else '') or '').strip()[:200] or None, quantity=qty, unit_price=price))


def shortage_lines():
    """«Copiar de» faltantes: lo que piden los preventivos próximos, lo reservado que no alcanza y lo que está bajo el
    mínimo. Devuelve [(refacción, cantidad faltante)] sin repetir refacciones."""
    from app.blueprints.spare_parts.models import SparePart
    from app.blueprints.spare_parts.reservations import MaterialReservation, available, upcoming_needs
    need = {}
    for row in upcoming_needs(30):
        if row['part'] is not None and row['missing'] > 0:
            need[row['part'].id] = max(need.get(row['part'].id, 0), row['missing'])
    for r in MaterialReservation.query.filter_by(status='reservada'):
        free = available(r.spare_part_id)
        if free < 0:
            need[r.spare_part_id] = max(need.get(r.spare_part_id, 0), -free)
    from sqlalchemy import func
    from app.blueprints.spare_parts.models import InventoryStock
    for pid, minimum in db.session.query(InventoryStock.spare_part_id, func.sum(InventoryStock.minimum_stock)).group_by(InventoryStock.spare_part_id):
        minimum = float(minimum or 0)
        if minimum > 0:
            free = available(pid)
            if free < minimum:
                need[pid] = max(need.get(pid, 0), minimum - free)
    out = []
    for pid, qty in need.items():
        p = db.session.get(SparePart, pid)
        if p is not None and not getattr(p, 'is_discontinued', False):
            out.append((p, qty))
    return sorted(out, key=lambda t: t[0].code or '')


@compras_bp.route('/ordenes/nueva', methods=['GET', 'POST'])
@login_required
def order_create():
    from app.blueprints.spare_parts.models import SparePart
    from app.models.currency import Currency
    from app.models.purchasing import PurchaseOrder, PurchaseOrderLine
    from app.models.supplier import Supplier
    from app.services.money import base_code
    po = PurchaseOrder(status='borrador', currency_code=base_code(), work_order_id=_int('work_order_id'), supplier_id=_int('supplier_id'))
    if request.method == 'GET' and request.args.get('desde') == 'faltantes':
        for part, missing in shortage_lines():
            po.lines.append(PurchaseOrderLine(spare_part_id=part.id, spare_part=part, quantity=round(missing, 2), unit_price=part.unit_price))
    if request.method == 'POST':
        po.supplier_id = _int('supplier_id')
        po.currency_code = request.form.get('currency_code') or base_code()
        po.cost_center = (request.form.get('cost_center') or '').strip()[:40] or None
        po.notes = (request.form.get('notes') or '').strip() or None
        po.work_order_id = _int('work_order_id')
        try:
            po.expected_date = datetime.strptime(request.form.get('expected_date') or '', '%Y-%m-%d').date()
        except ValueError:
            po.expected_date = None
        _lines_from_form(po)
        from app.core.record_codes import CodeError, insert as insert_with_code, take
        _code, code_error = take('purchase_order', request.form)
        if not po.lines:
            flash('Agrega al menos una partida con cantidad.', 'danger')
        elif code_error:
            flash(code_error, 'danger')
        else:
            po.requested_by_id = current_user.id
            po.status = 'solicitada' if request.form.get('accion') == 'solicitar' else 'borrador'
            po.log('borrador', current_user.id, 'Creada')
            if po.status == 'solicitada':
                po.log('solicitada', current_user.id)
            try:
                insert_with_code(po, 'purchase_order', request.form)
            except CodeError as exc:
                db.session.rollback()
                flash(str(exc), 'danger')
                return redirect(url_for('compras.order_create'))
            db.session.commit()
            if po.status == 'solicitada':
                from app.services.extra_alerts import purchase_requested
                purchase_requested(po, current_user.id)
            flash(f'Orden de compra {po.number} guardada ({po.status_info[0].lower()}).', 'success')
            return redirect(url_for('compras.order_view', po_id=po.id))
    return render_template('compras/order_form.html', po=po, suppliers=Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all(),
                           parts=SparePart.query.filter_by(is_active=True).order_by(SparePart.code).all(),
                           currencies=Currency.query.filter_by(is_active=True).all())


@compras_bp.route('/ordenes/<int:po_id>')
@login_required
def order_view(po_id):
    from app.blueprints.spare_parts.models import SparePartMovement
    from app.models.purchasing import PurchaseOrder
    po = PurchaseOrder.query.get_or_404(po_id)
    receipts = SparePartMovement.query.filter(SparePartMovement.reference_number == po.number).order_by(SparePartMovement.created_at).all()
    from app.models.purchasing import PO_FLOW
    return render_template('compras/order_view.html', po=po, receipts=receipts, mode=erp_mode(), po_flow=PO_FLOW)


@compras_bp.route('/ordenes/<int:po_id>/estado', methods=['POST'])
@login_required
def order_status(po_id):
    """Avanza o cancela la OC. Nunca se borra: una cancelada queda en el historial."""
    from app.models.purchasing import PurchaseOrder
    po = PurchaseOrder.query.get_or_404(po_id)
    action = request.form.get('accion')
    allowed = {'solicitar': ('borrador',), 'ordenar': ('borrador', 'solicitada'), 'cancelar': ('borrador', 'solicitada', 'ordenada')}
    if action not in allowed or po.status not in allowed[action]:
        flash('Ese cambio no aplica en el estado actual de la orden.', 'warning')
        return redirect(url_for('compras.order_view', po_id=po.id))
    if action == 'cancelar' and any(float(l.received_qty or 0) > 0 for l in po.lines):
        flash('Ya se recibió parte de la orden: no se cancela. Cierra lo pendiente con el proveedor.', 'warning')
        return redirect(url_for('compras.order_view', po_id=po.id))
    if action == 'ordenar' and erp_mode() == 'sap_b1' and not (request.form.get('external_doc') or po.external_doc or '').strip():
        flash('Con SAP Business One como sistema oficial, la compra se hace allá: escribe el folio de la orden de compra del ERP.', 'warning')
        return redirect(url_for('compras.order_view', po_id=po.id))
    po.status = {'solicitar': 'solicitada', 'ordenar': 'ordenada', 'cancelar': 'cancelada'}[action]
    note = None
    if action == 'ordenar':
        po.ordered_at = datetime.utcnow()
        po.ordered_by_id = current_user.id
        po.external_doc = (request.form.get('external_doc') or '').strip()[:60] or po.external_doc
        note = f'Documento ERP {po.external_doc}' if po.external_doc else None
    if action == 'cancelar':
        po.closed_at = datetime.utcnow()
        note = (request.form.get("reason") or "sin motivo").strip()[:200]
        po.notes = ((po.notes or '') + f'\nCancelada: {note}').strip()
    po.log(po.status, current_user.id, note)
    db.session.commit()
    if po.status == 'solicitada':
        from app.services.extra_alerts import purchase_requested
        purchase_requested(po, current_user.id)
    from app.core.access import audit
    audit('purchasing', f'OC {po.status}', po.number)
    flash(f'Orden {po.number}: {po.status_info[0].lower()}.', 'success')
    return redirect(url_for('compras.order_view', po_id=po.id))


@compras_bp.route('/ordenes/<int:po_id>/recibir', methods=['POST'])
@login_required
def order_receive(po_id):
    """Recepción (total o parcial): cada cantidad recibida genera una entrada de almacén con el folio de la OC."""
    from app.blueprints.spare_parts.services import register_movement
    from app.models.purchasing import PurchaseOrder
    po = PurchaseOrder.query.get_or_404(po_id)
    if po.status not in ('ordenada', 'parcial', 'solicitada'):
        flash('Sólo se recibe una orden solicitada u ordenada.', 'warning')
        return redirect(url_for('compras.order_view', po_id=po.id))
    received = 0
    ids, qtys, whs = request.form.getlist('line_id'), request.form.getlist('recibir'), request.form.getlist('almacen')
    wanted = {}
    for i, lid in enumerate(ids):
        try:
            wanted[int(lid)] = (float((qtys[i] if i < len(qtys) else '').replace(',', '') or 0), (whs[i] if i < len(whs) else '') or None)
        except ValueError:
            continue
    for line in po.lines:
        qty, wh = wanted.get(line.id, (0, None))
        qty = min(qty, line.pending)
        if qty <= 0:
            continue
        if line.spare_part_id:
            register_movement(spare_part_id=line.spare_part_id, quantity=qty, movement_type='in',
                              warehouse=wh or line.warehouse or 'General', reference=po.number,
                              description=f'Recepción de {po.number}' + (f' · {po.supplier.name}' if po.supplier else ''),
                              performed_by_id=current_user.id)
            if line.unit_price:
                line.spare_part.unit_price = line.unit_price      # último precio de compra
        line.received_qty = float(line.received_qty or 0) + qty
        received += 1
    if not received:
        flash('Escribe la cantidad recibida en al menos una partida.', 'warning')
        return redirect(url_for('compras.order_view', po_id=po.id))
    po.status = 'recibida' if all(l.pending <= 0 for l in po.lines) else 'parcial'
    if po.status == 'recibida':
        po.closed_at = datetime.utcnow()
    po.log(po.status, current_user.id, f'{received} partida(s) recibida(s) · {po.received_pct}% del total')
    db.session.commit()
    from app.services.extra_alerts import purchase_received
    purchase_received(po, current_user.id)
    flash(f'Recepción registrada: la orden queda {po.status_info[0].lower()}.', 'success')
    return redirect(url_for('compras.order_view', po_id=po.id))


@compras_bp.route('/ordenes/<int:po_id>/pdf')
@login_required
def order_pdf(po_id):
    """La OC en PDF: partidas, subtotal, IVA, total en letra, conversión, flujo, historial y firmas (v2.23)."""
    from app.models.purchasing import PurchaseOrder
    from app.services.purchase_pdf import purchase_order_pdf
    po = PurchaseOrder.query.get_or_404(po_id)
    return send_file(purchase_order_pdf(po), mimetype='application/pdf', as_attachment=False,
                     download_name=f'{po.number}.pdf')


@compras_bp.route('/ordenes/<int:po_id>/excel')
@login_required
def order_export(po_id):
    """La OC en Excel (para enviarla al proveedor o capturarla en el ERP)."""
    import openpyxl
    from openpyxl.styles import Font
    from app.models.purchasing import PurchaseOrder
    po = PurchaseOrder.query.get_or_404(po_id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = po.number
    for r in (('Orden de compra', po.number), ('Proveedor', po.supplier.name if po.supplier else ''),
              ('Código del proveedor en el ERP', po.supplier.external_code if po.supplier else ''), ('Moneda', po.currency_code),
              ('Centro de costo', po.cost_center), ('Entrega esperada', po.expected_date), ('Estado', po.status_info[0])):
        ws.append(list(r))
    ws.append([])
    ws.append(['Código', 'Código ERP', 'Descripción', 'Cantidad', 'Precio unitario', 'Importe', 'Recibido'])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for l in po.lines:
        ws.append([l.spare_part.code if l.spare_part else '', l.spare_part.external_code if l.spare_part else '',
                   l.description or (l.spare_part.name if l.spare_part else ''), float(l.quantity), float(l.unit_price or 0),
                   float(l.quantity) * float(l.unit_price or 0), float(l.received_qty or 0)])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f'{po.number}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# ---------------------------------------------------------------------------------------------------------
# Presupuesto de mantenimiento contra el costo real
# ---------------------------------------------------------------------------------------------------------
def _budget_choices():
    from app.blueprints.assets.models import AssetLocation
    from app.models.equipment import Equipment
    centers = sorted({c for (c,) in db.session.query(Equipment.cost_center).filter(Equipment.cost_center.isnot(None)) if c})
    return {'equipments': Equipment.query.order_by(Equipment.code).all(), 'locations': AssetLocation.query.order_by(AssetLocation.code).all(),
            'centers': centers}


@compras_bp.route('/presupuesto')
@login_required
def budget():
    from app.models.currency import Currency
    from app.models.purchasing import BUDGET_RUBROS, BUDGET_SCOPES
    from app.services.budget import report
    year = _int('anio', datetime.now().year)
    data = report(year)
    return render_template('compras/budget.html', d=data, year=year, rubros=BUDGET_RUBROS, scopes=BUDGET_SCOPES,
                           rubro_labels=dict(BUDGET_RUBROS), currencies=Currency.query.filter_by(is_active=True).all(), **_budget_choices())


def _budget_from_form(b):
    from app.models.purchasing import BUDGET_RUBROS, BUDGET_SCOPES
    b.year = _int('year', datetime.now().year)
    b.scope = request.form.get('scope') if request.form.get('scope') in dict(BUDGET_SCOPES) else 'total'
    value = {'equipment': request.form.get('scope_equipment'), 'location': request.form.get('scope_location'),
             'cost_center': (request.form.get('scope_cost_center') or '').strip().upper()}.get(b.scope)
    b.scope_value = (value or '')[:60] or None
    b.rubro = request.form.get('rubro') if request.form.get('rubro') in dict(BUDGET_RUBROS) else 'total'
    b.amount = _float('amount')
    from app.services.money import base_code
    b.currency_code = request.form.get('currency_code') or base_code()
    b.notes = (request.form.get('notes') or '').strip()[:300] or None
    if not b.amount or b.amount <= 0:
        return 'Escribe el monto del presupuesto.'
    if b.scope != 'total' and not b.scope_value:
        return 'Elige el equipo, la ubicación o el centro de costo del presupuesto.'
    return None


@compras_bp.route('/presupuesto/nuevo', methods=['POST'])
@login_required
def budget_create():
    from app.models.purchasing import Budget
    b = Budget(created_by_id=current_user.id)
    error = _budget_from_form(b)
    if error:
        flash(error, 'danger')
    else:
        dup = Budget.query.filter_by(year=b.year, scope=b.scope, scope_value=b.scope_value, rubro=b.rubro).first()
        if dup:
            flash('Ya hay un presupuesto con ese año, alcance y rubro: edítalo.', 'warning')
        else:
            db.session.add(b)
            db.session.commit()
            flash('Presupuesto registrado.', 'success')
    return redirect(url_for('compras.budget', anio=b.year or datetime.now().year))


@compras_bp.route('/presupuesto/<int:budget_id>/editar', methods=['POST'])
@login_required
def budget_edit(budget_id):
    from app.models.purchasing import Budget
    b = Budget.query.get_or_404(budget_id)
    old = (b.amount, b.rubro, b.scope, b.scope_value)
    error = _budget_from_form(b)
    if error:
        db.session.rollback()
        flash(error, 'danger')
    else:
        db.session.commit()
        from app.core.access import audit
        audit('purchasing', 'Presupuesto modificado', f'{b.year} {b.scope} {b.scope_value or ""} {b.rubro}: {old[0]} → {b.amount}')
        flash('Presupuesto actualizado.', 'success')
    return redirect(url_for('compras.budget', anio=b.year))


@compras_bp.route('/presupuesto/<int:budget_id>/borrar', methods=['POST'])
@login_required
def budget_delete(budget_id):
    """Un presupuesto es un plan, no un movimiento: se puede quitar (queda en la bitácora)."""
    from app.core.access import audit
    from app.models.purchasing import Budget
    b = Budget.query.get_or_404(budget_id)
    year = b.year
    audit('purchasing', 'Presupuesto quitado', f'{b.year} {b.scope} {b.scope_value or ""} {b.rubro}: {b.amount} {b.currency_code}')
    db.session.delete(b)
    db.session.commit()
    flash('Presupuesto quitado.', 'info')
    return redirect(url_for('compras.budget', anio=year))


# ---------------------------------------------------------------------------------------------------------
# Integración con SAP Business One
# ---------------------------------------------------------------------------------------------------------
@compras_bp.route('/erp')
@login_required
def erp():
    from app.models.setting import Setting
    from app.services import erp as svc
    from app.blueprints.spare_parts.models import SparePart
    from app.models.supplier import Supplier
    stats = {'parts': SparePart.query.filter_by(is_active=True).count(),
             'parts_linked': SparePart.query.filter(SparePart.is_active.is_(True), SparePart.external_code.isnot(None), SparePart.external_code != '').count(),
             'suppliers': Supplier.query.filter_by(is_active=True).count(),
             'suppliers_linked': Supplier.query.filter(Supplier.is_active.is_(True), Supplier.external_code.isnot(None), Supplier.external_code != '').count()}
    configured = bool(Setting.get('erp.b1_service_layer_url'))
    today = date.today()
    return render_template('compras/erp.html', mode=svc.mode(), modes=svc.MODES, truth=svc.SOURCE_OF_TRUTH, stats=stats,
                           configured=configured, first=today.replace(day=1).isoformat(), today=today.isoformat())


@compras_bp.route('/erp/probar', methods=['POST'])
@login_required
def erp_test():
    from app.services.erp import test_connection
    ok, message = test_connection()
    from app.core.access import audit
    audit('purchasing', 'Prueba de conexión al ERP', 'correcta' if ok else 'fallida')
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('compras.erp'))


@compras_bp.route('/erp/exportar/<kind>')
@login_required
def erp_export(kind):
    from app.services import erp as svc
    fmt = request.args.get('formato') if request.args.get('formato') in ('csv', 'json', 'xlsx') else 'xlsx'

    def _d(name):
        try:
            return datetime.strptime(request.args.get(name) or '', '%Y-%m-%d').date()
        except ValueError:
            return None
    if kind == 'consumos':
        rows, name = svc.consumption_rows(_d('desde'), _d('hasta')), 'SAMI_consumos'
    elif kind == 'solicitudes':
        rows, name = svc.purchase_request_rows(), 'SAMI_solicitudes_compra'
    elif kind == 'centros':
        rows, name = svc.cost_center_rows(_d('desde'), _d('hasta')), 'SAMI_costo_por_centro'
    else:
        flash('Exportación desconocida.', 'warning')
        return redirect(url_for('compras.erp'))
    data, mime, filename = svc.to_file(rows, fmt, name)
    from app.core.access import audit
    audit('purchasing', 'Exportación al ERP', f'{filename}: {len(rows)} renglón(es)')
    return send_file(io.BytesIO(data), as_attachment=True, download_name=filename, mimetype=mime)


@compras_bp.route('/erp/importar/<kind>', methods=['POST'])
@login_required
def erp_import(kind):
    from app.services import erp as svc
    f = request.files.get('archivo')
    if not f or not f.filename:
        flash('Elige el archivo exportado del ERP (Excel o CSV).', 'warning')
        return redirect(url_for('compras.erp'))
    try:
        if kind == 'articulos':
            r = svc.import_items(f.stream, f.filename, current_user, create_missing=request.form.get('crear') == '1')
            msg = (f'{r["rows"]} renglón(es): {r["linked"]} refacción(es) ligadas a su ItemCode, {r["priced"]} precio(s) actualizados'
                   f', {r["created"]} creadas.') + (f' Sin coincidencia: {", ".join(r["missing"][:15])}{"…" if len(r["missing"]) > 15 else ""}.' if r['missing'] else '')
        elif kind == 'proveedores':
            r = svc.import_suppliers(f.stream, f.filename, current_user)
            msg = f'{r["rows"]} renglón(es): {r["created"]} proveedor(es) nuevos, {r["linked"]} ligados a su CardCode.'
        else:
            flash('Importación desconocida.', 'warning')
            return redirect(url_for('compras.erp'))
    except Exception as exc:   # noqa: BLE001
        db.session.rollback()
        flash(f'No se pudo leer el archivo: {exc.__class__.__name__}. Usa la exportación a Excel o CSV de SAP Business One.', 'danger')
        return redirect(url_for('compras.erp'))
    from app.core.access import audit
    audit('purchasing', f'Importación del ERP ({kind})', msg[:500])
    flash(msg, 'success')
    return redirect(url_for('compras.erp'))
