import io
from datetime import datetime, timedelta

from flask import flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.blueprints.consumables import consumables_bp, services
from app.blueprints.consumables.models import ConsumptionRecord
from app.models.equipment import Equipment
from app.services.common import roles_required


@consumables_bp.route('/')
@login_required
def index():
    from app.blueprints.spare_parts.models import ActivitySparePart, InventoryStock, SparePart
    parts = SparePart.query.filter_by(item_type='consumable', is_active=True).order_by(SparePart.code).all()
    stock = dict(db.session.query(InventoryStock.spare_part_id, func.sum(InventoryStock.current_stock))
                 .group_by(InventoryStock.spare_part_id).all())
    minimum = dict(db.session.query(InventoryStock.spare_part_id, func.sum(InventoryStock.minimum_stock))
                   .group_by(InventoryStock.spare_part_id).all())
    links = dict(db.session.query(ActivitySparePart.spare_part_id, func.count(ActivitySparePart.id))
                 .group_by(ActivitySparePart.spare_part_id).all())
    since = datetime.utcnow() - timedelta(days=30)
    used = dict(db.session.query(ConsumptionRecord.spare_part_id, func.sum(ConsumptionRecord.quantity))
                .filter(ConsumptionRecord.created_at >= since).group_by(ConsumptionRecord.spare_part_id).all())
    rows = [{'part': p, 'stock': float(stock.get(p.id) or 0), 'minimum': float(minimum.get(p.id) or 0),
             'activities': links.get(p.id, 0), 'used_30d': float(used.get(p.id) or 0)} for p in parts]
    unlinked = sum(1 for r in rows if not r['activities'])
    low = sum(1 for r in rows if r['minimum'] and r['stock'] <= r['minimum'])
    return render_template('consumables/index.html', rows=rows, unlinked=unlinked, low=low)


@consumables_bp.route('/import', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def import_items():
    if request.method == 'POST':
        upload = request.files.get('file')
        if not upload or not upload.filename.lower().endswith(('.xlsx', '.xlsm')):
            flash('Sube un archivo de Excel (.xlsx).', 'danger')
            return redirect(request.url)
        try:
            created, updated, errors = services.import_workbook(upload, current_user.id)
        except Exception as exc:
            db.session.rollback()
            flash(f'No se pudo leer el archivo: {exc}', 'danger')
            return redirect(request.url)
        flash(f'Importación terminada: {created} nuevos, {updated} actualizados.', 'success')
        for err in errors[:15]:
            flash(err, 'warning')
        return redirect(url_for('consumables.index'))
    return render_template('consumables/import.html', columns=services.IMPORT_COLUMNS)


@consumables_bp.route('/import/template.xlsx')
@login_required
def import_template():
    buf = io.BytesIO()
    services.import_template().save(buf)
    buf.seek(0)
    return send_file(buf, download_name='plantilla_consumibles.xlsx', as_attachment=True,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def _parse_filters():
    today = datetime.utcnow().date()
    try:
        date_from = datetime.strptime(request.args.get('from', ''), '%Y-%m-%d')
    except ValueError:
        date_from = datetime.combine(today.replace(day=1), datetime.min.time())
    try:
        date_to = datetime.strptime(request.args.get('to', ''), '%Y-%m-%d')
    except ValueError:
        date_to = datetime.combine(today, datetime.min.time())
    return {
        'date_from': date_from,
        'date_to': date_to,
        'group_by': request.args.get('group_by', 'activity'),
        'equipment_id': request.args.get('equipment_id', type=int),
        'work_type': request.args.get('work_type') or None,
        'consumables_only': bool(request.args.get('consumables_only')),
    }


@consumables_bp.route('/report')
@login_required
def report():
    f = _parse_filters()
    rows, records = services.report(f['date_from'], f['date_to'] + timedelta(days=1), f['group_by'],
                                    equipment_id=f['equipment_id'], work_type=f['work_type'],
                                    consumables_only=f['consumables_only'])
    if request.args.get('export') == 'xlsx':
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = 'Resumen'
        from app.services.money import base_code
        ws.append(['Agrupación', 'Eventos', 'Cantidad total', f'Costo estimado ({base_code()})', 'Detalle', 'Notas'])
        for r in rows:
            ws.append([r['key'], r['events'], r['quantity'], round(r['cost'], 2),
                       '; '.join(f'{n}: {q:g} {u}' for n, q, u in r['parts']), r.get('cost_note', '')])
        det = wb.create_sheet('Detalle')
        det.append(['Fecha', 'Código', 'Artículo', 'Cantidad', 'Unidad', 'Actividad', 'Grupo', 'Equipo', 'OT', 'Tipo', 'Usuario'])
        for c in records:
            det.append([c.created_at.strftime('%Y-%m-%d %H:%M'), c.spare_part.code, c.spare_part.name,
                        float(c.quantity), c.spare_part.unit, c.activity.name if c.activity else '',
                        c.group.name if c.group else '', c.equipment.code if c.equipment else '',
                        c.work_order.number if c.work_order else '', c.work_type,
                        c.user.username if c.user else ''])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        name = f"consumo_{f['date_from']:%Y%m%d}_{f['date_to']:%Y%m%d}.xlsx"
        return send_file(buf, download_name=name, as_attachment=True,
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    from app.services.money import base_code, fmt
    overall = services.report_total(records)
    totals = {'quantity': sum(r['quantity'] for r in rows), 'cost': float(overall.amount),
              'cost_formatted': fmt(overall.amount, base_code()), 'note': overall.note(),
              'records': len(records), 'currency': base_code()}
    return render_template('consumables/report.html', rows=rows, filters=f, totals=totals,
                           equipments=Equipment.query.order_by(Equipment.code).all())
