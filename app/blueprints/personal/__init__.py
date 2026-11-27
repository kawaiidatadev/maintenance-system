"""Personal y nómina: cuánto cuesta cada persona de mantenimiento y cuánto de ese costo llega a las órdenes.

El sueldo se captura (o se importa de Excel) con su fecha de vigencia; SAMI calcula el costo por hora con las
prestaciones y lo usa para la mano de obra de cada OT (Reportes de costos, tablero de dirección, Confiabilidad).
Los sueldos son información sensible: sólo los ve quien tiene el permiso «Personal y nómina».
"""
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db

personal_bp = Blueprint('personal', __name__, url_prefix='/personal')


def _month():
    raw = request.args.get('mes') or ''
    try:
        y, m = (int(x) for x in raw.split('-')[:2])
        if 1 <= m <= 12:
            return y, m
    except ValueError:
        pass
    today = date.today()
    return today.year, today.month


@personal_bp.route('/')
@login_required
def index():
    from app.services import payroll
    from app.services.money import base_code
    year, month = _month()
    summary = payroll.month_summary(year, month)
    return render_template('personal/index.html', rates=payroll.current_rates(), s=summary, year=year, month=month,
                           period=f'{year:04d}-{month:02d}', base=base_code())


def _decimal(name):
    raw = (request.form.get(name) or '').replace(',', '').strip()
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def _float(name, default=None):
    raw = (request.form.get(name) or '').replace(',', '.').strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


@personal_bp.route('/nuevo', methods=['GET', 'POST'])
@login_required
def rate_create():
    """Alta de una persona o cambio de sueldo (se guarda como registro nuevo con su fecha de vigencia)."""
    from app.models.currency import Currency
    from app.models.personnel import PayrollRate
    from app.models.user import User
    from app.services.money import base_code
    base_rate = PayrollRate.query.get(request.args.get('desde', type=int) or 0)
    if request.method == 'POST':
        salary = _decimal('monthly_salary')
        user_id = request.form.get('user_id', type=int) or None
        name = (request.form.get('person_name') or '').strip()[:150] or None
        errors = []
        if salary is None or salary <= 0:
            errors.append('Escribe el sueldo mensual (mayor a cero).')
        if not user_id and not name:
            errors.append('Elige el usuario o escribe el nombre de la persona.')
        hours = _float('hours_per_month', 192.0)
        if not hours or hours <= 0 or hours > 744:
            errors.append('Las horas pagadas al mes deben estar entre 1 y 744.')
        try:
            since = datetime.strptime(request.form.get('valid_from') or '', '%Y-%m-%d').date()
        except ValueError:
            since = date.today()
        if errors:
            for e in errors:
                flash(e, 'danger')
        else:
            rate = PayrollRate(user_id=user_id, person_name=None if user_id else name,
                               position=(request.form.get('position') or '').strip()[:100] or None,
                               monthly_salary=salary, currency_code=request.form.get('currency_code') or base_code(),
                               burden_pct=_float('burden_pct', 35.0), extra_monthly=_decimal('extra_monthly'),
                               hours_per_month=hours, overtime_factor=_float('overtime_factor', 2.0), valid_from=since,
                               notes=(request.form.get('notes') or '').strip() or None, created_by_id=current_user.id)
            db.session.add(rate)
            db.session.commit()
            from app.core.access import audit
            audit('personnel', 'Costo de personal', f'{rate.label}: vigente desde {since:%d/%m/%Y}')
            flash(f'Costo de {rate.label} guardado: {rate.hourly_cost:.2f} {rate.currency_code}/h desde el {since:%d/%m/%Y}.', 'success')
            return redirect(url_for('personal.index'))
    users = User.query.filter(User.is_active.is_(True)).order_by(User.full_name, User.username).all()
    currencies = Currency.query.filter_by(is_active=True).order_by(Currency.code).all()
    return render_template('personal/rate_form.html', base_rate=base_rate, users=users, currencies=currencies,
                           base=base_code(), today=date.today())


@personal_bp.route('/registro/<int:rate_id>')
@login_required
def rate_view(rate_id):
    from app.models.personnel import PayrollRate
    rate = PayrollRate.query.get_or_404(rate_id)
    q = PayrollRate.query
    q = q.filter(PayrollRate.user_id == rate.user_id) if rate.user_id else q.filter(PayrollRate.person_name == rate.person_name)
    history = q.order_by(PayrollRate.valid_from.desc(), PayrollRate.id.desc()).all()
    return render_template('personal/rate_view.html', rate=rate, history=history)


@personal_bp.route('/registro/<int:rate_id>/baja', methods=['POST'])
@login_required
def rate_deactivate(rate_id):
    """Quita a la persona del costo (dejó la empresa o el área). El historial sigue valuando sus OTs pasadas."""
    from app.models.personnel import PayrollRate
    rate = PayrollRate.query.get_or_404(rate_id)
    rate.is_active = not rate.is_active
    db.session.commit()
    flash('Registro reactivado.' if rate.is_active else 'Registro dado de baja; las órdenes pasadas conservan su costo.', 'info')
    return redirect(url_for('personal.rate_view', rate_id=rate.id))


@personal_bp.route('/plantilla')
@login_required
def template_download():
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from app.models.user import User
    from app.services import payroll
    from app.services.money import base_code
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Nómina'
    ws.append(['Usuario', 'Nombre', 'Puesto', 'Sueldo mensual', 'Moneda', 'Prestaciones %', 'Otros fijos', 'Horas al mes', 'Vigente desde'])
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='0B1220')
    current = {r.user_id: r for r in payroll.current_rates() if r.user_id}
    for u in User.query.filter(User.is_active.is_(True), User.role.in_(('tecnico', 'supervisor'))).order_by(User.username).all():
        r = current.get(u.id)
        ws.append([u.username, u.full_name or '', r.position if r else '', float(r.monthly_salary) if r else None,
                   (r.currency_code if r else base_code()), r.burden_pct if r else 35, float(r.extra_monthly) if r and r.extra_monthly else None,
                   r.hours_per_month if r else 192, date.today()])
    for col, w in zip('ABCDEFGHI', (16, 28, 22, 15, 9, 15, 12, 13, 14)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name='nomina_mantenimiento.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@personal_bp.route('/importar', methods=['POST'])
@login_required
def import_rates():
    from app.services import payroll
    upload = request.files.get('archivo')
    if not upload or not upload.filename:
        flash('Elige el archivo de Excel.', 'danger')
        return redirect(url_for('personal.index'))
    try:
        rows = payroll.parse_workbook(io.BytesIO(upload.read()))
        saved, notes = payroll.import_rows(rows, current_user.id)
    except Exception as exc:   # noqa: BLE001
        flash(f'No se pudo leer el Excel: {exc}', 'danger')
        return redirect(url_for('personal.index'))
    from app.core.access import audit
    audit('personnel', 'Importación de nómina', f'{saved} registro(s)')
    flash(f'Se importaron {saved} costo(s) de personal.', 'success' if saved else 'warning')
    for n in notes[:8]:
        flash(n, 'warning')
    return redirect(url_for('personal.index'))
