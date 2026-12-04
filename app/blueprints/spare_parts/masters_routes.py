"""Conteo físico de inventario y kits de refacciones.

* Conteo: se elige el almacén, se captura lo contado y SAMI genera un ajuste (entrada o salida) por cada diferencia,
  con la referencia «Conteo físico dd/mm/aaaa». Nada se sobrescribe: el ajuste queda en el historial de movimientos.
* Kits: refacciones que se usan juntas (kit de mantenimiento mayor). Se reservan de un golpe para una OT.
"""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.spare_parts import spare_parts_bp


def _warehouses():
    from app.blueprints.spare_parts.models import InventoryStock
    return sorted({w for (w,) in db.session.query(InventoryStock.warehouse).distinct() if w})


@spare_parts_bp.route('/conteo', methods=['GET', 'POST'])
@login_required
def inventory_count():
    from app.services.masters import apply_count, count_rows
    warehouses = _warehouses()
    warehouse = request.values.get('almacen') or (warehouses[0] if warehouses else 'General')
    if request.method == 'POST':
        counted = {}
        for pid, qty in zip(request.form.getlist('part_id'), request.form.getlist('contado')):
            qty = (qty or '').replace(',', '').strip()
            if qty == '':
                continue           # no contado: no se ajusta
            try:
                counted[int(pid)] = float(qty)
            except ValueError:
                continue
        if not counted:
            flash('Captura al menos una cantidad contada.', 'warning')
            return redirect(url_for('spare_parts.inventory_count', almacen=warehouse))
        diffs = apply_count(warehouse, counted, current_user.id, (request.form.get('note') or '').strip()[:120] or None)
        flash(f'Conteo aplicado en {warehouse}: {len(counted)} refacción(es) contadas, {len(diffs)} ajuste(s) generados.', 'success')
        return redirect(url_for('spare_parts.movements_list'))
    return render_template('spare_parts/count.html', warehouses=warehouses, warehouse=warehouse, rows=count_rows(warehouse))


@spare_parts_bp.route('/kits')
@login_required
def kits():
    from app.models.purchasing import SparePartKit
    from app.blueprints.spare_parts.reservations import available
    rows = SparePartKit.query.order_by(SparePartKit.is_active.desc(), SparePartKit.code).all()
    ready = {k.id: all(available(i.spare_part_id) >= float(i.quantity or 0) for i in k.items) for k in rows}
    return render_template('spare_parts/kits.html', rows=rows, ready=ready)


def _kit_from_form(kit):
    from app.models.purchasing import KitItem, SparePartKit
    kit.code = (request.form.get('code') or '').strip().upper()[:40]
    kit.name = (request.form.get('name') or '').strip()[:150]
    kit.description = (request.form.get('description') or '').strip() or None
    eq = request.form.get('equipment_id') or ''
    kit.equipment_id = int(eq) if eq.isdigit() else None
    errors = []
    if not kit.code or not kit.name:
        errors.append('El kit necesita código y nombre.')
    dup = SparePartKit.query.filter(SparePartKit.code == kit.code, SparePartKit.id != (kit.id or 0)).first() if kit.code else None
    if dup:
        errors.append(f'El código {kit.code} ya existe.')
    items = {}
    for pid, qty in zip(request.form.getlist('kit_part'), request.form.getlist('kit_qty')):
        try:
            q = float((qty or '').replace(',', '') or 0)
        except ValueError:
            q = 0
        if pid.isdigit() and q > 0:
            items[int(pid)] = items.get(int(pid), 0) + q
    if not items:
        errors.append('Agrega al menos una refacción con cantidad.')
    if not errors:
        kit.items.clear()
        for pid, q in items.items():
            kit.items.append(KitItem(spare_part_id=pid, quantity=q))
    return errors


def _kit_form(kit):
    from app.blueprints.spare_parts.models import SparePart
    from app.models.equipment import Equipment
    return render_template('spare_parts/kit_form.html', kit=kit, parts=SparePart.query.filter_by(is_active=True).order_by(SparePart.code).all(),
                           equipments=Equipment.query.order_by(Equipment.code).all())


