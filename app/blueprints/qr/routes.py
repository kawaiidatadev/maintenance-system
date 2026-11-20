from flask import abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.qr import qr_bp, services
from app.blueprints.qr.models import QRScanLog
from app.models.equipment import Equipment
from app.models.setting import Setting
from app.models.work_order import WorkOrder
from app.services.common import is_manager, roles_required


def _safe(url, default):
    return url if url and url.startswith('/') and not url.startswith('//') else default


@qr_bp.route('/q/<token>')
@login_required
def landing(token):
    """Destino de la etiqueta: se abre con la cámara del teléfono."""
    equipment = services.register_scan(token, current_user, source='camera_app')
    if not equipment:
        flash('Código QR inválido o revocado. Solicita una etiqueta nueva.', 'danger')
        return redirect(url_for('dashboard.index'))
    nxt = request.args.get('next')
    if nxt:
        return redirect(_safe(nxt, url_for('qr.equipment_hub', equipment_id=equipment.id)))
    return redirect(url_for('qr.equipment_hub', equipment_id=equipment.id))


@qr_bp.route('/qr/hub/<int:equipment_id>')
@login_required
def equipment_hub(equipment_id):
    """Página del equipo tras escanear: pendientes, OTs abiertas, reporte de incidencia y documentos."""
    from app.services import schedule_service
    from app.blueprints.documents.services import documents_for_equipment
    equipment = Equipment.query.get_or_404(equipment_id)
    schedules = [s for s in schedule_service.visible_schedules(current_user) if s.equipment_id == equipment.id]
    rows = [(s, *schedule_service.status_for(s)) for s in schedules]
    orders = (WorkOrder.query.filter(WorkOrder.equipment_id == equipment.id,
                                     WorkOrder.status.in_(('open', 'assigned', 'in_progress')))
              .order_by(WorkOrder.created_at.desc()).all())
    return render_template('qr/hub.html', equipment=equipment, rows=rows, orders=orders,
                           present=services.has_presence(equipment.id), minutes=services.validity_minutes(),
                           documents=documents_for_equipment(equipment)[:8])


@qr_bp.route('/qr/scan')
@login_required
def scan():
    equipment = Equipment.query.get(request.args.get('equipment_id', type=int) or 0)
    return render_template('qr/scan.html', equipment=equipment, next_url=_safe(request.args.get('next'), ''))


@qr_bp.route('/qr/verify', methods=['POST'])
@login_required
def verify():
    data = request.get_json(silent=True) or request.form
    equipment = services.register_scan(data.get('code'), current_user, source='web_scanner')
    if not equipment:
        return jsonify({'ok': False, 'message': 'Código QR inválido o revocado.'}), 400
    expected = data.get('equipment_id')
    if expected and str(expected).isdigit() and int(expected) != equipment.id:
        return jsonify({'ok': False, 'message': f'Este QR es del equipo {equipment.code}, no del solicitado.'}), 400
    target = _safe(data.get('next'), url_for('qr.equipment_hub', equipment_id=equipment.id))
    return jsonify({'ok': True, 'equipment': equipment.code, 'redirect': target})


@qr_bp.route('/qr/equipment/<int:equipment_id>')
@login_required
def equipment_qr(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    token = services.get_token(equipment, current_user.id)
    return render_template('qr/equipment.html', equipment=equipment, token=token, url=services.scan_url(token),
                           can_manage=is_manager())


@qr_bp.route('/qr/equipment/<int:equipment_id>/image.png')
@login_required
def qr_image(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    token = services.get_token(equipment, current_user.id)
    return send_file(services.qr_png(services.scan_url(token)), mimetype='image/png',
                     download_name=f'QR_{equipment.code}.png')


@qr_bp.route('/qr/equipment/<int:equipment_id>/regenerate', methods=['POST'])
@login_required
@roles_required('supervisor')
def regenerate(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    services.regenerate(equipment, current_user.id)
    flash('Se emitió un QR nuevo. La etiqueta anterior ya no funciona: imprime y coloca la nueva.', 'warning')
    return redirect(url_for('qr.equipment_qr', equipment_id=equipment.id))


@qr_bp.route('/qr/labels', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def labels():
    if request.method == 'POST':
        ids = [int(x) for x in request.form.getlist('equipment_ids') if x.isdigit()]
        query = Equipment.query.order_by(Equipment.code)
        equipments = query.filter(Equipment.id.in_(ids)).all() if ids else query.all()
        if not equipments:
            flash('No hay equipos seleccionados.', 'warning')
            return redirect(url_for('qr.labels'))
        return send_file(services.labels_pdf(equipments, current_user.id), mimetype='application/pdf',
                         download_name='etiquetas_qr_equipos.pdf', as_attachment=False)
    equipments = Equipment.query.order_by(Equipment.code).all()
    return render_template('qr/labels.html', equipments=equipments, required=services.qr_required(),
                           minutes=services.validity_minutes(), base_url=Setting.get('qr_base_url') or '')


@qr_bp.route('/qr/settings', methods=['POST'])
@login_required
@roles_required('admin')
def qr_settings():
    Setting.set('qr_required_for_execution', 'true' if request.form.get('required') else 'false')
    minutes = request.form.get('minutes', type=int)
    if minutes and 5 <= minutes <= 720:
        Setting.set('qr_scan_valid_minutes', str(minutes))
    Setting.set('qr_base_url', (request.form.get('base_url') or '').strip())
    flash('Configuración de QR guardada.', 'success')
    return redirect(url_for('qr.labels'))


@qr_bp.route('/qr/scans')
@login_required
@roles_required('supervisor')
def scans():
    logs = QRScanLog.query.order_by(QRScanLog.scanned_at.desc()).limit(500).all()
    return render_template('qr/scans.html', logs=logs)
