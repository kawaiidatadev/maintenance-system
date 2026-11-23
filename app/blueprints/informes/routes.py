from datetime import date, datetime, timedelta

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import login_required

from app.blueprints.informes import informes_bp
from app.blueprints.informes.reports import REPORTS
from app.models.areas import Area
from app.models.equipment import Equipment


def _period():
    today = date.today()
    preset = request.args.get('preset', '')
    if preset == 'month':
        return today.replace(day=1), today
    if preset == 'quarter':
        start_month = 3 * ((today.month - 1) // 3) + 1
        return today.replace(month=start_month, day=1), today
    if preset == 'year':
        return today.replace(month=1, day=1), today
    if preset == 'last30':
        return today - timedelta(days=30), today

    def parse(name):
        try:
            return datetime.strptime(request.args.get(name, ''), '%Y-%m-%d').date()
        except ValueError:
            return None
    f, t = parse('from'), parse('to')
    if not f and not t:
        return today.replace(day=1), today
    return f, t


@informes_bp.route('/')
@login_required
def index():
    today = date.today()
    return render_template('informes/index.html', reports=REPORTS,
                           default_from=today.replace(day=1).isoformat(), default_to=today.isoformat(),
                           equipments=Equipment.query.order_by(Equipment.code).all(),
                           areas=Area.query.filter_by(is_active=True).order_by(Area.name).all())


@informes_bp.route('/<key>.xlsx')
@login_required
def export_xlsx(key):
    if key not in REPORTS:
        abort(404)
    title, _, _, builder, _ = REPORTS[key]
    f, t = _period()
    try:
        report = builder(f, t, equipment_id=request.args.get('equipment_id', type=int),
                         area_id=request.args.get('area_id', type=int))
        data = report.to_bytes()
    except Exception as exc:
        current_app.logger.exception(f'Error generando reporte {key}')
        flash(f'No se pudo generar el reporte "{title}": {exc}', 'danger')
        return redirect(url_for('informes.index'))
    name = f"{key}_{(f or date.today()):%Y%m%d}_{(t or date.today()):%Y%m%d}.xlsx"
    return send_file(data, as_attachment=True, download_name=name,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