@spare_parts_bp.route('/kits/nuevo', methods=['GET', 'POST'])
@login_required
def kit_create():
    from app.models.purchasing import SparePartKit
    kit = SparePartKit()
    if request.method == 'POST':
        errors = _kit_from_form(kit)
        if not errors:
            db.session.add(kit)
            db.session.commit()
            flash(f'Kit {kit.code} creado.', 'success')
            return redirect(url_for('spare_parts.kits'))
        for e in errors:
            flash(e, 'danger')
    return _kit_form(kit)


@spare_parts_bp.route('/kits/<int:kit_id>/editar', methods=['GET', 'POST'])
@login_required
def kit_edit(kit_id):
    from app.models.purchasing import SparePartKit
    kit = SparePartKit.query.get_or_404(kit_id)
    if request.method == 'POST':
        errors = _kit_from_form(kit)
        if not errors:
            db.session.commit()
            flash('Kit actualizado.', 'success')
            return redirect(url_for('spare_parts.kits'))
        db.session.rollback()
        for e in errors:
            flash(e, 'danger')
    return _kit_form(kit)


@spare_parts_bp.route('/kits/<int:kit_id>/activo', methods=['POST'])
@login_required
def kit_toggle(kit_id):
    from app.models.purchasing import SparePartKit
    kit = SparePartKit.query.get_or_404(kit_id)
    kit.is_active = not kit.is_active
    db.session.commit()
    flash('Kit reactivado.' if kit.is_active else 'Kit inactivado (ya no se ofrece para reservar).', 'info')
    return redirect(url_for('spare_parts.kits'))


@spare_parts_bp.route('/kits/reservar/orden/<int:order_id>', methods=['POST'])
@login_required
def kit_reserve(order_id):
    from app.models.purchasing import SparePartKit
    from app.models.work_order import WorkOrder
    from app.services.masters import reserve_kit
    order = WorkOrder.query.get_or_404(order_id)
    kit = SparePartKit.query.get_or_404(request.form.get('kit_id', type=int) or 0)
    if order.status in ('closed', 'cancelled') or not kit.is_active:
        flash('No se puede reservar ese kit para esta orden.', 'warning')
        return redirect(url_for('work_orders.view_order', id=order.id))
    short = reserve_kit(kit, order, current_user.id)
    flash(f'Kit {kit.code} reservado para {order.number}.' + (f' No alcanza: {", ".join(short)}.' if short else ''),
          'warning' if short else 'success')
    return redirect(url_for('work_orders.view_order', id=order.id))


@spare_parts_bp.app_context_processor
def _movement_ref_helper():
    def movement_ref(movement):
        """Enlace de la referencia de un movimiento: la OT, la orden de compra, el conteo o el reverso de origen."""
        from flask import url_for
        ref = (getattr(movement, 'reference_number', None) or '').strip()
        try:
            if getattr(movement, 'work_order_id', None):
                wo = movement.work_order
                return {'url': url_for('work_orders.view_order', id=movement.work_order_id), 'label': ref or (wo.number if wo else 'OT'),
                        'title': 'Orden de trabajo' + (f' · {wo.equipment.code}' if wo and wo.equipment else '')}
            if ref:
                from app.models.purchasing import PurchaseOrder
                po = PurchaseOrder.query.filter_by(number=ref).first()
                if po:
                    return {'url': url_for('compras.order_view', po_id=po.id), 'label': ref,
                            'title': 'Orden de compra' + (f' · {po.supplier.name}' if po.supplier else '')}
                from app.models.work_order import WorkOrder
                wo = WorkOrder.query.filter_by(number=ref.replace('Correctivo OT ', '').strip()).first()
                if wo:
                    return {'url': url_for('work_orders.view_order', id=wo.id), 'label': ref, 'title': 'Orden de trabajo'}
                if ref.startswith('Conteo'):
                    return {'url': url_for('spare_parts.inventory_count', almacen=movement.warehouse), 'label': ref, 'title': 'Conteo físico'}
        except Exception:   # noqa: BLE001
            pass
        return {'url': None, 'label': ref or '-', 'title': ''}
    return {'movement_ref': movement_ref}


@spare_parts_bp.app_context_processor
def _emergency_ctx():
    from app.blueprints.spare_parts.models import EMERGENCY_CONDITIONS
    from app.blueprints.spare_parts.services import emergency_used_in_order
    return {'emergency_used_in_order': emergency_used_in_order, 'EMERGENCY_CONDITIONS': EMERGENCY_CONDITIONS}
